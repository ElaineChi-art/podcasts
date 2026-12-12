// 介面離線可開；資料一律走網路（每天更新）
const C='pc-v4', SHELL=['./','index.html','shows.html','manifest.webmanifest','icon180.png','icon512.png'];
self.addEventListener('install',e=>{e.waitUntil(caches.open(C).then(c=>c.addAll(SHELL)));self.skipWaiting()});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C).map(x=>caches.delete(x)))));self.clients.claim()});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);
  if(u.origin!==location.origin||e.request.method!=='GET')return;
  const net=fetch(e.request).then(r=>{if(r.ok&&!u.pathname.includes('/data/')){const cp=r.clone();caches.open(C).then(c=>c.put(e.request,cp))}return r});
  if(u.pathname.includes('/data/')){e.respondWith(net.catch(()=>caches.match(e.request)));return}
  const slow=new Promise(ok=>setTimeout(ok,3000)).then(()=>caches.match(e.request)).then(r=>r||net);
  e.respondWith(Promise.race([net.catch(()=>caches.match(e.request)),slow]))});
