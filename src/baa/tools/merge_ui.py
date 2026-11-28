# Battle at Antares: 訳（baa/text/out/NN.json）を Godot の訳の表（baa/text/ja.json）にまとめる
#  書式の文（%s %d …）は正規表現にする: "Pop %d / %d" → ["^Pop (-?\d+) / (-?\d+)$", "人口 {1} / {2}"]
#  baa/text/fix.json（あれば）: {"text": {英文: 訳}, "patterns": [[正規表現, 訳]]} を足す・上書きする（遊んで見つけた合成の文など）
#  python baa/tools/merge_ui.py [--dump]   --dump: baa/text/all.tsv に英文と訳を並べて書く（見直し用）
import os, sys, json, re, glob
HERE = os.path.dirname(os.path.abspath(__file__))
TEXT = os.path.join(HERE, '..', 'text')

PH = re.compile(r'%%|%([-+ #0]*)(\d*)(?:\.(\d+))?(hh|h|ll|l)?([sdifu])')


def to_regex(en):
    out, pos, n = '^', 0, 0
    for m in PH.finditer(en):
        out += re.escape(en[pos:m.start()])
        pos = m.end()
        if m.group(0) == '%%':
            out += '%'
            continue
        n += 1
        flags, conv, prec = m.group(1), m.group(5), m.group(3)
        if conv == 's':
            out += '(.*?)'
        elif conv in 'diu':
            out += '([+-]?\\d+)' if '+' in flags else '(-?\\d+)'
        else:
            out += '([+-]?\\d+(?:\\.\\d+)?)' if '+' in flags else '(-?\\d+(?:\\.\\d+)?)'
    out += re.escape(en[pos:]) + '$'
    return out, n


NO_START = set('、。，．・：；？！ー）」』】〕］｝〉》ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ…‥々ゝゞヽヾ')
NO_END = set('（「『【〔［｛〈《')


def is_jp(c):
    o = ord(c)
    return 0x3000 <= o <= 0x30ff or 0x4e00 <= o <= 0x9fff or 0xff00 <= o <= 0xffef


def zw(s):
    """日本語の字と字の間に幅の無い空白（U+200B）を入れる。Godot は日本語の続きを 1 語として扱い、
    空白でしか折り返さないため（行頭に来てはいけない字の前・行末に残してはいけない字の後には入れない）"""
    out = []
    for i, c in enumerate(s):
        if i and is_jp(c) and is_jp(s[i - 1]) and c not in NO_START and s[i - 1] not in NO_END:
            out.append(chr(0x200b))
        out.append(c)
    return ''.join(out)


def main():
    items = {}
    for p in sorted(glob.glob(os.path.join(TEXT, 'chunks', '*.json'))):
        for e in json.load(open(p, encoding='utf-8')):
            items[e['key']] = e
    tr = {}
    for p in sorted(glob.glob(os.path.join(TEXT, 'out', '*.json'))):
        tr.update(json.load(open(p, encoding='utf-8')))
    text, pats, rows = {}, [], []
    for k, e in items.items():
        t = tr.get(k)
        if t is None: continue
        rows.append((e['en'], t, e['fmt']))
        if e['fmt'] and PH.search(e['en'].replace('%%', '')):
            rx, n = to_regex(e['en'])
            pats.append([rx, t])
        else:
            text[e['en'].replace('%%', '%') if e['fmt'] else e['en']] = t
    fx = os.path.join(TEXT, 'fix.json')
    if os.path.exists(fx):
        f = json.load(open(fx, encoding='utf-8'))
        text.update(f.get('text', {}))
        fp = f.get('patterns', [])
        keys = {p[0] for p in fp}
        pats = fp + [p for p in pats if p[0] not in keys]
    # 長い（具体的な）型を先に
    pats.sort(key=lambda p: -len(re.sub(r'\(.*?\)', '', p[0])))
    json.dump({'text': {k: zw(v) for k, v in text.items()}, 'patterns': [[p[0], zw(p[1])] for p in pats]}, open(os.path.join(TEXT, 'ja.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(len(text), 'texts,', len(pats), 'patterns')
    if '--dump' in sys.argv:
        with open(os.path.join(TEXT, 'all.tsv'), 'w', encoding='utf-8') as o:
            for en, t, f in rows: o.write('%s\t%s\n' % (en.replace('\n', '\\n'), t.replace('\n', '\\n')))


if __name__ == '__main__':
    main()
