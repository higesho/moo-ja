/*
 * Master of Orion 日本語化パッチ（実行時部分）
 * DOSBox に winmm.dll の代理として読み込まれる。ゲームのファイルは書き換えない。
 * DOSBox がファイルを開くとき（fopen）に、次のファイルは手を入れたコピー（%LOCALAPPDATA%\MOO1_JP）を渡す:
 *  - ORION.EXE / STARMAP.EXE（Borland C++ の実モードの EXE。同じ文字描画ライブラリを持つ）
 *      データ領域の英語の文字列を、同じ場所に日本語（独自の符号）で書き込む
 *      1 字描画（3 種）・文字列の幅・折り返しの入口に DOSBox のコールバック（FE 38 nn 00）を置く
 *  - *.LBX: 文章の入った項目を書き換える。FONTS.LBX は字体の項目の後ろに日本語の字形を置く場所を足す
 * 日本語の字は、字体の予備の字（0x7D）の字形と幅をその都度書き換えて、ゲームの描画処理に描かせる
 * （VGA の 4 面の書き分け・影・色の段階はゲームの処理のまま）。
 * 符号: 1 バイト（0xA0-0xBF、よく使う 32 字）、2 バイト（1 バイト目 0xC0-0xFF、2 バイト目 0xA0-0xFF）。
 * 0x80-0x9F は使わない（ゲームの文の差し込み記号）。0x1F は折り返してよい所の印（幅 0）。
 */
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <ctype.h>
#include "resource.h"

void proxy_init(void);
#ifdef MO_TEST
void testio_init(void);
#endif

static char g_dir[MAX_PATH];
#ifndef MO_TEST
/* 配布版: ログは書かない（ログ・画面の撮影・入力の差し込みなどの試験用の仕組みは、build.bat test の試験版にだけ入る） */
#define dbg(...) ((void)0)
#else
static FILE *g_log;
static int g_logon;
static void dbg(const char *fmt, ...)
{
    va_list ap;
    if (!g_logon) return;
    if (!g_log) {
        char p[MAX_PATH];
        wsprintfA(p, "%s\\log.txt", g_dir);
        g_log = fopen(p, "a");
        if (!g_log) return;
    }
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fflush(g_log);
}
#endif

