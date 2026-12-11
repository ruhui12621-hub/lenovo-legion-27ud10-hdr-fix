import struct, sys
from pathlib import Path
from diff_mode import run

def final(mem):
    d = {}
    for a, v, n in mem:
        for i in range(n):
            d[a + i] = (v >> (8 * i)) & 255
    return d

def ndiff(img, mode, **kw):
    extra = kw.pop('extra', None)
    idx = kw.pop('idx', 0)
    types = kw.pop('types', {})
    res = run(img, mode, extra_stubs=extra)
    cpu = res['cpu']
    cpu.sb(0x570000 + 0x53, idx)
    return res

def diff_of(img, idx, types, extra=None):
    out = {}
    for mode in (0, 3):
        res = run(img, mode, extra_stubs=extra)
        out[mode] = res
    f0, f3 = final(out[0]['mem']), final(out[3]['mem'])
    d = sorted(k for k in set(f0) | set(f3) if f0.get(k) != f3.get(k))
    return d, out

img4 = Path('firmware-v4.bin').read_bytes()

# A. no calibration record (0x293211 -> 0): sweep color temp type of record 0 and record 1
print('== A. 无校准数据：色温类型扫描 (v4) ==')
found = []
for rec in (0, 1):
    for t in range(18):
        types = {rec: t}
        # run() sets +0x144=1; override via memory pre-set is not possible, so patch run() call: emulate by stubbing 0x38A5BA? no -> set directly
        pass
