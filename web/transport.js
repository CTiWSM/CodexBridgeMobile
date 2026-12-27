"use strict";
// Android loads these files from the APK. Only the native HTTP client uses the paired pin.
const nativeChannel=(()=>{
 const pending=new Map();
 let port=null,deliver,serial=0;
 const ready=new Promise(resolve=>deliver=resolve);
 if(location.origin==='https://appassets.androidplatform.net'){
  window.addEventListener('message',event=>{
   if(port||!event.isTrusted||event.data!=='CBM.Transport.1'||event.ports.length!==1)return;
   port=event.ports[0];
   port.onmessage=e=>{
    try{
     const p=JSON.parse(e.data),job=pending.get(p.id);if(!job)return;
     job.parts.push(p.text);
     if(p.last)job.finish(JSON.parse(job.parts.join('')));
    }catch{}
   };
   port.start();deliver();
  });
 }
 async function request(method,session,body,chunk,signal){
  const id=++serial;
  return new Promise((resolve,reject)=>{
   const cleanup=()=>{pending.delete(id);clearTimeout(timer);signal?.removeEventListener('abort',abort)};
   const abort=()=>{cleanup();reject(new Error('NETWORK'))};
   const timer=setTimeout(abort,130000);
   if(signal?.aborted){abort();return}
   signal?.addEventListener('abort',abort,{once:true});
   ready.then(()=>{
    if(signal?.aborted)return;
    pending.set(id,{parts:[],finish:r=>{
     cleanup();
     if(method==='output'&&r.code===200&&r.data?.binary){
      const bytes=Uint8Array.from(atob(r.data.binary),c=>c.charCodeAt(0));
      const type=r.data.mime||'application/octet-stream';
      resolve(new Response(bytes,{status:200,headers:{'Content-Type':type,
        'X-Page-Count':String(r.data.pages||1),'X-Pixels':String(r.data.pixels||'')}}));
     }else resolve({status:r.code,ok:r.code===200,json:async()=>r.data});
    }});
    try{port.postMessage(JSON.stringify({id,method,session,body,chunk}))}catch{abort()}
   });
  });
 }
 return request;
})();
function bridgeRequest(path,options){
 if(location.origin!=='https://appassets.androidplatform.net')return fetch(path,options);
 return nativeChannel(path.slice(5),options.headers['X-Session'],options.body,null,options.signal);
}
async function nativeChunk(session,bytes,keys,signal){
 const view=new Uint8Array(bytes);
 let s='';
 for(let i=0;i<view.length;i+=8192)s+=String.fromCharCode(...view.subarray(i,i+8192));
 const resp=await nativeChannel('upload/chunk',session,btoa(s),keys,signal);
 const value=await resp.json();
 if(resp.status===401){lock(false);throw new Error('STALE')}
 if(!resp.ok)throw new Error(value.error||'NETWORK');
 return value.offset;
}
