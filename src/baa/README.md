# Battle at Antares 日本語化パッチ（プログラム）

Battle at Antares 用の version.dll と、Antares UI の日本語化のパッケージ（data/mods/japanese.zip）です。
version.dll は元のゲームの画面の文と字を日本語にし（マスター・オブ・オリオン2 日本語化パッチと同じ訳）、
パッケージは Antares UI（Godot）の画面に出る英語の文を日本語にします。

## 組み立て方
1. マスター・オブ・オリオン2 日本語化パッチの `tools/make_patch.py` で build/patch.bin を作る
   （Battle at Antares の改造のパッケージの文も、ここで日本語にする。パッケージは版ごとに `baa/mods/<版>/` に置き、
   全部の版の中身をまとめて訳す。場所は環境変数 `BAA_MODS` に ; 区切りで書いてもよい）
2. `src\build.bat` で build/baa/version.dll を作る（DLL のフックに MinHook を使う。`src/minhook` に置く）
3. `python tools/merge_ui.py` で Antares UI の訳の表を作り、`python tools/pkg.py` でパッケージを作る

## Battle at Antares の新しい版が出たら
`python tools/baa_update.py <新しい版のフォルダ> [<その版のソースのフォルダ>]` で、
- 改造のパッケージを `baa/mods/<版>/` に写し、前の版と比べて変わった中身を出す
- Antares UI の新しい文で訳の無いものを build/baa/ui_missing.txt に書き出す
- 設定の名前の一覧（text/config_ids.txt）を作る（make_patch は antares.dll の同じ文字列を置き換えない）

DLL は改造の zip を名前だけで当てる。中のファイルは、LBX は CRC の合うものに手を入れ、
設定（.cfg）の名前と文の上書き（.json5）は中身の英文を探して置き換えるので、パッケージの版が変わっても効く。
字の番号は text/codes.json（MOO2 の tools/jpenc.py）で固定し、新しい字は後ろに足す（セーブの日本語が化けないように）。

## 用意するもの
- Windows、Visual Studio 2022（cl・rc、x64）、Python 3
- MinHook（https://github.com/TsudaKageyu/minhook）
- 原作のゲームと Battle at Antares。原作のファイル・訳のデータ・フォントはここには入っていません。

## ライセンス
MIT（リポジトリ直下の LICENSE）。
