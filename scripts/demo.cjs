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
     ...(native?{userAgent:'Demo BridgeMobileNative/1.4 CBMLang/'+lang}:{})});
 const page=await ctx.newPage(),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 const site=native?'https://appassets.androidplatform.net':'https://bridge.example.invalid';
 const id='88888888-2222-4222-8222-';const threads=samples.map((row,i)=>({title:row[cn?1:0],id:id+String(27+i).padStart(12,'0'),
     folder:row[2],project:row[2],updated:1760440200-i*87000}));
 const messages=[{role:'user',text:cn?'请对比两份记录，列出发布前还需要确认的地方。':'Compare the two logs. What should I check before publishing?',
    attachments:[{name:'north.csv',size:18600},{name:'south.csv',size:21780}]},
   {role:'assistant',text:cn?'两份记录覆盖了同一天的 **24 个小时**。发布前有两项需要确认。\\n\\n| 站点 | 有效记录 | 缺失 |\\n|---|---:|---:|\\n| 北站 | 24 | 0 |\\n| 南站 | 23 | 1 |\\n\\n1. 核对南站 14:00 的原始读数。\\n2. 确认两个站点是否使用相同时区。':'The logs cover **24 hours**. Two checks remain before publication.\\n\\n| Station | Readings | Missing |\\n|---|---:|---:|\\n| North | 24 | 0 |\\n| South | 23 | 1 |\\n\\n1. Check the original 2 PM reading at South.\\n2. Confirm both stations used the same time zone.'}];
 for(const m of messages)m.text=m.text.replaceAll('\\n','\n');
 const fake={identify:{mode:'paired',biometric:'none'},login:{session:'demo-only'},list:{route:'lan',label:cn?'工作室':'Studio',version:'sample',threads},
    messages:{turns:[{id:'turn-one',state:'completed',started:1760440200,ended:1760440260,messages}],recent:[],queue:[],pendingReview:false},
    catalog:{catalog:threads,threads,version:'sample',projects:[{id:'notes',name:'Field notes',folder:'Field notes'}]}};
 await page.route('**/*',async route=>{
    const u=new URL(route.request().url());
    if(u.origin!==site)return route.abort();
    if(u.pathname.startsWith('/api/'))return route.fulfill({json:fake[u.pathname.slice(5)]||{ok:true}});
    const file=path.join(web,u.pathname==='/'?'index.html':u.pathname.slice(1));
    if(!file.startsWith(web+path.sep)||!fs.existsSync(file))return route.abort();
    return route.fulfill({path:file});
 });
 if(native)await page.addInitScript(data=>{
   document.addEventListener('DOMContentLoaded',()=>{
    const pair=new MessageChannel();
    pair.port1.onmessage=ev=>{
     const msg=JSON.parse(ev.data);
     pair.port1.postMessage(JSON.stringify({id:msg.id,last:true,text:JSON.stringify({code:200,data:data[msg.method]||{ok:true}})}));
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
 await page.fill('#password','synthetic demo');await page.click('#login');await page.waitForSelector('.answer');
 assert((await page.locator('#title').textContent())===threads[0].title);
 assert((await page.locator('#mode').textContent()).includes(cn?'完成':'Done'));
 await snap('conversation');
 await page.click('#threads');await snap('drawer');
 await page.click('#newThread');await page.waitForSelector('#projects option:nth-child(2)',{state:'attached'});
 await page.click('#catalogClose');await page.click('#close');
 await page.click('#plusFiles');await snap('attachments');
 await page.click('#closeFiles');await page.click('#lock');await page.waitForSelector('#auth:not([hidden])');
 assert.deepEqual(errors,[]);
 console.log(lang,native?'Android channel':'browser','ok');
 await ctx.close();
}
(async()=>{
 fs.mkdirSync(out,{recursive:true});
 const b=await chromium.launch({headless:true,executablePath:process.env.CBM_CHROME||undefined});
 try{for(const lang of ['en','zh'])for(const native of [false,true])await run(b,lang,native)}
 finally{await b.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
