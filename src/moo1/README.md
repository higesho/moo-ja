# マスター・オブ・オリオン 日本語化パッチ（プログラム）

DOSBox 用の winmm.dll です。起動時に EXE と LBX ファイルを日本語版に差し替え、文字の描画を日本語に対応させます。
DOSBox の 2 倍の拡大画面に、日本語を 16 ドット（入らないところは 14・12 ドット）で描き直します。

## 組み立て方
1. `python tools/extract.py` で英語の文を取り出す
2. `python tools/make_patch.py` で build/patch.bin を作る
3. `src\build.bat` で build/winmm.dll を作り、ゲームの DOSBOX フォルダに置く

## 用意するもの
- Windows、Visual Studio 2022（cl・rc）、Python 3（Pillow、capstone）
- 原作のゲーム（Steam 版）。原作のファイルはここには入っていないので、各自用意してください。
- 訳のデータとフォントの元データもここには入っていません。

## ライセンス
MIT（リポジトリ直下の LICENSE）。
