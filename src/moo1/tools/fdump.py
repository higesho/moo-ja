# 試験版が書く %LOCALAPPDATA%\MOO1_JP\frame.bin（拡大前の画面の色の番号 + 色の表）を絵にする
#   python tools/fdump.py [x0 y0 x1 y1 [倍率]]  → capture/frame.png
import os, sys, struct
from PIL import Image
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
d = open(os.path.join(os.environ['LOCALAPPDATA'], 'MOO1_JP', 'frame.bin'), 'rb').read()
F, lut = d[:64000], struct.unpack('<256I', d[64000:65024])
a = [int(v) for v in sys.argv[1:]]
x0, y0, x1, y1 = a[:4] if len(a) >= 4 else (0, 0, 320, 200)
z = a[4] if len(a) >= 5 else 2
im = Image.new('RGB', (x1 - x0, y1 - y0))
im.putdata([((lut[F[y * 320 + x]] >> 16) & 255, (lut[F[y * 320 + x]] >> 8) & 255, lut[F[y * 320 + x]] & 255)
            for y in range(y0, y1) for x in range(x0, x1)])
im.resize(((x1 - x0) * z, (y1 - y0) * z), Image.NEAREST).save(os.path.join(ROOT, 'capture', 'frame.png'))
