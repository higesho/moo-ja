# Battle at Antares の改造のパッケージ（data/mods/*.zip）の中の文を日本語にする 'X' 節（kind 3）を作る
#  zip の名前ごとに 1 節: 名前16, u32 3, u32 zip の大きさ, u32 zip の CRC, u32 書き換える中身の数
#  中身ごと: u16 名前の長さ, u8 種類, u8 0, u32 元の中身の CRC, u32 操作の数（種類 5 はバイト数）, 名前, 操作
#   種類 1: LBX まるごと（LBX の操作）  2: 設定 .cfg（op 3 の置き換え）  4: LBX の一つの項目（項目の操作）  5: まるごと差し替え
#  python tools/baa_mods.py [zip のある場所]   訳の無い文を書き出す（build/baa/mods_missing.txt）
import os, sys, re, json, struct, zlib, zipfile, collections, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import lbx
from extract import tok, untok, is_text
from jpenc import ZW

MODS = os.environ.get('BAA_MODS', r'C:\baa\game\data\mods')
SKIP = ('japanese.zip', 'antares-ui-')
DROP_AT_START = set(range(0x80, 0x96))
# 文の上書き（sidecar）の文を入れる場所の大きさ（終わりの 0 を除く）。None = 決まりなし
SIDECAR_CAP = {
    'estrings': lambda i: None, 'hestrngs': lambda i: None, 'rstring0': lambda i: None, 'techname': lambda i: None,
    'skildesc': lambda i: 37 if i <= 27 else 254,
    'techdesc': lambda i: 99,
    'maintext': lambda i: 599,
    'eventmse': lambda i: 299,
}
# 設定の名前: design 種類 id name = "..."; と、その下の name: "..." / name_plural: "..."
CFG_PAT = re.compile(rb'(?:\bname(?:_plural)?[ \t]*=[ \t]*|^[ \t]+name(?:_plural)?:[ \t]*)"([^"\r\n]*)"', re.M)
CFG_TEMPLATES = {'$TURNS$ turns': '$TURNS$ターン', '$TOTAL_PROD$ of $PRODUCT_COST$  $TURNS$ turns': '$TOTAL_PROD$／$PRODUCT_COST$  $TURNS$ターン'}
CFG_TPL = re.compile(rb'^[ \t]+template:[ \t]*"([^"\r\n]*)"', re.M)


def esc(bs):
    out = []
    for c in bs:
        if c == 0x22: out.append('\\"')
        elif c == 0x5c: out.append('\\\\')
        elif c == 0x0a: out.append('\\n')
        elif 0x20 <= c < 0x7f: out.append(chr(c))
        else: out.append('\\u%04x' % c)
    return ''.join(out)


def json5_load(b):
    """改造の sidecar（数の鍵・// の注釈・終わりの , がある）→ {id: バイト列}"""
    t = b.decode('utf-8')
    t = re.sub(r'^\s*//.*$', '', t, flags=re.M)
    t = re.sub(r'([{,]\s*)(\d+)\s*:', r'\1"\2":', t)
    t = re.sub(r',(\s*})', r'\1', t)
    d = json.loads(t)
    return {int(k): v.encode('latin1') for k, v in d.items()}


def encode(B, t, cap, who):
    s = untok(t)
    for wrap in (True, 'sparse', False):
        b = B.enc.encode(s, wrap=wrap)
        if b[:1] and b[0] in DROP_AT_START: b = ZW + b
        if cap is None or len(b) <= cap: return b
    B.too_long.append((who, cap, len(b), t))
    return b[:cap]


def lbx_bytes(ents, typ=0):
    n = len(ents)
    hdr = 8 + 4 * (n + 1)
    offs, pos = [], hdr
    for e in ents: offs.append(pos); pos += len(e)
    offs.append(pos)
    return struct.pack('<4H', n, 0xfead, 0, typ) + struct.pack('<%dI' % (n + 1), *offs) + b''.join(ents)


class Track:
    """B.jp の訳の無い文を数える"""
    def __init__(self, B): self.B, self.orig, self.miss = B, B.jp, []
    def __enter__(self):
        def jp(id_, o, cap):
            r = self.orig(id_, o, cap)
            if r is None and is_text(o): self.miss.append((id_, o))
            return r
        self.B.jp = jp
        return self
    def __exit__(self, *a): del self.B.jp


