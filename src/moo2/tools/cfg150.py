# 1.51 の改造の .CFG に書かれた名前（tech_name など、"..." の中）を集める
#  items() → [(ファイルの場所, 位置, 英文)]
import os, re, glob
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
G150 = os.path.join(ROOT, 'test', 'game150')
KEYS = ('tech_name', 'tech_field_name', 'shield_name', 'special_name', 'computer_name', 'weapon_name', 'weapon_name2',
        'building_name', 'armor_name', 'drive_name', 'system_name', 'race_name')
PAT = re.compile(rb'^[ \t]*(%s)[ \t]+[A-Za-z0-9_]+[ \t]*=[ \t]*"([^"\r\n]*)"' % b'|'.join(k.encode() for k in KEYS), re.M)


def files():
    return sorted(p for p in glob.glob(os.path.join(G150, '150', 'mods', '**', '*.CFG'), recursive=True))


def items(path):
    d = open(path, 'rb').read()
    return [(m.start(2), m.group(2).decode('latin1'), m.group(1).decode()) for m in PAT.finditer(d)]


if __name__ == '__main__':
    for p in files():
        its = items(p)
        if its: print(os.path.relpath(p, G150), len(its))
        for off, s, k in its: print('   ', k, repr(s))
