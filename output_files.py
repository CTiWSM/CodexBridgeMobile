"""Only display artifacts explicitly referenced by a completed assistant response."""
import base64,collections,ctypes as ct,html,io,json,ntpath,os,re,secrets,stat,threading,urllib.parse
from ctypes import wintypes as wt
from pathlib import Path,PureWindowsPath
from markdown_it import MarkdownIt
from native_bridge import BridgeFault
from private_store import HOME,sha

IMAGES=set('png jpg jpeg webp gif avif bmp tif tiff svg'.split())
TEXT=set('txt csv md markdown json jsonl ndjson log xml yaml yml toml sql html htm css ini py java c cpp cs h hpp r rs go tex tsv js ts jsx vue sh ps1 bat ipynb'.split())
VIDEOS=set('mp4 m4v webm mov mkv avi'.split())
BLOCK=set('pem pfx p12 pkcs12 kdbx key jks keystore gpg pgp asc dpapi ppk ovpn rdp sqlite sqlite3 db db3 wal dmp reg lnk exe dll msi scr com vbs chm psd1 cmd pif hta msp url sys wsh cpl vbe appx msix desktop scf inf iso vhd vhdx apk jar cer crt der'.split())
LOCKED=set('.ssh .gnupg .aws .azure .kube .docker .git .hg .svn .config .vscode .npmrc .netrc .pypirc .env .password-store .android .mozilla .terraform credentials secrets privatekeys passwordstore vault wallets cookies login_data user_data ssh_keys windows programdata system32'.split())
SECRET=re.compile(r'(?i)(?:^|[ ._\-])(?:env|secrets?|passwords?|creds?|credentials?|api[-_ ]?keys?|private[-_ ]?keys?|secret[-_ ]?key|(?:refresh|access|auth)?[-_ ]?tokens?|id_(?:dsa|rsa|ed25519|ecdsa)|auth(?:entication)?|keychain|keyring|wallet|recovery[-_ ]?codes?|client[-_ ]?secrets?|sessions?|cookies?)(?:$|[ ._\-])|密钥|令牌|口令|密码|凭据|私钥|助记词')
KEY_HEADER=re.compile(rb'-----BEGIN (?:[A-Z ]+)?PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-(?:proj-)?|tskey-(?:auth|api)-)[A-Za-z0-9_\-]{24,}')
def reject(code='PROTECTED'):raise BridgeFault(code)
def kind_for(name):
    ext=Path(name).suffix.lower().lstrip('.')
    return 'image' if ext in IMAGES else 'pdf' if ext=='pdf' else 'text' if ext in TEXT else 'video' if ext in VIDEOS else 'file'

def policy(path):
    win=PureWindowsPath(path);parts=win.parts[1:]
    if not re.fullmatch(r'[A-Za-z]:',win.drive) or not win.is_absolute() or not parts or len(str(win))>1024:reject()
    bits=[]
    for part in parts:
        if (part.endswith(('.',' ')) or len(part)>255 or re.search(r'[\x00-\x1f<>:"|?*~\u202a-\u202e\u2066-\u2069]',part)
            or part=='..' or re.match(r'(?i)^(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\.|$)',part)):reject()
        low=part.casefold()
        if low in LOCKED or low.startswith('.env') or SECRET.search(part):reject()
        bits.append(low)
    if win.suffix.lower()[1:] in BLOCK or win.name.startswith('.'):reject()
    if '.codex' in bits and not (bits[bits.index('.codex')+1:][:1]==['generated_images'] and kind_for(win.name)=='image'):reject()
    if 'appdata' in bits:
        p=ntpath.normcase(str(win))
        if not p.startswith(ntpath.normcase(str(HOME/'Attachments'))+'\\') and not ('temp' in bits and kind_for(win.name) in ('image','pdf')):reject()
    joined='\\'+'\\'.join(bits)+'\\'
    if any(x in joined for x in ('\\tools\\api\\','\\user data\\','\\system volume information\\','\\$recycle.bin\\','\\local state\\')):reject()
    return str(win)

