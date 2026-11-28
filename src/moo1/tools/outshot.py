# 試験版が書く %LOCALAPPDATA%\MOO1_JP\out.bin（16 ドット表示を描いた後の拡大画面 640x400、4 バイト/点）を絵にする
#   python tools/outshot.py NAME [yuv]   → capture/NAME.png（yuv: output=overlay のとき。UYVY を RGB に直す）
import os, sys, struct
from PIL import Image
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
d = open(os.path.join(os.environ['LOCALAPPDATA'], 'MOO1_JP', 'out.bin'), 'rb').read()
yuv = 'yuv' in sys.argv[2:]
px = []
for i in range(640 * 400):
    a, b, c, e = d[4 * i:4 * i + 4]
    if yuv:      # u, y, v, y
        u, y, v = a - 128, b, c - 128
        px.append((max(0, min(255, int(y + 1.402 * v))), max(0, min(255, int(y - 0.344 * u - 0.714 * v))),
                   max(0, min(255, int(y + 1.772 * u)))))
    else:        # b, g, r, x
        px.append((c, b, a))
im = Image.new('RGB', (640, 400)); im.putdata(px)
im.save(os.path.join(ROOT, 'capture', sys.argv[1] + '.png'))
