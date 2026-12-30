'use strict';
const fs=require('fs'),path=require('path'),assert=require('assert/strict'),{chromium}=require('playwright');
const base='https://results.invalid',root=path.resolve(__dirname,'../web'),out=process.env.CBM_TEST_OUTPUT;
const sample=String.raw;
async function run(){
 const browser=await chromium.launch({headless:true,executablePath:process.env.CBM_CHROME});
 try{
  const p=await browser.newPage({locale:"zh-CN",isMobile:true,hasTouch:true,serviceWorkers:'block',viewport:{width:360,height:800}});
  const errors=[];p.on('pageerror',e=>errors.push(e.message));p.setDefaultTimeout(7000);
  await p.route('**/*',r=>{
    const url=new URL(r.request().url());if(url.origin!==base)return r.abort();
    if(url.pathname.startsWith('/api/'))return r.fulfill({json:{mode:'paired'}});
    const f=path.resolve(root,url.pathname==='/'?'index.html':url.pathname.slice(1));
    return f.startsWith(root+path.sep)&&fs.existsSync(f)?r.fulfill({path:f}):r.abort();
  });
  await p.goto(base+'/');await p.waitForSelector('#password');
  const input=[
   ['inline','A \\(a_1+b_2=\\frac{2}{3}\\) 与 B $x_i^2+y_j^2$。',2],
   ['aligned','\\[\n\\begin{aligned}\nF_1&=\\frac{2PR}{P+R}\\\\\nP&=\\frac{TP}{TP+FP}\n\\end{aligned}\n\\]',1],
   ['sum','$$\\sum_{i=1}^{n} x_i^2$$',1],
   ['code','行内代码 '+String.fromCharCode(96)+'$x_i$'+String.fromCharCode(96)+'。',0],
   ['money','USD $12 and $18.50. Escaped \\$25.',0],
   ['multiline','\\begin{align*}x&=1\\\\y&=2\\end{align*}',1],
   ['pipe','| 变量 | 值 |\n|--|--|\n| $P(A|B)$ | $\\frac{1}{2}$ |',2],
   ['fence','~~~math\n\\sqrt{a_i^2+b_i^2}\n~~~',1],
   ['nonMath','~~~py\nprint("$x_i$")\n~~~',0],
   ['bad','\\(\\unknownmacro{z}\\)',0],
   ['long','a'.repeat(70500)+'\n\\(x_1\\)',1],
   ['xss','<img src=x onerror=alert(1)> <script>bad</script> $x^2$',1]
  ];
  const report=await p.evaluate(rows=>{
   $('gate').hidden=true;$('chat').hidden=false;
   const list=[];
   for(const [name,text,expected] of rows){
    const node=markdown(text);if(list.length<5)$('messages').append(node);
    list.push([name,node.querySelectorAll('.katex').length,expected,node.querySelectorAll('script,img,[onerror]').length,node.textContent.includes('CBMFORMULA')]);
   }
   return list;
  },input);
  if(out)await p.screenshot({path:path.join(out,'math.png')});
  const bad=report.filter(r=>r[1]!==r[2]||r[3]||r[4]);
  console.log('Math probes:',report.length,'failed',bad);assert.deepEqual(bad,[]);
  // Message text belongs to the system selection UI, including on completed turns.
  {
   await p.evaluate(()=>{
    session='fixture';selected=crypto.randomUUID();threads=[{id:selected,title:'Fixture'}];
    render({turns:[{id:'answer-1',state:'completed',messages:[
     {role:'user',text:'提问文字'},{role:'assistant',text:'可以 **选中这部分** 并复制。'}
    ]}]},false,true);
   });
   const text=p.locator('#messages .answer strong');
   await text.selectText();
   await text.dispatchEvent('pointerdown',{pointerType:'touch',clientX:40,clientY:30});
   await p.waitForTimeout(700); // Past the 580 ms shortcut used by the conversation list.
   await text.dispatchEvent('pointerup',{pointerType:'touch'});
   assert.equal(await p.locator('#nameSheet').isVisible(),false);
   for(const part of ['.answer strong','.bubble']){
    assert.equal(await p.locator('#messages '+part).evaluate(node=>
     node.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true}))),true);
   }
   assert.equal(await p.evaluate(()=>String(getSelection())),'选中这部分');
   assert.equal(await p.locator('#nameSheet').isVisible(),false);
   await p.getByRole('button',{name:'从本条回复分支'}).tap();
   assert.equal(await p.locator('#nameSheet').isVisible(),true);
   assert.equal(await p.evaluate(()=>actionItem.turn),'answer-1');
   await p.evaluate(()=>{$('nameSheet').close();clearActions();session=''});
  }
  console.log('Text selection preserved and explicit fork opens the selected turn.');
  const result=await p.evaluate(async()=>{
    const orig=api,req=outputRequest;
    session='synthetic';scope='a'.repeat(64);selected=crypto.randomUUID();threads=[{id:selected,title:'Synthetic'}];
    const outcomes=[];
    const turn=crypto.randomUUID();
    const file={ref:'a'.repeat(40),name:'Bridge Report.html',thread:selected,turn,key:'b'.repeat(40),version:'v1'};
    let tries=0,reads=0,mode='fresh';
    outputRequest=async f=>{tries++;return f.key[0]==='c'&&mode==='fresh'?new Response('ok'):Response.json({error:mode==='missing'?'OUTPUT_MISSING':'OUTPUT_EXPIRED'},{status:409})};
    api=async(op,data)=>{
     if(op!=='locate'||data.id!==selected||data.turn!==turn)throw Error('bad recovery');
     reads++;
     const refreshed={...file,key:'c'.repeat(40)};
     if(mode==='changed')refreshed.version='v2';
     if(mode==='wrong')refreshed.ref='x'.repeat(40);
     return {turns:[{id:turn,state:'completed',messages:[{role:'assistant',outputs:[refreshed]}]}]};
    };
    outcomes.push([await(await checked({...file},'view')).text(),tries,reads]);
    for(mode of ['wrong','changed','missing','expired']){
     tries=reads=0;
     try{await checked({...file},'view');throw Error('unexpected')}
     catch(e){outcomes.push([e.message,tries,reads])}
    }
    api=orig;outputRequest=req;session='';return outcomes;
  });
  const expected=[['ok',2,1],['OUTPUT_EXPIRED',1,1],['OUTPUT_CHANGED',1,1],['OUTPUT_MISSING',1,0],['OUTPUT_EXPIRED',2,1]];
  assert.deepEqual(result,expected);assert.deepEqual(errors,[]);
  console.log('Stable file references recovered or failed closed as expected.');
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e.stack);process.exitCode=1});
