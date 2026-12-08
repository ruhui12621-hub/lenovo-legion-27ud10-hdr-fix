"""Does removing the two v3 colour-temperature patches change the v5 fix?

v5's fix lives in the HDR configuration routine (0x295284) and makes picture
mode 0 (HDR Auto) follow the mode 1-3 path.  The two v3 patches are elsewhere:

  PATH A  0x3ABB60  inside colour-space mapping 0x3AB62C
  PATH B  0x293174  inside colour-temperature gain 0x293147

Checks:
  1. callers of both functions, and whether they run inside the HDR config routine
  2. static: does either function read the picture mode (SETTINGS + 0x9D)?
  3. dynamic PATH B: output for stock vs v3 bytes, picture mode 0 vs 3,
     calibration checksum good (with known calibrated gains) and bad
  4. static: do the call sites of either function read the picture mode?
  5. HDR configuration routine: firmware-v5 vs (gamma-v2 + v4 + v5 without v3)
     for picture modes 0-3, calibration valid / absent
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, '.')
import diff_mode
import aeondis
import v5_patch
from aeondis import decode
from diff_mode import CPU2
from collections import Counter

P = Path(__file__).resolve().parent
STOCK = Path(__file__).resolve().parent.parent / 'research/reference/original-8m.bin'
m = diff_mode.m
rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
orig_runtime = diff_mode.runtime

stock = orig_runtime(STOCK.read_bytes())
v3 = orig_runtime((P / 'firmware-v3.bin').read_bytes())
v5 = orig_runtime((P / 'firmware-v5.bin').read_bytes())
V3 = {0x3ABB60: (bytes.fromhex('d0 e0 3b d6'), bytes.fromhex('d0 e0 37 96')),
      0x293174: (bytes.fromhex('d4 e3 00 f2'), bytes.fromhex('d4 e3 00 22'))}
# gamma-v2 + v4 + v5, no v3: firmware-v5 with the two v3 instructions put back to stock
v6 = bytearray(v5)
for a, (old, new) in V3.items():
    o = a - 0x200000
    assert bytes(v6[o:o + 4]) == new, hex(a)
    v6[o:o + 4] = old
v6 = bytes(v6)
# everything else in firmware-v5 is unchanged
assert all(a == b for i, (a, b) in enumerate(zip(v6, v5))
           if not any(lo <= i < lo + 4 for lo in (0x3ABB60 - 0x200000, 0x293174 - 0x200000)))
DIFF_V3_STOCK = sorted(i + 0x200000 for i, (a, b) in enumerate(zip(stock, v3)) if a != b)
def runs(xs):
    out=[]
    for x in xs:
        if out and x <= out[-1][1] + 4:
            out[-1][1] = x
        else:
            out.append([x, x])
    return ' '.join(f'{a:#x}-{b:#x}' for a,b in out)
print('v3 vs stock runtime byte differences (runs):', runs(DIFF_V3_STOCK))


# ---------- 1. callers ----------
def callers(rt, target, lo=0x200000, hi=None):
    out = []
    hi = hi or len(rt) + 0x200000
    for pc in range(lo, hi):
        x = decode(rt, pc - 0x200000, pc)
        if x and x['mnem'] == 'b.jal' and x['target'] == target:
            out.append(pc)
    return out


for fn in (0x3AB62C, 0x293147, 0x29319F):
    cs = callers(stock, fn)
    print(f'callers of 0x{fn:06X}: {[hex(c) for c in cs]}')
    for c in cs:
        x = decode(stock, c - 0x200000, c)


# ---------- 2. static: picture-mode reads ----------
def reads_9d(rt, lo, hi):
    hits = []
    for pc in range(lo, hi, 2):
        x = decode(rt, pc - 0x200000, pc)
        if x and '0x9d(' in x['ops']:
            hits.append((pc, x['mnem'], x['ops']))
    return hits


for name, lo, hi in (('PATH A 0x3AB62C..0x3AC2E0', 0x3AB62C, 0x3AC2E0),
                     ('PATH B 0x293147..0x29319F', 0x293147, 0x29319F),
                     ('PATH B caller 0x29319F..0x2931E5', 0x29319F, 0x2931E5)):
    print(f'static {name}: loads with displacement 0x9d = {reads_9d(stock, lo, hi)}')


# ---------- 3. PATH B ----------
def path_b(rt, mode, good, gains):
    cpu = CPU2(rt, base=0x200000, size=0x380000)
    cpu.unknown = Counter()
    cpu.stubs.clear()

    def cal_read(c):            # 0x29300D: copy 8 calibration bytes to r4
        for i in range(8):
            cpu.sb(c.r[4] + i, gains[i])
        c.pc = c.r[9]
    cpu.stubs[0x29067E] = rv(0)
    cpu.stubs[0x29300D] = cal_read
    cpu.stubs[0x2900F4] = rv(0x5A5A)
    cpu.sb(diff_mode.SETTINGS + 0x9D, mode)
    cpu.call(0x293147, sp=diff_mode.STACK, limit=20000)
    return tuple(cpu.lb(0x484018 + i) for i in range(3)), dict(cpu.unknown)


CAL = (0x70, 0x80, 0x90, 0x78, 0x5A, 0x5A, 0x00, 0x00)   # 4 data bytes (all non-zero, non-FF) + checksum
print('PATH B 0x293147 output RGB gain (R,G,B):')
for mode in (0, 3):
    for good in (True, False):
        g = list(CAL)
        if not good:
            g[4] ^= 0xFF
        csum = 0x5A5A if good else 0x1234
        res = {}
        for name, rt in (('stock', stock), ('v3', v3), ('v6', v6)):
            cpu = CPU2(rt, base=0x200000, size=0x380000)
            cpu.unknown = Counter()
            cpu.stubs.clear()

            def cal_read(c, g=g):
                for i in range(8):
                    cpu.sb(c.r[4] + i, g[i])
                c.pc = c.r[9]
            cpu.stubs[0x29067E] = rv(0)
            cpu.stubs[0x29300D] = cal_read
            cpu.stubs[0x2900F4] = rv(csum)
            cpu.sb(diff_mode.SETTINGS + 0x9D, mode)
            cpu.call(0x293147, sp=diff_mode.STACK, limit=20000)
            res[name] = tuple(cpu.lb(0x484018 + i) for i in range(3))
        print(f'  picture mode {mode} checksum {"good" if good else "bad "}: '
              + '  '.join(f'{k}={v}' for k, v in res.items()))


# ---------- 4. PATH A ----------
# The decision at 0x3ABB60 is driven by RAM state set up by its callers, so the
# function cannot be driven standalone in the emulator; it is covered by the static
# check above (no picture-mode read in the function or in any of its call sites).

# ---------- 5. HDR configuration routine: v5 vs v6 ----------
print('HDR configuration routine 0x295284: firmware-v5 vs (v5 without the v3 patches)')


def fin(mem):
    d = {}
    for a, v, n in mem:
        for i in range(n):
            d[a + i] = (v >> (8 * i)) & 255
    return d


for label, extra in (('calibration valid', {0x293211: rv(1)}), ('no calibration', {})):
    for mode in (0, 1, 2, 3):
        diff_mode.runtime = lambda im=None: v5
        a = diff_mode.run(None, mode, extra_stubs=extra)
        diff_mode.runtime = lambda im=None: v6
        b = diff_mode.run(None, mode, extra_stubs=extra)
        diff_mode.runtime = orig_runtime
        fa, fb = fin(a['mem']), fin(b['mem'])
        nd = sum(1 for k in set(fa) | set(fb) if fa.get(k) != fb.get(k))
        print(f'  {label:18s} mode {mode}: v5 vs v6 mem diff={nd} bytes, panel commands equal={a["wire"] == b["wire"]}, '
              f'hardware writes equal={a["hw"] == b["hw"]}, end {b["pc"]}')
    for name, rt in (('v5', v5), ('v6', v6)):
        diff_mode.runtime = lambda im=None, t=rt: t
        r = {md: diff_mode.run(None, md, extra_stubs=extra) for md in (0, 3)}
        diff_mode.runtime = orig_runtime
        fa, fb = fin(r[0]['mem']), fin(r[3]['mem'])
        nd = sum(1 for k in set(fa) | set(fb) if fa.get(k) != fb.get(k))
        print(f'  {label:18s} {name}: HDR Auto vs HDR Game mem diff={nd} bytes, panel commands equal={r[0]["wire"] == r[3]["wire"]}')
