"use strict";
// No API responses, credentials, or chat transcripts in the service worker cache.
self.addEventListener('install',e=>e.waitUntil(self.skipWaiting()));
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{
 if(e.request.method==='GET'&&e.request.mode==='navigate'){
  e.respondWith(fetch(e.request,{cache:'no-store'}).catch(()=>new Response(
    '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Bridge</title><p>无法连接 Windows。请检查 Wi-Fi 和电脑端服务后重试。</p><a href="/">重新连接</a>',
    {headers:{'Content-Type':'text/html;charset=utf-8','Cache-Control':'no-store'}})));
 }
});
