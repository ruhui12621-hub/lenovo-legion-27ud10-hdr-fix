"""Probe: are the two v3 patch points executed inside the HDR configuration
routine, and why does the emulator stop at 0x348627?"""
import sys
from pathlib import Path

sys.path.insert(0, '.')
import diff_mode
import aeondis

P = Path(__file__).resolve().parent
rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
WATCH = {0x3ABB60, 0x3ABBA3, 0x293174, 0x293147, 0x293192, 0x293178, 0x2935B9,
         0x3AB62C, 0x2956CE, 0x389D58, 0x2956D2, 0x3A8851, 0x295D5A, 0x38A5BA}
for ver in ('v3', 'v5'):
    img = (P / f'firmware-{ver}.bin').read_bytes()
    for label, extra in (('calibration valid', {0x293211: rv(1)}), ('no calibration', {})):
        for mode in (0, 1, 2, 3):
            r = diff_mode.run(img, mode, extra_stubs=extra, watch=WATCH)
            c = r['cpu']
            print(f'{ver} {label:18s} mode {mode}: hits {sorted(hex(h) for h in r["hits"])}')
            print(f'      0x484018..1A = {[c.lb(0x484018 + i) for i in range(3)]}  '
                  f'0x48DF08..0B = {[c.lb(0x48DF08 + i) for i in range(4)]}  [0x48423C]={c.lw(0x48423C):#x}')
    r = diff_mode.run(img, 0, extra_stubs={0x293211: rv(1)}, watch=WATCH)
    c = r['cpu']
    print(f'{ver} stop state: pc={r["pc"]} r3={c.r[3]:#x} r7={c.r[7]:#x} r13={c.r[13]:#x} [0x48423C]={c.lw(0x48423C):#x}')
    for pc in (0x34861A, 0x34861E, 0x348622, 0x348624):
        x = aeondis.decode(c.mem, pc - 0x200000, pc)
        print('   ', hex(pc), x['mnem'], x['ops'])
    print('    callers in last window:', [hex(p) for p in r['last'][-12:]])
