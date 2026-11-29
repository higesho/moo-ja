# build/patch.bin（winmm.dll に入れるデータ）を作る
#  python tools/make_patch.py [test] [moo2]   moo2: Battle at Antares の改造の文を入れない。test: 訳の無い文の頭に「日」を付ける（どこに出る文か見るため）
import sys, os, json, struct, zlib, re, collections
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import lbx, le, xref, texts
from jpenc import Encoder, ZW
from extract import SPECS, entries_of, ident, untok, is_text, tok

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
    def __init__(self, tr, enc, test=False, srcen=None, by_en=None):
        self.tr, self.enc, self.test = tr, enc, test
        self.srcen, self.by_en = srcen or {}, by_en or {}
        self.dry = False          # True: 大きさを数えるだけ（版違いの LBX をまとめて、移す先の大きさを決める）
        self.maxneed = {}         # 0 区切りの入れ物ごとの、いちばん大きい文の量・入れ物の大きさ
        self.maxnrs = {}
        self.moved = {}           # 移した入れ物など、一度だけ書き換えるもの
        self.too_long = []
        self.reps = []            # (va, old, new)
        self.pool = bytearray()   # データ領域の広げた所（POOL_BASE から）
        self.strs = []            # (off, bytes, sites)

    def jp(self, id_, orig, cap):
        """id の訳 → バイト列（無ければ None）。cap = バイト数の上限（None = なし）
        英文が元の版と違うとき（ファンパッチ 1.51 の LBX）は、英文で訳を引く"""
        en = tok(orig)
        if self.srcen.get(id_) == en: t = self.tr.get(id_)
        else: t = self.by_en.get(en)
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

    def lbx_ops(self, fn, specs, path=None):
        d, t, ents, offs = lbx.read(path or fn)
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
                    body = body.rstrip(b'\0') + b'\0'
                    if self.dry:
                        self.maxneed[key] = max(self.maxneed.get(key, 0), need)
                        self.maxnrs[key] = max(self.maxnrs.get(key, rs), len(body))
                        continue
                    # 版違いの LBX のどれでも入るように、いちばん大きいものに合わせる（書き換えは一度だけ）
                    need = max(need, self.maxneed.get(key, 0))
                    if key in RELOC and need > RELOC[key]['size']:
                        if key not in self.moved:
                            r = RELOC[key]
                            newsize = (need + 0x400 + 15) & ~15
                            off = self.alloc(newsize)
                            for a in r['buf_imms']: self.reps.append((a, 0x80000000 | (r['buf'] - 0x178000), 0x80000000 | off))
                            for a in r['size_imms']: self.reps.append((a, r['size'], newsize))
                            for a in r['end_imms']: self.reps.append((a, 0x80000000 | (r['buf'] + r['size'] - 0x178000), 0x80000000 | (off + newsize)))
                            for a, o, nv in r['extra']: self.reps.append((a, o, nv))
                            self.moved[key] = (off, newsize)
                            print('%s: %d -> %d bytes (moved, buffer %d)' % (key, rs, need, newsize))
                    elif need > rs and key in RELOC:
                        if key not in self.moved:
                            for a, o, nv in RELOC[key]['extra']: self.reps.append((a, o, nv))
                            self.moved[key] = None
                            print('%s: %d -> %d bytes (fits buffer %d)' % (key, rs, need, RELOC[key]['size']))
                    elif need > rs:
                        print('!! %s: %d > %d bytes (no room)' % (key, need, rs))
                    nrs = max(rs, len(body), self.maxnrs.get(key, 0))
                    body += bytes(nrs - len(body))
                    if key in RELOC and 'read_imm' in RELOC[key] and nrs != rs and ('read', key) not in self.moved:
                        self.reps.append((RELOC[key]['read_imm'], rs, nrs)); self.moved[('read', key)] = 1
                    ops.append((2, ent, 0, struct.pack('<HH', cnt, nrs) + bytes(body)))
                    if path is None:   # Battle at Antares 用: 元の版の日本語の表（文の上書き JSON5 にする）
                        os.makedirs(os.path.join(ROOT, 'build', 'baa'), exist_ok=True)
                        open(os.path.join(ROOT, 'build', 'baa', 'table_%s.bin' % key), 'wb').write(bytes(body))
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

    def exe_strings(self, path=None):
        """EXE の文（path = ORION150.EXE のときはその中の文と、それを指す所で）→ [(位置, 文, 指す所)]"""
        import extract
        L = le.LE(path) if path else le.LE()
        strs, pool = [], {}
        for va in extract.EXE_IDS:
            orig = bytes(L.img[1][va - 0x178000:]).split(b'\0')[0]
            j = self.jp('EX:%x' % va, orig, None)
            if j is None: continue
            sites = [L.objs[oi]['base'] + off for oi, off, st, to, tgt in L.fix if off >= 0 and L.objs[to]['base'] + tgt == va]
            sites = [s if s < 0x178000 else 0x80000000 | s for s in sites]
            if not sites: continue
            same = [o for o, b, s in self.strs if b == j + b'\0']
            off = same[0] if same else self.alloc(len(j) + 1, 4)
            strs.append((off, j + b'\0', sites))
        return strs

    def sect_d(self):
        """Battle at Antares 用 'D': EXE の文の英文と訳（antares.dll の中の同じ英文を差し替える）
        u32 件数, {u16 英文の長さ, u16 訳の長さ, 英文, 訳}"""
        import extract
        L = le.LE()
        out = []
        # antares.dll では設定の変数名（ai antaran_fleet ship_limit offensive など）と同じ文字列は変えない。
        # baa/text/config_ids.txt = Battle at Antares の設定の名前の一覧（baa/tools/baa_update.py が作る）
        skip = {b'defensive', b'offensive'}
        p = os.path.join(ROOT, 'baa', 'text', 'config_ids.txt')
        if os.path.exists(p): skip |= {w.encode() for w in open(p, encoding='utf-8').read().split()}
        for va in extract.EXE_IDS:
            orig = bytes(L.img[1][va - 0x178000:]).split(b'\0')[0]
            j = self.jp('EX:%x' % va, orig, None)
            if j is None or not orig: continue
            if orig in skip: continue
            out.append(struct.pack('<HH', len(orig), len(j)) + orig + j)
        return struct.pack('<I', len(out)) + b''.join(out)

    def sect_s(self, strs):
        out = struct.pack('<I', len(strs))
        for off, b, sites in strs:
            out += struct.pack('<3I', off, len(b), len(sites)) + b''.join(struct.pack('<I', s) for s in sites)
            out += b + bytes((-len(b)) % 4)
        return out

    def sect_r(self):
        return struct.pack('<I', len(self.reps)) + b''.join(struct.pack('<3I', *r) for r in self.reps)


