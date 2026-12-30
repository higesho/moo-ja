/* ------------------------------------------------------------ 16 ドット表示（moo_jp.c から #include する）
 * DOSBox が 2 倍に拡大した画面（640x400）に、日本語の字を 16 ドットの字形（東雲 16）で描き直す。
 *  - ゲームには今までどおり 8 ドット（大きい字体は 12 ドット）の字を描かせ、描いた位置と字を覚えておく
 *  - 1 コマごと（GFX_EndUpdate の直前）に、覚えた位置に同じ形の字がまだあるかを、拡大前の画面（DOSBox の
 *    scalerSourceCache。色の番号）で確かめる
 *    （字の点が行ごとに同じ色で、まわりの点がその色でないこと）。あれば 8 ドットの字の点を周りの地の色で消し、
 *    16 ドットの字を同じ色（行ごと）で描く
 *  - 拡大は毎コマ全部やり直させる（render.scale.clearCache）。前のコマで描いた字が残らないように
 *  - 拡大後の画面は読まない（ビデオメモリのことがあって遅い）。色は render.pal.lut（番号 → 出力の値）で決める
 * 拡大が 2 倍のときだけ働く（1 倍・3 倍の設定は、moo_jp.c の conf_path が 2 倍に直す）。縦は 400 行か、
 * DOSBox が縦横比の補正で行を足した 480 行（行の対応は Scaler_Aspect の表で分かる。set_rows）。
 * 画像の中の字は、画像を描く関数の入口で、画像ごとの字の表（'I' 節）から位置を覚える */
