"""Password plus paired browser. Pair tokens are short-lived and single-use."""
import time,threading,hmac,secrets
from private_store import HOME,sha,read,write,password_ok,stamp

COOKIE='__Host-CBMobile'
TTL=15*60
ABSOLUTE=2*3600

def valid(s):
    return isinstance(s,str) and 32<=len(s)<=120 and s.isascii() and all(c.isalnum() or c in '_-' for c in s)
def now():return int(time.time())

def revoke():
    from pairing import withdraw
    withdraw()
    write('devices.dat',{})
    write('revoked.dat',{'nonce':secrets.token_hex(10)})
    (HOME/'fingerprints.dat').unlink(missing_ok=True)
    for path in HOME.glob('pair-*.dat'):path.unlink(missing_ok=True)

class Gate:
    def __init__(self):
        self.lock=threading.RLock()
        self.sessions={}
        self.failures={}
        self.total=[]
        self.authenticated=0
        self.pair_count=0
    def paired(self,host,device,epoch):
        if not valid(device):return False
        record=read('devices.dat',{}).get(sha(device))
        return bool(record and record.get('expires',0)>now() and record.get('host')==host and record.get('epoch')==epoch)
    def mode(self,host,device,key):
        conf=read('login.dat')
        if not conf:return 'locked'
        if self.paired(host,device,conf['epoch']):return 'paired'
        return 'locked'

    def login(self,host,device,key,password):
        if not self.lock.acquire(blocking=False):return 'busy',None,None
        try:
            moment=time.monotonic()
            conf=read('login.dat')
            if not conf:return 'locked',None,None
            if not self.paired(host,device,conf['epoch']):return 'locked',None,None
            ident=sha(device)
            recent=[t for t in self.failures.get(ident,[]) if moment-t<300]
            self.total=[t for t in self.total if moment-t<300]
            if len(recent)>=5 or len(self.total)>=12:return 'rate',None,None
            if not password_ok(password,conf):
                self.failures[ident]=recent+[moment]
                self.total.append(moment)
                return 'incorrect',None,None
            if self.mode(host,device,key)!='paired' or read('login.dat')['epoch']!=conf['epoch']:
                return 'locked',None,None
            self.failures.pop(ident,None)
            created=None
            session=self.new_session(host,device,'password',conf['epoch'])
            if not session:return 'locked',None,None
            return 'ok',session,created
        finally:self.lock.release()

    def new_session(self,host,device,method,epoch):
        # Both login methods enforce the same pairing, grant and session restrictions.
        with self.lock:
            lid,rev,grant=stamp('login.dat'),stamp('revoked.dat'),stamp('threads.dat')
            record=read('devices.dat',{}).get(sha(device))
            if (not record or record.get('host')!=host or record.get('expires',0)<=now()
                or record.get('epoch')!=epoch or read('login.dat',{}).get('epoch')!=epoch):return None
            moment=time.monotonic()
            for k,v in list(self.sessions.items()):
                if v['device']==sha(device) or moment-v['last']>TTL:self.sessions.pop(k,None)
            session=secrets.token_urlsafe(36)
            self.sessions[sha(session)]=dict(host=host,device=sha(device),since=moment,last=moment,
                   login=lid,revoke=rev,grant=grant,method=method,expires=record['expires'],
                   group=record.get('androidId'),devices=stamp('devices.dat'))
            self.authenticated+=1
            return session

    def authorize(self,host,device,session,interactive=False):
        if not valid(device) or not valid(session):return False
        with self.lock:
            k=sha(session);s=self.sessions.get(k);t=time.monotonic()
            if not s or s['host']!=host or not hmac.compare_digest(s['device'],sha(device)):return False
            current_grant=stamp('threads.dat')
            if s['grant']!=current_grant and read('shared-selection.dat',{}).get('version')==str(current_grant):
                s['grant']=current_grant
            if (now()>=s['expires'] or t-s['since']>ABSOLUTE or t-s['last']>TTL or s['login']!=stamp('login.dat') or
                    s['revoke']!=stamp('revoked.dat') or s['grant']!=stamp('threads.dat')):
                self.sessions.pop(k,None);return False
            if s['devices']!=stamp('devices.dat'):
                changed=stamp('devices.dat')
                current=read('devices.dat',{}).get(s['device'])
                if not current or current.get('androidId')!=s['group'] or current.get('host')!=host or current.get('expires')!=s['expires']:
                    self.sessions.pop(k,None);return False
                s['devices']=changed
            if interactive:s['last']=t
            return True
    def logout(self,session):
        if valid(session):
            with self.lock:self.sessions.pop(sha(session),None)
