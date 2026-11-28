# 訳の検査: 差し込み記号 {xx} と printf の書式が英文と合うか、英文のままのものなど
#  python tools/check.py
import sys, os, re, json, collections
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import texts

PF = re.compile(r'%[-+ #0]*\d*(?:\.\d+)?(?:hi|h|l)?[sdiuxXcfD%]')
DROP_OK = {'{83}', '{84}', '{85}', '{08}', '{8F}'}


def pf(s):
    # 「10% chance」の様な、% の後に空白のある物は書式でない
    return [m.group(0) for m in PF.finditer(s) if not m.group(0).startswith('% ')]


def main():
    src, tr = texts.load()
    bad = []
    same = 0
    for e in src:
        t = tr.get(e['id'])
        if t is None: bad.append((e['id'], 'missing', e['en'][:60])); continue
        en = e['en']
        a = pf(en); b = pf(t.replace('％', '%'))
        if a != b and [x for x in a if x != '%%'] != [x for x in b if x != '%%']:
            bad.append((e['id'], 'printf %s -> %s' % (a, b), t[:80]))
        ta = collections.Counter(re.findall(r'\{[0-9A-F]{2}\}', en))
        tb = collections.Counter(re.findall(r'\{[0-9A-F]{2}\}', t))
        for k in set(ta) | set(tb):
            if ta[k] != tb[k] and not (k in DROP_OK and tb[k] < ta[k]):
                bad.append((e['id'], 'token %s %d -> %d' % (k, ta[k], tb[k]), t[:80]))
        if t == en and re.search('[a-z]{3}', en): same += 1
    for x in bad: print('\t'.join(x))
    print('problems', len(bad), 'unchanged english', same)


if __name__ == '__main__':
    main()
