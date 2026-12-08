import sys, re
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon'), '.']
import aeondis, diff_mode
import mst9u6_hdr_repair as m
from gamma_xref import dump

stk = diff_mode.runtime(m.load_reference(ROOT / 'research/reference/original-8m.bin'))
N = len(stk)
# index every decoded instruction once
JAL = {}
for pc in range(0, N - 4, 2):
    x = aeondis.decode(stk, pc, pc + 0x200000)
    if x and x['mnem'] in ('b.jal', 'b.j'):
        t = re.search(r'0x([0-9a-f]+)$', x['ops'])
        if t:
            JAL.setdefault(int(t.group(1), 16), []).append(pc + 0x200000)

def callers(t):
    return sorted(set(JAL.get(t, [])))

if __name__ == '__main__':
    for name, t in (('cal read 0x293576', 0x293576), ('0x2935E3', 0x2935E3), ('0x29360F', 0x29360F),
                    ('gamma loader 0x293655', 0x293655), ('0x2936A5', 0x2936A5),
                    ('LUT build 0x29CE18', 0x29CE18), ('0x34186D', 0x34186D), ('0x29D2B3', 0x29D2B3),
                    ('fallback copy 0x290184', 0x290184), ('decoder 0x297788', 0x297788),
                    ('DV 0x37D200', 0x37D200), ('0x3417C9', 0x3417C9), ('0x3E78BC', 0x3E78BC)):
        c = callers(t)
        print(f'{name}: {len(c)} -> {[hex(x) for x in c]}')
    print('\n--- function containing 0x37EE5B: search backwards for prologue')
    pc = 0x37EE5B
    # find preceding jr r9 then next prologue
    lo = pc - 0x600
    starts = []
    p = lo
    while p < pc:
        x = aeondis.decode(stk, p - 0x200000, p)
        if x['mnem'].startswith('b.jr') and 'r9' in x['ops']:
            starts.append(p)
        p += x['len']
    print('jr r9 before:', [hex(s) for s in starts[-4:]])
    dump(stk, 0x29065C, 0x29067E)
    print()
    dump(stk, 0x34186D, 0x34186D + 0x80)
