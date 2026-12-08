"""Run the whole display-update routine for each pending event and picture mode; report
who writes the per-window gamma-LUT enable flag (0x564C4C + 0xAC*w + 0x2A) and whether
the shared gamma loader (0x293655) is reached."""
import sys
from pathlib import Path
sys.path.insert(0, '.')
import display_update as du, aeonemu
from aeonemu import RET_MAGIC
import mst9u6_hdr_repair as m
stk = m.load_reference(Path(__file__).resolve().parent.parent / 'research/reference/original-8m.bin')
rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
BASE, LO, HI = 0x564C4C, 0x564C4C, 0x564C4C + 0xAC * 4

def run_watched(img, mode, event, extra=None):
    orig = du.run
    # wrap cpu memory stores after du.run creates the cpu: easiest is to re-implement by patching CPU2.sb/sh
    from diff_mode import CPU2
    writes = []
    osb, osh = CPU2.sb, CPU2.sh
    def sb(self, a, v):
        if LO <= a < HI and (a - LO) % 0xAC == 0x2A:
            writes.append((self.pc, a, v & 255))
        osb(self, a, v)
    def sh(self, a, v):
        if LO <= a < HI and (a - LO) % 0xAC == 0x2A:
            writes.append((self.pc, a, v & 0xFFFF))
        osh(self, a, v)
    CPU2.sb, CPU2.sh = sb, sh
    try:
        r = du.run(img, mode, (event,), extra=extra)
    finally:
        CPU2.sb, CPU2.sh = osb, osh
    r['flag_writes'] = writes
    return r

if __name__ == '__main__':
    img = Path('./firmware-v6.bin').read_bytes()
    for e in du.EVENTS:
        for mode in (0, 3):
            r = run_watched(img, mode, e)
            fw = [(hex(pc), hex(a), v) for pc, a, v in r['flag_writes']]
            print(f'event 0x{e:06X} mode {mode}: end {r["pc"]} err {str(r["err"])[:50]} steps {r["steps"]} '
                  f'loader={r["calls"].get("0x293655", 0)} lut={r["calls"].get("0x29ce18", 0)} flag_writes={fw[:6]}')
