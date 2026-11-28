# call/jmp rel32 で va を呼ぶ所: python tools/calls.py <va hex>...
import sys, struct, re
sys.path.insert(0, __import__('os').path.dirname(__file__)); import le
e = le.LE()
code = bytes(e.img[0]); base = e.objs[0]['base']
def callers(va):
    out = []
    for m in re.finditer(rb'[\xe8\xe9]', code):
        p = m.start()
        if p + 5 > len(code): break
        if base + p + 5 + struct.unpack_from('<i', code, p + 1)[0] == va: out.append(base + p)
    return out
if __name__ == '__main__':
    for a in sys.argv[1:]:
        v = int(a, 16); print(a, [hex(x) for x in callers(v)])