#define SW 320
#define SH 200
#define NREC 4
static int g_hires;                          /* DOSBox に差し込めた */
typedef uint32_t (__cdecl *gstart_t)(uint8_t **, uint32_t *);
typedef void (__cdecl *gend_t)(const uint16_t *);
static gstart_t real_gstart;
static gend_t real_gend;
static uint8_t *g_fbuf;
static uint32_t g_fpitch;
static uint32_t g_rec[SW * SH][NREC];        /* 位置ごとに最近描いた字: 符号 | 組 << 16 | 0x20000 */
static uint16_t g_act[SW * SH];
static uint8_t g_isact[SW * SH];
static int g_nact;
static uint32_t g_pend;                      /* 範囲を切って描く版から中の 1 字描画へ渡す字 */
static uint8_t g_F[SH][SW];                  /* 拡大前の点（色の番号） */
static const uint32_t *g_lut;
static uint8_t g_claim[SH][SW];
typedef struct { int16_t x, y; uint8_t set, under; uint16_t code; } vis_t;
#define MAXVIS 6000
static vis_t g_vis[MAXVIS];
static int g_nvis;
/* 画像の中の字（'I' 節）: 形ごとに、描き直した画像のその字の枠の点の色をそのまま持つ。画面の中を探して完全に合えば描き直す */
#pragma pack(push, 1)
typedef struct {
    uint16_t hi; uint8_t cw, gh, offy, hw, r0, fx, keyc, pad; uint16_t key, care;
    uint8_t cell[12][8]; uint8_t op[12], gm[12]; uint16_t bg[12];
} itype_t;
#pragma pack(pop)
static const uint16_t *g_ichr, *g_ichr14;   /* 16 行ずつ（16 ドット / 14 ドット） */
static const itype_t *g_it;
static int g_nit;
static uint16_t g_icstart[257], *g_icidx;    /* 探す色ごとの形の番号 */
typedef struct { int16_t x, y; uint16_t t; } ifound_t;
#define MAXIF 1500
static ifound_t g_if[MAXIF];
static int g_nif;
static uint16_t g_ifmap[SH][SW];             /* 見つけた字の枠の左上 → 形の番号 + 1 */
static uint8_t g_irowc[MAXIF][12];
static uint8_t g_isize[MAXIF];
static uint8_t g_prevF[SH][SW];
static int g_prev_ok;
static void img_load(const uint8_t *d)
{
    uint32_t nc = *(const uint32_t*)d, i;
    int n[257] = {0};
    const uint8_t *q = d + 4 + nc * 64;
    g_ichr = (const uint16_t*)(d + 4);
    g_ichr14 = g_ichr + 16 * nc;
    g_nit = (int)*(const uint32_t*)q;
    g_it = (const itype_t*)(q + 4);
    g_icidx = (uint16_t*)malloc(sizeof(uint16_t) * (g_nit + 1));
    for (i = 0; i < (uint32_t)g_nit; i++) n[g_it[i].keyc + 1]++;
    for (i = 1; i < 257; i++) n[i] += n[i - 1];
    for (i = 0; i < 257; i++) g_icstart[i] = (uint16_t)n[i];
    for (i = 0; i < (uint32_t)g_nit; i++) g_icidx[n[g_it[i].keyc]++] = (uint16_t)i;
}
static int icheck(const itype_t *t, int ox, int oy)
{
    int r, k;
    for (r = 0; r < t->gh; r++) {
        uint8_t op = t->op[r];
        if (!op) continue;
        if (oy + r >= SH) return 0;
        for (k = 0; k < t->cw; k++)
            if (op & (1 << k)) {
                if (ox + k >= SW || g_F[oy + r][ox + k] != t->cell[r][k]) return 0;
            }
    }
    /* 地が透明な字: ふつうの文の字と同じに、字の点のまわりが字の色でないこと */
    if (t->pad & 1) {
        int adj = 0, leak = 0, q;
        static const int DX[4] = {-1, 1, 0, 0}, DY[4] = {0, 0, -1, 1};
        for (r = 0; r < t->gh; r++)
            for (k = 0; k < t->cw; k++) {
                if (!(t->gm[r] & (1 << k))) continue;
                for (q = 0; q < 4; q++) {
                    int c2 = k + DX[q], r2 = r + DY[q], X = ox + c2, Y = oy + r2;
                    if (X < 0 || Y < 0 || X >= SW || Y >= SH) continue;
                    if (c2 >= 0 && c2 < t->cw && r2 >= 0 && r2 < t->gh && (t->gm[r2] & (1 << c2))) continue;
                    adj++;
                    if (g_F[Y][X] == t->cell[r][k]) leak++;
                }
            }
        if (!adj || leak * 4 > adj) return 0;
    }
    /* 透明な字（下が見える）: 字の点が地の色なら、字は無い */
    for (r = 0; r < t->gh; r++) {
        uint8_t m = (uint8_t)(t->gm[r] & ~t->op[r]);
        if (!m || t->bg[r] > 255) continue;
        for (k = 0; k < t->cw; k++)
            if ((m & (1 << k)) && ox + k < SW && g_F[oy + r][ox + k] == t->bg[r]) return 0;
    }
    return 1;
}
/* 画面の中の画像の字を探す（変わった行だけ探し直す） */
static void img_scan(void)
{
    static uint8_t chg[SH];
    int i, j, x, y, k;
    if (!g_nit) return;
    for (y = 0; y < SH; y++) chg[y] = !g_prev_ok || memcmp(g_F[y], g_prevF[y], SW) != 0;
    memcpy(g_prevF, g_F, sizeof g_F);
    g_prev_ok = 1;
    for (i = j = 0; i < g_nif; i++) {
        ifound_t f = g_if[i];
        const itype_t *t = &g_it[f.t];
        int dirty = 0, r;
        for (r = 0; r < t->gh && f.y + r < SH; r++) if (chg[f.y + r]) { dirty = 1; break; }
        if (!dirty || icheck(t, f.x, f.y)) g_if[j++] = f;
        else g_ifmap[f.y][f.x] = 0;
    }
    g_nif = j;
    for (y = 0; y < SH; y++) {
        const uint8_t *row = g_F[y];
        if (!chg[y]) continue;
        for (x = 0; x < SW; x++) {
            uint8_t c = row[x];
            int a = g_icstart[c], b = g_icstart[c + 1];
            for (k = a; k < b; k++) {
                const itype_t *t = &g_it[g_icidx[k]];
                int ox = x - t->fx, oy = y - t->r0, m = 0, q;
                if (ox < 0 || oy < 0 || oy + t->gh > SH) continue;
                for (q = 0; q < t->cw && ox + q < SW; q++) if (row[ox + q] == c) m |= 1 << q;
                if ((m & t->care) != t->key) continue;
                if (g_ifmap[oy][ox] == g_icidx[k] + 1) continue;
                if (g_nif >= MAXIF || !icheck(t, ox, oy)) continue;
                g_if[g_nif].x = (int16_t)ox; g_if[g_nif].y = (int16_t)oy; g_if[g_nif].t = g_icidx[k];
                g_nif++;
                g_ifmap[oy][ox] = (uint16_t)(g_icidx[k] + 1);
            }
        }
    }
}
static void img_claim(uint8_t val)
{
    int i, r, k;
    for (i = 0; i < g_nif; i++) {
        const itype_t *t = &g_it[g_if[i].t];
        for (r = 0; r < t->gh; r++)
            for (k = 0; k < t->cw; k++)
                if ((t->gm[r] & (1 << k)) && g_if[i].y + r < SH && g_if[i].x + k < SW) g_claim[g_if[i].y + r][g_if[i].x + k] = val;
    }
}
static uint8_t g_rowc[MAXVIS][12];
#ifdef MO_TEST
static int g_nohi;
#endif

