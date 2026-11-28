# 訳す英文の一覧を作る → text/src.json
#  [{id, en, max（バイト数の上限。日本語の字は 2、折り返しの印は 1。None = 上限なし（入れ物ごと広げる））, grp, note}]
#  制御記号・差し込み記号は {80} のように 16 進 2 桁で書く
# 文の入れ物（texts.py の SPECS と同じ）:
#   nul  項目の中に 0 で区切った文が並ぶ        id = KEY:i
#   rec  項目の頭に u16 件数, u16 大きさ、その後に固定の大きさの記録が並ぶ。記録の中の決まった位置の文  id = KEY:i
#   ent  項目ごとに 1 つの記録（u16 1, u16 大きさ, 文）     id = KEY:e
#   dip  DIPLOMSE: 項目ごとに u16 1, u16 5202, u8, u8, 200 バイトの文 × 26    id = DP:e:k
import sys, os, re, json, struct, collections
sys.path.insert(0, os.path.dirname(__file__))
import lbx

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))

# (KEY, ファイル, 種類, 項目, 引数, 同じ文を書く項目, 説明)
SPECS = [
    ('ES', 'ESTRINGS.LBX', 'nul', 0, dict(start=4, n=812), [], 'ゲーム全体の画面の文（ボタン・見出し・短い文）'),
    ('HS', 'HESTRNGS.LBX', 'nul', 0, dict(start=4, n=397), [], 'ヘルプ・注意の文'),
    ('RS', 'RSTRING0.LBX', 'nul', 0, dict(start=4, n=177), [], 'コロニーの画面の説明（士気・食料など）'),
    ('TN', 'TECHNAME.LBX', 'nul', 0, dict(start=0, n=600), [5], '技術・建物・艦の部品の名前'),
    ('RF', 'RACESTUF.LBX', 'nul', 0, dict(start=0, n=64), [5], '種族の特性（選ぶ画面）'),
    ('RL', 'RACESTUF.LBX', 'nul', 8, dict(start=0, n=None), [13], '種族の特性の見出し'),
    ('CM', 'CUSTMSTR.LBX', 'nul', 0, dict(start=0, n=None), [1, 2], '種族を作る画面の特性'),
    ('SK', 'SKILDESC.LBX', 'rec', 0, dict(fields=[(0, 38)]), [], '指導者の能力の名前'),
    ('SD', 'SKILDESC.LBX', 'rec', 1, dict(fields=[(0, 255)]), [], '指導者の能力の説明（%s は指導者の名前）'),
    ('TD', 'TECHDESC.LBX', 'rec', 0, dict(fields=[(0, 38)]), [], '艦の特殊装備の名前'),
    ('TE', 'TECHDESC.LBX', 'rec', 1, dict(fields=[(0, 100)]), [], '艦の特殊装備の短い説明'),
    ('TW', 'TECHDESC.LBX', 'rec', 2, dict(fields=[(0, 38)]), [], '艦の兵器の名前'),
    ('TX', 'TECHDESC.LBX', 'rec', 3, dict(fields=[(0, 100)]), [], '艦の兵器の短い説明'),
    ('HD', 'HERODATA.LBX', 'rec', 0, dict(fields=[(15, 20)]), [], '指導者の肩書き'),
    ('HL', 'HELP.LBX', 'rec', 0, dict(fields=[(0, 103), (103, 1300)]), [], 'ヘルプ（技術・建物・部品などの説明）'),
    ('HI', 'HELP.LBX', 'rec', 'all1', dict(fields=[(0, 80)]), [], 'ヘルプの項目の一覧'),
    ('MT', 'MAINTEXT.LBX', 'ent', 'all', dict(), [], '星系の特別な物の説明'),
    ('EV', 'EVENTMSE.LBX', 'ent', 'all', dict(), [], 'GNN（銀河のニュース）の出来事'),
    ('CO', 'COUNCMSG.LBX', 'ent', 'all', dict(), [], '銀河評議会の文'),
    ('AN', 'ANTARMSG.LBX', 'ent', 'all', dict(), [], 'アンタランの文'),
    ('DP', 'DIPLOMSE.LBX', 'dip', 'all', dict(), [], '外交の文（相手の皇帝のせりふ）'),
    ('JT', 'JIMTEXT.LBX', 'ent', 'lang6', dict(), [], '画面の文'),
    ('J2', 'JIMTEXT2.LBX', 'ent', 'lang6', dict(), [], '外交の画面の文'),
    ('KT', 'KENTEXT.LBX', 'ent', 'lang6', dict(), [], '画面の文'),
    ('K1', 'KENTEXT1.LBX', 'ent', 'lang6', dict(), [], '画面の注意の文'),
    ('BT', 'BILLTEXT.LBX', 'ent', 'lang6', dict(), [], '研究の画面の文'),
    ('B2', 'BILLTEX2.LBX', 'ent', 'lang6', dict(), [], '研究の分野の名前'),
]


def tok(b):
    """バイト列 → 表記（制御記号は {xx}）"""
    out = ''
    for c in b:
        if 0x20 <= c < 0x7f and c != ord('{') and c != ord('}'): out += chr(c)
        else: out += '{%02X}' % c
    return out


def untok(s):
    """表記 → 文字列（{xx} を 1 字に）。日本語の字はそのまま"""
    return re.sub(r'\{([0-9A-F]{2})\}', lambda m: chr(int(m.group(1), 16)), s)


