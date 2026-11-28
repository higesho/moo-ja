# 1.51 の改造（ICE・VDC・120）が書き換えた英文を、text/src150.json の後ろに足して、翻訳用に小分けにする
#  今ある要素とキーはそのまま（out150 の訳とずれないように）。新しい要素は今の最大のキーの次から番号を付ける
#  → text/src150.json（追記）, text/chunks150/NN.json（続きの番号）
import sys, os, json, glob
sys.path.insert(0, os.path.dirname(__file__))
import var150, texts
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SCOPE = [os.path.join('mods', m) for m in ('ice', 'vdc', '120')]
LIMIT = 14000

if __name__ == '__main__':
    src, tr = texts.load()
    byid = {x['id']: x for x in src}
    p = os.path.join(ROOT, 'text', 'src150.json')
    items = json.load(open(p, encoding='utf-8'))
    have = {it['en'] for it in items}
    k = max(int(it['key'][1:]) for it in items) + 1
    res = var150.classify(SCOPE)
    new = []
    for e, v in res.items():
        if e in have: continue
        it = {'key': 'V%04d' % k, 'en': e, 'kind': v[0]}
        k += 1
        if v[0] == 'norm': it['ja'] = v[1]; it['id'] = v[2]
        else:
            it['id'] = v[1]
            o = byid.get(v[1])
            it['old_en'] = o['en'] if o else None
            it['old_ja'] = tr.get(v[1]) if o else None
            it['note'] = o['note'] if o else ''
        o = byid.get(it['id']); it['max'] = o['max'] if o else None
        new.append(it)
    json.dump(items + new, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    cd = os.path.join(ROOT, 'text', 'chunks150')
    n = len(glob.glob(os.path.join(cd, '*.json')))
    todo = [it for it in new if it['kind'] != 'norm']
    todo.sort(key=lambda it: (it['id'].split(':')[0] == 'HL', it['id']))
    cur, size = [], 0
    def flush():
        global n, cur, size
        if not cur: return
        n += 1
        json.dump([{q: it[q] for q in ('key', 'id', 'en', 'old_en', 'old_ja', 'max', 'note')} for it in cur],
                  open(os.path.join(cd, '%02d.json' % n), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        print('%02d %-10s %4d items %6d chars' % (n, cur[0]['id'], len(cur), size))
        cur, size = [], 0
    for it in todo:
        if size + len(it['en']) + len(it['old_en'] or '') // 2 > LIMIT and cur: flush()
        cur.append(it); size += len(it['en']) + len(it['old_en'] or '') // 2
    flush()
    print('new items', len(new), 'to translate', len(todo))
