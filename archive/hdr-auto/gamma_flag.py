import sys
from pathlib import Path
sys.path[:0] = ['.', '../../src',
                '../../research',
                '../../research/vendor/aeon']
import gamma_e2e as g, aeonemu, aeondis
import mst9u6_hdr_repair as m
stk = m.load_reference(Path(__file__).resolve().parents[2] / 'research/reference/original-8m.bin')
rt = g.diff_mode.runtime(stk)
N = len(rt)
# linear sweep at every 2-byte position is unreliable; do a targeted scan: every instruction that
# stores to offset 0x2a / 0x2b / 0x28 (halfword) and every movhi 0x56 + addi 0x4c4c pair.
hits = []
pc = 0
dec = aeonemu.A.decode
xrefs_base = []
for off in range(0, N - 4, 2):
    x = dec(rt, off, off + 0x200000)
    if not x: continue
    ops = x['ops']
    if x['mnem'] in ('b.sh', 'b.sb', 'b.sw') and (ops.startswith('0x2a(') or ops.startswith('0x2b(') or ops.startswith('0x29(') or ops.startswith('0x28(')):
        hits.append((off + 0x200000, x['mnem'], ops))
    if '0x4c4c' in ops:
        xrefs_base.append((off + 0x200000, x['mnem'], ops))
print('stores to +0x28..+0x2b:', len(hits))
for h in hits: print('  %#x %s %s' % h)
print('refs to 0x564c4c base:', len(xrefs_base))
for h in xrefs_base: print('  %#x %s %s' % h)
