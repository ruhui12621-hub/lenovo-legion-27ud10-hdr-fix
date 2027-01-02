"""Reproduce MAG 273QP QD-OLED X24 mode selection, HDR10 points and Boost LUTs in memory."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import struct
from zipfile import ZipFile

from verify_hdr10_maxlum import ToneCPU, knee_ratio
from verify_mst9u6_lut import ROOT, decode
from aeonemu import RET_MAGIC
from msi_boost_model import calculate, update

LUT = 0xC25040
TABLE = 0x2B6690
SETTINGS = 0x5B4370
HISTORY = 0x504858


class Replay(ToneCPU):
    """Model NVM transport, a statistics buffer and the register/bus boundary."""

    def __init__(self, runtime, key, mode, cll, record=0, *, master=4000):
        super().__init__(runtime, size=0x2E00000)
        self.stubs.clear()
        self.key = key
        self.mode = mode
        self.cll = cll
        self.master = master
        self.knee_args = None
        self.knee_copies = []
        self.record = record
        # Address deltas are local to each group, not a global relocation.
        a, p, d, r, e, f, u = (0x7E, 0x2D, 0x6A, 0x30, 0x2C, 0x35, 0x68) if key == "120" else (0,) * 7
        self.delta = d
        self.knee_pc = 0x3F3C33 + d
        self.tick_pc = 0x383C87 + p
        self.generator = 0x41DC7F + d
        self.load = 0x41DB37 + d
        self.bus = []
        self.writes = []
        self.events = []
        self.stats_width = 1
        self.watch = {
            self.generator,
            self.load,
            0x41E72C + d,
            0x3F4481 + d,
            0x3F1C58 + d,
            0x3F1EAF + d,
            self.knee_pc,
            0x3F440A + d,
            0x3F441B + d,
            0x3F44D8 + d,
            0x3F47F2 + d,
            0x3F2608 + d,
            0x3CD4BD + a,
            0x3C7762 + a,
            0x38392D + p,
        }
        for addr in (0x38B1F8, 0x38B2B1, 0x38B33D):
            self.stubs[addr + r] = self.read_reg
        for addr in (0x38BBAD, 0x38B949, 0x38BDFA, 0x38BE25, 0x38BC2D):
            self.stubs[addr + r] = self.write_reg
        # Peripheral services, diagnostics, settings I/O and unrelated color work.
        for addr in (
            0x33EDFD + f,
            0x2DA875,
            0x3845DB + r,
            0x39BD54 + e,
            0x33D35A + f,
            0x2ED0B7,
            0x2EE4BC,
            0x38D4C1 + r,
            0x3C9CE3 + a,
            0x42D08A + u,
            0x383B48 + p,
            0x383009 + p,
            0x2DD224,
            0x3318D9,
            0x38324D + p,
            0x38309F + p,
            0x383A16 + p,
            0x3ECB3A + d,
            0x3E2E97 + d,
            0x3818BD + p,
            0x383909 + p,
            0x383C83 + p,
            0x2DA883,
            0x2DD20B,
            0x2DD345,
        ):
            self.stubs[addr] = self.skip
        self.stubs[0x393F20 + e] = self.panel
        self.sw(0x5B3D18, 0x640000)
        self.sw(0x640014, 0x642000)
        self.sb(0x4CFE00, 1)
        self.sh(0x4D097A, 1)
        self.sb(SETTINGS + 0xC9, 1)
        self.sb(0x4D0970, 1)
        self.sb(SETTINGS + 0x87, 1)
        self.sh(0x5B3FBE, 1)
        self.sw(0x5B3F98, 2)
        self.sb(SETTINGS + 0x1419, int(mode == 0))
        if record:
            self.install_record(record)
        self.run(0x3C6FFD + a)
        assert self.lw(0x5A11EC) == 0x3C7762 + a
        # Resolve the English label before selecting through the menu callback.
        assert self.lw(0x23DCC0) == 0x238CC0 and self.lw(0x23DCC4) == 3
        label = self.run(self.lw(0x238CCC + 56 * mode))
        assert label == (0x26F123, 0x26F32B, 0x2A7B44)[mode]
        off = self._off(label + 2, 22)
        glyphs = self.mem[off : off + 22].split(b"\0")[0]
        title = "".join(chr(x + (31 if x < 65 else 32)) for x in glyphs)
        assert title == ("True Black 400", "Peak 1000 nits", "EOTF Boost")[mode]
        cb = self.lw(0x238CD4 + 56 * mode)
        assert cb == 0x3D614C + a and self.run(cb, mode) == 1
        assert self.run(cb, mode) == 0
        assert self.lb(SETTINGS + 0x1419) == mode
        self.run(0x3C1EB3 + a, 0x640700)
        descriptor = self.lh(0x640704)
        assert descriptor == (417 if mode == 0 else 1010)
        self.stubs[0x3F323C + d] = self.metadata
        for addr in (
            0x3F0E77 + d,
            0x3F2E71 + d,
            0x3F2294 + d,
            0x2E0577,
            0x3F4960 + d,
            0x3C2FD9 + a,
            0x424D0C + d,
            0x40201E + d,
            0x3F32FE + d,
            0x3F33B9 + d,
        ):
            self.stubs[addr] = self.skip
        for addr in (0x3EC962 + d, 0x3E2B4D + d):
            self.stubs[addr] = lambda c: setattr(c, "pc", c.r[9])
        self.sb(0x4D66BF, 1)
        self.sb(0x4D66C0, 1)
        self.sw(0x4DF2FC, 0x1000)
        self.sw(0x4DF300, 0xC4A000)
        # Stop just after the curve builder returns to the dispatcher.
        self.stubs[0x3F530F + d] = lambda c: setattr(c, "pc", RET_MAGIC)
        self.run(0x3C44E9 + a, 0, 1)
        del self.stubs[0x3F530F + d]
        self.target = record or descriptor
        assert self.bus == [(96, 30, 0, int(mode == 0), 2)] * 2
        assert any(addr == 0x3CD4BD + a for addr, _ in self.events) == (mode == 2)
        assert self.lb(0x4D041C) == self.lb(0x4D041E) == int(mode == 2)
        assert self.lh(0x5C7D66) == self.lh(0x80C4A334) == self.target
        assert [pc for addr, pc in self.events if addr == 0x3F2608 + d] == [
            0x2DFED9 if record else 0x2DF35C
        ] * 2
        assert (0x3F4481 + d, 0x3F530B + d) in self.events
        generators = {0x3F1C58: "clip", 0x3F1EAF: "compress", 0x3F3C33: "knee"}
        (self.branch,) = [generators[addr-d] for addr, _ in self.events if addr-d in generators]
        self.xy = self.points()
        if master == cll == 0:
            assert self.branch == "knee" and (self.knee_pc, 0x3F47EE + d) in self.events
            assert self.knee_args == (self.target, 10000, knee_ratio(self.target))
            assert self.knee_copies == [(0x5C7D68, 24), (0x5C7D80, 24)]
            assert self.before_knee != self.after_knee == self.xy
        else:
            peak = min(x for x in (master, cll) if x)
            assert self.processed == max(self.target, peak)
            assert self.branch == ("clip" if peak <= self.target else "compress")
            assert not self.knee_copies
        assert self.xy[1:] == [
            (self.lh(0x80C4A302 + 2 * i), self.lh(0x80C4A31E + 2 * i)) for i in range(1, 12)
        ]
        if mode == 2:
            assert self.lb(0x5045C4) == 1 and self.lw(0x5045C8) == LUT and self.lb(0x2D9135) == 1
            assert self.floats(0x2D9240, 1) == (975.0,)
            assert self.floats(0x504430, 101) == self.floats(TABLE, 101)
        self.events.clear()

    def _off(self, a, n):
        return super()._off(a & 0x7FFFFFFF, n)

    def points(self):
        return [(self.lh(0x5C7D68 + 2 * i), self.lh(0x5C7D80 + 2 * i)) for i in range(12)]

    def step(self):
        if self.pc in self.watch:
            self.events.append((self.pc, self.r[9] - 4))
            pc = self.pc - self.delta
            if pc == 0x3F4481:
                assert (self.lh(self.r[3] + 0x16), self.lh(self.r[3] + 0x1A)) == (self.master, self.cll)
            elif pc == 0x3F44D8:
                self.processed = self.r[3]
            elif pc == 0x3F3C33:
                self.before_knee = self.points()
                self.knee_args = tuple(self.r[3:6])
            elif pc in (0x3F440A, 0x3F441B):
                self.knee_copies.append((self.r[3], self.r[5]))
            elif pc == 0x3F47F2:
                self.after_knee = self.points()
            elif pc == 0x3F2608:
                src = self._off(self.r[4], 960)
                ref = self._off(0x5A34B4 if self.record else 0x20B9D0, 960)
                assert self.mem[src : src + 960] == self.mem[ref : ref + 960]
        super().step()

    def run(self, addr, *args):
        return self.call(addr, *args, sp=0x680000, limit=2500000)

    def floats(self, addr, n):
        return struct.unpack_from(f"<{n}f", self.mem, self._off(addr, 4 * n))

    def install_record(self, value):
        for i, v in enumerate((1000, value * 10000, 6800, 3100, 2500, 7120, 1450, 620, 3250, 3450)):
            self.sw(0x5A3480 + 4 * i, v)
        self.sw(0x5A34A8, self.run(0x2DA0F4, 0x5A3480, 0x28))
        off = self._off(0x5A34B4, 960)
        self.mem[off : off + 960] = self.mem[0xB9D0:0xBD90]
        self.mem[off] ^= 1
        self.sh(0x5A3874, self.run(0x2DA0F4, 0x5A34B4, 960))

    @staticmethod
    def skip(c):
        c.r[3] = 0
        c.pc = c.r[9]

    def read_reg(self, c):
        c.r[3] = {0x90902F02: 1, 0x90902F06: self.stats_width - 1, 0x90902F08: 0x720000 >> 5}.get(
            c.r[3], 0
        )
        c.pc = c.r[9]

    def write_reg(self, c):
        self.writes.append(tuple(c.r[3:6]))
        c.pc = c.r[9]

    def panel(self, c):
        self.bus.append((c.r[3], c.r[4], c.lb(c.r[5]), c.lb(c.r[5] + 1), c.r[6]))
        self.skip(c)

    def metadata(self, c):
        addr = c.r[3]
        off = c._off(addr, 32)
        c.mem[off : off + 32] = bytes(32)
        c.sb(addr + 1, 0x1A)
        c.sb(addr + 3, 2)
        c.sh(addr + 0x16, self.master)
        c.sh(addr + 0x1A, self.cll)
        c.pc = c.r[9]

    def tick(self, cells, ready=True):
        self.events.clear()
        self.writes.clear()
        self.stats_width = len(cells)
        for i, (avg, peak) in enumerate(cells):
            self.sh(0x720000 + 2 * i, avg | (peak << 8))
        self.sb(0x4D0627, int(ready))
        self.run(self.tick_pc)
        sent = (self.load, 0x41E5F9 + self.delta) in self.events
        assert any(a == 0x67902F24 and v == LUT >> 5 for a, v, _ in self.writes) == sent
        assert any(a == 0x67902F22 and v & 1 for a, v, _ in self.writes) == sent
        assert self.lh(0x5C7D66) == self.target
        if not sent:
            return None
        assert (self.generator, 0x41E764 + self.delta) in self.events
        off = self._off(LUT, 6144)
        assert self.mem[off : off + 2048] * 3 == self.mem[off : off + 6144]
        history = self._off(HISTORY, 2046)
        assert self.mem[history : history + 2046] == self.mem[off : off + 2046]
        return list(struct.unpack_from("<1024H", self.mem, off))


def check_dispatch(runtime, key):
    rows = []
    for cll, record in ((417, 0), (418, 0), (1000, 0), (1010, 0), (1011, 0), (1000, 420)):
        pair = []
        modes = (0,) if cll < 1000 else (1, 2) if cll > 1000 else (0, 1, 2)
        for mode in modes:
            c = Replay(runtime, key, mode, cll, record)
            result = c.tick([(64, 160)])
            assert (result is not None) == (mode == 2)
            if result:
                assert result[512] == 8194
            row = [
                key,
                mode,
                cll,
                record,
                c.target,
                c.branch,
                c.bus[-1][3],
                int(result is not None),
                *[v for point in c.xy for v in point],
            ]
            pair.append(c.xy)
            rows.append(row)
            print("dispatch", row[:8], row[-4:], flush=True)
        if 2 in modes:
            assert pair[-2] == pair[-1]
        if record:
            assert pair[0] == pair[-1]
    return rows


def check_luts(runtime, key):
    c = Replay(runtime, key, 2, 1000)
    table = c.floats(TABLE, 101)
    assert c.lb(0x4CA163) == 0
    assert c.tick([(64, 160)], ready=False) is None
    assert c.tick([(0, 0)]) is None
    rows = []
    previous = [16 * i for i in range(1024)]

    def check(kind, cells, weight=0):
        nonlocal previous
        mean = sum(a for a, _ in cells) / len(cells)
        peak = max(m for _, m in cells)
        model = calculate(table, mean, peak, weight)
        c.sb(0x4CA163, weight)
        actual = c.tick(cells)
        assert c.lh(0x5045DC) == peak
        assert c.floats(0x2D9250, 1) == (model.gain,)
        assert c.floats(0x2D9248, 1) == (model.table_gain,)
        expected = model.target if kind == "target" else update(model.target, previous)
        assert actual == expected, (
            key,
            kind,
            cells,
            [(i, a, b) for i, (a, b) in enumerate(zip(actual, expected)) if a != b][:4],
        )
        previous = actual
        digest = hashlib.sha256(struct.pack("<1024H", *actual)).hexdigest()
        rows.append(
            [
                key,
                kind,
                len(cells),
                mean,
                peak,
                weight,
                model.mean_percent,
                model.white,
                model.energy,
                model.selected,
                model.gain,
                model.table_gain,
                model.start,
                model.end,
                len(model.points),
                model.target[512],
                actual[512],
                actual[-1],
                digest,
            ]
        )
        print("LUT", key, kind, cells, model.target[512], actual[512], digest[:10], flush=True)

    for _ in range(2):
        check("normal", [(64, 160)])
    assert rows[0][-3] == 8194 and rows[1][-3] == 8196
    # Diagnostic control in emulator memory only. Isolate the unsmoothed table.
    c.sb(0x2D9135, 0)
    for av, peak in (
        (64, 160),
        (2, 160),
        (64, 255),
        (2, 255),
        (10, 100),
        (24, 100),
        (32, 128),
        (64, 128),
        (10, 160),
        (32, 200),
        (32, 240),
        (25, 255),
        (1, 8),
        (32, 32),
        (128, 128),
        (160, 160),
        (128, 200),
        (8, 249),
        (13, 160),
        (14, 160),
        (51, 255),
        (52, 255),
    ):
        check("target", [(av, peak)])
    check("target", [(32, 160), (96, 120)])
    assert rows[-1][-1] == rows[2][-1]
    check("target", [(14, 160)], weight=6)
    check("target", [(64, 160)])
    # The previous table is now near the top. Check a large downward step.
    c.sb(0x2D9135, 1)
    check("restore", [(64, 255)])
    assert rows[-2][-3] == 13085 and rows[-1][-3] == 8199
    return rows


def check_helpers(runtime, key):
    """Use the preset itself to dispatch the soft-float routines on known operands."""
    path = ROOT / "tools/aeon-decompiler/presets" / f"symbols_msi_273qp_x24_{key}.json"
    preset = json.loads(path.read_text(encoding="utf8"))
    names = {n: int(addr, 0) for addr, n in preset["functions"].items()}
    proto = {preset["functions"][k]: v for k, v in preset["prototypes"].items()}
    cpu = ToneCPU(runtime, size=0xE00000)
    cpu.stubs.clear()
    formats = {"float": "f", "double": "d", "uint": "I", "int": "i"}

    def words(t, v):
        raw = struct.pack("<" + formats[t], v)
        return struct.unpack("<" + "I" * (len(raw) // 4), raw)

    checked = set()

    def test(name, out, inputs, expected, *values):
        assert proto[name] == {"return": out, "params": inputs}
        args = []
        for t, v in zip(inputs, values, strict=True):
            args.extend(words(t, v))
        cpu.r[:] = [0] * 32
        cpu.call(names[name], *args, sp=0x680000, limit=100000)
        want = words(out, expected)
        assert tuple(cpu.r[3 : 3 + len(want)]) == want, (name, values, cpu.r[3:5], want)
        checked.add(name)

    for t, bits in (("float", 32), ("double", 64)):
        prefix = f"SoftF{bits}_"
        for a, b in ((-2, 3), (3, 3), (6, 3), (420, 10000), (1.25, -0.5)):
            for op, y in (("Add", a + b), ("Sub", a - b), ("Mul", a * b), ("Div", a / b)):
                test(prefix + op, t, [t, t], y, a, b)
        for name in proto:
            if name.startswith(prefix + "Cmp"):
                for a, b in ((-1, 2), (1, 1), (3, 2)):
                    test(name, "int", [t, t], (a > b) - (a < b), a, b)
                for a, b in ((float("nan"), 1), (1, float("nan"))):
                    test(name, "int", [t, t], -1 if "NaNNeg" in name else 1, a, b)
        for v in (-10, 0, 420, 975, 1010):
            test(f"SoftI32_ToF{bits}", t, ["int"], v, v)
            test(prefix + "ToI32", "int", [t], v, v)
        for v in (0, 420.5, 2**31):
            test(prefix + "ToU32", "uint", [t], int(v), v)
    test("SoftF64_ToF32", "float", ["double"], 1.25, 1.25)
    test("SoftF32_ToF64", "double", ["float"], -1.5, -1.5)
    for a, b in ((4, 0.5), (2, 3), (0.5, 2.2)):
        test("SoftF64_Pow", "double", ["double", "double"], a**b, a, b)
    assert len(checked) == 29 and checked == {n for n in proto if n.startswith("Soft")}
    test("Boost_Interpolate", "int", ["int"] * 4, 175, 100, 200, 4, 3)
    print(key, "29 numeric helpers and integer interpolation passed", flush=True)


def verify(key, runtime):
    check_helpers(runtime, key)
    return check_dispatch(runtime, key), check_luts(runtime, key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("msi_zip", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "work/msi-boost")
    args = parser.parse_args()
    results = []
    with ZipFile(args.msi_zip) as archive:
        for key in ("033", "120"):
            (name,) = [n for n in archive.namelist() if "FW" + key in n and n.endswith(".bin")]
            runtime = decode(key, archive.read(name))
            results.append(verify(key, runtime))
    args.out.mkdir(parents=True, exist_ok=True)
    headers = [
        ["fw", "mode", "maxcll", "synthetic_record", "target", "branch", "panel_001e", "submitted"]
        + [f"{axis}{i}" for i in range(12) for axis in "xy"],
        [
            "fw",
            "phase",
            "cells",
            "mean",
            "peak",
            "weight",
            "mean_percent",
            "white",
            "energy",
            "selected",
            "gain",
            "table_gain",
            "start",
            "end",
            "sigmoid_samples",
            "target_512",
            "submitted_512",
            "last",
            "sha256_le16",
        ],
    ]
    for i, name in enumerate(("hdr10", "boost")):
        left, right = results[0][i], results[1][i]
        assert [r[1:] for r in left] == [r[1:] for r in right]
        with (args.out / (name + ".csv")).open("w", encoding="utf8", newline="") as fp:
            writer = csv.writer(fp, lineterminator="\n")
            writer.writerow(headers[i])
            writer.writerows(left + right)
        print("PASS", name, len(left + right), "cases across FW.033 and FW.120")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    main()
