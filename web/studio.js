"use strict";
Object.assign(errors,{
 QUEUE_CHANGED:L("Windows 队列已变化。请刷新后核对，再决定是否操作。"),LONG_QUEUE:L("队列过长，请先在 Windows 处理。"),
 RICH_INPUT:L("此消息含特殊输入，保留原格式需要在 Windows 编辑。"),CONTROL_CHECK:L("结果尚未核实，请刷新或打开原对话。不会自动重复操作。"),
 WRITER:L("Windows 仍在使用此对话。请在电脑端切换到其他对话，等待释放后再试。"),GOAL:L("此对话仍有关联目标，请在 Windows 核对后调整。"),
 NOT_IDLE:L("有任务正在执行、排队或等待核对。请在空闲时再修改。"),NO_MODELS:L("此模型或档位当前不可用，请刷新列表。"),
 MODEL_CHANGED:L("原对话配置已变化，请重新读取后再选择。"),MODEL_CHECK:L("未能回读设置。请在 Windows 核对，避免重复更改。"),
 OTHER_OWNER:L("任务由另一 Windows 进程执行。当前连接仅可排队，请在原窗口停止或追加。"),
 TURN_ENDED:L("原任务已经结束或已切换。内容保留在草稿里。"),STOP_UNCONFIRMED:L("没有确认原任务已中断且队列为空，本次未提交。")
});
taskNames.withdrawn=L("已撤回");
let sheetVersion=0,sheetBusy=false,sheetParent=null,questionResolve=null,liveTask=null,controlInfo=null;
let sendKind='queue',queueCount=0,observedFor='',observedAt=0,queuedFocus=null,studioDrag=null;
const studio=$('studio'),pad=$('studioBody'),foot=$('studioBar');
const findThread=(id=selected)=>threads.find(t=>t.id===id);
const modelName=v=>v?v.replace(/^gpt-/i,'').replace(/-/g,' ').replace(/\b[a-z]/g,c=>c.toUpperCase()):L("继承模型");
const effortName=v=>v==='xhigh'?'XHigh':v?v[0].toUpperCase()+v.slice(1):'';
const modelLabel=x=>x?.model?[modelName(x.model),effortName(x.effort)].filter(Boolean).join(' · '):L("继承模型");
const routeName=()=>routeLabel||'LAN';
function infoLine(label,val){
 const line=el('div','studioInfo');line.append(el('span','',label),el('b','',val));return line;
}
function cell(label,fn,detail='',id=''){
 const b=actionButton('',fn,'studioCell');if(id)b.id=id;
 b.append(el('strong','',label),el('small','',detail||'›'));return b;
}
function block(...items){const box=el('div','options');box.append(...items);return box}
function describe(s){return el('p','hint studioText',s)}
function studioMsg(t='',error=false){
 const n=$('studioNote');n.textContent=t;n.hidden=!t;n.classList.toggle('warn',error);
}
function buttons(...items){foot.replaceChildren(...items);foot.hidden=!items.length}
function openSheet(title,back=null){
 if(!session||posting||sheetBusy)return 0;
 forgetEditCheck();releaseQueueImages();
 sheetParent=back;const v=++sheetVersion;
 $('studioTitle').textContent=title;$('studioExtra').hidden=true;studioMsg();pad.replaceChildren();buttons();
 if(!studio.open)studio.showModal();
 pad.scrollTop=0;return v;
}
function commands(label,fn){const b=$('studioExtra');b.textContent=label;b.hidden=false;b.onclick=fn}
function sheetValid(n){return !!session&&n===sheetVersion&&studio.open}
function leaveSheet(back=false){
 if(sheetBusy)return;
 const parent=sheetParent;sheetParent=null;
 if(back&&parent){parent();return}
 forgetEditCheck();releaseQueueImages();
 ++sheetVersion;studio.close();pad.replaceChildren();buttons();studioMsg();$('studioExtra').onclick=null;
}
function answerAsk(decision){
 if($('studioAsk').open)$('studioAsk').close();
 const done=questionResolve;questionResolve=null;if(done)done(decision);
}
function askStudio(title,note,yes=L("确认")){
 if(questionResolve||!session)return Promise.resolve(false);
 $('askTitle').textContent=title;$('askLine').textContent=note;$('askYes').textContent=yes;
 $('studioAsk').showModal();$('askCancel').focus();
 return new Promise(resolve=>questionResolve=resolve);
}
$('askCancel').onclick=()=>answerAsk(false);$('askYes').onclick=()=>answerAsk(true);
$('studioAsk').oncancel=e=>{e.preventDefault();answerAsk(false)};
function studioBack(){
 if($('studioAsk').open){answerAsk(false);return 'handled'}
 if(studio.open){if(sheetBusy)return 'busy';leaveSheet(true);return 'handled'}
 if($('largeEditor').open){foldLong();return 'handled'}
 return '';
}
$('studioBack').onclick=()=>studioBack();studio.oncancel=e=>{e.preventDefault();studioBack()};
function forgetStudio(){
 answerAsk(false);sheetBusy=false;leaveSheet();resetControls();resetComposer135();
 for(const id of ['askTitle','askLine','editorTo','destDetails','reviewMode'])$(id).textContent='';
}
function resetControls(){
 controlInfo=liveTask=null;observedFor='';observedAt=queueCount=0;sendKind='queue';queuedFocus=null;
 $('queueN').hidden=$('activeLine').hidden=$('sendMode').hidden=true;
 $('modelMenu').textContent=L("继承模型");$('fastToggle').classList.remove('fastOn');
}
function paintControls(){
 const c=controlInfo?.current;
 $('modelMenu').textContent=modelLabel(c)+' ▾';
 $('fastToggle').classList.toggle('fastOn',!!c?.verified&&!!c.speed&&c.speed!=='default');
 $('fastToggle').title=c?.verified?L("最近核验 · ")+speedLabel(c.speed):L("查看生成速度");
 $('route').textContent=routeName();paintQueueLink();
 $('activeLine').hidden=!liveTask||(!controlInfo?.live&&!!queueCount);$('stopLive').hidden=!controlInfo?.live||!liveTask;
 $('sendMode').hidden=!liveTask;
 $('sendMode').textContent=({queue:L("排队"),steer:L("追加"),replace:L("停止后发")})[sendKind]+' ▾';
 if(liveTask){
  $('body').placeholder=L("补充任务要求…");
  $('liveDetail').textContent=controlInfo?.live?L("查看任务进展 ›"):L("Windows 正在执行 · 消息将排队 ›");
 }else $('body').placeholder=L("给 Windows 上的 Codex 发消息…");
 tickTask();
}
function tickTask(){
 if(!session||document.hidden||!liveTask||offline)return;
 const needs=findThread()?.task==='attention';
 if(findThread()?.questionCount){$('mode').textContent=L("待你回答");return}
 $('mode').textContent=needs?L("等待处理"):L("执行中")+(liveTask.started?' '+shortTime(Date.now()/1000-liveTask.started):'');
}
function shortTime(v){v=Math.max(0,Math.floor(v));return [v>=3600?Math.floor(v/3600):null,Math.floor(v/60)%60,v%60].filter(x=>x!==null).map(x=>String(x).padStart(2,'0')).join(':')}
setInterval(tickTask,1000);
function updateControls(data){
 const tail=data.turns.at(-1),before=liveTask?.id;
 liveTask=tail&&!tail.ended&&['interrupted','inProgress'].includes(tail.state)?tail:null;
 if(before!==liveTask?.id){if(sendKind!=='queue'){forceReview.add(selected);alertText(L("当前任务已变化，已恢复为排队发送。请重新核对。"))}sendKind='queue';if(controlInfo)controlInfo.live=false}
 queueCount=data.queue.length+(data.queueMore?'+':'');
 if(!data.queue.length)queueCount=0;
 paintControls();
 const tid=selected,g=epoch,key=tid+'|'+(liveTask?.id||'idle');
 if(observedFor===key&&Date.now()-observedAt<90000)return;
 observedFor=key;observedAt=Date.now();
 api('control',{id:tid}).then(reply=>{
  if(g!==epoch||observedFor!==key||tid!==selected)return;
  controlInfo=reply;controlInfo.live=!!(reply.live&&reply.turn===liveTask?.id);paintControls();
 }).catch(()=>{if(g===epoch&&tid===selected&&controlInfo)controlInfo.live=false});
}
function togglePin(){
 if(!storage||!selected)return;
 const pins=new Set(storage.pins||[]);
 if(pins.has(selected))pins.delete(selected);else pins.add(selected);
 storage.pins=[...pins];writeLocal();paintList();leaveSheet();
}
function menuPage(){
 if(!selected)return showPrefs();
 if(!openSheet(L("对话操作")))return;
 const action=fn=>()=>{leaveSheet();fn()};
 pad.append(describe(findThread()?.title),block(
  cell(L("任务记录"),action(()=>showTasks(selected)),'','menuTasks'),
  cell(L("对话问答"),action(questionIndex),pendingQuestion()?L("有待回答的问题  ›"):L("查看历史  ›"),'menuQuestions'),
  cell(L("消息队列"),()=>queuePage(menuPage),String(queueCount)+'  ›','menuQueue'),
  cell(L("模型与推理设置"),()=>modelPage(menuPage),modelLabel(controlInfo?.current)+'  ›','menuModels')),
  block(cell(storage?.pins?.includes(selected)?L("取消置顶"):L("置顶对话"),togglePin),
   cell(L("重命名"),action(()=>nameDialog(selected,false)),'','menuRename'),
   cell(L("从最近回复分支"),action(()=>nameDialog(selected,true))),
   cell(L("复制对话名称"),copyName),cell(L("对话详情"),()=>detailPage(menuPage))),
  block(cell(L("线路与连接"),()=>connectionPage(menuPage),routeName()+'  ›'),
   cell(L("立即锁定"),action(()=>lock())),cell(L("应用设置"),action(showPrefs),'','menuPrefs')));
}
async function copyName(){
 if(!selected)return;
 let text;
 try{await navigator.clipboard.writeText(findThread().title);text=L("已复制对话名称")}catch{text=L("未能复制，请重试")}
 if(studio.open)studioMsg(text);else{note(text);setTimeout(()=>{if($('delivery').textContent===text)note()},1900)}
}
function detailPage(back=null){
 const thread=findThread();if(!thread)return showPrefs();
 if(!openSheet(L("对话详情"),back))return;
 pad.append(el('h3','',L("当前对话")),block(infoLine(L("名称"),thread.title),infoLine(L("项目"),thread.folder),
  infoLine(L("编号"),thread.id),cell(L("复制对话名称"),copyName)),block(cell(L("任务记录"),()=>{leaveSheet();showTasks(selected)}),
  cell(L("消息队列"),()=>queuePage(()=>detailPage(back)),String(queueCount)+'  ›'),cell(L("对话操作"),menuPage)));
}
function connectionPage(back=null){
 if(!openSheet(L("线路与连接"),back))return;
 pad.append(block(infoLine(L("当前线路"),routeName()),
  infoLine(L("状态"),offline?L("同步中断"):L("已连接")),infoLine(L("最近同步"),stampText(syncTime/1000)||L("待核对"))),
  block(cell(L("重新同步"),()=>{leaveSheet();void checkSelection();void sync()}),
   ...(modern?[cell(L("切换线路"),()=>{leaveSheet();$('changeRoutes').click()})]:[]),
   cell(L("连接与安全设置"),()=>{leaveSheet();showPrefs()})));
}
$('chatOptions').onclick=menuPage;
$('title').onclick=()=>detailPage();holdAction($('title'),copyName);
$('route').onclick=()=>connectionPage();
holdAction($('findHere'),()=>openSearch(false));
for(const id of ['title','mode','route','queueN'])$(id).onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();$(id).click()}};
$('queueN').onclick=$('pending').onclick=()=>queuePage();
$('liveDetail').onclick=()=>showTasks(selected);
$('sendMode').onclick=()=>sendModes();
$('modelMenu').onclick=()=>modelPage();
$('fastToggle').onclick=()=>modelPage(null,true);
$('stopLive').onclick=()=>stopCurrent();
function sendModes(){
 if(!liveTask||!openSheet(L("发送方式")))return;
 const ready=!!controlInfo?.live;
 for(const [val,title,sub] of [['queue',L("排队发送"),L("等前序任务结束")],['steer',L("立即追加"),L("仅补充当前任务 · 文字")],['replace',L("停止后发送"),L("确认停止且队列为空后提交")]]){
  const b=cell((sendKind===val?'✓  ':'')+title,()=>{sendKind=val;paintControls();leaveSheet()},sub);
  b.disabled=val!=='queue'&&(!ready||val==='steer'&&attachments.get(selected)?.length||val==='replace'&&queueCount!==0);pad.append(b);
 }
 pad.append(describe(ready?L("本次选择只影响这一条消息。"):errors.OTHER_OWNER));
}
async function stopCurrent(){
 const id=selected,turn=liveTask?.id;
 if(!controlInfo?.live||!turn||posting||!await askStudio(L("停止本轮任务？"),L("已修改的文件会保留。外部训练、下载或其他进程可能继续运行。排队的下一条可能开始执行。"),L("请求停止")))return;
 if(id!==selected||turn!==liveTask?.id)return;
 try{
  $('stopLive').disabled=true;await api('control/change',{id,turn,op:'stop',request:crypto.randomUUID()});
  if(id===selected){note(L("已请求停止，正在核对结果。"));await sync()}
 }catch(e){if(id===selected)alertText(explain(e))}
 finally{$('stopLive').disabled=false}
}
const speedLabel=v=>({default:L("标准"),priority:'Fast',ultrafast:'Ultrafast'})[v]||v||L("沿用原设置");
async function modelPage(back=null,fast=false,refresh=false){
 const n=openSheet(L("模型与推理设置"),back),id=selected;if(!n||!id)return;
 commands(L("刷新"),()=>modelPage(back,fast,true));
 studioMsg(L("正在获取这台 Windows 的可用模型…"));
 try{
  const result=await api('options',{id,refresh});if(!sheetValid(n)||selected!==id)return;
  const {models,current,busy}=result;
  if(!models?.length)throw Error('NO_MODELS');
  studioMsg(busy?errors.NOT_IDLE:'',busy);
  controlInfo={...controlInfo,current};paintControls();
  const model=el('select','wideChoice');model.id='chooseModel';model.setAttribute('aria-label',L("模型"));
  for(const m of models)model.add(new Option(m.name,m.id));
  model.value=(models.find(m=>m.id===current.model)||models.find(m=>m.default)||models[0]).id;
  const efforts=el('div','choiceSet'),speeds=el('div','choiceSet'),explanation=describe(''),save=actionButton(L("应用到此对话"),commit,'primary');save.id='saveModel';
  let effort,speed;
  function render(){
   const m=models.find(m=>m.id===model.value);
   if(!m.efforts.includes(effort))effort=m.efforts.includes(m.defaultEffort)?m.defaultEffort:m.efforts[0];
   const tiers=[{id:'default',name:L("标准")},...m.tiers];
   if(!tiers.some(t=>t.id===speed))speed='default';
   const pick=(label,selected,fn)=>{const b=actionButton(label,fn,selected?'selected':'');b.setAttribute('aria-pressed',String(selected));return b};
   efforts.replaceChildren(...m.efforts.map(v=>pick(effortName(v),v===effort,()=>{effort=v;render()})));
   speeds.replaceChildren(...tiers.map(t=>pick(t.name,t.id===speed,()=>{speed=t.id;render()})));
   save.disabled=!!busy||!effort||sheetBusy;
   explanation.textContent=(speed!=='default'?L("加速可能消耗更多额度。"):'')+(tiers.length<2?L("此模型未提供加速档位。"):'')+L("修改会影响 Windows 和手机在此对话中后续提交的任务。没有修改需求时直接返回。");
  }
  function reset(){
   const m=models.find(m=>m.id===model.value);
   effort=m.id===current.model?current.effort:m.defaultEffort;speed=m.id===current.model&&current.verified?current.speed:'default';render();
  }
  async function commit(){
   if(sheetBusy||!sheetValid(n)||id!==selected)return;
   const desired={id,model:model.value,effort,speed,expected:current,request:crypto.randomUUID()};
   if(!await askStudio(L("修改对话默认设置？"),findThread().title+'\n'+modelName(desired.model)+' · '+effort+' · '+speedLabel(speed)+L("\n后续任务都会使用此设置。"),L("应用并核验"))||!sheetValid(n)||id!==selected)return;
   sheetBusy=true;save.disabled=true;model.disabled=true;for(const b of pad.querySelectorAll('button'))b.disabled=true;studioMsg(L("正在写入并通过新连接回读…"));
   try{
    const res=await api('options/set',desired,90000);
    if(!sheetValid(n)||id!==selected)return;
    controlInfo={...controlInfo,current:res.current};observedAt=Date.now();paintControls();forceReview.add(id);
    sheetBusy=false;leaveSheet();note(L("已核验 · ")+modelLabel(res.current)+' · '+speedLabel(res.current.speed));
   }catch(e){if(sheetValid(n))studioMsg(explain(e),true)}
   finally{sheetBusy=false;save.disabled=false;model.disabled=false;if(sheetValid(n))render()}
  }
  model.onchange=reset;reset();
  if(fast&&models.find(m=>m.id===model.value).tiers.some(x=>x.id==='priority')){speed=current.verified&&current.speed==='priority'?'default':'priority';render()}
  pad.append(describe(findThread().title),block(infoLine(L("当前"),modelLabel(current)),infoLine(L("速度"),current.verified?speedLabel(current.speed)+' · '+stampText(current.verified)+L(" 核验"):L("由 Windows 决定"))),
    el('h3','',L("模型")),model,el('h3','',L("推理强度")),efforts,el('h3','',L("生成速度")),speeds,explanation);
  buttons(actionButton(L("保持原设置"),()=>leaveSheet(),'secondary'),save);
 }catch(e){if(sheetValid(n))studioMsg(explain(e),true)}
}

