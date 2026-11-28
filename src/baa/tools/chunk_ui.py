# Battle at Antares: ui_src.json を訳す束（baa/text/chunks/NN.json）に分ける
#  各要素: {"key", "en", "fmt", "where", "line", "moo2_ja"}（moo2_ja = 同じ英文の MOO2 本体の訳。あれば）
import os, sys, json, re
HERE = os.path.dirname(os.path.abspath(__file__))
BAA = os.path.abspath(os.path.join(HERE, '..'))
ROOT = os.path.abspath(os.path.join(BAA, '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import texts
from jpenc import norm  # noqa

UI = sys.argv[1] if len(sys.argv) > 1 else 'C:/baa/src/frontend/godot/project/packages/antares-ui'
N = int(sys.argv[2]) if len(sys.argv) > 2 else 110


def untok(s):
    return re.sub(r'\{[0-9A-F]{2}\}', '', s)


def main():
    src = json.load(open(os.path.join(BAA, 'text', 'ui_src.json'), encoding='utf-8'))
    msrc, tr = texts.load()
    by_en = {}
    for x in msrc:
        if x['id'] in tr:
            k = x['en'].strip().lower().rstrip('.:')
            if k and k not in by_en: by_en[k] = untok(tr[x['id']]).strip()
    done = {}
    p = os.path.join(BAA, 'text', 'ja.json')
    if os.path.exists(p): done = json.load(open(p, encoding='utf-8')).get('text', {})
    items = []
    for i, x in enumerate(src):
        if x['en'] in done: continue
        f, ln = x['where'][0].rsplit(':', 1)
        try:
            line = open(os.path.join(UI, f), encoding='utf-8').read().split('\n')[int(ln) - 1].strip()[:200]
        except Exception:
            line = ''
        it = {'key': 'u%04d' % i, 'en': x['en'], 'fmt': x['fmt'], 'where': x['where'][:3], 'line': line}
        h = by_en.get(x['en'].strip().lower().rstrip('.:'))
        if h: it['moo2_ja'] = h
        items.append(it)
    d = os.path.join(BAA, 'text', 'chunks')
    os.makedirs(d, exist_ok=True)
    for k in range(0, len(items), N):
        json.dump(items[k:k + N], open(os.path.join(d, '%02d.json' % (k // N + 1)), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(len(items), 'items,', (len(items) + N - 1) // N, 'chunks,', sum(1 for x in items if 'moo2_ja' in x), 'with moo2 hints')


if __name__ == '__main__':
    main()
