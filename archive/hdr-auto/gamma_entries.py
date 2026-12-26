import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon'), '.']
import aeondis, diff_mode
import mst9u6_hdr_repair as m
from gamma_xref import dump
stk = diff_mode.runtime(m.load_reference(ROOT / 'research/reference/original-8m.bin'))
import re
JAL = {}
N = len(stk)
for pc in range(0, N - 4, 2):
    x = aeondis.decode(stk, pc, pc + 0x200000)
    if x and x['mnem'] in ('b.jal', 'b.j'):
        t = re.search(r'0x([0-9a-f]+)$', x['ops'])
        if t:
            JAL.setdefault(int(t.group(1), 16), []).append(pc + 0x200000)
def callers(t):
    return [hex(x) for x in sorted(set(JAL.get(t, [])))]
def func_start(rt, inner):
    """walk back to the instruction after the previous `jr r9` that is followed by a stack-adjust prologue"""
    # linear scan from a page-aligned point below is unreliable; instead scan forward from candidate window
    best = None
    p = inner - 0x800
    prev_jr = None
    while p < inner:
        x = aeondis.decode(rt, p - 0x200000, p)
        if x is None:
            p += 2; continue
        if x['mnem'] == 'b.jr' and x['ops'] == 'r9' and prev_jr is not None:
            pass
        if x['mnem'] == 'b.jr' and x['ops'] == 'r9':
            prev_jr = p + x['len']
        p += x['len']
    return prev_jr
for name, inner in (('DV caller fn', 0x37E9A4), ('DV mode 0xC block', 0x37EE5B), ('0x2936A5 caller fn', 0x2944F6)):
    s = func_start(stk, inner)
    print(f'{name}: inner {inner:#x} start~{s:#x}' if s else f'{name}: ?')
    if s:
        c = callers(s)
        print('   callers:', c)
        dump(stk, s, s + 0x40)
    print()
dump(stk, 0x2936A5, 0x2936A5 + 0x110)
