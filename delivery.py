"""Reconcile native submission IDs against the queue and persisted user turns.

This module can activate a desktop conversation, but has no submit, resume,
reorder, approval or delete operation. Only the initial enqueue writes to Codex.
"""
import os,threading,time,uuid
from private_store import stamp,sha
from native_bridge import BridgeFault,guid

FIRST=6
SECOND=19
WARN=34
LOST=35
RETRY=12
MAX_WAKES=2
MAX_WATCH=24*3600
TERMINAL={'done','failed','stopped','rejected','checked','revoked','withdrawn'}
def now():return int(time.time())
def active(row):
    return row is not None and (row.get('status')=='inProgress' or
              row.get('status')=='interrupted' and not row.get('completedAt'))
def status(turn):
    if active(turn):return 'running'
    return {'completed':'done','failed':'failed','interrupted':'stopped'}.get(turn.get('status'),'received')

def open_thread(tid):
    os.startfile('codex://threads/'+guid(tid))

class Delivery:
    def __init__(self,desk,spawn=False):
        self.desk=desk
        self.db=desk.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS mobile_watch(
          mid TEXT PRIMARY KEY, phase TEXT NOT NULL, next_at INTEGER NOT NULL,
          first_head INTEGER DEFAULT 0, missing INTEGER DEFAULT 0, wakes INTEGER DEFAULT 0,
          last_wake INTEGER DEFAULT 0, first_seen INTEGER DEFAULT 0, started INTEGER DEFAULT 0,
          ended INTEGER DEFAULT 0, queue_pos INTEGER DEFAULT 0,
          login TEXT NOT NULL, revocation TEXT NOT NULL, folder TEXT NOT NULL,
          reason TEXT DEFAULT '', probed INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS watch_due ON mobile_watch(next_at);
        CREATE INDEX IF NOT EXISTS delivery_by_thread ON deliveries(thread,created);
        """)
        self.db.commit()
        self.stop_event=threading.Event()
        self.changes=threading.Event()
        self.worker=None
        self.last_launch={}
        if spawn:
            self.worker=threading.Thread(target=self.loop,daemon=True,name='Mobile delivery confirmations')
            self.worker.start()
    def stop(self):
        self.stop_event.set();self.changes.set()
        if self.worker:self.worker.join(timeout=27)
    def register(self,mid,cwd):
        # Called in the same transaction as the "sending" row, before the single queue write.
        self.db.execute("""INSERT INTO mobile_watch(mid,phase,next_at,login,revocation,folder)
                           VALUES(?,?,?,?,?,?)""",(mid,'submitting',now()+2,str(stamp('login.dat')),
                           str(stamp('revoked.dat')),sha(cwd)))
    def accepted(self,mid,stage):
        phase={'unknown':'checking','rejected':'rejected','queued':'waiting'}.get(stage,'checking')
        self.db.execute("UPDATE mobile_watch SET phase=?,next_at=? WHERE mid=?",
                        (phase,0 if phase=='rejected' else now()+2,mid))
        self.changes.set()
    def _one(self,mid):
        return self.db.execute('''SELECT d.*,w.* FROM deliveries d JOIN mobile_watch w ON d.mid=w.mid
                               WHERE d.mid=?''',(mid,)).fetchone()
    def _put(self,mid,phase,delay=0,**fields):
        fields.update(phase=phase,next_at=now()+delay if delay else 0,probed=now())
        self.db.execute('UPDATE mobile_watch SET '+','.join(k+'=?' for k in fields)+' WHERE mid=?',
                        [*fields.values(),mid])
    def _live(self,rec):
        if rec['login']!=str(stamp('login.dat')) or rec['revocation']!=str(stamp('revoked.dat')):return False
        try:return sha(self.desk.allowed(rec['thread'])['cwd'])==rec['folder']
        except BridgeFault:return False
    def _matched(self,rec,turn):
        if rec['phase'] in TERMINAL:return
        phase=status(turn);mid=rec['mid']
        if rec['stage']!='delivered':
            self.db.execute("UPDATE deliveries SET stage='delivered' WHERE mid=?",(mid,))
        start=int(turn.get('startedAt') or 0)
        end=int(turn.get('completedAt') or 0)
        if (rec['phase'],rec['started'],rec['ended'])==(phase,start,end):return
        self._put(mid,phase,0,started=start,ended=end,queue_pos=0,
                  missing=0,reason='',first_seen=rec['first_seen'] or now())
    @staticmethod
    def match_turns(turns):
        return {x.get('clientId'):t for t in turns for x in t.get('items',[])
                if x.get('type')=='userMessage' and x.get('clientId')}
    @staticmethod
    def queue_position(rec,queue):
        for pos,item in enumerate(queue,1):
            if item.get('clientUserMessageId')==rec['mid'] and (not rec['ack'] or item.get('id')==rec['ack']):
                return pos
        return 0
    def reconcile_visible(self,tid,turns,queue):
        # No OS side effects while a user is viewing a conversation.
        matched=self.match_turns(turns)
        for mid,turn in matched.items():
            rec=self._one(mid)
            if rec and rec['thread']==tid and rec['phase'] not in TERMINAL:
                self._matched(rec,turn)
            elif not rec:
                self.db.execute("UPDATE deliveries SET stage='delivered' WHERE mid=? AND thread=? AND stage IN ('queued','unknown')",(mid,tid))
        self.db.commit()
    def _report(self,rec):
        if not rec:return None
        fields=('mid','created','stage','phase','probed','wakes','last_wake','started','ended','first_seen','queue_pos','reason')
        result={k:rec[k] for k in fields}
        if result['stage']=='checked':result['phase']='checked'
        result['seconds']=max(0,(rec['started'] or rec['first_seen'] or now())-rec['created'])
        result['canWake']=bool(rec['stage']=='queued' and rec['queue_pos']==1 and rec['phase'] in ('slow','open_error','waiting','activating')
                  and rec['first_head'] and now()-rec['first_head']>=FIRST and now()-rec['last_wake']>=RETRY)
        return result
    def report(self,tid,mid=None):
        if mid is not None:
            rec=self._one(guid(mid))
            if not rec or rec['thread']!=tid:raise BridgeFault('DENIED')
        else:
            # An earlier unresolved message must not be hidden by a later submission.
            rec=self.db.execute('''SELECT d.*,w.* FROM deliveries d JOIN mobile_watch w ON w.mid=d.mid
                WHERE d.thread=? AND d.stage NOT IN ('checked','withdrawn') ORDER BY
                CASE WHEN d.stage='unknown' THEN 0 WHEN d.stage='queued' THEN 1 ELSE 2 END,
                CASE WHEN d.stage='queued' THEN d.rowid END ASC,d.rowid DESC LIMIT 1''',(tid,)).fetchone()
        return self._report(rec)
    def _inspect(self,tid,rows,manual=None,authorized=None):
        q=self.desk._rpc('thread/queue/list',threadId=tid,limit=50)
        queue=q.get('data') or []
        page=self.desk._rpc('thread/turns/list',threadId=tid,limit=12,sortDirection='desc',itemsView='summary',deferImages=True)
        turns=page.get('data') or []
        matched=self.match_turns(turns)
        if any(r['mid'] not in matched and not self.queue_position(r,queue) for r in rows):
            # Search older history only when a queue item actually disappeared.
            for _ in range(3):
                cursor=page.get('nextCursor')
                if not cursor:break
                page=self.desk._rpc('thread/turns/list',threadId=tid,limit=24,sortDirection='desc',itemsView='summary',deferImages=True,cursor=cursor)
                matched.update(self.match_turns(page.get('data') or []))
                if all(r['mid'] in matched or self.queue_position(r,queue) for r in rows):break
        if authorized and not authorized():raise BridgeFault('DENIED')
        for rec in rows:
            mid=rec['mid']
            if not self._live(rec):
                self._put(mid,'revoked',reason='access_changed');continue
            if mid in matched:
                self._matched(rec,matched[mid]);self.desk.inbox.sent(tid);continue
            pos=self.queue_position(rec,queue)
            if not pos:
                missed=rec['missing'] or now()
                if q.get('nextCursor'):
                    self._put(mid,'behind',20,queue_pos=0,first_head=0,reason='long_queue');continue
                if now()-missed>=LOST:
                    self.db.execute("UPDATE deliveries SET stage='unknown' WHERE mid=? AND stage!='delivered'",(mid,))
                    self._put(mid,'uncertain',45,missing=missed,queue_pos=0,first_head=0,reason='missing_receipt')
                else:
                    self._put(mid,'checking',4,missing=missed,queue_pos=0,first_head=0,reason='')
                continue
            item=queue[pos-1]
            if not rec['ack'] and item.get('id'):
                self.db.execute("UPDATE deliveries SET stage='queued',ack=? WHERE mid=?",(item['id'],mid))
            if pos>1 or (turns and active(turns[0])):
                self._put(mid,'behind' if pos>1 else 'busy',8 if now()-rec['created']<90 else 18,
                          queue_pos=pos,first_head=0,missing=0,reason='')
                continue
            head=rec['first_head'] or now()
            # When this is the first check and nothing precedes it, count the initial grace period.
            if not rec['probed'] and now()-rec['created']<FIRST:head=rec['created']
            wait=now()-head
            n=rec['wakes']
            motion='slow' if wait>=WARN else ('activating' if n else 'waiting')
            if rec['reason']=='open_failed':motion='open_error'
            due=(n==0 and wait>=FIRST) or (n==1 and wait>=SECOND)
            explicit=manual==mid and wait>=FIRST
            to_open=(due or explicit) and now()-rec['last_wake']>=RETRY
            if to_open and not self.stop_event.is_set():
                # No queue/start, resume, queue/add or other mutation. Never activate a different head.
                latest=self.desk._rpc('thread/queue/list',threadId=tid,limit=1).get('data') or []
                if self.queue_position(rec,latest)!=1:
                    self._put(mid,'checking',2,first_head=0,queue_pos=0);continue
                if not self._live(rec) or (authorized and not authorized()):
                    self._put(mid,'revoked',reason='access_changed');continue
                self._put(mid,'activating',3,first_head=head,wakes=n+1,last_wake=now(),
                          queue_pos=1,missing=0,reason='')
                # Commit the attempt before dispatch, including across service restarts.
                self.db.commit()
                try:open_thread(tid)
                except Exception:
                    self._put(mid,'open_error',5,reason='open_failed')
            else:
                delay=3 if wait<WARN else (15 if wait<240 else 45)
                self._put(mid,motion,delay,first_head=head,queue_pos=1,missing=0)
    def check(self,tid,manual=None,authorized=None,only=None):
        with self.desk.serial:
            records=self.db.execute("""SELECT d.*,w.* FROM deliveries d JOIN mobile_watch w ON d.mid=w.mid
                WHERE d.thread=? AND d.stage IN ('queued','unknown','sending') AND w.phase!='revoked'
                ORDER BY d.rowid""",(tid,)).fetchall()
            if only:records=[r for r in records if r['mid']==only]
            rows=[]
            for r in records:
                if not self._live(r):self._put(r['mid'],'revoked',reason='access_changed')
                elif now()-r['created']>=MAX_WATCH and not only:
                    self._put(r['mid'],'slow',reason='expired_watch')
                else:rows.append(r)
            try:
                if rows:self._inspect(tid,rows,manual,authorized)
            except Exception as exc:
                for r in rows:
                    if (cur:=self._one(r['mid'])) and cur['stage']!='delivered':
                        self._put(r['mid'],'offline',10 if now()-r['created']<90 else 45,
                                  reason='desktop' if str(exc)=='DESKTOP' else 'verify_error')
                if authorized and not authorized():raise BridgeFault('DENIED')
            finally:
                self.db.commit()
                for k in list(self.desk.cache):
                    if k[0]==tid:self.desk.cache.pop(k,None)
            return self.report(tid,only)
    def action(self,tid,mid,action,authorized):
        if action not in ('check','wake'):raise BridgeFault('INVALID')
        with self.desk.serial:
            self.desk.allowed(tid)
            if not authorized():raise BridgeFault('DENIED')
            report=self.report(tid,mid)
            if action=='wake' and not report['canWake']:return report
            return self.check(tid,mid if action=='wake' else None,authorized,mid)
    def launch(self,tid,authorized):
        # Explicit, authenticated recovery if the desktop client is not running.
        with self.desk.serial:
            self.desk.allowed(tid)
            if not authorized():raise BridgeFault('DENIED')
            if now()-self.last_launch.get(tid,0)<RETRY:raise BridgeFault('BUSY')
            self.last_launch[tid]=now()
            try:open_thread(tid)
            except OSError:raise BridgeFault('DESKTOP') from None
            self.desk.cache.clear()
            return {'ok':True}
    def loop(self):
        while not self.stop_event.is_set():
            try:
                with self.desk.serial:
                    row=self.db.execute("""SELECT d.thread FROM mobile_watch w JOIN deliveries d ON d.mid=w.mid
                      WHERE w.next_at>0 AND d.stage IN ('queued','unknown','sending') ORDER BY w.next_at LIMIT 1""").fetchone()
                    delay=self.db.execute("""SELECT MIN(w.next_at) FROM mobile_watch w JOIN deliveries d ON d.mid=w.mid
                      WHERE w.next_at>0 AND d.stage IN ('queued','unknown','sending')""").fetchone()[0] if row else None
                if row and delay<=now():
                    self.check(row[0]);continue
                self.changes.wait(min(30,max(.25,delay-now())) if delay else 60)
                self.changes.clear()
            except Exception:
                self.stop_event.wait(4)
