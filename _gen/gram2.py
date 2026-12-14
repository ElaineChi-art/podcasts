# -*- coding: utf-8 -*-
"""
句構筆記 v2：產生「直接畫在英文句子上」的手寫標記資料（欄位 n）。

標記法採英文解釋常用的「構文把握」記號（名詞子句／片語［ ］、形容詞修飾（ ）、副詞修飾〈 〉，
字底下寫 S V O C；從屬子句裡的成分用小寫 s v o c）：
  n = {
    "l": [[start, len, lab, lvl, tip], ...]   # 字底下的小標：主/動/受/補（lvl 0 主句、1 子句），tip=時態等
    "u": [[start, len, kind], ...]            # 主句主幹畫線：S 單線、V 雙線、O 單線、C 虛線
    "b": [[kind, start, end, note], ...]      # 括號：N［名詞子句/片語］ J（形容詞修飾） A〈副詞修飾〉
    "k": [[start, len], ...]                  # 連接詞／關係詞畫圈
  }
所有位置都是原句 seg.en 的字元位置，前端直接照原句切，不改動英文。
"""
import os, re
import spacy

MODEL = os.environ.get("GRAM_MODEL", "en_core_web_trf")
try:
    NLP = spacy.load(MODEL)
except Exception:
    NLP = spacy.load("en_core_web_sm")

SUBJ = {"nsubj", "nsubjpass", "expl"}
CSUBJ = {"csubj", "csubjpass"}
OBJ = {"dobj", "obj"}
IOBJ = {"dative"}
COMP = {"attr", "acomp", "oprd"}
CLAUSE_DEPS = {"ccomp", "xcomp", "csubj", "csubjpass", "advcl", "relcl", "acl", "pcomp"}
WH = {"WDT", "WP", "WP$", "WRB"}
SUBORD = {"because": "原因", "since": "原因/時間", "as": "原因/時間", "when": "時間", "whenever": "時間",
          "while": "時間/對比", "if": "條件", "unless": "條件", "although": "讓步", "though": "讓步",
          "even": "讓步", "after": "時間", "before": "時間", "until": "時間", "till": "時間",
          "once": "時間", "whereas": "對比", "so": "目的/結果", "whether": "條件"}


def sub_ids(t):
    return [x.i for x in t.subtree]


def char_span(doc, a, b):
    st = doc[a].idx
    return st, doc[b].idx + len(doc[b].text)


def verb_group(v):
    """動詞群：本動詞＋助動詞＋否定＋片語動詞的介副詞。"""
    ids = {v.i}
    for c in v.children:
        if c.dep_ in ("aux", "auxpass", "neg") or (c.dep_ == "prt" and c.i > v.i):
            ids.add(c.i)
    return sorted(ids)


MODAL = {"must": "必須", "can": "能/可以", "could": "可能/能", "should": "應該", "may": "可能/可以",
         "might": "可能", "would": "會(假設)", "'d": "會(假設)", "ca": "能/可以", "wo": "會"}


def tense_of(v, doc):
    if v.tag_ in ("VB", "VBG", "VBN") and not any(c.dep_ in ("aux", "auxpass") and c.tag_ != "TO" for c in v.children):
        return ""                                  # 不定詞、動名詞、分詞：沒有時態
    grp = [doc[i] for i in verb_group(v)]
    aux = [t for t in grp if t.i != v.i and t.dep_ in ("aux", "auxpass") and t.tag_ != "TO"]
    lw = [a.text.lower() for a in aux] + [a.lemma_.lower() for a in aux]
    passive = any(a.dep_ == "auxpass" for a in aux) and v.lemma_ != "be"
    tags = []
    if any(w in lw for w in ("will", "'ll", "shall")):
        tags.append("未來")
    elif any(w in lw for w in MODAL):
        tags.append(next(MODAL[w] for w in lw if w in MODAL))
    elif any(a.tag_ == "VBD" for a in aux) or (not aux and v.tag_ == "VBD"):
        tags.append("過去")
    elif aux or v.tag_ in ("VBZ", "VBP"):
        tags.append("現在")
    perfect_aux = any(a.lemma_ == "have" or a.text.lower() in ("have", "has", "had", "'ve", "'d") for a in aux)
    been = any(a.text.lower() == "been" for a in aux) or v.text.lower() == "been"
    if (perfect_aux and (v.tag_ == "VBN" or been)) or (been and any(a.text.lower() == "'s" for a in aux)):
        tags.append("完成")
    if any(a.lemma_ == "be" and a.dep_ == "aux" for a in aux) and v.tag_ == "VBG":
        tags.append("進行")
    if passive:
        tags.append("被動")
    if tags and tags[0] == "現在" and len(tags) > 1:
        tags = tags[1:]                        # 「現在」太常見，只在有其他資訊時省略
    out = "".join(tags[:1]) + ("·" + "·".join(tags[1:]) if len(tags) > 1 else "")
    return "" if out == "現在" else out


