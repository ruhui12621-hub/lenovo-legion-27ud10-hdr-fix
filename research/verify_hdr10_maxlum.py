"""Replay 27UD-10 MaxLum selection and HDR10 curve generation in memory only.

Run from the repository root with Python 3.12. See docs/hdr-auto-fix.md for
the difference between input metadata, curve coordinates and physical output.
"""
import hashlib
import struct
from unittest.mock import patch

from verify_hdr10_presets import MODES, ROOT, V10_SHA, build_v10, gamma, run_hdr10_detector
from runtime_fixtures import install_bus_trace
import aeondis

FACTORY_SHA = "aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc"
DESCRIPTORS = (0x25D138, 0x25D15E)
REFERENCE, TARGET = 0x26D280, 0x578706
CLIP, COMPRESS, KNEE = 0x3A7ED8, 0x3A812F, 0x3A9ED1
MASK = 0xFFFFFFFF


class ToneCPU(gamma.g.CPU2):
    """Keep arithmetic carry/borrow separate from comparison flags in the FP helpers."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.carry = False
        self.decoded = {}  # Code stays fixed during a case. Never share across images.

    def step(self):
        pc = self.pc
        if pc in self.stubs:
            return self.stubs[pc](self)
        if pc not in self.decoded:
            ins = aeondis.decode(self.mem, self._off(pc, 1), pc)
            assert ins and ins["name"], hex(pc)
            self.decoded[pc] = ins
        ins = self.decoded[pc]
        self.steps += 1
        self.pc += ins["len"]
        self._exec(ins, pc, self.pc)
        self.r[0] = 0

    def _exec(self, ins, pc, nxt):
        op = ins["name"].split(".")[-1]
        if op == "syncwritebuffer":  # Writes to the simulated buffer are immediate.
            return
        if op not in ("add", "sub", "addc", "subb", "addi", "addic"):
            return super()._exec(ins, pc, nxt)
        v = ins["vals"]
        dst = v["D"][1]
        if op in ("addi", "addic"):
            left = self.r[v["A"][1] if "A" in v else dst]
            right = next(val for kind, val in v.values() if kind != "reg") & MASK
        elif "B" in v:
            left, right = self.r[v["A"][1]], self.r[v["B"][1]]
        else:
            left, right = self.r[dst], self.r[v["A"][1]]
        if op in ("addc", "subb", "addic"):
            right += self.carry
        value = left - right if op in ("sub", "subb") else left + right
        self.carry = not 0 <= value <= MASK
        self.r[dst] = value & MASK


def double(lo, hi):
    return struct.unpack("<d", struct.pack("<II", lo, hi))[0]


def knee_ratio(target):
    """Integer percentage returned by V10 0x294C7F and X24 0x2DED9B."""
    return 75 + (min(1000, max(400, target)) - 400) // 40


def replay(image, name, mode, a=420, b=420, master=1000, cll=1000, record=0,
           force_ref=None, force_target=None):
    """Use the existing detector and change only the indicated inputs in each fresh CPU."""
    with patch.object(gamma.g, "CPU2", ToneCPU):
        fixture = gamma.g.make_cpu(image, "valid")
    cpu = fixture[0]
    _, wire, _ = install_bus_trace(cpu, True)
    cpu.sw(0x49626C, 2)
    cpu.sw(0x496D84, 0x1000)
    cpu.sw(0x496D88, 0xC4A000)
    for descriptor, val in zip(DESCRIPTORS, (a, b)):
        assert cpu.lh(descriptor + 4) == 420
        if val != 420:
            cpu.sh(descriptor + 4, val)

    calibrated = record and name == "factory" and mode in (0, 4)
    group = mode in (1, 2, 3)
    expected = record if calibrated else (a, b)[group]
    ref = force_ref if force_ref is not None else expected
    target = force_target if force_target is not None else expected
    setup, comparisons, generators, writes = [], [], [], []
    step = cpu.step

    def trace():
        pc, r = cpu.pc, cpu.r
        if pc in (0x380CF6, 0x33FE2E, 0x3AA72C):
            cpu.stubs.pop(pc, None)  # Run these firmware functions, unlike the LUT-only test.
        if pc == 0x293211 and record:
            dst = r[3]
            step()
            cpu.sw(dst + 4, 10000 * record)
            return
        if pc == 0x3A94DA:
            dst = r[3]
            step()
            cpu.sh(dst + 0x16, master)
            cpu.sh(dst + 0x1A, cll)
            return
        if pc == 0x3A73ED:
            setup.append(r[3])
        elif pc == 0x37D24A:
            setup.append(double(*r[5:7]))
        elif pc == 0x3A7E7C:
            setup.append(cpu.lh(r[3] + 0x12))
        elif pc == 0x3AA72C:
            assert (cpu.lh(r[3] + 0x16), cpu.lh(r[3] + 0x1A)) == (master, cll)
            setup.extend((double(cpu.lw(REFERENCE), cpu.lw(REFERENCE + 4)), cpu.lh(TARGET)))
            # Diagnostic controls only, after checking both naturally selected values.
            if force_ref is not None:
                for i, word in enumerate(struct.unpack("<II", struct.pack("<d", force_ref))):
                    cpu.sw(REFERENCE + 4 * i, word)
            if force_target is not None:
                cpu.sh(TARGET, force_target)
        elif pc == 0x3EA33A and r[9] == 0x3AA865:
            comparisons.append((double(*r[3:5]), double(*r[5:7])))
        elif pc in (CLIP, COMPRESS):
            generators.append((pc, r[5], r[9] - 4))
        elif pc == KNEE:
            generators.append((pc, tuple(r[3:6]), r[9] - 4))
        elif pc == 0x3B83D8 and r[3] == 0x334:
            writes.append(r[4])
        step()

    cpu.step = trace
    with patch.object(gamma.g, "make_cpu", return_value=fixture):
        result = run_hdr10_detector(image, mode, record_ok=bool(record))
    assert result.descriptors == (set() if calibrated else {DESCRIPTORS[group]})
    assert setup == [expected] * 5, setup
    assert writes == [target, target], writes

    points = [(cpu.lh(0x578708 + 2*i), cpu.lh(0x578720 + 2*i)) for i in range(12)]
    buf = cpu.lw(0x496D88) | 0x80000000
    assert points[1:] == [(cpu.lh(buf + 0x302 + 2*i), cpu.lh(buf + 0x31E + 2*i))
                          for i in range(1, 12)]
    assert points[-1] == (10000, target)
    if master or cll:
        peak = max(ref, min(x for x in (master, cll) if x))
        assert comparisons == [(peak, ref)], comparisons
        if peak <= ref:
            assert generators == [(CLIP, target, 0x3AAA88)]
            assert points[-2] == (target, target)
        else:
            assert generators == [(COMPRESS, target, 0x3AA887)]
            assert points[-2][0] == peak and points[-2][1] < target
    else:
        assert not comparisons
        assert generators == [(KNEE, (target, 10000, knee_ratio(target)), 0x3AAA99)]
        knee = target * knee_ratio(target) // 100
        assert points[4] == (knee, knee)
    print(name, MODES[mode], "record", record or "absent", "A/B", a, b,
          "master/MaxCLL", master, cll, "ref/target", ref, target,
          "generator", hex(generators[0][0]), points[-4:], flush=True)
    return points, bytes(wire)


def main():
    factory = (ROOT / "research/reference/original-8m.bin").read_bytes()
    assert hashlib.sha256(factory).hexdigest() == FACTORY_SHA
    v10 = build_v10.build_v10()
    assert hashlib.sha256(v10).hexdigest() == V10_SHA
    for name, image in (("factory", factory), ("V10", v10)):
        for desc, offset in zip(DESCRIPTORS, (0x09D1BC, 0x09D1E2)):
            assert desc + 4 - 0x200000 == offset - 0x40080
            assert image[offset:offset + 2] == bytes.fromhex("A4 01")
        for mode in range(5):
            baseline = replay(image, name, mode)
            changed_a = replay(image, name, mode, a=1000)
            changed_b = replay(image, name, mode, b=1000)
            assert baseline == (changed_b if mode in (0, 4) else changed_a)
            assert baseline[1] == changed_a[1] == changed_b[1]
            assert baseline[0][-4:] == [(365, 275), (655, 343), (1000, 377), (10000, 420)]
        for mode in (0, 1, 4):
            replay(image, name, mode, a=1000, record=600)
    for a in (420, 600, 1000):
        for cll in (400, 420, 421, 600, 601, 1000, 1001, 4000):
            replay(v10, "V10", 0, a=a, master=4000, cll=cll)
    for ref, target in ((1000, None), (None, 1000), (1000, 1000)):
        replay(v10, "V10", 0, force_ref=ref, force_target=target)
    for a in (420, 1000):
        replay(v10, "V10", 0, a=a, master=0, cll=0)
    print("PASS HDR10 MaxLum selection, curve branches and buffer checks (65 cases)")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    main()
