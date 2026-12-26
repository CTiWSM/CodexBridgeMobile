"use strict";
Object.assign(errors,{
 CONFLICT:L('名单已变化，请刷新后再确认。'),CREATE_CHECK:L('新对话创建结果待核实，请刷新目录。不会自动重建。'),
 UPLOAD:L('附件无法上传，请移除后重新选择。'),FILE_TYPE:L('该文件名或格式不能上传，请检查后重选。'),
 IMAGE:L('图片格式或尺寸不受支持，请改用 JPG 或 PNG。'),INCOMPLETE:L('附件不完整，请重试上传。'),
 CHECKSUM:L('内容校验未通过，请重新选择文件。'),SPACE:L('磁盘空间或待上传数量不足，请清理后再试。'),
 OFFSET:L('续传位置已变化，点击重试以重新校对。'),CANCELLED:L('上传已取消，消息未发送。'),SIZE:L('文件大小超出限制。')
});
let revision='',catalog=[],projects=[],panel='',picks=new Set(),editing=false,checking=false,createAttempt=null,modalVersion='';
const attachments=new Map();
let choosing=null,held=null,transferJob=null;
function matchesThread(x,q){return !q||[x.title,x.folder,x.id].some(v=>(v||'').toLowerCase().includes(q))}
function threadLabel(x){
 const label=el('span','threadLabel');
 const date=x.updated?new Date(x.updated*1000).toLocaleDateString(chinese?'zh-CN':'en-US',{month:'short',day:'numeric'}):'';
 label.append(el('b','',x.title),el('small','',[x.folder,date,x.id.slice(-8)].filter(Boolean).join('  ·  ')));
 return label;
}
function emptyLibrary(){
 ++seq;clearTimeout(timer);selected='';cursor=null;loading=false;turns=[];signature='';review=true;
 $('body').value='';$('title').textContent=L('我的对话');$('mode').textContent=L('已连接');
 $('messages').replaceChildren(el('div','empty',L('点左上角菜单，新建对话或从 Windows 纳入已有对话。')));
 $('pending').hidden=$('more').hidden=true;note();alertText();showFiles();compose();
}
async function applySelection(data,prefer){
 const before=selected;
 revision=data.version;threads=data.threads;
 for(const id of new Set([...draftMap.keys(),...attachments.keys(),before])){
  if(!threads.some(t=>t.id===id)){clearFiles(id);draftMap.delete(id);pendingMap.delete(id)}
 }
 paintList();
 if(!threads.length){emptyLibrary();return}
 if(!threads.some(t=>t.id===before))selected='';
 if(prefer||!selected)await selectThread(prefer||threads[0].id);
 else $('title').textContent=threads.find(t=>t.id===selected).title;
}
async function checkSelection(){
 if(!session||document.hidden||checking||editing||posting||bioBusy||$('catalogDialog').open)return;
 const start=revision;checking=true;
 try{
  const data=await api('list');
  if(!editing&&!posting&&revision===start&&data.version!==revision)await applySelection(data);
 }catch(e){if(e.message!=='STALE')alertText(explain(e))}
 finally{checking=false}
}
setInterval(checkSelection,8000);
function catalogNotice(msg=''){$('catalogError').textContent=msg;$('catalogError').hidden=!msg}
function panelBusy(b){
 editing=b;
 for(const id of ['reloadCatalog','catalogQuery','projects','threadTitle','catalogClose'])$(id).disabled=b;
 updateCounts();
}
function updateCounts(){
 const create=panel==='create',remove=panel==='remove';
 $('catalogOK').textContent=editing?L('请稍候…'):create?L('创建对话'):(remove?L('移除 '):L('纳入 '))+picks.size+L(' 个对话');
 $('catalogCount').textContent=create?projects.length+L(' 个项目'):L('已选 ')+picks.size+L(' 个');
 $('catalogOK').disabled=editing||(create?!$('projects').value:!picks.size);
}
function renderCatalog(){
 const remove=panel==='remove',create=panel==='create';
 const q=$('catalogQuery').value.trim().toLowerCase(),pid=$('projects').value;
 const view=$('results');view.replaceChildren();
 if(!create){
  const listed=new Set(threads.map(t=>t.id));
  const matches=(remove?threads:catalog).filter(x=>(remove||!listed.has(x.id))&&(!pid||pid===x.project)&&matchesThread(x,q));
  for(const item of matches){
   const row=el('label','result'),check=el('input');check.type='checkbox';check.checked=picks.has(item.id);
   check.onchange=()=>{
    if(check.checked&&picks.size>=100){check.checked=false;catalogNotice(L('一次最多操作 100 个对话。'));return}
    if(check.checked)picks.add(item.id);else picks.delete(item.id);updateCounts();
   };
   row.append(check,threadLabel(item));view.append(row);
  }
  if(!matches.length)view.append(el('div','empty',q||pid?L('未找到匹配的对话。'):remove?L('名单为空。'):L('没有可继续纳入的对话。')));
 }
 updateCounts();
}
async function loadCatalog(force=false){
 const key=panel;catalogNotice();panelBusy(true);picks.clear();
 $('results').replaceChildren(el('div','empty',L('正在读取 Windows 目录…')));
 try{
  const data=await api('catalog',{refresh:force},60000);
  if(!session||key!==panel||!$('catalogDialog').open)return;
  catalog=data.catalog;projects=data.projects;modalVersion=data.version;
  if(revision!==data.version)await applySelection(data);
  const select=$('projects');
  select.replaceChildren(new Option(panel==='create'?L('请选择工作项目'):L('全部项目'),''));
  for(const p of projects)select.add(new Option(p.folder===p.name?p.name:p.folder+' · '+p.id.slice(0,5),p.id));
  if(panel==='create'&&!projects.length)catalogNotice(L('未找到可用的本机项目目录，请先在 Windows 打开项目。'));
  renderCatalog();
 }catch(e){if(e.message!=='STALE'){catalogNotice(explain(e));$('results').replaceChildren()}}
 finally{panelBusy(false)}
}
function openCatalog(mode){
 if(!session||posting||editing)return;
 panel=mode;const adding=mode==='add',creating=mode==='create';
 $('catalogTitle').textContent=creating?L('新建对话'):adding?L('纳入对话'):L('移除对话');
 $('catalogHint').textContent=creating?L('仅列出已有 Windows 项目，创建后自动纳入。'):adding?L('只显示未纳入的主对话。勾选后，所有已配对客户端共享这些对话。'):L('从共享名单移除。原对话、已提交的任务和电脑上的附件都会保留。');
 $('catalogQuery').hidden=creating;$('catalogQuery').value='';$('threadTitle').value='';
 $('projects').replaceChildren();$('newOptions').hidden=!creating;$('results').hidden=creating;
 $('drawer').close();$('catalogDialog').showModal();createAttempt=null;void loadCatalog();
}
$('catalogDialog').oncancel=e=>{if(editing)e.preventDefault()};
$('catalogDialog').onclose=()=>{panel='';picks.clear();catalog=[];projects=[];$('results').replaceChildren();$('projects').replaceChildren()};
$('closeFiles').onclick=()=>$('chooseFiles').close();
$('catalogClose').onclick=()=>{$('catalogDialog').close();$('drawer').showModal()};
$('newThread').onclick=()=>openCatalog('create');
$('addThread').onclick=()=>openCatalog('add');
$('manageThreads').onclick=()=>openCatalog('remove');
$('reloadCatalog').onclick=()=>loadCatalog(true);
$('catalogQuery').oninput=renderCatalog;$('projects').onchange=renderCatalog;
$('catalogOK').onclick=async()=>{
 if(editing||posting||!session)return;
 const mode=panel,ids=[...picks];panelBusy(true);catalogNotice();
 try{
  let data;
  if(mode==='create'){
   const title=$('threadTitle').value.trim(),project=$('projects').value;
   if(!createAttempt||createAttempt.title!==title||createAttempt.project!==project)createAttempt={title,project,mid:crypto.randomUUID()};
   data=await api('create',{...createAttempt,version:modalVersion},90000);
  }else data=await api('selection',{action:mode,ids,version:modalVersion},60000);
  $('catalogDialog').close();
  await applySelection(data,data.created||(mode==='add'?ids[0]:null));
 }catch(e){if(e.message!=='STALE')catalogNotice(explain(e))}
 finally{panelBusy(false)}
};

