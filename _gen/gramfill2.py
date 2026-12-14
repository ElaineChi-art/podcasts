"""句構筆記 v2（欄位 n）：每集每句直接畫在英文上的標記。模型或規則更新時改 VER，全部重算。"""
import glob, json, os, sys, time
sys.path.insert(0, os.path.dirname(__file__))
import gram2  # noqa: E402
VER = 4
ROOT = os.path.join(os.path.dirname(__file__), "..")
only = sys.argv[1:]
tot = 0
for f in sorted(glob.glob(os.path.join(ROOT, "data", "*", "*.json"))):
    if only and not any(o in f for o in only): continue
    try: d = json.load(open(f, encoding="utf-8"))
    except Exception: continue
    segs = d.get("segs")
    if not isinstance(segs, list) or (d.get("nv") == VER and d.get("nm") == gram2.NLP.meta.get("name", "")) and not only: continue
    t0 = time.time()
    texts = [s.get("en", "") for s in segs]
    for s, t in zip(segs, texts):
        try: n = gram2.analyse(t)
        except Exception: n = None
        if n: s["n"] = n
        else: s.pop("n", None)
        s.pop("g", None)                       # 舊版方塊標記不再使用
    d["nv"] = VER; d["nm"] = gram2.NLP.meta.get("name", "")
    json.dump(d, open(f, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(os.path.relpath(f, ROOT), "句構筆記", len(segs), "句 %.0f 秒" % (time.time() - t0), flush=True); tot += len(segs)
print("total", tot)
