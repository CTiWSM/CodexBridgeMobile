"""1.3.5 controls exercised without a live workstation or any real turn."""
import unittest,uuid
import test_workspace as tw
from native_bridge import BridgeFault

class Controls135(unittest.IsolatedAsyncioTestCase):
    asyncSetUpBase=tw.Workspace.asyncSetUp
    asyncTearDown=tw.Workspace.asyncTearDown
    post=tw.Workspace.post
    async def asyncSetUp(self):
        await self.asyncSetUpBase()
        self.a1=tw.uid();self.a2=tw.uid();self.turn=tw.uid()
        self.queue=[dict(id=x,clientUserMessageId=tw.uid(),input=[dict(type='text',text='A'*15999,text_elements=[])])
                      for x in (self.a1,self.a2)]
        self.turns=[];self.turnActions=[];self.reject=False;self.loaded=False;self.operations=[];self.goals=False
        self.speed='default'
        original=self.rpc.rpc
        self.meta=self.rpc.rows[0]
        self.meta.update(model='demo',reasoningEffort='high',status={'type':'idle'})
        def mock(method,d):
            if method=='thread/queue/list':
                return dict(data=list(self.queue)[:d['limit']])
            if method=='thread/queue/update':
                self.operations.append(method)
                row=next(x for x in self.queue if x['id']==d['queuedSubmissionId'])
                row['input']=d['input'];return dict(queuedSubmission=row)
            if method=='thread/queue/reorder':
                self.operations.append(method)
                self.queue.sort(key=lambda row:d['queuedSubmissionIds'].index(row['id']))
                return {}
            if method=='thread/queue/delete':
                self.operations.append(method)
                if self.reject:return dict(deleted=False)
                self.queue[:]=[r for r in self.queue if r['id']!=d['queuedSubmissionId']]
                return dict(deleted=True)
            if method=='thread/turns/list':return dict(data=self.turns)
            if method=='thread/loaded/list':return dict(data=[self.tid] if self.loaded else [])
            if method=='thread/goal/get':return dict(goal={'active':True} if self.goals else None)
            if method=='thread/resume':
                if self.reject:raise BridgeFault('REJECTED')
                return dict(thread=self.meta,model=self.meta['model'],reasoningEffort=self.meta['reasoningEffort'],serviceTier=self.speed)
            if method=='model/list':
                return dict(data=[dict(model='demo',supportedReasoningEfforts=[dict(reasoningEffort=v) for v in ('high','low')],
                  serviceTiers=[dict(id='priority',name='Fast')]),dict(model='hidden',hidden=True)])
            if method=='thread/settings/update':
                self.operations.append(method);self.meta.update(model=d['model'],reasoningEffort=d['effort']);self.speed=d['serviceTier'];return {}
            if method in ['turn/interrupt','turn/steer']:
                self.turnActions.append((method,d));return dict(turnId=self.turn)
            return original(method,d)
        self.rpc.rpc=mock
    async def queue_view(self):return await self.post('queue',id=self.tid)
    async def q(self,op='edit',**body):
        return dict(id=self.tid,op=op,request=tw.uid(),revision=(await self.queue_view())['revision'],**body)
    async def test_long_edit_keeps_attachments_and_id(self):
        self.queue[0]['input'].append(dict(type='localImage',path='hidden path'))
        rows=await self.queue_view()
        self.assertEqual(len(rows['items'][0]['text']),15999);self.assertNotIn('hidden path',str(rows))
        val=await self.q(item=self.a1,text='B'*16000)
        for i in range(2):await self.post('queue/change',**val)
        self.assertEqual(self.operations,['thread/queue/update'])
        self.assertEqual(self.queue[0]['input'][1]['path'],'hidden path')
        self.assertEqual(self.queue[0]['id'],self.a1)
    async def test_native_mention_protected(self):
        self.queue[0]['input'][0]['text_elements']=[dict(test=True)]
        await self.post('queue/change',409,**await self.q(item=self.a1,text='new'));self.assertFalse(self.operations)
    async def test_race_and_permutation(self):
        x=await self.q('reorder',order=[self.a2,self.a1]);self.queue[0]['input'][0]['text']='external change'
        await self.post('queue/change',409,**x)
        await self.post('queue/change',409,**await self.q('reorder',order=[self.a2,self.a2]))
        self.assertFalse(self.operations)
        await self.post('queue/change',**await self.q('reorder',order=[self.a2,self.a1]))
        self.assertEqual(self.queue[0]['id'],self.a2)
    async def test_withdraw_stops_delivery_watcher(self):
        result=await self.post('send',id=self.tid,mid=self.mid,text='any')
        self.queue[0].update(id='queue-1',clientUserMessageId=self.mid)
        await self.post('queue/change',**await self.q('withdraw',item='queue-1'))
        self.assertEqual(self.desktop.delivery.report(self.tid,self.mid)['phase'],'withdrawn')
        self.assertEqual(self.desktop.delivery._one(self.mid)['next_at'],0)
        self.assertEqual((await self.post('send',id=self.tid,mid=self.mid,text='any'))['stage'],'withdrawn')
        self.assertEqual(len(self.rpc.sent),1)
    async def test_race_no_automatic_stop(self):
        self.reject=True
        await self.post('queue/change',409,**await self.q('withdraw',item=self.a1))
        self.assertFalse(self.turnActions)
    async def test_malformed_and_revoked(self):
        val=await self.q(item=self.a1,text='new')
        for data in [dict(val,id=tw.uid()),dict(val,permissions='fake'),dict(val,item='bad'),dict(val,request=None)]:
            await self.post('queue/change',409,**data)
        with self.assertRaises(BridgeFault):self.desktop.controls.dispatch('api/queue/change',val,'test',lambda:False)
        self.assertFalse(self.operations)
    async def settings(self):
        r=await self.post('options',id=self.tid)
        self.assertEqual(len(r['models']),1)
        return dict(id=self.tid,request=tw.uid(),expected=r['current'],model='demo',effort='low',speed='priority')
    async def test_model_checks(self):
        d=await self.settings()
        await self.post('options/set',409,**d)
        self.queue.clear()
        self.goals=True;await self.post('options/set',409,**d);self.goals=False
        self.reject=True;await self.post('options/set',409,**d);self.reject=False
        for k,v in [('model','hidden'),('effort','bad'),('speed','tier'),('cwd','bad')]:await self.post('options/set',409,**{**d,k:v})
        self.assertFalse(self.operations)
        result=await self.post('options/set',**d)
        self.assertEqual(result['current']['effort'],'low')
        self.assertEqual(result['current']['speed'],'priority')
        self.assertTrue(result['current']['verified'])
    def running(self):
        self.meta.update(status={'type':'active'});self.turns=[dict(id=self.turn,status='inProgress',startedAt=100,items=[])]
    async def test_live_requires_owner_and_matching_turn(self):
        self.running()
        d=dict(id=self.tid,op='steer',turn=self.turn,text='test',request=tw.uid())
        await self.post('control/change',409,**d);self.loaded=True
        await self.post('control/change',409,**dict(d,turn=tw.uid()))
        self.assertFalse(self.turnActions)
        for _ in range(2):await self.post('control/change',**d)
        self.assertEqual(len(self.turnActions),1);self.assertEqual(self.turnActions[0][1]['expectedTurnId'],self.turn)
        self.assertFalse(self.rpc.sent)
    async def test_interrupt_wait_for_confirmation(self):
        self.running();self.loaded=True
        marker=tw.uid()
        await self.post('control/change',id=self.tid,op='stop',turn=self.turn,request=marker)
        d=dict(id=self.tid,text='test',mid=self.mid,afterStop=marker)
        await self.post('send',409,**d)
        self.turns[0].update(status='interrupted',completedAt=110)
        await self.post('send',409,**d)
        self.queue.clear()
        await self.post('send',409,**d,client=self.b)
        await self.post('send',**d)
        self.assertEqual(len(self.rpc.sent),1)
