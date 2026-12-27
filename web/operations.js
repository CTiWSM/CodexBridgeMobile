"use strict";
Object.assign(errors,{
 NAME_CHANGED:L("Windows 上的名称已经改变，请核对新名称。"),NAME_CHECK:L("改名结果还未确认，请刷新列表核对。"),
 FORK_POINT:L("这条回复尚未完成或已不可用。"),FORK_CHECK:L("分支结果尚未核实，请先在 Windows 检查。不会重复创建。"),
 PAYLOAD:L("这条消息的文字或附件与原记录不一致，已阻止发送。"),LEGACY:L("这条旧消息无法安全确认，请先到原对话核对。"),
 BOX:L("未能加密保存，请检查本机可用空间或清理发件箱。本次未发送。"),BOX_FULL:L("发件箱空间不足。请先清理本机副本或调整上限。"),
 BOX_PENDING:L("此对话还有未核实的投递。请先在发件箱核对，避免重复发送。")
});
let actionBusy=false,actionItem=null,actionSeq=0,taskId='',taskReading=false;
const taskNames={withdrawn:L("已撤回"),running:L("执行中"),approval:L("等待 Windows 审批"),input:L("等待用户补充"),waiting:L("排队中"),busy:L("等待前序任务"),
 behind:L("排队中"),checking:L("核对回执"),activating:L("正在唤起"),slow:L("等待启动"),received:L("已收到"),open_error:L("唤起未成功"),
 uncertain:L("投递结果待核实"),offline:L("连接中断，待核对"),revoked:L("访问权限变更"),checked:L("已人工核对"),rejected:L("提交被拒绝"),
 submitting:L("正在提交"),done:L("已完成"),failed:L("执行失败"),stopped:L("已中断")};
