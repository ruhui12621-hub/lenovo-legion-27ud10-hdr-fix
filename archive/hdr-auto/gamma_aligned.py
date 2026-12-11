import sys, re
from pathlib import Path
sys.path[:0] = ['.', '../../src', '../../research', '../../research/vendor/aeon']
import gamma_e2e as g, aeonemu
import mst9u6_hdr_repair as m
stk = m.load_reference(Path(__file__).resolve().parents[2] / 'research/reference/original-8m.bin')
rt = g.diff_mode.runtime(stk)
dec = aeonemu.A.decode
seeds = []
for off in range(0, 0x200000, 2):
    x = dec(rt, off, off + 0x200000)
    if x and x['mnem'] == 'b.jr' and x['ops'] == 'r9':
        seeds.append(off + x['len'])
funcs = {}   # start -> list of (addr, mnem, ops)
for s in seeds:
    pc = s; seq = []
    for k in range(600):
        x = dec(rt, pc, pc + 0x200000)
        if not x or x['mnem'] == '.invalid': break
        seq.append((pc + 0x200000, x['mnem'], x['ops'])); pc += x['len']
        if x['mnem'] == 'b.jr' and x['ops'] == 'r9': break
    funcs[s + 0x200000] = seq
if __name__ == '__main__':
    for s, seq in funcs.items():
        txt = ' '.join(o for _, _, o in seq)
        if '0x4c4c' in txt and any(mn in ('b.sh', 'b.sb') and re.match(r'0x2[89ab]\(', o) for _, mn, o in seq):
            print('=== function %#x (%d instrs)' % (s, len(seq)))
            for a, mn, o in seq:
                mark = '  <<' if ('0x4c4c' in o or re.match(r'0x2[89ab]\(', o)) else ''
                print('  %#x %-9s %s%s' % (a, mn, o, mark))
