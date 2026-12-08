"""Determine the colour-temperature RGB gain actually written for HDR Auto vs
HDR Game, by stubbing the colour-temp RGB gain writer 0x3A8851 and the
decision points, then exercising the picture-mode switch path.

Read-only. No firmware modified, no hardware touched.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GP = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'),
                str(ROOT / 'research/vendor/aeon')]

import mst9u6_hdr_repair as m
import runtime_fixtures as fw
from aeonemu import CPU

orig = m.load_reference(ROOT / 'research/reference/original-8m.bin')
fw.IMAGE = bytes(orig[m.MAIN_START:m.DEFLATE_START]) + m.inflate(orig)


def probe(preset, pname):
    cpu, wire, edges = fw.fixture(preset, 1)

    # Intercept 0x3A8851 (colour-temp RGB gain writer): r3 -> 3 bytes R/G/B
    captured = {}

    def gain_writer(c):
        r3 = c.r[3]
        if r3:
            captured['rgb'] = (c.lb(r3), c.lb(r3 + 1), c.lb(r3 + 2))
            captured['ptr'] = r3
        else:
            captured['rgb'] = None
            captured['ptr'] = 0
        c.pc = c.r[9]

    cpu.stubs[0x3A8851] = gain_writer

    # Also intercept 0x38a5ba (colour-temp type dispatcher) to see args
    def dispatcher(c):
        captured['ct_value'] = c.r[3]     # colour temp value
        captured['ct_mode'] = c.r[4]      # picture mode
        c.pc = c.r[9]

    cpu.stubs[0x38A5BA] = dispatcher

    # Now trigger the mode application. The picture-mode setter is 0x380CF6
    # which reads SETTINGS+0x9D. Call it.
    cpu.call(0x380CF6, 0, sp=fw.STACK, limit=2000)
    return captured


print('=' * 72)
print('Colour-temperature RGB gain: HDR Auto vs HDR Game')
print('=' * 72)
for preset, pname in ((0, 'HDR Auto'), (3, 'HDR Game'), (1, 'HDR Photo'),
                      (2, 'HDR Movie'), (4, 'TB400')):
    try:
        cap = probe(preset, pname)
        print(f'  {pname:10s} ct_value={cap.get("ct_value")} '
              f'ct_mode={cap.get("ct_mode")} rgb={cap.get("rgb")} '
              f'ptr={cap.get("ptr")}')
    except Exception as e:
        print(f'  {pname:10s} ERROR: {type(e).__name__}: {e}')
