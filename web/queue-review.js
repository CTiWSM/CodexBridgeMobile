'use strict';
// The queue never sends a file path. Thumbnails live only as long as this sheet.
const queueLoads=new Set(),queueURLs=new Set(),queueWaiting=[];
const queueObserver=new IntersectionObserver(entries=>{
 for(const e of entries)if(e.isIntersecting&&e.target.isConnected){
  queueObserver.unobserve(e.target);queueWaiting.push(e.target);
 }
 pumpQueueImages();
},{root:pad,rootMargin:'120px'});
function releaseQueueImages(){
 queueObserver.disconnect();queueWaiting.length=0;
 for(const job of queueLoads)job.abort();
 for(const url of queueURLs)URL.revokeObjectURL(url);
 queueURLs.clear();
}
function pumpQueueImages(){
 while(queueLoads.size<2&&queueWaiting.length){
  const node=queueWaiting.shift(),g=epoch;
  if(!node.isConnected||!studio.open||!session)continue;
  const job=new AbortController();queueLoads.add(job);
  const valid=()=>g===epoch&&node.isConnected&&studio.open&&!job.signal.aborted;
  checked(node.imageRef,'thumb',job.signal).then(async r=>{
   const blob=await r.blob();if(!valid())return;
   const url=URL.createObjectURL(blob);queueURLs.add(url);node.src=url;
  }).catch(()=>{if(valid())node.replaceWith(el('span','queueNoThumb',L("查看图片")))})
    .finally(()=>{queueLoads.delete(job);pumpQueueImages()});
 }
}
function queueAttachments(row,revision,id){
 const wrap=el('div','queueAttachments'),group=[];
 for(const [i,file] of row.attachments.entries()){
  if(!file.preview){
   wrap.append(attachmentCards([file]));continue;
  }
  const ref={thread:id,queueItem:row.id,revision,attachment:file.preview,kind:'image',name:file.name,size:file.size};
  group.push(ref);
  const tile=el('button','queueShot');tile.type='button';
  tile.setAttribute('aria-label',L("查看附件 {n}").replace('{n}',String(i+1))+' · '+file.name);
  const img=el('img');img.alt='';img.decoding='async';
  img.onerror=()=>img.replaceWith(el('span','queueNoThumb',L("查看图片")));
  tile.append(img,el('b','',file.name),el('small','',formatSize(file.size)));
  if(file.thumb)img.src=file.thumb;
  else{img.imageRef=ref;queueObserver.observe(img)}
  tile.onclick=()=>{if(!sheetBusy&&id===selected)openViewer(ref,group)};
  wrap.append(tile);
 }
 return wrap;
}

