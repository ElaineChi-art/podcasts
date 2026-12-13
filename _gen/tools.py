# -*- coding: utf-8 -*-
"""
每日抓 NPR News 文章，做成 nida.html 的「NPR 新聞英語」科目（科目代碼 npr）。
版型與多益／英文商務合約相同：一句英文一句中文、核心字彙、速讀版（結構圖＋克漏字測驗＋念給你聽）。

產出：judicial/npr-data.js (window.NPR)、judicial/npr-sudu-data.js (window.NPR_SUDU)
用法：python3 npr_build.py [文章數，預設 4]
免費、免金鑰：Google gtx／clients5／MyMemory 三層翻譯備援，api.dictionaryapi.dev 查詞性與定義。
"""
import json, os, re, sys, html, time, random, datetime, socket, urllib.parse, urllib.request

socket.setdefaulttimeout(20)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # judicial/
RSS  = "https://feeds.npr.org/1001/rss.xml"                          # NPR News
KEEP_DAYS = 14                                                       # 保留最近幾天
MAX_PARAS = 18                                                       # 一篇最多讀幾段
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
      "Accept-Language": "en-US,en;q=0.9"}

# ── 基本工具 ────────────────────────────────────────────────────────────
def fetch(url, tries=3, timeout=30):
    last = None
    for i in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout).read().decode("utf-8", "replace")
        except Exception as e:
            last = e; time.sleep(1.5 * (i + 1))
    raise last

def strip_tags(x):
    x = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", x, flags=re.S | re.I)
    x = re.sub(r"<br\s*/?>", " ", x, flags=re.I)
    x = re.sub(r"<[^>]+>", "", x)
    return re.sub(r"\s+", " ", html.unescape(x)).strip()

# 機器翻譯常混入陸用語，換成台灣慣用
TW = [("報道","報導"),("網絡","網路"),("信息","資訊"),("軟件","軟體"),("硬件","硬體"),
      ("視頻","影片"),("互聯網","網際網路"),("數字化","數位化"),("打印","列印"),
      ("質量","品質"),("項目","專案"),("博客","部落格"),("服務器","伺服器"),
      ("奧巴馬","歐巴馬"),("特朗普","川普"),("悉尼","雪梨"),("新西蘭","紐西蘭"),
      ("通過","透過"),("渠道","管道"),("幹擾","干擾"),("乾擾","干擾"),("幹預","干預"),
      ("播客","Podcast"),("人工智能","人工智慧"),("智能合約","智慧合約"),("數字貨幣","數位貨幣"),
      ("用戶","使用者"),("鏈接","連結"),("短信","簡訊"),("默認","預設"),("激活","啟用"),("黑客","駭客"),("製程","製程"),("瀏覽器","瀏覽器"),("復蘇","復甦"),("藉口","藉口"),("覆蓋","覆蓋")]
try:
    from opencc import OpenCC
    _CC = OpenCC('s2tw').convert
except Exception:
    _CC = lambda x: x

def tw(s):
    s = _CC(s)
    for a, b in TW: s = s.replace(a, b)
    s = re.sub(r"(?<!演)算法", "演算法", s)
    return s

_TRCACHE = {}

def _batch(texts):
    """一次送多句（clients5 的 dict-chrome-ex 端點支援多個 q，回傳對齊的陣列）。"""
    qs = "&".join("q=" + urllib.parse.quote(t) for t in texts)
    for base in ("https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=en&tl=zh-TW&",
                 "https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-TW&dt=t&"):
        try:
            d = json.loads(fetch(base + qs, tries=2, timeout=25))
            if base.startswith("https://clients5"):
                out = d if isinstance(d, list) and all(isinstance(x, str) for x in d) else None
                if out is None and isinstance(d, list):            # 單句時會回巢狀
                    out = ["".join(x) if isinstance(x, list) else str(x) for x in d]
            else:
                grp = d[0] if isinstance(d, list) else []
                out = ["".join(x[0] for x in grp if x and x[0])] if len(texts) == 1 else None
            if out and len(out) == len(texts):
                return [tw(re.sub(r"\s+", " ", x).strip()) for x in out]
        except Exception:
            time.sleep(1.2)
    return None

