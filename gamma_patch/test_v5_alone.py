"""Does the v5 call retarget alone (no gamma-v2, no v3, no v4) make HDR Auto follow HDR Game?

Images compared, all in the emulator with factory calibration marked valid:
  stock   = original firmware
  v5only  = stock + v5 call retarget (nothing else)
  full    = firmware-v5.bin (gamma-v2 + v3 + v4 + v5)
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, '.')
import diff_mode
import v5_patch

P = Path(__file__).resolve().parent
STOCK = Path(__file__).resolve().parent.parent / 'research/reference/original-8m.bin'
rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
orig_runtime = diff_mode.runtime

stock_rt = orig_runtime(STOCK.read_bytes())
off = v5_patch.CALL_SITE - 0x200000
print('stock call site bytes:', stock_rt[off:off + 4].hex(' '))
assert stock_rt[off:off + 4] == bytes.fromhex('e4 1e 8d 14')
v5only_rt = v5_patch.apply(stock_rt)


def fin(mem):
    d = {}
    for a, v, n in mem:
        for i in range(n):
            d[a + i] = (v >> (8 * i)) & 255
    return d


def diff(a, b):
    fa, fb = fin(a['mem']), fin(b['mem'])
    d = sorted(k for k in set(fa) | set(fb) if fa.get(k) != fb.get(k))
    runs = []
    for k in d:
        if runs and k == runs[-1][1] + 1:
            runs[-1][1] = k
        else:
            runs.append([k, k])
    return len(d), runs, fa, fb


def show(label, a, b, limit=12):
    n, runs, fa, fb = diff(a, b)
    print(f'{label}: mem diff bytes={n} wire equal={a["wire"] == b["wire"]} hw equal={a["hw"] == b["hw"]}')
    for lo, hi in runs[:limit]:
        cnt = hi - lo + 1
        ba = bytes(fa.get(k, 0) for k in range(lo, hi + 1))
        bb = bytes(fb.get(k, 0) for k in range(lo, hi + 1))
        ex = ''
        if cnt % 4 == 0 and 4 <= cnt <= 32:
            ex = (' | A ' + str([round(struct.unpack_from('<f', ba, i)[0], 5) for i in range(0, cnt, 4)])
                  + '  B ' + str([round(struct.unpack_from('<f', bb, i)[0], 5) for i in range(0, cnt, 4)]))
        print(f'    0x{lo:06X}..0x{hi:06X} ({cnt}) A {ba.hex(" ")} B {bb.hex(" ")}{ex}')
    if len(runs) > limit:
        print(f'    ... {len(runs) - limit} more runs')


imgs = {}
for name, rt in (('stock', stock_rt), ('v5only', v5only_rt),
                 ('full', orig_runtime((P / 'firmware-v5.bin').read_bytes()))):
    img = bytearray(STOCK.read_bytes())
    head = img[diff_mode.m.MAIN_START:diff_mode.m.DEFLATE_START]
    if name == 'full':
        head = (P / 'firmware-v5.bin').read_bytes()[diff_mode.m.MAIN_START:diff_mode.m.DEFLATE_START]
    else:
        assert bytes(head) == rt[:len(head)], name
    imgs[name] = (bytes(head), rt[len(head):])

for label, extra in (('calibration valid', {0x293211: rv(1)}), ('no calibration', {})):
    res = {}
    for name, (head, tail) in imgs.items():
        diff_mode.runtime = (lambda im=None, h=head, t=tail: h + t)
        for mode in (0, 3):
            res[(name, mode)] = diff_mode.run(None, mode, extra_stubs=extra)
    diff_mode.runtime = orig_runtime
    print(f'===== {label} =====')
    for name in imgs:
        r0, r3 = res[(name, 0)], res[(name, 3)]
        print(f'{name:7s} Auto: steps {r0["steps"]} end {r0["pc"]} err {r0["err"]} | Game: steps {r3["steps"]} end {r3["pc"]} err {r3["err"]}')
    show('stock   Auto vs Game      ', res[('stock', 0)], res[('stock', 3)])
    show('v5only  Auto vs Game      ', res[('v5only', 0)], res[('v5only', 3)])
    show('full    Auto vs Game      ', res[('full', 0)], res[('full', 3)])
    show('v5only  Auto vs full Auto ', res[('v5only', 0)], res[('full', 0)])
    show('v5only  Game vs full Game ', res[('v5only', 3)], res[('full', 3)])
