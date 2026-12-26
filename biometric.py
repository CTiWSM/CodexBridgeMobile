"""One-time proofs for Android Keystore. Only USB-enrolled device groups are eligible."""
import base64, binascii, hmac, re, secrets, time
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from private_store import read,write,sha,stamp
from security import valid,now

WINDOW=90
FRESH=150
STORE='fingerprints.dat'

class Denied(Exception):
    pass

def require(ok):
    if not ok:raise Denied()

def public_bytes(key):
    return key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)

def verify(pub,signature,action,host,nonce):
    require(isinstance(pub,str) and len(pub)<=180 and isinstance(signature,str) and len(signature)<=144)
    try:
        der=base64.b64decode(pub,validate=True)
        sig=base64.b64decode(signature,validate=True)
        key=serialization.load_der_public_key(der)
        require(isinstance(key,ec.EllipticCurvePublicKey) and isinstance(key.curve,ec.SECP256R1))
        require(public_bytes(key)==der and base64.b64encode(der).decode()==pub)
        payload='CBM-BIO-1|'+action+'|'+host+'|'+nonce+'|'+pub
        key.verify(sig,payload.encode('ascii'),ec.ECDSA(hashes.SHA256()))
    except (ValueError,TypeError,InvalidSignature,UnsupportedAlgorithm,binascii.Error):
        raise Denied() from None

class Fingerprints:
    def __init__(self,gate):
        self.gate=gate
        self.pending={}
    def context(self,host,device):
        require(valid(device))
        config=read('login.dat',{})
        record=read('devices.dat',{}).get(sha(device),{})
        group=record.get('androidId')
        require(isinstance(group,str) and re.fullmatch('[0-9a-f]{48}',group))
        require(config.get('epoch') and record.get('epoch')==config['epoch'] and
                record.get('host')==host and record.get('expires',0)>now())
        item=read(STORE,{}).get(group,{})
        pub=item.get('public') if item.get('epoch')==config['epoch'] else None
        return (group,config['epoch'],pub,stamp('revoked.dat'),stamp('threads.dat'),stamp(STORE))
    def profile(self,host,device):
        with self.gate.lock:
            try:ctx=self.context(host,device)
            except Denied:return 'none'
            return 'enabled' if ctx[2] else 'eligible'
    def fresh(self,host,device,session):
        require(self.gate.authorize(host,device,session))
        s=self.gate.sessions[sha(session)]
        require(s.get('method')=='password' and time.monotonic()-s['since']<=FRESH and not s.get('registered'))
    def begin(self,host,device,session,action):
        with self.gate.lock:
            require(action in ('enroll','login'))
            context=self.context(host,device)
            if action=='enroll':self.fresh(host,device,session)
            else:require(context[2] and not session)
            t=time.monotonic()
            self.pending={k:p for k,p in self.pending.items() if p['deadline']>t and p['device']!=sha(device)}
            require(len(self.pending)<24)
            nonce=secrets.token_urlsafe(32)
            self.pending[nonce]=dict(ctx=context,action=action,host=host,device=sha(device),
                         session=sha(session),deadline=t+WINDOW)
            return nonce
    def finish(self,host,device,session,action,nonce,public,signature):
        with self.gate.lock:
            require(valid(nonce) and valid(device))
            req=self.pending.pop(nonce,None)
            require(req and req['deadline']>time.monotonic() and req['host']==host and
                    req['action']==action and hmac.compare_digest(req['device'],sha(device))
                    and hmac.compare_digest(req['session'],sha(session)))
            ctx=req['ctx']
            require(ctx==self.context(host,device))
            group,epoch,registered=ctx[:3]
            if action=='enroll':self.fresh(host,device,session)
            else:require(registered and public==registered)
            verify(public,signature,action,host,nonce)
            require(ctx==self.context(host,device))
            if action=='enroll':
                self.fresh(host,device,session)
                entries=read(STORE,{})
                groups={v.get('androidId') for v in read('devices.dat',{}).values() if v.get('epoch')==epoch and v.get('expires',0)>now()}
                entries={k:v for k,v in entries.items() if k in groups}
                entries[group]={'epoch':epoch,'public':public,'added':now()}
                write(STORE,entries)
                self.gate.sessions[sha(session)]['registered']=True
                self.expire(group)
                return None
            key=self.gate.new_session(host,device,'fingerprint',epoch)
            require(key)
            if ctx!=self.context(host,device):
                self.gate.logout(key);raise Denied()
            return key
    def expire(self,group):
        self.pending={k:r for k,r in self.pending.items() if r['ctx'][0]!=group}
        for k,s in list(self.gate.sessions.items()):
            if s.get('group')==group and s.get('method')=='fingerprint':
                self.gate.sessions.pop(k,None)
    def disable(self,host,device,session):
        with self.gate.lock:
            require(self.gate.authorize(host,device,session))
            group=self.context(host,device)[0]
            entries=read(STORE,{})
            entries.pop(group,None)
            write(STORE,entries)
            self.expire(group)
