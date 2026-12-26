"""Probe primary shared-loader writes with mask 1. Run beside firmware-v6.bin."""
from pathlib import Path

import gamma_e2e as g
import verify_gamma_e2e as checks

imgs = {'stock': checks.STOCK, 'v6': Path('firmware-v6.bin').read_bytes()}

ENTRIES = {
    'DV 0x37D200': (0x37D200, {3: 0, 4: 0xA}),
    'DV mode 0xC 0x37EE40 r11=0': (0x37EE40, {11: 0}),
    'DV mode 0xC 0x37EE40 r11=1': (0x37EE40, {11: 1}),
    'third 0x2936A5 (0,0)': (0x2936A5, {3: 0, 4: 0}),
    'third 0x2936A5 (0,1)': (0x2936A5, {3: 0, 4: 1}),
}
for en, (pc, regs) in ENTRIES.items():
    for name, img in imgs.items():
        for cal in ('valid', 'absent'):
            extra, stop = {}, ()
            if pc == 0x37EE40:
                # Select the primary region and stop at the mode 0xC join.
                extra = checks.ENTRIES['dv_mode_c'][2]
                stop = (checks.STOP_AFTER['dv_mode_c'],)
            r = g.run(img, pc, regs, cal, extra=extra, stop_at=stop, write_mask=1)
            ch = checks.lut_of(r['lut'])
            count = sum(v is not None for values in ch.values() for v in values)
            samp = checks.key(ch) if count == 3072 else None
            same = ch[0] == ch[1] == ch[2] if count == 3072 else None
            print(f"{en:26s} {name:5s} {cal:6s} err={r['err']} steps={r['steps']} "
                  f"hits={sorted(r['hits'])} n={count} ch0={samp} 3ch_equal={same}")
