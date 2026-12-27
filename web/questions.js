"use strict";
// Keep question answers out of chat drafts, send history, the normal queue and the outbox.
Object.assign(errors,{
 QUESTION_PENDING:L("发现异步问题，请先核对。普通输入不能作为弹窗答复。"),
 QUESTION_STALE:L("暂时无法确认问题状态。请刷新核对，不要重复提交。"),
 QUESTION_EXPIRED:L("原任务已结束或已切换，不能再回答这一轮。"),
 QUESTION_CHANGED:L("问题内容或回答状态已变化。请重新核对。"),
 QUESTION_ROUTE:L("当前连接不能直接回答这组问题。请使用 Windows 原弹窗。"),
 QUESTION_WINDOW:L("找不到完全匹配的问答控件。未点发送，请在 Windows 查看原问题。"),
 QUESTION_FOCUS:L("请先让 Windows 上的 ChatGPT 停留在这个对话的原弹窗，再点一次确认。未发送。"),
 QUESTION_CONFLICT:L("电脑上已有不同的选择或文字，已保留电脑输入。请核对后再回答。"),
 QUESTION_CHECK:L("提交结果待核实。请刷新查看原问题，避免在手机或电脑重复回答。")
});
const questionUI={
 thread:'',turn:'',busy:false,checking:false,seq:0,timer:0,route:'',signature:'',
 selected:new Map(),uncertain:new Set(),notice:'',view:null
};
const questionLabels={pending:L("待你回答"),answered:L("已回答"),checking:L("待核实"),stale:L("待同步"),ended:L("本轮已结束")};
const questionPopup=$('questionPanel');
const qOpen=q=>q&&['pending','checking','stale'].includes(q.state);
const qLive=()=>turns.flatMap(t=>t.questions||[]).filter(qOpen);
function questionNote(message='',warn=false){
 const text=$('questionNote');text.textContent=message;text.classList.toggle('warn',warn);text.hidden=!message;
}
function questionRow(){return threads.find(t=>t.id===selected)}
function pendingQuestion(){
 return !!questionRow()?.questionCount||qLive().length>0;
}
function questionBadge(){
 const anchor=$('questionBar'),rows=qLive(),r=questionRow();
 const count=Math.max(r?.questionCount||0,rows.length);
 anchor.hidden=!count||!selected||!session;
 if(!anchor.hidden){
  const checking=rows.length&&rows.every(v=>v.state==='checking'||questionUI.uncertain.has(v.key));
  $('questionBadgeText').textContent=checking?L("答复待核实"):count>1?count+L(" 组问题待回答"):L("有问题待回答");
  $('questionBarHint').textContent=checking?L("查看回执 ›"):L("普通消息会排队 · 查看 ›");
 }
}
function clearQuestionUI(){
 if(questionPopup.open&&$('studioAsk').open){answerAsk(false);$('askLine').textContent=''}
 const q=questionUI;q.seq++;clearTimeout(q.timer);q.view=null;q.signature=q.route=q.thread=q.turn=q.notice='';
 q.busy=q.checking=false;q.selected.clear();q.uncertain.clear();
 $('questionBar').hidden=true;questionPopup.close();$('questionFields').replaceChildren();$('questionSubject').textContent='';
 $('questionMore').hidden=true;$('questionListTitle').textContent='';questionNote();
}
function closeQuestions(){
 const q=questionUI;if(q.busy)return;
 ++q.seq;clearTimeout(q.timer);q.thread=q.turn=q.signature=q.route='';q.view=null;q.checking=false;
 questionPopup.close();$('questionFields').replaceChildren();$('questionSubject').textContent='';
 if(session&&selected&&!document.hidden)void sync();
}
function questionBack(){
 if(!questionPopup.open)return '';
 if($('studioAsk').open)return studioBack();
 if(questionUI.busy)return 'busy';
 closeQuestions();return 'handled';
}
questionPopup.oncancel=e=>{e.preventDefault();questionBack()};
$('questionBack').onclick=closeQuestions;
$('questionRetry').onclick=()=>questionUI.turn?refreshQuestions(true):questionIndex();
$('questionMore').onclick=()=>refreshQuestions(true,true);
$('questionBar').onclick=()=>openFirstQuestion();
function openFirstQuestion(){
 const q=qLive().at(-1);
 const target=q?.turn||turns.at(-1)?.id;
 if(target&&questionRow()?.questionCount&&!q&&historyReading){goLatest();questionUI.notice=selected;return}
 if(target)void openQuestions(target);else questionIndex();
}
function jumpToQuestionNotice(id){
 if(id)questionUI.notice=id;
}
function afterQuestionSync(){
 questionBadge();
 if(questionUI.notice===selected&&selected&&!posting&&!document.hidden&&!document.querySelector('dialog[open]')){
  questionUI.notice='';
  if(qLive().length||questionRow()?.questionCount)openFirstQuestion();
 }
}
function questionSummaryCard(q){
 const card=el('button','questionPreview');card.type='button';card.dataset.turn=q.turn;
 const top=el('span','questionLine');
 top.append(el('b','',questionLabels[q.state]||L("提问")),el('small','',q.created?stampText(q.created/1000):''));
 card.append(top,el('span','questionExcerpt',q.fields[0]?.title||L("查看问题")));
 const foot=q.state==='answered'?L("查看回答"):q.state==='pending'?L("查看并回答"):L("查看详情");
 card.append(el('small','',q.fields.length+L(" 道问题 · ")+foot+' ›'));
 card.classList.toggle('openQuestion',qOpen(q));card.onclick=()=>openQuestions(q.turn);
 return card;
}
function appendQuestionCards(children,row){
 for(const q of row.questions||[])children.push(questionSummaryCard(q));
 if(row.questionWarning||row.questionMore&&row.questions?.length){
  const button=actionButton(row.questionWarning?L("问题记录待同步，点此核对"):L("查看这一轮更早的问题"),()=>openQuestions(row.id),'text');
  children.push(button);
 }
}
function startQuestionPanel(){
 if(!session||!selected||posting||sealedBusy||!scopeAllowed(selected)||questionUI.busy)return false;
 const q=questionUI;
 q.seq++;q.thread=selected;q.view=null;q.signature='';q.route='';q.checking=false;clearTimeout(q.timer);
 $('questionSubject').textContent=questionRow().title+' · '+selected.slice(-8);
 $('questionMore').hidden=true;$('questionFields').replaceChildren();questionNote();
 if(!questionPopup.open)questionPopup.showModal();
 $('questionScroll').scrollTop=0;return true;
}
function questionIndex(){
 if(!startQuestionPanel())return;
 questionUI.turn='';
 $('questionListTitle').textContent=L("历史问答");
 const list=$('questionFields');
 list.append(describe(L("显示当前已加载的任务。点一轮读取问题和答复，较早的任务可先在对话中加载。")));
 for(const row of [...turns].reverse()){
  const label=row.questions?.length?row.questions.length+L(" 组问题"):row.questionMore||row.questionWarning?L("读取问答"):L("没有提问");
  const b=cell(stampText(row.started||row.ended)||L("查看此轮"),()=>openQuestions(row.id),label+' ›');
  list.append(b);
 }
}
async function openQuestions(turn){
 if(!turn||!startQuestionPanel())return;
 questionUI.turn=turn;$('questionListTitle').textContent=L("对话提问");
 questionNote(L("正在核对 Windows 上的问题和回答…"));
 await refreshQuestions(true);
}
function qActive(seq){
 return questionPopup.open&&!!session&&selected===questionUI.thread&&scopeAllowed(selected)&&questionUI.seq===seq;
}
function answerMap(group){
 const q=questionUI;
 const key=group.key+'|'+group.revision;
 if(!q.selected.has(key)){
  if(q.selected.size>=48)q.selected.delete(q.selected.keys().next().value);
  q.selected.set(key,new Map());
 }
 return q.selected.get(key);
}
function answerFields(group,field,container,refresh){
 const name=group.key+'-'+field.index,answers=answerMap(group);
 const groupBox=el('fieldset','answerChoices');
 groupBox.append(el('legend','',field.title));
 if(field.answer!=null){
  groupBox.append(el('div','givenAnswer',L("已答 · ")+field.answer));container.append(groupBox);return;
 }
 if(!qOpen(group)||group.state==='checking'||questionUI.uncertain.has(group.key)){
  for(const opt of field.options)groupBox.append(el('div','oldChoice',opt));
  groupBox.append(describe(group.state==='ended'?L("任务已结束，没有查到与此题匹配的答复。"):L("正在核对原问题，暂不允许重复提交。")));
  container.append(groupBox);return;
 }
 const prev=answers.get(field.index);
 let custom;
 for(const opt of field.options){
  const label=el('label','answerChoice'),radio=el('input');
  radio.type='radio';radio.name=name;radio.checked=prev?.choice===opt;
  radio.onchange=()=>{answers.set(field.index,{choice:opt,value:opt});custom.value='';refresh()};
  label.append(radio,el('span','',opt));groupBox.append(label);
 }
 custom=el('textarea','otherAnswer');custom.rows=2;custom.maxLength=questionUI.route==='window'?1000:4000;custom.autocomplete='off';
 custom.placeholder=field.options.length?L("其他回答，可直接输入"):L("请输入你的回答");
 custom.setAttribute('aria-label',L("第 ")+(field.index+1)+L(" 题自定义回答"));
 custom.value=prev&&!prev.choice?prev.value:'';
 custom.oninput=()=>{
  for(const node of groupBox.querySelectorAll('input'))node.checked=false;
  answers.set(field.index,{value:custom.value});refresh();
 };
 groupBox.append(custom);container.append(groupBox);
}
function answerPayload(group){
 const values=answerMap(group);
 return group.fields.filter(f=>f.answer==null).map(f=>({index:f.index,value:values.get(f.index)?.value||''}));
}
function questionForm(group,view){
 const card=el('article','qCard'),title=el('div','questionLine');
 const uncertain=questionUI.uncertain.has(group.key);
 title.append(el('b','',uncertain&&group.state!=='answered'?L("待核实"):questionLabels[group.state]),
   el('small','',group.created?stampText(group.created/1000):''));
 card.append(title);
 const restore=()=>{if(document.activeElement?.tagName==='TEXTAREA')document.activeElement.blur()};
 const go=actionButton(L("确认回答"),()=>{restore();void submitAnswer(group,view)},'primary');
 const copy=actionButton(L("复制所选回答"),async()=>{
  try{
   const text=answerPayload(group).map(x=>x.value.trim()).filter(Boolean).join('\n');
   if(text)await navigator.clipboard.writeText(text);
   questionNote(L("已复制所选文字。尚未回答原弹窗，请在 Windows 核对。"));
  }catch{questionNote(L("无法复制，请手动选择。"),true)}
 });
 const available=group.state==='pending'&&!view.stale&&!uncertain&&['owner','window'].includes(view.route);
 const refresh=()=>{
  const values=answerPayload(group);
  const bad=view.route==='window'&&values.some(v=>/[\n\r]/.test(v.value)||v.value.length>1000);
  go.disabled=!available||questionUI.busy||!values.length||bad||values.some(v=>!v.value.trim()||v.value.length>4000);
  copy.disabled=!values.some(v=>v.value.trim());
 };
 for(const field of group.fields)answerFields(group,field,card,refresh);
 if(qOpen(group)&&group.state!=='checking'&&!uncertain){
  const tip=view.stale?L("暂时无法核实当前状态。"):
   view.route==='owner'?L("回答会补充到当前任务中，不会另行排队。"):
   view.route==='window'?L("本机已授权直答。请让 Windows 保持在此对话的原弹窗。自定义回答限单行 1,000 字，提交不排队。"):
   L("Windows 正在处理这个问题。当前手机只能查看和复制，请在原弹窗作答。");
  card.append(describe(tip));
  if(available){if(view.route==='window')go.textContent=L("核对并提交原弹窗");card.append(go)}
  else card.append(copy);
  refresh();
 }
 if(['answered','ended'].includes(group.state))for(const k of questionUI.selected.keys())if(k.startsWith(group.key+'|'))questionUI.selected.delete(k);
 return card;
}
async function refreshQuestions(manual=false,history=false){
 const q=questionUI,seq=q.seq,id=q.thread,turn=q.turn;
 if(!qActive(seq)||q.checking||q.busy||!turn)return;
 clearTimeout(q.timer);q.checking=true;
 try{
  const view=await api('questions',{id,turn,history},42000);
  if(!qActive(seq)||view.turn!==turn)return;
  q.view=view;q.route=view.route;
  for(const g of view.groups)if(g.state==='answered')q.uncertain.delete(g.key);
  const sig=JSON.stringify([view.groups,view.route,view.stale,view.more,[...q.uncertain]]);
  if(sig!==q.signature){
   if($('studioAsk').open)answerAsk(false);
   const cards=view.groups.map(g=>questionForm(g,view));
   if(!cards.length)cards.push(describe(view.more?L("当前页还没有提问，可以继续读取本轮历史。"):L("本轮尚未发现异步问题。")));
   $('questionFields').replaceChildren(...cards);
   $('questionMore').hidden=!view.more;
   q.signature=sig;
  }
  if(view.stale)questionNote(errors.QUESTION_STALE,true);
  else if(view.groups.some(g=>g.state==='checking'||q.uncertain.has(g.key)))questionNote(L("已保留提交记录，正在核对 Windows 回执。请不要重复作答。"));
  else if(view.groups.length&&view.groups.every(g=>g.state==='answered'))questionNote(L("已找到与原问题匹配的答复。"));
  else if(!view.live)questionNote(L("本轮已结束。这里只能查看，不会另开任务。"));
  else if(manual||!$('questionNote').classList.contains('warn'))questionNote();
 }catch(e){
  if(qActive(seq)){
   q.view=null;q.signature='';questionNote(explain(e),true);
   for(const b of $('questionFields').querySelectorAll('button.primary'))b.disabled=true;
  }
 }finally{
  if(qActive(seq)){
   q.checking=false;
   if(!document.hidden&&(q.view?.live||!q.view||q.view?.stale))q.timer=setTimeout(()=>refreshQuestions(),q.view?5000:12000);
  }
 }
}
async function submitAnswer(group,view){
 const q=questionUI,seq=q.seq,id=q.thread;
 if(!qActive(seq)||q.busy||!q.view||q.uncertain.has(group.key)||view.turn!==q.turn||q.view.stale)return;
 const rows=answerPayload(group);
 if(!rows.length||rows.some(r=>!r.value.trim()))return;
 const text=rows.map(r=>(r.index+1)+'. '+group.fields[r.index].title+'\n→ '+r.value).join('\n\n');
 const signature=q.signature;
 const ok=await askStudio(L("确认回答原问题？"),questionRow().title+' · '+id.slice(-8)+'\n\n'+text,L("提交回答"));
 if(!ok||!qActive(seq)||q.busy||!q.view||signature!==q.signature)return;
 if(q.checking){q.seq++;q.checking=false;return submitAfterRefresh(group,view,rows,q.seq)}
 return submitAfterRefresh(group,view,rows,seq);
}
async function submitAfterRefresh(group,view,rows,seq){
 const q=questionUI,id=q.thread;
 q.busy=true;clearTimeout(q.timer);let attempted=false;
 for(const field of $('questionFields').querySelectorAll('button,input,textarea'))field.disabled=true;
 const request=crypto.randomUUID();
 try{
  questionNote(L("正在核实原任务，请稍候…"));
  const current=await api('questions',{id,turn:q.turn},32000);
  if(!qActive(seq))return;
  const fresh=current.groups.find(g=>g.key===group.key);
  if(!fresh||fresh.revision!==group.revision||fresh.state!=='pending'||current.route!==view.route||!current.live||current.stale)
   throw Error('QUESTION_CHANGED');
  attempted=true;q.uncertain.add(group.key);
  const result=await api('questions/answer',{id,turn:q.turn,key:group.key,revision:group.revision,
    request,route:view.route,answers:rows},50000);
  if(!qActive(seq))return;
  if(result.state==='not_sent')q.uncertain.delete(group.key);
  questionNote(result.state==='confirmed'?L("已核实原问题的回答。"):L("已提交，正在等待原问题的答复记录。"));
 }catch(e){
  if(qActive(seq)){
   const safe=['QUESTION_WINDOW','QUESTION_FOCUS','QUESTION_CONFLICT','QUESTION_CHANGED','QUESTION_EXPIRED','QUESTION_ROUTE','QUESTION_STALE','INVALID','DENIED','BUSY','RATE'].includes(e.message);
   if(!attempted||safe)q.uncertain.delete(group.key);
   questionNote(attempted&&!safe?errors.QUESTION_CHECK:explain(e),true);
  }
 }finally{
  if(qActive(seq)){q.busy=false;q.signature='';void refreshQuestions()}
 }
}
document.addEventListener('visibilitychange',()=>{
 clearTimeout(questionUI.timer);
 if(!document.hidden&&session&&questionPopup.open&&questionUI.turn)void refreshQuestions(true);
});