def local_target(raw,cwd):
    if not raw or len(raw)>2500:return None
    value=html.unescape(raw).strip().strip('<>')
    value=re.sub(r'#(?:L\d+(?:-L?\d+)?|page=\d+)$','',value)
    if re.match(r'^\\\\\?\\[a-z]:\\',value,re.I):value=value[4:]
    if value.startswith('//') or value.startswith('\\\\'):return None
    if re.search(r'(?i)%(?:00|25(?:2e|5c|2f|00))',value):return None
    try:value=urllib.parse.unquote(value,errors='strict')
    except UnicodeError:return None
    # Accept explicit Windows drive URLs, never remote file shares or browser paths.
    if re.match(r'^sandbox:/[A-Za-z]:[/\\]',value,re.I):value=value[8:]
    if value.lower().startswith('file:'):
        link=re.fullmatch(r'file:/{1,3}([a-z]:[/\\].*)',value,re.I)
        if not link:return None
        value=link.group(1)
    if re.match(r'^\\\\\?\\[a-z]:\\',value,re.I):value=value[4:]
    value=re.sub(r'(?i)(\.(?:html?|pdf|md|docx?|xlsx?|pptx?|png|jpe?g|webp|svg|txt|csv))#[\w.:-]+$',r'\1',value)
    value=re.sub(r'(?<=\w):\d+(?::\d+)?$','',value)
    if re.match('^/[a-zA-Z]:[/\\\\]',value):value=value[1:]
    if re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:',value) and not re.match(r'^[a-zA-Z]:[/\\]',value):return None
    if value.startswith(('/','\\','$','~')) or value.endswith(('/','\\')) or '\0' in value:return None
    if re.match(r'^\\\\\?\\[a-z]:\\',cwd or '',re.I):cwd=cwd[4:]
    v=PureWindowsPath(value)
    if '..' in v.parts or ':' in value[2:]:return None
    if not v.is_absolute():
        if not cwd or v.drive or not v.suffix:return None
        v=PureWindowsPath(cwd)/v
    if not v.suffix or v.suffix=='.' or not v.is_absolute() or not re.fullmatch('[a-zA-Z]:',v.drive):return None
    return str(v)

_local=threading.local()
def references(text,cwd):
    if not text or len(text)>165000:return []
    if not hasattr(_local,'md'):
        parser=MarkdownIt('commonmark',{'html':False,'maxNesting':25}).enable('table')
        parser.validateLink=lambda u:True
        _local.md=parser
    result={}
    def add(raw):
        path=local_target(raw,cwd)
        if not path:return
        key=ntpath.normcase(path)
        if key not in result and len(result)<60:result[key]={'path':path,'refs':[]}
        if key in result and len(result[key]['refs'])<6:result[key]['refs'].append(raw)
    for block in _local.md.parse(text):
        if block.type!='inline':continue
        for item in block.children or []:
            if item.type in ('link_open','image'):add(item.attrGet('href') or item.attrGet('src') or '')
            elif item.type=='code_inline' and re.search(r'[\\/]',item.content):add(item.content)
            elif item.type=='text':
                for link in re.finditer(r'\]\(([^()\n<>]{1,1000}\s+[^()\n<>]{1,500}\.[A-Za-z0-9]{1,12})\)',item.content):
                    add(link[1])
                for found in re.finditer(r'(?i)(?:^|[\s（(「『“"：])(/?[a-z]:[\\/][^<>|*?"\r\n\x60，。；、）]{1,1024}?\.[A-Za-z0-9]{1,12})(?=$|[\s）)」』”，。；、.!?,:])',item.content):
                    add(found[1])
    return list(result.values())

def _safe_drive(path):
    kernel=ct.WinDLL('kernel32',use_last_error=True)
    kind=kernel.GetDriveTypeW;kind.argtypes=[wt.LPCWSTR];kind.restype=wt.UINT
    if kind(path[:3]) not in (2,3):reject()
    target=Path(path)
    for p in [*reversed(target.parents),target]:
        meta=p.lstat()
        if getattr(meta,'st_reparse_tag',0)&0x20000000 or stat.S_ISLNK(meta.st_mode):reject()
    if not stat.S_ISREG(meta.st_mode):reject()

def fingerprint(st):return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)

