# Orion2 Redone 日本語版の配布物を作る
#   python make_release.py
#   → C:\o2re\release\O2RE_JP.zip      （orion2re_jp.exe, data\japanese.bin, data\japanese\hestrngs.json5, 説明書, ライセンス）
#     C:\o2re\release\O2RE_JP_src.zip  （GPL-3.0 のソース一式: 手を入れた Redone 2.0.3 と、サブモジュールの中身）
import os, sys, io, zipfile, subprocess, hashlib

O2 = r'C:\o2re'
GIT = os.path.join(O2, 'git')
JP = r'L:\SteamLibrary\steamapps\common\Master of Orion 2\_jp'
OUT = os.path.join(O2, 'release')
EXE = os.path.join(GIT, r'out\build\Windows\win64-release-pdb\orion2re.exe')
BIN = os.path.join(O2, r'game\data\japanese.bin')     # 試した版（make_patch.py の BaA 版の patch.bin）
HS = os.path.join(O2, r'game\data\japanese\hestrngs.json5')
README = os.path.join(O2, r'release_files\はじめにお読みください.txt')
OFL = os.path.join(JP, r'baa\release\OFL.txt')

# 原作のデータを入れないための確かめ（LBX・原作の EXE など）
FORBIDDEN = ('.lbx', '.gam', '.set', '.exe.orig')


def run(*a, cwd=GIT, env=None):
    return subprocess.run(a, cwd=cwd, env=env, check=True, capture_output=True).stdout


def bin_zip():
    for p in (EXE, BIN, HS, README, OFL):
        assert os.path.exists(p), p
    exe = open(EXE, 'rb').read()
    for bad in (b'O2JP_TEST', b'cmd.txt', b'drawn.txt', b'jt_alive'):
        assert bad not in exe, bad
    blob = open(BIN, 'rb').read()
    assert blob[:4] == b'MO2J'
    out = os.path.join(OUT, 'O2RE_JP.zip')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('orion2re_jp.exe', exe)
        z.writestr('data/japanese.bin', blob)
        z.write(HS, 'data/japanese/hestrngs.json5')
        z.write(README, 'はじめにお読みください.txt')
        z.write(OFL, 'OFL.txt')
        z.write(os.path.join(GIT, 'LICENSE'), 'LICENSE_GPL3.txt')
    for n in zipfile.ZipFile(out).namelist():
        assert not n.lower().endswith(FORBIDDEN), n
    return out


def src_zip():
    """手を入れた作業ツリー（追跡していない jp.cpp なども）を、一時的な索引で tree にして git archive する"""
    idx = os.path.join(O2, 'tmp_index')
    if os.path.exists(idx): os.remove(idx)
    env = dict(os.environ, GIT_INDEX_FILE=idx)
    run('git', 'read-tree', 'HEAD', env=env)
    run('git', 'add', '-A', 'src', 'CMakeLists.txt', env=env)
    tree = run('git', 'write-tree', env=env).decode().strip()
    os.remove(idx)
    top = 'orion2re-2.0.3-jp/'
    data = run('git', 'archive', '--format=zip', '--prefix=' + top, tree)
    diff = run('git', 'diff', '--binary', 'HEAD', tree)
    out = os.path.join(OUT, 'O2RE_JP_src.zip')
    with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for info in zin.infolist():
            if info.is_dir(): continue
            z.writestr(top + info.filename[len(top):] if info.filename.startswith(top) else info.filename, zin.read(info))
        # サブモジュール（vendors/*）の中身
        subs = run('git', 'submodule', 'status').decode().split('\n')
        for line in subs:
            if not line.strip(): continue
            sha, path = line.split()[0].lstrip('-+ '), line.split()[1]
            sub = run('git', 'archive', '--format=zip', '--prefix=' + top + path + '/', 'HEAD', cwd=os.path.join(GIT, path))
            with zipfile.ZipFile(io.BytesIO(sub)) as zs:
                for info in zs.infolist():
                    if info.is_dir(): continue
                    z.writestr(info.filename, zs.read(info))
        z.writestr(top + 'JAPANESE_BUILD.txt', JAPANESE_BUILD)
        z.writestr(top + 'orion2re-2.0.3-jp.patch', diff)
    return out


JAPANESE_BUILD = '''Orion2 Redone 2.0.3 Japanese build (unofficial) - source
=========================================================

This archive is the complete corresponding source of orion2re_jp.exe
(GPL-3.0, see LICENSE). It is Orion2 Redone v2.0.3
(https://github.com/orion2re/orion2re, tag v2.0.3, commit 24941db) with the
changes in orion2re-2.0.3-jp.patch, plus the submodules in vendors/ at the
commits pinned by v2.0.3.

Changes
- src/game/jp.cpp, jp.h: Japanese support. Reads data/japanese.bin (made by the
  Master of Orion 2 Japanese patch tools, not part of this program), redirects
  reads of the original LBX files and mod zips to translated copies in
  %LOCALAPPDATA%\\MOO2_JP\\o2re, draws 2-byte Japanese characters with the game's
  own glyph routines, and translates the texts that Orion2 Redone added
  (jp::Tr). Without data/japanese.bin, or with O2JP_OFF set, the program runs
  as the English original.
- fonts.cpp, fmtpara.cpp, bill.cpp: Japanese characters and line breaks.
- compat.cpp, vfs.cpp, string_overrides.cpp: file redirection and the
  data/japanese/ string override layer.
- Several game files: Redone-added messages go through jp::Tr().
- platform.cpp: a hidden-window test driver, compiled only with /DO2JP_TEST.
- src/orion2re_jp.rc: version information.

Build (Windows, Visual Studio 2022)
  set CL=/utf-8
  cmake --preset win64-release-pdb
  cmake --build --preset win64-release-pdb
  -> out/build/Windows/win64-release-pdb/orion2re.exe (released as orion2re_jp.exe)
'''


def main():
    os.makedirs(OUT, exist_ok=True)
    for p in (bin_zip(), src_zip()):
        d = open(p, 'rb').read()
        print(p, len(d), hashlib.sha256(d).hexdigest())


if __name__ == '__main__':
    main()
