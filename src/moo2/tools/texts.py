# 訳を集める: text/out/*.json（id → 訳）と text/fix.json（直し。id か英文 → 訳）→ {id: 訳}
#  同じ英文は同じ訳にそろえる（最初に見つかった訳。fix.json に英文で書いたものが優先）
import os, json, glob, re
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))


def load_src():
    return json.load(open(os.path.join(ROOT, 'text', 'src.json'), encoding='utf-8'))


def load():
    src = load_src()
    tr = {}
    for p in sorted(glob.glob(os.path.join(ROOT, 'text', 'out', '*.json'))):
        try:
            d = json.load(open(p, encoding='utf-8'))
        except Exception as ex:
            print('bad json', p, ex); continue
        for k, v in d.items():
            if isinstance(v, str) and k not in tr: tr[k] = v
    fix = {}
    p = os.path.join(ROOT, 'text', 'fix.json')
    if os.path.exists(p): fix = json.load(open(p, encoding='utf-8'))
    by_en = {}
    for e in src:
        t = tr.get(e['id'])
        if t is not None and e['en'] not in by_en: by_en[e['en']] = t
    out = {}
    for e in src:
        t = fix.get(e['id'])
        if t is None: t = fix.get('EN:' + e['en'])
        if t is None: t = tr.get(e['id'])
        if t is None: t = by_en.get(e['en'])
        if t is not None: out[e['id']] = t
    return src, out


if __name__ == '__main__':
    src, out = load()
    print('src', len(src), 'translated', len(out))
