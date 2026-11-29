# 日本語の符号と字形（MOO2）
#  符号: 2 バイト。1 バイト目 0x96-0xBF、2 バイト目 0xC0-0xFF（字の番号 g = (1 バイト目 - 0x96) * 64 + 2 バイト目 - 0xC0）
#  g = 0 は「□」（無い字）。0x00-0x7F はそのまま（英語の字・制御記号）。0x80-0x95 はゲームの差し込みの記号
#  折り返してよい所の印は 0x1F（幅 0）
import os, json, struct, collections
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
CHARSET = os.path.join(ROOT, 'build', 'charset.json')
CODES = os.path.join(ROOT, 'text', 'codes.json')
NCODE = (0xbf - 0x96 + 1) * 64
ZW = b'\x1f'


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


def jis_of(ch):
    """字 → JIS X 0208 の区点（東雲の ENCODING）"""
    ch = {'～': '〜', '－': '−'}.get(ch, ch)
    try:
        b = ch.encode('euc_jp')
    except UnicodeEncodeError:
        return None
    if len(b) != 2 or b[0] < 0xa1:
        return None
    return ((b[0] & 0x7f) << 8) | (b[1] & 0x7f)


def rows_of(bdf, asc, key, size):
    """字形 → size 行の 16 ビット（上位ビットが左）"""
    if key is None or key not in bdf: return None
    (w, h, xo, yo), rr = bdf[key]
    rows = [0] * size
    top = asc - (h + yo)
    nb = ((w + 7) // 8) * 8
    for i, r in enumerate(rr):
        y = top + i
        if 0 <= y < size:
            rows[y] = ((r << (16 - nb)) >> xo) & 0xffff if nb <= 16 else (r >> (nb - 16 + xo)) & 0xffff
    return rows


KIN_HEAD = set('、。，．・：；？！ー）」』〕］｝〉》】ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々゛゜…‥%％')
KIN_TAIL = set('（「『〔［｛〈《【')
PUNCT = set('、。，．！？：；')
FW = {chr(0xff10 + i): chr(0x30 + i) for i in range(10)}
FW.update({chr(0xff21 + i): chr(0x41 + i) for i in range(26)})
FW.update({chr(0xff41 + i): chr(0x61 + i) for i in range(26)})
FW.update({'％': '%', '＋': '+', '－': '-', '／': '/', '．': '.', '：': ':', '＝': '=', '＊': '*', '＃': '#', '（': '(', '）': ')'})


def norm(s):
    return ''.join(FW.get(ch, ch) for ch in s)


def is_jp(ch):
    return ord(ch) > 0xff


def kind(ch):
    o = ord(ch)
    if 0x3041 <= o <= 0x309f: return 'h'
    if 0x30a0 <= o <= 0x30ff: return 'k'
    if 0x4e00 <= o <= 0x9fff or ch in '々〆': return 'K'
    if is_jp(ch): return 'p'
    return 'a'


class Encoder:
    def __init__(self, chars):
        self.chars = chars        # 符号の順（頻度順）。0 番は「□」
        assert len(chars) + 1 <= NCODE, 'too many chars: %d' % len(chars)
        self.code = {}
        for i, ch in enumerate(chars):
            g = i + 1
            self.code[ch] = bytes([0x96 + g // 64, 0xc0 + g % 64])

    @staticmethod
    def make(texts):
        cnt = collections.Counter()
        for t in texts:
            for ch in norm(t):
                if is_jp(ch): cnt[ch] += 1
        # 字の番号は公開した版から変えない（セーブに入った日本語の名前などが化けないように）。
        # text/codes.json = これまでの字の順。新しい字は後ろに足す（使わなくなった字も番号を残す）
        fixed = json.load(open(CODES, encoding='utf-8')) if os.path.exists(CODES) else []
        known = set(fixed)
        new = [c for c, n in sorted(cnt.items(), key=lambda x: (-x[1], x[0])) if c not in known]
        chars = fixed + new
        if new or not fixed:
            json.dump(chars, open(CODES, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
            print('字の番号: %d 字を足した（全部で %d）' % (len(new), len(chars)))
        os.makedirs(os.path.dirname(CHARSET), exist_ok=True)
        json.dump(chars, open(CHARSET, 'w', encoding='utf-8'), ensure_ascii=False)
        return Encoder(chars)

    @staticmethod
    def load():
        return Encoder(json.load(open(CHARSET, encoding='utf-8')))

    def encode(self, s, wrap=True):
        """文字列 → バイト列。wrap: 日本語の文節の切れ目に折り返してよい所の印（0x1F）を入れる"""
        s = norm(s)
        out = bytearray()
        run = 0
        for i, ch in enumerate(s):
            if is_jp(ch):
                if ch not in self.code: raise KeyError(ch)
                out += self.code[ch]
                run += 1
                if wrap and i + 1 < len(s) and self.can_break(s, i, run, sparse=(wrap == 'sparse')):
                    out += ZW; run = 0
            else:
                c = ord(ch)
                if c > 0xff: raise KeyError(ch)
                out.append(c)
                run = 0 if ch == ' ' else run
        return bytes(out)

    @staticmethod
    def can_break(s, i, run, sparse=False):
        """s[i]（日本語の字）と s[i+1] の間で折り返してよいか。文節の切れ目らしい所と、長い続きの途中。
        sparse: 句読点の後と、長い続きの途中だけ（バイト数が足りないとき）"""
        a, b = s[i], s[i + 1]
        if b in KIN_HEAD or a in KIN_TAIL: return False
        if sparse:
            return a in PUNCT or run >= 10
        if b == ' ' or not (is_jp(b) or b.isalnum() or b in '\x80\x81\x82\x83\x84\x85\x86\x87\x88\x89\x8a\x8b\x8c\x8d\x8e\x8f\x90\x91\x92\x93\x94\x95%'):
            return False
        if not is_jp(b): return True                       # 日本語 → 数字・英字・差し込み
        ka, kb = kind(a), kind(b)
        if a in PUNCT: return True
        if kb == 'p' and b in KIN_TAIL: return True
        if ka == 'h' and kb != 'h': return True             # かなの後に漢字・カタカナ（文節の頭）
        if ka in 'Kp' and kb == 'k': return True
        if ka == 'k' and kb == 'K': return True
        if run >= 6 and not (ka == 'k' and kb == 'k'): return True
        if run >= 10: return True
        return False

    def glyph_section(self):
        """'G' 節: u32 件数, {u8 8 ドット[8], u16 12[12], u16 14[14], u16 16[16]}（字の番号の順。0 番は □）"""
        bm, am = load_bdf(os.path.join(ROOT, 'font', 'misaki_gothic_2nd.bdf'))
        shn = {n: load_bdf(os.path.join(ROOT, 'font', 'shnmk%d.bdf' % n)) for n in (12, 14, 16)}
        recs, miss = [], []
        for ch in ['□'] + self.chars:
            m = rows_of(bm, am, ord(ch), 8) or rows_of(bm, am, ord('□'), 8)
            rec = bytes((r >> 8) & 0xff for r in m)
            for n in (12, 14, 16):
                b, a = shn[n]
                r = rows_of(b, a, jis_of(ch), n)
                if r is None:
                    miss.append((n, ch))
                    r = []
                    for v8 in m:
                        v = 0
                        for x in range(8):
                            if v8 & (0x8000 >> x): v |= 0xc000 >> (2 * x)
                        r += [v, v]
                    r = (r + [0] * 16)[:n]
                rec += struct.pack('<%dH' % n, *r)
            assert len(rec) == 92
            recs.append(rec)
        if miss:
            print('東雲に無い字（美咲の 2 倍）:', ''.join(sorted(set(c for n, c in miss))))
        return struct.pack('<I', len(recs)) + b''.join(recs)
