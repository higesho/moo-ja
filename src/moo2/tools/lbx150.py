# 1.51 の LBX（150 フォルダの中）と元の LBX の違い: 項目ごと
import sys, os, glob, zlib, collections
sys.path.insert(0, os.path.dirname(__file__))
import lbx
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
G150 = os.path.join(ROOT, 'test', 'game150', '150')
GAME = os.path.dirname(ROOT)
def ents_of(path):
    return lbx.read(path)[2]
def variants():
    v = collections.OrderedDict()
    for p in sorted(glob.glob(os.path.join(G150, '**', '*.LBX'), recursive=True)):
        d = open(p, 'rb').read()
        k = (os.path.basename(p).upper(), zlib.crc32(d) & 0xffffffff)
        v.setdefault(k, []).append(os.path.relpath(p, G150))
    return v
if __name__ == '__main__':
    for (fn, crc), ps in variants().items():
        a = ents_of(os.path.join(GAME, fn)); b = ents_of(os.path.join(G150, ps[0]))
        ch = [i for i in range(max(len(a), len(b))) if i >= len(a) or i >= len(b) or a[i] != b[i]]
        print('%-13s %08x n %d/%d changed %s  %s' % (fn, crc, len(a), len(b), ch[:30] if len(ch) < 30 else '%d entries' % len(ch), ps))
