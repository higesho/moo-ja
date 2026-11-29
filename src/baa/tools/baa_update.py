# Battle at Antares の新しい版に合わせる下ごしらえ
#  python baa/tools/baa_update.py <新しい版のフォルダ（antares-godot.exe のある所）> [<その版のソースのフォルダ>]
#  1. data/mods/*.zip を baa/mods/<版>/ に写す（make_patch はここにある全部の版の改造を訳す。DLL は zip を名前で当て、
#     中のファイルは CRC の合うもの、設定の名前と文の上書きは中身の英文を探して置き換える）
#     前の版と比べて、変わった・増えた・消えた中身を出す
#  2. ソースがあれば:
#     - Antares UI の文で訳の無いもの → build/baa/ui_missing.txt（訳は baa/text/fix.json の text に足す）
#     - 設定の名前の一覧 → baa/text/config_ids.txt（make_patch は antares.dll の同じ文字列を置き換えない）
#  このあと: python tools/make_patch.py → build/baa/mods_missing.txt を見て、訳は text/baa_mods.json に足す
#            → baa/src/build.bat test で確かめる
import os, re, sys, json, shutil, zipfile, zlib
HERE = os.path.dirname(os.path.abspath(__file__))
BAA = os.path.abspath(os.path.join(HERE, '..'))
ROOT = os.path.abspath(os.path.join(BAA, '..'))
MODS = os.path.join(BAA, 'mods')
SKIP = ('japanese.zip', 'antares-ui-')
sys.path.insert(0, HERE)


def vkey(v):
    return [int(x) if x.isdigit() else x for x in re.split(r'[.-]', v)]


def members(p):
    z = zipfile.ZipFile(p)
    return {i.filename: i.CRC for i in z.infolist() if not i.filename.endswith('/')}


def copy_mods(game):
    ver = open(os.path.join(game, 'version.txt')).read().strip()
    src = os.path.join(game, 'data', 'mods')
    olds = sorted([v for v in os.listdir(MODS) if v != ver], key=vkey) if os.path.isdir(MODS) else []
    prev = os.path.join(MODS, olds[-1]) if olds else None
    dst = os.path.join(MODS, ver)
    os.makedirs(dst, exist_ok=True)
    print('Battle at Antares', ver, '(前の版:', olds[-1] if olds else 'なし', ')')
    for zn in sorted(os.listdir(src)):
        if not zn.lower().endswith('.zip') or zn.lower().startswith(SKIP): continue
        shutil.copy2(os.path.join(src, zn), os.path.join(dst, zn))
        if not prev: continue
        pp = os.path.join(prev, zn)
        if not os.path.exists(pp): print('  新しい改造:', zn); continue
        a, b = members(pp), members(os.path.join(dst, zn))
        ch = [n for n in b if n in a and a[n] != b[n]]
        ad = [n for n in b if n not in a]
        rm = [n for n in a if n not in b]
        if ch or ad or rm:
            print('  %s: 変わった %s 増えた %s 消えた %s' % (zn, ch, ad, rm))
    return ver


def ui_check(source):
    import extract_ui, merge_ui
    root = os.path.join(source, 'frontend', 'godot', 'project', 'packages', 'antares-ui')
    items = extract_ui.collect(root)
    ja = json.load(open(os.path.join(BAA, 'text', 'ja.json'), encoding='utf-8'))
    pats = [re.compile(p[0]) for p in ja['patterns']]
    # 前に見た文（text/ui_src.json）で訳の無いものは、画面に出ない文（試験・節点の名前など）なので出さない
    seen = {e['en'] for e in json.load(open(os.path.join(BAA, 'text', 'ui_src.json'), encoding='utf-8'))}
    miss = []
    for e in items:
        if e['en'] in seen: continue
        en = e['en'].replace('%%', '%') if e['fmt'] else e['en']
        if en in ja['text']: continue
        if e['fmt'] and merge_ui.PH.search(e['en'].replace('%%', '')):
            rx = merge_ui.to_regex(e['en'])[0]
            if any(p.pattern == rx for p in pats): continue
        if any(p.match(en) for p in pats): continue
        miss.append(e)
    out = os.path.join(ROOT, 'build', 'baa', 'ui_missing.txt')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as f:
        for e in miss: f.write('%s\t%s\n' % (json.dumps(e['en'], ensure_ascii=False), ' '.join(e['where'][:2])))
    print('Antares UI: %d の文のうち、新しくて訳の無いもの %d → %s' % (len(items), len(miss), out))
    print('  （画面に出ない文も混じる。要るものを baa/text/fix.json の text に足して merge_ui.py）')


def config_ids(source):
    t = open(os.path.join(source, 'specs', 'config', 'main.json5'), encoding='utf-8').read()
    ids = set(re.findall(r'\bid:\s*"(\w+)"', t))
    ids |= set(re.findall(r'^\s*"?([A-Za-z_]\w*)"?\s*:\s*\{', t, re.M))
    for body in re.findall(r'\bvalues:\s*\{([^}]*)\}', t):
        ids |= set(re.findall(r'([A-Za-z_]\w*)\s*:', body))
    for body in re.findall(r'\bnamespaces?:\s*\[([^\]]*)\]', t):
        ids |= set(re.findall(r'"(\w+)"', body))
    ids |= set(re.findall(r'\bnamespace:\s*"(\w+)"', t))
    # 設定の例（"ai antaran_fleet ship_limit offensive harbinger = 2;"）の語も
    for ex in re.findall(r'"([a-z_][\w ]*=[^"]*;)"', t):
        ids |= set(re.findall(r'[A-Za-z_]\w*', ex.split('=')[0]))
    p = os.path.join(BAA, 'text', 'config_ids.txt')
    open(p, 'w', encoding='utf-8', newline='\n').write('\n'.join(sorted(ids)) + '\n')
    print('設定の名前 %d → %s' % (len(ids), p))


def main():
    if len(sys.argv) < 2:
        print(__doc__ or open(__file__, encoding='utf-8').read().split('import')[0]); return
    copy_mods(sys.argv[1])
    if len(sys.argv) > 2:
        ui_check(sys.argv[2])
        config_ids(sys.argv[2])


if __name__ == '__main__':
    main()
