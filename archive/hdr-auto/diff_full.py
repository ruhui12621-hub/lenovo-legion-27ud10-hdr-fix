import sys, struct
from collections import Counter
from pathlib import Path
sys.path.insert(0, '.')
from diff_mode import run
import aeondis
P = './'
rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))

def to_end(img, mode, base):
    """Skip only what cannot be emulated: return (result, functions skipped)."""
    stubs, skipped = dict(base), []
    for _ in range(40):
        r = run(img, mode, extra_stubs=stubs)
        if r['pc'] == 'dead0000':
            return r, skipped
        c = Counter(r['last'])
        loop = c.most_common(1)[0][1] >= 6 if c else False
        tgt = None
        for pc in reversed(r['last'][:-1]):
            x = aeondis.decode(r['cpu'].mem, pc - 0x200000, pc)
            if x and x['mnem'] == 'b.jal':
                tgt = x['target']; break
        if tgt is None:
            tgt = r['last'][-1] if r['last'] else 0
        skipped.append((hex(tgt), 'wait' if loop else (r['err'] or '')[:40]))
        stubs[tgt] = rv(1 if loop else 0)
    return r, skipped

def fin(mem):
    d = {}
    for a, v, n in mem:
        for i in range(n): d[a + i] = (v >> (8 * i)) & 255
    return d

if __name__ == '__main__':
    base = {}
    out = {}
    for ver in ('v3', 'v4'):
        img = Path(P + f'firmware-{ver}.bin').read_bytes()
        for m in (0, 3):
            r, skipped = to_end(img, m, base)
            out[(ver, m)] = r
            print(ver, 'mode', m, 'steps', r['steps'], 'end', r['pc'], 'err', r['err'], 'mem', len(r['mem']),
                  'wire', bytes(r['wire']).hex(' '))
            print('    skipped:', skipped)
    for ver in ('v3', 'v4'):
        R0, R3 = out[(ver, 0)], out[(ver, 3)]
        f0, f3 = fin(R0['mem']), fin(R3['mem'])
        d = sorted(k for k in set(f0) | set(f3) if f0.get(k) != f3.get(k))
        print(f'== {ver}: Auto vs Game memory diff bytes = {len(d)}; wire equal = {R0["wire"] == R3["wire"]}; hw equal = {R0["hw"] == R3["hw"]}')
        runs = []
        for k in d:
            if runs and k == runs[-1][1] + 1: runs[-1][1] = k
            else: runs.append([k, k])
        for lo, hi in runs:
            n = hi - lo + 1
            a0 = bytes(f0.get(k, 0) for k in range(lo, hi + 1)); a3 = bytes(f3.get(k, 0) for k in range(lo, hi + 1))
            ex = ''
            if n % 4 == 0 and 4 <= n <= 32:
                ex = ' | Auto ' + str([round(struct.unpack_from('<f', a0, i)[0], 5) for i in range(0, n, 4)]) + '  Game ' + str([round(struct.unpack_from('<f', a3, i)[0], 5) for i in range(0, n, 4)])
            print(f'    0x{lo:06X}..0x{hi:06X} ({n}) Auto {a0.hex(" ")} Game {a3.hex(" ")}{ex}')
