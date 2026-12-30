# 訳を集めて、ファイルの書き換え（make_patch の ops）にする
#  text/src.json（英文と上限）+ text/out/*.json（訳）+ text/manual_ja.json（後ろを別の所でも使う文）+ text/fix.json（手直し）
#  EXE: 同じ場所に入らない訳は、ほかの訳で空いた所へ移し、指している命令・表を書き換える
import sys, os, json, glob, struct, re, collections
sys.path.insert(0, os.path.dirname(__file__))
import mz, lbx, jpenc, strref

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
TEXT = os.path.join(ROOT, 'text')
DGROUP = strref.DGROUP
MOVABLE = {'b8', 'b9', 'ba', 'bb', 'be', 'bf', '68'}
# ゲームが打った文字と比べる文字列（裏技 uiobj_add_alt_str: GALAXY / EVENTS。MOOLA は抜き出していない）。訳すと効かなくなる
KEEP_EN = {'STARMAP:4f72', 'STARMAP:4f7d'}
# 武器の短い名前（text/short.json: 名前の文字列の番号 → 短い名前）。戦闘のスキャナー画面と艦の情報の画面だけで使う。
# 武器の表（48 バイトずつ、頭が名前の位置）とは別に、武器の番号 → 名前の位置の表を置き、この 2 か所の命令だけがそれを見る
SHORT_WEAPON = 0xe70                           # 武器の表
SHORT_N = 64                                   # 件数
SHORT_AREA = (0x2c7e, 0x2d0b)                  # 表を置く所（ここにあった武器の名前・説明は空いた所へ移す。指しているのは武器の表だけ）
SHORT_CODE = [                                 # (ファイルの位置, 元の命令, 新しい命令の頭)  → mov bx,番号 / shl bx,1 / push [bx+表]
    (0x56bb4, '8b46fcba3000f7ea8bd8ffb7700e', '8b5efcd1e3ffb7'),   # スキャナー画面（番号は [bp-4]）
    (0x4a71b, '8bc6ba3000f7ea8bd8ffb7700e', '8bded1e3ffb7'),       # 艦の情報の画面の名前を作る関数（番号は si）
]
# 名前や数の後ろにつなぐ英語の語尾（複数形の s）と、母音で始まる種族の前の冠詞の n。日本語では要らないので空の文字列にする。
# 1 か 2 以上かを見て分かれる命令はそのままで、つなぐ文字だけがなくなる
EN_TAIL = {
    0x744: b's',      # 移動中の地上部隊輸送船
    0x93a: b's',      # 戦闘の結果の種族名
    0x3636: b'S',     # 艦の性能の画面の武器名
    0x48a6: b's',     # 星図の輸送船
    0x4a17: b's',     # スパイの報告の種族名とミサイル基地
    0x4be6: b'N',     # スパイの潜入の画面の冠詞（AN）
    0x511c: b'S',     # 艦の移動の画面のターン数
    0x57aa: b's',     # 銀河評議会の票数と種族名
}
# S キーの判定や、ほかの語の末尾（NO SPECIALS の S など）と同じ所を使っているものは、文字列を残して、
# つなぐ命令だけを空にした文字列へ向ける: (ファイルの位置, 元の値)
EN_TAIL_EMPTY = 0x48a6
EN_TAIL_CODE = [
    (0x6f7eb, 0x4892),                                              # 移動中の艦隊の到着までのターン数
    (0x6ca1f, 0x44a9), (0x6e8eb, 0x44a9),                           # 艦隊展開と輸送の到着までのターン数
    (0x7784f, 0x4fa2),                                              # 星までの距離（パーセク）
    (0x695c0, 0x41d2),                                              # 外交の選択肢の種族名
    (0x18c16, 0x0bda), (0x18c58, 0x0bda),                           # スパイの画面の種族名
    (0x7c76c, 0x5636), (0x7d941, 0x5636), (0x7db69, 0x5636), (0x7dcd7, 0x5636),     # 種族の画面の種族名
]
# 年数などの短い語。ほかの語の末尾と同じ所を使っているものがあるので、訳は空いた所に置いて、命令の方をそこへ向ける:
# (ファイルの位置, 元の値, 元の文)。訳は text/fix.json の "_units"（元の文 → 訳）
UNIT_CODE = [
    (0x7696b, 0x504b, b' Y'), (0x76c74, 0x504b, b' Y'), (0x76a6e, 0x5050, b'1 Y'), (0x76a79, 0x5050, b'1 Y'),     # 惑星の生産の欄の年数
    (0x76ca0, 0x5061, b'/Y'), (0x76de4, 0x5061, b'/Y'), (0x76e58, 0x5061, b'/Y'), (0x76e32, 0x5016, b'MAX'),
    (0x7c953, 0x5654, b'1 Y'), (0x7c962, 0x5658, b'/Y'), (0x7c9ce, 0x5655, b' Y'),                                 # スパイの欄の年数
]
WRAP_MIN = 12                                  # これより長い文は折り返しの印を入れる


