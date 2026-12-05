"""Trace the firmware's timed path and panel gain bytes without hardware."""

import argparse
import json
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'src'), str(HERE / 'vendor' / 'aeon')]
import mst9u6_hdr_repair as repair
import runtime_fixtures as fw


WATCH = {
    0x397165: 'millisecond tick',
    0x3814E7: 'periodic display handler',
    0x38190F: 'patched call site',
    0x3851FE: 'timed gain ramp',
    0x341E4A: '8-bit gain wrapper',
    0x3DD694: 'OLEDAdjustBrightness log and gain scaling',
    0x38142E: 'panel register writer',
    0x3503AF: 'panel I2C transfer',
}


def capture(image, last_step=False):
    fw.IMAGE = image[repair.MAIN_START:repair.DEFLATE_START] + repair.inflate(image)
    cpu, bus, edges = fw.display_fixture()
    if last_step:
        cpu.sh(fw.GAIN, 145)
        cpu.sh(fw.SECONDS, 110)
        cpu.sb(fw.RAMP_ACTIVE, 1)
    else:
        cpu.sh(fw.SECONDS, 2400)

    hits = []
    original_step = cpu.step

    def trace_step():
        if cpu.pc in WATCH:
            hits.append((cpu.pc, cpu.r[3], cpu.r[4]))
        original_step()

    cpu.step = trace_step
    assert cpu.lw(0x55018C) == 0x38142E
    fw.run_sampled_second(cpu)
    gain = fw.gain_word(bus)
    if gain is not None:
        g8 = 144 if last_step else 254
        assert [a for a, _, _ in hits] == list(WATCH)
        assert (0x3DD694, g8) == hits[5][:2]
        assert hits[6] == (0x38142E, 0x005E, gain)
        assert hits[7] == (0x3503AF, 0x60, 0x005E)
        assert gain == (g8 * 1023 + 127) // 255
        assert edges == ['start', 'stop']
    else:
        assert [a for a, _, _ in hits] == list(WATCH)[:3] and not edges
    return {'entries': [{'address': hex(a), 'label': WATCH[a], 'r3': r3, 'r4': r4} for a, r3, r4 in hits],
            'gain_ram_after': cpu.lh(fw.GAIN), 'gain_on_bus': gain, 'i2c_frame_hex': bytes(bus).hex(' ')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backup', type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with Python assertions enabled.')
    original = repair.load_reference(args.backup)
    candidate = repair.build(original)
    first = capture(original)
    last = capture(original, last_step=True)
    patched = capture(candidate)
    assert first['i2c_frame_hex'] == '60 00 5e 03 fb'
    assert last['i2c_frame_hex'] == '60 00 5e 02 42'
    assert patched['gain_on_bus'] is None and patched['gain_ram_after'] == 255
    print(json.dumps({'original_first_reduction': first, 'original_final_reduction': last,
                      'patched_at_first_threshold': patched}, indent=2))


if __name__ == '__main__':
    main()
