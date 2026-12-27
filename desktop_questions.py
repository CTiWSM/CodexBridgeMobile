"""Opt-in desktop accessibility adapter for one *visible* asynchronous questionnaire.

No elevation, keyboard, coordinates, app launch, title navigation or remote selectors.
Limited to a locally authorized Android identity and currently enrolled threads.
"""
import os,json,queue,subprocess,threading,time
from pathlib import Path
from private_store import ROOT,read,stamp
from native_bridge import BridgeFault
from controls import require

TRIAL='question-window-trial.dat'
POLICY='question-window-device.dat'

def device_allowed(owner):
    if not isinstance(owner,str) or not owner.startswith('phone-'):return False
    cfg=read(POLICY,{})
    return bool(cfg and cfg.get('scope')=='selected' and cfg.get('owner')==owner and
                cfg.get('revoked')==stamp('revoked.dat') and cfg.get('login')==stamp('login.dat'))


def relay_enabled(tid,owner):
    if os.name!='nt' or not owner or not owner.startswith('phone-'):return False
    if not any(x.get('id')==tid for x in read('threads.dat',[])):return False
    if device_allowed(owner):return True
    cfg=read(TRIAL,{})
    return bool(cfg and cfg.get('thread')==tid and cfg.get('owner')==owner and
                cfg.get('expires',0)>time.time() and cfg.get('revoked')==stamp('revoked.dat') and
                cfg.get('login')==stamp('login.dat'))

class DesktopQuestionRelay:
    def answer(self,meta,group,answers,gate):
        from library import clean_title
        title=clean_title(meta)
        selection=read('threads.dat',[])
        require(title and title!='未命名对话' and
                [x['id'] for x in selection if x.get('title')==title]==[meta['id']],'QUESTION_WINDOW')
        # Use only trusted metadata. A handset cannot provide a control name,
        # choose a window, or choose what application the relay works with.
        require(len(group.items)==1,"QUESTION_WINDOW")
        questions=[]
        for i,q in enumerate(group.items):
            require(len(set(q.options))==len(q.options),'QUESTION_WINDOW')
            require(len(answers[i])<=1000 and '\n' not in answers[i] and '\r' not in answers[i],'QUESTION_WINDOW')
            questions.append(dict(title=q.title,options=list(q.options),answer=answers[i]))
        exe=(ROOT/'QuestionWindow.exe')
        require(exe.is_file() and not exe.is_symlink(),'QUESTION_WINDOW')
        args=[str(exe)]
        payload=json.dumps(dict(title=title,items=questions),ensure_ascii=True).encode('ascii')
        require(len(payload)<=65536,'QUESTION_WINDOW')
        proc=subprocess.Popen(args,cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        results=queue.Queue()
        def reader():
            try:
                for line in proc.stdout:
                    results.put(line.strip() if len(line)<50 else b'INVALID')
            finally:results.put(b'END')
        threading.Thread(target=reader,daemon=True).start()
        try:
            proc.stdin.write(payload+b'\n');proc.stdin.flush()
            ready=results.get(timeout=6)
            if ready in (b'NO_FOCUS',b'NO_APP',b'NO_DOCUMENT'):raise BridgeFault('QUESTION_FOCUS')
            if ready==b'NO_CONFLICT':raise BridgeFault('QUESTION_CONFLICT')
            require(ready==b'READY','QUESTION_WINDOW')
            gate(False)
            proc.stdin.write(b'CONFIRM\n');proc.stdin.flush()
            require(results.get(timeout=6)==b'ARMED','QUESTION_WINDOW')
            gate(True)
            proc.stdin.write(b'SUBMIT\n');proc.stdin.flush()
            require(results.get(timeout=6)==b'INVOKED','QUESTION_CHECK')
        finally:
            try:
                if proc.poll() is None:proc.terminate()
                proc.wait(timeout=2)
            except (OSError,subprocess.TimeoutExpired):pass
            for pipe in (proc.stdout,proc.stdin):
                try:pipe.close()
                except OSError:pass
