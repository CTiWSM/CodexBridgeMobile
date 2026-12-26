"""Exercise fingerprint sessions with synthetic Android keys and a temporary DPAPI store."""
import base64, tempfile, time, unittest, secrets
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
import httpx
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
import private_store as ps,security,mobile,biometric

class Biometrics(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.patches=[patch.object(m,'HOME',Path(self.tmp.name)) for m in (ps,security,mobile)]
        for p in self.patches:p.start()
        ps.create_password('Synthetic-protected-account')
        cls=ps.read('login.dat')['epoch']
        ps.write('threads.dat',[])
        ips=['192.0.2.1','192.0.2.2','100.64.0.1','192.0.2.4','192.0.2.5']
        ps.write('host.dat',dict(name='test.local',addresses=ips))
        self.site=mobile.Site({x:{'kind':'home' if i!=2 else 'tailscale','network':'192.0.2.0/24'} for i,x in enumerate(ips)},desktop=object())
        self.hosts=[ip+':18463' for ip in ips]
        self.devices=[secrets.token_urlsafe(40) for x in ips]
        self.c=[]
        records={}
        for i,host in enumerate(self.hosts):
            origin='https://'+host
            client=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.site.app,client=('192.0.2.43',1245)),
                 base_url=origin,headers={'X-Mobile':'1','Origin':origin})
            client.cookies.set(security.COOKIE,self.devices[i])
            self.c.append(client)
            record=dict(expires=int(time.time())+3600,epoch=cls,host=host)
            if i!=4:record['androidId']='a'*48 if i<3 else 'b'*48
            records[ps.sha(self.devices[i])]=record
        ps.write('devices.dat',records)
        self.key=ec.generate_private_key(ec.SECP256R1())

    async def asyncTearDown(self):
        for c in self.c:await c.aclose()
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()

    async def password(self,i=0):
        result=await self.c[i].post('/api/login',json=dict(password='Synthetic-protected-account'))
        self.assertEqual(result.status_code,200)
        self.c[i].headers['X-Session']=result.json()['session']
    async def start(self,i,action='login',status=200):
        r=await self.c[i].post('/api/biometric/start',json={'action':action})
        self.assertEqual(r.status_code,status)
        return r.json().get('nonce')
    def answer(self,nonce,i=0,action='login',key=None):
        key=key or self.key
        public=base64.b64encode(biometric.public_bytes(key.public_key())).decode()
        message='CBM-BIO-1|'+action+'|'+self.hosts[i]+'|'+nonce+'|'+public
        signed=key.sign(message.encode('ascii'),ec.ECDSA(hashes.SHA256()))
        return dict(nonce=nonce,action=action,public=public,signature=base64.b64encode(signed).decode())
    async def finish(self,i,answer,status=200):
        r=await self.c[i].post('/api/biometric/finish',json=answer)
        self.assertEqual(r.status_code,status)
        return r.json().get('session')
    async def enroll(self):
        await self.password()
        answer=self.answer(await self.start(0,'enroll'),action='enroll')
        await self.finish(0,answer)
        self.c[0].headers['X-Session']=''
    async def test_three_routes_and_replay(self):
        await self.enroll()
        for i in (0,1,2):
            self.assertEqual((await self.c[i].post('/api/identify',json={})).json()['biometric'],'enabled')
            answer=self.answer(await self.start(i),i)
            token=await self.finish(i,answer)
            await self.finish(i,answer,403)
            self.c[i].headers['X-Session']=token
            self.assertEqual((await self.c[i].post('/api/list',json={})).status_code,200)
            await self.start(i,'enroll',403)
        await self.start(3,'login',403)
    async def test_password_required_for_enrollment(self):
        await self.start(0,'enroll',403)
        await self.password(4)
        await self.start(4,'enroll',403)
        await self.password()
        current=self.site.gate.sessions[ps.sha(self.c[0].headers['X-Session'])]
        current['since']-=biometric.FRESH+1
        await self.start(0,'enroll',403)
    async def test_invalid_proofs(self):
        await self.enroll()
        await self.finish(0,self.answer(await self.start(0),1),403)
        await self.finish(0,self.answer(await self.start(0),key=ec.generate_private_key(ec.SECP256R1())),403)
        await self.finish(1,self.answer(await self.start(0)),403)
        replay=self.answer(await self.start(0))
        await self.finish(0,dict(replay,signature='notvalid'),403)
        await self.finish(0,replay,403)
        await self.password()
    async def test_timeout_and_revoke(self):
        await self.enroll()
        nonce=await self.start(0)
        self.site.fingerprints.pending[nonce]['deadline']=time.monotonic()-1
        await self.finish(0,self.answer(nonce),403)
        token=await self.finish(0,self.answer(await self.start(0)))
        self.c[0].headers['X-Session']=token
        self.site.gate.sessions[ps.sha(token)]['last']-=901
        self.assertEqual((await self.c[0].post('/api/list',json={})).status_code,401)
        pending=self.answer(await self.start(1),1)
        security.revoke()
        await self.finish(1,pending,403)
        await self.start(2,'login',403)
    async def test_disable_across_routes(self):
        await self.enroll()
        for i in [0,1]:
            self.c[i].headers['X-Session']=await self.finish(i,self.answer(await self.start(i),i))
        pending=self.answer(await self.start(2),2)
        self.assertEqual((await self.c[0].post('/api/biometric/disable',json={})).status_code,200)
        await self.finish(2,pending,403)
        self.assertEqual((await self.c[1].post('/api/list',json={})).status_code,401)
        await self.start(2,'login',403)
        await self.password(2)
    async def test_password_and_grant_changes(self):
        await self.enroll()
        pending=self.answer(await self.start(0))
        ps.write('threads.dat',[{'title':'changed','id':'synthetic'}])
        await self.finish(0,pending,403)
        pending=self.answer(await self.start(0))
        ps.create_password('changed-synthetic-credential')
        await self.finish(0,pending,403)
        await self.start(1,'login',403)
    async def test_invalid_key_type(self):
        await self.password()
        other=ec.generate_private_key(ec.SECP384R1())
        answer=self.answer(await self.start(0,'enroll'),action='enroll',key=other)
        await self.finish(0,answer,403)
        await self.start(1,'login',403)
if __name__=='__main__':unittest.main()
