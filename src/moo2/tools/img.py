# MOO2 の LBX の絵
#  頭: u16 幅, 高さ, ?, こま数, 間隔, 印（0x1000 = 色の表あり）, u32 こまの位置[こま数 + 1]
#  色の表: u16 最初の色, u16 色数, {u8 ?, r, g, b}（6 ビット）
#  こま: u16 1, u16 最初の行。続いて {u16 点の数 n, u16 dx}: n > 0 なら前の続きから dx 飛ばして n 点（偶数にそろえる）、
#        n = 0 なら dx 行進む（行の頭へ。1000 で終わり）
#  python tools/img.py <file.lbx> [項目...]   → work/img/<file>_<項目>_<こま>.png
import sys, os, struct
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import lbx

T = -1   # 透明


def header(e):
    w, h, u, nf, dl, fl = struct.unpack_from('<6H', e)
    offs = struct.unpack_from('<%dI' % (nf + 1), e, 12)
    pal = None
    if fl & 0x1000:
        p = 12 + 4 * (nf + 1)
        first, cnt = struct.unpack_from('<HH', e, p)
        pal = (first, [tuple(e[p + 4 + i * 4 + 1:p + 4 + i * 4 + 4]) for i in range(cnt)])
    return dict(w=w, h=h, u=u, nf=nf, delay=dl, flags=fl, offs=offs, pal=pal)


def decode(e, fr=0, base=None):
    """こま fr → 行の並び（T は透明）。base があれば（前のこまの上に重ねる）それに描く"""
    H = header(e)
    w, h = H['w'], H['h']
    p = H['offs'][fr]
    if H['flags'] & 0x100:      # 圧縮なし（幅 × 高さのバイト）
        return [list(e[p + y * w:p + (y + 1) * w]) for y in range(h)]
    px = [row[:] for row in base] if base else [[T] * w for _ in range(h)]
    one, y = struct.unpack_from('<HH', e, p); p += 4
    x = 0
    while True:
        n, dx = struct.unpack_from('<HH', e, p); p += 4
        if n == 0:
            if dx == 1000: break
            y += dx; x = 0; continue
        x += dx
        if 0 <= y < h:
            for k in range(n):
                if x + k < w: px[y][x + k] = e[p + k]
        x += n
        p += n + (n & 1)
    return px


def encode_frame(px, y0=0):
    """行の並び → こまのバイト列（透明は飛ばす）"""
    out = bytearray(struct.pack('<HH', 1, y0))
    h = len(px)
    pend = 0
    for y in range(y0, h):
        row = px[y]
        x = 0
        w = len(row)
        runs = []
        while x < w:
            if row[x] == T: x += 1; continue
            s = x
            while x < w and row[x] != T: x += 1
            runs.append((s, x))
        if y > y0: pend += 1
        if runs and pend:
            out += struct.pack('<HH', 0, pend); pend = 0
        cur = 0
        for s, t in runs:
            out += struct.pack('<HH', t - s, s - cur) + bytes(row[s:t])
            if (t - s) & 1: out.append(0)
            cur = t
    out += struct.pack('<HH', 0, 1000)
    return bytes(out)


def encode(e, frames, delta=True):
    """元の項目 e の頭（色の表も）を保ち、こまを frames（重ねた後の行の並びの並び）に置き換える。
    delta: こま 1 以降は前のこまと違う点だけを書く（前のこまへの重ね描き）"""
    H = header(e)
    nf = len(frames)
    assert nf == H['nf']
    head = bytearray(e[:12])
    pal_bytes = b''
    if H['flags'] & 0x1000:
        p = 12 + 4 * (nf + 1)
        pal_bytes = e[p:H['offs'][0]]
    body = []
    for k, f in enumerate(frames):
        if H['flags'] & 0x100:
            assert all(v != T for r in f for v in r)
            body.append(b''.join(bytes(r) for r in f))
        elif k and delta:
            p = frames[k - 1]
            d = [[c if c != q else T for c, q in zip(r, pr)] for r, pr in zip(f, p)]
            for r, pr in zip(f, p):
                for c, q in zip(r, pr):
                    assert not (c == T and q != T), 'delta frame cannot clear'
            body.append(encode_frame(d))
        else:
            body.append(encode_frame(f))
    pos = 12 + 4 * (nf + 1) + len(pal_bytes)
    offs = []
    for b in body:
        offs.append(pos); pos += len(b)
    offs.append(pos)
    return bytes(head) + struct.pack('<%dI' % (nf + 1), *offs) + pal_bytes + b''.join(body)


_PAL = None


def fonts_palette(k=10):
    """FONTS.LBX の k 番の色の表（{u8 ?, r, g, b} × 256、6 ビット）。10 番が NEW GAME などの画面の色"""
    d, t, ents, offs = lbx.read('FONTS.LBX')
    e = ents[k]
    return [tuple(min(255, c * 4) for c in e[i * 4 + 1:i * 4 + 4]) for i in range(256)]


def game_palette():
    global _PAL
    if _PAL is None: _PAL = fonts_palette()
    return _PAL


def to_png(px, fn, pal=None):
    from PIL import Image
    pal = pal or game_palette()
    h = len(px); w = len(px[0])
    im = Image.new('RGBA', (w, h))
    im.putdata([(0, 255, 255, 255) if c == T else pal[c] + (255,) for row in px for c in row])
    im.save(fn)


def main():
    fn = sys.argv[1]
    d, t, ents, offs = lbx.read(fn)
    which = [int(a) for a in sys.argv[2:]] or range(len(ents))
    od = os.path.join(ROOT, 'work', 'img'); os.makedirs(od, exist_ok=True)
    global _PAL
    _PAL = None
    for e in ents:          # 同じファイルの最初の色の表を、表の無い絵にも使う
        try:
            H = header(e)
            if H['pal'] and H['pal'][0] == 0 and len(H['pal'][1]) == 256:
                _PAL = [tuple(v * 4 for v in c) for c in H['pal'][1]]; break
        except Exception:
            pass
    for i in which:
        e = ents[i]
        if len(e) < 20: continue
        try:
            H = header(e)
            if H['w'] == 0 or H['h'] == 0 or H['w'] > 640 or H['h'] > 480: continue
            pal = game_palette()[:]
            if H['pal']:
                first, cols = H['pal']
                for k, c in enumerate(cols): pal[first + k] = tuple(v * 4 for v in c)
            prev = None
            for f in range(min(H['nf'], 1)):
                px = decode(e, f, prev)
                to_png(px, os.path.join(od, '%s_%03d_%02d.png' % (fn.split('.')[0], i, f)), pal)
                prev = px
        except Exception as ex:
            print(i, 'error', ex)


if __name__ == '__main__':
    main()
