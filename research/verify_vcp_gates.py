"""Replay the factory HDR gate table from the modeled channel-0 receiver.

Run with Python 3.12. All inputs are offline. See docs/research-record.md
under "HDR gating by VCP command" for the meaning of each checkpoint.
"""
import gc
import hashlib
from unittest.mock import patch

import verify_hdrreset as hdr
from verify_hdrreset import f, repair

S = f.SETTINGS
QUEUE = 0x55d2e0
GATE = 0x36a03a
RESET = (0x38dd99, 0x38e266, 0x38e421, 0x37d2de)
REJECT = (0x36a118, 0x36a2c8, 0x36a2db, 0x36a1fd)
# VCP + value, first mask, PC where the caller checks r3.
BLOCKED = [
    ('100032', 0x160484, 0x3947ea), ('100064', 0x160484, 0x3947ea),
    ('120032', 0x120484, 0x394a3b), ('160032', 0x120484, 0x394f07),
    ('180032', 0x120484, 0x394ff1), ('1a0032', 0x120484, 0x395140),
    ('f90001', 0x060404, 0x3949a6), ('ea0001', 0x1e0480, 0x39466f),
]
# Payloads omit the common Set VCP opcode 03. A space separates requests.
ROUTES = {
    'ef/current': (0x3945c0, 0x3945e8, 0x38e8e2),
    'ef0002': (0x3945c0, 0x3948db, 0x3945e8, 0x38e8e2),
    'dc0002': (0x394fb0, 0x394fd4, 0x391dc6),
    '0c0002': (0x393fb2, 0x393fb6, 0x391dc6),
    '140001 727800': (0x39531d, 0x395320, 0x39532f),
    '7b003102': (0x3955e5, 0x391f13, 0x391e41, 0x391e5d, 0x391eb8, 0x391ecb,
                 0x391ecf, 0x391dc6),
}
STOPS = {'rx-error': 0x2a0c86, 'ddc-off': 0x2a0b65, 'layout': 0x38e047,
         'timing': 0x38e0cb, 'skip': 0x38de78, 'window': 0x38e0f1}
GUARDS = {0x2a0e22, 0x2a0c86, 0x2a0ae3, 0x39361d, GATE, 0x38b692, 0x391dc6,
          0x296074, 0x348b3c, 0x38e8e2, 0x295284, 0x37d24a, *RESET}
WATCH = GUARDS.union(REJECT, STOPS.values(), *ROUTES.values(), {
    0x393684, 0x36a1f9, 0x38e1aa, 0x38e1da, 0x293c92, 0x391e3b,
    0x3956a5, 0x3956bf, 0x394ae1, 0x394af8, 0x396147, 0x39533e,
    0x3940d0, 0x393f6a, 0x393f79, 0x391e6b, 0x393fba, 0x38e219, 0x38e236, 0x38e0e7,
})


def call(c, pc, *args):
    c.call(pc, *args, sp=f.STACK, limit=600_000)


def setup(slot=2, mode=0, state='stable', color=0):
    gc.collect()  # Release the previous fixture's CPU and backing memory.
    c, wire = hdr.prepare(slot, mode)
    c.sw(0x564c50, 2)
    c.sb(S + 0x76, int(state != 'ddc-off'))
    c.sb(0x4865bc, 0)
    c.sb(0x48407d, 0)
    assert c.lb(S + 0xa7) == 0 and c.lh(f.HDR_INPUT) & 1
    assert c.lb(S + 0x9d) == mode and c.lb(S + 0x52) == 0
    c.sb(S + 0xab, color)
    if color in (3, 4):
        c.sb(S + 0xaa, 1)
    if state == 'layout':
        c.sb(S + 0x52, 1)
    if state == 'skip':
        c.sb(0x48ad47, 1)
    if state == 'window':
        c.sb(0x564c4c, 0)
    if state == 'timing':
        c.stubs[0x2f083a] = f.return_value(0)
        call(c, 0x3444b3, slot)
        assert c.lb(0x227210 + slot * 0xc0) & 12
    c.sh(f.SECONDS, 1800)
    for pc in (0x2a088a, 0x2a03ac):  # Reply transport
        c.stubs[pc] = f.return_value(0)
    assert not set(c.stubs).intersection(WATCH)
    return c, wire


