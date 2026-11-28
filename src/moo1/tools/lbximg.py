# Simtex LBX 画像 (type 0) デコーダ / ダンプ
# ヘッダ (18 バイト):
#   +0 u16 幅, +2 u16 高さ, +4 u16 現在フレーム(0), +6 u16 フレーム数,
#   +8 u16 ループ先フレーム, +10 u16 / +12 u16 (EMM 用, 0),
#   +14 u16 パレット情報の位置 (0 = なし), +16 u16 フラグ (0x100 = 独立フレーム?)
#   +18 u32 フレーム位置[フレーム数+1] (エントリ先頭から)
# パレット情報: u16 データ位置, u16 先頭色, u16 色数, u16 ?  (6bit VGA RGB)
# フレーム: u8 (1 = 消去してから描く, 0 = 前フレームに重ねる), 以降は列ごと:
#   0xFF = 空列 / 0x00 生, 0x80 RLE; u8 列データ長(この2バイトを除く);
#   {u8 バイト数, u8 スキップ行, データ} の繰り返し。
#   RLE では b >= 0xE0 なら (b - 0xDF) 回 次のバイトを繰り返す。
import struct, os, sys
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lbx

def game_palette(idx=2):
    """FONTS.LBX entry idx の先頭 768 バイト (6bit) -> 256 個の (r,g,b)"""
    e = lbx.read('FONTS.LBX')[2][idx]
    return [tuple(min(255, v * 255 // 63) for v in e[i * 3:i * 3 + 3]) for i in range(256)]

def header(x):
    w, h, cur, n, loop, e1, e2, poff, flags = struct.unpack_from('<9H', x)
    offs = struct.unpack_from('<%dI' % (n + 1), x, 18)
    return dict(w=w, h=h, frames=n, loop=loop, paloff=poff, flags=flags, offs=offs)

def own_palette(x, pal):
    hd = header(x)
    pal = list(pal)
    if hd['paloff']:
        off, first, cnt, _ = struct.unpack_from('<4H', x, hd['paloff'])
        for i in range(cnt):
            r, g, b = x[off + i * 3:off + i * 3 + 3]
            pal[first + i] = tuple(min(255, v * 255 // 63) for v in (r, g, b))
    return pal

def decode_indexed(x):
    """-> (header, [frame の 2D 配列 (None=透明)])"""
    hd = header(x)
    w, h = hd['w'], hd['h']
    frames = []
    buf = [None] * (w * h)
    for f in range(hd['frames']):
        p = hd['offs'][f]
        end = hd['offs'][f + 1]
        if x[p] == 1:
            buf = [None] * (w * h)
        else:
            buf = list(buf)
        p += 1
        for col in range(w):
            if p >= end:
                break
            ind = x[p]; p += 1
            if ind == 0xFF:
                continue
            size = x[p]; p += 1
            cend = p + size
            row = 0
            rle = ind & 0x80
            while p < cend:
                cnt, skip = x[p], x[p + 1]; p += 2
                row += skip
                q = p + cnt
                while p < q:
                    b = x[p]; p += 1
                    if rle and b >= 0xE0:
                        rep = b - 0xDF
                        v = x[p]; p += 1
                        for _ in range(rep):
                            if row < h: buf[row * w + col] = v
                            row += 1
                    else:
                        if row < h: buf[row * w + col] = b
                        row += 1
            p = cend
        frames.append(buf)
    return hd, frames

def decode(x, palette=None, bg=None):
    """エントリのバイト列 -> PIL 画像のリスト (フレームごと, RGBA)。
    bg=(r,g,b) を渡すと透明部分をその色で埋めた RGB を返す。"""
    if palette is None:
        palette = game_palette()
    hd, frames = decode_indexed(x)
    pal = own_palette(x, palette)
    out = []
    for buf in frames:
        if bg is None:
            im = Image.new('RGBA', (hd['w'], hd['h']))
            im.putdata([(0, 0, 0, 0) if v is None else pal[v] + (255,) for v in buf])
        else:
            im = Image.new('RGB', (hd['w'], hd['h']))
            im.putdata([bg if v is None else pal[v] for v in buf])
        out.append(im)
    return out

# 既定は FONTS.LBX #2 (星図など本編)。目視で決めた例外 (メインメニュー系 = #4, 新規ゲーム = #5)。
# 他の画面 (評議会, WINLOSE など) は未確認で #2 のまま。
def palette_index(lbxname, entry):
    n = lbxname.upper()
    if n == 'VORTEX.LBX':
        return 5 if 5 <= entry <= 27 else 4
    if n == 'V11.LBX':
        return 4
    return 2

_palcache = {}
def palette_for(lbxname, entry):
    k = palette_index(lbxname, entry)
    if k not in _palcache:
        _palcache[k] = game_palette(k)
    return _palcache[k]

def main():
    outdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'work', 'images')
    os.makedirs(outdir, exist_ok=True)
    names = sys.argv[1:] or sorted(f for f in os.listdir(lbx.GAME) if f.upper().endswith('.LBX'))
    log = []
    for fn in names:
        d, typ, ents, offs = lbx.read(fn)
        if typ != 0:
            continue
        base = os.path.splitext(fn)[0].upper()
        for i, x in enumerate(ents):
            if len(x) < 22:
                continue
            try:
                hd = header(x)
                ims = decode(x, palette_for(fn, i))
            except Exception as ex:
                log.append('%s %d error %s' % (fn, i, ex))
                continue
            ims[0].save(os.path.join(outdir, '%s_%03d.png' % (base, i)))
            if 1 < hd['frames'] <= 4:
                for k in range(1, hd['frames']):
                    ims[k].save(os.path.join(outdir, '%s_%03d_f%d.png' % (base, i, k)))
            log.append('%s %d %dx%d frames=%d pal=%d flags=%x' % (fn, i, hd['w'], hd['h'], hd['frames'], hd['paloff'], hd['flags']))
    open(os.path.join(outdir, 'index.txt'), 'w').write('\n'.join(log) + '\n')
    print('\n'.join(l for l in log if 'error' in l))
    print(len(log), 'entries')

if __name__ == '__main__':
    main()
