// Offline browser scenarios for the next desktop maintenance window. No real Bridge.
'use strict';
const {chromium}=require('playwright'),fs=require('node:fs'),path=require('node:path');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..','web');
const base='https://qa.invalid';
const tid='00000000-0000-4000-8000-100000000001';
const turn='00000000-0000-4000-8000-100000000002';
const field={index:0,title:'选择一种展示方式 <html>',options:['表格','列表']};
async function scenario(browser,mode){
 const ctx=await browser.newContext({locale:'zh-CN',viewport:{width:360,height:775},isMobile:true,hasTouch:true,serviceWorkers:'block'});
 try{
  const page=await ctx.newPage(),errors=[],writes=[],answers=[];page.setDefaultTimeout(12000);
  page.on('pageerror',e=>errors.push(e.message));
  let answered=false,live=true,source=mode==='desktop'?'desktop':'owner';
  await page.route('**/*',async route=>{
   const request=route.request(),url=new URL(request.url());
   if(url.origin!==base)return route.abort();
   if(!url.pathname.startsWith('/api/')){
    const f=path.resolve(root,url.pathname==='/'?'index.html':url.pathname.slice(1));
    if(!f.startsWith(root+path.sep)||!fs.existsSync(f))return route.abort();
    return route.fulfill({path:f});
   }
   const op=url.pathname.slice(5),q=request.postDataJSON();
   const group={key:'c'.repeat(32),turn,revision:'a'.repeat(64),created:Date.now()-30000,
    state:answered?'answered':(live?'pending':'ended'),fields:[{...field,...(answered?{answer:'列表'}:{})},{index:1,title:'补充说明',options:[],...(answered?{answer:'ok'}:{})}]};
   const row={id:tid,title:'Bridge · 对话问答',folder:'示例',task:'running',questionCount:answered||!live?0:1,
    questionEvent:answered||!live?'':'123',replyMs:0,replyKey:'',queued:false,problem:''};
   if(op==='questions/answer'){
    answers.push(q);
    if(mode==='lost')return route.abort();
    answered=true;
    return route.fulfill({json:{state:'accepted'}});
   }
   if(op==='send'||op==='control/change')writes.push(op);
   const data={
    identify:{mode:'paired'},login:{session:'synthetic-session'},
    list:{threads:[row],scope:'a'.repeat(64),route:'home',version:'1',activity:answered?'changed':'original'},
    messages:{turns:[{id:turn,state:live?'inProgress':'completed',started:Date.now()/1000-100,ended:live?null:Date.now()/1000,
      messages:[{role:'user',text:'模拟任务'}],questions:[group]}],queue:[],activity:row,recent:[],page:null},
    questions:{turn,groups:[group],live,route:source,stale:false,more:false},
    control:{turn,live:false,current:{}}
   };
   return route.fulfill({json:data[op]||{ok:true}});
  });
  const click=sel=>page.locator(sel).first().click();
  await page.addInitScript(()=>localStorage.setItem('bridge.language','zh'));await page.goto(base+'/');await page.fill('#password','synthetic');await click('#login');
  await page.waitForSelector('#drawer[open]');await click('#list [data-tid]');
  await page.waitForSelector('#questionBar:not([hidden])');
  await page.fill('#body','普通消息草稿');await click('#send');
  await page.waitForSelector('#reviewQuestion:not([hidden])');await click('#reviewQuestion');
  await page.waitForSelector('#questionPanel[open] .answerChoice');
  assert.equal(await page.locator('.answerChoices input:checked').count(),0);
  assert((await page.textContent('#questionFields')).includes('<html>'));
  assert.equal(await page.locator('#questionFields html').count(),0);
  await page.locator('.answerChoice').nth(1).click();
  await page.locator('.otherAnswer').nth(1).fill('ok');
  if(mode==='desktop'){
   assert.equal(await page.locator('#questionFields button.primary').count(),0);
   assert((await page.textContent('#questionFields')).includes('原弹窗'));
  }else if(mode==='ended'){
   live=false;await click('#questionRetry');await page.waitForSelector('.qCard .oldChoice');
   assert.equal(await page.locator('#questionFields button.primary').count(),0);
  }else if(mode==='external'){
   answered=true;await click('#questionRetry');await page.waitForSelector('.givenAnswer');
   assert.equal(await page.locator('#questionFields button.primary').count(),0);
  }else{
   await click('#questionFields .primary');await page.waitForSelector('#studioAsk[open]');await click('#askYes');
   if(mode==='lost'){
    await page.waitForFunction(()=>document.querySelector('.questionLine b')&&document.getElementById('questionFields').textContent.includes('待核实'));
    await click('#questionRetry');
   }else await page.waitForSelector('.givenAnswer');
   assert.equal(answers.length,1);
   assert.deepEqual(answers[0].answers,[{index:0,value:'列表'},{index:1,value:'ok'}]);
   assert.equal(answers[0].turn,turn);
  }
  await page.evaluate(()=>window.bridgeBack());
  assert.equal(await page.inputValue('#body'),'普通消息草稿');
  assert.equal(writes.length,0);
  assert.equal(answers.length,['owner','lost'].includes(mode)?1:0);
  await click('#lock');await page.waitForSelector('#gate:not([hidden])');
  assert.equal(await page.textContent('#questionFields'),'');
  assert.deepEqual(errors,[]);
 }finally{await ctx.close()}
}
(async()=>{
 const browser=await chromium.launch({headless:true,...(process.env.CBM_CHROME?{executablePath:process.env.CBM_CHROME}:{})});
 try{for(const mode of ['owner','desktop','external','ended','lost'])await scenario(browser,mode)}
 finally{await browser.close()}
})().catch(e=>{console.error(e.stack);process.exitCode=1});
