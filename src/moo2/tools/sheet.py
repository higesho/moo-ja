# LBX の絵を一覧の 1 枚にする（英語の書かれた絵を探すため）
#  python tools/sheet.py FILE.LBX ...   → work/sheet/FILE.png（各絵の左上に番号）
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import lbx, img
from PIL import Image, ImageDraw


def sheet(fn, maxw=1400, small=False, only=None):
    d, t, ents, offs = lbx.read(fn)
    if t != 0: return None
    img._PAL = None
    pal0 = img.game_palette()
    tiles = []
    for i, e in enumerate(ents):
        if len(e) < 20: continue
        try:
            H = img.header(e)
            if not (0 < H['w'] <= 640 and 0 < H['h'] <= 480) or H['nf'] == 0: continue
            if small and H['h'] > 70: continue
            if only and i not in only: continue
            import imgjp
            pal = imgjp.palette_for(fn, ents, e)
            px = img.decode(e, 0)
            im = Image.new('RGB', (H['w'], H['h']))
            im.putdata([(40, 40, 40) if c == img.T else pal[c] for row in px for c in row])
            if small: im = im.resize((H['w'] * 2, H['h'] * 2))
            elif H['w'] > 320: im = im.resize((H['w'] // 2, H['h'] // 2))
            tiles.append((i, H['nf'], im))
        except Exception as ex:
            pass
    if not tiles: return None
    x = y = rowh = 0
    pos = []
    for i, nf, im in tiles:
        if x + im.width > maxw: x = 0; y += rowh + 14; rowh = 0
        pos.append((x, y + 12)); x += im.width + 6; rowh = max(rowh, im.height)
    out = Image.new('RGB', (maxw, y + rowh + 14), (90, 0, 90))
    dr = ImageDraw.Draw(out)
    for (i, nf, im), (px, py) in zip(tiles, pos):
        out.paste(im, (px, py))
        dr.text((px, py - 12), '%d' % i + ('x%d' % nf if nf > 1 else ''), fill=(255, 255, 0))
    return out


def main():
    od = os.path.join(ROOT, 'work', 'sheet'); os.makedirs(od, exist_ok=True)
    small = '--small' in sys.argv
    only = None
    args = [a for a in sys.argv[1:] if a != '--small']
    if len(args) > 1 and args[1].isdigit():
        only = set(int(a) for a in args[1:]); args = args[:1]
    for fn in args:
        try:
            s = sheet(fn, small=small, only=only)
        except AssertionError:
            continue
        if s is None: continue
        s.save(os.path.join(od, fn.split('.')[0] + ('_s' if small else '') + ('_o' if only else '') + '.png'))
        print(fn, s.size)


if __name__ == '__main__':
    main()
