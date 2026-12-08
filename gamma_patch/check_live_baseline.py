"""Offline identification of the *actual* flashed firmware from the read-only
ISP prefix captured earlier.  No hardware access, no flashing.

Distinguishes dual-v1.0.1 from gamma-v2 by inspecting the two patches that
only gamma-v2 carries:
  * 0x2935B9  forced-fallback branch (ca = factory, 22 = forced)
  * 7 built-in fallback gamma tables (factory curves vs new_table.bin)
Also confirms the two shared patches (dimming skip, HDR Auto bright profile).
"""
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GP = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
import mst9u6_hdr_repair as m

lp = (GP / 'live_prefix.bin').read_bytes()
new_table = (GP / 'new_table.bin').read_bytes()
print(f'live_prefix.bin = {len(lp)} bytes (0x{len(lp):X})')

# --- decompress the DEFLATE stream that lives inside the prefix ---
stream = lp[m.DEFLATE_START:m.DEFLATE_END]
dec = zlib.decompressobj(-15).decompress(stream)
print(f'DEFLATE 0x{m.DEFLATE_START:X}..0x{m.DEFLATE_END:X} -> {len(dec)} bytes; '
      f'RUNTIME_BASE=0x{m.RUNTIME_BASE:X}')


def rt(addr, n):
    off = addr - m.RUNTIME_BASE
    return dec[off:off + n]


def flash(addr, n):
    return lp[addr:addr + n]


print()
print('--- patches SHARED by dual-v1.0.1 and gamma-v2 ---')
print('  0x38190F dimming skip :', rt(0x38190F, 4).hex(' '),
      '(patched=80 01 80 01)')
print('  0x380D3F HDR Auto prof:', rt(0x380D3F, 3).hex(' '),
      '(dual/g2=20 c3 bc / factory=20 c1 00)')
print()
print('--- patches ONLY gamma-v2 carries ---')
cal = rt(0x2935B9, 4).hex(' ')
print('  0x2935B9 cal-fallback :', cal,
      '  factory=d4 67 00 ca  |  forced=d4 67 00 22')
offs = (0x431F7, 0x43344, 0x43484, 0x435C4, 0x43704, 0x43844, 0x43984)
same = all(flash(a, 320) == new_table for a in offs)
print(f'  7 fallback tables == new_table.bin : {same}')
print('  table[0] head:', flash(offs[0], 16).hex(' '))

forced = cal.startswith('d4 67 00 22') and same
print()
if forced:
    verdict = 'gamma-v2 IS FLASHED (HDR Auto hard-reads the new 3-ch balanced table)'
elif cal.startswith('d4 67 00 ca') and not same:
    verdict = 'dual-v1.0.1 IS FLASHED (HDR Auto still reads shared calibration)'
else:
    verdict = 'MIXED / UNEXPECTED - inspect manually'
print('  >>> VERDICT:', verdict)
