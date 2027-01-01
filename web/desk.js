"use strict";
const modern=nativeApp&&location.origin==='https://appassets.androidplatform.net';
let port=null,portId=0,connected,requestedThread='',storage=null,scope='',savingTimer,positionTimer,versionOfSave=0;
let activeFilter='全部',syncTime=0,offline=false,restoring=false,pendingAnchor=null,historyReading=false;
let queryHere=false,lookupNext=null,lookupText='',hitMode=false,searchVersion=0,positionJob=0,autoNotice=false;
let currentSettings={},dismissedReceipt='',storageOK=false;
const inflight=new Map(),portReady=new Promise(resolve=>connected=resolve);
const issues={failed:L("执行失败"),stopped:L("任务中断"),attention:L("待你处理"),slow:L("尚未启动"),uncertain:L("投递待核实"),revoked:L("授权已变化"),open_error:L("唤起失败"),offline:L("桌面连接中断"),rejected:L("提交未成功")};
const idleState=()=>({last:'',drafts:{},positions:{},autosave:true,remember:true});
let savedExpiry;
const stateLabel=text=>{
 clearTimeout(savedExpiry);$('draftState').textContent=text;
 if([L("已加密保存"),L("附件已加密暂存"),L("已加密")].includes(text))savedExpiry=setTimeout(()=>{$('draftState').textContent=''},1800);
};
function scopeAllowed(id){return !!id&&threads.some(x=>x.id===id)}
function noteInfo(text){$('settingsInfo').textContent=text}
function bridgeCall(op,options={}){
 if(!port)return Promise.reject(Error('PORT'));
 return new Promise((resolve,reject)=>{
  const id=++portId;
  const timer=setTimeout(()=>{inflight.delete(id);reject(Error('NATIVE'))},op==='permission'||op==='boxSeal'||op==='boxClipboard'?90000:15000);
  inflight.set(id,{resolve,reject,timer});
  port.postMessage(JSON.stringify({id,op,...options}));
 });
}
window.addEventListener('message',e=>{
 if(!modern||port||!e.isTrusted||e.data!=='BridgeMobile.Personal.1'||e.ports.length!==1)return;
 port=e.ports[0];
 port.onmessage=({data})=>{
  try{
   const m=JSON.parse(data);
   if(m.jump){
    requestedThread=m.jump;
    if(session&&storage&&scopeAllowed(m.jump)&&!posting&&!document.hidden&&!document.querySelector('dialog[open]'))jumpNotice();
    return;
   }
   const p=inflight.get(m.id);if(!p)return;
   clearTimeout(p.timer);inflight.delete(m.id);
   if(!m.ok)return p.reject(Error('NATIVE'));
   p.resolve(JSON.parse(m.value));
  }catch{}
 };
 port.start();connected(true);
});
async function jumpNotice(){
 if(!requestedThread||!scopeAllowed(requestedThread)||posting||!session||document.hidden)return;
 const id=requestedThread;requestedThread='';jumpToQuestionNotice(id);
 if($('drawer').open)$('drawer').close();
 await selectThread(id,true);if(historyReading)goLatest();
}
function localDB(){
 return new Promise((resolve,reject)=>{
  const req=indexedDB.open('cbm-personal-v1',1);
  req.onupgradeneeded=()=>req.result.createObjectStore('items');
  req.onerror=()=>reject(req.error);req.onsuccess=()=>resolve(req.result);
 });
}
async function browserVault(op,name,value){
 const db=await localDB();
 const act=(method,...args)=>new Promise((resolve,reject)=>{
  const tx=db.transaction('items',method==='get'?'readonly':'readwrite');
  const req=tx.objectStore('items')[method](...args);
  tx.oncomplete=()=>resolve(req.result);tx.onerror=tx.onabort=()=>reject(Error('DISK'));
 });
 try{
  if(op==='clear'){await act('delete',name);return}
  let key=await act('get','key');
  if(!key){
   key=await crypto.subtle.generateKey({name:'AES-GCM',length:256},false,['encrypt','decrypt']);
   try{await act('add',key,'key')}catch{key=await act('get','key')}
  }
  const type={name:'AES-GCM',additionalData:new TextEncoder().encode(name)};
  if(op==='load'){
   const row=await act('get',name);
   return row?JSON.parse(new TextDecoder().decode(await crypto.subtle.decrypt({...type,iv:row.iv},key,row.cipher))):{};
  }
  const iv=crypto.getRandomValues(new Uint8Array(12)),cipher=await crypto.subtle.encrypt({...type,iv},key,new TextEncoder().encode(value));
  await act('put',{iv,cipher},name);
 }finally{db.close()}
}
let browserQueue=Promise.resolve();
function vault(op,data){
 const k=scope;
 if(modern)return bridgeCall(op,{scope:k,data});
 const job=browserQueue.catch(()=>{}).then(()=>browserVault(op,k,data));browserQueue=job;return job;
}
async function loadPersonal(data){
 const gen=epoch;scope=data.scope||'';
 storage=idleState();storageOK=false;updateNetwork(data);
 if(modern){
  await Promise.race([portReady,new Promise(resolve=>setTimeout(resolve,4200))]);
  if(gen!==epoch)return '';
  try{currentSettings=await bridgeCall('prefs');requestedThread=currentSettings.target||requestedThread}catch{}
 }
 if(gen!==epoch)return '';
 if(scope)try{
  const saved=await vault('load');if(gen!==epoch)return '';
  storage={...idleState(),...saved};storageOK=true;
  for(const id of Object.keys(storage.positions))if(!scopeAllowed(id))delete storage.positions[id];
  for(const id of Object.keys(storage.versions||{}))if(!scopeAllowed(id))delete storage.versions[id];
  for(const [id,d] of Object.entries(storage.drafts)){
   if(!scopeAllowed(id)){delete storage.drafts[id];continue}
   if(storage.autosave){draftMap.set(id,d.text||'');if(d.mid&&!d.files?.length)pendingMap.set(id,{text:d.text,mid:d.mid,batch:''})}
  }
 }catch{stateLabel(L("本机存储不可用"))}
 if(storageOK)await loadBox(gen);
 if(storageOK&&gen===epoch)await loadDownloads();
 if(modern&&currentSettings.alerts&&currentSettings.allowed&&!currentSettings.active){
  void notices(true,false).catch(()=>{});
 }
 const chosen=scopeAllowed(requestedThread)?requestedThread:(storage?.remember?storage.last:'');
 jumpToQuestionNotice(requestedThread);requestedThread='';return chosen;
}
function writeLocal(hint=false){
 clearTimeout(savingTimer);
 if(!session||!scope||!storageOK||!storage){
  if(hint)stateLabel(L("仅本次会话保存"));return;
 }
 const gen=epoch,job=++versionOfSave;
 const payload=JSON.stringify(storage);
 if(payload.length>620000){stateLabel(L("草稿过多，请清理"));return}
 vault('save',payload).then(()=>{
  if(gen===epoch&&job===versionOfSave&&hint)stateLabel($('body').value?L("已加密保存"):'');
 }).catch(()=>{if(gen===epoch)stateLabel(L("保存失败，暂勿退出"))});
}
function capturePosition(){
 if(!session||!storage?.remember||!selected||restoring||pendingAnchor||!$('messages').children.length)return;
 const pane=$('timeline'),rect=pane.getBoundingClientRect();
 if(!rect.height)return;
 const bottom=!historyReading&&pane.scrollHeight-pane.scrollTop-pane.clientHeight<80;
 let focus=null;
 for(const node of $('messages').querySelectorAll('[data-turn]')){
  const r=node.getBoundingClientRect();if(r.bottom>rect.top+4){focus={turn:node.dataset.turn,item:node.dataset.item,offset:Math.round(r.top-rect.top)};break}
 }
 if(focus||bottom)storage.positions[selected]={...focus,bottom};
}
function recordPosition(){
 if(!storage?.remember||restoring||pendingAnchor||!session||!selected)return;
 clearTimeout(positionTimer);
 positionTimer=setTimeout(()=>{capturePosition();writeLocal()},420);
}
function saveCurrent(hint=false){
 if(!storage||!session||!selected||!scopeAllowed(selected))return;
 clearTimeout(positionTimer);capturePosition();
 if(storage.remember)storage.last=selected;
 const text=$('body').value;draftMap.set(selected,text);
 if(storage.autosave&&typeof trackVersion==='function')trackVersion(selected,text);
 if(storage.autosave){
  const attached=attachments.get(selected)||[];
  const localDraft=ledger?.entries.find(x=>x.id===selected&&x.kind==='draft'&&!x.parked);
  if(localDraft&&localDraft.text!==text){localDraft.text=text;void persistBox().catch(()=>stateLabel(L("发件箱未更新")))}
  const files=[...missing(selected),...attached.map(f=>({name:f.name,size:f.size}))];
  if(text||files.length)storage.drafts[selected]={text,files,mid:pendingMap.get(selected)?.mid||''};
  else delete storage.drafts[selected];
 }else delete storage.drafts[selected];
 writeLocal(hint);
}
function edited(){
 if(!storage||!selected)return;
 if(typeof recordEdit==='function')recordEdit();
 if(!storage.autosave){stateLabel(L("仅本次会话"));return}
 clearTimeout(savingTimer);stateLabel(L("正在保存…"));
 savingTimer=setTimeout(()=>saveCurrent(true),650);
}
function clearSent(id){
 draftMap.delete(id);if(storage){delete storage.drafts[id];writeLocal()}
 stateLabel('');fileGuard();
}
function forgetFile(id,file){
 if(storage?.drafts[id])storage.drafts[id].files=storage.drafts[id].files.filter(f=>f.name!==file.name||f.size!==file.size);
}
function missing(id){
 const live=[...(attachments.get(id)||[])];
 return (storage?.drafts[id]?.files||[]).filter(f=>{
  const at=live.findIndex(a=>a.name===f.name&&a.size===f.size);
  if(at<0)return true;live.splice(at,1);return false;
 });
}
function needsFiles(id){return !!id&&missing(id).length>0}
function fileGuard(){
 const blocked=needsFiles(selected);
 $('draftGuard').hidden=!blocked;
 $('filesNeeded').textContent=blocked?L("请重选 ")+missing(selected).map(f=>f.name).join('、').slice(0,95)+L("，或清除记录后仅发送当前内容。"):'';
}
$('dropNeeded').onclick=()=>{
 if(storage?.drafts[selected])storage.drafts[selected].files=[];
 fileGuard();compose();writeLocal();
};
function openState(id,skip){
 currentSettings.current=id;
 stateLabel(!storageOK?L("暂存于当前页面"):storage?.drafts[id]?L("草稿已恢复"):'');
 if(storage?.remember){
  storage.last=id;pendingAnchor=skip?null:storage.positions[id];
  if(pendingAnchor?.bottom)pendingAnchor=null;
 }
 fileGuard();writeLocal();
}
function suspendDesk(){
 saveCurrent();resetDownloads();clearBoxSession();clearActions();clearTimeout(positionTimer);clearTimeout(savingTimer);
 ++versionOfSave;storage=null;scope='';storageOK=false;requestedThread='';
 activeFilter='全部';resetHistory();clearLookup();
 for(const id of ['chatID','filesNeeded','draftState','settingsInfo','problemBar','lookupHint'])$(id).textContent='';
 $('problemBar').hidden=true;$('draftGuard').hidden=true;
}
function updateNetwork(data){
 if(data.deviceLabel){
  $('deviceRow').hidden=false;
  $('deviceTag').textContent=data.deviceLabel+' · '+L(data.directReply?'已授权':'未授权');
 }
 offline=!!data.stale;
 if(!offline)syncTime=Date.now();
 $('dot').classList.toggle('offline',offline);
 $('inboxNet').textContent=offline?L("同步中断"):routeLabel;
 $('inboxNet').classList.toggle('stale',offline);
 refreshProblem();
}
function refreshProblem(){
 const issues=threads.filter(t=>t.problem&&t.id===selected),bar=$('problemBar');
 bar.hidden=!offline&&!issues.length;
 bar.textContent=offline?L("同步中断 · 点按重试"):L("当前对话需要处理 · 查看任务 ›");
}
$('problemBar').onclick=()=>{
 if(offline){void checkSelection();if(selected)void sync();return}
 if(selected)showTasks(selected);
};
function compactReceipt(d){
 clearTimeout(receiptTimer);
 if(['done','received','checked'].includes(d.phase)){
  const key=d.mid+'|'+d.phase;
  if(dismissedReceipt===key){$('receipt').hidden=true;return}
  receiptTimer=setTimeout(()=>{if(receiptData===d){$('receipt').hidden=true;dismissedReceipt=key}},2600);
 }
 if(d.phase==='running')$('receipt').hidden=true;
 if(d.phase==='waiting'||d.phase==='busy'||d.phase==='behind')$('receiptHint').textContent='';
}

