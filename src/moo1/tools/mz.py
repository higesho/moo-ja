# Borland 実モード MZ（ORION.EXE / STARMAP.EXE）: ロードイメージ、オーバーレイ（FBOV）、16 ビットの逆アセンブル
import struct, os, capstone
GAME = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
class MZ:
    def __init__(self, name='STARMAP.EXE'):
        d = self.d = open(os.path.join(GAME, name), 'rb').read()
        cblp, cp, crlc, hdr, mn, mx, ss, sp, ck, ip, cs, lfarlc = struct.unpack_from('<12H', d, 2)
        self.hdr = hdr * 16
        self.size = (cp - 1) * 512 + (cblp or 512)
        self.img = d[self.hdr:self.size]
        self.ip, self.cs, self.ss, self.sp = ip, cs, ss, sp
        self.relocs = [struct.unpack_from('<HH', d, lfarlc + 4 * i) for i in range(crlc)]
        self.md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_16)
    def dis_file(self, fo, n=40, start=None):
        out = []
        for ins in self.md.disasm(self.d[fo:fo + n * 7], fo if start is None else start):
            out.append('%06x  %-16s %s %s' % (ins.address, ins.bytes.hex(), ins.mnemonic, ins.op_str))
            if len(out) >= n: break
        return '\n'.join(out)
    def dis(self, seg, off, n=40):
        return self.dis_file(self.hdr + seg * 16 + off, n)
if __name__ == '__main__':
    import sys
    m = MZ(sys.argv[1])
    print(m.dis_file(int(sys.argv[2], 16), int(sys.argv[3]) if len(sys.argv) > 3 else 40))
