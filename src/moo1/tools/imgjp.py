# LBX の画像（type 0）の中の英語を消して日本語を描く
#   python tools/imgjp.py [preview]   → build/img/<LBX>_<n>.bin（新しい項目）と、preview なら capture/img/*.png（見比べ用）
# 字形は OFL の美咲ゴシック第2（8 ドット）と k8x12（12 ドット）。色は元の字の色（行ごと）、透明な字は透明のまま
import sys, os, struct, collections, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lbx, lbximg, jpenc
from imgspec import SPEC

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
T = 'T'            # 透明（None）を表す色の値
PAL = None          # 今の画像のパレット（pick に使う）
RECS = None         # 描いた字の記録（16 ドット表示用。build が集める）

_fonts = {}
def font(kind):
    if kind not in _fonts:
        fn = {'m': 'misaki_gothic_2nd.bdf', 'k': 'k8x12.bdf'}[kind]
        _fonts[kind] = jpenc.load_bdf(os.path.join(ROOT, 'font', fn))
    return _fonts[kind]


def glyph(ch, kind):
    """→ (幅, 行のビット列のリスト)。半角は幅 4（美咲）/ 6（k8x12）"""
    bdf, asc = font(kind)
    rows = 8 if kind == 'm' else 12
    g = jpenc.place(bdf, asc, ch, rows)
    if g is None: raise KeyError(ch)
    if ord(ch) < 0x100 or 0xff61 <= ord(ch) <= 0xff9f:
        w = 4 if kind == 'm' else 6
    else:
        w = 8
    return w, list(g)


def text_size(s, kind, gap=0):
    w = sum(glyph(c, kind)[0] for c in s) + gap * max(0, len(s) - 1)
    return w, (8 if kind == 'm' else 12)


# ------------------------------------------------------------ 列の符号化
def parse_cols(x, hd, f):
    """フレーム f の列ごとの元のバイト列"""
    p = hd['offs'][f] + 1
    end = hd['offs'][f + 1]
    cols = []
    for c in range(hd['w']):
        if p >= end: cols.append(b'\xff'); continue
        if x[p] == 0xff: cols.append(b'\xff'); p += 1; continue
        n = x[p + 1]
        cols.append(bytes(x[p:p + 2 + n])); p += 2 + n
    return cols


def enc_col(buf, w, h, c):
    runs = []
    y = 0; last = 0
    while y < h:
        if buf[y * w + c] is None: y += 1; continue
        y0 = y
        while y < h and buf[y * w + c] is not None: y += 1
        runs.append((y0 - last, [buf[k * w + c] for k in range(y0, y)]))
        last = y
    if not runs: return b'\xff'
    body = b''
    for skip, px in runs:
        data = b''; i = 0
        while i < len(px):
            v = px[i]; n = 1
            while i + n < len(px) and px[i + n] == v and n < 32: n += 1
            if n >= 3 or v >= 0xe0:
                data += bytes([0xdf + n, v]); i += n
            else:
                data += bytes([v]); i += 1
        while len(data) > 255:
            raise ValueError('run too long')
        body += bytes([len(data), skip]) + data
    assert len(body) <= 255, ('column too big', c, len(body))
    return bytes([0x80, len(body)]) + body


def encode(x, hd, olds, news):
    """olds/news: フレームごとの描いた後の画面（list）。変わった列だけ作り直す"""
    w, h = hd['w'], hd['h']
    out_frames = []
    for f in range(hd['frames']):
        cols = parse_cols(x, hd, f)
        flag = x[hd['offs'][f]]
        if olds[f] == news[f]:
            out_frames.append(bytes([flag]) + b''.join(cols)); continue
        prev = news[f - 1] if f else [None] * (w * h)
        for c in range(w):
            if any(olds[f][y * w + c] != news[f][y * w + c] for y in range(h)):
                if flag == 0:
                    # 前のフレームに重ねる: この列は今のフレームの絵を全部描く（透明に戻す所があれば困る）
                    for y in range(h):
                        if news[f][y * w + c] is None and prev[y * w + c] is not None:
                            raise ValueError('delta frame cannot clear pixel')
                cols[c] = enc_col(news[f], w, h, c)
        out_frames.append(bytes([flag]) + b''.join(cols))
    # ヘッダとパレット情報はそのまま、フレームの位置を作り直す
    first = hd['offs'][0]
    head = bytearray(x[:first])
    tail_pal = b''
    pos = first
    offs = []
    for fr in out_frames:
        offs.append(pos); pos += len(fr)
    offs.append(pos)
    struct.pack_into('<%dI' % (hd['frames'] + 1), head, 18, *offs)
    # 最後のフレームの後ろに何か（パレットなど）があれば残す
    rest = x[hd['offs'][-1]:]
    if rest:
        if hd['paloff'] and hd['paloff'] >= hd['offs'][-1]:
            raise ValueError('palette after frames')
    return bytes(head) + b''.join(out_frames) + bytes(rest)