const stampText=s=>s?new Date(s*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false}):'';
function durationText(s){
 s=Math.max(0,Math.floor(s));
 return (s>=3600?Math.floor(s/3600)+L(" 时 "):'')+(s>=60?Math.floor(s/60)%60+L(" 分 "):'')+s%60+L(" 秒");
}
function clearActions(){
 ++actionSeq;actionItem=null;taskId='';actionBusy=false;
 for(const key of ['taskRows','taskContext','actionTitle','actionContext','actionError'])$(key).replaceChildren();
 $('nextTitle').value='';
}
function holdAction(node,callback){
 let held=false,timer,x,y;
 const stop=()=>clearTimeout(timer);
 const show=()=>{
  if(!session||posting||!node.isConnected)return;
  held=true;stop();callback();
 };
 node.addEventListener('pointerdown',e=>{
  if(e.target.closest('a,img,pre,code,input')||e.target.closest('button')&&e.target.closest('button')!==node)return;
  held=false;x=e.clientX;y=e.clientY;stop();timer=setTimeout(show,580);
 });
 node.addEventListener('pointermove',e=>{if(Math.abs(e.clientX-x)+Math.abs(e.clientY-y)>14)stop()});
 for(const type of ['pointercancel','pointerup','pointerleave'])node.addEventListener(type,stop);
 node.addEventListener('contextmenu',e=>{
  if(e.target.closest('a,img,pre,code,input')||e.target.closest('button')&&e.target.closest('button')!==node)return;
  e.preventDefault();if(!held)show();
 });
 node.addEventListener('click',e=>{if(held){held=false;e.stopImmediatePropagation();e.preventDefault()}},true);
}
function rowActions(row){
 if(!scopeAllowed(row.id)||$('actions').open)return;
 $('actionTitle').textContent=row.title;
 $('rowTasks').onclick=()=>showTasks(row.id);
 $('rowRename').onclick=()=>nameDialog(row.id,false);
 $('rowFork').onclick=()=>nameDialog(row.id,true);
 $('actions').showModal();
}
function closeStack(){
 for(const name of ['actions','prefs','drawer','records','receive','outbox','nameSheet'])if($(name).open)$(name).close();
}
async function nameDialog(id,fork,row=null){
 const current=threads.find(t=>t.id===id);if(!current||posting||actionBusy)return;
 const ticket=++actionSeq;
 $('actions').close();$('nameSheet').showModal();
 $('actionHeading').textContent=fork?L("创建分支"):L("重命名对话");
 $('actionContext').textContent=current.title;
 $('actionError').textContent='';
 $('actionDesc').textContent=fork?L("保留截至这条回复的历史，和原对话共用项目文件。不会复制待办、草稿或启动任务。"):L("将同步修改 Windows 和所有已配对端的名称。");
 $('nextTitle').value=fork?current.title.slice(0,111)+L(" · 分支"):current.title;
 $('commitAction').textContent=fork?L("创建并进入"):L("保存名称");
 const item=actionItem={id,fork,expected:current.title,turn:null};
 $('commitAction').disabled=fork;
 if(fork){
  try{
   const point=row||await api('fork-point',{id});
   if(ticket!==actionSeq||!$('nameSheet').open)return;
   item.turn=point.id;
   $('actionContext').textContent=current.title+L(" · 截至 ")+(stampText(point.ended||point.started)||L("所选回复"));
   $('commitAction').disabled=false;
  }catch(e){if(ticket===actionSeq)$('actionError').textContent=explain(e)}
 }
}
$('commitAction').onclick=async()=>{
 if(actionBusy||!session||!actionItem)return;
 const {id,fork,expected,turn}=actionItem,title=$('nextTitle').value.trim(),gen=epoch;
 if(!title){$('actionError').textContent=L("请输入名称");return}
 if(fork&&!turn)return;
 actionBusy=true;$('actionError').textContent='';
 const sheet=$('nameSheet');
 for(const b of sheet.querySelectorAll('input,button'))b.disabled=true;
 try{
  let result;
  if(fork){
   const requestId=await forkTicket(id,turn,title);
   result=await api('fork',{id,title,turn,requestId},90000);
   closeStack();await applySelection(result,result.created);
   await finishFork(id,turn,title);
   if(!result.named)alertText(L("分支已创建，名称尚未确认。请在此分支的详情中重命名。"));
  }else{
   result=await api('rename',{id,title,expected});
   $('nameSheet').close();closePrefs();await applySelection(result);
  }
 }catch(e){
  if(gen!==epoch)return;
  $('actionError').textContent=explain(e);
  if(e.message==='NAME_CHANGED'){
   await checkSelection();const curr=threads.find(t=>t.id===id);
   if(curr&&actionItem){
    actionItem.expected=curr.title;$('actionContext').textContent=L("Windows 当前名称 · ")+curr.title;
    $('commitAction').textContent=L("确认覆盖");
   }
  }
 }finally{actionBusy=false;for(const b of sheet.querySelectorAll('input,button'))b.disabled=false}
};
$('renameEntry').onclick=()=>nameDialog(selected,false);
$('forkEntry').onclick=()=>nameDialog(selected,true);
$('taskHistory').onclick=()=>showTasks(selected);
$('taskReload').onclick=()=>readTasks(true);
$('mode').onclick=()=>{if(selected)showTasks(selected)};
function showTasks(id){
 if(!scopeAllowed(id)||posting)return;
 $('actions').close();taskId=id;
 $('taskRows').replaceChildren(el('p','hint',L("正在读取…")));$('records').showModal();void readTasks(true);
}
function actionButton(label,act,cls='text'){
 const b=el('button',cls,label);b.type='button';b.onclick=act;return b;
}
async function jumpTask(id,turn){
 try{
  const gen=epoch,data=await api('locate',{id,turn},55000);
  if(gen!==epoch||!$('records').open)return;
  closeStack();if(selected!==id)await selectThread(id,true);
  if(gen!==epoch||selected!==id)return;
  resetHistory();showHistory(data,false);$('whereAmI').textContent=L("已定位任务");
  const node=targetNode(turn,'');if(node)requestAnimationFrame(()=>moveTo(node));
 }catch(e){if(session)$('taskContext').textContent=explain(e)}
}
async function readTasks(force=false){
 if(!$('records').open||taskReading||document.hidden||!scopeAllowed(taskId))return;
 const id=taskId,g=epoch;taskReading=true;
 try{
  const data=await api('tasks',{id});
  if(!session||g!==epoch||taskId!==id||!$('records').open)return;
  const box=$('taskRows'),list=threads.find(t=>t.id===id);
  $('taskContext').textContent=list.title+(data.stale?L(" · 同步中断，显示上次状态"):L(" · 最近记录"));
  const detail=new Set([...box.querySelectorAll('details[open]')].map(n=>n.dataset.key));
  const cards=data.tasks.map((r,i)=>{
   const active=['running','input','approval'].includes(r.phase),key=r.turn||r.mid||r.queueKey;
   const pane=el('details','record');pane.dataset.key=key;pane.open=detail.has(key)||(force&&!i);
   const head=el('summary'),level=['failed','stopped','uncertain','approval','input','rejected'].includes(r.phase)?'warn':'';
   head.append(el('strong',level,taskNames[r.phase]||L("待核实")),el('small','',stampText(r.started||r.created)||(r.queue_pos?L("第 ")+r.queue_pos+L(" 位"):'')));
   const body=el('div','recordBody');
   const stat=(label,value)=>{if(value){const line=el('div','recordLine');line.append(el('span','',label),el('b','',value));body.append(line)}};
   stat(L("来源"),r.mid?'Bridge':L("Windows 对话"));
   if(r.files)stat(L("附件"),r.files+L(" 个 · 已校验"));
   if(r.received&&r.received<r.created)stat(L("开始上传"),stampText(r.received));
   stat(L("提交"),stampText(r.created));stat(L("进入队列"),stampText(r.accepted));
   if(r.queue_pos)stat(L("队列位置"),L("第 ")+r.queue_pos+L(" 位"));
   if(r.wakes)stat(L("唤起次数"),String(r.wakes));
   if(r.started&&r.created&&r.started>=r.created)stat(L("提交至开始"),durationText(r.started-r.created));
   stat(L("开始"),stampText(r.started));stat(L("结束"),stampText(r.ended));
   if(r.started&&(r.ended||active&&!data.stale))stat(active?L("已执行"):L("执行耗时"),durationText((r.ended||data.now)-r.started));
   if(['input','approval'].includes(r.phase))body.append(el('p','hint',L("请在 Windows 处理，手机不代为授权。")));
   if(r.turn)body.append(actionButton(L("定位原文"),()=>jumpTask(id,r.turn)));
   pane.append(head,body);return pane;
  });
  box.replaceChildren(...(cards.length?cards:[el('div','empty',L("暂无任务记录"))]));
 }catch(e){if(g===epoch)$('taskContext').textContent=L("同步中断，保留上次状态。")+explain(e)}
 finally{taskReading=false}
}
setInterval(()=>readTasks(),10000);
