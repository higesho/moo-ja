# 1.51 の文の LBX（版違い）から文を取り出し、今の訳で埋まらない英文を数える / 一覧にする
#  python tools/var150.py [list GROUPS]
import sys, os, json, collections, struct
sys.path.insert(0, os.path.dirname(__file__))
import lbx, texts
from extract import SPECS, entries_of, ident, tok, is_text
from lbx150 import variants, G150
FILES = set(s[1] for s in SPECS)
def var_items():
    """[(variant label, fn, path, [(id, en)])]"""
    out = []
    for (fn, crc), ps in variants().items():
        if fn not in FILES: continue
        p = os.path.join(G150, ps[0])
        lang = [x for x in ('de', 'fr', 'es', 'it') if x in ps[0].replace(os.sep, '/').split('/')]
        if lang: continue
        ents = lbx.read(p)[2]
        its = []
        for spec in SPECS:
            if spec[1] != fn: continue
            try: got = entries_of(spec, ents)
            except (IndexError, struct.error): print('!! %s: spec %s does not fit' % (ps[0], spec[0])); continue
            for en, i, pos, size, b in got:
                if is_text(b): its.append((ident(spec, en, i), tok(b), size))
        out.append(('%s@%08x' % (fn, crc), fn, p, ps, its))
    return out
if __name__ == '__main__':
    src, tr = texts.load()
    srcmap = {x['id']: x['en'] for x in src}
    known = {}
    for x in src:
        if x['id'] in tr: known.setdefault(x['en'], tr[x['id']])
    allnew = collections.OrderedDict()
    for lab, fn, p, ps, its in var_items():
        new = [(i, e) for i, e, s in its if e not in known]
        print('%-24s %-40s strings %5d new %4d chars %6d' % (lab, ps[0][:40], len(its), len(new), sum(len(e) for i, e in new)))
        for i, e in new: allnew.setdefault(e, []).append((lab, i))
    print('unique new', len(allnew), 'chars', sum(len(e) for e in allnew))


def norm(e):
    """空白の数・文末の句点・大文字小文字だけの違いを無視する（記号や数は違いとして残す）"""
    import re
    e = re.sub(r'(\{20\}| )+', ' ', e)
    return e.replace(' .', '.').strip().rstrip('.').lower()


def classify(scope=None):
    """新しい英文 → ('norm', 訳) 正規化で一致 / ('near', 元の id, 元の英文, 比) / ('new',)"""
    import difflib
    src, tr = texts.load()
    known = {}; knorm = {}; byid = {x['id']: x for x in src}
    for x in src:
        if x['id'] in tr:
            known.setdefault(x['en'], tr[x['id']]); knorm.setdefault(norm(x['en']), tr[x['id']])
    res = collections.OrderedDict()
    for lab, fn, p, ps, its in var_items():
        if scope and not any(ps[0].startswith(s) for s in scope): continue
        for i, e, size in its:
            if e in known or e in res: continue
            if norm(e) in knorm: res[e] = ('norm', knorm[norm(e)], i, lab); continue
            o = byid.get(i)
            r = difflib.SequenceMatcher(None, o['en'], e).ratio() if o else 0
            res[e] = ('near', i, o['en'] if o else None, round(r, 3), lab) if o else ('new', i, lab)
    return res