def receive(c, wire, request, state):
    payload = bytes.fromhex('03' + request)
    data = bytes([0x80 + len(payload)]) + payload
    checksum = 0x6e ^ 0x51
    for b in data:
        checksum ^= b
    data += bytes([checksum])
    bad = state == 'rx-error'
    if bad and c.lb(0x4865bc):
        call(c, 0x2a0506, 0)  # Release the previous incomplete packet.
    assert not c.lb(0x4865bc) and not c.lb(0x48407d)
    hw = c.lw(0x48423c)
    c.sb(hw + 0x7c24, 8)
    c.sb(hw + 0x7d84, 2 if bad else 0)
    previous = c.lh(0x55d6e0)
    c.sh(hw + 0x7d8c, previous + len(data))
    c.sb(0x4865c4, 0)

    def fifo(cpu):
        index = cpu.r[4] - previous - 1
        assert cpu.r[3] == 29 and 0 <= index < len(data)
        cpu.r[3] = data[index]
        cpu.pc = cpu.r[9]

    c.stubs[0x2a055a] = fifo
    wire.clear()
    step = c.step
    path, gates = [], []

    def trace():
        pc = c.pc
        if pc in WATCH:
            path.append(pc)
        if pc == 0x391e5d:  # Byte consumed by the 7B/0031 subcommand.
            assert c.r[7] == data[5] == (2 if len(payload) == 5 else checksum)
        if pc == GATE:
            gates.append([c.r[3], c.r[4], c.r[9]])
        if gates and len(gates[-1]) == 3 and pc == gates[-1][2]:
            gates[-1].append(c.r[3])
        step()

    with patch.object(c, 'step', trace):
        call(c, 0x2a0e22, 0)
        assert c.lb(0x4865bc) == len(data)
        assert bytes(c.lb(QUEUE + i) for i in range(len(data))) == data
        assert c.lb(0x48407d) == (0 if bad else 5)
        call(c, 0x2a0c86)
    dispatch = state not in ('rx-error', 'ddc-off')
    assert (0x2a0ae3 in path) == (not bad)
    assert (0x39361d in path) == (0x393684 in path) == dispatch
    detail = ','.join(f'{m:08x}/{n:08x}@{pc:06x}={r}' for m, n, pc, r in gates)
    print(f'{state:8} {request:8} gates={detail or "-"} timer={c.lh(f.SECONDS)} '
          f'color={c.lb(S + 0xab)} gamma={c.lb(S + 0xaa)} '
          f'path={" ".join(f"{pc:06x}" for pc in path)}', flush=True)
    return path, gates


def ordered(path, *pcs):
    remaining = iter(path)
    assert all(pc in remaining for pc in pcs), (path, pcs)


def check(fixture, request, *, depth=0, gates=(), via=(), state='stable'):
    # depth is the expected prefix length of RESET (reload, disable, enable, store).
    c, wire = fixture
    before = c.lh(f.SECONDS)
    mode = c.lb(S + 0x9d)
    assert before > 0
    path, observed = receive(c, wire, request, state)
    assert observed == list(gates), observed
    ordered(path, *via)
    assert tuple(pc for pc in path if pc in RESET) == RESET[:depth]
    assert c.lh(f.SECONDS) == (0 if depth == 4 else before)
    assert c.lb(S + 0x9d) == mode
    if depth == 4:
        assert c.lh(f.HDR_INPUT) & 1 and c.lh(f.GAIN) == 255 and not c.lb(f.RAMP_ACTIVE)
    if state == 'timing':
        if depth:
            assert f.gain_word(wire) == 1023
        else:
            assert not wire  # The first 14 request only writes a setting.
    if state == 'skip':
        assert c.lb(0x48ad47) == int(depth == 0)  # Consumed only on reload.
    return path


