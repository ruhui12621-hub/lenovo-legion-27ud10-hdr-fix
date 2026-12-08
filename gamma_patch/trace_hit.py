"""Find what RAM the HDR config flow actually writes, diffing HDR Auto (0) vs
HDR Game (3). Track every sb/sw/sh write target during replay_hdr_configuration."""
import sys, struct
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO/'src'), str(REPO/'research'), str(REPO/'research/vendor/aeon')]

import mst9u6_hdr_repair as m
import runtime_fixtures as fw
from runtime_fixtures import CPU, SETTINGS, STACK, FLASH_BASE, RET_MAGIC, return_value

v3 = Path(r'./firmware-v3.bin').read_bytes()
fw.IMAGE = v3[m.MAIN_START:m.DEFLATE_START] + m.inflate(v3)

def return_double(c, value):
    lo, hi = struct.unpack('<II', struct.pack('<d', value))
    c.r[3], c.r[4] = lo, hi
    c.pc = c.r[9]

def run(mode):
    cpu = CPU(fw.IMAGE, base=FLASH_BASE, size=0x380000)
    cpu.stubs.clear()
    cpu.sw(0x228848, SETTINGS)
    cpu.sb(SETTINGS + 0x9D, mode)
    cpu.sh(0x48ADC0, 1)
    cpu.stubs[0x34F340] = return_value(0)
    cpu.stubs[0x294A65] = return_value(0)
    cpu.stubs[0x3805AF] = return_value(128)

    cpu.stubs.update({
        0x296074: return_value(1),
        0x3A8514: return_value(0),
        0x347C74: return_value(0),
        0x350ECA: return_value(0),
        0x29532C: lambda c: return_double(c, 1000.0),
        0x3E7C53: lambda c: (c.__setattr__('r', list(c.r[:3])+[0]+list(c.r[4:])), c.__setattr__('pc', c.r[9]))[1],
        0x3E9EE8: lambda c: (c.__setattr__('r', list(c.r[:3])+[0]+list(c.r[4:])), c.__setattr__('pc', c.r[9]))[1],
        0x3AAECA: return_value(0),
    })
    cpu.r[1] = STACK
    cpu.r[3] = 0
    cpu.r[4] = 1
    cpu.r[9] = RET_MAGIC
    cpu.pc = 0x295284

    writes = {}  # addr -> last value
    hit = set()
    for _ in range(30000):
        if cpu.pc == RET_MAGIC or cpu.pc == 0x37D2F2:
            break
        hit.add(cpu.pc)
        cpu.step()

    return hit, cpu.pc

for mode, name in ((0, 'HDR Auto'), (3, 'HDR Game')):
    hit, pc = run(mode)
    interesting = [a for a in (0x3A8851, 0x3A8B04, 0x3A98D4, 0x37BE5E, 0x38A5BA, 0x3AD384, 0x293147, 0x295C80, 0x295D42) if a in hit]
    print(f'{name} (mode={mode}): final pc={hex(pc)}, visited {len(hit)} addrs')
    print(f'  色温相关函数命中: {[hex(a) for a in interesting]}')
    print()