function dragHandle(container,node,handle,done,axis='y'){
 handle.style.touchAction='none';
 handle.onpointerdown=e=>{
  if(sheetBusy||e.button!==0||!node.parentNode)return;
  const id=e.pointerId,start=axis==='x'?e.clientX:e.clientY;
  handle.setPointerCapture(id);node.classList.add('dragging');let moved=false;
  handle.onpointermove=v=>{
   const coord=axis==='x'?v.clientX:v.clientY;
   if(v.pointerId!==id||(!moved&&Math.abs(coord-start)<7))return;
   moved=true;
   const other=[...container.children].find(x=>{const r=x.getBoundingClientRect();return x!==node&&(axis==='x'?coord>=r.left&&coord<=r.right:coord>=r.top&&coord<=r.bottom)});
   if(other){
    const below=!!(node.compareDocumentPosition(other)&Node.DOCUMENT_POSITION_FOLLOWING);
    container.insertBefore(node,below?other.nextSibling:other);
    try{handle.setPointerCapture(id)}catch{}
   }
   const viewport=axis==='x'?container:pad,r=viewport.getBoundingClientRect();
   if(axis==='y'){if(coord<r.top+42)viewport.scrollTop-=17;else if(coord>r.bottom-42)viewport.scrollTop+=17}
   else{if(coord<r.left+30)viewport.scrollLeft-=18;else if(coord>r.right-30)viewport.scrollLeft+=18}
  };
  handle.onpointerup=handle.onpointercancel=()=>{
   node.classList.remove('dragging');handle.onpointermove=handle.onpointerup=handle.onpointercancel=null;
   if(moved)done();
  };
 };
}
async function queuePage(back=null,flash=''){
 const id=selected,n=openSheet(L("消息队列"),back);
 if(!id||!n)return;
 const again=msg=>queuePage(back,msg);
 commands(pendingEdit(id)?L("核对修改"):L("刷新"),()=>again());studioMsg(L("正在读取 Windows 队列…"));
 try{
  const {q:{items,revision:version},outcome}=await readQueue(id,n);
  if(!sheetValid(n)||id!==selected)return;
  commands(L("刷新"),()=>again());
  if(outcome)studioMsg(outcome[0],outcome[1]);else studioMsg(flash);
  const title=findThread().title;
  pad.append(describe(title+' · '+items.length+L(" 条")));
  if(!items.length){pad.append(el('div','empty',L("当前没有排队的消息")));return}
  const list=el('div','queueList');pad.append(list);
  let start=items.map(x=>x.id),order=[...items];
  const dirty=()=>order.some((x,i)=>x.id!==start[i]);
  async function change(op,extra,success){
   if(sheetBusy||id!==selected||!sheetValid(n))return;
   sheetBusy=true;studioMsg(L("正在核对原生队列…"));
   const request=crypto.randomUUID();
   try{
    await api('queue/change',{id,request,revision:version,op,...extra},60000);
    if(!sheetValid(n)||selected!==id)return;
    sheetBusy=false;void sync();await again(success);
   }catch(e){if(sheetValid(n))studioMsg(explain(e),true)}
   finally{sheetBusy=false}
  }
  function editor(row){
   if(sheetBusy||dirty()||!row.editable)return;
   releaseQueueImages();
   const old=pad.scrollTop;pad.replaceChildren();$('studioExtra').hidden=true;studioMsg();
   const text=el('textarea','queueText');text.id='editQueueText';text.maxLength=16000;text.value=row.text;
   const count=describe('');const label=()=>count.textContent=text.value.length+' / 16,000';
   text.oninput=label;label();
   pad.append(describe(title+L(" · 编辑排队指令")),text,count);
   if(row.attachments.length)pad.append(queueAttachments(row,version,id));
   if(row.attachments.length||row.other)pad.append(describe(L("仅修改文字，保留原有附件及其顺序。")));
   const cancel=()=>{
    if(sheetBusy)return;
    if(pendingEdit(id)||text.readOnly){void again();return}
      sheetParent=back;
      pad.replaceChildren(describe(title+' · '+items.length+L(" 条")),list);
      draw();pad.scrollTop=old;
      commands(L("刷新"),()=>again());studioMsg();
     };
   sheetParent=cancel;
   buttons(actionButton(L("放弃编辑"),cancel,'secondary'),actionButton(L("保存修改"),async()=>{
    if(sheetBusy||text.readOnly)return;
    if(text.value===row.text){cancel();return}
    await saveQueueEdit(id,n,row,version,text,again);
   },'primary'));
   text.focus();
  }
  function shift(i,j){
   if(sheetBusy||i===j)return;
   order.splice(j,0,...order.splice(i,1));draw();
  }
  function draw(){
   releaseQueueImages();
   list.replaceChildren();const unsaved=dirty();
   order.forEach((row,i)=>{
    const card=el('article','queueCard');card.dataset.qid=row.id;
    const head=el('div','queueHead'),grip=el('button','grip','☰');grip.setAttribute('aria-label',L("拖动排序"));
    const label=row.origin==='bridge'?'Bridge':'Windows';
    head.append(grip,el('strong','',L("第 ")+(i+1)+L(" 位")),el('small','',label));
    const text=el('p','queuePrompt',row.text||L("附件消息"));
    const actions=el('div','qActions');
    const opts=el('details','extras'),summary=el('summary','',L("更多"));
    const edit=actionButton(L("编辑"),()=>editor(row));edit.disabled=!row.editable||unsaved;
    const withdraw=actionButton(L("撤回"),async()=>{
     if(sheetBusy||!await askStudio(L("撤回这条排队消息？"),title+'\n'+(row.text||L("附件消息")).slice(0,140)+L("\n不会终止已开始的任务。"),L("撤回")))return;
     await change('withdraw',{item:row.id},L("已从 Windows 队列撤回。"));
    },'text warn');withdraw.disabled=unsaved;
    actions.append(edit,withdraw);
    opts.append(summary,actionButton(L("复制到输入框"),async()=>{
     if(unsaved||id!==selected||!row.text)return;
     if(await insertDraft(row.text,true)){leaveSheet();stateLabel(L("已复制文字，原消息仍在排队"))}
    }));
    for(const [v,j] of [[L("上移"),i-1],[L("下移"),i+1],[L("移至队首"),0],[L("移至队尾"),order.length-1]]){
     if(j<0||j>=order.length||j===i)continue;
     opts.append(actionButton(v,()=>shift(i,j)));
    }
    card.append(head,text);
    if(row.attachments.length)card.append(queueAttachments(row,version,id));
    else if(row.other)card.append(describe(L("另含 ")+row.other+L(" 项原生输入")));
    if(!row.editable)card.append(describe(L("含特殊输入或超长内容，请在 Windows 编辑。")));
    card.append(actions,opts);list.append(card);
    dragHandle(list,card,grip,()=>{order=[...list.children].map(x=>items.find(t=>t.id===x.dataset.qid));draw()});
   });
   if(unsaved)buttons(actionButton(L("还原"),()=>{order=[...items];draw()},'secondary'),actionButton(L("保存顺序"),()=>change('reorder',{order:order.map(r=>r.id)},L("顺序已核验。")),'primary'));
   else buttons();
  }
  draw();
 }catch(e){if(editActive(id,n))queueError(id,e,flash)}
}
