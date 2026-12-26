"""Isolated test accounts. No real threads or passwords."""
import sys,os,unittest,uuid,tempfile,json,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pairing,private_store,security,native_bridge,mobile,httpx
from unittest.mock import patch
from native_bridge import Desktop,BridgeFault,visible

class Fake:
    def __init__(self,thread):self.thread=thread;self.calls=[]
    def rpc(self,op,args):
        self.calls.append(op)
        if op=='thread/read':return {'thread':self.thread}
        if op=='thread/queue/add':return {'queuedSubmission':{'id':'q','clientUserMessageId':args['clientUserMessageId']}}
        return {'data':[]}
    def close(self):pass

class Phone(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.patches=[patch.object(m,'HOME',Path(self.tmp.name)) for m in [private_store,security,native_bridge,mobile]]
        for p in self.patches:p.start()
        self.tid=str(uuid.uuid4())
        thread=dict(id=self.tid,title='test',cwd='/synthetic')
        self.mock=Fake(thread)
        self.adapter=Desktop(lambda:self.mock)
        private_store.create_password('only-a-synthetic-password')
        private_store.write('threads.dat',[thread])
        private_store.write('host.dat',{'addresses':['192.0.2.1'],'name':'test.local'})
        self.site=mobile.Site({'192.0.2.1':{'kind':'test','network':'192.0.2.0/24'}},desktop=self.adapter)
        self.url='https://192.0.2.1:18463'
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.site.app,client=('192.0.2.42',1234)),
                    base_url=self.url,headers={'X-Mobile':'1','Origin':self.url})
        private_store.write('host.dat',{'addresses':['192.0.2.1'],'name':'test.local','pin':'a'*64})
        private_store.write('networks.dat',[dict(address='192.0.2.1',label='Test',kind='lan')])
        private_store.write('config.dat',{'approve':False})
        self.pair=pairing.invite('192.0.2.1:18463').split('#')[1]
    async def asyncTearDown(self):
        self.adapter.close();await self.client.aclose()
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()
    async def login(self):
        r=await self.client.post('/api/login',json=dict(pair=self.pair,password='only-a-synthetic-password'))
        self.assertEqual(r.status_code,200)
        for word in ('Secure','HttpOnly','SameSite=strict'):self.assertIn(word,r.headers['set-cookie'])
        self.client.headers['X-Session']=r.json()['session']
        return r.json()['session']
    async def test_locked(self):
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,401)
        self.assertEqual((await self.client.post('/api/login',json={'password':'only-a-synthetic-password'})).status_code,403)
        self.assertEqual((await self.client.post('/api/login',json=dict(pair=self.pair,password='invalid-password'))).status_code,403)
        self.assertEqual((await self.client.post('/api/list',json={},headers={'Origin':'https://other.invalid'})).status_code,403)
        self.assertEqual((await self.client.get('/server.key')).status_code,404)
        self.assertFalse(self.mock.calls)
    async def test_single_use_and_password(self):
        token=await self.login()
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,200)
        self.client.headers['X-Session']=''
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,401)
        self.client.cookies.clear()
        self.assertEqual((await self.client.post('/api/login',json=dict(pair=self.pair,password='only-a-synthetic-password'))).status_code,403)
        self.client.headers['X-Session']=token
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,401)
    async def test_access_scope_and_no_duplicate(self):
        await self.login()
        self.assertEqual((await self.client.post('/api/messages',json=dict(id=str(uuid.uuid4())))).status_code,409)
        self.assertFalse(self.mock.calls)
        data=dict(id=self.tid,mid=str(uuid.uuid4()),text='demo')
        for duplicate in (False,True):
            r=await self.client.post('/api/send',json=data)
            self.assertEqual(r.json()['duplicate'],duplicate)
        self.assertEqual(self.mock.calls,['thread/read','thread/queue/add'])
        security.revoke()
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,401)
    async def test_timeout(self):
        key=await self.login()
        self.site.gate.sessions[security.sha(key)]['last']-=901
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,401)
    async def test_reopen_requires_password(self):
        old=await self.login()
        self.assertEqual((await self.client.post('/api/logout',json={})).status_code,200)
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,401)
        self.assertEqual((await self.client.post('/api/identify',json={})).json()['mode'],'paired')
        self.assertEqual((await self.client.post('/api/login',json={})).status_code,403)
        r=await self.client.post('/api/login',json={'password':'only-a-synthetic-password'})
        self.assertEqual(r.status_code,200)
        self.assertNotEqual(old,r.json()['session'])
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,401)
        self.client.headers['X-Session']=r.json()['session']
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,200)
    async def test_grant_and_password_rotation(self):
        await self.login()
        private_store.write('threads.dat',[])
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,401)
        private_store.create_password('synthetic-second-password')
        self.assertEqual((await self.client.post('/api/identify',json={})).json()['mode'],'locked')
        r=await self.client.post('/api/login',json={'password':'synthetic-second-password'})
        self.assertEqual(r.status_code,403)
        self.assertFalse(self.mock.calls)
    async def test_uncertain_queue_never_replayed(self):
        await self.login()
        data=dict(id=self.tid,mid=str(uuid.uuid4()),text='demo')
        rpc=self.mock.rpc
        calls=[]
        def disconnected(op,args):
            if op=='thread/queue/add':
                calls.append(op)
                raise TimeoutError()
            return rpc(op,args)
        self.mock.rpc=disconnected
        for i in range(2):
            answer=await self.client.post('/api/send',json=data)
            self.assertEqual(answer.json()['stage'],'unknown')
        data['mid']=str(uuid.uuid4())
        self.assertEqual((await self.client.post('/api/send',json=data)).json()['error'],'UNCERTAIN')
        self.assertEqual(calls,['thread/queue/add'])
    async def test_absolute_timeout(self):
        key=await self.login()
        self.site.gate.sessions[security.sha(key)]['since']-=7201
        self.assertEqual((await self.client.post('/api/list',json={})).status_code,401)
    async def test_expired_pair_and_host(self):
        with patch.object(pairing,'now',return_value=int(time.time())+601):
            self.assertEqual((await self.client.post('/api/identify',json={'pair':self.pair})).json()['mode'],'locked')
        self.assertEqual((await self.client.get('/',headers={'Host':'other.invalid:18463'})).status_code,403)
        self.assertEqual((await self.client.post('/api/identify',json={'pair':self.pair},headers={'Origin':'https://other.invalid'})).status_code,403)
        self.assertFalse(self.mock.calls)
    async def test_outside_lan(self):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.site.app,client=('203.0.113.20',80)),base_url=self.url) as other:
            self.assertEqual((await other.get('/')).status_code,403)
    async def test_no_tools_or_reasoning(self):
        turn=dict(id='test',status='completed',items=[dict(type='reasoning',text='private'),dict(type='commandExecution',text='tool'),dict(type='agentMessage',phase='final_answer',text='result')])
        self.assertEqual(visible(turn)['messages'],[dict(role='assistant',text='result')])
    async def test_limit(self):
        self.site.broker.errors=[time.time()]*5
        r=await self.client.post('/api/login',json=dict(pair=self.pair,password='only-a-synthetic-password'))
        self.assertEqual(r.status_code,429)
        self.assertFalse(self.mock.calls)

if __name__=='__main__':unittest.main()
