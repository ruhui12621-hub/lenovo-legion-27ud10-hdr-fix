"""Replay same-preset HDRReset on the factory image, without display I/O.

Use --long for three schedules with the original tick and display handlers.
The short cases start with a synthetic 1,800 seconds on the scaler counter.
"""
import argparse
import struct
import sys
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

RESEARCH = Path(__file__).resolve().parent
sys.path[:0] = [str(RESEARCH.parent / 'src'), str(RESEARCH / 'vendor' / 'aeon')]
import aeondis
import mst9u6_hdr_repair as repair
import runtime_fixtures as f

MODES = ['Auto', 'Photo', 'Movie', 'Game', 'TB400']
PRESETS = [0x01, 0x09, 0x08, 0x07, 0x10]


# Video services, register operations and non-timer color functions are modeled here.
def make(mode):
    c, w, _ = f.display_fixture(mode)
    c.mem.extend(bytes(0x3800000))
    off = c._off
    c._off = lambda a, n: 0x800000 + a - 0x80000000 if 0x80000000 <= a <= 0x83000000 - n else off(a, n)

    def fill(c):
        a, v, n = c.r[3:6]
        o = c._off(a, n)
        c.mem[o:o + n] = bytes([v & 255]) * n
        c.pc = c.r[9]
    c.stubs[0x3e2b99] = fill

    def meta(c):
        a = c.r[3]
        for n in range(32):
            c.sb(a + n, 0)
        c.sb(a + 1, 0x1a)
        c.sb(a + 3, 2)
        c.sh(a + 22, 1000)
        c.sh(a + 26, 400)
        c.pc = c.r[9]

    def panel_luminance(c):
        f.return_double(c, 1000.0)

    def dtoi(c):
        c.r[3] = int(struct.unpack('<d', struct.pack('<II', *c.r[3:5]))[0]) & 0xffffffff
        c.pc = c.r[9]

    def itod(c):
        f.return_double(c, float(struct.unpack('<i', struct.pack('<I', c.r[3]))[0]))

    # Restore window lookup and input-mode selection from the factory image.
    for pc in [0x2f6496, 0x294a65]:
        c.stubs.pop(pc, None)
    for pc in (0x359559, 0x347aff, 0x347af3, 0x29d246, 0x347b0b, 0x347b47, 0x350eca,
               0x3aaeca, 0x3da99b, 0x3da889, 0x33fe2e, 0x3a1ba9, 0x397471, 0x3aa72c, 0x3a8fcb,
               0x3d254e, 0x3529e3, 0x352a44, 0x3a1bb3, 0x3a7052, 0x3a7080, 0x3a7069):
        c.stubs[pc] = f.return_value(0)
    c.stubs.update({0x3a94da: meta, 0x29532c: panel_luminance, 0x3e7c53: dtoi, 0x3e9ee8: itod})
    c.sb(f.SETTINGS + 0x3d, 1)
    c.sb(f.SETTINGS + 0x127, 2)
    c.sb(0x564c4c, 1)
    return c, w


def install_eeprom(cpu):
    eeprom = bytearray(65536)

    def write_settings(c):
        device, start, source, count = c.r[3:7]
        assert device == 0xa0
        eeprom[start:start + count] = bytes(c.lb(source + i) for i in range(count))
        c.r[3] = 1
        c.pc = c.r[9]

    def read_settings(c):
        device, start, dest, count = c.r[3:7]
        assert device == 0xa0
        for index, value in enumerate(eeprom[start:start + count]):
            c.sb(dest + index, value)
        c.r[3] = 1
        c.pc = c.r[9]
    cpu.stubs[0x3488a1] = f.return_value(0)
    cpu.stubs[0x350582] = write_settings
    cpu.stubs[0x3506ea] = read_settings


def prepare(slot, mode):
    c, w = make(mode)
    install_eeprom(c)
    for pc in (0x3433f1, 0x343720, 0x343a21, 0x3444b3, 0x296074, 0x36a03a,
               0x38dd99, 0x295284, 0x37e825, 0x37d24a, 0x3851fe, f.DISPLAY_UPDATE):
        assert pc not in c.stubs
    c.sb(0x564c74, slot)
    c.sb(f.SETTINGS + 0x54, slot)
    offset = slot * 0xc0
    # Keep both factory input bytes. The stock detector updates them.
    assert c.lb(0x227210 + offset) == 12 and c.lb(0x22720c + offset) == 1
    c.sb(0x561027, 1)
    for pc, value in [(0x2f0a74, 100), (0x2f083a, 2250), (0x2ee54a, 0)]:
        c.stubs[pc] = f.return_value(value)
    for n in range(8):
        if n == 3:
            c.sb(0x561027, 0)   # active-window fixture
        c.call(0x3444b3, slot, sp=f.STACK, limit=100000)
    assert c.lb(0x227210 + offset) & 12 == 0
    assert c.lb(0x22720c + offset) & 3 == 2
    assert c.lh(f.SECONDS) == 0
    w.clear()
    return c, w