function renderInbox(){
 const q=$('search').value.trim().toLowerCase(),box=$('list'),top=box.scrollTop;
 const rules={'全部':()=>true,'未读':r=>r.unread,'待回答':r=>!!r.questionCount,'执行中':r=>r.task==='running'||r.queued,'异常':r=>!!r.problem};
 const counts=Object.keys(rules).map(name=>{
  const b=el('button',activeFilter===name?'on':'',L(name));
  b.dataset.filter=name;b.setAttribute('aria-pressed',String(name===activeFilter));
  b.append(el('small','',threads.filter(rules[name]).length));
  b.onclick=()=>{activeFilter=name;box.scrollTop=0;paintList()};return b;
 });
 $('filters').replaceChildren(...counts);
 const rows=threads.filter(x=>matchesThread(x,q)&&rules[activeFilter](x)).sort((a,b)=>Number(!!storage?.pins?.includes(b.id))-Number(!!storage?.pins?.includes(a.id)));
 $('countThreads').textContent=offline?L("上次同步的列表 · 点按重试"):rows.length+L(" 个对话");
 $('countThreads').onclick=()=>checkSelection();
 $('close').hidden=!selected;
 $('inboxNet').textContent=offline?L("同步中断"):routeLabel;
 $('inboxNet').classList.toggle('stale',offline);
 refreshProblem();
 const nodes=rows.map(x=>{
  const live=x.task==='running',danger=x.problem,queued=x.queued;
  const b=el('button',x.id===selected?'selected':'');
  b.dataset.tid=x.id;holdAction(b,()=>rowActions(x));
  const iconBox=el('span','square'+(danger?' danger':live?' live':queued?' waiting':''));
  iconBox.append(icon(danger?'warning':live?'pulse':queued?'clock':'chat'));
  const area=el('span','threadLabel'),head=el('span','inbox-head');
  if(x.unread){const dot=el('i','new-reply');dot.setAttribute('aria-label','未读');head.append(dot)}
  if(storage?.pins?.includes(x.id))head.append(el('small','pinTag',L("置顶")));
  head.append(el('b','',x.title),el('time','',replyDate(x.replyMs)));
  const desc=el('span','inbox-foot');
  const draft=(x.id===selected?$('body').value:draftMap.get(x.id))||attachments.get(x.id)?.length||needsFiles(x.id);
  const tag=danger?(issues[danger]||L("需要处理")):live?(queued?L("执行中 · 排队"):'执行中'):queued?L("排队中"):taskLabels[x.task]||L("待同步");
  desc.append(el('span','task-pill '+(danger?'failed':live?'running':queued?'queued':''),tag));
  if(x.questionCount)desc.prepend(el('span','questionPill',L("待回答 ")+x.questionCount));
  if(draft)desc.append(el('span','isDraft',L("草稿")));
  if(danger&&x.waitSec>0&&['slow','open_error','uncertain'].includes(danger))desc.append(el('small','',waitTime(x.waitSec)));
  else desc.append(el('small','',x.folder||''));
  area.append(head,desc);b.append(iconBox,area);
  b.onclick=()=>{
   if(posting)return;
   rememberDrawer();$('drawer').close();
   if(x.id===selected&&!historyReading)markIfRead();
   if(activeFilter==='待回答')questionUI.notice=x.id;
   void selectThread(x.id);
  };
  return b;
 });
 if(!rows.length)nodes.push(el('div','empty',q?L("没有匹配的对话，试试查正文。"):activeFilter==='异常'?L("暂无需要处理的任务"):activeFilter==='全部'?L("点右下角 ＋，新建或纳入一个对话。"):L("当前没有")+activeFilter+L("对话。")));
 box.replaceChildren(...nodes);box.scrollTop=top;
}
function clearLookup(){
 ++searchVersion;lookupNext=null;lookupText='';$('words').value='';$('hits').replaceChildren();$('nextHits').hidden=true;
}
function openSearch(here=false,again=false){
 if(!session||posting)return;
 if(!again){
  clearLookup();queryHere=!!selected&&here;
  $('words').value=here?'':$('search').value;
  $('lookupHint').textContent=L("只搜索已纳入对话的消息，不检索附件内容。");
 }
 $('scopeHere').hidden=!selected;
 $('scopeHere').classList.toggle('on',queryHere);$('scopeAll').classList.toggle('on',!queryHere);
 if(!$('lookup').open)$('lookup').showModal();
 if(!again&&$('words').value.trim())void lookup();
}
function searchScope(here){
 if(queryHere===here)return;
 queryHere=here;lookupNext=null;
 $('scopeHere').classList.toggle('on',here);$('scopeAll').classList.toggle('on',!here);
 if($('words').value.trim())void lookup();
}
function highlight(node,term){
 if(!term)return;
 const w=document.createTreeWalker(node,NodeFilter.SHOW_TEXT),texts=[];
 while(w.nextNode())if(!w.currentNode.parentElement.closest('button,mark,.katex,.outputCard'))texts.push(w.currentNode);
 let max=120;
 for(const t of texts){
  const text=t.nodeValue,lower=text.toLowerCase();let index=0,pos=lower.indexOf(term.toLowerCase());
  if(pos<0)continue;
  const frag=document.createDocumentFragment();
  while(pos>=0&&max-->0){
   frag.append(text.slice(index,pos),el('mark','',text.slice(pos,pos+term.length)));index=pos+term.length;pos=lower.indexOf(term.toLowerCase(),index);
  }
  frag.append(text.slice(index));t.replaceWith(frag);
  if(max<=0)break;
 }
}
async function lookup(more=false){
 const term=$('words').value.trim();
 if(!term){$('lookupHint').textContent=L("请输入关键词");return}
 const ticket=++searchVersion,gen=epoch;
 if(!more||term!==lookupText){lookupNext=null;lookupText=term;$('hits').replaceChildren()}
 $('words').blur();$('lookupHint').textContent=L("搜索中…");$('nextHits').hidden=true;
 try{
  const data=await api('search',{term,id:queryHere?selected:null,next:lookupNext},55000);
  if(gen!==epoch||ticket!==searchVersion||!$('lookup').open)return;
  lookupNext=data.next;
  for(const value of data.hits){
   const row=threads.find(t=>t.id===value.id);if(!row)continue;
   const b=el('button','match'),content=el('span','',value.snippet);
   highlight(content,term);b.append(el('strong','',row.title),content);
   b.onclick=()=>jumpToHit(value,term);$('hits').append(b);
  }
  $('nextHits').hidden=!lookupNext;
  const count=$('hits').childElementCount;
  $('lookupHint').textContent=(count?L("找到 ")+count+L(" 处"):L("没有找到匹配的消息"))+(lookupNext?L(" · 还有记录可以继续搜索"):'');
 }catch(e){if(ticket===searchVersion&&e.message!=='STALE')$('lookupHint').textContent=explain(e)}
}
function resetHistory(){
 positionJob++;pendingAnchor=null;restoring=false;historyReading=false;hitMode=false;$('anchorBar').hidden=true;
}
function moveTo(node,offset=6){
 const t=$('timeline');
 t.scrollTop+=node.getBoundingClientRect().top-t.getBoundingClientRect().top-offset;
}
function targetNode(turn,item){
 const nodes=[...$('messages').querySelectorAll('[data-turn]')].filter(x=>x.dataset.turn===turn);
 return nodes.find(x=>x.dataset.item===item)||nodes[0];
}
function showHistory(data,search){
 historyReading=true;hitMode=search;
 $('anchorBar').hidden=false;$('goSearch').hidden=!search;$('whereAmI').textContent=search?L("已定位原文"):L("上次阅读位置");
 render(data,false,true);$('bottom').hidden=true;
}
async function resumeAnchor(id){
 const target=pendingAnchor,key=++positionJob,gen=epoch;
 if(!target?.turn){pendingAnchor=null;return}
 restoring=true;
 try{
  let node=targetNode(target.turn,target.item);
  if(!node){
   const data=await api('locate',{id,turn:target.turn},55000);
   if(key!==positionJob||gen!==epoch||id!==selected)return;
   showHistory(data,false);node=targetNode(target.turn,target.item);
  }
  if(node){
   moveTo(node,target.offset);
   const initial=$('timeline').scrollTop;
   setTimeout(()=>{if(key===positionJob&&node.isConnected&&Math.abs(initial-$('timeline').scrollTop)<5)moveTo(node,target.offset)},520);
  }
 }catch(e){if(e.message!=='STALE')alertText(L("原阅读位置暂时不可用，已显示最新消息。"))}
 finally{if(positionJob===key){pendingAnchor=null;restoring=false}}
}
async function jumpToHit(value,term){
 if(!session||posting||!scopeAllowed(value.id))return;
 const gen=epoch,ticket=++searchVersion;
 $('lookupHint').textContent=L("正在定位原文…");
 try{
  const data=await api('locate',{id:value.id,hit:value.hit},55000);
  if(gen!==epoch||ticket!==searchVersion||!$('lookup').open)return;
  $('lookup').close();if($('drawer').open)$('drawer').close();
  if(value.id!==selected)await selectThread(value.id,true);
  if(gen!==epoch||value.id!==selected)return;
  resetHistory();showHistory(data,true);
  const node=targetNode(data.anchor,data.item);
  if(node){highlight(node,term);node.classList.add('located');moveTo(node.querySelector('mark')||node,25)}
  else alertText(L("已定位到对应轮次。"));
 }catch(e){if(e.message!=='STALE')$('lookupHint').textContent=explain(e)}
}
function goLatest(){
 resetHistory();signature='';turns=[];cursor=null;
 $('more').hidden=true;$('messages').replaceChildren(el('div','empty',L("读取最新消息…")));
 if(!loading)void sync();else setTimeout(()=>{if(session&&!historyReading&&!signature)void sync()},600);
}
$('goSearch').onclick=()=>openSearch(false,true);
$('latest').onclick=goLatest;
$('words').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();lookup()}};
$('words').oninput=()=>{if($('words').value.trim()!==lookupText){++searchVersion;lookupNext=null;$('hits').replaceChildren();$('nextHits').hidden=true;$('lookupHint').textContent=L("点搜索查看正文结果。")}};
$('runSearch').onclick=()=>lookup();
$('nextHits').onclick=()=>lookup(true);
$('scopeHere').onclick=()=>searchScope(true);$('scopeAll').onclick=()=>searchScope(false);
$('findHere').onclick=()=>openSearch(true);$('findAll').onclick=()=>openSearch(false);
$('addMenu').onclick=()=>{if(!posting)$('addChoice').showModal()};

