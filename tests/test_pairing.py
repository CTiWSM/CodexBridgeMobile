"""Fresh workstation fixtures. Tests use neither a real account nor a real desktop."""
import asyncio,json,pathlib,secrets,sys,tempfile,time,unittest
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
import mobile,pairing,private_store as ps,security,networks

class Pairing(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.patches=[patch.object(m,'HOME',Path(self.temp.name)) for m in [mobile,security,ps,pairing]]
        for p in self.patches:p.start()
        self.secret=secrets.token_urlsafe(24)
        ps.create_password(self.secret)
        self.ips=['192.0.2.1','192.0.2.2']
        ps.write('networks.dat',[dict(address=a,label='Lab',kind='lan') for a in self.ips])
        ps.write('host.dat',dict(pin='a'*64,addresses=self.ips,name='lab.local'))
        self.site=mobile.Site({ip:dict(network='192.0.2.0/24',kind='lan') for ip in self.ips},desktop=object())
        self.endpoints=[ip+':'+str(ps.PORT) for ip in self.ips]
        self.devices=[secrets.token_urlsafe(36) for _ in self.ips]
        self.proofs={h:ps.sha(k) for h,k in zip(self.endpoints,self.devices)}
        self.clients=[]
        for h,d in zip(self.endpoints,self.devices):
            origin='https://'+h
            c=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.site.app,client=('192.0.2.9',8888)),base_url=origin,
                    headers={'Origin':origin,'X-Mobile':'1'})
            c.cookies.set(security.COOKIE,d)
            self.clients.append(c)
        self.client=self.clients[0]
    async def asyncTearDown(self):
        for c in self.clients:await c.aclose()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def begin(self):
        invite=json.loads(pairing.invite()[5:])
        self.assertEqual([x[1] for x in invite['routes']],self.endpoints)
        return dict(password=self.secret,proofs=self.proofs,pair=invite['key'])
    async def decide(self,data,yes):
        task=asyncio.create_task(self.client.post('/api/login',json=data))
        for i in range(100):
            pending=ps.read('pending.dat',{})
            if pending:break
            await asyncio.sleep(.04)
        self.assertTrue(pending)
        self.assertNotIn(self.secret,str(pending))
        self.assertFalse(ps.read('devices.dat'))
        ps.write('decision.dat',{'id':pending['id'],'yes':yes})
        return await task
    async def test_explicit_approval(self):
        data=self.begin()
        out=await self.decide(data,True)
        self.assertEqual(out.status_code,200)
        self.assertEqual(len(ps.read('devices.dat')),2)
        self.assertEqual((await self.clients[1].post('/api/identify',json={})).json()['biometric'],'eligible')
        self.assertEqual((await self.clients[1].post('/api/login',json={'password':self.secret})).status_code,200)
        self.client.cookies.clear()
        self.assertEqual((await self.client.post('/api/login',json=data)).status_code,403)
    async def test_refusal(self):
        self.assertEqual((await self.decide(self.begin(),False)).status_code,403)
        self.assertFalse(ps.read('devices.dat'))
    async def test_password_mode_and_binding(self):
        ps.write('config.dat',{'approve':False})
        data=self.begin()
        bad=dict(self.proofs);bad[self.endpoints[0]]='f'*64
        for attempt in [dict(data,proofs=bad),dict(data,password='wrong')]:
            self.assertEqual((await self.client.post('/api/login',json=attempt)).status_code,403)
        self.assertEqual((await self.client.post('/api/login',json=data)).status_code,200)
        self.assertFalse(ps.read('pending.dat'))
        security.revoke()
        self.assertEqual((await self.client.post('/api/identify',json=data)).json()['mode'],'locked')
    async def test_invite_rotation_and_expiry(self):
        data=self.begin();latest=self.begin()
        self.assertEqual((await self.client.post('/api/login',json=data)).status_code,403)
        with patch('pairing.now',return_value=int(time.time()+301)):
            self.assertEqual((await self.client.post('/api/login',json=latest)).status_code,403)
    async def test_browser_separate(self):
        self.client.cookies.clear()
        key=pairing.invite(self.endpoints[0]).split('#')[1]
        data=dict(password=self.secret,pair=key)
        self.assertEqual((await self.clients[1].post('/api/login',json=data)).status_code,403)
        self.assertEqual((await self.decide(data,True)).status_code,200)
        self.assertEqual((await self.client.post('/api/identify',json={})).json()['biometric'],'none')
    async def test_identity_and_network_change_fail_closed(self):
        cfg=dict(kind='lan',identity='known',address='192.0.2.1',network='192.0.2.0/24',label='Lab',alias='LAN')
        self.assertTrue(networks.active([cfg],[cfg]))
        for name in ('identity','address','network','alias','kind'):
            self.assertFalse(networks.active([cfg],[dict(cfg,**{name:'changed'})]))
