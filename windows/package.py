"""Build a per-user MSI with WiX 3 on Windows. Compile in a clean directory."""
from pathlib import Path
import hashlib,importlib.metadata as md,os,shutil,subprocess,sys,uuid
import xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
VERSION='1.7.0'
NS='http://schemas.microsoft.com/wix/2006/wi'
def element(parent,tag,**props):
    return ET.SubElement(parent,tag,props)

def notices(dest):
    dest.mkdir(exist_ok=True)
    for path in ['THIRD_PARTY_NOTICES.md','LICENSE','requirements.lock']:
        shutil.copyfile(ROOT/path,dest/path)
    shutil.copyfile(ROOT/'notices/Apache-2.0.txt',dest/'Apache-2.0.txt')
    for name in ('zeroconf','ifaddr','anyio','cffi','click','colorama','cryptography','h11','idna','pillow','markdown-it-py','mdurl','resvg-py','defusedxml','pypdfium2','psutil','qrcode','starlette','typing_extensions','uvicorn','packaging','pycparser','setuptools'):
        dist=md.distribution(name)
        for k,file in enumerate(dist.files):
            if not (file.name.lower().startswith(('license','copying','notice')) or 'licenses' in file.parts):continue
            p=Path(file.locate())
            if p.is_file() and p.suffix not in ['.py','.pyc']:
                shutil.copyfile(p,dest/(name+'-'+str(k)+'-'+file.name+'.txt'))
    base=Path(sys.base_prefix)
    shutil.copyfile(base/'LICENSE.txt',dest/'Python-LICENSE.txt')
    for f in (base/'tcl').glob('*/license.terms'):shutil.copyfile(f,dest/(f.parent.name+'-LICENSE.txt'))
    for f in (ROOT/'notices').glob('*.txt'):shutil.copyfile(f,dest/f.name)

