"""Emulator check of the v5 call retarget under both calibration states."""
import sys
from pathlib import Path
sys.path.insert(0, '.')
import diff_mode, aeondis
import v5_patch
from diff_mode import run as _run

img4 = Path('./firmware-v4.bin').read_bytes()
rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
orig_runtime = diff_mode.runtime


def run(img, mode, extra, patched):
    diff_mode.runtime = (lambda im: v5_patch.apply(orig_runtime(im))) if patched else orig_runtime
    try:
        return _run(img, mode, extra_stubs=extra)
    finally:
        diff_mode.runtime = orig_runtime


def fin(mem):
    d = {}
    for a, v, n in mem:
        for i in range(n):
            d[a + i] = (v >> (8 * i)) & 255
    return d


x = aeondis.decode(v5_patch.apply(orig_runtime(img4)), 0x2956CE - 0x200000, 0x2956CE)
print('patched call site:', x['mnem'], x['ops'], 'len', x['len'])
for label, extra in (('no calibration', {}), ('calibration valid', {0x293211: rv(1)})):
    for patched in (False, True):
        r0, r3 = run(img4, 0, extra, patched), run(img4, 3, extra, patched)
        f0, f3 = fin(r0['mem']), fin(r3['mem'])
        d = [k for k in set(f0) | set(f3) if f0.get(k) != f3.get(k)]
        keys = sorted(set(r0['calls']) | set(r3['calls']), key=lambda h: int(h, 16))
        cal = [k for k in keys if r0['calls'][k] != r3['calls'][k]]
        print(f'{label:19s} patched={patched!s:5s}: Auto/Game mem diff={len(d)} call diff={cal} end={r0["pc"]}/{r3["pc"]} err={r0["err"]}/{r3["err"]}')
