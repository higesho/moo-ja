# LBX の絵の中の英語を消して日本語を描く（MOO2）
#   python tools/imgjp.py [preview] [FILE.LBX ...]   → {(LBX, 番号): 新しい項目}（make_patch が使う）。preview なら work/imgjp/*.png（上が元、下が新）
# 字形: 東雲 12/14/16（PD）と美咲ゴシック第2（8 ドット, OFL）。半角は k8x12 / 東雲 8x16 半角
# こまが 2 つ以上の絵（ボタン）は、こま 1 以降が前のこまへの重ね描き（透明 = 前のまま）。重ねた後の絵を直し、こまごと全部を書く
# 字の見つけ方: 行ごとに一番多い色を地とし、色の表で地と大きく違い、明暗が字の側（真ん中の列の多数）の点を字とする
import struct
import sys, os, collections
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import lbx, img, jpenc
T = img.T

_fonts = {}


def bdf(name):
    if name not in _fonts: _fonts[name] = jpenc.load_bdf(os.path.join(ROOT, 'font', name))
    return _fonts[name]


FONT_FILES = {8: ('misaki_gothic_2nd.bdf', 'misaki_gothic_2nd.bdf'), 12: ('shnmk12.bdf', 'k8x12.bdf'),
              14: ('shnmk14.bdf', 'shnm8x16a.bdf'), 16: ('shnmk16.bdf', 'shnm8x16a.bdf')}


_ttf = {}


