"""為每集每句加句構標記 g（主詞/動詞/受詞/補語/副詞可遮/名詞子句/形容詞子句/連接詞＋主幹）。只補沒有 g 的句子。"""
import glob, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import gram  # noqa: E402
ROOT = os.path.join(os.path.dirname(__file__), "..")
tot = 0
for f in sorted(glob.glob(os.path.join(ROOT, "data", "*", "*.json"))):
    try: d = json.load(open(f, encoding="utf-8"))
    except Exception: continue
    segs = d.get("segs")
    if not isinstance(segs, list): continue
    n = 0
    for s in segs:
        if "g" in s or not s.get("en"): continue
        try: g = gram.analyse(s["en"])
        except Exception: g = None
        s["g"] = g or 0; n += 1
    if n:
        json.dump(d, open(f, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print(os.path.relpath(f, ROOT), "句構", n, flush=True); tot += n
print("total", tot)
