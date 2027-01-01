// Render the actual UI with synthetic replies. The browser has no live service or account.
const {chromium}=require('playwright');
const path=require('path'),fs=require('fs'),assert=require('node:assert/strict');
const here=path.resolve(__dirname,'..'),web=path.join(here,'web');
const out=process.argv[2]||path.join(here,'docs','images');
const samples=[
 ['Prepare field notes','整理野外记录','field-notes'],
 ['Test the sensor import','测试传感器数据导入','weather-station'],
 ['Plan the next release','制定下个版本的计划','release'],
 ['Review the trail map','核对步道地图','field-notes'],
 ['Summarize the readings','汇总观测记录','weather-station']
];
async function run(browser,lang,native){
 const cn=lang==='zh';
 const ctx=await browser.newContext({viewport:{width:396,height:839},isMobile:true,hasTouch:true,deviceScaleFactor:2,
     locale:cn?'zh-CN':'en-US',colorScheme:'light',serviceWorkers:'block',
     ...(native?{userAgent:'Demo BridgeMobileNative/1.7.1 CBMLang/'+lang}:{})});
 const page=await ctx.newPage(),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 const site=native?'https://appassets.androidplatform.net':'https://bridge.example.invalid';
 const id='88888888-2222-4222-8222-';const threads=samples.map((row,i)=>({title:row[cn?1:0],id:id+String(27+i).padStart(12,'0'),
     folder:row[2],project:row[2],updated:1760440200-i*87000}));
 const messages=[{role:'user',text:cn?'请对比两份记录，列出发布前还需要确认的地方。':'Compare the two logs. What should I check before publishing?',
    attachments:[{name:'north.csv',size:18600},{name:'south.csv',size:21780}]},
   {role:'assistant',text:cn?'两份记录覆盖了同一天的 **24 个小时**。发布前有两项需要确认。\\n\\n| 站点 | 有效记录 | 缺失 |\\n|---|---:|---:|\\n| 北站 | 24 | 0 |\\n| 南站 | 23 | 1 |\\n\\n1. 核对南站 14:00 的原始读数。\\n2. 确认两个站点是否使用相同时区。':'The logs cover **24 hours**. Two checks remain before publication.\\n\\n| Station | Readings | Missing |\\n|---|---:|---:|\\n| North | 24 | 0 |\\n| South | 23 | 1 |\\n\\n1. Check the original 2 PM reading at South.\\n2. Confirm both stations used the same time zone.'}];
 for(const m of messages)m.text=m.text.replaceAll('\\n','\n');
 const fake={identify:{mode:'paired',biometric:'none'},login:{session:'demo-only'},list:{scope:'1'.repeat(64),route:'lan',label:cn?'工作室':'Studio',version:'sample',threads},
    messages:{turns:[{id:'turn-one',state:'completed',started:1760440200,ended:1760440260,messages}],recent:[],queue:[],pendingReview:false},
    catalog:{catalog:threads,threads,version:'sample',projects:[{id:'notes',name:'Field notes',folder:'Field notes'}]}};
 const image=fs.readFileSync(path.join(web,'icon192.png'));
 const outputs=[{kind:'image',ref:'b'.repeat(40),version:'synthetic',key:'a'.repeat(40),size:image.length,name:'example.png',refs:['example.png']}];
 fake.output={mime:'image/png',binary:image.toString('base64'),pixels:'192x192'};
 fake.control={live:false,current:{model:'sample',effort:'high'}};
 fake.options={models:[{id:'sample',name:'Example',efforts:['low','high'],tiers:[{id:'priority',name:'Fast'}]}],
   current:{model:'sample',effort:'high',speed:'default',verified:0},busy:false};
 // Two synthetic field readings deliberately share a filename and size.
 const shots=await page.evaluate(zh=>['#097363','#ac4625'].map((ink,i)=>{
  const canvas=document.createElement('canvas');canvas.width=440;canvas.height=300;
  const ctx=canvas.getContext('2d');
  ctx.fillStyle='#f8fafc';ctx.fillRect(0,0,440,300);
  ctx.fillStyle=ink;ctx.fillRect(0,0,440,68);ctx.fillStyle='white';ctx.font='bold 30px sans-serif';
  ctx.fillText(zh?['北站 · 06:00','南站 · 06:00'][i]:['North · 06:00','South · 06:00'][i],22,45);
  ctx.strokeStyle='#d9e0ea';ctx.lineWidth=2;
  for(let y=95;y<288;y+=44){ctx.beginPath();ctx.moveTo(20,y);ctx.lineTo(420,y);ctx.stroke()}
  ctx.strokeStyle=ink;ctx.lineWidth=7;ctx.beginPath();
  const series=i?[3,2,2,3,3,1,2,1,3,3]:[1,1,2,2,3,4,3,4,4,4];
  series.forEach((v,j)=>ctx.lineTo(24+43*j,285-v*44));ctx.stroke();
  return canvas.toDataURL('image/png');
 }),cn);
 fake.queue={items:[{id:'queued-one',text:cn?'比较这两张截图，标注南站首次缺测的时间。':'Compare the screenshots and flag the first missing reading at South Station.',
  editable:true,origin:'bridge',attachments:shots.map((thumb,i)=>({name:'capture.png',size:120000,preview:'plot-'+i,thumb}))}],revision:'1'};
 const queuedImage=key=>shots[key==='plot-1'?1:0].split(',')[1];
 fake.messages.turns.unshift({id:'turn-previous',state:'completed',started:1760440100,ended:1760440150,
   messages:[{role:'assistant',text:'![sample](example.png)',outputs}]});
 await page.route('**/*',async route=>{
    const u=new URL(route.request().url());
    if(u.origin!==site)return route.abort();
    if(u.pathname==='/api/output'){
     const attachment=route.request().postDataJSON()?.attachment;
     return route.fulfill({contentType:'image/png',body:attachment?Buffer.from(queuedImage(attachment),'base64'):image});
    }
    if(u.pathname.startsWith('/api/'))return route.fulfill({json:fake[u.pathname.slice(5)]||{ok:true}});
    const file=path.join(web,u.pathname==='/'?'index.html':u.pathname.slice(1));
    if(!file.startsWith(web+path.sep)||!fs.existsSync(file))return route.abort();
    return route.fulfill({path:file});
 });
 if(native)await page.addInitScript(data=>{
   document.addEventListener('DOMContentLoaded',()=>{
    window.demoOps=[];
    const files=new MessageChannel();
    files.port1.onmessage=ev=>{
     const job=JSON.parse(ev.data);
     window.demoOps.push(job.action);
     files.port1.postMessage(JSON.stringify({id:job.id,status:'downloaded',record:{
      name:'example.png',thread:job.thread,ref:job.ref,size:1024,token:'synthetic',at:1760440150000}}));
    };
    window.postMessage('BridgeMobile.Outputs.1',location.origin,[files.port2]);
    const prefs=new MessageChannel();
   prefs.port1.onmessage=ev=>{
    const m=JSON.parse(ev.data);
    window.demoOps.push(m.op);
    const value=m.op==='boxList'?JSON.stringify({bytes:0,days:7,cap:1000,shares:[]}):'{}';
    prefs.port1.postMessage(JSON.stringify({id:m.id,ok:true,value}));
   };
   window.postMessage('BridgeMobile.Personal.1',location.origin,[prefs.port2]);
   const pair=new MessageChannel();
    pair.port1.onmessage=ev=>{
     const msg=JSON.parse(ev.data);
     let response=data[msg.method]||{ok:true};
     if(msg.method==='output'){
      const key=JSON.parse(msg.body).attachment;
      const item=data.queue.items[0].attachments.find(f=>f.preview===key);
      if(item)response={binary:item.thumb.split(',')[1],mime:'image/png'};
     }
     pair.port1.postMessage(JSON.stringify({id:msg.id,last:true,text:JSON.stringify({code:200,data:response})}));
    };
    window.postMessage('CBM.Transport.1',location.origin,[pair.port2]);
   });
 },fake);
 page.setDefaultTimeout(9000);
 await page.goto(site+'/');await page.waitForSelector('#auth:not([hidden])');
 const snap=async label=>{
  await page.evaluate(()=>document.fonts.ready);
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
  assert.equal(overflow,false);
  if(!native)await page.screenshot({path:path.join(out,lang+'-'+label+'.png')});
 };
 await snap('login');
 await page.fill('#password','synthetic demo');await page.click('#login');await page.waitForSelector('#drawer[open]');await page.locator('#list button').first().click();await page.waitForSelector('.answer');
 assert((await page.locator('#title').textContent())===threads[0].title);
 assert((await page.locator('#mode').textContent()).includes(cn?'完成':'Done'));
 await snap('conversation');
 await page.locator('.outputShot').first().scrollIntoViewIfNeeded();
 await page.waitForSelector('.outputShot img');
 await page.locator('.outputShot').first().click();
 await page.waitForSelector('#viewPicture:not([hidden])');
 await page.click('#viewerClose');
 await page.click('#modelMenu');
 await page.waitForSelector('#chooseModel');
 await snap('model');
 await page.click('#studioBack');
 await page.click('#chatOptions');await page.click('#menuQueue');
 await page.waitForSelector('.queueCard');
 await page.waitForFunction(()=>[...document.querySelectorAll('.queueShot img')].filter(img=>img.naturalWidth).length===2);
 await page.getByRole('button',{name:cn?'编辑':'Edit',exact:true}).click();
 await snap('queued-edit');
 if(!cn)assert(!/[一-鿿]/.test(await page.locator('#studio').innerText()));
 await page.locator('#studio .queueShot').first().tap();await page.waitForSelector('#viewPicture:not([hidden])');
 await page.tap('#nextImage');await page.waitForFunction(()=>viewAt===1&&!photo.hidden);
 assert.equal(await page.evaluate(()=>window.bridgeBack()),'handled');
 assert.equal(await page.inputValue('#editQueueText'),fake.queue.items[0].text);
 await page.click('#studioBack');
 await page.click('#studioBack');await page.click('#studioBack');
 if(native){
  await page.locator('.outputCard .fileActions button').filter({hasText:cn?'保存原图':'Save'}).first().tap();
  await page.waitForSelector('#savedActions:not([hidden])');
  assert(await page.evaluate(()=>window.demoOps.includes('quick')));
  await page.locator('#savedActions button').first().tap();
  await page.waitForFunction(()=>window.demoOps.includes('savedOpen'));
 }
 await page.click('#threads');await snap('drawer');
 if(native){
  await page.click('#downloadsButton');await page.waitForSelector('.savedCard');
  assert.match(await page.locator('.savedCard').innerText(),/example\.png/);
  await page.locator('.savedCard button').last().tap();await page.waitForFunction(()=>!document.querySelector('.savedCard'));
  assert(await page.evaluate(()=>window.demoOps.includes('savedForget')));
  await page.click('#studioBack');
 }
 if(!cn){const ui=await page.locator('#drawer').innerText();assert(!/[一-鿿]/.test(ui.replace('中文','')),ui.match(/.*[一-鿿].*/g)?.join('; '))}
 await page.click('#addMenu');await page.click('#newThread');await page.waitForSelector('#projects option:nth-child(2)',{state:'attached'});
 await page.click('#catalogClose');await page.click('#close');
 await page.click('#plusFiles');await snap('attachments');
 await page.click('#prompts');await page.locator('.commandCard').first().tap();
 const prompt=await page.inputValue('#body');
 assert(prompt.includes(cn?'最多问 3 个':'up to three')&&prompt.includes(cn?'可以开始':'go ahead'));
 await page.fill('#body','');await page.click('#lock');await page.waitForSelector('#auth:not([hidden])');
 assert.deepEqual(errors,[]);
 console.log(lang,native?'Android channel':'browser','ok');
 await ctx.close();
}
(async()=>{
 fs.mkdirSync(out,{recursive:true});
 const b=await chromium.launch({headless:true,executablePath:process.env.CBM_CHROME||undefined});
 try{for(const lang of ['en','zh'])for(const native of [false,true])await run(b,lang,native)}
 finally{await b.close()}
})().catch(e=>{console.error(e.stack);process.exitCode=1});
