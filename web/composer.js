"use strict";
let sealedBusy=false,sendReview=null,editTimer=0,previewURLs=[],lockedProposal=null;
const undoMemory=new Map(),forceReview=new Set(),recentInput=new Map();
const footer135=document.querySelector('#chat footer');
new ResizeObserver(()=>{$('bottom').style.bottom=(footer135.getBoundingClientRect().height+12)+'px'}).observe(footer135);
const channelKeys=(id=selected)=>attachments.get(id)||[];
const batchKey=(id=selected)=>channelKeys(id).map(f=>f.id).join(',');
function resetComposer135(){
 clearTimeout(editTimer);sendReview=null;lockedProposal=null;sealedBusy=false;
 undoMemory.clear();recentInput.clear();forceReview.clear();releasePreview();$('longText').value='';
}
function enterDraft135(id){
 forceReview.add(id);sendReview=null;lockedProposal=null;
 if(!undoMemory.has(id))undoMemory.set(id,{list:[draftMap.get(id)||''],at:0,time:0});
}
function recordEdit(force=false){
 const text=$('body').value,now=Date.now(),u=undoMemory.get(selected);
 if(!selected||!u||u.list[u.at]===text)return;
 u.list.length=u.at+1;
 if(!force&&u.at&&now-u.time<600)u.list[u.at]=text;
 else{u.list.push(text);if(u.list.length>50)u.list.shift();u.at=u.list.length-1}
 u.time=now;
}
function trackVersion(id,text){
 if(!storage||!storage.autosave)return;
 storage.versions??={};
 const versions=storage.versions,old=storage.drafts[id]?.text;
 if(!old||old===text||versions[id]?.[0]?.text===old)return;
 const now=Date.now(),arr=versions[id]||[];
 if(!arr.length||now-arr[0].at>15000||!text||Math.abs(old.length-text.length)>=40){
  versions[id]=[{at:now,text:old},...arr].slice(0,5);
  const all=Object.entries(versions).flatMap(([id,list])=>list.map(v=>({id,...v}))).sort((a,b)=>b.at-a.at);
  let used=0;
  for(const v of all){used+=v.text.length;if(used>110000)versions[v.id]=versions[v.id].filter(o=>o.at!==v.at)}
 }
}
function largeCount(){
 const u=undoMemory.get(selected);
 $('draftUndo').disabled=!u?.at;$('draftRedo').disabled=!u||u.at>=u.list.length-1;
 $('wordCount').textContent=$('longText').value.length.toLocaleString()+' / 16,000';
}
function editBack(delta){
 const u=undoMemory.get(selected);if(!u)return;
 const next=u.at+delta;if(next<0||next>=u.list.length)return;
 u.at=next;u.time=0;
 $('longText').value=$('body').value=u.list[next];compose();edited();largeCount();
 $('longText').focus();
}
$('expandDraft').onclick=()=>{
 if(posting||!selected)return;
 const a=$('body'),b=$('longText'),start=a.selectionStart,end=a.selectionEnd;
 $('editorTo').textContent=findThread().folder+'  /  '+findThread().title;
 b.value=a.value;recordEdit(true);largeCount();$('largeEditor').showModal();
 b.focus();b.setSelectionRange(start,end);
};
function foldLong(){
 const a=$('longText'),f=$('body');if(!$('largeEditor').open)return;
 const start=a.selectionStart,end=a.selectionEnd;
 f.value=a.value;$('largeEditor').close();f.setSelectionRange(start,end);
 a.value='';compose();saveCurrent(true);
}
$('largeEditor').oncancel=e=>{e.preventDefault();foldLong()};
$('doneEditing').onclick=$('foldEditor').onclick=foldLong;
$('longText').oninput=()=>{$('body').value=$('longText').value;compose();edited();largeCount()};
$('draftUndo').onclick=()=>editBack(-1);$('draftRedo').onclick=()=>editBack(1);
$('longSend').onclick=()=>{foldLong();$('send').click()};
async function insertDraft(text,separate=false){
 if(!session||!selected||posting||!text||sealedBusy)return false;
 const f=$('body'),start=separate?f.value.length:f.selectionStart,end=separate?start:f.selectionEnd;
 const add=separate&&f.value?'\n\n'+text:text;
 if(f.value.length+add.length-end+start>16000){
  if(studio.open)studioMsg(L("合并后超过 16,000 字符，请先缩短草稿。"),true);
  else alertText(L("合并后超过 16,000 字符，原草稿已保留。"));return false;
 }
 f.setRangeText(add,start,end,'end');recordEdit(true);compose();edited();
 if($('largeEditor').open){$('longText').value=f.value;largeCount()}
 return true;
}
async function quoteText(text){
 const chosen=String(getSelection()||'').trim();
 if(chosen&&text.includes(chosen))text=chosen;
 if(text.length>8000){
  if(!await askStudio(L("引用较长内容？"),L("仅引用前 8,000 个字符。也可以先选择要引用的段落。"),L("引用前半部分")))return;
  text=text.slice(0,8000)+'…';
 }
 if(await insertDraft(text.split('\n').map(x=>'> '+x).join('\n')+'\n\n',true)){
  leaveSheet();$('body').focus();
 }
}
function putPicker(item){
 const b=el('button','commandCard');b.append(el('b','',item.title),el('span','',item.text));
 b.onclick=async()=>{
  if(item.quote){await quoteText(item.text);return}
  if(await insertDraft(item.text,true)){leaveSheet();$('body').focus()}
 };
 return b;
}
function pickPrevious(kind){
 const names={versions:L("草稿版本"),prompts:L("常用提示词"),reply:L("引用历史回复"),user:L("历史指令")};
 if(!openSheet(names[kind]))return;
 const items=[];
 if(kind==='versions'){
  for(const v of storage?.versions?.[selected]||[])items.push({title:stampText(v.at/1000),text:v.text});
  pad.append(describe(L("仅保留近期未发送的版本。点击追加到草稿，保留当前文字。")));
 }else if(kind==='prompts'){
  const clarify=L("开始前，请先复述目标、交付物和需要核实的假设，说明可选方案及其取舍。\n每轮最多问 3 个关键问题，确认我的实际目标、约束、现有工作中不能改的部分，以及实施方法和理由。\n在我明确回复「可以开始」前，只进行只读核实，不编写代码或修改文件。");
  const saved=storage?.prompts||[];
  if(!saved.includes(clarify))items.push({title:L("先确认需求再开始"),text:clarify});
  for(const p of saved)items.push({title:L("我的提示词"),text:p,saved:true});
  items.push({title:L("先分析"),text:L("请先分析问题、风险和可行方案，等我确认后再实施。")},
   {title:L("检查修改"),text:L("请检查本次改动，列出修改前后的差异，并说明验证结果和剩余风险。")},
   {title:L("继续执行"),text:L("请按已确认的方案继续，完成后汇报结果及未能验证的部分。")});
  commands(L("新增"),()=>savePrompt());
 }else{
  for(const row of [...turns].reverse())for(const m of row.messages){
   if(m.role===(kind==='reply'?'assistant':'user')&&m.text)items.push({title:stampText(row.ended||row.started),text:m.text,quote:kind==='reply'});
  }
  pad.append(describe(L("显示本对话已加载的消息。需要更早的内容时，请先在聊天页加载历史。")));
 }
 for(const item of items){
  const wrap=el('div','options');wrap.append(putPicker(item));
  if(item.saved)wrap.append(actionButton(L("删除"),async()=>{
   if(await askStudio(L("删除这条提示词？"),item.text.slice(0,110),L("删除"))){
    storage.prompts=storage.prompts.filter(t=>t!==item.text);writeLocal();pickPrevious('prompts');
   }
  },'text warn'));
  pad.append(wrap);
 }
 if(!items.length)pad.append(el('div','empty',L("暂无可用内容")));
}
function savePrompt(){
 openSheet(L("新增常用提示词"),()=>pickPrevious('prompts'));
 const input=el('textarea','queueText');input.maxLength=2000;input.placeholder=L("输入常用提示词，最多 2,000 字符");input.id='templateText';
 pad.append(input,describe(L("仅在此设备加密保存，最多 20 条。")));
 buttons(actionButton(L("保存"),()=>{
  if(!storageOK||!input.value.trim()){studioMsg(L("请输入内容并确认本机存储可用。"),true);return}
  storage.prompts??=[];
  if(storage.prompts.length>=20){studioMsg(L("已保存 20 条，请先删除不再使用的提示词。"),true);return}
  storage.prompts=[...new Set([input.value.trim(),...storage.prompts])];writeLocal();pickPrevious('prompts');
 },'primary'));
}
$('confirmStyle').onchange=()=>{
 if(storageOK){storage.confirm=$('confirmStyle').value;writeLocal();noteInfo(L("已更新确认方式。含附件、特殊发送和未核实的消息仍会要求确认。"))}
};
$('promptList').onclick=()=>{closePrefs();pickPrevious('prompts')};
for(const [k,act] of Object.entries({pasteNow:pastePrivate,pickQuote:()=>pickPrevious('reply'),prompts:()=>pickPrevious('prompts'),pickDraft:showBox,earlierCommands:()=>pickPrevious('user'),versions:()=>pickPrevious('versions')})){
 $(k).onclick=()=>{$('chooseFiles').close();act()};
}
async function pastePrivate(){
 const g=epoch,id=selected;
 try{
  if(modern){
   const result=await boxCall('boxClipboard');
   if(g!==epoch||id!==selected)return;
   if(result.ticket){
    await scanBox();const share=incoming.find(x=>x.id===result.ticket);
    if(share&&id===selected){chooseIncoming(share);await pickTarget(id);return}
   }
   if(result.text){await insertDraft(result.text);return}
  }else{
   const files=[];
   if(navigator.clipboard.read){
    const records=await navigator.clipboard.read();
    for(const item of records){
     const t=item.types.find(t=>/^image\/(png|jpeg|webp)$/.test(t));
     if(t)files.push(new File([await item.getType(t)],L("粘贴图片-")+(files.length+1)+'.'+t.split('/')[1],{type:t}));
    }
   }
   if(files.length&&g===epoch&&id===selected){await addFiles(id,files);return}
   const text=await navigator.clipboard.readText();
   if(text&&g===epoch&&id===selected){await insertDraft(text);return}
  }
  throw Error('EMPTY');
 }catch(e){if(g===epoch)alertText(L("剪贴板没有可读取的内容。可长按输入框粘贴，或从相册选择图片。"))}
}
for(const id of ['body','longText'])$(id).addEventListener('paste',e=>{
 const files=Array.from(e.clipboardData?.files||[]);
 if(files.length){e.preventDefault();if($('largeEditor').open)foldLong();void addFiles(selected,files)}
});
function releasePreview(){previewURLs.forEach(u=>URL.revokeObjectURL(u));previewURLs=[]}
studio.addEventListener('close',()=>{releasePreview();if(session&&selected&&!document.querySelector('dialog[open]'))void sync()});
async function showAttachment(f){
 const n=openSheet(L("附件预览"));if(!n)return;
 pad.append(block(infoLine(L("原文件名"),f.name),infoLine(L("大小"),formatSize(f.size)),infoLine(L("类型"),f.type||f.file?.type||L("文件"))));
 try{
  const image=/\.(png|jpe?g|webp|bmp|gif|avif)$/i.test(f.name);
  if(image&&f.size<=30000000){
   const blob=f.file||await boxBlob(f,0,f.size);if(!sheetValid(n))return;
   const img=el('img','draftImage');img.alt=L("待发送图片预览");
   img.src=URL.createObjectURL(blob);previewURLs.push(img.src);
   img.onclick=()=>img.classList.toggle('natural');img.onerror=()=>studioMsg(L("当前设备无法预览这张图片。"));
   pad.append(img);
  }else if(/\.(txt|md|csv|tsv|json|xml|py|log|c|cpp|java|js|ts|yaml|yml|html|css)$/i.test(f.name)){
   const limit=Math.min(f.size,100000),blob=f.file?.slice(0,limit)||await boxBlob(f,0,limit),text=await blob.text();
   if(!sheetValid(n))return;pad.append(el('pre','draftText',text));if(limit<f.size)pad.append(describe(L("仅预览前 100 KB。")));
  }else pad.append(describe(L("此格式或大小仅显示文件信息。发送时使用原文件。")));
  if(sheetValid(n))buttons(actionButton(L("返回编辑"),()=>leaveSheet(),'primary'));
 }catch{if(sheetValid(n))studioMsg(L("无法读取加密副本，请重新选择。"),true)}
}
function draftCards(){
 const list=$('fileChips'),id=selected,files=channelKeys();
 if(!files.length)return;
 [...list.children].forEach((chip,i)=>{
  const f=files[i];if(!f)return;
  chip.dataset.order=i;
  const grip=el('button','grip',String(i+1));grip.setAttribute('aria-label',L("移动附件 ")+(i+1));
  grip.disabled=sealedBusy||posting;
  chip.prepend(grip);
  const label=chip.querySelector('.threadLabel');label.setAttribute('role','button');label.tabIndex=0;
  label.onclick=()=>showAttachment(f);label.onkeydown=e=>{if(e.key==='Enter')showAttachment(f)};
  const pic=chip.querySelector('img,.badge');if(pic)pic.onclick=()=>showAttachment(f);
  dragHandle(list,chip,grip,()=>{
   if(id!==selected||sealedBusy||posting)return;
   const order=[...list.children].map(node=>files[+node.dataset.order]);
   if(order.every(Boolean)){attachments.set(id,order);saveCurrent();void rememberFiles(id);showFiles();compose()}
  },'x');
  grip.onclick=()=>{
   if(files.length<2||sealedBusy||posting||selected!==id||!openSheet(L("调整附件顺序")))return;
   pad.append(describe(f.name));
   const choices=files.map((v,j)=>cell(L("第 ")+(j+1)+L(" 位"),()=>{
    if(selected!==id||posting)return;
    const next=files.slice();next.splice(j,0,...next.splice(i,1));attachments.set(id,next);
    saveCurrent();void rememberFiles(id);leaveSheet();showFiles();compose();
   },i===j?L("当前"):v.name));pad.append(block(...choices));
  };
 });
}
async function rememberFiles(id,removed=[]){
 if(!ledger||!session)return;
 const live=channelKeys(id);
 if(live.some(f=>!f.sealed))return;
 const row=ledger.entries.find(x=>x.id===id&&x.kind==='draft'&&!x.parked);
 if(live.length){
  const text=storage.autosave?draftText(id):'';
  const stored=row||{id,mid:crypto.randomUUID(),at:Date.now(),kind:'draft'};
  Object.assign(stored,{text,files:live.map(fileManifest)});if(!row)ledger.entries.push(stored);
 }else if(row)ledger.entries=ledger.entries.filter(x=>x.mid!==row.mid);
 try{
  await persistBox();
  for(const f of removed)if(f.sealed&&!ledger.entries.some(e=>e.files.some(v=>v.id===f.id)))await discardBlob(f);
 }catch{stateLabel(L("附件暂存失败，请勿退出"))}
}
async function addFiles(id,input){
 if(!session||selected!==id||posting||sealedBusy)return;
 const files=channelKeys(id),gen=epoch;
 if(input.length+files.length>10||input.some(f=>f.size===0||f.size>100000000)||totalBytes([...input,...files])>200000000){
  alertText(L("最多 10 个附件，单个 100 MB，合计 200 MB。不能选择空文件。"));return;
 }
 const staged=input.map(file=>({id:crypto.randomUUID(),file,name:file.name,size:file.size,type:file.type||''}));
 sealedBusy=true;compose();$('plusFiles').disabled=true;
 try{
  await freezeFiles(staged,gen);
  if(gen!==epoch||selected!==id||!scopeAllowed(id))return;
  const saved=files.slice();let duplicates=0;
  for(const f of staged){
   if(saved.some(x=>x.sha256&&x.sha256===f.sha256)){
    duplicates++;await discardBlob(f);continue;
   }
   if(f.type.startsWith('image/')&&!f.type.includes('svg'))f.thumb=URL.createObjectURL(f.file);
   saved.push(f);
  }
  if(gen!==epoch||selected!==id)return;
  abandon(id);attachments.set(id,saved);
  await rememberFiles(id);if(gen!==epoch)return;
  saveCurrent();showFiles();alertText(duplicates?L("已跳过 ")+duplicates+L(" 个内容相同的附件。"):'');
  stateLabel(L("附件已加密暂存"));forceReview.add(id);
 }catch(e){
  if(gen===epoch){
   for(const f of staged)if(f.sealed&&!channelKeys(id).includes(f))await discardBlob(f).catch(()=>{});
   alertText(explain(e));stateLabel(L("无法保存新附件，请重选"));
  }
 }finally{if(gen===epoch){sealedBusy=false;showFiles();compose()}}
}