static void rec_add(int x, int y, int code, int set)
{
    int p, i;
    uint32_t v, *e;
#ifdef MO_TEST
    if (g_logon > 1) dbg("rec %d,%d %04x %d\n", x, y, code, set);
#endif
    if (!g_hires || x < 0 || y < 0 || x >= SW || y >= SH) return;
    p = y * SW + x;
    v = (uint32_t)code | ((uint32_t)set << 16) | 0x20000u;
    e = g_rec[p];
    for (i = 0; i < NREC - 1; i++) if (e[i] == v) break;
    for (; i > 0; i--) e[i] = e[i - 1];
    e[0] = v;
    if (!g_isact[p]) { g_isact[p] = 1; g_act[g_nact++] = (uint16_t)p; }
}
static const uint8_t *glyph_bm(int code, int set)
{
    const uint8_t *g = set ? g_gk[code] : g_gm[code];
    return g ? g : (set ? g_gk[0xc0a0] : g_gm[0xc0a0]);
}
static __inline int bm_on(const uint8_t *bm, int rows, int c, int r)
{
    return c >= 0 && c < 7 && r >= 0 && r < rows && (bm[r] & (0x80 >> c));
}
/* (x, y) に bm の字があるか。pass 1 は、上に重なった字の点（g_claim）を除いて確かめる */
static int test_glyph(int x, int y, const uint8_t *bm, int rows, int pass)
{
    static const int DX[4] = {-1, 1, 0, 0}, DY[4] = {0, 0, -1, 1};
    int r, c, k, on = 0, adj = 0, leak = 0;
    for (r = 0; r < rows; r++) {
        uint8_t b = bm[r];
        uint8_t C = 0;
        int have = 0, yy = y + r;
        if (!b) continue;
        if (yy >= SH) return 0;
        for (c = 0; c < 7; c++) {
            int xx = x + c;
            uint8_t v;
            if (!(b & (0x80 >> c))) continue;
            if (xx >= SW) return 0;
            if (pass && g_claim[yy][xx]) continue;
            v = g_F[yy][xx];
            if (!have) { C = v; have = 1; } else if (v != C) return 0;
            on++;
            for (k = 0; k < 4; k++) {
                int nx = xx + DX[k], ny = yy + DY[k];
                if (nx < 0 || ny < 0 || nx >= SW || ny >= SH) continue;
                if (bm_on(bm, rows, c + DX[k], r + DY[k])) continue;
                if (pass && g_claim[ny][nx]) continue;
                adj++;
                if (g_F[ny][nx] == C) leak++;
            }
        }
    }
    return on >= 3 && adj > 0 && leak * 4 <= adj;
}
static void claim_glyph(const vis_t *g, uint8_t val)
{
    const uint8_t *bm = glyph_bm(g->code, g->set);
    int rows = g->set ? 12 : 8, r, c;
    for (r = 0; r < rows; r++)
        for (c = 0; c < 7; c++)
            if ((bm[r] & (0x80 >> c)) && g->y + r < SH && g->x + c < SW) g_claim[g->y + r][g->x + c] = val;
}
/* 拡大後の 400 行のそれぞれが、出力の何行目から始まるか（縦横比の補正が無ければそのまま） */
static int g_row[2 * SH + 1];
static const uint8_t *g_asp;                 /* DOSBox の Scaler_Aspect: 拡大前の 1 行が出力の何行になるか（2 か 3） */
static int asp_ok(const uint8_t *p)
{
    int i, sum = 0;
    if (p[0] != 2 || p[1] != 2 || p[2] != 3 || p[3] != 2) return 0;      /* 2.4 行ずつ足していった頭の並び */
    for (i = 0; i < SH; i++) { if (p[i] != 2 && p[i] != 3) return 0; sum += p[i]; }
    return sum == 480;
}
/* 表の番地は DOSBox の版ごとに違うので、中身の形で探す（480 行の画面になったときだけ） */
static const uint8_t *asp_find(void)
{
    uint8_t *base = (uint8_t*)GetModuleHandleA(NULL);
    IMAGE_NT_HEADERS *nh = (IMAGE_NT_HEADERS*)(base + ((IMAGE_DOS_HEADER*)base)->e_lfanew);
    IMAGE_SECTION_HEADER *sh = IMAGE_FIRST_SECTION(nh);
    int i;
    for (i = 0; i < nh->FileHeader.NumberOfSections; i++, sh++) {
        const uint8_t *p = base + sh->VirtualAddress, *e = p + sh->Misc.VirtualSize;
        if (!(sh->Characteristics & IMAGE_SCN_MEM_WRITE) || sh->Misc.VirtualSize < SH) continue;
        for (; p + SH <= e; p++) if (p[0] == 2 && asp_ok(p)) return p;
    }
    return NULL;
}
static int set_rows(int lines)
{
    static int tries;
    int i, n = 0;
    if (lines == 2 * SH) {
        if (g_row[2 * SH] != 2 * SH) for (i = 0; i <= 2 * SH; i++) g_row[i] = i;
        return 1;
    }
    if (lines != 480) return 0;
    if (!g_asp || !asp_ok(g_asp)) {
        if (tries >= 50) return 0;
        tries++;
        g_asp = asp_find();
        dbg("aspect table: %p\n", g_asp);
        if (!g_asp) return 0;
    }
    /* DOSBox は 2 行に拡大したあと、2 行目を写して 3 行にする */
    for (i = 0; i < SH; i++) { g_row[2 * i] = n; g_row[2 * i + 1] = n + 1; n += g_asp[i]; }
    g_row[2 * SH] = n;
    return 1;
}
static __inline void put2(uint32_t *o, uint32_t pitch4, int x, int y, uint32_t v)
{
    uint32_t *p = o + g_row[2 * y] * pitch4 + 2 * x;
    int n = g_row[2 * y + 2] - g_row[2 * y];
    for (; n > 0; n--, p += pitch4) p[0] = p[1] = v;
}
/* 字の点を地の色で消す。なめらかにする拡大（hq2x など）では周りの点にも字の色が混ざるので、周りの点も元の色で塗り直す */
static int g_smooth;
static void erase_px(uint32_t *o, uint32_t pitch4, int x, int y, uint32_t v)
{
    int dx, dy;
    put2(o, pitch4, x, y, v);
    if (!g_smooth) return;
    for (dy = -1; dy <= 1; dy++)
        for (dx = -1; dx <= 1; dx++) {
            int X = x + dx, Y = y + dy;
            if (X < 0 || Y < 0 || X >= SW || Y >= SH || g_claim[Y][X]) continue;
            put2(o, pitch4, X, Y, g_lut[g_F[Y][X]]);
        }
}
/* 字の点 (x, y) の下の地の色: 同じ行の近い点、無ければ上下の点（どれも字の点でないもの） */
static int find_bg(int x, int y, uint8_t *out)
{
    int d;
    for (d = 1; d <= 8; d++) {
        if (x - d >= 0 && !g_claim[y][x - d]) { *out = g_F[y][x - d]; return 1; }
        if (x + d < SW && !g_claim[y][x + d]) { *out = g_F[y][x + d]; return 1; }
    }
    for (d = 1; d <= 3; d++) {
        if (y - d >= 0 && !g_claim[y - d][x]) { *out = g_F[y - d][x]; return 1; }
        if (y + d < SH && !g_claim[y + d][x]) { *out = g_F[y + d][x]; return 1; }
    }
    return 0;
}
static void add_vis(int x, int y, int code, int set, int under)
{
    vis_t *g;
    if (g_nvis >= MAXVIS) return;
    g = &g_vis[g_nvis++];
    g->x = (int16_t)x; g->y = (int16_t)y; g->set = (uint8_t)set; g->under = (uint8_t)under; g->code = (uint16_t)code;
}
/* 影・縁取り: 同じ字が 1 点ずれた所（8 方向）にも描かれていて、上の字に隠れていない点が 1 色なら、その字の影 */
typedef struct { uint16_t vi; int8_t dx, dy; uint8_t col; } shadow_t;
#define MAXSH 12000
static shadow_t g_sh[MAXSH];
static int g_nsh;
static uint8_t g_nsh_of[MAXVIS];
static int rec_has(int x, int y, uint32_t v)
{
    int p, k;
    if (x < 0 || y < 0 || x >= SW || y >= SH) return 0;
    p = y * SW + x;
    for (k = 0; k < NREC; k++) if (g_rec[p][k] == v) return 1;
    return 0;
}
static void claim_at(int x, int y, const uint8_t *bm, int rows, uint8_t val, int only_free)
{
    int r, c;
    for (r = 0; r < rows; r++)
        for (c = 0; c < 7; c++)
            if ((bm[r] & (0x80 >> c)) && x + c >= 0 && y + r >= 0 && x + c < SW && y + r < SH &&
                (!only_free || !g_claim[y + r][x + c])) g_claim[y + r][x + c] = val;
}
static void erase_at(uint32_t *o, uint32_t pitch4, int x, int y, const uint8_t *bm, int rows)
{
    int r, c;
    for (r = 0; r < rows; r++)
        for (c = 0; c < 7; c++)
            if ((bm[r] & (0x80 >> c)) && x + c >= 0 && y + r >= 0 && x + c < SW && y + r < SH) {
                uint8_t bg;
                if (find_bg(x + c, y + r, &bg)) erase_px(o, pitch4, x + c, y + r, g_lut[bg]);
            }
}
/* 16 ドットの字を出力の (ox, oy) に描く。色は行ごと（rowc は拡大前の行の色、NULL なら col 1 色） */
static void draw16(uint32_t *o, uint32_t pitch4, int ox, int oy, const uint16_t *h, int hw, int offy, int rows,
                   const uint8_t *rowc, uint8_t col)
{
    int R, X;
    for (R = 0; R < 16; R++) {
        int yy = oy + R, gr = (offy + R) / 2;
        uint32_t cv, *line;
        int n;
        if (yy < 0) continue;
        if (yy >= 2 * SH) break;
        if (!h[R]) continue;
        if (gr >= rows) gr = rows - 1;
        cv = g_lut[rowc ? rowc[gr] : col];
        line = o + g_row[yy] * pitch4;
        for (n = g_row[yy + 1] - g_row[yy]; n > 0; n--, line += pitch4)
            for (X = 0; X < hw; X++)
                if ((h[R] & (0x8000 >> X)) && ox + X >= 0 && ox + X < 2 * SW) line[ox + X] = cv;
    }
}
static void row_colours(int x, int y, const uint8_t *bm, int rows, uint8_t *rowc)
{
    int r, c, d, have[12] = {0};
    for (r = 0; r < rows; r++)
        for (c = 0; c < 7; c++)
            if ((bm[r] & (0x80 >> c)) && y + r < SH && x + c < SW) { rowc[r] = g_F[y + r][x + c]; have[r] = 1; break; }
    for (r = 0; r < rows; r++) {
        if (have[r]) continue;
        rowc[r] = 0;
        for (d = 1; d < rows; d++) {
            if (r - d >= 0 && have[r - d]) { rowc[r] = rowc[r - d]; break; }
            if (r + d < rows && have[r + d]) { rowc[r] = rowc[r + d]; break; }
        }
    }
}
/* 16 ドットの字が枠からはみ出るか: 字の点が、元の字の場所の地の色（bg に挙げた色）でも字の点でもない点に重なれば、はみ出る */
static int overflows(int x, int y, const uint16_t *h, int hw, int offy, const uint8_t *bg, int nbg)
{
    int R, X, k;
    for (R = 0; R < 16; R++) {
        int gy = y + (offy + R) / 2;
        if (!h[R]) continue;
        if (gy < 0 || gy >= SH) return 1;
        for (X = 0; X < hw; X++) {
            int gx = x + X / 2;
            uint8_t v;
            if (!(h[R] & (0x8000 >> X))) continue;
            if (gx < 0 || gx >= SW) return 1;
            if (g_claim[gy][gx]) continue;
            v = g_F[gy][gx];
            for (k = 0; k < nbg; k++) if (bg[k] == v) break;
            if (k == nbg) return 1;
        }
    }
    return 0;
}
/* 元の字（低い解像度）の点のある範囲の、字の点でない点の色（地の色） */
static int bg_colours(int x, int y, const uint8_t *bm, int rows, int cols, uint8_t *bg)
{
    int r, c, r0 = 99, r1 = -1, c0 = 99, c1 = -1, n = 0, k;
    for (r = 0; r < rows; r++)
        for (c = 0; c < cols; c++)
            if (bm[r] & (0x80 >> c)) { if (r < r0) r0 = r; if (r > r1) r1 = r; if (c < c0) c0 = c; if (c > c1) c1 = c; }
    for (r = r0; r <= r1; r++)
        for (c = c0; c <= c1; c++) {
            int X = x + c, Y = y + r;
            if (X < 0 || Y < 0 || X >= SW || Y >= SH || g_claim[Y][X]) continue;
            for (k = 0; k < n; k++) if (bg[k] == g_F[Y][X]) break;
            if (k == n && n < 8) bg[n++] = g_F[Y][X];
        }
    if (!n && r1 >= 0 && find_bg(x + c0, y + r0, &bg[0])) n = 1;
    return n;
}
/* 字の大きさ: 上下 8 点より近くに別の字の行があれば（行の間が狭い）14 / 12 ドット（横は真ん中に）。
 * 16 ドットで枠からはみ出るなら 14 ドット（縦横とも 1 点内側） */
