'use strict';
// Keys are short-lived. A saved local copy and a live reference are different objects.
const quickDownload=proxyApp;
let savedRows=[],savedVersion=0;
const refreshingFiles=new Map();
Object.assign(errors,{
 OUTPUT_EXPIRED:L("文件引用已过期，请重新打开这条回复。"),
 OUTPUT_MISSING:L("原位置没有这个文件。若已下载，可打开本机副本。"),
 OUTPUT_CHANGED:L("源文件已变化。请核对后重新读取最新版本。"),
 OUTPUT_ACCESS:L("工作站无法读取文件，请检查磁盘、同步状态和访问权限。"),
 saveError:L("无法写入下载目录，请选择“另存为”。")
});
async function rebindFile(f){
 const g=epoch,tid=selected,group=scope;
 if(!f.turn||!f.ref||!session||!scopeAllowed(f.thread)||f.thread!==tid)throw Error('OUTPUT_EXPIRED');
 const key=[g,tid,f.turn].join('|');
 let job=refreshingFiles.get(key);
 if(!job){
  job=api('locate',{id:tid,turn:f.turn},55000).finally(()=>refreshingFiles.delete(key));
  refreshingFiles.set(key,job);
 }
 const data=await job;
 if(g!==epoch||!session||tid!==selected||group!==scope)throw Error('STALE');
 const row=data.turns?.find(t=>t.id===f.turn&&t.state==='completed');
 const matches=row?.messages?.filter(m=>m.role==='assistant').flatMap(m=>m.outputs||[])
    .filter(o=>o.ref===f.ref&&o.name===f.name)||[];
 if(matches.length!==1)throw Error('OUTPUT_EXPIRED');
 const fresh=matches[0];
 if(fresh.issue||!fresh.key)throw Error(fresh.issue||'OUTPUT_MISSING');
 if(f.version&&f.version!==fresh.version)throw Error('OUTPUT_CHANGED');
 Object.assign(f,fresh);
 return f;
}
async function refreshOutput(f){
 try{
  await rebindFile(f);
  if(!session||f.thread!==selected)return;
  const source=turns.find(r=>r.id===f.turn);
  for(const msg of source?.messages||[])for(const entry of msg.outputs||[]){
   if(entry.ref!==f.ref)continue;
   entry.key=f.key;entry.size=f.size;entry.version=f.version;delete entry.issue;
  }
  signature='';await sync();outputNotice(L("已重新核对原回复"));
 }catch(e){if(e.message!=='STALE')outputNotice(errors[e.message]||L("核对失败，请检查工作站。"))}
}
function resetDownloads(){
 ++savedVersion;savedRows=[];refreshingFiles.clear();
 $('savedActions').replaceChildren();$('savedActions').hidden=true;
 $('downloadsButton').hidden=$('downloadsSettings').hidden=!quickDownload;
}
async function loadDownloads(){
 if(!quickDownload||!session||!scope||!storageOK)return;
 const g=epoch,ticket=++savedVersion;
 try{
  const response=await bridgeCall('savedList',{scope});
  if(g!==epoch||ticket!==savedVersion||!session)return;
  savedRows=response.items||[];refreshLocalCopies();
 }catch{if(g===epoch)stateLabel(L("未能读取下载记录"))}
}
function currentSaved(){return savedRows.filter(r=>scopeAllowed(r.thread))}
function localMatch(f){
 return !!f.ref&&savedRows.find(r=>r.thread===f.thread&&r.ref===f.ref&&scopeAllowed(r.thread));
}
async function localAction(row,op){
 const g=epoch;
 if(!quickDownload||!session||!scope||!scopeAllowed(row.thread))return;
 try{
  await bridgeCall(op,{scope,token:row.token});
  if(g!==epoch)return;
  if(op==='savedForget'){
   savedRows=savedRows.filter(r=>r.token!==row.token);
   refreshLocalCopies();if(studio.open)downloadsPage();
  }else $('outToast').hidden=true;
 }catch{
  if(g!==epoch)return;
  const msg=L("本机副本已移动、删除或不可访问，请从原回复重新下载。");
  if(studio.open)studioMsg(msg,true);else outputNotice(msg);
 }
}
function savedActions(row,container){
 container.append(outButton(L("打开"),()=>localAction(row,'savedOpen')),outButton(L("分享"),()=>localAction(row,'savedShare')));
}
function showLocalCopy(bar){
 const f=bar.sourceFile,record=localMatch(f);
 bar.replaceChildren();
 if(record){
  bar.append(el('small','',L("已下载 · 本机副本")));savedActions(record,bar);
 }
 if(f.key&&!f.issue)bar.append(outButton(L("另存为"),()=>startOutput(f,'saveAs')));
 bar.hidden=!bar.childElementCount;
}
function localBar(f,card){
 if(!quickDownload||!storageOK)return;
 const bar=el('div','copyBar');bar.sourceFile=f;showLocalCopy(bar);card.append(bar);
}
function refreshLocalCopies(){
 for(const bar of document.querySelectorAll('.copyBar'))if(bar.sourceFile)showLocalCopy(bar);
}
function downloaded(r){
 if(!r||!session)return;
 savedVersion++;
 savedRows=[r,...savedRows.filter(x=>x.token!==r.token)].slice(0,40);
 refreshLocalCopies();
 outputNotice(L("已保存到 下载 / Codex Bridge"));
 clearTimeout(toastTimer);
 const a=$('savedActions');a.hidden=false;
 a.append(el('span','',r.name));savedActions(r,a);
 a.append(outButton(L("关闭"),()=>{$('outToast').hidden=true}));
 toastTimer=setTimeout(()=>{$('outToast').hidden=true},15000);
}
function downloadsPage(){
 if(!quickDownload||!session||posting)return;
 const v=openSheet(L("最近下载"));
 if(!v)return;
 pad.append(describe(L("文件保存在“下载 / Codex Bridge”。最多显示本工作站最近 40 项。移除记录会保留文件。")));
 const rows=currentSaved();
 if(!rows.length)pad.append(describe(L("尚无本机下载记录。")));
 for(const r of rows){
  const card=el('section','savedCard'),actions=el('div','savedRowActions');
  const title=findThread(r.thread)?.title||'Windows';
  card.append(el('strong','',r.name),describe(formatSize(r.size)+' · '+stampText(r.at/1000)),describe(title));
  savedActions(r,actions);
  actions.append(outButton(L("移除记录"),()=>localAction(r,'savedForget')));
  card.append(actions);pad.append(card);
 }
}
$('downloadsButton').onclick=downloadsPage;
$('downloadsSettings').onclick=downloadsPage;
resetDownloads();