const formatSize=n=>n<1000?n+' B':n<1e6?(n/1000).toFixed(1)+' KB':(n/1e6).toFixed(1)+' MB';
function attachmentCards(files,allowRemove=false,id=''){
 const parent=el('div','fileChips');
 for(const f of files){
  const item=el('div','chip'),label=el('div','threadLabel');
  const kind=f.name.includes('.')?f.name.split('.').pop().slice(0,5).toUpperCase():'FILE';
  const fallback=el('span','badge',kind);
  if(f.thumb){const img=el('img');img.alt=L('图片预览');img.src=f.thumb;img.onerror=()=>img.replaceWith(fallback);item.append(img)}
  else item.append(fallback);
  label.append(el('b','',f.name),el('small','',formatSize(f.size)));item.append(label);
  if(allowRemove){
   const remove=el('button');remove.setAttribute('aria-label',L('移除 ')+f.name);remove.append(icon('close'));
   remove.onclick=()=>{
    if(posting||id!==selected)return;
    abandon(id);if(f.thumb)URL.revokeObjectURL(f.thumb);
    attachments.set(id,files.filter(x=>x.id!==f.id));showFiles();compose();
   };
   item.append(remove);
  }
  parent.append(item);
 }
 return parent;
}
function drawFiles(where,id,remove){
 const files=attachments.get(id)||[],box=$(where);box.hidden=!files.length;
 box.replaceChildren(...attachmentCards(files,remove,id).childNodes);
}
function showFiles(){drawFiles('fileChips',selected,true)}
function clearFiles(id){
 for(const file of attachments.get(id)||[])if(file.thumb)URL.revokeObjectURL(file.thumb);
 attachments.delete(id);
}
function abandon(id){
 const last=pendingMap.get(id);
 if(last?.batch&&session)api('upload/cancel',{mid:last.mid}).catch(()=>{});
 pendingMap.delete(id);$('transfer').hidden=true;
}
function resetWorkspace(preserve){
 if(transferJob)transferJob.abort();
 if(preserve&&choosing){
  held={id:choosing.id,text:choosing.text,at:Date.now()};
 }else {held=null;choosing=null}
 for(const id of [...attachments.keys()])if(id!==held?.id)clearFiles(id);
 for(const id of ['fileChips','reviewFiles','results','projects'])$(id).replaceChildren();
 for(const id of ['catalogQuery','threadTitle','takePhoto','pickPhoto','pickFile'])$(id).value='';
 $('transfer').hidden=true;catalog=[];projects=[];picks.clear();createAttempt=null;revision='';
}
function recoverPicker(){
 if(!held)return '';
 const prev=held;held=null;choosing=null;
 if(Date.now()-prev.at>900000||!threads.some(x=>x.id===prev.id)){clearFiles(prev.id);return ''}
 draftMap.set(prev.id,prev.text);return prev.id;
}
window.returnFromLongPicker=()=>{
 if(session){lock(true,!!choosing);autoPrompt=true}
 if(!document.hidden)updateBio();
 return !session;
};
$('plusFiles').onclick=()=>{
 if(!session||!selected||posting)return;
 const files=attachments.get(selected)||[];
 $('limits').textContent=L('已选 ')+files.length+L(' / 10 · 每个文件最多 100 MB，合计不超过 200 MB。确认发送后才上传到 Windows。');
 $('chooseFiles').showModal();
};
for(const button of document.querySelectorAll('[data-choose]')){
 const input=$(button.dataset.choose);
 button.onclick=()=>{
  if(!session||!selected||posting)return;
  choosing={id:selected,text:$('body').value};
  $('chooseFiles').close();input.value='';input.click();
 };
 input.oncancel=()=>{if(session&&!document.hidden)choosing=null};
 input.onchange=()=>{
  const saved=choosing;
  if(!saved||(!session&&!held)){input.value='';return}
  const id=saved.id,items=attachments.get(id)||[],newOnes=Array.from(input.files);
  input.value='';
  const done=()=>setTimeout(()=>{if(choosing===saved&&session&&!document.hidden)choosing=null},2500);
  if(!newOnes.length){done();return}
  if(items.length+newOnes.length>10||newOnes.some(f=>f.size===0||f.size>100000000)||[...items,...newOnes].reduce((a,f)=>a+f.size,0)>200000000){
   alertText(L('每条消息最多 10 个附件，单个 100 MB，合计 200 MB。不能上传空文件。'));done();return;
  }
  if(session)abandon(id);
  for(const file of newOnes)items.push({id:crypto.randomUUID(),name:file.name,size:file.size,file,thumb:file.type.startsWith('image/')&&file.type!=='image/svg+xml'?URL.createObjectURL(file):null});
  attachments.set(id,items);if(session&&selected===id){alertText();showFiles();compose()}done();
 };
}
function uploadStatus(label,fault=false,cancellable=false){
 $('transfer').hidden=false;$('transfer').classList.toggle('fault',fault);
 $('transferText').textContent=label;$('againUpload').hidden=!fault;
 $('cancelUpload').hidden=!cancellable;$('fileProgress').hidden=fault;
}
function uploadFailed(err){
 const msg=err.message==='LIMIT'?L('文件数量或大小超出限制。'):explain(err);
 uploadStatus(msg,true);note(L('未确认发送，请检查队列。不会自动重发。'));
}
$('againUpload').onclick=()=>{if(!posting)$('send').click()};
$('cancelUpload').onclick=()=>transferJob?.abort();
async function transferFiles(id,mid,files,gen){
 const controller=new AbortController();transferJob=controller;
 const total=files.reduce((v,x)=>v+x.size,0);
 let sent=0;
 const check=()=>{
  if(epoch!==gen||!session||id!==selected)throw new Error('STALE');
  if(controller.signal.aborted)throw new Error('CANCELLED');
 };
 try{
  $('fileProgress').value=0;uploadStatus(L('准备上传…'),false,true);
  const plan=await api('upload/begin',{id,mid,files:files.map(({id,name,size})=>({id,name,size}))});
  check();
  for(let i=0;i<files.length;i++){
   const item=files[i];let offset=plan.files[i].offset;sent+=offset;
   if(plan.files[i].id!==item.id)throw new Error('UPLOAD');
   while(offset<item.size){
    check();
    const blob=item.file.slice(offset,Math.min(item.size,offset+(nativeApp?256000:4000000)));
    const sha=await crypto.subtle.digest('SHA-256',await blob.arrayBuffer());
    const hash=Array.from(new Uint8Array(sha),x=>x.toString(16).padStart(2,'0')).join('');
    check();
    if(nativeApp){
     const next=await nativeChunk(session,await blob.arrayBuffer(),{File:item.id,Message:mid,Offset:String(offset),Sha256:hash},controller.signal);
     if(next!==offset+blob.size)throw new Error('CHECKSUM');
     $('fileProgress').value=Math.floor(100*(sent+blob.size)/total);
     uploadStatus(L('正在上传 ')+(i+1)+' / '+files.length+'  ·  '+$('fileProgress').value+'%',false,true);
    }else await new Promise((resolve,reject)=>{
     const xhr=new XMLHttpRequest();
     xhr.open('POST','/api/upload/chunk');xhr.timeout=125000;
     for(const [k,v] of Object.entries({'X-Mobile':'1','X-Session':session,'Content-Type':'application/octet-stream','X-File':item.id,'X-Message':mid,'X-Offset':String(offset),'X-Sha256':hash}))xhr.setRequestHeader(k,v);
     xhr.upload.onprogress=e=>{
      if(epoch!==gen)return;
      const percent=Math.floor(100*(sent+e.loaded)/total);
      $('fileProgress').value=percent;uploadStatus(L('正在上传 ')+(i+1)+' / '+files.length+'  ·  '+percent+'%',false,true);
     };
     const abort=()=>xhr.abort();
     xhr.onabort=()=>reject(new Error('CANCELLED'));
     xhr.onerror=xhr.ontimeout=()=>reject(new Error('NETWORK'));
     xhr.onloadend=()=>controller.signal.removeEventListener('abort',abort);
     xhr.onload=()=>{
      let d={};try{d=JSON.parse(xhr.responseText)}catch{}
      if(epoch!==gen)return reject(new Error('STALE'));
      if(xhr.status===401){lock(false);return reject(new Error('STALE'))}
      if(xhr.status!==200||d.offset!==offset+blob.size)return reject(new Error(d.error||'CHECKSUM'));
      resolve();
     };
     controller.signal.addEventListener('abort',abort,{once:true});xhr.send(blob);
    });
    offset+=blob.size;sent+=blob.size;
   }
  }
  check();$('fileProgress').value=100;uploadStatus(L('上传完成 · 正在校验并提交…'));
 }catch(e){
  if(controller.signal.aborted&&session&&gen===epoch){
   await api('upload/cancel',{mid}).catch(()=>{});pendingMap.delete(id);throw new Error('CANCELLED');
  }
  throw e;
 }finally{if(transferJob===controller)transferJob=null}
}