static uint16_t g_vmap[SH][SW];
static uint8_t g_vsize[MAXVIS], g_voff[MAXVIS], g_hoff[MAXVIS];
static void pick_sizes(void)
{
    int i, dx, dy;
    for (i = 0; i < g_nvis; i++) g_vmap[g_vis[i].y][g_vis[i].x] = (uint16_t)(i + 1);
    for (i = 0; i < g_nvis; i++) {
        const vis_t *g = &g_vis[i];
        int d = 8;
        for (dy = 1; dy < d; dy++)
            for (dx = -6; dx <= 6; dx++) {
                int x = g->x + dx;
                if (x < 0 || x >= SW) continue;
                if ((g->y + dy < SH && g_vmap[g->y + dy][x]) || (g->y - dy >= 0 && g_vmap[g->y - dy][x])) { d = dy; break; }
            }
        g_vsize[i] = (uint8_t)(d >= 8 ? 16 : d == 7 ? 14 : 12);
        g_voff[i] = 0;
        g_hoff[i] = (uint8_t)((16 - g_vsize[i]) / 2);
        if (g_vsize[i] == 16 && g_g16[g->code] && g_g14[g->code]) {
            uint8_t bg[8];
            int nbg = bg_colours(g->x, g->y, glyph_bm(g->code, g->set), g->set ? 12 : 8, 7, bg);
            if (overflows(g->x, g->y, g_g16[g->code], 16, g->set ? 4 : 0, bg, nbg)) { g_vsize[i] = 14; g_voff[i] = g_hoff[i] = 1; }
        }
    }
    for (i = 0; i < g_nvis; i++) g_vmap[g_vis[i].y][g_vis[i].x] = 0;
}
static const uint16_t *glyph_hi(int i)
{
    int code = g_vis[i].code;
    const uint16_t *const *tab = g_vsize[i] == 16 ? g_g16 : g_vsize[i] == 14 ? g_g14 : g_g12;
    if (tab[code]) return tab[code];
    if (tab[0xc0a0]) return tab[0xc0a0];
    return g_g16[code] ? g_g16[code] : g_g16[0xc0a0];
}
/* 画像の字も、16 ドットで枠からはみ出るなら 14 ドット */
static void img_sizes(void)
{
    int i, r, c, k;
    for (i = 0; i < g_nif; i++) {
        const itype_t *t = &g_it[g_if[i].t];
        uint8_t bm[12], bg[8];
        int nbg;
        g_isize[i] = 16;
        if (t->hw != 16) continue;
        for (r = 0; r < 12; r++) {
            bm[r] = 0;
            if (r < t->gh) for (c = 0; c < t->cw && c < 8; c++) if (t->gm[r] & (1 << c)) bm[r] |= (uint8_t)(0x80 >> c);
        }
        nbg = bg_colours(g_if[i].x, g_if[i].y, bm, t->gh, t->cw, bg);
        for (r = 0; r < t->gh; r++)
            if (t->bg[r] < 256 && nbg < 8) {
                for (k = 0; k < nbg; k++) if (bg[k] == t->bg[r]) break;
                if (k == nbg) bg[nbg++] = (uint8_t)t->bg[r];
            }
        if (overflows(g_if[i].x, g_if[i].y, g_ichr + 16 * t->hi, 16, t->offy, bg, nbg)) g_isize[i] = 14;
    }
}
/* 同じ行に並んだ字（y が同じで 9 点以内に続く）は、1 字でもはみ出れば全部 14 ドットにする */
static int g_sortkey[MAXIF > MAXVIS ? MAXIF : MAXVIS];
static int __cdecl cmp_pos(const void *a, const void *b) { return g_sortkey[*(const int*)a] - g_sortkey[*(const int*)b]; }
static void unify_runs(int n, const int16_t *xs, const int16_t *ys, int stride, uint8_t *size, int (*may)(int))
{
    static int idx[MAXIF > MAXVIS ? MAXIF : MAXVIS];
    int i, j, k;
    for (i = 0; i < n; i++) {
        idx[i] = i;
        g_sortkey[i] = *(const int16_t*)((const uint8_t*)ys + i * stride) * SW + *(const int16_t*)((const uint8_t*)xs + i * stride);
    }
    qsort(idx, n, sizeof(int), cmp_pos);
    for (i = 0; i < n; i = j) {
        int any = 0;
        for (j = i + 1; j < n; j++) {
            int a = idx[j - 1], b = idx[j];
            if (g_sortkey[b] / SW != g_sortkey[a] / SW || g_sortkey[b] - g_sortkey[a] > 9) break;
        }
        for (k = i; k < j; k++) if (size[idx[k]] == 14 && may(idx[k])) any = 1;
        if (any) for (k = i; k < j; k++) if (size[idx[k]] == 16) size[idx[k]] = 15;    /* 15 = 行のために 14 にする印 */
    }
}
static int may_text(int i) { return g_voff[i] == 1; }
static int may_img(int i) { (void)i; return 1; }
static void hires_frame(uint32_t *o, uint32_t pitch4)
{
    int i, k, x, y;
    memcpy(g_F, (const void*)(uintptr_t)g_b->srccache, sizeof g_F);
    g_lut = (const uint32_t*)(uintptr_t)g_b->lut;
    g_nvis = 0;
    /* そのままの形で見つかる字 */
    for (i = 0; i < g_nact; i++) {
        int p = g_act[i];
        x = p % SW; y = p / SW;
        for (k = 0; k < NREC && (g_rec[p][k] & 0x20000u); k++) {
            int code = g_rec[p][k] & 0xffff, set = (g_rec[p][k] >> 16) & 1;
            if (test_glyph(x, y, glyph_bm(code, set), set ? 12 : 8, 0)) { add_vis(x, y, code, set, 0); break; }
        }
    }
    for (i = 0; i < g_nvis; i++) claim_glyph(&g_vis[i], 1);
    /* 影・縁取り */
    g_nsh = 0;
    for (i = 0; i < g_nvis; i++) {
        const vis_t *g = &g_vis[i];
        const uint8_t *bm = glyph_bm(g->code, g->set);
        uint32_t v = (uint32_t)g->code | ((uint32_t)g->set << 16) | 0x20000u;
        int rows = g->set ? 12 : 8, dx, dy, r, c, cnt = 0, mainc = -1;
        for (r = 0; r < rows && mainc < 0; r++)
            for (c = 0; c < 7; c++)
                if ((bm[r] & (0x80 >> c)) && g->y + r < SH && g->x + c < SW) { mainc = g_F[g->y + r][g->x + c]; break; }
        for (dy = -1; dy <= 1; dy++)
            for (dx = -1; dx <= 1; dx++) {
                int s = -1, ok = 1, n = 0;
                if ((!dx && !dy) || !rec_has(g->x + dx, g->y + dy, v) || g_nsh >= MAXSH) continue;
                for (r = 0; r < rows && ok; r++)
                    for (c = 0; c < 7; c++) {
                        int X = g->x + c + dx, Y = g->y + r + dy;
                        if (!(bm[r] & (0x80 >> c)) || X < 0 || Y < 0 || X >= SW || Y >= SH) continue;
                        if (g_claim[Y][X] == 1) continue;
                        if (s < 0) s = g_F[Y][X];
                        else if (g_F[Y][X] != s) { ok = 0; break; }
                        n++;
                    }
                if (!ok || n < 2 || s == mainc) continue;
                g_sh[g_nsh].vi = (uint16_t)i; g_sh[g_nsh].dx = (int8_t)dx; g_sh[g_nsh].dy = (int8_t)dy; g_sh[g_nsh].col = (uint8_t)s;
                g_nsh++; cnt++;
            }
        g_nsh_of[i] = (uint8_t)cnt;
    }
    for (i = 0; i < g_nsh; i++) {
        const vis_t *g = &g_vis[g_sh[i].vi];
        claim_at(g->x + g_sh[i].dx, g->y + g_sh[i].dy, glyph_bm(g->code, g->set), g->set ? 12 : 8, 2, 1);
    }
    img_scan();
    img_claim(3);
    pick_sizes();
    img_sizes();
    unify_runs(g_nvis, &g_vis[0].x, &g_vis[0].y, sizeof(vis_t), g_vsize, may_text);
    for (i = 0; i < g_nvis; i++)
        if (g_vsize[i] == 15 && g_g14[g_vis[i].code]) { g_vsize[i] = 14; g_voff[i] = g_hoff[i] = 1; }
        else if (g_vsize[i] == 15) g_vsize[i] = 16;
    unify_runs(g_nif, &g_if[0].x, &g_if[0].y, sizeof(ifound_t), g_isize, may_img);
    for (i = 0; i < g_nif; i++)
        if (g_isize[i] == 15) g_isize[i] = g_it[g_if[i].t].hw == 16 ? 14 : 16;
    /* 字の色（行ごと。画面の字の点の色） */
    for (i = 0; i < g_nif; i++) {
        const itype_t *t = &g_it[g_if[i].t];
        int r, c, d, have[12] = {0};
        for (r = 0; r < t->gh; r++)
            for (c = 0; c < t->cw; c++)
                if ((t->gm[r] & (1 << c)) && g_if[i].y + r < SH && g_if[i].x + c < SW) {
                    g_irowc[i][r] = g_F[g_if[i].y + r][g_if[i].x + c]; have[r] = 1; break;
                }
        for (r = 0; r < t->gh; r++) {
            if (have[r]) continue;
            g_irowc[i][r] = 0;
            for (d = 1; d < t->gh; d++) {
                if (r - d >= 0 && have[r - d]) { g_irowc[i][r] = g_irowc[i][r - d]; break; }
                if (r + d < t->gh && have[r + d]) { g_irowc[i][r] = g_irowc[i][r + d]; break; }
            }
        }
    }
    for (i = 0; i < g_nvis; i++)
        row_colours(g_vis[i].x, g_vis[i].y, glyph_bm(g_vis[i].code, g_vis[i].set), g_vis[i].set ? 12 : 8, g_rowc[i]);
    /* 8 ドットの字を地の色で消す */
    for (i = 0; i < g_nif; i++) {
        const itype_t *t = &g_it[g_if[i].t];
        int r, c;
        for (r = 0; r < t->gh; r++)
            for (c = 0; c < t->cw; c++)
                if ((t->gm[r] & (1 << c)) && g_if[i].y + r < SH && g_if[i].x + c < SW) {
                    uint8_t bg;
                    if (t->bg[r] < 256) erase_px(o, pitch4, g_if[i].x + c, g_if[i].y + r, g_lut[t->bg[r]]);
                    else if (find_bg(g_if[i].x + c, g_if[i].y + r, &bg)) erase_px(o, pitch4, g_if[i].x + c, g_if[i].y + r, g_lut[bg]);
                }
    }
    for (i = 0; i < g_nvis; i++)
        erase_at(o, pitch4, g_vis[i].x, g_vis[i].y, glyph_bm(g_vis[i].code, g_vis[i].set), g_vis[i].set ? 12 : 8);
    for (i = 0; i < g_nsh; i++) {
        const vis_t *g = &g_vis[g_sh[i].vi];
        erase_at(o, pitch4, g->x + g_sh[i].dx, g->y + g_sh[i].dy, glyph_bm(g->code, g->set), g->set ? 12 : 8);
    }
    /* 16 ドットの字を描く（画像の字、影、字の順）。縁取り（影が 3 つ以上）は 1 点、影は 2 点ずらす */
    for (i = 0; i < g_nif; i++) {
        const itype_t *t = &g_it[g_if[i].t];
        if (g_isize[i] == 14)
            draw16(o, pitch4, 2 * g_if[i].x + 1, 2 * g_if[i].y + t->offy + 1, g_ichr14 + 16 * t->hi, t->hw, t->offy, t->gh, g_irowc[i], 0);
        else
            draw16(o, pitch4, 2 * g_if[i].x, 2 * g_if[i].y + t->offy, g_ichr + 16 * t->hi, t->hw, t->offy, t->gh, g_irowc[i], 0);
    }
    for (i = 0; i < g_nsh; i++) {
        const vis_t *g = &g_vis[g_sh[i].vi];
        const uint16_t *h = glyph_hi(g_sh[i].vi);
        int sc = g_nsh_of[g_sh[i].vi] >= 3 ? 1 : 2, offy = g->set ? 4 : 0;
        int vi = g_sh[i].vi;
        if (h) draw16(o, pitch4, 2 * g->x + g_hoff[vi] + g_sh[i].dx * sc, 2 * g->y + offy + g_voff[vi] + g_sh[i].dy * sc, h, 16, offy, g->set ? 12 : 8, NULL, g_sh[i].col);
    }
    for (i = 0; i < g_nvis; i++) {
        const vis_t *g = &g_vis[i];
        const uint16_t *h = glyph_hi(i);
        int offy = g->set ? 4 : 0;
        if (h) draw16(o, pitch4, 2 * g->x + g_hoff[i], 2 * g->y + offy + g_voff[i], h, 16, offy, g->set ? 12 : 8, g_rowc[i], 0);
    }
    for (i = 0; i < g_nsh; i++) {
        const vis_t *g = &g_vis[g_sh[i].vi];
        claim_at(g->x + g_sh[i].dx, g->y + g_sh[i].dy, glyph_bm(g->code, g->set), g->set ? 12 : 8, 0, 0);
    }
    for (i = 0; i < g_nvis; i++) claim_glyph(&g_vis[i], 0);
    img_claim(0);
}
static uint32_t __cdecl my_gstart(uint8_t **pix, uint32_t *pitch)
{
    uint32_t r = real_gstart(pix, pitch);
    if (r & 0xff) { g_fbuf = *pix; g_fpitch = *pitch; } else g_fbuf = NULL;
    return r;
}
static void __cdecl my_gend(const uint16_t *changed)
{
    uint32_t C = g_b->clrcache;
    if (changed && g_fbuf && changed[0] == 0 && g_fpitch >= 2 * SW * 4 && !(g_fpitch & 3) &&
        *(const uint32_t*)(uintptr_t)(C - 0xc) == 0 && *(const uint32_t*)(uintptr_t)(C + 0x20) == SW && set_rows(changed[1])
#ifdef MO_TEST
        && !g_nohi
#endif
        )
        hires_frame((uint32_t*)g_fbuf, g_fpitch / 4);
#ifdef MO_TEST
    {
        static int nf;
        if ((nf % 70) == 0 && g_logon && g_lut) {
            char p[MAX_PATH];
            FILE *f;
            wsprintfA(p, "%s/frame.bin", g_dir);
            if ((f = fopen(p, "wb")) != NULL) { fwrite(g_F, 1, sizeof g_F, f); fwrite(g_lut, 4, 256, f); fwrite(&g_nif, 4, 1, f); fwrite(g_if, sizeof(ifound_t), g_nif, f); fwrite(&g_nvis, 4, 1, f); fwrite(g_vis, sizeof(vis_t), g_nvis, f); fclose(f); }
            wsprintfA(p, "%s/out.bin", g_dir);
            if (g_fbuf && g_fpitch >= 2560 && (f = fopen(p, "wb")) != NULL) {
                int yy;
                for (yy = 0; yy < (changed && changed[1] == 480 ? 480 : 400); yy++) fwrite(g_fbuf + yy * g_fpitch, 4, 640, f);
                fclose(f);
            }
        }
        if ((nf++ % 700) == 0) dbg("frame %d: changed %d,%d buf %p pitch %u act %d vis %d img %d\n", nf, changed ? changed[0] : -1, changed ? changed[1] : -1, g_fbuf, g_fpitch, g_nact, g_nvis, g_nif);
    }
#endif
    g_fbuf = NULL;
    *(volatile uint8_t*)(uintptr_t)g_b->clrcache = 1;
    real_gend(changed);
}
/* DOSBox の中の GFX_StartUpdate / GFX_EndUpdate を呼ぶところ（call rel32）を、ここの関数へ向け直す */
static int redirect_calls(uint32_t target, const void *fn)
{
    uint8_t *base = (uint8_t*)GetModuleHandleA(NULL);
    IMAGE_NT_HEADERS *nh = (IMAGE_NT_HEADERS*)(base + ((IMAGE_DOS_HEADER*)base)->e_lfanew);
    IMAGE_SECTION_HEADER *sh = IMAGE_FIRST_SECTION(nh);
    int i, n = 0;
    for (i = 0; i < nh->FileHeader.NumberOfSections; i++, sh++) {
        uint8_t *p = base + sh->VirtualAddress;
        uint32_t len = sh->Misc.VirtualSize, k;
        if (!(sh->Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
        for (k = 0; k + 5 <= len; k++) {
            uint32_t at;
            if (p[k] != 0xe8) continue;
            at = (uint32_t)(uintptr_t)(p + k);
            if (at + 5 + (uint32_t)*(int32_t*)(p + k + 1) == target) {
                DWORD old;
                VirtualProtect(p + k + 1, 4, PAGE_EXECUTE_READWRITE, &old);
                *(int32_t*)(p + k + 1) = (int32_t)((uint32_t)(uintptr_t)fn - (at + 5));
                VirtualProtect(p + k + 1, 4, old, &old);
                n++;
                k += 4;
            }
        }
    }
    return n;
}
static void hires_init(void)
{
    const uint8_t *s = (const uint8_t*)(uintptr_t)g_b->gstart, *e = (const uint8_t*)(uintptr_t)g_b->gend;
    int a, b;
    if (!g_have16) return;
    if (s[0] != 0x83 || s[1] != 0xec || s[2] != 0x1c || e[0] != 0x83 || e[1] != 0xec || e[2] != 0x4c) { dbg("hires: prologue mismatch\n"); return; }
    real_gstart = (gstart_t)(uintptr_t)g_b->gstart;
    real_gend = (gend_t)(uintptr_t)g_b->gend;
    a = redirect_calls(g_b->gstart, (const void*)my_gstart);
    b = redirect_calls(g_b->gend, (const void*)my_gend);
    dbg("hires: %d start / %d end calls redirected\n", a, b);
    g_hires = a > 0 && b > 0;
    if (g_hires && g_imgsec) img_load(g_imgsec);
}