const kindName=k=>({queue:L("排队发送"),steer:L("立即追加"),replace:L("停止后发送")})[k];
function proposal(){
 return {id:selected,text:$('body').value,files:batchKey(),title:findThread()?.title,kind:sendKind,
  turn:liveTask?.id||null,at:epoch,question:questionRow()?.questionEvent||'',hasQuestion:pendingQuestion(),model:JSON.stringify(controlInfo?.current||{})};
}
function matching(p){
 if(!p||!session||!scopeAllowed(p.id)||p.id!==selected||p.at!==epoch||p.text!==$('body').value||
  p.title!==findThread()?.title||p.files!==batchKey()||p.hasQuestion!==pendingQuestion()||p.question!==(questionRow()?.questionEvent||'')||p.kind!==sendKind||p.model!==JSON.stringify(controlInfo?.current||{}))return false;
 return p.kind==='queue'||p.turn===liveTask?.id&&!!controlInfo?.live;
}
function beginSend(){
 if(!session||posting||review||sealedBusy||$('send').disabled||needsFiles(selected))return;
 const p=proposal(),style=storage?.confirm||'smart';
 if(p.hasQuestion&&p.kind!=='queue'){alertText(L("请先核对此对话的待回答问题。草稿已保留。"));openFirstQuestion();return}
 const old=recentInput.get(selected);
 const required=p.hasQuestion||style==='always'||!!p.files||p.kind!=='queue'||pendingMap.has(p.id)||forceReview.has(p.id)||
   (style==='smart'&&(!old||old===p.text))||ledger?.entries.some(x=>x.id===p.id&&x.kind==='send');
 sendReview=p;
 if(!required){void submitProposal();return}
 drawFiles('reviewFiles',p.id,false);
 $('dest').textContent=p.title;
 $('destDetails').textContent=(findThread()?.folder||L("未指定项目"))+'  ·  '+p.id.slice(-8)+'\n'+modelLabel(controlInfo?.current)+' · '+speedLabel(controlInfo?.current?.speed);
 $('review').textContent=p.text;
 $('reviewMode').textContent=p.kind==='steer'?L("立即追加给当前任务，失败时保留草稿。"):p.kind==='replace'?
 L("请求停止本轮，确认已停止且队列为空才发送。已修改的文件和外部进程会保留。"):
 (liveTask||queueCount?L("排队发送 · 当前任务结束后按队列顺序执行"):L("提交至 Windows 原生队列"));
 $('reviewQuestion').hidden=!p.hasQuestion;
 if(p.hasQuestion)$('reviewMode').textContent=L("有弹窗待处理。这里发送的指令不会回答原问题。")+(p.kind==='queue'?L("确认后将排队。"):$('reviewMode').textContent);
 $('yes').textContent=p.kind==='replace'?L("停止后发送"):p.kind==='steer'?L("确认追加"):p.hasQuestion?L("仍然排队"):L("确认发送");
 $('confirm').showModal();$('no').focus();
}
async function submitProposal(){
 if(!session||posting||!sendReview)return;
 if(review||sealedBusy||needsFiles(selected)){
  sendReview=null;$('confirm').close();compose();
  note(L("发送条件已变化，消息未提交，请重新核对。"));return;
 }
 const p=sendReview;sendReview=null;$('confirm').close();
 if(!matching(p)){alertText(L("目标、内容或任务状态已变化，请重新确认。"));return}
 const {id,text,at:gen}=p,files=channelKeys(id);
 if(!text.trim())return;
 if(p.kind!=='queue'&&(!p.turn||!controlInfo?.live)){alertText(errors.OTHER_OWNER);return}
 if(p.kind==='steer'&&files.length){alertText(L("追加只支持文字，请移除附件或选择排队发送。"));return}
 if(p.kind==='replace'&&queueCount){alertText(errors.STOP_UNCONFIRMED);return}
 posting=true;clearReceipt(true);compose();note(L("正在提交…"));
 try{
  let response;
  if(p.kind==='queue')response=await durableSubmit(id,text,files,gen,null,p.question);
  else{
   const request=lockedProposal&&matching(lockedProposal.p)?lockedProposal.request:crypto.randomUUID();
   lockedProposal={p,request};
   const op=p.kind==='steer'?'steer':'stop';
   const reply=await api('control/change',{id,turn:p.turn,request,op,...(op==='steer'?{text}:{})});
   if(!reply.ok)throw Error('CONTROL_CHECK');
   if(op==='steer')response={stage:'delivered'};
   else{
    note(L("正在确认原任务是否已中断…"));
    let ok=false;
    for(let n=0;n<8;n++){
     await new Promise(r=>setTimeout(r,800));
     if(epoch!==gen||id!==selected)throw Error('STALE');
     const page=await api('messages',{id}),last=page.turns.at(-1);
     if(last?.id!==p.turn||page.queue.length)break;
     if(last.ended){ok=last.state==='interrupted';break}
    }
    if(!ok)throw Error('STOP_UNCONFIRMED');
    response=await durableSubmit(id,text,files,gen,request);
   }
  }
  if(gen!==epoch||id!==selected)return;
  if(['rejected','checked','withdrawn'].includes(response.stage)){
   pendingMap.delete(id);note();if(response.delivery)showReceipt(response.delivery);
   alertText(response.stage==='rejected'?L("Windows 拒绝了提交，可在发件箱恢复编辑。"):L("原投递已撤回或已核对，请先检查原对话。"));return;
  }
  if(!doneStage(response.stage)){review=true;reviewHint=L("上次投递待核实，请先检查原对话");note();showReceipt(response.delivery);alertText(errors.UNCERTAIN);return}
  clearFiles(id);showFiles();$('transfer').hidden=true;pendingMap.delete(id);
  if($('body').value===text){$('body').value='';draftMap.delete(id);clearSent(id)}
  forceReview.delete(id);recentInput.set(id,text);undoMemory.set(id,{list:[''],at:0,time:0});
  if(storage?.versions){delete storage.versions[id];writeLocal()}
  stateLabel('');note();sendKind='queue';lockedProposal=null;paintControls();
  if(response.delivery)showReceipt(response.delivery);
  await sync();if(p.kind==='steer'&&gen===epoch)note(L("已追加至原任务。"));
 }catch(e){
  if(e.message==='STALE'||gen!==epoch)return;
  forceReview.add(id);
  if(e.message==='QUESTION_PENDING'||e.message==='QUESTION_CHANGED'){
   await sync();alertText(explain(e));note(L("没有提交，草稿已保留。请先核对提问。"));return;
  }
  if(p.kind!=='queue'){
   alertText(explain(e));note(L("未转为排队，内容已保留。请核对原任务。"));
  }else{
   if(files.length)uploadFailed(e);else{alertText(explain(e));note(L("草稿已保留。不会自动重发。"))}
   if(['DESKTOP','TIMEOUT'].includes(e.message))showOffline();
   else if(e.message==='NETWORK')showReceipt({mid:currentMid,stage:'unknown',phase:'checking',seconds:0});
  }
 }finally{if(gen===epoch){posting=false;compose()}}
}
$('reviewQuestion').onclick=()=>{sendReview=null;$('confirm').close();saveCurrent();openFirstQuestion()};
$('send').onclick=beginSend;$('yes').onclick=submitProposal;
$('no').onclick=()=>{sendReview=null;$('confirm').close()};
