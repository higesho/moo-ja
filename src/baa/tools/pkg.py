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
            z.write(os.path.join(base, fn), 'packages/japanese/' + fn)
        tr = json.load(open(os.path.join(BAA, 'text', 'ja.json'), encoding='utf-8'))
        z.writestr('packages/japanese/ja.json', json.dumps(tr, ensure_ascii=False, indent=0))
    return b.getvalue()


def main():
    os.makedirs(OUT, exist_ok=True)
    hs = open(os.path.join(OUT, 'table_HS.bin'), 'rb').read()
    out = os.path.join(OUT, 'japanese.zip')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for fn in ('mod.json5', 'README.md'):
            p = os.path.join(PKG, fn)
            if os.path.exists(p): z.write(p, fn)
        z.write(os.path.join(PKG, 'config', 'main.cfg'), 'config/main.cfg')
        z.writestr('godot/japanese.zip', godot_zip())
    open(os.path.join(OUT, 'hestrngs.json5'), 'w', encoding='utf-8', newline='\n').write(esc_table(hs, 397))
    print(out, os.path.getsize(out))


if __name__ == '__main__':
    main()
