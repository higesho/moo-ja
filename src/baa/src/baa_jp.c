/*
 * Battle at Antares（Master of Orion II の作り直し）日本語化パッチ - version.dll（本物の version.dll へ中継する）
 *  antares.dll（ゲームの本体）が読み込む。マスター・オブ・オリオン2 日本語化パッチと同じデータ（patch.bin）を使う
 *  - antares.dll が開く元のゲームの LBX を、%LOCALAPPDATA%\MOO2_JP\baa に作った日本語版のコピーに差し替える（_wfopen）
 *  - 文字を描く関数（Print_Character など）で、日本語の 2 バイトの字を一時的な字（TMP_CODE）の字形にして描かせる
 *  - 文字の幅を数える所（signed char で 0x80 以上を飛ばす）を unsigned に直す
 *  - Godot へ渡す文（UTF-8）の中の日本語の符号（CP850 として変換されたもの）を日本語に直す
 *  場所はどれも antares.dll の中を探して見つける（版が変わっても関数が同じなら動くように）。見つからなければ何もしない
 */
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include "MinHook.h"
#include "resource.h"

void proxy_init(void);

/* ------------------------------------------------------------ 記録 */
static wchar_t g_dirw[MAX_PATH];
static char g_dir[MAX_PATH];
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

/* ------------------------------------------------------- パッチデータ（マスター・オブ・オリオン2 日本語化パッチと同じ形）
 *  'G' 字形, 'H' 字体ごとの描き方, 'X' ファイルの書き換え, 'U' 字の番号 → Unicode（u32 件数, u16[]）
 *  'D' EXE の文: u32 件数, {u16 英文の長さ, u16 訳の長さ, 英文, 訳}（antares.dll の中の同じ英文を差し替える）
 */
#pragma pack(push, 1)
typedef struct { uint8_t set; int8_t yoff; uint8_t wl, wt; } hfont;
#pragma pack(pop)
static const uint8_t *g_blob;
static uint32_t g_blob_len, g_blob_crc;
static const uint8_t *g_glyphs; static uint32_t g_nglyph;
#define GLYPH_SIZE 92
static const hfont *g_hf;
#define MAXFILES 512
static const uint8_t *g_files[MAXFILES];
static int g_nfiles;
static const uint16_t *g_uni; static uint32_t g_nuni;
static const uint8_t *g_dstr;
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
        else if (t == 'U') { g_nuni = *(const uint32_t*)d; g_uni = (const uint16_t*)(d + 4); }
        else if (t == 'D') g_dstr = d;
        else if (t == 'X' && g_nfiles < MAXFILES) g_files[g_nfiles++] = d;
        p = d + len;
    }
    return g_hf != NULL && g_glyphs != NULL && g_nfiles > 0 && g_uni != NULL;
}

