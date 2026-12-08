import sys, struct
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon'), '.']
import diff_mode
import mst9u6_hdr_repair as m
from gamma_xref import dump
stk = diff_mode.runtime(m.load_reference(ROOT / 'research/reference/original-8m.bin'))
def data_refs(rt, addr):
    w = struct.pack('<I', addr); out = []; i = rt.find(w)
    while i >= 0:
        out.append(hex(i + 0x200000)); i = rt.find(w, i + 1)
    return out
def half_refs(rt, addr):
    # movhi r,hi / addi r,r,lo pairs are hard to scan; look for 16-bit halves of split form
    return None
for a in (0x2935E3, 0x29360F, 0x293655, 0x2936A5, 0x37D200):
    print(hex(a), 'as 32-bit data at', data_refs(stk, a))
dump(stk, 0x37E980, 0x37E9B0)
print()
dump(stk, 0x37EDF0, 0x37EE61)
print()
dump(stk, 0x2944D0, 0x294500)
print()
dump(stk, 0x347B47, 0x347B47 + 0x40)
print()
dump(stk, 0x290507, 0x290520)
