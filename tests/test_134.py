"""Isolated 1.3.4 checks. No Windows activation, no device or real Codex session."""
import unittest,hashlib,time
import test_workspace as tw
from library import snapshot
from native_bridge import BridgeFault
from watch_mobile import identity

def manifest(payload=b'test',name='sample.txt'):
    return dict(id=tw.uid(),name=name,type='text/plain',size=len(payload),sha256=hashlib.sha256(payload).hexdigest())

class Upgrade(unittest.IsolatedAsyncioTestCase):
    asyncSetUp=tw.Workspace.asyncSetUp
    asyncTearDown=tw.Workspace.asyncTearDown
    post=tw.Workspace.post
    begin=tw.Workspace.begin
    block=tw.Workspace.block
    send=tw.Workspace.send
    def history(self,rows,flags=None):
        original=self.rpc.rpc
        self.rpc.rows[0]['status']={'type':'active','activeFlags':flags or []}
        def call(op,a):
            if op=='thread/turns/list':return {'data':rows}
            return original(op,a)
        self.rpc.rpc=call
    def refresh(self):
        i=self.desktop.inbox;i.last=0;i.due.clear()
        i.refresh(snapshot())
    async def test_worker_after_first_delivery_restarts_and_terminal_sticks(self):
        await self.post('send',id=self.tid,mid=self.mid,text='body')
        a=dict(id=tw.uid(),startedAt=1030,status='inProgress',items=[dict(type='userMessage',clientId=self.mid)])
        self.history([a]);self.refresh()
        self.assertEqual(self.desktop.delivery.report(self.tid)['stage'],'delivered')
        self.desktop.close()
        self.desktop=tw.nb.Desktop(lambda:self.rpc)
        a.update(status='completed',completedAt=1080);self.refresh()
        self.assertEqual(self.desktop.delivery.report(self.tid)['phase'],'done')
        self.assertEqual(self.desktop.delivery.report(self.tid)['ended'],1080)
        a.update(status='inProgress',completedAt=None);self.refresh()
        self.assertEqual(self.desktop.tasks.history(self.tid,lambda:True)['tasks'][0]['phase'],'done')
        self.assertEqual(len(self.rpc.sent),1)
    async def test_windows_input_approval_and_interruption(self):
        a=dict(id=tw.uid(),startedAt=25,status='interrupted',items=[])
        self.history([a],['waitingOnApproval']);self.refresh()
        async def record():return (await self.post('tasks',id=self.tid))['tasks'][0]
        self.assertEqual((await record())['phase'],'approval')
        self.rpc.rows[0]['status']['activeFlags']=['waitingOnUserInput'];self.refresh()
        self.assertEqual((await record())['phase'],'input')
        self.assertNotIn('created',await record())
        a.update(completedAt=60);self.refresh()
        self.assertEqual((await record())['phase'],'stopped')
        self.assertFalse(self.rpc.sent)
    async def test_unauthorized_tasks_cannot_be_read(self):
        await self.post('tasks',409,id=self.rpc.rows[1]['id'])
        await self.post('rename',409,id=self.rpc.rows[1]['id'],title='x',expected='Second')
    async def test_bound_payload_changed_message_or_owner(self):
        d=dict(id=self.tid,mid=self.mid,text='body')
        await self.post('send',**d)
        await self.post('send',409,**{**d,'text':'changed'})
        await self.post('send',409,**d,client=self.b)
        self.assertEqual((await self.post('message-status',**d,files=[]))['stage'],'queued')
        self.assertEqual(len(self.rpc.sent),1)
    async def test_attachment_recovery_and_fingerprint(self):
        f=manifest();d=dict(id=self.tid,mid=self.mid,text='read both',files=[f])
        self.assertEqual((await self.post('message-status',**d))['stage'],'absent')
        await self.begin([f]);await self.block(f['id'],b'te')
        u=self.desktop.uploads;b=u.find(self.mid);p=u.partial(b,b['files'][0])
        with p.open('ab') as out:out.write(b'XX')
        self.assertEqual((await self.begin([f]))['files'][0]['offset'],2)
        await self.block(f['id'],b'st',2)
        await self.send()
        for k,v in [('size',3),('type','image/jpeg'),('name','changed.txt'),('sha256','f'*64)]:
            r=await self.post('message-status',409,**{**d,'files':[{**f,k:v}]})
            self.assertEqual(r['error'],'PAYLOAD')
        self.assertTrue((await self.send())['duplicate'])
        self.assertEqual(len(self.rpc.sent),1)
    async def test_unchanged_size_changed_content(self):
        f=manifest();await self.begin([f]);await self.block(f['id'],b'fake')
        await self.send(409);self.assertFalse(self.rpc.sent)
    async def test_same_phone_other_connection(self):
        devices=tw.ps.read('devices.dat')
        for value in devices.values():value['androidId']='mock-device'
        tw.ps.write('devices.dat',devices)
        for c in self.clients:c.headers['X-Session']=self.site.gate.new_session(self.host,c.cookies.get(tw.security.COOKIE),'password','sample')
        f=manifest();await self.begin([f]);await self.block(f['id'],b'test',client=self.b)
        await self.send()
        a=await self.post('message-status',client=self.b,id=self.tid,mid=self.mid,text='read both',files=[f])
        self.assertTrue(a['duplicate'])
    async def test_receipt_not_limited_to_recent_12(self):
        d=dict(id=self.tid,mid=self.mid,text='first')
        await self.post('send',**d)
        for i in range(15):await self.post('send',id=self.tid,mid=tw.uid(),text=str(i))
        self.assertTrue((await self.post('message-status',files=[],**d))['duplicate'])
        self.assertEqual(len(self.rpc.sent),16)
    def branch_fixture(self,fail=False,bad=False):
        calls=[];old=self.rpc.rpc
        self.rpc.rows[0]['name']='Original'
        rows=[dict(id=tw.uid(),status='inProgress'),dict(id=tw.uid(),status='completed',completedAt=120)]
        def call(op,a):
            if op=='thread/turns/list':return dict(data=rows)
            if op=='thread/fork':
                self.assertTrue(a['excludeTurns'] and a['deferGoalContinuation'])
                self.assertFalse(a['attachToSource'] or a['ephemeral'])
                self.assertEqual(a['lastTurnId'],rows[1]['id']);calls.append(a)
                item=dict(self.rpc.rows[0],id=tw.uid(),forkedFromId=tw.uid() if bad else self.tid)
                self.rpc.rows.append(item);return dict(thread=item)
            if op=='thread/name/set':
                if fail:raise BridgeFault('TIMEOUT')
                next(x for x in self.rpc.rows if x['id']==a['threadId'])['name']=a['name'];return {}
            return old(op,a)
        self.rpc.rpc=call
        return rows,calls
    async def test_fork_inclusive_and_idempotent(self):
        rows,calls=self.branch_fixture()
        d=dict(id=self.tid,title='Branch',requestId=tw.uid())
        await self.post('fork',409,turn=rows[0]['id'],**d)
        t=await self.post('fork-point',id=self.tid)
        a=await self.post('fork',turn=t['id'],**d)
        b=await self.post('fork',turn=t['id'],**d)
        self.assertEqual(a['created'],b['created']);self.assertEqual(len(calls),1)
        self.assertTrue(a['named']);self.assertEqual(len(a['threads']),2)
        self.assertFalse(self.rpc.sent)
    async def test_wrong_parent_never_added_or_forked_twice(self):
        rows,calls=self.branch_fixture(bad=True)
        d=dict(id=self.tid,title='Branch',turn=rows[1]['id'],requestId=tw.uid())
        for _ in range(2):await self.post('fork',409,**d)
        self.assertEqual(len(calls),1);self.assertEqual(len(snapshot()['threads']),1)
    async def test_name_failure_does_not_lose_branch(self):
        rows,calls=self.branch_fixture(fail=True)
        d=dict(id=self.tid,title='Branch',turn=rows[1]['id'],requestId=tw.uid())
        for _ in range(2):self.assertFalse((await self.post('fork',**d))['named'])
        self.assertEqual(len(calls),1);self.assertEqual(len(snapshot()['threads']),2)
    async def test_rename_detects_conflict_and_refreshes(self):
        self.branch_fixture()
        await self.post('rename',409,id=self.tid,title='After',expected='stale')
        result=await self.post('rename',id=self.tid,title='After',expected='Original')
        self.assertEqual(result['threads'][0]['title'],'After')
        self.assertEqual(self.rpc.rows[0]['name'],'After')
        self.rpc.rows[0]['name']='Desktop';self.refresh()
        self.assertEqual((await self.post('list'))['threads'][0]['title'],'Desktop')
        self.assertFalse(self.rpc.sent)

    async def test_new_upload_binds_prompt_before_first_byte(self):
        f=manifest();q=dict(id=self.tid,mid=self.mid,files=[f],text='read both')
        await self.post('upload/begin',**q)
        await self.post('upload/begin',409,**{**q,'text':'different'})
        await self.block(f['id'],b'test')
        await self.post('send',409,id=self.tid,mid=self.mid,text='different',attachments=True)
        self.assertFalse(self.rpc.sent)
        self.assertEqual((await self.send())['stage'],'queued')
        self.assertEqual((await self.post('message-status',**q))['stage'],'queued')
    async def test_only_approved_queue_metadata(self):
        self.desktop.inbox.pending[self.tid]=[{'id':tw.uid(),'clientUserMessageId':tw.uid(),'input':'private'}]
        row=(await self.post('tasks',id=self.tid))['tasks'][0]
        self.assertEqual(row['queue_pos'],1);self.assertNotIn('private',str(row))
        self.assertNotIn('created',row)
