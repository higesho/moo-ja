# 画像を方眼付きで拡大して見る: python tools/gridimg.py LBX N [x0 y0 x1 y1] [zoom]
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lbx, lbximg
from PIL import Image, ImageDraw
fn, n = sys.argv[1], int(sys.argv[2])
x = lbx.read(fn)[2][n]
im = lbximg.decode(x, lbximg.palette_for(fn, n), bg=(255, 0, 255))[int(os.environ.get('FR', 0))]
if len(sys.argv) >= 7:
    im = im.crop(tuple(int(v) for v in sys.argv[3:7])); ox, oy = int(sys.argv[3]), int(sys.argv[4])
else:
    ox = oy = 0
z = int(sys.argv[7]) if len(sys.argv) > 7 else max(2, min(8, 1200 // im.width))
big = im.resize((im.width * z, im.height * z), Image.NEAREST)
d = ImageDraw.Draw(big)
for gx in range(0, im.width + 1):
    if (gx + ox) % 10 == 0:
        d.line([(gx * z, 0), (gx * z, big.height)], fill=(0, 255, 255)); d.text((gx * z + 1, 0), str(gx + ox), fill=(255, 255, 0))
for gy in range(0, im.height + 1):
    if (gy + oy) % 10 == 0:
        d.line([(0, gy * z), (big.width, gy * z)], fill=(0, 255, 255)); d.text((0, gy * z + 1), str(gy + oy), fill=(255, 255, 0))
big.save(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'capture', 'grid.png'))