/* ------------------------------------------------------------ ファイルを作る */
static uint8_t *read_all_w(const wchar_t *path, uint32_t *len)
{
    FILE *f = _wfopen(path, L"rb");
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
static int write_all_w(const wchar_t *path, const uint8_t *b, uint32_t n)
{
    wchar_t tmp[MAX_PATH];
    FILE *f;
    _snwprintf(tmp, MAX_PATH, L"%s.tmp", path);
    f = _wfopen(tmp, L"wb");
    if (!f) return 0;
    if (fwrite(b, 1, n, f) != n) { fclose(f); return 0; }
    fclose(f);
    DeleteFileW(path);
    return MoveFileW(tmp, path);
}
/* LBX に手を入れる（op 0: 項目の中に書く、1: 項目を広げる、2: 項目を置き換える）。*pp は次の手へ進める */
static uint8_t *lbx_apply(const uint8_t **pp, uint32_t cnt, const uint8_t *b, uint32_t n, uint32_t *outn)
{
    const uint8_t *p = *pp;
    uint16_t ne;
    const uint32_t *offs;
    uint8_t **ent, *o = NULL;
    uint32_t *elen, total, pos, e, hdr, i;
    int bad = 0;
    if (n < 12) return NULL;
    ne = *(const uint16_t*)b;
    offs = (const uint32_t*)(b + 8);
    if (8 + 4 * ((uint32_t)ne + 1) > n) return NULL;
    ent = (uint8_t**)calloc(ne ? ne : 1, sizeof(uint8_t*));
    elen = (uint32_t*)calloc(ne ? ne : 1, 4);
    hdr = offs[0];
    for (e = 0; e < ne; e++) {
        if (offs[e + 1] < offs[e] || offs[e + 1] > n) { bad = 1; elen[e] = 0; ent[e] = (uint8_t*)malloc(1); continue; }
        elen[e] = offs[e + 1] - offs[e];
        ent[e] = (uint8_t*)malloc(elen[e] + 1);
        memcpy(ent[e], b + offs[e], elen[e]);
    }
    for (i = 0; i < cnt; i++) {
        uint8_t op = p[0];
        uint16_t en = *(const uint16_t*)(p + 2);
        uint32_t off = *(const uint32_t*)(p + 4), len = *(const uint32_t*)(p + 8);
        if (en >= ne) { bad = 1; p += 12 + (op == 1 ? 0 : len); continue; }
        if (op == 0) {
            if (off + len > elen[en]) bad = 1;
            else memcpy(ent[en] + off, p + 12, len);
            p += 12 + len;
        } else if (op == 1) {
            ent[en] = (uint8_t*)realloc(ent[en], elen[en] + len + 1);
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
    *pp = p;
    if (!bad) {
        total = hdr;
        for (e = 0; e < ne; e++) total += elen[e];
        o = (uint8_t*)malloc(total ? total : 1);
        memcpy(o, b, hdr);
        pos = hdr;
        for (e = 0; e < ne; e++) {
            ((uint32_t*)(o + 8))[e] = pos;
            memcpy(o + pos, ent[e], elen[e]);
            pos += elen[e];
        }
        ((uint32_t*)(o + 8))[ne] = pos;
        *outn = total;
    }
    for (e = 0; e < ne; e++) free(ent[e]);
    free(ent); free(elen);
    return o;
}
/* LBX の 1 項目だけのファイル（パッケージの data/X.LBX/NNN）に手を入れる。手の項目の番号は 0 */
static uint8_t *raw_apply(const uint8_t **pp, uint32_t cnt, const uint8_t *b, uint32_t n, uint32_t *outn)
{
    const uint8_t *p = *pp;
    uint8_t *o = (uint8_t*)malloc(n + 1);
    uint32_t on = n, i;
    int bad = 0;
    memcpy(o, b, n);
    for (i = 0; i < cnt; i++) {
        uint8_t op = p[0];
        uint32_t off = *(const uint32_t*)(p + 4), len = *(const uint32_t*)(p + 8);
        if (op == 0) {
            if (off + len > on) bad = 1; else memcpy(o + off, p + 12, len);
            p += 12 + len;
        } else if (op == 1) {
            o = (uint8_t*)realloc(o, on + len + 1); memset(o + on, 0, len); on += len;
            p += 12;
        } else {
            o = (uint8_t*)realloc(o, len + 1); memcpy(o, p + 12, len); on = len;
            p += 12 + len;
        }
    }
    *pp = p;
    if (bad) { free(o); return NULL; }
    *outn = on;
    return o;
}
/* 文のファイル（設定 .cfg）: 位置の順に「元の ol バイトを len バイトに置き換える」（op 3、ol は 2 バイト目からの u16） */
static uint8_t *splice_apply(const uint8_t **pp, uint32_t cnt, const uint8_t *b, uint32_t n, uint32_t *outn)
{
    const uint8_t *p = *pp, *r = p;
    uint32_t total = n, pos = 0, q = 0, i;
    uint8_t *o;
    for (i = 0; i < cnt; i++) {
        uint32_t len = *(const uint32_t*)(r + 8);
        total = total - *(const uint16_t*)(r + 2) + len;
        r += 12 + len;
    }
    *pp = r;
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
    *outn = q;
    return o;
}
/* 文のファイルの "英文" を "訳" に置き換える（中身が版で変わっても効く）。手: u16 英文の長さ, u16 訳の長さ, 英文, 訳
   mode 6: 設定 .cfg の name = "..." / name_plural = "..." / name: "..." / template: "..."
   mode 7: 文の上書き .json5 の 番号: "..." */
static int str_key_ok(const uint8_t *b, uint32_t q, int mode)
{
    int i = (int)q - 1, e, len, colon;
    const uint8_t *id;
    while (i >= 0 && (b[i] == ' ' || b[i] == '\t')) i--;
    if (i < 0 || (b[i] != ':' && (mode == 7 || b[i] != '='))) return 0;
    colon = b[i] == ':';
    i--;
    while (i >= 0 && (b[i] == ' ' || b[i] == '\t')) i--;
    if (mode == 7) {                                    /* 12: "..." と "12": "..." */
        if (i >= 1 && b[i] == '"') i--;
        return i >= 0 && b[i] >= '0' && b[i] <= '9';
    }
    e = i + 1;
    while (i >= 0 && ((b[i] >= 'a' && b[i] <= 'z') || (b[i] >= 'A' && b[i] <= 'Z') || (b[i] >= '0' && b[i] <= '9') || b[i] == '_')) i--;
    id = b + i + 1; len = e - (i + 1);
    if (len == 4 && !memcmp(id, "name", 4)) return 1;
    if (len == 11 && !memcmp(id, "name_plural", 11)) return 1;
    return colon && len == 8 && !memcmp(id, "template", 8);
}
static uint8_t *str_apply(const uint8_t *ops, uint32_t cnt, int mode, const uint8_t *b, uint32_t n, uint32_t *outn)
{
    const uint8_t **pr = (const uint8_t**)malloc((cnt ? cnt : 1) * sizeof *pr), *r = ops;
    uint32_t i, k, j, q = 0, cap = n + 4096, hits = 0;
    uint8_t *o = (uint8_t*)malloc(cap);
    for (k = 0; k < cnt; k++) { pr[k] = r; r += 4 + *(const uint16_t*)r + *(const uint16_t*)(r + 2); }
    for (i = 0; i < n; ) {
        const uint8_t *hit = NULL;
        if (b[i] == '"') {
            for (j = i + 1; j < n && b[j] != '"' && b[j] != '\n'; j++) if (b[j] == '\\') j++;
            if (j < n && b[j] == '"') {
                uint32_t el = j - i - 1;
                if (str_key_ok(b, i, mode))
                    for (k = 0; k < cnt; k++)
                        if (*(const uint16_t*)pr[k] == el && !memcmp(pr[k] + 4, b + i + 1, el)) { hit = pr[k]; break; }
                if (hit) {
                    uint16_t jl = *(const uint16_t*)(hit + 2);
                    if (q + jl + 2 > cap) { cap = (q + jl + 2) * 2; o = (uint8_t*)realloc(o, cap); }
                    o[q++] = '"'; memcpy(o + q, hit + 4 + el, jl); q += jl; o[q++] = '"';
                    hits++;
                } else {                                  /* 文はまるごと写す（中の " で迷わないように） */
                    if (q + el + 2 > cap) { cap = (q + el + 2) * 2; o = (uint8_t*)realloc(o, cap); }
                    memcpy(o + q, b + i, el + 2); q += el + 2;
                }
                i = j + 1;
                continue;
            }
        }
        if (q + 1 > cap) { cap *= 2; o = (uint8_t*)realloc(o, cap); }
        o[q++] = b[i++];
    }
    free(pr);
    if (!hits) { free(o); return NULL; }
    *outn = q;
    return o;
}

/* ---- deflate を戻す（zip の中のファイル用。RFC 1951） */
typedef struct { const uint8_t *s; uint32_t sn, sp; uint32_t bb, bc; uint8_t *d; uint32_t dn, dp; int err; } inf_t;
typedef struct { uint16_t cnt[16]; uint16_t sym[320]; } huf_t;
static uint32_t inf_bits(inf_t *z, int n)
{
    uint32_t v;
    while (z->bc < (uint32_t)n) {
        if (z->sp >= z->sn) { z->err = 1; return 0; }
        z->bb |= (uint32_t)z->s[z->sp++] << z->bc; z->bc += 8;
    }
    v = z->bb & ((1u << n) - 1); z->bb >>= n; z->bc -= n;
    return v;
}
static void huf_build(huf_t *h, const uint8_t *len, int n)
{
    uint16_t offs[16];
    int i;
    memset(h->cnt, 0, sizeof h->cnt);
    for (i = 0; i < n; i++) h->cnt[len[i]]++;
    h->cnt[0] = 0;
    offs[1] = 0;
    for (i = 1; i < 15; i++) offs[i + 1] = offs[i] + h->cnt[i];
    for (i = 0; i < n; i++) if (len[i]) h->sym[offs[len[i]]++] = (uint16_t)i;
}
static int huf_dec(inf_t *z, const huf_t *h)
{
    int code = 0, first = 0, index = 0, l;
    for (l = 1; l < 16; l++) {
        code |= (int)inf_bits(z, 1);
        if (z->err) return -1;
        if (code - h->cnt[l] < first) return h->sym[index + (code - first)];
        index += h->cnt[l]; first += h->cnt[l]; first <<= 1; code <<= 1;
    }
    z->err = 1;
    return -1;
}
static const uint16_t LBASE[29] = {3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,35,43,51,59,67,83,99,115,131,163,195,227,258};
static const uint8_t LEXT[29] = {0,0,0,0,0,0,0,0,1,1,1,1,2,2,2,2,3,3,3,3,4,4,4,4,5,5,5,5,0};
static const uint16_t DBASE[30] = {1,2,3,4,5,7,9,13,17,25,33,49,65,97,129,193,257,385,513,769,1025,1537,2049,3073,4097,6145,8193,12289,16385,24577};
static const uint8_t DEXT[30] = {0,0,0,0,1,1,2,2,3,3,4,4,5,5,6,6,7,7,8,8,9,9,10,10,11,11,12,12,13,13};
static int inf_codes(inf_t *z, const huf_t *lh, const huf_t *dh)
{
    for (;;) {
        int sym = huf_dec(z, lh);
        if (sym < 0) return 0;
        if (sym < 256) { if (z->dp >= z->dn) return 0; z->d[z->dp++] = (uint8_t)sym; }
        else if (sym == 256) return 1;
        else {
            uint32_t len, dist;
            int ds;
            sym -= 257;
            if (sym >= 29) return 0;
            len = LBASE[sym] + inf_bits(z, LEXT[sym]);
            ds = huf_dec(z, dh);
            if (ds < 0 || ds >= 30) return 0;
            dist = DBASE[ds] + inf_bits(z, DEXT[ds]);
            if (z->err || dist > z->dp || z->dp + len > z->dn) return 0;
            while (len--) { z->d[z->dp] = z->d[z->dp - dist]; z->dp++; }
        }
    }
}
static int inflate_raw(const uint8_t *s, uint32_t sn, uint8_t *d, uint32_t dn)
{
    inf_t z;
    int last;
    memset(&z, 0, sizeof z);
    z.s = s; z.sn = sn; z.d = d; z.dn = dn;
    do {
        uint32_t type;
        last = (int)inf_bits(&z, 1);
        type = inf_bits(&z, 2);
        if (z.err) return 0;
        if (type == 0) {
            uint32_t len;
            z.bb = 0; z.bc = 0;
            if (z.sp + 4 > z.sn) return 0;
            len = z.s[z.sp] | (z.s[z.sp + 1] << 8);
            z.sp += 4;
            if (z.sp + len > z.sn || z.dp + len > z.dn) return 0;
            memcpy(z.d + z.dp, z.s + z.sp, len); z.sp += len; z.dp += len;
        } else if (type == 1) {
            static huf_t fl, fd;
            static int done;
            if (!done) {
                uint8_t l[288];
                int i;
                for (i = 0; i < 144; i++) l[i] = 8;
                for (; i < 256; i++) l[i] = 9;
                for (; i < 280; i++) l[i] = 7;
                for (; i < 288; i++) l[i] = 8;
                huf_build(&fl, l, 288);
                for (i = 0; i < 30; i++) l[i] = 5;
                huf_build(&fd, l, 30);
                done = 1;
            }
            if (!inf_codes(&z, &fl, &fd)) return 0;
        } else if (type == 2) {
            static const uint8_t ord[19] = {16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15};
            uint8_t l[320];
            huf_t lh, dh;
            int nlen, ndist, ncode, i;
            nlen = (int)inf_bits(&z, 5) + 257; ndist = (int)inf_bits(&z, 5) + 1; ncode = (int)inf_bits(&z, 4) + 4;
            if (z.err || nlen > 286 || ndist > 30) return 0;
            memset(l, 0, sizeof l);
            for (i = 0; i < ncode; i++) l[ord[i]] = (uint8_t)inf_bits(&z, 3);
            huf_build(&lh, l, 19);
            for (i = 0; i < nlen + ndist; ) {
                int sym = huf_dec(&z, &lh), rep, v;
                if (sym < 0) return 0;
                if (sym < 16) { l[i++] = (uint8_t)sym; continue; }
                if (sym == 16) { if (!i) return 0; v = l[i - 1]; rep = 3 + (int)inf_bits(&z, 2); }
                else if (sym == 17) { v = 0; rep = 3 + (int)inf_bits(&z, 3); }
                else { v = 0; rep = 11 + (int)inf_bits(&z, 7); }
                if (i + rep > nlen + ndist) return 0;
                while (rep--) l[i++] = (uint8_t)v;
            }
            huf_build(&lh, l, nlen);
            huf_build(&dh, l + nlen, ndist);
            if (!inf_codes(&z, &lh, &dh)) return 0;
        } else return 0;
        if (z.err) return 0;
    } while (!last);
    return z.dp == dn;
}

/* ---- zip（Battle at Antares の改造のパッケージ）: 手を入れる中のファイルだけ置き換え（無圧縮で）、ほかはそのまま写す
   手の並び: u16 名前の長さ, u8 種類（1 LBX / 2 文の差し替え / 4 LBX の 1 項目 / 5 中身を置き換え /
             6 設定の名前の置き換え / 7 文の上書きの置き換え）, u8 0,
             u32 元の中身の CRC（0 = 問わない）, u32 手の数（5 のときは中身のバイト数）, 名前, 手 */
static void w16(uint8_t *p, uint16_t v) { memcpy(p, &v, 2); }
static void w32(uint8_t *p, uint32_t v) { memcpy(p, &v, 4); }
static uint8_t *zip_apply(const uint8_t *p, uint32_t cnt, const uint8_t *b, uint32_t n, uint32_t *outn)
{
    uint32_t eocd = 0, cdoff, cdsize, ne, i, k, q = 0, cap, cq = 0, ccap;
    uint8_t *o, *cd;
    const uint8_t **mp;
    int found = 0, done = 0;
    if (n < 22) return NULL;
    for (i = n - 22; ; i--) {
        if (b[i] == 'P' && b[i + 1] == 'K' && b[i + 2] == 5 && b[i + 3] == 6) { eocd = i; found = 1; break; }
        if (i == 0 || n - i > 70000) break;
    }
    if (!found) return NULL;
    ne = *(const uint16_t*)(b + eocd + 10);
    cdsize = *(const uint32_t*)(b + eocd + 12);
    cdoff = *(const uint32_t*)(b + eocd + 16);
    if (cdoff + cdsize > eocd) return NULL;
    /* 手を名前で引けるように、手の頭を並べておく */
    mp = (const uint8_t**)calloc(cnt ? cnt : 1, sizeof *mp);
    {
        const uint8_t *r = p;
        for (k = 0; k < cnt; k++) {
            uint16_t nl = *(const uint16_t*)r;
            uint8_t mk = r[2];
            uint32_t c = *(const uint32_t*)(r + 8), j;
            mp[k] = r;
            r += 12 + nl;
            if (mk == 5) r += c;
            else if (mk == 6 || mk == 7) for (j = 0; j < c; j++) r += 4 + *(const uint16_t*)r + *(const uint16_t*)(r + 2);
            else for (j = 0; j < c; j++) { uint8_t op = r[0]; uint32_t len = *(const uint32_t*)(r + 8); r += 12 + (op == 1 ? 0 : len); }
        }
    }
    cap = n + 4096; o = (uint8_t*)malloc(cap);
    ccap = cdsize + 1024; cd = (uint8_t*)malloc(ccap);
    {
        const uint8_t *c = b + cdoff;
        for (i = 0; i < ne; i++) {
            uint16_t flags, method, nl, xl, cl, lnl, lxl;
            uint32_t crc, cs, us, lo, dataoff, ds, wcrc, wsz;
            const uint8_t *name, *data, *m = NULL;
            uint8_t *nb = NULL;
            if (c + 46 > b + cdoff + cdsize || memcmp(c, "PK\1\2", 4)) goto fail;
            flags = *(const uint16_t*)(c + 8); method = *(const uint16_t*)(c + 10);
            crc = *(const uint32_t*)(c + 16); cs = *(const uint32_t*)(c + 20); us = *(const uint32_t*)(c + 24);
            nl = *(const uint16_t*)(c + 28); xl = *(const uint16_t*)(c + 30); cl = *(const uint16_t*)(c + 32);
            lo = *(const uint32_t*)(c + 42);
            name = c + 46;
            if (lo + 30 > n || memcmp(b + lo, "PK\3\4", 4)) goto fail;
            lnl = *(const uint16_t*)(b + lo + 26); lxl = *(const uint16_t*)(b + lo + 28);
            dataoff = lo + 30 + lnl + lxl;
            if (dataoff + cs > n) goto fail;
            data = b + dataoff;
            /* 同じ名前で CRC の合うもの。無ければ CRC を問わない手（CRC 0: 文の置き換え） */
            for (k = 0; k < cnt; k++) {
                uint16_t mnl = *(const uint16_t*)mp[k];
                uint32_t mc0 = *(const uint32_t*)(mp[k] + 4);
                if (mnl != nl || memcmp(mp[k] + 12, name, nl)) continue;
                if (mc0 == crc) { m = mp[k]; break; }
                if (mc0 == 0 && !m) m = mp[k];
            }
            if (m) {
                uint8_t mk = m[2];
                uint32_t mc = *(const uint32_t*)(m + 8), on = 0;
                const uint8_t *ops = m + 12 + nl;
                uint8_t *raw = (uint8_t*)malloc(us + 1);
                int ok = method == 0 ? (cs == us && (memcpy(raw, data, us), 1)) : method == 8 ? inflate_raw(data, cs, raw, us) : 0;
                if (ok && crc32(raw, us) == crc) {
                    if (mk == 1) nb = lbx_apply(&ops, mc, raw, us, &on);
                    else if (mk == 2) nb = splice_apply(&ops, mc, raw, us, &on);
                    else if (mk == 4) nb = raw_apply(&ops, mc, raw, us, &on);
                    else if (mk == 5) { nb = (uint8_t*)malloc(mc + 1); memcpy(nb, ops, mc); on = mc; }
                    else if (mk == 6 || mk == 7) nb = str_apply(ops, mc, mk, raw, us, &on);
                }
                free(raw);
                if (nb) { done++; data = nb; ds = on; wcrc = crc32(nb, on); wsz = on; method = 0; }
                else if (mk < 6) dbg("zip: could not patch %.*s\n", (int)nl, (const char*)name);
            }
            if (!nb) { ds = cs; wcrc = crc; wsz = us; }
            /* 書く: ローカルの頭（データ記述子は使わない）＋中身 */
            if (q + 30 + nl + ds > cap) { cap = (q + 30 + nl + ds) * 2; o = (uint8_t*)realloc(o, cap); }
            memcpy(o + q, "PK\3\4", 4);
            w16(o + q + 4, *(const uint16_t*)(c + 6));
            w16(o + q + 6, (uint16_t)(flags & ~8));
            w16(o + q + 8, method);
            w32(o + q + 10, *(const uint32_t*)(c + 12));
            w32(o + q + 14, wcrc); w32(o + q + 18, ds); w32(o + q + 22, wsz);
            w16(o + q + 26, nl); w16(o + q + 28, 0);
            memcpy(o + q + 30, name, nl);
            memcpy(o + q + 30 + nl, data, ds);
            /* 中央の目録 */
            if (cq + 46 + nl + xl + cl > ccap) { ccap = (cq + 46 + nl + xl + cl) * 2; cd = (uint8_t*)realloc(cd, ccap); }
            memcpy(cd + cq, c, 46 + nl + xl + cl);
            w16(cd + cq + 8, (uint16_t)(flags & ~8)); w16(cd + cq + 10, method);
            w32(cd + cq + 16, wcrc); w32(cd + cq + 20, ds); w32(cd + cq + 24, wsz);
            w32(cd + cq + 42, q);
            cq += 46 + nl + xl + cl;
            q += 30 + nl + ds;
            free(nb);
            c += 46 + nl + xl + cl;
        }
    }
    if (q + cq + 22 > cap) { cap = q + cq + 22; o = (uint8_t*)realloc(o, cap); }
    memcpy(o + q, cd, cq);
    memcpy(o + q + cq, b + eocd, 22);
    w16(o + q + cq + 20, 0);                 /* コメントは付けない */
    w32(o + q + cq + 12, cq); w32(o + q + cq + 16, q);
    *outn = q + cq + 22;
    free(cd); free(mp);
    dbg("zip: %d files patched\n", done);
    if (!done) { free(o); return NULL; }
    return o;
fail:
    free(o); free(cd); free(mp);
    return NULL;
}
/* 'X' 節のとおりに作る（1 LBX、3 zip）。LBX は元の大きさ・CRC が合わなければ作らない。
   zip は名前だけで当て、中のファイルごとに確かめる（パッケージの版が変わっても、変わらない中身と文の置き換えは効く） */
static uint8_t *build_file(const uint8_t *x, uint8_t *b, uint32_t n, uint32_t *outn)
{
    uint32_t kind = *(const uint32_t*)(x + 16) & 0xff, size = *(const uint32_t*)(x + 20), crc = *(const uint32_t*)(x + 24);
    uint32_t cnt = *(const uint32_t*)(x + 28);
    const uint8_t *p = x + 32;
    if (kind == 3) return zip_apply(p, cnt, b, n, outn);
    if (size != n || crc32(b, n) != crc) return NULL;
    if (kind == 1) return lbx_apply(&p, cnt, b, n, outn);
    if (kind == 3) return zip_apply(p, cnt, b, n, outn);
    return NULL;
}

/* ------------------------------------------------------------ ファイルの差し替え（_wfopen） */
typedef FILE *(__cdecl *wfopen_t)(const wchar_t *, const wchar_t *);
static wfopen_t real_wfopen;
static CRITICAL_SECTION g_cs;
#define MAXMEMO 256
typedef struct { wchar_t path[MAX_PATH]; FILETIME t; uint32_t size; wchar_t to[MAX_PATH];
#ifdef BAAJP_REVIEW
    wchar_t en[MAX_PATH];     /* 検査用の版: 英語の版のコピー（無ければ空） */
#endif
} memo_t;
#ifdef BAAJP_REVIEW
static volatile int g_lang;   /* 0 日本語, 1 英語 */
#define LANG_PATH(m) (g_lang && (m)->en[0] ? (m)->en : (m)->to)
#else
#define LANG_PATH(m) ((m)->to)
#endif
static memo_t g_memo[MAXMEMO];
static int g_nmemo;

static const wchar_t *base_name_w(const wchar_t *p)
{
    const wchar_t *b = p, *q;
    for (q = p; *q; q++) if (*q == L'\\' || *q == L'/' || *q == L':') b = q + 1;
    return b;
}
#ifdef BAAJP_REVIEW
/* 検査用の版: 同じファイルの英語の版（'X' の種類に 0x100）があれば、そのコピーも作っておく */
static void review_en_file(memo_t *m, const uint8_t *x, uint8_t *b, uint32_t n, uint32_t crc)
{
    int i;
    for (i = 0; i < g_nfiles; i++) {
        const uint8_t *e = g_files[i];
        uint8_t *o;
        uint32_t on = 0;
        if (!(*(const uint32_t*)(e + 16) & 0x100) || _stricmp((const char*)e, (const char*)x) ||
            *(const uint32_t*)(e + 20) != *(const uint32_t*)(x + 20) || *(const uint32_t*)(e + 24) != *(const uint32_t*)(x + 24)) continue;
        _snwprintf(m->en, MAX_PATH, L"%s\\%08X_%08X_E_%S", g_dirw, g_blob_crc, crc, (const char*)x);
        if (GetFileAttributesW(m->en) != INVALID_FILE_ATTRIBUTES) return;
        o = build_file(e, b, n, &on);
        if (o && write_all_w(m->en, o, on)) { dbg("built %S\n", m->en); free(o); return; }
        free(o);
        m->en[0] = 0;
        return;
    }
}
#endif
/* 差し替えるコピーの場所（無ければ NULL）。初めてのものはここで作る */
static const wchar_t *patched_path(const wchar_t *orig)
{
    const wchar_t *bn = base_name_w(orig);
    char name[32];
    int i, any = 0;
    WIN32_FILE_ATTRIBUTE_DATA fa;
    uint8_t *b, *o;
    uint32_t n, on = 0, crc;
    memo_t *m;
    if (wcslen(bn) >= 16) return NULL;
    for (i = 0; bn[i]; i++) { if (bn[i] > 0x7f) return NULL; name[i] = (char)towupper(bn[i]); }
    name[i] = 0;
    /* HESTRNGS は日本語で大きくなり、ゲームが大きさを確かめるので差し替えない（文の上書き hestrngs.json5 で渡す）*/
    if (!strcmp(name, "HESTRNGS.LBX")) return NULL;
    for (i = 0; i < g_nfiles; i++) if (!_stricmp((const char*)g_files[i], name)) { any = 1; break; }
    if (!any) return NULL;
    if (!GetFileAttributesExW(orig, GetFileExInfoStandard, &fa)) return NULL;
    for (i = 0; i < g_nmemo; i++) {
        m = &g_memo[i];
        if (!_wcsicmp(m->path, orig) && m->size == fa.nFileSizeLow && !memcmp(&m->t, &fa.ftLastWriteTime, sizeof m->t))
            return m->to[0] ? LANG_PATH(m) : NULL;
    }
    if (g_nmemo >= MAXMEMO || wcslen(orig) >= MAX_PATH) return NULL;
    m = &g_memo[g_nmemo++];
    wcscpy(m->path, orig); m->t = fa.ftLastWriteTime; m->size = fa.nFileSizeLow; m->to[0] = 0;
#ifdef BAAJP_REVIEW
    m->en[0] = 0;
#endif
    b = read_all_w(orig, &n);
    if (!b) return NULL;
    crc = crc32(b, n);
    for (i = 0; i < g_nfiles; i++) {
        const uint8_t *x = g_files[i];
        if (_stricmp((const char*)x, name)) continue;
        if (*(const uint32_t*)(x + 16) & 0x100) continue;     /* 検査用の版の英語の版 */
        if (*(const uint32_t*)(x + 16) != 3 && (*(const uint32_t*)(x + 20) != n || *(const uint32_t*)(x + 24) != crc)) continue;
        _snwprintf(m->to, MAX_PATH, L"%s\\%08X_%08X_%S", g_dirw, g_blob_crc, crc, (const char*)x);
#ifdef BAAJP_REVIEW
        review_en_file(m, x, b, n, crc);
#endif
        if (GetFileAttributesW(m->to) != INVALID_FILE_ATTRIBUTES) { free(b); return LANG_PATH(m); }
        o = build_file(x, b, n, &on);
        if (o && write_all_w(m->to, o, on)) { dbg("built %S\n", m->to); free(o); free(b); return LANG_PATH(m); }
        free(o);
        m->to[0] = 0;
        break;
    }
    free(b);
    dbg("no patch for %S (size %u crc %08X)\n", orig, n, crc);
    return NULL;
}
static FILE *__cdecl hook_wfopen(const wchar_t *name, const wchar_t *mode)
{
    const wchar_t *pp;
    FILE *f;
#ifdef BAAJP_TEST
    if (name && g_logon > 1) dbg("wfopen %S (%S)\n", name, mode ? mode : L"");
#endif
    if (!name || !mode || wcschr(mode, L'w') || wcschr(mode, L'a') || wcschr(mode, L'+')) return real_wfopen(name, mode);
    EnterCriticalSection(&g_cs);
    pp = patched_path(name);
    f = pp ? real_wfopen(pp, mode) : NULL;
    LeaveCriticalSection(&g_cs);
    if (pp && g_logon > 1) dbg("open %S -> %S\n", name, pp);
    return f ? f : real_wfopen(name, mode);
}
/* miniz（パッケージの zip を読む）は _wfopen_s で開く */
typedef errno_t (__cdecl *wfopen_s_t)(FILE **, const wchar_t *, const wchar_t *);
static wfopen_s_t real_wfopen_s;
static errno_t __cdecl hook_wfopen_s(FILE **pf, const wchar_t *name, const wchar_t *mode)
{
    const wchar_t *pp;
    errno_t r;
#ifdef BAAJP_TEST
    if (name && g_logon > 1) dbg("wfopen_s %S (%S)\n", name, mode ? mode : L"");
#endif
    if (!pf || !name || !mode || wcschr(mode, L'w') || wcschr(mode, L'a') || wcschr(mode, L'+')) return real_wfopen_s(pf, name, mode);
    EnterCriticalSection(&g_cs);
    pp = patched_path(name);
    r = pp ? real_wfopen_s(pf, pp, mode) : -1;
    LeaveCriticalSection(&g_cs);
    if (pp && g_logon > 1) dbg("open_s %S -> %S\n", name, pp);
    return r == 0 ? r : real_wfopen_s(pf, name, mode);
}

/* ------------------------------------------------------------ antares.dll の中を探す */
static uint8_t *g_base;           /* antares.dll */
static uint8_t *g_text; static size_t g_textn;
static uint8_t *g_rdata; static size_t g_rdatan;

static int sections(void)
{
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS*)(g_base + ((IMAGE_DOS_HEADER*)g_base)->e_lfanew);
    IMAGE_SECTION_HEADER *s = IMAGE_FIRST_SECTION(nt);
    int i;
    for (i = 0; i < nt->FileHeader.NumberOfSections; i++) {
        if (!memcmp(s[i].Name, ".text", 6)) { g_text = g_base + s[i].VirtualAddress; g_textn = s[i].Misc.VirtualSize; }
        if (!memcmp(s[i].Name, ".rdata", 7)) { g_rdata = g_base + s[i].VirtualAddress; g_rdatan = s[i].Misc.VirtualSize; }
    }
    return g_text && g_rdata;
}
/* 関数の範囲（.pdata）。続きの断片なら本体の頭へ */
static uint8_t *func_start(uint8_t *a, uint8_t **end)
{
    DWORD64 ib;
    PRUNTIME_FUNCTION f = RtlLookupFunctionEntry((DWORD64)a, &ib, NULL);
    int guard = 0;
    if (!f) return NULL;
    for (;;) {
        uint8_t *ui = (uint8_t*)ib + (f->UnwindData & ~1u);
        if (!(ui[0] >> 3 & 4) || ++guard > 8) break;          /* UNW_FLAG_CHAININFO */
        {
            uint8_t ncodes = ui[2];
            f = (PRUNTIME_FUNCTION)(ui + 4 + ((ncodes + 1) & ~1) * 2);
        }
    }
    if (end) *end = (uint8_t*)ib + f->EndAddress;
    return (uint8_t*)ib + f->BeginAddress;
}
static uint8_t *find_rdata(const char *s, size_t n)
{
    size_t i;
    for (i = 0; i + n <= g_rdatan; i++) if (!memcmp(g_rdata + i, s, n)) return g_rdata + i;
    return NULL;
}
/* lea r64, [rip+disp] で t を指す命令のある関数 */
static uint8_t *func_refing(uint8_t *t)
{
    size_t i;
    for (i = 0; i + 7 <= g_textn; i++) {
        uint8_t *p = g_text + i;
        if ((p[0] == 0x48 || p[0] == 0x4c) && p[1] == 0x8d && (p[2] & 0xc7) == 0x05 && p + 7 + *(int32_t*)(p + 3) == t)
            return func_start(p, NULL);
    }
    return NULL;
}
/* 関数の中の call rel32 の行き先（関数の頭であるものだけ）*/
static int callees(uint8_t *f, uint8_t **out, int max)
{
    uint8_t *end, *p;
    int n = 0, k;
    if (!func_start(f, &end)) return 0;
    for (p = f; p + 5 <= end; p++) {
        uint8_t *t, *e2;
        if (*p != 0xe8) continue;
        t = p + 5 + *(int32_t*)(p + 1);
        if (t < g_text || t >= g_text + g_textn || func_start(t, &e2) != t) continue;
        for (k = 0; k < n; k++) if (out[k] == t) break;
        if (k == n && n < max) out[n++] = t;
    }
    return n;
}
static int has(uint8_t **a, int n, uint8_t *x) { int i; for (i = 0; i < n; i++) if (a[i] == x) return 1; return 0; }
/* 関数 f を呼ぶ関数（重ならないもの）*/
static int callers(uint8_t *f, uint8_t **out, int max)
{
    size_t i;
    int n = 0;
    for (i = 0; i + 5 <= g_textn; i++) {
        uint8_t *p = g_text + i, *c;
        if (*p != 0xe8 || p + 5 + *(int32_t*)(p + 1) != f) continue;
        c = func_start(p, NULL);
        if (c && !has(out, n, c) && n < max) out[n++] = c;
    }
    return n;
}
static size_t func_size(uint8_t *f) { uint8_t *e; return func_start(f, &e) ? (size_t)(e - f) : 0; }

/* 見つけるもの */
typedef int16_t (__cdecl *pc_t)(int16_t, int16_t, int8_t);
typedef void (__cdecl *pctb_t)(int16_t, int16_t, int8_t, void *);
static pc_t o_pc, o_pna, o_pcc;            /* Print_Character, Print_Character_No_Alias, Print_Character_Clipped */
static pctb_t o_pctb;                      /* Print_Character_To_Bitmap */
static uint8_t *a_pc, *a_pna, *a_pcc, *a_pctb;
static uint8_t *g_fh;                      /* fonts::font_header（s_font）*/
static uint8_t **g_fdata;                  /* fonts::font_data */
#define FH_STYLE_H   0x08
#define FH_CUR_H     0x24
#define FH_SPACING   0x2a
#define FH_WIDTHS    0x2c
#define FH_OFFSETS   0x12c

static int locate(void)
{
    uint8_t *s, *set1[32], *set2[32], *c3[32], *cl[16], *end, *p;
    int n1, n2, n3, ncl, i;
    if (!sections()) return 0;
    if (!(s = find_rdata("Print_Character", 16)) || !(a_pc = func_refing(s))) { dbg("Print_Character not found\n"); return 0; }
    if (!(s = find_rdata("Print_Character_To_Bitmap", 26)) || !(a_pctb = func_refing(s))) { dbg("Print_Character_To_Bitmap not found\n"); return 0; }
    n1 = callees(a_pc, set1, 32);
    n2 = callees(a_pctb, set2, 32);
    /* Print_Character_Clipped: Print_Character から呼ばれ、Print_Character を呼び返すもの */
    for (i = 0; i < n1; i++) {
        if (has(set2, n2, set1[i])) continue;
        n3 = callees(set1[i], c3, 32);
        if (has(c3, n3, a_pc)) { a_pcc = set1[i]; break; }
    }
    if (!a_pcc) { dbg("Print_Character_Clipped not found\n"); return 0; }
    /* Print_Character_No_Alias: Print_Character_Clipped を呼ぶもののうち、Print_Character でない一番小さいもの */
    ncl = callers(a_pcc, cl, 16);
    for (i = 0; i < ncl; i++) {
        if (cl[i] == a_pc) continue;
        if (!a_pna || func_size(cl[i]) < func_size(a_pna)) a_pna = cl[i];
    }
    if (!a_pna) { dbg("Print_Character_No_Alias not found\n"); return 0; }
    /* font_header: Print_Character の lea r12, [rip+disp]、font_data: add r13, [rip+disp] */
    func_start(a_pc, &end);
    for (p = a_pc; p + 7 <= end; p++) {
        if (!g_fh && p[0] == 0x4c && p[1] == 0x8d && (p[2] & 0xc7) == 0x05 && p[2] == 0x25) g_fh = p + 7 + *(int32_t*)(p + 3);
        if (!g_fdata && (p[0] == 0x4c || p[0] == 0x48) && p[1] == 0x03 && (p[2] & 0xc7) == 0x05) g_fdata = (uint8_t**)(p + 7 + *(int32_t*)(p + 3));
    }
    if (!g_fh || !g_fdata) { dbg("font globals not found\n"); return 0; }
    dbg("found: pc %x pna %x pcc %x pctb %x fh %x fdata %x\n", (unsigned)(a_pc - g_base), (unsigned)(a_pna - g_base),
        (unsigned)(a_pcc - g_base), (unsigned)(a_pctb - g_base), (unsigned)(g_fh - g_base), (unsigned)((uint8_t*)g_fdata - g_base));
    return 1;
}

/* 文字の幅を数える所: cmp r8, 1fh; jle → jbe、続く movsx r32, r8 → movzx（0x80 以上も数える）*/
static int patch_width_loops(void)
{
    size_t i;
    int n = 0;
    for (i = 0; i + 12 <= g_textn; i++) {
        uint8_t *p = g_text + i, *q;
        int k, len;
        /* cmp r8, 1Fh（80 F8+r 1F、REX 付きも）| cmp al, 1Fh（3C 1F）*/
        if (p[0] == 0x80 && (p[1] & 0xf8) == 0xf8 && p[2] == 0x1f) len = 3;
        else if ((p[0] & 0xf0) == 0x40 && p[1] == 0x80 && (p[2] & 0xf8) == 0xf8 && p[3] == 0x1f) len = 4;
        else if (p[0] == 0x3c && p[1] == 0x1f) len = 2;
        else continue;
        if (p[len] != 0x7e) continue;
        q = p + len + 2;
        /* 続く 8 バイトの中の movsx r32, r8 で、その先に byte [base+index+2Ch] の読みがあるもの */
        for (k = 0; k < 8; k++) {
            uint8_t *m = q + k, *z;
            int pre = (m[0] & 0xf0) == 0x40 ? 1 : 0, found = 0;
            DWORD op;
            if (m[pre] != 0x0f || m[pre + 1] != 0xbe || (m[pre + 2] & 0xc0) != 0xc0) continue;
            for (z = m + pre + 3; z < m + 24; z++) if (z[0] == 0x2c && (z[-2] & 0xc7) == 0x44) { found = 1; break; }
            if (!found) continue;
            VirtualProtect(p, 32, PAGE_EXECUTE_READWRITE, &op);
            p[len] = 0x76;                 /* jle → jbe */
            m[pre + 1] = 0xb6;             /* movsx → movzx */
            VirtualProtect(p, 32, op, &op);
            FlushInstructionCache(GetCurrentProcess(), p, 32);
            n++;
            break;
        }
    }
    dbg("width loops patched: %d\n", n);
    return n;
}

/* ------------------------------------------------------------ 日本語の字を描く */
#define TMP_CODE 0x7f
static uint8_t g_lead;
static int g_in;                            /* 一時的な字を描いている間（中で呼ばれる字の関数はそのまま通す）*/
static uint8_t g_glyph[16 * 18 + 4];        /* 一時的な字の字形（ゲームの形: 画素 1 バイト、0x81-0xFF = 飛ばす、0x80 = 行の終わり）*/

static int font_no(void)
{
    switch (*(int16_t*)(g_fh + FH_STYLE_H)) {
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
static int char_w(uint8_t c) { return (int8_t)g_fh[FH_WIDTHS + c] + *(int16_t*)(g_fh + FH_SPACING); }

/* 字形 g を一時的な字にする（font_data をこの字形に向ける）。戻す時のために元の値を保つ */
typedef struct { uint8_t *fdata; int8_t w; uint32_t off; int16_t h1, h2; } saved_t;
static int install_tmp(int g, saved_t *sv, int *yoff)
{
    const hfont *hf = &g_hf[font_no()];
    uint16_t rows[16];
    int n = glyph_rows(g, hf->set, rows), y, x, k = 0, w = 0, top = 0;
    while (top < n && !rows[top]) top++;      /* 上の空いた行は飛ばして y をずらす（字形の行の数を減らす）*/
    for (y = top; y < n; y++) {
        int run = 0;
        for (x = 0; x < 16; x++) {
            if (rows[y] & (0x8000 >> x)) {
                while (run > 0) { int r = run > 127 ? 127 : run; g_glyph[k++] = (uint8_t)(0x80 | r); run -= r; }
                g_glyph[k++] = 2;
                if (x + 1 > w) w = x + 1;
            } else run++;
        }
        g_glyph[k++] = 0x80;
    }
    sv->fdata = *g_fdata; sv->w = (int8_t)g_fh[FH_WIDTHS + TMP_CODE]; sv->off = *(uint32_t*)(g_fh + FH_OFFSETS + 4 * TMP_CODE);
    sv->h1 = *(int16_t*)(g_fh + FH_STYLE_H); sv->h2 = *(int16_t*)(g_fh + FH_CUR_H);
    *g_fdata = g_glyph;
    g_fh[FH_WIDTHS + TMP_CODE] = (uint8_t)(w ? w : 1);
    *(uint32_t*)(g_fh + FH_OFFSETS + 4 * TMP_CODE) = 0;
    *(int16_t*)(g_fh + FH_STYLE_H) = (int16_t)(n - top);
    *(int16_t*)(g_fh + FH_CUR_H) = (int16_t)(n - top);
    *yoff = hf->yoff + top;
    return n - top > 0;
}
static void restore_tmp(const saved_t *sv)
{
    *g_fdata = sv->fdata;
    g_fh[FH_WIDTHS + TMP_CODE] = (uint8_t)sv->w;
    *(uint32_t*)(g_fh + FH_OFFSETS + 4 * TMP_CODE) = sv->off;
    *(int16_t*)(g_fh + FH_STYLE_H) = sv->h1;
    *(int16_t*)(g_fh + FH_CUR_H) = sv->h2;
}
#ifdef BAAJP_TEST
static int utf8_enc_t(uint32_t cp, char *o)
{
    if (cp < 0x80) { o[0] = (char)cp; return 1; }
    if (cp < 0x800) { o[0] = (char)(0xc0 | cp >> 6); o[1] = (char)(0x80 | (cp & 0x3f)); return 2; }
    o[0] = (char)(0xe0 | cp >> 12); o[1] = (char)(0x80 | (cp >> 6 & 0x3f)); o[2] = (char)(0x80 | (cp & 0x3f)); return 3;
}
/* 試験用: 描いた字を drawn.txt に書く（影の重ね描きは近くの同じ字を飛ばす。行が変わったら改行）*/
static FILE *g_drawn;
static int g_dx = -1000, g_dy = -1000;
static struct { uint32_t cp; int x, y; } g_ring[24];
static int g_ri;
static void rec(uint32_t cp, int x, int y)
{
    int i;
    char u[4];
    for (i = 0; i < 24; i++)
        if (g_ring[i].cp == cp && abs(g_ring[i].x - x) <= 2 && abs(g_ring[i].y - y) <= 2) return;
    g_ring[g_ri].cp = cp; g_ring[g_ri].x = x; g_ring[g_ri].y = y; g_ri = (g_ri + 1) % 24;
    if (!g_drawn) {
        char p[MAX_PATH];
        wsprintfA(p, "%s\\drawn.txt", g_dir);
        g_drawn = fopen(p, "ab");
        if (!g_drawn) return;
    }
    if (abs(y - g_dy) > 3 || x < g_dx - 2) { fputc('\n', g_drawn); fflush(g_drawn); }
    fwrite(u, 1, (size_t)utf8_enc_t(cp, u), g_drawn);
    g_dx = x; g_dy = y;
}
#define REC(cp, x, y) rec((cp), (x), (y))
#else
#define REC(cp, x, y) ((void)0)
#endif

/* 日本語の字なら 1 を返す（*adv = 次の x）。2 バイト目で字形を一時的な字にして draw を呼ぶ */
typedef void (*draw_fn)(int x, int y, void *ctx);
static int jp_char(uint8_t c, int x, int y, int *adv, draw_fn draw, void *ctx)
{
    if (c == ZW) { *adv = x; g_lead = 0; return 1; }
    if (IS_LEAD(c)) { g_lead = c; *adv = x + char_w(c); return 1; }
    if (IS_TRAIL(c)) {
        /* 1 バイト目は次の 1 バイト目・英数字まで覚えておく（影付きの字は 1 バイト目を何度か描いてから 2 バイト目を描く）*/
        if (g_lead) {
            int g = jp_glyph(g_lead, c), yo;
            saved_t sv;
            if (g >= 0 && install_tmp(g, &sv, &yo)) {
                g_in = 1;
                draw(x - char_w(g_lead), y + yo, ctx);
                REC(g < (int)g_nuni ? g_uni[g] : 0x25a1, x - char_w(g_lead), y);
                g_in = 0;
                restore_tmp(&sv);
            }
        }
        *adv = x + char_w(c);
        return 1;
    }
    if (c >= 0x80) { *adv = x; return 1; }    /* 0x80-0x95（差し込みの記号の残り）は描かない */
    g_lead = 0;
    return 0;
}
static void d_pc(int x, int y, void *ctx) { o_pc((int16_t)x, (int16_t)y, TMP_CODE); }
static void d_pna(int x, int y, void *ctx) { o_pna((int16_t)x, (int16_t)y, TMP_CODE); }
static void d_pcc(int x, int y, void *ctx) { o_pcc((int16_t)x, (int16_t)y, TMP_CODE); }
static void d_pctb(int x, int y, void *ctx) { o_pctb((int16_t)x, (int16_t)y, TMP_CODE, ctx); }

static int16_t __cdecl h_pc(int16_t x, int16_t y, int8_t c)
{
    int adv;
    if (g_in) return o_pc(x, y, c);
    if (jp_char((uint8_t)c, x, y, &adv, d_pc, NULL)) return (int16_t)adv;
    if ((uint8_t)c >= 0x20 && (uint8_t)c < 0x80) REC((uint8_t)c, x, y);
    return o_pc(x, y, c);
}
static int16_t __cdecl h_pna(int16_t x, int16_t y, int8_t c)
{
    int adv;
    if (g_in) return o_pna(x, y, c);
    if (jp_char((uint8_t)c, x, y, &adv, d_pna, NULL)) return (int16_t)adv;
    if ((uint8_t)c >= 0x20 && (uint8_t)c < 0x80) REC((uint8_t)c, x, y);
    return o_pna(x, y, c);
}
static int16_t __cdecl h_pcc(int16_t x, int16_t y, int8_t c)
{
    int adv;
    if (g_in) return o_pcc(x, y, c);
    if (jp_char((uint8_t)c, x, y, &adv, d_pcc, NULL)) return (int16_t)adv;
    if ((uint8_t)c >= 0x20 && (uint8_t)c < 0x80) REC((uint8_t)c, x, y);
    return o_pcc(x, y, c);
}
static void __cdecl h_pctb(int16_t x, int16_t y, int8_t c, void *bmp)
{
    int adv;
    if (g_in) { o_pctb(x, y, c, bmp); return; }
    if (jp_char((uint8_t)c, x, y, &adv, d_pctb, bmp)) return;
    if ((uint8_t)c >= 0x20 && (uint8_t)c < 0x80) REC((uint8_t)c, x, y);
    o_pctb(x, y, c, bmp);
}

/* ------------------------------------------------------------ Godot へ渡す文 */
/* GDExtension: antares_library_init(get_proc_address, library, init) の get_proc_address を包んで、
   string_new_with_utf8_chars* を置き換える */
typedef void *(*gpa_t)(const char *);
typedef uint8_t (*libinit_t)(gpa_t, void *, void *);
typedef void (*sn1_t)(void *, const char *);
typedef void (*sn2_t)(void *, const char *, int64_t);
typedef int64_t (*sn3_t)(void *, const char *, int64_t);
static libinit_t o_libinit;
static gpa_t r_gpa;
static sn1_t r_sn1; static sn2_t r_sn2; static sn3_t r_sn3;

static const uint16_t CP850[128] = {
    0x00C7, 0x00FC, 0x00E9, 0x00E2, 0x00E4, 0x00E0, 0x00E5, 0x00E7, 0x00EA, 0x00EB, 0x00E8, 0x00EF, 0x00EE, 0x00EC, 0x00C4, 0x00C5,
    0x00C9, 0x00E6, 0x00C6, 0x00F4, 0x00F6, 0x00F2, 0x00FB, 0x00F9, 0x00FF, 0x00D6, 0x00DC, 0x00F8, 0x00A3, 0x00D8, 0x00D7, 0x0192,
    0x00E1, 0x00ED, 0x00F3, 0x00FA, 0x00F1, 0x00D1, 0x00AA, 0x00BA, 0x00BF, 0x00AE, 0x00AC, 0x00BD, 0x00BC, 0x00A1, 0x00AB, 0x00BB,
    0x2591, 0x2592, 0x2593, 0x2502, 0x2524, 0x00C1, 0x00C2, 0x00C0, 0x00A9, 0x2563, 0x2551, 0x2557, 0x255D, 0x00A2, 0x00A5, 0x2510,
    0x2514, 0x2534, 0x252C, 0x251C, 0x2500, 0x253C, 0x00E3, 0x00C3, 0x255A, 0x2554, 0x2569, 0x2566, 0x2560, 0x2550, 0x256C, 0x00A4,
    0x00F0, 0x00D0, 0x00CA, 0x00CB, 0x00C8, 0x0131, 0x00CD, 0x00CE, 0x00CF, 0x2518, 0x250C, 0x2588, 0x2584, 0x00A6, 0x00CC, 0x2580,
    0x00D3, 0x00DF, 0x00D4, 0x00D2, 0x00F5, 0x00D5, 0x00B5, 0x00FE, 0x00DE, 0x00DA, 0x00DB, 0x00D9, 0x00FD, 0x00DD, 0x00AF, 0x00B4,
    0x00AD, 0x00B1, 0x2017, 0x00BE, 0x00B6, 0x00A7, 0x00F7, 0x00B8, 0x00B0, 0x00A8, 0x00B7, 0x00B9, 0x00B3, 0x00B2, 0x25A0, 0x00A0,
};
static int cp850_byte(uint32_t cp)
{
    int i;
    if (cp < 0x80) return (int)cp;
    for (i = 0; i < 128; i++) if (CP850[i] == cp) return 0x80 + i;
    return -1;
}
static int utf8_dec(const uint8_t *s, int64_t n, int64_t *i, uint32_t *cp)
{
    uint8_t c = s[*i];
    int k, len;
    if (c < 0x80) { *cp = c; (*i)++; return 1; }
    if (c >= 0xc2 && c <= 0xdf) { len = 2; *cp = c & 0x1f; }
    else if (c >= 0xe0 && c <= 0xef) { len = 3; *cp = c & 0x0f; }
    else if (c >= 0xf0 && c <= 0xf4) { len = 4; *cp = c & 0x07; }
    else return 0;
    if (*i + len > n) return 0;
    for (k = 1; k < len; k++) { if ((s[*i + k] & 0xc0) != 0x80) return 0; *cp = (*cp << 6) | (s[*i + k] & 0x3f); }
    *i += len;
    return 1;
}
static int utf8_enc(uint32_t cp, char *o)
{
    if (cp < 0x80) { o[0] = (char)cp; return 1; }
    if (cp < 0x800) { o[0] = (char)(0xc0 | cp >> 6); o[1] = (char)(0x80 | (cp & 0x3f)); return 2; }
    o[0] = (char)(0xe0 | cp >> 12); o[1] = (char)(0x80 | (cp >> 6 & 0x3f)); o[2] = (char)(0x80 | (cp & 0x3f)); return 3;
}
/* 日本語の字 a と b の間で折り返してよいか（行頭に来てはいけない字・行末に残してはいけない字を除く） */
static int can_break(uint32_t a, uint32_t b)
{
    static const wchar_t no_start[] = L"、。，．・：；？！ー）」』】〕］｝〉》ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ…‥々ゝゞヽヾ";
    static const wchar_t no_end[] = L"（「『【〔［｛〈《";
    const wchar_t *q;
    for (q = no_start; *q; q++) if ((uint32_t)*q == b) return 0;
    for (q = no_end; *q; q++) if ((uint32_t)*q == a) return 0;
    return 1;
}
/* s（UTF-8、n バイト）に日本語の符号があれば直した文を返す（呼んだ方が free）。無ければ NULL */
static char *fix_utf8(const char *s, int64_t n, int64_t *outn)
{
    const uint8_t *u = (const uint8_t*)s;
    int64_t i = 0, j, k = 0;
    int any = 0;
    uint32_t prev = 0;
    char *o;
    if (n < 0) n = (int64_t)strlen(s);
    for (j = 0; j < n; j++) if (u[j] >= 0x80 || u[j] == ZW) { any = 1; break; }
    if (!any) return NULL;
    o = (char*)malloc((size_t)n * 2 + 4);
    any = 0;
    while (i < n) {
        uint32_t cp, cp2;
        int64_t i0 = i, i2;
        int b, b2;
        if (!utf8_dec(u, n, &i, &cp)) { o[k++] = (char)u[i0]; i = i0 + 1; continue; }
        if (cp == ZW) { any = 1; continue; }
        b = cp850_byte(cp);
        if (b >= 0 && IS_LEAD(b)) {
            i2 = i;
            if (i2 < n && utf8_dec(u, n, &i2, &cp2) && (b2 = cp850_byte(cp2)) >= 0 && IS_TRAIL(b2)) {
                uint32_t g = (uint32_t)(b - 0x96) * 64 + (b2 - 0xc0);
                if (g < g_nuni) {
                    /* Godot は日本語の続きを 1 語として扱い、空白でしか折り返さないので、字の後に幅の無い空白
                       （U+200B）を置いて折り返せる所にする。次が閉じ括弧・句読点・小書きの字なら置かない */
                    if (prev && can_break(prev, g_uni[g])) k += utf8_enc(0x200b, o + k);
                    k += utf8_enc(g_uni[g], o + k); i = i2; any = 1; prev = g_uni[g]; continue;
                }
            }
        }
        memcpy(o + k, u + i0, (size_t)(i - i0)); k += i - i0;
        prev = 0;
    }
    if (!any) { free(o); return NULL; }
    o[k] = 0;
    *outn = k;
    return o;
}
static void w_sn1(void *d, const char *s)
{
    int64_t n; char *f = s ? fix_utf8(s, -1, &n) : NULL;
    if (f) { r_sn2 ? r_sn2(d, f, n) : r_sn1(d, f); free(f); } else r_sn1(d, s);
}
static void w_sn2(void *d, const char *s, int64_t len)
{
    int64_t n; char *f = s ? fix_utf8(s, len, &n) : NULL;
    if (f) { r_sn2(d, f, n); free(f); } else r_sn2(d, s, len);
}
static int64_t w_sn3(void *d, const char *s, int64_t len)
{
    int64_t n, r; char *f = s ? fix_utf8(s, len, &n) : NULL;
    if (f) { r = r_sn3(d, f, n); free(f); return r; }
    return r_sn3(d, s, len);
}
static void *w_gpa(const char *name)
{
    void *p = r_gpa(name);
    if (!p || !name) return p;
    if (!strcmp(name, "string_new_with_utf8_chars")) { r_sn1 = (sn1_t)p; if (!r_sn2) r_sn2 = (sn2_t)r_gpa("string_new_with_utf8_chars_and_len"); return (void*)w_sn1; }
    if (!strcmp(name, "string_new_with_utf8_chars_and_len")) { r_sn2 = (sn2_t)p; return (void*)w_sn2; }
    if (!strcmp(name, "string_new_with_utf8_chars_and_len2")) { r_sn3 = (sn3_t)p; return (void*)w_sn3; }
    return p;
}
static uint8_t h_libinit(gpa_t gpa, void *lib, void *init)
{
    r_gpa = gpa;
    dbg("library init\n");
    return o_libinit(w_gpa, lib, init);
}

/* ------------------------------------------------------------ antares.dll の近くに置く場所（rip 相対で届く所）*/
static uint8_t *g_near; static size_t g_nearn, g_nearuse;
static uint8_t *near_alloc(size_t n)
{
    if (!g_near) {
        IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS*)(g_base + ((IMAGE_DOS_HEADER*)g_base)->e_lfanew);
        uintptr_t a = ((uintptr_t)g_base + nt->OptionalHeader.SizeOfImage + 0xffff) & ~(uintptr_t)0xffff;
        int i;
        for (i = 0; i < 16384 && !g_near; i++, a += 0x10000)
            g_near = (uint8_t*)VirtualAlloc((void*)a, 0x100000, MEM_RESERVE | MEM_COMMIT, PAGE_EXECUTE_READWRITE);
        if (!g_near) return NULL;
        g_nearn = 0x100000;
        if ((uintptr_t)g_near - (uintptr_t)g_base > 0x7f000000u) { dbg("near alloc too far\n"); g_near = NULL; return NULL; }
    }
    n = (n + 15) & ~(size_t)15;
    if (g_nearuse + n > g_nearn) return NULL;
    g_nearuse += n;
    return g_near + g_nearuse - n;
}
static void wr(void *dst, const void *src, size_t n)
{
    DWORD op;
    VirtualProtect(dst, n, PAGE_EXECUTE_READWRITE, &op);
    memcpy(dst, src, n);
    VirtualProtect(dst, n, op, &op);
    FlushInstructionCache(GetCurrentProcess(), dst, n);
}

/* ------------------------------------------------------------ antares.dll の中の英文（EXE の文と同じもの）を訳に */
typedef struct { uint8_t *target; uint8_t *site; int kind; } ref_t;   /* kind 0: lea の disp32, 1: 64 ビットの指す値 */
static int ref_cmp(const void *a, const void *b)
{
    uint8_t *x = ((const ref_t*)a)->target, *y = ((const ref_t*)b)->target;
    return x < y ? -1 : x > y ? 1 : 0;
}
/* 決まった長さ（8 の倍数）の欄が並ぶ表の中の文か: 8 の倍数の位置から始まり、2 バイト以上の 0 で埋めた後、
   8 の倍数だけ先に次の文が始まる（例: 船の種類 × 言語の名前の表 char[16]）。ゲームは表の先頭から番号で数えて
   読むので、ここを差し替えると別の訳を読んでしまう */
static int table_entry(const uint8_t *str, size_t le)
{
    const uint8_t *q = str + le, *end = g_rdata + g_rdatan;
    if (((uintptr_t)str & 7) != 0) return 0;
    while (q < end && !*q) q++;
    if (q >= end || q - (str + le) < 2 || ((q - str) & 7) != 0) return 0;
    return *q >= 0x20 && *q < 0x7f;
}
#ifdef BAAJP_REVIEW
/* 検査用の版: 差し替えた所と、元の英文・訳の場所（F12 で向け直す） */
#define NDS 32768
static struct { uint8_t *site, *jp, *en; int kind; } g_ds[NDS];
static int g_nds;
#endif
static void apply_dll_strings(void)
{
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS*)(g_base + ((IMAGE_DOS_HEADER*)g_base)->e_lfanew);
    IMAGE_DATA_DIRECTORY *rd = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_BASERELOC];
    ref_t *refs;
    size_t nref = 0, cap = 1 << 16, i;
    uint32_t cnt, k;
    const uint8_t *p;
    int nstr = 0, nsite = 0;
    if (!g_dstr) return;
    refs = (ref_t*)malloc(cap * sizeof(ref_t));
    /* lea r64, [rip+disp] で .rdata を指すもの */
    for (i = 0; i + 7 <= g_textn; i++) {
        uint8_t *q = g_text + i, *t;
        if ((q[0] & 0xfb) != 0x48 || q[1] != 0x8d || (q[2] & 0xc7) != 0x05) continue;
        t = q + 7 + *(int32_t*)(q + 3);
        if (t < g_rdata || t >= g_rdata + g_rdatan) continue;
        if (nref == cap) { cap *= 2; refs = (ref_t*)realloc(refs, cap * sizeof(ref_t)); }
        refs[nref].target = t; refs[nref].site = q + 3; refs[nref].kind = 0; nref++;
    }
    /* 再配置の表（DIR64）で .rdata を指す値 */
    if (rd->Size) {
        uint8_t *b = g_base + rd->VirtualAddress, *e = b + rd->Size;
        while (b + 8 <= e) {
            uint32_t page = *(uint32_t*)b, sz = *(uint32_t*)(b + 4), j;
            if (sz < 8) break;
            for (j = 8; j + 2 <= sz; j += 2) {
                uint16_t ent = *(uint16_t*)(b + j);
                uint8_t *site, *t;
                if ((ent >> 12) != IMAGE_REL_BASED_DIR64) continue;
                site = g_base + page + (ent & 0xfff);
                t = *(uint8_t**)site;
                if (t < g_rdata || t >= g_rdata + g_rdatan) continue;
                if (nref == cap) { cap *= 2; refs = (ref_t*)realloc(refs, cap * sizeof(ref_t)); }
                refs[nref].target = t; refs[nref].site = site; refs[nref].kind = 1; nref++;
            }
            b += sz;
        }
    }
    qsort(refs, nref, sizeof(ref_t), ref_cmp);
    /* 訳の表を英文の hash で引けるようにする */
    cnt = *(const uint32_t*)g_dstr;
    {
        uint32_t hn = 1;
        const uint8_t **ht;
        while (hn < cnt * 2 + 2) hn <<= 1;
        ht = (const uint8_t**)calloc(hn, sizeof(*ht));
        p = g_dstr + 4;
        for (k = 0; k < cnt; k++) {
            uint16_t le = *(const uint16_t*)p, lj = *(const uint16_t*)(p + 2);
            uint32_t h = crc32(p + 4, le) & (hn - 1);
            while (ht[h]) h = (h + 1) & (hn - 1);
            ht[h] = p;
            p += 4 + le + lj;
        }
        for (i = 0; i < nref; ) {
            uint8_t *str = refs[i].target, *jp = NULL;
            size_t j = i, le = 0;
            uint32_t h;
            while (j < nref && refs[j].target == str) j++;
            while (str + le < g_rdata + g_rdatan && str[le] && le < 0xffff) le++;
            if (le && str + le < g_rdata + g_rdatan && !str[le] && !table_entry(str, le)) {
                for (h = crc32(str, (uint32_t)le) & (hn - 1); ht[h]; h = (h + 1) & (hn - 1)) {
                    const uint8_t *e = ht[h];
                    uint16_t el = *(const uint16_t*)e, lj = *(const uint16_t*)(e + 2);
                    if (el != le || memcmp(e + 4, str, le)) continue;
                    jp = near_alloc((size_t)lj + 1);
                    if (!jp) break;
                    memcpy(jp, e + 4 + el, lj); jp[lj] = 0;
                    nstr++;
                    break;
                }
            }
            for (; jp && i < j; i++) {
#ifdef BAAJP_REVIEW
                if (g_nds < NDS) { g_ds[g_nds].site = refs[i].site; g_ds[g_nds].kind = refs[i].kind; g_ds[g_nds].jp = jp; g_ds[g_nds].en = str; g_nds++; }
#endif
                if (refs[i].kind == 0) {
                    int32_t disp = (int32_t)(jp - (refs[i].site + 4));
                    wr(refs[i].site, &disp, 4);
                } else wr(refs[i].site, &jp, 8);
                nsite++;
            }
            i = j;
        }
        free(ht);
    }
    free(refs);
    dbg("dll strings: %d of %u replaced at %d sites\n", nstr, cnt, nsite);
}

/* ------------------------------------------------------------ 段落（fmtpara）: 折り返しの印 0x1F */
/* 0x1F はこの段落の書式では「文脈を抜ける」命令なので、日本語の折り返しの印として、ここで折り返せる所に記録する */
typedef uint8_t (__cdecl *cmd_t)(char);
typedef void (__cdecl *rbp_t)(char);
static cmd_t o_cmd;
static rbp_t f_rbp;
static uint8_t __cdecl h_cmd(char c)
{
    if ((uint8_t)c == ZW) { f_rbp((char)ZW); return 0; }
    return o_cmd(c);
}
static uint8_t *a_cmd;
/* 段落の行の両端揃え（_Justify_Line_Fully）: 空白の無い行だと字の間を広げる。日本語は 1 字 2 バイトなので
   大きく開くので、日本語の字のある行は広げない（左揃えのまま）。
   Justify_Line（cmp cl,1 / 2 / 3 の振り分け）から、行（line_p）・行の字の並び（first_char_p）・両端揃えの関数を見つける */
typedef void (__cdecl *jfull_t)(int16_t);
static jfull_t o_jfull;
static uint8_t *a_jfull, **g_line_p, **g_first_char_p;
static void __cdecl h_jfull(int16_t extra)
{
    uint8_t *line = *g_line_p, *fc = *g_first_char_p;
    int n, i;
    if (line && fc) {
        n = *(int16_t*)(line + 0xc);
        for (i = 0; i < n && i < 400; i++) if (IS_LEAD(fc[i * 8 + 7])) return;
    }
    o_jfull(extra);
}
static int locate_justify(void)
{
    size_t i;
    for (i = 0; i + 15 <= g_textn; i++) {
        uint8_t *q = g_text + i, *f, *end, *p, *t1, *t3;
        if (q[0] != 0x80 || q[1] != 0xf9 || q[2] != 1 || q[3] != 0x74 || q[5] != 0x80 || q[6] != 0xf9 || q[7] != 2 || q[8] != 0x74 ||
            q[10] != 0x80 || q[11] != 0xf9 || q[12] != 3 || q[13] != 0x74) continue;
        t1 = q + 5 + (int8_t)q[4];
        t3 = q + 15 + (int8_t)q[14];
        if (!(f = func_start(q, &end))) continue;
        for (p = f; p + 7 <= q; p++)                   /* 行: 最初の mov rdx, [rip+disp] */
            if (p[0] == 0x48 && p[1] == 0x8b && p[2] == 0x15) { g_line_p = (uint8_t**)(p + 7 + *(int32_t*)(p + 3)); break; }
        if (t1[0] == 0x48 && t1[1] == 0x8b && t1[2] == 0x15) g_first_char_p = (uint8_t**)(t1 + 7 + *(int32_t*)(t1 + 3));
        if (t3[0] == 0x0f && t3[1] == 0xbf && t3[2] == 0xc8 && t3[3] == 0xe9) a_jfull = t3 + 8 + *(int32_t*)(t3 + 4);
        if (g_line_p && g_first_char_p && a_jfull) {
            dbg("justify: %x line %x chars %x\n", (unsigned)(a_jfull - g_base), (unsigned)((uint8_t*)g_line_p - g_base), (unsigned)((uint8_t*)g_first_char_p - g_base));
            return 1;
        }
        g_line_p = NULL; g_first_char_p = NULL; a_jfull = NULL;
    }
    dbg("justify not found\n");
    return 0;
}

static int locate_fmtpara(void)
{
    uint8_t *s = find_rdata("FRTXYSHVPIMOC^=", 16), *pf, *cl[8], *end, *q;
    int n;
    if (!s || !(pf = func_refing(s))) { dbg("fmtpara: Process_Function not found\n"); return 0; }
    n = callers(pf, cl, 8);
    if (n != 1) { dbg("fmtpara: Process_Command callers %d\n", n); return 0; }
    a_cmd = cl[0];
    func_start(a_cmd, &end);
    for (q = a_cmd; q + 10 <= end; q++)          /* mov ecx, 8; call Record_Break_Position */
        if (q[0] == 0xb9 && *(uint32_t*)(q + 1) == 8 && q[5] == 0xe8) { f_rbp = (rbp_t)(q + 10 + *(int32_t*)(q + 6)); break; }
    if (!f_rbp) { dbg("fmtpara: Record_Break_Position not found\n"); return 0; }
    dbg("fmtpara: cmd %x rbp %x\n", (unsigned)(a_cmd - g_base), (unsigned)((uint8_t*)f_rbp - g_base));
    return 1;
}

/* ------------------------------------------------------------ BILL の段落: 折り返しの印 0x1F でも折り返す */
/* _Print_Paragraph_Bill の「空白なら折り返せる所に記録して空白を写す」所の前に、0x1F なら記録だけして次の字へ進む道を足す。
   形（レジスタ）がこの版と同じときだけ（違えば何もしない。折り返しが空白だけになる）*/
static void patch_bill_wrap(void)
{
    /* cmp al,20h; je SP(short); cmp al,8; je (near) */
    static const uint8_t head[] = {0x3c, 0x20, 0x74};
    /* SP: movsx ax,[rsi+4Ch]; mov r9d,edi; mov ecx,edx; mov r8d,20h; add r10d,eax; mov eax,20h; movsx r11,dx; add edi,1; add edx,1;
           add r10w,[rsi+2Ah]; mov [rsp+r11+50h],al; movsx rax,di; mov r11d,ebx; movzx eax,byte [r15+rax]; test al,al; jne LOOP */
    static const uint8_t sp[] = {0x66,0x0f,0xbe,0x46,0x4c, 0x41,0x89,0xf9, 0x89,0xd1, 0x41,0xb8,0x20,0,0,0, 0x41,0x01,0xc2, 0xb8,0x20,0,0,0,
        0x4c,0x0f,0xbf,0xda, 0x83,0xc7,0x01, 0x83,0xc2,0x01, 0x66,0x44,0x03,0x56,0x2a, 0x42,0x88,0x44,0x1c,0x50,
        0x48,0x0f,0xbf,0xc7, 0x41,0x89,0xdb, 0x41,0x0f,0xb6,0x04,0x07, 0x84,0xc0, 0x75};
    size_t i;
    for (i = 0; i + 64 <= g_textn; i++) {
        uint8_t *q = g_text + i, *spp, *loop, *endp, *stub, *k;
        if (memcmp(q, head, 3) || q[4] != 0x3c || q[5] != 0x08 || q[6] != 0x0f || q[7] != 0x84) continue;
        spp = q + 4 + (int8_t)q[3];
        if (memcmp(spp, sp, sizeof sp)) continue;
        loop = spp + sizeof sp + 1 + (int8_t)spp[sizeof sp];
        endp = spp + sizeof sp + 1;
        stub = near_alloc(128);
        if (!stub) return;
        k = stub;
#define B(x) (*k++ = (uint8_t)(x))
#define JABS(t) do { B(0xff); B(0x25); *(int32_t*)k = 0; k += 4; *(uint64_t*)k = (uint64_t)(uintptr_t)(t); k += 8; } while (0)
        /* cmp al,20h; jne +14; jmp [SP] */
        B(0x3c); B(0x20); B(0x75); B(14); JABS(spp);
        /* cmp al,1Fh; je ZW(+16) */
        B(0x3c); B(0x1f); B(0x74); B(16);
        /* cmp al,8; jmp [q+6]（元の je の所。フラグは cmp al,8 のもの）*/
        B(0x3c); B(0x08); JABS(q + 6);
        /* ZW: mov r9d,edi; mov ecx,edx; mov r8d,20h; add edi,1; movsx rax,di; mov r11d,ebx; movzx eax,byte [r15+rax]; test al,al */
        memcpy(k, sp + 5, 11); k += 11;
        memcpy(k, sp + 28, 3); k += 3;
        memcpy(k, sp + 44, 14); k += 14;
        /* jne +14; jmp [END]; jmp [LOOP] */
        B(0x75); B(14); JABS(endp); JABS(loop);
#undef B
#undef JABS
        {
            uint8_t j[6];
            j[0] = 0xe9; *(int32_t*)(j + 1) = (int32_t)(stub - (q + 5)); j[5] = 0x90;
            wr(q, j, 6);     /* cmp al,20h; je; cmp al,8 の 6 バイト → jmp stub; nop */
        }
        dbg("bill wrap patched at %x, stub %p\n", (unsigned)(q - g_base), stub);
#ifdef BAAJP_TEST
        { uint8_t *z; dbg("  stub:"); for (z = stub; z < k; z++) dbg(" %02x", *z); dbg("\n  site:"); for (z = q; z < q + 12; z++) dbg(" %02x", *z); dbg("\n"); }
#endif
        return;
    }
    dbg("bill wrap: pattern not found\n");
}

/* ------------------------------------------------------------ 取り付け */
static int hook_iat(HMODULE m, const char *fn, void *hook, void **orig)
{
    uint8_t *b = (uint8_t*)m;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS*)(b + ((IMAGE_DOS_HEADER*)b)->e_lfanew);
    IMAGE_DATA_DIRECTORY *dd = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    IMAGE_IMPORT_DESCRIPTOR *imp = (IMAGE_IMPORT_DESCRIPTOR*)(b + dd->VirtualAddress);
    for (; imp->Name; imp++) {
        IMAGE_THUNK_DATA *nt2 = (IMAGE_THUNK_DATA*)(b + imp->OriginalFirstThunk), *ft = (IMAGE_THUNK_DATA*)(b + imp->FirstThunk);
        for (; nt2->u1.AddressOfData; nt2++, ft++) {
            IMAGE_IMPORT_BY_NAME *ibn;
            DWORD op;
            if (IMAGE_SNAP_BY_ORDINAL(nt2->u1.Ordinal)) continue;
            ibn = (IMAGE_IMPORT_BY_NAME*)(b + nt2->u1.AddressOfData);
            if (strcmp((const char*)ibn->Name, fn)) continue;
            VirtualProtect(&ft->u1.Function, sizeof(void*), PAGE_READWRITE, &op);
            *orig = (void*)ft->u1.Function;
            ft->u1.Function = (ULONGLONG)(uintptr_t)hook;
            VirtualProtect(&ft->u1.Function, sizeof(void*), op, &op);
            return 1;
        }
    }
    return 0;
}
#ifdef BAAJP_TEST
/* 試験用: 例外の場所を記録する */
static LONG CALLBACK veh(EXCEPTION_POINTERS *e)
{
    DWORD c = e->ExceptionRecord->ExceptionCode;
    uint8_t *a = (uint8_t*)e->ExceptionRecord->ExceptionAddress;
    if (c == 0xc0000005 || c == 0xc000001d || c == 0xc0000096 || c == 0xc0000409 || c == 0xc00000fd)
        dbg("EXCEPTION %08X at %p (antares+%llx) rip-rel near %p\n", c, a, (unsigned long long)(a - g_base), g_near);
    if (c == 0xc0000005) {
        CONTEXT *x = e->ContextRecord;
        int i;
        dbg("  av %llu addr %llx rax %llx rcx %llx rdx %llx rdi %llx r15 %llx rsp %llx\n", (unsigned long long)e->ExceptionRecord->ExceptionInformation[0],
            (unsigned long long)e->ExceptionRecord->ExceptionInformation[1], x->Rax, x->Rcx, x->Rdx, x->Rdi, x->R15, x->Rsp);
        if (a >= g_near && a < g_near + g_nearuse) { dbg("  bytes:"); for (i = -16; i < 16; i++) dbg(" %02x", a[i]); dbg("\n"); }
    }
    return EXCEPTION_CONTINUE_SEARCH;
}
static int sw(const char *n) { char v[8]; return GetEnvironmentVariableA(n, v, sizeof v) > 0; }
#else
#define sw(n) 0
#endif
static int mh(uint8_t *target, void *hook, void **orig)
{
    return target && MH_CreateHook(target, hook, orig) == MH_OK && MH_EnableHook(target) == MH_OK;
}

