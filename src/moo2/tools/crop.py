# 絵の一部を拡大して目盛り付きで保存（字の範囲を測る）: python tools/crop.py FILE.LBX 番号 x0 y0 x1 y1 [倍率] [こま]
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import lbx, img, imgjp
from PIL import Image, ImageDraw
fn, ent = sys.argv[1], int(sys.argv[2])
x0, y0, x1, y1 = map(int, sys.argv[3:7])
z = int(sys.argv[7]) if len(sys.argv) > 7 else 4
f = int(sys.argv[8]) if len(sys.argv) > 8 else 0
ents = lbx.read(fn)[2]
e = ents[ent]
fr = imgjp.compose(e)[f]
pal = imgjp.palette_for(fn, ents, e)
H = img.header(e)
x1 = min(x1, H['w']); y1 = min(y1, H['h'])
im = Image.new('RGB', ((x1 - x0) * z + 30, (y1 - y0) * z + 14), (0, 0, 0))
dr = ImageDraw.Draw(im)
for y in range(y0, y1):
    for x in range(x0, x1):
        v = fr[y][x]
        c = (255, 0, 255) if v == img.T else pal[v]
        dr.rectangle([30 + (x - x0) * z, 14 + (y - y0) * z, 30 + (x - x0 + 1) * z - 1, 14 + (y - y0 + 1) * z - 1], fill=c)
for x in range(x0, x1):
    if x % 10 == 0:
        dr.line([30 + (x - x0) * z, 0, 30 + (x - x0) * z, 12], fill=(255, 255, 0)); dr.text((32 + (x - x0) * z, 0), str(x), fill=(255, 255, 0))
for y in range(y0, y1):
    if y % 10 == 0:
        dr.line([0, 14 + (y - y0) * z, 28, 14 + (y - y0) * z], fill=(0, 255, 255)); dr.text((0, 15 + (y - y0) * z), str(y), fill=(0, 255, 255))
im.save(os.path.join(ROOT, 'work', 'crop.png'))
print(im.size)
