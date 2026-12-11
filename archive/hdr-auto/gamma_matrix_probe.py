import sys
from pathlib import Path
sys.path[:0] = ['.', '../../src',
                '../../research',
                '../../research/vendor/aeon']
import gamma_e2e as g
import mst9u6_hdr_repair as m
import aeonemu
stk = m.load_reference(Path(__file__).resolve().parents[2] / 'research/reference/original-8m.bin')
imgs = {'stock': stk, 'v6': Path('firmware-v6.bin').read_bytes()}

def decode(lut):
    ch = {}
    b = {}
    for a, v, _ in lut:
        if g.LUT <= a < g.LUT + 0x1800:
            b[a] = v & 255
    for c in range(3):
        ch[c] = [b.get(g.LUT + c * 0x800 + 2 * i, 0) | (b.get(g.LUT + c * 0x800 + 2 * i + 1, 0) << 8) for i in range(1024)]
    return ch

ENTRIES = {
    'DV 0x37D200': (0x37D200, {3: 0, 4: 0xA}),
    'Auto 0x37EE40 r11=0': (0x37EE40, {11: 0}),
    'Auto 0x37EE40 r11=1': (0x37EE40, {11: 1}),
    'third 0x2936A5 (0,0)': (0x2936A5, {3: 0, 4: 0}),
    'third 0x2936A5 (0,1)': (0x2936A5, {3: 0, 4: 1}),
}
for en, (pc, regs) in ENTRIES.items():
    for name, img in imgs.items():
        for cal in ('valid', 'absent'):
            r = g.run(img, pc, regs, cal)
            ch = decode(r['lut']) if not r['err'] else None
            samp = [ch[0][i] for i in (0, 256, 512, 768, 896, 960, 1023)] if ch else None
            same = (ch[0] == ch[1] == ch[2]) if ch else None
            print(f"{en:26s} {name:5s} {cal:6s} err={r['err']} steps={r['steps']} hits={sorted(r['hits'])} n={len(r['lut'])} ch0={samp} 3ch_equal={same}")
