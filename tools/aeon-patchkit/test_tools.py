"""Offline regressions for the assembler, differential CLI and exporter indices."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import aeon_asm as asm
import diff_emu as diff

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/aeon-decompiler"))
from aeon_export import build_xrefs


class ToolTests(unittest.TestCase):
    def test_assembly(self):
        self.assertEqual(asm.assemble(0x200000, ["bg.beqi r3,-1,0x200008"]).hex(), "d07f0042")
        for line in ("bg.bleui r3,16,0x200008", "bg.bgtui r3,31,0x200008",
                     "bg.lbz r0,0(r4)", "bg.sh 1(r4),r3", "bg.beqi r3,0,0x201000"):
            with self.assertRaises(ValueError, msg=line):
                asm.assemble(0x200000, [line])
        with self.assertRaises(ValueError):
            asm.disassemble_check(0x200000, bytes.fromhex("840d"))

    def test_xrefs(self):
        text = """void Start() { Real(); _g_state = uRam00800001 + 0x800002U;
                  print("Fake() 0x800003"); /* Fake() */ // Fake() 0x800004
                  x = 0x800010; }"""
        refs = build_xrefs({1: "Start", 2: "Fake", 3: "Real"}, [1, 2],
                           {1: (True, text), 2: (False, "Real()")}, {0x800000: "g_state"},
                           [(0x800000, 0x800010)])
        self.assertEqual(refs[0], {"Real": ["Start"]})
        self.assertEqual(refs[2], {f"0x0080000{i}": ["Start"] for i in range(3)})
        self.assertEqual(refs[3], {"Fake() 0x800003": ["Start"]})

    def test_sweep(self):
        for invalid in ("r3=0..-1", "r3=", "r9=2", "r32=1", "mem1:0x1000=256"):
            with self.assertRaises(ValueError, msg=invalid):
                diff._parse_sweep(invalid)

    def test_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            binary, report = Path(tmp) / "spin.bin", Path(tmp) / "result.json"
            binary.write_bytes(asm.assemble(0x100000, ["bg.j 0x100000"]))
            args = ["--base", str(binary), "--candidate", str(binary), "--runtime-base", "0x100000",
                    "--entry", "0x100000", "--sweep", "r3=0", "--limit", "3", "--json-out", str(report)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(diff.main(args), 2)
                row, = json.loads(report.read_text())
                self.assertIsNone(row["same"])
                self.assertEqual(row["base"]["error"], "step limit")
                binary.write_bytes(asm.assemble(0x100000, ["bt.mov r3,r1", "ret"]))
                self.assertEqual(diff.main(args + ["--init-reg", "r1=0x101000"]), 0)
                self.assertEqual(json.loads(report.read_text())[0]["base"]["r3"], 0x101000)
                self.assertEqual(diff.main(args + ["--stop-at", "0x100010"]), 2)

    def test_observed_indirect_call_after_setup(self):
        image = bytearray(0x80)
        image[:8] = asm.assemble(0, ["bg.sw 0(r4),r3", "bt.movi r3,1", "ret"])
        image[0x20:0x24] = asm.assemble(0, ["bg.lwz r8,0(r4)"])
        image[0x24:0x26] = bytes.fromhex("8508")  # bt.jalr r8
        result = diff._run_one(bytes(image), 0x10000, 0x10020, {3: 0x10040, 4: 0x10100},
                               {}, [], [], {}, setup_entry=0x10000, trace_indirect=True,
                               stop_at={0x10040}, memory_size=0x200)
        self.assertIsNone(result["error"])
        self.assertEqual(result["r3"], 0x10040)
        self.assertEqual(result["observed_calls"], [["0x00010024", "0x00010040"]])

    def test_factory_branch(self):
        # Temporary runtimes only. The factory image stays read-only.
        original = diff.load_runtime_auto(ROOT / "research/reference/original-8m.bin")
        start = 0x2956CE
        offset = start - 0x200000
        self.assertEqual(original[offset:offset+8].hex(), "e41e8d14d060e84e")
        with tempfile.TemporaryDirectory() as tmp:
            base, candidate, report = [Path(tmp) / f for f in ("before", "after", "out.json")]
            base.write_bytes(original)
            args = ["--base", str(base), "--candidate", str(candidate), "--entry", hex(start),
                    "--sweep", "r3=0..255", "--stop-at", "0x2953DB", "--stop-at", "0x2956D6",
                    "--expect-diff", "0", "--json-out", str(report)]
            for patch, status, changed in (
                ("bt.nop; bt.nop; bg.bleui r3,3,0x2953DB", 0, [0]),
                ("bg.jal 0x29D4BC", 1, [0, *range(4, 256)]),
            ):
                code = asm.assemble(start, [patch])
                candidate.write_bytes(original[:offset] + code + original[offset+len(code):])
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(diff.main(args), status)
                rows = json.loads(report.read_text())
                self.assertEqual([r["input"] for r in rows if not r["same"]], changed)
                self.assertEqual([r["input"] for r in rows if r["base"]["stop_pc"] == 0x2953DB], [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
