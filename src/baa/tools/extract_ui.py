# Battle at Antares: Antares UI（Godot）の脚本と場面から、画面に出る英語の文の候補を抜き出す
#  python baa/tools/extract_ui.py <antares-ui のフォルダ> → baa/text/ui_src.json
#  [{"en": 文, "fmt": 1 なら % の書式, "where": ["views/x.gd:12", ...]}]
import os, re, sys, json
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'text', 'ui_src.json')

STR = re.compile(r'(?<![\w$&^])(?:"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\')')
SKIP_LINE = re.compile(r'^\s*(#|##)|smoke|push_error|push_warning|print\(|printerr|log_line|assert\(|\.connect\(|has_method|has_signal|emit_signal|get_node|NodePath|preload\(|load\(|\$|meta\(|set_meta|get_meta|has_meta|theme_override|add_theme|get_theme|StringName')
UI_PROP = re.compile(r'^(text|tooltip_text|placeholder_text|title)\s*=\s*"((?:[^"\\]|\\.)*)"')


def unesc(s):
    try:
        return bytes(s, 'utf-8').decode('unicode_escape').encode('latin1').decode('utf-8')
    except Exception:
        return s


def looks_ui(s):
    if len(s) < 2 or not re.search(r'[A-Za-z]{2}', s): return False
    if re.search(r'res://|user://|\.(gd|tscn|png|json|zip|pck|glb|ttf|lbx|cfg)\b', s, re.I): return False
    if re.fullmatch(r'[a-z0-9_./:-]+', s): return False          # 識別子・パス
    if re.fullmatch(r'[A-Z0-9_]+', s) and '_' in s: return False  # 定数名
    if re.fullmatch(r'[A-Za-z]+[A-Z][a-z]+\w*', s) and ' ' not in s: return False  # CamelCase のノード名など
    if s.startswith(('ui_', 'is_', 'on_', 'get_', 'set_')): return False
    return True


def collect(root):
    found = {}
    for dp, dn, fns in os.walk(root):
        for fn in fns:
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace('\\', '/')
            if fn.endswith('.tscn'):
                for i, line in enumerate(open(p, encoding='utf-8'), 1):
                    m = UI_PROP.match(line.strip())
                    if m and looks_ui(unesc(m.group(2))):
                        found.setdefault(unesc(m.group(2)), set()).add('%s:%d' % (rel, i))
            elif fn.endswith('.gd'):
                for i, line in enumerate(open(p, encoding='utf-8'), 1):
                    if SKIP_LINE.search(line): continue
                    for m in STR.finditer(line):
                        s = unesc(m.group(1) if m.group(1) is not None else m.group(2))
                        if looks_ui(s):
                            found.setdefault(s, set()).add('%s:%d' % (rel, i))
    out = []
    for s, w in sorted(found.items()):
        out.append({'en': s, 'fmt': 1 if re.search(r'%[-+0-9.]*[sdif]', s) else 0, 'where': sorted(w)[:6]})
    return out


def main(root):
    out = collect(root)
    json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(len(out), 'strings,', sum(x['fmt'] for x in out), 'formats')


if __name__ == '__main__':
    main(sys.argv[1])
