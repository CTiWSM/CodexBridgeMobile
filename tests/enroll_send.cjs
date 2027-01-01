'use strict';
// Drive the real Mobile composer through an isolated Android WebView port or an HTTPS browser.
// Every network request, including a confirmed send, stays in the test harness.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'../web');
const id=n=>'30000000-0000-4000-8000-'+String(n).padStart(12,'0');
const first=id(1),next=id(2),oldText='原有草稿',newText='核对最近的进展';
function webview(){
 const request=window.fetch.bind(window),saved=new Map();
 window.fetch=()=>{throw Error('unexpected direct access')};
 window.addEventListener('DOMContentLoaded',()=>{
  const rpc=new MessageChannel(),local=new MessageChannel();
  rpc.port1.onmessage=async event=>{
   const q=JSON.parse(event.data);if(q.abort)return;
   const post=body=>rpc.port1.postMessage(JSON.stringify({id:q.id,...body}));
   try{
    const r=await request('/api/'+q.method,{method:'POST',body:q.body});
    post({last:true,text:JSON.stringify({code:r.status,data:await r.json()})});
   }catch{post({last:true,text:JSON.stringify({code:503,data:{error:'NETWORK'}})})}
  };
  local.port1.onmessage=event=>{
   const d=JSON.parse(event.data);
   let value={};
   if(d.op==='prefs')value={};
   if(d.op==='boxList')value={shares:[],days:7,cap:1000};
   const key=(d.op.startsWith('box')?'box':'draft')+d.scope;
   if(['save','boxSave'].includes(d.op))saved.set(key,JSON.parse(d.data));
   if(['load','boxLoad'].includes(d.op))value=saved.get(key)||{};
   local.port1.postMessage(JSON.stringify({ok:true,id:d.id,value:JSON.stringify(value)}));
  };
  window.postMessage('CBM.Transport.1',location.origin,[rpc.port2]);
  window.postMessage('BridgeMobile.Personal.1',location.origin,[local.port2]);
 });
}
async function run(browser,scenario,android=true){
 const tag=(android?'android':'web')+'-'+scenario;
 const origin=android?'https://appassets.androidplatform.net':'https://enrollment.invalid';
 const errors=[],sends=[],events=[];
 const page=await browser.newPage({locale:'zh-CN',viewport:{width:392,height:798},isMobile:true,hasTouch:true,serviceWorkers:'block',
    ...(android?{userAgent:'Mozilla/5.0 (Android) BridgeMobileNative/1.7.1 CBMLang/zh'}:{})});
 page.setDefaultTimeout(6300);
 page.on('pageerror',e=>errors.push(e.message));
 if(android)await page.addInitScript(webview);
 const startEmpty=scenario==='empty',creating=scenario==='create';
 let enrolled=false,ready=!['uncertain'].includes(scenario),hold=['slow','navigate'].includes(scenario),unblock,reads=0,fail=scenario==='outage';
 let delayList=false,releaseList,staleReturned=false,failRead=scenario==='retry',failedOnce=false;
 const staleList=new Promise(r=>releaseList=r);
 const gate=new Promise(r=>unblock=r);
 const row=i=>({id:id(i),title:'Demo '+i,project:'proj',folder:'Demo',task:'done',replyKey:''});
 const snapshot=(summary=false)=>{
  const threads=[...(startEmpty?[]:[row(1)]),...(enrolled?[row(2)]:[])];
  const version=enrolled?'2':'1';
  return summary?{version,threads:threads.map(({id,title,project,folder})=>({id,title,project,folder}))}:
    {scope:'a'.repeat(64),version,threads,route:'home',activity:version+String(ready)};
 };
 await page.route('**/*',async route=>{
  const r=route.request(),url=new URL(r.url());
  if(url.origin!==origin)return route.abort();
  if(!url.pathname.startsWith('/api/')){
   const file=path.resolve(root,url.pathname==='/'?'index.html':url.pathname.slice(1));
   return file.startsWith(root+path.sep)&&fs.existsSync(file)?route.fulfill({path:file}):route.abort();
  }
  const op=url.pathname.slice(5);
  const data=r.postDataJSON()||{};events.push(op);
  if(op==='list'&&delayList){
   const copy=snapshot();delayList=false;
   await staleList;staleReturned=true;
   return route.fulfill({json:copy});
  }
  if(op==='list'&&(fail||creating)&&enrolled)return route.fulfill({json:{error:'NETWORK'},status:503});
  if(op==='selection'||op==='create'){
   if(enrolled||(op==='selection'&&(data.ids?.[0]!==next||data.action!=='add')))errors.push('wrong registration');
   enrolled=true;
   return route.fulfill({json:{...snapshot(true),...(op==='create'?{created:next,named:true}:{})}});
  }
  if(op==='messages'){
   const fresh=data.id===next;
   if(fresh){
    reads++;
    if(hold)await gate;
    if(failRead){failedOnce=true;return route.fulfill({json:{error:'NETWORK'},status:503})}
   }
   const t=row(fresh?2:1);
   return route.fulfill({json:{activity:t,turns:[],queue:[],recent:[],pendingReview:fresh&&!ready,current:{verified:true,speed:'default'},activeSSH:true}});
  }
  if(op==='send')sends.push({id:data.id,text:data.text,mid:data.mid});
  const replies={identify:{mode:'paired'},login:{session:'demo'},logout:{ok:true},
   list:snapshot(),catalog:{...snapshot(true),catalog:[row(2)],projects:[{id:'proj',folder:'Demo',name:'Demo'}]},
   projects:{...snapshot(),projects:[{id:'proj',folder:'Demo',name:'Demo'}]},
   'read-receipt':{ok:true},control:{current:{},live:false},seen:{ok:true},
   'message-status':{stage:'absent',mid:data.mid},send:{stage:'queued',mid:data.mid}};
  if(!replies[op])errors.push('unexpected '+cmd);
  return route.fulfill({json:replies[op]||{}});
 });
 const click=sel=>page.locator(sel).first().click();
 const checkSelected=tid=>page.waitForFunction(t=>selected===t&&!loading&&!review&&!editing,tid);
 const status=()=>page.evaluate(()=>({selected:selected.slice(-1),editing,loading,review,main:$('send').disabled,long:$('longSend').disabled,
   open:[...document.querySelectorAll('dialog[open]')].map(x=>x.id),hint:$('alert').textContent.slice(0,60)}));
 const shot=async name=>{if(process.env.DUO)await page.screenshot({path:path.join(process.env.DUO,tag+'-'+name+'.png')})};
 try{
  await page.goto(origin+'/');await page.fill('#password','fixture');await click('#login');
  await page.waitForSelector('#drawer[open]');
  if(!startEmpty){
   await click('#list [data-tid]');await checkSelected(first);
   await page.fill('#body',oldText);await click('#threads');
  }
  if(scenario==='stale'){
   await page.waitForFunction(()=>!checking);
   delayList=true;
   const started=page.waitForRequest(r=>r.url().endsWith('/list'));
   await page.evaluate(()=>{void checkSelection()});await started;
  }
  await click('#addMenu');
  if(creating){
   await click('#newThread');await page.selectOption('#projects','proj');
   await page.fill('#threadTitle','Test 2');
  }else{await click('#addThread');await click('#results input')}
  await click('#catalogOK');
  await page.waitForFunction(()=>!$('catalogDialog').open);
  if(scenario==='outage'){
   await page.waitForFunction(()=>!editing);
   await checkSelected(next);fail=false;
  }
  await page.waitForFunction(t=>selected===t,next);
  if(scenario==='navigate'){
   await page.fill('#body',newText);
   assert(await page.isDisabled('#send'));
   await click('#threads');await click('#list [data-tid="'+first+'"]');
   await page.waitForFunction(t=>selected===t&&!loading,first);
   assert.equal(await page.inputValue('#body'),oldText);
   hold=false;unblock();await checkSelected(first);
   assert.equal(await page.inputValue('#body'),oldText);
   await click('#threads');await click('#list [data-tid="'+next+'"]');await checkSelected(next);
   assert.equal(await page.inputValue('#body'),newText);
  }
  if(scenario==='stale'){
   const applied=page.waitForFunction(()=>!checking);
   releaseList();await applied;
   assert(staleReturned);assert(await page.evaluate(t=>scopeAllowed(t),next));
  }
  if(scenario==='retry'||scenario==='uncertain'){
   await page.waitForFunction(()=>!loading&&review&&!editing);
   if(failRead)assert(failedOnce);
   await page.fill('#body',newText);
   await shot('blocked');
   assert(await page.isDisabled('#send'));
   await click('#expandDraft');
   assert(await page.isDisabled('#longSend'));
   assert.match(await page.innerText('#largeEditor .sendStatus'),failRead?/无法同步/:/待核实/);
   await click('#largeEditor .sendStatus button');await page.waitForFunction(()=>!loading);
   assert(await page.isDisabled('#longSend'));assert.equal(sends.length,0);
   ready=true;failRead=false;
   await click('#largeEditor .sendStatus button');await checkSelected(next);
   assert(await page.isEnabled('#longSend'));assert.equal(await page.inputValue('#longText'),newText);
   assert.equal(sends.length,0);await click('#foldEditor');
  }
  if(scenario==='missing'){
   await checkSelected(next);
   await page.fill('#body',newText);
   await page.evaluate(()=>{saveCurrent();storage.drafts[selected].files=[{name:'required.png',size:4}];fileGuard();compose()});
   await click('#expandDraft');await page.evaluate(()=>sync());
   assert(await page.isDisabled('#longSend'));assert.equal(sends.length,0);
   await click('#foldEditor');await click('#dropNeeded');assert(await page.isEnabled('#send'));
  }
  if(scenario==='slow'){
   await click('#expandDraft');await page.fill('#longText',newText);
   assert(await page.isDisabled('#longSend'));assert.equal(sends.length,0);
   await shot('waiting');
   ready=true;hold=false;unblock();
   await checkSelected(next);
   assert(await page.isEnabled('#longSend'));assert.equal(await page.inputValue('#longText'),newText);
   await shot('ready');
   await click('#longSend');
  }else{
   await checkSelected(next);
   await page.fill('#body',newText);assert(await page.isEnabled('#send'));
   await click('#send');
  }
  await page.waitForSelector('#confirm[open]');
  assert.equal(await page.innerText('#review'),newText);assert.equal(sends.length,0);
  if(scenario==='confirm'){
   ready=false;await page.evaluate(()=>sync());
   await click('#yes');await page.waitForFunction(()=>!$('confirm').open);
   assert.equal(sends.length,0);assert.equal(await page.inputValue('#body'),newText);
   assert(await page.isDisabled('#send'));ready=true;
   await click('footer .sendStatus button:visible,#verifySend:visible');await checkSelected(next);
   await click('#send');await page.waitForSelector('#confirm[open]');
  }
  await click('#yes');await page.waitForFunction(()=>!posting&&!$('body').value);
  assert.equal(sends.length,1);assert.deepEqual([sends[0].id,sends[0].text],[next,newText]);
  if(!startEmpty){
   await click('#threads');await click('#list [data-tid="'+first+'"]');await checkSelected(first);
   assert.equal(await page.inputValue('#body'),oldText);
  }
  assert.deepEqual(errors,[]);
  console.log('PASS',tag,'confirmed once, one submission, drafts checked');
 }catch(e){console.error('FAILED',tag,await status(),errors,events.slice(-14));throw e}
 finally{releaseList();unblock();await page.close()}
}
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CBM_CHROME});
 try{
  for(const s of ['normal','slow','outage','retry','stale','navigate','confirm','empty','create','missing','uncertain'])
   await run(browser,s);
  await run(browser,'slow',false);
  await run(browser,'retry',false);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
