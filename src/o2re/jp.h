#pragma once

// 日本語化（非公式）: マスター・オブ・オリオン2 日本語化パッチと同じデータ（data/japanese.bin）で
//  - 元のゲームの LBX と改造パッケージの zip を、日本語にしたコピー（%LOCALAPPDATA%\MOO2_JP\o2re）に差し替える
//  - 日本語の 2 バイトの字（1 バイト目 0x96-0xBF、2 バイト目 0xC0-0xFF）を、一時的な字（0x7F）の字形にして描く
//  - EXE の中の英文を訳に差し替える
// data/japanese.bin が無ければ何もしない（英語のまま）。

#include <cstdint>
#include <cstdio>

namespace jp {
    void Init();
    bool Active();

    // 読むために開くファイルの差し替え（path は ANSI）。差し替えなければ nullptr
    FILE* Open(const char* path, const char* mode);
    // 同じく、UTF-8 の場所を UTF-8 の場所に（改造パッケージの zip）。差し替えなければ false
    bool Redirect_Utf8(const char* path, char* out, size_t out_size);

    enum e_draw { DRAW_PC, DRAW_PNA, DRAW_PCC, DRAW_PCTB };
    // 字を描く関数の頭で呼ぶ。日本語の字（0x80 以上）なら true（*adv に次の x）
    bool Char(uint8_t c, int16_t x, int16_t y, int16_t* adv, e_draw which, void* bitmap);
    bool Is_Lead(uint8_t c);
    // Redone で足された画面の文の訳（無ければ en をそのまま返す）
    const char* Tr(const char* en);
    // 文の上書きファイル（hestrngs.json5 など）の日本語版: <EXE>\data\japanese\<name>。いちばん弱い層として足す
    bool Sidecar(const char* name, std::string* out);
    // 折り返しの印（0x1F）
    constexpr uint8_t BREAK_MARK = 0x1F;
}
