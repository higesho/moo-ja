# 1.50/1.51 の ORION150.EXE と元の Orion2.exe を比べる（パッチが使う所が同じか）
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import le, extract, make_patch as mp
P150 = os.path.join(os.path.dirname(__file__), '..', 'test', 'game150', 'ORION150.EXE')
a = le.LE(); b = le.LE(P150)
def refs(e, va):
    return sorted(e.objs[oi]['base'] + off for oi, off, st, to, tgt in e.fix if off >= 0 and e.objs[to]['base'] + tgt == va)
def same(va, n):
    return a.read(va, n) == b.read(va, n)
# 字を描く関数・折り返し（関数ごと）
for lo, hi in [(0x121deb, 0x121f1f), (0x12262e, 0x1227f0), (0x123091, 0x1231b0), (0x103700, 0x1037d0), (0x13e600, 0x13e6e0)]:
    print('code %x-%x same: %s' % (lo, hi, same(lo, hi - lo)))
bad = 0
for va in extract.EXE_IDS:
    sa = a.read(va, 80).split(b'\0')[0]; sb = b.read(va, 80).split(b'\0')[0]
    ra, rb_ = refs(a, va), refs(b, va)
    if sa != sb or ra != rb_:
        bad += 1; print('EX %x: %r / %r  refs %s / %s' % (va, sa, sb, [hex(x) for x in ra], [hex(x) for x in rb_]))
print('EX differ', bad)
for k, r in mp.RELOC.items():
    for va in r['buf_imms'] + r['size_imms'] + r['end_imms'] + [r.get('read_imm')] + [x[0] for x in r['extra']]:
        if va and not same(va - 8, 16): print('RELOC', k, hex(va), a.read(va - 8, 16).hex(), b.read(va - 8, 16).hex())
