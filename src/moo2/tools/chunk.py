# text/src.json を翻訳用に小分けにする → text/chunks/NN.json
#  同じ英文は一度だけ（最初の id で）出す。文の多いまとまりは英文の字数で分ける
#  python tools/chunk.py [--only-missing]   --only-missing: まだ訳の無いものだけ（text/out の訳を見る）
import sys, os, json, shutil, collections
sys.path.insert(0, os.path.dirname(__file__))
import texts
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LIMIT = 14000       # 1 つの小分けの英文の字数の目安
ORDER = ['ES', 'KT', 'K1', 'JT', 'J2', 'BT', 'B2', 'RS', 'RF', 'RL', 'CM', 'EX', 'HS', 'TN', 'TD', 'TE', 'TW', 'TX',
         'SK', 'SD', 'HD', 'HI', 'MT', 'EV', 'CO', 'AN', 'DP', 'HL']


def main():
    only_missing = '--only-missing' in sys.argv
    src, tr = texts.load()
    cd = os.path.join(ROOT, 'text', 'chunks')
    if not only_missing and os.path.isdir(cd): shutil.rmtree(cd)
    os.makedirs(cd, exist_ok=True)
    seen = set()
    by = collections.OrderedDict((g, []) for g in ORDER)
    for e in src:
        if e['en'] in seen: continue
        if only_missing and e['id'] in tr: continue
        seen.add(e['en'])
        by.setdefault(e['grp'], []).append({'id': e['id'], 'en': e['en'], 'max': e['max'], 'note': e['note']})
    n = len([f for f in os.listdir(cd) if f.endswith('.json')]) if only_missing else 0
    cur, size = [], 0

    def flush():
        nonlocal n, cur, size
        if not cur: return
        n += 1
        json.dump(cur, open(os.path.join(cd, '%02d.json' % n), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        print('%02d %-12s %4d items %6d chars' % (n, cur[0]['id'], len(cur), size))
        cur, size = [], 0

    big = {'HL', 'DP', 'EV', 'HS'}
    for g, lst in by.items():
        if g in big: flush()
        for x in lst:
            if size + len(x['en']) > LIMIT and cur: flush()
            cur.append(x); size += len(x['en'])
        if g in big: flush()
    flush()


if __name__ == '__main__':
    main()