def tok_bytes(s):
    """{80} などの表記 → 1 バイト"""
    return re.sub(r'\{([0-9A-F]{2})\}', lambda m: chr(int(m.group(1), 16)), s)


def load_all():
    src = json.load(open(os.path.join(TEXT, 'src.json'), encoding='utf-8'))
    ja = {}
    for fn in sorted(glob.glob(os.path.join(TEXT, 'out', '*.json'))):
        ja.update(json.load(open(fn, encoding='utf-8')))
    man = {}
    p = os.path.join(TEXT, 'manual_ja.json')
    if os.path.exists(p): man = json.load(open(p, encoding='utf-8'))
    fbk = {}             # 手直しで長くなった訳: 元の場所には Haiku の短い訳を残す
    p = os.path.join(TEXT, 'fix.json')
    if os.path.exists(p):
        for k, v in json.load(open(p, encoding='utf-8')).items():
            if k.startswith('_'): continue
            fbk[k] = ja.get(k); ja[k] = v
    return src, ja, man, fbk


def kind(c):
    o = ord(c)
    if 0x3040 <= o < 0x30a0: return 'h'
    if 0x30a0 <= o < 0x3100 or c == 'ー': return 'k'
    if 0x4e00 <= o < 0xa000 or c in '々': return 'c'
    if o > 0xff: return 'p'
    return 'a'


def breaks(s, maxrun):
    """折り返してよい所（s[i] の後ろ）を選ぶ。文節の切れ目らしい所を優先し、maxrun 字以上続くときは間にも入れる。maxrun=0 は全部"""
    can = [i for i in range(len(s) - 1) if jpenc.Encoder.can_break(s, i)]
    if maxrun == 0: return set(can)
    good = set()
    for i in can:
        a, b = s[i], s[i + 1]
        ka, kb = kind(a), kind(b)
        if a in '、。！？」）：' or (ka == 'h' and kb != 'h') or (ka != kb and 'a' in (ka, kb)) or (ka == 'c' and kb == 'k') or (ka == 'k' and kb == 'c'):
            good.add(i)
    out = set(); last = -1
    for i in range(len(s) - 1):
        if i in good:
            out.add(i); last = i
        elif i - last >= maxrun and i in can and not any(j in good for j in range(i + 1, min(i + 3, len(s)))):
            out.add(i); last = i
    return out


