"use strict";
const pinned=new URL(location.href).searchParams.has('shortcut');
if(!pinned&&!navigator.userAgent.includes('BridgeMobileNative/')){
 const link=document.createElement('link');link.rel='manifest';link.href='/manifest.webmanifest';document.head.append(link);
}
const $=id=>document.getElementById(id),base=location.origin;
const icons={plus:'M5 12h14M12 5v14',folder:'M3 6a2 2 0 0 1 2-2h5l2 3h8a1 1 0 0 1 1 1v11H3z M3 10h18',
 camera:'M3 7h4l2-3h6l2 3h4v13H3z M16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
 photo:'M3 4h18v16H3z M3 17l6-6 5 5 3-3 4 4 M15 9h.1',
 lock:'M5 10H19V21H5z M8 10V7a4 4 0 1 1 8 0v3M12 15v2',
 shield:'M12 2l8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5z M8 12l3 3 5-6',next:'M5 12h14m-6-6 6 6-6 6',
 menu:'M4 5h16M4 12h16M4 19h11',close:'M6 6l12 12M18 6 6 18',link:'M9 7H7a5 5 0 0 0 0 10h2m6-10h2a5 5 0 0 1 0 10h-2M8 12h8',
 refresh:'M20 8c-3-7-15-7-17 3m0-5v5h5m-4 5c3 7 15 7 17-3m0 5v-5h-5',
 send:'M12 19V5m-7 7 7-7 7 7',down:'M12 5v14m-7-7 7 7 7-7',copy:'M9 9h11v12H9z M15 6V3H4v12h2'};
function icon(k){
 const ns='http://www.w3.org/2000/svg',s=document.createElementNS(ns,'svg'),p=document.createElementNS(ns,'path');
 for(const [a,b] of Object.entries({viewBox:'0 0 24 24',stroke:'currentColor',fill:'none','stroke-linecap':'round','stroke-linejoin':'round','stroke-width':'1.8','aria-hidden':'true'}))s.setAttribute(a,b);
 p.setAttribute('d',icons[k]);s.append(p);return s;
}
document.querySelectorAll('[data-i]').forEach(b=>b.append(icon(b.dataset.i)));
const el=(name,cls='',text)=>{const v=document.createElement(name);v.className=cls;if(text!=null)v.textContent=text;return v;};
const errors={LOCKED:L('请先在电脑上配对此浏览器。'),INCORRECT:L('密码错误，请重新输入。'),RATE:L('尝试过于频繁，请稍后再试。连续输错请等待 5 分钟。'),
 BUSY:L('请求处理中，请稍后再试。'),LIMIT:L('已配对的设备过多，请在电脑上撤销旧授权。'),INVALID:L('请求无效，请检查输入。'),
 DENIED:L('对话授权已变更，请重新登录。'),DESKTOP:L('请确认 Windows 桌面客户端已启动并登录。'),WORKSPACE:L('工作目录发生变化。请在电脑上重新授权此对话。'),
 TIMEOUT:L('桌面端暂时没有响应，请稍后刷新。'),REJECTED:L('桌面端未接受请求，请在电脑上检查原对话。'),
 PAGE:L('历史记录页已过期，请刷新。'),UNCERTAIN:L('上次投递结果待核实。请在电脑端核对后再发送。'),
 SERVICE:L('工作站暂时不可用，请确认电脑端服务运行正常。'),NETWORK:L('连接失败。请检查 Wi-Fi 或电脑服务，切勿忽略证书警告。')};
