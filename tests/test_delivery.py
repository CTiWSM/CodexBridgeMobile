"""Exercise delivery supervision without starting Codex, dispatching deep links or posting real tasks."""
import unittest,threading,uuid,time
from unittest.mock import patch
import test_workspace as tw
import delivery
from native_bridge import BridgeFault

class Dispatch(unittest.IsolatedAsyncioTestCase):
    post=tw.Workspace.post
    async def asyncSetUp(self):
        await tw.Workspace.asyncSetUp(self)
        self.now=int(time.time())
        self.clock=patch('delivery.now',side_effect=lambda:self.now);self.clock.start()
        self.links=[];self.wake=patch('delivery.open_thread',side_effect=lambda t:self.links.append(t));self.wake.start()
        self.pending=[];self.turns=[]
        self.d=self.desktop.delivery
        orig=self.rpc.rpc
        def rpc(op,args):
            if op=='thread/queue/list':return {'data':self.pending[:args['limit']]}
            if op=='thread/turns/list':return {'data':self.turns}
            result=orig(op,args)
            if op=='thread/queue/add':
                result['queuedSubmission']['id']='q'+args['clientUserMessageId']
                self.pending.append(result['queuedSubmission'])
            return result
        self.rpc.rpc=rpc
    async def asyncTearDown(self):
        self.clock.stop();self.wake.stop()
        await tw.Workspace.asyncTearDown(self)
    async def send(self,mid=None):
        return await self.post('send',id=self.tid,mid=mid or self.mid,text='synthetic')
    def inspect(self,after=0):
        self.now+=after
        return self.d.check(self.tid)
    def running(self,mid):
        return dict(id=str(uuid.uuid4()),status='inProgress',startedAt=self.now,
                    items=[dict(type='userMessage',clientId=mid,content=[])])
    async def test_existing_thread_one_queue_write_no_phone_open(self):
        r=await self.send()
        self.assertEqual(r['delivery']['phase'],'waiting')
        self.assertNotIn('createdHere',tw.ps.read('threads.dat')[0])
        self.assertEqual(self.inspect(2)['wakes'],0)
        self.assertEqual(self.inspect(5)['wakes'],1)
        self.assertEqual(self.links,[self.tid])
        self.pending.clear();self.turns=[self.running(self.mid)]
        self.assertEqual(self.inspect(3)['phase'],'running')
        self.turns[0].update(status='completed',completedAt=self.now+2)
        self.d.reconcile_visible(self.tid,self.turns,[])
        self.assertEqual(self.d.report(self.tid)['phase'],'done')
        self.inspect(3842)
        self.assertEqual(len(self.links),1);self.assertEqual(len(self.rpc.sent),1)
        self.assertTrue((await self.send())['duplicate'])
    async def test_immediate_start_never_opens_desktop(self):
        await self.send();self.turns=[self.running(self.mid)]
        self.assertEqual(self.inspect(2)['stage'],'delivered')
        self.inspect(80)
        self.assertEqual(self.links,[])
    async def test_busy_and_head_check(self):
        self.turns=[self.running(tw.uid())]
        await self.send();self.inspect(2)
        self.assertEqual(self.inspect(3842)['phase'],'busy')
        self.assertFalse(self.links)
        self.turns[0].update(status='completed',completedAt=self.now)
        self.inspect(1);self.inspect(7)
        self.assertEqual(self.links,[self.tid])
    async def test_another_queued_task_not_bypassed(self):
        self.pending.append({'id':'other','clientUserMessageId':tw.uid()})
        await self.send();self.inspect(2)
        info=self.inspect(50)
        self.assertEqual((info['queue_pos'],info['phase']),(2,'behind'))
        self.assertEqual(self.links,[])
        self.pending.pop(0);self.inspect(2);self.inspect(7)
        self.assertEqual(self.links,[self.tid])
    async def test_two_attempts_then_explicit_only(self):
        await self.send();self.inspect(1);self.inspect(6)
        self.assertEqual(self.inspect(14)['wakes'],2)
        for i in range(5):report=self.inspect(20)
        self.assertEqual(report['phase'],'slow')
        self.assertTrue(report['canWake']);self.assertEqual(len(self.links),2)
        for i in range(2):
            await self.post('delivery',mid=self.mid,id=self.tid,action='wake')
        self.assertEqual(len(self.links),3);self.assertEqual(len(self.rpc.sent),1)
        await self.post('delivery',409,mid=tw.uid(),id=self.tid,action='wake')
        await self.post('delivery',409,mid=self.mid,id=tw.uid(),action='wake')
    async def test_open_failure_and_late_receipt(self):
        await self.send();self.inspect(2)
        with patch('delivery.open_thread',side_effect=OSError):
            report=self.inspect(7)
            self.assertEqual(report['phase'],'open_error')
        self.pending.clear()
        self.assertEqual(self.inspect(2)['phase'],'checking')
        self.assertEqual(self.inspect(40)['stage'],'unknown')
        self.turns=[self.running(self.mid)]
        self.assertEqual(self.inspect(2)['stage'],'delivered')
        self.assertFalse(self.links);self.assertEqual(len(self.rpc.sent),1)
    async def test_revoke_stops_activation(self):
        await self.send();self.inspect(2);tw.security.revoke()
        self.assertEqual(self.inspect(10)['phase'],'revoked')
        self.assertFalse(self.links)
    async def test_foreign_ticket_and_lost_connection_no_duplicate(self):
        await self.send();self.pending[0]['id']='not-the-ticket'
        self.inspect(1)
        self.assertEqual(self.inspect(50)['stage'],'unknown')
        self.assertEqual(self.links,[])
        self.assertTrue((await self.send())['duplicate'])
        await self.post('send',409,id=self.tid,mid=tw.uid(),text='other')
        self.assertEqual(len(self.rpc.sent),1)
    async def test_service_restart_does_not_replay(self):
        await self.send();self.inspect(1);self.inspect(7)
        self.assertEqual(len(self.links),1)
        self.desktop.close()
        self.desktop=tw.nb.Desktop(lambda:self.rpc)
        self.d=self.desktop.delivery
        self.inspect(4);self.inspect(12)
        self.assertEqual(len(self.links),2);self.assertEqual(len(self.rpc.sent),1)
        with self.desktop.db as db:
            db.execute("INSERT INTO deliveries VALUES(?,?,?,'queued',?)",(tw.uid(),self.tid,self.now,'pre-patch'))
        self.pending.clear()
        self.inspect(80)
        self.assertEqual(len(self.links),2)
    async def test_rejected_is_not_a_success(self):
        previous=self.rpc.rpc
        def rpc(op,args):
            if op=='thread/queue/add':raise BridgeFault('REJECTED')
            return previous(op,args)
        self.rpc.rpc=rpc
        r=await self.send()
        self.assertEqual(r['stage'],'rejected');self.assertFalse(self.links)
        self.assertFalse(self.d.report(self.tid)['canWake'])
    async def test_worker_without_refresh(self):
        await self.send()
        self.now+=4
        self.desktop.close()
        self.desktop=tw.nb.Desktop(lambda:self.rpc);self.d=self.desktop.delivery
        self.d.worker=threading.Thread(target=self.d.loop,daemon=True);self.d.worker.start()
        for i in range(30):
            time.sleep(.015)
            with self.desktop.serial:
                if self.d.report(self.tid)['probed']:break
        self.now+=5;self.d.changes.set()
        for i in range(30):
            if self.links:break
            time.sleep(.015)
        self.assertEqual(self.links,[self.tid])
        self.assertEqual(len(self.rpc.sent),1)
if __name__=='__main__':unittest.main()
