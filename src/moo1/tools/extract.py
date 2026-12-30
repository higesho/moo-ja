# 訳す英文の一覧を作る → text/src.json
#  [{id, en, max（バイト数の上限。日本語の字は 2、半角は 1）, grp（まとまり）, note}]
#  id: "ORION:3fe"（EXE のデータ領域の位置）, "EVENTMSG:12", "DIPLOMAT:15", "HELP:3:e4", "RNAME:5", "RDESC:5"
#  制御記号・差し込み記号は {80} のように 16 進 2 桁で書く
import sys, os, re, json, struct, collections
sys.path.insert(0, os.path.dirname(__file__))
import mz, lbx, strref

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

FILE_RX = re.compile(r'\.(LBX|lbx|EXE|GAM|MOO|FLI|LOG|COM)\b|^(SAVE|TMP|PATH|BLASTER|EMMXXXX0|YO MOMA|YOMAMA|VGAFILEH|NO_HELP|SCRDMP|AIDT|FAT\.|MOOLA|TUTOR|SOL|Mr Tutor|Orion|ORION)$')
ROMAN = re.compile(r'^(M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3}))$')
# 訳さない範囲（DOS の画面に出す文・デバッグ用の文・固有名）
SKIP = {
    'ORION.EXE': [(0x0, 0xae), (0x29a, 0x41e), (0x44b, 0x578), (0x900, 0x9a0), (0xa78, 0x1018), (0x18c2, 0x1e62),
                  (0x1ea2, 0x1ed6), (0x1f07, 0x10000)],
    'STARMAP.EXE': [(0x0, 0x282), (0x408, 0x4b2), (0x464e, 0x47aa), (0x5d63, 0x10000)],
}


JUNK = {'STARMAP:e6a', 'STARMAP:f85', 'STARMAP:1015', 'STARMAP:1974', 'STARMAP:1cf4', 'STARMAP:1d0a', 'STARMAP:1d4c',
        'STARMAP:3d49', 'STARMAP:4cb1', 'STARMAP:4ccf', 'STARMAP:4cf6', 'STARMAP:56c3', 'STARMAP:5c92'}
FIXSTART = {'STARMAP:3c05': 1, 'STARMAP:3f45': 1}     # 頭の 1 バイトは別のデータ

KEEP = {'STARMAP:5480'}      # 「150% of 」: 数字が多くて letters_ok では落ちる文


def tok(b):
    """バイト列 → 表記（制御記号は {xx}）"""
    out = ''
    for c in b:
        if 0x20 <= c < 0x7f and c != ord('{') and c != ord('}'): out += chr(c)
        else: out += '{%02X}' % c
    return out


def letters_ok(s):
    t = re.sub(rb'[^A-Za-z]', b'', s)
    return len(t) >= 2 and len(t) >= 0.5 * len(s.strip())


def tail_refs(m, name):
    """mov ax,imm / push ax の即値（文字列の途中を指すものを探すため）"""
    base = m.hdr + strref.DGROUP[name] * 16
    refs = collections.Counter()
    for rx in (rb'\xb8(..)\x50', rb'\xb8(..)[\xe9\xeb]'):     # mov ax,imm の後ろが push ax か jmp（飛んだ先で push する）
        for x in re.finditer(rx, m.d, re.S):
            if base <= x.start() < m.size: continue
            refs[struct.unpack('<H', x.group(1))[0]] += 1
    return refs


def exe_entries(name):
    m = mz.MZ(name)
    base, data, ss = strref.strings(m, name)
    refs = tail_refs(m, name)
    ents = []
    # 固定の長さの配列（同じ間隔で 3 つ以上並び、間が 0 で埋まっている）
    stride = {}
    for i in range(len(ss) - 2):
        o0, s0 = ss[i]; o1, s1 = ss[i + 1]; o2, s2 = ss[i + 2]
        st = o1 - o0
        if st == o2 - o1 and st > len(s0) + 1 and all(c == 0 for c in data[o0 + len(s0):o1]) and all(c == 0 for c in data[o1 + len(s1):o2]):
            for o, s in ((o0, s0), (o1, s1), (o2, s2)):
                stride[o] = st
    for o, s in ss:
        if any(a <= o < b for a, b in SKIP[name]): continue
        key = '%s:%x' % (name[:-4], o)
        if key in JUNK: continue
        if key in FIXSTART:
            o += FIXSTART[key]; s = s[FIXSTART[key]:]
        st = s.decode('latin1')
        core = st.strip(' [?')
        if FILE_RX.search(core) or ROMAN.match(core.strip()) or not (letters_ok(s) or key in KEEP): continue
        cap = stride[o] - 1 if o in stride else len(s)
        tails = []
        for k in range(1, len(s)):
            t = s[k:]
            if refs.get(o + k) and (len(t) <= 3 or t[:1] == b' ' or (s[k - 1:k] == b' ' and t[:1].isupper())) and o + k >= 0x300:
                tails.append(k)
        note = ''
        if tails:
            k = tails[0]
            cap = k - 1
            note = '後ろの「%s」は別の所でも使うので残す' % tok(s[k:])
        ents.append({'id': '%s:%x' % (name[:-4], o), 'en': tok(s), 'max': cap, 'note': note, 'tails': tails})
    return ents


def lbx_records(fn, ent, rs):
    d, t, ents, o = lbx.read(fn)
    e = ents[ent]
    n = struct.unpack_from('<H', e)[0]
    return [e[4 + i * rs:4 + (i + 1) * rs] for i in range(n)]


def lbx_entries():
    out = []
    for fn, ent, rs, key in [('EVENTMSG.LBX', 0, 200, 'EVENTMSG'), ('DIPLOMAT.LBX', 1, 200, 'DIPLOMAT')]:
        for i, r in enumerate(lbx_records(fn, ent, rs)):
            s = r.split(b'\0')[0]
            if s: out.append({'id': '%s:%d' % (key, i), 'en': tok(s), 'max': rs - 1, 'note': ''})
    # HELP: 題 0x12、本文 0xe4、矢印の説明 0x380 + k*0x46
    for i, r in enumerate(lbx_records('HELP.LBX', 0, 1528)):
        fields = [(0x12, 'title'), (0xe4, 'text')] + [(0x380 + k * 0x46, 'label') for k in range(9)]
        for off, kind in fields:
            s = r[off:].split(b'\0')[0]
            if letters_ok(s) and re.match(rb'[\x01-\x04 ]*[A-Za-z0-9]', s):
                out.append({'id': 'HELP:%d:%x' % (i, off), 'en': tok(s), 'max': len(s), 'note': kind})
    d, t, ents, o = lbx.read('RESEARCH.LBX')
    names = ents[1][4:].split(b'\0')
    for i, s in enumerate(names):
        if s: out.append({'id': 'RNAME:%d' % i, 'en': tok(s), 'max': max(len(s), 18), 'note': '技術の名前'})
    for i, r in enumerate(lbx_records('RESEARCH.LBX', 2, 195)):
        s = r.split(b'\0')[0]
        if s: out.append({'id': 'RDESC:%d' % i, 'en': tok(s), 'max': 194, 'note': '技術の説明'})
    return out


if __name__ == '__main__':
    allv = []
    for n in ['ORION.EXE', 'STARMAP.EXE']:
        e = exe_entries(n)
        print(n, len(e))
        allv += e
    l = lbx_entries()
    print('lbx', len(l), collections.Counter(x['id'].split(':')[0] for x in l))
    allv += l
    json.dump(allv, open(os.path.join(ROOT, 'text', 'src.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('total', len(allv), 'chars', sum(len(x['en']) for x in allv))
