# Orion2 Redone 日本語版（プログラム）

[Orion2 Redone](https://github.com/orion2re/orion2re) 2.0.3 のソースに日本語の表示を足したものです。
Orion2 Redone は GPL-3.0 なので、このフォルダのファイルも GPL-3.0 です（リポジトリの MIT ライセンスの対象外です）。
配布物の `O2RE_JP_src.zip` に、組み立てに使ったソース一式（サブモジュールの中身も含む）が入っています。

## 中身
- `orion2re-2.0.3-jp.patch`: Orion2 Redone v2.0.3（タグ v2.0.3、コミット 24941db）への変更の差分
- `jp.cpp`、`jp.h`: 日本語の表示の本体（差分にも入っています）
  - `data\japanese.bin`（マスター・オブ・オリオン2 日本語化パッチの `make_patch.py` で作るデータ）を読みます。
  - 元のゲームの LBX ファイルとパッケージ（MOD）の zip を開くときに、日本語にしたものを
    `%LOCALAPPDATA%\MOO2_JP\o2re` に作ってそちらを読ませます。
  - 2 バイトの日本語の字を、ゲームの字の描き方のまま描きます。
  - Orion2 Redone で増えた文は `jp::Tr()` で訳を引きます。
  - ヘルプの訳（`data\japanese\hestrngs.json5`）を、文の上書きのいちばん弱い層として足します。
  - `data\japanese.bin` が無いときや、環境変数 `O2JP_OFF` があるときは、英語のまま動きます。
- `tools/wire_tr.py`: Redone で増えた文を `jp::Tr()` に通すように、ソースを書き換えます。
- `tools/make_release.py`: 配布物（`O2RE_JP.zip`、`O2RE_JP_src.zip`）を作ります。

## 組み立て方
1. Orion2 Redone を、サブモジュールごと取ってきます。
   `git clone --branch v2.0.3 --recurse-submodules https://github.com/orion2re/orion2re`
2. `git apply orion2re-2.0.3-jp.patch` で変更を当てます。
3. Visual Studio 2022 の x64 の開発者コマンドプロンプトで、次のように組み立てます。
   `set CL=/utf-8`、`cmake --preset win64-release-pdb`、`cmake --build --preset win64-release-pdb`
4. できた `orion2re.exe` を `orion2re_jp.exe` という名前で配ります。
5. `data\japanese.bin` は、`src/moo2/tools/make_patch.py` を引数なしで動かして作る `build\patch.bin` です。

試験用の組み立て（`/DO2JP_TEST` を足す）では、窓を出さずに動き、`O2JP_TEST` のフォルダの `cmd.txt` から
キーやクリックを受け取り、画面を BMP で書き出します。配布する版には入っていません。