/* ------------------------------------------------ DOSBox の中身（版ごとの番地） */
typedef struct { uint32_t s1, s2, s3, cb, ill, regs, segphys, tlb; const char *name; uint32_t gstart, gend, clrcache, srccache, lut; } dbx_build;
static const dbx_build BUILDS[] = {
    /* Master of Orion（Steam / GOG）付属の DOSBox 0.74 */
    {0x416086u, 0x418d2fu, 0x4344fcu, 0x74b440u, 0x416050u, 0x74b1c0u, 0x74b100u, 0x74b6b0u, "0.74 (MOO)", 0x516f60u, 0x517430u, 0x1ee1c74u, 0x1eebef0u, 0x1ee20a8u},
    /* DOSBox 0.74-3 */
    {0x415e66u, 0x41897fu, 0x4351ccu, 0x74d460u, 0x415e40u, 0x74d1e0u, 0x74d110u, 0x74d6d0u, "0.74-3", 0x518790u, 0x518c40u, 0x1ee36b4u, 0x1eed980u, 0x1ee3ae8u},
    /* GOG DOSBox 0.74-2.1 */
    {0x415e56u, 0x41896fu, 0x4351bcu, 0x75b460u, 0x415e30u, 0x75b1e0u, 0x75b110u, 0x75b6d0u, "0.74-2.1", 0x51fee0u, 0x520390u, 0x1ef16c4u, 0x1efb9a0u, 0x1ef1af8u},
    /* SVN 版 */
    {0x416a26u, 0x41965fu, 0x431da2u, 0x788460u, 0x416a00u, 0x7881e0u, 0x788110u, 0x7886d0u, "SVN", 0x525450u, 0x525920u, 0x1e1fe04u, 0x1e2a190u, 0x1e2023cu},
};
static const dbx_build *g_b;
#define A_CB_HANDLERS (g_b->cb)
#define A_CB_ILLEGAL (g_b->ill)
#define A_REGS (g_b->regs)
#define A_SEGPHYS (g_b->segphys)
#define A_TLB_READ (g_b->tlb)
#define A_TLB_WRITE (g_b->tlb + 0x400000u)
#define A_TLB_RH (g_b->tlb + 0x800000u)
#define A_TLB_WH (g_b->tlb + 0xc00000u)
typedef uint32_t (__cdecl *ph_rb)(void *self, uint32_t a);
typedef void (__cdecl *ph_wb)(void *self, uint32_t a, uint32_t v);
static int verify_dosbox(void)
{
    HMODULE h = GetModuleHandleA(NULL);
    int i;
    if ((uintptr_t)h != 0x400000) return 0;
    for (i = 0; i < (int)(sizeof BUILDS / sizeof BUILDS[0]); i++) {
        const dbx_build *b = &BUILDS[i];
        uint8_t s1[11] = {0x81, 0x3c, 0x85}, s2[7] = {0x8b, 0x04, 0x95}, s3[6] = {0x66, 0xa3};
        MEMORY_BASIC_INFORMATION mi;
        if (!VirtualQuery((void*)(uintptr_t)b->s3, &mi, sizeof mi) || mi.State != MEM_COMMIT) continue;
        memcpy(s1 + 3, &b->cb, 4); memcpy(s1 + 7, &b->ill, 4);
        memcpy(s2 + 3, &b->tlb, 4);
        memcpy(s3 + 2, &b->regs, 4);
        if (memcmp((void*)(uintptr_t)b->s1, s1, 11) || memcmp((void*)(uintptr_t)b->s2, s2, 7) ||
            memcmp((void*)(uintptr_t)b->s3, s3, 6)) continue;
        g_b = b;
        return 1;
    }
    return 0;
}
static __inline uint8_t rb(uint32_t a)
{
    uint8_t *p = ((uint8_t**)A_TLB_READ)[a >> 12];
    void *h;
    if (p) return p[a];
    h = ((void**)A_TLB_RH)[a >> 12];
    return (uint8_t)((ph_rb)((*(void***)h)[2]))(h, a);
}
static __inline void wb(uint32_t a, uint8_t v)
{
    uint8_t *p = ((uint8_t**)A_TLB_WRITE)[a >> 12];
    void *h;
    if (p) { p[a] = v; return; }
    h = ((void**)A_TLB_WH)[a >> 12];
    ((ph_wb)((*(void***)h)[5]))(h, a, v);
}
static __inline uint16_t rw(uint32_t a) { return (uint16_t)(rb(a) | (rb(a + 1) << 8)); }
static __inline void ww(uint32_t a, uint16_t v) { wb(a, (uint8_t)v); wb(a + 1, (uint8_t)(v >> 8)); }
#define REG32(i) (((uint32_t*)A_REGS)[i])
#define R_AX ((uint16_t)REG32(0))
#define R_BX ((uint16_t)REG32(3))
#define R_SP ((uint16_t)REG32(4))
#define R_BP ((uint16_t)REG32(5))
#define R_SI ((uint16_t)REG32(6))
#define R_DI ((uint16_t)REG32(7))
#define R_IP ((uint16_t)REG32(8))
#define SET16(i, v) (*(uint16_t*)&REG32(i) = (uint16_t)(v))
#define PHYS_CS (((uint32_t*)A_SEGPHYS)[1])
#define PHYS_SS (((uint32_t*)A_SEGPHYS)[2])
#define PHYS_DS (((uint32_t*)A_SEGPHYS)[3])
static void push16(uint16_t v) { SET16(4, R_SP - 2); ww(PHYS_SS + R_SP, v); }

/* ------------------------------------------------------- パッチデータ
 * 'MOJ1', u32 節の数, 節 {u8 種類, u32 長さ, 中身}
 *  'G' 字形: u32 件数, {u16 符号（0x00XX = 1 バイト, LLTT = 2 バイト）, u8 禁則, u8 0, u8 美咲[8], u8 k8x12[12]}
 *  'H' 字体の高さごとの描き方: 16 件 {u8 字形の組（0 美咲 1 k8x12）, i8 上下のずらし, u8 幅, u8 0, u8 行ごとの色の番号[16]}
 *  'P' u32 字形を置く位置（FONTS.LBX の 0 番の中の位置）
 *  'X' ファイルの書き換え: 名前[16], u32 種類（0 ふつう, 1 LBX）, u32 元の大きさ, u32 元の CRC, u32 件数,
 *      {u8 操作（0 書く, 1 後ろに足す, 2 項目を置き換える）, u8 0, u16 項目, u32 位置, u32 長さ, 中身[長さ（操作 1 は無し）]}
 */
