"""Whole display-update flow: enter at the real HDR input configuration branch and run to
the end of the display update.  Hardware register writes (RIU) are logged and diffed
between picture modes.  Only functions that cannot be emulated are skipped."""
import struct, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon')]
import aeonemu
from aeonemu import RET_MAGIC, Stop, M32
import mst9u6_hdr_repair as m
from diff_mode import CPU2, SETTINGS, STACK, runtime

HDR_INPUT = 0x48ADC0


def run(img, mode, extra=None, max_steps=2_000_000):
    cpu = CPU2(runtime(img), base=0x200000, size=0x800000)
    cpu.unknown = Counter()
    cpu.stubs.clear()
    cpu.sw(0x228848, SETTINGS)
    cpu.sb(SETTINGS + 0x9D, mode)
    cpu.sh(HDR_INPUT, 1)
    cpu.sb(0x571934, 1)
    cpu.sb(0x48DADE, 1)
    hw, calls = [], Counter()

    def wr(c):
        hw.append(('w', c.r[3], c.r[4] & 255)); c.pc = c.r[9]
    def wmask(c):
        hw.append(('m', c.r[3], c.r[4] & 255, c.r[5] & 255)); c.pc = c.r[9]
    def rd(c):
        a = c.r[3]; c.r[3] = hw_reads.get(a, 0); c.pc = c.r[9]
    def rd16(c):
        c.r[3] = 0; c.pc = c.r[9]
    rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
    hw_reads = {}
    cpu.stubs.update({
        0x23D9E7: wr, 0x23DC0F: wmask, 0x23D972: rd, 0x23DBB3: rd16,
        0x241708: rv(0), 0x20E375: rv(0), 0x23F9EE: rv(0),
        0x2F6496: rv(0),                     # unrelated periodic input update
        0x29067E: rv(0), 0x29300D: rv(0), 0x2900F4: rv(0x5A5A),   # no calibration EEPROM
    })
    if extra:
        cpu.stubs.update(extra)

    # same panel-state initialisation as the research fixture
    cpu.call(0x380DA3, sp=0x57FE00, limit=200)
    assert cpu.lw(0x55018C) == 0x38142E
    cpu.sw(0x48423C, 0x571000)
    cpu.sb(0x571000 + 0x8A8, 0x40)
    del hw[:]
    calls.clear()

    cpu.sb(0x485FF2, 0)
    cpu.r[1] = STACK
    cpu.r[14] = 0
    cpu.r[15] = 1
    cpu.r[9] = RET_MAGIC
    cpu.pc = 0x37D2BA
    err, steps, last = None, 0, []
    while steps < max_steps:
        pc = cpu.pc
        if pc == RET_MAGIC:
            break
        if pc not in cpu.stubs:
            x = aeonemu.A.decode(cpu.mem, pc - 0x200000, pc)
            if x and x['name'] in ('b.jal', 'b.jalr'):
                calls[hex(x['target'])] += 1
        last.append(pc); del last[:-40]
        try:
            cpu.step()
        except Stop as e:
            err = str(e); break
        steps += 1
    return dict(hw=hw, calls=calls, err=err, steps=steps, pc=hex(cpu.pc), cpu=cpu, last=last)


if __name__ == '__main__':
    img = Path('./firmware-v4.bin').read_bytes()
    for mode in (0, 3):
        r = run(img, mode)
        print('mode', mode, 'steps', r['steps'], 'end', r['pc'], 'err', r['err'], 'hw writes', len(r['hw']))
        if r['err']:
            print('   last pcs:', ' '.join(hex(p) for p in r['last'][-12:]))
