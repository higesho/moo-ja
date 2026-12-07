# Battle at Antares 日本語化: パッケージ（data/mods/japanese.zip）を作る
#  python baa/tools/pkg.py [test]   → build/baa/japanese.zip
#  中身: mod.json5, config/main.cfg, README.md, godot/japanese.zip（Antares UI の訳）
#  ヘルプの文は build/baa/hestrngs.json5（ゲームの data に置く。パッケージに入れるとセーブに記録されるので）
import os, io, sys, json, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
BAA = os.path.abspath(os.path.join(HERE, '..'))
ROOT = os.path.abspath(os.path.join(BAA, '..'))
PKG = os.path.join(BAA, 'pkg')
OUT = os.path.join(ROOT, 'build', 'baa')
sys.path.insert(0, HERE)
import json5 as j5
REVIEW = bool(os.environ.get("MO_REVIEW"))


def esc_table(body, count):
    strs = body.split(b'\0')[:count]
    lines = ['{', '  // マスター・オブ・オリオン2 日本語化パッチの訳（ゲームの日本語の符号）']
    for i, s in enumerate(strs):
        lines.append('  %d: "%s",' % (i + 1, j5.esc(s)))
    lines.append('}')
    return '\n'.join(lines) + '\n'


def godot_zip():
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
        base = os.path.join(PKG, 'packages', 'japanese')
        for fn in sorted(os.listdir(base)):
            src = open(os.path.join(base, fn), 'rb').read()
            if not REVIEW and fn.endswith('.gd'):
                # 検査用の版だけの所（#review{ 〜 #review}）を除く
                out, skip = [], False
                for ln in src.split(b'\n'):
                    t = ln.strip()
                    if t.startswith(b'#review{'): skip = True; continue
                    if t.startswith(b'#review}'): skip = False; continue
                    if not skip: out.append(ln)
                src = b'\n'.join(out)
            z.writestr('packages/japanese/' + fn, src)
        tr = json.load(open(os.path.join(BAA, 'text', 'ja.json'), encoding='utf-8'))
        if REVIEW:
            # 検査用の版: 対訳表（_jp/tools/taiyaku.py）と同じ番号を訳の頭に付ける
            for i, (en, t) in enumerate(sorted(tr['text'].items(), key=lambda x: x[0].strip().lower())):
                if t: tr['text'][en] = '[UI:%d]%s' % (i + 1, t)
            tr['patterns'] = [[p, '[PAT:%d]%s' % (i + 1, t)] for i, (p, t) in enumerate(tr['patterns'])]
        z.writestr('packages/japanese/ja.json', json.dumps(tr, ensure_ascii=False, indent=0))
    return b.getvalue()


def main():
    os.makedirs(OUT, exist_ok=True)
    hs = open(os.path.join(OUT, 'table_HS.bin'), 'rb').read()
    od = os.path.join(OUT, 'review') if REVIEW else OUT
    os.makedirs(od, exist_ok=True)
    out = os.path.join(od, 'japanese.zip')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for fn in ('mod.json5', 'README.md'):
            p = os.path.join(PKG, fn)
            if os.path.exists(p): z.write(p, fn)
        z.write(os.path.join(PKG, 'config', 'main.cfg'), 'config/main.cfg')
        z.writestr('godot/japanese.zip', godot_zip())
    open(os.path.join(od, 'hestrngs.json5'), 'w', encoding='utf-8', newline='\n').write(esc_table(hs, 397))
    print(out, os.path.getsize(out))


if __name__ == '__main__':
    main()
