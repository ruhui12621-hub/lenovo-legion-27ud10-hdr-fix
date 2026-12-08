"""HDR Auto(mode 0) vs HDR Game(mode 3) write diff.

Runs the real HDR configuration entry (0x295284) with unrelated I/O stubbed.
Everything else (color temp dispatch, white point table read, float library,
color matrix math) executes natively.  All hardware register writes (RIU) and
all non-stack memory writes are logged and diffed between the two modes.
"""
import struct
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon')]
import aeonemu
from aeonemu import CPU as BaseCPU, RET_MAGIC, Stop, s32, M32
import mst9u6_hdr_repair as m

SETTINGS = 0x570000
STACK = 0x57FE00
LO = 0x570000
HI = 0x580000


class CPU2(BaseCPU):
    """Base emulator plus the carry/abs instructions used by the float library."""

    def _exec(self, x, pc, nxt):
        n, v, r = x['name'], x['vals'], self.r
        op = n.split('.', 1)[1]
        try:
            super()._exec(x, pc, nxt)
            return
        except Stop as e:
            if not str(e).startswith('not emulated'):
                raise
            self.unknown[op] += 1
        R = lambda ch: r[v[ch][1]]
        a, b = R('A'), R('B') if 'B' in v else r[v['D'][1]]
        base = op.rstrip('s') if op.endswith('s') and not op.endswith('ss') else op
        if base in ('addc', 'addcn', 'addcqq'):
            cin = self.f if base == 'addc' else (not self.f)
            res = a + b + cin
            out = res > M32
            r[v['D'][1]] = res & M32
            if not op.endswith('_s'):
                self.f = out
        elif base in ('subc', 'subcn', 'subcqq'):
            cin = (not self.f) if base == 'subc' else self.f
            res = a - b - cin
            r[v['D'][1]] = res & M32
            if not op.endswith('_s'):
                self.f = 0 <= res <= M32
        elif base == 'subb':
            res = a - b - (1 if self.f else 0)
            r[v['D'][1]] = res & M32
            self.f = res < 0
        elif base == 'abs':
            r[v['D'][1]] = (s32(a) if s32(a) >= 0 else -s32(a)) & M32
        else:
            raise Stop('not emulated: %s at %#x' % (n, pc))


def runtime(img):
    return bytes(img[m.MAIN_START:m.DEFLATE_START]) + m.inflate(img)


def run(img, mode, extra_stubs=None, watch=None):
    cpu = CPU2(runtime(img), base=0x200000, size=0x380000)
    cpu.unknown = Counter()
    cpu.stubs.clear()
    cpu.r[1] = STACK
    cpu.sw(0x228848, SETTINGS)
    cpu.sb(SETTINGS + 0x9D, mode)
    cpu.sh(0x48ADC0, 1)
    cpu.mem[0x570000 - 0x200000 + 0x144] = 1   # color temp type slot (guess, logged)

    hw = []        # hardware register writes
    mem = []       # non-stack memory writes
    calls = Counter()

    def wr(c):
        hw.append((c.r[3], c.r[4] & 255, c.r[9] - 2))
        c.pc = c.r[9]

    def wmask(c):
        reg, val, msk = c.r[3], c.r[4], c.r[5]
        hw.append((reg, val & msk, msk, c.r[9] - 2))
        c.pc = c.r[9]

    def rd(c):
        c.r[3] = 0
        c.pc = c.r[9]

    def rd16(c):
        c.r[3] = 0
        c.pc = c.r[9]

    def ret_double(c, value):
        c.r[3], c.r[4] = struct.unpack('<II', struct.pack('<d', value))
        c.pc = c.r[9]

    rv = lambda value: (lambda c: (c.r.__setitem__(3, value), c.__setattr__('pc', c.r[9])))

    ret = rv(0)

    cpu.stubs.update({
        0x23D9E7: wr, 0x23DC0F: wmask, 0x23D972: rd, 0x23DBB3: rd16,
        0x241708: ret, 0x20E375: ret, 0x23F9EE: ret,
        0x296074: rv(1), 0x3A8514: rv(0), 0x347C74: rv(0), 0x350ECA: rv(0),
        0x3AAECA: rv(0), 0x34F340: rv(0), 0x294A65: rv(0),
        # calibration EEPROM reads: absent / checksum mismatch (neutral fallback)
        0x29067E: rv(0), 0x29300D: rv(0), 0x2900F4: rv(0x5A5A),
    })
    if extra_stubs:
        cpu.stubs.update(extra_stubs)

    orig_sb, orig_sh, orig_sw = cpu.sb, cpu.sh, cpu.sw
    pc_of = [0]

    def log_write(a, v, n):
        if LO <= a < HI or 0x484000 <= a < 0x490000 or 0x200000 <= a < 0x500000:
            if not (STACK - 0x1000 <= a < STACK + 0x100):
                mem.append((a, v, n))

    def sb(a, v):
        log_write(a, v & 255, 1); orig_sb(a, v)
    def sh(a, v):
        log_write(a, v & 0xFFFF, 2); orig_sh(a, v)
    def sw(a, v):
        log_write(a, v & M32, 4); orig_sw(a, v)
    cpu.sb, cpu.sh, cpu.sw = sb, sh, sw

    # panel bus model, as in the research fixture (start/stop edges + bytes on the wire)
    cpu.call(0x380DA3, sp=0x57FE00, limit=200)
    cpu.sw(0x48423C, 0x571000)
    cpu.sb(0x571000 + 0x8A8, 0x40)
    wire = []
    bus = {0x3DB36C: rv(1), 0x3E2A8A: rv(1),
           0x34FFF8: (lambda c: (wire.append(c.r[3] & 255), c.r.__setitem__(3, 1), c.__setattr__('pc', c.r[9]))),
           0x3501CF: rv(1), 0x350120: rv(1)}
    cpu.stubs.update(bus)
    del hw[:], mem[:]
    calls.clear()

    cpu.r[3] = 0
    cpu.r[4] = 1
    cpu.r[9] = RET_MAGIC
    cpu.pc = 0x295284
    err = None
    steps = 0
    last = []
    hits = set()   # addresses from `watch` that were actually executed
    while True:
        pc = cpu.pc
        if pc == RET_MAGIC:
            break
        if watch and pc in watch:
            hits.add(pc)
        if pc in cpu.stubs:
            pass
        else:
            x = aeonemu.A.decode(cpu.mem, pc - 0x200000, pc)
            if x and x['mnem'] == 'b.jal':
                calls[hex(x['target'])] += 1
        last.append(pc)
        del last[:-24]
        try:
            cpu.step()
        except Stop as e:
            err = str(e)
            break
        steps += 1
        if steps > 3_000_000:
            err = 'step limit'
            break
    return dict(hw=hw, mem=mem, calls=calls, err=err, steps=steps, pc=hex(cpu.pc), cpu=cpu, last=last, wire=wire,
                hits=hits)


if __name__ == '__main__':
    img = Path('./firmware-v4.bin').read_bytes()
    for mode in (0, 3):
        res = run(img, mode)
        print('mode', mode, 'steps', res['steps'], 'end pc', res['pc'], 'err', res['err'],
              'hw', len(res['hw']), 'mem', len(res['mem']))
        print('  unknown ops:', dict(res['cpu'].unknown))