static const uint8_t *g_blob;
static uint32_t g_blob_len, g_blob_crc;
static int g_cb_base = 0x70;
static int g_enabled;
typedef struct { uint8_t set; int8_t dy; uint8_t w, pad; uint8_t rowcol[16]; } hfont;
static const hfont *g_hf;
static uint32_t g_slot_off = 0x2e60;
static const uint8_t *g_gm[65536 >> 0];     /* 符号 → 美咲の字形 */
static const uint8_t *g_gk[65536 >> 0];     /* 符号 → k8x12 の字形 */
static const uint16_t *g_g16[65536];         /* 符号 → 16 ドットの字形（東雲 16） */
static const uint16_t *g_g14[65536], *g_g12[65536];   /* 行の間が狭いとき（東雲 14 / 12） */
static int g_have16;
static const uint8_t *g_imgsec;
#define MAXFILES 48
static const uint8_t *g_files[MAXFILES];
static int g_nfiles;
#define IS_1B(c) ((c) >= 0xa0 && (c) <= 0xbf)
#define IS_LEAD(c) ((c) >= 0xc0)
#define IS_TRAIL(c) ((c) >= 0xa0)
#define SLOT 0x7d
static uint32_t crc32(const uint8_t *p, uint32_t n)
{
    uint32_t c = 0xffffffffu, k;
    while (n--) { c ^= *p++; for (k = 0; k < 8; k++) c = (c >> 1) ^ (0xedb88320u & (0u - (c & 1))); }
    return ~c;
}
static int load_blob(HMODULE self)
{
    HRSRC r = FindResourceA(self, MAKEINTRESOURCEA(IDR_PATCH), (LPCSTR)RT_RCDATA);
    const uint8_t *p, *end;
    uint32_t ns, i;
    if (!r) return 0;
    g_blob = (const uint8_t*)LockResource(LoadResource(self, r));
    g_blob_len = SizeofResource(self, r);
    if (!g_blob || g_blob_len < 8 || memcmp(g_blob, "MOJ1", 4)) return 0;
    g_blob_crc = crc32(g_blob, g_blob_len) ^ 0x1u;    /* 末尾の数 = DLL のコードの版 */
    ns = *(const uint32_t*)(g_blob + 4);
    p = g_blob + 8; end = g_blob + g_blob_len;
    for (i = 0; i < ns && p + 5 <= end; i++) {
        uint8_t t = p[0];
        uint32_t len = *(const uint32_t*)(p + 1), k;
        const uint8_t *d = p + 5;
        if (t == 'G') {
            uint32_t n = *(const uint32_t*)d;
            const uint8_t *q = d + 4;
            for (k = 0; k < n; k++, q += 24) {
                uint16_t c = *(const uint16_t*)q;
                g_gm[c] = q + 4; g_gk[c] = q + 12;
            }
        } else if (t == 'H') g_hf = (const hfont*)d;
        else if (t == 'P') g_slot_off = *(const uint32_t*)d;
        else if (t == 'K') {
            uint32_t n = *(const uint32_t*)d;
            const uint8_t *q = d + 4;
            for (k = 0; k < n; k++, q += 34) g_g16[*(const uint16_t*)q] = (const uint16_t*)(q + 2);
            g_have16 = n > 0;
        }
        else if (t == 'L' || t == 'M') {
            uint32_t n = *(const uint32_t*)d;
            const uint8_t *q = d + 4;
            const uint16_t **tab = t == 'L' ? g_g14 : g_g12;
            for (k = 0; k < n; k++, q += 34) tab[*(const uint16_t*)q] = (const uint16_t*)(q + 2);
        } else if (t == 'I') g_imgsec = d;
        else if (t == 'X' && g_nfiles < MAXFILES) g_files[g_nfiles++] = d;
        p = d + len;
    }
    return g_hf != NULL && g_nfiles > 0;
}

/* ------------------------------------------------------------ 日本語の字 */
static uint8_t g_lead;
/* c を読んで、日本語の字なら符号を返す（1 バイト目は -1、ふつうの字は 0） */
static int jp_code(uint8_t c)
{
    if (g_lead && IS_TRAIL(c)) { int code = (g_lead << 8) | c; g_lead = 0; return code; }
    g_lead = 0;
    if (IS_LEAD(c)) { g_lead = c; return -1; }
    if (IS_1B(c)) return c;
    return 0;
}
static const hfont *font_hf(uint32_t fb)
{
    uint16_t h = rw(fb + 0x10);
    return &g_hf[h & 15];
}
/* 予備の字（0x7D）の字形・幅を、符号 code の字に書き換える。fb = 字体の先頭（実番地） */
static void put_slot(uint32_t fb, int code, const hfont *hf)
{
    const uint8_t *g = hf->set ? g_gk[code] : g_gm[code];
    uint32_t a = fb + g_slot_off;
    int rows = hf->set ? 12 : 8, x, y;
    uint8_t buf[256];
    int n = 0;
    if (!g) g = hf->set ? g_gk[0xc0a0] : g_gm[0xc0a0];       /* 無い字は「□」（符号表の先頭） */
    if (!g) return;
    for (x = 0; x < hf->w && x < 8; x++) {
        int skip = 0;
        y = 0;
        while (y < rows) {
            if (!(g[y] & (0x80 >> x))) { skip++; y++; continue; }
            if (skip) { buf[n++] = (uint8_t)(0x80 | skip); skip = 0; }
            {
                int col = hf->rowcol[y & 15], run = 0;
                while (y < rows && (g[y] & (0x80 >> x)) && hf->rowcol[y & 15] == col && run < 7) { run++; y++; }
                buf[n++] = (uint8_t)((run << 4) | (col & 15));
            }
        }
        buf[n++] = 0x80;
    }
    for (x = 0; x < n; x++) wb(a + x, buf[x]);
    wb(fb + 0x4a + (SLOT - 0x20), hf->w);
    ww(fb + 0xaa + (SLOT - 0x20) * 2, (uint16_t)g_slot_off);
}

#include "hires.inc"

