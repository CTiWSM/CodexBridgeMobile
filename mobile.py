"""HTTPS UI for opt-in Windows Codex sessions. No LAN filesystem, SSH or shell endpoint."""
import asyncio,contextlib,ipaddress,json,os,ssl,socket,threading,time,re,sys
from pathlib import Path
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse,FileResponse,StreamingResponse,Response
from urllib.parse import quote
from starlette.routing import Route
from starlette.requests import Request
from private_store import HOME,ROOT,read,write,PORT,sha
from native_bridge import Desktop,BridgeFault
from security import Gate,COOKIE
from biometric import Fingerprints,Denied
from library import Library,snapshot
from mobile_files import CHUNK
from networks import addresses,still_bound
import discovery
from pairing import Broker,valid_invite
from reading import MessageSearch
from watch_mobile import Signals,shared_reader
from desktop_questions import device_allowed

PUBLIC=ROOT/'web'
ASSETS={'downloads.js','math.js','results.css','i18n.js','transport.js','','index.html','style.css','app.js','workspace.js','workspace.css','view.js','view.css','desk.js','desk.css','operations.js','outbox.js','upgrade.css','studio.js','queue-review.js','composer.js','studio.css','questions.js','questions.css','sw.js','manifest.webmanifest','icon192.png','icon512.png',
        'markdown-it/markdown-it.min.js','dompurify/purify.min.js','katex/katex.min.js',
        'katex/contrib/auto-render.min.js','katex/katex.min.css'}
SECURITY={'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Frame-Options':'DENY',
 'Cross-Origin-Opener-Policy':'same-origin','Cross-Origin-Resource-Policy':'same-origin',
 'Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data: blob:; font-src 'self'; object-src 'none'; base-uri 'none'; frame-src 'none'; frame-ancestors 'none'; form-action 'none'",
 'Permissions-Policy':'camera=(), microphone=(), geolocation=(), usb=(), payment=()',
 'X-Content-Type-Options':'nosniff'}
def now():return int(time.time())
def issue(msg,status=400):return JSONResponse({'error':msg},status_code=status)

