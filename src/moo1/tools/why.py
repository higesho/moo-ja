# 16 ドット表示にならない字を調べる（試験用）
#   python tools/why.py <frame.bin> <字> [x0 y0 x1 y1]
#   frame.bin は試験版が %LOCALAPPDATA%\MOO1_JP\frame.bin に書く拡大前の画面（色の番号 64000 + 色の表）
#   その字の画像の形（'I' 節）の、範囲の中で一番よく合う所と食い違う点、文の字（美咲 / k8x12）として合うかを出す
import sys, os, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import imgjp, jpenc

F = open(sys.argv[1], 'rb').read()[:64000]
chs = sys.argv[2]
x0, y0, x1, y1 = (list(map(int, sys.argv[3:7])) + [0, 0, 320, 200])[:4] if len(sys.argv) >= 7 else (0, 0, 320, 200)
px = lambda x, y: F[y * 320 + x] if 0 <= x < 320 and 0 <= y < 200 else -1
imgjp.build()
for t in sorted(imgjp.TYPES, key=lambda t: t[0]):
    ch, kind, cw, gh, cells, gm, bgr = t
    if ch not in chs: continue
    best = None
    for oy in range(y0, min(y1, 200 - gh + 1)):
        for ox in range(x0, min(x1, 320 - cw + 1)):
            mis = sum(1 for r in range(gh) for k in range(cw) if cells[r][k] is not None and px(ox + k, oy + r) != cells[r][k])
            if best is None or mis < best[0]: best = (mis, ox, oy)
    tot = sum(1 for r in range(gh) for k in range(cw) if cells[r][k] is not None)
    print('画像の形 %s %s %dx%d 透明でない点 %d: 一番合う所 (%d,%d) 食い違い %d' % (ch.encode('unicode_escape').decode(), kind, cw, gh, tot, best[1], best[2], best[0]))
    if best[0] <= 8:
        _, ox, oy = best
        for r in range(gh):
            print('   ', ' '.join(('%02x' % cells[r][k] if cells[r][k] is not None else '..') for k in range(cw)), '|',
                  ' '.join('%02x' % px(ox + k, oy + r) for k in range(cw)))

bm, am = jpenc.load_bdf(os.path.join(imgjp.ROOT, 'font', 'misaki_gothic_2nd.bdf'))
bk, ak = jpenc.load_bdf(os.path.join(imgjp.ROOT, 'font', 'k8x12.bdf'))
for ch in chs:
    for st, (b, a, rows) in enumerate([(bm, am, 8), (bk, ak, 12)]):
        g = jpenc.place(b, a, ch, rows)
        if not g: continue
        hits = []
        for oy in range(y0, min(y1, 200 - rows + 1)):
            for ox in range(x0, min(x1, 320 - 7)):
                on = adj = leak = 0; ok = True
                for r in range(rows):
                    C = None
                    for c in range(7):
                        if not g[r] & (0x80 >> c): continue
                        v = px(ox + c, oy + r)
                        if C is None: C = v
                        elif v != C: ok = False; break
                        on += 1
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            cc, rr = c + dx, r + dy
                            if 0 <= cc < 7 and 0 <= rr < rows and g[rr] & (0x80 >> cc): continue
                            adj += 1
                            if px(ox + cc, oy + rr) == C: leak += 1
                    if not ok: break
                if ok and on >= 3 and adj and leak * 4 <= adj: hits.append((ox, oy, leak, adj))
        if hits: print('文の字 %s %s: 合う所' % (ch.encode('unicode_escape').decode(), 'k8x12' if st else '美咲'), hits[:6])