/* ------------------------------------------------------------ コールバック
 * 1 字描画の入口（push bp / mov bp,sp / sub sp,n の代わり。[bp+6] x, [bp+8] y, [bp+0Ah] 字）。
 * 字体の段の変数の番地は、関数の中の mov ax,[字体] の命令（入口 + fvo）から読む */
static void plot_common(int subn, int fvo)
{
    uint32_t ss = PHYS_SS;
    uint16_t fn = (uint16_t)(R_IP - 4), bp;
    uint8_t c;
    int code;
    push16(R_BP);
    SET16(5, R_SP);
    SET16(4, R_SP - subn);
    bp = R_BP;
    c = rb(ss + bp + 0xa);
    code = jp_code(c);
    if (code < 0) { ww(ss + bp + 0xa, 0); return; }      /* 1 バイト目: 描かず、進めない */
    if (code > 0) {
        uint16_t fvar = rw(PHYS_CS + fn + fvo);
        uint32_t fb = (uint32_t)rw(PHYS_DS + fvar) << 4;
        const hfont *hf = font_hf(fb);
        put_slot(fb, code, hf);
        ww(ss + bp + 0xa, SLOT);
        ww(ss + bp + 8, (uint16_t)(rw(ss + bp + 8) + hf->dy));
        if (subn == 2) rec_add((int16_t)rw(ss + bp + 6), (int16_t)rw(ss + bp + 8), code, hf->set);
#ifdef MO_TEST
        else dbg("plotbuf %04x x%d y%d seg %04x w%d h%d\n", code, (int16_t)rw(ss + bp + 6), (int16_t)rw(ss + bp + 8), rw(ss + bp + 0xc), rw(((uint32_t)rw(ss + bp + 0xc) << 4)), rw(((uint32_t)rw(ss + bp + 0xc) << 4) + 2));
#endif
    } else if (c == SLOT && g_pend && subn == 2) {
        rec_add((int16_t)rw(ss + bp + 6), (int16_t)rw(ss + bp + 8), g_pend & 0xffff, (g_pend >> 16) & 1);
        g_pend = 0;
    }
}
static uint32_t __cdecl cb_plot(void) { plot_common(2, 0x32); return 0; }
static uint32_t __cdecl cb_plotbuf(void) { plot_common(6, 0x4a); return 0; }
/* 範囲を切って描く版（中で plot が呼ばれるときは字が 0x7D になっているので、上下のずらしはここでする） */
static uint32_t __cdecl cb_plotlim(void)
{
    uint32_t ss = PHYS_SS;
    uint16_t fn = (uint16_t)(R_IP - 4), bp;
    uint8_t c;
    int code;
    push16(R_BP);
    SET16(5, R_SP);
    SET16(4, R_SP - 0x10);
    bp = R_BP;
    c = rb(ss + bp + 0xa);
    code = jp_code(c);
    if (code < 0) { ww(ss + bp + 0xa, 0); return 0; }
    if (code > 0) {
        uint16_t fvar = rw(PHYS_CS + fn + 0x29 + 1);
        uint32_t fb = (uint32_t)rw(PHYS_DS + fvar) << 4;
        const hfont *hf = font_hf(fb);
        put_slot(fb, code, hf);
        ww(ss + bp + 0xa, SLOT);
        ww(ss + bp + 8, (uint16_t)(rw(ss + bp + 8) + hf->dy));
        g_pend = (uint32_t)code | ((uint32_t)hf->set << 16) | 0x20000u;
    }
    return 0;
}

/* 文字列の幅（関数の入口。far call の直後で [sp+4] = 文字列（DS の中）。答えを ax に入れて関数の retf（入口 + 54h）へ） */
static uint32_t __cdecl cb_width(void)
{
    uint16_t fn = (uint16_t)(R_IP - 4);
    uint32_t ds = PHYS_DS, s = ds + rw(PHYS_SS + (uint16_t)(R_SP + 4));
    uint16_t fvar = rw(PHYS_CS + fn + 0xb);
    uint32_t fb = (uint32_t)rw(ds + fvar) << 4;
    int gap = rw(fb + 0x48), w = 0, i, jw = font_hf(fb)->w;
    uint8_t lead = 0;
    for (i = 0; i < 4096; i++) {
        uint8_t c = rb(s + i);
        if (lead) { lead = 0; if (IS_TRAIL(c)) { w += jw + gap; continue; } }
        if (c >= 0x20 && c < 0x7e) { w += rb(fb + 0x4a + c - 0x20) + gap; continue; }
        if (IS_LEAD(c)) { lead = 1; continue; }
        if (IS_1B(c)) { w += jw + gap; continue; }
        if (c == 0 || c == 0x0d || c == 0x14 || c == 0x15 || c == 0x19 || c == 0x1d) break;
    }
    SET16(0, w - gap);
    SET16(8, fn + 0x54);
    return 0;
}