class Site:
    def __init__(self,routes,gate=None,desktop=None):
        self.routes=routes
        self.host=read('host.dat')
        self.gate=gate or Gate()
        self.broker=Broker(self.gate)
        self.fingerprints=Fingerprints(self.gate)
        self.desktop=desktop or Desktop()
        self.library=Library(self.desktop) if hasattr(self.desktop,'serial') else None
        self.search=MessageSearch(self.desktop)
        self.signals=Signals(self.desktop)
        self.notifying=asyncio.Semaphore(2)
        self.searching=asyncio.Semaphore(1)
        self.upload_capacity=asyncio.Semaphore(2)
        self.output_slots=asyncio.Semaphore(2)
        self.stats_view={'thumb':0,'view':0,'text':0,'page':0,'original':0}
        self.capacity=asyncio.Semaphore(4)
        self.last={}
        self.stats={'started':now(),'shell':0,'pair':0,'login':0,'read':0,'queue':0,'render':0,'logout':0}
        self.stats.update(bio_start=0,bio_enable=0,bio_login=0,bio_disable=0,bio_deny=0)
        self.stats.update(catalog=0,added=0,removed=0,created=0,upload=0,attached=0)
        self.stats.update(search=0,locate=0,watch=0)
        self.window=0
        self.hits={}
        self.app=Starlette(routes=[Route('/{path:path}',self.handle,methods=['GET','POST','HEAD'])])
    def metric(self,key,ip):
        self.stats[key]+=1
        self.stats['last']=now()
        self.stats['route']=self.routes[ip]['kind']
        self.stats['event']=key
        if key!='read' or time.monotonic()-self.window>10:
            self.window=time.monotonic()
            with contextlib.suppress(Exception):write('status.dat',self.stats)
    def hosts(self,ip):
        if self.routes[ip]['kind']=='tailscale':return {ip+':'+str(PORT)}
        permitted={self.host['name']}
        if ip in self.host['addresses'] and self.routes[ip].get('enrolled',ip)==ip:permitted.add(ip)
        return {h+':'+str(PORT) for h in permitted}
    def limit(self,client):
        t=time.monotonic()
        if len(self.hits)>1024:self.hits={k:v for k,v in self.hits.items() if t-v[0]<20}
        if len(self.hits)>2048:return False
        when,count=self.hits.get(client,(t,0))
        if t-when>10:when,count=t,0
        self.hits[client]=when,count+1
        return count<600
    async def handle(self,request):
        try:
            response=await self.dispatch(request)
        except BridgeFault as e:
            code=str(e)
            response=issue(code if code in ('INVALID','DENIED','TIMEOUT','DESKTOP','REJECTED','PAGE','WORKSPACE','UNCERTAIN',
               'PROTECTED','OUTPUT_MISSING','OUTPUT_CHANGED','OUTPUT_EXPIRED','OUTPUT_ACCESS','OUTPUT_FORMAT','OUTPUT_LARGE','OUTPUT_PAGE',
               'UPLOAD','LIMIT','FILE_TYPE','IMAGE','INCOMPLETE','CHECKSUM','SPACE','OFFSET','CONFLICT','CREATE_CHECK','LEGACY','PAYLOAD','FORK_CHECK','FORK_POINT','NAME_CHANGED','NAME_CHECK',
               'QUEUE_CHANGED','LONG_QUEUE','RICH_INPUT','CONTROL_CHECK','OTHER_OWNER','TURN_ENDED','STOP_UNCONFIRMED',
               'WRITER','GOAL','NOT_IDLE','NO_MODELS','MODEL_CHANGED','MODEL_CHECK','QUESTION_STALE','QUESTION_EXPIRED','QUESTION_CHECK',
               'QUESTION_CHANGED','QUESTION_ROUTE','QUESTION_WINDOW','QUESTION_PENDING','QUESTION_FOCUS','QUESTION_CONFLICT') else 'SERVICE',409)
        except Exception:response=issue('SERVICE',503)
        response.headers.update(SECURITY)
        return response
    async def dispatch(self,r:Request):
        host=r.headers.get('host','').lower()
        path=r.path_params['path']
        local=r.scope['server'][0];peer=r.client.host
        if r.scope['scheme']!='https' or local not in self.routes:return issue('HOST',403)
        route=self.routes[local]
        hint=r.headers.get('x-bridge-route')
        if hint is not None:
            # Check the actual authority and receiving interface before mapping the immutable pairing label.
            if (r.method!='POST' or route['kind']!='lan' or host!=local+':'+str(PORT)
                or route.get('enrolled') not in self.host['addresses']
                or hint!=discovery.tag(self.host['pin'],discovery.enrolled(route))):return issue('ROUTE',403)
        elif host not in self.hosts(local):return issue('HOST',403)
        if ipaddress.ip_address(peer) not in ipaddress.ip_network(self.routes[local]['network']):return issue('LAN',403)
        if not self.limit(peer):return issue('RATE',429)
        if r.method in ('GET','HEAD'):
            if path not in ASSETS and not re.fullmatch(r'katex/fonts/KaTeX_[A-Za-z0-9_-]+\.woff2',path):return issue('UNKNOWN',404)
            if not path:path='index.html'
            if path=='index.html':self.metric('shell',local)
            if not (PUBLIC/path).is_file():return issue('UNKNOWN',404)
            mime={'.js':'application/javascript','.css':'text/css','.webmanifest':'application/manifest+json',
                  '.html':'text/html','.png':'image/png','.woff2':'font/woff2'}[Path(path).suffix]
            return FileResponse(PUBLIC/path,media_type=mime)
        chunk=path=='api/upload/chunk'
        if (r.headers.get('origin')!='https://'+host or r.headers.get('x-mobile')!='1'
            or r.headers.get('sec-fetch-site','same-origin')!='same-origin'
            or r.headers.get('content-type','').split(';')[0]!=('application/octet-stream' if chunk else 'application/json')):return issue('ORIGIN',403)
        device=r.cookies.get(COOKIE,'')
        if hint is not None:
            host=discovery.enrolled(route)
            rec=read('devices.dat',{}).get(sha(device))
            if rec and (not rec.get('androidId') or rec.get('host')!=host):return issue('ROUTE',403)
        session=r.headers.get('x-session','')
        if chunk:
            if not await asyncio.to_thread(self.gate.authorize,host,device,session,True):return issue('LOCKED',401)
            if self.upload_capacity.locked():return issue('BUSY',429)
            async with self.upload_capacity:
                try:
                    length=int(r.headers['content-length'])
                    if length<1 or length>CHUNK or 'transfer-encoding' in r.headers:return issue('SIZE',413)
                    offset=int(r.headers['x-offset'])
                    raw=await asyncio.wait_for(r.body(),120)
                    if len(raw)!=length:return issue('SIZE',413)
                except (ValueError,KeyError,asyncio.TimeoutError):return issue('INVALID')
                if not await asyncio.to_thread(self.gate.authorize,host,device,session):return issue('LOCKED',401)
                result=await asyncio.to_thread(self.desktop.uploads.put,r.headers.get('x-message'),r.headers.get('x-file'),
                                      shared_reader(host,device),offset,r.headers.get('x-sha256'),raw)
                return JSONResponse(result)
        try:
            n=int(r.headers['content-length'])
            if n<2 or n>98000 or 'transfer-encoding' in r.headers:return issue('SIZE',413)
            payload=await asyncio.wait_for(r.body(),6)
            if len(payload)!=n:return issue('SIZE',413)
            data=json.loads(payload)
            if not isinstance(data,dict):raise ValueError
        except Exception:return issue('INVALID')
        device=r.cookies.get(COOKIE,'');pair=data.get('pair','')
        if path=='api/identify':
            ticket=valid_invite(host,pair)
            if hint and ticket and not ticket['android']:return issue('ROUTE',403)
            mode='pair' if ticket else await asyncio.to_thread(self.gate.mode,host,device,pair)
            if hint and mode=='paired':
                with contextlib.suppress(Exception):await asyncio.to_thread(discovery.remember,route,peer,sha(device))
            if mode=='pair':self.metric('pair',local)
            profile=await asyncio.to_thread(self.fingerprints.profile,host,device) if mode=='paired' else 'none'
            if ticket and ticket['android']:profile='eligible'
            return JSONResponse({'mode':mode,'biometric':profile,'approve':bool(ticket and ticket['approve']),
                                 **({'route':hint} if hint else {})})
        if path=='api/login':
            if set(data)-{'pair','password','proofs'}:return issue('INVALID')
            ticket=valid_invite(host,pair)
            if hint and ticket and not ticket['android']:return issue('ROUTE',403)
            if ticket:
                code,session,created=await self.broker.join(host,pair,device,data.get('proofs'),data.get('password',''),peer)
            else:
                code,session,created=await asyncio.to_thread(self.gate.login,host,device,pair,data.get('password',''))
            if code!='ok':return issue(code.upper(),429 if code in ('rate','busy') else 403)
            self.metric('login',local)
            reply=JSONResponse({'session':session})
            if created:reply.set_cookie(COOKIE,created,max_age=90*86400,samesite='strict',secure=True,httponly=True,path='/')
            return reply
        session=r.headers.get('x-session','')
        if path.startswith('api/biometric/'):
            try:
                if path=='api/biometric/start' and set(data)=={'action'}:
                    nonce=await asyncio.to_thread(self.fingerprints.begin,host,device,session,data['action'])
                    self.metric('bio_start',local)
                    return JSONResponse({'nonce':nonce})
                if path=='api/biometric/finish' and set(data)=={'action','nonce','public','signature'}:
                    token=await asyncio.to_thread(self.fingerprints.finish,host,device,session,**data)
                    self.metric('bio_login' if token else 'bio_enable',local)
                    return JSONResponse({'session':token} if token else {'ok':True})
                if path=='api/biometric/disable' and data=={}:
                    await asyncio.to_thread(self.fingerprints.disable,host,device,session)
                    self.metric('bio_disable',local)
                    return JSONResponse({'ok':True})
                return issue('INVALID')
            except Denied:
                self.metric('bio_deny',local)
                return issue('BIOMETRIC',403)
        if path=='api/notices/poll' and not data:
            if self.notifying.locked():return issue('BUSY',429)
            async with self.notifying:
                token=r.headers.get('x-notice','')
                previous=r.headers.get('x-known','')
                tracker=getattr(self.desktop,'questions',None)
                try:
                    baseline=getattr(tracker,'generation',0)
                    for n in range(4):
                        if n:
                            for _ in range(12):
                                await asyncio.sleep(1)
                                if (HOME/'stop').exists() or await r.is_disconnected():return issue('SERVICE',503)
                                if baseline!=getattr(tracker,'generation',0):break
                        baseline=getattr(tracker,'generation',0)
                        update=await asyncio.to_thread(self.signals.poll,host,device,token)
                        key=sha(json.dumps(update,sort_keys=True))[:24]
                        if key!=previous or (HOME/'stop').exists():break
                    self.stats['watch']+=1
                    return JSONResponse({**update,'key':key})
                except BridgeFault:return issue('LOCKED',401)
        def allowed(interactive=False):return self.gate.authorize(host,device,session,interactive)
        if not await asyncio.to_thread(allowed,path in ('api/send','api/catalog','api/selection','api/create','api/upload/begin','api/rename','api/fork','api/options/set','api/control/change','api/queue/change','api/questions/answer') or data.get('touch') is True):return issue('LOCKED',401)
        if path=='api/logout':
            self.gate.logout(session);self.metric('logout',local)
            return JSONResponse({'ok':True})
        if path=='api/list':
            inbox=getattr(self.desktop,'inbox',None)
            reader=shared_reader(host,device)
            result=await asyncio.to_thread(inbox.view,reader) if inbox else snapshot()
            if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
            return JSONResponse({**result,'route':self.routes[local]['kind'],'scope':sha('v133|'+reader),'release':'1.7.1',
                'deviceLabel':reader[-8:] if reader.startswith('phone-') else None,
                'directReply':device_allowed(reader),'label':self.routes[local].get('label','LAN')})
        if path=='api/notices/setup' and set(data)=={'on'}:
            return JSONResponse(self.signals.subscribe(host,device,data['on']))
        if path=='api/search' and set(data)<={'id','term','next'}:
            if self.searching.locked():return issue('BUSY',429)
            async with self.searching:
                result=await asyncio.to_thread(self.search.search,data.get('term'),data.get('id'),data.get('next'),shared_reader(host,device),allowed)
                if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                self.metric('search',local)
                return JSONResponse(result)
        if path=='api/locate' and set(data)<={'id','turn','hit'}:
            if self.searching.locked():return issue('BUSY',429)
            async with self.searching:
                result=await asyncio.to_thread(self.search.locate,data.get('id'),data.get('hit'),data.get('turn'),shared_reader(host,device),allowed)
                if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                self.metric('locate',local)
                return JSONResponse(result)
        if path=='api/read-receipt' and set(data)=={'id','replyKey'}:
            ok=await asyncio.to_thread(self.desktop.inbox.seen,shared_reader(host,device),data['id'],data['replyKey'])
            return JSONResponse({'ok':ok})
        if path=='api/output' and set(data)=={'id','queueItem','attachment','revision','mode'}:
            if data.get('mode') not in ('thumb','view'):return issue('INVALID')
            if self.output_slots.locked():return issue('BUSY',429)
            async with self.output_slots:
                binary,mime,headers=await asyncio.to_thread(self.desktop.controls.queue_image,
                                              data,shared_reader(host,device),allowed)
                if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                self.desktop.allowed(data['id'])
                return Response(binary,media_type=mime,headers=headers)
        if path=='api/output' and set(data)<={'id','key','mode','page'}:
            tid=data.get('id');key=data.get('key');mode=data.get('mode');page=data.get('page',0)
            if not isinstance(mode,str) or mode not in self.stats_view or type(page)!=int or page<0:return issue('INVALID')
            store=self.desktop.outputs
            async with self.output_slots:
                rec=await asyncio.to_thread(store.resolve,tid,key)
                if mode!='original':
                    binary,mime,extra=await asyncio.to_thread(store.preview,tid,key,mode,page)
                    if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                    self.desktop.allowed(tid)
                    self.stats_view[mode]+=1
                    self.stats['previews']=sum(self.stats_view[k] for k in ('thumb','view','page','text'))
                    return Response(binary,media_type=mime,headers=extra)
                if not await asyncio.to_thread(allowed,True):return issue('LOCKED',401)
                stream,size=await asyncio.to_thread(store.stream,rec)
            # No arbitrary path, bearer URL, range requests or implicit file execution.
            async def send_output():
                checked=0
                try:
                    while True:
                        if time.monotonic()-checked>=1:
                            if not await asyncio.to_thread(allowed):return
                            await asyncio.to_thread(self.desktop.allowed,tid)
                            checked=time.monotonic()
                        buf=await asyncio.to_thread(stream.read,256*1024)
                        if not buf:break
                        yield buf
                    self.stats_view['original']+=1
                    self.stats['outputTransfers']=self.stats_view['original']
                finally:stream.close()
            name=quote(rec['name'],safe='')
            return StreamingResponse(send_output(),media_type='application/octet-stream',headers={
                'Content-Length':str(size),'X-Output-Name':name,'Content-Disposition':"attachment; filename*=UTF-8''"+name})
        if path=='api/desktop/open' and set(data)=={'id'}:
            if not await asyncio.to_thread(allowed,True):return issue('LOCKED',401)
            return JSONResponse(await asyncio.to_thread(self.desktop.delivery.launch,data['id'],allowed))
        if path=='api/delivery' and set(data)=={'id','mid','action'}:
            if not await asyncio.to_thread(allowed,True):return issue('LOCKED',401)
            result=await asyncio.to_thread(self.desktop.delivery.action,data['id'],data['mid'],data['action'],allowed)
            if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
            return JSONResponse({'delivery':result})
        if path=='api/seen':
            self.metric('render',local)
            return JSONResponse({'ok':True})
        if self.capacity.locked():return issue('BUSY',429)
        async with self.capacity:
            if path=='api/questions' and {'id','turn'}<=set(data)<={'id','turn','history'}:
                result=await asyncio.to_thread(self.desktop.questions.inspect,data['id'],data['turn'],allowed,
                                  data.get('history') is True,shared_reader(host,device))
                if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                return JSONResponse(result)
            if path=='api/questions/answer':
                result=await asyncio.to_thread(self.desktop.questions.submit,data,shared_reader(host,device),allowed)
                if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                return JSONResponse(result)
            if path in ('api/queue','api/queue/change','api/options','api/options/set','api/control','api/control/change'):
                result=await asyncio.to_thread(self.desktop.controls.dispatch,path,data,shared_reader(host,device),allowed)
                if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                return JSONResponse(result)
            if path=='api/tasks' and set(data)=={'id'}:
                result=await asyncio.to_thread(self.desktop.tasks.history,data['id'],allowed)
                if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                return JSONResponse(result)
            if path=='api/message-status' and set(data)=={'id','mid','text','files'}:
                return JSONResponse(await asyncio.to_thread(self.desktop.tasks.lookup,data['id'],data['mid'],shared_reader(host,device),data['text'],data['files'],allowed))
            if path=='api/rename' and set(data)=={'id','title','expected'}:
                return JSONResponse(await asyncio.to_thread(self.library.rename,data['id'],data['title'],data['expected'],allowed))
            if path=='api/fork-point' and set(data)=={'id'}:
                return JSONResponse(await asyncio.to_thread(self.library.latest_point,data['id'],allowed))
            if path=='api/fork' and set(data)=={'id','turn','title','requestId'}:
                return JSONResponse(await asyncio.to_thread(self.library.fork,data['id'],data['turn'],data['title'],data['requestId'],allowed))
            if path=='api/catalog' and set(data)<={'refresh'}:
                result=await asyncio.to_thread(self.library.catalog,data.get('refresh') is True)
                if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                self.metric('catalog',local)
                return JSONResponse(result)
            if path=='api/selection' and set(data)=={'action','ids','version'}:
                result=await asyncio.to_thread(self.library.change,data['action'],data['ids'],data['version'],allowed)
                self.metric('added' if data['action']=='add' else 'removed',local)
                return JSONResponse(result)
            if path=='api/create' and set(data)=={'project','title','mid','version'}:
                result=await asyncio.to_thread(self.library.create,data['project'],data['title'],data['mid'],data['version'],allowed)
                self.metric('created',local)
                return JSONResponse(result)
            if path=='api/upload/begin' and set(data)=={'id','mid','files','text'}:
                result=await asyncio.to_thread(self.desktop.tasks.begin,data['id'],data['mid'],shared_reader(host,device),data['text'],data['files'],allowed)
                self.metric('upload',local)
                return JSONResponse(result)
            if path=='api/upload/begin' and set(data)=={'id','mid','files'}:
                result=await asyncio.to_thread(self.desktop.uploads.begin,data['id'],data['mid'],shared_reader(host,device),data['files'])
                self.metric('upload',local)
                return JSONResponse(result)
            if path=='api/upload/cancel' and set(data)=={'mid'}:
                return JSONResponse(await asyncio.to_thread(self.desktop.uploads.cancel,data['mid'],shared_reader(host,device)))
            if path=='api/messages' and set(data)<={'id','page','touch'}:
                if data.get('page') and (not isinstance(data['page'],str) or len(data['page'])>32):return issue('INVALID')
                result=await asyncio.to_thread(self.desktop.fetch,data.get('id'),data.get('page'))
                if not await asyncio.to_thread(allowed):return issue('LOCKED',401)
                self.metric('read',local)
                return JSONResponse(result)
            if path=='api/send' and {'id','mid','text'}<=set(data)<={'id','mid','text','attachments','afterStop','questionAck'}:
                attach=data.get('attachments') is True
                result=await asyncio.to_thread(self.desktop.enqueue,data['id'],data['mid'],data['text'],allowed,shared_reader(host,device),attach,data.get('afterStop'),data.get('questionAck'))
                if attach:self.metric('attached',local)
                self.metric('queue',local)
                return JSONResponse(result)
        return issue('UNKNOWN',404)

