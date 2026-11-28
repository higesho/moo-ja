# データ領域（DGROUP）の文字列と、それを指す参照（命令の即値・データ領域の中の語）を調べる
#  python tools/strref.py ORION.EXE   → work/<名前>_refs.json
import sys, os, re, struct, json, collections
sys.path.insert(0, os.path.dirname(__file__))
import mz

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DGROUP = {'ORION.EXE': 0x1f0b, 'STARMAP.EXE': 0x326b}
# 即値を持つ命令: (正規表現の頭, 即値までのバイト数)
OPS = [
    (rb'\xb8', 1),            # mov ax, imm
    (rb'[\xb9\xba\xbb\xbe\xbf]', 1),   # mov cx/dx/bx/si/di, imm
    (rb'\x68', 1),            # push imm
    (rb'\xc7\x46.', 3),       # mov word [bp+d8], imm
    (rb'\xc7\x86..', 4),      # mov word [bp+d16], imm
    (rb'\xc7\x06..', 4),      # mov word [abs], imm
    (rb'\xc7\x07', 2),        # mov word [bx], imm
    (rb'\xc7\x47.', 3),       # mov word [bx+d8], imm
    (rb'\xc7\x87..', 4),      # mov word [bx+d16], imm
    (rb'\x3d', 1),            # cmp ax, imm（参照ではないことが多い）
    (rb'\x05', 1),            # add ax, imm
]


def strings(m, name):
    base = m.hdr + DGROUP[name] * 16
    data = m.d[base:m.size]
    out = []
    for x in re.finditer(rb'[\x20-\x7e\x0d\x0a\x01-\x04\x14\x15\x19\x1d\x80-\x9f]{2,}(?=\x00)', data):
        s = x.group()
        if re.search(rb'[A-Za-z]{2}', s) or re.search(rb'[A-Za-z]', s) and len(s) <= 3:
            out.append((x.start(), s))
    return base, data, out


def code_refs(m, name, lo, hi):
    """即値が lo..hi のもの: 値 → [(ファイル位置, 種類)]"""
    base = m.hdr + DGROUP[name] * 16
    refs = collections.defaultdict(list)
    regions = [(0, base), (m.size, len(m.d))]     # 主イメージのコード部分・オーバーレイ
    for op, n in OPS:
        for x in re.finditer(op, m.d, re.S):
            p = x.start()
            if not any(a <= p < b - n - 2 for a, b in regions): continue
            v = struct.unpack_from('<H', m.d, p + n)[0]
            if lo <= v < hi:
                refs[v].append((p, m.d[p:p + n].hex()))
    return refs


def data_refs(data, lo, hi, strset):
    """データ領域の中の 2 バイトの語で、文字列の先頭を指すもの（表）"""
    refs = collections.defaultdict(list)
    for p in range(0, len(data) - 1):
        v = struct.unpack_from('<H', data, p)[0]
        if v in strset:
            refs[v].append(p)
    return refs


def analyze(name):
    m = mz.MZ(name)
    base, data, ss = strings(m, name)
    lo, hi = ss[0][0], ss[-1][0] + len(ss[-1][1]) + 1
    cr = code_refs(m, name, lo, hi)
    starts = set(o for o, s in ss)
    dr = data_refs(data, lo, hi, starts)
    res = []
    for o, s in ss:
        e = {'off': o, 'en': s.decode('latin1'), 'len': len(s),
             'code': [(hex(p), k) for p, k in cr.get(o, [])],
             'data': [hex(p) for p in dr.get(o, []) if not (o <= p < o + len(s) + 1)],
             'inner': {}}
        for k in range(1, len(s)):
            if cr.get(o + k):
                e['inner'][k] = [(hex(p), t) for p, t in cr[o + k]]
        res.append(e)
    return res


if __name__ == '__main__':
    name = sys.argv[1]
    res = analyze(name)
    json.dump(res, open(os.path.join(ROOT, 'work', name[:-4] + '_refs.json'), 'w'), indent=0)
    nref = sum(1 for e in res if e['code'] or e['data'])
    print(name, len(res), 'strings,', nref, 'with refs,', sum(1 for e in res if e['inner']), 'with inner refs')
    for e in res:
        if not e['code'] and not e['data']:
            pass
    for e in res[:0]:
        print(e)