// Keep the request ID and queue coordinates in the existing encrypted vault.
// Never store the caption here, and never replay a write on reconnect.
function pendingEdit(id){
 return ledger?.queueEdits?.[id]||null;
}
function paintQueueLink(){
 const pending=pendingEdit(selected);
 $('queueN').hidden=!queueCount&&!pending;
 $('queueN').textContent=pending?L("修改待核对"):L("排队 ")+queueCount;
}
async function finishEdit(id,record){
 if(pendingEdit(id)!==record)return;
 delete ledger.queueEdits[id];
 paintQueueLink();
 // A failed cleanup is harmless: next login can only read the receipt again.
 try{await persistBox()}catch{}
}
function editOutcome(q,r){
 const result=q.receipt;
 if(!result||(result.state!=='missing'&&result.item!==r.item))throw Error('CONTROL_CHECK');
 switch(result.state){
 case 'confirmed':return [L("已确认 Windows 保存了本次修改。"),false];
 case 'matched':return [L("已核对 Windows 队列，文字和原附件均一致。"),false];
 case 'confirmed_left':return [L("Windows 已确认修改，消息已离开队列。"),false];
 case 'left':return [L("消息已离开队列，无法确认改动。请在原对话核对，未重复提交。"),true];
 case 'superseded':return [L("本次修改已保存，随后消息又有变化。请核对最新内容。"),true];
 case 'missing':
  if(q.revision===r.version&&q.items.some(item=>item.id===r.item))
   return [L("未查到修改回执，队列暂未改变。可手动重试。"),true,'retry'];
  return [L("未查到回执，队列已变化。请先核对原消息。"),true];
 case 'unconfirmed':return [L("无法确认此次修改。请检查最新队列，未自动重发。"),true];
 default:throw Error('CONTROL_CHECK');
 }
}
function editActive(id,n){
 return !!session&&sheetValid(n)&&id===selected;
}
async function readQueue(id,n){
 const record=pendingEdit(id);
 const q=await api('queue',{id,...(record?{editReceipt:record.request}:{})},record?16000:32000);
 if(!editActive(id,n))throw Error('STALE');
 if(!record)return {q};
 const outcome=editOutcome(q,record);
 await finishEdit(id,record);
 return {q,outcome};
}
function queueError(id,e,flash=''){
 if(flash)studioMsg(flash+L(" 列表刷新失败，请点刷新。"),true);
 else if(pendingEdit(id))studioMsg(L("修改结果待核对。恢复网络后点击“核对修改”，不会自动重发。"),true);
 else studioMsg(explain(e),true);
}
let verifyOpenEdit=null,editTimerId=0;
function forgetEditCheck(){
 clearTimeout(editTimerId);editTimerId=0;verifyOpenEdit=null;
}
window.addEventListener('online',()=>{if(!document.hidden)verifyOpenEdit?.()});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)verifyOpenEdit?.()});
async function saveQueueEdit(id,n,row,version,field,reopen){
 if(sheetBusy||!editActive(id,n))return;
 const text=field.value;
 if(!text.trim()){studioMsg(L("请输入指令。"),true);return}
 if(pendingEdit(id)){studioMsg(L("请先核对上次修改。"),true);return}
 if(!ledger||!storageOK){studioMsg(L("暂时无法保存核对凭据，未提交。请重新解锁后再试。"),true);return}
 const record={item:row.id,request:crypto.randomUUID(),version};
 let attempted=false,checks=0;
 const valid=()=>editActive(id,n)&&field.isConnected;
 const [cancel,save]=foot.querySelectorAll('button');
 const oldCancel=cancel.textContent;
 function mark(state){
  field.readOnly=!!state;save.disabled=!!state;
  save.textContent=state||L("保存修改");
  cancel.textContent=state?L("返回队列"):oldCancel;
 }
 const unlock=()=>{if(valid()){sheetBusy=false;mark('')}};
 async function reconcile(){
  if(!valid()||sheetBusy||pendingEdit(id)!==record)return;
  clearTimeout(editTimerId);sheetBusy=true;studioMsg(L("正在核对上次修改…"));
  try{
   const {outcome}=await readQueue(id,n);
   if(!valid())return;
   forgetEditCheck();unlock();
   if(outcome[2]==='retry'){
    $('studioExtra').hidden=true;
    studioMsg(outcome[0],true);return;
   }
   if(outcome[1]){
    mark(L("未确认"));
    studioMsg(outcome[0]+L(" 可复制当前输入，再查看队列。"),true);
    commands(L("查看队列"),()=>reopen());return;
   }
   await reopen(outcome[0]);
  }catch(e){
   if(!valid())return;
   queueError(id,e);
   // A VPN can recover without sending an online event. Only retry reads.
   if(verifyOpenEdit===reconcile&&checks<2&&!document.hidden){
    editTimerId=setTimeout(()=>{
     if(!document.hidden&&verifyOpenEdit===reconcile)void reconcile();
    },[4500,13000][checks++]);
   }
  }
  finally{if(valid())sheetBusy=false}
 }
 sheetBusy=true;mark(L("保存中…"));studioMsg(L("正在保存修改…"));
 try{
  if(!valid())return;
  ledger.queueEdits??={};ledger.queueEdits[id]=record;
  await persistBox();
  if(!valid())return;
  const payload={id,request:record.request,revision:version,op:'edit',item:row.id,text};
  attempted=true;
  await api('queue/change',payload,60000);
  if(!valid())return;
  await finishEdit(id,record);
  if(!valid())return;
  unlock();
  void sync();
  await reopen(L("已保存修改，原附件保持不变。"));
 }catch(e){
  if(!valid())return;
  const definite=['QUEUE_CHANGED','DENIED','INVALID','RICH_INPUT','BUSY','RATE','PAUSE_REQUIRED','MODEL_CHANGED','WORKSPACE','CONFLICT'];
  if(!attempted||definite.includes(e.message)){
   await finishEdit(id,record);if(!valid())return;
   unlock();studioMsg(!attempted?L("核对凭据未保存，本次未提交。"):explain(e),true);
   if(e.message==='QUEUE_CHANGED'){mark(L("队列已变化"));commands(L("查看队列"),()=>reopen())}
   return;
  }
  // Keep the editor in place when either the request or its acknowledgement was lost.
  paintQueueLink();
  mark(L("待核对"));verifyOpenEdit=reconcile;commands(L("核对修改"),reconcile);
  sheetBusy=false;await reconcile();
 }finally{if(valid())sheetBusy=false}
}
