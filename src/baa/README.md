# Battle at Antares 日本語化パッチ（プログラム）

Battle at Antares 用の version.dll と、Antares UI の日本語化のパッケージ（data/mods/japanese.zip）です。
version.dll は元のゲームの画面の文と字を日本語にし（マスター・オブ・オリオン2 日本語化パッチと同じ訳）、
パッケージは Antares UI（Godot）の画面に出る英語の文を日本語にします。

## 組み立て方
1. マスター・オブ・オリオン2 日本語化パッチの `tools/make_patch.py` で build/patch.bin を作る
   （Battle at Antares の `data/mods` の改造のパッケージの文も、ここで日本語にする。場所は環境変数 `BAA_MODS` で変えられる）
2. `src\build.bat` で build/baa/version.dll を作る（DLL のフックに MinHook を使う。`src/minhook` に置く）
3. `python tools/merge_ui.py` で Antares UI の訳の表を作り、`python tools/pkg.py` でパッケージを作る

## 用意するもの
- Windows、Visual Studio 2022（cl・rc、x64）、Python 3
- MinHook（https://github.com/TsudaKageyu/minhook）
- 原作のゲームと Battle at Antares。原作のファイル・訳のデータ・フォントはここには入っていません。

## ライセンス
MIT（リポジトリ直下の LICENSE）。
