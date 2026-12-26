"""End-to-end gamma test: start at the firmware's own gamma entry points, let everything
except hardware I/O run natively, and capture what is finally written to the panel's
gamma LUT RAM (0xC23840.., through the write primitive 0x347B47)."""
import re, struct, sys
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon'), '.']
import aeonemu
from aeonemu import RET_MAGIC, Stop
import diff_mode
import mst9u6_hdr_repair as m
from diff_mode import CPU2

SETTINGS, STACK = 0x570000, 0x57FE00
BUF = 0x553514            # calibration record (0x3CA bytes) / fallback tables (3 x 0x140 at +8)
LUT = 0xC23840
LUT_FLAG = 0x564C4C + 0x2A      # per-window write mask, scanned one bit at a time (0x29CE5C)
HW_IO = {0x23D9E7, 0x23DC0F, 0x23D972, 0x23DBB3}
WATCH = {0x293576: 'cal_read', 0x2935BD: 'fallback', 0x2935D2: 'checksum_ok', 0x2935DE: 'data_ok',
         0x290184: 'copy_fallback_table', 0x293655: 'loader', 0x34186D: 'build', 0x29CE18: 'lut',
         0x294C75: 'cond_294C75', 0x29300D: 'cal_load'}


def cal_bytes():
    """A calibration record that is neither all-00 nor all-FF and unlike any firmware table."""
    return bytes(((i * 37 + 11) & 0xFF) for i in range(0x3C0))


def make_cpu(img, cal, extra=None):
    """cal: 'valid' | 'badsum' | 'zerosum' | 'absent'"""
    cpu = CPU2(diff_mode.runtime(img), base=0x200000, size=0x800000)
    cpu.unknown = Counter(); cpu.stubs.clear()
    cpu.r[1] = STACK
    cpu.sw(0x228848, SETTINGS)
    cpu.sh(0x48ADC0, 1)
    # hardware / I/O substitutes -------------------------------------------------------
    def ret(c):
        c.pc = c.r[9]
    rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
    lut, hits, snaps = [], Counter(), {}

    def lut_write(c):
        lut.append((c.r[3], c.r[4], c.r[5]))
        c.pc = c.r[9]
    def cal_load(c):
        # The real function copies the record from flash/EEPROM into BUF; the record is already in memory.
        c.pc = c.r[9]
    def hw_ready(c):
        # Hardware status register polled by the LUT loaders after each table write.  The caller tests
        # the value with the first conditional branch after the call: `beqi r3,N` waits for N,
        # `bnei r3,0` / `and`+`bnei` wait for a set bit.  Answer with whatever it is waiting for.
        pc, x = c.r[9], None
        for _ in range(3):
            x = aeonemu.A.decode(c.mem, pc - 0x200000, pc)
            if x['mnem'] in ('b.beqi', 'b.bnei'):
                break
            pc += x['len']
        want = re.search(r'r3,(0x[0-9a-f]+)', x['ops'])
        c.r[3] = int(want.group(1), 16) if x['mnem'] == 'b.beqi' and want else 0x7FFFFFFF
        c.pc = c.r[9]
    cpu.stubs.update({0x23D9E7: ret, 0x23DC0F: ret, 0x23D972: rv(0), 0x23DBB3: rv(0), 0x347C74: hw_ready,
                      0x347AFF: lut_write, 0x347AF3: lut_write, 0x347B0B: lut_write, 0x347B47: lut_write,
                      0x3488A1: rv(0), 0x29300D: cal_load})
    # calibration record: 8-byte header, 0x3C0 data, CRC16 computed by the firmware's own routine
    rec = bytearray(bytes(8) + (cal_bytes() if cal != 'absent' else bytes(0x3C0)) + bytes(2))
    cpu.mem[BUF - 0x200000:BUF - 0x200000 + 0x3CA] = bytes(rec)
    if cal in ('valid', 'badsum', 'validzeros'):
        cpu.call(0x2900F4, BUF + 8, 0x3C0, sp=STACK, limit=200000)
        crc = cpu.r[3]
        if cal == 'badsum':
            crc ^= 1
        struct.pack_into('<H', rec, 0x3C8, crc)
    cpu.mem[BUF - 0x200000:BUF - 0x200000 + 0x3CA] = bytes(rec)
    if extra:
        cpu.stubs.update(extra)
    return cpu, lut, hits, snaps


def run(img, entry, regs, cal, extra=None, limit=4_000_000, stop_at=(), write_mask=None):
    cpu, lut, hits, snaps = make_cpu(img, cal, extra)
    if write_mask is not None:
        for window in range(4):
            cpu.sh(LUT_FLAG + 0xAC * window, write_mask)
    for r, v in regs.items():
        cpu.r[r] = v
    cpu.r[9] = RET_MAGIC
    cpu.pc = entry
    err, steps, last = None, 0, []
    while True:
        pc = cpu.pc
        if pc == RET_MAGIC:
            break
        if pc in stop_at:
            break
        if pc in WATCH:
            hits[WATCH[pc]] += 1
            if pc in (0x34186D, 0x29CE18):
                snaps[pc] = bytes(cpu.mem[BUF + 8 - 0x200000:BUF + 8 - 0x200000 + 0x3C0])
        last.append(pc); del last[:-16]
        try:
            cpu.step()
        except Stop as e:
            err = str(e); break
        steps += 1
        if steps > limit:
            err = 'step limit'; break
    return dict(lut=lut, hits=dict(hits), snaps=snaps, err=err, pc=hex(cpu.pc), steps=steps,
                last=[hex(x) for x in last], cpu=cpu, r3=cpu.r[3])


def lut_channels(lut):
    ch = {}
    for a, r4, r5 in lut:
        if LUT <= a < LUT + 0x1800:
            ch.setdefault((a - LUT) // 0x800, []).append((a, r4, r5))
    return ch


if __name__ == '__main__':
    imgs = {n: Path(f'firmware-{n}.bin').read_bytes() for n in ('gamma-v2', 'v6')}
    imgs['stock'] = m.load_reference(ROOT / 'research/reference/original-8m.bin')
    for name, img in imgs.items():
        for cal in ('valid', 'badsum', 'absent'):
            r = run(img, 0x37D200, {3: 0, 4: 0xA}, cal)
            ch = lut_channels(r['lut'])
            print(f"DV  {name:9s} {cal:8s} err={r['err']} steps={r['steps']} r3={r['r3']} hits={r['hits']} "
                  f"lut ch={[len(ch.get(i, [])) for i in range(3)]} other={len(r['lut']) - sum(len(v) for v in ch.values())}")
