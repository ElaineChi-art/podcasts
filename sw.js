// 介面離線可開；資料走網路優先；加密音檔由頁面自己存在 pc-audio-v1（不經過這裡的快取）
const C='pc2-v7', SHELL=['./','index.html','toeic.js','icon180.png','icon512.png'];
self.addEventListener('install',e=>{e.waitUntil(caches.open(C).then(c=>c.addAll(SHELL)));self.skipWaiting()});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C&&x!=='pc-audio-v1').map(x=>caches.delete(x)))));self.clients.claim()});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);
  if(u.origin!==location.origin||e.request.method!=='GET')return;
  if(u.pathname.includes('/audio/'))return;
  const net=fetch(e.request).then(r=>{if(r.ok){const cp=r.clone();caches.open(C).then(c=>c.put(u.origin+u.pathname,cp))}return r});
  if(u.pathname.includes('/data/')){e.respondWith(net.catch(()=>caches.match(e.request,{ignoreSearch:true})));return}
  const slow=new Promise(ok=>setTimeout(ok,3000)).then(()=>caches.match(e.request,{ignoreSearch:true})).then(r=>r||net);
  e.respondWith(Promise.race([net.catch(()=>caches.match(e.request,{ignoreSearch:true})),slow]))});
