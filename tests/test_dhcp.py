"""Offline checks of the Android route binding, including a QR issued after an address change."""
import json
import secrets
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import private_store as ps
import discovery, mobile, networks, pairing, security


def network(address='192.168.37.10'):
    return dict(kind='lan',address=address,network='192.168.37.0/24',identity='test adapter/profile',label='test',alias='Wi-Fi')


class Selection(unittest.TestCase):
    def test_only_unique_same_subnet(self):
        saved=network()
        new=network('192.168.37.40')
        active=networks.active([saved],[new])
        self.assertEqual(active[new['address']]['enrolled'],saved['address'])
        for update in (dict(identity='new'),dict(alias='other'),dict(address='192.168.37.255'),
                       dict(address='203.0.113.1'),dict(network='192.168.37.0/25'),dict(kind='tailscale')):
            self.assertEqual(networks.active([saved],[dict(new,**update)]),{})
        self.assertFalse(networks.active([saved],[new,network('192.168.37.51')]))
        self.assertFalse(networks.active([saved,network('192.168.37.51')],[new]))
        self.assertFalse(networks.active([saved],[new,dict(new,alias='Ethernet')]))

    def test_tunnel_never_moves_or_advertises(self):
        one=dict(network('100.90.1.1'),kind='tailscale',network='100.90.1.2/32')
        self.assertFalse(networks.active([one],[dict(one,address='100.90.1.5')]))
        self.assertFalse(networks.active([one],[dict(one,network='100.90.1.4/32')]))
        routes=networks.active([one],[one])
        self.assertEqual(len(routes),1)
        with patch('zeroconf.Zeroconf') as z:
            discovery.advertise(routes,{},__import__('threading').Event())
            z.assert_not_called()


class Rebind(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home=Path(temp.name)
        for module in (mobile,ps,security,pairing):
            self.enterContext(patch.object(module,'HOME',self.home))
        self.password=secrets.token_urlsafe(28)
        self.saved=network()
        self.host=self.saved['address']+':18463'
        self.routes=networks.active([self.saved],[network('192.168.37.42')])
        self.route=self.routes['192.168.37.42']
        self.pin=secrets.token_hex(32)
        self.tag=discovery.tag(self.pin,self.host)
        self.device=secrets.token_urlsafe(32)
        ps.write('host.dat',dict(name='cbm-test.local',addresses=[self.saved['address']],pin=self.pin))
        ps.write('networks.dat',[self.saved])
        ps.write('running.dat',dict(routes=self.routes,state='listening'))
        ps.write('config.dat',dict(approve=False))
        ps.create_password(self.password)
        self.site=mobile.Site(self.routes,desktop=object())
        self.link='https://192.168.37.42:18463'
        self.record=dict(host=self.host,epoch=ps.read('login.dat')['epoch'],expires=int(time.time())+300,androidId=secrets.token_hex(24))
        ps.write('devices.dat',{ps.sha(self.device):self.record})

    async def request(self,op='identify',body=None,peer='192.168.37.11',**extra):
        headers={'Origin':self.link,'X-Mobile':'1','X-Bridge-Route':self.tag,
                 'Cookie':security.COOKIE+'='+self.device,**extra}
        transport=httpx.ASGITransport(app=self.site.app,client=(peer,1234))
        async with httpx.AsyncClient(transport=transport,base_url=self.link) as c:
            return await c.post('/api/'+op,headers=headers,json=body or {})

    async def test_existing_credentials_and_hints(self):
        initial=(self.home/'devices.dat').read_bytes()
        result=(await self.request(body={'address':'192.168.37.85'})).json()
        self.assertEqual((result['route'],result['mode'],result['biometric']),(self.tag,'paired','eligible'))
        self.assertEqual(discovery.recent(self.route,True),'192.168.37.11')
        self.assertIsNone(discovery.recent(self.route,False))
        self.assertEqual(discovery.recent(dict(self.route,address='192.168.37.13'),False),'192.168.37.11')
        self.assertIsNone(discovery.recent(dict(self.route,network='192.168.42.0/24'),True))
        data=ps.read(discovery.HINTS)[self.saved['address']]
        self.assertEqual(set(data),{'peer','when','server','tag'})
        self.assertNotIn(self.device,str(data))
        self.assertNotIn(ps.sha(self.device),str(data))
        self.assertEqual((await self.request('login',{'password':'incorrect'})).status_code,403)
        login=await self.request('login',{'password':self.password})
        self.assertEqual(login.status_code,200)
        self.assertTrue(self.site.gate.authorize(self.host,self.device,login.json()['session']))
        self.assertEqual(initial,(self.home/'devices.dat').read_bytes())
        security.revoke()
        self.assertIsNone(discovery.recent(self.route,True))
        self.assertEqual((await self.request()).json()['mode'],'locked')

    async def test_route_bindings_expiry_and_browser(self):
        for changes in [{'peer':'192.168.39.4'},{'Origin':'https://wrong.invalid'},{'Host':self.host},
                        {'X-Bridge-Route':'other'}]:
            self.assertEqual((await self.request(**changes)).status_code,403)
        browser=dict(self.record);browser.pop('androidId')
        ps.write('devices.dat',{ps.sha(self.device):browser})
        self.assertEqual((await self.request()).status_code,403)
        ps.write('devices.dat',{ps.sha(self.device):dict(self.record,expires=0)})
        self.assertEqual((await self.request()).json()['mode'],'locked')
        self.assertIsNone(discovery.recent(self.route,True))

    async def test_new_pairing_moved_route(self):
        ps.write('devices.dat',{})
        qr=json.loads(pairing.invite()[5:])
        self.assertEqual(qr['hints'],['192.168.37.42'])
        self.assertEqual(qr['routes'][0][1],self.host)
        self.assertEqual((await self.request(body={'pair':qr['key']})).json()['mode'],'pair')
        proof={self.host:ps.sha(self.device)}
        r=await self.request('login',dict(password=self.password,pair=qr['key'],proofs=proof))
        self.assertEqual(r.status_code,200)
        self.assertEqual(ps.read('devices.dat')[ps.sha(self.device)]['host'],self.host)
        self.assertIsNone(pairing.valid_invite(self.host,qr['key']))

    async def test_notice_limit_and_timeout(self):
        await self.request()
        hints=ps.read(discovery.HINTS)
        hints[self.saved['address']]['when']-=86401
        ps.write(discovery.HINTS,hints)
        self.assertIsNone(discovery.recent(self.route,True))
        self.assertFalse(ps.read(discovery.HINTS))
