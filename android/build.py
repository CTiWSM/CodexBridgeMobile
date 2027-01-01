"""Assemble a generic APK. Nothing in this build reads workstation profiles or pairing records."""
import argparse,base64,getpass,hashlib,io,os,shutil,struct,subprocess,tempfile,urllib.request,zipfile
from pathlib import Path
SRC=Path(__file__).resolve().parent
GOOGLE='https://dl.google.com/dl/android/maven2/com/android/tools/'
CENTRAL='https://repo.maven.apache.org/maven2/'
DEPENDENCIES={
 'aapt2.jar':(GOOGLE+'build/aapt2/8.7.3-12006047/aapt2-8.7.3-12006047-windows.jar','9406af8e4742da01e4ce65773e23bda40ed5f599917b38cacc261c9ba0952331'),
 'r8.jar':(GOOGLE+'r8/8.7.18/r8-8.7.18.jar','58366f77067207c39a17d469de7b05701d2877212a9c55201bcb0af43e59e903'),
 'apksig.jar':(GOOGLE+'build/apksig/8.7.3/apksig-8.7.3.jar','c070ed1394629d74641aa0906f60b2ffa1ee77e6366a1f93437f59717b1aeb89'),
 'android.jar':(CENTRAL+'org/robolectric/android-all/15-robolectric-12650502/android-all-15-robolectric-12650502.jar','6c0670454f6fcee9f1b17aa393e81d71bf26e7e6ae7c5777ed3924b062191d5b'),
 'zxing.jar':(CENTRAL+'com/google/zxing/core/3.5.3/core-3.5.3.jar','8d8064c1636fdaef7189dd9055c7d59950a8940a12f2293956446ec3c109fd82')
}

def deps(tools):
    tools.mkdir(parents=True,exist_ok=True)
    for name,(url,sha) in DEPENDENCIES.items():
        dest=tools/name
        if not dest.exists():
            with urllib.request.urlopen(url,timeout=180) as src,dest.open('xb') as out:shutil.copyfileobj(src,out)
        if hashlib.sha256(dest.read_bytes()).hexdigest()!=sha:raise ValueError('Check dependency: '+name)
    with zipfile.ZipFile(tools/'aapt2.jar') as z:
        binary=z.read('aapt2.exe')
        if not (tools/'aapt2.exe').is_file() or (tools/'aapt2.exe').read_bytes()!=binary:
            (tools/'aapt2.exe').write_bytes(binary)

def build(tools,jdk,out,keystore,password):
    deps(tools)
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage=Path(tmp)
        def run(*args,stdin=None):
            subprocess.run([str(a) for a in args],cwd=stage,input=stdin,check=True)
        java=jdk/'bin/java.exe';javac=jdk/'bin/javac.exe';aapt=tools/'aapt2.exe'
        resources=stage/'res'
        shutil.copytree(SRC/'res',resources)
        (resources/'drawable-nodpi').mkdir()
        shutil.copyfile(SRC.parent/'web/icon512.png',resources/'drawable-nodpi/bridge.png')
        assets=stage/'assets'
        shutil.copytree(SRC.parent/'web',assets/'web',ignore=shutil.ignore_patterns('.*','*.map'))
        for name in ['LICENSE','THIRD_PARTY_NOTICES.md']:
            shutil.copyfile(SRC.parent/name,assets/name)
        shutil.copyfile(SRC.parent/'notices/Apache-2.0.txt',assets/'Apache-2.0.txt')
        run(aapt,'compile','--dir','res','-o','res.zip')
        run(aapt,'link','--manifest',SRC/'AndroidManifest.xml','--min-sdk-version','30','--target-sdk-version','35',
            '-I',tools/'android.jar','-A','assets','--java',stage,'-o','resources.apk','res.zip')
        (stage/'classes').mkdir()
        classpath=os.pathsep.join(str(tools/p) for p in ['android.jar','zxing.jar'])
        run(javac,'-g:none','-encoding','UTF-8','-source','8','-target','8','-Xlint:-options','-classpath',classpath,
            '-d','classes',stage/'io/github/ctiwsm/codexbridgemobile/R.java',*sorted(SRC.glob('Main*.java')),SRC/'Station.java')
        run(java,'-cp',tools/'r8.jar','com.android.tools.r8.D8','--min-api','30','--lib',jdk,'--lib',tools/'android.jar',
            '--output',stage,tools/'zxing.jar',*[p.relative_to(stage) for p in (stage/'classes').rglob('*.class')])
        with zipfile.ZipFile(stage/'unsigned.apk','w') as dest,zipfile.ZipFile(stage/'resources.apk') as source:
            for info in source.infolist():
                data=source.read(info)
                if info.compress_type==zipfile.ZIP_STORED:
                    offset=dest.fp.tell()+30+len(info.filename.encode('utf-8'))
                    pad=(-offset)%4
                    info.extra=struct.pack('<HH',0xca00,pad)+bytes(pad) if pad else b''
                dest.writestr(info,data)
            dest.write(stage/'classes.dex','classes.dex',zipfile.ZIP_DEFLATED)
        run(javac,'-encoding','UTF-8','-cp',tools/'apksig.jar','-d',stage,SRC/'Signer.java')
        result=out/'CodexBridgeMobile-1.7.1-android.apk'
        run(java,'-cp',str(stage)+os.pathsep+str(tools/'apksig.jar'),'Signer','unsigned.apk','release.apk',keystore,
           stdin=password+b'\n')
        shutil.copyfile(stage/'release.apk',result)
        print('APK SHA-256',hashlib.sha256(result.read_bytes()).hexdigest())
        return result

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    for name in ['tools','jdk','out','keystore']:cli.add_argument('--'+name,required=True,type=Path)
    a=cli.parse_args()
    build(a.tools.resolve(),a.jdk.resolve(),a.out.resolve(),a.keystore.resolve(),getpass.getpass('PKCS12 password: ').encode())