def is_text(b):
    return re.search(rb'[A-Za-z]{2}', b) is not None


def entries_of(spec, ents):
    """(項目, 記録 / 文の番号, 位置, 大きさ, バイト列) を返す"""
    key, fn, kind, ent, arg, copies, note = spec
    out = []
    if kind == 'nul':
        e = ents[ent]
        body = e[arg['start']:]
        ss = body.split(b'\0')
        n = arg['n'] if arg['n'] is not None else len(body.rstrip(b'\0').split(b'\0'))
        n = min(n, len(ss) - 1)   # 版違い（1.51 の VDC の TECHNAME など）で文が少ないとき
        pos = arg['start']
        for i in range(n):
            out.append((ent, i, pos, None, ss[i]))
            pos += len(ss[i]) + 1
    elif kind == 'rec':
        es = [ent] if isinstance(ent, int) else list(range(1, len(ents)))
        for en in es:
            e = ents[en]
            n, rs = struct.unpack_from('<HH', e)
            for i in range(n):
                for off, size in arg['fields']:
                    p = 4 + i * rs + off
                    out.append((en, (i, off), p, size, e[p:p + size].split(b'\0')[0]))
    elif kind == 'ent':
        for en, e in enumerate(ents):
            if ent == 'lang6' and en % 6 != 0: continue
            n, rs = struct.unpack_from('<HH', e)
            out.append((en, None, 4, rs, e[4:4 + rs].split(b'\0')[0]))
    elif kind == 'dip':
        for en, e in enumerate(ents):
            for k in range(26):
                p = 6 + k * 200
                out.append((en, k, p, 200, e[p:p + 200].split(b'\0')[0]))
    return out


def ident(spec, en, i):
    key, fn, kind, ent, arg, copies, note = spec
    if kind == 'nul': return '%s:%d' % (key, i)
    if kind == 'rec':
        r, off = i
        if len(arg['fields']) > 1: return '%s:%d:%s' % (key, r, 't' if off == 0 else 'd')
        if not isinstance(ent, int): return '%s:%d:%d' % (key, en, r)
        return '%s:%d' % (key, r)
    if kind == 'ent': return '%s:%d' % (key, en)
    return '%s:%d:%d' % (key, en, i)


# EXE の中の画面に出る文（データ領域の位置）。ほかはファイル名・デバッグ用
EXE_IDS = [0x1780a1, 0x1781b5, 0x17886b, 0x178877, 0x1788d7, 0x1788e5, 0x1788f8, 0x17890a, 0x178910, 0x178990,
           0x1789c0, 0x178d90, 0x178d98, 0x178da1, 0x178da8, 0x178daf, 0x178db5, 0x178db9, 0x178dc1, 0x178e8a,
           0x178ea0, 0x178ea7, 0x178eb0, 0x178eb9, 0x178ec5, 0x178ecf, 0x178fdc, 0x178fe6, 0x178ff0, 0x178ffa,
           0x179303, 0x179314, 0x17935e, 0x179433, 0x179577, 0x1795a4, 0x179731, 0x179767, 0x17a086, 0x17a198,
           0x17a214, 0x17a217, 0x17a21a, 0x17a21d, 0x17a220, 0x17a228, 0x17a22e, 0x17a235, 0x17a23b, 0x17a242,
           0x17a248, 0x17a24e, 0x17a256, 0x17a25d, 0x17a263, 0x17a2dc, 0x17a2e1, 0x17cf8e, 0x17cfee, 0x17d04e,
           0x17d10e, 0x178a65, 0x178aa8, 0x178b17, 0x179dea, 0x17a1e0, 0x17a36e, 0x17a376, 0x17a3cc, 0x17a3d2,
           0x17a3d8, 0x17a3de, 0x17a3e2, 0x17a3e6, 0x1788a9, 0x178681, 0x17839d, 0x17853e, 0x178671, 0x17884f]


def exe_entries():
    import le
    L = le.LE()
    img = bytes(L.img[1])
    out = []
    for va in EXE_IDS:
        s = img[va - 0x178000:].split(b'\0')[0]
        out.append({'id': 'EX:%x' % va, 'en': tok(s), 'max': None, 'grp': 'EX', 'note': 'プログラムの中の文'})
    return out


def main():
    allv = []
    cache = {}
    for spec in SPECS:
        key, fn, kind, ent, arg, copies, note = spec
        if fn not in cache: cache[fn] = lbx.read(fn)[2]
        ents = cache[fn]
        n0 = len(allv)
        for en, i, pos, size, b in entries_of(spec, ents):
            if not is_text(b): continue
            allv.append({'id': ident(spec, en, i), 'en': tok(b), 'max': None if size is None else size - 1,
                         'grp': key, 'note': note})
        print('%-3s %-13s %4d' % (key, fn, len(allv) - n0))
    ex = exe_entries()
    allv += ex
    print('EX', len(ex))
    json.dump(allv, open(os.path.join(ROOT, 'text', 'src.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    uniq = len(set(x['en'] for x in allv))
    print('total', len(allv), 'unique', uniq, 'chars', sum(len(x['en']) for x in allv),
          'unique chars', sum(len(e) for e in set(x['en'] for x in allv)))


if __name__ == '__main__':
    main()
