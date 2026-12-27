"use strict";
// The ledger is separate from ordinary drafts. A durable intent must precede every network write.
const blockSize=400000;
let ledger=null,boxBusy=false,incoming=[],boxImport=null,shareCreating='',boxBytes=0,checkingBox=false;
let boxPromise=Promise.resolve(),incomingTimer=0;
const boxEntry=mid=>ledger?.entries.find(x=>x.mid===mid);
const fileManifest=({id,name,size,type,sha256})=>({id,name,size,type:type||'',sha256});
const totalBytes=items=>items.reduce((s,f)=>s+f.size,0);
const newLedger=()=>({entries:[],forks:{},days:7,cap:1000});
const b64pack=array=>{
 let s='';for(let i=0;i<array.length;i+=16000)s+=String.fromCharCode(...array.subarray(i,i+16000));return btoa(s);
};
const isOld=r=>Date.now()-r.at>ledger.days*86400000;
const doneStage=s=>['queued','delivered'].includes(s);
function clearBoxSession(){
 clearTimeout(incomingTimer);
 ledger=null;incoming=[];boxImport=null;boxBusy=checkingBox=false;shareCreating='';boxBytes=0;
 for(const k of ['boxItems','incomingCard','shareList','conflictTitle','boxNote','boxStatus','shareWarning'])$(k).replaceChildren();
 $('targetFilter').value='';$('acceptBox').onclick=null;
}
function boxBadge(){
 const n=incoming.length+(ledger?.entries.length||0);
 $('drawerBox').textContent=n?L("发件箱 · ")+n:L("发件箱");
}
async function boxCall(op,more={}){
 if(!session||!scope)throw Error('STALE');
 const gen=epoch,k=scope;
 try{
  let result;
  if(modern)result=await bridgeCall(op,{...more,scope:k});
  else{
   const record='outgoing.'+k;
   if(op==='boxLoad')result=await browserVault('load',record);
   if(op==='boxSave')result=await browserVault('save',record,more.data);
  }
  if(gen!==epoch)throw Error('STALE');
  return result;
 }catch(e){throw Error(gen===epoch?'BOX':'STALE')}
}
function persistBox(){
 if(!ledger||!session||!storageOK)throw Error('BOX');
 const gen=epoch,data=JSON.stringify(ledger);
 if(data.length>600000)throw Error('BOX_FULL');
 boxBadge();
 const save=boxPromise.catch(()=>{}).then(()=>{
  if(gen!==epoch)throw Error('STALE');
  return boxCall('boxSave',{data});
 });
 boxPromise=save;return save;
}
async function scanBox(){
 if(!ledger)return;
 if(modern){
  const x=await boxCall('boxList');
  incoming=x.shares||[];boxBytes=x.bytes;ledger.days=x.days;ledger.cap=x.cap;
 }else boxBytes=totalBytes([...new Map(ledger.entries.flatMap(x=>x.files).map(f=>[f.id,f])).values()]);
 boxBadge();
}
async function loadBox(gen){
 try{
  await boxPromise.catch(()=>{});
  if(gen!==epoch)return;
  const loaded=await boxCall('boxLoad');
  if(gen!==epoch)return;
  ledger={...newLedger(),...loaded};
  await scanBox();
  if(gen!==epoch)return;
  for(const row of ledger.entries){
   if(!scopeAllowed(row.id)||row.parked)continue;
   const d=storage.drafts[row.id];
   if(d&&(row.kind==='draft'||d.text===row.text)&&(!d.mid||d.mid===row.mid)&&d.files?.length===row.files.length&&
     d.files.every((f,i)=>f.name===row.files[i].name&&f.size===row.files[i].size)){
    attachments.set(row.id,row.files.map(f=>({...f,sealed:true})));
    if(row.kind==='draft')row.text=d.text||'';
    if(row.kind==='send')pendingMap.set(row.id,{mid:row.mid,text:row.text,batch:row.files.map(f=>f.id).join(',')});
   }
  }
  if(modern)void boxCall('boxSweep',{keep:ledger.entries.flatMap(x=>x.files.map(f=>f.id))}).catch(()=>{});
  if(ledger.entries.some(x=>x.kind==='send'))void reconcileBox().catch(()=>{});
 }catch(e){if(gen===epoch){ledger=null;stateLabel(L("发件箱读取失败，请重新解锁"))}}
}
async function forkTicket(id,turn,title){
 if(!ledger)throw Error('BOX');
 const key=id+':'+turn;
 const prior=ledger.forks[key];
 if(prior&&prior.title!==title)throw Error('FORK_CHECK');
 ledger.forks[key]=prior||{title,request:crypto.randomUUID()};
 await persistBox();return ledger.forks[key].request;
}
async function finishFork(id,turn,title){
 if(ledger){delete ledger.forks[id+':'+turn];await persistBox()}
}
const segmentKey=(id,i)=>scope+'.upload.'+id+'.'+i;
async function discardBlob(f){
 if(!scope||!session)return;
 if(modern)await boxCall('boxRemove',{file:f.id});
 else for(let i=0;i*blockSize<f.size;i++)await browserVault('clear',segmentKey(f.id,i));
}
async function readSegment(id,i){
 const x=modern?await boxCall('boxRead',{file:id,part:i}):await browserVault('load',segmentKey(id,i));
 if(!x?.bytes)throw Error('BOX');
 return Uint8Array.from(atob(x.bytes),c=>c.charCodeAt(0));
}
async function boxBlob(item,start,end){
 const chunks=[],g=epoch;
 for(let pos=start;pos<end;){
  const n=Math.floor(pos/blockSize),b=await readSegment(item.id,n);
  if(g!==epoch)throw Error('STALE');
  const k=pos%blockSize;
  if(b.length<=k)throw Error('BOX');
  chunks.push(b.subarray(k,k+end-pos));pos+=b.length-k;
 }
 return new Blob(chunks);
}
async function freezeFiles(items,gen){
 if(!ledger)throw Error('BOX');
 if(items.length>10||totalBytes(items)>200000000)throw Error('LIMIT');
 await scanBox();
 if(totalBytes(items.filter(x=>!x.sealed))+boxBytes>ledger.cap*1000000)throw Error('BOX_FULL');
 for(let i=0;i<items.length;i++){
  const f=items[i];if(f.sealed)continue;
  if(!f.file||f.size<=0||f.size>100000000)throw Error('BOX');
  const id=crypto.randomUUID();
  try{
   for(let pos=0,n=0;pos<f.size;pos+=blockSize,n++){
    if(gen!==epoch)throw Error('STALE');
    stateLabel(L("正在加密 ")+(i+1)+' / '+items.length+' · '+Math.floor(100*pos/f.size)+'%');
    const raw=new Uint8Array(await f.file.slice(pos,pos+blockSize).arrayBuffer());
    if(raw.length!==Math.min(blockSize,f.size-pos))throw Error('BOX');
    const bytes=b64pack(raw);
    if(modern)await boxCall('boxWrite',{file:id,bytes,part:n,size:f.size});
    else await browserVault('save',segmentKey(id,n),JSON.stringify({bytes}));
   }
   if(gen!==epoch)throw Error('STALE');
   const hash=modern?(await boxCall('boxSeal',{file:id,size:f.size})).hash:
    Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await f.file.arrayBuffer())),v=>v.toString(16).padStart(2,'0')).join('');
   Object.assign(f,{id,sha256:hash,type:f.file.type||'',sealed:true});
  }catch(e){
   if(gen===epoch)await discardBlob({id,size:f.size}).catch(()=>{});
   throw Error(gen===epoch?'BOX':'STALE');
  }
 }
 if(gen!==epoch)throw Error('STALE');
 if(items.length)stateLabel(L("已加密"));
 return items.map(fileManifest);
}
function equalFiles(a,b){
 return a.length===b.length&&a.every((v,i)=>['name','size','sha256','type'].every(k=>(v[k]||'')===(b[i][k]||'')));
}
function checkMessage(r){return api('message-status',{id:r.id,mid:r.mid,text:r.text,files:r.files})}
async function retire(row,clear=true){
 if(!ledger||!boxEntry(row.mid))return;
 const id=row.id;
 const batch=row.files.map(f=>f.id).join(',');
 const matching=(attachments.get(id)||[]).map(f=>f.id).join(',')===batch;
 if(clear&&pendingMap.get(id)?.mid===row.mid){
  pendingMap.delete(id);
  if(matching&&(selected===id?$('body').value:draftMap.get(id))===row.text){
   clearFiles(id);draftMap.delete(id);delete storage.drafts[id];
   if(selected===id){$('body').value='';stateLabel('');showFiles();compose()}
   writeLocal();
  }
 }
 ledger.entries=ledger.entries.filter(x=>x.mid!==row.mid);
 await persistBox();
 for(const file of row.files){
  if(!ledger||ledger.entries.some(r=>r.files.some(f=>f.id===file.id)))continue;
  if([...attachments.values()].some(files=>files.some(f=>f.id===file.id)))continue;
  await discardBlob(file).catch(()=>{});
 }
 boxBadge();
}
async function reconcileBox(){
 if(!ledger||checkingBox||posting||boxBusy||!session)return;
 checkingBox=true;const gen=epoch;
 try{
  for(const row of [...ledger.entries]){
   if(gen!==epoch||posting||boxBusy)return;
   if(!scopeAllowed(row.id)||row.kind!=='send')continue;
   try{
    const r=await checkMessage(row);if(gen!==epoch||posting||boxBusy)return;
    row.stage=r.stage;
    if(doneStage(r.stage)||r.stage==='withdrawn')await retire(row);
   }catch(e){if(gen===epoch)row.stage='unverified'}
  }
  if(gen===epoch)await persistBox();
 }finally{if(gen===epoch)checkingBox=false}
}
async function durableSubmit(id,text,files,gen,afterStop=null,questionAck=''){
 if(!ledger)throw Error('BOX');
 const pending=pendingMap.get(id),prior=ledger.entries.filter(x=>x.id===id&&x.kind==='send');
 const snapshot=await freezeFiles(files,gen);
 if(gen!==epoch||selected!==id)throw Error('STALE');
 let row=prior.find(x=>x.text===text&&equalFiles(x.files,snapshot));
 if(row){
  // Reselecting identical bytes after a crash must use the original chunk identifiers.
  for(let i=0;i<files.length;i++){
   const copy=files[i];
   if(copy.id===row.files[i].id)continue;
   const replacement={...row.files[i],sealed:true,thumb:copy.thumb};
   files[i]=replacement;
   if(!ledger.entries.some(x=>x.files.some(f=>f.id===copy.id)))await discardBlob(copy);
  }
 }
 if(!row&&pending&&!boxEntry(pending.mid)&&pending.text===text&&pending.batch===snapshot.map(f=>f.id).join(',')&&!snapshot.length){
  row={id,text,files:snapshot,mid:pending.mid,kind:'send',at:Date.now(),stage:'checking'};
  ledger.entries.push(row);
 }
 if(!row){
  for(const other of prior){
   const r=await checkMessage(other);
   if(doneStage(r.stage)||r.stage==='withdrawn')await retire(other,false);
   else if(!['absent','rejected','checked'].includes(r.stage))throw Error('BOX_PENDING');
  }
  row={id,text,files:snapshot,mid:crypto.randomUUID(),kind:'send',at:Date.now(),stage:'checking'};
  ledger.entries.push(row);
 }
 // An imported draft is replaced atomically by the sealed send intent.
 ledger.entries=ledger.entries.filter(x=>x.id!==id||x.kind!=='draft'||x.parked);
 const mid=row.mid;currentMid=mid;
 pendingMap.set(id,{mid,text,batch:row.files.map(f=>f.id).join(',')});
 await persistBox();
 if(gen!==epoch||id!==selected)throw Error('STALE');
 saveCurrent();
 note(L("正在向 Windows 核对…"));
 let r=await checkMessage(row);
 if(r.stage==='absent'){
  if(row.files.length)await transferFiles(id,mid,row.files,gen);
  if(gen!==epoch||id!==selected)throw Error('STALE');
  row.stage='checking';await persistBox();
  note(L("正在提交…"));
  r=await api('send',{id,mid,text,...(afterStop?{afterStop}:{}),...(questionAck?{questionAck}:{}),...(row.files.length?{attachments:true}:{})},120000);
 }
 if(gen!==epoch||id!==selected)throw Error('STALE');
 row.stage=r.stage;
 if(doneStage(r.stage)||r.stage==='withdrawn')await retire(row);
 else await persistBox();
 return r;
}
function scheduleIncoming(){
 clearTimeout(incomingTimer);
 incomingTimer=setTimeout(async()=>{
  if(!session||posting||!ledger||document.hidden||!modern)return;
  try{
   await scanBox();
   if(!incoming.length||!session||posting||document.querySelector('dialog[open]:not(#drawer)'))return;
   if(incoming.length===1)chooseIncoming(incoming[0]);else await showBox();
  }catch{}
 },550);
}
window.bridgeIncoming=scheduleIncoming;

