// 日本語化（非公式）。jp.h を見てください。
// ファイルの作り直しと字の描き方は、マスター・オブ・オリオン2 日本語化パッチ（Battle at Antares 用 version.dll）と同じ。
#include "pch.h"

#include "game/jp.h"
#include "game/fonts.h"

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <wchar.h>
#include <wctype.h>
#include <cstdarg>

namespace {

// ------------------------------------------------------------ 記録（環境変数 O2JP_LOG=1）
wchar_t g_dirw[MAX_PATH];
char g_dir[MAX_PATH];
FILE* g_log;
int g_logon;
bool g_active;
void dbg(const char* fmt, ...)
{
    va_list ap;
    if (!g_logon) return;
    if (!g_log) {
        wchar_t p[MAX_PATH];
        _snwprintf(p, MAX_PATH, L"%s\\log.txt", g_dirw);
        g_log = _wfopen(p, L"a");
        if (!g_log) return;
    }
    va_start(ap, fmt);
    vfprintf(g_log, fmt, ap);
    va_end(ap);
    fflush(g_log);
}

// ------------------------------------------------------- パッチデータ（マスター・オブ・オリオン2 日本語化パッチと同じ形）
//  'G' 字形, 'H' 字体ごとの描き方, 'X' ファイルの書き換え, 'U' 字の番号 → Unicode（u32 件数, u16[]）
//  'D' EXE の文: u32 件数, {u16 英文の長さ, u16 訳の長さ, 英文, 訳}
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
static const uint8_t *g_dstr, *g_ostr;
#define IS_LEAD(c) ((c) >= 0x96 && (c) <= 0xbf)
#define IS_TRAIL(c) ((c) >= 0xc0)
#define ZW 0x1f

static uint32_t crc32(const uint8_t *p, uint32_t n)
{
    uint32_t c = 0xffffffffu, k;
    while (n--) { c ^= *p++; for (k = 0; k < 8; k++) c = (c >> 1) ^ (0xedb88320u & (0u - (c & 1))); }
    return ~c;
}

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
} memo_t;
#define LANG_PATH(m) ((m)->to)
static memo_t g_memo[MAXMEMO];
static int g_nmemo;

