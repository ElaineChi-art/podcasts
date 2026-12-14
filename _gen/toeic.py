"""多益文法考點（欄位 t）：用 spaCy 句法分析找出每句裡的新制多益 Part 5/6 常考文法，並用原句出一題四選一。
每個考點 = [字元起點, 長度, 代碼, 選項 or None, 正解索引]。只在分析有把握時才標，寧缺勿錯：
選項全部用 lemminflect 變化＋wordfreq 確認是真的英文字，不自己造字。改規則時把 VER 加一，全部重算。"""
import glob, json, os, re, sys, time, zlib
from lemminflect import getInflection, getAllLemmas
from wordfreq import zipf_frequency

VER = 2
ROOT = os.path.join(os.path.dirname(__file__), "..")


def nlp():
    import spacy
    for m in ("en_core_web_trf", "en_core_web_sm"):
        try:
            return spacy.load(m)
        except Exception:
            pass
    raise SystemExit("no spacy model")


def real(w):
    return bool(w) and re.fullmatch(r"[A-Za-z][a-z'-]*", w) and zipf_frequency(w.lower(), "en") >= 2.3


def infl(lemma, tag):
    r = getInflection(lemma, tag)
    return r[0] if r else None


def keepcase(src, w):
    return w[0].upper() + w[1:] if src[:1].isupper() and w else w


def opts(ans, cands):
    """正解＋三個干擾項（去重、必須是真字），回傳 (選項, 正解索引) 或 None。"""
    out = [ans]
    for c in cands:
        if c and c.lower() not in [o.lower() for o in out] and all(real(p) for p in c.split()):
            out.append(c)
        if len(out) == 4:
            break
    if len(out) < 4:
        return None
    # 固定洗牌：依字串長度與字母排序，讓正解位置分散但可重現
    order = sorted(range(4), key=lambda i: (zlib.crc32(out[i].encode()) % 97, out[i]))
    sh = [out[i] for i in order]
    return sh, sh.index(ans)


def verb_forms(tok):
    lem = tok.lemma_.lower()
    return {t: infl(lem, t) for t in ("VB", "VBZ", "VBD", "VBN", "VBG")}, lem


CONJ = {  # 連接詞（接子句） vs 介系詞（接名詞）
    "although": ("contrast", "clause"), "though": ("contrast", "clause"), "despite": ("contrast", "np"),
    "because": ("reason", "clause"), "while": ("time", "clause"), "during": ("time", "np"),
    "unless": ("cond", "clause"),
}
CONJ_Q = {
    ("contrast", "clause"): ["although", "despite", "however", "because of"],
    ("contrast", "np"): ["despite", "although", "however", "because"],
    ("reason", "clause"): ["because", "because of", "despite", "however"],
    ("reason", "np"): ["because of", "because", "although", "however"],
    ("time", "clause"): ["while", "during", "despite", "because of"],
    ("time", "np"): ["during", "while", "although", "because"],
    ("cond", "clause"): ["unless", "despite", "except", "because of"],
}
# 常考介系詞搭配（只收固定、沒有第二種正確介系詞的）
COLLO = {
    ("responsible", "for"), ("interested", "in"), ("depend", "on"), ("rely", "on"), ("according", "to"),
    ("aware", "of"), ("capable", "of"), ("focus", "on"), ("comply", "with"), ("prior", "to"),
    ("regardless", "of"), ("contribute", "to"), ("result", "in"), ("consist", "of"), ("access", "to"),
    ("eligible", "for"), ("familiar", "with"), ("dedicated", "to"), ("committed", "to"), ("insist", "on"),
    ("participate", "in"), ("specialize", "in"), ("invest", "in"), ("subject", "to"), ("benefit", "from"),
    ("apply", "for"), ("account", "for"), ("approve", "of"), ("succeed", "in"), ("respond", "to"),
}
DISC = {"really", "actually", "certainly", "probably", "obviously", "basically", "definitely", "literally", "totally", "absolutely", "simply", "only", "exactly", "especially", "early", "likely", "fairly", "pretty", "currently", "finally", "recently", "particularly", "generally", "personally", "honestly", "hopefully", "essentially", "ultimately", "potentially", "certainly", "clearly", "surely", "apparently", "presumably", "frankly", "seriously", "typically", "usually", "normally", "originally", "initially", "eventually", "already", "nearly", "mostly", "largely", "partly", "merely", "barely", "hardly", "rarely"}
PREPS = ["in", "on", "for", "to", "with", "of", "at", "from"]
GER_VERBS = {"enjoy", "consider", "avoid", "finish", "suggest", "recommend", "keep", "mind", "risk", "deny", "postpone", "delay", "practice", "admit", "quit", "imagine", "involve", "miss", "anticipate"}
INF_VERBS = {"want", "plan", "decide", "hope", "expect", "agree", "refuse", "afford", "manage", "need", "intend", "aim", "fail", "tend", "seem", "promise", "offer", "choose", "wish", "attempt", "strive", "seek"}


