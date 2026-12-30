'use strict';
// Private, synthetic UI only. All requests are intercepted in the isolated browser.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),{chromium}=require('playwright');
const origin='https://queue-test.invalid',root=path.resolve(__dirname,'../web');
async function run(){
 const browser=await chromium.launch({headless:true,executablePath:process.env.CBM_CHROME});
 try{
  const ctx=await browser.newContext({locale:"zh-CN",isMobile:true,hasTouch:true,viewport:{width:380,height:820},serviceWorkers:'block'});
  const p=await ctx.newPage(),errors=[],writes=[],reads=[],pictures=[];
  p.setDefaultTimeout(8500);p.on('pageerror',e=>errors.push(e.message));
  const id='fd7fc56c-5e52-4978-bb46-e7bf79dced75';
  const first='c2573bfe-1939-4538-853b-e3aad8712a89';
  let mode='ok',receipt=null,failReads=false,failPhotos=false,last=0,qr;
  const images={};
  function reset(){
   qr={revision:5,items:[{id:first,editable:true,text:'对照这两张图，检查标注是否一致。',attachments:[
    {name:'screenshot.png',size:512,preview:'red',thumb:images.red},
    {name:'screenshot.png',size:512,preview:'blue'},
    {name:'notes.txt',size:35}
   ],origin:'bridge',other:2}]};
   receipt=null;mode='ok';failReads=false;failPhotos=false;
  }
  await p.route('**/*',async r=>{
   const url=new URL(r.request().url());
   if(url.origin!==origin)return r.abort();
   if(!url.pathname.startsWith('/api/')){
    const file=path.resolve(root,url.pathname==='/'?'index.html':url.pathname.slice(1));
    return file.startsWith(root+path.sep)&&fs.existsSync(file)?r.fulfill({path:file}):r.abort();
   }
   const op=url.pathname.slice(5),data=r.request().postDataJSON();
   if(op==='queue'){
    reads.push(data);if(failReads)return r.abort('internetdisconnected');
    return r.fulfill({json:{...qr,...(data.editReceipt?{receipt:receipt||{state:'missing'}}:{})}});
   }
   if(op==='output'){
    pictures.push(data);
    if(failPhotos)return r.fulfill({status:409,json:{error:'QUEUE_CHANGED'}});
    assert.equal(data.queueItem,first);assert.ok(['view','thumb'].includes(data.mode));assert.equal(data.id,id);
    return r.fulfill({body:Buffer.from(images[data.attachment].split(',')[1],'base64'),contentType:'image/png'});
   }
   if(op==='queue/change'){
    writes.push(data);
    if(mode==='before')return r.abort('internetdisconnected');
    const target=qr.items[0];
    if(mode==='stale')return r.fulfill({status:409,json:{error:'QUEUE_CHANGED'}});
    target.text=data.text;qr.revision++;
    receipt={state:'confirmed',item:target.id};
    if(mode==='after'||mode==='relock'||mode==='moved'){
     if(mode==='relock')failReads=true;
     if(mode==='moved'){qr.items=[];receipt.state='left'}
     return r.abort('internetdisconnected');
    }
    return r.fulfill({json:{ok:true}});
   }
   if(!['identify','logout','seen','read-receipt'].includes(op))errors.push('unexpected '+op);
   return r.fulfill({json:{mode:'paired'}});
  });
  await p.goto(origin+'/');await p.waitForSelector('#password');
  Object.assign(images,await p.evaluate(()=>{
   const draw=color=>{
    const c=document.createElement('canvas');c.width=420;c.height=232;
    const g=c.getContext('2d');g.fillStyle='#e7ecef';g.fillRect(0,0,c.width,c.height);
    g.fillStyle=color;g.fillRect(0,0,c.width,40);g.fillRect(22,66,165,144);
    g.fillStyle='#adbdc7';for(let i=0;i<5;i++)g.fillRect(209,70+i*29,166-i%2*38,14);
    g.fillStyle='#fff';g.font='bold 24px sans-serif';g.fillText(color==='#bb4931'?'样图 A':'样图 B',24,29);
    return c.toDataURL('image/png');
   };
   return {red:draw('#bb4931'),blue:draw('#255d9b')};
  }));
  const pic=async name=>{if(process.env.CBM_TEST_OUTPUT)await p.screenshot({path:path.join(process.env.CBM_TEST_OUTPUT,'queue-'+name+'.png')})};
  const init=async()=>{
   reset();
   await p.evaluate(({id})=>{
    if(viewer.open)endView();if(studio.open)leaveSheet();
    $('gate').hidden=true;$('chat').hidden=false;sync=async()=>{};
    session='fixture';scope='c'.repeat(64);selected=id;storage=idleState();storageOK=true;ledger=newLedger();
    threads=[{id,title:'截图核对示例'}];queueCount=1;
   },{id});
   await p.evaluate(()=>queuePage());
  };
  const clickText=t=>p.getByRole('button',{name:t,exact:true}).first().tap();
  const edit=async val=>{await clickText('编辑');await p.fill('#editQueueText',val);last=writes.length};
  const save=async()=>{await clickText('保存修改');await p.waitForFunction(()=>!sheetBusy&&!$('studioNote').textContent.startsWith('正在'))};
  const note=()=>p.locator('#studioNote').textContent();
  await init();
  await p.waitForFunction(()=>document.querySelectorAll('.queueShot img').length===2&&[...document.querySelectorAll('.queueShot img')].every(i=>i.naturalWidth));
  assert.equal(pictures.length,1);assert.equal(pictures[0].mode,'thumb');
  assert.equal(await p.locator('.queueShot').count(),2);
  assert.equal(await p.locator('.queueAttachments .chip').count(),1);
  await pic('list');
  await edit('新说明，保留两张图片');
  await p.locator('.queueShot').first().tap();await p.waitForSelector('#viewPicture:not([hidden])');
  assert.equal(await p.locator('#viewIndex').innerText(),'1 / 2 张');
  assert.equal(await p.locator('#viewActions button').count(),0);
  assert.equal(await p.locator('#actualImage').isVisible(),false);
  const color=()=>p.evaluate(()=>{const c=document.createElement('canvas'),g=c.getContext('2d');g.drawImage(photo,0,0);return [...g.getImageData(5,5,1,1).data].slice(0,3)});
  assert.deepEqual(await color(),[187,73,49]);
  await p.locator('#viewPicture').tap();await p.locator('#viewPicture').tap();
  await p.waitForFunction(()=>zoom>1);
  await p.locator('#nextImage').tap();
  await p.waitForFunction(()=>!photo.hidden&&viewAt===1&&zoom===1);
  assert.deepEqual(await color(),[37,93,155]);await pic('zoom');
  assert.equal(await p.evaluate(()=>window.bridgeBack()),'handled');
  assert.equal(await p.inputValue('#editQueueText'),'新说明，保留两张图片');
  await pic('edit');
  failPhotos=true;
  await p.locator('.queueShot').first().tap();await p.waitForFunction(()=>!$('viewError').hidden&&$('viewError').textContent!== '正在读取…');
  await p.locator('#viewerClose').tap();assert.equal(await p.inputValue('#editQueueText'),'新说明，保留两张图片');
  mode='after';await save();
  assert.match(await note(),/确认 Windows/);assert.equal(writes.length-last,1);
  assert.equal(writes.at(-1).request,reads.findLast(r=>r.editReceipt)?.editReceipt);
  {
   await init();await edit('保存前断开');mode='before';await save();
   assert.match(await note(),/手动重试/);assert.equal(writes.length-last,1);
   assert.equal(await p.inputValue('#editQueueText'),'保存前断开');
   assert.equal(await p.locator('#editQueueText').isEditable(),true);
   mode='ok';await save();assert.equal(writes.length-last,2);
   await init();await edit('改动后回包丢失');mode='after';await save();
   assert.equal(writes.length-last,1);assert.match(await note(),/确认 Windows/);
   await init();await edit('已离开');mode='moved';await save();
   assert.equal(writes.length-last,1);assert.match(await note(),/离开/);
   await init();await edit('重新联网才核对');mode='relock';await save();
   assert.match(await note(),/待核对/);assert.equal(writes.length-last,1);
   await pic('pending');
   const raw=await p.evaluate(async()=>JSON.stringify((await boxCall('boxLoad')).queueEdits));
   assert(!raw.includes('重新联网才核对'));assert(raw.includes(first));
   failReads=false;await p.evaluate(()=>window.dispatchEvent(new Event('online')));
   await p.waitForFunction(()=>!sheetBusy&&!pendingEdit(selected)&&!document.getElementById('editQueueText'));
   assert.equal(writes.length-last,1);
   await init();await edit('重新登录才核对');mode='relock';await save();
   await p.evaluate(async()=>{leaveSheet();clearBoxSession();epoch++;session='second';await loadBox(epoch)});
   failReads=false;await p.evaluate(()=>queuePage());
   assert.equal(writes.length-last,1);assert.match(await note(),/确认 Windows/);
  }
  // Same-IP VPN recovery may not emit a browser online event.
  await init();await edit('网络恢复');mode='relock';await save();
  assert.ok(await p.locator('#editQueueText').evaluate(n=>n.readOnly));
  assert.equal(await p.getByRole('button',{name:'待核对',exact:true}).isDisabled(),true);
  failReads=false;
  await p.waitForFunction(()=>!sheetBusy&&!pendingEdit(selected)&&!$('editQueueText')&&$('studioNote').textContent.includes('确认 Windows'));
  assert.equal(writes.length-last,1);
  await init();await edit('本地的旧版本');mode='stale';await save();
  assert.match(await note(),/变化|改变|更新/);
  assert.equal(await p.inputValue('#editQueueText'),'本地的旧版本');
  assert.equal(writes.length-last,1);
  // A later edit by another client must be shown as a conflict.
  await init();await edit('在另一端又被改写');mode='relock';await save();
  qr.items[0].text='external';receipt.state='superseded';
  failReads=false;await clickText('核对修改');
  await p.waitForFunction(()=>!sheetBusy);
  assert.match(await note(),/本次修改已保存，随后消息又有变化/);
  assert.equal(writes.length-last,1);
  assert.equal(await p.inputValue('#editQueueText'),'在另一端又被改写');
  assert.deepEqual(errors,[]);
  console.log('OK thumbnails, zoom, gallery, back, image removal, before/after loss, queue exit, network return, new login and no replay');
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e.stack);process.exitCode=1});
