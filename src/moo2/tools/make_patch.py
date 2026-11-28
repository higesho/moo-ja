# build/patch.bin（winmm.dll に入れるデータ）を作る
#  python tools/make_patch.py [test]   test: 訳の無い文の頭に「日」を付ける（どこに出る文か見るため）
import sys, os, json, struct, zlib, re, collections
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import lbx, le, xref, texts
from jpenc import Encoder, ZW
from extract import SPECS, entries_of, ident, untok, is_text

GAME = os.path.dirname(ROOT)
POOL_BASE = 0x5e000          # データ領域（0x178000 から）の中で、広げた所の先頭
FONT_PLAN = [                # ゲームの字体 0-5（高さ 6, 9, 12, 13, 15, 23）: 字形の組（0 = 8, 1 = 12, 2 = 14, 3 = 16 ドット）, 上下のずらし, 1 字の送り
    (0, 0, 9), (0, 0, 9), (1, 0, 13), (1, 0, 13), (2, 0, 15), (3, 2, 17), (1, 0, 13), (1, 0, 13)]
# 0 で区切った文の入れ物で、大きくなったらバッファを広げた所へ移すもの
#  buf: 元のバッファ, size: 元の大きさ, buf_imms / size_imms / end_imms: 書き換える即値の番地, extra: (番地, 元, 新) のそのほかの書き換え
RELOC = {
    'ES': dict(buf=0x1a1370, size=0x5208, buf_imms=[0xcdf79], size_imms=[0xcdf74], end_imms=[0xce041], extra=[]),
    'HS': dict(buf=0x19341c, size=0x4074, buf_imms=[0x7a8d7, 0x7a8e6, 0x7a908, 0x7a9ab], size_imms=[0x7a8d2, 0x7a915, 0x7a928],
               end_imms=[], read_imm=0x7a868, extra=[(0x7a86d, 0x181, 0x400)]),
    # RSTRING0: 0xfecda で 0x1ab510 に 6500 バイト読み、0xdd4fd などが 0 を数えて文の位置を取る
    'RS': dict(buf=0x1ab510, size=0x1964, buf_imms=[0xfed00, 0xfed13], size_imms=[0xfecfb], end_imms=[], extra=[]),
}
DROP_AT_START = set(range(0x80, 0x96))     # 文の頭がこれだと、ゲームが頭の字を大文字にする（-20h）ので折り返しの印を前に置く


def sect(t, data):
    data = bytes(data)
    return t.encode() + struct.pack('<I', len(data)) + data


def file_sect(name, kind, orig, ops):
    """ops: [(op, entry, off, bytes)]"""
    body = name.encode().ljust(16, b'\0') + struct.pack('<4I', kind, len(orig), zlib.crc32(orig) & 0xffffffff, len(ops))
    for op, en, off, b in ops:
        body += struct.pack('<BBHII', op, 0, en, off, len(b) if op != 1 else b) + (b if op != 1 else b'')
    return sect('X', body)


def font_ops():
    """FONTS.LBX の 0 番: 日本語の 1 バイト目・2 バイト目と 0x1F の幅、字形の位置（空白と同じ = 描かない）"""
    d, t, ents, offs = lbx.read('FONTS.LBX')
    e = bytearray(ents[0])
    S = 0x40
    sp = struct.unpack_from('<8H', e, S + 0x53c)
    hfs = []
    for f in range(6):
        sset, yoff, adv = FONT_PLAN[f]
        tot = adv - 2 * sp[f]
        wl, wt = tot // 2, tot - tot // 2
        hfs.append((sset, yoff, wl, wt))
        w0 = S + 0x55c + f * 256
        o0 = S + 0xb5c + f * 0x400
        blank = struct.unpack_from('<I', e, o0 + 0x20 * 4)[0]
        for c in range(0x96, 0x100):
            e[w0 + c] = wl if c < 0xc0 else wt
            struct.pack_into('<I', e, o0 + c * 4, blank)
        e[w0 + 0x1f] = 0
        struct.pack_into('<I', e, o0 + 0x1f * 4, blank)
    hfs += [hfs[2], hfs[2]]
    return [(0, 0, 0, bytes(e))], d, b''.join(struct.pack('<BbBB', *h) for h in hfs)


