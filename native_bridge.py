"""Local Codex transport for selected local conversations. No shell or arbitrary RPC endpoint."""
import os,subprocess,threading,queue,json,time,sqlite3,uuid,base64
from pathlib import Path
from private_store import read,write,HOME,stamp,sha

class BridgeFault(Exception):pass

def guid(value):
    try:
        if str(uuid.UUID(value))==value:return value
    except (ValueError,TypeError,AttributeError):pass
    raise BridgeFault('INVALID')


def executable():
    import psutil
    for proc in psutil.process_iter(['name','exe']):
        if (proc.info['name'] or '').lower()!='codex.exe':continue
        path=Path(proc.info['exe'] or '')
        if not path.is_absolute():continue
        try:rel=path.resolve().relative_to(Path(os.environ['ProgramFiles'])/'WindowsApps')
        except (ValueError,OSError):continue
        if len(rel.parts)==4 and rel.parts[0].startswith('OpenAI.Codex_') and rel.parts[1:]==('app','resources','codex.exe'):
            return path
    # Fallback for standalone Codex CLI installations.
    import shutil
    cli=shutil.which('codex.exe')
    if cli and Path(cli).resolve().parent!=Path.cwd().resolve():return Path(cli)
    raise BridgeFault('DESKTOP')


class RPC:
    def __init__(self):
        self.bin=executable()
        self.proc=subprocess.Popen([str(self.bin),'app-server','--listen','stdio://'],stdin=subprocess.PIPE,
              stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,cwd=HOME,creationflags=subprocess.CREATE_NO_WINDOW)
        self.replies=queue.Queue()
        self.seq=0
        threading.Thread(target=self.reader,daemon=True).start()
        try:
            self.rpc('initialize',{'clientInfo':{'name':'codex_bridge_mobile','title':'Codex Bridge Mobile','version':'1.7.0'},
                     'capabilities':{'experimentalApi':True}})
            self.send({'method':'initialized'})
        except Exception:
            self.close()
            raise

    def reader(self):
        try:
            for line in self.proc.stdout:
                if len(line)>64000000:break
                d=json.loads(line)
                if 'id' in d and 'method' not in d:self.replies.put(d)
        except Exception:pass
        finally:self.replies.put(None)

    def send(self,data):
        self.proc.stdin.write(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()+b'\n')
        self.proc.stdin.flush()

    def rpc(self,op,params):
        if op not in ('initialize','thread/list','thread/read','thread/turns/list','thread/queue/list','thread/queue/add',
                      'thread/queue/update','thread/queue/delete','thread/queue/reorder','model/list','thread/goal/get',
                      'thread/loaded/list','thread/resume','thread/settings/update','turn/interrupt','turn/steer',
                      'project/list','thread/fork','thread/start','thread/name/set','thread/unsubscribe','thread/images/read','thread/searchOccurrences','thread/items/read','thread/items/list'):
            raise BridgeFault('INVALID')
        self.seq+=1
        self.send(dict(id=self.seq,method=op,params=params))
        try:message=self.replies.get(timeout=22)
        except queue.Empty:raise BridgeFault('TIMEOUT') from None
        if not message or message.get('id')!=self.seq:raise BridgeFault('DESKTOP')
        if 'error' in message:
            if op=='thread/items/list' and message['error'].get('code')==-32601:raise BridgeFault('ITEMS_UNSUPPORTED')
            raise BridgeFault('REJECTED')
        return message['result']

    def close(self):
        try:self.proc.stdin.close();self.proc.wait(timeout=4)
        except Exception:
            if self.proc.poll() is None:self.proc.terminate()


def label(item):
    name=item.get('name') or item.get('title') or ''
    return ' '.join(name.split())[:80] or '未命名对话'

def select_item(item):
    return {'id':guid(item.get('id')),'title':label(item),'cwd':item.get('cwd') or '',
            'updated':int(item.get('updatedAt') or 0)}

def only_user_text(m):
    parts=m.get('content',[])
    return '\n'.join(p.get('text','') if p.get('type')=='text' else '〔附件〕' for p in parts if isinstance(p,dict))


def visible(turn):
    state=turn.get('status','unknown')
    items=turn.get('items') or []
    from question_codec import is_async,parse_replies
    items=[m for m in items if not is_async(m) and not parse_replies(m)]
    final=[m for m in items if m.get('type')=='agentMessage' and m.get('phase')=='final_answer']
    legacy=next((m for m in reversed(items) if m.get('type')=='agentMessage'),None) if not final else None
    messages=[];phase=None;phaseid=None
    for m in items:
        if m.get('type')=='userMessage':
            messages.append({'item':m.get('id'),'role':'user','text':only_user_text(m)[:120000],'client':m.get('clientId')})
        elif m.get('type')=='agentMessage':
            if state=='completed' and (m.get('phase')=='final_answer' or m is legacy and not m.get('phase')):
                messages.append({'role':'assistant','text':(m.get('text') or '')[:160000],**({'item':m['id']} if m.get('id') else {})})
            elif state in ('inProgress','interrupted') and m.get('phase') in ('commentary','partial_answer'):
                phase=(m.get('text') or '')[:6000];phaseid=m.get('id')
    if phase and not turn.get('completedAt'):messages.append({'role':'progress','item':phaseid,'text':phase})
    return dict(id=turn['id'],state=state,started=turn.get('startedAt'),ended=turn.get('completedAt'),messages=messages)