/* 折り返し（文字を 1 つ読んで幅を引くところ。mov bx,[bp+0Ch] / add bx,si の代わり）
 *   [bp+0Ch] 文字列, si 位置, [bp-1Ah] 残りの幅, [bp-14h] 切れる所, [bp-6] 字の間, [bp-22h] 字幅の表（far）
 *   日本語の字: 幅を引いて次の字へ（入口 + 5Eh の inc si）。0x1F: 切れる所にする。ほかは元の処理（入口 + 0Bh）へ */
static uint32_t __cdecl cb_split(void)
{
    uint16_t at = (uint16_t)(R_IP - 4), bp = R_BP, si = R_SI;
    uint32_t ss = PHYS_SS, ds = PHYS_DS;
    uint16_t str = rw(ss + (uint16_t)(bp + 0xc));
    uint8_t c = rb(ds + (uint16_t)(str + si));
    int gap = (int16_t)rw(ss + (uint16_t)(bp - 6));
    if (c == 0x1f) {
        ww(ss + (uint16_t)(bp - 0x14), si);
        SET16(8, at + 0x5e);
        return 0;
    }
    if (IS_LEAD(c) || IS_1B(c)) {
        uint32_t tab = ((uint32_t)rw(ss + (uint16_t)(bp - 0x20)) << 4) + rw(ss + (uint16_t)(bp - 0x22));
        const hfont *hf = font_hf(tab - 0x4a);
        int16_t rest = (int16_t)rw(ss + (uint16_t)(bp - 0x1a));
        if (IS_LEAD(c)) {
            uint8_t t = rb(ds + (uint16_t)(str + si + 1));
            if (IS_TRAIL(t)) SET16(6, si + 1);
        }
        ww(ss + (uint16_t)(bp - 0x1a), (uint16_t)(rest - hf->w - gap));
        SET16(8, at + 0x5e);
        return 0;
    }
    /* 元の処理: mov bx,[bp+0Ch]; add bx,si; mov al,[bx]; cbw; mov [bp-16h],ax → cmp word [bp-16h],20h へ */
    SET16(3, str + si);
    SET16(0, (uint16_t)(int16_t)(int8_t)c);
    ww(ss + (uint16_t)(bp - 0x16), R_AX);
    SET16(8, at + 0xb);
    return 0;
}

static int g_cb_installed;
#define NCB 5
static int install_callbacks(void)
{
    uint32_t *tab = (uint32_t*)A_CB_HANDLERS;
    int b = g_cb_base, i;
    static const void *fn[NCB] = {cb_plot, cb_plotbuf, cb_plotlim, cb_width, cb_split};
    if (g_cb_installed) return 1;
    for (i = 0; i < NCB; i++)
        if (tab[b + i] != A_CB_ILLEGAL) { dbg("callback slot %x busy\n", b + i); return 0; }
    for (i = 0; i < NCB; i++) tab[b + i] = (uint32_t)(uintptr_t)fn[i];
    g_cb_installed = 1;
    dbg("callbacks installed at %x\n", b);
    return 1;
}

