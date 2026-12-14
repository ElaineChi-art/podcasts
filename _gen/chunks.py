"""電影字幕式對齊：把長句切成意群（一行字幕的長度），每段配自己的中文。
寫入每句 s['c'] = [[起始字序, 中文], ...]（只有切成 ≥2 段的句子才有）；短句沿用整句中文。
用法：python3 _gen/chunks.py [只處理檔名含此字串的檔]"""
import json, os, re, sys, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tools import tr_many
VER = 1
MAX, MIN = 11, 3
_NLP = None
def nlp():
    global _NLP
    if _NLP is None:
        import spacy
        try: _NLP = spacy.load(os.environ.get("GRAM_MODEL", "en_core_web_trf"))
        except Exception: _NLP = spacy.load("en_core_web_sm")
    return _NLP
CL = {'relcl', 'ccomp', 'advcl', 'acl', 'csubj', 'xcomp', 'parataxis'}
def split(en, doc=None):
    """意群切點（字序）。好切點＝子句開頭、對等連接詞＋子句、逗號後、長介系詞片語開頭；沒有好切點才硬切。"""
    ws = en.split(' '); n = len(ws)
    if n <= 9: return [0]
    doc = doc or nlp()(en)
    starts, pos = [], 0
    for w in ws: starts.append(pos); pos += len(w) + 1
    def wi(c):
        k = 0
        while k + 1 < n and starts[k + 1] <= c: k += 1
        return k
    score = [0] * n                      # 在第 j 個字前面切的好壞
    for t in doc:
        if t.dep_ in CL and t.left_edge.i > 0:
            k = wi(t.left_edge.idx)
            if starts[k] == t.left_edge.idx: score[k] = max(score[k], 3)
        j = wi(t.idx)
        if j == 0 or starts[j] != t.idx: continue
        if t.dep_ == 'cc' and t.head.pos_ in ('VERB', 'AUX'): score[j] = max(score[j], 3)
        if t.dep_ in ('mark',) or (t.tag_ in ('WDT', 'WP', 'WRB') ): score[j] = max(score[j], 3)
        if t.dep_ == 'prep' and t.head.pos_ in ('VERB', 'AUX', 'NOUN'): score[j] = max(score[j], 2)
        if t.dep_ == 'cc': score[j] = max(score[j], 2)
    for j in range(1, n):
        if re.search(r'[,;:—–]$', ws[j - 1]): score[j] = max(score[j], 4)
    cuts, st = [0], 0
    while True:
        best = None
        for j in range(st + MIN, min(n - MIN + 1, st + MAX + 1)):
            need = 4 if j - st < 5 else 3 if j - st < 8 else 2
            if score[j] >= need: best = j; break
        if best is None and n - st > MAX + 2:
            hi = min(n - MIN, st + MAX)                       # 硬切：往回找最好的
            best = max(range(st + 5, hi + 1), key=lambda j: (score[j], j))
        if best is None: break
        cuts.append(best); st = best
    return cuts
def chunk_segs(segs):
    """把一批句子切意群並翻譯，寫入 s['c']；回傳未翻譯段數（給分段平行處理直接呼叫）。"""
    need, where = [], []
    docs = list(nlp().pipe([x['en'] for x in segs], batch_size=64))
    for i, s in enumerate(segs):
        cuts = split(s['en'], docs[i]); s.pop('c', None)
        if len(cuts) < 2: continue
        ws = s['en'].split(' ')
        for k, a in enumerate(cuts):
            b = cuts[k + 1] if k + 1 < len(cuts) else len(ws)
            need.append(' '.join(ws[a:b])); where.append((i, a))
    zh = tr_many(need)
    tmp = {}
    for (i, a), z in zip(where, zh): tmp.setdefault(i, []).append([a, z])
    for i, c in tmp.items():
        if all(z for _, z in c): segs[i]['c'] = c
    return sum(1 for z in zh if not z)

def main():
    pat = sys.argv[1] if len(sys.argv) > 1 else ''
    files = [f for f in sorted(glob.glob('data/*/*.json')) if pat in f and '/index' not in f]
    for f in files:
        d = json.load(open(f))
        if not isinstance(d, dict) or 'segs' not in d: continue
        if d.get('cv') == VER and not pat: continue
        need, where = [], []
        docs = list(nlp().pipe([x['en'] for x in d['segs']], batch_size=64))
        for i, s in enumerate(d['segs']):
            cuts = split(s['en'], docs[i]); s.pop('c', None)
            if len(cuts) < 2: continue
            ws = s['en'].split(' ')
            for k, a in enumerate(cuts):
                b = cuts[k + 1] if k + 1 < len(cuts) else len(ws)
                need.append(' '.join(ws[a:b])); where.append((i, a))
        zh = tr_many(need)
        bad = sum(1 for z in zh if not z)
        tmp = {}
        for (i, a), z in zip(where, zh): tmp.setdefault(i, []).append([a, z])
        for i, c in tmp.items():
            if all(z for _, z in c): d['segs'][i]['c'] = c      # 有任何一段沒翻到就整句退回整句中文，不留空白
        d['cv'] = VER
        json.dump(d, open(f, 'w'), ensure_ascii=False, separators=(',', ':'))
        print(f, '句', len(d['segs']), '切段句', len(tmp), '段', len(need), '未翻', bad, flush=True)
if __name__ == '__main__': main()