class Enc:
    def __init__(self, texts):
        self.e = jpenc.Encoder.make(texts)

    def enc(self, s, brk):
        out = b''
        for i, ch in enumerate(s):
            if jpenc.is_jp(ch):
                if ch not in self.e.code: raise KeyError(ch)
                out += self.e.code[ch]
            else:
                out += bytes([ord(ch)])
            if i in brk: out += bytes([0x1f])
        return out

    def b(self, s, wrap=None, cap=None):
        """wrap: 折り返しの印を入れるか（None は長い文だけ）。cap があれば収まるまで印を減らす"""
        s = tok_bytes(s)
        if wrap is None: wrap = len(s) >= WRAP_MIN
        if not wrap: return self.enc(s, set())
        for mr in (5, 9, 16):
            b = self.enc(s, breaks(s, mr))
            if cap is None or len(b) <= cap: return b
        return self.enc(s, set())


def table_like(data, p, starts):
    """データ領域の語が文字列を指す表の一部らしいか（同じ間隔の前後の語も文字列の先頭を指す）"""
    def at(q):
        return 0 <= q < len(data) - 1 and struct.unpack_from('<H', data, q)[0] in starts
    for S in range(2, 0x62, 2):
        if (at(p - S) and at(p + S)) or (at(p + S) and at(p + 2 * S)) or (at(p - S) and at(p - 2 * S)): return True
    return False


def next_call(d, p):
    """push の後ろで最初に呼ぶ関数"""
    for i in range(p, p + 48):
        if d[i] == 0x9a: return d[i + 1:i + 5]
        if d[i] == 0x0e and d[i + 1] == 0xe8: return i + 4 + struct.unpack_from('<h', d, i + 2)[0]
    return None


def file_funcs(m, refs):
    """ファイル名を主に渡す関数（LBX を読む関数など）。数（記録の大きさなど）も同じように push するので、そこへの即値は書き換えない"""
    cnt = collections.defaultdict(lambda: [0, 0])
    for e in refs.values():
        isfile = bool(re.search(r'\.(LBX|GAM|EXE|MOO)|^(rb|wb)$', e['en']))
        for p, t in e['code']:
            p = int(p, 16)
            if t == 'b8' and m.d[p + 3] == 0x50:
                c = next_call(m.d, p + 4)
                if c is not None: cnt[c if isinstance(c, int) else bytes(c)][0 if isfile else 1] += 1
    return set(c for c, (f, o) in cnt.items() if f >= o)


def str_push(d, p, t, filefn):
    """即値が文字列を指すものらしいか: push imm か mov ax,imm / push ax（ファイルの関数へ渡すものは除く）か mov ax,imm / jmp"""
    if t == 'b8':
        if d[p + 3] in (0xeb, 0xe9): return True
        if d[p + 3] != 0x50: return False
        q = p + 4
    else:
        q = p + 3
    c = next_call(d, q)
    if c is None: return False
    return (c if isinstance(c, int) else bytes(c)) not in filefn