def glyph_ttf(ch, size):
    """Noto Sans Mono CJK JP Bold（OFL）を size ドットで描いて白黒にする → (送り, 行のビット（上位が左、32 ビット）)"""
    from PIL import Image, ImageDraw, ImageFont
    if size not in _ttf: _ttf[size] = ImageFont.truetype(os.path.join(ROOT, 'font', 'NotoSansMonoCJKjp-Bold.otf'), size)
    f = _ttf[size]
    if ch == ' ': return (size // 2, [0] * size)
    im = Image.new('L', (size * 2, size * 2), 0)
    ImageDraw.Draw(im).text((0, 0), ch, font=f, fill=255)
    asc, desc = f.getmetrics()
    top = (asc + desc - size) // 2
    adv = int(round(f.getlength(ch)))
    rows = []
    for y in range(size):
        v = 0
        for x in range(min(32, size * 2)):
            if im.getpixel((x, y + top)) >= 110: v |= 0x80000000 >> x
        rows.append(v >> 16 << 16 if False else v)
    return (adv, rows)


def glyph(ch, size):
    """→ (送り, [行のビット（上位が左、32 ビット）] size 行)。18 ドット以上は Noto の太字"""
    if size >= 18:
        return glyph_ttf(ch, size)
    adv, rows = glyph16(ch, size)
    return adv, [r << 16 for r in rows]


def glyph16(ch, size):
    full, half = FONT_FILES[size]
    o = ord(ch)
    if ch == ' ':
        return (size // 2, [0] * size)
    if size == 8:
        b, a = bdf(full)
        rows = jpenc.rows_of(b, a, o, 8)
        if rows is None: raise KeyError(ch)
        return (4 if o < 0x100 else 8, rows)
    if o < 0x100:
        b, a = bdf(half)
        if size == 12:
            rows = jpenc.rows_of(b, a, o, 12)
        else:
            r16 = jpenc.rows_of(b, a, o, 16)
            rows = r16[1:15] if (size == 14 and r16) else r16
        if rows is None: raise KeyError(ch)
        return (size // 2, rows)
    b, a = bdf(full)
    rows = jpenc.rows_of(b, a, jpenc.jis_of(ch), size)
    if rows is None: raise KeyError(ch)
    return (size, rows)


def text_width(s, size, gap, bold):
    w = 0
    for i, ch in enumerate(s):
        w += glyph(ch, size)[0] + (gap if i < len(s) - 1 else 0)
    return w + (1 if bold else 0)


def mode(vals):
    c = collections.Counter(vals)
    return c.most_common(1)[0][0] if c else None


def compose(e):
    """こまを重ねた絵の並び"""
    H = img.header(e)
    out, prev = [], None
    for f in range(H['nf']):
        cur = img.decode(e, f)
        if prev is not None:
            cur = [[c if c != T else p for c, p in zip(r, pr)] for r, pr in zip(cur, prev)]
        out.append(cur); prev = cur
    return out


def bbox(pts):
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs) + 1, max(ys) + 1


def dist(pal, a, b):
    if a == T or b == T or a is None or b is None: return 999
    return sum(abs(x - y) for x, y in zip(pal[a], pal[b]))


def lum(pal, v):
    return sum(pal[v]) if v not in (T, None) else 0


def redraw(frames, it, w, h, pal):
    """frames: 重ねた後のこまの並び（書き換える）。it: 指定。pal: 色の表
    地は縦に滑らか（横縞のグラデーション）とみなす: 字の行の上と下の行の同じ列の色から外れた点を字とし、上下の色で埋める"""
    nf = len(frames)
    rect = it.get('rect') or ((0, 0, w, h) if 'rect' in it else (2, 2, w - 2, h - 2))
    rect = (max(0, rect[0]), max(0, rect[1]), min(w, rect[2]), min(h, rect[3]))
    fsel = list(it.get('frames', range(nf)))
    thr = it.get('thr', 45)
    x0, y0, x1, y1 = rect
    box = it.get('box')
    if it.get('fill_holes'):
        # 原作の字が透明の穴になっているこま: 穴を同じ行のいちばん多い地の色で埋めてから描き直す
        for f in fsel:
            fr = frames[f]
            for y in range(y0, y1):
                vals = [fr[y][x] for x in range(x0, x1) if fr[y][x] != T]
                if not vals: continue
                c = mode(vals)
                for x in range(x0, x1):
                    if fr[y][x] == T: fr[y][x] = c
    if it.get('flat'):
        return redraw_flat(frames, it, w, h, pal, rect, fsel)
    if it.get('holes'):
        return redraw_holes(frames, it, w, h, pal, rect, fsel)
    erased0 = None
    for f in fsel:
        fr = frames[f]
        # 字の行: 真ん中の列で色の変わり目が多い行のまとまり（最初のこまで決め、ほかのこまにも使う）
        if 'box' in it:
            ty0, ty1 = it['box'][1], it['box'][3]
        else:
            cx0, cx1 = (box[0], box[2]) if box else (x0 + (x1 - x0) // 4, x1 - (x1 - x0) // 4)
            jumps = {}
            for y in range(y0, y1):
                jumps[y] = sum(1 for x in range(cx0, cx1 - 1) if dist(pal, fr[y][x], fr[y][x + 1]) > thr)

            def soft(y):
                if not (0 <= y < h): return 0
                return sum(1 for x in range(cx0, cx1 - 1) if dist(pal, fr[y][x], fr[y][x + 1]) > thr // 3)
            if box and box[3] is not None:
                # 2 つ目からのこま: 最初のこまの字の行の高さのまま、上下の地の行がなめらかになる所へずらす
                b0, b1 = box[3]
                best = None
                for sft in range(-2, 6):
                    a, b = b0 + sft, b1 + sft
                    if a - 1 < 0 or b >= h: continue
                    sc = sum(jumps.get(y, 0) for y in range(a, b)) - 4 * (soft(a - 1) + soft(b))
                    if best is None or sc > best[0]: best = (sc, a, b)
                ty0, ty1 = best[1], best[2]
            else:
                mx = max(jumps.values())
                if mx < 2:
                    print('  no text rows', it['text']); continue
                rows = [y for y in range(y0, y1) if jumps[y] >= max(2, mx // 4)]
                blocks, cur = [], [rows[0]]
                for y in rows[1:]:
                    if y - cur[-1] <= 2: cur.append(y)
                    else: blocks.append(cur); cur = [y]
                blocks.append(cur)
                blk = max(blocks, key=lambda b: sum(jumps[y] for y in b))
                ty0, ty1 = blk[0], blk[-1] + 1
                # 字の浮き彫り（上下の明るい・暗い線）も含める
                while ty1 < y1 - 1 and soft(ty1) >= 2 and ty1 - blk[-1] < 3: ty1 += 1
                while ty0 > y0 + 1 and soft(ty0 - 1) >= 2 and blk[0] - ty0 < 2: ty0 -= 1
                ty0 = max(y0 + 1, ty0 - it.get('pad_t', 0)); ty1 = min(y1 - 1, ty1 + it.get('pad_b', 0))
        ya, yb = max(0, ty0 - 1), min(h - 1, ty1)          # 上と下の地の行

        mid = (ty0 + ty1) / 2

        def expect(x, y):
            if it.get('fill') == 'below': return fr[yb][x]
            if it.get('fill') == 'above': return fr[ya][x]
            return fr[ya][x] if y < mid else fr[yb][x]

        def is_text(x, y):
            v = fr[y][x]
            if v == T: return False
            if it.get('tc') is not None: return v in it['tc']
            return dist(pal, v, fr[ya][x]) > thr and dist(pal, v, fr[yb][x]) > thr
        pts = {(x, y) for y in range(ty0, ty1) for x in range(x0, x1) if is_text(x, y)}
        if box:
            pts = {(x, y) for x, y in pts if box[0] <= x < box[2]}
        if not pts:
            print('  no text found', it['text']); continue
        if box:
            tx0, tx1 = box[0], box[2]
        else:
            cols = sorted(set(x for x, y in pts))
            groups, cur = [], [cols[0]]
            for c in cols[1:]:
                if c - cur[-1] <= it.get('gap_join', 8): cur.append(c)
                else: groups.append(cur); cur = [c]
            groups.append(cur)
            midx = (x0 + x1) / 2
            cnt = collections.Counter(x for x, y in pts)
            g = max(groups, key=lambda g: sum(cnt[c] for c in g) - 2 * abs((g[0] + g[-1]) / 2 - midx))
            tx0, tx1 = g[0], g[-1] + 1
        pts = {(x, y) for x, y in pts if tx0 <= x < tx1}
        if not box and not it.get('each'):
            box = (max(0, tx0 - 1), None, min(w, tx1 + 1), (ty0, ty1))      # 横の範囲と字の行、ほかのこまにも使う
        # 元の字の色（行ごと。数の多い色）
        rowsv = collections.defaultdict(list)
        for x, y in pts: rowsv[y].append(fr[y][x])
        allc = collections.Counter(fr[y][x] for x, y in pts)
        dsum = collections.defaultdict(int)
        for x, y in pts: dsum[fr[y][x]] += dist(pal, fr[y][x], expect(x, y))
        strong = [c for c in allc if dsum[c] / allc[c] > 2 * thr] or list(allc)
        mxc = max(allc[c] for c in strong)
        gcol = max([c for c in strong if allc[c] >= 0.25 * mxc], key=lambda c: dsum[c] / allc[c])
        fam = [c for c in strong if dist(pal, c, gcol) <= it.get('fam', 150)]
        rowcol = {}
        for y, v in rowsv.items():
            c = collections.Counter(q for q in v if q in fam)
            rowcol[y] = c.most_common(1)[0][0] if c else gcol
        if os.environ.get('IMGDBG'): print('  frame', f, 'rows', ty0, ty1, 'tx', tx0, tx1, 'allc', allc.most_common(6), 'strong', strong)
        # 消す: 字の範囲（左右 1 ドット広げる）を上下の地の色で埋める
        ex0, ex1 = max(x0, tx0 - it.get('pad_x', 1)), min(x1, tx1 + it.get('pad_x', 1))
        fill = it.get('fill', 'v')
        if fill == 'row' and it.get('face0') and erased0 is not None:
            # 2 つ目からのこま: 最初のこまの消した後の地を写す（押したボタンも地は同じ）
            for y in range(y0, y1):
                for x in range(ex0, ex1):
                    if fr[y][x] != T and erased0[y][x] != T: fr[y][x] = erased0[y][x]
        elif fill == 'row':
            # 行ごとに一番多い色で塗る（横に一様な地のボタン）。押したこまのずれも消えるよう上下 1 行広げる
            for y in range(max(y0, ty0 - 1), min(y1, ty1 + 2)):
                c = mode([fr[y][x] for x in range(ex0, ex1) if fr[y][x] != T and fr[y][x] not in strong and dist(pal, fr[y][x], gcol) > thr] or [T])
                if it.get('textc'):    # 字の色が分かっていれば、それ以外で一番多い色
                    c = mode([fr[y][x] for x in range(ex0, ex1) if fr[y][x] != T and fr[y][x] not in it['textc']] or [T])
                if it.get('face') is not None: c = it['face']
                if c == T: continue
                for x in range(ex0, ex1):
                    if fr[y][x] != T: fr[y][x] = c
        elif fill == 'rowt':
            # 行ごとに、字の色（textc）でない一番多い色（透明も）で塗る（透明な行と色の行が交互の地）
            for y in range(ty0, ty1):
                c = mode([fr[y][x] for x in range(ex0, ex1) if fr[y][x] not in it['textc']])
                for x in range(ex0, ex1): fr[y][x] = c
        elif fill == 'tile':
            # 模様の地: 字の左の tile 列ぶんの模様を横に繰り返して写す
            src = [x for x in range(max(0, ex0 - it.get('tile', 30)), ex0)]
            for y in range(ty0, ty1):
                for i, x in enumerate(range(ex0, ex1)):
                    if fr[y][x] != T and fr[y][src[i % len(src)]] != T: fr[y][x] = fr[y][src[i % len(src)]]
        elif fill == 'left':
            # 行ごとに縞の地: 字の左の点の色で行を塗る
            for y in range(ty0, ty1):
                c = fr[y][ex0 - 1]
                for x in range(ex0, ex1):
                    if fr[y][x] != T: fr[y][x] = c
        elif fill == 'clear':
            # 地が透明の字だけの絵: 字の点を全部透明にする
            for y in range(h):
                for x in range(w): fr[y][x] = T
        elif fill == 'shift':
            # 模様（ノイズ）の地: 字の無い列の模様を横に繰り返して写す
            src = [x for x in range(x0, x1) if not (ex0 <= x < ex1)]
            for y in range(ty0, ty1):
                for i, x in enumerate(range(ex0, ex1)):
                    sx = src[(i * 7) % len(src)] if src else x
                    fr[y][x] = fr[y][sx]
        else:
            for y in range(ty0, ty1):
                for x in range(ex0, ex1):
                    v = expect(x, y)
                    if v != T and fr[y][x] != T: fr[y][x] = v
        if erased0 is None: erased0 = [row[:] for row in fr]
        # 字の大きさ
        th = ty1 - ty0
        size = it.get('font') or (box[1] if box and box[1] else None)
        if size is None:
            room = min(th + it.get('grow', 4), y1 - y0 - it.get('margin', 4))
            size = 16 if room >= 16 else 14 if room >= 14 else 12 if room >= 12 else 8
        bold = it.get('bold', size >= 14)
        lines = it['text'].split('\n')
        maxw = it.get('maxw', (tx1 - tx0) + it.get('wider', 4))
        while it.get('font') is None and size > 8 and max(text_width(l, size, -1, bold) for l in lines) > maxw:
            size = {16: 14, 14: 12, 12: 8}[size]
            bold = it.get('bold', size >= 14)
        if box and box[1] is None: box = (box[0], size, box[2], box[3])
        lh = size + it.get('lead', 0)
        tot_h = lh * len(lines) - it.get('lead', 0)
        cy = (ty0 + ty1) / 2 + it.get('dy', 0)
        top = int(round(cy - tot_h / 2))
        ks = sorted(rowcol)
        shadow = it.get('shadow')
        if shadow == 'auto':
            many = [c for c in allc if allc[c] >= 0.05 * sum(allc.values())]
            shadow = min(many, key=lambda c: lum(pal, c))
            if shadow in rowcol.values(): shadow = None
        drawn = {}
        for li, line in enumerate(lines):
            g2 = it.get('gap', 0)
            lw = text_width(line, size, g2, bold)
            while lw > maxw and g2 > -1:
                g2 -= 1; lw = text_width(line, size, g2, bold)
            if it.get('align', 'c') == 'c':
                left = int(round((tx0 + tx1) / 2 - lw / 2)) + it.get('dx', 0)
            else:
                left = tx0 + it.get('dx', 0)
            ybase = top + li * lh
            xx = left
            for ch in line:
                adv, grows = glyph(ch, size)
                for r, bits in enumerate(grows):
                    y = ybase + r
                    if not (0 <= y < h) or not bits: continue
                    fgv = it.get('fg1') if f != fsel[0] and it.get('fg1') is not None else it.get('fg')
                    if it.get('fgs'): fgv = it['fgs'][min(f, len(it['fgs']) - 1)]
                    if fgv is not None:
                        col = fgv
                    else:
                        ry = ks[0] + (r * (len(ks) - 1)) // max(1, size - 1) if len(ks) > 1 else ks[0]
                        col = rowcol[min(ks, key=lambda q: abs(q - ry))]
                    for k in range(32):
                        if not bits & (0x80000000 >> k): continue
                        for bx in ((0, 1) if bold else (0,)):
                            x = xx + k + bx
                            if 0 <= x < w and (fr[y][x] != T or fill in ('clear', 'rowt')):
                                if it.get('outline') is not None: drawn[(x, y)] = col; continue
                                if shadow is not None and x + 1 < w and y + 1 < h and fr[y + 1][x + 1] != col:
                                    fr[y + 1][x + 1] = shadow
                                fr[y][x] = col
                xx += adv + g2
        if drawn:
            # 縁取り（8 方向）。そのあと字
            for (x, y) in drawn:
                for ddx in (-1, 0, 1):
                    for ddy in (-1, 0, 1):
                        q = (x + ddx, y + ddy)
                        if q not in drawn and 0 <= q[0] < w and 0 <= q[1] < h and fr[q[1]][q[0]] != T:
                            fr[q[1]][q[0]] = it['outline']
            for (x, y), col in drawn.items(): fr[y][x] = col


def draw_text(fr, it, w, h, size, bold, rowcol, cx, cy, maxw, clear=False):
    lines = it['text'].split('\n')
    lh = size + it.get('lead', 0)
    tot_h = lh * len(lines) - it.get('lead', 0)
    top = int(round(cy - tot_h / 2)) + it.get('dy', 0)
    top = max(0, min(top, h - tot_h)) if tot_h <= h else top
    ks = sorted(rowcol)
    for li, line in enumerate(lines):
        g2 = it.get('gap', 0)
        lw = text_width(line, size, g2, bold)
        while lw > maxw and g2 > -1:
            g2 -= 1; lw = text_width(line, size, g2, bold)
        left = int(round(cx - lw / 2)) + it.get('dx', 0) if it.get('align') != 'left' else int(cx) + it.get('dx', 0)
        left = max(0, min(left, w - lw)) if lw <= w else left
        yb = top + li * lh
        xx = left
        for ch in line:
            adv, grows = glyph(ch, size)
            for r, bits in enumerate(grows):
                y = yb + r
                if not (0 <= y < h) or not bits: continue
                ry = ks[0] + (r * (len(ks) - 1)) // max(1, size - 1) if len(ks) > 1 else ks[0]
                col = it.get('fg', rowcol[min(ks, key=lambda q: abs(q - ry))])
                for k in range(32):
                    if not bits & (0x80000000 >> k): continue
                    for bx in ((0, 1) if bold else (0,)):
                        x = xx + k + bx
                        if 0 <= x < w: fr[y][x] = col
            xx += adv + g2


def redraw_flat(frames, it, w, h, pal, rect, fsel):
    """地が 1 色（透明も）の絵: 地以外の点を全部消し、地の上に描く"""
    x0, y0, x1, y1 = rect
    size0 = None
    cx0 = None
    reg = None
    for f in fsel:
        fr = frames[f]
        bg = it.get('bg', mode([fr[y][x] for y in range(y0, y1) for x in range(x0, x1)]))
        if 'bg_at' in it: bg = fr[it['bg_at'][1]][it['bg_at'][0]]
        pts = [(x, y) for y in range(y0, y1) for x in range(x0, x1) if fr[y][x] != bg and fr[y][x] != T]
        if reg:     # 2 つ目からのこまは、最初のこまの字の範囲だけ
            pts = [(x, y) for x, y in pts if reg[0] <= x < reg[2] and reg[1] <= y < reg[3]]
        if not pts:
            print('  no text found', it['text']); continue
        tb = bbox(pts)
        if reg is None: reg = (max(0, tb[0] - 1), max(0, tb[1] - 1), min(w, tb[2] + 1), min(h, tb[3] + 1))
        rows = collections.defaultdict(list)
        for x, y in pts: rows[y].append(fr[y][x])
        allc = collections.Counter(fr[y][x] for x, y in pts)
        far = [c for c in allc if dist(pal, c, bg) > 60] or list(allc)
        gcol = max(far, key=lambda c: allc[c] * (1 + dist(pal, c, bg) / 200))
        if it.get('pick') == 'light':     # 明るい字（縁取りの暗い色ではなく）
            mx = max(allc[c] for c in far)
            gcol = max([c for c in far if allc[c] >= 0.2 * mx], key=lambda c: lum(pal, c))
        fam = [c for c in far if dist(pal, c, gcol) <= it.get('fam', 120)]
        rowcol = {}
        for y, v in rows.items():
            c = collections.Counter(q for q in v if q in fam)
            rowcol[y] = c.most_common(1)[0][0] if c else gcol
        for x, y in pts: fr[y][x] = bg
        size = it.get('font') or size0
        if size is None:
            th = y1 - y0
            size = 16 if th >= 16 else 14 if th >= 14 else 12 if th >= 11 else 8
            lines = it['text'].split('\n')
            while size > 8 and max(text_width(l, size, -1, size >= 14) for l in lines) > (x1 - x0):
                size = {16: 14, 14: 12, 12: 8}[size]
        size0 = size
        bold = it.get('bold', size >= 14)
        if cx0 is None: cx0 = tb[0] if it.get('align') == 'left' else (tb[0] + tb[2]) / 2 if it.get('align') != 'rect' else (x0 + x1) / 2
        draw_text(fr, it, w, h, size, bold, rowcol, cx0, (y0 + y1) / 2, x1 - x0)


def redraw_holes(frames, it, w, h, pal, rect, fsel):
    """字が透明の穴になっている背景（下の黒が見える）: 穴を上下の色で埋め、日本語の形の穴（fg が無ければ透明）を開ける"""
    x0, y0, x1, y1 = rect
    for f in fsel:
        fr = frames[f]
        pts = [(x, y) for y in range(y0, y1) for x in range(x0, x1) if fr[y][x] == T]
        # 横に長い透明の線（ボタンの縁）は字ではない
        stripe = set()
        for y in range(y0, y1):
            x = x0
            while x < x1:
                if fr[y][x] == T:
                    x2 = x
                    while x2 < x1 and fr[y][x2] == T: x2 += 1
                    if x2 - x > 20: stripe.update((q, y) for q in range(x, x2))
                    x = x2
                else: x += 1
        pts = [p for p in pts if p not in stripe]
        if not pts:
            print('  no holes', it['text']); continue
        tb = bbox(pts)
        # 穴とその縁（影）を、穴の範囲の上下の行の色で埋める
        e0, e1 = max(x0, tb[0] - 1), min(x1, tb[2] + 1)
        ya, yb = max(y0, tb[1] - 2), min(y1 - 1, tb[3] + 1)
        mid = (tb[1] + tb[3]) / 2
        for x in range(e0, e1):
            ca, cb = fr[ya][x], fr[yb][x]
            if it.get('fill') == 'below' and cb != T: ca = cb
            if it.get('fill') == 'above' and ca != T: cb = ca
            if ca == T: ca = cb
            if cb == T: cb = ca
            if ca == T: continue
            for y in range(ya + 1, yb):
                fr[y][x] = ca if y < mid else cb
        size = it.get('font') or 12
        bold = it.get('bold', size >= 14)
        cx = (tb[0] + tb[2]) / 2 if it.get('align') != 'rect' else (x0 + x1) / 2
        draw_text(fr, it, w, h, size, bold, {0: it.get('fg', T)}, cx, (tb[1] + tb[3]) / 2, x1 - x0)


PAL_FROM = {'MAINMENU.LBX': 1, 'MULTIGM.LBX': 0, 'SCORE.LBX': 0}     # 色の表を借りる項目（画面の背景）


def palette_for(fn, ents, e):
    """色の表: 絵の表 > PAL_FROM の項目の表 > FONTS.LBX 10 番（ゲームのふつうの画面の色）"""
    import json
    pk = os.path.join(ROOT, 'build', 'palpick.json')
    k = json.load(open(pk)).get(fn, 1) if os.path.exists(pk) else 1
    pal = img.fonts_palette(k)
    ps = os.path.join(ROOT, 'build', 'pal', fn.split('.')[0] + '.json')
    if os.path.exists(ps):      # ゲームの画面写真から読んだ色（tools/palshot.py）
        pal = pal[:]
        for v, c in json.load(open(ps)).items(): pal[int(v)] = tuple(c)
    srcs = [ents[PAL_FROM[fn]]] if fn in PAL_FROM else []
    for x in srcs + [e]:
        H = img.header(x)
        if H['pal']:
            first, cols = H['pal']
            pal = pal[:]
            for k, c in enumerate(cols):
                if first + k < 256: pal[first + k] = tuple(min(255, v * 4) for v in c)
    return pal


def find_at(big, small, hint=None):
    """small（透明あり）が big の中でそのまま一致する所 → (x, y) か None"""
    H, W = len(big), len(big[0]); h, w = len(small), len(small[0])
    pts = [(x, y, small[y][x]) for y in range(h) for x in range(w) if small[y][x] != T]
    if not pts: return None
    ax, ay, av = pts[len(pts) // 2]
    cand = [(X, Y) for Y in range(H - h + 1) for X in range(W - w + 1) if big[Y + ay][X + ax] == av]
    for X, Y in cand:
        if all(big[Y + y][X + x] == v for x, y, v in pts): return (X, Y)
    return None


def stamp(frames, it, done, ref=None):
    """stamp: (LBX, 番号) の直した絵を、元の絵が一致する所に貼る（こま stamp_frame）。
    at: (x, y) があれば、そこへ直した点だけを貼る（背景と周りの点が少し違うもの、同じ絵が 2 か所にあるもの）。
    whole: 直した点だけでなく絵の全部を貼る（背景の字の形や色が元の絵と違うもの）。
    ref: 版違いの LBX のときの、元の版の背景。貼る所が元の版と違っていれば貼らない"""
    o, n = done[it['stamp']]
    k = it.get('stamp_frame', 0)
    if 'at' in it:
        X, Y = it['at']
        if ref is not None:
            h, w = len(n[k]), len(n[k][0])
            cut = lambda fr: [row[X:X + w] for row in fr[Y:Y + h]]
            if cut(frames[0]) != cut(ref[0]):
                print('  stamp skipped (another background)', it['stamp']); return
        for fr in frames:
            for y, row in enumerate(n[k]):
                for x, v in enumerate(row):
                    if v != T and (v != o[k][y][x] or it.get('whole')) and 0 <= Y + y < len(fr) and 0 <= X + x < len(fr[0]): fr[Y + y][X + x] = v
        return
    for fr in frames:
        at = find_at(fr, o[k])
        if at is None:
            print('  stamp not found', it['stamp']); continue
        X, Y = at
        for y, row in enumerate(n[k]):
            for x, v in enumerate(row):
                if v != T: fr[Y + y][X + x] = v


def build_variant(fn, path, base, preview=False):
    """ファンパッチ 1.51 の版違いの LBX（path）の差し替える絵 {項目: bytes}。
    base = build() の結果。元と同じ絵（番号がずれていても）はそのまま使い、変わった絵は描き直す"""
    from imgspec import SPEC, SPEC150
    a = lbx.read(fn)[2]; b = lbx.read(path)[2]
    out, redo = {}, {}
    mine = {k: ne for (f, k), ne in base.items() if f == fn}
    for j in range(len(b)):
        ks = [j] if j in mine and j < len(a) and a[j] == b[j] else [k for k in mine if a[k] == b[j]]
        if ks: out[j] = mine[ks[0]]
        elif (fn, j) in SPEC150: redo[(fn, j)] = SPEC150[(fn, j)]
        elif j in mine and j < len(a) and (img.header(b[j])['w'], img.header(b[j])['h']) == (img.header(a[j])['w'], img.header(a[j])['h']):
            redo[(fn, j)] = SPEC[(fn, j)]
    lost = [k for k in mine if not any(a[k] == x for x in b) and (fn, k) not in redo]
    if lost: print('   %s: pictures not in %s: %s' % (fn, os.path.basename(path), lost))
    if redo:
        for (f, k), ne in build(preview, [fn], src={fn: path}, spec=redo, tag='150', base=True).items(): out[k] = ne
    return out


DONE = {}                # 元の版の絵（(LBX, 番号) → (元のこま, 新しいこま)）。版違いの LBX を作るときの stamp が使う


def build(preview=False, only=None, src=None, spec=None, tag='', base=False):
    from imgspec import SPEC
    from PIL import Image
    if spec is None: spec = SPEC
    out = {}
    pd = os.path.join(ROOT, 'work', 'imgjp')
    if preview: os.makedirs(pd, exist_ok=True)
    cache = {}
    done = dict(DONE) if base else {}            # (LBX, 番号) → (元のこま, 新しいこま)。stamp が使う
    order = sorted(spec.items(), key=lambda kv: any('stamp' in it for it in kv[1]))
    for (fn, ent), items in order:
        if only and fn not in only: continue
        if fn not in cache: cache[fn] = lbx.read((src or {}).get(fn, fn))[2]
        e = cache[fn][ent]
        H = img.header(e)
        orig = compose(e)
        # size: (幅, 高さ) 絵を右と下に透明で広げる（字を大きくしたいのに絵が小さいとき。ゲームは頭の幅と高さで描く）
        grow = None
        for it in items:
            if 'size' in it:
                gw, gh = max(H['w'], it['size'][0]), max(H['h'], it['size'][1])
                if (gw, gh) != (H['w'], H['h']): grow = (gw, gh)
        if grow:
            orig = [[r + [T] * (grow[0] - len(r)) for r in f] + [[T] * grow[0] for _ in range(grow[1] - len(f))] for f in orig]
            H = dict(H, w=grow[0], h=grow[1])
        frames = [[r[:] for r in f] for f in orig]
        pal = palette_for(fn, cache[fn], e)
        for it in items:
            if 'stamp' in it:
                stamp(frames, it, done, compose(lbx.read(fn)[2][ent]) if base and 'at' in it else None)
            else:
                redraw(frames, it, H['w'], H['h'], pal)
        # こま 1 以降で、元がこま 0 と同じ点はこま 0 の直した後にそろえる（重ね描きのこまの考え方）
        for f in range(1, len(frames)):
            for y in range(H['h']):
                o0, of, n0, nf_ = orig[0][y], orig[f][y], frames[0][y], frames[f][y]
                for x in range(H['w']):
                    if of[x] == o0[x] and nf_[x] == of[x]: nf_[x] = n0[x]
        # 重ね描きのこまは透明に戻せない: 前のこまに色がある所が透明なら、そのこまの地の色で埋める
        for f in range(1, len(frames)):
            fill = mode([c for r in frames[f] for c in r if c != T])
            for y in range(H['h']):
                pr, cr = frames[f - 1][y], frames[f][y]
                for x in range(H['w']):
                    if cr[x] == T and pr[x] != T: cr[x] = fill
        done[(fn, ent)] = (orig, frames)
        if not base: DONE[(fn, ent)] = done[(fn, ent)]
        try:
            # 元のこま 1 が全部を描いていれば全部描く（ゲームはこま 1 だけを背景に描くことがある）。差分なら差分
            full = False
            if H['nf'] > 1:
                try:
                    r0 = img.decode(e, 0, None); r1 = img.decode(e, 1, None)
                    full = sum(v != T for r in r1 for v in r) >= 0.9 * sum(v != T for r in r0 for v in r)
                except Exception: full = True
            ne = img.encode(e, frames, delta=not full)
            if grow: ne = struct.pack('<HH', *grow) + ne[4:]
        except AssertionError:
            print('!! delta conflict', fn, ent); raise
        assert compose(ne) == frames, (fn, ent)
        out[(fn, ent)] = ne
        if preview:
            z = 3 if H['w'] <= 200 else 2 if H['w'] <= 320 else 1
            nfr = len(frames)
            W = Image.new('RGB', ((H['w'] * z + 4) * nfr, (H['h'] * z + 4) * 2), (255, 0, 255))
            for row, srcf in enumerate((orig, frames)):
                for f, fr in enumerate(srcf):
                    im = Image.new('RGB', (H['w'], H['h']))
                    im.putdata([(255, 0, 255) if c == T else pal[c] for r in fr for c in r])
                    W.paste(im.resize((H['w'] * z, H['h'] * z), Image.NEAREST), (f * (H['w'] * z + 4), row * (H['h'] * z + 4)))
            W.save(os.path.join(pd, '%s%s_%d.png' % (fn[:-4], tag, ent)))
    return out


if __name__ == '__main__':
    only = [a for a in sys.argv[1:] if a.upper().endswith('.LBX')]
    o = build('preview' in sys.argv, only)
    print(len(o), 'images')
