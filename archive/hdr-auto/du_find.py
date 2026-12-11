import sys
from pathlib import Path
sys.path.insert(0, '.')
import display_update as du
img = Path('./firmware-v4.bin').read_bytes()
rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
for mask in range(1, 1 << 8):
    ev = tuple(e for i, e in enumerate(du.EVENTS) if mask >> i & 1)
    r = du.run(img, 0, ev, extra={0x348624: rv(0), 0x348742: rv(1)}, max_steps=300000)
    print(f'mask {mask:02x}: steps {r["steps"]} err {r["err"]} reached {[hex(a) for a in sorted(r["reached"])]} hw {len(r["hw"])}', flush=True)