def exe_ops(name, items, enc, report, short=None):
    """items: [(entry, 訳, 同じ場所に置く短い訳 or None)]。訳が [頭, 後ろ] のものは後ろを別の所でも使う文"""
    m = mz.MZ(name)
    base = m.hdr + DGROUP[name] * 16
    refs = {e['off']: e for e in strref.analyze(name)}
    starts = set(refs)
    filefn = file_funcs(m, refs)
    spans = [(e['off'], e['off'] + e['len'] + 1) for e in refs.values()     # 文字の続く本当の文字列の中は表ではない
             if re.search(r'[A-Za-z]{3}', e['en'])]
    data = bytearray(m.d[base:m.size])
    orig = bytes(data)
    code = {}            # 即値の位置 → 新しい値
    free = []            # (開始, 終わり) 空き
    later = []           # 移す文
    area = SHORT_AREA if short else (0, 0)
    for ent, ja, fb in items:
        o = int(ent['id'].split(':')[1], 16)
        en = tok_bytes(ent['en']).encode('latin1')
        L = len(en)
        assert orig[o:o + L] == en, ent['id']
        r = refs.get(o, {'code': [], 'data': [], 'inner': {}})
        if isinstance(ja, list):
            k = ent['tails'][0]
            cap = k - 1
            if ja[1] is not None:
                tb = enc.b(ja[1], wrap=False)
                assert len(tb) <= L - k, (ent['id'], 'tail', ja[1])
                data[o + k:o + L + 1] = tb + bytes(L - k - len(tb) + 1)
            ja = ja[0]
        else:
            cap = ent['max']
        jb = enc.b(ja, cap=cap)
        if area[0] <= o < area[1]:
            assert not r['code'] and not isinstance(ja, list) and not ent.get('tails') and o + L < area[1], ent['id']
            data[o:o + L + 1] = bytes(L + 1)
            later.append((ent, jb, o, r))
            continue
        if len(jb) <= cap:
            data[o:o + cap + 1] = jb + bytes(cap + 1 - len(jb))
            if cap == L and not ent.get('tails'):
                free.append((o + len(jb) + 1, o + L + 1))
            continue
        fbb = enc.b(fb, wrap=False) if fb else b''
        if len(fbb) > cap: fbb = b''
        data[o:o + cap + 1] = fbb + bytes(cap + 1 - len(fbb))
        if cap == L and not ent.get('tails'): free.append((o + len(fbb) + 1, o + L + 1))
        later.append((ent, jb, o, r))
    # 移す（元の場所には短い訳を残す。見つけられなかった参照があっても読めるように）
    free.sort(key=lambda x: x[1] - x[0])
    moved = 0
    for ent, jb, o, r in later:
        # mov ax,imm の後ろが push ax / jmp のもの（mov ax,4202h など数のものを除く）と push imm
        cref = [int(p, 16) + 1 for p, t in r['code'] if t in ('68', 'b8') and str_push(m.d, int(p, 16), t, filefn)]
        dref = [int(p, 16) for p in r['data']
                if not any(a <= int(p, 16) < b for a, b in spans) and table_like(orig, int(p, 16), starts)]
        need = len(jb) + 1
        slot = None
        if cref or dref:
            for i, (a, b) in enumerate(free):
                if b - a >= need:
                    slot = a; free[i] = (a + need, b); break
        assert slot is not None or not (area[0] <= o < area[1]), ent['id']
        if slot is None:
            report.append('%s: 入らない（%d バイト、上限 %d）%s' % (ent['id'], len(jb), ent['max'], '参照なし' if not (cref or dref) else '空きなし'))
            continue
        data[slot:slot + need] = jb + bytes(1)
        for p in cref:
            assert struct.unpack_from('<H', m.d, p)[0] == o
            code[p] = struct.pack('<H', slot)
        for p in dref:
            struct.pack_into('<H', data, p, slot)
        moved += 1
    if name == 'STARMAP.EXE':
        for o, b in EN_TAIL.items():
            assert orig[o - 1:o + len(b) + 1] == bytes(1) + b + bytes(1) and data[o:o + len(b)] == b, hex(o)
            data[o:o + len(b)] = bytes(len(b))
        for p, old in EN_TAIL_CODE:
            assert m.d[p - 1:p + 3] == b'\xb8' + struct.pack('<H', old) + b'\x50' and p not in code, hex(p)
            assert orig[old:old + 2] in (b's\0', b'S\0') and EN_TAIL_EMPTY in EN_TAIL, hex(old)
            code[p] = struct.pack('<H', EN_TAIL_EMPTY)
    scode = []
    if short:
        assert not any(data[area[0]:area[1]]) and area[1] - area[0] >= 2 * SHORT_N
        pos = {}
        for o, s in short.items():
            b = enc.b(s, wrap=False)
            for i, (a, z) in enumerate(free):
                if z - a >= len(b) + 1:
                    pos[o] = a; data[a:a + len(b) + 1] = b + bytes(1); free[i] = (a + len(b) + 1, z); break
            assert o in pos, ('短い名前の空きなし', hex(o))
        units = json.load(open(os.path.join(TEXT, 'fix.json'), encoding='utf-8')).get('_units', {})
        put = {}
        for p, old, en in UNIT_CODE:
            assert m.d[p - 1:p + 2] == b'\xb8' + struct.pack('<H', old) and orig[old:old + len(en) + 1] == en + bytes(1) and p not in code, hex(p)
            s = units.get(en.decode())
            if s is None: continue
            if s not in put:
                b = enc.b(s, wrap=False) + bytes(1)
                i = next(i for i, (a, z) in enumerate(free) if z - a >= len(b))
                a, z = free[i]; put[s] = a; data[a:a + len(b)] = b; free[i] = (a + len(b), z)
            code[p] = struct.pack('<H', put[s])
        used = set()
        for i in range(SHORT_N):
            p = SHORT_WEAPON + 0x30 * i
            o = struct.unpack_from('<H', orig, p)[0]
            v = struct.unpack_from('<H', data, p)[0]
            assert not area[0] <= v < area[1], ('移していない名前', i)
            if o in pos: v = pos[o]; used.add(o)
            struct.pack_into('<H', data, area[0] + 2 * i, v)
        assert used == set(pos), '武器の表にない名前'
        for p, old, new in SHORT_CODE:
            old = bytes.fromhex(old); new = bytes.fromhex(new) + struct.pack('<H', area[0])
            assert m.d[p:p + len(old)] == old, hex(p)
            scode.append((0, 0, p, new + bytes([0x90]) * (len(old) - len(new))))
        report.append('短い武器名 %d 件' % len(pos))
    ops = scode          # 変わった所だけ
    i = 0
    while i < len(data):
        if data[i] != orig[i]:
            j = i
            while j < len(data) and (data[j] != orig[j] or (j + 1 < len(data) and data[j + 1] != orig[j + 1])): j += 1
            ops.append((0, 0, base + i, bytes(data[i:j])))
            i = j
        else:
            i += 1
    for p, b in sorted(code.items()): ops.append((0, 0, p, b))
    report.append('%s: %d 件移した、空き %d バイト（最大 %d）' % (name, moved, sum(b - a for a, b in free), max(b - a for a, b in free)))
    return ops


