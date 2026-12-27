"""Reply order is derived state, never a write to the shared selection or its revision."""
import time,threading
from private_store import read,write,sha,stamp
from native_bridge import BridgeFault
from question_codec import is_async
from library import snapshot,SOURCES,clean_title,main_thread

def final_stamp(turn):
    if turn.get('status')!='completed':return None
    items=turn.get('items') or []
    msgs=[a for a in items if a.get('type')=='agentMessage' and not is_async(a) and (a.get('text') or '').strip()]
    final=next((a for a in reversed(msgs) if a.get('phase')=='final_answer'),None)
    if not final and msgs and not msgs[-1].get('phase'):final=msgs[-1]
    if not final:
        final=next((i for i in reversed(items) if i.get('type')=='imageGeneration'
           and i.get('status') in ('completed','success','succeeded') and not i.get('failure')),None)
    if final is None:return None
    ms=int(final.get('completedAtMs') or float(turn.get('completedAt') or 0)*1000)
    if ms<=0:return None
    return (ms,sha(str(turn.get('id'))+'|'+str(final.get('id'))+'|'+str(ms))[:24])

def phase(row):
    if not row:return 'empty'
    state=row.get('status')
    if not row.get('completedAt') and state in ('inProgress','interrupted'):return 'running'
    return {'completed':'done','failed':'failed','interrupted':'stopped','inProgress':'running'}.get(state,'unknown')

