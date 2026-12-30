# 日本語の符号と字形
#  符号: 1 バイト 0xA0-0xBF（よく使う 32 字）、2 バイト（1 バイト目 0xC0-0xFF、2 バイト目 0xA0-0xFF）。0xC0A0 は「□」（無い字）
#  0x00-0xFF の字（latin-1 として読んだ英語の文の字・制御記号）はそのまま 1 バイト
#  折り返してよい所の印は 0x1F（幅 0）
import os, json, struct, collections, re
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
CHARSET = os.path.join(ROOT, 'build', 'charset.json')
CODES = os.path.join(ROOT, 'text', 'codes.json')


def load_bdf(fn):
    g = {}
    lines = open(fn, encoding='latin1').read().split('\n')
    asc = 0
    i = 0
    while i < len(lines):
        l = lines[i]
        if l.startswith('FONT_ASCENT'): asc = int(l.split()[1])
        elif l.startswith('ENCODING'): enc = int(l.split()[1])
        elif l.startswith('BBX'): bbx = list(map(int, l.split()[1:]))
        elif l == 'BITMAP':
            rows = []
            i += 1
            while lines[i] != 'ENDCHAR':
                rows.append(int(lines[i], 16)); i += 1
            g[enc] = (bbx, rows)
        i += 1
    return g, asc