def refresh(c, w, slot, mode, case='stable'):
    # Only change the measurement for the negative timing control.
    if case == 'invalid':
        c.stubs[0x2f083a] = f.return_value(0)
    if case == 'layout':
        c.sb(f.SETTINGS + 0x52, 1)
    if case == 'skip':
        # Synthetic menu value. Execute the original setting-change handler.
        # Immediate dispatch is an ordering test, not proof of UI scheduling.
        c.sb(0x48d98b, 1)
        result = c.call(0x38b0a8, sp=f.STACK, limit=200000)
        assert result == 1
        assert c.lb(0x48ad47) == 1
    c.call(0x3444b3, slot, sp=f.STACK, limit=100000)
    timing = c.lb(0x227210 + slot * 0xc0)
    flags = c.lb(0x22720c + slot * 0xc0)
    assert bool(timing & 12) == (case == 'invalid')
    start = c.lh(f.SECONDS)
    assert c.lb(f.SETTINGS + 0x9d) == mode
    w.clear()
    # Enter at the decoded Set VCP request, stop at the handler join.
    c.sb(0x484230, PRESETS[mode])
    c.sb(0x484231, 0)
    c.r[1], c.r[6], c.r[15], c.pc = f.STACK, 0xef, 0x480000, 0x393869
    watched = (0x38e8e2, 0x38dd99, 0x38e266, 0x38e421, 0x37d2de)
    path = []
    for _ in range(500_000):
        if c.pc == 0x39401a:
            break
        if c.pc in watched:
            path.append(c.pc)
        c.step()
    assert c.pc == 0x39401a
    assert c.lb(f.SETTINGS + 0x9d) == mode and c.lh(f.HDR_INPUT) & 1
    expected = {'stable': 5, 'layout': 0, 'invalid': 2, 'skip': 2}
    assert path == list(watched[:expected[case]]), path
    assert c.lh(f.SECONDS) == (0 if case == 'stable' else start)
    if case == 'invalid':
        assert f.gain_word(w) == 1023
    if case == 'stable':
        assert c.lh(f.GAIN) == 255 and c.lb(f.RAMP_ACTIVE) == 0
    print(f'{case:7} slot={slot} {MODES[mode]:5} timing={timing:02x} flags={flags:02x} '
          f'timer={start}->{c.lh(f.SECONDS)} path=' +
          ','.join(f'{x:x}' for x in path) + ' bus=' + bytes(w).hex(), flush=True)
    w.clear()


def second(c):
    # Sample the last millisecond of each interval as in runtime_fixtures.
    c.sh(f.TICK_COUNTDOWN, 1)
    c.call(f.TICK, sp=f.STACK, limit=20000)
    assert c.lb(f.SECOND_PENDING) == 1 and c.lh(f.TICK_COUNTDOWN) == 1000
    for event in range(0x48ad68, f.SECOND_PENDING):
        c.sb(event, 0)
    c.call(f.DISPLAY_UPDATE, sp=f.STACK, limit=50000)
    assert not c.lb(f.SECOND_PENDING)


def timeline(schedule, mode=1):
    c, w = prepare(2, mode)
    last = schedule[-1] if schedule else 0
    writes = []
    for t in range(1, last + 2514):
        second(c)
        if w:
            writes.append((t, f.gain_word(w)))
            w.clear()
        if t in schedule:
            refresh(c, w, 2, mode)
    expected = [(last + 2400 + j, ((255 - j) * 1023 + 127) // 255) for j in range(1, 112)]
    assert writes == expected, (writes[:3], writes[-3:])
    print('sampled ticks', schedule, 'count', len(writes), 'first', writes[0],
          'last', writes[-1], flush=True)


def verify(long_run):
    for slot in (0, 2):
        for mode in range(5):
            cpu, wire = prepare(slot, mode)
            cpu.sh(f.SECONDS, 1800)
            refresh(cpu, wire, slot, mode)
    for negative in ('invalid', 'layout', 'skip'):
        cpu, wire = prepare(2, 1)
        cpu.sh(f.SECONDS, 1800)
        refresh(cpu, wire, 2, 1, negative)
        if negative == 'skip':
            assert cpu.lb(0x48ad47) == 0
            refresh(cpu, wire, 2, 1)
    # After the 111th write and the following cleanup, the timer is
    # already zero. Use internal gain and finished state to detect a reset.
    cpu, wire = prepare(2, 1)
    cpu.sh(f.SECONDS, 2400)
    for _ in range(112):
        second(cpu)
    assert (cpu.lh(f.GAIN), cpu.lh(f.SECONDS), cpu.lb(0x48419f)) == (144, 0, 1)
    assert wire[-5:] == [96, 0, 94, 2, 66]
    print('post-ramp before EF: gain=144 finished=1')
    refresh(cpu, wire, 2, 1)
    assert cpu.lb(0x48419f) == 0
    print('post-ramp after EF: gain=255 finished=0')
    for t in range(1, 2402):
        cpu.call(0x3851fe, sp=f.STACK, limit=2000)
        if t < 2401:
            assert not wire
    assert f.gain_word(wire) == 1019
    print('post-ramp: first reduction after 2401 direct calls to 0x3851FE')
    if long_run:
        for times in ([], [1800], [1800, 3600]):
            timeline(times)
    print('PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--long', action='store_true', help='also run the three HDR Photo schedules')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run without -O so the verification checks are enabled.')
    image = repair.load_reference(RESEARCH / 'reference' / 'original-8m.bin')
    runtime = image[repair.MAIN_START:repair.DEFLATE_START] + repair.inflate(image)
    decode = aeondis.decode

    @lru_cache(maxsize=None)
    def instruction(addr):
        return decode(runtime, addr - f.FLASH_BASE, addr)

    def cached_decode(data, off, addr=None):
        # Only reuse a decode when the actual instruction bytes still match.
        if (addr is not None and off == addr - f.FLASH_BASE and 0 <= off < len(runtime)
                and data[off:off + 4] == runtime[off:off + 4]):
            return instruction(addr)
        return decode(data, off, addr)

    with patch.object(f, 'IMAGE', runtime), patch.object(aeondis, 'decode', cached_decode):
        verify(args.long)


if __name__ == '__main__':
    main()
