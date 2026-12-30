"""Windows control panel and the local service entry point."""
from pathlib import Path
import base64,ctypes,io,json,locale,os,shutil,subprocess,sys,tempfile,time,winreg
import psutil
from private_store import HOME,ROOT,PORT,read,write,stamp,create_password,password_ok
from pairing import invite,withdraw
from security import revoke
from networks import detect,active

FROZEN=bool(getattr(sys,'frozen',False))
EXE=Path(sys.executable).resolve()
START=[str(EXE)]+([] if FROZEN else [str(Path(__file__).resolve())])
RUNKEY=r'Software\Microsoft\Windows\CurrentVersion\Run'
VALUE='CodexBridgeMobileCommunity'
def running():
    st=read('running.dat',{})
    try:
        proc=psutil.Process(st['pid'])
        if Path(proc.exe()).resolve()==EXE and '--service' in proc.cmdline():return proc
    except (KeyError,OSError,psutil.Error):pass
def stop():
    p=running()
    if p:
        (HOME/'stop').touch()
        p.wait(timeout=75)
def start():
    if running():return
    if not read('login.dat') or not read('networks.dat'):raise ValueError('setup')
    subprocess.Popen(START+['--service'],cwd=HOME,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
def startup(enabled):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,RUNKEY) as reg:
        if enabled:winreg.SetValueEx(reg,VALUE,0,winreg.REG_SZ,subprocess.list2cmdline(START+['--service']))
        else:
            try:winreg.DeleteValue(reg,VALUE)
            except FileNotFoundError:pass

def firewall(remove=False):
    items=[{key:r[key] for key in ('kind','address','network','alias')} for r in read('networks.dat',[])]
    if not FROZEN or not (items or remove):raise ValueError('setup')
    payload=base64.b64encode(json.dumps(items).encode('ascii')).decode()
    shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    args=['-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(ROOT/'windows/firewall.ps1'),'-Spec',payload]
    if remove:args+=['-Remove']
    from ctypes import wintypes as wt
    class Info(ctypes.Structure):
        _fields_=[('cbSize',wt.DWORD),('fMask',wt.ULONG),('hwnd',wt.HWND),
         ('lpVerb',wt.LPCWSTR),('lpFile',wt.LPCWSTR),('lpParameters',wt.LPCWSTR),('lpDirectory',wt.LPCWSTR),
         ('nShow',ctypes.c_int),('hInstApp',wt.HINSTANCE),('lpIDList',ctypes.c_void_p),('lpClass',wt.LPCWSTR),
         ('hkeyClass',wt.HKEY),('dwHotKey',wt.DWORD),('hIcon',wt.HANDLE),('hProcess',wt.HANDLE)]
    info=Info();info.cbSize=ctypes.sizeof(info);info.fMask=64;info.lpVerb='runas'
    info.lpFile=str(shell);info.lpParameters=subprocess.list2cmdline(args);info.nShow=0
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):raise OSError('cancelled')
    code=wt.DWORD(1);handle=wt.HANDLE(info.hProcess)
    try:
        if ctypes.windll.kernel32.WaitForSingleObject(handle,120000)!=0:raise TimeoutError()
        if not ctypes.windll.kernel32.GetExitCodeProcess(handle,ctypes.byref(code)) or code.value:raise OSError('firewall')
    finally:ctypes.windll.kernel32.CloseHandle(handle)

def provision(routes):
    from certificates import issue
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    import ssl
    ips=[r['address'] for r in routes]
    if not 1<=len(set(ips))==len(ips)<=6:raise ValueError('selection')
    files=['Mobile-CA.crt','server.crt','server.key','host.dat','networks.dat']
    with tempfile.TemporaryDirectory(dir=HOME) as name:
        stage=Path(name)
        issue(ips,stage)
        stop()
        old=stage/'orig';old.mkdir()
        for f in files:
            if (HOME/f).exists():shutil.copyfile(HOME/f,old/f)
        try:
            for f in files[:-1]:os.replace(stage/f,HOME/f)
            c=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            c.load_cert_chain(HOME/'server.crt',HOME/'server.key',read('host.dat')['unlock'])
            leaf=x509.load_pem_x509_certificate((HOME/'server.crt').read_bytes())
            assert leaf.fingerprint(hashes.SHA256()).hex()==read('host.dat')['pin']
            write('networks.dat',routes)
            revoke()
        except Exception:
            for f in files:
                if (old/f).is_file():os.replace(old/f,HOME/f)
                else:(HOME/f).unlink(missing_ok=True)
            raise
    start()

