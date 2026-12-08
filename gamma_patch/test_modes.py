"""Do HDR Photo (1) and HDR Movie (2) behave like HDR Game (3) in the white point part?

Runs the HDR configuration routine for every picture mode and diffs each one
against HDR Game, for the stock firmware, v5 retarget only, and full firmware-v5.
"""
import sys
from pathlib import Path

sys.path.insert(0, '.')
import diff_mode
import v5_patch

P = Path(__file__).resolve().parent
STOCK = Path(__file__).resolve().parent.parent / 'research/reference/original-8m.bin'
rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
orig_runtime = diff_mode.runtime
MODES = ((0, 'HDR Auto'), (1, 'HDR Photo'), (2, 'HDR Movie'), (3, 'HDR Game'))


def fin(mem):
    d = {}
    for a, v, n in mem:
        for i in range(n):
            d[a + i] = (v >> (8 * i)) & 255
    return d


stock_rt = orig_runtime(STOCK.read_bytes())
v5only_rt = v5_patch.apply(stock_rt)
full_img = (P / 'firmware-v5.bin').read_bytes()
imgs = {
    'stock': (STOCK.read_bytes(), stock_rt),
    'v5only': (STOCK.read_bytes(), v5only_rt),
    'full': (full_img, orig_runtime(full_img)),
}

for label, extra in (('calibration valid', {0x293211: rv(1)}), ('no calibration', {})):
    print(f'===== {label} =====')
    for name, (img, rt) in imgs.items():
        head = img[diff_mode.m.MAIN_START:diff_mode.m.DEFLATE_START]
        diff_mode.runtime = (lambda im=None, h=head, t=rt[len(head):]: h + t)
        res = {m: diff_mode.run(None, m, extra_stubs=extra) for m, _ in MODES}
        diff_mode.runtime = orig_runtime
        f = {m: fin(r['mem']) for m, r in res.items()}
        print(f'[{name}]')
        for m, nm in MODES:
            r = res[m]
            d = sorted(k for k in set(f[m]) | set(f[3]) if f[m].get(k) != f[3].get(k))
            print(f'  {nm:9s} vs HDR Game: mem diff={len(d):3d} bytes, panel commands equal={r["wire"] == res[3]["wire"]}, '
                  f'end {r["pc"]} err {r["err"]}')
