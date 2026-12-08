import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon'), '.']
import aeondis, diff_mode
import mst9u6_hdr_repair as m

stk = diff_mode.runtime(m.load_reference(ROOT / 'research/reference/original-8m.bin'))
N = len(stk)

def callers(rt, target):
    out = []
    for pc in range(0, N - 4, 2):
        x = aeondis.decode(rt, pc, pc + 0x200000)
        if x and x['mnem'] in ('b.jal', 'b.j') and x.get('target') == target:
            out.append(pc + 0x200000)
    return sorted(set(out))

def imm_refs(rt, value):
    """instructions whose printed operands contain the hex constant"""
    s = hex(value)
    out = []
    for pc in range(0, N - 4, 2):
        x = aeondis.decode(rt, pc, pc + 0x200000)
        if x and s in x['ops']:
            out.append((pc + 0x200000, x['mnem'], x['ops']))
    return out

def dump(rt, a, b, mark=()):
    pc = a
    while pc < b:
        x = aeondis.decode(rt, pc - 0x200000, pc)
        print(f"{pc:06x} {'**' if pc in mark else '  '} {x['mnem']:10s} {x['ops']}")
        pc += x['len']

if __name__ == '__main__':
    for name, t in (('cal read 0x293576', 0x293576), ('gamma loader 0x293655', 0x293655),
                    ('LUT build 0x29CE18', 0x29CE18), ('0x34186D', 0x34186D), ('0x29D2B3', 0x29D2B3),
                    ('0x290184 fallback copy', 0x290184), ('0x297788 table decoder', 0x297788),
                    ('DV 0x37D200', 0x37D200), ('0x37EE?? auto handler', 0x37EE5B)):
        c = callers(stk, t)
        print(f'{name}: {len(c)} callers -> {[hex(x) for x in c]}')
    print()
    dump(stk, 0x293576, 0x293576 + 0x110)
    print()
    dump(stk, 0x293655, 0x293655 + 0x90)
    print()
    dump(stk, 0x37EE30, 0x37EE90)
    print()
    dump(stk, 0x37D200, 0x37D260)
