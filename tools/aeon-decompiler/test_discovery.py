"""Small AEON programs for entry and switch discovery. No firmware or Ghidra needed."""
from pathlib import Path
import struct
import sys
import unittest

from aeon_export import discover_all_functions

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "aeon-patchkit"))
from aeon_asm import assemble


def program(base, branch="bleui", index=5, jump=8):
    image = bytearray(0x210)
    table = base + 0x200
    cases = (base + 0x141, base + 0x154, base + 0x141)
    callee = base + 0x181

    def put(offset, *instructions):
        code = assemble(base + offset, instructions, verify=False)
        image[offset:offset + len(code)] = code
        return offset + len(code)

    if branch == "bleui":
        put(0x100, f"bg.bleui r{index},2,{base + 0x110:#x}", "ret")
        start = 0x110
    else:
        put(0x100, f"bg.bgtui r{index},2,{base + 0x130:#x}")
        put(0x130, "ret")
        start = 0x104
    hi = (table + 0x8000) >> 16
    pos = put(start, f"bg.movhi r11,{hi}", f"bg.addi r11,r11,{table - (hi << 16)}")
    # bn.slli r12,r5,2 ; bt.add r12,r11
    image[pos:pos + 5] = bytes.fromhex("4d8510 8d8b")
    jr = put(pos + 5, "bg.lwz r8,0(r12)")
    put(jr, f"bt.jr r{jump}")
    put(0x141, f"bg.jal {callee:#x}", "ret")
    put(0x154, f"bn.jal {callee:#x}", "ret")
    put(0x181, "ret")
    struct.pack_into("<3I", image, 0x200, *cases)
    return bytes(image), base + jr, cases, callee


class DiscoveryTests(unittest.TestCase):
    def test_switch_edges_and_direct_calls(self):
        for base, branch in ((0x134000, "bleui"), (0x85D000, "bgtui")):
            image, jr, cases, callee = program(base, branch)
            calls, tables = {}, {}
            found = discover_all_functions(image, base, {}, False, calls, tables)
            self.assertEqual(tables, {jr: cases})
            self.assertEqual(calls, {callee: set(cases)})
            self.assertEqual(set(found), {base + 0x100, callee})

    def test_only_follow_proven_targets(self):
        base = 0x50000
        image, _, _, callee = program(base)
        unbounded = bytearray(image)
        unbounded[0x100:0x104] = assemble(base + 0x100, ["bg.j 0x50110"], verify=False)
        for bad in (image[:-8], image[:0x208] + bytes(4),
                    program(base, index=3)[0], program(base, jump=7)[0], bytes(unbounded)):
            tables = {}
            found = discover_all_functions(bad, base, {}, False, jump_tables=tables)
            self.assertEqual(tables, {})
            self.assertNotIn(callee, found)

    def test_instruction_interiors_and_valid_block(self):
        base = 0x70000
        image, _, cases, _ = program(base)
        a, b = cases[:2]
        seeds = {a + 2: "inside4", b + 1: "inside3", a + 4: "validBlock"}
        conflicts = {}
        found = discover_all_functions(image, base, seeds, conflicts=conflicts)
        self.assertEqual(conflicts, {a + 2: a, b + 1: b})
        self.assertTrue(set(conflicts).isdisjoint(found))
        self.assertEqual(found[a + 4], "validBlock")


if __name__ == "__main__":
    unittest.main()
