"""Single-variable confound analysis: what actually differs between HDR Auto
and HDR Game on the live (dual-v1.0.1) image vs the gamma-v2 candidate.

Goal: enumerate every independent colour path that can make a picture look
yellow (blue low / red-green high), then show which ones are already pinned
identical and which remain free to vary.  Read-only; no flashing.
"""
import sys
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GP = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'),
                str(ROOT / 'research/vendor/aeon')]

import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import runtime_fixtures as fw
import aeondis
from aeonemu import CPU

orig = repair.load_reference(ROOT / 'research/reference/original-8m.bin')
dual_img = dual.build_offline(orig)
g2 = (GP / 'firmware-gamma-v2.bin').read_bytes()

PRESETS = [(0, 'HDR Auto'), (3, 'HDR Game'), (1, 'HDR Photo'), (4, 'TB400')]


def runtime(image):
    return image[repair.MAIN_START:repair.DEFLATE_START] + repair.inflate(image)


def colour_probe(image, preset, dolby):
    """Capture the six-axis saturation/hue writes issued by 0x38DA6F."""
    fw.IMAGE = runtime(image)
    cpu, wire, edges = fw.fixture(preset, 1)
    cpu.sb(fw.SETTINGS + 0x138, dolby)
    for axis in range(6):
        cpu.sb(fw.SETTINGS + 0x14D + axis, 40 + axis)   # saved saturation
        cpu.sb(fw.SETTINGS + 0x153 + axis, 60 + axis)   # saved hue
    rec = {'sat': {}, 'hue': {}, 'map': []}

    def ret(c):
        c.pc = c.r[9]

    def mapfn(c):                       # 0x384575 : r3=kind, r4=value, r5=axis
        rec['map'].append((c.r[3], c.r[4], c.r[5]))
        c.r[3] = c.r[4]
        c.pc = c.r[9]

    def sat(c):                         # 0x34143B
        rec['sat'][c.r[5]] = c.r[4]
        c.pc = c.r[9]

    def hue(c):                         # 0x3419BA
        rec['hue'][c.r[5]] = c.r[4]
        c.pc = c.r[9]

    cpu.stubs[0x384575] = mapfn
    cpu.stubs[0x34143B] = sat
    cpu.stubs[0x3419BA] = hue
    for a in (0x3415F1, 0x3414EB, 0x294A65, 0x34F340):
        cpu.stubs[a] = fw.return_value(0)
    cpu.call(0x38DA6F, 0, preset, dolby, sp=fw.STACK, limit=8000)
    return rec


def fallback_byte(image):
    """Is the forced-fallback patch (0x2935B9) present?"""
    rt = runtime(image)
    off = 0x2935B9 - 0x200000
    return rt[off:off + 4].hex(' ')


def gamma_channel_spread(image, table_base):
    """Max three-channel spread of a fixed preset LUT (1024x3, 16-bit)."""
    rt = runtime(image)
    chans = []
    for ch in range(3):
        a = table_base + ch * 0x800 - 0x200000
        vals = struct.unpack_from('<1024H', rt, a)
        chans.append(vals)
    spread = max(abs(chans[0][i] - chans[1][i]) for i in range(1024))
    spread = max(spread, max(abs(chans[1][i] - chans[2][i]) for i in range(1024)))
    return spread


print('=' * 78)
print('A. Which patch actually "hard-reads a table"?')
print('=' * 78)
for name, img in (('dual-v1.0.1 (live)', dual_img), ('gamma-v2 candidate', g2)):
    rt = runtime(img)
    prof = rt[0x380D3F - 0x200000:0x380D3F - 0x200000 + 3].hex(' ')
    print(f'  {name:22s}  0x380D3F(profile branch)={prof:9s} '
          f'0x2935B9(cal-fallback)={fallback_byte(img)}')
print('  -> 0x380D3F = luminance profile 0x001E (0=bright/1=dark). NOT a gamma table.')
print('  -> 0x2935B9 = force calibration to use the built-in fallback gamma table.')
print('  -> Only gamma-v2 carries the "hard-read" patch; dual-v1.0.1 does not.')

print()
print('=' * 78)
print('B. Six-axis saturation / hue actually written by each preset (no Dolby)')
print('   sat/hue 6 values, 50 = neutral. Axis order as issued by firmware.')
print('=' * 78)
for name, img in (('dual-v1.0.1', dual_img), ('gamma-v2', g2)):
    print(f'  --- {name} ---')
    for preset, pname in PRESETS:
        rec = colour_probe(img, preset, 0)
        maps = rec['map']
        sat_vals = [v for k, v, a in maps if k == 1]
        hue_vals = [v for k, v, a in maps if k == 0]
        print(f'    {pname:10s} sat={sat_vals}  hue={hue_vals}  '
              f'setters(sat/hue)={len(rec["sat"])}/{len(rec["hue"])}')

print()
print('=' * 78)
print('C. Dolby Vision ON: same probe (should force all axes to 50)')
print('=' * 78)
for preset, pname in PRESETS:
    rec = colour_probe(g2, preset, 1)
    maps = rec['map']
    sat_vals = [v for k, v, a in maps if k == 1]
    print(f'    {pname:10s} sat={sat_vals}')

print()
print('=' * 78)
print('D. Fixed preset gamma LUTs: three-channel spread (0 = perfectly neutral)')
print('=' * 78)
for pname, base in (('HDR Photo', 0x267410), ('HDR Movie', 0x268C10),
                    ('HDR Game', 0x26A410), ('TB400', 0x261410)):
    print(f'    {pname:10s} max channel spread (dual)   = {gamma_channel_spread(dual_img, base):5d} LSB')
    print(f'    {pname:10s} max channel spread (gamma-v2)= {gamma_channel_spread(g2, base):5d} LSB')

print()
print('=' * 78)
print('E. gamma-v2 new table: three-channel identity (already proven, recheck)')
print('=' * 78)
rt = runtime(g2)
tbl = (GP / 'new_table.bin').read_bytes()
offs = (0x431F7, 0x43344, 0x43484, 0x435C4, 0x43704, 0x43844, 0x43984)
print('    7 fallback tables all byte-identical to new_table.bin:',
      all(rt[a - 0x200000:a - 0x200000 + 320] == tbl for a in offs))
print('    (each descriptor points all 3 channels at the SAME 320-byte table)')