def lbx_ops(src, ja, enc, report):
    """EVENTMSG / DIPLOMAT / HELP / RESEARCH"""
    by = collections.defaultdict(dict)
    for e in src:
        g = e['id'].split(':')[0]
        if g in ('EVENTMSG', 'DIPLOMAT', 'HELP', 'RNAME', 'RDESC') and e['id'] in ja:
            by[g][e['id']] = (e, ja[e['id']])
    out = {}
    for fn, g, ent_no, rs in [('EVENTMSG.LBX', 'EVENTMSG', 0, 200), ('DIPLOMAT.LBX', 'DIPLOMAT', 1, 200)]:
        d, t, ents, offs = lbx.read(fn)
        e = bytearray(ents[ent_no])
        for k, (s, j) in by[g].items():
            i = int(k.split(':')[1])
            b = enc.b(j, wrap=True, cap=rs - 1)
            assert len(b) <= rs - 1, (k, len(b))
            p = 4 + i * rs
            e[p:p + rs] = b + b'\0' * (rs - len(b))
        out[fn] = [(2, ent_no, 0, bytes(e))]
    # HELP
    d, t, ents, offs = lbx.read('HELP.LBX')
    e = bytearray(ents[0])
    for k, (s, j) in by['HELP'].items():
        _, i, off = k.split(':')
        i, off = int(i), int(off, 16)
        en = tok_bytes(s['en']).encode('latin1')
        p = 4 + i * 1528 + off
        assert e[p:p + len(en)] == en, k
        b = enc.b(j, wrap=s['note'] != 'title', cap=len(en))
        assert len(b) <= len(en), (k, j)
        e[p:p + len(en) + 1] = b + b'\0' * (len(en) + 1 - len(b))
    # 見出し「MASTER'S NOTES」（記録の 0xBC。抜き出しの対象の外）
    hb = enc.b('マスターの助言', wrap=False)
    for i in range(struct.unpack_from('<H', e)[0]):
        p = 4 + i * 1528 + 0xbc
        if e[p:p + 15] == b"MASTER'S NOTES" + bytes(1):
            assert len(hb) <= 14
            e[p:p + 15] = hb + bytes(15 - len(hb))
    out['HELP.LBX'] = [(2, 0, 0, bytes(e))]
    # RESEARCH: 1 番（名前）を作り直し、0 番の 6 バイトの記録の +4 の語（名前の位置）を書き換える。2 番（説明 195 バイト）
    d, t, ents, offs = lbx.read('RESEARCH.LBX')
    e0 = bytearray(ents[0]); e1 = ents[1]; e2 = bytearray(ents[2])
    names = e1[4:].split(b'\0')
    pos = []; q = 0                 # 名前の位置は 4 バイトの頭の後ろから数える
    for s in names: pos.append(q); q += len(s) + 1
    while names and not names[-1]: names.pop()
    newn = bytearray(e1[:4]); newpos = {}
    for i, s in enumerate(names):
        newpos[pos[i]] = len(newn) - 4
        k = 'RNAME:%d' % i
        b = enc.b(by['RNAME'][k][1], wrap=False) if k in by['RNAME'] else s
        newn += b + bytes(1)
    cnt = 0
    # 0 番の記録の中の名前の位置（6 バイトごとの +4）
    for p in range(4, len(e0) - 1, 6):
        v = struct.unpack_from('<H', e0, p + 4)[0] if p + 6 <= len(e0) else None
        if v in newpos:
            struct.pack_into('<H', e0, p + 4, newpos[v]); cnt += 1
    assert len(newn) <= len(e1), ('RESEARCH の名前が入らない', len(newn), len(e1))
    newn += bytes(len(e1) - len(newn))
    report.append('RESEARCH: 名前 %d バイト（元 %d）、位置の書き換え %d' % (len(newn), len(e1), cnt))
    for k, (s, j) in by['RDESC'].items():
        i = int(k.split(':')[1])
        b = enc.b(j, wrap=True, cap=194)
        assert len(b) <= 194, k
        p = 4 + i * 195
        e2[p:p + 195] = b + b'\0' * (195 - len(b))
    out['RESEARCH.LBX'] = [(2, 0, 0, bytes(e0)), (2, 1, 0, bytes(newn)), (2, 2, 0, bytes(e2))]
    return out