function previewCard(row,title){
 const card=el('article','record boxCard');
 card.append(el('strong','',title),el('small','',stampText(row.at/1000)+(isOld(row)?L(" · 已过期，建议清理"):'')));
 if(row.text)card.append(el('p','clipText',row.text.slice(0,450)+(row.text.length>450?'…':'')));
 if(row.files.length)card.append(attachmentCards(row.files));
 return card;
}
function confirmBox(title,detail,action,button=L("确认")){
 $('boxPrompt').textContent=title;$('boxNote').textContent=detail;
 const b=$('acceptBox');b.textContent=button;
 b.onclick=async()=>{
  if(boxBusy)return;
  boxBusy=b.disabled=true;
  try{await action();$('boxConfirm').close()}
  catch(e){if(session)$('boxNote').textContent=explain(e)}
  finally{boxBusy=b.disabled=false}
 };
 $('boxConfirm').showModal();
}
async function dropEntry(row,share){
 if(share){
  await boxCall('boxConsume',{file:row.id});
  for(const f of row.files)if(!ledger.entries.some(x=>x.files.some(v=>v.id===f.id)))await discardBlob(f);
 }
 else{
  if(row.kind==='send'&&row.stage==='absent'&&scopeAllowed(row.id))await api('upload/cancel',{mid:row.mid});
  const batch=row.files.map(f=>f.id).join(',');
  const other=ledger.entries.some(e=>e.id===row.id&&e.mid!==row.mid&&e.files.map(f=>f.id).join(',')===batch&&!e.parked);
  if(!row.parked&&!other&&batch&&(attachments.get(row.id)||[]).map(f=>f.id).join(',')===batch){
   clearFiles(row.id);if(storage?.drafts[row.id])storage.drafts[row.id].files=[];
   if(row.id===selected){showFiles();compose()}
   writeLocal();
  }
  if(pendingMap.get(row.id)?.mid===row.mid)pendingMap.delete(row.id);
  await retire(row,false);
 }
 await scanBox();drawBox();
}
function drawBox(){
 if(!ledger)return;
 $('boxDays').value=ledger.days;$('boxCap').value=ledger.cap;
 $('boxStatus').textContent=L("本机已用 ")+formatSize(boxBytes)+' · '+incoming.length+L(" 份分享 · ")+ledger.entries.length+L(" 条暂存");
 const cards=[];
 for(const row of [...incoming,...ledger.entries].sort((a,b)=>b.at-a.at)){
  const share=!row.mid,granted=share||scopeAllowed(row.id);
  const title=share?L("待选择对话"):threads.find(t=>t.id===row.id)?.title||L("原对话已移出名单");
  const card=granted?previewCard(row,title):el('article','record boxCard',title);
  const controls=el('div','smallActions');
  const unsafe=row.kind==='send'&&!['absent','rejected','checked'].includes(row.stage);
  if(granted){
   card.append(el('small','',share?L("仅存于手机"):row.kind==='draft'?L("草稿 · 未提交"):
    ({absent:L("Windows 尚未收到提交"),unverified:L("核对失败，请刷新"),unknown:L("结果待确认，请核对原对话"),rejected:L("被拒绝，可编辑为新消息"),checked:L("已人工核对"),checking:L("等待核对")})[row.stage]||L("正在核对")));
   if(share)controls.append(actionButton(L("选择对话"),()=>chooseIncoming(row)));
   else if(unsafe)controls.append(actionButton(L("查看原对话"),async()=>{closeStack();await selectThread(row.id)}));
   else controls.append(actionButton(L("恢复编辑"),()=>restoreEntry(row)));
  }
  if(!unsafe||!granted)controls.append(actionButton(L("移除"),()=>confirmBox(L("移除本机副本？"),L("仅清理这份暂存内容，不会撤销 Windows 正在运行的任务。"),()=>dropEntry(row,share),L("移除"))));
  card.append(controls);cards.push(card);
 }
 if(!cards.length)cards.push(el('div','empty',L("暂无待处理内容")));
 $('boxItems').replaceChildren(...cards);
}
async function showBox(){
 if(posting||boxBusy||!session)return;
 if(!$('outbox').open)$('outbox').showModal();
 $('boxStatus').textContent=L("正在核对 Windows 回执…");
 try{
  if(!ledger)throw Error('BOX');
  await reconcileBox();await scanBox();drawBox();
 }catch(e){if(session)$('boxStatus').textContent=explain(e)}
}
$('drawerBox').onclick=$('prefsBox').onclick=$('boxReload').onclick=showBox;
$('boxDays').onchange=$('boxCap').onchange=async()=>{
 try{
  const days=Number($('boxDays').value),cap=Number($('boxCap').value);
  if(modern)await boxCall('boxSettings',{cap,days});
  Object.assign(ledger,{days,cap});await persistBox();drawBox();
 }catch(e){$('boxStatus').textContent=explain(e)}
};
function chooseIncoming(row){
 if(!ledger||!session||posting)return;
 boxImport=row;shareCreating='';
 $('incomingCard').replaceChildren(previewCard(row,L("待分享 · 尚未上传")));
 $('targetFilter').value='';$('shareWarning').textContent='';
 $('destinations').hidden=false;$('shareConflict').hidden=true;
 targetList();
 $('receive').showModal();
}
function targetList(){
 const q=$('targetFilter').value.trim().toLowerCase();
 const rows=threads.filter(t=>matchesThread(t,q));
 $('shareList').replaceChildren(...(rows.length?rows.map(t=>{
  const b=actionButton('',()=>pickTarget(t.id),'bigAction');
  b.dataset.destination=t.id;b.append(threadCaption134(t));return b;
 }):[el('div','empty',L("没有匹配的对话"))]));
}
function threadCaption134(t){
 const part=el('span','threadLabel');
 part.append(el('b','',t.title),el('small','',(t.folder||'')+' · '+t.id.slice(-8)));return part;
}
$('targetFilter').oninput=targetList;
$('shareNew').onclick=()=>{
 shareCreating=boxImport.id;closeStack();openCatalog('create');
};
async function shareCreated(id){
 const share=incoming.find(x=>x.id===shareCreating);shareCreating='';
 if(share){chooseIncoming(share);await pickTarget(id)}
}
const draftText=id=>id===selected?$('body').value:(draftMap.get(id)||'');
function pickTarget(id){
 if(!boxImport||!scopeAllowed(id)||boxBusy)return;
 if(!draftText(id)&&!attachments.get(id)?.length&&!needsFiles(id))return mergeDraft(id,false);
 $('destinations').hidden=true;$('shareConflict').hidden=false;
 $('conflictTitle').textContent='“'+threads.find(t=>t.id===id).title+L("”已有草稿");
 $('mergeShare').onclick=()=>mergeDraft(id,false);
 $('splitShare').onclick=()=>mergeDraft(id,true);
 $('cancelShare').onclick=()=>{$('destinations').hidden=false;$('shareConflict').hidden=true};
}
async function parkDraft(id){
 const files=attachments.get(id)||[],text=draftText(id);
 if(!text&&!files.length)return;
 if(needsFiles(id))throw Error('INCOMPLETE');
 const frozen=await freezeFiles(files,epoch);
 const existing=ledger.entries.find(x=>x.id===id&&x.text===text&&equalFiles(x.files,frozen));
 if(existing)existing.parked=true;
 else ledger.entries.push({id,text,files:frozen,kind:'draft',mid:crypto.randomUUID(),at:Date.now(),parked:true});
 await persistBox();
}
async function putDraft(row){
 if(!session||!scopeAllowed(row.id))throw Error('DENIED');
 const {id,text,files}=row;
 closeStack();forceReview.add(id);
 if(id!==selected)await selectThread(id,true);
 if(!session||selected!==id)throw Error('STALE');
 clearFiles(id);pendingMap.delete(id);
 attachments.set(id,files.map(f=>({...f,sealed:true})));
 if(row.kind==='send')pendingMap.set(id,{mid:row.mid,text,batch:files.map(f=>f.id).join(',')});
 delete storage.drafts[id];
 $('body').value=text;draftMap.set(id,text);saveCurrent();showFiles();compose();paintList();
 stateLabel(L("已放入草稿 · 未发送"));
}
async function mergeDraft(id,separate){
 if(boxBusy||!boxImport||!scopeAllowed(id))return;
 boxBusy=true;
 try{
  const share=boxImport;
  if(needsFiles(id))throw Error('INCOMPLETE');
  const old=separate?[]:attachments.get(id)||[];
  const text=[separate?'':draftText(id),share.text].filter(Boolean).join('\n\n');
  if(old.length+share.files.length>10||totalBytes([...old,...share.files])>200000000||text.length>16000){
   $('shareWarning').textContent=L("合并后超过限制，请单独编辑或选择其他对话。");return;
  }
  if(separate)await parkDraft(id);
  const frozen=await freezeFiles(old,epoch);
  const row={id,text,files:[...frozen,...share.files],kind:'draft',mid:share.id,at:Date.now()};
  ledger.entries=ledger.entries.filter(x=>x.mid!==row.mid&&(x.id!==id||x.kind!=='draft'||x.parked));
  ledger.entries.push(row);
  await persistBox();await boxCall('boxConsume',{file:share.id});
  incoming=incoming.filter(x=>x.id!==share.id);boxBadge();
  await putDraft(row);boxImport=null;
 }catch(e){if(session)$('shareWarning').textContent=explain(e)}
 finally{boxBusy=false}
}
async function restoreEntry(row){
 const id=row.id;
 async function use(){
  if(row.kind==='send'&&['rejected','checked'].includes(row.stage)){
   row.kind='draft';row.mid=crypto.randomUUID();delete row.stage;
  }
  row.parked=false;await persistBox();await putDraft(row);
 }
 const files=attachments.get(id)||[];
 if((draftText(id)||files.length)&&(draftText(id)!==row.text||files.map(x=>x.id).join(',')!==row.files.map(x=>x.id).join(','))){
  confirmBox(L("先保留当前草稿？"),L("当前内容会单独保存在发件箱。恢复后仍需手动确认发送。"),async()=>{await parkDraft(id);await use()},L("保留并恢复"));
 }else try{await use()}catch(e){$('boxStatus').textContent=explain(e)}
}
