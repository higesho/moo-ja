# 文字列や値を指す命令・データを探す: python tools/xref.py <va hex> | -s <text>
import sys, struct, re
sys.path.insert(0, __import__('os').path.dirname(__file__)); import le
E = None
def get():
    global E
    if E is None: E = le.LE()
    return E
def find_str(s):
    e = get(); out = []
    for i, o in enumerate(e.objs):
        for m in re.finditer(re.escape(s), bytes(e.img[i])): out.append(o['base'] + m.start())
    return out
def refs(va):
    e = get(); out = []
    for oi, off, st, to, tgt in e.fix:
        if off < 0: continue
        if e.objs[to]['base'] + tgt == va: out.append(e.objs[oi]['base'] + off)
    return out
if __name__ == '__main__':
    if sys.argv[1] == '-s':
        for v in find_str(sys.argv[2].encode()):
            print(hex(v), [hex(r) for r in refs(v)])
    else:
        for r in refs(int(sys.argv[1], 16)): print(hex(r))
