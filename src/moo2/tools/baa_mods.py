# Battle at Antares の改造のパッケージ（data/mods/*.zip）の中の文を日本語にする 'X' 節（kind 3）を作る
#  zip の名前ごとに 1 節: 名前16, u32 3, u32 0, u32 0, u32 書き換える中身の数（DLL は zip を名前だけで当てる）
#  中身ごと: u16 名前の長さ, u8 種類, u8 0, u32 元の中身の CRC（0 = 問わない）, u32 操作の数（種類 5 はバイト数）, 名前, 操作
#   種類 1: LBX まるごと（LBX の操作）  4: LBX の一つの項目（項目の操作）  … 中身の CRC が合うときだけ
#   種類 6: 設定 .cfg の名前（name = "英文" → "訳"）  7: 文の上書き .json5（番号: "英文" → "訳"）… 中身が変わっても効く
#    操作 = u16 英文の長さ, u16 訳の長さ, 英文, 訳（どちらもファイルに書かれたままのバイト）
#  改造の zip は版ごとに baa/mods/<版>/ に置いておく（環境変数 BAA_MODS で場所を ; 区切りで指定してもよい）。
#  どの版の中身にも当たるように、全部の版の中身をまとめる（同じ名前・同じ CRC は一つ）
#  python tools/baa_mods.py   訳の無い文を書き出す（build/baa/mods_missing.txt）
import os, sys, re, json, struct, zlib, zipfile, collections, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import lbx
from extract import tok, untok, is_text
from jpenc import ZW

def mods_dirs():
    if os.environ.get('BAA_MODS'): return [d for d in os.environ['BAA_MODS'].split(';') if d]
    base = os.path.join(ROOT, 'baa', 'mods')
    if not os.path.isdir(base): return []
    vk = lambda v: [int(x) if x.isdigit() else x for x in re.split(r'[.-]', v)]
    return [os.path.join(base, v) for v in sorted(os.listdir(base), key=vk) if os.path.isdir(os.path.join(base, v))]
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


SIDE_PAT = re.compile(rb'^[ \t]*"?(\d+)"?[ \t]*:[ \t]*"((?:[^"\\\n]|\\.)*)"', re.M)


def member_ops(B, byfile, zname, name, data, miss, cfgtr, base_imgs):
    """→ (種類, 操作) / None。種類 6・7 の操作は {英文のバイト: 訳のバイト}、ほかは (バイト列, 操作の数)"""
    up = name.upper()
    base = os.path.basename(name).lower()
    if up.startswith('DATA/') and up.endswith('.JSON5'):
        stem = base[:-6]
        if stem not in SIDECAR_CAP: return None
        pairs = {}
        for m in SIDE_PAT.finditer(data):
            k, raw = int(m.group(1)), m.group(2)
            v = json.loads('"%s"' % raw.decode('utf-8')).encode('latin1')
            t = B.by_en.get(tok(v))
            if t is None:
                if is_text(v): miss.append(('%s:%s:%d' % (zname, stem, k), v))
                continue
            b = encode(B, t, SIDECAR_CAP[stem](k), '%s:%s:%d' % (zname, stem, k))
            assert 0 not in b
            ja = esc(b).encode('ascii')
            if raw not in pairs or len(ja) < len(pairs[raw]): pairs[raw] = ja
        return (7, pairs) if pairs else None
    if up.startswith('CONFIG/') and up.endswith('.CFG'):
        pairs = {}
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
                pairs[m.group(1)] = b.decode('cp850').encode('utf-8').replace(b'\\', b'\\\\').replace(b'"', b'\\"')
        return (6, pairs) if pairs else None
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
    return kind, (body, len(ops))


def sections(B, byfile, cfgtr, base_imgs, report=None):
    from make_patch import sect
    out, miss = [], []
    dirs = [d for d in mods_dirs() if os.path.isdir(d)]
    if not dirs: print('!! no BaA mods folder'); return out
    zips = collections.OrderedDict()          # zip の名前 → [各版のパス]
    for d in dirs:
        for zn in sorted(os.listdir(d)):
            if zn.lower().endswith('.zip') and not zn.lower().startswith(SKIP): zips.setdefault(zn.lower(), []).append(os.path.join(d, zn))
    with Track(B) as tr:
        for zn in sorted(zips):
            mems = collections.OrderedDict()  # (名前, CRC) → (種類, 本体, 数)。種類 6・7 は (名前, 0) にまとめる
            seen = set()
            for p in zips[zn]:
                zf = zipfile.ZipFile(p)
                for zi in zf.infolist():
                    if zi.filename.endswith('/'): continue
                    data = zf.read(zi)
                    crc = zlib.crc32(data) & 0xffffffff
                    if (zi.filename, crc) in seen: continue
                    seen.add((zi.filename, crc))
                    r = member_ops(B, byfile, zn, zi.filename, data, miss, cfgtr, base_imgs)
                    if r is None: continue
                    kind, v = r
                    if kind in (6, 7):
                        key = (zi.filename, 0)
                        old = mems.get(key)
                        pairs = dict(old[1]) if old else {}
                        for en, ja in v.items(): pairs.setdefault(en, ja)
                        mems[key] = (kind, pairs)
                    else:
                        mems[(zi.filename, crc)] = (kind, v)
            if not mems: continue
            blobs = []
            for (nm, crc), (kind, v) in mems.items():
                if kind in (6, 7):
                    body = b''.join(struct.pack('<HH', len(en), len(ja)) + en + ja for en, ja in sorted(v.items(), key=lambda x: (-len(x[0]), x[0])))
                    cnt = len(v)
                else:
                    body, cnt = v
                nb = nm.encode('utf-8')
                blobs.append(struct.pack('<HBBII', len(nb), kind, 0, crc, cnt) + nb + body)
            body = zn.upper().encode().ljust(16, b'\0') + struct.pack('<4I', 3, 0, 0, len(blobs))
            out.append(sect('X', body + b''.join(blobs)))
            print('BaA mod %s: %d files (%d versions)' % (zn, len(blobs), len(zips[zn])))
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