def member_ops(B, byfile, zname, name, data, miss, cfgtr, base_imgs):
    """→ (種類, 操作のバイト列, 操作の数) / None"""
    up = name.upper()
    base = os.path.basename(name).lower()
    if up.startswith('DATA/') and up.endswith('.JSON5'):
        stem = base[:-6]
        if stem not in SIDECAR_CAP: return None
        vals = json5_load(data)
        out, n = ['{'], 0
        for k in sorted(vals):
            v = vals[k]
            t = B.by_en.get(tok(v))
            if t is None:
                if is_text(v): miss.append(('%s:%s:%d' % (zname, stem, k), v))
                b = v
            else:
                b = encode(B, t, SIDECAR_CAP[stem](k), '%s:%s:%d' % (zname, stem, k)); n += 1
                assert 0 not in b
            out.append('  %d: "%s",' % (k, esc(b)))
        out.append('}')
        if not n: return None
        body = ('\n'.join(out) + '\n').encode('ascii')
        return 5, body, len(body)
    if up.startswith('CONFIG/') and up.endswith('.CFG'):
        ops = []
        for pat in (CFG_PAT, CFG_TPL):
            for m in pat.finditer(data):
                s = m.group(1).decode('latin1')
                if not s.strip(): continue
                t = CFG_TEMPLATES.get(s) if pat is CFG_TPL else cfgtr(s)
                if t is None:
                    if pat is CFG_PAT: miss.append(('%s:%s' % (zname, name), s.encode('latin1')))
                    continue
                b = B.enc.encode(untok(t), wrap=False)
                assert not any(c < 0x20 for c in b), (s, t)
                # BaA は設定ファイルを UTF-8 で読み、CP850 にしてゲームへ渡す
                b = b.decode('cp850').encode('utf-8').replace(b'\\', b'\\\\').replace(b'"', b'\\"')
                ops.append((m.start(1), len(m.group(1)), b))
        if not ops: return None
        ops.sort()
        body = b''.join(struct.pack('<BBHII', 3, 0, ol, off, len(b)) + b for off, ol, b in ops)
        return 2, body, len(ops)
    m = re.match(r'DATA/([^/]+\.LBX)(?:/(\d+))?$', up)
    if not m: return None
    fn, ent = m.group(1), m.group(2)
    has_img = any(f == fn for f, e in base_imgs)
    if fn not in byfile and not has_img: return None
    tmp = os.path.join(tempfile.gettempdir(), 'baa_mod_' + fn)
    if ent is None:
        open(tmp, 'wb').write(data)
        kind, want = 1, None
    else:
        want = int(ent)
        d, typ, ents, offs = lbx.read(fn)
        if want >= len(ents): print('!! %s %s: no such entry' % (zname, name)); return None
        ents = list(ents); ents[want] = data
        open(tmp, 'wb').write(lbx_bytes(ents, typ))
        kind = 4
    ops = []
    if fn in byfile:
        try: ops, _ = B.lbx_ops(fn, byfile[fn], tmp)
        except (IndexError, struct.error, AssertionError) as e:
            print('!! %s %s: layout differs, skipped (%r)' % (zname, name, e)); ops = []
    if has_img and (want is None or (fn, want) in base_imgs):
        import imgjp
        ops += [(2, j, 0, b) for j, b in sorted(imgjp.build_variant(fn, tmp, base_imgs).items()) if want is None or j == want]
    if want is not None: ops = [(op, 0, off, b) for op, en, off, b in ops if en == want]
    os.remove(tmp)
    if not ops: return None
    body = b''
    for op, en, off, b in ops:
        body += struct.pack('<BBHII', op, 0, en, off, len(b) if op != 1 else b) + (b if op != 1 else b'')
    return kind, body, len(ops)


def sections(B, byfile, cfgtr, base_imgs, report=None):
    from make_patch import sect
    out, miss = [], []
    if not os.path.isdir(MODS): print('!! no BaA mods folder', MODS); return out
    with Track(B) as tr:
        for zn in sorted(os.listdir(MODS)):
            if not zn.lower().endswith('.zip') or zn.lower().startswith(SKIP): continue
            p = os.path.join(MODS, zn)
            zd = open(p, 'rb').read()
            zf = zipfile.ZipFile(p)
            mems = []
            for zi in zf.infolist():
                if zi.filename.endswith('/'): continue
                data = zf.read(zi)
                r = member_ops(B, byfile, zn, zi.filename, data, miss, cfgtr, base_imgs)
                if r is None: continue
                kind, body, cnt = r
                nm = zi.filename.encode('utf-8')
                mems.append(struct.pack('<HBBII', len(nm), kind, 0, zlib.crc32(data) & 0xffffffff, cnt) + nm + body)
            if not mems: continue
            body = zn.upper().encode().ljust(16, b'\0') + struct.pack('<4I', 3, len(zd), zlib.crc32(zd) & 0xffffffff, len(mems))
            out.append(sect('X', body + b''.join(mems)))
            print('BaA mod %s: %d files' % (zn, len(mems)))
        miss += tr.miss
    if report:
        seen = set()
        with open(report, 'w', encoding='utf-8') as f:
            for w, v in miss:
                k = tok(v)
                if k in seen: continue
                seen.add(k)
                f.write('%s\t%s\n' % (w, json.dumps(k, ensure_ascii=False)))
        print('BaA mods: untranslated', len(seen), '->', report)
    return out
