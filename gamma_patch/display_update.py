"""Run the whole display update (0x3814E7) for each pending-event flag and each picture mode,
logging every hardware register write.  Only non-emulable I/O is skipped."""
import struct, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon')]
import aeonemu
from aeonemu import RET_MAGIC, Stop
import mst9u6_hdr_repair as m
from diff_mode import CPU2, SETTINGS, STACK, runtime

EVENTS = range(0x48AD68, 0x48AD70)
EXTRA = {}
WATCH = {0x37D2BA, 0x295284, 0x37E825, 0x38DA6F, 0x293655, 0x3ABB40, 0x29532C, 0x38A5BA, 0x3A96F5}


def run(img, mode, events, extra=None, max_steps=3_000_000):
    cpu = CPU2(runtime(img), base=0x200000, size=0x800000)
    cpu.unknown = Counter()
    cpu.stubs.clear()
    cpu.sw(0x228848, SETTINGS)
    cpu.sb(SETTINGS + 0x9D, mode)
    cpu.sh(0x48ADC0, 1)
    cpu.sb(0x571934, 1)
    cpu.sb(0x48DADE, 1)
    hw, calls = [], Counter()

    def wr(c):
        hw.append(('w', c.r[3], c.r[4] & 255)); c.pc = c.r[9]
    def wmask(c):
        hw.append(('m', c.r[3], c.r[4] & 255, c.r[5] & 255)); c.pc = c.r[9]
    def rd(c):
        c.r[3] = 0; c.pc = c.r[9]
    def rd16(c):
        c.r[3] = 0; c.pc = c.r[9]
    rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
    cpu.stubs.update({
        0x23D9E7: wr, 0x23DC0F: wmask, 0x23D972: rd, 0x23DBB3: rd16,
        0x241708: rv(0), 0x20E375: rv(0), 0x23F9EE: rv(0),
        0x2F6496: rv(0),
        0x29067E: rv(0), 0x29300D: rv(0), 0x2900F4: rv(0x5A5A),
    })
    cpu.call(0x380DA3, sp=0x57FE00, limit=200)
    cpu.sw(0x48423C, 0x571000)
    cpu.sb(0x571000 + 0x8A8, 0x40)
    cpu.stubs.update(EXTRA)
    if extra:
        cpu.stubs.update(extra)
    for e in EVENTS:
        cpu.sb(e, 1 if e in events else 0)
    del hw[:]; calls.clear()
    err, steps, last = None, 0, []
    reached = set()
    cpu.r[1] = STACK; cpu.r[9] = RET_MAGIC; cpu.pc = 0x3814E7
    while steps < max_steps:
        pc = cpu.pc
        if pc == RET_MAGIC:
            break
        if pc not in cpu.stubs:
            x = aeonemu.A.decode(cpu.mem, pc - 0x200000, pc)
            if x and x['name'] in ('b.jal', 'b.jalr'):
                calls[hex(x['target'])] += 1
        last.append(pc); del last[:-30]
        try:
            cpu.step()
        except Stop as e:
            err = str(e); break
        steps += 1
    return dict(hw=hw, calls=calls, err=err, steps=steps, pc=hex(cpu.pc), last=last, cpu=cpu, reached=reached)


if __name__ == '__main__':
    img = Path('./firmware-v4.bin').read_bytes()
    for e in EVENTS:
        r = run(img, 0, (e,))
        hit = [k for k in ('0x295284', '0x37e825', '0x38da6f', '0x293655', '0x3abb40') if k in r['calls']]
        print(f'event 0x{e:06X}: steps {r["steps"]} end {r["pc"]} err {r["err"]} hw {len(r["hw"])} hits {hit}')
        if r['err']:
            print('    pcs:', ' '.join(r['last'][-8:]))
