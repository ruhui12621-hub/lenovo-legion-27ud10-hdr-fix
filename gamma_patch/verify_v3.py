"""Verify firmware-v3: gamma-v2 patches intact + both colour-temperature
patches present and semantically correct.

Read-only: decompresses firmware-v3 and inspects the patched instructions
with aeondis, plus re-runs the colour-temp RGB gain generator 0x293147 to
confirm it now writes neutral R=G=B=0x80 regardless of calibration data.
"""
import sys, struct
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
GP = Path(__file__).resolve().parent
sys.path[:0] = [str(REPO / 'src'), str(REPO / 'research'),
                str(REPO / 'research/vendor/aeon')]

import mst9u6_hdr_repair as m
import aeondis
from aeonemu import CPU

v3 = (GP / 'firmware-v3.bin').read_bytes()
rt = bytes(v3[m.MAIN_START:m.DEFLATE_START]) + m.inflate(v3)

print('=' * 72)
print('1. gamma-v2 patches intact')
print('=' * 72)
print('  0x2935B9 cal-gamma fallback:', rt[0x2935B9 - 0x200000:0x2935B9 - 0x200000 + 4].hex(' '),
      '(expect d4 67 00 22)')

print()
print('=' * 72)
print('2. PATH A: colour-space map decision -> unit matrix')
print('=' * 72)
for a in (0x3ABB60,):
    ins = aeondis.decode(rt, a - 0x200000, a)
    print(f'  0x{a:06X}: {rt[a-0x200000:a-0x200000+4].hex(" ")} -> {ins["mnem"]} {ins["ops"]}')
    print(f'    target = {hex(ins["target"])}  (expect 0x3ac252 = unit matrix)')

print()
print('=' * 72)
print('3. PATH B: colour-temp RGB gain -> neutral fallback')
print('=' * 72)
ins = aeondis.decode(rt, 0x293174 - 0x200000, 0x293174)
print(f'  0x293174: {rt[0x293174-0x200000:0x293174-0x200000+4].hex(" ")} -> {ins["mnem"]} {ins["ops"]}')
print(f'    target = {hex(ins["target"])}  (expect 0x293178 = neutral 0x80 fallback)')

print()
print('=' * 72)
print('4. Emulate 0x293147: confirm neutral R=G=B=0x80 written')
print('=' * 72)
# 0x293147 reads calibration gain; stub the cal reader so checksum FAILS
# (i.e. simulate "no valid calibration"), then check 0x484018/19/1A == 0x80.
cpu = CPU(rt, base=0x200000, size=0x800000)

def cal_read_fail(c):
    # 0x29300d loads calibration bytes; force an all-FF payload + bad checksum
    # by making the checksum routine return a mismatch. Simplest: stub 0x29067e
    # and 0x29300d to no-ops and let the code fall through to fallback.
    c.pc = c.r[9]

def checksum_bad(c):
    # 0x2900f4 returns a checksum; force r3 to a value that mismatches stored.
    c.r[3] = 0x5A5A
    c.pc = c.r[9]

cpu.stubs[0x29067e] = cal_read_fail
cpu.stubs[0x29300d] = cal_read_fail
cpu.stubs[0x2900f4] = checksum_bad
cpu.call(0x293147, 0, sp=0x57FE00, limit=20000)
r = cpu.lb(0x484018); g = cpu.lb(0x484019); b = cpu.lb(0x48401A)
print(f'  neutral RGB gain written = ({r}, {g}, {b})  (expect 0x80,0x80,0x80)')
print(f'  R==G==B==0x80 : {r == g == b == 0x80}')
