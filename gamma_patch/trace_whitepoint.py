"""Compare the white-point table written by 0x3a98d4 under HDR Auto (mode 0)
vs HDR Game (mode 3), using the runtime fixture machinery."""
import sys, struct
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO/'src'), str(REPO/'research'), str(REPO/'research/vendor/aeon')]

import mst9u6_hdr_repair as m
import runtime_fixtures as fw
from runtime_fixtures import CPU, SETTINGS, STACK, FLASH_BASE, RET_MAGIC, return_value

# Load the v3 image as the runtime
v3 = Path(r'./firmware-v3.bin').read_bytes()
fw.IMAGE = v3[m.MAIN_START:m.DEFLATE_START] + m.inflate(v3)

# White point table base written by 0x3a98d4
WP = 0x26D290

def run(mode, hdr_input):
    cpu = CPU(fw.IMAGE, base=FLASH_BASE, size=0x380000)
    cpu.stubs.clear()
    cpu.sw(0x228848, SETTINGS)
    cpu.sb(SETTINGS + 0x9D, mode)
    cpu.sh(0x48ADC0, hdr_input)
    cpu.stubs[0x34F340] = return_value(0)
    cpu.stubs[0x294A65] = return_value(0)
    cpu.stubs[0x3805AF] = return_value(128)

    # Reuse the floating-point stubs from replay_hdr_configuration
    def return_double(c, value):
        lo, hi = struct.unpack('<II', struct.pack('<d', value))
        c.r[3], c.r[4] = lo, hi
        c.pc = c.r[9]

    def reported_panel_luminance(c):
        return_double(c, 1000.0)

    def signed_int_to_double(c):
        integer = struct.unpack('<i', struct.pack('<I', c.r[3]))[0]
        return_double(c, float(integer))

    def double_to_int(c):
        value = struct.unpack('<d', struct.pack('<II', c.r[3], c.r[4]))[0]
        c.r[3] = int(value) & 0xFFFFFFFF
        c.pc = c.r[9]

    cpu.stubs.update({
        0x296074: return_value(1),
        0x3A8514: return_value(0),
        0x347C74: return_value(0),
        0x350ECA: return_value(0),
        0x29532C: reported_panel_luminance,
        0x3E7C53: double_to_int,
        0x3E9EE8: signed_int_to_double,
        0x3AAECA: return_value(0),
    })
    cpu.r[1] = STACK
    cpu.r[3] = 0
    cpu.r[4] = 1
    cpu.r[9] = RET_MAGIC
    cpu.pc = 0x295284

    # Snapshot white point table before/after
    base = WP - 0x200000
    before = cpu.mem[base:base+32]

    hit_3a98d4 = False
    for _ in range(20000):
        if cpu.pc == RET_MAGIC or cpu.pc == 0x37D2F2:
            break
        if cpu.pc == 0x3A98D4:
            hit_3a98d4 = True
        cpu.step()

    after = cpu.mem[base:base+32]
    return before, after, hit_3a98d4, hex(cpu.pc)

for mode, name in ((0, 'HDR Auto'), (3, 'HDR Game')):
    before, after, hit, pc = run(mode, 1)
    print(f'=== {name} (mode={mode}) ===')
    print(f'  reached 0x3a98d4: {hit}, final pc={pc}')
    print(f'  before: {before.hex(" ")}')
    print(f'  after : {after.hex(" ")}')
    # Parse as 6 groups of 4-byte LE ints
    vals = struct.unpack('<8I', after)
    print(f'  as uint32: {[hex(v) for v in vals]}')
    print()