def make(work,wix,out):
    work=work.resolve();wix=wix.resolve();out=out.resolve()
    if work.is_relative_to(ROOT):raise ValueError('Choose a build directory outside the checkout')
    if work.exists() and any(work.iterdir()):raise ValueError('Use an empty build directory')
    work.mkdir(exist_ok=True,parents=True);out.mkdir(exist_ok=True,parents=True)
    def run(*args):subprocess.run([str(a) for a in args],cwd=work,check=True)
    fx=Path(os.environ['WINDIR'])/'Microsoft.NET'/'Framework64'/'v4.0.30319'
    helper=work/'QuestionWindow.exe'
    run(fx/'csc.exe','/nologo','/optimize+','/target:exe','/out:'+str(helper),
        *['/r:'+str(fx/'WPF'/(n+'.dll')) for n in ('UIAutomationClient','UIAutomationTypes','WindowsBase')],
        '/r:'+str(fx/'System.Web.Extensions.dll'),ROOT/'QuestionWindow.cs')
    run(sys.executable,'-B','-m','PyInstaller','--noconsole','--onedir','--noupx','--log-level','WARN',
        '--name','BridgeMobile','--add-binary',str(helper)+';.',
        '--collect-all','pypdfium2_raw','--collect-all','pypdfium2','--collect-all','resvg_py',
        '--collect-all','zeroconf','--collect-all','ifaddr',
        '--hidden-import','markdown_it','--hidden-import','defusedxml.ElementTree',
        '--add-data',str(ROOT/'web')+';web',
        '--add-data',str(ROOT/'windows/firewall.ps1')+';windows',
        '--hidden-import','PIL.WebPImagePlugin','--hidden-import','uvicorn.loops.asyncio',
        '--hidden-import','uvicorn.protocols.http.h11_impl','--hidden-import','uvicorn.lifespan.off',
        '--exclude-module','httpx','--exclude-module','pytest','--exclude-module','numpy',
        ROOT/'control.py')
    base=work/'dist'/'BridgeMobile'
    notices(base/'notices')
    product=ET.Element('Wix',xmlns=NS)
    pkg=element(product,'Product',Id='*',Name='Codex Bridge Mobile',Language='1033',
        Version=VERSION,Manufacturer='Codex Bridge Mobile Contributors',UpgradeCode='4B6A3054-FFCB-493D-B5E2-CAACCF4402E7')
    element(pkg,'Package',InstallerVersion='500',Compressed='yes',InstallScope='perUser',
        InstallPrivileges='limited',Platform='x64',Description='Codex Bridge Mobile Community')
    element(pkg,'MajorUpgrade',DowngradeErrorMessage='A newer version is already installed.')
    element(pkg,'MediaTemplate',EmbedCab='yes',CompressionLevel='high')
    element(pkg,'Property',Id='ARPURLINFOABOUT',Value='https://github.com/CTiWSM/CodexBridgeMobile')
    root=element(pkg,'Directory',Id='TARGETDIR',Name='SourceDir')
    local=element(root,'Directory',Id='LocalAppDataFolder')
    programs=element(local,'Directory',Id='UserPrograms',Name='Programs')
    install=element(programs,'Directory',Id='INSTALLFOLDER',Name='CodexBridgeMobileCommunity')
    menus=element(root,'Directory',Id='ProgramMenuFolder')
    group=element(menus,'Directory',Id='BridgeShortcuts',Name='Codex Bridge Mobile')
    feature=element(pkg,'Feature',Id='Main',Title='Codex Bridge Mobile',Level='1')
    def component(where,k):
        guid=str(uuid.uuid5(uuid.NAMESPACE_URL,'https://github.com/CTiWSM/CodexBridgeMobile/windows/'+k))
        code='C'+guid.replace('-','')
        element(feature,'ComponentRef',Id=code)
        return element(where,'Component',Id=code,Guid=guid,Win64='yes')
    dirs={base:install}
    for path in sorted(base.rglob('*')):
        rel=path.relative_to(base)
        code=hashlib.sha256(rel.as_posix().encode()).hexdigest()[:20]
        if path.is_dir():
            dirs[path]=element(dirs[path.parent],'Directory',Id='D'+code,Name=path.name)
            continue
        part=component(dirs[path.parent],rel.as_posix())
        element(part,'File',Id='LaunchExe' if path==base/'BridgeMobile.exe' else 'F'+code,
                Source=str(path.relative_to(work)),KeyPath='yes')
    shortcut=component(group,'menu')
    for label,code,args in [('Codex Bridge Mobile','Panel',''),('Stop Bridge Mobile','Stop','--stop')]:
        element(shortcut,'Shortcut',Id='Shortcut'+code,Name=label,Target='[#LaunchExe]',Arguments=args or '--panel',WorkingDirectory='INSTALLFOLDER')
    element(shortcut,'RemoveFolder',Id='CleanMenu',On='uninstall')
    element(shortcut,'RegistryValue',Root='HKCU',Key=r'Software\CodexBridgeMobileCommunity',Name='Installed',Type='integer',Value='1',KeyPath='yes')
    # Minimal per-user wizard with the bundled license.
    element(pkg,'UIRef',Id='WixUI_Minimal')
    element(pkg,'WixVariable',Id='WixUILicenseRtf',Value='license.rtf')
    text=(ROOT/'LICENSE').read_text('utf8')
    rtf=''.join(c if ord(c)<128 else r'\u'+str(ord(c))+'?' for c in text.replace('\\','\\\\').replace('{','\\{').replace('}','\\}').replace('\n',r'\par '))
    (work/'license.rtf').write_text(r'{\rtf1\ansi\deff0{\fonttbl{\f0 Segoe UI;}}\fs18 '+rtf+'}','ascii')
    ET.ElementTree(product).write(work/'product.wxs',encoding='utf-8',xml_declaration=True)
    run(wix/'candle.exe','-nologo','-arch','x64','product.wxs')
    run(wix/'light.exe','-nologo','-ext','WixUIExtension','-spdb','-sval','-cultures:en-us','-out',
        out/('CodexBridgeMobile-'+VERSION+'-windows-x64.msi'),'product.wixobj')

if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser()
    for name in ['work','wix','out']:cli.add_argument('--'+name,required=True,type=Path)
    a=cli.parse_args();make(a.work,a.wix,a.out)
