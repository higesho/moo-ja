# ゲームの文を読む関数 0x249f9（eax=ファイル名, edx=番号, ecx=上限）の呼び出しから上限を集め、訳文の長さを調べる
#  長さ（バイト） < 上限-1 かつ < 99 でないと落ちる（"Message #n in x too long"）
import sys, os, json, glob, re
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import le, capstone
from calls import callers
e = le.LE(); code = bytes(e.img[0]); base = e.objs[0]['base']
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
F = 0x249f9


def cstr(va):
    for i, o in enumerate(e.objs):
        if o['base'] <= va < o['base'] + len(e.img[i]):
            d = bytes(e.img[i]); p = va - o['base']
            return d[p:d.index(b'\0', p)].decode('latin1')


lim = {}      # (file, num) -> 上限
unk = []
for c in callers(F):
    best = None
    for back in range(6, 60):
        regs = {}
        ins = list(md.disasm(code[c - base - back:c - base + 5], c - back))
        if not ins or ins[-1].address != c: continue
        for i in ins[:-1]:
            m = re.match(r'(e[a-d]x), (0x[0-9a-f]+|\d+)$', i.op_str)
            if i.mnemonic == 'mov' and m: regs[m.group(1)] = int(m.group(2), 0)
            elif i.op_str.split(',')[0] in regs and i.mnemonic not in ('push', 'cmp', 'test'): regs.pop(i.op_str.split(',')[0], None)
        if all(k in regs for k in ('eax', 'edx', 'ecx')):
            best = regs; break
    if best is None: unk.append(c); continue
    fn = (cstr(best['eax']) or '?').upper()
    k = (fn, best['edx'])
    lim[k] = min(lim.get(k, 999), best['ecx'])
# 手で読んだ呼び出し
for k, v in {('JIMTEXT.LBX', 25): 25, ('JIMTEXT.LBX', 30): 30, ('JIMTEXT.LBX', 40): 40, ('JIMTEXT2.LBX', 0): 40}.items():
    lim[k] = min(lim.get(k, 999), v)
for n in range(0x97, 0xc0): lim[('BILLTEXT.LBX', n)] = min(lim.get(('BILLTEXT.LBX', n), 999), 0x28)
# KENTEXT/KENTEXT1 は 0x58f1e（eax=番号, bx=上限。0x50 以上は KENTEXT1）経由
for c in callers(0x58f1e):
    for back in range(6, 50):
        ins = list(md.disasm(code[c - base - back:c - base + 5], c - back))
        if not ins or ins[-1].address != c: continue
        r = {}
        for i in ins[:-1]:
            m = re.match(r'(e?[a-d]x), (0x[0-9a-f]+|\d+)$', i.op_str)
            if i.mnemonic == 'mov' and m: r[m.group(1)[-2:]] = int(m.group(2), 0)
        if 'ax' in r and 'bx' in r:
            n, mx = r['ax'], r['bx']
            k = ('KENTEXT1.LBX', n - 0x50) if n >= 0x50 else ('KENTEXT.LBX', n)
            lim[k] = min(lim.get(k, 999), mx); break
    else: unk.append(c)
GRP = {'JIMTEXT.LBX': 'JT', 'JIMTEXT2.LBX': 'J2', 'KENTEXT.LBX': 'KT', 'KENTEXT1.LBX': 'K1', 'BILLTEXT.LBX': 'BT', 'BILLTEX2.LBX': 'B2'}
if __name__ == '__main__':
    print(len(lim), 'limits;', len(unk), 'unknown callers', [hex(x) for x in unk][:20])
    import jpenc
    tr = {}
    for p in sorted(glob.glob(os.path.join(ROOT, 'text', 'out', '*.json'))): tr.update(json.load(open(p, encoding='utf-8')))
    tr.update(json.load(open(os.path.join(ROOT, 'text', 'fix.json'), encoding='utf-8')))
    src = {x['id']: x for x in json.load(open(os.path.join(ROOT, 'text', 'src.json'), encoding='utf-8'))}
    files = sorted(set(f for f, n in lim))
    print('files', files)
    bad = 0; seen = set()
    for (fn, n), mx in sorted(lim.items()):
        g = GRP.get(fn)
        if not g: continue
        k = '%s:%d' % (g, n * 6)
        t = tr.get(k)
        if t is None: continue
        seen.add(k)
        L = len(re.sub(r'\{[0-9A-F]{2}\}', 'x', re.sub(r'[^\x00-\x7f]', 'xx', t)))
        if not (L < mx - 1 and L < 99):
            bad += 1
            print('TOO LONG', k, 'max', mx, 'len', L, repr(src[k]['en']), repr(t))
    # 上限の分からない文も 99 未満
    for k, t in tr.items():
        if k.split(':')[0] in GRP.values() and k not in seen:
            L = len(re.sub(r'\{[0-9A-F]{2}\}', 'x', re.sub(r'[^\x00-\x7f]', 'xx', t)))
            if L >= 98: bad += 1; print('TOO LONG (99)', k, L, repr(t))
    print('bad', bad)