def collect(report=None):
    if report is None: report = []
    src, ja, man, fbk = load_all()
    texts = ['マスターの助言'] + list(ja.values()) + [v for v in fbk.values() if v] + [x for v in man.values() for x in (v if isinstance(v, list) else [v]) if x]
    p = os.path.join(TEXT, 'short.json')
    short = {}
    if os.path.exists(p):
        short = {int(k.split(':')[1], 16): v for k, v in json.load(open(p, encoding='utf-8')).items() if not k.startswith('_')}
    texts += list(short.values())
    enc = Enc([tok_bytes(t) for t in texts])
    exe = {}
    for name in ['ORION.EXE', 'STARMAP.EXE']:
        items = []
        for e in src:
            k = e['id']
            if not k.startswith(name[:-4] + ':'): continue
            if k in man:
                v = man[k]
                items.append((e, v[:2] if isinstance(v, list) else [v, None], v[2] if isinstance(v, list) and len(v) > 2 else None))
            elif e.get('tails'): continue
            elif k in KEEP_EN: continue
            elif k in ja: items.append((e, ja[k], fbk.get(k)))
        exe[name] = exe_ops(name, items, enc, report, short if name == 'STARMAP.EXE' else None)
    lops = lbx_ops(src, ja, enc, report)
    return exe, lops


if __name__ == '__main__':
    rep = []
    collect(rep)
    print('\n'.join(rep))