def place(bdf, asc, ch, nrows):
    """字を nrows 行の 8 ドット幅の枠に置く（行ごとに 1 バイト、上位ビットが左）"""
    if ord(ch) not in bdf:
        return None
    (w, h, xo, yo), rows = bdf[ord(ch)]
    out = [0] * nrows
    top = asc - (h + yo)
    nb = ((w + 7) // 8) * 8
    for i, r in enumerate(rows):
        y = top + i
        if 0 <= y < nrows:
            v = r << (8 - nb) if nb <= 8 else r >> (nb - 8)
            out[y] = (v >> xo) & 0xff
    return out


KIN_HEAD = set('、。，．・：；？！ー）」』〕］｝〉》】ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々゛゜…')
KIN_TAIL = set('（「『〔［｛〈《【')


def is_jp(ch):
    return ord(ch) > 0xff


class Encoder:
    def __init__(self, chars):
        self.chars = chars        # 符号の順（頻度順）
        self.code = {}
        for i, ch in enumerate(chars[:32]):
            self.code[ch] = bytes([0xa0 + i])
        k = 1                      # 0xC0A0 は「□」
        for ch in chars[32:]:
            lead, trail = 0xc0 + k // 96, 0xa0 + k % 96
            assert lead <= 0xff, 'too many chars'
            self.code[ch] = bytes([lead, trail])
            k += 1

    @staticmethod
    def make(texts):
        cnt = collections.Counter()
        for t in texts:
            for ch in t:
                if is_jp(ch): cnt[ch] += 1
        chars = [c for c, n in sorted(cnt.items(), key=lambda x: (-x[1], x[0]))]
        # 符号の割り当ては変えない（セーブに日本語の艦の名前などが符号のまま入る）。text/codes.json は公開版 v1.0 の並びで、
        # 新しい字は末尾に足すだけ
        if os.path.exists(CODES):
            base = json.load(open(CODES, encoding='utf-8'))
            new = [c for c in chars if c not in set(base)]
            chars = base + new
            if new: json.dump(chars, open(CODES, 'w', encoding='utf-8', newline='\n'), ensure_ascii=False)
        os.makedirs(os.path.dirname(CHARSET), exist_ok=True)
        json.dump(chars, open(CHARSET, 'w', encoding='utf-8'), ensure_ascii=False)
        return Encoder(chars)

    @staticmethod
    def load():
        return Encoder(json.load(open(CHARSET, encoding='utf-8')))

    def encode(self, s, wrap=False):
        """文字列 → バイト列。wrap: 日本語の字の間に折り返してよい所の印（0x1F）を入れる"""
        out = b''
        for i, ch in enumerate(s):
            if is_jp(ch):
                if ch not in self.code: raise KeyError(ch)
                out += self.code[ch]
                if wrap and i + 1 < len(s) and self.can_break(s, i):
                    out += b'\x1f'
            else:
                out += bytes([ord(ch)])
        return out

    @staticmethod
    def can_break(s, i):
        """s[i] と s[i+1] の間で切ってよいか（日本語の字の後ろ）"""
        a, b = s[i], s[i + 1]
        if not is_jp(a) and not is_jp(b): return False
        if b in KIN_HEAD or a in KIN_TAIL: return False
        if b == ' ' or a == ' ': return False
        # 数字・英字の続きの途中では切らない（「10 隻」などは空白で切れる）
        if not is_jp(b) and (b.isalnum() or b in '%)'): return False
        if not is_jp(a) and (a.isalnum() or a in '('): return False
        return True

    def glyph_section(self):
        fm = os.path.join(ROOT, 'font', 'misaki_gothic_2nd.bdf')
        fk = os.path.join(ROOT, 'font', 'k8x12.bdf')
        bm, am = load_bdf(fm)
        bk, ak = load_bdf(fk)
        recs = []
        box = '□'
        items = [(0xc0a0, box)] + [(int.from_bytes(self.code[ch], 'big') if len(self.code[ch]) == 2 else self.code[ch][0], ch)
                                    for ch in self.chars]
        for code, ch in items:
            m = place(bm, am, ch, 8) or place(bm, am, box, 8)
            k = place(bk, ak, ch, 12) or place(bk, ak, box, 12)
            fl = (1 if ch in KIN_HEAD else 0) | (2 if ch in KIN_TAIL else 0)
            recs.append(struct.pack('<HBB', code, fl, 0) + bytes(m) + bytes(k))
        return struct.pack('<I', len(recs)) + b''.join(recs)


def jis_of(ch):
    """字 → JIS X 0208 の区点（東雲 16 ドットの ENCODING）"""
    ch = {'～': '〜', '－': '−'}.get(ch, ch)
    try:
        b = ch.encode('euc_jp')
    except UnicodeEncodeError:
        return None
    if len(b) != 2 or b[0] < 0xa1:
        return None
    return ((b[0] & 0x7f) << 8) | (b[1] & 0x7f)


def glyph16_section(enc, size=16):
    """'K' 節（16 ドット）・'L' 節（14 ドット）・'M' 節（12 ドット）: 東雲の字形（パブリックドメイン）。
    {u16 符号, u16 行[16]（上位ビットが左。size 行より下は 0）}。東雲に無い字は美咲 8 ドットを 2 倍にして使う"""
    bs, asc = load_bdf(os.path.join(ROOT, 'font', 'shnmk%d.bdf' % size))
    bm, am = load_bdf(os.path.join(ROOT, 'font', 'misaki_gothic_2nd.bdf'))
    items = [(0xc0a0, '□')] + [(int.from_bytes(enc.code[ch], 'big') if len(enc.code[ch]) == 2 else enc.code[ch][0], ch)
                              for ch in enc.chars]
    recs, miss = [], []
    for code, ch in items:
        j = jis_of(ch)
        rows = None
        if j is not None and j in bs:
            (w, h, xo, yo), rr = bs[j]
            rows = [0] * 16
            top = asc - (h + yo)
            nb = ((w + 7) // 8) * 8
            for i, r in enumerate(rr):
                y = top + i
                if 0 <= y < size:
                    rows[y] = ((r << (16 - nb)) >> xo) & 0xffff
        if rows is None:
            miss.append(ch)
            m = place(bm, am, ch, 8) or place(bm, am, '□', 8)
            rows = []
            for r in m:
                v = 0
                for x in range(8):
                    if r & (0x80 >> x): v |= 0xc000 >> (2 * x)
                rows += [v, v]
            rows = rows[:size] + [0] * (16 - size)
        recs.append(struct.pack('<H16H', code, *rows))
    if miss:
        print('%d ドットの字形が無い字（美咲の 2 倍）:' % size, ''.join(miss))
    return struct.pack('<I', len(recs)) + b''.join(recs)
