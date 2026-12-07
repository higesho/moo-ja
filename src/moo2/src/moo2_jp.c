/*
 * Master of Orion II (Steam, DOS) 日本語化パッチ - DOSBox に読み込ませる winmm.dll（本物の winmm.dll へ中継する）
 *  ファンパッチ 1.51 の ORION150.EXE（元の EXE と同じ配置で、ここで書き換える所は同じ）と、その版違いの LBX にも対応する
 *  - DOSBox が開く Orion2.exe と文章の LBX を、%LOCALAPPDATA%\MOO2_JP に作った日本語版のコピーに差し替える
 *    （Orion2.exe はデータの領域を広げ、始まりの命令を DLL への呼び出しにしたもの）
 *  - プログラムが始まったら（呼び出し 0）、字を描く関数と行の折り返しを書き換える:
 *      0x121deb / 0x121e85 画面に 1 字、0x12262e 切り取り付きで 1 字、0x123091 絵（ビットマップ）に 1 字、
 *      0x10379e / 0x13e670 行を折り返してよい所の判定
 *  - 日本語の字は 2 バイト（1 バイト目 0x96-0xBF、2 バイト目 0xC0-0xFF）。字体の幅の表では 1 バイト目・2 バイト目に
 *    半分ずつの幅を持たせてあるので、文の幅の計算はゲームのままで合う。描くのは 2 バイト目のとき（字の左端は
 *    2 バイト目の位置から 1 バイト目の幅を戻った所）
 *  - 0x1F は幅 0 の「ここで折り返してよい」の印（ゲームの文の幅の計算は 0x20 より小さい字を数えない）
 */
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "resource.h"

void proxy_init(void);
#ifdef MO_TEST
void testio_init(void);
#endif