def bindings():
    try:routes=addresses()
    except Exception:routes={}

    return routes

async def serve_all(instances):
    # All listeners use one event loop, one password gate and one native queue.
    async def run(server,sockets):
        try:await server.serve(sockets=sockets)
        finally:
            for s,_ in instances:s.should_exit=True
    await asyncio.gather(*(run(s,ss) for s,ss in instances))

def runtime():
    import ctypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.restype=ctypes.c_void_p
    kernel.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
    guard=kernel.CreateMutexW(None,False,'Local\\CBMCommunity-'+sha(str(HOME))[:20])
    if not guard or ctypes.get_last_error()==183:return
    if not read('login.dat') or not read('host.dat') or not read('networks.dat'):return
    (HOME/'stop').unlink(missing_ok=True)
    watches={}
    while not (HOME/'stop').exists():
        routes=bindings()
        if not routes:
            write('running.dat',dict(pid=os.getpid(),routes={},stamp=now(),state='disconnected'))
            for _ in range(20):
                if (HOME/'stop').exists():return
                time.sleep(1)
            continue
        site=Site(routes)
        site.signals.watches=watches
        sockets=[]
        try:
            groups={}
            for ip,route in routes.items():
                listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
                listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                listener.bind((ip,PORT));listener.listen(32);sockets.append(listener)
                groups.setdefault(route['kind']=='tailscale',[]).append(listener)
            instances=[]
            for vpn,ss in groups.items():
                folder=HOME
                secret=site.host['unlock']
                server=uvicorn.Server(uvicorn.Config(site.app,host='127.0.0.1',port=PORT,log_config=None,
                    loop='asyncio',http='h11',ws='none',lifespan='off',proxy_headers=False,access_log=False,
                    server_header=False,log_level='critical',timeout_keep_alive=8,limit_concurrency=36,
                    ssl_certfile=str(folder/'server.crt'),ssl_keyfile=str(folder/'server.key'),
                    ssl_keyfile_password=secret,ssl_version=ssl.PROTOCOL_TLS_SERVER))
                instances.append((server,ss))
            stopped=threading.Event()
            def watcher(services=instances,active=site,done=stopped,current=routes):
                def end():
                    for service,_ in services:service.should_exit=True
                elapsed=0
                while not done.wait(1):
                    elapsed+=1
                    if (HOME/'stop').exists() or not (HOME/'login.dat').is_file():return end()
                    if elapsed%4==0 and not still_bound(current):return end()
                    if elapsed%20==0:
                        if active.desktop.serial.acquire(blocking=False):
                            try:active.desktop.release()
                            finally:active.desktop.serial.release()
                    if elapsed%30==0:
                        if bindings()!=current:return end()
            threading.Thread(target=watcher,daemon=True).start()
            threading.Thread(target=discovery.advertise,args=(routes,site.host,stopped),daemon=True).start()
            write('running.dat',dict(pid=os.getpid(),routes=routes,stamp=now(),state='listening'))
            try:asyncio.run(serve_all(instances))
            finally:stopped.set()
        except OSError as error:
            # The physical interface may have changed between discovery and bind.
            if getattr(error,'winerror',None) not in (10049,10050,10051):raise
        finally:
            for listener in sockets:listener.close()
            site.desktop.close()
            write('running.dat',dict(pid=os.getpid(),routes={},stamp=now(),state='stopped'))
        if not (HOME/'stop').exists():time.sleep(2)

if __name__=='__main__':
    try:runtime()
    except Exception:
        with contextlib.suppress(Exception):write('running.dat',dict(pid=os.getpid(),routes={},stamp=now(),state='error'))
        raise