class Desktop:
    def __init__(self,rpc_factory=RPC):
        self.factory=rpc_factory
        self.peer=None
        self.serial=threading.RLock()
        self.pages={}
        self.cache={}
        self.last=0
        self.owned=set()
        from mobile_files import Uploads
        self.uploads=Uploads(self,HOME)
        from output_files import Outputs
        from inbox import Inbox
        self.outputs=Outputs(self)
        self.inbox=Inbox(self)
        self.db=sqlite3.connect(HOME/'delivery.sqlite',check_same_thread=False,timeout=5)
        self.db.row_factory=sqlite3.Row
        self.db.execute("CREATE TABLE IF NOT EXISTS deliveries (mid TEXT PRIMARY KEY,thread TEXT,created INTEGER,stage TEXT,ack TEXT)")
        self.db.execute("UPDATE deliveries SET stage='unknown' WHERE stage='sending'")
        self.db.commit()
        from delivery import Delivery
        self.delivery=Delivery(self,spawn=rpc_factory is RPC)
        from tasklog import Tasks
        from controls import Controls
        self.controls=Controls(self)
        from questions import Questions
        self.questions=Questions(self)
        self.tasks=Tasks(self,spawn=rpc_factory is RPC)

    def _rpc(self,op,**args):
        if self.peer is None:self.peer=self.factory()
        self.last=time.monotonic()
        try:return self.peer.rpc(op,args)
        except BridgeFault as exc:
            if op=='thread/items/list' and str(exc) in ('REJECTED','ITEMS_UNSUPPORTED'):raise
            self.peer.close();self.peer=None
            raise
        except Exception:
            self.peer.close();self.peer=None
            raise

    def release(self,force=False):
        with self.serial:
            if self.peer and (force or time.monotonic()-self.last>60):
                self.peer.close();self.peer=None;self.cache.clear();self.pages.clear()

    def close(self):
        self.tasks.close()
        self.delivery.stop()
        self.release(True)
        self.uploads.close()
        self.db.close()

    def hand_over(self,tid):
        # The installed desktop supplies the normal workspace tools and approval UI.
        try:self._rpc('thread/unsubscribe',threadId=guid(tid))
        except BridgeFault:self.release(True)
    def allowed(self,tid):
        guid(tid)
        target=next((r for r in read('threads.dat',[]) if r['id']==tid),None)
        if not target:raise BridgeFault('DENIED')
        return target

    def metadata(self,tid):
        item=self._rpc('thread/read',threadId=guid(tid),includeTurns=False)['thread']
        if item['id']!=tid:raise BridgeFault('DENIED')
        return select_item(item)

    def discover(self):
        from library import Library
        return list(Library(self).directory()[0].values())

    def fetch(self,tid,page=None):
        with self.serial:
            allowed=self.allowed(tid)
            rev=stamp('threads.dat')
            cachekey=(tid,rev)
            if not page and cachekey in self.cache:
                ts,response=self.cache[cachekey]
                if time.monotonic()-ts<2:return response
            cursor=None
            if page:
                saved=self.pages.get(page)
                if not saved or saved[0]!=tid or saved[1]!=rev:raise BridgeFault('PAGE')
                cursor=saved[2]
            args={'threadId':tid,'sortDirection':'desc','limit':8,'itemsView':'summary','deferImages':True}
            if cursor:args.update(cursor=cursor)
            result=self._rpc('thread/turns/list',**args)
            data=result.get('data') or []
            turns=[visible(row) for row in reversed(data)]
            for source,turn in zip(reversed(data),turns):
                self.outputs.decorate(tid,allowed.get('cwd',''),source,turn)
            def cards(msg):
                if not msg.get('client'):return
                info=self.uploads.describe(tid,msg['client'])
                if info:
                    msg['attachments']=info
                    msg['text']=msg['text'].split('\n\n以下是本次上传到 Windows 的文件。')[0].rstrip()
                    while msg['text'].endswith('〔附件〕'):msg['text']=msg['text'][:-4].rstrip()
            for row in turns:
                for msg in row['messages']:cards(msg)
            more=None
            if result.get('nextCursor'):
                more=sha(tid+'|'+str(rev)+'|'+str(result['nextCursor']))[:24]
                if len(self.pages)>500:self.pages.clear()
                self.pages[more]=(tid,rev,result['nextCursor'])
            response={'turns':turns,'page':more,'title':allowed['title']}
            if not page:
                batch=self._rpc('thread/queue/list',threadId=tid,limit=50)
                queued=[dict(id=row['id'],client=row.get('clientUserMessageId'),
                            text=only_user_text({'content':row.get('input') or []})[:4000]) for row in batch.get('data',[])]
                response.update(queue=queued,queueMore=bool(batch.get('nextCursor')))
                self.inbox.pending[tid]=[dict(id=x.get('id'),clientUserMessageId=x.get('client')) for x in queued]
                response['activity']=self.inbox.observe(tid,data,queued)
                for msg in queued:cards(msg)
                self.tasks.record(tid,data,self.inbox.flags.get(tid,()))
                response['delivery']=self.delivery.report(tid)
                response['recent']=[dict(x) for x in self.db.execute("SELECT mid,created,stage FROM deliveries WHERE thread=? ORDER BY created DESC LIMIT 12",(tid,))]
                response['pendingReview']=bool(self.db.execute("SELECT 1 FROM deliveries WHERE thread=? AND stage='unknown'",(tid,)).fetchone())
                self.cache[cachekey]=(time.monotonic(),response)
            if stamp('threads.dat')!=rev:raise BridgeFault('DENIED')
            self.questions.decorate(tid,data,turns)
            if stamp('threads.dat')!=rev:raise BridgeFault('DENIED')
            return response

    def enqueue(self,tid,mid,text,authorized,owner=None,attach=None,after_stop=None,question_ack=None):
        with self.serial:
            target=self.allowed(tid);guid(mid)
            if not isinstance(text,str) or not text.strip() or len(text)>16000 or '\0' in text:raise BridgeFault('INVALID')
            if not authorized():raise BridgeFault('DENIED')
            if attach is None:attach=bool(owner)
            files=[]
            if attach:
                with self.uploads.lock:
                    b=self.uploads.find(mid,owner,tid)
                    if not b:raise BridgeFault('INCOMPLETE')
                    files=self.uploads.manifest(b)
            owner=owner or 'local'
            rec,key=self.tasks.receipt(tid,mid,owner,text,files)
            prior=self.db.execute('SELECT * FROM deliveries WHERE mid=?',(mid,)).fetchone()
            if prior:
                if prior['thread']!=tid:raise BridgeFault('INVALID')
                if not rec:raise BridgeFault('LEGACY')
                return dict(stage=prior['stage'],mid=mid,duplicate=True,delivery=self.delivery.report(tid,mid) if self.delivery._one(mid) else None)
            meta=self.metadata(tid)
            if target['cwd']!=meta['cwd']:raise BridgeFault('WORKSPACE')
            if not authorized() or self.allowed(tid)!=target:raise BridgeFault('DENIED')
            if self.db.execute("SELECT 1 FROM deliveries WHERE thread=? AND stage='unknown'",(tid,)).fetchone():
                raise BridgeFault('UNCERTAIN')
            docs,pics=self.uploads.finish(mid,tid,owner) if attach else ('',[])
            full=text+('\n\n'+docs if docs else '')
            if not authorized() or self.allowed(tid)!=target:raise BridgeFault('DENIED')
            self.questions.check_ordinary(tid,text,question_ack)
            if not authorized() or self.allowed(tid)!=target:raise BridgeFault('DENIED')
            if after_stop is not None:self.controls.confirm_stop(tid,after_stop,owner)
            with self.db:
                self.tasks.reserve(tid,mid,owner,text,files)
                self.db.execute("INSERT INTO deliveries VALUES(?,?,?,'sending',NULL)",(mid,tid,int(time.time())))
                self.delivery.register(mid,target['cwd'])
            try:
                response=self._rpc('thread/queue/add',threadId=tid,
                                   input=[{'type':'text','text':full,'text_elements':[]},*pics],
                                   clientUserMessageId=mid)['queuedSubmission']
                if response.get('clientUserMessageId')!=mid or not response.get('id'):raise BridgeFault('UNCERTAIN')
                stage='queued';qid=response['id']
            except Exception as exc:
                stage='rejected' if isinstance(exc,BridgeFault) and str(exc)=='REJECTED' else 'unknown';qid=None
            self.db.execute('UPDATE deliveries SET stage=?,ack=? WHERE mid=?',(stage,qid,mid))
            if stage=='queued':self.db.execute('UPDATE receipts SET accepted=? WHERE mid=?',(int(time.time()),mid))
            self.delivery.accepted(mid,stage)
            self.db.commit();self.cache.clear()
            self.inbox.sent(tid)
            return dict(stage=stage,mid=mid,duplicate=False,delivery=self.delivery.report(tid,mid))