def analyse(doc):
    pts = []
    used = set()

    def add(tok_or_span, code, q=None):
        st = tok_or_span.idx if hasattr(tok_or_span, "idx") else tok_or_span.start_char
        ln = len(tok_or_span.text)
        if any(st < u[1] and u[0] < st + ln for u in used):
            return
        used.add((st, st + ln))
        pts.append([st, ln, code] + (list(q) if q else [None, -1]))

    for t in doc:
        lw = t.lower_
        # 1) 被動語態 be + p.p.
        if t.tag_ == "VBN" and t.lemma_ != "be" and any(c.dep_ == "auxpass" for c in t.children):
            f, lem = verb_forms(t)
            if f["VBN"] and f["VBN"].lower() == lw:
                add(t, "pass", opts(t.text, [f["VBG"], f["VB"], f["VBZ"] if f["VBZ"] != f["VB"] else f["VBD"]]))
            continue
        # 2) 主詞動詞一致：主詞中心名詞和動詞中間隔了修飾語（多益最愛的陷阱）
        if t.tag_ in ("VBZ", "VBP") and t.dep_ in ("ROOT", "ccomp", "relcl", "advcl", "conj"):
            subj = [c for c in t.children if c.dep_ == "nsubj" and c.pos_ in ("NOUN", "PROPN")]
            if subj and t.i - subj[0].i >= 3 and subj[0].tag_ in ("NN", "NNS"):
                s0 = subj[0]
                if (s0.tag_ == "NNS") == (t.tag_ == "VBP") and lw not in ("'s", "'re", "'m"):
                    if t.lemma_ == "be":
                        alts = ["is", "are", "being", "be"]
                    elif t.lemma_ == "have":
                        alts = ["has", "have", "having", "to have"]
                    else:
                        f, lem = verb_forms(t)
                        alts = [f["VBZ"], f["VB"], f["VBG"], f["VBN"] if f["VBN"] != f["VBD"] else "to " + lem]
                    alts = [a for a in alts if a and a.lower() != lw]
                    add(t, "sva", opts(t.text, alts))
                    continue
        # 3) 關係代名詞
        if lw in ("who", "which", "whose", "whom") and t.head.dep_ == "relcl":
            add(t, "rel", opts(lw if not t.text[0].isupper() else t.text, [x for x in ("who", "which", "whose", "what", "whom") if x != lw]))
            continue
        if lw == "that" and t.head.dep_ == "relcl" and t.dep_ in ("nsubj", "dobj", "nsubjpass"):
            add(t, "rel", None)
            continue
        # 4) 分詞當形容詞修飾名詞（the report released yesterday / companies using AI）
        if t.dep_ == "acl" and t.tag_ in ("VBN", "VBG") and t.head.pos_ in ("NOUN", "PROPN") and t.i == t.head.i + 1 and not any(c.dep_ in ("aux", "auxpass", "nsubj") for c in t.children):
            f, lem = verb_forms(t)
            other = f["VBG"] if t.tag_ == "VBN" else f["VBN"]
            if f[t.tag_] and f[t.tag_].lower() == lw:
                add(t, "part", opts(t.text, [other, f["VBZ"], "to " + lem]))
            continue
        # 5) 分詞構句（句首 V-ing / p.p. 開頭的副詞子句）
        if t.dep_ == "advcl" and t.tag_ in ("VBG", "VBN") and not any(c.dep_ in ("mark", "nsubj", "aux", "auxpass") for c in t.children) and t.left_edge.i == t.i and (t.i == 0 or doc[t.i - 1].is_punct):
            add(t, "pcon", None)
            continue
        # 6) 介系詞後接動名詞
        if t.tag_ == "VBG" and t.dep_ == "pcomp" and t.head.pos_ == "ADP" and t.head.lower_ != "to" and t.i == t.head.i + 1:
            f, lem = verb_forms(t)
            if f["VBG"] and f["VBG"].lower() == lw:
                add(t, "ger", opts(t.text, ["to " + lem, f["VB"], f["VBN"] if f["VBN"] != f["VB"] else f["VBZ"]]))
            continue
        # 7) 動詞＋動名詞 / 動詞＋不定詞
        if t.dep_ == "xcomp" and t.head.lemma_ in GER_VERBS and t.tag_ == "VBG":
            f, lem = verb_forms(t)
            add(t, "gerv", opts(t.text, ["to " + lem, f["VB"], f["VBN"]]))
            continue
        if t.dep_ == "xcomp" and t.head.lemma_ in INF_VERBS and t.tag_ == "VB":
            to = [c for c in t.children if c.dep_ == "aux" and c.lower_ == "to"]
            if to and to[0].i == t.i - 1:
                f, lem = verb_forms(t)
                span = doc[to[0].i: t.i + 1]
                add(span, "inf", opts(span.text, [f["VBG"], f["VBZ"], f["VBN"] if f["VBN"] != f["VBD"] else f["VBD"]]))
            continue
        # 8) 連接詞 vs 介系詞
        if lw in CONJ:
            sem, kind = CONJ[lw]
            ok = (kind == "clause" and t.dep_ == "mark") or (kind == "np" and t.dep_ == "prep" and any(c.dep_ == "pobj" for c in t.children))
            if lw == "while" and t.dep_ == "mark":
                h = t.head
                if any(c.dep_ in ("nsubj", "nsubjpass") for c in h.children):
                    ok = True
            if ok:
                cand = CONJ_Q[(sem, kind)]
                add(t, "conj", opts(cand[0] if not t.text[0].isupper() else cand[0].capitalize(), [keepcase(t.text, c) for c in cand[1:]]) if cand[0] == lw else None)
            continue
        if lw == "because" and t.i + 1 < len(doc) and doc[t.i + 1].lower_ == "of":
            span = doc[t.i: t.i + 2]
            add(span, "conj", opts(keepcase(t.text, "because of"), [keepcase(t.text, c) for c in ["because", "although", "however"]]))
            continue
        # 9) 詞性：副詞修飾動詞或形容詞（-ly）
        if t.tag_ == "RB" and lw.endswith("ly") and len(lw) > 5 and lw not in DISC and t.dep_ == "advmod" and t.head.pos_ in ("VERB", "ADJ") and abs(t.head.i - t.i) <= 2:
            base = lw[:-2]
            adj = None
            for cand in (base, base[:-1] + "y" if base.endswith("i") else None, base + "le" if base.endswith("b") else None, base[:-2] + "al" if base.endswith("ical") else None):
                if cand and "ADJ" in getAllLemmas(cand) and real(cand):
                    adj = cand
                    break
            if adj:
                nouns = [n for n in (adj + "ness", adj + "ity", (adj[:-1] + "ity") if adj.endswith("e") else None) if n and real(n) and zipf_frequency(n, "en") >= 3]
                more = [n for n in ("more " + adj,) ]
                alts = [adj] + nouns[:1] + (["most " + adj] if not nouns else [])
                alts = (alts + more)[:3]
                add(t, "pos", opts(keepcase(t.text, lw), [keepcase(t.text, a) for a in alts]))
            continue
        # 10) 連綴動詞後用形容詞（remain/seem/become + adj）
        if t.dep_ == "acomp" and t.pos_ == "ADJ" and t.head.lemma_ in ("remain", "seem", "become", "appear", "stay", "sound", "look", "feel", "prove") and real(lw + "ly") and "ADV" not in getAllLemmas(lw):
            add(t, "link", opts(t.text, [lw + "ly", "more " + lw + "ly", lw + "ness" if real(lw + "ness") else "most " + lw + "ly"]))
            continue
        # 11) 比較級 / 最高級
        if t.tag_ in ("JJR", "RBR") and any(c.lower_ == "than" for c in t.subtree) or (t.tag_ in ("JJR", "RBR") and t.i + 1 < len(doc) and doc[t.i + 1].lower_ == "than"):
            lem = t.lemma_.lower()
            sup = infl(lem, "JJS" if t.tag_ == "JJR" else "RBS")
            if lw.startswith("more"):
                continue
            add(t, "comp", opts(t.text, [lem, sup, "more " + lw if real(lw) else None]))
            continue
        if t.lower_ == "than" and t.head.lower_ == "more" and t.head.i >= 1:
            continue
        if t.tag_ == "JJS" and t.i > 0 and doc[t.i - 1].lower_ == "the" and not lw.startswith("most"):
            lem = t.lemma_.lower()
            add(t, "sup", opts(t.text, [lem, infl(lem, "JJR"), "more " + lem]))
            continue
        # 12) 現在完成式 + since / for 一段時間
        if t.tag_ == "VBN" and any(c.dep_ == "aux" and c.lemma_ == "have" and c.tag_ in ("VBP", "VBZ") for c in t.children):
            if any(c.lower_ == "since" for c in t.subtree) or any(c.lower_ == "for" and any(g.like_num or g.lower_ in ("years", "months", "decades", "weeks", "a") for g in c.subtree) for c in t.children if c.dep_ == "prep"):
                aux = [c for c in t.children if c.dep_ == "aux" and c.lemma_ == "have"][0]
                span = doc[aux.i: t.i + 1] if t.i - aux.i <= 2 else t
                f, lem = verb_forms(t)
                add(span, "perf", None)
                continue
        # 13) 假設語氣 if ... would / could
        if lw == "if" and t.dep_ == "mark":
            main = t.head.head
            if any(c.lower_ in ("would", "could", "might") and c.dep_ == "aux" for c in main.children) and t.head.tag_ in ("VBD", "VBP", "VBZ", "VB"):
                add(t, "cond2" if t.head.tag_ == "VBD" or any(c.lower_ == "were" for c in t.head.subtree) else "cond", None)
            continue
        # 14) 固定介系詞搭配
        if t.dep_ == "prep" and t.lower_ in PREPS and (t.head.lemma_.lower(), lw) in COLLO and t.head.i == t.i - 1:
            add(t, "prep", opts(lw, [p for p in PREPS if p != lw][:3] if lw not in ("in", "on", "for") else [p for p in ("to", "with", "of", "in", "on", "for") if p != lw][:3]))
            continue
    RANK = ["sva", "pass", "conj", "rel", "part", "gerv", "inf", "ger", "cond2", "cond", "perf", "comp", "sup", "link", "prep", "pcon", "pos"]
    pts.sort(key=lambda p: (p[3] is None, RANK.index(p[2]) if p[2] in RANK else 99))
    pts = sorted(pts[:2], key=lambda p: p[0])
    return pts


def main():
    only = sys.argv[1:]
    N = nlp()
    tot = 0
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "*", "*.json"))):
        if only and not any(o in f for o in only):
            continue
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        segs = d.get("segs")
        if not isinstance(segs, list) or (d.get("tv") == VER and not only):
            continue
        t0 = time.time()
        k = 0
        for s, doc in zip(segs, N.pipe([s.get("en", "") for s in segs], batch_size=32)):
            try:
                p = analyse(doc)
            except Exception as e:
                p = []
            if p:
                s["t"] = p
                k += len(p)
            else:
                s.pop("t", None)
        d["tv"] = VER
        json.dump(d, open(f, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print(os.path.relpath(f, ROOT), "句", len(segs), "考點", k, "%.0f 秒" % (time.time() - t0), flush=True)
        tot += k
    print("total", tot)


if __name__ == "__main__":
    main()
