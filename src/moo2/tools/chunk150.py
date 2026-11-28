# 1.51 で変わった英文を翻訳用に小分けにする → text/src150.json, text/chunks150/NN.json
#  訳は text/out150/NN.json（{key: 訳}）。正規化で一致するもの（空白・句読点・大文字小文字だけの違い）は前の訳を使う
import sys, os, json, shutil
sys.path.insert(0, os.path.dirname(__file__))
import var150, texts
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SCOPE = ['lbx', os.path.join('mods', '150i')]
LIMIT = 14000
if __name__ == '__main__':
    src, tr = texts.load()
    byid = {x['id']: x for x in src}
    res = var150.classify(SCOPE)
    items = []
    for k, (e, v) in enumerate(res.items()):
        it = {'key': 'V%04d' % k, 'en': e, 'kind': v[0]}
        if v[0] == 'norm': it['ja'] = v[1]; it['id'] = v[2]
        else:
            it['id'] = v[1]
            o = byid.get(v[1])
            it['old_en'] = o['en'] if o else None
            it['old_ja'] = tr.get(v[1]) if o else None
            it['note'] = o['note'] if o else ''
        items.append(it)
    # 上限（バイト）: 元の id の max
    for it in items:
        o = byid.get(it['id']); it['max'] = o['max'] if o else None
    json.dump(items, open(os.path.join(ROOT, 'text', 'src150.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    cd = os.path.join(ROOT, 'text', 'chunks150')
    os.makedirs(cd, exist_ok=True)
    import glob
    done = {}
    for q in glob.glob(os.path.join(ROOT, 'text', 'out150', '*.json')): done.update(json.load(open(q, encoding='utf-8')))
    todo = [it for it in items if it['kind'] != 'norm' and it['key'] not in done]
    todo.sort(key=lambda it: (it['id'].split(':')[0] == 'HL', it['id']))
    n, cur, size = len([f for f in os.listdir(cd) if f.endswith('.json')]), [], 0
    def flush():
        global n, cur, size
        if not cur: return
        n += 1
        json.dump([{k: it[k] for k in ('key', 'id', 'en', 'old_en', 'old_ja', 'max', 'note')} for it in cur],
                  open(os.path.join(cd, '%02d.json' % n), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        print('%02d %-10s %4d items %6d chars' % (n, cur[0]['id'], len(cur), size))
        cur, size = [], 0
    for it in todo:
        if size + len(it['en']) + len(it['old_en'] or '') // 2 > LIMIT and cur: flush()
        cur.append(it); size += len(it['en']) + len(it['old_en'] or '') // 2
    flush()
    print('items', len(items), 'to translate', len(todo))