/* ------------------------------------------------------------ ファイルを作る */
static uint8_t *read_all(const char *path, uint32_t *len)
{
    FILE *f = fopen(path, "rb");
    uint8_t *b;
    long n;
    if (!f) return NULL;
    fseek(f, 0, SEEK_END); n = ftell(f); fseek(f, 0, SEEK_SET);
    b = (uint8_t*)malloc(n ? n : 1);
    if (fread(b, 1, n, f) != (size_t)n) { fclose(f); free(b); return NULL; }
    fclose(f);
    *len = (uint32_t)n;
    return b;
}
static int write_all(const char *path, const uint8_t *b, uint32_t n)
{
    char tmp[MAX_PATH];
    FILE *f;
    wsprintfA(tmp, "%s.tmp", path);
    f = fopen(tmp, "wb");
    if (!f) return 0;
    if (fwrite(b, 1, n, f) != n) { fclose(f); return 0; }
    fclose(f);
    DeleteFileA(path);
    return MoveFileA(tmp, path);
}
static void fix_callbacks(uint8_t *p, uint32_t len)
{
    uint32_t k;
    for (k = 0; k + 3 < len; k++)
        if (p[k] == 0xfe && p[k + 1] == 0x38 && p[k + 3] == 0 && p[k + 2] >= 0x70 && p[k + 2] < 0x70 + NCB)
            p[k + 2] = (uint8_t)(p[k + 2] - 0x70 + g_cb_base);
}
/* 'X' 節のとおりに作る。元の大きさ・CRC が合わなければ作らない */
static uint8_t *build_file(const uint8_t *x, uint8_t *b, uint32_t n, uint32_t *outn)
{
    uint32_t kind = *(const uint32_t*)(x + 16), size = *(const uint32_t*)(x + 20), crc = *(const uint32_t*)(x + 24);
    uint32_t cnt = *(const uint32_t*)(x + 28), i;
    const uint8_t *p = x + 32;
    if (size != n || crc32(b, n) != crc) { dbg("%s: size/crc mismatch\n", (const char*)x); return NULL; }
    if (kind == 0) {
        for (i = 0; i < cnt; i++) {
            uint32_t off = *(const uint32_t*)(p + 4), len = *(const uint32_t*)(p + 8);
            if (p[0] != 0 || off + len > n) return NULL;
            memcpy(b + off, p + 12, len);
            fix_callbacks(b + off, len);
            p += 12 + len;
        }
        *outn = n;
        return b;
    } else {
        /* LBX: u16 件数, u16 FEAD, u32 ?, u32 位置[件数+1] */
        uint16_t ne = *(const uint16_t*)b;
        const uint32_t *offs = (const uint32_t*)(b + 8);
        uint8_t **ent = (uint8_t**)calloc(ne, sizeof(uint8_t*));
        uint32_t *elen = (uint32_t*)calloc(ne, 4), total, pos, e;
        uint8_t *o;
        uint32_t hdr = offs[0];
        for (e = 0; e < ne; e++) {
            elen[e] = offs[e + 1] - offs[e];
            ent[e] = (uint8_t*)malloc(elen[e] + 1);
            memcpy(ent[e], b + offs[e], elen[e]);
        }
        for (i = 0; i < cnt; i++) {
            uint8_t op = p[0];
            uint16_t en = *(const uint16_t*)(p + 2);
            uint32_t off = *(const uint32_t*)(p + 4), len = *(const uint32_t*)(p + 8);
            if (en >= ne) return NULL;
            if (op == 0) {
                if (off + len > elen[en]) return NULL;
                memcpy(ent[en] + off, p + 12, len);
                p += 12 + len;
            } else if (op == 1) {
                ent[en] = (uint8_t*)realloc(ent[en], elen[en] + len);
                memset(ent[en] + elen[en], 0, len);
                elen[en] += len;
                p += 12;
            } else {
                ent[en] = (uint8_t*)realloc(ent[en], len + 1);
                memcpy(ent[en], p + 12, len);
                elen[en] = len;
                p += 12 + len;
            }
        }
        total = hdr;
        for (e = 0; e < ne; e++) total += elen[e];
        o = (uint8_t*)malloc(total);
        memcpy(o, b, hdr);
        pos = hdr;
        for (e = 0; e < ne; e++) {
            ((uint32_t*)(o + 8))[e] = pos;
            memcpy(o + pos, ent[e], elen[e]);
            pos += elen[e];
            free(ent[e]);
        }
        ((uint32_t*)(o + 8))[ne] = pos;
        free(ent); free(elen);
        free(b);
        *outn = total;
        return o;
    }
}

typedef FILE *(__cdecl *fopen_t)(const char *, const char *);
static fopen_t real_fopen;
static CRITICAL_SECTION g_cs;
static const char *base_name(const char *p)
{
    const char *b = p, *q;
    for (q = p; *q; q++) if (*q == '\\' || *q == '/' || *q == ':') b = q + 1;
    return b;
}
static const char *patched_path(const char *orig_path, char *buf)
{
    const char *bn = base_name(orig_path);
    const uint8_t *x = NULL;
    uint32_t n, on;
    uint8_t *b, *o;
    int i;
    for (i = 0; i < g_nfiles; i++) if (!_stricmp(bn, (const char*)g_files[i])) { x = g_files[i]; break; }
    if (!x) return NULL;
    wsprintfA(buf, "%s\\%08X_%s", g_dir, g_blob_crc, bn);
    if (GetFileAttributesA(buf) != INVALID_FILE_ATTRIBUTES) return buf;
    {   /* 前の版のパッチで作ったコピーは消す */
        char pat[MAX_PATH], old[MAX_PATH], cur[16];
        WIN32_FIND_DATAA fd;
        HANDLE fh;
        wsprintfA(pat, "%s\\????????_%s", g_dir, bn);
        wsprintfA(cur, "%08X_", g_blob_crc);
        fh = FindFirstFileA(pat, &fd);
        if (fh != INVALID_HANDLE_VALUE) {
            do {
                if (_strnicmp(fd.cFileName, cur, 9)) { wsprintfA(old, "%s\\%s", g_dir, fd.cFileName); DeleteFileA(old); }
            } while (FindNextFileA(fh, &fd));
            FindClose(fh);
        }
    }
    b = read_all(orig_path, &n);
    if (!b) return NULL;
    o = build_file(x, b, n, &on);
    if (!o) { free(b); return NULL; }
    if (!write_all(buf, o, on)) { free(o); return NULL; }
    free(o);
    dbg("built %s\n", buf);
    return buf;
}
/* ------------------------------------------------------------ DOSBox の設定ファイル
 * 16 ドット表示は拡大後の画面が 640x400（縦横比の補正で 640x480）のときに働く。そうなるように、DOSBox が読む .conf の写しを渡す（元のファイルはそのまま）:
 *  - [render] scaler: 2 倍の拡大（normal2x / hq2x / tv2x など）はそのまま。1 倍・3 倍は同じ種類の 2 倍にする
 *  - [render] aspect=true: 出力が overlay / opengl で scaler=normal2x のとき（縦横比の補正を表示のときにするので、
 *    拡大後の画面は 400 行のまま）だけそのまま。ほかは false にする（拡大後の画面が 480 行になるため）
 * 複数の .conf は読む順に後のものが前を上書きするので、出力・縦横比はこれまでに読んだ値を覚えておく */
