"""Isolated status, access and history tests. No personal sessions or operating system credentials."""
import base64,uuid,unittest,secrets,time
from unittest.mock import patch
import test_workspace as tw
from test_replies import done
from watch_mobile import identity,alerts_payload
from native_bridge import BridgeFault
import private_store as ps,security

class Personal(unittest.IsolatedAsyncioTestCase):
    asyncSetUp=tw.Workspace.asyncSetUp
    asyncTearDown=tw.Workspace.asyncTearDown
    post=tw.Workspace.post
    def group(self):
        saved=ps.read('devices.dat')
        for value in saved.values():value['androidId']='a'*48
        ps.write('devices.dat',saved)
        for c in self.clients:
            c.headers['X-Session']=self.site.gate.new_session(self.host,c.cookies[security.COOKIE],'password','sample')
    def sample(self):
        item=done(600,'Test message phrase')
        self.row=item
        orig=self.rpc.rpc
        def f(op,arg):
            if op=='thread/turns/list':return {'data':[self.row]}
            if op=='thread/searchOccurrences':
                assert arg['threadId']==self.tid
                return dict(data=[dict(turnId=item['id'],itemId=item['items'][0]['id'],turnCursor='location',snippet='message phrase')])
            return orig(op,arg)
        self.rpc.rpc=f
    async def test_search_reader_binding(self):
        self.sample()
        data=await self.post('search',term='phrase')
        hit=data['hits'][0]
        self.assertNotIn('location',str(data))
        pos=await self.post('locate',id=self.tid,hit=hit['hit'])
        self.assertEqual(pos['anchor'],self.row['id'])
        self.assertEqual(pos['item'],self.row['items'][0]['id'])
        await self.post('locate',409,id=self.tid,hit=hit['hit'],client=self.b)
        await self.post('search',409,id=tw.uid(),term='phrase')
        await self.post('search',409,term=' ')
    async def test_search_rechecks_scope(self):
        self.sample()
        data=await self.post('search',term='phrase')
        tw.grant_store.save_grants([],ps.stamp('threads.dat'))
        await self.post('locate',409,id=self.tid,hit=data['hits'][0]['hit'])
        await self.post('locate',409,id=self.tid,turn=self.row['id'])
    async def test_anchor(self):
        self.sample()
        pos=await self.post('locate',id=self.tid,turn=self.row['id'])
        self.assertEqual(pos['anchor'],self.row['id'])
        await self.post('locate',409,id=self.tid,turn='missing')
    async def test_cross_route_read(self):
        self.group();self.sample()
        view=await self.post('list')
        old=self.row
        self.row=done(1000)
        self.desktop.inbox.marks.clear();self.desktop.inbox.last=0
        row=(await self.post('list'))['threads'][0]
        self.assertTrue(row['unread'])
        self.assertTrue((await self.post('read-receipt',id=self.tid,replyKey=row['replyKey']))['ok'])
        other=await self.post('list',client=self.b)
        self.assertEqual(view['scope'],other['scope'])
        self.assertFalse(other['threads'][0]['unread'])
        oldhost=self.host
        c=self.b
        self.assertFalse(c.cookies[security.COOKIE]==self.a.cookies[security.COOKIE])
        self.assertFalse(self.site.gate.authorize('192.0.2.44:18463',c.cookies[security.COOKIE],c.headers['X-Session']))
    async def test_notices_private_and_revocable(self):
        self.group();self.sample()
        r=await self.post('notices/setup',on=True)
        headers={'X-Notice':r['token'],'X-Session':''}
        d=await self.a.post('/api/notices/poll',headers=headers,json={})
        self.assertEqual(d.status_code,200)
        data=d.json()['items'][0]
        self.assertEqual(set(data),{'id','reply','problem','event'})
        self.assertNotIn('Test message phrase',d.text)
        self.assertNotIn('title',d.text)
        self.assertEqual((await self.a.post('/api/list',headers=headers,json={})).status_code,401)
        await self.post('notices/setup',on=False)
        self.assertEqual((await self.a.post('/api/notices/poll',headers=headers,json={})).status_code,401)
        r=await self.post('notices/setup',on=True)
        security.revoke()
        self.assertEqual((await self.a.post('/api/notices/poll',headers={'X-Notice':r['token']},json={})).status_code,401)
    async def test_browser_cannot_subscribe(self):
        await self.post('notices/setup',409,on=True)
        self.assertEqual((await self.a.post('/api/notices/poll',headers={'X-Notice':'q'*43},json={})).status_code,401)
    async def test_inbox_surfaces_problem(self):
        self.sample()
        with patch.object(self.desktop.delivery,'report',return_value=dict(phase='slow',stage='queued',mid='receipt',seconds=48)):
            d=await self.post('list')
            row=d['threads'][0]
            self.assertEqual(row['problem'],'slow');self.assertEqual(row['waitSec'],48)
            self.assertTrue(row['queued'])
        self.row=dict(id='another',status='failed',completedAt=601,items=[])
        self.desktop.inbox.marks.clear();self.desktop.inbox.last=0
        self.assertEqual((await self.post('list'))['threads'][0]['problem'],'failed')
if __name__=='__main__':unittest.main()
