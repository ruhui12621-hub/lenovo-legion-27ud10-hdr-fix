import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, '.')
import display_update as du, aeonemu
from aeonemu import RET_MAGIC
img = Path('./firmware-v4.bin').read_bytes()
rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
KEY = (0x295284, 0x37e825, 0x38da6f, 0x293655, 0x3abb40, 0x29532c, 0x38a5ba)

def attempt(mode, event, base, rounds=30, limit=600000):
    stubs = dict(base); trail = []
    for _ in range(rounds):
        r = du.run(img, mode, (event,), extra=stubs, max_steps=limit)
        if r['pc'] == 'dead0000':
            return stubs, r, trail
        c = Counter(r['last'])
        spin = c.most_common(1)[0][1]
        if spin >= 5:   # busy loop: the last status function we skipped must report "ready"
            tgt = None
            for pc in reversed(r['last'][:-1]):
                x = aeonemu.A.decode(r['cpu'].mem, pc - 0x200000, pc)
                if x and x['name'] in ('b.jal', 'b.jalr'):
                    tgt = x['target']; break
            trail.append(('loop', hex(tgt) if tgt else None))
            stubs[tgt] = rv(1)
        else:
            tgt = None
            for pc in reversed(r['last'][:-1]):
                x = aeonemu.A.decode(r['cpu'].mem, pc - 0x200000, pc)
                if x and x['name'] in ('b.jal', 'b.jalr'):
                    tgt = x['target']; break
            if tgt is None: tgt = r['last'][-1]
            trail.append(('err', hex(tgt), r['err'][:60]))
            stubs[tgt] = rv(0)
    return stubs, r, trail

base = {0x348624: rv(0), 0x348742: rv(1)}
for e in du.EVENTS:
    for mode in (0, 3):
        stubs, r, trail = attempt(mode, e, base)
        done = r['pc'] == 'dead0000'
        hit = [hex(k) for k in KEY if hex(k) in r['calls']]
        print(f'event 0x{e:06X} mode {mode}: done={done} steps {r["steps"]} hw {len(r["hw"])} hits {hit} trail {[t[1] for t in trail]}')
