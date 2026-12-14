# -*- coding: utf-8 -*-
"""
英中 Podcast 雲端製作（GitHub Actions 執行，沒有伺服器）

流程
  手機 → ntfy.sh 祕密主題（名稱由鑰匙推算，公開 repo 裡沒有）送出小 JSON 請求
  → 本程式 `inbox` 每 10 分鐘讀主題、嚴格檢查、更新 state/（追蹤清單、待做清單）
  → `one` 每集一個 job：下載原始音檔 → ffmpeg 同一次解碼產生 16k wav（轉文字用）
     與 48 kbps 單聲道 AAC（給手機播）→ faster-whisper 逐字時間戳 → 切句 → 中譯
     → AES-256-GCM 加密音檔（鑰匙只在 repo secret 與手機）
  → `publish` 合併、把加密音檔放到 release「audio-store」、清掉過舊的、重建 index/terms
  → `site` 組出 GitHub Pages 要發佈的資料夾（音檔從 release 下載進來，所以 git 歷史不會變肥）

手機播的就是轉文字用的那一份音檔（同一次解碼），所以字幕時間與聲音完全一致，不受動態廣告影響。

用法：
  python _gen/build.py inbox            # 讀 ntfy、每日自動（AUTO=1）、挑出這一輪要做的集數 → 印出 JSON
  python _gen/build.py one              # 環境變數 JOB='{"sid":..,"eid":..,"feed":..,"guid":..}'
  python _gen/build.py publish <dir>    # <dir> 是下載回來的 artifacts
  python _gen/build.py site <outdir>    # 組出 Pages 網站
  python _gen/build.py seed             # 第一次：把預設節目最新 2 集排進待做
  python _gen/build.py index            # 只重建 index.json / terms.json
"""
import base64, datetime, email.utils, hashlib, html, ipaddress, json, os, re, shutil, socket, subprocess
import sys, tempfile, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tools import strip_tags, tr_many, translate, pick_words, build_voc, gdict, lemma, STOP, tw   # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
STATE = os.path.join(ROOT, "state")
REPO = os.environ.get("GITHUB_REPOSITORY", "ElaineChi-art/podcasts")
RELEASE = "audio-store"

KEEP = 4                      # 每個追蹤節目在 Pages 上保留最近幾集（更舊的移到封存分支，字幕永遠保留）
ARCH_BRANCH = "arch"          # 封存：加密音檔切成 15MB 一段放在 arch 分支，手機經 jsDelivr 下載（有 CORS、無容量上限）
PART = 15 * 1024 * 1024
MAX_MIN = 95                  # 超過這個長度的單集只做前 MAX_MIN 分鐘
BUDGET = 600 * 1024 * 1024    # 加密音檔總量上限（Pages 網站上限 1 GB）
PER_RUN = 10                  # 每一輪最多做幾集
DAY_EP = 20                   # 每天最多接幾個「做字幕」請求
DAY_SUB = 10                  # 每天最多接幾個「追蹤」請求
MAX_SHOWS = 40
MAX_TRIES = 2
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 Podcasts/1.0",
      "Accept": "*/*"}

DEFAULTS = [
    {"sid": "hardfork", "name": "Hard Fork", "by": "The New York Times", "zh": "AI 與科技新聞",
     "feed": "https://feeds.simplecast.com/6HKOhNgS", "apple": "1528594034"},
    {"sid": "scaling", "name": "Scaling Laws", "by": "Lawfare × UT Austin", "zh": "AI 與法律",
     "feed": "https://feeds.acast.com/public/shows/61e878a1419a9b0013b27134", "apple": "1607949880"},
    {"sid": "fcm", "name": "Financial Crime Matters", "by": "ACAMS", "zh": "洗錢防制／金融犯罪",
     "feed": "https://feeds.soundcloud.com/users/soundcloud:users:591367959/sounds.rss", "apple": "1456666158"},
    {"sid": "lawnext", "name": "LawNext", "by": "Robert Ambrogi", "zh": "法律科技",
     "feed": "https://rss.pdrl.fm/f11e7b/feeds.libsyn.com/125768/rss/?redirect=false", "apple": "1408859036"},
    {"sid": "ltw", "name": "Legaltech Week", "by": "LawNext Media", "zh": "法律科技週報",
     "feed": "https://rss.libsyn.com/shows/259733/destinations/1970093.xml", "apple": "1505615678"},
    {"sid": "ipf", "name": "IP Fridays", "by": "Rolf Claessen & Ken Suzan", "zh": "智慧財產權",
     "feed": "http://www.ipfridays.com/feed/podcast/", "apple": "872589233"},
]

# ── 小工具 ──────────────────────────────────────────────────────────────
def now(): return int(time.time())
def utc(): return datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
def sha1(s): return hashlib.sha1(s.encode("utf-8")).hexdigest()
def eid_of(guid): return sha1(guid)[:10]

def jload(path, default):
    try:
        with open(path, encoding="utf-8") as f: return json.load(f)
    except Exception: return default