# ------------------------------------------------------------ 描き直し
def mode(vals):
    c = collections.Counter(vals)
    return c.most_common(1)[0][0] if c else None


def redraw(buf, w, h, item, ref=None):
    """buf: 1 フレームの画面（list, None=透明）を書き換える。ref は字の場所を探すのに使うフレーム（既定は buf）"""
    x0, y0, x1, y1 = item['rect']
    ref = ref or buf
    px = lambda b, x, y: b[y * w + x]
    area = [(x, y) for y in range(y0, y1) for x in range(x0, x1)]
    bg = item.get('bg', 'auto')
    ring = [(x, y) for x, y in area if x in (x0, x1 - 1) or y in (y0, y1 - 1)]
    inner = [(x, y) for x, y in area if not (x in (x0, x1 - 1) or y in (y0, y1 - 1))]
    if bg == 'auto':
        bgv = mode(px(ref, x, y) for x, y in (ring if item.get('bgring') else area))
    else:
        bgv = None if bg == T else bg
    # 字の色: 指定（tc）か、地以外で一番多い色（枠の線などを字と見ないように、その色の点だけを字とする）
    tc = item.get('tc')
    if tc is None or tc == 'all':
        # 内側に多く、縁（ボタンの立体の線など）に少ない色を字の色とする
        ci = collections.Counter(px(ref, x, y) for x, y in inner)
        cr = collections.Counter(px(ref, x, y) for x, y in ring)
        cand = [(ci[v] - 3 * cr[v], v) for v in ci if v != bgv]
        main = [max(cand, key=lambda t: t[0])[1]] if cand else []
        pick = item.get('pick')            # 'dark' / 'bright': 多い色の中で一番暗い・明るい色
        if pick and PAL is not None:
            tot = sum(ci[v] for v in ci if v != bgv)
            many = [v for v in ci if v != bgv and ci[v] >= 0.1 * tot]
            lum = lambda v: -1 if v is None else sum(PAL[v])
            if many: main = [(min if pick == 'dark' else max)(many, key=lum)]
        erase_all = tc == 'all'
        tc = main
    else:
        tc = [None if v == T else v for v in tc]
    textpx = [(x, y) for x, y in area if px(ref, x, y) in tc and px(ref, x, y) != bgv]
    if not textpx:
        tx0, ty0, tx1, ty1 = x0, y0, x1, y1
    else:
        tx0 = min(x for x, y in textpx); tx1 = max(x for x, y in textpx) + 1
        ty0 = min(y for x, y in textpx); ty1 = max(y for x, y in textpx) + 1
    if item.get('tc') == 'all':
        allpx = [(x, y) for x, y in area if px(ref, x, y) != bgv]
        if allpx:
            tx0 = min(tx0, min(x for x, y in allpx)); tx1 = max(tx1, max(x for x, y in allpx) + 1)
            ty0 = min(ty0, min(y for x, y in allpx)); ty1 = max(ty1, max(y for x, y in allpx) + 1)
    pad = item.get('pad', 0)
    if textpx:
        tx0 = max(x0, tx0 - pad); ty0 = max(y0, ty0 - pad); tx1 = min(x1, tx1 + pad); ty1 = min(y1, ty1 + pad)
    # 行ごとの字の色（元の字の色。透明もあり得る）
    rowcol = {}
    for y in range(ty0, ty1):
        v = [px(buf, x, y) for x, yy in textpx if yy == y]
        if v: rowcol[y] = mode(v)
    fg = item.get('fg')
    # 消す（行ごとの地の色。fill='row' は字の左右の地の色、既定は地の色 1 つ）
    for y in range(ty0, ty1):
        if item.get('fillcol') is not None:
            v = px(buf, item['fillcol'], y)
        elif item.get('fill') == 'row':
            side = [px(buf, x, y) for x in list(range(max(0, tx0 - 3), tx0)) + list(range(tx1, min(w, tx1 + 3)))]
            v = mode(side) if side else bgv
        else:
            v = bgv
        for x in range(tx0, tx1):
            buf[y * w + x] = v
    pre = list(buf)                      # 字を描く前（地の色を 16 ドット表示で使う）
    # 描く
    kind = item.get('font', 'm')
    lines = item['text'].split('\n')
    gap = item.get('gap', 0)
    lh = (8 if kind == 'm' else 12) + item.get('lead', 0)
    th = lh * len(lines) - item.get('lead', 0)
    cy0 = (ty0 + ty1) // 2 if textpx else (y0 + y1) // 2
    top = item.get('top', cy0 - th // 2 + item.get('dy', 0))
    gh = 7 if kind == 'm' else 11       # 字の実際の高さ
    for li, line in enumerate(lines):
        lw, _ = text_size(line, kind, gap)
        g2 = gap
        if lw > (x1 - x0) and gap == 0:          # 入らなければ字の間を詰める
            g2 = -1; lw, _ = text_size(line, kind, g2)
        if item.get('align', 'c') == 'c':
            cx = (tx0 + tx1) // 2 if (textpx and not item.get('center_rect')) else (x0 + x1) // 2
            left = cx - lw // 2 + item.get('dx', 0)
        else:
            left = item.get('left', tx0)
        yb = top + li * lh
        xx = left
        for ch in line:
            gw, rows = glyph(ch, kind)
            for r, bits in enumerate(rows):
                y = yb + r
                if not (0 <= y < h): continue
                for k in range(8):
                    if bits & (0x80 >> k) and 0 <= xx + k < w:
                        if fg is not None:
                            col = None if fg == T else fg
                        else:
                            # 元の字の同じ高さの割合の行の色
                            if rowcol:
                                ks = sorted(rowcol)
                                ry = ks[0] + (y - yb) * (len(ks) - 1) // max(1, gh - 1) if len(ks) > 1 else ks[0]
                                ry = min(ks, key=lambda q: abs(q - ry))
                                col = rowcol[ry]
                            else:
                                col = 0
                        sh = item.get('shadow')
                        if sh is not None and 0 <= xx + k + 1 < w and 0 <= y + 1 < h and buf[(y + 1) * w + xx + k + 1] == (bgv if bgv is not None else None):
                            buf[(y + 1) * w + xx + k + 1] = None if sh == T else sh
                        buf[y * w + xx + k] = col
            if RECS is not None and ch != ' ':
                RECS.append(dict(x=xx, y=yb, ch=ch, kind=kind, gw=gw, pre=pre))
            xx += gw + g2
    return (tx0, ty0, tx1, ty1)


TYPES = set()


def glyph_type(buf, w, h, r):
    """描いた字 1 つの画面上の形（16 ドット表示で探す・描き直すためのもの）
    → (字, 種類, 幅, 高さ, 点の色[行][列]（None=透明）, 字の点の印[行], 地の色[行]（None=分からない）) か None"""
    gh = 8 if r['kind'] == 'm' else 12
    cw = min(r['gw'], 8)
    gw_, rows = glyph(r['ch'], r['kind'])
    cells, gm, bgr = [], [], []
    for yy in range(gh):
        y = r['y'] + yy
        row, m = [], 0
        for k in range(cw):
            x = r['x'] + k
            v = buf[y * w + x] if (0 <= x < w and 0 <= y < h) else None
            row.append(v)
            if rows[yy] & (0x80 >> k) and 0 <= x < w and 0 <= y < h: m |= 1 << k
        cells.append(tuple(row)); gm.append(m)
        if 0 <= y < h:
            seg = [r['pre'][y * w + x] for x in range(max(0, r['x']), min(w, r['x'] + cw))]
            bgr.append(mode(seg) if seg else None)
        else:
            bgr.append(None)
    if not any(gm):
        return None
    return (r['ch'], r['kind'], cw, gh, tuple(cells), tuple(gm), tuple(bgr))


def build(preview=False):
    from PIL import Image
    out = {}
    TYPES.clear()
    pdir = os.path.join(ROOT, 'capture', 'img')
    if preview: os.makedirs(pdir, exist_ok=True)
    for (fn, ent), items in SPEC.items():
        x = lbx.read(fn)[2][ent]
        hd, frames = lbximg.decode_indexed(x)
        news = [list(fr) for fr in frames]
        global PAL
        PAL = lbximg.own_palette(x, lbximg.palette_for(fn, ent))
        global RECS
        recs = [[] for _ in range(hd['frames'])]
        for it in items:
            for f in it.get('frames', range(hd['frames'])):
                RECS = recs[f]
                redraw(news[f], hd['w'], hd['h'], it, ref=frames[f])
                RECS = None
        for f in range(hd['frames']):
            for r in recs[f]:
                t = glyph_type(news[f], hd['w'], hd['h'], r)
                if t: TYPES.add(t)
        newx = encode(x, hd, frames, news)
        hd2, chk = lbximg.decode_indexed(newx)
        assert chk == news, (fn, ent, 'roundtrip')
        out[(fn, ent)] = newx
        if preview:
            pal = lbximg.own_palette(x, lbximg.palette_for(fn, ent))
            ims = []
            for fr in list(frames) + news:
                im = Image.new('RGB', (hd['w'], hd['h']))
                im.putdata([(255, 0, 255) if v is None else pal[v] for v in fr])
                ims.append(im)
            z = 3 if hd['w'] <= 120 else 2
            W = Image.new('RGB', ((hd['w'] * z + 4) * hd['frames'], (hd['h'] * z + 4) * 2), (40, 40, 40))
            for i, im in enumerate(ims):
                W.paste(im.resize((hd['w'] * z, hd['h'] * z), Image.NEAREST), ((i % hd['frames']) * (hd['w'] * z + 4), (i // hd['frames']) * (hd['h'] * z + 4)))
            W.save(os.path.join(pdir, '%s_%d.png' % (fn[:-4], ent)))
    return out


if __name__ == '__main__':
    o = build(preview='preview' in sys.argv)
    print(len(o), 'images')


def image_glyph_section():
    """'I' 節（16 ドット表示で、画像の中の字を画面から探して描き直すための表）。build() の後に呼ぶ
    u32 字の数, {u16 行[16]}（東雲 16 / 半角は東雲 8x16、上位ビットが左）
    u32 形の数, 形 158 バイト: u16 字, u8 幅, u8 高さ, u8 上下のずらし（出力の点）, u8 16 ドットの字の幅,
      u8 探す行, u8 探す点の列, u8 探す色, u8 0, u16 探す行の同じ色の印, u16 探す行の分かる点の印,
      u8 色[12][8], u8 分かる点（透明でない）[12], u8 字の点[12], u16 地の色[12]（0xFFFF = 分からない）"""
    import jpenc as J
    bs, asc = J.load_bdf(os.path.join(ROOT, 'font', 'shnmk16.bdf'))
    b14, a14 = J.load_bdf(os.path.join(ROOT, 'font', 'shnmk14.bdf'))
    ba, aa = J.load_bdf(os.path.join(ROOT, 'font', 'shnm8x16a.bdf'))
    bk, ak = J.load_bdf(os.path.join(ROOT, 'font', 'shnm6x12r.bdf'))      # 半角カナ（JIS X 0201）
    chars, cidx, recs = [], {}, []
    def hires14(ch):
        rows = [0] * 16
        j = J.jis_of(ch) if ord(ch) >= 0x100 else None
        if j is None or j not in b14:
            return hires(ch)[0]
        (w, h, xo, yo), rr = b14[j]
        top = a14 - (h + yo)
        nb = ((w + 7) // 8) * 8
        for i, r in enumerate(rr):
            if 0 <= top + i < 14: rows[top + i] = ((r << (16 - nb)) >> xo) & 0xffff
        return rows
    def hires(ch):
        rows = [0] * 16
        if ord(ch) < 0x100:
            (w, h, xo, yo), rr = ba[ord(ch)]
            top = aa - (h + yo)
            for i, r in enumerate(rr):
                if 0 <= top + i < 16: rows[top + i] = (r << 8) >> xo & 0xffff
            return rows, 8
        if 0xff61 <= ord(ch) <= 0xff9f:            # 半角カナ: 6x12 の字を 8x16 の枠の中ほどに置く
            (w, h, xo, yo), rr = bk[ord(ch) - 0xff61 + 0xa1]
            top = ak - (h + yo) + 2
            for i, r in enumerate(rr):
                if 0 <= top + i < 16: rows[top + i] = (r << 8) >> (xo + 1) & 0xffff
            return rows, 8
        j = J.jis_of(ch)
        (w, h, xo, yo), rr = bs[j]
        top = asc - (h + yo)
        nb = ((w + 7) // 8) * 8
        for i, r in enumerate(rr):
            if 0 <= top + i < 16: rows[top + i] = ((r << (16 - nb)) >> xo) & 0xffff
        return rows, 16
    skipped = 0
    for (ch, kind, cw, gh, cells, gm, bgr) in sorted(TYPES, key=lambda t: (t[0], t[1], str(t[4]))):
        opq = [sum(1 << k for k in range(cw) if cells[r][k] is not None) for r in range(gh)]
        vals = [v for row in cells for v in row if v is not None]
        if len(vals) < 16:
            skipped += 1; continue
        best = None
        for r in range(gh):
            # 透明な字の点（下が見える）は地の色と違うはずなので、探す印に入れてよい
            holes = gm[r] & ~opq[r]
            care = opq[r] | holes
            for c in set(v for v in cells[r] if v is not None):
                m = sum(1 << k for k in range(cw) if cells[r][k] == c)
                if m == care or not m: continue
                tr = sum(1 for k in range(cw - 1) if ((m >> k) & 1) != ((m >> (k + 1)) & 1))
                sc = tr * 10 + bin(m).count('1') - (15 if c == 0 else 0) + (5 if care == (1 << cw) - 1 else 0)
                if best is None or sc > best[0]: best = (sc, r, c, m, care)
        textlike = 0
        if best is None:
            # 地が透明（字の点だけ）: ふつうの文の字と同じに、字の点のまわりは字の色でないとして探す
            full = (1 << cw) - 1
            for r in range(gh):
                vs = set(cells[r][k] for k in range(cw) if gm[r] & (1 << k) and cells[r][k] is not None)
                if len(vs) != 1: continue
                c = vs.pop()
                m = sum(1 << k for k in range(cw) if cells[r][k] == c)
                tr = sum(1 for k in range(cw - 1) if ((m >> k) & 1) != ((m >> (k + 1)) & 1))
                if m == full or tr < 2: continue
                if best is None or tr > best[0]: best = (tr, r, c, m, full)
            textlike = 1
        if best is None:
            skipped += 1; continue
        _, r0, kc, km, kcare = best
        fx = (km & -km).bit_length() - 1
        if ch not in cidx:
            cidx[ch] = len(chars); chars.append(hires(ch))
        rows16, hw = chars[cidx[ch]]
        b = struct.pack('<HBBBBBBBBHH', cidx[ch], cw, gh, 0 if kind == 'm' else 4, hw, r0, fx, kc, textlike, km, kcare)
        cb = bytearray(96)
        for r in range(gh):
            for k in range(cw):
                if cells[r][k] is not None: cb[r * 8 + k] = cells[r][k]
        b += bytes(cb) + bytes(opq + [0] * (12 - gh)) + bytes(list(gm) + [0] * (12 - gh))
        b += struct.pack('<12H', *([0xffff if v is None else v for v in bgr] + [0xffff] * (12 - gh)))
        assert len(b) == 158
        recs.append(b)
    print('画像の字の形', len(recs), '（探せないので除いた', skipped, '）、字', len(chars))
    out = struct.pack('<I', len(chars)) + b''.join(struct.pack('<16H', *r) for r, _ in chars)
    out += b''.join(struct.pack('<16H', *hires14(ch)) for ch in sorted(cidx, key=cidx.get))
    return out + struct.pack('<I', len(recs)) + b''.join(recs)
