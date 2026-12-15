/* 多益文法考點：正在念的句子上，用紅筆標出新制多益 Part 5/6 常考的文法，句子下方直接寫規則口訣，點開看完整規則。
   資料在每句的 t 欄位（雲端用 spaCy 句法分析產生，_gen/toeic.py）：[起點, 長度, 代碼, 選項, 正解]。 */
(function () {
  const TP = {
    pass: { n: '被動語態', r: 'be 動詞＋過去分詞（p.p.）：主詞是「被」做動作的一方。be 動詞決定時態，p.p. 永遠不變。', t: '空格前有 be / been / being，後面沒有受詞 → 選 p.p.；後面接了受詞多半是主動（V-ing）。', k: '前面有 be、後面沒受詞，選 p.p.' },
    sva: { n: '主詞動詞一致', r: '動詞的單複數看「主詞的中心名詞」，不看離動詞最近的那個字。中間的介系詞片語、關係子句都要跳過。', t: 'The list of new members ___ → 中心名詞是 list（單數），所以用 is / has，不是被 members 騙去用 are。', k: '先找中心名詞，把 of… / with… / who… 遮起來' },
    rel: { n: '關係代名詞', r: 'who 指人、which 指物、that 人物都可（但逗號後不用 that）、whose 表所有（後面直接接名詞）。關係代名詞在子句裡當主詞時，後面直接接動詞。', t: '先看先行詞是人還是物，再看空格後面：接動詞 → who / which；接名詞 → whose；缺受詞且前面是介系詞 → whom / which。', k: '人 who、物 which、後接名詞 whose' },
    part: { n: '分詞當形容詞', r: '分詞放在名詞後面修飾它：V-ing 表主動、進行（名詞自己做這件事）；p.p. 表被動、完成（名詞被做）。等於省略了「關係代名詞＋be」。', t: 'products ___ in Taiwan → 產品是「被製造」→ made；employees ___ remotely → 員工自己工作 → working。', k: '名詞自己做用 V-ing，被做用 p.p.' },
    pcon: { n: '分詞構句', r: '兩個子句主詞相同時，把一個子句省略主詞和連接詞，動詞改成 V-ing（主動）或 p.p.（被動），就是分詞構句；常用來補充「同時、結果、原因」。', t: '逗號後面接 V-ing（…, providing / allowing / resulting in…）是多益愛考的位置；主詞自己做 → V-ing，被做 → p.p.。', k: '省主詞，主動 V-ing、被動 p.p.' },
    ger: { n: '介系詞後接動名詞', r: '介系詞（by / for / of / about / before / after / without / from…）後面要接名詞，動詞要先變成動名詞 V-ing。', t: '最常考的陷阱是 to：look forward to / be committed to / be used to 的 to 是介系詞，後面也接 V-ing。', k: '介系詞後面，動詞一律 V-ing' },
    gerv: { n: '動詞＋動名詞', r: '某些動詞後面只能接 V-ing：enjoy、consider、avoid、finish、suggest、recommend、keep、mind、postpone、delay、deny、risk。', t: 'consider ___ → considering 才對，to consider 是錯的。整組背起來，看到就選 V-ing。', k: 'consider / avoid / suggest + V-ing' },
    inf: { n: '動詞＋不定詞', r: '表示「打算、希望、決定」等未來意向的動詞，後面接 to＋原形：want、plan、decide、hope、expect、agree、refuse、afford、manage、intend、aim、fail、seem。', t: 'plan ___ → to expand；和 consider / avoid（接 V-ing）是一組對照，多益常放在一起考。', k: '想做、打算做 → to＋原形' },
    conj: { n: '連接詞 vs 介系詞', r: '連接詞（although、because、while、unless）後面接完整子句（主詞＋動詞）；介系詞（despite、because of、during、due to）後面接名詞或 V-ing；however 是副詞，不能連接兩個子句。', t: '空格後面有主詞＋動詞 → 連接詞；只有名詞 → 介系詞。意思相近的一組字（although / despite），就靠後面的結構選。', k: '後面是句子用連接詞，是名詞用介系詞' },
    pos: { n: '詞性：副詞修飾動詞、形容詞', r: '修飾動詞、形容詞、整個句子的要用副詞（通常 -ly）；修飾名詞的才用形容詞。', t: '多益 Part 5 最大宗：四個選項同一個字根（success / successful / successfully / succeed），先看空格修飾誰：修飾動詞或形容詞 → -ly。', k: '空格修飾動詞或形容詞，選 -ly' },
    link: { n: '連綴動詞＋形容詞', r: 'remain、seem、become、appear、stay、sound、look、feel、prove 是連綴動詞，後面接形容詞當主詞補語，不接副詞。', t: 'The price remained ___ → stable（形容詞），不是 stably。看到這些動詞，空格選形容詞。', k: 'remain / seem / become + 形容詞' },
    comp: { n: '比較級', r: '兩者比較用比較級：短的形容詞加 -er（faster），長的用 more＋原級（more efficient）；後面常有 than。不能同時加 more 和 -er。', t: '看到 than 就選比較級；much / far / even / a lot 可以修飾比較級（much better），very 不行。', k: '看到 than → 比較級' },
    sup: { n: '最高級', r: '三者以上之中「最…」用最高級：the＋-est 或 the most＋原級，常接 of / in / among 或 ever。', t: 'one of the ___ → 最高級＋複數名詞（one of the largest companies）。', k: 'the＋最高級，one of the＋最高級＋複數' },
    perf: { n: '現在完成式＋since / for', r: 'has / have＋p.p. 表示從過去持續到現在；since 接過去的時間點（since 2020），for 接一段時間（for three years）。', t: '句子有 since 2019、for the past five years、over the last decade → 選 has / have＋p.p.，不選過去式。', k: 'since / for the past → has / have + p.p.' },
    cond: { n: '條件句', r: '真實條件：If＋現在式, will / can＋原形。if 子句裡用現在式表示未來，不用 will。', t: 'If the order ___ by Friday → arrives（現在式），不是 will arrive。', k: 'if 子句用現在式代替未來' },
    cond2: { n: '假設語氣', r: '與現在事實相反：If＋過去式（be 動詞一律 were）, would / could＋原形。與過去事實相反：If＋had p.p., would have p.p.。', t: '主要子句看到 would / could，if 子句就要配過去式或 had p.p.；倒裝寫法 Had we known… = If we had known…。', k: 'would 配過去式、would have 配 had p.p.' },
    prep: { n: '固定介系詞搭配', r: '某些動詞、形容詞後面的介系詞是固定的，要整組記：responsible for、depend / rely on、comply with、according to、prior to、eligible for、interested in、contribute to、result in。', t: '四個選項都是介系詞時，看空格前面的字：它決定用哪個介系詞。', k: '介系詞跟著前面的字走，整組背' },
  };
  window.TQ_TP = TP;
  const CIRC = '①②③④⑤⑥';
  const css = `
  .ln .en .tqw{text-decoration:underline wavy rgba(255,99,99,.95);text-decoration-thickness:1.6px;text-underline-offset:5px}
  .ln .en sup.tqn{font:700 12px/1 -apple-system,system-ui,sans-serif;color:#ff6b6b;margin-left:1px;vertical-align:super;cursor:pointer}
  .ln .tqrow{display:flex;flex-direction:column;align-items:flex-start;gap:5px;margin:8px 0 2px}
  .ln .tqrow button{font:400 14px/1.1 "LXGW WenKai TC","Kaiti TC","STKaiti",serif;color:#ff8a80;border:1.3px solid rgba(255,138,128,.75);border-radius:14px 16px 13px 15px;padding:5px 10px 4px;background:rgba(255,107,107,.08);text-align:left;line-height:1.35}
  .ln .tqrow button b{font-family:-apple-system,system-ui,sans-serif;font-size:12px;margin-right:3px}
  #np.m-zh .ln .tqrow,#np.m-none .ln .tqrow{display:none}
  #tqc{position:fixed;inset:0;z-index:90;display:none;align-items:flex-end;background:rgba(0,0,0,.45)}
  #tqc.on{display:flex}
  #tqc .cd{width:100%;max-height:82svh;overflow-y:auto;background:var(--card,#fff);color:var(--lab,#111);border-radius:18px 18px 0 0;padding:18px 20px calc(22px + env(safe-area-inset-bottom));-webkit-overflow-scrolling:touch}
  #tqc h3{margin:0 0 2px;font-size:20px;font-weight:800}#tqc .tg{color:#e5484d;font-size:13px;font-weight:700}
  #tqc .sen{font-size:17px;line-height:1.65;margin:12px 0;padding:10px 12px;background:var(--fill,#f2f2f5);border-radius:12px}
  #tqc .sen mark{background:none;color:#e5484d;font-weight:800;text-decoration:underline wavy #e5484d;text-underline-offset:4px}
  #tqc .blk{display:inline-block;min-width:70px;border-bottom:2px solid #e5484d;text-align:center;color:#e5484d;font-weight:800}
  #tqc .rl{font-size:15.5px;line-height:1.7;margin:8px 0}
  #tqc .trap{font-size:14.5px;line-height:1.65;background:color-mix(in srgb,#e8890c 12%,transparent);border-radius:10px;padding:9px 12px;margin:8px 0}
  #tqc .kk{font:400 16px/1.4 "LXGW WenKai TC","Kaiti TC",serif;color:#e5484d;margin:10px 0}
  #tqc .qz{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:10px 0 4px}
  #tqc .qz button{padding:12px 8px;border-radius:12px;background:var(--fill,#f2f2f5);font-size:16px;font-weight:700;color:var(--lab,#111)}
  #tqc .qz button.ok{background:#22a55a;color:#fff}#tqc .qz button.no{background:#e5484d;color:#fff}
  #tqc .fb{font-size:15px;line-height:1.6;min-height:1.6em;font-weight:600}
  #tqc .row2{display:flex;gap:8px;margin-top:12px}#tqc .row2 button{flex:1;height:44px;border-radius:12px;background:var(--fill,#f2f2f5);font-weight:700;font-size:15.5px;color:var(--acc,#7357f6)}
  #tqc .row2 button.pri{background:var(--acc,#7357f6);color:#fff}
  .tqbar{display:flex;align-items:center;gap:10px;padding:11px 0;border-top:.5px solid var(--sep,#ddd)}.tqbar:first-child{border-top:0}
  .tqbar b{width:118px;font-size:15px}.tqbar .bb{flex:1;height:8px;border-radius:4px;background:var(--fill2,#e5e5ea);overflow:hidden}.tqbar .bb i{display:block;height:100%;background:#22a55a}
  .tqbar small{width:66px;text-align:right;color:var(--lab2,#666);font-size:12.5px}
  `;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const box = document.createElement('div'); box.id = 'tqc'; box.innerHTML = '<div class="cd"></div>'; document.body.appendChild(box);
  box.addEventListener('click', e => { if (e.target === box) close() });
  let wasPlaying = false;
  function close() { box.classList.remove('on'); if (wasPlaying) { try { au.play() } catch (e) { } } wasPlaying = false }
  const stat = () => { try { return JSON.parse(localStorage.getItem('pc2_tq') || '{}') } catch (e) { return {} } };
  const saveStat = s => { try { localStorage.setItem('pc2_tq', JSON.stringify(s)) } catch (e) { } };
  function record(code, ok) { const s = stat(); const x = s[code] = s[code] || { n: 0, ok: 0, seen: 0 }; x.n++; if (ok) x.ok++; saveStat(s) }
  function seen(code) { const s = stat(); const x = s[code] = s[code] || { n: 0, ok: 0, seen: 0 }; x.seen++; saveStat(s) }
  const E = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  /* 卡片：規則＋這句＋原句出題 */
  function card(s, p, { quizOnly = false, next = null, src = '', noQuiz = false } = {}) {
    const [a, ln, code, op, ans] = p; const T = TP[code]; if (!T) return;
    const en = s.en, hi = `${E(en.slice(0, a))}<mark>${E(en.slice(a, a + ln))}</mark>${E(en.slice(a + ln))}`;
    const blank = `${E(en.slice(0, a))}<span class="blk">＿＿＿</span>${E(en.slice(a + ln))}`;
    const q = !noQuiz && op && op.length === 4;
    const cd = box.querySelector('.cd');
    const ruleHTML = `<div class="rl">${E(T.r)}</div><div class="trap"><b>多益怎麼考</b>　${E(T.t)}</div><div class="kk">口訣：${E(T.k)}</div>`;
    cd.innerHTML = `<div class="tg">多益文法考點${src ? '・' + E(src) : ''}</div><h3>${E(T.n)}</h3>
      ${q ? `<div class="sen">${blank}</div><div class="fb" id="tqfb">選出正確答案（原句出題）</div><div class="qz">${op.map((o, i) => `<button data-o="${i}">${E(o)}</button>`).join('')}</div><div id="tqafter" style="display:none"><div class="sen">${hi}</div>${s.zh ? `<div style="font-size:14px;color:var(--lab2,#666);line-height:1.6">${E(s.zh)}</div>` : ''}${ruleHTML}</div>`
        : `<div class="sen">${hi}</div>${s.zh ? `<div style="font-size:14px;color:var(--lab2,#666);line-height:1.6">${E(s.zh)}</div>` : ''}${ruleHTML}`}
      <div class="row2">${next ? '<button class="pri" id="tqnext">下一題</button>' : `<button id="tqcl">${wasPlaying ? '繼續聽' : '關閉'}</button>`}</div>`;
    if (!quizOnly) seen(code);
    if (q) cd.querySelectorAll('.qz button').forEach(b => b.onclick = () => {
      if (cd.querySelector('.qz').dataset.done) return; cd.querySelector('.qz').dataset.done = 1;
      const i = +b.dataset.o, ok = i === ans; b.classList.add(ok ? 'ok' : 'no'); if (!ok) cd.querySelectorAll('.qz button')[ans].classList.add('ok');
      record(code, ok);
      cd.querySelector('#tqfb').innerHTML = ok ? '✅ 答對了！原句就是這樣說的。' : `❌ 正解是 <b>${E(op[ans])}</b>。看下面的規則：`;
      cd.querySelector('#tqafter').style.display = 'block';
    });
    const cl = cd.querySelector('#tqcl'); if (cl) cl.onclick = close;
    const nx = cd.querySelector('#tqnext'); if (nx) nx.onclick = next;
    box.classList.add('on'); cd.scrollTop = 0;
  }

  /* 播放中：裝飾正在念的那一句 */
  function deco(el, i) {
    document.querySelectorAll('#npLy .tqrow').forEach(x => { if (!el.contains(x)) x.remove() });
    const s = P.tr && P.tr.segs[i]; const pts = s && s.t; el.querySelectorAll('.tqrow').forEach(x => x.remove());
    if (!pts || !pts.length) return;
    const ws = s.en.split(' '); let pos = 0; const R = ws.map(x => { const r = [pos, pos + x.length]; pos += x.length + 1; return r });
    const spans = [...el.querySelectorAll('.en span.w')]; if (spans.length !== ws.length) return;
    pts.forEach((p, k) => {
      const [a, ln] = p; const js = R.map((r, j) => (r[0] < a + ln && a < r[1]) ? j : -1).filter(j => j >= 0); if (!js.length) return;
      js.forEach(j => spans[j].classList.add('tqw'));
      const last = spans[js[js.length - 1]]; const sup = document.createElement('sup'); sup.className = 'tqn'; sup.textContent = CIRC[k] || '•'; sup.dataset.tq = k;
      last.after(sup);
    });
    /* 規則口訣直接寫在「那一小段字幕」正下方（長句分段時不會跑到畫面外） */
    const groups = new Map();
    pts.forEach((p, k) => { if (!TP[p[2]]) return; const sup = el.querySelector(`sup.tqn[data-tq="${k}"]`); if (!sup) return;
      let n = sup.closest('.lb') || sup; while (n.nextSibling && !(n.nextSibling.classList && n.nextSibling.classList.contains('cz'))) n = n.nextSibling;
      const anchor = n.nextSibling || null; const key = anchor || el.querySelector('.en');
      if (!groups.has(key)) groups.set(key, { anchor, ks: [] }); groups.get(key).ks.push(k); });
    groups.forEach(({ anchor, ks }) => {
      const row = document.createElement('div'); row.className = 'tqrow';
      row.innerHTML = ks.map(k => `<button data-tq="${k}"><b>${CIRC[k] || '•'}</b>${E(TP[pts[k][2]].n)}｜${E(TP[pts[k][2]].k)}</button>`).join('');
      if (anchor) anchor.after(row); else el.querySelector('.en').after(row);
    });
    el.querySelectorAll('[data-tq]').forEach(b => b.onclick = ev => { ev.stopPropagation(); wasPlaying = !au.paused; if (wasPlaying) au.pause(); card(s, pts[+b.dataset.tq], { noQuiz: true }) });
  }

  /* 資料庫：考點收集冊＋用聽過的原句練習 */
  async function pool() {
    const eps = [...EPS.values()].filter(e => e.ready).sort((a, b) => String(b.date || '').localeCompare(String(a.date || ''))).slice(0, 8);
    const out = [];
    for (const e of eps) { try { const tr = await transcript(e.sid, e.eid); tr.segs.forEach((s, i) => (s.t || []).forEach(p => { if (p[3] && TP[p[2]]) out.push({ s, p, e, i }) })) } catch (x) { } }
    return out;
  }
  async function build(b) {
    const S = stat();
    b.innerHTML = `<div class="lt">多益文法</div><p class="sub pad" style="margin:0 0 8px">播放時，正在念的句子會用紅色波浪線標出新制多益 Part 5／6 常考的文法，句子下方直接寫出規則口訣，點一下看完整規則和多益常見陷阱。這裡統計你的答題，並用聽過的句子出題練習。</p>
      <div class="cbtns" style="margin:4px 20px 12px"><button class="btn pri" id="tqgo">用聽過的句子練 10 題</button></div>
      <div class="sec"><h2>考點收集冊</h2><span class="sub">答對率</span></div><div style="margin:0 20px">${Object.entries(TP).map(([k, T]) => { const x = S[k] || { n: 0, ok: 0, seen: 0 }; const r = x.n ? Math.round(x.ok / x.n * 100) : 0;
        return `<div class="tqbar" data-k="${k}"><b>${E(T.n)}</b><span class="bb"><i style="width:${r}%;background:${x.n ? (r >= 80 ? '#22a55a' : r >= 50 ? '#e8890c' : '#e5484d') : 'transparent'}"></i></span><small>${x.n ? r + '%・' + x.n + '題' : x.seen ? '看過 ' + x.seen : '未遇到'}</small></div>` }).join('')}</div>` + (typeof foot === 'function' ? foot() : '');
    b.querySelectorAll('.tqbar').forEach(r => r.onclick = () => { const k = r.dataset.k, T = TP[k]; const cd = box.querySelector('.cd'); wasPlaying = false;
      cd.innerHTML = `<div class="tg">多益文法考點</div><h3>${E(T.n)}</h3><div class="rl">${E(T.r)}</div><div class="trap"><b>多益怎麼考</b>　${E(T.t)}</div><div class="kk">口訣：${E(T.k)}</div><div class="row2"><button id="tqcl">關閉</button></div>`;
      cd.querySelector('#tqcl').onclick = close; box.classList.add('on') });
    b.querySelector('#tqgo').onclick = async () => {
      const btn = b.querySelector('#tqgo'); btn.textContent = '準備題目中…';
      const all = await pool(); if (!all.length) { btn.textContent = '還沒有可出題的集數，先聽一集'; return }
      const S2 = stat(); const w = x => { const r = S2[x.p[2]]; return r && r.n ? 1.2 - r.ok / r.n : 1.5 };
      const pick = []; const used = new Set(); const bag = all.slice();
      while (pick.length < 10 && bag.length) { let tot = bag.reduce((a, x) => a + w(x), 0), r = Math.random() * tot, j = 0; for (; j < bag.length; j++) { r -= w(bag[j]); if (r <= 0) break }
        const x = bag.splice(Math.min(j, bag.length - 1), 1)[0]; const k = x.s.en; if (used.has(k)) continue; used.add(k); pick.push(x) }
      let n = 0; wasPlaying = false;
      const go = () => { if (n >= pick.length) { close(); build(b); toast && toast('完成 10 題！收集冊已更新'); return } const x = pick[n++]; card(x.s, x.p, { quizOnly: true, next: go, src: `第 ${n}/${pick.length} 題・${(x.e.title || '').slice(0, 24)}` }) };
      go(); btn.textContent = '用聽過的句子練 10 題';
    };
  }
  window.TQ = { deco, build, card };
})();
