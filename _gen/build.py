# -*- coding: utf-8 -*-
"""
Podcast 逐句英中：抓她追蹤的英文專業節目最新一集 → faster-whisper 語音轉文字（含時間戳）
→ 切句 → 批次中譯 → 挑本集單字 → 寫 data/<show>/<id>.json 與 data/index.json。

用法：
  python _gen/build.py list                 # 列出每個節目要處理的新單集（給 Actions matrix 用）
  python _gen/build.py one <show>           # 處理該節目最新、尚未做過的一集
  python _gen/build.py index                # 重建 data/index.json（並清掉過舊的單集）
音檔只在處理時暫存，網站播放時直接串流節目方的原始音檔，不轉存。
"""
import hashlib, json, os, re, sys, time, datetime, email.utils, urllib.request, tempfile, html

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tools import fetch, strip_tags, tr_many, translate, pick_words, build_voc   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
KEEP = 4                     # 每個節目保留最近幾集
MAX_MIN = 95                 # 超過這個長度的單集只做前 MAX_MIN 分鐘

SHOWS = [
    {"id": "hardfork", "name": "Hard Fork", "by": "The New York Times", "zh": "AI 與科技新聞",
     "feed": "https://feeds.simplecast.com/6HKOhNgS", "apple": "1528594034"},
    {"id": "scaling", "name": "Scaling Laws", "by": "Lawfare × UT Austin", "zh": "AI 與法律",
     "feed": "https://feeds.acast.com/public/shows/61e878a1419a9b0013b27134", "apple": "1607949880"},
    {"id": "fcm", "name": "Financial Crime Matters", "by": "ACAMS", "zh": "洗錢防制／金融犯罪",
     "feed": "https://feeds.soundcloud.com/users/soundcloud:users:591367959/sounds.rss", "apple": "1456666158"},
    {"id": "lawnext", "name": "LawNext", "by": "Robert Ambrogi", "zh": "法律科技",
     "feed": "https://rss.pdrl.fm/f11e7b/feeds.libsyn.com/125768/rss/?redirect=false", "apple": "1408859036"},
    {"id": "ltw", "name": "Legaltech Week", "by": "LawNext Media", "zh": "法律科技週報",
     "feed": "https://rss.libsyn.com/shows/259733/destinations/1970093.xml", "apple": "1505615678"},
    {"id": "ipf", "name": "IP Fridays", "by": "Rolf Claessen & Ken Suzan", "zh": "智慧財產權",
     "feed": "http://www.ipfridays.com/feed/podcast/", "apple": "872589233"},
]
SHOW = {s["id"]: s for s in SHOWS}

def tag(x, name):
    m = re.search(r"<%s[^>]*>(.*?)</%s>" % (name, name), x, re.S)
    if not m: return ""
    v = m.group(1).strip()
    v = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", v, flags=re.S)
    return html.unescape(v).strip()

def dur_sec(v):
    v = (v or "").strip()
    if not v: return 0
    if v.isdigit(): return int(v)
    n = 0
    for p in v.split(":"): n = n * 60 + int(float(p or 0))
    return n

def episodes(show, limit=3):
    x = fetch(show["feed"], timeout=40)
    out = []
    for it in re.findall(r"<item[ >].*?</item>", x, re.S)[:limit]:
        enc = re.search(r'<enclosure[^>]+url="([^"]+)"', it)
        if not enc: continue
        guid = tag(it, "guid") or enc.group(1)
        pub = tag(it, "pubDate")
        try: d = email.utils.parsedate_to_datetime(pub).date().isoformat()
        except Exception: d = datetime.date.today().isoformat()
        desc = strip_tags(tag(it, "description") or tag(it, "itunes:summary"))[:600]
        out.append({"eid": hashlib.sha1(guid.encode()).hexdigest()[:10], "title": strip_tags(tag(it, "title")),
                    "date": d, "audio": html.unescape(enc.group(1)), "link": tag(it, "link"),
                    "dur": dur_sec(tag(it, "itunes:duration")), "desc": desc})
    return out

def done(sid, eid):
    return os.path.exists(os.path.join(DATA, sid, eid + ".json"))

def todo(sid):
    for ep in episodes(SHOW[sid], 2):
        if not done(sid, ep["eid"]): return ep
    return None

# ── 語音轉文字 ───────────────────────────────────────────────────────────
def transcribe(path, limit_sec):
    from faster_whisper import WhisperModel
    model = WhisperModel(os.environ.get("WHISPER_MODEL", "small.en"), device="cpu", compute_type="int8",
                         cpu_threads=os.cpu_count() or 4)
    segs, info = model.transcribe(path, language="en", word_timestamps=True, vad_filter=True,
                                  beam_size=1, condition_on_previous_text=False)
    words = []
    for s in segs:
        for w in (s.words or []):
            words.append((w.start, w.end, w.word))
        if limit_sec and s.end > limit_sec: break
    return words, info.duration

