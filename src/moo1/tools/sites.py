# 文字の描画まわりの差し込み口を EXE から探す（ORION.EXE / STARMAP.EXE 共通の描画ライブラリ）
import sys, re, os
sys.path.insert(0, os.path.dirname(__file__))
import mz
PATS = {
    'plot':   ('55 8b ec 83 ec 02 06 1e 56 57 8b 46 06 2e a3 ?? 00 8b 5e 0a 32 ff 83 fb 20', 6),
    'plotbuf':('55 8b ec 83 ec 06 06 1e 56 57 8b 46 06 2e a3 ?? 00 8b 46 0c', 6),
    'plotlim':('55 8b ec 83 ec 10 56 57 8b 76 06 8b 7e 08 8b 46 0a 05 e0 ff', 6),
    'width':  ('55 8b ec 06 1e 56 57 8b 76 06 a1 ?? ?? 8e c0 bb 48 00 26 8b 0f', 4),
    'split':  ('8b 5e 0c 03 de 8a 07 98 89 46 ea 83 7e ea 20 7c 20', 5),
}
def rx(p):
    return re.compile(b''.join(b'.' if t == '??' else re.escape(bytes([int(t, 16)])) for t in p.split()), re.S)
def find(name):
    m = mz.MZ(name)
    out = {}
    for k, (p, n) in PATS.items():
        hits = [x.start() for x in rx(p).finditer(m.d)]
        out[k] = hits
    return m, out
if __name__ == '__main__':
    for n in ['ORION.EXE', 'STARMAP.EXE']:
        m, o = find(n)
        print(n, {k: [hex(h) for h in v] for k, v in o.items()})
