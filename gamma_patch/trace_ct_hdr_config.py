"""Final decisive trace: capture the colour-temperature RGB gain written during
HDR input configuration (0x295284), for HDR Auto vs HDR Game.

Stubs 0x3A8851 (RGB gain writer, r3 -> 3 bytes R/G/B) and 0x38A5BA
(colour-temp dispatcher, r3=ct value, r4=picture mode) while replaying the
HDR configuration path, mirroring runtime_fixtures.replay_hdr_configuration.
"""
import sys
import struct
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


def return_double(cpu, value):
    cpu.r[3], cpu.r[4] = struct.unpack('<II', struct.pack('<d', value))
    cpu.pc = cpu.r[9]


def run(preset, pname):
    cpu, wire, edges = fw.display_fixture(preset)

    # same stubs as replay_hdr_configuration
    def reported_panel_luminance(c):
        return_double(c, 1000.0)
    def signed_int_to_double(c):
        integer = struct.unpack('<i', struct.pack('<I', c.r[3]))[0]
        return_double(c, float(integer))
    def double_to_int(c):
        value = struct.unpack('<d', struct.pack('<II', c.r[3], c.r[4]))[0]
        c.r[3] = int(value) & 0xFFFFFFFF
        c.pc = c.r[9]
    def ret0(c):
        c.r[3] = 0; c.pc = c.r[9]
    def ret1(c):
        c.r[3] = 1; c.pc = c.r[9]

    cpu.stubs.update({
        0x296074: ret1,
        0x3A8514: ret0,
        0x347C74: ret0,
        0x350ECA: ret0,
        0x29532C: reported_panel_luminance,
        0x3E7C53: double_to_int,
        0x3E9EE8: signed_int_to_double,
        0x3AAECA: ret0,
    })

    cap = {}

    def gain_writer(c):
        r3 = c.r[3]
        cap['rgb'] = (c.lb(r3), c.lb(r3 + 1), c.lb(r3 + 2)) if r3 else None
        cap['rgb_ptr'] = r3
        c.pc = c.r[9]

    def dispatcher(c):
        cap['ct_value'] = c.r[3]
        cap['ct_mode'] = c.r[4]
        c.pc = c.r[9]

    cpu.stubs[0x3A8851] = gain_writer
    cpu.stubs[0x38A5BA] = dispatcher

    cpu.r[1] = fw.STACK
    cpu.r[3] = 0
    cpu.r[4] = 1  # enabled
    cpu.r[9] = 0x57FFFC  # RET_MAGIC-ish
    cpu.pc = 0x295284
    for _ in range(20000):
        if cpu.pc == 0x37D2F2:
            break
        cpu.step()
    return cap


print('=' * 72)
print('HDR input configuration: colour-temp RGB gain per picture mode')
print('=' * 72)
for preset, pname in ((0, 'HDR Auto'), (3, 'HDR Game'), (1, 'HDR Photo'),
                      (2, 'HDR Movie'), (4, 'TB400')):
    try:
        cap = run(preset, pname)
        print(f'  {pname:10s} ct_value={cap.get("ct_value")!r} '
              f'ct_mode={cap.get("ct_mode")!r} rgb={cap.get("rgb")!r}')
    except Exception as e:
        print(f'  {pname:10s} ERROR: {type(e).__name__}: {e}')