errors.REFUSED=L('配对请求已拒绝或已过期，请重新扫码。');
errors.BIOMETRIC=L('指纹认证未通过或已过期，请重试或使用密码。');
function explain(e){return errors[e.message]||errors.SERVICE}
let confirmOnPC=false;
let session='',epoch=0,selected='',threads=[],turns=[],cursor=null,signature='',timer,hiddenAt=0,activity=Date.now(),touched=false;
let posting=false,draftMap=new Map(),pendingMap=new Map(),review=false,loading=false,seq=0,installPrompt=null;
let pairing=location.hash.slice(1)||sessionStorage.getItem('enroll')||'';
history.replaceState(null,'',pinned?'/index.html?shortcut=1':'/');
if(pairing)sessionStorage.setItem('enroll',pairing);
const nativeApp=navigator.userAgent.includes('BridgeMobileNative/');
const initialLabel=nativeApp?L('请使用已配对手机的连接密码。'):L('仅限已配对浏览器。请在手机上输入独立的连接密码。');
let bioPort=null,bioState='waiting',bioProfile='none',bioId=0,bioBusy=false,autoPrompt=true,identified=false;
const bioQueue=new Map();
function localBio(op,nonce=''){
 return new Promise(resolve=>{
  if(!bioPort){resolve({result:'unavailable'});return}
  const id=++bioId;
  const finish=data=>{clearTimeout(timeout);bioQueue.delete(id);resolve(data)};
  const timeout=setTimeout(()=>finish({result:'expired'}),op==='status'?6000:80000);
  bioQueue.set(id,finish);
  try{bioPort.postMessage(JSON.stringify({op,nonce,id}))}catch{finish({result:'unavailable'})}
 });
}
window.addEventListener('message',async event=>{
 if(!nativeApp||!event.isTrusted||bioPort||event.data!=='BridgeMobile.Biometrics.1'||event.ports.length!==1)return;
 bioPort=event.ports[0];
 bioPort.onmessage=e=>{
  try{const data=JSON.parse(e.data);bioQueue.get(data.id)?.(data)}catch{}
 };
 bioPort.start();
 bioState=(await localBio('status')).result;
 updateBio();
});
function updateBio(){
 const enabled=bioProfile==='enabled',eligible=bioProfile==='eligible'||enabled;
 const supported=nativeApp&&bioPort&&eligible&&['ready','missing'].includes(bioState);
 const ready=supported&&enabled&&bioState==='ready';
 $('fingerChoice').hidden=!(supported&&!ready);
 $('fingerLogin').hidden=!ready;
 $('fingerDisable').hidden=!(nativeApp&&enabled);
 if(!identified||!eligible||!nativeApp||session||bioBusy)return;
 if(ready){
  $('intro').textContent=L('使用系统指纹验证，或在下方输入连接密码。');
  if(autoPrompt&&!document.hidden&&!$('password').value&&document.activeElement!==$('password')){
   autoPrompt=false;void fingerprintLogin();
  }
 }else if(supported){
  $('intro').textContent=enabled?L('设备指纹密钥已失效。请用密码重新启用。'):L('首次启用需要连接密码和指纹。所有配对线路均可使用。');
 }else if(bioState!=='waiting')$('intro').textContent=L('当前无法使用指纹，请输入连接密码。');
}
function busy(value){
 bioBusy=value;
 for(const k of ['login','password','fingerOpt','fingerLogin'])$(k).disabled=value;
}
async function proof(action){
 const gen=epoch;
 const {nonce}=await api('biometric/start',{action});
 gateMessage(action==='enroll'?L('请在系统弹窗中确认启用指纹。'):L('请验证指纹。'));
 const signed=await localBio(action,nonce);
 if(gen!==epoch)throw new Error('STALE');
 if(signed.result!=='ok'){
  if(signed.result==='missing')bioState='missing';
  throw new Error(signed.result==='cancel'?'CANCEL':'BIOMETRIC');
 }
 return await api('biometric/finish',{action,nonce,public:signed.public,signature:signed.signature});
}
async function enterChat(token){
 session=token;pairing='';sessionStorage.removeItem('enroll');
 confirmOnPC=false;activity=Date.now();epoch++;autoPrompt=false;
 $('password').value='';$('gate').hidden=true;$('chat').hidden=false;
 gateMessage('');await listThreads();
}
async function fingerprintLogin(){
 if(bioBusy||session||document.hidden||$('fingerLogin').hidden)return;
 busy(true);autoPrompt=false;$('password').value='';gateMessage(L('正在连接工作站…'));
 try{
  const result=await proof('login');
  await enterChat(result.session);
 }catch(e){
  if(e.message!=='STALE')gateMessage(e.message==='CANCEL'?L('已取消指纹验证，可改用连接密码。'):explain(e));
 }finally{busy(false);updateBio()}
}
$('fingerLogin').onclick=fingerprintLogin;
$('fingerDisable').onclick=()=>{if(posting)return;$('drawer').close();$('fingerConfirm').showModal()};
$('fingerKeep').onclick=()=>$('fingerConfirm').close();
$('fingerOff').onclick=async()=>{
 $('fingerOff').disabled=true;
 try{
  await api('biometric/disable');bioProfile='eligible';$('fingerOpt').checked=false;lock();
  gateMessage(L('已关闭指纹登录，后续请使用密码。'));
 }catch(e){$('fingerConfirm').close();if(e.message!=='STALE')alertText(explain(e))}
 finally{$('fingerOff').disabled=false}
};
async function api(method,data={},timeout=32000){
 const gen=epoch,controller=new AbortController(),stop=setTimeout(()=>controller.abort(),timeout);
 try{
  const response=await bridgeRequest('/api/'+method,{method:'POST',headers:{'Content-Type':'application/json','X-Mobile':'1','X-Session':session},
    body:JSON.stringify(data),cache:'no-store',redirect:'error',credentials:'same-origin',signal:controller.signal});
  if(gen!==epoch)throw new Error('STALE');
  const result=await response.json();
  if(gen!==epoch)throw new Error('STALE');
  if(response.status===401){lock(false);throw new Error('STALE')}
  if(!response.ok)throw new Error(result.error||'SERVICE');
  return result;
 }catch(e){if(e.message==='STALE'||errors[e.message])throw e;throw new Error('NETWORK')}
 finally{clearTimeout(stop)}
}
function gateMessage(s){$('authmsg').textContent=s}
function alertText(s=''){$('alert').textContent=s;$('alert').hidden=!s}
function note(s=''){$('delivery').textContent=s;$('delivery').hidden=!s}
function lock(send=true,preserve=false){
 resetWorkspace(preserve);
 const key=session;session='';epoch++;seq++;clearTimeout(timer);
 autoPrompt=false;busy(false);
 if(send&&key)bridgeRequest('/api/logout',{method:'POST',headers:{'X-Mobile':'1','X-Session':key,'Content-Type':'application/json'},body:'{}',keepalive:true,redirect:'error'}).catch(()=>{});
 for(const d of document.querySelectorAll('dialog[open]'))d.close();
 selected='';threads=[];turns=[];cursor=null;signature='';draftMap.clear();pendingMap.clear();loading=posting=review=false;
 $('password').value=$('body').value=$('search').value='';
 for(const k of ['title','list','messages','review','queued','dest','introThread','queuedCount'])$(k).replaceChildren();
 $('pending').hidden=true;note();alertText();
 $('chat').hidden=true;$('gate').hidden=false;$('auth').hidden=false;$('login').disabled=false;
 $('intro').textContent=initialLabel;gateMessage(nativeApp?L('已锁定。'):L('已锁定，请重新输入密码。'));updateBio();
}
async function identify(){
 identified=false;$('auth').hidden=true;$('tryAgain').hidden=true;gateMessage('');
 try{
  const r=await api('identify',{pair:pairing});confirmOnPC=r.approve;
  if(r.mode==='locked'){$('intro').textContent=nativeApp?L('请返回线路页，重新扫描 Windows 面板上的 Android 配对码。'):L('请从 Windows 面板扫描当前线路的浏览器配对码。');$('tryAgain').hidden=false;return}
  $('intro').textContent=r.mode==='paired'?initialLabel:L('新设备配对 · 请输入电脑上设置的连接密码。');
  $('auth').hidden=false;identified=true;bioProfile=r.biometric||'none';updateBio();
 }catch(e){$('intro').textContent=explain(e);$('tryAgain').hidden=false}
}
$('tryAgain').onclick=identify;
$('auth').onsubmit=async e=>{
 e.preventDefault();if(bioBusy||!$('password').value)return;
 autoPrompt=false;const enroll=!$('fingerChoice').hidden&&$('fingerOpt').checked;
 const attempt=api('login',{password:$('password').value,pair:pairing},120000);
 $('password').value='';busy(true);gateMessage(confirmOnPC?L('验证后请在 Windows 确认新设备。'):L('正在验证…'));
 try{
  const data=await attempt;
  let hint='';
  if(enroll){
   session=data.session;
   try{
    await proof('enroll');bioProfile='enabled';bioState='ready';hint=L('已启用指纹，所有配对线路均可使用。');
   }catch(err){
    if(err.message==='STALE'||!session)return;
    hint=err.message==='CANCEL'?L('本次未启用指纹，已用密码登录。'):L('未能启用指纹，已用密码登录。锁定后可重试。');
   }
  }
  await enterChat(data.session);
  if(hint&&session){note(hint);setTimeout(()=>{if($('delivery').textContent===hint)note()},4500)}
 }catch(e){if(e.message!=='STALE')gateMessage(explain(e));if(e.message==='LOCKED')$('tryAgain').hidden=false}
 finally{busy(false);updateBio()}
};
const md=window.markdownit({html:false,linkify:false,breaks:true});
md.validateLink=s=>/^https?:\/\//i.test(s);
md.renderer.rules.image=()=>L('<span>〔图片请在电脑查看〕</span>');
function markdown(text){
 const holder=el('div','answer');
 if(text.length>70000){holder.style.whiteSpace='pre-wrap';holder.textContent=text;return holder}
 const frag=DOMPurify.sanitize(md.render(text),{RETURN_DOM_FRAGMENT:true,ALLOWED_TAGS:['p','pre','code','br','h1','h2','h3','h4','h5','h6','ul','li','ol','em','strong','del','s','a','table','thead','tbody','td','th','tr','blockquote','hr','span','div'],ALLOWED_ATTR:['href','title','start']});
 holder.append(frag);
 holder.querySelectorAll('a').forEach(a=>{a.target='_blank';a.rel='noopener noreferrer'});
 holder.querySelectorAll('table').forEach(t=>{const wrap=el('div','sheet');t.replaceWith(wrap);wrap.append(t)});
 if(window.renderMathInElement)try{renderMathInElement(holder,{trust:false,throwOnError:false,maxExpand:200,maxSize:12,
  delimiters:[{left:'$$',right:'$$',display:true},{left:'\\[',right:'\\]',display:true},{left:'\\(',right:'\\)',display:false}]})}catch{}
 return holder;
}
const labels={completed:L('完成'),failed:L('失败'),interrupted:L('中断'),inProgress:L('执行中')};
function render(data,older,first){
 const box=$('messages'),t=$('timeline'),near=t.scrollHeight-t.scrollTop-t.clientHeight<130,y=t.scrollTop,h=t.scrollHeight;
 const rows=data.turns,ids=new Set(rows.map(r=>r.id));
 if(older){turns=[...rows,...turns.filter(r=>!ids.has(r.id))];cursor=data.page}
 else{
  const prior=turns.findIndex(r=>r.id===rows[0]?.id);
  if(first||prior<0){turns=rows;cursor=data.page}else{turns=[...turns.slice(0,prior),...rows];if(!prior)cursor=data.page}
 }
 $('more').hidden=!cursor;
 const children=[];
 for(const row of turns){
  for(const m of row.messages){
   if(m.role==='progress'){children.push(el('div','stage',L('阶段更新 · ')+m.text));continue}
   const user=m.role==='user',meta=el('div','meta'+(user?' user':''));
   if(!user){const mark=el('img');mark.src='/icon192.png';mark.alt='';meta.append(mark,el('strong','','Codex'))}
   const clock=user?row.started:row.ended||row.started;
   if(clock)meta.append(el('time','',new Date(clock*1000).toLocaleString(chinese?'zh-CN':'en-US',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})));
   const copy=el('button');copy.append(icon('copy'));copy.setAttribute('aria-label',L('复制消息'));
   copy.onclick=async()=>{try{await navigator.clipboard.writeText(m.text);copy.textContent=L('已复制')}catch{copy.textContent=L('请长按')}};
   meta.append(copy);
   if(user){
    const bubble=el('div','bubble',m.text);
    if(m.attachments?.length)bubble.append(attachmentCards(m.attachments));
    children.push(bubble,meta);
   }
   else children.push(meta,markdown(m.text));
  }
  if(row.state!=='completed'){
   const live=!row.ended&&['inProgress','interrupted'].includes(row.state);
   children.push(el('div','stage',live?L('正在等待桌面端最终回答…'):(labels[row.state]||L('状态待确认'))+L(' · 请在电脑端核对')));
  }
 }
 if(!children.length)children.push(el('div','empty',L('暂无可显示的内容。')));
 box.replaceChildren(...children);
 if(older)t.scrollTop=y+(t.scrollHeight-h);else if(first||near)t.scrollTop=t.scrollHeight;
}
function compose(){
 const f=$('body');f.style.height='auto';f.style.height=Math.min(f.scrollHeight,Math.floor(window.innerHeight*.20))+'px';
 $('plusFiles').disabled=posting||!selected||review;
 f.readOnly=posting;
 $('send').disabled=posting||!selected||!f.value.trim()||review;
}
function paintList(){
 const s=$('search').value.trim().toLowerCase();
 $('countThreads').textContent=L('已纳入 ')+threads.length+L(' 个');
 $('list').replaceChildren(...threads.filter(x=>matchesThread(x,s)).map(x=>{
  const b=el('button',x.id===selected?'selected':'');b.append(threadLabel(x));b.onclick=()=>{if(posting)return;$('drawer').close();selectThread(x.id)};return b;
 }));
}
let routeKind='';
async function listThreads(){
 try{
  const data=await api('list');threads=data.threads;revision=data.version;
  routeKind=data.route;
  $('route').textContent='Windows · '+(data.label||'LAN');
  paintList();
  if(!threads.length){emptyLibrary();return}
  await selectThread(recoverPicker()||selected||threads[0].id);
 }catch(e){if(e.message!=='STALE')alertText(explain(e))}
}
async function selectThread(id){
 if(!session)return;
 if(selected&&selected!==id)draftMap.set(selected,$('body').value);
 const entry=threads.find(t=>t.id===id);if(!entry)return;
 if(id!==selected){
  selected=id;seq++;loading=false;turns=[];cursor=null;signature='';
  $('body').value=draftMap.get(id)||'';$('title').textContent=entry.title;$('mode').textContent=L('正在同步');
  showFiles();$('transfer').hidden=true;
  $('messages').replaceChildren(el('div','empty',L('读取对话…')));$('more').hidden=true;$('pending').hidden=true;review=true;note();compose();
 }
 await sync();
}
function schedule(){
 clearTimeout(timer);
 if(session&&selected&&!document.hidden)timer=setTimeout(()=>sync(),5000);
}
async function sync(older=false){
 if(!session||!selected||loading||document.hidden)return;
 clearTimeout(timer);
 const s=++seq,id=selected;loading=true;
 try{
  const data=await api('messages',{id,page:older?cursor:null,touch:touched});touched=false;
  if(id!==selected||s!==seq)return;
  $('dot').classList.remove('offline');alertText();
  if(!older){
   const sig=JSON.stringify(data.turns),tail=data.turns.at(-1);
   if(sig!==signature){render(data,false,!signature);signature=sig}
   $('mode').textContent=!tail?L('已连接'):!tail.ended&&['interrupted','inProgress'].includes(tail.state)?L('等待回答'):labels[tail.state]||L('已同步');
   $('pending').hidden=!data.queue.length;$('queuedCount').textContent=L('原生队列 · ')+data.queue.length+L(' 条');
   $('queued').replaceChildren(...data.queue.map((x,n)=>{const d=el('div','',(n+1)+' · '+x.text);if(x.attachments?.length)d.append(attachmentCards(x.attachments));return d}));
   review=data.pendingReview;
   const last=data.recent[0];
   if(review)note(L('有一条消息送达情况不明，请在电脑上核实。'));
   else if(last?.stage==='queued')note(L('已交给原生队列 · 如未开始，请在 Windows 打开该对话。'));
   else if(last?.stage==='delivered'){
    note(L('桌面端已接收'));
    if(data.turns.some(t=>t.state==='completed'&&t.messages.some(m=>m.client===last.mid))&&last.mid!==reported){
     reported=last.mid;api('seen',{}).catch(()=>{});
    }
   }else if(!posting)note();
   compose();
  }else render(data,true,false);
 }catch(e){
  if(id===selected&&s===seq&&e.message!=='STALE'){$('dot').classList.add('offline');alertText(explain(e));review=true;compose()}
 }finally{if(id===selected&&s===seq){loading=false;schedule()}}
}
let reported='';
$('body').oninput=compose;
$('send').onclick=()=>{
 if($('send').disabled)return;
 drawFiles('reviewFiles',selected,false);
 $('dest').textContent=$('title').textContent;$('review').textContent=$('body').value;$('confirm').showModal();$('no').focus();
};
$('no').onclick=()=>$('confirm').close();
$('yes').onclick=async()=>{
 if(!session||posting||review||$('review').textContent!==$('body').value)return;
 const id=selected,text=$('body').value;
 const files=attachments.get(id)||[],batch=files.map(x=>x.id).join(','),gen=epoch;
 const old=pendingMap.get(id),mid=old?.text===text&&old.batch===batch?old.mid:crypto.randomUUID();
 pendingMap.set(id,{mid,text,batch});
 $('confirm').close();posting=true;compose();note(L('正在提交…'));
 try{
  if(files.length)await transferFiles(id,mid,files,gen);
  if(id!==selected||!session||gen!==epoch)return;
  const r=await api('send',{id,mid,text,...(files.length?{attachments:true}:{})},120000);
  if(id!==selected||!session)return;
  if(!['queued','delivered'].includes(r.stage)){review=true;alertText(errors.UNCERTAIN);return}
  pendingMap.delete(id);clearFiles(id);showFiles();$('transfer').hidden=true;
  if($('body').value===text)$('body').value='';
  note(L('已交给原生队列 · 等待原对话接收'));await sync();
 }catch(e){if(e.message!=='STALE'&&gen===epoch){
   if(files.length)uploadFailed(e);else{alertText(explain(e));note(L('提交未确认，请先核实，不会自动重发。'))}
 }}
 finally{if(epoch===gen){posting=false;compose()}}
};
$('threads').onclick=()=>{if(posting)return;$('search').value='';paintList();$('drawer').showModal();checkSelection()};
$('search').oninput=paintList;$('close').onclick=()=>$('drawer').close();
$('refresh').onclick=()=>selected?sync():listThreads();
$('lock').onclick=$('logout').onclick=()=>lock();
$('more').onclick=()=>sync(true);
$('timeline').onscroll=()=>{const b=$('timeline');$('bottom').hidden=(b.scrollHeight-b.scrollTop-b.clientHeight<260)};
$('bottom').onclick=()=>{$('timeline').scrollTop=$('timeline').scrollHeight};
for(const name of ['pointerdown','keydown','touchstart','wheel'])window.addEventListener(name,()=>{activity=Date.now();touched=true},{passive:true});
function expired(){return Date.now()-activity>900000||hiddenAt&&Date.now()-hiddenAt>60000}
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){hiddenAt=Date.now();$('curtain').hidden=false;$('password').value='';clearTimeout(timer)}
 else{if(session&&expired()){lock(true,!!choosing);autoPrompt=true}hiddenAt=0;$('curtain').hidden=true;if(session&&!bioBusy){checkSelection();sync()}else updateBio()}
});
window.addEventListener('pagehide',()=>{if(session)lock()});
setInterval(()=>{if(session&&expired())lock(true,!!choosing)},3000);
window.addEventListener('beforeinstallprompt',e=>{if(!pinned){e.preventDefault();installPrompt=e;$('install').hidden=false}});
$('pin').hidden=pinned||navigator.userAgent.includes('BridgeMobileNative/');
$('pinInfo').hidden=!pinned;
$('pin').onclick=()=>{
 if(!routeKind||posting)return;
 if(!window.confirm(L('将锁定对话并清空未发送的草稿。新页面打开后，点 Chrome 右上角 ⋮ → 添加到主屏幕 → 创建快捷方式。继续吗？')))return;
 lock();location.assign('/index.html?shortcut='+routeKind);
};
$('install').onclick=async()=>{if(installPrompt){await installPrompt.prompt();installPrompt=null;$('install').hidden=true}};
if(!pinned&&!navigator.userAgent.includes('BridgeMobileNative/')&&window.isSecureContext&&'serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
identify();