def open_checked(path,expected=None,sniff=True):
    import msvcrt
    path=policy(path)
    try:
        _safe_drive(path)
        stream=open(path,'rb')
        try:
            handle=msvcrt.get_osfhandle(stream.fileno())
            fn=ct.WinDLL('kernel32',use_last_error=True).GetFinalPathNameByHandleW
            fn.argtypes=[wt.HANDLE,wt.LPWSTR,wt.DWORD,wt.DWORD];fn.restype=wt.DWORD
            buf=ct.create_unicode_buffer(32768)
            if not 0<fn(handle,buf,len(buf),0)<len(buf):reject()
            final=buf.value.removeprefix('\\\\?\\')
            if ntpath.normcase(final)!=ntpath.normcase(path):reject()
            st=os.fstat(stream.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1:reject()
            if expected and fingerprint(st)!=expected:reject('OUTPUT_CHANGED')
            if sniff:
                head=stream.read(65536);stream.seek(0)
                if KEY_HEADER.search(head) or head.startswith((b'MZ',b'\x7fELF')):reject()
            return stream,fingerprint(st)
        except BaseException:
            stream.close();raise
    except FileNotFoundError:reject('OUTPUT_MISSING')
    except (PermissionError,OSError,ValueError):reject('OUTPUT_ACCESS')

class Outputs:
    def __init__(self,desk):
        self.desk=desk;self.secret=secrets.token_hex(32);self.lock=threading.RLock()
        self.items=collections.OrderedDict();self.previews=collections.OrderedDict()
    def add(self,tid,turn,key,*,path=None,refs=None,gen=None):
        basename=ntpath.basename(path) if path else 'Codex-'+str(turn)[:8]+'.png'
        data={'name':basename,'kind':kind_for(basename),'refs':refs or []}
        # The reference identifies this output, never authorizes access. Each view still
        # gets a process-local opaque handle tied to the validated file fingerprint.
        data['ref']=sha(json.dumps([tid,turn,key,path,gen],sort_keys=True))[:40]
        fp=None
        if path:
            try:
                opened,fp=open_checked(path,sniff=False);opened.close()
                data['size']=fp[2]
            except BridgeFault as exc:
                if gen:path=None;data['kind']='image';data['name']='Codex-'+turn[:8]+'.png'
                else:
                    data['issue']=str(exc);return data
        data['version']=sha(repr(fp))[:32] if fp else ''
        lookup=sha(self.secret+data['ref']+data['version'])[:40]
        data['key']=lookup
        with self.lock:
            self.items[lookup]=dict(tid=tid,path=path,gen=gen,fp=fp,kind=data['kind'],name=data['name'])
            self.items.move_to_end(lookup)
            while len(self.items)>4096:self.items.popitem(last=False)
        return data
    def decorate(self,tid,cwd,source,turn):
        if source.get('status')!='completed':return
        replies=[m for m in turn['messages'] if m['role']=='assistant']
        linked=set()
        for i,m in enumerate(replies):
            files=[]
            for found in references(m['text'],cwd):
                linked.add(ntpath.normcase(found['path']))
                files.append(self.add(tid,turn['id'],str(i)+'|'+sha(m['text']),**found))
            if files:m['outputs']=files
        for entry in source.get('items',[]):
            if entry.get('type')!='imageGeneration' or entry.get('failure') or entry.get('status') not in ('completed','success','succeeded'):continue
            path=entry.get('savedPath')
            if not isinstance(path,str) or kind_for(path)!='image':path=None
            if path and ntpath.normcase(path) in linked:continue
            ref=entry.get('imageRef') or {}
            meta={'threadId':tid,'turnId':turn['id'],'itemId':entry['id'],'index':0}
            if ref.get('sourceKey'):meta['sourceKey']=ref['sourceKey']
            if not replies:
                replies=[{'role':'assistant','text':''}];turn['messages'].extend(replies)
            replies[-1].setdefault('outputs',[]).append(self.add(tid,turn['id'],entry['id'],path=path,gen=meta))
    def resolve(self,tid,key):
        self.desk.allowed(tid)
        if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{40}',key):reject('DENIED')
        with self.lock:
            found=self.items.get(key)
            if not found:reject('OUTPUT_EXPIRED')
            if found['tid']!=tid:reject('DENIED')
            self.items.move_to_end(key)
            return dict(found)
    def stream(self,rec):
        if rec['path']:return open_checked(rec['path'],rec['fp'])[0],rec['fp'][2]
        if not rec.get('gen'):reject()
        try:
            with self.desk.serial:value=self.desk._rpc('thread/images/read',**rec['gen'])
            src=value.get('result') or value.get('url') or ''
            if src.startswith('data:image/'):src=src.split(',',1)[1]
            if not src or len(src)>60000000:reject('OUTPUT_MISSING')
            raw=base64.b64decode(src,validate=True)
            if not raw.startswith((b'\x89PNG',b'\xff\xd8\xff',b'RIFF')):reject('OUTPUT_FORMAT')
            return io.BytesIO(raw),len(raw)
        except (ValueError,IndexError,KeyError):reject('OUTPUT_FORMAT')
    def preview(self,tid,key,mode,page):
        from output_render import render
        rec=self.resolve(tid,key)
        cacheid=(key,mode,page)
        with self.lock:match=self.previews.get(cacheid)
        if match:
            if rec['path']:open_checked(rec['path'],rec['fp'])[0].close()
            return match
        fp,n=self.stream(rec)
        with fp:result=render(fp,n,rec['name'],rec['kind'],mode,page)
        if mode=='thumb' and len(result[0])<240000:
            with self.lock:
                self.previews[cacheid]=result
                while len(self.previews)>90:self.previews.popitem(last=False)
        return result
