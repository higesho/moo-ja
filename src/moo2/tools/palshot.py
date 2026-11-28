# ゲームの画面写真から、絵の番号 → 色を読み取り、その LBX の色の表にする（build/pal/<LBX>.json）
#  python tools/palshot.py capture/NAME.png FILE.LBX 番号 [こま]
#  絵が写っている所を探し（全部の位置を試す）、番号ごとに一番多い色を取る。分からない番号は FONTS.LBX 1 番の色
import sys, os, json, collections
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import lbx, img, imgjp
from PIL import Image


def main():
    shot, fn, ent = sys.argv[1], sys.argv[2], int(sys.argv[3])
    f = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    fr = imgjp.compose(lbx.read(fn)[2][ent])[f]
    h, w = len(fr), len(fr[0])
    sc = Image.open(shot).convert('RGB')
    S = sc.load()
    pts = [(x, y, fr[y][x]) for y in range(0, h, 2) for x in range(0, w, 2) if fr[y][x] != img.T]
    pts = pts[::max(1, len(pts) // 400)]
    best = None
    for oy in range(0, 481 - h):
        for ox in range(0, 641 - w):
            m = {}; bad = 0
            for x, y, v in pts:
                c = S[ox + x, oy + y]
                if m.setdefault(v, c) != c:
                    bad += 1
                    if best and bad >= best[0]: break
            if best is None or bad < best[0]: best = (bad, ox, oy)
    bad, ox, oy = best
    print('at', ox, oy, 'mismatch', bad, '/', len(pts))
    cnt = collections.defaultdict(collections.Counter)
    for y in range(h):
        for x in range(w):
            v = fr[y][x]
            if v != img.T: cnt[v][S[ox + x, oy + y]] += 1
    od = os.path.join(ROOT, 'build', 'pal'); os.makedirs(od, exist_ok=True)
    p = os.path.join(od, fn.split('.')[0] + '.json')
    pal = json.load(open(p)) if os.path.exists(p) else {}
    for v, c in cnt.items(): pal[str(v)] = list(c.most_common(1)[0][0])
    json.dump(pal, open(p, 'w'))
    print(len(cnt), 'colors ->', p)


if __name__ == '__main__':
    main()