def jsave(path, v, pretty=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(v, f, ensure_ascii=False, indent=1 if pretty else None, separators=None if pretty else (",", ":"))
    os.replace(tmp, path)

def key_b64():
    k = os.environ.get("PODCAST_KEY", "").strip()
    raw = base64.urlsafe_b64decode(k + "=" * (-len(k) % 4)) if k else b""
    if len(raw) != 32: raise SystemExit("缺少 PODCAST_KEY（32 位元組 base64url）")
    return k, raw

def topic_of(k):
    """ntfy 主題名稱＝鑰匙的雜湊：手機與雲端各自算得出來，公開 repo 裡看不到。"""
    return "pc-" + hashlib.sha256(("podcasts-ntfy:" + k).encode()).hexdigest()[:24]

def safe_url(u):
    if not isinstance(u, str) or not (10 <= len(u) <= 500) or not re.match(r"^https?://[^\s<>\"']+$", u): return False
    host = (urllib.parse.urlsplit(u).hostname or "").lower()
    if not host or host == "localhost" or host.endswith(".local") or "." not in host: return False
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_global
    except ValueError:
        pass
    try:
        for fam, *_rest, addr in socket.getaddrinfo(host, None)[:4]:
            if not ipaddress.ip_address(addr[0]).is_global: return False
    except Exception:
        return False
    return True

def fetch_capped(url, cap, timeout=60, dest=None):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if dest is None:
            b = r.read(cap + 1)
            if len(b) > cap: raise ValueError("檔案太大")
            return b
        n = 0
        with open(dest, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b: break
                n += len(b)
                if n > cap: raise ValueError("音檔太大")
                f.write(b)
        return n

# ── RSS ─────────────────────────────────────────────────────────────────
def tag(x, name):
    m = re.search(r"<%s(?:\s[^>]*)?>(.*?)</%s>" % (re.escape(name), re.escape(name)), x, re.S)
    if not m: return ""
    v = m.group(1).strip()
    v = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", v, flags=re.S)
    return html.unescape(v).strip()

def dur_sec(v):
    v = (v or "").strip()
    try:
        if not v: return 0
        if v.isdigit(): return int(v)
        n = 0
        for p in v.split(":"): n = n * 60 + int(float(p or 0))
        return n
    except ValueError:
        return 0

def parse_feed(url, limit=60):
    x = fetch_capped(url, 25 << 20, timeout=45).decode("utf-8", "replace")
    if "<rss" not in x[:3000] and "<channel" not in x[:5000]: raise ValueError("不是 podcast RSS")
    head = x.split("<item", 1)[0]
    img = re.search(r'<itunes:image[^>]+href="([^"]+)"', head) or re.search(r"<image>.*?<url>(.*?)</url>", head, re.S)
    ch = {"name": strip_tags(tag(head, "title"))[:120], "by": strip_tags(tag(head, "itunes:author"))[:120],
          "art": html.unescape(img.group(1)).strip() if img else "",
          "desc": strip_tags(tag(head, "description") or tag(head, "itunes:summary"))[:600]}
    items = []
    for it in re.findall(r"<item[ >].*?</item>", x, re.S)[:limit]:
        enc = re.search(r'<enclosure[^>]+url="([^"]+)"', it)
        if not enc: continue
        audio = html.unescape(enc.group(1)).strip()
        guid = tag(it, "guid") or audio
        try: d = email.utils.parsedate_to_datetime(tag(it, "pubDate")).date().isoformat()
        except Exception: d = ""
        im = re.search(r'<itunes:image[^>]+href="([^"]+)"', it)
        items.append({"eid": eid_of(guid), "guid": guid, "title": strip_tags(tag(it, "title"))[:300], "date": d,
                      "audio": audio, "link": tag(it, "link")[:500], "dur": dur_sec(tag(it, "itunes:duration")),
                      "art": html.unescape(im.group(1)).strip() if im else "",
                      "desc": strip_tags(tag(it, "description") or tag(it, "itunes:summary"))[:700]})
    return ch, items

def itunes_art(apple):
    try:
        d = json.loads(fetch_capped("https://itunes.apple.com/lookup?id=%s&country=US" % apple, 1 << 20, 20))
        return d["results"][0].get("artworkUrl600", "")
    except Exception:
        return ""

# ── 狀態 ────────────────────────────────────────────────────────────────
P_SHOWS, P_QUEUE, P_SEEN, P_AUDIO, P_LIM = (os.path.join(STATE, n) for n in
                                            ("shows.json", "queue.json", "seen.json", "audio.json", "limits.json"))

def load_shows():
    shows = jload(P_SHOWS, None)
    if shows is None:
        shows = [dict(s, sub=True, df=True, art="", at=now()) for s in DEFAULTS]
    return shows

def show_by_feed(shows, feed):
    for s in shows:
        if s["feed"] == feed: return s
    return None

def new_sid(feed): return "f" + sha1(feed)[:8]

def snapshot(show, ch, items):
    jsave(os.path.join(DATA, "feeds", show["sid"] + ".json"),
          {"sid": show["sid"], "name": show["name"], "by": show.get("by", ""), "art": show.get("art", ""),
           "desc": ch.get("desc", ""), "at": utc(),
           "items": [{k: i[k] for k in ("eid", "guid", "title", "date", "audio", "dur", "art")} | {"desc": i["desc"][:300]}
                     for i in items[:40]]})

def ensure_show(shows, feed, sub):
    """回傳 (show, items)。不認識的節目會先抓 RSS 檢查並加入清單。"""
    s = show_by_feed(shows, feed)
    ch, items = parse_feed(feed)
    if not s:
        if len(shows) >= MAX_SHOWS: raise ValueError("節目數已達上限")
        s = {"sid": new_sid(feed), "name": ch["name"] or feed, "by": ch["by"], "zh": "", "feed": feed,
             "apple": "", "sub": bool(sub), "df": False, "art": ch["art"], "at": now()}
        shows.append(s)
    if not s.get("art") or s["art"].startswith("http:"):
        s["art"] = (itunes_art(s["apple"]) if s.get("apple") else "") or ch["art"]
    if sub: s["sub"] = True
    snapshot(s, ch, items)
    return s, items

def done(sid, eid):
    return os.path.exists(os.path.join(DATA, sid, eid + ".json"))

def enqueue(queue, show, it, req):
    if done(show["sid"], it["eid"]): return False
    for q in queue:
        if q["sid"] == show["sid"] and q["eid"] == it["eid"]:
            if req and q["status"] == "failed" and q.get("tries", 0) < MAX_TRIES + 2:
                q.update(status="queued", req=True, at=now(), err="")
                return True
            if req: q["req"] = True
            return False
    queue.append({"sid": show["sid"], "eid": it["eid"], "guid": it["guid"], "feed": show["feed"],
                  "title": it["title"], "date": it["date"], "dur": it["dur"], "req": bool(req),
                  "status": "queued", "at": now(), "tries": 0, "err": ""})
    return True

# ── inbox：讀 ntfy 請求＋每日自動＋挑出這輪要做的 ─────────────────────
def read_ntfy(topic):
    url = "https://ntfy.sh/%s/json?poll=1&since=12h" % topic
    raw = fetch_capped(url, 2 << 20, 30).decode("utf-8", "replace")
    out = []
    for line in raw.splitlines():
        try: m = json.loads(line)
        except Exception: continue
        if m.get("event") == "message" and isinstance(m.get("message"), str): out.append(m)
    return out

def valid_req(body):
    if len(body) > 3000: return None
    try: r = json.loads(body)
    except Exception: return None
    if not isinstance(r, dict) or r.get("v") != 1 or r.get("t") not in ("ep", "sub", "unsub"): return None
    if not safe_url(r.get("feed")): return None
    if r["t"] == "ep":
        g = r.get("guid")
        if not isinstance(g, str) or not (1 <= len(g) <= 400) or any(ord(c) < 32 for c in g): return None
    return r

def inbox():
    k, _ = key_b64()
    shows, queue = load_shows(), jload(P_QUEUE, [])
    seen, lim = jload(P_SEEN, {}), jload(P_LIM, {})
    today = datetime.date.today().isoformat()
    if lim.get("day") != today: lim = {"day": today, "ep": 0, "sub": 0, "auto": lim.get("auto", 0)}
    log = []
    try:
        msgs = read_ntfy(topic_of(k))
    except Exception as e:
        msgs = []; log.append("ntfy 讀取失敗 %s" % e)
    for m in msgs[:40]:
        if m["id"] in seen: continue
        seen[m["id"]] = m.get("time", now())
        r = valid_req(m["message"])
        if not r: log.append("略過格式不符的訊息 %s" % m["id"]); continue
        try:
            if r["t"] == "unsub":
                s = show_by_feed(shows, r["feed"])
                if s: s["sub"] = False; log.append("取消追蹤 " + s["name"])
            elif r["t"] == "sub":
                if lim["sub"] >= DAY_SUB: log.append("今天追蹤請求已達上限"); continue
                lim["sub"] += 1
                s, items = ensure_show(shows, r["feed"], True)
                if items: enqueue(queue, s, items[0], False)
                log.append("追蹤 " + s["name"])
            else:
                if lim["ep"] >= DAY_EP: log.append("今天做字幕請求已達上限"); continue
                lim["ep"] += 1
                s, items = ensure_show(shows, r["feed"], False)
                it = next((i for i in items if i["guid"] == r["guid"]), None)
                if not it:
                    _, more = parse_feed(r["feed"], 400)
                    it = next((i for i in more if i["guid"] == r["guid"]), None)
                if not it:
                    queue.append({"sid": s["sid"], "eid": eid_of(r["guid"]), "guid": r["guid"], "feed": s["feed"],
                                  "title": str(r.get("title", ""))[:200], "date": "", "dur": 0, "req": True,
                                  "status": "failed", "at": now(), "tries": 9, "err": "節目 RSS 裡找不到這一集"})
                    log.append("找不到單集 " + r["guid"][:60]); continue
                if enqueue(queue, s, it, True): log.append("排入 " + it["title"][:60])
        except Exception as e:
            log.append("處理請求失敗 %s" % e)
    # 每日：GitHub 排程常被延後或略過，所以不靠某個固定時刻——任何一輪只要距上次檢查超過 20 小時就檢查
    if os.environ.get("AUTO") == "1" or now() - lim.get("auto", 0) > 20 * 3600:
        lim["auto"] = now()
        for s in shows:
            if not s.get("sub"): continue
            try:
                s2, items = ensure_show(shows, s["feed"], True)
                recent = [it for j, it in enumerate(items[:3])
                          if j == 0 or not it.get("date") or it["date"] >= (datetime.date.today() - datetime.timedelta(days=10)).isoformat()]
                for it in recent:
                    if enqueue(queue, s2, it, False): log.append("每日新集 " + s2["name"] + "：" + it["title"][:50])
            except Exception as e:
                log.append("RSS 失敗 %s %s" % (s["sid"], e))
    cutoff = now() - 13 * 3600
    seen = {i: t for i, t in seen.items() if t >= cutoff}
    for q in queue:                                         # 上一輪被取消、卡住的放回待做
        if q["status"] == "making" and now() - q.get("start", 0) > 3 * 3600: q["status"] = "queued"
        if q["status"] == "failed" and q.get("tries", 0) < MAX_TRIES and now() - q.get("start", 0) > 1800:
            q["status"] = "queued"
    queue = [q for q in queue if not (q["status"] == "failed" and now() - q["at"] > 3 * 86400)]
    todo = sorted([q for q in queue if q["status"] == "queued"], key=lambda q: (not q["req"], q["at"]))[:PER_RUN]
    for q in todo: q.update(status="making", start=now())
    jsave(P_SHOWS, shows, True); jsave(P_QUEUE, queue, True); jsave(P_SEEN, seen, True); jsave(P_LIM, lim, True)
    for l in log: print(l, file=sys.stderr)
    jobs = []
    for q in todo:
        n = n_parts(q.get("dur") or 0)
        for p in range(n):
            j = {k2: q[k2] for k2 in ("sid", "eid", "feed", "guid")}
            j.update(part=p, parts=n)
            jobs.append(j)
    return jobs

PART_SEC = 12 * 60          # 每段 12 分鐘交給一台雲端機器，同時轉文字＋翻譯，最後合併
def n_parts(dur):
    d = min(dur or 3600, MAX_MIN * 60)          # 不知道長度就當一小時
    return max(1, min(8, -(-int(d) // PART_SEC)))

def seed():
    shows, queue = load_shows(), jload(P_QUEUE, [])
    for s in shows:
        if not s.get("df"): continue
        s2, items = ensure_show(shows, s["feed"], True)
        for it in items[:2]: enqueue(queue, s2, it, False)
    jsave(P_SHOWS, shows, True); jsave(P_QUEUE, queue, True)
    print(len(queue), "集排入")

# ── one：做一集 ──────────────────────────────────────────────────────────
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
    """依標點把字串成句；每句附上每個字的開始時間（相對句首，百分之一秒），給逐字亮起用。"""
    out, cur = [], []
    def flush():
        toks = []
        for s, e, t in cur:
            if not t.strip(): continue
            if toks and not t[:1].isspace() and not re.match(r"^[A-Za-z0-9\"'(\[$]", t.strip()):
                toks[-1][2] += t.strip(); toks[-1][1] = e      # 標點、's 之類黏回前一個字
            else:
                toks.append([s, e, t.strip()])
        if toks:
            s0 = toks[0][0]
            out.append({"s": round(s0, 2), "e": round(toks[-1][1], 2), "en": " ".join(t[2] for t in toks),
                        "w": [max(0, int(round((t[0] - s0) * 100))) for t in toks]})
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

def media_dur(ff, path):
    p = subprocess.run([ff, "-i", path], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", p.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0

def seal_v2(raw_key, name, data, chunk=64 * 1024):
    """PCA2：每 64KB 一塊各自 AES-GCM（nonce＝8 bytes 隨機前綴＋塊號，AAD＝"sid/eid#i/N"）→ 手機可以只抓需要的幾塊邊下載邊播。"""
    import struct
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    n = max(1, -(-len(data) // chunk)); prefix = os.urandom(8); a = AESGCM(raw_key)
    out = [b"PCA2" + struct.pack(">IQ", chunk, len(data)) + prefix + bytes(8)]
    for i in range(n):
        out.append(a.encrypt(prefix + struct.pack(">I", i), data[i * chunk:(i + 1) * chunk], ("%s#%d/%d" % (name, i, n)).encode()))
    return b"".join(out)

def seal(raw_key, name, data):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    iv = os.urandom(12)
    return b"PCA1" + iv + AESGCM(raw_key).encrypt(iv, data, name.encode())

def one(job, outdir):
    if "parts" in job: return one_part(job, outdir)
    import imageio_ffmpeg
    _, raw_key = key_b64()
    sid, eid = job["sid"], job["eid"]
    if not re.fullmatch(r"[a-z0-9]{2,20}", sid) or not re.fullmatch(r"[0-9a-f]{10}", eid): raise SystemExit("bad job")
    if not safe_url(job["feed"]): raise SystemExit("bad feed")
    ch, items = parse_feed(job["feed"], 400)
    ep = next((i for i in items if i["eid"] == eid), None)
    if not ep: raise RuntimeError("RSS 裡找不到這一集")
    if not safe_url(ep["audio"]): raise RuntimeError("音檔網址不安全")
    print(sid, "處理：", ep["title"], ep["audio"][:90], flush=True)
    tmpd = tempfile.mkdtemp()
    src, wav, m4a = (os.path.join(tmpd, n) for n in ("src", "a.wav", "a.m4a"))
    t0 = time.time()
    n = fetch_capped(ep["audio"], 450 << 20, timeout=300, dest=src)
    print("  下載 %.1f MB，%.0f 秒" % (n / 1e6, time.time() - t0), flush=True)
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    cut = ["-t", str(MAX_MIN * 60 + 20)]
    # 同一次解碼產生兩份：wav 給 whisper、AAC 給手機 → 時間軸完全相同
    subprocess.run([ff, "-y", "-v", "error", "-err_detect", "ignore_err", "-i", src, "-vn",
                    "-map", "0:a:0", "-ac", "1", "-ar", "16000", *cut, wav,
                    "-map", "0:a:0", "-ac", "1", "-ar", "24000", "-c:a", "aac", "-b:a", "32k",   # 人聲 32k 夠清楚，手機下載快三分之一
                    "-movflags", "+faststart", *cut, m4a], check=True)
    dw, dm = media_dur(ff, wav), media_dur(ff, m4a)
    print("  wav %.1f 秒 / m4a %.1f 秒" % (dw, dm), flush=True)
    if abs(dw - dm) > 1.0: raise RuntimeError("兩份音檔長度不同 %.1f / %.1f" % (dw, dm))
    t1 = time.time()
    words, total = transcribe(wav, MAX_MIN * 60)
    want = min(ep["dur"], MAX_MIN * 60) if ep["dur"] else 0
    last = words[-1][1] if words else 0
    if not words or (want and last < min(want, dm) * 0.8):
        raise RuntimeError("轉出的長度 %.0f 秒，遠短於節目長度 %d 秒" % (last, want))
    print("  轉文字 %.0f 秒，音檔 %.1f 分" % (time.time() - t1, total / 60), flush=True)
    segs = sentences(words)
    zh = tr_many([s["en"] for s in segs])
    for s, z in zip(segs, zh): s["zh"] = z
    paras = [" ".join(s["en"] for s in segs[i:i + 8]) for i in range(0, len(segs), 8)]
    allt = " ".join(paras).lower()
    cand = pick_words(paras, 60)
    cnt = lambda w: len(re.findall(r"\b" + re.escape(w[:max(4, len(w) - 2)]), allt))
    cand.sort(key=lambda x: -cnt(x[0]))
    seen, uniq = set(), []
    for w, sf in cand:
        kk = w[:6] if len(w) >= 7 else w
        if kk in seen: continue
        seen.add(kk); uniq.append((w, sf))
    voc = build_voc(uniq[:18], paras)
    title_zh = translate(ep["title"])
    desc_zh = translate(ep["desc"][:500]) if ep["desc"] else ""
    rec = dict({k: ep[k] for k in ("eid", "guid", "title", "date", "audio", "link", "dur", "desc", "art")},
               show=sid, title_zh=title_zh, desc_zh=desc_zh, total=round(dm, 1),
               cut=bool(total > MAX_MIN * 60 + 20), segs=segs, voc=voc, made=utc(), v=2)
    os.makedirs(os.path.join(outdir, sid), exist_ok=True)
    blob = open(m4a, "rb").read()
    with open(os.path.join(outdir, "%s__%s.bin" % (sid, eid)), "wb") as f:
        f.write(seal_v2(raw_key, "%s/%s" % (sid, eid), blob))
    jsave(os.path.join(outdir, sid, eid + ".json"), rec)
    shutil.rmtree(tmpd, ignore_errors=True)
    print("  %d 句、%d 個單字、音檔 %.1f MB、總共 %.0f 秒" % (len(segs), len(voc), len(blob) / 1e6, time.time() - t0))

def one_part(job, outdir):
    """一集的其中一段：每段只轉自己那 12 分鐘（多轉 25 秒讓跨段的句子完整），第 0 段另外負責手機用音檔與標題翻譯。"""
    import imageio_ffmpeg
    _, raw_key = key_b64()
    sid, eid, p, n = job["sid"], job["eid"], int(job["part"]), int(job["parts"])
    if not re.fullmatch(r"[a-z0-9]{2,20}", sid) or not re.fullmatch(r"[0-9a-f]{10}", eid): raise SystemExit("bad job")
    if not (0 <= p < n <= 8) or not safe_url(job["feed"]): raise SystemExit("bad job")
    ch, items = parse_feed(job["feed"], 400)
    ep = next((i for i in items if i["eid"] == eid), None)
    if not ep: raise RuntimeError("RSS 裡找不到這一集")
    if not safe_url(ep["audio"]): raise RuntimeError("音檔網址不安全")
    os.makedirs(outdir, exist_ok=True)
    tmpd = tempfile.mkdtemp()
    src, wav, m4a = (os.path.join(tmpd, x) for x in ("src", "a.wav", "a.m4a"))
    t0 = time.time()
    fetch_capped(ep["audio"], 450 << 20, timeout=300, dest=src)
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    full = min(media_dur(ff, src) or (ep["dur"] or 0), MAX_MIN * 60 + 20)
    if not full: raise RuntimeError("讀不到音檔長度")
    seg = -(-full // n); a = p * seg; b = min(full, a + seg)
    if a >= full: raise RuntimeError("這一段超出節目長度")
    subprocess.run([ff, "-y", "-v", "error", "-err_detect", "ignore_err", "-ss", "%.3f" % a, "-i", src, "-vn",
                    "-map", "0:a:0", "-ac", "1", "-ar", "16000", "-t", "%.3f" % (b - a + 25), wav], check=True)
    rec = {"part": p, "parts": n, "a": round(a, 2), "b": round(b, 2)}
    if p == 0:
        subprocess.run([ff, "-y", "-v", "error", "-err_detect", "ignore_err", "-i", src, "-vn",
                        "-map", "0:a:0", "-ac", "1", "-ar", "24000", "-c:a", "aac", "-b:a", "32k",
                        "-movflags", "+faststart", "-t", str(MAX_MIN * 60 + 20), m4a], check=True)
        dm = media_dur(ff, m4a)
        blob = open(m4a, "rb").read()
        with open(os.path.join(outdir, "%s__%s.bin" % (sid, eid)), "wb") as f:
            f.write(seal_v2(raw_key, "%s/%s" % (sid, eid), blob))
        rec["meta"] = dict({k: ep[k] for k in ("eid", "guid", "title", "date", "audio", "link", "dur", "desc", "art")},
                           show=sid, title_zh=translate(ep["title"]),
                           desc_zh=translate(ep["desc"][:500]) if ep["desc"] else "",
                           total=round(dm, 1), cut=bool((media_dur(ff, src) or 0) > MAX_MIN * 60 + 20))
    t1 = time.time()
    words, _ = transcribe(wav, 0)
    words = [(s0 + a, e0 + a, w) for s0, e0, w in words]
    segs = [x for x in sentences(words) if x["s"] < b or p == n - 1]
    if not segs and b - a > 120: raise RuntimeError("第 %d 段沒有轉出文字" % (p + 1))
    print("  第 %d/%d 段 %.0f–%.0f 秒：轉文字 %.0f 秒，%d 句" % (p + 1, n, a, b, time.time() - t1, len(segs)), flush=True)
    zh = tr_many([x["en"] for x in segs])
    for x, z in zip(segs, zh): x["zh"] = z
    try:                                   # 電影字幕式意群也在這裡平行做（上架時就不用再等）
        import chunks
        rec["cv"] = chunks.VER if chunks.chunk_segs(segs) == 0 else 0
    except Exception as e:
        print("  意群切段略過：", e, flush=True)
    rec["segs"] = segs
    os.makedirs(os.path.join(outdir, sid), exist_ok=True)
    jsave(os.path.join(outdir, sid, "%s.part%d.json" % (eid, p)), rec)
    shutil.rmtree(tmpd, ignore_errors=True)
    print("  第 %d 段完成，總共 %.0f 秒" % (p + 1, time.time() - t0))

def merge_parts(art):
    """把同一集的各段合併成一份 eid.json（放在第 0 段的資料夾，跟加密音檔一起）。缺段就記失敗。"""
    groups = {}
    for root, _, files in os.walk(art):
        for fn in files:
            m = re.fullmatch(r"([0-9a-f]{10})\.part(\d)\.json", fn)  # 單段（短節目）也走這裡
            if m: groups.setdefault((os.path.basename(root), m.group(1)), []).append(os.path.join(root, fn))
    for (sid, eid), paths in groups.items():
        recs = sorted((jload(x, {}) for x in paths), key=lambda r: r.get("part", 0))
        n = recs[0].get("parts", 0)
        head = next((r for r in recs if r.get("part") == 0 and r.get("meta")), None)
        base = os.path.dirname(os.path.dirname(next(x for x in paths if x.endswith(".part0.json")))) if head else None
        if not head or len(recs) != n:
            with open(os.path.join(art, "%s__%s.err" % (sid, eid)), "w", encoding="utf-8") as f:
                f.write("分段處理有 %d/%d 段失敗" % (n - len(recs), n))
            continue
        segs = []
        for r in recs:
            for x in r["segs"]:
                if segs and x["s"] < segs[-1]["e"] - 0.3: continue      # 跨段重複的半句
                segs.append(x)
        paras = [" ".join(x["en"] for x in segs[i:i + 8]) for i in range(0, len(segs), 8)]
        allt = " ".join(paras).lower()
        cand = pick_words(paras, 60)
        cnt = lambda w: len(re.findall(r"\b" + re.escape(w[:max(4, len(w) - 2)]), allt))
        cand.sort(key=lambda x: -cnt(x[0]))
        seen, uniq = set(), []
        for w, sf in cand:
            kk = w[:6] if len(w) >= 7 else w
            if kk in seen: continue
            seen.add(kk); uniq.append((w, sf))
        rec = dict(head["meta"], segs=segs, voc=build_voc(uniq[:18], paras), made=utc(), v=2, parts=n)
        if all(r.get("cv") for r in recs): rec["cv"] = recs[0]["cv"]      # 各段都已切好意群，上架時跳過
        jsave(os.path.join(base, sid, eid + ".json"), rec)
        print("合併 %s/%s：%d 段 → %d 句" % (sid, eid, n, len(segs)))

# ── publish：合併、上傳加密音檔、清理、重建索引 ─────────────────────────
def gh(*args, check=True):
    return subprocess.run(["gh", *args, "-R", REPO], check=check, capture_output=True, text=True)

def publish(art):
    merge_parts(art)
    queue, audio, shows = jload(P_QUEUE, []), jload(P_AUDIO, {}), load_shows()
    got, errs, newbins = set(), {}, {}
    for root, _, files in os.walk(art):
        for fn in files:
            p = os.path.join(root, fn)
            if fn.endswith(".bin") and re.fullmatch(r"[a-z0-9]{2,20}__[0-9a-f]{10}\.bin", fn):
                sid, eid = fn[:-4].split("__")
                js = os.path.join(root, sid, eid + ".json")
                if not os.path.exists(js): continue
                gh("release", "upload", RELEASE, p, "--clobber")
                os.makedirs(os.path.join(DATA, sid), exist_ok=True)
                shutil.copy(js, os.path.join(DATA, sid, eid + ".json"))
                q = next((q for q in queue if q["sid"] == sid and q["eid"] == eid), {})
                audio[sid + "__" + eid] = {"size": os.path.getsize(p), "made": now(), "req": bool(q.get("req"))}
                got.add((sid, eid)); newbins[sid + "__" + eid] = p
            elif fn.endswith(".err"):
                errs[fn[:-4]] = open(p, encoding="utf-8").read()[:300]
    for q in queue:
        if q["status"] != "making": continue
        if (q["sid"], q["eid"]) in got: q["status"] = "done"
        else:
            q.update(status="failed", tries=q.get("tries", 0) + 1,
                     err=errs.get(q["sid"] + "__" + q["eid"], "雲端處理失敗"))
    queue = [q for q in queue if q["status"] != "done"]
    try:
        arch = jload(P_ARCH, {}); arch.update(archive(newbins)); jsave(P_ARCH, arch, True)
    except Exception as e:
        print("⚠️ 封存失敗（下次再補）", e, file=sys.stderr)
    prune(audio, shows)
    jsave(P_QUEUE, queue, True); jsave(P_AUDIO, audio, True)
    index()

P_ARCH = os.path.join(STATE, "arch.json")

def git(*args, cwd=None, check=True):
    return subprocess.run(["git", *args], cwd=cwd or ROOT, check=check, capture_output=True, text=True).stdout.strip()

def archive(files):
    """把加密音檔（{key: 路徑}）切段 commit 到 arch 分支，回傳 {key: {sha, parts, size}}。永久保存，不受 Pages 1GB 限制。"""
    if not files: return {}
    wt = os.path.join(tempfile.mkdtemp(), "arch")
    have = git("ls-remote", "--heads", "origin", ARCH_BRANCH, check=False)
    if have:
        git("fetch", "--depth=1", "origin", "%s:refs/remotes/origin/%s" % (ARCH_BRANCH, ARCH_BRANCH))
        git("worktree", "add", "-f", "-B", ARCH_BRANCH, wt, "origin/" + ARCH_BRANCH)
    else:
        git("worktree", "add", "-f", "--detach", wt)
        git("checkout", "--orphan", ARCH_BRANCH, cwd=wt)
        git("rm", "-rf", "-q", ".", cwd=wt, check=False)
        open(os.path.join(wt, "README.md"), "w").write("加密音檔封存（AES-GCM），手機 App 解密播放。\n")
    os.makedirs(os.path.join(wt, "a"), exist_ok=True)
    meta = {}
    for key, path in files.items():
        data = open(path, "rb").read()
        n = (len(data) + PART - 1) // PART
        for i in range(n):
            open(os.path.join(wt, "a", "%s.%d" % (key, i)), "wb").write(data[i * PART:(i + 1) * PART])
        meta[key] = {"parts": n, "size": len(data)}
    git("add", "-A", cwd=wt)
    if git("status", "--porcelain", cwd=wt):
        git("-c", "user.name=github-actions[bot]", "-c", "user.email=github-actions[bot]@users.noreply.github.com",
            "commit", "-q", "-m", "封存 %d 集" % len(files), cwd=wt)
        git("push", "-q", "origin", "HEAD:" + ARCH_BRANCH, cwd=wt)
    sha = git("rev-parse", "HEAD", cwd=wt)
    git("worktree", "remove", "--force", wt, check=False)
    for k in meta: meta[k]["sha"] = sha
    print("封存 %d 集 → %s@%s" % (len(meta), ARCH_BRANCH, sha[:8]))
    return meta

def drop(audio, key):
    sid, eid = key.split("__")
    gh("release", "delete-asset", RELEASE, key + ".bin", "-y", check=False)
    if key not in jload(P_ARCH, {}):           # 沒封存的才連字幕一起刪
        try: os.remove(os.path.join(DATA, sid, eid + ".json"))
        except OSError: pass
    audio.pop(key, None)
    print("Pages 移除音檔", key)

def prune(audio, shows):
    sub = {s["sid"] for s in shows if s.get("sub")}
    arch_keys = set(jload(P_ARCH, {}))
    by = {}
    for k, v in audio.items():
        sid, eid = k.split("__")
        r = jload(os.path.join(DATA, sid, eid + ".json"), None)
        if r is None: audio[k] = None; continue
        by.setdefault(sid, []).append((r.get("date", ""), v["made"], k, v))
    for k in [k for k, v in audio.items() if v is None]: drop(audio, k)
    for sid, lst in by.items():                   # 自動做的：每個節目只留最近 KEEP 集；沒在追蹤的不自動留
        lst.sort(reverse=True)
        auto = [x for x in lst if not x[3].get("req")]
        for x in auto[KEEP if sid in sub else 0:]:
            if now() - x[1] > 2 * 86400: drop(audio, x[2])
    total = sum(v["size"] for v in audio.values())
    for k, v in sorted(audio.items(), key=lambda kv: (kv[1].get("req", False), kv[1]["made"])):
        if total <= BUDGET: break
        if now() - v["made"] < 3 * 86400: continue
        total -= v["size"]; drop(audio, k)
    # 沒有加密音檔的舊字幕（舊版、或對不上的）一律移除
    for sid in os.listdir(DATA) if os.path.isdir(DATA) else []:
        d = os.path.join(DATA, sid)
        if sid == "feeds" or not os.path.isdir(d): continue
        for fn in os.listdir(d):
            k2 = sid + "__" + fn[:-5]
            if fn.endswith(".json") and k2 not in audio and k2 not in arch_keys: os.remove(os.path.join(d, fn))

# ── 常出現的詞與句型（跨所有單集）──────────────────────────────────────
PATTERNS = [
    ("when it comes to", "談到…的時候"), ("in terms of", "就…而言"), ("at the end of the day", "說到底、最終"),
    ("the question is whether", "問題在於是否…"), ("it turns out", "結果是、原來"), ("on the other hand", "另一方面"),
    ("to be fair", "說句公道話"), ("the bottom line", "重點是、底線"), ("I would argue", "我會主張"),
    ("going forward", "今後"), ("the reality is", "現實是"), ("what we're seeing", "我們看到的是"),
    ("it's not clear", "還不清楚"), ("the idea that", "…這種想法"), ("the extent to which", "…的程度"),
    ("as opposed to", "而不是、相對於"), ("in the context of", "在…的脈絡下"), ("with respect to", "關於、就…而言"),
    ("in other words", "換句話說"), ("the point is", "重點是"), ("there's a lot of", "有很多…"),
    ("one of the things", "其中一件事"), ("the fact that", "…這個事實"), ("I think the key", "我認為關鍵"),
    ("it depends on", "取決於"), ("make sure that", "確保"), ("comply with", "遵守（法規）"),
    ("is subject to", "受…規範、須受"), ("be held liable", "被追究責任"), ("on behalf of", "代表…"),
    ("due diligence", "盡職調查"), ("a case in point", "一個恰當的例子"), ("by and large", "大體上"),
    ("for the most part", "大部分情況下"), ("at the same time", "同時"), ("more and more", "越來越多"),
    ("the risk is", "風險在於"), ("it raises the question", "這引出一個問題"), ("from a legal perspective", "從法律角度"),
    ("the way I see it", "依我看"), ("I'm curious about", "我很好奇…"), ("walk us through", "帶我們走一遍、說明一下"),
    ("take a step back", "退一步看"), ("push back on", "反駁、抵制"), ("figure out", "弄清楚、想出辦法"),
    ("play a role", "扮演角色"), ("keep in mind", "記住"), ("in the first place", "一開始、根本"),
    ("rule of law", "法治"), ("the burden of proof", "舉證責任"), ("so to speak", "可以這麼說"),
    ("the other side of", "…的另一面"), ("we're going to see", "我們將會看到"), ("there's no question", "毫無疑問"),
]
FUNC = set("""that this with have from they them their there what when where which would could should about
just like really think know going yeah right okay mean kind sort thing things lot people very much also
been were will your into some more than then here because actually well even only other those these being
something someone said says gonna wanna doing make made want back first last good great time year years
today week maybe little pretty sure whether still every always never though through while might must
able again around another both each many most need same such take talk tell used using whole""".split())

CHAT = set("""folks bunch gotten stuff guys basically essentially literally totally definitely obviously actually
curious personally versus helpful awesome amazing excited exciting interesting topic episode podcast conversation
listeners listener everybody welcome thanks thank today tomorrow yesterday honestly anyway somebody anybody
whatever wonderful fantastic incredible incredibly super cool mentioned mention happen happened happening
figure maybe probably hopefully certainly absolutely exactly specifically generally particularly especially
sounds seems looks feels talking saying asking telling thinking getting coming doing having making taking
morning evening night weekend minute minutes second seconds hours couple whole entire com www http https""".split())
DOMAIN = set("""compliance regulation regulator regulators regulatory liability sanction sanctions laundering fraud
fraudster scam scams patent patents copyright trademark litigation lawsuit lawsuits contract contracts privacy
enforcement statute statutory court courts judge judges jurisdiction legislation legislative attorney attorneys
counsel lawyer lawyers firm firms client clients discovery evidence testimony prosecutor prosecution defendant
plaintiff verdict appeal precedent constitutional amendment governance oversight accountability transparency
disclosure audit auditor risk risks crypto cryptocurrency blockchain stablecoin token tokens wallet exchange
payments payment bank banks banking fintech terrorism terrorist financing illicit cartel trafficking
investigation investigator intelligence model models training dataset data algorithm algorithms automation
agent agents infringement licensing license fair-use deepfake deepfakes cybersecurity breach consent
antitrust monopoly competition policy policymakers framework standard standards certification tariff
semiconductor chips compute energy""".split())

def term_tokens(text):
    return [m.group(0) for m in re.finditer(r"[A-Za-z][A-Za-z\-']*[A-Za-z]|[A-Za-z]", text)]

def zf(w):
    try:
        from wordfreq import zipf_frequency
        return zipf_frequency(w, "en")
    except Exception:
        return 3.0

def build_terms(eps):
    zh_cache = jload(os.path.join(STATE, "terms_zh.json"), {})
    stats = {}                 # key → {"df", "tf", "occ":[...], "sf", "caps"}
    for e in eps:
        r = jload(os.path.join(DATA, e["show"], e["eid"] + ".json"), None)
        if not r: continue
        local = {}
        for i, s in enumerate(r["segs"]):
            toks = term_tokens(s["en"])
            lows = [t.lower() for t in toks]
            keys = []
            for t, lw in zip(toks, lows):
                if len(lw) < 5 or "'" in lw or lw in STOP or lw in FUNC or lw in CHAT: continue
                b = lemma(lw)
                if len(b) < 5 or b in FUNC or b in STOP or b in CHAT: continue
                keys.append((b, t, t[0].isupper()))
            pairs = []
            for chunk in re.split(r"[,.;:?!()\[\]\"/—–-]+", s["en"]):
                ct = term_tokens(chunk)
                pairs += list(zip([x.lower() for x in ct], [x.lower() for x in ct[1:]], ct, ct[1:]))
            for a, b2, ta, tb in pairs:
                if len(a) < 3 or len(b2) < 3 or "'" in a + b2: continue
                if a in FUNC or b2 in FUNC or a in STOP or b2 in STOP or a in CHAT or b2 in CHAT: continue
                za, zb = zf(a), zf(b2)
                if max(za, zb) > 5.6 or min(za, zb) > 5.0: continue
                keys.append((a + " " + lemma(b2) if len(b2) > 4 else a + " " + b2, ta + " " + tb, ta[0].isupper() and tb[0].isupper()))
            for k, sf, cap in keys:
                L = local.setdefault(k, {"n": 0, "cap": 0, "sf": sf, "i": []})
                L["n"] += 1; L["cap"] += cap
                if len(L["i"]) < 3: L["i"].append(i)
        for k, L in local.items():
            S = stats.setdefault(k, {"df": 0, "tf": 0, "cap": 0, "sf": L["sf"], "occ": []})
            S["df"] += 1; S["tf"] += L["n"]; S["cap"] += L["cap"]
            if len(S["occ"]) < 8: S["occ"] += [[e["show"], e["eid"], j] for j in L["i"]][:8 - len(S["occ"])]
    nep = max(1, len(eps))
    out = []
    for k, S in stats.items():
        if S["df"] < 2: continue
        if S["cap"] * 2 >= S["tf"]: continue                   # 大多大寫 → 人名、公司名
        dom = any(w in DOMAIN for w in k.split())
        if " " in k:
            if S["tf"] < 3: continue
            z = min(zf(x) for x in k.split())
            if z > 5.0: continue
        else:
            z = zf(k)
            if not (1.5 <= z <= (4.9 if dom else 4.2)): continue
        score = S["df"] * 3 + min(S["tf"], 30) / 3 + (3 if " " in k else 0) + (4.6 - z) + (6 if dom else 0)
        out.append((score, k, S))
    out.sort(key=lambda x: -x[0])
    out = out[:120]
    need = [k for _, k, _ in out if k not in zh_cache]
    for k in need:
        if " " in k: zh_cache[k] = translate(k)
        else:
            m, pos, others = gdict(k)
            alt = [o for o in others.split("、") if len(o) >= 2 and o != m][:2]
            zh_cache[k] = (m + ("；" + "、".join(alt) if alt else "")) if m else ""
    jsave(os.path.join(STATE, "terms_zh.json"), zh_cache, True)
    terms = [{"k": k, "sf": S["sf"].lower() if not S["sf"].isupper() else S["sf"], "zh": tw(zh_cache.get(k, "")),
              "df": S["df"], "tf": S["tf"], "occ": S["occ"]} for _, k, S in out]
    pats = []
    for p, pz in PATTERNS:
        rx = re.compile(r"\b" + re.escape(p).replace("'", "['’]") + r"\b", re.I)
        df, tf, occ = 0, 0, []
        for e in eps:
            r = jload(os.path.join(DATA, e["show"], e["eid"] + ".json"), None)
            if not r: continue
            hit = 0
            for i, s in enumerate(r["segs"]):
                if rx.search(s["en"]):
                    hit += 1
                    if len(occ) < 8 and hit <= 2: occ.append([e["show"], e["eid"], i])
            if hit: df += 1; tf += hit
        if df >= 2 or (df and nep < 4): pats.append({"k": p, "zh": pz, "df": df, "tf": tf, "occ": occ})
    pats.sort(key=lambda x: (-x["df"], -x["tf"]))
    jsave(os.path.join(DATA, "terms.json"), {"updated": utc(), "n": len(eps), "terms": terms, "patterns": pats})
    print("常出現的詞 %d、句型 %d" % (len(terms), len(pats)))

def index():
    shows, audio, arch = load_shows(), jload(P_AUDIO, {}), jload(P_ARCH, {})
    eps = []
    allk = dict((k, dict(v, local=True)) for k, v in audio.items())
    for k, v in arch.items():
        if k not in allk: allk[k] = dict(size=v["size"], req=False, local=False)
    for k, v in allk.items():
        sid, eid = k.split("__")
        r = jload(os.path.join(DATA, sid, eid + ".json"), None)
        if not r: continue
        eps.append({"eid": eid, "show": sid, "guid": r.get("guid", ""), "title": r["title"], "title_zh": r.get("title_zh", ""),
                    "date": r["date"], "total": r["total"], "cut": r.get("cut", False), "n": len(r["segs"]),
                    "nv": len(r.get("voc", [])), "size": v["size"], "req": v.get("req", False), "made": r.get("made", ""),
                    "art": r.get("art", ""), "local": v.get("local", True),
                    "arch": ([arch[k]["sha"], arch[k]["parts"]] if k in arch else None)})
    eps.sort(key=lambda e: e["date"], reverse=True)
    used = {e["show"] for e in eps}
    out = {"updated": utc(),
           "shows": [{k2: s.get(k2, "") for k2 in ("sid", "name", "by", "zh", "apple", "art", "feed", "sub", "df")}
                     for s in shows if s.get("sub") or s["sid"] in used],
           "episodes": eps}
    jsave(os.path.join(DATA, "index.json"), out, True)
    build_terms(eps)
    print("index：%d 集" % len(eps))

def site(outdir):
    if os.path.exists(outdir): shutil.rmtree(outdir)
    os.makedirs(outdir)
    for fn in ("index.html", "sw.js", "toeic.js", "icon180.png", "icon512.png", "art.png"):
        if os.path.exists(os.path.join(ROOT, fn)): shutil.copy(os.path.join(ROOT, fn), outdir)
    shutil.copytree(DATA, os.path.join(outdir, "data"))
    shutil.copy(P_QUEUE, os.path.join(outdir, "data", "queue.json")) if os.path.exists(P_QUEUE) else None
    os.makedirs(os.path.join(outdir, "audio"))
    audio = jload(P_AUDIO, {})
    if audio:
        gh("release", "download", RELEASE, "-D", os.path.join(outdir, "audio"), "-p", "*.bin", "--clobber")
    have = set(os.listdir(os.path.join(outdir, "audio")))
    for k in audio:
        if k + ".bin" not in have: print("⚠️ release 缺少", k, file=sys.stderr)
    for fn in have:
        if fn[:-4] not in audio: os.remove(os.path.join(outdir, "audio", fn))
    sz = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(outdir) for f in fs)
    print("網站大小 %.0f MB" % (sz / 1e6))
    open(os.path.join(outdir, ".nojekyll"), "w").close()

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "index"
    if cmd == "inbox":
        print(json.dumps(inbox(), ensure_ascii=False))
    elif cmd == "one":
        job = json.loads(os.environ["JOB"])
        outdir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "out")
        try:
            one(job, outdir)
        except Exception as e:
            os.makedirs(outdir, exist_ok=True)
            with open(os.path.join(outdir, "%s__%s.err" % (job.get("sid", "x"), job.get("eid", "x"))), "w", encoding="utf-8") as f:
                f.write(str(e)[:300])
            print("失敗：", e, file=sys.stderr)
            raise
    elif cmd == "publish":
        publish(sys.argv[2])
    elif cmd == "site":
        site(sys.argv[2])
    elif cmd == "seed":
        seed()
    else:
        index()