def lang():
    chosen=read('config.dat',{}).get('language','auto')
    if chosen=='auto':return 'zh' if (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 1023)==4 else 'en'
    return chosen

def window():
    import tkinter as tk
    from tkinter import ttk,messagebox,filedialog
    import concurrent.futures as cf
    import qrcode
    root=tk.Tk()
    root.title('Codex Bridge Mobile   ·   1.7.0')
    root.geometry('845x'+str(min(710,root.winfo_screenheight()-85)));root.minsize(735,570)
    pool=cf.ThreadPoolExecutor(max_workers=2)
    color='#096b59'
    conf=read('config.dat',{})
    def t(en,zh):return zh if lang()=='zh' else en
    style=ttk.Style();style.theme_use('clam')
    style.configure('.',font=('Microsoft YaHei UI',10),background='#f4f8f6',foreground='#17362f')
    style.configure('TButton',padding=(12,8),borderwidth=1,background='white')
    style.map('TButton',background=[('active','#dff3ed')])
    style.configure('Primary.TButton',background=color,foreground='white')
    style.map('Primary.TButton',background=[('active','#0c574a')])
    style.configure('TNotebook.Tab',padding=(18,9))
    style.configure('Treeview',rowheight=31,fieldbackground='white',background='white')
    style.map('Treeview',background=[('selected','#cfece3')],foreground=[('selected','#103e33')])
    f=ttk.Frame(root,padding=22);f.pack(fill='both',expand=True)
    def row(win):
        v=ttk.Frame(win);v.pack(fill='x',pady=6);return v
    def note(win,text,big=False):
        ttk.Label(win,text=text,wraplength=650,justify='left',font=('Microsoft YaHei UI',13 if big else 10,'bold' if big else 'normal')).pack(anchor='w',pady=5)
    def btn(win,text,fn,primary=False):
        b=ttk.Button(win,text=text,command=fn,style='Primary.TButton' if primary else 'TButton')
        b.pack(side='left',padx=(0,7));return b
    def err(s):messagebox.showerror('Bridge Mobile',s,parent=root)
    def ask(s):return messagebox.askyesno('Bridge Mobile',s,default='no',parent=root)
    title=row(f)
    ttk.Label(title,text='Codex Bridge Mobile',font=('Segoe UI',20,'bold'),foreground=color).pack(side='left')
    lng=ttk.Combobox(title,values=['Auto','English','简体中文'],state='readonly',width=11)
    lng.current(['auto','en','zh'].index(conf.get('language','auto')));lng.pack(side='right')
    def switch(e):
        conf['language']=['auto','en','zh'][lng.current()];write('config.dat',conf)
        subprocess.Popen(START,cwd=HOME,creationflags=subprocess.CREATE_NO_WINDOW)
        root.destroy()
    lng.bind('<<ComboboxSelected>>',switch)
    status=ttk.Label(f,text='…',foreground=color);status.pack(anchor='w',pady=(0,12))
    tabs=ttk.Notebook(f);tabs.pack(fill='both',expand=True)
    def tab(label):
        win=ttk.Frame(tabs,padding=18);tabs.add(win,text=label);return win
    service=tab(t('Connect','连接'))
    net=tab(t('Networks','网络'))
    shared=tab(t('Conversations','对话'))
    privacy=tab(t('Security','安全'))
    feedback=ttk.Label(f,text='',wraplength=725,foreground=color);feedback.pack(anchor='w',pady=(7,0))
    def busy(fn,after=None):
        feedback.config(text=t('Working…','处理中…'))
        job=pool.submit(fn)
        def done():
            if not job.done():root.after(160,done);return
            try:
                value=job.result()
                feedback.config(text=t('Done','完成'))
                if after:after(value)
            except Exception:
                feedback.config(text=t('Action did not finish. Check the selected network, permissions and setup.','操作未完成，请检查网络、权限和初始配置。'))
        root.after(160,done)
    def password():
        old=read('login.dat')
        panel=tk.Toplevel(root);panel.title(t('Connection password','连接密码'));panel.transient(root)
        inner=ttk.Frame(panel,padding=18);inner.pack()
        note(inner,t('Use a separate password with 12–128 characters.','请单独设置 12 至 128 个字符的密码。'),True)
        boxes=[]
        for label in (([t('Current password','原密码')] if old else [])+[t('New password','新密码'),t('Repeat password','重复新密码')]):
            note(inner,label)
            field=ttk.Entry(inner,show='●',width=42,exportselection=False);field.pack(fill='x');boxes.append(field)
        def save():
            if old and not password_ok(boxes[0].get(),old):err(t('Incorrect password','原密码错误'));return
            if boxes[-1].get()!=boxes[-2].get():err(t('Passwords differ','两次密码不一致'));return
            if old and not ask(t('Changing the password revokes all paired devices. Continue?','改密会撤销所有设备配对，继续吗？')):return
            try:create_password(boxes[-1].get())
            except ValueError:err(t('Use 12–128 characters and at least 5 distinct characters.','需使用 12 至 128 个字符，至少 5 种不同字符。'));return
            revoke();panel.destroy();tabs.select(net if not read('networks.dat') else service)
        btn(row(inner),t('Save','保存'),save,True);boxes[0].focus_set()
        panel.bind('<Return>',lambda e:save());panel.grab_set()
    note(service,t('1   Set a password, then choose your networks','1   设置连接密码，再选择网络'),True)
    note(service,t('Keep Codex running and signed in. Use Networks to select private connections and approve the firewall rule.','保持 Windows 上的 Codex 运行并已登录。在「网络」里选择连接，按需确认防火墙规则。'))
    first=row(service)
    btn(first,t('Password','设置密码'),password)
    btn(first,t('Networks','选择网络'),lambda:tabs.select(net))
    btn(first,t('Start','启动服务'),lambda:busy(start))
    btn(first,t('Stop','停止服务'),lambda:busy(stop))
    note(service,t('2   Pair your phone','2   配对手机'),True)
    note(service,t('In Bridge Mobile, scan the Android QR, select a route and enter your password. Keep this window open to approve the device.','在 Bridge Mobile 中扫描 Android 二维码，选择线路并输入连接密码。请保持本窗口开启以确认新设备。'))
    active_qr=[None]
    def qr(browser=False):
        st=read('running.dat',{})
        if not running() or not st.get('routes'):err(t('Start the service on an approved network first.','请先在已选网络启动服务。'));return
        endpoint=None
        if browser:
            active=routeBox.get().split(' ')[0]
            if active not in st['routes']:err(t('Choose a live route first.','请先选择在线线路。'));return
            endpoint=(read('host.dat')['name'] if st['routes'][active].get('enrolled',active)!=active else active)+':'+str(PORT)
        if active_qr[0] and active_qr[0].winfo_exists():active_qr[0].destroy()
        value=invite(endpoint)
        view=tk.Toplevel(root);active_qr[0]=view;view.title(t('Single-use pairing code','一次性配对码'))
        panel=ttk.Frame(view,padding=16);panel.pack()
        note(panel,t('Browser' if browser else 'Scan with Bridge Mobile','浏览器配对' if browser else '请使用 Bridge Mobile 扫描'),True)
        qr=qrcode.QRCode(box_size=5,border=4,error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(value);qr.make(fit=True);buf=io.BytesIO();qr.make_image().save(buf,format='PNG')
        img=tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
        label=ttk.Label(panel,image=img);label.image=img;label.pack()
        note(panel,'SHA-256  '+read('host.dat')['pin'][:16]+'…')
        note(panel,t('Private · expires in 5 minutes · a new code replaces this one','请勿分享 · 五分钟有效 · 生成新码会使旧码失效'))
        if browser:note(panel,'https://'+endpoint+'/')
        def expire():
            if not read('invite.dat',{}):view.destroy();return
            if read('invite.dat',{}).get('until',0)<=time.time():view.destroy();return
            view.after(900,expire)
        view.protocol('WM_DELETE_WINDOW',lambda:(withdraw(),view.destroy()))
        view.after(900,expire)
    buttons=row(service);btn(buttons,t('Android QR','Android 扫码'),qr,True)
    btn(buttons,t('Security options','配对设置'),lambda:tabs.select(privacy))
    btn(buttons,t('Conversations','对话管理'),lambda:tabs.select(shared))
    note(service,t('Optional browser access','可选的浏览器入口'),True)
    note(service,t('Browsers require the public CA from this PC. Verify its identity before trusting it. Never bypass a certificate warning.','浏览器需要此电脑的公共 CA，请核对后再信任，切勿忽略证书警告。独立 App 无需安装系统证书。'))
    browserbar=row(service)
    routeBox=ttk.Combobox(browserbar,width=26,state='readonly');routeBox.pack(side='left',padx=(0,8))
    btn(browserbar,t('Browser QR','浏览器扫码'),lambda:qr(True))
    def export():
        if not (HOME/'Mobile-CA.crt').is_file():return
        path=filedialog.asksaveasfilename(initialfile='BridgeMobile-CA.crt',defaultextension='.crt',filetypes=[('Certificate','*.crt')])
        if path and not Path(path).resolve().is_relative_to(HOME.resolve()) and not Path(path).exists():
            shutil.copyfile(HOME/'Mobile-CA.crt',path)
    btn(browserbar,t('Export CA','导出公共 CA'),export)
    note(net,t('Choose up to six local addresses','最多选择六个本机地址'),True)
    note(net,t('Select rows to toggle. LAN allows the local subnet. Tailscale permits just the selected Android IPv4 address. One peer per Tailscale address.','单击行切换选择。局域网限同一子网，Tailscale 只允许所选 Android 设备的虚拟 IPv4。每个本机地址限一行。'))
    choices=ttk.Treeview(net,columns=('mark','name','local','scope'),show='headings',height=6)
    for k,label,w in [('mark','✓',40),('name',t('Profile','网络'),220),('local',t('Local IPv4','电脑地址'),150),('scope',t('Allowed source','允许来源'),180)]:
        choices.heading(k,text=label);choices.column(k,width=w)
    choices.pack(fill='both',expand=True)
    candidates=[];selected=set()
    def populate(data):
        candidates[:]=data;selected.clear();choices.delete(*choices.get_children())
        matched=active(read('networks.dat',[]),data)
        for i,entry in enumerate(data):
            on=matched.get(entry['address'],{}).get('identity')==entry['identity']
            if on:selected.add(i)
            choices.insert('','end',iid=str(i),values=('✓' if on else '–',entry['label'],entry['address'],entry['network']))
    def toggle(e):
        item=choices.identify_row(e.y)
        if item:
            i=int(item);selected.symmetric_difference_update({i})
            choices.set(item,'mark','✓' if i in selected else '–')
    choices.bind('<ButtonRelease-1>',toggle)
    def apply(rotate=False):
        if not read('login.dat'):password();return
        data=[candidates[i].copy() for i in sorted(selected)]
        if len({a['address'] for a in data})!=len(data) or not 1<=len(data)<=6:
            err(t('Choose one to six different local addresses.','请选择一至六个不同的本机地址。'));return
        saved=read('networks.dat',[])
        if not rotate and read('host.dat') and len(active(saved,data))==len(saved)==len(data):
            busy(start,lambda _:feedback.config(text=t('Same approved networks. Certificate and pairing kept.','已批准的网络未变，已保留证书与配对。')))
            return
        if read('host.dat') and not ask(t('Renew the certificate and revoke ALL pairings? Cancel for an address change or offline network.','要更新证书并撤销全部配对吗？仅地址变化或某个网络离线时请取消。')):return
        busy(lambda:provision(data),lambda _:feedback.config(text=t('Saved. Allow the app in Firewall, then open Connect.','已保存。请按需放行防火墙，再打开「连接」。')))
    nbar=row(net);btn(nbar,t('Refresh','刷新'),lambda:busy(detect,populate));btn(nbar,t('Save & start','保存并启动'),apply,True)
    btn(nbar,t('Allow in firewall','放行防火墙'),lambda:busy(firewall))
    btn(nbar,t('Remove rules','删除专用规则'),lambda:busy(lambda:firewall(True)))
    btn(row(net),t('Renew certificate and reset pairing…','更换证书并重置配对…'),lambda:apply(True))
    note(net,t('Run Allow in firewall once after upgrading. DHCP within a selected subnet keeps the certificate and pairings. Changing the network selection resets them.','升级后请点一次「放行防火墙」。已选子网内换址保留证书和配对。改选网络会重置配对。'))
    note(privacy,t('Device access','设备访问'),True)
    approval=tk.BooleanVar(value=conf.get('approve',True))
    def policy():
        if not approval.get() and not ask(t('Allow a fresh QR and a correct password to authorize a new device without a Windows prompt?','允许新设备仅凭新二维码和正确密码完成配对，无需 Windows 确认吗？')):
            approval.set(True);return
        conf['approve']=approval.get();write('config.dat',conf);withdraw()
    ttk.Checkbutton(privacy,text=t('Require Windows approval for new devices (recommended)','新设备还需 Windows 确认（推荐）'),variable=approval,command=policy).pack(anchor='w',pady=10)
    auto=tk.BooleanVar(value=conf.get('auto',False))
    def boot():
        startup(auto.get());conf['auto']=auto.get();write('config.dat',conf)
    ttk.Checkbutton(privacy,text=t('Start service when I sign in to Windows','登录 Windows 时自动启动服务'),variable=auto,command=boot).pack(anchor='w',pady=10)
    note(privacy,t('Paired users who log in may list unarchived conversations, add them to the shared list, start conversations and submit tasks with your Codex permissions.','已配对且通过登录的用户能检索未归档的对话，自助纳入、新建对话并以现有 Codex 权限提交任务。'))
    def question_devices():
        from desktop_questions import POLICY,TRIAL,device_allowed
        from private_store import sha
        def active_devices():
            epoch=read('login.dat',{}).get('epoch')
            return sorted({'phone-'+sha(d['androidId']) for d in read('devices.dat',{}).values()
                if d.get('androidId') and d.get('epoch')==epoch and d.get('expires',0)>time.time()})
        devices=active_devices()
        pop=tk.Toplevel(root);pop.title(t('Direct replies','原弹窗直答'));pop.transient(root)
        pop.geometry('510x320')
        note(pop,t('Select a paired phone by the Device ID in its settings. Only one device may answer at a time. Confirmed replies use the foreground ChatGPT question form for selected chats.','在手机设置中查看设备编号。仅授权一台手机，可在已纳入的对话里确认回答 Windows 前台的 ChatGPT 问题。'))
        labels=[x[-8:] for x in devices]
        choice=ttk.Combobox(pop,state='readonly',values=labels)
        choice.pack(fill='x',padx=12,pady=8)
        current=next((k for k,x in enumerate(devices) if device_allowed(x)),None)
        if current is not None:choice.current(current)
        note(pop,t('Active phone: ','当前授权设备：')+(labels[current] if current is not None else t('None','无')))
        def enable():
            k=choice.current()
            if k<0 or labels.count(labels[k])!=1:return
            rev=stamp('revoked.dat');login=stamp('login.dat')
            if not ask(t('Allow this phone to answer matching foreground questions?','允许这台手机回答匹配的前台问题吗？')+'\n'+labels[k]):return
            if rev!=stamp('revoked.dat') or login!=stamp('login.dat') or devices[k] not in active_devices():
                err(t('Pairing changed. Reopen the list.','配对已变化，请重新打开列表。'));return
            write(POLICY,dict(scope='selected',owner=devices[k],revoked=rev,login=login))
            write(TRIAL,{})
            pop.destroy()
        def disable():
            write(POLICY,{});write(TRIAL,{});pop.destroy()
        group=row(pop)
        btn(group,t('Enable','启用'),enable,True)
        btn(group,t('Disable for all','关闭全部直答'),disable)
    btn(row(privacy),t('Manage direct replies','管理原弹窗直答'),question_devices)
    def forget():
        if ask(t('Revoke every pairing and active session?','撤销所有配对和登录状态？')):revoke()
    btn(row(privacy),t('Revoke all devices','撤销全部设备'),forget)
    def review():
        import sqlite3
        dbpath=HOME/'delivery.sqlite'
        if not dbpath.is_file():return
        with sqlite3.connect(dbpath.as_uri()+'?mode=rw',uri=True) as db:
            uncertain=db.execute("SELECT mid,thread,created FROM deliveries WHERE stage='unknown'").fetchall()
            if not uncertain:
                messagebox.showinfo('Bridge Mobile',t('No unresolved submissions.','没有待核对的消息。'));return
            for mid,tid,when in uncertain:
                title=next((v['title'] for v in read('threads.dat',[]) if v['id']==tid),tid[-8:])
                if not ask(title+' · '+time.strftime('%Y-%m-%d %H:%M',time.localtime(when))+'\\n'+t(
                   'Check the original chat and queue on Windows. Mark checked and allow new messages? Nothing will be resent.',
                   '请先核对 Windows 原对话和队列。确认后恢复发送，不会重发历史消息。')):break
                db.execute("UPDATE deliveries SET stage='checked' WHERE mid=? AND stage='unknown'",(mid,))
    btn(row(privacy),t('Review uncertain submissions','核对投递'),review)
    note(privacy,t('Closing the panel keeps the service running. Stop it before uninstalling. Remove the firewall rules and turn off automatic startup here first.','关闭面板不停止服务。卸载前请先停止服务、删除专用防火墙规则并关闭自动启动。'))
    shared_panel(shared,root,t,busy,row,btn,note,ask,err)
    last=[None]
    def tick():
        live=running()
        routes=read('running.dat',{}).get('routes',{}) if live else {}
        status.config(text=(t('Listening','运行中')+'    '+',  '.join(routes)) if routes else t('Waiting for network','等待网络') if live else t('Stopped','已停止'))
        values=[ip+' · '+v['label'] for ip,v in routes.items()]
        if list(routeBox['values'])!=values:
            routeBox['values']=values
            if values:routeBox.current(0)
        pending=read('pending.dat',{})
        if pending.get('id') and pending.get('until',0)>time.time() and pending['id']!=last[0]:
            last[0]=pending['id']
            who='Android' if pending['android'] else t('Browser','浏览器')
            yes=ask(t('Allow this new device to read and send Codex tasks?','允许这个新设备查看并提交 Codex 任务吗？')+'\n\n'+who+' · '+pending['peer']+'\n'+t('Only approve a request you just initiated.','只确认你刚才亲自发出的请求。'))
            write('decision.dat',{'id':last[0],'yes':yes})
        root.after(1100,tick)
    root.protocol('WM_DELETE_WINDOW',lambda:(withdraw(),root.destroy()))
    tick();root.after(120,lambda:busy(detect,populate))
    root.mainloop();pool.shutdown(wait=False)

def shared_panel(win,root,t,busy,row,btn,note,ask,err):
    import tkinter as tk
    from tkinter import ttk
    from grant_store import save_grants
    from native_bridge import RPC,Desktop
    from library import Library
    import threading
    note(win,t('Shared conversations','共享对话'),True)
    note(win,t('Removing an entry does not delete the original or prevent paired devices from adding it again.','移除条目会保留原对话，配对设备可以重新纳入。'))
    search=tk.StringVar();ttk.Entry(win,textvariable=search).pack(fill='x',pady=7)
    table=ttk.Treeview(win,columns=('mark','title','id'),show='headings',height=6)
    for k,n,w in [('mark','✓',45),('title',t('Conversation','对话'),465),('id','ID',112)]:
        table.heading(k,text=n);table.column(k,width=w)
    table.pack(fill='both',expand=True)
    rows={};chosen=set();baseline=set();version=[None]
    def paint(*_):
        table.delete(*table.get_children())
        for i,x in rows.items():
            if search.get().casefold() in (x['title']+' '+i).casefold():
                table.insert('','end',iid=i,values=('✓' if i in chosen else '–',x['title'],i[-8:]))
    def toggle(e):
        i=table.identify_row(e.y)
        if i:chosen.symmetric_difference_update({i});table.set(i,'mark','✓' if i in chosen else '–')
    def sync():
        v=stamp('threads.dat')
        if v!=version[0]:
            add=chosen-baseline;drop=baseline-chosen
            data=read('threads.dat',[])
            rows.update({r['id']:r for r in data});baseline.clear();baseline.update(r['id'] for r in data)
            chosen.clear();chosen.update((baseline|add)-drop);version[0]=v;paint()
        root.after(2500,sync)
    def catalog():
        class Metadata(Desktop):
            def __init__(self):
                self.serial=threading.RLock();self.peer=None;self.factory=RPC;self.cache={};self.pages={}
        desk=Metadata()
        try:return Library(desk).directory()[0]
        finally:desk.release(True)
    def update(result):
        for i,r in result.items():rows[i]={**rows.get(i,{}),**r}
        paint()
    def apply():
        if ask(t('Save this list for all connected clients?','为全部客户端保存该名单？')):
            try:save_grants([r for k,r in rows.items() if k in chosen],version[0])
            except Exception:err(t('List changed. Refresh and retry.','名单有变化，请刷新后重试。'))
    table.bind('<ButtonRelease-1>',toggle);search.trace_add('write',paint)
    bar=row(win);btn(bar,t('Load directory','加载目录'),lambda:busy(catalog,update))
    btn(bar,t('Save selection','保存选择'),apply,True)
    sync()

def main():
    HOME.mkdir(exist_ok=True,parents=True)
    if '--service' in sys.argv:
        from mobile import runtime
        runtime()
    elif '--stop' in sys.argv:stop()
    else:window()
if __name__=='__main__':main()