def tr_many(texts):
    """批次翻譯；回傳與輸入等長的中文陣列（失敗處為空字串）。"""
    todo = [t for t in texts if t and t not in _TRCACHE]
    uniq, seen = [], set()
    for t in todo:
        if t not in seen: seen.add(t); uniq.append(t)
    i = 0
    while i < len(uniq):
        chunk, n = [], 0
        while i < len(uniq) and len(chunk) < 8 and n < 1600:
            chunk.append(uniq[i]); n += len(uniq[i]); i += 1
        got = _batch(chunk)
        if got is None and len(chunk) > 1:                         # 整批失敗 → 逐句重試
            got = []
            for c in chunk:
                one = _batch([c]); got.append(one[0] if one else ""); time.sleep(0.3)
        for c, g in zip(chunk, got or [""] * len(chunk)):
            _TRCACHE[c] = g or ""
        time.sleep(0.4)
    # 被限速而空白的句子：退避後再補（最多 4 輪，等待 5/15/40/90 秒）
    for wait in (5, 15, 40, 90):
        left = [t for t in uniq if not _TRCACHE.get(t)]
        if not left: break
        print(f"[tr] {len(left)} 句空白，{wait} 秒後重試", flush=True); time.sleep(wait)
        for c in left:
            one = _batch([c])
            if one and one[0]: _TRCACHE[c] = one[0]
            time.sleep(0.6)
    return [_TRCACHE.get(t, "") if t else "" for t in texts]

def tr_words(words, size=40):
    """單字批次翻譯（clients5 一次多個 q），回傳 {word: 中文}；失敗的不放。"""
    out, words = {}, [w for w in dict.fromkeys(words) if w]
    for i in range(0, len(words), size):
        ch = words[i:i + size]
        for attempt in range(4):
            got = _batch(ch)
            if got: break
            time.sleep(3 * (attempt + 1))
        for w, g in zip(ch, got or []):
            if g and g.lower() != w.lower(): out[w] = g
        time.sleep(0.5)
    return out

def translate(text):
    text = (text or "").strip()
    if not text: return ""
    if text not in _TRCACHE: tr_many([text])
    return _TRCACHE.get(text, "")

# ── 抓文章 ──────────────────────────────────────────────────────────────
try:
    from wordfreq import zipf_frequency
except Exception:
    zipf_frequency = None

STOP = set("""about above after again against because before being below between both during
each further having into itself more most other over same should their there these those through
under until very were what when where which while would your could their said says also been
first second third among around another nearly already though since however whether rather
across within toward against including according""".split())

_DICT_FAILS = [0]        # dictionaryapi.dev 常掛掉 → 連錯兩次就整輪跳過
def gdict(word):
    """Google 翻譯的字典資料：回傳 (主要中譯, 詞性, 其他中文意思)。"""
    u = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=zh-TW"
         "&dt=t&dt=bd&dj=1&q=" + urllib.parse.quote(word))
    try:
        d = json.loads(fetch(u, tries=2, timeout=20))
        main = tw("".join(x.get("trans", "") for x in d.get("sentences", [])).strip())
        ent = d.get("dict") or []
        pos = ent[0].get("pos", "") if ent else ""
        terms = []
        for e in ent[:2]:
            for t in e.get("terms", [])[:4]:
                t = tw(t)
                if t and t != main and t not in terms: terms.append(t)
        time.sleep(0.25)
        return main, pos, "、".join(terms[:4])
    except Exception:
        return "", "", ""

