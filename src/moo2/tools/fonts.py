# FONTS.LBX 0 番（6 つの字体）を読む。構造体（ゲームの 0x1b3e7c に写る）はファイルの 0x40 から
import struct, sys, os
sys.path.insert(0, os.path.dirname(__file__)); import lbx
NF = 6
def load():
    d, t, ents, o = lbx.read('FONTS.LBX')
    e = ents[0]
    S = 0x40
    hts = struct.unpack_from('<8H', e, S + 0x52c)
    sp = struct.unpack_from('<8H', e, S + 0x53c)
    gap = struct.unpack_from('<8H', e, S + 0x54c)
    wid = [e[S + 0x55c + f * 256: S + 0x55c + f * 256 + 256] for f in range(NF)]
    offs = [struct.unpack_from('<256I', e, S + 0xb5c + f * 0x400) for f in range(NF)]
    gbase = S + 0x235c
    return e, hts, sp, gap, wid, offs, gbase
def glyph(e, h, gbase, off, w):
    """-> rows of pixel values (0 = transparent)"""
    p = gbase + off
    rows = []
    for y in range(h):
        row = [0] * max(w, 1)
        x = 0
        while True:
            b = e[p]; p += 1
            if b == 0x80: break
            if b > 0x80: x += b & 0x7f
            else:
                if x >= len(row): row += [0] * (x - len(row) + 1)
                row[x] = b; x += 1
        rows.append(row)
    return rows
if __name__ == '__main__':
    e, hts, sp, gap, wid, offs, gbase = load()
    print('heights', hts, 'spacing', sp, 'gap', gap)
    import collections
    for f in range(NF):
        c = collections.Counter()
        for ch in range(0x20, 0x80):
            for r in glyph(e, hts[f], gbase, offs[f][ch], wid[f][ch]): c.update(v for v in r if v)
        print('font', f, 'h', hts[f], 'w(A,a,0)', wid[f][65], wid[f][97], wid[f][48], 'colors', dict(c))
        print('   hi widths', [wid[f][i] for i in range(0x80, 0x100, 8)])
