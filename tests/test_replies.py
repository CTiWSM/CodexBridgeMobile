"""Synthetic completed turns and local artifacts in an isolated account."""
import io,os,time,uuid,base64,unittest
from pathlib import Path
from unittest.mock import patch
import test_workspace as tw
from PIL import Image
from inbox import final_stamp,phase
import output_files as of
import private_store as ps
from native_bridge import BridgeFault,visible
from output_render import render

def done(ts,txt="ok",tid=None):
    return dict(id=tid or tw.uid(),status='completed',completedAt=ts,
         items=[dict(id=tw.uid(),type='agentMessage',phase='final_answer',text=txt,completedAtMs=ts*1000+50)])

class Replies(unittest.IsolatedAsyncioTestCase):
    asyncSetUp=tw.Workspace.asyncSetUp
    asyncTearDown=tw.Workspace.asyncTearDown
    post=tw.Workspace.post

    def test_timestamps(self):
        r=done(500);self.assertEqual(final_stamp(r)[0],500050)
        del r['items'][0]['completedAtMs'];self.assertEqual(final_stamp(r)[0],500000)
        for what in ['commentary','partial_answer']:
            r['items'][0]['phase']=what;self.assertIsNone(final_stamp(r))
        for state in ['failed','inProgress','interrupted']:
            r=done(600);r['status']=state;self.assertIsNone(final_stamp(r))
        self.assertEqual(phase({'status':'interrupted','completedAt':None}),'running')
        self.assertEqual(phase({'status':'failed','completedAt':3}),'failed')

    async def test_auto_order_and_unread(self):
        original=self.rpc.rpc;other=self.rpc.rows[1]['id']
        tw.grant_store.save_grants([self.rpc.rows[0]|{'title':'first'},self.rpc.rows[1]|{'title':'second'}],ps.stamp('threads.dat'))
        revision=ps.stamp('threads.dat')
        history={self.tid:[done(100)],other:[done(200)]};queue=[]
        def rpc(op,args):
            if op=='thread/turns/list':return dict(data=history[args['threadId']])
            if op=='thread/queue/list':return dict(data=queue if args['threadId']==self.tid else [])
            return original(op,args)
        self.rpc.rpc=rpc
        async def view():
            self.desktop.inbox.last=0
            return (await self.post('list'))['threads']
        self.assertEqual((await view())[0]['id'],other)
        queue.append({'id':'mock'})
        history[self.tid].insert(0,dict(id='wait',status='inProgress',items=[dict(type='agentMessage',phase='commentary',text='busy')]))
        self.rpc.rows[0]['updatedAt']=2000
        rows=await view();self.assertEqual(rows[0]['id'],other);self.assertEqual(rows[-1]['task'],'running')
        self.assertTrue(rows[-1]['queued'])
        history[self.tid][0]=done(300);self.rpc.rows[0]['updatedAt']=2001;queue.clear()
        fresh=(await view())[0];self.assertEqual(fresh['id'],self.tid);self.assertTrue(fresh['unread'])
        await self.post('read-receipt',id=self.tid,replyKey='old')
        self.assertTrue((await view())[0]['unread'])
        await self.post('read-receipt',id=self.tid,replyKey=fresh['replyKey'])
        self.assertFalse((await view())[0]['unread'])
        self.assertEqual(ps.stamp('threads.dat'),revision)

    async def test_reply_to_download_and_replace(self):
        with patch.object(of,'HOME',self.root):
            pictures=self.root/'Attachments';pictures.mkdir()
            pic=pictures/'示例 图片.png';text=pictures/'notes.md'
            Image.new('RGB',(920,640),'seagreen').save(pic);text.write_text('sample <script>1</script>',encoding='utf8')
            current=done(88,'![chart](</'+pic.as_posix()+'>)\n\n[notes](<'+text.as_posix()+'>)')
            raw=visible(current)
            self.desktop.outputs.decorate(self.tid,str(pictures),current,raw)
            images,doc=raw['messages'][-1]['outputs']
            async def req(k,mode='original',tid=None,c=None):
                return await (c or self.a).post('/api/output',json=dict(key=k,mode=mode,id=tid or self.tid))
            self.assertEqual((await req(images['key'])).content,pic.read_bytes())
            thumb=await req(images['key'],'thumb')
            self.assertEqual(thumb.status_code,200)
            self.assertLessEqual(max(Image.open(io.BytesIO(thumb.content)).size),640)
            self.assertEqual((await req(doc['key'],'text')).text,text.read_text())
            self.assertEqual((await req(doc['key'],tid=tw.uid())).status_code,409)
            self.assertEqual((await req(str(text))).status_code,409)
            text.write_text('replaced',encoding='utf8')
            self.assertEqual((await req(doc['key'])).json()['error'],'OUTPUT_CHANGED')
            pic.unlink()
            self.assertEqual((await req(images['key'])).json()['error'],'OUTPUT_MISSING')
            self.b.headers.pop('X-Session')
            self.assertEqual((await req(images['key'],c=self.b)).status_code,401)

    def test_protection(self):
        for path in [r'C:\fixtures\profile\.ssh\id_ed25519',r'C:\a\secret.key',r'C:\a\token.txt',r'D:\a\..\b.docx',
                     r'C:\fixtures\profile\.codex\auth.json',r'D:\Tools\API\local.txt',r'D:\run.exe',r'D:\X\file.png:stream',r'\\host\share\item.pdf']:
            self.assertRaises(BridgeFault,of.policy,path)
        self.assertEqual(of.policy(r'D:\Research\论文 2.docx'),r'D:\Research\论文 2.docx')
        self.assertFalse(of.references('https://example.com/doc.pdf',r'C:\tests'))
        self.assertEqual(len(of.references('[a](<D:/Q%20A/report.pdf>) [b](<D:/Q A/report.pdf>)',r'C:\tests')),1)
        with patch.object(of,'HOME',self.root):
            directory=self.root/'Attachments';directory.mkdir()
            src=directory/'example.txt';src.write_bytes(b'-----BEGIN '+b'PRIVATE KEY-----\n')
            self.assertRaises(BridgeFault,of.open_checked,str(src))
            src.write_bytes(b'safe');os.link(src,directory/'link.txt')
            self.assertRaises(BridgeFault,of.open_checked,str(src))

    def test_native_image(self):
        png=io.BytesIO();Image.new('RGB',(20,18),'salmon').save(png,'PNG')
        item={'type':'imageGeneration','status':'completed','id':'image-a','imageRef':{'sourceKey':'source'}}
        raw={'id':'turn-a','status':'completed','items':[item]}
        viewed=visible(raw);self.desktop.outputs.decorate(self.tid,str(self.root),raw,viewed)
        f=viewed['messages'][0]['outputs'][0]
        def rpc(op,params):
            self.assertEqual(op,'thread/images/read');self.assertEqual(params['sourceKey'],'source')
            return {'result':base64.b64encode(png.getvalue()).decode()}
        self.rpc.rpc=rpc
        data,typ,head=self.desktop.outputs.preview(self.tid,f['key'],'view',0)
        self.assertEqual(typ,'image/jpeg');self.assertEqual(head['X-Pixels'],'20 × 18')
        self.assertTrue(data.startswith(b'\xff\xd8'))

    def test_pdf_and_svg(self):
        doc=io.BytesIO();Image.new('RGB',(300,210),'white').save(doc,'PDF',save_all=True,
                    append_images=[Image.new('RGB',(340,201),'teal')])
        doc.seek(0)
        out,kind,headers=render(doc,len(doc.getvalue()),'a.pdf','pdf','page',1)
        self.assertEqual(headers['X-Page-Count'],'2')
        self.assertTrue(out.startswith(b'\xff\xd8'))
        svg=b'<svg xmlns="http://www.w3.org/2000/svg" width="30" height="18"><rect width="25" height="12" fill="black"/></svg>'
        self.assertTrue(render(io.BytesIO(svg),len(svg),'a.svg','image','thumb',0)[0])
        for tag in ['image href="file:///C:/x"','script','foreignObject']:
            raw=('<svg xmlns="http://www.w3.org/2000/svg"><'+tag+'/></svg>').encode()
            self.assertRaises(BridgeFault,render,io.BytesIO(raw),len(raw),'a.svg','image','view',0)
if __name__=='__main__':unittest.main()
