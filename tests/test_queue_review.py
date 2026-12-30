"""Local-only tests. No real conversations, user files or network."""
import hashlib, io, unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import test_135 as old
import test_workspace as tw
from native_bridge import BridgeFault


class QueueReview(unittest.IsolatedAsyncioTestCase):
    asyncSetUpBase = old.Controls135.asyncSetUpBase
    asyncTearDown = old.Controls135.asyncTearDown
    post = old.Controls135.post
    queue_view = old.Controls135.queue_view
    q = old.Controls135.q

    async def asyncSetUp(self):
        await old.Controls135.asyncSetUp(self)
        self.queue.clear()
        original=self.rpc.rpc
        def rpc(op,data):
            if op=='thread/queue/add':
                entry=dict(id=tw.uid(),clientUserMessageId=data['clientUserMessageId'],input=data['input'])
                self.queue.append(entry)
                return {'queuedSubmission':entry}
            return original(op,data)
        self.rpc.rpc=rpc
        self.files=[]
        self.colors=['red','blue']
        for color in self.colors:
            buf=io.BytesIO()
            Image.new('RGB',(50,24),color).save(buf,'PNG',compress_level=0)
            body=buf.getvalue()
            self.files.append((dict(id=tw.uid(),name='screenshot.png',type='image/png',
                        size=len(body),sha256=hashlib.sha256(body).hexdigest()),body))
        self.assertEqual(self.files[0][0]['size'],self.files[1][0]['size'])
        await self.enqueue(self.files)

    async def enqueue(self,files):
        self.mid=tw.uid()
        await self.post('upload/begin',id=self.tid,mid=self.mid,text='caption',files=[f for f,_ in files])
        for f,raw in files:await tw.Workspace.block(self,f['id'],raw)
        await self.post('send',id=self.tid,mid=self.mid,text='caption',attachments=True)

    def query(self,view,index=0,mode='view'):
        row=view['items'][0]
        return dict(id=self.tid,revision=view['revision'],queueItem=row['id'],
                    attachment=row['attachments'][index]['preview'],mode=mode)

    async def verify_image(self,args,color):
        resp=await self.a.post('/api/output',json=args)
        self.assertEqual(resp.status_code,200)
        self.assertIn('no-store',resp.headers['cache-control'])
        self.assertEqual(resp.headers['content-type'],'image/jpeg')
        with Image.open(io.BytesIO(resp.content)) as im:
            r,_,b=im.getpixel((5,5))
            self.assertGreater(r if color=='red' else b,200)

    async def test_same_name_multiple_images_edit_order_and_reorder(self):
        v=await self.queue_view()
        a,b=v['items'][0]['attachments']
        self.assertNotEqual(a['preview'],b['preview'])
        self.assertNotEqual(a['thumb'],b['thumb'])
        self.assertNotIn(str(self.root),str(v))
        for i,color in enumerate(self.colors):
            for mode in ('thumb','view'):await self.verify_image(self.query(v,i,mode),color)
        edit=await self.q(item=v['items'][0]['id'],text='new caption')
        oldtext=self.queue[0]['input'][0]['text']
        paths=self.queue[0]['input'][1:]
        await self.post('queue/change',**edit)
        self.assertEqual(self.queue[0]['input'][1:],paths)
        self.assertEqual(self.queue[0]['input'][0]['text'],'new '+oldtext)
        self.assertEqual([hashlib.sha256(Path(p['path']).read_bytes()).hexdigest() for p in paths],
                         [f['sha256'] for f,_ in self.files])
        fresh=await self.queue_view()
        self.assertEqual(fresh['items'][0]['attachments'],[a,b])
        await self.enqueue([self.files[1]])
        self.assertEqual((await self.post('output',409,**self.query(v)))['error'],'QUEUE_CHANGED')
        await self.post('queue/change',**await self.q('reorder',order=[self.queue[1]['id'],self.queue[0]['id']]))
        await self.verify_image(self.query(await self.queue_view()),'blue')

    async def test_private_scope_invalidation_and_no_native_paths(self):
        v=await self.queue_view()
        for changes in [dict(attachment=tw.uid()),dict(queueItem='wrong'),dict(mode='original'),
                        dict(revision='bad'),dict(path='bogus')]:
            resp=await self.a.post('/api/output',json={**self.query(v),**changes})
            self.assertIn(resp.status_code,(400,404,409))
        args=self.query(v)
        self.assertEqual((await self.b.post('/api/output',json=args)).status_code,409)
        other=await self.post('queue',client=self.b,id=self.tid)
        self.assertNotIn('preview',other['items'][0]['attachments'][0])
        self.queue[0]['input'][1:]=self.queue[0]['input'][1:][::-1]
        self.assertNotIn('preview',(await self.queue_view())['items'][0]['attachments'][0])
        self.queue[0]['input'][1]['path']='private local file'
        self.assertNotIn('private local file',str(await self.queue_view()))
        self.queue.clear()
        self.assertEqual((await self.post('output',409,**args))['error'],'QUEUE_CHANGED')

    async def test_mismatched_image_and_missing_thumbnail(self):
        v=await self.queue_view()
        f=Path(self.queue[0]['input'][1]['path'])
        f.with_suffix('.thumb.jpg').unlink()
        self.assertNotIn('thumb',(await self.queue_view())['items'][0]['attachments'][0])
        await self.verify_image(self.query(v,0,'thumb'),'red')
        f.write_bytes(self.files[1][1])
        self.assertEqual((await self.post('output',409,**self.query(v)))['error'],'OUTPUT_CHANGED')
        f.unlink()
        self.assertEqual((await self.post('output',409,**self.query(v)))['error'],'OUTPUT_MISSING')
        self.assertTrue((await self.queue_view())['items'][0]['editable'])

    async def test_queue_changes_during_image_read(self):
        view=await self.queue_view()
        saved=self.desktop.uploads.queue_preview
        def moved(*args):
            payload=saved(*args)
            self.queue.clear()
            return payload
        with patch.object(self.desktop.uploads,'queue_preview',side_effect=moved):
            self.assertEqual((await self.post('output',409,**self.query(view)))['error'],'QUEUE_CHANGED')

    async def status(self,edit):
        return (await self.post('queue',id=self.tid,editReceipt=edit['request']))['receipt']['state']

    async def test_ack_lost_and_conflict(self):
        edit=await self.q(item=self.queue[0]['id'],text='new caption')
        self.assertEqual(await self.status(edit),'missing')
        await self.post('queue/change',**edit)
        self.assertEqual(await self.status(edit),'confirmed')
        self.assertTrue((await self.post('queue/change',**edit))['duplicate'])
        await self.post('queue',409,client=self.b,id=self.tid,editReceipt=edit['request'])
        self.queue[0]['input'][0]['text']='later caption'
        self.assertEqual(await self.status(edit),'superseded')
        self.queue.clear()
        self.assertEqual(await self.status(edit),'confirmed_left')
        self.assertEqual(self.operations,['thread/queue/update'])

    async def test_fail_after_native_commit_before_local_confirmation(self):
        edit=await self.q(item=self.queue[0]['id'],text='new caption')
        with patch.object(self.desktop.controls,'complete',side_effect=BridgeFault('TIMEOUT')):
            self.assertEqual((await self.post('queue/change',409,**edit))['error'],'CONTROL_CHECK')
        self.assertEqual(await self.status(edit),'matched')
        self.queue[0]['clientUserMessageId']=tw.uid()
        self.assertEqual(await self.status(edit),'unconfirmed')
        self.queue.clear()
        self.assertEqual(await self.status(edit),'left')
        self.assertEqual(self.operations,['thread/queue/update'])