class Inbox:
    def __init__(self,desk):
        self.desk=desk
        self.lock=threading.RLock()
        self.values={};self.pending={};self.names={};self.flags={};self.marks={};self.due={};self.last=0;self.rev='';self.stale=False
        self.readers=read('reply-receipts.dat',{})
    def observe(self,tid,rows,queued):
        q=getattr(self.desk,'questions',None)
        if q:q.observe(tid,rows)
        with self.lock:
            current=self.values.get(tid,{})
            final=next((c for row in rows if (c:=final_stamp(row))),None)
            if final is None:final=(current.get('replyMs',0),current.get('replyKey',''))
            latest=rows[0] if rows else {}
            task=phase(latest)
            if task=='running' and any(x in ('waitingOnApproval','waitingOnUserInput') for x in self.flags.get(tid,())):task='attention'
            self.values[tid]=dict(replyMs=final[0],replyKey=final[1],
                   task=task,queued=bool(queued),eventKey=sha(str(latest.get('id','')))[:20])
            if q:self.values[tid].update(q.summary(tid))
            return dict(self.values[tid])
    def sent(self,tid):
        with self.lock:
            self.marks.pop(tid,None);self.due[tid]=0;self.last=0
            if tid in self.values:self.values[tid]['queued']=True
    def refresh(self,sel):
        # The transport has a single request stream. Bound and cache metadata work.
        ids=[r['id'] for r in sel['threads']]
        now=time.monotonic()
        with self.desk.serial:
            tracker=getattr(self.desk,'questions',None)
            if tracker:tracker.prune(set(ids))
            if self.rev==sel['version'] and now-self.last<6:return
            with self.lock:
                for tid in set(self.values)-set(ids):
                    self.pending.pop(tid,None);self.flags.pop(tid,None);self.values.pop(tid,None);self.marks.pop(tid,None);self.due.pop(tid,None)
            known={}
            for pos in range(0,len(ids),100):
                args=dict(archived=False,currentAccountOnly=True,sourceKinds=SOURCES,useStateDbOnly=True,
                          limit=100,includedThreadIds=ids[pos:pos+100])
                page=self.desk._rpc('thread/list',**args)
                for r in page.get('data',[]):known[r['id']]=r
            grants=read('threads.dat',[])
            with self.lock:
                self.names={g['id']:clean_title(known[g['id']]) for g in grants if g['id'] in known and known[g['id']].get('name')
                        and main_thread(known[g['id']]) and known[g['id']].get('cwd')==g.get('cwd')}
            for tid in ids:
                if getattr(getattr(self.desk,'tasks',None),'stop',None) and self.desk.tasks.stop.is_set():return
                if str(stamp('threads.dat'))!=sel['version']:return
                row=known.get(tid,{})
                if (not row and not any(g['id']==tid and g.get('createdHere') for g in grants)) or (row and not main_thread(row)):
                    self.values.pop(tid,None);self.marks.pop(tid,None)
                    continue
                status=row.get('status') or {}
                if not isinstance(status,dict):status={}
                flags=status.get('activeFlags') or []
                self.flags[tid]=flags
                changed=(row.get('updatedAt'),row.get('recencyAt'),status.get('type'),str(flags))
                if tid in self.values and self.marks.get(tid)==changed and self.due.get(tid,0)>now and not (tracker and tracker.due(tid)):continue
                unresolved=self.desk.tasks.unresolved(tid) if hasattr(self.desk,'tasks') else set()
                limit=4;rows=[];cursor=None
                for _ in range(6):
                    args=dict(threadId=tid,sortDirection='desc',itemsView='summary',deferImages=True,limit=limit)
                    if cursor:args['cursor']=cursor
                    result=self.desk._rpc('thread/turns/list',**args)
                    rows.extend(result.get('data',[]))
                    cursor=result.get('nextCursor')
                    unresolved.difference_update(x.get('id') for x in result.get('data',[]))
                    if not cursor or (not unresolved and any(final_stamp(r) for r in rows)):break
                    limit=12
                pending=self.desk._rpc('thread/queue/list',threadId=tid,limit=50).get('data',[])
                self.pending[tid]=[dict(id=x.get('id'),clientUserMessageId=x.get('clientUserMessageId')) for x in pending]
                if str(stamp('threads.dat'))!=sel['version']:return
                if hasattr(self.desk,'tasks'):self.desk.tasks.record(tid,rows,flags)
                val=self.observe(tid,rows,pending)
                if 'waitingOnApproval' in flags or 'waitingOnUserInput' in flags:
                    self.values[tid]['task']='attention'
                self.marks[tid]=changed
                age=time.time()-((rows[0].get('startedAt') if rows else None) or time.time())
                self.due[tid]=now+(8 if pending else (14 if age<600 else 29) if val['task'] in ('running','attention') or unresolved else 300)
            self.last=time.monotonic();self.rev=sel['version'];self.stale=False
    def view(self,reader):
        sel=snapshot()
        try:self.refresh(sel)
        except (BridgeFault,OSError,KeyError,TimeoutError):
            self.last=time.monotonic();self.rev=sel['version']
            self.stale=True
        if self.stale:sel['stale']=True
        if sel['version']!=str(stamp('threads.dat')):sel=snapshot()
        reports={};questionStates={}
        if hasattr(self.desk,'delivery'):
            with self.desk.serial:
                for row in sel['threads']:
                    if hasattr(self.desk,'questions'):questionStates[row['id']]=self.desk.questions.summary(row['id'])
                    report=self.desk.delivery.report(row['id'])
                    if report:reports[row['id']]=report
        with self.lock:
            seen=self.readers.setdefault(reader,{})
            dirty=False
            # Merge prior per-route records once without changing any pairing or authentication.
            if reader.startswith('phone-') and not seen:
                old=[self.readers[k] for k,d in read('devices.dat',{}).items()
                    if k in self.readers and d.get('androidId') and reader=='phone-'+sha(d['androidId'])]
                for tid,val in self.values.items():
                    prior=[x[tid] for x in old if tid in x]
                    if prior:seen[tid]=val['replyKey'] if val['replyKey'] in prior else prior[0];dirty=True
            for row in sel['threads']:
                tid=row['id']
                if tid in self.names:row['title']=self.names[tid]
                row.update(self.values.get(tid,dict(replyMs=0,replyKey='',task='unknown',queued=False)))
                row.update(questionStates.get(tid,{}))
                delivery=reports.get(tid,{})
                problem=row['task'] if row['task'] in ('failed','stopped','attention') else ''
                if delivery.get('phase') in ('slow','uncertain','revoked','open_error','offline','rejected'):
                    if delivery.get('phase')!='rejected' or delivery['created']>=row['replyMs']//1000:
                        problem=delivery['phase']
                        row['eventKey']=sha(delivery['mid'])[:20]
                if delivery.get('stage')=='queued':row['queued']=True
                row['problem']=problem
                if problem:row['waitSec']=delivery.get('seconds',0)
                if tid in self.values and tid not in seen:
                    seen[tid]=row['replyKey'];dirty=True
                row['unread']=bool(row['replyKey'] and tid in seen and seen[tid]!=row['replyKey'])
            if dirty:self.save_readers()
            sel['threads'].sort(key=lambda r:-r['replyMs'])
            sel['activity']=sha(str([(r['id'],r['title'],r['replyKey'],r['task'],r['queued'],r['unread'],r['problem'],r.get('eventKey'),r.get('questionEvent'),r.get('questionCount'),r.get('questionStale')) for r in sel['threads']]))[:16]
        return sel
    def save_readers(self):
        if len(self.readers)>24:
            valid=read('devices.dat',{})
            groups={'phone-'+sha(v['androidId']) for v in valid.values() if v.get('androidId')}
            self.readers={k:v for k,v in self.readers.items() if k in valid or k in groups}
        write('reply-receipts.dat',self.readers)
    def seen(self,reader,tid,key):
        self.desk.allowed(tid)
        with self.lock:
            val=self.values.get(tid,{})
            if not key or key!=val.get('replyKey'):return False
            seen=self.readers.setdefault(reader,{})
            if seen.get(tid)!=key:
                seen[tid]=key;self.save_readers()
            return True