static const wchar_t *base_name_w(const wchar_t *p)
{
    const wchar_t *b = p, *q;
    for (q = p; *q; q++) if (*q == L'\\' || *q == L'/' || *q == L':') b = q + 1;
    return b;
}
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
    b = read_all_w(orig, &n);
    if (!b) return NULL;
    crc = crc32(b, n);
    for (i = 0; i < g_nfiles; i++) {
        const uint8_t *x = g_files[i];
        if (_stricmp((const char*)x, name)) continue;
        if (*(const uint32_t*)(x + 16) & 0x100) continue;     /* 検査用の版の英語の版 */
        if (*(const uint32_t*)(x + 16) != 3 && (*(const uint32_t*)(x + 20) != n || *(const uint32_t*)(x + 24) != crc)) continue;
        _snwprintf(m->to, MAX_PATH, L"%s\\%08X_%08X_%S", g_dirw, g_blob_crc, crc, (const char*)x);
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

// data/japanese.bin を読む（EXE と同じ所の data フォルダ）
uint8_t* g_blob_mem;
wchar_t g_exedir[MAX_PATH];
int load_blob()
{
    wchar_t exe[MAX_PATH], path[MAX_PATH], *sl;
    const uint8_t *p, *end;
    uint32_t ns, i, n = 0;
    GetModuleFileNameW(NULL, exe, MAX_PATH);
    sl = wcsrchr(exe, L'\\');
    if (sl) *sl = 0;
    wcscpy_s(g_exedir, exe);
    _snwprintf(path, MAX_PATH, L"%s\\data\\japanese.bin", exe);
    g_blob_mem = read_all_w(path, &n);
    if (!g_blob_mem) { dbg("no data\\japanese.bin\n"); return 0; }
    g_blob = g_blob_mem;
    g_blob_len = n;
    if (g_blob_len < 8 || memcmp(g_blob, "MO2J", 4)) return 0;
    g_blob_crc = crc32(g_blob, g_blob_len) ^ 0x2u;    // 末尾の数 = このコードの版
    ns = *(const uint32_t*)(g_blob + 4);
    p = g_blob + 8; end = g_blob + g_blob_len;
    for (i = 0; i < ns && p + 5 <= end; i++) {
        uint8_t t = p[0];
        uint32_t len = *(const uint32_t*)(p + 1);
        const uint8_t* d = p + 5;
        if (t == 'G') { g_nglyph = *(const uint32_t*)d; g_glyphs = d + 4; }
        else if (t == 'H') g_hf = (const hfont*)d;
        else if (t == 'U') { g_nuni = *(const uint32_t*)d; g_uni = (const uint16_t*)(d + 4); }
        else if (t == 'D') g_dstr = d;
        else if (t == 'O') g_ostr = d;
        else if (t == 'X' && g_nfiles < MAXFILES) g_files[g_nfiles++] = d;
        p = d + len;
    }
    return g_hf != NULL && g_glyphs != NULL && g_nfiles > 0 && g_uni != NULL;
}

// ------------------------------------------------------------ 日本語の字を描く
constexpr uint8_t TMP_CODE = 0x7f;
uint8_t g_lead;
int g_in;                           // 一時的な字を描いている間（中で呼ばれる字の関数はそのまま通す）
uint8_t g_glyph[16 * 18 + 4];       // 一時的な字の字形（ゲームの形: 画素 1 バイト、0x81-0xFF = 飛ばす、0x80 = 行の終わり）

int font_no()
{
    switch (fonts::font_header.font_style_height) {
    case 6: return 0;
    case 9: return 1;
    case 12: return 2;
    case 13: return 3;
    case 15: return 4;
    case 23: return 5;
    default: return 6;
    }
}
int jp_glyph(uint8_t lead, uint8_t trail)
{
    uint32_t g = (uint32_t)(lead - 0x96) * 64 + (trail - 0xc0);
    return g < g_nglyph ? (int)g : -1;
}
int glyph_rows(int g, int set, uint16_t* rows)
{
    const uint8_t* p = g_glyphs + (uint32_t)g * GLYPH_SIZE;
    int n, i;
    if (set == 0) { for (i = 0; i < 8; i++) rows[i] = (uint16_t)(p[i] << 8); return 8; }
    if (set == 1) { p += 8; n = 12; }
    else if (set == 2) { p += 8 + 24; n = 14; }
    else { p += 8 + 24 + 28; n = 16; }
    for (i = 0; i < n; i++) rows[i] = ((const uint16_t*)p)[i];
    return n;
}
int char_w(uint8_t c) { return fonts::font_header.font_style_widths[c] + fonts::font_header.font_style_spacing; }

// 今の字の形で、英字の本体に使う色の番号（'H' の画素でいちばん多いもの。分野名の帯などは暗い色で描く）
uint8_t main_color()
{
    s_font& fh = fonts::font_header;
    int cnt[0x80] = {0}, rows = 0, best = 2, i;
    const uint8_t* p;
    if (!fonts::font_data) return 2;
    p = (const uint8_t*)fonts::font_data + fh.font_style_offsets['H'];
    for (i = 0; i < 1024 && rows < fh.current_height; i++) {
        uint8_t b = p[i];
        if (b == 0x80) rows++;
        else if (b && b < 0x80) cnt[b]++;
    }
    for (i = 1; i < 0x80; i++) if (cnt[i] > cnt[best]) best = i;
    return (uint8_t)best;
}

// 字形 g を一時的な字にする（font_data をこの字形に向ける）。戻す時のために元の値を保つ
struct saved_t { uint8_t* fdata; int8_t w; uint32_t off; int16_t h1, h2; };
int install_tmp(int g, saved_t* sv, int* yoff)
{
    s_font& fh = fonts::font_header;
    const hfont* hf = &g_hf[font_no()];
    uint16_t rows[16];
    int n = glyph_rows(g, hf->set, rows), y, x, k = 0, w = 0, top = 0;
    const uint8_t col = main_color();
    while (top < n && !rows[top]) top++;      // 上の空いた行は飛ばして y をずらす（字形の行の数を減らす）
    for (y = top; y < n; y++) {
        int run = 0;
        for (x = 0; x < 16; x++) {
            if (rows[y] & (0x8000 >> x)) {
                while (run > 0) { int r = run > 127 ? 127 : run; g_glyph[k++] = (uint8_t)(0x80 | r); run -= r; }
                g_glyph[k++] = col;
                if (x + 1 > w) w = x + 1;
            } else run++;
        }
        g_glyph[k++] = 0x80;
    }
    sv->fdata = fonts::font_data; sv->w = fh.font_style_widths[TMP_CODE]; sv->off = fh.font_style_offsets[TMP_CODE];
    sv->h1 = fh.font_style_height; sv->h2 = fh.current_height;
    fonts::font_data = g_glyph;
    fh.font_style_widths[TMP_CODE] = (int8_t)(w ? w : 1);
    fh.font_style_offsets[TMP_CODE] = 0;
    fh.font_style_height = (int16_t)(n - top);
    fh.current_height = (int16_t)(n - top);
    *yoff = hf->yoff + top;
    return n - top > 0;
}
void restore_tmp(const saved_t* sv)
{
    s_font& fh = fonts::font_header;
    fonts::font_data = sv->fdata;
    fh.font_style_widths[TMP_CODE] = sv->w;
    fh.font_style_offsets[TMP_CODE] = sv->off;
    fh.font_style_height = sv->h1;
    fh.current_height = sv->h2;
}

#ifdef O2JP_TEST
int utf8_enc_t(uint32_t cp, char* o)
{
    if (cp < 0x80) { o[0] = (char)cp; return 1; }
    if (cp < 0x800) { o[0] = (char)(0xc0 | cp >> 6); o[1] = (char)(0x80 | (cp & 0x3f)); return 2; }
    o[0] = (char)(0xe0 | cp >> 12); o[1] = (char)(0x80 | (cp >> 6 & 0x3f)); o[2] = (char)(0x80 | (cp & 0x3f)); return 3;
}
// 試験用: 描いた字を drawn.txt に書く（影の重ね描きは近くの同じ字を飛ばす。行が変わったら改行）
FILE* g_drawn;
int g_dx = -1000, g_dy = -1000;
struct { uint32_t cp; int x, y; } g_ring[24];
int g_ri;
void rec(uint32_t cp, int x, int y)
{
    char u[4];
    for (int i = 0; i < 24; i++)
        if (g_ring[i].cp == cp && abs(g_ring[i].x - x) <= 2 && abs(g_ring[i].y - y) <= 2) return;
    g_ring[g_ri].cp = cp; g_ring[g_ri].x = x; g_ring[g_ri].y = y; g_ri = (g_ri + 1) % 24;
    if (!g_drawn) {
        char d[MAX_PATH];
        if (GetEnvironmentVariableA("O2JP_TEST", d, MAX_PATH) == 0) return;
        strcat_s(d, "\\drawn.txt");
        g_drawn = fopen(d, "ab");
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

void draw_tmp(jp::e_draw which, int x, int y, void* bmp)
{
    switch (which) {
    case jp::DRAW_PC: fonts::Print_Character((int16_t)x, (int16_t)y, (int8_t)TMP_CODE); break;
    case jp::DRAW_PNA: fonts::Print_Character_No_Alias((int16_t)x, (int16_t)y, (char)TMP_CODE); break;
    case jp::DRAW_PCC: fonts::Print_Character_Clipped((int16_t)x, (int16_t)y, (int8_t)TMP_CODE); break;
    case jp::DRAW_PCTB: fonts::Print_Character_To_Bitmap((int16_t)x, (int16_t)y, (char)TMP_CODE, (s_animation_header*)bmp); break;
    }
}

// ------------------------------------------------------------ EXE の中の英文を訳に
uint8_t* g_base;
uint8_t* g_text; size_t g_textn;
uint8_t* g_rdata; size_t g_rdatan;
int sections()
{
    IMAGE_NT_HEADERS* nt = (IMAGE_NT_HEADERS*)(g_base + ((IMAGE_DOS_HEADER*)g_base)->e_lfanew);
    IMAGE_SECTION_HEADER* s = IMAGE_FIRST_SECTION(nt);
    for (int i = 0; i < nt->FileHeader.NumberOfSections; i++) {
        if (!memcmp(s[i].Name, ".text", 6)) { g_text = g_base + s[i].VirtualAddress; g_textn = s[i].Misc.VirtualSize; }
        if (!memcmp(s[i].Name, ".rdata", 7)) { g_rdata = g_base + s[i].VirtualAddress; g_rdatan = s[i].Misc.VirtualSize; }
    }
    return g_text && g_rdata;
}
// EXE の近くに置く場所（rip 相対で届く所）
uint8_t* g_near; size_t g_nearn, g_nearuse;
uint8_t* near_alloc(size_t n)
{
    if (!g_near) {
        IMAGE_NT_HEADERS* nt = (IMAGE_NT_HEADERS*)(g_base + ((IMAGE_DOS_HEADER*)g_base)->e_lfanew);
        uintptr_t a = ((uintptr_t)g_base + nt->OptionalHeader.SizeOfImage + 0xffff) & ~(uintptr_t)0xffff;
        for (int i = 0; i < 16384 && !g_near; i++, a += 0x10000)
            g_near = (uint8_t*)VirtualAlloc((void*)a, 0x100000, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
        if (!g_near) return NULL;
        g_nearn = 0x100000;
        if ((uintptr_t)g_near - (uintptr_t)g_base > 0x7f000000u) { dbg("near alloc too far\n"); g_near = NULL; return NULL; }
    }
    n = (n + 15) & ~(size_t)15;
    if (g_nearuse + n > g_nearn) return NULL;
    g_nearuse += n;
    return g_near + g_nearuse - n;
}
void wr(void* dst, const void* src, size_t n)
{
    DWORD op;
    VirtualProtect(dst, n, PAGE_EXECUTE_READWRITE, &op);
    memcpy(dst, src, n);
    VirtualProtect(dst, n, op, &op);
    FlushInstructionCache(GetCurrentProcess(), dst, n);
}
struct ref_t { uint8_t* target; uint8_t* site; int kind; };   // kind 0: lea の disp32, 1: 64 ビットの指す値
// 決まった長さ（8 の倍数）の欄が並ぶ表の中の文か（表の先頭から番号で数えて読むので差し替えない）
int table_entry(const uint8_t* str, size_t le)
{
    const uint8_t *q = str + le, *end = g_rdata + g_rdatan;
    if (((uintptr_t)str & 7) != 0) return 0;
    while (q < end && !*q) q++;
    if (q >= end || q - (str + le) < 2 || ((q - str) & 7) != 0) return 0;
    return *q >= 0x20 && *q < 0x7f;
}
void apply_exe_strings()
{
    IMAGE_NT_HEADERS* nt = (IMAGE_NT_HEADERS*)(g_base + ((IMAGE_DOS_HEADER*)g_base)->e_lfanew);
    IMAGE_DATA_DIRECTORY* rd = &nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_BASERELOC];
    ref_t* refs;
    size_t nref = 0, cap = 1 << 16, i;
    uint32_t cnt, k;
    const uint8_t* p;
    int nstr = 0, nsite = 0;
    if (!g_dstr || !sections()) return;
    refs = (ref_t*)malloc(cap * sizeof(ref_t));
    // lea r64, [rip+disp] で .rdata を指すもの
    for (i = 0; i + 7 <= g_textn; i++) {
        uint8_t *q = g_text + i, *t;
        if ((q[0] & 0xfb) != 0x48 || q[1] != 0x8d || (q[2] & 0xc7) != 0x05) continue;
        t = q + 7 + *(int32_t*)(q + 3);
        if (t < g_rdata || t >= g_rdata + g_rdatan) continue;
        if (nref == cap) { cap *= 2; refs = (ref_t*)realloc(refs, cap * sizeof(ref_t)); }
        refs[nref].target = t; refs[nref].site = q + 3; refs[nref].kind = 0; nref++;
    }
    // 再配置の表（DIR64）で .rdata を指す値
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
    std::sort(refs, refs + nref, [](const ref_t& a, const ref_t& b) { return a.target < b.target; });
    cnt = *(const uint32_t*)g_dstr;
    {
        uint32_t hn = 1;
        const uint8_t** ht;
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
            uint8_t *str = refs[i].target, *jpstr = NULL;
            size_t j = i, le = 0;
            uint32_t h;
            while (j < nref && refs[j].target == str) j++;
            while (str + le < g_rdata + g_rdatan && str[le] && le < 0xffff) le++;
            if (le && str + le < g_rdata + g_rdatan && !str[le] && !table_entry(str, le)) {
                for (h = crc32(str, (uint32_t)le) & (hn - 1); ht[h]; h = (h + 1) & (hn - 1)) {
                    const uint8_t* e = ht[h];
                    uint16_t el = *(const uint16_t*)e, lj = *(const uint16_t*)(e + 2);
                    if (el != le || memcmp(e + 4, str, le)) continue;
                    jpstr = near_alloc((size_t)lj + 1);
                    if (!jpstr) break;
                    memcpy(jpstr, e + 4 + el, lj); jpstr[lj] = 0;
                    nstr++;
#ifdef O2JP_TEST
                    dbg("  str %d (%d refs): %s\n", nstr, (int)(j - i), (const char*)str);
                    { char lim[16]; if (GetEnvironmentVariableA("O2JP_NSTR", lim, sizeof lim) && nstr > atoi(lim)) { jpstr = NULL; break; } }
#endif
                    break;
                }
            }
            for (; jpstr && i < j; i++) {
                if (refs[i].kind == 0) {
                    int32_t disp = (int32_t)(jpstr - (refs[i].site + 4));
                    wr(refs[i].site, &disp, 4);
                } else wr(refs[i].site, &jpstr, 8);
                nsite++;
            }
            i = j;
        }
        free(ht);
    }
    free(refs);
    dbg("exe strings: %d of %u replaced at %d sites\n", nstr, cnt, nsite);
}

// 前の版の japanese.bin で作った差し替えファイル（名前の頭の 8 桁が今の版と違うもの）を消す
void remove_old_cache()
{
    wchar_t pat[MAX_PATH], cur[16], path[MAX_PATH];
    WIN32_FIND_DATAW fd;
    HANDLE h;
    _snwprintf(pat, MAX_PATH, L"%s\\????????_????????_*", g_dirw);
    _snwprintf(cur, 16, L"%08X_", g_blob_crc);
    h = FindFirstFileW(pat, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
        if (wcslen(fd.cFileName) > 18 && fd.cFileName[8] == L'_' && fd.cFileName[17] == L'_' && wcsncmp(fd.cFileName, cur, 9) != 0) {
            _snwprintf(path, MAX_PATH, L"%s\\%s", g_dirw, fd.cFileName);
            DeleteFileW(path);
        }
    } while (FindNextFileW(h, &fd));
    FindClose(h);
}

// Redone で足された画面の文: 'O' の表を英文で引けるようにしておく
std::unordered_map<std::string_view, std::string>* g_tr;
void build_tr_table()
{
    if (!g_ostr) return;
    g_tr = new std::unordered_map<std::string_view, std::string>();
    uint32_t cnt = *(const uint32_t*)g_ostr;
    const uint8_t* p = g_ostr + 4;
    for (uint32_t k = 0; k < cnt; k++) {
        uint16_t le = *(const uint16_t*)p, lj = *(const uint16_t*)(p + 2);
        g_tr->emplace(std::string_view((const char*)p + 4, le), std::string((const char*)p + 4 + le, lj));
        p += 4 + le + lj;
    }
}

} // namespace

namespace jp {

bool Sidecar(const char* name, std::string* out)
{
    wchar_t path[MAX_PATH];
    uint32_t n = 0;
    uint8_t* d;
    int k;
    if (!g_active || !name || !*name || strchr(name, '/') || strchr(name, '\\') || strchr(name, ':')) return false;
    k = _snwprintf(path, MAX_PATH, L"%s\\data\\japanese\\", g_exedir);
    if (k < 0 || !MultiByteToWideChar(CP_ACP, 0, name, -1, path + k, MAX_PATH - k)) return false;
    d = read_all_w(path, &n);
    if (!d) return false;
    out->assign((const char*)d, n);
    free(d);
    dbg("sidecar %s (%u)\n", name, n);
    return true;
}

const char* Tr(const char* en)
{
    if (!g_active || !g_tr || !en) return en;
    auto it = g_tr->find(std::string_view(en));
    return it != g_tr->end() ? it->second.c_str() : en;
}

void Init()
{
    char v[16];
    wchar_t la[MAX_PATH];
    if (g_active) return;
    g_logon = GetEnvironmentVariableA("O2JP_LOG", v, sizeof v) > 0 ? (v[0] == '2' ? 2 : 1) : 0;
    if (GetEnvironmentVariableA("O2JP_OFF", v, sizeof v) > 0) return;
    if (GetEnvironmentVariableW(L"LOCALAPPDATA", la, MAX_PATH) == 0) return;
    _snwprintf(g_dirw, MAX_PATH, L"%s\\MOO2_JP", la); CreateDirectoryW(g_dirw, NULL);
    _snwprintf(g_dirw, MAX_PATH, L"%s\\MOO2_JP\\o2re", la); CreateDirectoryW(g_dirw, NULL);
    WideCharToMultiByte(CP_ACP, 0, g_dirw, -1, g_dir, MAX_PATH, NULL, NULL);
    if (!load_blob()) { dbg("bad patch data\n"); return; }
    remove_old_cache();
    InitializeCriticalSection(&g_cs);
    g_base = (uint8_t*)GetModuleHandleW(NULL);
    apply_exe_strings();
    build_tr_table();
    g_active = true;
    dbg("Orion2 Redone JP active, blob %08X, %d files\n", g_blob_crc, g_nfiles);
}

bool Active() { return g_active; }

static bool reading(const char* mode)
{
    return mode && !strchr(mode, 'w') && !strchr(mode, 'a') && !strchr(mode, '+');
}

FILE* Open(const char* path, const char* mode)
{
    wchar_t w[MAX_PATH], wm[16];
    const wchar_t* pp;
    FILE* f = NULL;
    if (!g_active || !path || !reading(mode)) return NULL;
    if (!MultiByteToWideChar(CP_ACP, 0, path, -1, w, MAX_PATH)) return NULL;
    if (!MultiByteToWideChar(CP_ACP, 0, mode, -1, wm, 16)) return NULL;
    EnterCriticalSection(&g_cs);
    pp = patched_path(w);
    if (pp) f = _wfopen(pp, wm);
    LeaveCriticalSection(&g_cs);
    if (pp && g_logon > 1) dbg("open %s -> %S\n", path, pp);
    return f;
}

bool Redirect_Utf8(const char* path, char* out, size_t out_size)
{
    wchar_t w[MAX_PATH];
    const wchar_t* pp;
    bool ok = false;
    if (!g_active || !path) return false;
    if (!MultiByteToWideChar(CP_UTF8, 0, path, -1, w, MAX_PATH)) return false;
    EnterCriticalSection(&g_cs);
    pp = patched_path(w);
    if (pp) ok = WideCharToMultiByte(CP_UTF8, 0, pp, -1, out, (int)out_size, NULL, NULL) > 0;
    LeaveCriticalSection(&g_cs);
    if (ok && g_logon > 1) dbg("zip %s -> %s\n", path, out);
    return ok;
}

bool Is_Lead(uint8_t c) { return g_active && IS_LEAD(c); }

bool Char(uint8_t c, int16_t x, int16_t y, int16_t* adv, e_draw which, void* bitmap)
{
    if (!g_active || g_in) return false;
    if (c == ZW) { *adv = x; g_lead = 0; return true; }
    if (IS_LEAD(c)) { g_lead = c; *adv = (int16_t)(x + char_w(c)); return true; }
    if (IS_TRAIL(c)) {
        // 1 バイト目は次の 1 バイト目・英数字まで覚えておく（影付きの字は 1 バイト目を何度か描いてから 2 バイト目を描く）
        if (g_lead) {
            int g = jp_glyph(g_lead, c), yo;
            saved_t sv;
            if (g >= 0 && install_tmp(g, &sv, &yo)) {
                g_in = 1;
                draw_tmp(which, x - char_w(g_lead), y + yo, bitmap);
                REC(g < (int)g_nuni ? g_uni[g] : 0x25a1, x - char_w(g_lead), y);
                g_in = 0;
                restore_tmp(&sv);
            }
        }
        *adv = (int16_t)(x + char_w(c));
        return true;
    }
    if (c >= 0x80) { *adv = x; return true; }    // 0x80-0x95（差し込みの記号の残り）は描かない
    g_lead = 0;
#ifdef O2JP_TEST
    if (c >= 0x20) REC(c, x, y);
#endif
    return false;
}

} // namespace jp

#else  // _WIN32 以外: 日本語化なし

namespace jp {
void Init() {}
bool Active() { return false; }
FILE* Open(const char*, const char*) { return nullptr; }
bool Redirect_Utf8(const char*, char*, size_t) { return false; }
bool Is_Lead(uint8_t) { return false; }
const char* Tr(const char* en) { return en; }
bool Sidecar(const char*, std::string*) { return false; }
bool Char(uint8_t, int16_t, int16_t, int16_t*, e_draw, void*) { return false; }
}

#endif
