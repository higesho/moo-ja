# Simtex LBX: u16 件数, u16 FEAD, u16 ?, u16 種類, u32 位置[件数+1]
import struct, os, sys
GAME = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
def read(name):
    d = open(os.path.join(GAME, name), 'rb').read()
    n, magic, unk, typ = struct.unpack_from('<4H', d)
    assert magic == 0xfead, name
    offs = struct.unpack_from('<%dI' % (n + 1), d, 8)
    return d, typ, [d[offs[i]:offs[i + 1]] for i in range(n)], offs
if __name__ == '__main__':
    for fn in sorted(os.listdir(GAME)):
        if not fn.upper().endswith('.LBX'): continue
        d, typ, ents, offs = read(fn)
        print(fn, 'type', typ, 'n', len(ents), [len(e) for e in ents][:12])