class Builder:
    def __init__(self, tr, enc, test=False):
        self.tr, self.enc, self.test = tr, enc, test
        self.too_long = []
        self.reps = []            # (va, old, new)
        self.pool = bytearray()   # データ領域の広げた所（POOL_BASE から）
        self.strs = []            # (off, bytes, sites)

    def jp(self, id_, orig, cap):
        """id の訳 → バイト列（無ければ None）。cap = バイト数の上限（None = なし）"""
        t = self.tr.get(id_)
        if t is None:
            if self.test and is_text(orig): t = '日' + orig.decode('latin1')
            else: return None
        s = untok(t)
        for wrap in (True, 'sparse', False):
            b = self.enc.encode(s, wrap=wrap)
            if b[:1] and b[0] in DROP_AT_START: b = ZW + b
            if cap is None or len(b) <= cap: return b
        self.too_long.append((id_, cap, len(b), t))
        return b[:cap]

    def alloc(self, n, align=16):
        while (POOL_BASE + len(self.pool)) % align: self.pool.append(0)
        off = POOL_BASE + len(self.pool)
        self.pool += bytes(n)
        return off

    def lbx_ops(self, fn, specs):
        d, t, ents, offs = lbx.read(fn)
        ops = []
        for spec in specs:
            key, _, kind, ent, arg, copies, note = spec
            items = entries_of(spec, ents)
            if kind == 'nul':
                e = ents[ent]
                head = e[:arg['start']]
                body = bytearray()
                for en, i, pos, size, b in items:
                    j = self.jp(ident(spec, en, i), b, None)
                    if j is not None and not j: j = b      # 空の文は作らない（0 が続くと区切りを読み飛ばすものがある）
                    body += (j if j is not None else b) + b'\0'
                rest = e[arg['start']:].split(b'\0')[len(items):]
                body += b'\0'.join(rest)
                old = len(e) - arg['start']
                if len(head) == 4:
                    cnt, rs = struct.unpack_from('<HH', head)
                    need = len(body.rstrip(b'\0')) + 1
                    if key in RELOC and need > RELOC[key]['size']:
                        r = RELOC[key]
                        newsize = (need + 0x400 + 15) & ~15
                        off = self.alloc(newsize)
                        for a in r['buf_imms']: self.reps.append((a, 0x80000000 | (r['buf'] - 0x178000), 0x80000000 | off))
                        for a in r['size_imms']: self.reps.append((a, r['size'], newsize))
                        for a in r['end_imms']: self.reps.append((a, 0x80000000 | (r['buf'] + r['size'] - 0x178000), 0x80000000 | (off + newsize)))
                        for a, o, nv in r['extra']: self.reps.append((a, o, nv))
                        print('%s: %d -> %d bytes (moved, buffer %d)' % (key, rs, need, newsize))
                    elif need > rs and key in RELOC:
                        for a, o, nv in RELOC[key]['extra']: self.reps.append((a, o, nv))
                        print('%s: %d -> %d bytes (fits buffer %d)' % (key, rs, need, RELOC[key]['size']))
                    elif need > rs:
                        print('!! %s: %d > %d bytes (no room)' % (key, need, rs))
                    body = body.rstrip(b'\0') + b'\0'
                    nrs = max(rs, len(body))
                    body += bytes(nrs - len(body))
                    if key in RELOC and 'read_imm' in RELOC[key] and nrs != rs: self.reps.append((RELOC[key]['read_imm'], rs, nrs))
                    ops.append((2, ent, 0, struct.pack('<HH', cnt, nrs) + bytes(body)))
                else:
                    if len(body) < old: body += bytes(old - len(body))
                    elif len(body) > old: print('%s: entry %d grows %d -> %d' % (key, ent, old, len(body)))
                    ops.append((2, ent, 0, head + bytes(body)))
            else:
                for en, i, pos, size, b in items:
                    j = self.jp(ident(spec, en, i), b, size - 1)
                    if j is None: continue
                    ops.append((0, en, pos, j + bytes(size - len(j))))
        return ops, d

    def exe_strings(self):
        import extract
        L = le.LE()
        for va in extract.EXE_IDS:
            orig = bytes(L.img[1][va - 0x178000:]).split(b'\0')[0]
            j = self.jp('EX:%x' % va, orig, None)
            if j is None: continue
            sites = [s if s < 0x178000 else 0x80000000 | s for s in xref.refs(va)]
            if not sites: continue
            off = self.alloc(len(j) + 1, 4)
            self.strs.append((off, j + b'\0', sites))

    def sect_s(self):
        out = struct.pack('<I', len(self.strs))
        for off, b, sites in self.strs:
            out += struct.pack('<3I', off, len(b), len(sites)) + b''.join(struct.pack('<I', s) for s in sites)
            out += b + bytes((-len(b)) % 4)
        return out

    def sect_r(self):
        return struct.pack('<I', len(self.reps)) + b''.join(struct.pack('<3I', *r) for r in self.reps)


