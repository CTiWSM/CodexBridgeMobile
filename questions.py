"""Selected-thread question index. Callers serialize all operations with Desktop.serial.

The index retains only normalized asynchronous questions and their matched answers in
memory. The database records opaque request receipts, never question or answer text.
"""
from __future__ import annotations
import time,uuid
from collections import OrderedDict
from dataclasses import dataclass,field
from native_bridge import guid,BridgeFault
from private_store import sha
from delivery import active
from controls import require,digest
from question_codec import (extract_questions,parse_replies,render_reply,clean_string,
                            model_question,MAX_REPLY,MAX_QUESTIONS,is_async)
from desktop_questions import relay_enabled,DesktopQuestionRelay

PAGE=40
LIMIT=192
MAX_BATCHES=32
MAX_REPLIES=128

@dataclass
class Group:
    call:str
    items:tuple
    created:int
    key:str
    answers:dict=field(default_factory=dict)
    state:str=''
    attempt:str=''
    @property
    def open(self):return [i for i in range(len(self.items)) if i not in self.answers]
    def revision(self,turn):
        return digest([turn,self.call,[[q.title,list(q.options)] for q in self.items],self.open])

@dataclass
class Index:
    tid:str
    turn:str
    live:bool
    groups:dict=field(default_factory=dict)
    answers:dict=field(default_factory=dict)
    anchor:str=''
    older:str|None=None
    next_read:float=0
    checked:float=0
    started:bool=False
    stale:bool=False
    partial:bool=False
    incompatible:bool=False
    fallback:bool=False
    blocked_until:float=0
    needs_final:bool=False
    @property
    def ready(self):return self.started and not self.stale and not self.partial and not self.incompatible