function dialogClose(d){
 if(d===$('lookup'))++searchVersion;
 d.close();
 if(!document.querySelector('dialog[open]'))markIfRead();
}
for(const b of document.querySelectorAll('button[data-dismiss]'))b.onclick=()=>dialogClose(b.closest('dialog'));
function closePrefs(){if($('prefs').open)dialogClose($('prefs'))}
function showPrefs(){
 if(!session||posting||$('prefs').open)return;
 const item=threads.find(t=>t.id===selected);
 $('netDetails').textContent=$('route').textContent;
 $('version').textContent=(modern?'Android 1.7.1':L("浏览器"))+' · Windows 1.7.1';
 $('syncAt').textContent=offline?L("同步中断"):syncTime?new Date(syncTime).toLocaleTimeString('zh-CN'):L("待同步");
 $('contextActions').hidden=true;
 $('confirmStyle').value=storage?.confirm||'smart';
 $('chatID').hidden=$('copyChat').hidden=!item;$('chatID').textContent=item?L("编号  ")+item.id:'';
 $('autoRow').hidden=$('changeRoutes').hidden=$('noticePrefs').hidden=!modern;
 $('autosave').checked=!!storage?.autosave;$('remember').checked=!!storage?.remember;
 $('autosave').disabled=$('remember').disabled=!storageOK;
 $('autoConnect').checked=currentSettings.auto!==false;
 $('notify').checked=!!currentSettings.active;
 $('notifyDone').checked=currentSettings.completion!==false;
 $('notifyProblem').checked=currentSettings.urgent!==false;
 refreshNoticeRows();
 noteInfo(storageOK?'':L("加密存储暂不可用，草稿仅保留在当前会话。"));
 $('prefs').showModal();
}
function refreshNoticeRows(){
 $('notifyDone').disabled=$('notifyProblem').disabled=!$('notify').checked;
 $('watchHint').textContent=$('notify').checked
  ?L("仅显示完成、异常和提问提醒，不显示标题或正文。系统会保留一条可停止的运行通知。")
  :L("开启后将保持状态连接，可能增加耗电。不接入第三方推送。");
}
async function notices(on,request){
 if(autoNotice)return;autoNotice=true;$('notify').disabled=true;
 try{
  if(!on){
   await bridgeCall('stop');
   currentSettings.alerts=currentSettings.active=false;
   await api('notices/setup',{on:false}).catch(()=>{});
  }else{
   if(request)await bridgeCall('permission');
   const data=await api('notices/setup',{on:true});
   await bridgeCall('watch',{token:data.token});
   currentSettings.alerts=currentSettings.active=currentSettings.allowed=true;
  }
  noteInfo(on?L("已开启任务提醒。"):L("已停止任务提醒。"));
 }catch(e){
  if(e.message!=='STALE')noteInfo(L("未能开启提醒，请检查系统通知权限及当前连接。"));
 }finally{
  autoNotice=false;$('notify').disabled=false;$('notify').checked=!!currentSettings.active;refreshNoticeRows();
 }
}
$('notify').onchange=()=>notices($('notify').checked,true);
for(const [id,key] of [['autoConnect','auto'],['notifyDone','completion'],['notifyProblem','urgent']]){
 $(id).onchange=async()=>{
  const enabled=$(id).checked;
  try{await bridgeCall('option',{key,enabled});currentSettings[key]=enabled}
  catch{$(id).checked=!enabled;noteInfo(L("未保存，请重试。"))}
 };
}
$('autosave').onchange=()=>{
 storage.autosave=$('autosave').checked;
 if(!storage.autosave)storage.versions={};
 if(!storage.autosave){storage.drafts={};stateLabel(L("仅本次会话"));fileGuard()}
 saveCurrent();writeLocal();noteInfo(storage.autosave?L("已开启文字草稿保存。"):L("已停止持久保存并清除保存的草稿副本。"));
};
$('remember').onchange=()=>{
 storage.remember=$('remember').checked;
 if(!storage.remember){storage.last='';storage.positions={}}
 saveCurrent();writeLocal();
};
$('wipe').onclick=()=>$('wipeConfirm').showModal();
$('doWipe').onclick=async()=>{
 clearTimeout(positionTimer);clearTimeout(savingTimer);++versionOfSave;
 for(const id of [...attachments.keys()])clearFiles(id);
 draftMap.clear();$('body').value='';
 if(storage){storage.last='';storage.positions={};storage.drafts={};storage.versions={};undoMemory.clear()}
 stateLabel('');fileGuard();showFiles();compose();paintList();$('wipeConfirm').close();
 try{await vault('clear');writeLocal();noteInfo(L("草稿和阅读记录已清理。"))}catch{noteInfo(L("清理未完成，请重试。"))}
};
$('copyChat').onclick=async()=>{
 try{await navigator.clipboard.writeText($('title').textContent);noteInfo(L("已复制当前对话名称。"))}catch{noteInfo(L("复制失败。"))}
};
$('drawerSettings').onclick=$('chatOptions').onclick=showPrefs;
$('gateRoutes').hidden=!modern;
$('gateRoutes').onclick=()=>bridgeCall('routes').catch(()=>gateMessage(L("请使用系统返回键。")));
$('changeRoutes').onclick=()=>{
 closePrefs();if(!$('drawer').open)openDrawer();
 $('search').value='';paintList();
 bridgeCall('routes').catch(()=>alertText(L("请使用系统返回键。")));
};
function personalBack(){
 const inner=studioBack();if(inner)return inner;
 for(const key of ['boxConfirm','receive','outbox','nameSheet','actions','records']){
  if($(key).open){if(actionBusy||boxBusy)return 'busy';dialogClose($(key));return 'handled'}
 }
 for(const id of ['wipeConfirm','lookup','prefs','addChoice']){
  if($(id).open){dialogClose($(id));return 'handled'}
 }
 if(!$('drawer').open&&historyReading&&hitMode){
  hitMode=false;openSearch(false,true);return 'handled';
 }
 if(!$('drawer').open&&historyReading){goLatest();return 'handled'}
 return '';
}
$('title').onclick=showPrefs;
$('route').onclick=showPrefs;
$('body').addEventListener('blur',()=>{if(!posting&&session)saveCurrent()});
document.addEventListener('visibilitychange',()=>{
 if(!document.hidden&&session){
  void jumpNotice();
  if(modern&&port)bridgeCall('prefs').then(value=>{
   currentSettings=value;
   if(value.target)requestedThread=value.target;
   if(value.alerts&&value.allowed&&!value.active)void notices(true,false);
   if(requestedThread)void jumpNotice();
  }).catch(()=>{});
 }
});
window.addEventListener('pagehide',()=>{if(session)saveCurrent()},{capture:true});