END = re.compile(r"[.?!][\"')\]]*$")
def sentences(words):
    """依標點把字串成句；太長的句子在逗號或 35 字處斷開。"""
    out, cur = [], []
    def flush():
        if not cur: return
        t = re.sub(r"\s+", " ", "".join(w[2] for w in cur)).strip()
        if t: out.append({"s": round(cur[0][0], 2), "e": round(cur[-1][1], 2), "en": t})
        cur.clear()
    for w in words:
        cur.append(w)
        txt = w[2].strip()
        n = len(cur)
        if (END.search(txt) and n >= 3) or n >= 45 or (n >= 28 and txt.endswith(",")):
            flush()
        elif len(cur) > 1 and w[0] - cur[-2][1] > 1.6 and n >= 4:      # 長停頓
            last = cur.pop(); flush(); cur.append(last)
    flush()
    return out

def process(sid):
    show = SHOW[sid]
    ep = todo(sid)
    if not ep:
        print(sid, "沒有新單集"); return False
    print(sid, "處理：", ep["title"], ep["audio"][:80])
    tmp = os.path.join(tempfile.gettempdir(), sid + ".mp3")
    req = urllib.request.Request(ep["audio"], headers={"User-Agent": "Mozilla/5.0 Podcasts"})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b: break
            f.write(b)
    # 廣告片段與正片編碼不同，直接解碼會在接縫處中斷 → 先用 ffmpeg 統一轉成 16k 單聲道 wav
    import subprocess, imageio_ffmpeg
    wav = tmp[:-4] + ".wav"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-err_detect", "ignore_err",
                    "-i", tmp, "-ac", "1", "-ar", "16000", wav], check=True)
    t0 = time.time()
    words, total = transcribe(wav, MAX_MIN * 60)
    want = min(ep["dur"], MAX_MIN * 60) if ep["dur"] else 0
    last = words[-1][1] if words else 0
    if want and last < want * 0.8:
        raise SystemExit("轉出的長度 %.0f 秒，遠短於節目長度 %d 秒，不存檔" % (last, want))
    print("  轉文字完成 %.0f 秒，音檔 %.0f 分" % (time.time() - t0, total / 60))
    segs = sentences(words)
    zh = tr_many([s["en"] for s in segs])
    for s, z in zip(segs, zh): s["zh"] = z
    paras = [" ".join(s["en"] for s in segs[i:i + 8]) for i in range(0, len(segs), 8)]
    allt = " ".join(paras).lower()
    cand = pick_words(paras, 60)                                   # 詞頻 2.5–4.3 的候選
    cnt = lambda w: len(re.findall(r"\b" + re.escape(w[:max(4, len(w) - 2)]), allt))
    cand.sort(key=lambda x: -cnt(x[0]))                            # 本集重複出現的（多半是主題詞）優先
    seen, uniq = set(), []
    for w, sf in cand:                                             # 同字根（hallucinate/-tion/-tions）只留一個
        k = w[:6] if len(w) >= 7 else w
        if k in seen: continue
        seen.add(k); uniq.append((w, sf))
    voc = build_voc(uniq[:18], paras)
    title_zh = translate(ep["title"])
    desc_zh = translate(ep["desc"][:500]) if ep["desc"] else ""
    rec = dict(ep, show=sid, title_zh=title_zh, desc_zh=desc_zh, total=round(total, 1),
               cut=bool(MAX_MIN and total > MAX_MIN * 60), segs=segs, voc=voc,
               made=datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"))
    os.makedirs(os.path.join(DATA, sid), exist_ok=True)
    json.dump(rec, open(os.path.join(DATA, sid, ep["eid"] + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    for f in (tmp, wav):
        try: os.remove(f)
        except OSError: pass
    print("  %d 句、%d 個單字" % (len(segs), len(voc)))
    return True

def index():
    eps = []
    for s in SHOWS:
        d = os.path.join(DATA, s["id"])
        if not os.path.isdir(d): continue
        recs = []
        for fn in os.listdir(d):
            if fn.endswith(".json"):
                r = json.load(open(os.path.join(d, fn), encoding="utf-8"))
                recs.append((r["date"], fn, r))
        recs.sort(reverse=True)
        for _, fn, r in recs[KEEP:]:                       # 只留最近幾集
            os.remove(os.path.join(d, fn))
        for _, fn, r in recs[:KEEP]:
            eps.append({k: r[k] for k in ("eid", "show", "title", "title_zh", "date", "total", "cut")}
                       | {"n": len(r["segs"]), "nv": len(r["voc"])})
    eps.sort(key=lambda e: e["date"], reverse=True)
    out = {"updated": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
           "shows": [{k: s[k] for k in ("id", "name", "by", "zh", "apple")} for s in SHOWS], "episodes": eps}
    os.makedirs(DATA, exist_ok=True)
    json.dump(out, open(os.path.join(DATA, "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("index：%d 集" % len(eps))

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "index"
    if cmd == "list":
        ids = []
        for s in SHOWS:
            try:
                if todo(s["id"]): ids.append(s["id"])
            except Exception as e:
                print("feed 失敗", s["id"], e, file=sys.stderr)
        print(json.dumps(ids))
    elif cmd == "one":
        process(sys.argv[2])
    else:
        index()