static char g_cf_output[16] = "surface", g_cf_scaler[16] = "normal2x";
static int g_cf_aspect;
static void lower_word(const char *s, char *d, int n)
{
    int i = 0;
    while (*s == ' ' || *s == '\t') s++;
    while (*s && *s != ' ' && *s != '\t' && *s != '\r' && *s != '\n' && *s != '#' && i < n - 1) d[i++] = (char)tolower((unsigned char)*s++);
    d[i] = 0;
}
/* DOSBox は true のほかに 1 / on / enabled も「はい」と読む */
static int is_true(const char *v) { return !strcmp(v, "true") || !strcmp(v, "1") || !strcmp(v, "on") || !strcmp(v, "enabled"); }
static const char *scaler_2x(const char *v)
{
    static const char *map[][2] = {
        {"none", "normal2x"}, {"normal3x", "normal2x"}, {"advmame3x", "advmame2x"}, {"advinterp3x", "advinterp2x"},
        {"hq3x", "hq2x"}, {"tv3x", "tv2x"}, {"rgb3x", "rgb2x"}, {"scan3x", "scan2x"}};
    int i;
    for (i = 0; i < (int)(sizeof map / sizeof map[0]); i++) if (!strcmp(v, map[i][0])) return map[i][1];
    return NULL;
}
static const char *conf_path(const char *orig, char *buf)
{
    uint32_t n, i;
    uint8_t *b = read_all(orig, &n);
    char *o, sect[32] = "", key[32], val[32];
    uint32_t on = 0;
    int changed = 0, asp_line = -1, ln_start = 0;
    if (!b) return NULL;
    o = (char*)malloc(n * 2 + 256);
    for (i = 0; i < n;) {
        uint32_t e = i, k;
        const char *line = (const char*)b + i, *eq;
        char tmp[512];
        while (e < n && b[e] != '\n') e++;
        k = e - i < sizeof tmp - 1 ? e - i : sizeof tmp - 1;
        memcpy(tmp, line, k); tmp[k] = 0;
        ln_start = (int)on;
        lower_word(tmp, key, sizeof key);
        if (key[0] == '[') { char *q = strchr(key, ']'); if (q) *q = 0; lstrcpynA(sect, key + 1, sizeof sect); }
        eq = strchr(tmp, '=');
        if (eq && key[0] != '#' && key[0] != '[') {
            char *q = strchr(key, '=');
            if (q) *q = 0;
            lower_word(eq + 1, val, sizeof val);
            if (!strcmp(sect, "sdl") && !strcmp(key, "output")) lstrcpynA(g_cf_output, val, sizeof g_cf_output);
            if (!strcmp(sect, "render") && !strcmp(key, "aspect")) { g_cf_aspect = is_true(val); asp_line = ln_start; }
            if (!strcmp(sect, "render") && !strcmp(key, "scaler")) lstrcpynA(g_cf_scaler, scaler_2x(val) ? scaler_2x(val) : val, sizeof g_cf_scaler);
            if (!strcmp(sect, "render") && !strcmp(key, "scaler") && scaler_2x(val)) {
                const char *rest = strstr(eq + 1, "forced") ? " forced" : "";
                on += (uint32_t)wsprintfA(o + on, "scaler=%s%s\r\n", scaler_2x(val), rest);
                changed = 1;
                i = e < n ? e + 1 : e;
                continue;
            }
        }
        memcpy(o + on, line, (e < n ? e + 1 : e) - i);
        on += (e < n ? e + 1 : e) - i;
        i = e < n ? e + 1 : e;
    }
    if (g_cf_aspect && !(!strcmp(g_cf_scaler, "normal2x") &&
                         (!strcmp(g_cf_output, "overlay") || !strncmp(g_cf_output, "opengl", 6)))) {
        if (asp_line >= 0) {        /* この行を aspect=false に書き換える */
            char *p = o + asp_line, *q = p;
            uint32_t len;
            while (q < o + on && *q != '\n') q++;
            if (q < o + on) q++;
            len = (uint32_t)(o + on - q);
            memmove(p + 14, q, len);
            memcpy(p, "aspect=false\r\n", 14);
            on = (uint32_t)(p + 14 + len - o);
        } else on += (uint32_t)wsprintfA(o + on, "\r\n[render]\r\naspect=false\r\n");
        g_cf_aspect = 0;
        changed = 1;
    }
    free(b);
    g_smooth = strcmp(g_cf_scaler, "normal2x") && strncmp(g_cf_scaler, "tv", 2) && strncmp(g_cf_scaler, "scan", 4) && strncmp(g_cf_scaler, "rgb", 3);
    if (!changed) { free(o); return NULL; }
    wsprintfA(buf, "%s\\conf_%08X.conf", g_dir, crc32((const uint8_t*)orig, lstrlenA(orig)));
    if (!write_all(buf, (const uint8_t*)o, on)) { free(o); return NULL; }
    free(o);
    dbg("conf %s -> %s\n", orig, buf);
    return buf;
}
static FILE *__cdecl hook_fopen(const char *name, const char *mode)
{
    char buf[MAX_PATH];
    const char *pp;
    FILE *f;
    {
        int ln = name ? lstrlenA(name) : 0;
        if (g_hires && ln > 5 && !_stricmp(name + ln - 5, ".conf") && mode && mode[0] == 'r' && !strchr(mode, '+')) {
            pp = conf_path(name, buf);
            if (pp && (f = real_fopen(pp, mode)) != NULL) return f;
            return real_fopen(name, mode);
        }
    }
#ifdef MO_TEST
    if (name && g_logon > 1) dbg("fopen %s (%s)\n", name, mode ? mode : "");
#endif
    if (!name || !g_enabled || (mode && strchr(mode, 'w'))) return real_fopen(name, mode);
    EnterCriticalSection(&g_cs);
    pp = patched_path(name, buf);
    if (pp && !install_callbacks()) pp = NULL;
    LeaveCriticalSection(&g_cs);
    if (pp) {
        f = real_fopen(pp, (mode && strchr(mode, '+')) ? "rb" : mode);
        if (f) { dbg("redirect %s -> %s (%s)\n", name, pp, mode); return f; }
    }
    return real_fopen(name, mode);
}
static int hook_iat(void)
{
    uint8_t *base = (uint8_t*)GetModuleHandleA(NULL);
    IMAGE_DOS_HEADER *dh = (IMAGE_DOS_HEADER*)base;
    IMAGE_NT_HEADERS *nh = (IMAGE_NT_HEADERS*)(base + dh->e_lfanew);
    IMAGE_DATA_DIRECTORY *dd = &nh->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    IMAGE_IMPORT_DESCRIPTOR *id = (IMAGE_IMPORT_DESCRIPTOR*)(base + dd->VirtualAddress);
    int done = 0;
    for (; id->Name; id++) {
        const char *dll = (const char*)(base + id->Name);
        IMAGE_THUNK_DATA *ot, *ft;
        if (_stricmp(dll, "msvcrt.dll")) continue;
        ot = (IMAGE_THUNK_DATA*)(base + (id->OriginalFirstThunk ? id->OriginalFirstThunk : id->FirstThunk));
        ft = (IMAGE_THUNK_DATA*)(base + id->FirstThunk);
        for (; ot->u1.AddressOfData; ot++, ft++) {
            IMAGE_IMPORT_BY_NAME *ibn;
            DWORD old;
            if (ot->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
            ibn = (IMAGE_IMPORT_BY_NAME*)(base + ot->u1.AddressOfData);
            if (strcmp((const char*)ibn->Name, "fopen")) continue;
            VirtualProtect(&ft->u1.Function, 4, PAGE_READWRITE, &old);
            ft->u1.Function = (DWORD)(uintptr_t)hook_fopen;
            VirtualProtect(&ft->u1.Function, 4, old, &old);
            done = 1;
        }
    }
    return done;
}

static void init(HMODULE self)
{
    char la[MAX_PATH];
#ifdef MO_TEST
    char v[8];
#endif
    HMODULE crt;
    InitializeCriticalSection(&g_cs);
    if (!GetEnvironmentVariableA("LOCALAPPDATA", la, MAX_PATH)) return;
    wsprintfA(g_dir, "%s\\MOO1_JP", la);
    CreateDirectoryA(g_dir, NULL);
#ifdef MO_TEST
    g_logon = GetEnvironmentVariableA("MO_LOG", v, sizeof v) > 0 ? (v[0] == '2' ? 2 : 1) : 0;
    if (GetEnvironmentVariableA("MO_NOJP", v, sizeof v) > 0) return;      /* テスト用: 英語のまま */
#endif
    if (!verify_dosbox()) { dbg("unknown DOSBox build\n"); return; }
    if (!load_blob(self)) { dbg("no patch data\n"); return; }
    crt = GetModuleHandleA("msvcrt.dll");
    if (!crt) return;
    real_fopen = (fopen_t)GetProcAddress(crt, "fopen");
    if (!real_fopen) return;
    if (!hook_iat()) { dbg("fopen import not found\n"); return; }
    g_enabled = 1;
#ifdef MO_TEST
    g_nohi = GetEnvironmentVariableA("MO_NOHI", v, sizeof v) > 0;    /* テスト用: 16 ドットにしない */
#endif
    hires_init();
    dbg("MOO JP patch active (dosbox %s), blob %08X, %d files\n", g_b->name, g_blob_crc, g_nfiles);
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID r)
{
    (void)r;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(h);
        proxy_init();
        init(h);
#ifdef MO_TEST
        testio_init();
#endif
    }
    return TRUE;
}
