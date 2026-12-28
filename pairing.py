"""An invitation authorizes one browser or one Android installation, after password proof."""
import asyncio,hashlib,hmac,json,re,secrets,time,threading
from private_store import HOME,PORT,read,write,stamp,password_ok,sha
from security import valid,now

def withdraw():
    write('invite.dat',{})
    write('pending.dat',{})
    write('decision.dat',{})

def invite(browser=None):
    cfg=read('config.dat',{})
    routes=read('networks.dat',[])
    host=read('host.dat',{})
    login=read('login.dat')
    if not login or not routes:raise ValueError('Setup required')
    entries=[[r['label'],r['address']+':'+str(PORT),r['kind']] for r in routes]
    token=secrets.token_urlsafe(32)
    names=[e[1] for e in entries]
    if browser and browser not in names and browser!=host.get('name','')+':'+str(PORT):raise ValueError('Unknown endpoint')
    withdraw()
    write('invite.dat',dict(digest=sha(token),epoch=login['epoch'],until=now()+300,
                            hosts=[browser] if browser else names,android=not browser,
                            approve=cfg.get('approve',True),pin=host['pin']))
    if browser:return 'https://'+browser+'/#'+token
    # Original host labels always derive the same device credentials. New addresses are only hints.
    current={v.get('enrolled'):ip for ip,v in read('running.dat',{}).get('routes',{}).items()
             if v.get('kind')=='lan' and ip!=v.get('enrolled')}
    extra={'hints':[current.get(r['address'],'') if r['kind']=='lan' else '' for r in routes]} if current else {}
    return 'CBM1:'+json.dumps(dict(v=1,key=token,pin=host['pin'],routes=entries,**extra),
                             ensure_ascii=False,separators=(',',':'))

def valid_invite(host,token):
    if not valid(token):return None
    info=read('invite.dat',{})
    if (info.get('until',0)>now() and host in info.get('hosts',[]) and
        hmac.compare_digest(info['digest'],sha(token)) and
        info['epoch']==read('login.dat',{}).get('epoch') and info['pin']==read('host.dat',{}).get('pin')):
        return info

class Broker:
    def __init__(self,gate):
        self.gate=gate
        self.busy=asyncio.Lock()
        self.errors=[]
    def prove(self,host,token,device,digests,password,peer):
        with self.gate.lock:
            info=valid_invite(host,token)
            if not info:return 'locked',None
            if info['android']:
                if (not valid(device) or not isinstance(digests,dict) or set(digests)!=set(info['hosts'])
                  or not all(isinstance(x,str) and re.fullmatch('[a-f0-9]{64}',x) for x in digests.values())
                  or len(set(digests.values()))!=len(digests) or digests[host]!=sha(device)):return 'locked',None
            else:
                device=secrets.token_urlsafe(40);digests={host:sha(device)}
            self.errors=[t for t in self.errors if t>now()-300]
            if len(self.errors)>=5:return 'rate',None
            if not password_ok(password,read('login.dat')):
                self.errors.append(now());return 'incorrect',None
            if info!=valid_invite(host,token):return 'locked',None
            req=secrets.token_hex(16)
            deadline=min(info['until'],now()+90)
            if info['approve']:
                write('pending.dat',dict(id=req,host=host,peer=peer,android=info['android'],until=deadline))
            return 'ok',(info,device,digests,req,deadline)
    async def join(self,host,token,device,digests,password,peer):
        if self.busy.locked():return 'busy',None,None
        async with self.busy:
            status,work=await asyncio.to_thread(self.prove,host,token,device,digests,password,peer)
            if status!='ok':return status,None,None
            info,device,digests,req,deadline=work
            if info['approve']:
                while now()<deadline:
                    if read('pending.dat',{}).get('id')!=req:return 'locked',None,None
                    vote=read('decision.dat',{})
                    if vote.get('id')==req:
                        if vote.get('yes') is True:break
                        withdraw();return 'refused',None,None
                    await asyncio.sleep(.4)
                else:
                    withdraw();return 'refused',None,None
            return await asyncio.to_thread(self.finish,host,token,info,device,digests,deadline)
    def finish(self,host,token,info,device,digests,deadline):
        with self.gate.lock:
            if now()>=deadline or info!=valid_invite(host,token):return 'locked',None,None
            records={k:v for k,v in read('devices.dat',{}).items() if v['expires']>now() and v['epoch']==info['epoch']}
            if len(records)+len(digests)>60:return 'limit',None,None
            if any(d in records for d in digests.values()):return 'locked',None,None
            group=secrets.token_hex(24)
            for endpoint,digest in digests.items():
                record=dict(host=endpoint,epoch=info['epoch'],expires=now()+90*86400)
                if info['android']:record['androidId']=group
                records[digest]=record
            withdraw()
            write('devices.dat',records)
            self.gate.pair_count+=1
            session=self.gate.new_session(host,device,'password',info['epoch'])
            if not session:return 'locked',None,None
            return 'ok',session,None if info['android'] else device
