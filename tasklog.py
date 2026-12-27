"""Persistent receipts and execution times. No message contents, prompts or file names."""
import json,threading,time
from native_bridge import guid,BridgeFault
from private_store import sha,stamp
from delivery import status
from library import snapshot

FINAL=('done','stopped','failed')

def content_key(text,items):
    if not isinstance(text,str) or not text.strip() or len(text)>16000 or '\0' in text:raise BridgeFault('INVALID')
    if not isinstance(items,list):raise BridgeFault('INVALID')
    if items:
        from mobile_files import normalized
        items=normalized(items)
    return sha(json.dumps([text,[[i.get(k) for k in ('name','size','type','sha256')] for i in items]],separators=(',',':')))

class Tasks:
    def __init__(self,desk,spawn=False):
        self.desk=desk
        self.db=desk.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS receipts(mid TEXT PRIMARY KEY,tid TEXT,owner TEXT,payload TEXT,files INTEGER,received INTEGER,accepted INTEGER);
        CREATE TABLE IF NOT EXISTS execution(tid TEXT,turn TEXT,mid TEXT,phase TEXT,started INTEGER,ended INTEGER,seen INTEGER,
                    PRIMARY KEY(tid,turn));
        CREATE INDEX IF NOT EXISTS execution_history ON execution(tid,started DESC);
        CREATE INDEX IF NOT EXISTS execution_message ON execution(tid,mid);
        """)
        self.stop=threading.Event()
        self.worker=None
        if spawn:
            self.worker=threading.Thread(target=self.run,daemon=True,name='Selected task status')
            self.worker.start()
    def close(self):
        self.stop.set()
        if self.worker:self.worker.join(timeout=26)
    def run(self):
        while not self.stop.wait(2):
            wait=28
            try:
                sel=snapshot()
                if sel['threads']:
                    inbox=self.desk.inbox
                    inbox.refresh(sel)
                    with inbox.lock:
                        if any(v.get('task') in ('running','attention') or v.get('queued') for v in inbox.values.values()):
                            wait=8
            except Exception:
                self.desk.inbox.stale=True
                wait=13
            if self.stop.wait(wait):break
    def receipt(self,tid,mid,owner,text,files):
        guid(mid)
        if not owner:raise BridgeFault('DENIED')
        key=content_key(text,files)
        rec=self.db.execute('SELECT * FROM receipts WHERE mid=?',(mid,)).fetchone()
        if rec and (rec['tid']!=tid or rec['owner']!=owner):raise BridgeFault('DENIED')
        if rec and rec['payload']!=key:raise BridgeFault('PAYLOAD')
        return rec,key
    def lookup(self,tid,mid,owner,text,files,authorized):
        with self.desk.serial:
            self.desk.allowed(tid)
            if not authorized():raise BridgeFault('DENIED')
            rec,key=self.receipt(tid,mid,owner,text,files)
            old=self.db.execute('SELECT thread,stage FROM deliveries WHERE mid=?',(mid,)).fetchone()
            if old:
                if old['thread']!=tid or not rec:raise BridgeFault('LEGACY')
                return dict(stage=old['stage'],mid=mid,duplicate=True,delivery=self.desk.delivery.report(tid,mid))
            return dict(stage='absent',mid=mid)
    def begin(self,tid,mid,owner,text,files,authorized):
        with self.desk.serial:
            self.desk.allowed(tid)
            if not authorized():raise BridgeFault('DENIED')
            if not files or any(not isinstance(f,dict) or 'sha256' not in f for f in files):raise BridgeFault('INVALID')
            self.receipt(tid,mid,owner,text,files)
            if self.db.execute('SELECT 1 FROM deliveries WHERE mid=?',(mid,)).fetchone():raise BridgeFault('CONFLICT')
            plan=self.desk.uploads.begin(tid,mid,owner,files)
            with self.db:self.reserve(tid,mid,owner,text,files)
            return plan
    def reserve(self,tid,mid,owner,text,files):
        rec,key=self.receipt(tid,mid,owner,text,files)
        if not rec:
            self.db.execute('INSERT INTO receipts VALUES(?,?,?,?,?,?,0)',(mid,tid,owner,key,len(files),int(time.time())))
    def record(self,tid,rows,flags=()):
        attention=('approval' if 'waitingOnApproval' in flags else 'input' if 'waitingOnUserInput' in flags else '')
        for turn in rows:
            key=turn.get('id')
            if not key:continue
            state=status(turn)
            if state=='running' and attention:state=attention
            mid=next((x.get('clientId') for x in turn.get('items',[]) if x.get('type')=='userMessage' and x.get('clientId')),None)
            start=int(turn.get('startedAt') or 0);end=int(turn.get('completedAt') or 0)
            old=self.db.execute('SELECT * FROM execution WHERE tid=? AND turn=?',(tid,key)).fetchone()
            if old:
                mid=old['mid'] or mid;start=start or old['started'];end=end or old['ended']
                if old['phase'] in FINAL:state=old['phase']
                if (mid,state,start,end)==tuple(old[k] for k in ('mid','phase','started','ended')):continue
            self.db.execute('INSERT OR REPLACE INTO execution VALUES(?,?,?,?,?,?,?)',
                (tid,key,mid,state,start,end,int(time.time())))
        self.desk.delivery.reconcile_visible(tid,rows,[])
    def unresolved(self,tid):
        return {x[0] for x in self.db.execute("SELECT turn FROM execution WHERE tid=? AND phase NOT IN ('done','failed','stopped')",(tid,))}
    def history(self,tid,authorized):
        with self.desk.serial:
            self.desk.allowed(tid)
            if not authorized():raise BridgeFault('DENIED')
            result=[];attached=set()
            def add(turn,rec):
                item=dict(turn=turn['turn'],phase=turn['phase'],started=turn['started'],ended=turn['ended'],seen=turn['seen']) if turn else {}
                if rec:
                    item={**self.desk.delivery._report(rec),**item}
                    attached.add(rec['mid'])
                    receipt=self.db.execute('SELECT files,received,accepted FROM receipts WHERE mid=?',(rec['mid'],)).fetchone()
                    if receipt:item.update(dict(receipt))
                result.append(item)
            for turn in self.db.execute('SELECT * FROM execution WHERE tid=? ORDER BY started DESC,seen DESC LIMIT 100',(tid,)):
                rec=self.desk.delivery._one(turn['mid']) if turn['mid'] else None
                add(turn,rec if rec and rec['thread']==tid else None)
            for row in self.db.execute('SELECT d.*,w.* FROM deliveries d JOIN mobile_watch w ON d.mid=w.mid WHERE d.thread=? ORDER BY d.created DESC LIMIT 100',(tid,)):
                if row['mid'] not in attached:add(None,row)
            result.sort(key=lambda x:x.get('started') or x.get('created') or x.get('seen',0),reverse=True)
            pending=self.desk.inbox.pending.get(tid,[])
            known={x.get('mid') for x in result if x.get('mid')}
            ahead=[dict(phase='waiting',queue_pos=k+1,queueKey=sha(str(x.get('id')))[:20])
                   for k,x in enumerate(pending) if not x.get('clientUserMessageId') or x.get('clientUserMessageId') not in known]
            return dict(tasks=(ahead+result)[:100],stale=self.desk.inbox.stale,now=int(time.time()))
