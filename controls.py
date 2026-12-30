"""Narrow, authenticated operations on selected Codex threads. No generic RPC passthrough."""
import json,time,threading
from native_bridge import BridgeFault,guid
from private_store import sha
from delivery import active

MARK='\n\n以下是本次上传到 Windows 的文件。'
def require(ok,reason='INVALID'):
    if not ok:raise BridgeFault(reason)

def digest(value):
    return sha(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':')))

def plain(text):
    require(isinstance(text,str) and 0<len(text)<=16000 and text.strip() and '\0' not in text)
    return text

def seconds():return int(time.time())

class Controls:
    def __init__(self,desktop):
        self.d=desktop
        self.db=desktop.db
        self.catalog=[];self.until=0;self.catalog_lock=threading.Lock()
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS control_actions(
          request TEXT PRIMARY KEY, tid TEXT, owner TEXT, op TEXT, signature TEXT, target TEXT,
          previous TEXT, desired TEXT, state TEXT, created INTEGER);
        CREATE INDEX IF NOT EXISTS actions_target ON control_actions(tid,target,created);
        CREATE TABLE IF NOT EXISTS model_preferences(
          tid TEXT PRIMARY KEY, model TEXT, effort TEXT, speed TEXT, verified INTEGER);
        """)
    def guard(self,tid,auth,cwd=None):
        require(auth(),'DENIED')
        row=self.d.allowed(guid(tid))
        if cwd is not None:require(row['cwd']==cwd,'WORKSPACE')
        return row['cwd']
    def check(self,tid,auth):
        cwd=self.guard(tid,auth)
        data=self.d._rpc('thread/read',threadId=tid,includeTurns=False)['thread']
        require(data.get('id')==tid and data.get('cwd')==cwd and not any(data.get(k) for k in
             ('parentThreadId','ephemeral','archived','attachedToThreadId')) and data.get('canAcceptDirectInput') is not False,'DENIED')
        self.guard(tid,auth,cwd)
        return data
    def invalidate(self,tid):
        self.d.cache.clear()
        self.d.inbox.marks.pop(tid,None);self.d.inbox.due[tid]=0;self.d.inbox.last=0
        self.d.delivery.changes.set()
    def previous(self,tid,owner,op,data):
        key=guid(data['request'])
        r=self.db.execute('SELECT * FROM control_actions WHERE request=?',(key,)).fetchone()
        if r:
            require((r['tid'],r['owner'],r['op'],r['signature'])==(tid,owner,op,digest(data)),'CONFLICT')
            require(r['state']=='ok','CONTROL_CHECK')
            return True
        return False
    def log(self,tid,owner,op,data,target,before,after):
        with self.db:self.db.execute('INSERT INTO control_actions VALUES(?,?,?,?,?,?,?,?,?,?)',
             (data['request'],tid,owner,op,digest(data),target,before,after,'checking',seconds()))
    def complete(self,data):
        with self.db:self.db.execute("UPDATE control_actions SET state='ok' WHERE request=?",(data['request'],))
    def rows(self,tid,auth):
        result=[];seen=set();params=dict(threadId=tid,limit=50)
        for _ in range(100):
            self.guard(tid,auth)
            page=self.d._rpc('thread/queue/list',**params)
            result.extend(page['data'])
            nxt=page.get('nextCursor')
            if not nxt:
                require(len(set(x['id'] for x in result))==len(result),'QUEUE_CHANGED')
                return result
            require(nxt not in seen,'QUEUE_CHANGED')
            seen.add(nxt);params['cursor']=nxt
        raise BridgeFault('LONG_QUEUE')
    @staticmethod
    def revision(rows):
        return digest([[r['id'],r.get('clientUserMessageId'),r.get('input')] for r in rows])
    def shape(self,tid,row,owner=None,budget=None):
        mid=row.get('clientUserMessageId')
        bridge=self.db.execute("SELECT ack FROM deliveries WHERE mid=? AND thread=?",(mid,tid)).fetchone()
        parts=row.get('input') or []
        fields=[p for p in parts if p.get('type')=='text']
        label='\n'.join(f.get('text','') for f in fields)
        editable=len(fields)==1 and not fields[0].get('text_elements') and not fields[0].get('textElements')
        tail=''
        meta=[]
        if bridge:
            viewer=owner if bridge[0] in (None,row['id']) else None
            meta=self.d.uploads.describe(tid,mid,queue=(viewer,parts),budget=budget)
            if MARK in label and meta:
                label,_,end=label.rpartition(MARK);tail=MARK+end
        # Native file inputs are kept verbatim on Windows, never accepted from an HTTP client.
        return dict(id=row['id'],text=label,editable=bool(editable and len(label)<=16000),
                    attachments=meta,other=len(parts)-len(fields),origin='bridge' if bridge else 'desktop'),tail
    def edit_receipt(self,tid,owner,request,rows):
        # A lost acknowledgement must only trigger a read, never a second write.
        rec=self.db.execute("SELECT * FROM control_actions WHERE request=?",(guid(request),)).fetchone()
        if not rec:return dict(state='missing')
        require((rec['tid'],rec['owner'],rec['op'])==(tid,owner,'edit'),'DENIED')
        row=next((r for r in rows if r['id']==rec['target']),None)
        if row is None:
            state='confirmed_left' if rec['state']=='ok' else 'left'
        elif rec['desired']==digest([row.get('clientUserMessageId'),row['input']]):
            state='confirmed' if rec['state']=='ok' else 'matched'
        elif rec['state']=='ok':
            state='superseded'
        else:
            state='unconfirmed'
        return dict(state=state,item=rec['target'])

    def queue_view(self,tid,auth,owner=None,request=None):
        with self.d.serial:
            self.check(tid,auth)
            rows=self.rows(tid,auth)
            # Bound the inline payload; load overflow only when visible.
            budget=[320*1024]
            result=dict(revision=self.revision(rows),
                        items=[self.shape(tid,r,owner,budget)[0] for r in rows])
            if request is not None:result['receipt']=self.edit_receipt(tid,owner,request,rows)
            return result

    def queue_image(self,data,owner,auth):
        tid=guid(data['id']);fid=guid(data['attachment'])
        require(owner and data['mode'] in ('view','thumb'))
        def current():
            self.check(tid,auth)
            rows=self.rows(tid,auth)
            require(data['revision']==self.revision(rows),'QUEUE_CHANGED')
            row=next((r for r in rows if r['id']==data['queueItem']),None)
            require(row is not None,'QUEUE_CHANGED')
            mid=guid(row.get('clientUserMessageId'))
            require(self.db.execute('SELECT 1 FROM deliveries WHERE thread=? AND mid=? AND (ack=? OR ack IS NULL)',
                                    (tid,mid,row['id'])).fetchone(),'DENIED')
            return mid,row['input']
        with self.d.serial:
            mid,parts=current()
        preview=self.d.uploads.queue_preview(tid,mid,owner,parts,fid,data['mode'])
        with self.d.serial:
            require(current()[0]==mid,'QUEUE_CHANGED')
        return preview

    def update_watches(self,tid,rows):
        with self.db:
            for pos,row in enumerate(rows,1):
                self.db.execute("""UPDATE mobile_watch SET queue_pos=?,first_head=CASE WHEN queue_pos=? THEN first_head ELSE 0 END,
                    next_at=? WHERE mid IN (SELECT mid FROM deliveries WHERE thread=? AND ack=? AND stage='queued')""",
                    (pos,pos,seconds()+1,tid,row['id']))
        self.d.inbox.pending[tid]=[dict(id=x['id'],clientUserMessageId=x.get('clientUserMessageId')) for x in rows]
    def queue_change(self,tid,owner,data,auth):
        with self.d.serial:
            meta=self.check(tid,auth);action=data['op']
            allowed={'edit':{'item','text'},'withdraw':{'item'},'reorder':{'order'}}
            require(isinstance(action,str) and action in allowed and set(data)=={'id','op','request','revision'}|allowed[action])
            if self.previous(tid,owner,action,data):return dict(ok=True,duplicate=True)
            rows=self.rows(tid,auth);keys=[r['id'] for r in rows]
            require(self.revision(rows)==data['revision'],'QUEUE_CHANGED')
            target=data.get('item','');params=dict(threadId=tid)
            if action=='reorder':
                order=data['order']
                require(isinstance(order,list) and all(isinstance(v,str) for v in order)
                   and len(order)==len(keys)>1 and set(order)==set(keys),'QUEUE_CHANGED')
                params['queuedSubmissionIds']=order
                expected=digest(order);method='reorder'
            else:
                require(target in keys,'QUEUE_CHANGED')
                source=rows[keys.index(target)]
                params['queuedSubmissionId']=target
                if action=='edit':
                    card,suffix=self.shape(tid,source)
                    require(card['editable'],'RICH_INPUT')
                    text=plain(data['text'])
                    params['input']=[dict(p,text=text+suffix) if p['type']=='text' else p for p in source['input']]
                    expected=digest([source.get('clientUserMessageId'),params['input']]);method='update'
                else:expected='deleted';method='delete'
            self.guard(tid,auth,meta['cwd'])
            self.log(tid,owner,action,data,target,data['revision'],expected)
            try:
                result=self.d._rpc('thread/queue/'+method,**params)
                if action=='withdraw':
                    require(result.get('deleted') is True,'QUEUE_CHANGED')
                    mid=source.get('clientUserMessageId')
                    with self.db:
                        changed=self.db.execute("""UPDATE deliveries SET stage='withdrawn' WHERE thread=? AND mid=?
                            AND (ack=? OR ack IS NULL) AND stage IN ('unknown','queued','sending')""",(tid,mid,target)).rowcount
                        if changed:self.d.delivery._put(mid,'withdrawn',0,queue_pos=0,ended=seconds(),reason='by_user')
                self.guard(tid,auth,meta['cwd'])
                latest=self.rows(tid,auth);actual=[x['id'] for x in latest]
                if action=='reorder':require(actual==order,'QUEUE_CHANGED')
                elif action=='edit':
                    item=next((r for r in latest if r['id']==target),None)
                    require(item and item.get('clientUserMessageId')==source.get('clientUserMessageId')
                        and digest([item.get('clientUserMessageId'),item['input']])==expected,'CONTROL_CHECK')
                else:require(target not in actual,'CONTROL_CHECK')
                self.complete(data);self.update_watches(tid,latest)
                return dict(ok=True,revision=self.revision(latest))
            except BridgeFault as e:
                if str(e) in ('DENIED','QUEUE_CHANGED','WORKSPACE'):raise
                raise BridgeFault('CONTROL_CHECK') from None
            finally:self.invalidate(tid)
    def model_list(self,force=False):
        with self.catalog_lock:
            if not force and self.catalog and time.monotonic()<self.until:return self.catalog
            models=[];params={'includeHidden':False,'limit':100}
            for _ in range(10):
                page=self.d._rpc('model/list',**params)
                for item in page['data']:
                    if item.get('hidden') or not item.get('model'):continue
                    tiers=[dict(id=v['id'],name=v['name']) for v in item.get('serviceTiers',[])
                           if v.get('id') and v.get('name') and v['id']!='default']
                    models.append(dict(id=item['model'],name=item.get('displayName') or item['model'],
                       efforts=[x['reasoningEffort'] for x in item.get('supportedReasoningEfforts',[])],
                       defaultEffort=item.get('defaultReasoningEffort'),tiers=tiers,default=bool(item.get('isDefault')),
                       inputs=item.get('inputModalities',[])))
                if not page.get('nextCursor'):break
                params['cursor']=page['nextCursor']
            require(models,'NO_MODELS')
            self.catalog=models;self.until=time.monotonic()+300
            return models
    def current(self,meta):
        rec=self.db.execute('SELECT * FROM model_preferences WHERE tid=?',(meta['id'],)).fetchone()
        model=meta.get('model');effort=meta.get('reasoningEffort')
        if rec and (rec['model'],rec['effort'])==(model,effort):
            return dict(model=model,effort=effort,speed=rec['speed'],verified=rec['verified'])
        return dict(model=model,effort=effort,speed=None,verified=0)
    def busy(self,tid,rpc):
        q=rpc('thread/queue/list',threadId=tid,limit=1)
        if q.get('data') or q.get('nextCursor'):return True
        t=rpc('thread/turns/list',threadId=tid,sortDirection='desc',limit=1,itemsView='notLoaded',deferImages=True)['data']
        if t and active(t[0]):return True
        return bool(self.db.execute("SELECT 1 FROM deliveries WHERE thread=? AND stage IN ('queued','unknown','sending')",(tid,)).fetchone())
    def options(self,tid,auth,refresh=False):
        with self.d.serial:
            meta=self.check(tid,auth);choices=self.model_list(refresh)
            return dict(models=choices,current=self.current(meta),busy=self.busy(tid,self.d._rpc))
    def settings(self,tid,owner,data,auth):
        require(set(data)=={'id','request','model','effort','speed','expected'})
        with self.d.serial:
            meta=self.check(tid,auth)
            if self.previous(tid,owner,'settings',data):return dict(ok=True,current=self.current(meta))
            require(data['expected']==self.current(meta),'MODEL_CHANGED')
            m=next((m for m in self.model_list() if m['id']==data['model']),None)
            require(m and data['effort'] in m['efforts'] and data['speed'] in ['default',*[v['id'] for v in m['tiers']]],'NO_MODELS')
            desired=(data['model'],data['effort'],data['speed'])
            require(not self.busy(tid,self.d._rpc),'NOT_IDLE')
            require(not self.d._rpc('thread/goal/get',threadId=tid).get('goal'),'GOAL')
            def access(apply):
                # A short-lived connection must own the idle writer. Never steal an existing one.
                peer=self.d.factory()
                rpc=lambda method,**kw:peer.rpc(method,kw)
                acquired=False
                try:
                    self.guard(tid,auth,meta['cwd'])
                    require(not self.busy(tid,rpc),'NOT_IDLE')
                    try:r=rpc('thread/resume',threadId=tid,excludeTurns=True)
                    except BridgeFault as e:
                        if str(e)=='REJECTED' and apply:raise BridgeFault('WRITER') from None
                        raise
                    acquired=True
                    t=r['thread']
                    require(t['id']==tid and t['cwd']==meta['cwd'],'WORKSPACE')
                    if not apply:return r.get('model'),r.get('reasoningEffort'),r.get('serviceTier') or 'default'
                    require(not self.busy(tid,rpc) and not rpc('thread/goal/get',threadId=tid).get('goal'),'NOT_IDLE')
                    if meta.get('model'):require(meta['model']==r.get('model'),'MODEL_CHANGED')
                    if meta.get('reasoningEffort'):require(meta['reasoningEffort']==r.get('reasoningEffort'),'MODEL_CHANGED')
                    self.guard(tid,auth,meta['cwd'])
                    self.log(tid,owner,'settings',data,'model',digest(data['expected']),digest(desired))
                    rpc('thread/settings/update',threadId=tid,model=desired[0],effort=desired[1],serviceTier=desired[2])
                finally:
                    if acquired:
                        try:rpc('thread/unsubscribe',threadId=tid)
                        except Exception:pass
                    peer.close()
            try:
                access(True)
                actual=access(False)
                require(actual==desired,'MODEL_CHECK')
                with self.db:self.db.execute('INSERT OR REPLACE INTO model_preferences VALUES(?,?,?,?,?)',(tid,*actual,seconds()))
                self.complete(data)
                return dict(ok=True,current=dict(model=actual[0],effort=actual[1],speed=actual[2],verified=seconds()))
            except BridgeFault as err:
                if str(err) in ('NOT_IDLE','WRITER','DENIED','MODEL_CHANGED','WORKSPACE'):raise
                raise BridgeFault('MODEL_CHECK') from None
            finally:self.invalidate(tid)
    def latest(self,tid):
        rows=self.d._rpc('thread/turns/list',threadId=tid,sortDirection='desc',limit=1,
                         itemsView='notLoaded',deferImages=True)['data']
        return rows[0] if rows else None
    def can_control(self,meta,turn):
        if not turn or not active(turn) or (meta.get('status') or {}).get('type')!='active':return False
        return meta['id'] in self.d._rpc('thread/loaded/list')['data']
    def state(self,tid,auth):
        with self.d.serial:
            meta=self.check(tid,auth);turn=self.latest(tid)
            return dict(live=self.can_control(meta,turn),current=self.current(meta),turn=turn['id'] if turn and active(turn) else None)
    def live(self,tid,owner,data,auth):
        op=data['op'];turn=guid(data['turn'])
        require(op in ('steer','stop') and set(data)==({'op','request','id','turn'}|({'text'} if op=='steer' else set())))
        with self.d.serial:
            meta=self.check(tid,auth)
            if self.previous(tid,owner,op,data):return dict(ok=True,duplicate=True)
            latest=self.latest(tid)
            require(latest and latest['id']==turn and active(latest),'TURN_ENDED')
            require(self.can_control(meta,latest),'OTHER_OWNER')
            if op=='steer':plain(data['text'])
            self.guard(tid,auth,meta['cwd'])
            self.log(tid,owner,op,data,turn,'active',op)
            try:
                if op=='steer':
                    res=self.d._rpc('turn/steer',threadId=tid,expectedTurnId=turn,clientUserMessageId=data['request'],
                                      input=[dict(type='text',text=data['text'],text_elements=[])])
                    require(res.get('turnId')==turn,'CONTROL_CHECK')
                else:self.d._rpc('turn/interrupt',threadId=tid,turnId=turn)
                self.complete(data)
                return dict(ok=True)
            except BridgeFault:raise BridgeFault('CONTROL_CHECK') from None
            finally:self.invalidate(tid)
    def confirm_stop(self,tid,request,owner):
        rec=self.db.execute("SELECT target FROM control_actions WHERE tid=? AND owner=? AND request=? AND op='stop' AND state='ok'",
                          (tid,owner,guid(request))).fetchone()
        latest=self.latest(tid)
        require(rec and latest and latest['id']==rec[0] and latest.get('completedAt') and latest.get('status')=='interrupted'
                and not self.busy(tid,self.d._rpc),'STOP_UNCONFIRMED')
    def dispatch(self,route,data,owner,auth):
        tid=guid(data.get('id'))
        require(auth() and owner,'DENIED')
        if route=='api/queue' and set(data) in ({'id'},{'id','editReceipt'}):
            return self.queue_view(tid,auth,owner,data.get('editReceipt'))
        if route=='api/queue/change' and 'op' in data and 'request' in data:return self.queue_change(tid,owner,data,auth)
        if route=='api/options' and set(data)<={'id','refresh'}:return self.options(tid,auth,data.get('refresh') is True)
        if route=='api/options/set':return self.settings(tid,owner,data,auth)
        if route=='api/control' and set(data)=={'id'}:return self.state(tid,auth)
        if route=='api/control/change' and {'op','turn','request'}.issubset(data):return self.live(tid,owner,data,auth)
        raise BridgeFault('INVALID')
