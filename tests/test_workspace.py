import unittest,sys,tempfile,time,hashlib,io,secrets,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from unittest.mock import patch
from PIL import Image
import grant_store,mobile,native_bridge as nb,private_store as ps,security,mobile_files as files
from library import project_key

def uid():return str(uuid.uuid4())
class FakeRPC:
    def __init__(self,folder):
        self.folder=folder
        self.rows=[dict(id=uid(),source='vscode',name=None,preview='secret-text',cwd=folder,updatedAt=1735),
                   dict(id=uid(),source='vscode',name='Second',cwd=folder),
                   dict(id=uid(),source='subAgent',name='hidden agent',cwd=folder),
                   dict(id=uid(),source='cli',name='hidden child',parentThreadId=uid(),cwd=folder)]
        self.sent=[];self.started=[]
    def rpc(self,method,args):
        if method=='project/list':return {'data':[]}
        if method=='thread/list':
            assert args['archived']==False and args['currentAccountOnly']==True
            return dict(data=[x for x in self.rows if 'includedThreadIds' not in args or x['id'] in args['includedThreadIds']])
        if method=='thread/read':
            return dict(thread=next(x for x in self.rows if x['id']==args['threadId']))
        if method=='thread/start':
            assert args['cwd']==self.folder
            self.started.append(args)
            t=dict(id=uid(),source='vscode',cwd=self.folder,ephemeral=False)
            self.rows.append(t)
            return {'thread':t}
        if method=='thread/queue/add':
            self.sent.append(args)
            return {'queuedSubmission':dict(id='queue-1',clientUserMessageId=args['clientUserMessageId'])}
        return {'data':[]}
    def close(self):pass