#ifdef BAAJP_REVIEW
#include "review.inc"
#endif
static void init(HMODULE self)
{
    char v[16];
    wchar_t la[MAX_PATH];
    void *lib;
    g_logon = GetEnvironmentVariableA("BAA_JP_LOG", v, sizeof v) > 0 ? (v[0] == '2' ? 2 : 1) : 0;
    if (GetEnvironmentVariableW(L"LOCALAPPDATA", la, MAX_PATH) == 0) return;
    _snwprintf(g_dirw, MAX_PATH, L"%s\\MOO2_JP", la); CreateDirectoryW(g_dirw, NULL);
    _snwprintf(g_dirw, MAX_PATH, L"%s\\MOO2_JP\\baa", la); CreateDirectoryW(g_dirw, NULL);
    WideCharToMultiByte(CP_ACP, 0, g_dirw, -1, g_dir, MAX_PATH, NULL, NULL);
    if (GetEnvironmentVariableA("BAA_JP_OFF", v, sizeof v) > 0) return;
    g_base = (uint8_t*)GetModuleHandleA("antares.dll");
    if (!g_base) { dbg("antares.dll not loaded\n"); return; }
    if (!load_blob(self)) { dbg("bad patch data\n"); return; }
    if (!locate()) return;
    InitializeCriticalSection(&g_cs);
    if (!hook_iat((HMODULE)g_base, "_wfopen", (void*)hook_wfopen, (void**)&real_wfopen)) { dbg("_wfopen import not found\n"); return; }
    if (!hook_iat((HMODULE)g_base, "_wfopen_s", (void*)hook_wfopen_s, (void**)&real_wfopen_s)) dbg("_wfopen_s import not found\n");
    patch_width_loops();
#ifdef BAAJP_TEST
    AddVectoredExceptionHandler(1, veh);
#endif
    if (!sw("BAA_JP_NO_D")) apply_dll_strings();
    if (!sw("BAA_JP_NO_BILL")) patch_bill_wrap();
    if (MH_Initialize() != MH_OK) return;
    if (!mh(a_pc, (void*)h_pc, (void**)&o_pc) || !mh(a_pna, (void*)h_pna, (void**)&o_pna) ||
        !mh(a_pcc, (void*)h_pcc, (void**)&o_pcc) || !mh(a_pctb, (void*)h_pctb, (void**)&o_pctb)) { dbg("hook failed\n"); return; }
    if (locate_justify() && !mh(a_jfull, (void*)h_jfull, (void**)&o_jfull)) dbg("justify hook failed\n");
    if (!sw("BAA_JP_NO_FMT") && locate_fmtpara() && !mh(a_cmd, (void*)h_cmd, (void**)&o_cmd)) dbg("fmtpara hook failed\n");
    lib = (void*)GetProcAddress((HMODULE)g_base, "antares_library_init");
    if (!mh((uint8_t*)lib, (void*)h_libinit, (void**)&o_libinit)) dbg("library init hook failed\n");
    dbg("BaA JP patch active, blob %08X, %d files\n", g_blob_crc, g_nfiles);
#ifdef BAAJP_REVIEW
    review_init();
#endif
}

BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID res)
{
    if (reason == DLL_PROCESS_ATTACH) {
        wchar_t exe[MAX_PATH];
        const wchar_t *bn;
        DisableThreadLibraryCalls(h);
        proxy_init();
        GetModuleFileNameW(NULL, exe, MAX_PATH);
        bn = base_name_w(exe);
        if (!_wcsicmp(bn, L"antares-godot.exe")) init(h);
    }
    return TRUE;
}
