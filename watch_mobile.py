"""Minimal, read-only Android status feed. No titles, prompts, replies, paths or session tokens."""
import time,secrets,hmac,threading
from native_bridge import BridgeFault
from private_store import read,write,sha
from security import valid,now

def identity(host,device):
    entry=read('devices.dat',{}).get(sha(device),{}) if valid(device) else {}
    if (entry.get('host')!=host or entry.get('expires',0)<=now() or entry.get('epoch')!=read('login.dat',{}).get('epoch')):
        raise BridgeFault('DENIED')
    group=entry.get('androidId')
    return ('phone-'+sha(group)) if group else sha(device)

def shared_reader(host,device):
    return identity(host,device)

def alerts_payload(view):
    return {'stale':bool(view.get('stale')),'items':[dict(id=t['id'],reply=t.get('replyKey',''),
         problem='question' if t.get('questionCount') else t.get('problem',''),
         event=t.get('questionEvent') if t.get('questionCount') else t.get('eventKey','')) for t in view['threads']]}

class Signals:
    def __init__(self,desk):
        self.desk=desk;self.lock=threading.Lock()
        self.watches={}
    def subscribe(self,host,device,enable):
        scope=identity(host,device)
        if not scope.startswith('phone-') or type(enable) is not bool:raise BridgeFault('DENIED')
        with self.lock:
            self.watches.pop(scope,None)
            if not enable:return {'ok':True}
            secret=secrets.token_urlsafe(32)
            self.watches[scope]=sha(secret)
            return {'token':secret}
    def check(self,host,device,token):
        scope=identity(host,device)
        with self.lock:
            if not valid(token) or not hmac.compare_digest(self.watches.get(scope,''),sha(token)):
                raise BridgeFault('DENIED')
        return scope
    def poll(self,host,device,token):
        scope=self.check(host,device,token)
        data=self.desk.inbox.view(scope)
        self.check(host,device,token)
        return alerts_payload(data)