def exe_ops(vs_end, path=None):
    L = le.LE(path) if path else le.LE()
    d = L.d
    objtab = L.le + struct.unpack_from('<I', d, L.le + 0x40)[0]
    vs = (vs_end + 0xfff) & ~0xfff
    assert struct.unpack_from('<I', d, objtab + 24)[0] == 0x5dcd0
    ops = [(0, 0, objtab + 24, struct.pack('<I', vs))]
    fo = L.file_off(0x10ff90)
    assert d[fo:fo + 4] == bytes.fromhex('fb83e4fc'), d[fo:fo + 4].hex()
    ops.append((0, 0, fo, b'\xfe\x38\x70\x00'))
    return ops, d


G150 = os.path.join(ROOT, 'test', 'game150')       # ファンパッチ 1.51 を入れたゲームのコピー（版違いの LBX・ORION150.EXE の元）
LANGS = ('de', 'fr', 'es', 'it')


def load150():
    """1.51 で変わった英文の訳 {英文: 訳}（text/src150.json + text/out150/*.json + text/fix150.json）"""
    import glob
    p = os.path.join(ROOT, 'text', 'src150.json')
    if not os.path.exists(p): return {}
    items = json.load(open(p, encoding='utf-8'))
    out = {}
    for q in sorted(glob.glob(os.path.join(ROOT, 'text', 'out150', '*.json'))): out.update(json.load(open(q, encoding='utf-8')))
    res = {}
    for it in items:
        t = it.get('ja') if it['kind'] == 'norm' else out.get(it['key'])
        if t is not None: res[it['en']] = t
    p = os.path.join(ROOT, 'text', 'fix150.json')
    if os.path.exists(p): res.update(json.load(open(p, encoding='utf-8')))
    return res


