# build/patch.bin を作る（DLL の RCDATA）。節の形は src/moo_jp.c の先頭の説明のとおり
import sys, os, struct, json, zlib, collections
sys.path.insert(0, os.path.dirname(__file__))
import mz, lbx, sites, jpenc

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
GAME = os.path.abspath(os.path.join(ROOT, '..'))
CB = {'plot': 0x70, 'plotbuf': 0x71, 'plotlim': 0x72, 'width': 0x73, 'split': 0x74}
# 差し込み口: (名前, 置き換えるバイト数, 確かめるバイト（入口からの位置: 値）)
HOOKS = {
    'plot': (6, {0x31: 0xa1}),
    'plotbuf': (6, {0x49: 0xa1}),
    'plotlim': (6, {0x29: 0xa1}),
    'width': (4, {0x54: 0xcb}),
    'split': (5, {0x5e: 0x46, 0x2c: 0x89}),
}


def sect(t, data):
    return bytes([ord(t)]) + struct.pack('<I', len(data)) + data


def file_sect(name, kind, orig, ops):
    """ops: [(op, entry, off, data_or_len)]"""
    b = name.encode().ljust(16, b'\0') + struct.pack('<IIII', kind, len(orig), zlib.crc32(orig) & 0xffffffff, len(ops))
    for op, en, off, d in ops:
        if op == 1:
            b += struct.pack('<BBHII', 1, 0, en, off, d)
        else:
            b += struct.pack('<BBHII', op, 0, en, off, len(d)) + d
    return sect('X', b)


def hook_ops(name):
    m, found = sites.find(name)
    ops = []
    for k, (n, checks) in HOOKS.items():
        hits = found[k]
        assert len(hits) == 1, (name, k, hits)
        at = hits[0]
        for o, v in checks.items():
            assert m.d[at + o] == v, (name, k, hex(o), hex(m.d[at + o]))
        ops.append((0, 0, at, bytes([0xfe, 0x38, CB[k], 0]) + b'\x90' * (n - 4)))
    return m, ops


def font_table(enc):
    """'H' 節: 字体の高さごとの描き方"""
    d, t, ents, offs = lbx.read('FONTS.LBX')
    f = ents[0]
    rowmaj = {}
    for n in range(6):
        h = struct.unpack_from('<H', f, 0x16a + 2 * n)[0]
        cnt = [collections.Counter() for _ in range(16)]
        for c in range(0x21, 0x7e):
            w = f[0x19a + 0x60 * n + c - 0x20]
            p = struct.unpack_from('<H', f, 0x49a + 0xc0 * n + 2 * (c - 0x20))[0]
            x = y = 0
            while x < w:
                b = f[p]; p += 1
                if b == 0x80: x += 1; y = 0; continue
                if b & 0x80: y += b & 0x7f; continue
                for k in range(b >> 4):
                    if y < 16: cnt[y][b & 15] += 1
                    y += 1
        rowmaj[h] = [c.most_common(1)[0][0] if c else 0 for c in cnt]
    out = b''
    for h in range(16):
        if h <= 7:
            st, dy, w, rows = 0, (-1 if h <= 6 else 0), 7, 8
        else:
            st, dy, w, rows = 1, -1, 7, 12
        rm = rowmaj.get(h, [0] * 16)
        last = max([i for i in range(16) if i < h] or [0])
        rc = []
        for r in range(16):
            fr = min(max(r + dy, 0), last) if h else 0
            rc.append(rm[fr] if h in rowmaj else 0)
        out += struct.pack('<BbBB', st, dy, w, 0) + bytes(rc)
    return sect('H', out)


def build(strings_exe, lbx_ops, outp, img_glyphs=None):
    enc = jpenc.Encoder.load()
    secs = []
    secs.append(sect('G', enc.glyph_section()))
    secs.append(font_table(enc))
    secs.append(sect('K', jpenc.glyph16_section(enc)))
    secs.append(sect('L', jpenc.glyph16_section(enc, 14)))
    secs.append(sect('M', jpenc.glyph16_section(enc, 12)))
    if img_glyphs:
        secs.append(sect('I', img_glyphs))
    # FONTS.LBX: 字体の項目（0 番）の後ろに字形を置く場所を足す
    d, t, ents, offs = lbx.read('FONTS.LBX')
    slot = (len(ents[0]) + 15) & ~15
    secs.append(sect('P', struct.pack('<I', slot)))
    secs.append(file_sect('FONTS.LBX', 1, d, [(1, 0, 0, slot - len(ents[0]) + 0x100)]))
    for name in ['ORION.EXE', 'STARMAP.EXE']:
        m, ops = hook_ops(name)
        ops += strings_exe.get(name, [])
        secs.append(file_sect(name, 0, m.d, ops))
    for name, ops in lbx_ops.items():
        d = open(os.path.join(GAME, name), 'rb').read()
        secs.append(file_sect(name, 1, d, ops))
    blob = b'MOJ1' + struct.pack('<I', len(secs)) + b''.join(secs)
    os.makedirs(os.path.dirname(outp), exist_ok=True)
    open(outp, 'wb').write(blob)
    print('patch.bin', len(blob), 'bytes,', len(secs), 'sections')


if __name__ == '__main__':
    import texts
    exe, lops = texts.collect()
    import imgjp                       # 英語の入った画像を描き直したもの（項目ごと置き換える）
    for (fn, ent), data in sorted(imgjp.build().items()):
        lops.setdefault(fn, []).append((2, ent, 0, data))
    build(exe, lops, os.path.join(ROOT, 'build', 'patch.bin'), imgjp.image_glyph_section())