class Workspace(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.patches=[patch.object(module,'HOME',self.root) for module in [grant_store,mobile,nb,ps,security,files]]
        for p in self.patches:p.start()
        self.rpc=FakeRPC(str(self.root));self.desktop=nb.Desktop(lambda:self.rpc)
        self.tid=self.rpc.rows[0]['id']
        self.ip='192.0.2.10';self.host=self.ip+':18463';self.origin='https://'+self.host
        ps.write('login.dat',{'epoch':'sample'});ps.write('host.dat',dict(name='test.local',addresses=[self.ip]))
        ps.write('threads.dat',[nb.select_item(self.rpc.rows[0])])
        self.site=mobile.Site({self.ip:dict(kind='home',network='192.0.2.0/24')},desktop=self.desktop)
        self.clients=[]
        devices={}
        for i in range(2):
            c=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.site.app,client=('192.0.2.41',8888)),
                base_url=self.origin,headers={'Origin':self.origin,'X-Mobile':'1'})
            key=secrets.token_urlsafe(40);devices[ps.sha(key)]=dict(epoch='sample',host=self.host,expires=int(time.time())+3600)
            ps.write('devices.dat',devices)
            c.cookies.set(security.COOKIE,key)
            c.headers['X-Session']=self.site.gate.new_session(self.host,key,'password','sample')
            self.clients.append(c)
        self.a,self.b=self.clients
        self.mid=uid()
    async def asyncTearDown(self):
        for c in self.clients:await c.aclose()
        self.desktop.close()
        for p in reversed(self.patches):p.stop()
        self.tmp.cleanup()

    async def post(self,endpoint,status=200,client=None,**data):
        res=await (client or self.a).post('/api/'+endpoint,json=data)
        self.assertEqual(res.status_code,status,res.text[:120])
        return res.json()
    async def block(self,f,body,start=0,code=200,client=None,checksum=None):
        r=await (client or self.a).post('/api/upload/chunk',headers={'X-Message':self.mid,'X-File':f,
                  'X-Offset':str(start),'Content-Type':'application/octet-stream','X-Sha256':checksum or hashlib.sha256(body).hexdigest()},content=body)
        self.assertEqual(code,r.status_code,r.text[:96]);return r.json()
    async def begin(self,items,code=200):
        return await self.post('upload/begin',code,id=self.tid,mid=self.mid,files=items)
    async def send(self,code=200):
        return await self.post('send',code,id=self.tid,mid=self.mid,text='read both',attachments=True)

    async def test_shared_selection_privacy(self):
        data=await self.post('catalog')
        self.assertNotIn('secret-text',str(data));self.assertNotIn('hidden',str(data))
        self.assertEqual(len(data['catalog']),2)
        v=data['version'];other=self.rpc.rows[1]['id']
        await self.post('selection',409,ids=[self.rpc.rows[2]['id']],action='add',version=v)
        current=await self.post('selection',ids=[other],action='add',version=v)
        self.assertEqual(len((await self.post('list',client=self.b))['threads']),2)
        await self.post('selection',409,client=self.b,ids=[other],action='remove',version=v)
        await self.post('selection',client=self.b,ids=[other],action='remove',version=current['version'])
        await self.post('messages',409,id=other)
        self.assertEqual(len((await self.post('list'))['threads']),1)
    async def test_create_restricted_and_idempotent(self):
        data=await self.post('catalog')
        args=dict(mid=uid(),version=data['version'],title='new')
        await self.post('create',409,project='C:/',**args)
        r=await self.post('create',project=data['projects'][0]['id'],**args)
        self.assertEqual(r['created'],(await self.post('create',project=data['projects'][0]['id'],**args))['created'])
        self.assertEqual(len(self.rpc.started),1)
    async def test_files_resume_and_send_once(self):
        stream=io.BytesIO();Image.new('RGB',(28,36),'orange').save(stream,'PNG')
        pic=stream.getvalue();doc=b'plain test'
        items=[dict(id=uid(),size=len(pic),name='测试.png'),dict(id=uid(),size=len(doc),name='README.txt')]
        await self.begin(items)
        f=items[0]['id']
        await self.block(f,pic[:7]);await self.block(f,pic[:7],code=409)
        await self.block(f,pic[7:],7,code=409,checksum='wrong')
        await self.block(f,pic[7:],7,code=409,client=self.b)
        await self.send(409);self.assertFalse(self.rpc.sent)
        self.assertEqual((await self.begin(items))['files'][0]['offset'],7)
        await self.block(f,pic[7:],7);await self.block(items[1]['id'],doc)
        for expected in (False,True):self.assertEqual((await self.send())['duplicate'],expected)
        self.assertEqual(len(self.rpc.sent),1)
        parts=self.rpc.sent[0]['input']
        self.assertEqual(parts[1]['type'],'localImage')
        self.assertIn('README.txt',parts[0]['text'])
        self.assertEqual(Path(parts[1]['path']).read_bytes(),pic)
        self.assertEqual(len(list((self.root/'Attachments').rglob('*.txt'))),1)
        self.assertTrue(self.desktop.uploads.describe(self.tid,self.mid)[0]['thumb'].startswith('data:image/jpeg'))
        self.assertFalse(self.desktop.uploads.describe(uid(),self.mid))
    async def test_limits(self):
        valid=dict(id=uid(),name='x.csv',size=40)
        for f in [dict(valid,size=0),dict(valid,name='x.exe'),dict(valid,name='../a.txt'),dict(valid,size=100000001)]:
            await self.begin([f],409)
        await self.begin([dict(valid,id=uid()) for i in range(11)],409)
        await self.begin([dict(valid,id=uid(),size=90_000_000) for i in range(3)],409)
        self.assertEqual(len(files.normalized([dict(valid,id=uid(),size=100_000_000) for i in range(2)])),2)
    async def test_cancel_and_auth(self):
        f=uid();await self.begin([dict(name='one.pdf',size=9,id=f)])
        await self.block(f,b'test')
        await self.post('upload/cancel',409,mid=self.mid,client=self.b)
        await self.post('upload/cancel',mid=self.mid)
        self.assertFalse(list(self.root.rglob('*.part')))
        await self.send(409);self.assertFalse(self.rpc.sent)
        self.a.headers.pop('X-Session')
        await self.post('catalog',401)
        await self.block(f,b'data',code=401)
    async def test_corruption_or_image_disguise(self):
        f=uid();await self.begin([dict(name='false.png',size=4,id=f)])
        await self.block(f,b'fake')
        self.assertEqual((await self.send(409))['error'],'IMAGE')
        next(self.root.rglob('*.part')).write_bytes(b'edit')
        self.assertEqual((await self.send(409))['error'],'CHECKSUM')
        self.assertFalse(self.rpc.sent)
if __name__=='__main__':unittest.main()
