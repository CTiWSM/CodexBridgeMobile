'use strict';
Object.assign(errors,{
 PROTECTED:L("出于安全考虑，此文件不可访问。"),OUTPUT_MISSING:L("文件已移动、删除或原图已过期。"),
 OUTPUT_CHANGED:L("文件已变更，请在电脑端核实后重新获取。"),OUTPUT_ACCESS:L("电脑端无法读取这个文件。"),
 OUTPUT_FORMAT:L("当前格式无法安全预览，可以尝试保存原件。"),OUTPUT_LARGE:L("文件较大，请直接保存或使用其他应用打开。"),
 OUTPUT_PAGE:L("没有这一页。"),OUTPUT_CANCEL:L("已取消下载。"),OUTPUT_SPACE:L("手机空间不足，请清理后再试。")
});
let outputPort=null,transfer=null,viewerJob=null,mediaURL='',toastTimer,cacheBytes=0;
let pictureGroup=[],viewAt=0,pdfAt=0,pdfCount=0,viewSequence=0;
const urls=new Map(),loaded=new Map(),thumbLoad=new Set(),waiting=[];
const viewer=$('viewer'),stage=$('viewStage'),photo=$('viewPicture');
const proxyApp=nativeApp&&location.origin==='https://appassets.androidplatform.net';
const imageHints={jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',gif:'image/gif',webp:'image/webp',avif:'image/avif'};
function outputRequest(f,mode,signal,page=0){
 if(f.queueItem){
  if(!['thumb','view'].includes(mode))throw Error('DENIED');
  return bridgeRequest('/api/output',{method:'POST',headers:{'Content-Type':'application/json','X-Mobile':'1','X-Session':session},
   credentials:'same-origin',cache:'no-store',redirect:'error',signal,
   body:JSON.stringify({id:f.thread,queueItem:f.queueItem,attachment:f.attachment,revision:f.revision,mode})});
 }
 return bridgeRequest('/api/output',{method:'POST',headers:{'Content-Type':'application/json','X-Mobile':'1','X-Session':session},
  credentials:'same-origin',cache:'no-store',redirect:'error',signal,body:JSON.stringify({id:f.thread,key:f.key,mode,page})});
}
async function checked(f,mode,signal,page=0,renewed=false){
 const gen=epoch;
 if(!session||selected!==f.thread)throw new Error('STALE');
 const response=await outputRequest(f,mode,signal,page);
 if(gen!==epoch||f.thread!==selected)throw new Error('STALE');
 if(response.status===401){lock(false);throw new Error('STALE')}
 if(!response.ok){
   const err=await response.json().catch(()=>({}));
   if(!renewed&&!f.queueItem&&err.error==='OUTPUT_EXPIRED'){
    await rebindFile(f);
    if(signal?.aborted||gen!==epoch)throw Error('STALE');
    return checked(f,mode,signal,page,true);
   }
   throw new Error(err.error||'SERVICE');
 }
 return response;
}
function cleanURLs(){
 for(const ref of urls.values())URL.revokeObjectURL(ref);
 urls.clear();loaded.clear();cacheBytes=0;
}
function cancelViewerJob(){
 if(viewerJob)viewerJob.abort();
 viewerJob=null;
 if(mediaURL)URL.revokeObjectURL(mediaURL);
 mediaURL='';photo.removeAttribute('src');
}
function endView(){
 const timeline=$('timeline'),wasOpen=viewer.open,offset=timeline.scrollTop;
 ++viewSequence;cancelViewerJob();resetZoom();$('viewText').textContent='';$('viewerName').textContent='';$('viewerNote').textContent='';
 $('viewActions').replaceChildren();$('viewActions').hidden=false;pictureGroup=[];if(viewer.open)viewer.close();
 if($('outToast').parentNode===viewer)document.body.append($('outToast'));
 if(wasOpen)timeline.scrollTop=offset;
}
function onThreadChange(){
 endView();lastVisibleFinal='';cleanURLs();waiting.length=0;
 thumbObserver.disconnect();for(const ctrl of thumbLoad)ctrl.abort();
}
function resetViewer(){
 if(transfer)stopOutput();transfer=null;
 $('outToast').hidden=true;$('outLabel').textContent='';$('outAction').onclick=null;
 clearTimeout(toastTimer);onThreadChange();
}
function outButton(title,fn){
 const b=el('button','',title);b.type='button';b.onclick=e=>{e.preventDefault();e.stopPropagation();fn()};return b;
}
function actions(parent,f,openView){
 if(openView&&['image','pdf','text'].includes(f.kind))parent.append(outButton(L("预览"),openView));
 if(proxyApp)parent.append(outButton(L("打开"),()=>startOutput(f,'open')));
 parent.append(outButton(f.kind==='image'?L("保存原图"):L("下载"),()=>startOutput(f,'save')));
 if(proxyApp||navigator.share)parent.append(outButton(L("分享"),()=>startOutput(f,'share')));
}
function outputCard(f,group){
 const card=el('section','outputCard');
 const mode=()=>openViewer(f,group),canView=!f.issue&&['image','text','pdf'].includes(f.kind);
 if(f.kind==='image'&&!f.issue){
  const thumb=outButton(L("加载缩略图…"),mode);
  thumb.className='outputShot';thumb.dataset.lazy=f.key;thumb.item=f;thumb.setAttribute('aria-label',L("查看图片 ")+f.name);
  card.append(thumb);
 }
 const top=el('div','fileMain'),ext=f.name.split('.').at(-1).slice(0,6).toUpperCase();
 top.append(el('span','fileIcon '+f.kind,ext));
 const caption=el('span','threadLabel');
 caption.append(el('b','',f.name),el('small','',[f.size!=null?formatSize(f.size):'',f.kind==='image'?L("点按缩放"):f.kind==='pdf'?L("PDF 分页预览"):f.kind==='text'?L("纯文本预览"):f.kind==='video'?L("视频文件"):L("Windows 文件")].filter(Boolean).join(' · ')));
 top.append(caption);card.append(top);
 if(f.issue){
  const info=el('div','outputIssue',errors[f.issue]||L("暂时无法读取"));
  if(f.issue!=='PROTECTED'&&f.ref)info.append(outButton(L("重新核对"),()=>refreshOutput(f)));
  card.append(info);localBar(f,card);return card;
 }
 if(canView)top.onclick=mode;
 const btn=el('div','fileActions');actions(btn,f,f.kind==='image'?null:mode);card.append(btn);localBar(f,card);return card;
}
function refKey(s){
 try{return decodeURIComponent(s).replace(/\\/g,'/').replace(/^file:\/\/\//i,'').replace(/^\/([a-z]:)/i,'$1').toLowerCase()}
 catch{return s}
}
function decorateAnswer(holder,files,env){
 const visible=files.map(f=>({...f,thread:selected})),group=visible.filter(f=>f.kind==='image'&&!f.issue);
 const inserted=new Set(),match=raw=>visible.find(f=>f.refs?.some(r=>refKey(r)===refKey(raw)));
 function external(raw,label){
  if(!/^https:\/\//i.test(raw))return el('span','disabledPath',label||L("链接不可用"));
  const link=el('a','',label||L("在浏览器中查看外部图片"));
  link.href=raw;link.rel='noreferrer noopener';if(!nativeApp)link.target='_blank';return link;
 }
 for(const x of holder.querySelectorAll('[data-picture],[data-source]')){
  const image=x.hasAttribute('data-picture');
  const raw=env.sources[Number(image?x.dataset.picture:x.dataset.source)]||'',f=match(raw);
  const parent=x.parentElement,standalone=parent?.tagName==='P'&&parent.childNodes.length===1;
  if(f&&(image||standalone)&&!inserted.has(f)){inserted.add(f);(standalone?parent:x).replaceWith(outputCard(f,group));continue}
  if(f){
   x.href='#';x.onclick=e=>{e.preventDefault();if(f.issue)alertText(errors[f.issue]);else if(['image','text','pdf'].includes(f.kind))openViewer(f,group);else startOutput(f,proxyApp?'open':'save')};
  }else if(/^https:\/\//i.test(raw))x.replaceWith(external(raw,x.textContent));
  else x.replaceWith(el('span','disabledPath',image?L("〔此图片未在 Windows 上找到〕"):x.textContent));
 }
 for(const f of visible)if(!inserted.has(f))holder.append(outputCard(f,group));
}
const thumbObserver=new IntersectionObserver(entries=>{
 for(const e of entries)if(e.isIntersecting){thumbObserver.unobserve(e.target);waiting.push(e.target)}
 pumpThumbs();
},{root:$('timeline'),rootMargin:'210px'});
function observeImages(){
 thumbObserver.disconnect();waiting.length=0;
 for(const item of $('messages').querySelectorAll('[data-lazy]'))thumbObserver.observe(item);
}
function pumpThumbs(){
 while(waiting.length&&thumbLoad.size<2){
  const node=waiting.shift();if(!node.isConnected||node.item.thread!==selected)continue;
  const ctrl=new AbortController();thumbLoad.add(ctrl);
  fillThumb(node,ctrl).finally(()=>{thumbLoad.delete(ctrl);pumpThumbs()});
 }
}
async function fillThumb(node,ctrl){
 const f=node.item,gen=epoch;
 try{
  if(!urls.has(f.key)){
   const response=await checked(f,'thumb',ctrl.signal);
   const b=await response.blob();if(epoch!==gen||!node.isConnected||ctrl.signal.aborted)return;
   while(urls.size&&(urls.size>=65||cacheBytes>12000000)){
    const key=urls.keys().next().value;
    cacheBytes-=loaded.get(key)?.size||0;loaded.delete(key);URL.revokeObjectURL(urls.get(key));urls.delete(key);
   }
   urls.set(f.key,URL.createObjectURL(b));loaded.set(f.key,{size:b.size,px:pixelInfo(response)});cacheBytes+=b.size;
  }
  const img=el('img');img.alt=f.name;
  const t=$('timeline'),follow=t.scrollHeight-t.clientHeight-t.scrollTop<125;
  img.onload=()=>{if(follow&&node.isConnected)t.scrollTop=t.scrollHeight};
  img.src=urls.get(f.key);node.replaceChildren(img,el('small','',loaded.get(f.key)?.px||L("查看图片")));
 }catch(e){if(node.isConnected&&e.message!=='STALE')node.textContent=explain(e)}
}
function pixelInfo(r){return (r.headers.get('x-pixels')?.match(/\d+/g)||[]).join(' × ')}
function openViewer(f,group){
 pictureGroup=f.kind==='image'?group:[f];viewAt=Math.max(0,pictureGroup.indexOf(f));pdfAt=0;pdfCount=0;
 if(!viewer.open)viewer.showModal();
 viewer.append($('outToast'));loadView(false);
}
function nav(){
 const pdf=pictureGroup[viewAt]?.kind==='pdf',at=pdf?pdfAt:viewAt,count=pdf?pdfCount:pictureGroup.length;
 $('viewNav').hidden=count<=1;$('viewIndex').textContent=(at+1)+' / '+count+(pdf?L(" 页"):L(" 张"));
 $('prevImage').disabled=at<=0;$('nextImage').disabled=at>=count-1;
}
function moveView(by){
 const pdf=pictureGroup[viewAt]?.kind==='pdf';
 if(pdf){if(pdfAt+by<0||pdfAt+by>=pdfCount)return;pdfAt+=by}
 else{if(viewAt+by<0||viewAt+by>=pictureGroup.length)return;viewAt+=by}
 loadView(false);
}
async function loadView(original){
 const f=pictureGroup[viewAt],ticket=++viewSequence;
 cancelViewerJob();resetZoom();
 viewerJob=new AbortController();const sig=viewerJob.signal;
 $('viewerName').textContent=f.name;
 $('viewerNote').textContent=f.size!=null?formatSize(f.size):'Codex';
 $('viewActions').replaceChildren();
 $('viewActions').hidden=!!f.queueItem;
 if(!f.queueItem)actions($('viewActions'),f,null);
 const ext=f.name.split('.').at(-1).toLowerCase();
 $('actualImage').hidden=!!f.queueItem||proxyApp||f.kind!=='image'||original||!imageHints[ext]||(f.size||0)>48000000;
 $('viewError').textContent=L("正在读取…");$('viewError').hidden=false;photo.hidden=true;$('viewText').hidden=true;
 stage.classList.toggle('reading',f.kind==='text');nav();
 try{
  const mode=original?'original':f.kind==='pdf'?'page':f.kind==='text'?'text':'view';
  const r=await checked(f,mode,sig,pdfAt);
  if(f.kind==='text'){
   const text=await r.text();if(ticket!==viewSequence)return;
   $('viewText').textContent=text;$('viewText').hidden=false;$('viewText').scrollTop=0;
   $('viewerNote').textContent=L("纯文本 · ")+formatSize(f.size||0);
  }else{
   const blob=await r.blob();if(ticket!==viewSequence)return;
   if(mode==='page'){pdfCount=Number(r.headers.get('x-page-count'))||1;nav()}
   mediaURL=URL.createObjectURL(original?blob.slice(0,blob.size,imageHints[ext]):blob);
   photo.src=mediaURL;await photo.decode();if(ticket!==viewSequence)return;
   photo.hidden=false;
   $('viewerNote').textContent=(mode==='page'?'PDF · ':original?L("原图 · "):'')+(pixelInfo(r)||photo.naturalWidth+' × '+photo.naturalHeight)+(f.size?' · '+formatSize(f.size):'');
  }
  $('viewError').hidden=true;
 }catch(e){if(ticket===viewSequence){$('viewError').textContent=errors[e.message]||(f.queueItem?L("队列图片暂时无法加载，返回后可重试。"):L("预览失败，请使用系统应用打开或保存原件。"))}}
}
$('actualImage').onclick=()=>loadView(true);
$('viewerClose').onclick=endView;
viewer.oncancel=e=>{e.preventDefault();endView()};
$('prevImage').onclick=()=>moveView(-1);$('nextImage').onclick=()=>moveView(1);

let zoom=1,dx=0,dy=0,points=new Map(),begin=null,lastTap=0;
function resetZoom(){points.clear();zoom=1;dx=dy=0;begin=null;photo.style.transform='none'}
function position(){
 const limitX=Math.max(0,(photo.offsetWidth*zoom-stage.clientWidth)/2);
 const limitY=Math.max(0,(photo.offsetHeight*zoom-stage.clientHeight)/2);
 dx=Math.min(limitX,Math.max(-limitX,dx));dy=Math.min(limitY,Math.max(-limitY,dy));
 photo.style.transform='translate('+dx+'px,'+dy+'px) scale('+zoom+')';
}
function center(){
 const p=[...points.values()],a=p[0],b=p[1]||p[0];
 return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.hypot(a.x-b.x,a.y-b.y)||1};
}
function startGesture(multi){
 const c=center();begin={...c,zoom,dx,dy,multi,time:Date.now()};
}
stage.onpointerdown=e=>{
 if(photo.hidden)return;
 stage.setPointerCapture(e.pointerId);
 points.set(e.pointerId,{x:e.clientX,y:e.clientY});startGesture(points.size>1);
};
stage.onpointermove=e=>{
 if(!points.has(e.pointerId)||!begin)return;
 points.set(e.pointerId,{x:e.clientX,y:e.clientY});const c=center();
 if(points.size>1)zoom=Math.max(1,Math.min(7,begin.zoom*c.d/begin.d));
 if(zoom>1){
  const rect=stage.getBoundingClientRect(),r=zoom/begin.zoom;
  dx=begin.dx*r+c.x-begin.x+(begin.x-rect.x-rect.width/2)*(1-r);
  dy=begin.dy*r+c.y-begin.y+(begin.y-rect.y-rect.height/2)*(1-r);
 }else dx=dy=0;
 position();
};
stage.onpointerup=e=>{
 if(!begin||!points.has(e.pointerId))return;
 const b=begin;points.delete(e.pointerId);
 if(points.size){startGesture(true);return}
 begin=null;if(b.multi)return;
 const x=e.clientX-b.x,y=e.clientY-b.y;
 if(zoom===1&&Math.abs(x)>55&&Math.abs(x)>Math.abs(y)*1.6){moveView(x>0?-1:1);return}
 if(Math.hypot(x,y)<12&&Date.now()-b.time<350){
  if(Date.now()-lastTap<340){zoom=zoom>1?1:2.5;dx=dy=0;position();lastTap=0}
  else lastTap=Date.now();
 }
};
stage.onpointercancel=resetZoom;
stage.onwheel=e=>{
 if(photo.hidden)return;
 e.preventDefault();zoom=Math.max(1,Math.min(7,zoom*(e.deltaY>0?.84:1.18)));position();
};
document.addEventListener('keydown',e=>{if(viewer.open&&['ArrowLeft','ArrowRight'].includes(e.key))moveView(e.key==='ArrowLeft'?-1:1)});

function outputNotice(text,button='',fn=null,progress=null){
 clearTimeout(toastTimer);
 $('savedActions').replaceChildren();$('savedActions').hidden=true;
 $('outToast').hidden=false;$('outLabel').textContent=text;
 $('outAction').hidden=!button;$('outAction').textContent=button;$('outAction').onclick=fn;
 $('outProgress').hidden=progress==null;if(progress!=null)$('outProgress').value=progress;
 if(!button)toastTimer=setTimeout(()=>{$('outToast').hidden=true},3500);
}
function stopOutput(){
 const task=transfer;if(!task)return;
 transfer=null;task.abort?.abort();
 if(task.native&&outputPort)outputPort.postMessage(JSON.stringify({action:'cancel',id:task.id}));
 outputNotice(L("已取消，重试时将从头下载。"));
}
function failOutput(task,reason){
 if(task!==transfer)return;
 transfer=null;
 outputNotice(reason,L("重试"),()=>{if(task.f.thread===selected)startOutput(task.f,task.action);else $('outToast').hidden=true});
}
function updateTransfer(task,done,size){
 if(transfer!==task)return;
 const pct=size?Math.floor(done*100/size):0;
 outputNotice(L("接收文件 · ")+formatSize(done)+' / '+formatSize(size),L("取消"),stopOutput,pct);
}
window.addEventListener('message',ev=>{
 if(!proxyApp||!ev.isTrusted||ev.data!=='BridgeMobile.Outputs.1'||ev.ports.length!==1||outputPort)return;
 outputPort=ev.ports[0];
 outputPort.onmessage=e=>{
  let m;try{m=JSON.parse(e.data)}catch{return}
  const t=transfer;if(!t||m.id!==t.id)return;
  if(m.status==='progress')return updateTransfer(t,m.done,m.size);
  if(m.status==='downloaded'){
   transfer=null;
   if(m.record&&m.record.thread===t.f.thread&&m.record.ref===(t.f.ref||t.f.key))downloaded(m.record);
   else outputNotice(L("文件已保存"));
   return;
  }
  if(m.status==='OUTPUT_EXPIRED'&&!t.renewed){
   t.renewed=true;
   rebindFile(t.f).then(()=>{if(transfer===t)nativeOutput(t)})
    .catch(e=>{if(transfer===t)failOutput(t,errors[e.message]||errors.OUTPUT_EXPIRED)});
   return;
  }
  if(m.status==='saving')return outputNotice(L("请选择保存位置"));
  if(m.status==='locked'){lock(false);return}
  if(['done','saved','cancelled'].includes(m.status)){
   transfer=null;
   return outputNotice(m.status==='saved'?L("文件已保存"):m.status==='cancelled'?L("已取消"):L("文件已交给系统"));
  }
  const hints={space:L("手机空间不足，请清理后重试。"),busy:L("已有文件正在处理。"),noapp:L("没有合适的应用，请保存后再打开。"),denied:L("文件已失效或没有权限。")};
  failOutput(t,hints[m.status]||errors[m.status]||L("下载失败，请检查连接。"));
 };
 outputPort.start();
});
function nativeOutput(t){
 const f=t.f;
 if(!session||t.epoch!==epoch||selected!==f.thread||f.queueItem)return stopOutput();
 const action=t.action==='saveAs'?'save':quickDownload&&storageOK&&t.action==='save'?'quick':t.action;
 outputPort.postMessage(JSON.stringify({id:t.id,action,session,thread:f.thread,key:f.key,scope,ref:f.ref||f.key}));
}
async function startOutput(f,action){
 if(!session||f.thread!==selected||transfer||!f.key)return;
 const t=transfer={id:crypto.randomUUID(),f,action,epoch,native:proxyApp,abort:new AbortController()};
 outputNotice(L("正在连接 Windows…"),L("取消"),stopOutput,0);
 if(proxyApp){
  if(!outputPort){failOutput(t,L("文件通道未就绪，请重新进入线路。"));return}
  nativeOutput(t);return;
 }
 try{
  const r=await checked(f,'original',t.abort.signal),size=Number(r.headers.get('content-length'));
  let sink=null,downloadName=f.name;
  if(size>256000000&&!window.showSaveFilePicker)throw new Error('OUTPUT_LARGE');
  if(size>128000000&&window.showSaveFilePicker){
    const handle=await window.showSaveFilePicker({suggestedName:f.name});
    sink=await handle.createWritable();
  }
  const parts=[],reader=r.body.getReader();let done=0;
  try{
   while(true){
    const part=await reader.read();if(part.done)break;
    if(transfer!==t)throw new Error('STALE');
    done+=part.value.byteLength;
    if(sink)await sink.write(part.value);else parts.push(part.value);
    updateTransfer(t,done,size);
   }
   if(done!==size||t!==transfer)throw new Error('INCOMPLETE');
   if(sink)await sink.close();
  }catch(e){if(sink)await sink.abort().catch(()=>{});throw e}
  transfer=null;
  if(sink){outputNotice(L("文件已保存"));return}
  const file=new File(parts,downloadName,{type:'application/octet-stream'});
  const save=()=>{
   const url=URL.createObjectURL(file),a=el('a');a.href=url;a.download=downloadName;a.click();
   setTimeout(()=>URL.revokeObjectURL(url),45000);outputNotice(L("已交给浏览器保存"));
  };
  if(action==='share'&&navigator.canShare?.({files:[file]})){
   outputNotice(L("文件已就绪"),L("选择分享目标"),()=>navigator.share({files:[file]}).then(()=>outputNotice(L("已分享"))).catch(()=>outputNotice(L("已取消"))));
  }else save();
 }catch(e){if(transfer===t){t.abort.abort();failOutput(t,explain(e))}}
}

// Dialog state is the source of truth. Do not accumulate URL history entries for
// pagination, previews, image zoom, automatic refreshes, or discarded screens.
window.bridgeBack=()=>{
 const qback=questionBack();if(qback)return qback;
 if(sealedBusy)return 'busy';
 if(viewer.open){endView();return 'handled'}
 if($('confirm').open){$('confirm').close();return 'handled'}
 if($('chooseFiles').open){$('chooseFiles').close();return 'handled'}
 if($('fingerConfirm').open){
  if(disablingFingerprint)return 'busy';
  returnToDrawer($('fingerConfirm'));return 'handled';
 }
 if($('catalogDialog').open){
  if(catalogSaving)return 'busy';
  returnToDrawer($('catalogDialog'));return 'handled';
 }
 const deeper=personalBack();if(deeper)return deeper;
 if($('drawer').open&&$('search').value){
  $('search').value='';$('search').blur();paintList();return 'handled';
 }
 if(transferJob||transfer)return 'transfer';
 if(posting||catalogSaving||disablingFingerprint||bioBusy)return 'busy';
 if(!session||!$('gate').hidden)return held?'routes':'locked';
 if($('drawer').open)return 'routes';
 if(document.querySelector('dialog[open]'))return 'busy';
 $('body').blur();openDrawer();return 'handled';
};
window.bridgeLeave=()=>{
 if(transferJob||transfer||posting||catalogSaving||disablingFingerprint||bioBusy)return false;
 if(session&&!$('drawer').open)return false;
 lock();return true;
};
// The Android activity commits system Back once. Do not also let the browser
// close a dialog for the very same gesture. Standalone browsers keep normal Esc.
if(proxyApp){
 document.querySelectorAll('dialog').forEach(d=>d.setAttribute('closedby','none'));
 document.addEventListener('keydown',e=>{
  if(e.key!=='Escape'||e.repeat||e.isComposing)return;
  if(document.querySelector('dialog[open]:not(#drawer)')){
   e.preventDefault();window.bridgeBack();
  }
 });
}
