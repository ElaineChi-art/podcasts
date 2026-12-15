// 介面離線可開；資料走網路優先；加密音檔由頁面自己存在 pc-audio-v1（不經過這裡的快取）
// 新：/sealed/… 是「解密代理」——播放器照常發 Range 請求，這裡只抓需要的幾塊 PCA2 加密區塊、逐塊解密串流回去（邊下載邊播）
const C='pc2-v11', SHELL=['./','index.html','toeic.js','icon180.png','icon512.png'];
self.addEventListener('install',e=>{e.waitUntil(caches.open(C).then(c=>c.addAll(SHELL)));self.skipWaiting()});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C&&x!=='pc-audio-v1').map(x=>caches.delete(x)))));self.clients.claim()});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);
  if(u.origin!==location.origin||e.request.method!=='GET')return;
  if(u.pathname.includes('/sealed/')){e.respondWith(sealed(e.request,u).catch(err=>new Response(String(err),{status:500})));return}
  if(u.pathname.includes('/audio/'))return;
  const net=fetch(e.request).then(r=>{if(r.ok){const cp=r.clone();caches.open(C).then(c=>c.put(u.origin+u.pathname,cp).then(()=>u.pathname.includes('/data/')&&trim(c)))}return r});
  if(u.pathname.includes('/data/')){e.respondWith(net.catch(()=>caches.match(e.request,{ignoreSearch:true})));return}
  const slow=new Promise(ok=>setTimeout(ok,3000)).then(()=>caches.match(e.request,{ignoreSearch:true})).then(r=>r||net);
  e.respondWith(Promise.race([net.catch(()=>caches.match(e.request,{ignoreSearch:true})),slow]))});

/* 快取修剪：逐字稿等 data 檔最多留 60 個，最舊的先刪（像 Memcache 記憶體不夠就清掉久沒用的） */
let trimming=false;async function trim(c){if(trimming)return;trimming=true;try{const ks=(await c.keys()).filter(r=>new URL(r.url).pathname.includes('/data/')&&!/\/(index|feeds|terms)[^/]*\.json$/.test(new URL(r.url).pathname));
  for(const r of ks.slice(0,Math.max(0,ks.length-60)))await c.delete(r)}finally{trimming=false}}
const HDR=32, heads=new Map();
function idbKey(){return new Promise((ok,bad)=>{const r=indexedDB.open('pc-sw',1);r.onupgradeneeded=()=>r.result.createObjectStore('k');r.onerror=()=>bad(r.error);
  r.onsuccess=()=>{const g=r.result.transaction('k').objectStore('k').get('audio');g.onsuccess=()=>ok(g.result);g.onerror=()=>bad(g.error)}})}
async function* encBytes(url,from,to){
  const r=await fetch(url,{headers:{Range:`bytes=${from}-${to}`}});
  if(r.status!==206)throw new Error('來源不支援 Range：'+r.status);
  const rd=r.body.getReader();try{for(;;){const {done,value}=await rd.read();if(done)return;yield value}}finally{rd.cancel().catch(()=>{})}}
async function head(url){
  if(heads.has(url))return heads.get(url);
  const parts=[];for await(const v of encBytes(url,0,HDR-1))parts.push(v);
  const h=new Uint8Array(HDR);let o=0;for(const p of parts){h.set(p.subarray(0,HDR-o),o);o+=p.length;if(o>=HDR)break}
  if(String.fromCharCode(...h.slice(0,4))!=='PCA2')throw new Error('不是 PCA2');
  const dv=new DataView(h.buffer),chunk=dv.getUint32(4),plen=Number(dv.getBigUint64(8));
  const info={chunk,plen,prefix:h.slice(16,24),n:Math.max(1,Math.ceil(plen/chunk))};heads.set(url,info);return info}
const nonce=(p,i)=>{const n=new Uint8Array(12);n.set(p);new DataView(n.buffer).setUint32(8,i);return n};
async function sealed(req,u){
  const [sid,eid]=u.pathname.split('/sealed/')[1].replace(/\.m4a$/,'').split('__');
  const src=new URL(u.searchParams.get('src'),u.href.replace(/sealed\/.*$/,'')).href, cap=+(u.searchParams.get('cap')||0);
  if(u.searchParams.has('head')){try{const h=await head(src);return new Response(JSON.stringify({v:2,n:h.n}),{headers:{'content-type':'application/json'}})}catch(e){return new Response('{}',{status:404})}}
  const key=await idbKey();if(!key)return new Response('尚未安裝鑰匙',{status:401});
  const H=await head(src);
  const m=/bytes=(\d*)-(\d*)/.exec(req.headers.get('range')||'');
  let start=0,end=H.plen-1;
  if(m){if(m[1]===''){start=Math.max(0,H.plen-+m[2])}else{start=+m[1];if(m[2]!=='')end=Math.min(+m[2],H.plen-1)}
    if(start>=H.plen)return new Response(null,{status:416,headers:{'content-range':`bytes */${H.plen}`}})}
  if(m&&cap&&end-start+1>cap)end=start+cap-1;          // 一次回小一點，iPhone 的播放器才會早點開播
  const c0=Math.floor(start/H.chunk),c1=Math.floor(end/H.chunk),clen=i=>Math.min(H.chunk,H.plen-i*H.chunk)+16;
  const gen=encBytes(src,HDR+c0*(H.chunk+16),HDR+c1*(H.chunk+16)+clen(c1)-1);
  let buf=new Uint8Array(0),ci=c0;const te=new TextEncoder();
  const body=new ReadableStream({async pull(ctl){try{
      while(ci<=c1){const need=clen(ci);
        if(buf.length>=need){const ct=buf.slice(0,need);buf=buf.slice(need);
          const plain=new Uint8Array(await crypto.subtle.decrypt({name:'AES-GCM',iv:nonce(H.prefix,ci),additionalData:te.encode(`${sid}/${eid}#${ci}/${H.n}`)},key,ct));
          const base=ci*H.chunk,a=Math.max(start,base)-base,b=Math.min(end,base+plain.length-1)-base;ci++;ctl.enqueue(plain.subarray(a,b+1));return}
        const {done,value}=await gen.next();if(done)throw new Error('來源提早結束');
        const nb=new Uint8Array(buf.length+value.length);nb.set(buf);nb.set(value,buf.length);buf=nb}
      ctl.close()}catch(err){ctl.error(err)}},cancel(){gen.return()}});
  const hd={'content-type':'audio/mp4','accept-ranges':'bytes','content-length':String(end-start+1)};
  if(m)hd['content-range']=`bytes ${start}-${end}/${H.plen}`;
  return new Response(body,{status:m?206:200,headers:hd})}
