"use strict";
const pinned=new URL(location.href).searchParams.has('shortcut');
if(!pinned&&!navigator.userAgent.includes('BridgeMobileNative/')){
 const link=document.createElement('link');link.rel='manifest';link.href='/manifest.webmanifest';document.head.append(link);
}
const $=id=>document.getElementById(id),base=location.origin;
const icons={warning:'M12 3 2 20h20L12 3zM12 9v4m0 3h.1',pulse:'M2 12h5l3-8 4 16 3-8h5',clock:'M21 12a9 9 0 1 0-18 0 9 9 0 0 0 18 0M12 7v6l3 2',chat:'M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-5 3v-3a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M8 9h8m-8 4h5',back:'M19 12H5m7-7-7 7 7 7',more:'M12 5h.1 M12 12h.1 M12 19h.1',search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6',settings:'M5 6h3m4 0h7M4 12h9m4 0h3M5 18h3m4 0h7 M12 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M12 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0',plus:'M5 12h14M12 5v14',folder:'M3 6a2 2 0 0 1 2-2h5l2 3h8a1 1 0 0 1 1 1v11H3z M3 10h18',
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
const errors={LOCKED:L("请先在电脑上配对此浏览器。"),INCORRECT:L("密码错误，请重新输入。"),RATE:L("尝试过于频繁，请稍后再试。连续输错请等待 5 分钟。"),
 BUSY:L("请求处理中，请稍后再试。"),LIMIT:L("已配对的设备过多，请在电脑上撤销旧授权。"),INVALID:L("请求无效，请检查输入。"),
 DENIED:L("对话授权已变更，请重新登录。"),DESKTOP:L("请确认 Windows 桌面客户端已启动并登录。"),WORKSPACE:L("工作目录发生变化。请在电脑上重新授权此对话。"),
 TIMEOUT:L("桌面端暂时没有响应，请稍后刷新。"),REJECTED:L("桌面端未接受请求，请在电脑上检查原对话。"),
 PAGE:L("历史记录页已过期，请刷新。"),UNCERTAIN:L("上次投递结果待核实。请在电脑端核对后再发送。"),
 SERVICE:L("工作站暂时不可用，请确认电脑端服务运行正常。"),NETWORK:L("连接失败。请检查 Wi-Fi 或电脑服务，切勿忽略证书警告。")};
errors.UNCERTAIN=L("尚未核实执行状态。已保留原记录，不会自动重发。");
errors.BIOMETRIC=L("指纹认证未通过或已过期，请重试或使用密码。");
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
let disablingFingerprint=false,drawerOffset=0;
$('fingerDisable').onclick=()=>{if(!posting)$('fingerConfirm').showModal()};
$('fingerKeep').onclick=()=>returnToDrawer($('fingerConfirm'));
$('fingerConfirm').oncancel=e=>{e.preventDefault();returnToDrawer($('fingerConfirm'))};
$('fingerOff').onclick=async()=>{
 disablingFingerprint=true;$('fingerOff').disabled=$('fingerKeep').disabled=true;
 try{
  await api('biometric/disable');bioProfile='eligible';$('fingerOpt').checked=false;lock();
  gateMessage(L('已关闭指纹登录，后续请使用密码。'));
 }catch(e){$('fingerConfirm').close();if(e.message!=='STALE')alertText(explain(e))}
 finally{disablingFingerprint=false;$('fingerOff').disabled=$('fingerKeep').disabled=false}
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
 if(typeof clearQuestionUI==='function')clearQuestionUI();
 if(typeof suspendDesk==='function')suspendDesk();
 if(typeof forgetStudio==='function')forgetStudio();
 if(typeof resetViewer==='function')resetViewer();
 resetWorkspace(preserve);
 const key=session;session='';epoch++;seq++;clearTimeout(timer);
 autoPrompt=false;busy(false);
 if(send&&key)bridgeRequest('/api/logout',{method:'POST',headers:{'X-Mobile':'1','X-Session':key,'Content-Type':'application/json'},body:'{}',keepalive:true,redirect:'error'}).catch(()=>{});
 for(const d of document.querySelectorAll('dialog[open]'))d.close();
 clearReceipt();selected='';threads=[];turns=[];cursor=null;signature='';draftMap.clear();pendingMap.clear();loading=posting=review=false;
 $('password').value=$('body').value=$('search').value='';
 for(const k of ['title','list','messages','review','dest','introThread','queuedCount'])$(k).replaceChildren();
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
md.validateLink=s=>!(/^(?:data|javascript|vbscript):/i.test(s));
md.renderer.rules.link_open=(t,i,o,env)=>{
 const raw=t[i].attrGet('href')||'',n=env.sources.push(raw)-1;
 return '<a data-source="'+n+'">';
};
md.renderer.rules.image=(tokens,i,opts,env)=>{
 const raw=tokens[i].attrGet('src')||'',index=env.sources.push(raw)-1;
 return '<span data-picture="'+index+'"></span>';
};
function markdown(text,files=[]){
 const holder=el('div','answer');
 const env={sources:[]},math=bridgeMath.shield(text);
 if(text.length>70000){holder.style.whiteSpace='pre-wrap';holder.textContent=math.source;bridgeMath.draw(holder,math);decorateAnswer(holder,files,env);return holder}
 const frag=DOMPurify.sanitize(md.render(math.source,env),{RETURN_DOM_FRAGMENT:true,ALLOWED_TAGS:['p','pre','code','br','h1','h2','h3','h4','h5','h6','ul','li','ol','em','strong','del','s','a','table','thead','tbody','td','th','tr','blockquote','hr','span','div'],ALLOWED_ATTR:['title','start','data-picture','data-source']});
 holder.append(frag);
 decorateAnswer(holder,files,env);
 holder.querySelectorAll('table').forEach(t=>{const wrap=el('div','sheet');t.replaceWith(wrap);wrap.append(t)});
 bridgeMath.draw(holder,math);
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
  let inserted=false;
  for(const m of row.messages){
   if(!inserted&&m.role!=='user'){appendQuestionCards(children,row);inserted=true}
   const locate=node=>{node.dataset.turn=row.id;node.dataset.item=m.item||'';return node};
   if(m.role==='progress'){children.push(locate(el('div','stage',L("阶段更新 · ")+m.text)));continue}
   const user=m.role==='user',meta=el('div','meta'+(user?' user':''));
   if(!user){const mark=el('img');mark.src='/icon192.png';mark.alt='';meta.append(mark,el('strong','','Codex'))}
   const clock=user?row.started:row.ended||row.started;
   if(clock)meta.append(el('time','',new Date(clock*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})));
   const copy=el('button');copy.append(icon('copy'));copy.setAttribute('aria-label',L("复制消息"));
   copy.onclick=async()=>{try{await navigator.clipboard.writeText(m.text);copy.textContent=L("已复制")}catch{copy.textContent=L("请长按")}};
   if(!user&&row.state==='completed'){
    const forkLink=el('button','pointFork',L("分支"));forkLink.setAttribute('aria-label',L("从本条回复分支"));
    forkLink.onclick=()=>nameDialog(selected,true,row);meta.append(forkLink);
   }
   if(!user){const quote=el('button','quote',L("引用"));quote.onclick=()=>quoteText(m.text);meta.append(quote)}
   meta.append(copy);
   if(user){
    const bubble=el('div','bubble',m.text);
    if(m.attachments?.length)bubble.append(attachmentCards(m.attachments));
    children.push(locate(bubble),meta);
   }
   else {
    const answer=locate(markdown(m.text,(m.outputs||[]).map(f=>({...f,turn:row.id}))));
    children.push(meta,answer);
   }
  }
  if(!inserted)appendQuestionCards(children,row);
  if(row.state!=='completed'){
   const live=!row.ended&&['inProgress','interrupted'].includes(row.state);
   children.push(el('div','stage',live?L('正在等待桌面端最终回答…'):(labels[row.state]||L('状态待确认'))+L(' · 请在电脑端核对')));
  }
 }
 if(!children.length)children.push(el('div','empty',L("暂无可显示的内容。")));
 box.replaceChildren(...children);observeImages();
 if(older)t.scrollTop=y+(t.scrollHeight-h);else if(first||near)t.scrollTop=t.scrollHeight;
}
// Only a successful, current history response can release the initial block.
// A readiness check reads history. It never replays a send.
let reviewHint='';
function statusLine(before){
 const bar=el('div','sendStatus'),label=el('span'),retry=el('button','text',L("重新检查"));
 bar.hidden=true;label.setAttribute('role','status');retry.type='button';
 retry.onclick=()=>{if(session&&review&&!loading&&!posting)void sync()};
 bar.append(label,retry);$(before).before(bar);
 return {bar,label,retry};
}
const sendHints=[statusLine('composer'),statusLine('longBar')];
function updateSendState(){
 const missingFile=needsFiles(selected);
 const reason=!selected?L("请选择对话"):posting?L("正在提交"):sealedBusy?L("正在保存附件"):
   review?reviewHint||L("正在读取对话，完成后即可发送"):
   missingFile?L("请先核对缺失的附件"):!$('body').value.trim()?L("请先输入消息"):'';
 const send=$('send'),full=$('longSend');
 send.disabled=full.disabled=!!reason;
 send.title=full.title=reason||L("发送消息");
 for(const {bar,label,retry} of sendHints){
  const expanded=bar.parentElement===$('largeEditor');
  const hasReview=receiptData?.phase==='uncertain'&&!$('receipt').hidden&&!$('verifySend').hidden;
  const display=!!selected&&!posting&&!sealedBusy&&(expanded?review||missingFile:review&&!hasReview);
  bar.hidden=!display;
  if(label.textContent!==(display?reason:''))label.textContent=display?reason:'';
  retry.hidden=!review||loading;
 }
}
function compose(){
 const f=$('body');f.style.height='auto';f.style.height=Math.min(f.scrollHeight,Math.floor(window.innerHeight*.20))+'px';
 $('plusFiles').disabled=posting||!selected||review||sealedBusy;
 f.readOnly=posting;
 updateSendState();
 $('expandDraft').disabled=$('modelMenu').disabled=$('fastToggle').disabled=posting||!selected;
}
function paintList(){renderInbox()}
let routeKind='',routeLabel='LAN';
async function listThreads(){
 try{
  const data=await api('list');threads=data.threads;revision=data.version;activityStamp=data.activity||'';
  routeKind=data.route;
  $('route').textContent='Windows · '+(data.label||'LAN');
  routeLabel=data.label||'LAN';
  const id=await loadPersonal(data);if(session)scheduleIncoming();
  if(!session)return;
  paintList();
  if(!threads.length){emptyLibrary();openDrawer();return}
  const restore=recoverPicker()||id||selected;
  if(restore&&threads.some(x=>x.id===restore)){await selectThread(restore);return}
  emptyLibrary();openDrawer();
 }catch(e){if(e.message!=='STALE')alertText(explain(e))}
}
async function selectThread(id,skipAnchor=false){
 if(!session)return;
 if(selected&&selected!==id){saveCurrent();draftMap.set(selected,$('body').value)}
 const entry=threads.find(t=>t.id===id);if(!entry)return;
 if(id!==selected){
  if(questionPopup.open&&questionUI.busy)return;
  if(questionPopup.open)closeQuestions();
  resetHistory();resetControls();enterDraft135(id);
  if(typeof onThreadChange==='function')onThreadChange();
  clearReceipt();selected=id;seq++;loading=false;turns=[];cursor=null;signature='';
  questionBadge();$('body').value=draftMap.get(id)||'';$('title').textContent=entry.title;$('mode').textContent=L("正在同步");
  showFiles();openState(id,skipAnchor);$('transfer').hidden=true;
  $('messages').replaceChildren(el('div','empty',L("读取对话…")));$('more').hidden=true;$('pending').hidden=true;review=true;reviewHint='';note();compose();
 }
 await sync();
}
function schedule(){
 clearTimeout(timer);
 if(session&&selected&&!document.hidden)timer=setTimeout(()=>sync(),typeof liveTask!=='undefined'&&(liveTask||queueCount||review||posting)?5000:12000);
}
async function sync(older=false){
 if(!session||!selected||loading||document.hidden)return;
 // A full-screen draft can be opened before the first history page arrives.
 // Keep the existing foreground cadence only until that block is resolved.
 if(!older&&!posting&&(($('largeEditor').open&&!review)||
    document.querySelector('dialog[open]:is(#drawer,#prefs,#studio,#outbox,#receive,#records,#lookup,#viewer,#questionPanel)'))){schedule();return}
 clearTimeout(timer);
 const s=++seq,id=selected;loading=true;
 if(review)updateSendState();
 try{
  const data=await api('messages',{id,page:older?cursor:null,touch:touched});touched=false;
  if(id!==selected||s!==seq)return;
  $('dot').classList.remove('offline');alertText();
  if(!older){
   const sig=JSON.stringify(data.turns),tail=data.turns.at(-1);
   if(!historyReading&&(sig!==signature||pendingAnchor)){
    render(data,false,!signature);signature=sig;
    if(pendingAnchor)await resumeAnchor(id);
    if(id!==selected||s!==seq)return;
   }
   if(data.activity)updateActivity(id,data.activity);
   $('mode').textContent=!tail?L("已连接"):!tail.ended&&['interrupted','inProgress'].includes(tail.state)?L("等待回答"):labels[tail.state]||L("已同步");
   $('pending').hidden=!data.queue.length;$('queuedCount').textContent=L("排队中 ")+data.queue.length+(data.queueMore?'+':'')+L(" 条");
   review=!!data.pendingReview;
   reviewHint=review?L("上次投递待核实，请先检查原对话"):'';
   if(!posting||data.delivery?.mid===currentMid){
    reconcileReceipt(id,data);
    if(!posting)note();
   }
   if(data.queue.length&&!data.delivery)$('mode').textContent=L("排队中");
   updateControls(data);afterQuestionSync();
   const last=data.recent[0];
   if(last?.stage==='delivered'&&data.turns.some(t=>t.state==='completed'&&t.messages.some(m=>m.client===last.mid))&&last.mid!==reported){
    reported=last.mid;api('seen',{}).catch(()=>{});
   }
   compose();
  }else render(data,true,false);
 }catch(e){
  if(id===selected&&s===seq&&e.message!=='STALE'){
   $('dot').classList.add('offline');alertText(explain(e));
   if(['DESKTOP','TIMEOUT','REJECTED'].includes(e.message))showOffline();
   review=true;reviewHint=L("暂时无法同步，可继续编辑");
   $('mode').textContent=L("同步失败");
   if(!signature&&!historyReading&&!older)$('messages').replaceChildren(el('div','empty',L("暂时无法读取对话。")));
   compose();
  }
 }finally{if(id===selected&&s===seq){loading=false;updateSendState();schedule()}}
}
let reported='',currentMid='',receiptData=null,checkingDelivery=false,receiptTimer;
function clearReceipt(keep=false){
 if(!keep)currentMid='';
 receiptData=null;
 clearTimeout(receiptTimer);$('receipt').hidden=true;$('receiptTitle').textContent='';$('receiptHint').textContent='';
 $('wake').hidden=$('verifySend').hidden=true;
}
function waitTime(n){
 n=Math.max(0,Math.floor(n||0));if(n<60)return n+L(" 秒");
 return n<3600?Math.floor(n/60)+L(" 分 ")+n%60+L(" 秒"):Math.floor(n/3600)+L(" 小时 ")+Math.floor(n/60)%60+L(" 分");
}
function showOffline(){
 showReceipt({phase:'offline',reason:'desktop',manual:true,mid:''});
}
function showReceipt(d){
 if(!d){clearReceipt();return}
 receiptData=d;
 const phase=d.phase,s=waitTime(d.seconds),start=d.started?new Date(d.started*1000).toLocaleTimeString('zh-CN',{hour12:false}):'';
 const titles={
  submitting:L("正在提交"),waiting:L("已排队，等待 Windows 接收"),activating:L("已请求唤起，正在核对是否开始"),
  busy:L("前一项仍在执行，当前消息排队中"),behind:L("前面还有其他消息"),checking:L("正在核对投递状态"),
  running:L("Windows 正在执行"),received:L("已在原对话中找到消息"),done:L("已完成"),failed:L("执行失败"),stopped:L("执行已中断"),
  rejected:L("此次提交被桌面端拒绝"),checked:L("投递已人工核对"),uncertain:L("尚未确认是否送达"),revoked:L("对话授权已变更"),
  slow:L("Windows 尚未开始执行"),open_error:L("未能唤起 Windows 对话"),offline:L("暂时无法核对桌面状态")
 };
 let title=titles[phase]||L("等待确认");
 const pending=['waiting','activating','busy','behind','checking','slow','open_error'].includes(phase);
 const heading={waiting:L("排队中"),activating:L("唤起中"),busy:L("执行中 · 排队"),behind:L("排队中"),submitting:L("提交中"),
  slow:L("未启动"),open_error:L("唤起失败"),offline:L("未连接"),uncertain:L("待核实"),checking:L("核对中"),revoked:L("授权已变更"),
  rejected:L("未提交"),running:L("执行中"),received:L("已接收"),failed:L("失败"),stopped:L("已中断")};
 if(heading[phase])$('mode').textContent=heading[phase];
 if(pending)title+=L(" · 已等 ")+s;
 if(phase==='behind'&&d.queue_pos>1)title=L("队列第 ")+d.queue_pos+L(" 位 · 已等 ")+s;
 if(phase==='running'&&start)title+=' · '+start+L(" 开始");
 const details={
  waiting:L("服务会自动检查，手机离开页面也会继续。"),activating:L("已尝试 ")+d.wakes+L(" 次。未重复提交。"),
  busy:L("前一项结束后自动检查。"),behind:L("按原队列顺序执行，不会插队。"),checking:L("暂时没有执行回执，请勿重复发送。"),
  slow:L("请检查电脑是否已登录且没有待处理的批准。可再次唤起，消息不会重发。"),
  open_error:L("未能启动 Codex。请检查桌面客户端。"),offline:L("可从手机请求打开原对话，不会发送消息。"),
  rejected:L("原消息未进入队列，可检查后重新提交。"),uncertain:L("先点复查。若仍未确认，请在电脑端核对投递，勿重复提交。"),
  failed:L("请在原对话查看失败原因。"),stopped:L("请核对原对话，需要时再提交。"),revoked:L("请刷新对话名单后检查。")
 };
 if(phase==='done'&&d.ended)title=L("本次任务已完成 · ")+new Date(d.ended*1000).toLocaleTimeString('zh-CN',{hour12:false});
 $('receiptTitle').textContent=title;$('receiptHint').textContent=details[phase]||'';
 $('receipt').className=['failed','stopped','slow','uncertain','open_error','offline','rejected','revoked'].includes(phase)?'warn':['done','running','checked','received'].includes(phase)?'compact':'';
 $('wake').hidden=!(d.canWake||phase==='offline');
 $('wake').textContent=phase==='offline'?L("打开桌面端"):L("唤起对话");
 $('verifySend').hidden=!(pending||['uncertain','offline'].includes(phase));
 $('receipt').hidden=false;compactReceipt(d);
}
function reconcileReceipt(id,data){
 const receipt=data.delivery;
 const stale=pendingMap.get(id);
 const found=data.recent.find(x=>x.mid===stale?.mid);
 if(found&&['queued','delivered'].includes(found.stage)){
  if($('body').value===stale.text&&stale.batch===(attachments.get(id)||[]).map(f=>f.id).join(',')){
   if($('largeEditor').open&&$('longText').value===stale.text){$('longText').value='';largeCount()}
   $('body').value='';clearFiles(id);showFiles();$('transfer').hidden=true;draftMap.delete(id);clearSent(id);
  }
  pendingMap.delete(id);
  const entry=boxEntry(stale.mid);if(entry&&!posting)void retire(entry,false).catch(()=>{});
 }else if(found&&['checked','rejected'].includes(found.stage))pendingMap.delete(id);
 if(receipt){
  if(['done','failed','stopped','received','running','checked'].includes(receipt.phase)&&data.turns.at(-1)?.messages?.every(m=>m.client!==receipt.mid)){clearReceipt();return}
  showReceipt(receipt);
 }else if(data.pendingReview){
  showReceipt({phase:'uncertain',mid:''});
 }else if(!posting)clearReceipt();
}
async function checkDelivery(wake){
 if(checkingDelivery||!session||!selected||posting)return;
 const id=selected,prev=receiptData,gen=epoch;
 checkingDelivery=true;$('wake').disabled=$('verifySend').disabled=true;
 try{
  if(wake&&prev?.phase==='offline'){
   await api('desktop/open',{id});
   if(gen===epoch&&id===selected)note(L("已请求启动 Windows 客户端，稍后自动核验。"));
  }else if(prev?.mid){
   const r=await api('delivery',{id,mid:prev.mid,action:wake?'wake':'check'},60000);
   if(gen===epoch&&id===selected){showReceipt(r.delivery);await sync()}
  }else await sync();
 }catch(e){if(e.message!=='STALE'&&gen===epoch&&id===selected)alertText(explain(e))}
 finally{checkingDelivery=false;$('wake').disabled=$('verifySend').disabled=false}
}
$('wake').onclick=()=>checkDelivery(true);
$('verifySend').onclick=()=>checkDelivery(false);
$('body').oninput=()=>{compose();edited()};
function rememberDrawer(){drawerOffset=$('list').scrollTop}
function openDrawer(restore=false){
 if(posting||sealedBusy||!session||$('drawer').open)return;
 if(!restore){$('search').value='';activeFilter='全部'}
 paintList();$('drawer').showModal();
 const box=$('list');box.scrollTop=drawerOffset;
 if(!restore)box.querySelector('.selected')?.scrollIntoView({block:'nearest'});
 void checkSelection();
}
$('threads').onclick=()=>openDrawer();
$('drawer').addEventListener('close',()=>{if(session&&!document.querySelector('dialog[open]'))markIfRead()});
$('search').oninput=paintList;
$('close').onclick=()=>{rememberDrawer();$('drawer').close()};
$('refresh').onclick=async()=>{closePrefs();await checkSelection();if(selected)await sync()};
$('lock').onclick=$('logout').onclick=()=>lock();
$('more').onclick=()=>sync(true);
$('timeline').onscroll=()=>{const b=$('timeline');$('bottom').hidden=(b.scrollHeight-b.scrollTop-b.clientHeight<260);recordPosition();markIfRead()};
$('bottom').onclick=()=>{$('timeline').scrollTop=$('timeline').scrollHeight};
for(const name of ['pointerdown','keydown','touchstart','wheel'])window.addEventListener(name,()=>{activity=Date.now();touched=true},{passive:true});
function expired(){return Date.now()-activity>900000||hiddenAt&&Date.now()-hiddenAt>60000}
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){if(session)saveCurrent();hiddenAt=Date.now();$('curtain').hidden=false;$('password').value='';clearTimeout(timer)}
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