def variants150():
    """[(ファイル名, 場所)]: 1.51 の 150 フォルダの中の、英語版の版違いの LBX（同じ中身は一度だけ）"""
    import glob
    seen, out = set(), []
    for p in sorted(glob.glob(os.path.join(G150, '150', '**', '*.LBX'), recursive=True)):
        parts = os.path.relpath(p, G150).replace(os.sep, '/').split('/')
        if any(x in LANGS for x in parts): continue
        d = open(p, 'rb').read()
        k = (os.path.basename(p).upper(), zlib.crc32(d))
        if k in seen: continue
        seen.add(k)
        out.append((k[0], p))
    return out


def load_ext150():
    p = os.path.join(ROOT, 'text', 'ext150.json')
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else []


def ext150_ops(d, enc):
    """ORION150.EXE の後ろの拡張（1.51 が足したコード）の画面の文を、その場で（同じ長さに収めて）日本語にする"""
    ops = []
    for a, en, ja in load_ext150():
        fo = int(a, 16); eb = en.encode('latin1')
        assert d[fo:fo + len(eb) + 1] == eb + b'\0', (a, en, d[fo:fo + len(eb) + 1])
        for wrap in (True, 'sparse', False):
            b = enc.encode(ja, wrap=wrap)
            if len(b) <= len(eb): break
        else: raise SystemExit('ext150: too long %s %r (%d > %d)' % (a, ja, len(b), len(eb)))
        ops.append((0, 0, fo, b + bytes(len(eb) + 1 - len(b))))
    return ops


def cfg_tr(by_en):
    """1.51 の改造の .CFG の名前（tech_name など）の訳 {英文: 訳}（text/cfg150.json が先）"""
    import cfg150
    p = os.path.join(ROOT, 'text', 'cfg150.json')
    fix = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    res, miss = {}, set()
    if not os.path.isdir(G150): return res
    for q in cfg150.files():
        for off, s, k in cfg150.items(q):
            t = fix.get(s) or by_en.get(s)
            if t: res[s] = untok(t)
            else: miss.add(s)
    for s in sorted(miss): print('!! cfg: no translation for %r' % s)
    return res


def cfg_sects(cfgtr, enc):
    """1.51 の改造の .CFG: \"...\" の中の名前を置き換える（kind 2、op 3: 元の長さ = en）"""
    import cfg150
    out = []
    for q in cfg150.files():
        its = [(off, s) for off, s, k in cfg150.items(q) if s in cfgtr]
        if not its: continue
        d = open(q, 'rb').read()
        ops = []
        for off, s in its:
            b = enc.encode(cfgtr[s], wrap=False)
            assert 0x22 not in b and 0x0a not in b and 0x0d not in b
            ops.append((3, len(s.encode('latin1')), off, b))
        body = os.path.basename(q).encode().ljust(16, bytes(1)) + struct.pack('<4I', 2, len(d), zlib.crc32(d) & 0xffffffff, len(ops))
        for op, ol, off, b in ops: body += struct.pack('<BBHII', op, 0, ol, off, len(b)) + b
        out.append(sect('X', body))
        print('cfg %s: %d names' % (os.path.relpath(q, G150), len(ops)))
    return out


