import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon'), '.']
import diff_mode
import mst9u6_hdr_repair as m
stk = m.load_reference(ROOT / 'research/reference/original-8m.bin')
v6 = Path('firmware-v6.bin').read_bytes()
WATCH = {0x293655, 0x34186d, 0x29d2b3, 0x29ce18, 0x293576, 0x2935bd, 0x2935d2, 0x2935de, 0x290184, 0x2936a5, 0x2936cd, 0x37d236, 0x37ee5b, 0x2944f6}
for label, img in (('stock', stk), ('v6', v6)):
    for mode in (0, 3):
        r = diff_mode.run(img, mode, watch=WATCH)
        c = r['calls']
        print(label, 'mode', mode, 'err', r['err'], 'steps', r['steps'], 'hw', len(r['hw']), 'mem', len(r['mem']))
        print('   gamma-chain calls:', {k: v for k, v in c.items() if int(k, 16) in WATCH})
        print('   hits:', sorted(hex(h) for h in r['hits']))
        # any hardware writes to gamma RAM window?
        g = [h for h in r['hw'] if 0xC00000 <= h[0] < 0xC80000]
        print('   hw writes in 0xC00000-0xC80000:', len(g), g[:4])
