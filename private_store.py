"""Windows current-user secrets. No passwords, API keys, prompts or cookies in plain files."""
from pathlib import Path
import os,ctypes as c,json,base64,hashlib,hmac,uuid,stat,secrets,sys
HOME=Path(os.environ['LOCALAPPDATA'])/'CodexBridgeMobileCommunity'
PORT=18463
ROOT=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
class Blob(c.Structure):
    _fields_=[('length',c.c_ulong),('buf',c.c_void_p)]
def protect(value,label,read=False):
    api=c.WinDLL('crypt32',use_last_error=True)
    func=api.CryptUnprotectData if read else api.CryptProtectData
    func.argtypes=[c.POINTER(Blob),c.c_void_p,c.POINTER(Blob),c.c_void_p,c.c_void_p,c.c_uint32,c.POINTER(Blob)]
    func.restype=c.c_int
    tag=('CBM-Community-1/'+label).encode()
    buf=c.create_string_buffer(value)
    salt=c.create_string_buffer(tag)
    source=Blob(len(value),c.addressof(buf));extra=Blob(len(tag),c.addressof(salt));out=Blob()
    try:
        if not func(c.byref(source),None,c.byref(extra),None,None,1,c.byref(out)):raise OSError('DPAPI failed')
        return c.string_at(out.buf,out.length)
    finally:
        c.memset(c.addressof(buf),0,c.sizeof(buf))
        if out.buf:
            c.memset(out.buf,0,out.length)
            free=c.WinDLL('kernel32').LocalFree;free.argtypes=[c.c_void_p];free.restype=c.c_void_p
            free(out.buf)

def write(name,obj):
    path=HOME/name
    tmp=HOME/('.'+uuid.uuid4().hex)
    raw=json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()
    try:
        with tmp.open('xb') as f:
            f.write(protect(raw,name));f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def read(name,default=None):
    path=HOME/name
    if not path.is_file():return default
    return json.loads(protect(path.read_bytes(),name,True))

def derive(password,salt):
    return hashlib.scrypt(password.encode('utf8'),salt=salt,n=131072,r=8,p=1,maxmem=256*1024*1024,dklen=32)
def create_password(text):
    if not 12<=len(text)<=128 or not text.strip() or len(set(text))<5:raise ValueError('length')
    salt=secrets.token_bytes(24)
    write('login.dat',{'salt':salt.hex(),'proof':derive(text,salt).hex(),'epoch':uuid.uuid4().hex})
def password_ok(text,record):
    if not isinstance(text,str) or not 12<=len(text)<=128 or not record:return False
    return hmac.compare_digest(derive(text,bytes.fromhex(record['salt'])).hex(),record['proof'])
def sha(s):return hashlib.sha256(s.encode('utf8')).hexdigest()
def stamp(name):
    try:return (HOME/name).stat().st_mtime_ns
    except FileNotFoundError:return 0