def pos_zh(word):
    """備援：dictionaryapi.dev 取英文定義與同義字。"""
    if _DICT_FAILS[0] >= 2: return "", "", ""
    try:
        d = json.loads(fetch("https://api.dictionaryapi.dev/api/v2/entries/en/" + urllib.parse.quote(word), tries=1, timeout=8))
        m = d[0]["meanings"][0]
        defi = m["definitions"][0]["definition"]
        syn = m.get("synonyms", []) or m["definitions"][0].get("synonyms", [])
        _DICT_FAILS[0] = 0
        return m["partOfSpeech"], defi, ", ".join(syn[:3])
    except Exception:
        _DICT_FAILS[0] += 1
        return "", "", ""

POSZH = {"noun":"n.","verb":"v.","adjective":"adj.","adverb":"adv.","preposition":"prep.",
         "conjunction":"conj.","pronoun":"pron.","interjection":"int."}

def _z(w):
    return zipf_frequency(w, "en") if zipf_frequency else 3.0

def lemma(w):
    """粗略還原字根：複數、第三人稱、過去式、現在分詞 → 取詞頻最高的合理形式。"""
    c = [w]
    if w.endswith("ies") and len(w) > 5: c.append(w[:-3] + "y")
    if w.endswith("es")  and len(w) > 4: c.append(w[:-2])
    if w.endswith("s")   and not w.endswith("ss"): c.append(w[:-1])
    if w.endswith("ed")  and len(w) > 4:
        c += [w[:-2], w[:-1]]
        if len(w) > 5 and w[-3] == w[-4]: c.append(w[:-3])
        if w.endswith("ied"): c.append(w[:-3] + "y")
    if w.endswith("ing") and len(w) > 5:
        c += [w[:-3], w[:-3] + "e"]
        if len(w) > 6 and w[-4] == w[-5]: c.append(w[:-4])
    c = [x for x in dict.fromkeys(c) if len(x) >= 4]
    best = max(c, key=_z)
    return best if _z(best) >= _z(w) else w

def pick_words(paras, want=12):
    freq, capped, surface = {}, {}, {}
    for p in paras:
        for m in re.finditer(r"[A-Za-z][A-Za-z\-']{4,}", p):
            w = m.group(0); lw = w.lower().strip("-'")
            if lw in STOP or len(lw) < 5: continue
            base = lemma(lw)
            if base in STOP or len(base) < 5: continue
            freq[base] = freq.get(base, 0) + 1
            surface.setdefault(base, w)
            if w[0].isupper(): capped[base] = capped.get(base, 0) + 1
    cand = []
    for w, n in freq.items():
        cap = capped.get(w, 0)
        if cap * 2 >= n or (cap and n <= 2): continue       # 多數大寫、或出現少又大寫 → 人名地名
        z = _z(w)
        if 2.5 <= z <= 4.3:                                 # 太常見沒必要學，太罕用（含人名 0.0）也不值得
            cand.append((z, -n, w))
    cand.sort()
    return [(w, surface[w]) for _, _, w in cand[:want]]

def build_voc(pairs, paras):
    voc = []
    for w, sf in pairs:
        zh, pos, others = gdict(w)
        if not zh: continue
        epos, defi, syn = pos_zh(w)                          # 備援：英英定義與同義字
        ex, stem = "", re.escape(w[:max(4, len(w) - 2)])
        for lo, hi in ((30, 230), (20, 320)):
            for p in paras:
                for m in re.finditer(r"[^.]*\b%s\w*\b[^.]*\." % stem, p, re.I):
                    g = m.group(0).strip()
                    if lo < len(g) < hi: ex = g; break
                if ex: break
            if ex: break
        tip = []
        if others: tip.append("其他意思　" + others)
        if defi:   tip.append("英英定義　" + defi)
        if ex:
            tip.append("本文例句　" + ex)
            ez = translate(ex)
            if ez: tip.append("例句中譯　" + ez)
        voc.append({"w": w, "sf": sf, "pos": POSZH.get(pos or epos, pos or epos or ""), "zh": zh,
                    "syn": syn, "tip": "　|　".join(tip), "trap": ""})
    return voc
