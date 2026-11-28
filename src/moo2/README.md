# マスター・オブ・オリオン2 日本語化パッチ（プログラム）

DOSBox 用の winmm.dll です。起動時に EXE と LBX ファイルを日本語版に差し替え、文字の描画を日本語に対応させます。
画面の絵（LBX の絵）に描かれたボタンや見出しも、日本語に描き直したものに差し替えます。

## 組み立て方
1. `python tools/extract.py` で英語の文を取り出す
2. `python tools/make_patch.py` で build/patch.bin を作る（文と絵の差し替えのデータ）
3. `src\build.bat` で build/winmm.dll を作り、ゲームの DOSBOX フォルダに置く

## 用意するもの
- Windows、Visual Studio 2022（cl・rc）、Python 3（Pillow、capstone）
- 原作のゲーム（Steam 版）。原作のファイルはここには入っていないので、各自用意してください。
- 訳のデータ、絵の描き直しの指定（tools/imgspec.py）、フォントの元データもここには入っていません。

## ライセンス
MIT（リポジトリ直下の LICENSE）。
