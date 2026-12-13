"""補齊所有已發布集數：空白中文句、標題/簡介中文、每集單字字典 lex（點字查詢不用連網）。
用法：python3 _gen/fill.py [--check]   --check 只報告缺漏，缺漏>0 時 exit 1"""
import glob, json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from tools import tr_many, translate, tr_words  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*[A-Za-z]|[A-Za-z]")

def norm(w):
    return w.replace("’", "'").strip("'-").lower()

def gaps(d):
    segs = d.get("segs") or []
    miss = [i for i, s in enumerate(segs) if s.get("en", "").strip() and not (s.get("zh") or "").strip()]
    words = {norm(w) for s in segs for w in WORD.findall(s.get("en", ""))}
    words = {w for w in words if len(w) > 1}
    lex = d.get("lex") or {}
    return miss, sorted(w for w in words if w not in lex)

def main(check=False):
    bad = 0
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "*", "*.json"))):
        if os.path.basename(f) in ("index.json",): continue
        try: d = json.load(open(f, encoding="utf-8"))
        except Exception: continue
        if not isinstance(d.get("segs"), list): continue
        miss, nolex = gaps(d)
        name = os.path.relpath(f, ROOT)
        if check:
            print(f"{name}: 缺中文 {len(miss)} 句、字典缺 {len(nolex)} 字"); bad += len(miss); continue
        changed = False
        if miss:
            zh = tr_many([d["segs"][i]["en"] for i in miss])
            for i, z in zip(miss, zh):
                if z: d["segs"][i]["zh"] = z; changed = True
        if not d.get("title_zh") and d.get("title"):
            d["title_zh"] = translate(d["title"]); changed = True
        if not d.get("desc_zh") and d.get("desc"):
            d["desc_zh"] = translate(d["desc"][:500]); changed = True
        if nolex:
            lex = d.get("lex") or {}
            lex.update(tr_words(nolex)); d["lex"] = lex; changed = True
        m2, l2 = gaps(d); bad += len(m2)
        print(f"{name}: 中文 {len(miss)}→{len(m2)} 缺、字典 {len(nolex)}→{len(l2)} 缺", flush=True)
        if changed:
            json.dump(d, open(f, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return bad

if __name__ == "__main__":
    n = main("--check" in sys.argv)
    sys.exit(1 if n and "--check" in sys.argv else 0)