def route(sequence, slot=2, mode=0, state='stable', color=0):
    print(f'-- slot={slot} {hdr.MODES[mode]} initial color={color} {sequence}')
    fixture = setup(slot, mode, state, color)
    c, _ = fixture
    ef = sequence.startswith('ef')
    steps = sequence.split()
    if len(steps) == 2:
        checkpoint = () if state in ('ddc-off', 'rx-error') else (0x3956a5, 0x3956bf, 0x393fba)
        check(fixture, steps[0], via=checkpoint, state=state)
        assert c.lb(S + 0xab) == (0 if state in ('ddc-off', 'rx-error') else 3)
    request = f'ef00{hdr.PRESETS[mode]:02x}' if sequence == 'ef/current' else steps[-1]
    via = ROUTES[sequence]
    gates = [[0x210401, 0, 0x3945c4, int(state == 'layout')]] if ef else []
    if state in ('rx-error', 'ddc-off'):
        check(fixture, request, state=state, via=(STOPS[state],))
    elif state == 'layout' and ef:
        check(fixture, request, gates=gates, state=state, via=(0x36a1f9, 0x36a1fd))
    elif state in STOPS:
        depth = 2 if state in ('layout', 'window') else 1
        check(fixture, request, depth=depth, gates=gates, state=state, via=(*via, STOPS[state]))
    else:
        local_gate = color in (3, 4) and (ef or request == 'dc0002')
        if local_gate:
            pc = 0x38e1aa if color == 3 else 0x38e1da
            gates.append([0x20084, 0, pc + 4, 1])
            via = (*via, 0x38e266, pc, *REJECT, 0x38e421)
        path = check(fixture, request, depth=4, gates=gates, via=via)
        assert 0x293c92 not in path
        if local_gate:
            assert c.lb(S + 0xab) == color
            assert c.lb(S + 0xaa) == (1 if ef else 2)
            assert (0x391e3b in path) == (not ef)
        if not color and (ef or request == 'dc0002'):
            assert (c.lb(S + 0xab), c.lb(S + 0xaa)) == (0, 0)
        if request == '727800':
            assert c.lb(S + 0xaa) == 2
        if request in ('0c0002', '727800', '7b003102'):
            assert c.lb(S + 0xab) == int(request == '7b003102')


def verify():
    for request, mask, pc in BLOCKED:
        check(setup(), request, gates=([mask, 0, pc, 1],), via=REJECT)
    check(setup(), 'fa00ef', via=(0x3940d0,))
    check(setup(), 'fc0000', via=(0x393f6a, 0x393f79))
    check(setup(), '7b0031', via=(0x3955e5, 0x391f13, 0x391e41, 0x391e5d, 0x391e6b))
    for value, store, branch, color in [('01', 0x3956a5, 0x3956bf, 3),
                                        ('0f', 0x394ae1, 0x394af8, 4),
                                        ('06', 0x396147, 0x3956bf, 1)]:
        fixture = setup()
        check(fixture, '1400' + value, via=(store, branch, 0x393fba))
        assert fixture[0].lb(S + 0xab) == color
        check_gamma(fixture, color)
    for color in range(5):
        check_gamma(setup(color=color), color)
    for sequence in ROUTES:
        for slot in (0, 2):
            for mode in range(len(hdr.MODES)):
                route(sequence, slot, mode)
        for state in STOPS:
            route(sequence, state=state)
        if sequence.startswith(('ef', 'dc', '0c')):
            for color in (3, 4):
                route(sequence, color=color)


def check_gamma(fixture, color):
    c, _ = fixture
    if color in (3, 4):
        check(fixture, '727800', depth=4, via=(0x39531d, 0x395320, 0x39532f))
        assert c.lb(S + 0xab) == 0
        for _ in range(3):
            hdr.second(c)
        assert c.lh(f.SECONDS) == 3
    check(fixture, '727800', via=(0x39531d, 0x39533e))
    assert c.lb(S + 0xaa) == 2 and c.lb(S + 0xab) == (0 if color in (3, 4) else color)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without -O to enable assertions.')
    image = repair.load_reference(hdr.RESEARCH / 'reference' / 'original-8m.bin')
    runtime = image[repair.MAIN_START:repair.DEFLATE_START] + repair.inflate(image)
    expected = '8ad48510160590fbfce80f96da9030bad7d8aa61e150606281eb31f962728ea2'
    assert hashlib.sha256(runtime).hexdigest() == expected
    with patch.object(f, 'IMAGE', runtime):
        verify()
    print('PASS')
