# 試験版 DLL が書いた drawn.txt（ゲームが描いた字の並び）を、訳の文と突き合わせる
#  日本語の字が 3 字以上続く所が、どの訳の文の中にも見つからなければ書き出す（字の化け・抜けを見つける）
#  python baa/tools/check_drawn.py [drawn.txt]
import os, sys, re
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import texts
from jpenc import norm, is_jp


def corpus():
    out = []
    for tr in (texts.load()[1],):
        for v in tr.values():
            if v: out.append(re.sub(r'\{[0-9A-F]{2}\}', '\n', norm(v)))
    return re.sub(r'\s+', '', '\n'.join(out).replace('\n', '\x00'))


def main():
    p = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.environ['LOCALAPPDATA'], 'MOO2_JP', 'baa', 'drawn.txt')
    c = corpus()
    seen, bad, n = set(), [], 0
    for line in open(p, encoding='utf-8', errors='replace'):
        s = re.sub(r'\s+', '', line)
        for run in re.findall(r'[^\x00-\x7f]{3,}', s):
            run = ''.join(ch for ch in run if is_jp(ch) or ch in '・ー')
            if len(run) < 3 or run in seen: continue
            seen.add(run); n += 1
            if run not in c: bad.append((run, line.strip()))
    print('%d runs checked, %d not found in the translations' % (n, len(bad)))
    for run, line in bad: print('  %s    <- %s' % (run, line[:80]))


if __name__ == '__main__':
    main()
