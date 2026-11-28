# text/src.json を翻訳用に小分けにする → text/chunks/NN.json（後ろ共有のある EXE の文は text/manual.json へ）
import sys, os, json, struct, shutil
sys.path.insert(0, os.path.dirname(__file__))
import lbx
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
src = json.load(open(os.path.join(ROOT, 'text', 'src.json'), encoding='utf-8'))
cd = os.path.join(ROOT, 'text', 'chunks')
if os.path.isdir(cd): shutil.rmtree(cd)
os.makedirs(cd)
manual = [e for e in src if e.get('tails')]
json.dump(manual, open(os.path.join(ROOT, 'text', 'manual.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
by = {}
for e in src:
    if e.get('tails'): continue
    k = e['id'].split(':')[0]
    by.setdefault(k, []).append({'id': e['id'], 'en': e['en'], 'max': e['max'], 'note': e['note']})
# 技術: 名前と説明を組にする（RESEARCH.LBX 0 番の表: 6 バイト、最後の u16 が名前の位置）
d, t, ents, o = lbx.read('RESEARCH.LBX')
names = ents[1][4:]
off2idx = {}
p = 0
for i, s in enumerate(names.split(b'\0')):
    off2idx[p] = i; p += len(s) + 1
e0 = ents[0]
rn = {e['id']: e for e in by.pop('RNAME')}
rd = {e['id']: e for e in by.pop('RDESC')}
tech = []
for r in range(300):
    rec = e0[4 + r * 6:4 + r * 6 + 6]
    if rec[0] == 0xff: continue
    ni = off2idx.get(struct.unpack_from('<H', rec, 4)[0])
    a = rn.pop('RNAME:%d' % ni, None) if ni is not None else None
    b = rd.pop('RDESC:%d' % r, None)
    if a: tech.append(a)
    if b: tech.append(b)
tech += list(rn.values()) + list(rd.values())
by['TECH'] = tech
n = 0
def put(lst, size):
    global n
    for i in range(0, len(lst), size):
        n += 1
        json.dump(lst[i:i + size], open(os.path.join(cd, '%02d.json' % n), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
        print('%02d' % n, lst[i]['id'], len(lst[i:i + size]))
put(by['ORION'], 110)
put(by['STARMAP'], 70)
put(by['DIPLOMAT'], 60)
put(by['EVENTMSG'], 80)
put(by['HELP'], 92)
put(by['TECH'], 64)
print('manual', len(manual))