def exe_ops(vs_end):
    L = le.LE()
    d = L.d
    objtab = L.le + struct.unpack_from('<I', d, L.le + 0x40)[0]
    vs = (vs_end + 0xfff) & ~0xfff
    assert struct.unpack_from('<I', d, objtab + 24)[0] == 0x5dcd0
    ops = [(0, 0, objtab + 24, struct.pack('<I', vs))]
    fo = L.file_off(0x10ff90)
    assert d[fo:fo + 4] == bytes.fromhex('fb83e4fc'), d[fo:fo + 4].hex()
    ops.append((0, 0, fo, b'\xfe\x38\x70\x00'))
    return ops, d


def main():
    test = 'test' in sys.argv[1:]
    src, tr = texts.load()
    alltext = [untok(v) for v in tr.values()]
    if test: alltext.append('日')
    enc = Encoder.make(alltext)
    B = Builder(tr, enc, test)
    out = []
    out.append(sect('G', enc.glyph_section()))
    fops, fd, hf = font_ops()
    out.append(sect('H', hf))
    out.append(file_sect('FONTS.LBX', 1, fd, fops))
    byfile = collections.OrderedDict()
    for spec in SPECS: byfile.setdefault(spec[1], []).append(spec)
    import imgjp
    imgs = collections.OrderedDict()
    for (fn, ent), b in imgjp.build().items(): imgs.setdefault(fn, []).append((2, ent, 0, b))
    for fn, specs in byfile.items():
        ops, d = B.lbx_ops(fn, specs)
        ops += imgs.pop(fn, [])
        if ops: out.append(file_sect(fn, 1, d, ops))
    for fn, ops in imgs.items():
        out.append(file_sect(fn, 1, lbx.read(fn)[0], ops))
    print('images', sum(len(v) for v in imgs.values()))
    B.exe_strings()
    out.append(sect('S', B.sect_s()))
    out.append(sect('R', B.sect_r()))
    xops, xd = exe_ops(POOL_BASE + len(B.pool))
    out.append(file_sect('ORION2.EXE', 0, xd, xops))
    blob = b'MO2J' + struct.pack('<I', len(out)) + b''.join(out)
    os.makedirs(os.path.join(ROOT, 'build'), exist_ok=True)
    open(os.path.join(ROOT, 'build', 'patch.bin'), 'wb').write(blob)
    with open(os.path.join(ROOT, 'build', 'too_long.txt'), 'w', encoding='utf-8') as f:
        for x in B.too_long: f.write('%s\t%s\t%s\t%s\n' % x)
    print('patch.bin', len(blob), 'glyphs', len(enc.chars) + 1, 'translated', len(tr), 'too long', len(B.too_long),
          'pool', len(B.pool), 'exe strings', len(B.strs), 'reps', len(B.reps))


if __name__ == '__main__':
    main()