class Questions:
    def __init__(self,desktop):
        self.d=desktop;self.db=desktop.db
        self.index=OrderedDict();self.heads={};self.unsupported={}
        self.bridge=DesktopQuestionRelay()
        self.generation=0;self.notified={}
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS question_attempts(
          request TEXT PRIMARY KEY, tid TEXT NOT NULL, owner TEXT NOT NULL,
          target TEXT NOT NULL, revision TEXT NOT NULL, signature TEXT NOT NULL,
          route TEXT NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL);
        CREATE UNIQUE INDEX IF NOT EXISTS single_question_submit
          ON question_attempts(tid,target,revision) WHERE state NOT IN ('not_sent','rejected');
        CREATE INDEX IF NOT EXISTS question_status ON question_attempts(tid,target,created);
        """)
        # A power loss around submission is never evidence of a failed delivery.
        with self.db:
            self.db.execute("UPDATE question_attempts SET state='unknown' WHERE state='sending'")
    def prune(self,ids):
        for key in list(self.index):
            if key[0] not in ids:self.index.pop(key,None)
        for tid in set(self.heads)|set(self.unsupported):
            if tid not in ids:
                self.heads.pop(tid,None);self.unsupported.pop(tid,None)
                if self.notified.pop(tid,None):self.generation+=1
    def slot(self,tid,turn,live=False):
        key=(tid,turn)
        if key not in self.index:self.index[key]=Index(tid,turn,live)
        cur=self.index[key];self.index.move_to_end(key)
        if cur.live and not live:
            cur.needs_final=True;cur.next_read=0
        cur.live=live
        while len(self.index)>LIMIT:
            old=next((k for k,v in self.index.items() if k!=key and not v.live),None)
            if old is None:old=next(iter(self.index))
            self.index.pop(old)
        return cur
    def _group(self,slot,item,ts):
        questions=extract_questions(item)
        if not questions:
            if is_async(item):slot.incompatible=True
            return
        call=item['id'];old=slot.groups.get(call)
        if old:
            if old.items!=questions:slot.incompatible=True
            return
        if len(slot.groups)>=MAX_BATCHES:slot.incompatible=True;return
        g=Group(call,questions,int(ts or 0),sha(slot.tid+'|'+slot.turn+'|'+call)[:32])
        slot.groups[call]=g
        rec=self.db.execute("""SELECT request,state,revision FROM question_attempts WHERE tid=? AND target=?
                    AND state NOT IN ('not_sent','rejected') ORDER BY rowid DESC LIMIT 1""",(slot.tid,g.key)).fetchone()
        if rec:g.attempt=rec['request'];g.state=rec['state']
    def accept(self,slot,entries):
        for entry in entries:
            item=entry.get('item',entry)
            if not isinstance(item,dict):continue
            if entry.get('turnId') and entry['turnId']!=slot.turn:continue
            if is_async(item):
                self._group(slot,item,entry.get('completedAtMs') or item.get('completedAtMs')
                             or entry.get('startedAtMs') or item.get('startedAtMs'))
            elif item.get('type') in ('userMessage','steeringUserMessage'):
                for call,i,title,answer in parse_replies(item):
                    if len(slot.answers)>=MAX_REPLIES:slot.incompatible=True;break
                    slot.answers.setdefault((call,i),(title,answer))
        # Descending backfill may encounter answers before their question.
        for g in slot.groups.values():
            for i,q in enumerate(g.items):
                answer=slot.answers.get((g.call,i))
                if answer and answer[0] in (q.title,model_question(q.title)):
                    g.answers[i]=answer[1]
            if not g.open:
                if g.attempt and g.state!='confirmed':
                    with self.db:self.db.execute("UPDATE question_attempts SET state='confirmed' WHERE request=?",(g.attempt,))
                g.state='confirmed'
    def _read(self,slot,direction,cursor=None):
        params=dict(threadId=slot.tid,turnId=slot.turn,limit=PAGE,sortDirection=direction,
                    deferImages=True,deferOutput=dict(commandExecution=True,mcpToolCall=True))
        if cursor:params['cursor']=cursor
        reply=self.d._rpc('thread/items/list',**params)
        require(isinstance(reply.get('data'),list),'QUESTION_STALE')
        return reply['data'],reply.get('nextCursor')
    @staticmethod
    def _id(row):
        item=row.get('item',row)
        return item.get('id') if isinstance(item,dict) else None
    def _fallback(self,slot):
        # Old/unsupported stores: one full turn, never a whole history or a resume.
        args=dict(threadId=slot.tid,limit=1,sortDirection='desc',itemsView='full',deferImages=True)
        if slot.turn!=self.heads.get(slot.tid):
            # Locate an older turn via metadata only. A missing cursor must not retarget.
            cursor=None
            for _ in range(16):
                meta=dict(args,itemsView='notLoaded',limit=32)
                if cursor:meta['cursor']=cursor
                page=self.d._rpc('thread/turns/list',**meta)
                pos=next((i for i,x in enumerate(page['data']) if x.get('id')==slot.turn),None)
                if pos is not None:
                    if pos:
                        next_meta=self.d._rpc('thread/turns/list',**dict(meta,limit=pos))
                        cursor=next_meta.get('nextCursor')
                        require(cursor,'QUESTION_STALE')
                    if cursor:args['cursor']=cursor
                    break
                cursor=page.get('nextCursor')
                require(cursor,'QUESTION_STALE')
            else:raise BridgeFault('QUESTION_STALE')
        page=self.d._rpc('thread/turns/list',**args)
        row=next((x for x in page.get('data',[]) if x['id']==slot.turn),None)
        require(row is not None,'QUESTION_STALE')
        self.accept(slot,row.get('items') or [])
        slot.fallback=True;slot.started=True;slot.older=None;slot.partial=False
    def _page(self,slot,backfill):
        if not slot.started or not slot.anchor:
            items,older=self._read(slot,'desc')
            self.accept(slot,items)
            slot.older=older;slot.started=True
            if items:
                slot.anchor=self._id(items[0])
                require(slot.anchor,'QUESTION_STALE')
            slot.partial=False
            return
        # The item anchor excludes the previous item. A fresh continuation can be
        # obtained from the last item even after a worker restart or a burst of output.
        if slot.live or slot.needs_final or slot.partial or slot.stale:
            items,nxt=self._read(slot,'asc',{'type':'item','itemId':slot.anchor})
            self.accept(slot,items)
            if items:
                end=self._id(items[-1]);require(end and end!=slot.anchor,'QUESTION_STALE')
                slot.anchor=end
            slot.partial=bool(nxt)
        if backfill and slot.older:
            older=slot.older
            items,nxt=self._read(slot,'desc',older)
            require(not nxt or nxt!=older,'QUESTION_STALE')
            self.accept(slot,items);slot.older=nxt
    def scan(self,slot,force=False,backfill=True):
        now=time.monotonic()
        if not force and now<slot.next_read:return
        if not force and not slot.live and slot.ready and not slot.older and not slot.needs_final:return
        if now<slot.blocked_until and not force:return
        try:
            if now<self.unsupported.get(slot.tid,0):
                self._fallback(slot)
            else:
                try:
                    self._page(slot,backfill)
                    slot.fallback=False
                except BridgeFault as e:
                    if str(e) not in ('ITEMS_UNSUPPORTED','REJECTED'):raise
                    # Unsupported paging, or a stale item anchor. Recheck via a single
                    # exact turn before using the compatibility path for this thread.
                    self._fallback(slot)
                    self.unsupported[slot.tid]=now+180
                    slot.anchor=''
            slot.checked=time.time();slot.stale=False;slot.blocked_until=0
            if not slot.partial:slot.needs_final=False
            slot.next_read=now+(12 if slot.fallback else 2 if slot.partial else 4)
        except (BridgeFault,OSError,ValueError,TypeError,KeyError,TimeoutError,AttributeError):
            slot.stale=True;slot.next_read=slot.blocked_until=now+12
    def observe(self,tid,rows):
        if not rows:return
        head=rows[0];turn=head.get('id')
        if not turn:return
        prior=self.heads.get(tid)
        if prior and prior!=turn:
            old=self.index.get((tid,prior))
            if old and old.live:
                old.live=False;old.needs_final=True;old.next_read=0
        self.heads[tid]=turn
        slot=self.slot(tid,turn,active(head))
        self.accept(slot,head.get('items') or [])
        if slot.live or slot.needs_final:self.scan(slot)
        self.signal(tid)
    def signal(self,tid):
        current=self.summary(tid)['questionEvent']
        if current!=self.notified.get(tid,''):
            self.notified[tid]=current;self.generation+=1
    def due(self,tid):
        slot=self.index.get((tid,self.heads.get(tid)))
        return bool(slot and (slot.live or slot.needs_final) and time.monotonic()>=slot.next_read)
    def summary(self,tid):
        slot=self.index.get((tid,self.heads.get(tid)))
        empty=dict(questionCount=0,questionEvent='',questionStale=False)
        if not slot or not slot.live:return empty
        keys=[g.key for g in slot.groups.values() if g.open and not g.state]
        if not keys:return empty
        return dict(questionCount=len(keys),questionEvent=sha('|'.join(sorted(keys)))[:24],
                    questionStale=slot.stale or slot.partial)
    def check_ordinary(self,tid,text,confirmed):
        # Check after upload, before the single native queue write. Never guess
        # an answer from a normal chat message, including a pasted envelope.
        require(not parse_replies(dict(type='userMessage',content=[dict(type='text',text=text)])),'QUESTION_PENDING')
        slot=self.index.get((tid,self.heads.get(tid)))
        if slot:
            current=self.d.controls.latest(tid)
            if current:
                self.heads[tid]=current['id']
                slot=self.slot(tid,current['id'],active(current))
                if slot.live:self.scan(slot,force=True,backfill=False)
        marker=self.summary(tid)['questionEvent']
        require(not marker or confirmed==marker,'QUESTION_PENDING')
        require(not confirmed or confirmed==marker,'QUESTION_CHANGED')
    def _verify_source(self,slot,group):
        # Matching a cached question is insufficient after a rollback or edit.
        if slot.fallback:
            page=self.d._rpc('thread/turns/list',threadId=slot.tid,sortDirection='desc',
                             limit=1,itemsView='full',deferImages=True)
            row=next((x for x in page.get('data',[]) if x['id']==slot.turn and active(x)),None)
            require(row,'QUESTION_EXPIRED')
            records=row.get('items') or []
        else:
            try:
                page=self.d._rpc('thread/items/read',threadId=slot.tid,turnId=slot.turn,
                                 itemIds=[group.call],deferImages=True)
            except BridgeFault:raise BridgeFault('QUESTION_STALE') from None
            records=[row.get('item',row) for row in page.get('data',[])
                     if row.get('turnId',slot.turn)==slot.turn]
        hits=[x for x in records if x.get('id')==group.call]
        require(len(hits)==1 and extract_questions(hits[0])==group.items,'QUESTION_CHANGED')
    def present(self,slot):
        batches=[]
        for g in sorted(slot.groups.values(),key=lambda x:x.created):
            state=('answered' if not g.open else 'ended' if not slot.live else
                   'checking' if g.state in ('sending','accepted','unknown','confirmed') else
                   'stale' if not slot.ready else 'pending')
            fields=[]
            for i,q in enumerate(g.items):
                f=dict(index=i,title=q.title,options=list(q.options))
                if i in g.answers:f['answer']=g.answers[i]
                fields.append(f)
            batches.append(dict(key=g.key,turn=slot.turn,revision=g.revision(slot.turn),
               created=g.created,state=state,fields=fields))
        return batches
    def decorate(self,tid,rows,turns):
        # Visible history only. At most two extra old item pages per chat refresh.
        budget=2
        byid={row['id']:row for row in turns}
        for i,row in enumerate(rows):
            if not row.get('id'):continue
            live=self.heads.get(tid)==row['id'] and active(row)
            slot=self.slot(tid,row['id'],live)
            self.accept(slot,row.get('items') or [])
            if not live and budget and (i<3 or slot.needs_final) and (not slot.started or slot.older or slot.partial or slot.needs_final or slot.stale):
                if time.monotonic()>=slot.next_read:
                    self.scan(slot);budget-=1
            result=byid.get(row['id'])
            if result is None:continue
            values=self.present(slot)
            if values:result['questions']=values
            if slot.stale or slot.incompatible or slot.partial:result['questionWarning']=True
            if slot.older or not slot.started:result['questionMore']=True
    def inspect(self,tid,turn,auth,history=False,owner=None):
        with self.d.serial:
            self.d.controls.guard(tid,auth);guid(turn)
            latest=self.d.controls.latest(tid)
            require(latest,'QUESTION_EXPIRED')
            self.heads[tid]=latest['id']
            live=latest['id']==turn and active(latest)
            slot=self.slot(tid,turn,live)
            if history and slot.older and not slot.live:slot.next_read=0
            self.scan(slot);self.signal(tid)
            route='closed'
            if live and slot.ready and any(g.open and not g.state for g in slot.groups.values()):
                meta=self.d.controls.check(tid,auth)
                route=self.route(meta,latest,owner)
                if route=='window' and any(len(g.items)>1 for g in slot.groups.values() if g.open):
                    route='desktop'
            self.d.controls.guard(tid,auth)
            return dict(groups=self.present(slot),turn=turn,route=route,live=live,more=bool(slot.older),
                stale=not slot.ready,checked=int(slot.checked))
    def route(self,meta,latest,owner):
        if self.d.controls.can_control(meta,latest):return 'owner'
        if relay_enabled(meta['id'],owner):return 'window'
        return 'desktop'

    @staticmethod
    def _validate(data):
        require(isinstance(data,dict) and set(data)=={'id','turn','key','revision','request','route','answers'})
        for key in ('id','turn','request'):guid(data[key])
        require(isinstance(data['key'],str) and len(data['key'])==32)
        require(isinstance(data['revision'],str) and len(data['revision'])==64)
        require(data['route'] in ('owner','window'))
        require(isinstance(data['answers'],list) and 1<=len(data['answers'])<=MAX_QUESTIONS)
        seen=set()
        for x in data['answers']:
            require(isinstance(x,dict) and set(x)=={'index','value'} and type(x['index']) is int
                        and x['index'] not in seen and clean_string(x['value'],MAX_REPLY))
            seen.add(x['index'])
    def _current(self,data,auth,owner):
        tid=data['id'];turn=data['turn']
        meta=self.d.controls.check(tid,auth)
        latest=self.d.controls.latest(tid)
        require(latest and latest['id']==turn and active(latest),'QUESTION_EXPIRED')
        self.heads[tid]=turn
        slot=self.slot(tid,turn,True)
        # Re-read the newest items, not just the previously shown cache. Fail closed if
        # the client did not actually see the question or a concurrent reply arrived.
        group=next((v for v in slot.groups.values() if v.key==data['key']),None)
        require(group,'QUESTION_CHANGED')
        self.scan(slot,force=True,backfill=False)
        require(slot.ready,'QUESTION_STALE')
        self._verify_source(slot,group)
        require(group.open and not group.state and data['revision']==group.revision(turn),'QUESTION_CHANGED')
        answers={x['index']:x['value'] for x in data['answers']}
        require(set(answers)==set(group.open),'QUESTION_CHANGED')
        require(self.route(meta,latest,owner)==data['route'],'QUESTION_ROUTE')
        self.d.controls.guard(tid,auth,meta['cwd'])
        return meta,slot,group,answers
    def _commit(self,req,state):
        with self.db:
            self.db.execute('UPDATE question_attempts SET state=? WHERE request=?',(state,req))
    def submit(self,data,owner,auth):
        self._validate(data)
        tid=data['id'];req=data['request'];turn=data['turn']
        with self.d.serial:
            self.d.controls.guard(tid,auth)
            old=self.db.execute('SELECT * FROM question_attempts WHERE request=?',(req,)).fetchone()
            signature=digest(data)
            if old:
                require(old['tid']==tid and old['owner']==owner and old['signature']==signature,'CONFLICT')
                return dict(state=old['state'],duplicate=True)
            meta,slot,group,answers=self._current(data,auth,owner)
            require(not self.db.execute("""SELECT 1 FROM question_attempts
                WHERE tid=? AND target=? AND revision=? AND state NOT IN ('rejected','not_sent')""",
                (tid,group.key,data['revision'])).fetchone(),'QUESTION_CHECK')
            envelope=render_reply(group.call,group.items,answers)
            require(len(envelope)<=16000)
            with self.db:
                self.db.execute('INSERT INTO question_attempts VALUES(?,?,?,?,?,?,?,?,?)',
                  (req,tid,owner,group.key,data['revision'],signature,data['route'],'sending',int(time.time())))
            attempted=False
            def gate(final=True):
                nonlocal attempted
                self.d.controls.guard(tid,auth,meta['cwd'])
                current=self.d.controls.latest(tid)
                require(current and current['id']==turn and active(current),'QUESTION_EXPIRED')
                # The native window may have changed while the accessibility client
                # was starting. It may proceed only after a last server-side check.
                self.scan(slot,force=True,backfill=False)
                require(slot.ready and group.open and group.revision(turn)==data['revision'],'QUESTION_CHANGED')
                if data['route']=='window':require(relay_enabled(tid,owner),'QUESTION_ROUTE')
                self.d.controls.guard(tid,auth,meta['cwd'])
                attempted=final
            try:
                if data['route']=='owner':
                    gate()
                    client_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'mobile-question/'+tid+'/'+req))
                    result=self.d._rpc('turn/steer',threadId=tid,expectedTurnId=turn,
                        input=[dict(type='text',text=envelope,text_elements=[])],clientUserMessageId=client_id)
                    require(result.get('turnId')==turn,'QUESTION_CHECK')
                else:
                    require(not group.answers,'QUESTION_ROUTE')
                    self.bridge.answer(meta,group,answers,gate)
                self._commit(req,'accepted')
                group.attempt=req;group.state='accepted';slot.next_read=0
                return dict(state='accepted',duplicate=False)
            except Exception as error:
                if attempted:
                    group.attempt=req;group.state='unknown';slot.next_read=0
                    self._commit(req,'unknown')
                    raise BridgeFault('QUESTION_CHECK') from None
                self._commit(req,'not_sent')
                if isinstance(error,BridgeFault):raise
                raise BridgeFault('QUESTION_WINDOW') from None
            finally:
                self.signal(tid)
                self.d.controls.invalidate(tid)
                self.d.cache.clear()
