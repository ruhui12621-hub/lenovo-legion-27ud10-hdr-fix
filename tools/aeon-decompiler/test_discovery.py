"""Small AEON programs for entry and switch discovery. No firmware or Ghidra needed."""
import hashlib
from pathlib import Path
import struct
import sys
import unittest

from aeon_export import discover_all_functions, load_observations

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

    def test_split_flags(self):
        base = 0x85D000
        image, jr, cases, _ = program(base)
        for branch in ("bf", "bnf"):
            data = bytearray(image)
            data[0x100:0x103] = bytes.fromhex("5ca05b")  # bn.sfgtui r5,2
            target = base + (0x130 if branch == "bf" else 0x110)
            code = assemble(base + 0x103, [f"bn.{branch} {target:#x}"], verify=False)
            data[0x103:0x106] = code
            body = image[0x110:jr - base + 2]
            if branch == "bf":
                data[0x106:0x106 + len(body)] = body
                data[0x130:0x132] = assemble(base, ["ret"], verify=False)
            else:
                data[0x106:0x108] = assemble(base, ["ret"], verify=False)
            tables = {}
            discover_all_functions(bytes(data), base, {}, False, jump_tables=tables)
            self.assertEqual(tables, {jr - (10 if branch == "bf" else 0): cases})
            # An intervening instruction invalidates the adjacent flag pattern.
            data[0x103:0x108] = assemble(base + 0x103, ["bt.movi r5,1", f"bn.{branch} {target:#x}"],
                                         verify=False)
            if branch == "bf":
                data[0x108:0x108 + len(body)] = body
            tables.clear()
            discover_all_functions(bytes(data), base, {}, False, jump_tables=tables)
            self.assertFalse(tables)

    def test_pre_scaled_alias_and_overwrite(self):
        base = 0x50000
        image, jr, cases, _ = program(base, index=6)
        for modify in ("bt.movi r7,1", "bt.movi r5,1", "bt.movi r6,1", "bt.movi r12,1"):
            data = bytearray(image)
            data[0x100:0x102] = assemble(base, ["bt.mov r6,r5"], verify=False)
            data[0x102:0x104] = assemble(base, [modify], verify=False)
            data[0x104:0x107] = image[0x118:0x11b]  # r12 = r5 << 2
            if modify == "bt.movi r12,1":
                data[0x102:0x107] = image[0x118:0x11b] + data[0x102:0x104]
            data[0x107:0x10d] = assemble(base + 0x107, ["bg.bleui r6,2,0x50110", "ret"], verify=False)
            data[0x118:0x11b] = assemble(base, ["bn.addi r11,r11,0"], verify=False)
            tables = {}
            discover_all_functions(bytes(data), base, {}, False, jump_tables=tables)
            self.assertEqual(tables, {jr: cases} if modify == "bt.movi r7,1" else {})

    def test_relative_entries(self):
        base = 0x85D000
        image, jr, cases, callee = program(base)
        data = bytearray(image)
        # Signed halfword offsets relative to the table, all backwards.
        data[0x118:0x11b] = bytes.fromhex("4d8508")  # bn.slli r12,r5,1
        data[0x11d:0x121] = assemble(base, ["bg.lhs r8,0(r12)"], verify=False)
        data[0x121:0x125] = bytes.fromhex("8d0b 8509")  # bt.add r8,r11 ; bt.jr r8
        struct.pack_into("<3h", data, 0x200, *(a - base - 0x200 for a in cases))
        calls, tables = {}, {}
        discover_all_functions(bytes(data), base, {}, False, calls, tables)
        self.assertEqual(tables, {jr + 2: cases})
        self.assertEqual(calls, {callee: set(cases)})

    def test_bounded_call_is_not_a_switch_or_direct_call(self):
        image, jr, cases, _ = program(0x50000)
        data = bytearray(image)
        data[0x121:0x125] = bytes.fromhex("8508 8529")  # bt.jalr r8 ; ret
        calls, tables, flow = {}, {}, {}
        discover_all_functions(bytes(data), 0x50000, {}, False, calls, tables, flow=flow)
        self.assertEqual(flow["indirect_calls"][f"0x{jr:08X}"]["candidates"],
                         sorted({f"0x{a:08X}" for a in cases}))
        self.assertFalse(tables)
        self.assertFalse(calls)

    def test_registration_store_and_dispatch(self):
        base = 0x620000
        data = bytearray(0x300)

        def put(off, *lines):
            b = assemble(base + off, lines, verify=False)
            data[off:off + len(b)] = b
            return off + len(b)

        put(0x100, "bg.movhi r6,0x62", "bg.addi r6,r6,0x201", "bg.jal 0x620160",
            "bg.jal 0x620190", "ret")
        put(0x160, "bt.mov r7,r6", "bg.movhi r4,0x66", "bg.sw 8(r4),r7", "ret")
        pc = put(0x190, "bg.movhi r4,0x66", "bg.lwz r8,8(r4)")
        data[pc:pc+4] = bytes.fromhex("8508 8529")
        put(0x201, "bt.addi r1,-4", "bg.sw 0(r1),r9", "ret")
        flow, calls = {}, {}
        found = discover_all_functions(bytes(data), base, {}, direct_calls=calls, flow=flow)
        self.assertIn(base + 0x201, found)
        self.assertNotIn(base + 0x201, calls)
        self.assertEqual(flow["function_refs"]["0x00620201"],
                         {"instructions": ["0x00620104"], "slots": []})
        self.assertEqual(flow["callback_stores"]["0x00660008"], {"0x00620201": ["0x00620166"]})
        self.assertEqual(flow["indirect_calls"]["0x00620198"],
                         {"slots": ["0x00660008"], "candidates": ["0x00620201"]})
        put(0x201, "bt.addi r1,-7", "bt.movi r5,2", "ret")
        found = discover_all_functions(bytes(data), base, {}, flow=flow)
        self.assertNotIn(base + 0x201, found)
        self.assertEqual(flow["indirect_calls"]["0x00620198"]["candidates"], [])

    def test_registration_via_stack_and_selector(self):
        base = 0x720000
        for selector, offset in ((0, 8), (1, 12)):
            for clobber in (False, True):
                data = bytearray(0x280)
                def put(off, *lines):
                    b = assemble(base + off, lines, verify=False)
                    data[off:off + len(b)] = b
                    return off + len(b)

                put(0x100, f"bt.movi r3,{selector}", "bg.movhi r4,0x72",
                    "bg.addi r4,r4,0x241", "bg.jal 0x720140", "bg.jal 0x7201a0", "ret")
                put(0x140, "bt.addi r1,-4", "bg.sw 0(r1),r4", "bt.addi r1,-8",
                    "bg.sb 9(r1),r3" if clobber else "bt.movi r4,0",
                    "bg.lwz r7,8(r1)", "bg.movhi r6,0x75", "bg.beqi r3,0,0x720180",
                    "bg.sw 12(r6),r7", "ret")
                put(0x180, "bg.sw 8(r6),r7", "ret")
                pc = put(0x1a0, "bg.movhi r10,0x75", "bg.jal 0x7201c0",
                         f"bg.lwz r8,{offset}(r10)")
                data[pc:pc+4] = bytes.fromhex("8508 8529")
                put(0x1c0, "ret")
                put(0x241, "bt.movi r3,7", "ret")
                flow = {}
                found = discover_all_functions(bytes(data), base, {}, flow=flow)
                self.assertEqual(base + 0x241 in found, not clobber)
                slot = f"0x{0x750000 + offset:08X}"
                self.assertEqual(set(flow["callback_stores"]), set() if clobber else {slot})
                self.assertEqual(flow["indirect_calls"][f"0x{base + pc:08X}"],
                                 {"slots": [slot], "candidates": [] if clobber else ["0x00720241"]})

    def test_stack_argument_and_nested_descriptor(self):
        base = 0xA0000
        data = bytearray(0x300)
        start = assemble(base + 0x100, ["bg.movhi r4,10", "bg.addi r4,r4,512",
                                      "bg.jal 0xa0140", "ret"], verify=False)
        data[0x100:0x100+len(start)] = start
        load = assemble(base + 0x140, ["bg.lwz r6,4(r4)", "bg.lwz r8,8(r6)"], verify=False)
        data[0x140:0x148] = load
        data[0x148:0x14a] = bytes.fromhex("8508")
        data[0x14a:0x152] = assemble(base, ["bg.lwz r3,4(r1)", "bg.lwz r8,32(r3)"], verify=False)
        data[0x152:0x156] = bytes.fromhex("8508 8529")
        struct.pack_into("<I", data, 0x204, base + 0x240)
        struct.pack_into("<I", data, 0x248, base + 0x280)
        data[0x280:0x288] = assemble(base, ["bt.addi r1,-4", "bg.sw 0(r1),r9", "ret"], verify=False)
        flow = {}
        discover_all_functions(bytes(data), base, {}, flow=flow)
        self.assertEqual(flow["indirect_calls"]["0x000A0148"],
                         {"slots": ["0x000A0248"], "candidates": ["0x000A0280"]})
        self.assertIn("0x000A0140: load32(load32(r4 + 0x4) + 0x8)",
                      flow["indirect_sources"]["0x000A0148"])
        self.assertEqual(flow["indirect_sources"]["0x000A0152"],
                         ["0x000A0140: load32(load32(r1 + 0x4) + 0x20)"])
        self.assertEqual(flow["indirect_calls"]["0x000A0152"]["candidates"], [])

    def test_indexed_argument_is_symbolic(self):
        image, _, _, _ = program(0x50000)
        data = bytearray(image)
        # Remove the guard. A stride by itself does not establish any valid row.
        data[0x100:0x104] = assemble(0x50100, ["bg.j 0x50110"], verify=False)
        data[0x121:0x125] = bytes.fromhex("8508 8529")
        flow = {}
        discover_all_functions(bytes(data), 0x50000, {}, False, flow=flow)
        self.assertEqual(flow["indirect_calls"]["0x00050121"], {"slots": [], "candidates": []})
        self.assertEqual(flow["indirect_sources"]["0x00050121"],
                         ["load32(0x00050200 + i0*0x4)"])

    def test_repeated_exception_stubs(self):
        base = 0x132000
        data = bytearray(0x580)
        data[0x100:0x102] = assemble(base, ["ret"], verify=False)
        stub = assemble(base, ["bt.addi r1,-8", "bg.sw 4(r1),r3", "bg.sw 0(r1),r4", "ret"],
                        verify=False)
        for off in (0x200, 0x300, 0x500):
            data[off:off + len(stub)] = stub
        found = discover_all_functions(bytes(data), base, {})
        self.assertEqual(set(found), {base + 0x100, base + 0x200, base + 0x300})
        self.assertEqual(set(discover_all_functions(bytes(data), base, {}, False)), {base + 0x100})

    def test_slot_and_clobbered_target(self):
        base = 0x60000
        data = bytearray(0x204)
        data[0x100:0x108] = assemble(base, ["bg.movhi r3,6", "bg.lwz r8,512(r3)"], verify=False)
        data[0x108:0x10e] = bytes.fromhex("8508 8508 8529")
        data[0x180:0x188] = assemble(base, ["bt.addi r1,-4", "bg.sw 0(r1),r9", "ret"], verify=False)
        struct.pack_into("<I", data, 0x200, base + 0x180)
        flow = {}
        discover_all_functions(bytes(data), base, {}, flow=flow)
        self.assertEqual(flow["function_refs"]["0x00060180"]["slots"], ["0x00060200"])
        self.assertEqual(flow["indirect_calls"]["0x00060108"]["candidates"], ["0x00060180"])
        self.assertEqual(flow["indirect_calls"]["0x0006010A"]["candidates"], [])

    def test_stackless_data_references_exclude_flat_dispatch_arrays(self):
        base = 0x520000
        data = bytearray(0x290)
        data[0x100:0x102] = assemble(base, ["ret"], verify=False)
        for off in (0x152, 0x162, 0x172, 0x182, 0x192):
            data[off-2:off+4] = assemble(base, ["ret", "bt.movi r3,2", "ret"], verify=False)
        # Two adjacent fields, a non-pointer separator, then a flat jump table.
        struct.pack_into("<2I", data, 0x200, base + 0x152, base + 0x162)
        struct.pack_into("<3I", data, 0x210, base + 0x172, base + 0x182, base + 0x192)
        found = discover_all_functions(bytes(data), base, {})
        self.assertEqual(set(found), {base + off for off in (0x100, 0x152, 0x162)})
        self.assertEqual(set(discover_all_functions(bytes(data), base, {}, False)), {base + 0x100})

    def test_internal_pcode_does_not_choose_a_constant_arm(self):
        # bn.ff1 r7,r12 and bn.cmovi r7,5,8 both contain P-code control flow.
        # On a low-base test image the wrong constant could look like code.
        for code in ("5cec08", "48e543"):
            data = bytearray(0x180)
            data[0x100:0x107] = bytes.fromhex(code + " 84e8 8529")
            flow = {}
            discover_all_functions(bytes(data), 0, {}, False, flow=flow)
            self.assertEqual(flow["indirect_calls"]["0x00000103"]["candidates"], [])

    def test_trace_pairing_and_completed_runs(self):
        base = 0x560000
        data = bytes(0x100) + bytes.fromhex("8508 8529 8529")
        run = {"runtime_base": base, "runtime_sha256": hashlib.sha256(data).hexdigest(),
               "error": None, "observed_calls": [["0x560100", "0x560104"]]}
        incomplete = dict(run, error="step limit", observed_calls=[["0x560100", "0x560102"]])
        wrong = dict(run, runtime_sha256="different")
        rows = [{"base": wrong, "candidate": run}, incomplete, run]
        self.assertEqual(load_observations(rows, data, base), {0x560100: {0x560104}})
        for bad in (incomplete, wrong, dict(run, runtime_base=0x550000),
                    dict(run, observed_calls=[["0x560102", "0x560104"]]),
                    dict(run, observed_calls=[["0x560100", "0x561000"]])):
            with self.assertRaises(ValueError):
                load_observations([bad], data, base)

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
