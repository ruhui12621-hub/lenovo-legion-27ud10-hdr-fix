import struct, sys
from pathlib import Path
from collections import OrderedDict
from diff_mode import run

def final(mem):
    d = {}
    for a, v, n in mem:
        for i in range(n):
            d[a + i] = (v >> (8 * i)) & 255
    return d

def f32(b, o):
    return struct.unpack_from('<f', bytes(b[o:o+4]))[0]

for ver in ('v3', 'v4'):
    img = Path(f'firmware-{ver}.bin').read_bytes()
    r = {m: run(img, m) for m in (0, 3)}
    f0, f3 = final(r[0]['mem']), final(r[3]['mem'])
    print(f'===== {ver}: 调用次数差异 =====')
    for k in sorted(set(r[0]['calls']) | set(r[3]['calls'])):
        a, b = r[0]['calls'][k], r[3]['calls'][k]
        if a != b:
            print(f'  {k}: Auto={a} Game={b}')
    diff = sorted(k for k in set(f0) | set(f3) if f0.get(k) != f3.get(k))
    print(f'===== {ver}: 最终内存差异字节 = {len(diff)} =====')
    # group into runs
    runs = []
    for k in diff:
        if runs and k == runs[-1][1] + 1:
            runs[-1][1] = k
        else:
            runs.append([k, k])
    for lo, hi in runs:
        n = hi - lo + 1
        a0 = bytes(f0.get(k, 0) for k in range(lo, hi + 1))
        a3 = bytes(f3.get(k, 0) for k in range(lo, hi + 1))
        extra = ''
        if n % 4 == 0 and 4 <= n <= 32:
            extra = ' | Auto floats ' + str([round(f32(a0, i), 5) for i in range(0, n, 4)]) \
                  + ' Game floats ' + str([round(f32(a3, i), 5) for i in range(0, n, 4)])
        print(f'  0x{lo:06X}..0x{hi:06X} ({n})  Auto {a0.hex(" ")}  Game {a3.hex(" ")}{extra}')
    print()
