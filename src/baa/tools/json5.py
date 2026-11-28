# Battle at Antares 用: 日本語版の LBX の詰めた文の表を、文の上書き（JSON5 の sidecar）にする
#  python baa/tools/json5.py 日本語版のHESTRNGS.LBX 出力.json5 [件数]
#  値はゲームのバイト列そのまま（0x80 以上・制御記号は \u00XX）
import sys, struct


def lbx_entry(path, n):
    b = open(path, 'rb').read()
    cnt = struct.unpack_from('<H', b, 0)[0]
    offs = struct.unpack_from('<%dI' % (cnt + 1), b, 8)
    return b[offs[n]:offs[n + 1]]


def esc(bs):
    out = []
    for c in bs:
        if c == 0x22: out.append('\\"')
        elif c == 0x5c: out.append('\\\\')
        elif c == 0x0a: out.append('\\n')
        elif 0x20 <= c < 0x7f: out.append(chr(c))
        else: out.append('\\u%04x' % c)
    return ''.join(out)


def table_json5(path, count):
    e = lbx_entry(path, 0)
    body = e[4:]
    strs = body.split(b'\0')[:count]
    lines = ['{', '  // マスター・オブ・オリオン2 日本語化パッチの訳（ゲームの日本語の符号）']
    for i, s in enumerate(strs):
        lines.append('  %d: "%s",' % (i + 1, esc(s)))
    lines.append('}')
    return '\n'.join(lines) + '\n'


if __name__ == '__main__':
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 397
    open(sys.argv[2], 'w', encoding='utf-8', newline='\n').write(table_json5(sys.argv[1], n))
