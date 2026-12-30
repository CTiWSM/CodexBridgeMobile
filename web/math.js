'use strict';
// Preserve TeX through Markdown, then render it into text positions in the sanitized tree.
const bridgeMath=(()=>{
 const pairs={'\\(':'\\)','\\[':'\\]','$$':'$$','$':'$'};
 function shield(source){
  const slots=[],mark='CBMFORMULA'+crypto.randomUUID().replaceAll('-','')+'N';
  const slot=(tex,display,raw)=>{
   const token=mark+slots.length+'Z';slots.push({tex,display,raw});return token;
  };
  const starts=/^ {0,3}(?:\x60{3,}|~{3,})[^\n]*|\x60+|\\begin\{(?:aligned|align\*?|equation\*?|gather\*?|gathered|cases|[bpvBV]?matrix|multline\*?|split)\}|\\[([]|\${1,2}/gm;
  let out='',last=0,m;
  function escaped(at){let n=0;while(at>0&&source[--at]==='\\')n++;return n%2===1}
  while((m=starts.exec(source))){
   const start=m.index,head=m[0],i=starts.lastIndex;
   if(escaped(start))continue;
   const fence=/^ {0,3}(\x60{3,}|~{3,})(.*)$/.exec(head);
   if(fence){
    const re=new RegExp('^ {0,3}'+fence[1][0]+'{'+fence[1].length+',}[ \\t]*$','gm');re.lastIndex=i+1;
    const end=re.exec(source);
    if(!end)break;
    starts.lastIndex=re.lastIndex;
    if(!/^(math|latex|tex|katex)$/i.test(fence[2].trim()))continue;
    out+=source.slice(last,start)+slot(source.slice(i,end.index).trim(),true,source.slice(start,re.lastIndex));
    last=re.lastIndex;continue;
   }
   if(head[0]==='\x60'){
    const end=source.indexOf(head,i);
    if(end!==-1)starts.lastIndex=end+head.length;
    continue;
   }
   if(head==='$'&&(/\s/.test(source[i]||'')||source[i]==='$'))continue;
   const env=head.startsWith('\\begin');
   const endToken=env?head.replace('begin','end'):pairs[head];
   if(!endToken)continue;
   let pos=source.indexOf(endToken,i);
   while(pos>=0&&escaped(pos))pos=source.indexOf(endToken,pos+endToken.length);
   if(pos<=i||pos-i>24000)continue;
   const end=pos+endToken.length,raw=source.slice(start,end);
   let tex=env?raw:source.slice(i,pos);
   if(head==='$'&&(/[\r\n]/.test(tex)||/\s$/.test(tex)||/\d/.test(source[end]||'')||source[end]==='$'))continue;
   if(!tex.trim()||slots.length>=600)continue;
   if(tex.includes('\n')&&/^\s*(?:\x60{3}|~~~)/m.test(tex))continue;
   out+=source.slice(last,start)+slot(tex.trim(),env||head==='$$'||head==='\\[',raw);
   last=starts.lastIndex=end;
  }
  return {source:out+source.slice(last),slots,mark};
 }
 function draw(holder,data){
  if(!data.slots.length)return;
  const walker=document.createTreeWalker(holder,NodeFilter.SHOW_TEXT),nodes=[];
  while(walker.nextNode())if(walker.currentNode.data.includes(data.mark))nodes.push(walker.currentNode);
  const regex=new RegExp(data.mark+'(\\d+)Z','g');
  for(const node of nodes){
   const frag=document.createDocumentFragment();let at=0;
   for(const hit of node.data.matchAll(regex)){
    const part=data.slots[+hit[1]];if(!part)continue;
    frag.append(node.data.slice(at,hit.index));at=hit.index+hit[0].length;
    if(node.parentElement.closest('pre,code')){frag.append(part.raw);continue}
    const box=document.createElement('span');box.className=part.display?'formula blockFormula':'formula';
    try{
     const tex=part.tex.replace(/\\(?:begin|end)\{(?:multline\*?|split)\}/g,x=>x.replace(/\{[^}]+\}/,'{aligned}'));
     window.katex.render(tex,box,{displayMode:part.display,strict:'ignore',trust:false,maxSize:16,maxExpand:600,throwOnError:true});
    }catch{box.className='formulaRaw';box.textContent=part.raw}
    frag.append(box);
   }
   frag.append(node.data.slice(at));node.replaceWith(frag);
  }
 }
 return {shield,draw};
})();