def main():
    test = 'test' in sys.argv[1:]
    src, tr = texts.load()
    srcen = {x['id']: x['en'] for x in src}
    by_en = {}
    for x in src:
        if x['id'] in tr: by_en.setdefault(x['en'], tr[x['id']])
    tr150 = load150()
    by_en.update(tr150)
    cfgtr = cfg_tr(by_en)
    # Battle at Antares の改造のパッケージだけにある文の訳 {英文: 訳}
    p = os.path.join(ROOT, 'text', 'baa_mods.json')
    trbaa = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    for k, v in trbaa.items(): by_en.setdefault(k, v)
    p = os.path.join(ROOT, 'text', 'cfg150.json')
    cfgfix = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    alltext = [untok(v) for v in list(tr.values()) + list(tr150.values())] + [x[2] for x in load_ext150()] + list(cfgtr.values())
    alltext += [untok(v) for v in list(trbaa.values()) + list(cfgfix.values())] + ['ターン／']
    if test: alltext.append('日')
    enc = Encoder.make(alltext)
    B = Builder(tr, enc, test, srcen, by_en)
    out = []
    out.append(sect('G', enc.glyph_section()))
    # 'U' 字の番号 → Unicode（Battle at Antares 用: Godot へ渡す文を日本語に直す）。0 番は「□」
    uni = [0x25a1] + [ord(c) for c in enc.chars]
    out.append(sect('U', struct.pack('<I', len(uni)) + struct.pack('<%dH' % len(uni), *uni)))
    fops, fd, hf = font_ops()
    out.append(sect('H', hf))
    out.append(file_sect('FONTS.LBX', 1, fd, fops))
    byfile = collections.OrderedDict()
    for spec in SPECS: byfile.setdefault(spec[1], []).append(spec)
    import imgjp
    base_imgs = imgjp.build()
    imgs = collections.OrderedDict()
    for (fn, ent), b in base_imgs.items(): imgs.setdefault(fn, []).append((2, ent, 0, b))
    vars150 = variants150() if os.path.isdir(G150) else []
    # 文の入れ物の大きさ: 元の LBX と 1.51 の版違いのいちばん大きいものに合わせる
    B.dry = True
    for fn, specs in byfile.items(): B.lbx_ops(fn, specs)
    good150 = []
    for fn, p in vars150:
        if fn not in byfile: good150.append((fn, p)); continue
        try: B.lbx_ops(fn, byfile[fn], p); good150.append((fn, p))
        except (IndexError, struct.error, AssertionError): print('!! 1.51 %s: text layout differs, skipped' % os.path.relpath(p, G150))
    B.dry = False; B.too_long = []
    for fn, specs in byfile.items():
        ops, d = B.lbx_ops(fn, specs)
        ops += imgs.pop(fn, [])
        if ops: out.append(file_sect(fn, 1, d, ops))
    for fn, ops in imgs.items():
        out.append(file_sect(fn, 1, lbx.read(fn)[0], ops))
    print('images', sum(len(v) for v in imgs.values()))
    n150 = 0
    for fn, p in good150:
        ops, d = B.lbx_ops(fn, byfile[fn], p) if fn in byfile else ([], open(p, 'rb').read())
        if any(f == fn for f, e in base_imgs):
            ops += [(2, j, 0, b) for j, b in sorted(imgjp.build_variant(fn, p, base_imgs).items())]
        if ops: out.append(file_sect(fn, 1, d, ops)); n150 += 1
    print('1.51 files', n150)
    B.strs = B.exe_strings()
    out.append(sect('S', B.sect_s(B.strs)))
    out.append(sect('D', B.sect_d()))
    p150 = os.path.join(G150, 'ORION150.EXE')
    if os.path.exists(p150):
        s150 = B.exe_strings(p150)
        out.append(sect('T', B.sect_s(s150)))
    out.append(sect('R', B.sect_r()))
    xops, xd = exe_ops(POOL_BASE + len(B.pool))
    out.append(file_sect('ORION2.EXE', 0, xd, xops))
    if os.path.exists(p150):
        xops, xd = exe_ops(POOL_BASE + len(B.pool), p150)
        xops += ext150_ops(xd, enc)
        out.append(file_sect('ORION150.EXE', 0, xd, xops))
    out += cfg_sects(cfgtr, enc)
    import baa_mods
    if 'moo2' not in sys.argv[1:]:     # moo2: マスター・オブ・オリオン2 だけの配布物（Battle at Antares の改造の文を入れない）
        out += baa_mods.sections(B, byfile, lambda s: cfgfix.get(s) or by_en.get(s), base_imgs,
                                 os.path.join(ROOT, 'build', 'baa', 'mods_missing.txt'))
    blob = b'MO2J' + struct.pack('<I', len(out)) + b''.join(out)
    os.makedirs(os.path.join(ROOT, 'build'), exist_ok=True)
    open(os.path.join(ROOT, 'build', 'patch.bin'), 'wb').write(blob)
    with open(os.path.join(ROOT, 'build', 'too_long.txt'), 'w', encoding='utf-8') as f:
        for x in B.too_long: f.write('%s\t%s\t%s\t%s\n' % x)
    print('patch.bin', len(blob), 'glyphs', len(enc.chars) + 1, 'translated', len(tr), 'too long', len(B.too_long),
          'pool', len(B.pool), 'exe strings', len(B.strs), 'reps', len(B.reps))


if __name__ == '__main__':
    main()
