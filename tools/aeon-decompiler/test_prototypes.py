"""Validate the register ABI against the factory runtime and native Ghidra."""
import json
from pathlib import Path
import struct
import sys
import unittest
import xml.etree.ElementTree as ET

from aeon_export import Prototype, ZeroJDKDecompilerWorker, parse_prototypes

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "research"), str(HERE.parent / "aeon-patchkit")]
from verify_hdr10_maxlum import ToneCPU
from diff_emu import load_runtime_auto


class PrototypeTests(unittest.TestCase):
    def test_register_contract(self):
        spec = ET.parse(HERE / "sleigh/aeon.cspec")
        pair = spec.find(".//output/pentry/addr")
        self.assertEqual((pair.get("piece1"), pair.get("piece2")), ("r4", "r3"))
        args = [r.get("name") for r in spec.findall(".//input/pentry/register")]
        self.assertEqual(args, [f"r{r}" for r in range(3, 9)])
        saved = {r.get("name") for r in spec.findall(".//unaffected/register")}
        killed = {r.get("name") for r in spec.findall(".//killedbycall/register")}
        self.assertTrue(set(args) <= killed)
        self.assertFalse(saved & killed)

    def test_preset_validation(self):
        def parse(raw):
            return parse_prototypes(raw, {0x100: "f", 0x200: "g"}, 0x100, 0x100)

        self.assertEqual(parse({}), {})
        desc = {"return": "void", "params": ["int", "double", "void*", "ulonglong"]}
        self.assertEqual(parse({"0x100": desc})[0x100], Prototype("void", tuple(desc["params"])))
        for bad in ([], {"0x101": desc}, {"0x200": desc}, {"0x100": desc, "256": desc},
                    {"256": {"return": "float"}}, {"256": dict(desc, params=["void"])},
                    {"256": dict(desc, params=["double"] * 4)}, {"256": dict(desc, params="int")},
                    {"256": dict(desc, **{"return": "unknown"})}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(bad)


def words(fmt, value):
    data = struct.pack("<" + fmt, value)
    return struct.unpack("<" + "I" * (len(data) // 4), data)


class FactoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fw = load_runtime_auto(ROOT / "research/reference/original-8m.bin")
        preset = json.loads((HERE / "presets/symbols_27ud10.json").read_text(encoding="utf8"))
        cls.base = int(preset["base_addr"], 0)
        cls.names = {int(k, 0): v for k, v in preset["functions"].items()}
        cls.types = parse_prototypes(preset["prototypes"], cls.names, cls.base, len(cls.fw))

    def test_native_signatures_and_callers(self):
        worker = ZeroJDKDecompilerWorker(self.fw, self.base, [], self.names, {}, prototypes=self.types)
        self.addCleanup(worker.close)

        def code(pc):
            ok, result = worker.decompile_one(pc)
            self.assertTrue(ok, result)
            return "".join(result.split())

        # Ask for the callers first. Types must not depend on worker batching.
        setter = code(0x3A73ED)
        self.assertIn("SoftI32_ToF64(", setter)
        self.assertRegex(setter, r"SoftF64_Div\(\w+,10000\.0\)")
        self.assertIn("65536.0", setter)
        copy = code(0x37BE5E)
        self.assertEqual(copy.count("CopyBytes(param_1,"), 2)
        for pc, args in ((0x3A7ED8, 3), (0x3A812F, 4)):
            decl = code(pc).split("{")[0]
            self.assertNotIn("unaff_", decl)
            self.assertIn(f"param_{args})", decl)
        for pc, proto in self.types.items():
            with self.subTest(address=hex(pc)):
                decl = code(pc).split("{")[0]
                params = ",".join(f"{t}param_{i+1}" for i, t in enumerate(proto.params))
                self.assertIn(f"{proto.result}{self.names[pc]}({params or 'void'})", decl)

    def test_helper_results(self):
        cpu = ToneCPU(self.fw, size=0x400000)
        cpu.stubs.clear()
        tested = set()

        def check(pc, ret, expected, *args):
            tested.add(pc)
            cpu.r[:] = [0] * 32
            cpu.call(pc, *args, limit=30000)
            bits = words(ret, expected)
            self.assertEqual(tuple(cpu.r[3:3+len(bits)]), bits, (hex(pc), args))

        for fmt, arithmetic, comparisons, from_int, to_int in (
            ("f", (0x3E8CE3, 0x3E8D28, 0x3E8D78, 0x3E8EBE),
             (0x3E9208, 0x3E9302, 0x3E935B, 0x3E93B4, 0x3E9401, 0x3E944E), 0x3E906A, 0x3E9261),
            ("d", (0x3E998D, 0x3E99D8, 0x3E9A2E, 0x3E9CA5),
             (0x3EA101, 0x3EA229, 0x3EA288, 0x3EA2E7, 0x3EA33A, 0x3EA38D), 0x3E9EE8, 0x3EA160),
        ):
            for x, y in ((-2, 3), (3, 3), (6, 3), (420, 10000), (1.25, -0.5)):
                args = words(fmt, x) + words(fmt, y)
                for pc, expected in zip(arithmetic, (x+y, x-y, x*y, x/y)):
                    check(pc, fmt, expected, *args)
                for pc in comparisons:
                    check(pc, "i", (x > y) - (x < y), *args)
            for i, pc in enumerate(comparisons):
                nan, one = words(fmt, float("nan")), words(fmt, 1)
                for args in (nan + one, one + nan):
                    check(pc, "i", -1 if i in (3, 4) else 1, *args)
            for n in (-2147483648, -10, 0, 420, 600, 1000, 2147483647):
                check(from_int, fmt, n, *words("i", n))
            for v in (-1.75, 0, 420.5):
                check(to_int, "i", int(v), *words(fmt, v))

        for v in (-1.75, 0, 420.5):
            check(0x3E91D2, "d", v, *words("f", v))
            check(0x3EA0AF, "f", v, *words("d", v))
        for v in (0, 420.5, 2**31, 2**32-1):
            check(0x3E7C53, "I", int(v), *words("d", v))
        check(0x3E9CA5, "d", 0.042 / 0.1, *words("d", 0.042), *words("d", 0.1))
        self.assertEqual(tested, set(self.types) - {0x3A73ED, 0x3E78BC})

    def test_setter_and_copy(self):
        for v in (420, 600, 1000):
            cpu = ToneCPU(self.fw, size=0x400000)
            cpu.stubs.clear()
            cpu.call(0x3A73ED, v)
            for addr, result in ((0x26D280, v), (0x26D2D8, v / 10000)):
                self.assertEqual((cpu.lw(addr), cpu.lw(addr+4)), words("d", result))
        for mode in range(5):
            cpu = ToneCPU(self.fw, size=0x400000)
            cpu.stubs.clear()
            cpu.sw(0x228848, 0x570000)
            cpu.sb(0x57009D, mode)
            dest = 0x560000 + (mode & 1)
            source = 0x25D15E if 1 <= mode <= 3 else 0x25D138
            cpu.sb(dest - 1, 0x55)
            cpu.sb(dest + 38, 0xAA)
            cpu.call(0x37BE5E, dest)
            self.assertEqual(cpu.r[3], dest)
            self.assertEqual(bytes(cpu.lb(dest+i) for i in range(38)),
                             bytes(cpu.lb(source+i) for i in range(38)))
            self.assertEqual((cpu.lb(dest-1), cpu.lb(dest+38)), (0x55, 0xAA))
            cpu.call(0x3E78BC, dest, source, 38)
            self.assertEqual(cpu.r[3], dest)


if __name__ == "__main__":
    unittest.main()