static char g_dir[MAX_PATH];
#ifndef MO_TEST
#define dbg(...) ((void)0)
#else
static FILE *g_log;
static int g_logon, g_quiet;
static void dbg(const char *fmt, ...)
{
    va_list ap;
    if (!g_logon || g_quiet) return;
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
typedef struct { uint32_t s1, s2, s3, cb, ill, regs, segphys, tlb; const char *name; } dbx_build;
static const dbx_build BUILDS[] = {
    /* Master of Orion（Steam / GOG）付属の DOSBox 0.74 */
    {0x416086u, 0x418d2fu, 0x4344fcu, 0x74b440u, 0x416050u, 0x74b1c0u, 0x74b100u, 0x74b6b0u, "0.74 (MOO)"},
    /* DOSBox 0.74-3 */
    {0x415e66u, 0x41897fu, 0x4351ccu, 0x74d460u, 0x415e40u, 0x74d1e0u, 0x74d110u, 0x74d6d0u, "0.74-3"},
    /* GOG DOSBox 0.74-2.1 */
    {0x415e56u, 0x41896fu, 0x4351bcu, 0x75b460u, 0x415e30u, 0x75b1e0u, 0x75b110u, 0x75b6d0u, "0.74-2.1"},
    /* SVN 版 */
    {0x416a26u, 0x41965fu, 0x431da2u, 0x788460u, 0x416a00u, 0x7881e0u, 0x788110u, 0x7886d0u, "SVN"},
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
static __inline uint32_t rd(uint32_t a) { return rb(a) | (rb(a + 1) << 8) | (rb(a + 2) << 16) | ((uint32_t)rb(a + 3) << 24); }
static __inline void wd(uint32_t a, uint32_t v) { wb(a, (uint8_t)v); wb(a + 1, (uint8_t)(v >> 8)); wb(a + 2, (uint8_t)(v >> 16)); wb(a + 3, (uint8_t)(v >> 24)); }
#define REG32(i) (((uint32_t*)A_REGS)[i])
#define R_EAX REG32(0)
#define R_ECX REG32(1)
#define R_EDX REG32(2)
#define R_EBX REG32(3)
#define R_ESP REG32(4)
#define R_EBP REG32(5)
#define R_ESI REG32(6)
#define R_EDI REG32(7)
#define R_EIP REG32(8)
#define PHYS_CS (((uint32_t*)A_SEGPHYS)[1])
#define PHYS_SS (((uint32_t*)A_SEGPHYS)[2])
#define PHYS_DS (((uint32_t*)A_SEGPHYS)[3])
#define BP(off) (PHYS_SS + R_EBP + (uint32_t)(off))        /* 関数の局所変数 [ebp+off] */

/* ------------------------------------------------------- パッチデータ
 * 'MO2J', u32 節の数, 節 {u8 種類, u32 長さ, 中身}
 *  'G' 字形: u32 件数, {u8 8 ドット[8], u16 12 ドット[12], u16 14 ドット[14], u16 16 ドット[16]}（符号の順）
 *  'H' ゲームの字体（0-7）ごとの描き方: {u8 字形の組（0 = 8, 1 = 12, 2 = 14, 3 = 16 ドット）, i8 上下のずらし, u8 1 バイト目の幅, u8 2 バイト目の幅}
 *  'X' ファイルの書き換え: 名前[16], u32 種類（0 ふつう, 1 LBX）, u32 元の大きさ, u32 元の CRC, u32 件数,
 *      {u8 操作（0 書く, 1 後ろに足す, 2 項目を置き換える）, u8 0, u16 項目, u32 位置, u32 長さ, 中身[長さ（操作 1 は無し）]}
 *      同じ名前の 'X' が幾つもあるとき（ファンパッチ 1.51 の版違いの LBX）は、元の大きさ・CRC の合うものを使う
 *  'S' EXE の文: u32 件数, {u32 文の位置（データ領域の中）, u32 長さ, u32 指す所の数, u32 指す所[]（コード領域の中の番地）, 文[長さ]（4 バイトに揃える）}
 *  'T' 'S' と同じ形で、ファンパッチ 1.51 の ORION150.EXE のとき 'S' の代わりに使う
 *  'R' EXE の数値の書き換え: u32 件数, {u32 番地（コード領域）, u32 元の値, u32 新しい値}（新しい値の上位 1 ビット = データ領域の中の位置）
 */
#pragma pack(push, 1)
typedef struct { uint8_t set; int8_t yoff; uint8_t wl, wt; } hfont;
#pragma pack(pop)
static const uint8_t *g_blob;
static uint32_t g_blob_len, g_blob_crc;
static int g_cb_base = 0x70;
static int g_enabled;
static const uint8_t *g_glyphs; static uint32_t g_nglyph;
#define GLYPH_SIZE 92
static const hfont *g_hf;
#define MAXFILES 192
static const uint8_t *g_files[MAXFILES];
static int g_nfiles;
static const uint8_t *g_strs, *g_strs150, *g_reps;
#ifdef MO_REVIEW
static const uint8_t *g_strs_en, *g_strs150_en;   /* 'E' 'F': 'S' 'T' の英語の版（同じ順・同じ指す所） */
static volatile int g_lang;                       /* 0 日本語, 1 英語（F12 で切り替える） */
#endif
static int g_exe150;              /* 動いているのが ORION150.EXE（ファンパッチ 1.51） */
#define IS_LEAD(c) ((c) >= 0x96 && (c) <= 0xbf)
#define IS_TRAIL(c) ((c) >= 0xc0)
#define ZW 0x1f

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
    if (!g_blob || g_blob_len < 8 || memcmp(g_blob, "MO2J", 4)) return 0;
    g_blob_crc = crc32(g_blob, g_blob_len) ^ 0x1u;    /* 末尾の数 = DLL のコードの版 */
    ns = *(const uint32_t*)(g_blob + 4);
    p = g_blob + 8; end = g_blob + g_blob_len;
    for (i = 0; i < ns && p + 5 <= end; i++) {
        uint8_t t = p[0];
        uint32_t len = *(const uint32_t*)(p + 1);
        const uint8_t *d = p + 5;
        if (t == 'G') { g_nglyph = *(const uint32_t*)d; g_glyphs = d + 4; }
        else if (t == 'H') g_hf = (const hfont*)d;
        else if (t == 'S') g_strs = d;
        else if (t == 'T') g_strs150 = d;
#ifdef MO_REVIEW
        else if (t == 'E') g_strs_en = d;
        else if (t == 'F') g_strs150_en = d;
#endif
        else if (t == 'R') g_reps = d;
        else if (t == 'X' && g_nfiles < MAXFILES) g_files[g_nfiles++] = d;
        p = d + len;
    }
    return g_hf != NULL && g_glyphs != NULL && g_nfiles > 0;
}

/* ------------------------------------------------------------ ゲームの番地 */
#define VA_ENTRY     0x10ff90u   /* sti; and esp,-4（ファイルでは呼び出し 0 に書き換えてある） */
#define VA_REF_DATA  0xcdf7eu    /* mov eax, offset "estrings.lbx"（0x179e8c）の即値: データ領域の位置を知るため */
#define VA_REF_TGT   0x179e8cu
#define VA_CHAR      0x121debu   /* 画面に 1 字（eax = x, edx = y, bl = 字）→ 次の x */
#define VA_CHAR_RET  0x121e84u
#define VA_CHART     0x121e85u   /* 同じ（字形の 0 を透明にする方） */
#define VA_CHART_RET 0x121f1eu
#define VA_CLIP      0x12262eu   /* 切り取り付きの 1 字の中: x [ebp-34h], y [ebp-30h], 字 [ebp-4] */
#define VA_CLIP_GO   0x122645u
#define VA_CLIP_END  0x1227e2u   /* 戻り値 [ebp-14h] */
#define VA_BMP       0x123091u   /* 絵に 1 字: x [ebp-38h], y [ebp-30h], 字 [ebp-4], 絵 [ebp-3ch] */
#define VA_BMP_GO    0x1230a1u
#define VA_BMP_END   0x1231abu
#define VA_WRAP1     0x10379eu   /* cmp dl,20h; je 1037bc */
#define VA_WRAP1_BRK 0x1037bcu
#define VA_WRAP1_NO  0x1037a3u
#define VA_WRAP2     0x13e670u   /* cmp edx,20h; jl 13e697（字 [ebp-20h]、位置 [ebp-24h]、最後の空白 [ebp-28h]） */
#define VA_WRAP2_CHR 0x13e675u
#define VA_WRAP2_CTL 0x13e697u
#define VA_WRAP2_NXT 0x13e6d7u
#define VA_CTL       0x10455du   /* fmtpara の Process_Command: sub al,17h; cmp al,8; ja 104654 */
#define VA_CTL_TAB   0x104567u   /* movzx eax,al; jmp cs:[eax*4+10438c] */
#define VA_CTL_RET   0x104654u   /* mov al,dl; ret */
#define VA_CTL_FALSE 0x104652u   /* xor dl,dl; mov al,dl; ret */
#define VA_RECORD_BRK 0x104292u  /* Record_Break_Position(al = 字) */
#define VA_JUST      0x106016u   /* Justify_Line: cmp dl,3; je 106048 */
#define VA_JUST_RET0 0x10601bu   /* pop edx; pop ebx; ret（揃えなし） */
#define VA_JUST_FULL 0x106048u   /* _Justify_Line_Fully を呼ぶ */
#define VA_JUST_END  0x106050u   /* pop edx; pop ebx; ret */
#define VA_LINE_P    0x1acf08u   /* 今の行（char_count は +0Ch） */
#define VA_FIRST_CHAR_P 0x1acefcu /* 行の字の並び（1 字 8 バイト、字は +7） */
#define VA_SCREEN    0x1bb904u   /* 描く先の画面の位置 */
#define VA_PITCH     0x184534u   /* 1 行のバイト数 */
#define VA_COLORS    0x1b3e7cu   /* 字の色の表（字形の値 c の色は [c-1]） */
#define VA_HEIGHT    0x1b3ea0u   /* 今の字体の高さ */
#define VA_SPACING   0x1b3ea6u   /* 字の間 */
#define VA_WIDTHS    0x1b3ea8u   /* 今の字体の幅の表 */
#define VA_CLIPRECT  0x1bba4cu   /* 切り取りの範囲 x0, x1, y0, y1（word） */

static uint32_t g_o1, g_o2;        /* コード・データ領域の先頭（線形アドレス） */
static uint32_t g_o2ptr;           /* データ領域の先頭（プログラムの中のポインタの値） */
#define L1(va) (g_o1 + ((va) - 0x10000u))
#define L2(va) (g_o2 + ((va) - 0x178000u))
static void go_to(uint32_t va) { R_EIP = L1(va) - PHYS_CS; }

/* ------------------------------------------------------------ 日本語の字を描く */
static uint8_t g_lead;
static int font_no(void)
{
#ifdef MO_TEST
    { static uint8_t seen[256]; uint16_t h = rw(L2(VA_HEIGHT)); if (h < 256 && !seen[h]) { seen[h] = 1; dbg("font height %d (font %d)\n", h, rw(L2(0x1b61e6u))); } }
#endif
    switch (rw(L2(VA_HEIGHT))) {
    case 6: return 0;
    case 9: return 1;
    case 12: return 2;
    case 13: return 3;
    case 15: return 4;
    case 23: return 5;
    default: return 6;
    }
}
static int jp_glyph(uint8_t lead, uint8_t trail)
{
    uint32_t g = (uint32_t)(lead - 0x96) * 64 + (trail - 0xc0);
    return g < g_nglyph ? (int)g : -1;
}
/* 字形の 1 行（左端が最上位ビット、16 ビット）と大きさ */
static int glyph_rows(int g, int set, uint16_t *rows)
{
    const uint8_t *p = g_glyphs + (uint32_t)g * GLYPH_SIZE;
    int n, i;
    if (set == 0) { for (i = 0; i < 8; i++) rows[i] = (uint16_t)(p[i] << 8); return 8; }
    if (set == 1) { p += 8; n = 12; }
    else if (set == 2) { p += 8 + 24; n = 14; }
    else { p += 8 + 24 + 28; n = 16; }
    for (i = 0; i < n; i++) rows[i] = ((const uint16_t*)p)[i];
    return n;
}
/* (x, y) から字形 g を描く。base = 左上の画素の線形アドレス、pitch、切り取りの範囲（含む） */
static void draw_glyph(int g, int x, int y, uint32_t base, int pitch, int cx0, int cy0, int cx1, int cy1, uint8_t col)
{
    const hfont *hf = &g_hf[font_no()];
    uint16_t rows[16];
    int n = glyph_rows(g, hf->set, rows), gy, gx;
    y += hf->yoff;
    for (gy = 0; gy < n; gy++) {
        int py = y + gy;
        if (py < cy0 || py > cy1 || !rows[gy]) continue;
        for (gx = 0; gx < 16; gx++) {
            int px = x + gx;
            if (!(rows[gy] & (0x8000 >> gx))) continue;
            if (px < cx0 || px > cx1) continue;
            wb(base + (uint32_t)(py * pitch + px), col);
        }
    }
}
static int char_w(uint8_t c) { return rb(L2(VA_WIDTHS) + c) + (int16_t)rw(L2(VA_SPACING)); }
/* 字の本体の色: 字体 0〜4 は字形の値 2、見出しの大きな字体 5 は色の段が多く、本体は値 5 */
static uint8_t main_color(void) { return rb(L2(VA_COLORS) + (font_no() == 5 ? 4 : 1)); }

/* 日本語の 1 バイト目・2 バイト目・折り返しの印なら描いて 1 を返す。*nx = 次の x */
static int jp_char(uint8_t c, int x, int y, int *nx, uint32_t base, int pitch, int cx0, int cy0, int cx1, int cy1)
{
    if (c == ZW) { *nx = x; g_lead = 0; return 1; }
    if (IS_LEAD(c)) { g_lead = c; *nx = x + char_w(c); return 1; }
    if (IS_TRAIL(c)) {
        /* 1 バイト目は次の 1 バイト目・英数字まで覚えておく。影付きの字（0x106xxx）は 1 字ごとに影 3 回と本体を
           描くので、1 バイト目 4 回のあとに 2 バイト目が 4 回来る */
        if (g_lead) {
            int g = jp_glyph(g_lead, c);
            if (g >= 0) draw_glyph(g, x - char_w(g_lead), y, base, pitch, cx0, cy0, cx1, cy1, main_color());
        }
        *nx = x + char_w(c);
        return 1;
    }
    g_lead = 0;
    return 0;
}
static void screen(uint32_t *base, int *pitch)
{
    *base = PHYS_DS + rd(L2(VA_SCREEN));
    *pitch = (int)rd(L2(VA_PITCH));
}

/* 呼び出し 1・2: 画面に 1 字（関数の頭の push 4ch; call __CHK を置き換え） */
#ifdef MO_TEST
/* 試験用: 字を描く関数を呼んだ所（[esp] の戻り先）を、初めてのものだけ記録する */
static void trace_ret(const char *tag, uint32_t ret)
{
    static uint32_t seen[256]; static int ns;
    int i;
    for (i = 0; i < ns; i++) if (seen[i] == ret) return;
    if (ns < 256) seen[ns++] = ret;
    dbg("trace %s from va %x (c=%02x)\n", tag, ret + PHYS_CS - g_o1 + 0x10000u, (uint8_t)R_EBX);
}
#endif
static void char_common(uint32_t va_ret)
{
    uint32_t base; int pitch, nx;
#ifdef MO_TEST
    trace_ret(va_ret == VA_CHAR_RET ? "char" : "chart", rd(PHYS_SS + R_ESP));
#endif
    screen(&base, &pitch);
    if (jp_char((uint8_t)R_EBX, (int16_t)R_EAX, (int16_t)R_EDX, &nx, base, pitch, 0, 0, 639, 479)) {
        R_EAX = (uint32_t)nx;
        go_to(va_ret);
    }
}
static uint32_t __cdecl cb_char(void) { char_common(VA_CHAR_RET); return 0; }
static uint32_t __cdecl cb_chart(void) { char_common(VA_CHART_RET); return 0; }

/* 呼び出し 3: 切り取り付きの 1 字（xor eax,eax; mov al,[ebp-4]; cmp eax,80h; jle を置き換え） */
static uint32_t __cdecl cb_clip(void)
{
    uint8_t c = rb(BP(-4));
    int x = (int16_t)rd(BP(-0x34)), y = (int16_t)rd(BP(-0x30)), nx;
    uint32_t base; int pitch;
    uint32_t cr = L2(VA_CLIPRECT);
    screen(&base, &pitch);
    if (jp_char(c, x, y, &nx, base, pitch, (int16_t)rw(cr), (int16_t)rw(cr + 4), (int16_t)rw(cr + 2), (int16_t)rw(cr + 6))) {
        wd(BP(-0x14), (uint32_t)nx);
        go_to(VA_CLIP_END);
    } else if (c > 0x80) {            /* 元のとおり: 描かずに進まない */
        wd(BP(-0x14), (uint32_t)x);
        go_to(VA_CLIP_END);
    } else {
        R_EAX = c;
        go_to(VA_CLIP_GO);
    }
    return 0;
}

/* 呼び出し 4: 絵に 1 字（xor eax,eax; mov al,[ebp-4]; cmp eax,80h; jg を置き換え）。進む幅は呼んだ方が数える */
static uint32_t __cdecl cb_bmp(void)
{
    uint8_t c = rb(BP(-4));
    int x = (int16_t)rd(BP(-0x38)), y = (int16_t)rd(BP(-0x30)), nx;
    uint32_t bmp = PHYS_DS + rd(BP(-0x3c));
    int w = (int16_t)rw(bmp), h = (int16_t)rw(bmp + 2), fr = (int16_t)rw(bmp + 4);
    uint32_t data = bmp + rd(bmp + 0xc + (uint32_t)fr * 4);
    if (jp_char(c, x, y, &nx, data, w, 0, 0, w - 1, h - 1)) go_to(VA_BMP_END);
    else if (c > 0x80) go_to(VA_BMP_END);
    else { R_EAX = c; go_to(VA_BMP_GO); }
    return 0;
}

/* 呼び出し 5: 行の折り返し（0x10370a。dl = 字）。空白と折り返しの印で折り返せる */
static uint32_t __cdecl cb_wrap1(void)
{
    uint8_t c = (uint8_t)R_EDX;
    go_to(c == 0x20 || c == ZW ? VA_WRAP1_BRK : VA_WRAP1_NO);
    return 0;
}
/* 呼び出し 6: 行の折り返し（0x13e47f。edx = 字）。折り返しの印は空白と同じに覚える（そこに改行の記号が書かれる） */
static uint32_t __cdecl cb_wrap2(void)
{
    int c = (int)R_EDX;
    if (c == ZW) { wd(BP(-0x28), rd(BP(-0x24))); go_to(VA_WRAP2_NXT); }
    else if (c < 0x20) go_to(VA_WRAP2_CTL);
    else go_to(VA_WRAP2_CHR);
    return 0;
}

/* 呼び出し 7: 段落の書式（fmtpara）の命令 0x17 以上の振り分け（0x10455d: sub al,17h; cmp al,8）。
   0x1F はここでは「文脈を抜ける」命令で次の 1 バイトを読み捨てるので、折り返しの印なら
   Record_Break_Position(0x1F) を呼んで false を返す（そこで折り返せるようにするだけ）*/
static uint32_t __cdecl cb_ctl(void)
{
    uint8_t c = (uint8_t)R_EAX;
    if (c == ZW) {
        R_EAX = ZW;
        R_ESP -= 4;
        wd(PHYS_SS + R_ESP, L1(VA_CTL_FALSE) - PHYS_CS);   /* 戻り先: xor dl,dl（false を返す） */
        go_to(VA_RECORD_BRK);
        return 0;
    }
    c = (uint8_t)(c - 0x17);
    R_EAX = (R_EAX & ~0xffu) | c;
    go_to(c > 8 ? VA_CTL_RET : VA_CTL_TAB);
    return 0;
}

/* 呼び出し 8: 段落の行の揃え（Justify_Line 0x106016: cmp dl,3; je 106048）。両端揃え（3）は空白の無い行だと
   字の間を広げる（日本語は 1 字 2 バイトなので大きく開く）ので、日本語の字のある行は広げない（左揃えのまま）*/
static uint32_t __cdecl cb_just(void)
{
    uint32_t lp, fc;
    int n, i;
    if ((uint8_t)R_EDX != 3) { go_to(VA_JUST_RET0); return 0; }
    lp = PHYS_DS + rd(L2(VA_LINE_P));
    fc = PHYS_DS + rd(L2(VA_FIRST_CHAR_P));
    n = (int16_t)rw(lp + 0xc);
    for (i = 0; i < n && i < 400; i++)
        if (IS_LEAD(rb(fc + (uint32_t)i * 8 + 7))) { go_to(VA_JUST_END); return 0; }
    go_to(VA_JUST_FULL);
    return 0;
}

/* ------------------------------------------------------------ プログラムの書き換え */
static int cbno(int i) { return g_cb_base + i; }
static void cbop(uint8_t *b, int i) { b[0] = 0xfe; b[1] = 0x38; b[2] = (uint8_t)cbno(i); b[3] = (uint8_t)(cbno(i) >> 8); }
static int patch_code(uint32_t va, const uint8_t *orig, int n, int cb, int len)
{
    int k;
    uint8_t b[4];
    for (k = 0; k < n; k++) if (rb(L1(va) + k) != orig[k]) { dbg("code mismatch at %x\n", va); return 0; }
    cbop(b, cb);
    for (k = 0; k < len; k++) wb(L1(va) + k, k < 4 ? b[k] : 0x90);
    return 1;
}

/* 'S': 文をデータ領域の広げた所に書き、それを指す所を書き換える */
static void apply_strings_sect(const uint8_t *p, int text, int point)
{
    uint32_t n, i, k, sites = 0;
    if (!p) return;
    n = *(const uint32_t*)p; p += 4;
    for (i = 0; i < n; i++) {
        uint32_t off = ((const uint32_t*)p)[0], len = ((const uint32_t*)p)[1], ns = ((const uint32_t*)p)[2];
        const uint32_t *site = (const uint32_t*)(p + 12);
        const uint8_t *s = p + 12 + ns * 4;
        if (text) for (k = 0; k < len; k++) wb(g_o2 + off + k, s[k]);
        if (point) for (k = 0; k < ns; k++) {      /* 指す所: 上位 1 ビットが立っていればデータ領域の中（番地は VA） */
            uint32_t a = (site[k] & 0x80000000u) ? L2(site[k] & 0x7fffffffu) : L1(site[k]);
            wd(a, g_o2ptr + off); sites++;
        }
        p = s + ((len + 3) & ~3u);
    }
    dbg("strings: %u (%u sites)\n", n, sites);
}
static void apply_strings(void)
{
#ifdef MO_REVIEW
    /* 検査用: 日本語と英語の両方を書き、今の言葉の方を指す */
    const uint8_t *e = g_exe150 && g_strs150_en ? g_strs150_en : g_strs_en;
    apply_strings_sect(g_exe150 && g_strs150 ? g_strs150 : g_strs, 1, !g_lang);
    apply_strings_sect(e, 1, g_lang);
#else
    apply_strings_sect(g_exe150 && g_strs150 ? g_strs150 : g_strs, 1, 1);
#endif
}
/* 'R': 命令の即値（バッファの位置と大きさ）を書き換える */
static void apply_reps(void)
{
    const uint8_t *p = g_reps;
    uint32_t n, i;
    if (!p) return;
    n = *(const uint32_t*)p; p += 4;
    for (i = 0; i < n; i++, p += 12) {
        uint32_t va = ((const uint32_t*)p)[0], ov = ((const uint32_t*)p)[1], nv = ((const uint32_t*)p)[2];
        uint32_t cur = rd(L1(va)), want = ov, put = nv;
        if (ov & 0x80000000u) want = g_o2ptr + (ov & 0x7fffffffu);
        if (nv & 0x80000000u) put = g_o2ptr + (nv & 0x7fffffffu);
        if (cur != want) { dbg("rep %x: %x != %x\n", va, cur, want); continue; }
        wd(L1(va), put);
    }
}

/* 呼び出し 0: プログラムの始まり（sti; and esp,-4 の代わり） */
static uint32_t __cdecl cb_entry(void)
{
    uint32_t entry = PHYS_CS + R_EIP - 4;
    g_o1 = entry - (VA_ENTRY - 0x10000u);
    g_o2ptr = rd(L1(VA_REF_DATA)) - (VA_REF_TGT - 0x178000u);
    g_o2 = PHYS_DS + g_o2ptr;
    dbg("entry: code %x, data %x (ptr %x)\n", g_o1, g_o2, g_o2ptr);
    {
        static const uint8_t chk4c[] = {0x68, 0x4c, 0x00, 0x00, 0x00, 0xe8};
        static const uint8_t clip[] = {0x31, 0xc0, 0x8a, 0x45, 0xfc, 0x3d, 0x80, 0x00, 0x00, 0x00, 0x7e, 0x0b};
        static const uint8_t bmp[] = {0x31, 0xc0, 0x8a, 0x45, 0xfc, 0x3d, 0x80, 0x00, 0x00, 0x00, 0x0f, 0x8f};
        static const uint8_t w1[] = {0x80, 0xfa, 0x20, 0x74, 0x19};
        static const uint8_t w2[] = {0x83, 0xfa, 0x20, 0x7c, 0x22};
        patch_code(VA_CHAR, chk4c, 6, 1, 10);
        patch_code(VA_CHART, chk4c, 6, 2, 10);
        patch_code(VA_CLIP, clip, 12, 3, 12);
        patch_code(VA_BMP, bmp, 12, 4, 16);
        patch_code(VA_WRAP1, w1, 5, 5, 5);
        patch_code(VA_WRAP2, w2, 5, 6, 5);
        { static const uint8_t ctl[] = {0x2c, 0x17, 0x3c, 0x08}; patch_code(VA_CTL, ctl, 4, 7, 4); }
        { static const uint8_t just[] = {0x80, 0xfa, 0x03, 0x74, 0x2d}; patch_code(VA_JUST, just, 5, 8, 5); }
#ifdef MO_TEST
        { static const uint8_t chk50[] = {0x68, 0x50, 0x00, 0x00, 0x00, 0xe8}; patch_code(0x1227ecu, chk50, 6, 9, 10); }
#endif
    }
    apply_strings();
    apply_reps();
    REG32(9) |= 0x200;      /* sti */
    R_ESP &= ~3u;
    return 0;
}

static int g_cb_installed;
#ifdef MO_TEST
/* 試験用: 字形を描く所（0x1227ec）に日本語の字が来たら、呼んだ所を記録する */
static uint32_t __cdecl cb_trace(void)
{
    trace_ret("blit", rd(PHYS_SS + R_ESP));
    return 0;
}
#define NCB 10
#else
#define NCB 9
#endif
static int install_callbacks(void)
{
    uint32_t *tab = (uint32_t*)A_CB_HANDLERS;
    int b = g_cb_base, i;
#ifdef MO_TEST
    static const void *fn[NCB] = {cb_entry, cb_char, cb_chart, cb_clip, cb_bmp, cb_wrap1, cb_wrap2, cb_ctl, cb_just, cb_trace};
#else
    static const void *fn[NCB] = {cb_entry, cb_char, cb_chart, cb_clip, cb_bmp, cb_wrap1, cb_wrap2, cb_ctl, cb_just};
#endif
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
    } else if (kind == 2) {
        /* 文のファイル（1.51 の改造の .CFG）: 位置の順に「元の en バイトを len バイトに置き換える」 */
        uint32_t total = n, pos = 0, q = 0;
        const uint8_t *r = p;
        uint8_t *o;
        for (i = 0; i < cnt; i++) {
            uint32_t len = *(const uint32_t*)(r + 8);
            total = total - *(const uint16_t*)(r + 2) + len;
            r += 12 + len;
        }
        o = (uint8_t*)malloc(total + 1);
        for (i = 0; i < cnt; i++) {
            uint16_t ol = *(const uint16_t*)(p + 2);
            uint32_t off = *(const uint32_t*)(p + 4), len = *(const uint32_t*)(p + 8);
            if (p[0] != 3 || off < pos || off + ol > n) { free(o); return NULL; }
            memcpy(o + q, b + pos, off - pos); q += off - pos;
            memcpy(o + q, p + 12, len); q += len;
            pos = off + ol;
            p += 12 + len;
        }
        memcpy(o + q, b + pos, n - pos); q += n - pos;
        free(b);
        *outn = q;
        return o;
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
/* 開いたファイル（DOSBox が開く本当の場所）ごとに、差し替えるコピーの場所を覚えておく */
#define MAXMEMO 256
typedef struct { char path[MAX_PATH]; char out[MAX_PATH]; uint8_t ok, exe, exe150;
#ifdef MO_REVIEW
    uint8_t has_en; char jp[MAX_PATH]; char en[MAX_PATH];   /* 検査用: 日本語・英語の版（out は今の言葉の版を写したもの） */
#endif
} memo_t;
static memo_t g_memo[MAXMEMO];
static int g_nmemo;
static const char *memo_use(const memo_t *m, char *buf, int *is_exe)
{
    if (!m->ok) return NULL;
    lstrcpyA(buf, m->out);
    *is_exe = m->exe;
    if (m->exe) g_exe150 = m->exe150;
    return buf;
}
static const char *patched_path(const char *orig_path, char *buf, int *is_exe)
{
    const char *bn = base_name(orig_path);
    const uint8_t *x = NULL;
#ifdef MO_REVIEW
    const uint8_t *xe = NULL;
#endif
    uint32_t n, on, crc;
    uint8_t *b, *o;
    int i, any = 0;
    memo_t *m = NULL;
    for (i = 0; i < g_nfiles; i++) if (!_stricmp(bn, (const char*)g_files[i])) { any = 1; break; }
    if (!any) return NULL;
    for (i = 0; i < g_nmemo; i++) if (!_stricmp(g_memo[i].path, orig_path)) return memo_use(&g_memo[i], buf, is_exe);
    b = read_all(orig_path, &n);
    if (!b) return NULL;
    crc = crc32(b, n);
    for (i = 0; i < g_nfiles; i++) {
        const uint8_t *c = g_files[i];
        if (!_stricmp(bn, (const char*)c) && *(const uint32_t*)(c + 20) == n && *(const uint32_t*)(c + 24) == crc && !(*(const uint32_t*)(c + 16) & 0x100)) { x = c; break; }
    }
#ifdef MO_REVIEW
    for (i = 0; i < g_nfiles; i++) {
        const uint8_t *c = g_files[i];
        if (!_stricmp(bn, (const char*)c) && *(const uint32_t*)(c + 20) == n && *(const uint32_t*)(c + 24) == crc && (*(const uint32_t*)(c + 16) & 0x100)) { xe = c; break; }
    }
#endif
    if (g_nmemo < MAXMEMO && lstrlenA(orig_path) < MAX_PATH) {
        m = &g_memo[g_nmemo++];
        memset(m, 0, sizeof *m);
        lstrcpyA(m->path, orig_path);
    }
    if (!x) { dbg("%s: no matching data (size %u, crc %08x)\n", orig_path, n, crc); free(b); return NULL; }
    *is_exe = !_stricmp(bn, "ORION2.EXE") || !_stricmp(bn, "ORION150.EXE");
    if (*is_exe) g_exe150 = !_stricmp(bn, "ORION150.EXE");
    wsprintfA(buf, "%s\\%08X_%08X_%s", g_dir, g_blob_crc, crc, bn);
#ifdef MO_REVIEW
    if (xe && m) {   /* 日本語・英語の版を作り、今の言葉の方を DOSBox が開く場所に写す */
        const uint8_t *xs[2]; char *dst[2]; int L;
        xs[0] = x; xs[1] = xe; dst[0] = m->jp; dst[1] = m->en;
        wsprintfA(m->jp, "%s\\%08X_%08X_J_%s", g_dir, g_blob_crc, crc, bn);
        wsprintfA(m->en, "%s\\%08X_%08X_E_%s", g_dir, g_blob_crc, crc, bn);
        free(b);
        for (L = 0; L < 2; L++) {
            if (GetFileAttributesA(dst[L]) != INVALID_FILE_ATTRIBUTES) continue;
            b = read_all(orig_path, &n);
            if (!b) return NULL;
            o = build_file(xs[L], b, n, &on);
            if (!o) { free(b); return NULL; }
            if (!write_all(dst[L], o, on)) { free(o); return NULL; }
            free(o);
        }
        if (!CopyFileA(g_lang ? m->en : m->jp, buf, FALSE)) return NULL;
        lstrcpyA(m->out, buf);
        m->ok = 1; m->has_en = 1;
        dbg("built %s (jp/en)\n", buf);
        return buf;
    }
#endif
    if (GetFileAttributesA(buf) == INVALID_FILE_ATTRIBUTES) {
        {   /* 前の版のパッチで作ったコピーは消す */
            char pat[MAX_PATH], old[MAX_PATH], cur[16];
            WIN32_FIND_DATAA fd;
            HANDLE fh;
            wsprintfA(pat, "%s\\*_%s", g_dir, bn);
            wsprintfA(cur, "%08X_", g_blob_crc);
            fh = FindFirstFileA(pat, &fd);
            if (fh != INVALID_HANDLE_VALUE) {
                do {
                    if (_strnicmp(fd.cFileName, cur, 9)) { wsprintfA(old, "%s\\%s", g_dir, fd.cFileName); DeleteFileA(old); }
                } while (FindNextFileA(fh, &fd));
                FindClose(fh);
            }
        }
        o = build_file(x, b, n, &on);
        if (!o) { free(b); return NULL; }
        if (!write_all(buf, o, on)) { free(o); return NULL; }
        free(o);
        dbg("built %s\n", buf);
    } else free(b);
    if (m) {
        lstrcpyA(m->out, buf);
        m->ok = 1; m->exe = (uint8_t)*is_exe; m->exe150 = (uint8_t)g_exe150;
    }
    return buf;
}
static FILE *__cdecl hook_fopen(const char *name, const char *mode)
{
    char buf[MAX_PATH];
    const char *pp;
    FILE *f;
    int ex = 0;
#ifdef MO_TEST
    if (name && g_logon > 1) dbg("fopen %s (%s)\n", name, mode ? mode : "");
#endif
    if (!name || !g_enabled || (mode && strchr(mode, 'w'))) return real_fopen(name, mode);
    EnterCriticalSection(&g_cs);
    pp = patched_path(name, buf, &ex);
    if (pp && ex && !install_callbacks()) pp = NULL;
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

#ifdef MO_REVIEW
#include "review.inc"
#endif
static void init(HMODULE self)
{
    char la[MAX_PATH];
#ifdef MO_TEST
    char v[8];
#endif
    HMODULE crt;
    InitializeCriticalSection(&g_cs);
    if (!GetEnvironmentVariableA("LOCALAPPDATA", la, MAX_PATH)) return;
    wsprintfA(g_dir, "%s\\MOO2_JP", la);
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
#ifdef MO_REVIEW
    review_init();
#endif
    dbg("MOO2 JP patch active (dosbox %s), blob %08X, %d files\n", g_b->name, g_blob_crc, g_nfiles);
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
