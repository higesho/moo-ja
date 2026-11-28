# ファンパッチ 1.51 の ORION150.EXE の後ろに付いた拡張（GCC で作ったコード。ファイルの 0x285b6a から）の文と、それを使う所
#  文の番地は「拡張の中の位置 - 0x42513」（読み込むときに足される）
import sys, os, struct, re, capstone
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
P150 = os.path.join(ROOT, 'test', 'game150', 'ORION150.EXE')
S = 0x285b6a
K = 0x42513
d = open(P150, 'rb').read()
blob = d[S:]
md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
def refs(fo):
    v = struct.pack('<I', fo - S - K)
    return [S + m.start() for m in re.finditer(re.escape(v), blob)]
def ctx(at, back=24, fwd=24):
    out = []
    for b in range(back, 0, -1):
        ins = list(md.disasm(d[at - b:at + fwd], at - b))
        if ins and any(i.address == at - 1 or i.address == at - 2 or i.address == at - 3 for i in ins):
            return '; '.join('%s %s' % (i.mnemonic, i.op_str) for i in ins[:12])
    return d[at - 8:at + 8].hex()
if __name__ == '__main__':
    for a in sys.argv[1:]:
        fo = int(a, 16)
        s = d[fo:d.index(b'\0', fo)]
        print(a, repr(s))
        for r in refs(fo): print('   ', hex(r), ctx(r))