def is_imperative(root, doc):
    if root.tag_ != "VB" or root.dep_ != "ROOT":
        return False
    if any(c.dep_ in SUBJ | CSUBJ for c in root.children):
        return False
    if any(c.dep_ == "aux" for c in root.children):
        return False
    first = next((t for t in doc if not t.is_punct and t.dep_ not in ("intj", "discourse")), None)
    return first is not None and (first.i == root.i or (first.dep_ in ("advmod", "neg") and first.i < root.i))


def analyse(text):
    if not text or len(text) > 600:
        return None
    doc = NLP(text)
    toks = [t for t in doc if not t.is_space]
    if len(toks) < 3:
        return None
    labels, unders, brackets, circles = [], [], [], []
    chain_next = {}  # 半助動詞（be going to 等）：前一個動詞 → 後面的動詞

    def add_bracket(kind, a, b, note):
        if b < a:
            return
        st, en = char_span(doc, a, b)
        # 句尾標點不包進括號
        while en > st and text[en - 1] in ",.;:?!":
            en -= 1
        if en - st < 2:
            return
        for x in brackets:      # 完全相同的範圍只留一個
            if x[1] == st and x[2] == en:
                return
        brackets.append([kind, st, en, note])

    def label(tok_ids, lab, lvl, tip="", under=None):
        ids = sorted(tok_ids)
        if not ids:
            return
        runs, cur = [], [ids[0]]
        for i in ids[1:]:
            if i == cur[-1] + 1: cur.append(i)
            else: runs.append(cur); cur = [i]
        runs.append(cur)
        for j, r in enumerate(runs):
            st, en = char_span(doc, r[0], r[-1])
            if any(not (en <= x[0] or st >= x[0] + x[1]) for x in labels):
                continue                                   # 已經有標的字不再疊標
            labels.append([st, en - st, lab, lvl, tip if j == 0 else ""])
            if under and lvl == 0:
                unders.append([st, en - st, under])

    def head_phrase(t):
        """名詞片語的「本體」：去掉後面的修飾（介系詞片語、關係子句、同位語、分詞片語）。"""
        cut = [c for c in t.children if c.i > t.i and c.dep_ in ("prep", "relcl", "acl", "appos", "punct", "cc", "conj", "advcl")]
        ids = set(sub_ids(t))
        for c in cut:
            ids -= set(sub_ids(c))
        ids = sorted(i for i in ids if not doc[i].is_punct)
        # 只取連續的一段（含 t）
        lo = hi = t.i
        s = set(ids)
        while lo - 1 in s:
            lo -= 1
        while hi + 1 in s:
            hi += 1
        return list(range(lo, hi + 1))

    def mark_modifiers(t, lvl):
        """名詞後面的修飾 → （ ）；動詞的介系詞片語/副詞子句 → 〈 〉。遞迴處理。"""
        for c in t.children:
            if c.dep_ in ("relcl", "acl"):
                a, b = min(sub_ids(c)), max(sub_ids(c))
                add_bracket("J", a, b, "修飾 " + t.text)  # 關係子句／分詞片語修飾前面的名詞
                clause(c, 1)
            elif c.dep_ == "appos":
                a, b = min(sub_ids(c)), max(sub_ids(c))
                add_bracket("J", a, b, "＝" + " ".join(doc[i].text for i in head_phrase(t)[-2:]))
                mark_modifiers(c, lvl)
            elif c.dep_ == "prep" and c.i > t.i and t.pos_ in ("NOUN", "PROPN", "PRON", "NUM", "ADJ"):
                a, b = min(sub_ids(c)), max(sub_ids(c))
                if b - a >= 1:
                    add_bracket("J", a, b, "")
                for g in c.children:
                    if g.dep_ == "pobj":
                        mark_modifiers(g, lvl)
            elif c.dep_ == "conj" and c.pos_ in ("NOUN", "PROPN", "PRON"):
                mark_modifiers(c, lvl)

    def arg_phrase(c, lab, lvl, under):
        """S / O / C：標在本體上，後面的修飾加括號。"""
        hp = head_phrase(c)
        label(hp, lab, lvl, "", under)
        mark_modifiers(c, lvl)
        for cj in [x for x in c.children if x.dep_ == "conj"]:   # A and B 兩個都標
            hp2 = head_phrase(cj)
            label(hp2, lab, lvl, "", under)

    def semimodal(v):
        """be going to／have to／used to／ought to：回傳 (後面的動詞, 說明)。"""
        c = next((x for x in v.children if x.dep_ == "xcomp" and x.i > v.i
                  and any(t.tag_ == "TO" for t in x.children)), None)
        if c is None:
            return None, ""
        if v.lemma_ == "go" and v.tag_ == "VBG" and any(x.lemma_ == "be" and x.dep_ == "aux" for x in v.children):
            return c, "未來(be going to)"
        if v.lemma_ == "have" and v.i + 1 < len(doc) and doc[v.i + 1].tag_ == "TO":
            return c, "必須(have to)"
        if v.lemma_ == "use" and v.tag_ == "VBD" and v.i + 1 < len(doc) and doc[v.i + 1].tag_ == "TO":
            return c, "過去習慣(used to)"
        return None, ""

    def clause(v, lvl, imperative=False):
        vg = verb_group(v)
        chain, tips, cur = [v], [], v
        while True:
            nx, t = semimodal(cur)
            if nx is None:
                break
            chain_next[cur.i] = nx
            vg += [x.i for x in nx.children if x.tag_ == "TO" or x.dep_ in ("aux", "neg")] + verb_group(nx)
            tips.append(t); chain.append(nx); cur = nx
        if v.pos_ in ("VERB", "AUX"):
            tip = "祈使" if imperative else tense_of(v, doc)
            if tips:
                tip = ("過去 " if tip.startswith("過去") and v.lemma_ != "use" else "") + "＋".join(tips)
            label(sorted(set(vg)), "動", lvl, tip.strip(), "V")
            for extra in chain[1:]:
                clause_args(extra, lvl)
        else:
            # 名詞/形容詞當中心（例如 be 動詞被當成 cop）——找 cop
            cop = [c for c in v.children if c.dep_ == "cop"]
            if cop:
                label([cop[0].i], "動", lvl, tense_of(cop[0], doc), "V")
        clause_args(v, lvl)

    def clause_args(v, lvl):
        expl = any(c.dep_ == "expl" for c in v.children)
        for c in v.children:
            d = c.dep_
            if d == "expl":
                continue
            if expl and d == "attr":
                arg_phrase(c, "主", lvl, "S")          # there is/are 後面的才是真正的主詞
                continue
            if d in SUBJ:
                if c.tag_ in WH or c.text.lower() in ("that", "which", "who", "whom", "whose"):
                    if lvl > 0 and v.dep_ in ("relcl",):
                        label([c.i], "主", lvl)
                        circles.append([c.idx, len(c.text)])
                        continue
                arg_phrase(c, "主", lvl, "S")
            elif d in CSUBJ:
                a, b = min(sub_ids(c)), max(sub_ids(c))
                add_bracket("N", a, b, "子句當主詞" if any(x.dep_ in SUBJ for x in c.children)
                            else "動名詞當主詞" if c.tag_ == "VBG" else "不定詞當主詞" if doc[a].tag_ == "TO" else "當主詞")
                clause(c, lvl + 1)
            elif d in OBJ:
                if c.tag_ in WH and lvl > 0:
                    label([c.i], "受", lvl)
                    circles.append([c.idx, len(c.text)])
                    continue
                arg_phrase(c, "受", lvl, "O")
            elif d in IOBJ:
                arg_phrase(c, "受", lvl, "O")
            elif d in COMP:
                if c.pos_ in ("VERB",) and any(x.dep_ in ("aux",) for x in c.children):
                    continue
                arg_phrase(c, "補", lvl, "C")
            elif d in ("ccomp", "xcomp"):
                a, b = min(sub_ids(c)), max(sub_ids(c))
                if c.pos_ == "ADJ" or (c.pos_ in ("NOUN", "PROPN") and d == "xcomp"):
                    sm = next((x for x in c.children if x.dep_ in SUBJ), None)
                    if sm is not None:                      # make/keep/hold + 受詞 + 補語（小子句）
                        arg_phrase(sm, "受", lvl, "O")
                        label([c.i], "補", lvl, "", "C")
                        continue
                    label(head_phrase(c), "補", lvl, "", "C")
                    mark_modifiers(c, lvl)
                    continue
                has_s = any(x.dep_ in SUBJ for x in c.children)
                to = any(x.tag_ == "TO" for x in c.children) or doc[a].tag_ == "TO"
                if c in chain_next.values():
                    continue                                   # be going to／have to 已經併進動詞
                if a > v.i or has_s:
                    if has_s and v.lemma_ in ("let", "make", "have", "help", "see", "watch", "hear", "feel") and c.tag_ == "VB" and not to:
                        note = "受詞＋原形動詞"
                    elif has_s:
                        note = "子句當補語" if v.lemma_ == "be" else "子句當受詞"
                    elif to:
                        note = "不定詞當補語" if v.lemma_ in ("be", "seem", "appear", "tend", "happen") else "不定詞當受詞"
                    elif c.tag_ == "VBG":
                        note = "動名詞當受詞"
                    else:
                        note = ""
                    add_bracket("N", a, b, note)
                else:
                    add_bracket("N", a, b, "")
                clause(c, lvl + 1)
            elif d == "advcl":
                a, b = min(sub_ids(c)), max(sub_ids(c))
                mk = next((x for x in c.children if x.dep_ in ("mark", "advmod") and x.i < c.i and x.text.lower() in SUBORD), None)
                kind = SUBORD.get(mk.text.lower(), "") if mk is not None else SUBORD.get(doc[a].text.lower(), "")
                if not kind and c.tag_ == "VBG":
                    kind = "分詞構句"
                elif not kind and doc[a:b + 1].text.lower().startswith(("to be honest", "to be fair", "to be clear", "to be sure", "to be frank", "to put it")):
                    kind = "插入語"
                elif not kind and doc[a].tag_ == "TO":
                    kind = "目的"
                add_bracket("A", a, b, kind)
                clause(c, lvl + 1)
            elif d == "prep":
                a, b = min(sub_ids(c)), max(sub_ids(c))
                if b - a >= 1:
                    add_bracket("A", a, b, "")
                for g in c.children:
                    if g.dep_ == "pobj":
                        mark_modifiers(g, lvl)
                    if g.dep_ == "pcomp" and g.pos_ in ("VERB", "AUX"):
                        clause(g, lvl + 1)
            elif d == "agent":
                a, b = min(sub_ids(c)), max(sub_ids(c))
                add_bracket("A", a, b, "動作者")
                for g in c.children:
                    if g.dep_ == "pobj":
                        mark_modifiers(g, lvl)
            elif d in ("npadvmod",) and len(sub_ids(c)) > 1:
                a, b = min(sub_ids(c)), max(sub_ids(c))
                add_bracket("A", a, b, "")
            elif d == "conj" and c.pos_ in ("VERB", "AUX"):
                clause(c, lvl)
            elif d in ("mark",):
                circles.append([c.idx, len(c.text)])
        for c in v.children:
            if c.dep_ == "cc" and c.i > 0:
                circles.append([c.idx, len(c.text)])

    root = next((t for t in doc if t.dep_ == "ROOT"), None)
    if root is None:
        return None
    if root.pos_ not in ("VERB", "AUX") and not any(c.dep_ == "cop" for c in root.children):
        return None          # 不是完整句子（片語、招呼語），不硬標
    clause(root, 0, is_imperative(root, doc))
    # 關係詞（that/which/who）畫圈
    for t in doc:
        if t.tag_ in WH and t.head.dep_ in ("relcl",) and not any(c[0] == t.idx for c in circles):
            circles.append([t.idx, len(t.text)])
    if not any(l[2] == "動" and l[3] == 0 for l in labels):
        return None
    labels = dedupe(labels, key=lambda x: (x[0], x[1], x[3]))
    unders = dedupe(unders, key=lambda x: (x[0], x[1]))
    circles = dedupe(circles, key=lambda x: (x[0],))
    brackets.sort(key=lambda x: (x[1], -x[2]))
    # 邊聽邊看：括號最多兩層；第二層只留有說明的（子句、修飾誰），小介系詞片語不再加括號
    keep = []
    for x in brackets:
        depth = sum(1 for y in brackets if y is not x and y[1] <= x[1] and x[2] <= y[2] and (y[1], y[2]) != (x[1], x[2]))
        if depth == 0 or (depth == 1 and x[3]):
            keep.append(x)
    brackets = keep
    labels = [x for x in labels if x[3] <= 1]
    return {"l": labels, "u": unders, "b": brackets, "k": circles}


def dedupe(xs, key):
    seen, out = set(), []
    for x in xs:
        k = key(x)
        if k in seen:
            continue
        seen.add(k)
        out.append(x)
    return out


def show(text):
    """終端機預覽（測試用）。"""
    n = analyse(text)
    if not n:
        return text + "\n   （不標）"
    ins = {}
    op = {"N": "[", "J": "(", "A": "<"}
    cl = {"N": "]", "J": ")", "A": ">"}
    for k, st, en, note in n["b"]:
        ins.setdefault(st, []).append(op[k] + (note + ":" if note else ""))
        ins.setdefault(en, []).insert(0, cl[k])
    out = ""
    for i, ch in enumerate(text + " "):
        if i in ins:
            out += "".join(ins[i])
        out += ch
    labs = "  ".join("%s=%s%s%s" % (text[s:s + l], lab, "'" if lv else "", ("(" + tip + ")") if tip else "") for s, l, lab, lv, tip in sorted(n["l"]))
    circ = ",".join(text[s:s + l] for s, l in n["k"])
    return out.strip() + "\n   " + labs + ("   ◯" + circ if circ else "")


if __name__ == "__main__":
    import sys, json
    for line in sys.stdin:
        line = line.strip()
        if line:
            print(show(line))
