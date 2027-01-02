#!/usr/bin/env python3
"""
AEON R2 Semantic Cross-Check: Disassembly vs SLEIGH P-code vs AEON Emulator
===========================================================================
Verifies that the loaded AEON R2 SLEIGH specification (`aeon.sla` via `pypcode`)
produces the EXACT same register and memory semantics as the AEON R2 emulator
(`research/vendor/aeon/aeonemu.py`), including regression checks for the P0
`rD == rA` load-clobber bug (`bg.lhz`, `bg.lhs`, `bg.lbz`, `bn.lhz`, `bn.lhs`, `bn.lbz`).
"""

import struct
import sys
from pathlib import Path
from typing import Dict, Tuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
VENDOR_AEON = REPO_ROOT / "research" / "vendor" / "aeon"
for p in (str(HERE), str(VENDOR_AEON)):
    if p not in sys.path:
        sys.path.insert(0, p)

sys.path.insert(0, str(HERE.parent / "aeon-decompiler"))
from aeon_language import new_context

import aeon_asm
import aeonemu


def _run_emu(code: bytes, pc: int, init_regs: Dict[int, int], init_mem: Dict[int, bytes]) -> Tuple[Dict[int, int], Dict[int, int]]:
    cpu = aeonemu.CPU(b"", base=0x200000, size=0x400000)
    for k, b in enumerate(code + b"\x85\x29"):  # append bt.jr r9
        cpu.sb(pc + k, b)
    for addr, blob in init_mem.items():
        for k, b in enumerate(blob):
            cpu.sb(addr + k, b)
    for r, v in init_regs.items():
        cpu.r[r] = v & 0xFFFFFFFF
    cpu.r[9] = 0xDEAD0000
    cpu.pc = pc
    steps = 0
    while cpu.pc != 0xDEAD0000 and steps < 32:
        cpu.step()
        steps += 1
    assert cpu.pc == 0xDEAD0000, "emulator did not return"
    regs = {i: cpu.r[i] & 0xFFFFFFFF for i in range(32)}
    mem_out = {addr: int.from_bytes(bytes(cpu.lb(addr + k) for k in range(len(blob))), "little") for addr, blob in init_mem.items()}
    return regs, mem_out


def _eval_pcode(ctx, code: bytes, pc: int, init_regs: Dict[int, int], init_mem: Dict[int, bytes], *, branch=False, flags=None):
    """Minimal concrete P-code evaluator for AEON R2 straight-line/load/store/ALU ops."""
    import pypcode

    # Status flags live above the GPR bank in the SLEIGH register space.
    reg_bytes = bytearray(ctx.registers["OV"].offset + 1)
    for r, v in init_regs.items():
        struct.pack_into("<I", reg_bytes, 0x1000 + r * 4, v & 0xFFFFFFFF)
    unique_bytes: Dict[int, int] = {}
    mem_map: Dict[int, int] = {}
    for addr, blob in init_mem.items():
        for k, b in enumerate(blob):
            mem_map[addr + k] = b

    def read_vn(vn) -> int:
        sp = vn.space.name
        off, sz = vn.offset, vn.size
        if sp == "const":
            return off & ((1 << (sz * 8)) - 1)
        if sp == "register":
            return int.from_bytes(reg_bytes[off : off + sz], "little")
        if sp == "unique":
            return int.from_bytes(bytes(unique_bytes.get(off + k, 0) for k in range(sz)), "little")
        if sp == "ram":
            return int.from_bytes(bytes(mem_map.get(off + k, 0) for k in range(sz)), "little")
        raise ValueError(f"Unsupported space {sp}")

    def write_vn(vn, val: int):
        sp = vn.space.name
        off, sz = vn.offset, vn.size
        raw = (val & ((1 << (sz * 8)) - 1)).to_bytes(sz, "little")
        if sp == "register":
            reg_bytes[off : off + sz] = raw
        elif sp == "unique":
            for k, b in enumerate(raw):
                unique_bytes[off + k] = b
        elif sp == "ram":
            for k, b in enumerate(raw):
                mem_map[off + k] = b

    tx = ctx.translate(code, pc)
    Op = pypcode.OpCode
    for op in tx.ops:
        oc = op.opcode
        if oc == Op.IMARK:
            continue
        elif oc in (Op.INT_EQUAL, Op.INT_NOTEQUAL, Op.INT_LESS, Op.INT_SLESS,
                    Op.INT_LESSEQUAL, Op.INT_SLESSEQUAL):
            a, b = map(read_vn, op.inputs)
            if oc in (Op.INT_SLESS, Op.INT_SLESSEQUAL):
                a, b = ((v ^ 0x80000000) - 0x80000000 for v in (a, b))
            write_vn(op.output, {Op.INT_EQUAL: a == b, Op.INT_NOTEQUAL: a != b,
                                 Op.INT_LESS: a < b, Op.INT_SLESS: a < b,
                                 Op.INT_LESSEQUAL: a <= b, Op.INT_SLESSEQUAL: a <= b}[oc])
        elif oc == Op.CBRANCH and branch:
            return op.inputs[0].offset if read_vn(op.inputs[1]) else pc + len(code)
        elif oc == Op.COPY:
            write_vn(op.output, read_vn(op.inputs[0]))
        elif oc == Op.INT_ZEXT:
            write_vn(op.output, read_vn(op.inputs[0]))
        elif oc == Op.INT_SEXT:
            v = read_vn(op.inputs[0])
            bits = op.inputs[0].size * 8
            if v & (1 << (bits - 1)):
                v -= 1 << bits
            write_vn(op.output, v)
        elif oc == Op.LZCOUNT:
            src = op.inputs[0]
            write_vn(op.output, 8 * src.size - read_vn(src).bit_length())
        elif oc in (Op.INT_CARRY, Op.INT_SCARRY, Op.INT_SBORROW):
            a, b = map(read_vn, op.inputs)
            bits = 8 * op.inputs[0].size
            if oc == Op.INT_CARRY:
                flag = a + b >= (1 << bits)
            else:
                sign = 1 << (bits - 1)
                a, b = ((v ^ sign) - sign for v in (a, b))
                result = a + b if oc == Op.INT_SCARRY else a - b
                flag = not -sign <= result < sign
            write_vn(op.output, flag)
        elif oc in (Op.BOOL_OR, Op.BOOL_XOR):
            a, b = map(read_vn, op.inputs)
            write_vn(op.output, (a | b) if oc == Op.BOOL_OR else (a ^ b))
        elif oc == Op.INT_ADD:
            write_vn(op.output, read_vn(op.inputs[0]) + read_vn(op.inputs[1]))
        elif oc == Op.INT_SUB:
            write_vn(op.output, read_vn(op.inputs[0]) - read_vn(op.inputs[1]))
        elif oc == Op.INT_LEFT:
            write_vn(op.output, read_vn(op.inputs[0]) << read_vn(op.inputs[1]))
        elif oc == Op.INT_RIGHT:
            write_vn(op.output, read_vn(op.inputs[0]) >> read_vn(op.inputs[1]))
        elif oc == Op.INT_AND:
            write_vn(op.output, read_vn(op.inputs[0]) & read_vn(op.inputs[1]))
        elif oc == Op.INT_OR:
            write_vn(op.output, read_vn(op.inputs[0]) | read_vn(op.inputs[1]))
        elif oc == Op.INT_XOR:
            write_vn(op.output, read_vn(op.inputs[0]) ^ read_vn(op.inputs[1]))
        elif oc == Op.SUBPIECE:
            v = read_vn(op.inputs[0]) >> (read_vn(op.inputs[1]) * 8)
            write_vn(op.output, v)
        elif oc == Op.LOAD:
            ea = read_vn(op.inputs[1]) & 0xFFFFFFFF
            sz = op.output.size
            if ea not in mem_map:
                raise AssertionError(f"SLEIGH LOAD hit unmapped address 0x{ea:08X}! (likely rD==rA clobber bug)")
            val = int.from_bytes(bytes(mem_map[ea + k] for k in range(sz)), "little")
            write_vn(op.output, val)
        elif oc == Op.STORE:
            ea = read_vn(op.inputs[1]) & 0xFFFFFFFF
            val = read_vn(op.inputs[2])
            sz = op.inputs[2].size
            for k, b in enumerate((val & ((1 << (sz * 8)) - 1)).to_bytes(sz, "little")):
                mem_map[ea + k] = b
        else:
            raise NotImplementedError(f"P-code op {oc.name} not needed for straight-line tests")

    if flags is not None:
        flags.update({name: read_vn(ctx.registers[name]) for name in ("CY", "OV", "F")})
    regs = {i: struct.unpack_from("<I", reg_bytes, 0x1000 + i * 4)[0] for i in range(32)}
    mem_out = {addr: int.from_bytes(bytes(mem_map[addr + k] for k in range(len(blob))), "little") for addr, blob in init_mem.items()}
    return regs, mem_out


def _arithmetic(ctx):
    """Check carry chains against wide Python arithmetic, including aliased sources."""
    pc = 0x200100
    mask = 0xffffffff
    count = 0
    # r3 = r3 op r4, r5 = r5 op r6 +/- CY, r7 = 0 + CY.
    # Read out the last carry with addic, so stale or dropped flags are visible.
    for subtract in (False, True):
        first = "406325" if subtract else "406324"
        second = "40a536" if subtract else "40a537"
        code = bytes.fromhex(first + second + "dce00000")
        flags = {}
        for low, rhs in ((0, 0), (mask, 1), (0, 1), (0x80000000, 0x80000000)):
            for high in (0, 1, 0x7fffffff, 0x80000000, mask):
                for other in (0, 1, 0x7fffffff, 0x80000000, mask):
                    a, b = (high << 32) | low, (other << 32) | rhs
                    result = a - b if subtract else a + b
                    regs, _ = _eval_pcode(ctx, code, pc, {3: low, 4: rhs, 5: high, 6: other}, {})
                    got = regs[3], regs[5], regs[7]
                    expected = result & mask, (result >> 32) & mask, int(not 0 <= result < 2**64)
                    assert got == expected, (subtract, hex(a), hex(b), got, expected)
                    _eval_pcode(ctx, code[:-4], pc, {3: low, 4: rhs, 5: high, 6: other}, {}, flags=flags)
                    sign = 1 << 63
                    sa, sb = (a ^ sign) - sign, (b ^ sign) - sign
                    signed = sa - sb if subtract else sa + sb
                    assert flags["CY"] == expected[2]
                    assert flags["OV"] == int(not -sign <= signed < sign), (sa, sb, flags)
                    count += 1

    # Carry from each short/long encoding, a negative immediate, rD == rB,
    # carry consumed and re-created by addic, and an intervening comparison.
    for raw, initial, expected in (
        ("8c64 dc630000", {3: mask, 4: 1}, {3: 1}),
        ("9c7f dc630000", {3: 1}, {3: 1}),
        ("1c63ff dc630000", {3: 0}, {3: mask}),
        ("fc63ffff dc630000", {3: 1}, {3: 1}),
        ("406324 40c537", {3: mask, 4: 1, 5: 2, 6: 3}, {6: 6}),
        ("406325 40c536", {3: 0, 4: 1, 5: 2, 6: 3}, {6: mask - 1}),
        ("406324 dca5ffff dce00000", {3: mask, 4: 1, 5: 0}, {5: 0, 7: 1}),
        ("406324 5c8501 dce00000", {3: mask, 4: 1, 5: 0}, {7: 1}),
    ):
        regs, _ = _eval_pcode(ctx, bytes.fromhex(raw), pc, initial, {})
        assert {r: regs[r] for r in expected} == expected, (raw, regs, expected)
        count += 1
    for value in (0, 1, 2, 420, 0x7fffffff, 0x80000000, mask):
        for raw, dest in (("5ce30e", 7), ("5c630e", 3)):
            regs, _ = _eval_pcode(ctx, bytes.fromhex(raw), pc, {3: value}, {})
            assert regs[dest] == 32 - value.bit_length(), (raw, value, regs)
            count += 1
    print(f"  [PASS] {count} carry, borrow and clz cases")


def _branches(ctx):
    pc = 0x2956D2
    count = 0
    cpu = aeonemu.CPU(b"", base=pc, size=64)
    for op in ("blesi", "bleui", "beqi", "bgtsi", "bgtui", "bnei"):
        for imm, target in ((-16, pc - 4096), (-1, pc + 4095), (3, 0x2953DB), (15, pc + 8)):
            code = aeon_asm.assemble(pc, [f"bg.{op} r3,{imm},{target}"])
            if op == "bleui" and imm == 3:
                assert code.hex() == "d063e849"
            for value in (0, 3, 4, 15, 16, 31, 0x80000000, 0xfffffff0, 0xffffffff):
                cpu.pc, cpu.r[3] = pc, value
                cpu.mem[:4] = code
                cpu.step()
                dst = _eval_pcode(ctx, code, pc, {3: value}, {}, branch=True)
                assert cpu.pc == dst, (op, imm, value, cpu.pc, dst)
                count += 1
    print(f"  [PASS] {count} compare-and-branch cases")


def main():
    if not __debug__:
        raise SystemExit("Assertions required. Run without -O.")
    ctx = new_context()

    tests = [
        (
            "P0_bg_lhz_rD_eq_rA (0x490000 - 0x5240 -> 0x48ADC0)",
            0x38EE7A,
            ["bg.movhi r7, 0x49", "bg.lhz r7, -0x5240(r7)"],
            {},
            {0x48ADC0: struct.pack("<H", 0x1235)},
            [7],
        ),
        (
            "P0_bg_lhs_rD_eq_rA_sign_ext (0xFF80 -> 0xFFFFFF80)",
            0x38EE7A,
            ["bg.movhi r7, 0x49", "bg.lhs r7, -0x5240(r7)"],
            {},
            {0x48ADC0: struct.pack("<H", 0xFF80)},
            [7],
        ),
        (
            "P0_bg_lbz_rD_eq_rA (0x490000 - 0x5240 -> 0x48ADC0)",
            0x38EE7A,
            ["bg.movhi r7, 0x49", "bg.lbz r7, -0x5240(r7)"],
            {},
            {0x48ADC0: bytes([0xA5])},
            [7],
        ),
        (
            "bg_lwz_and_bg_sw_roundtrip",
            0x200100,
            ["bg.lwz r5, 0x0(r4)", "bg.addi r5, r5, 0x10", "bg.sw 0x4(r4), r5"],
            {4: 0x480000},
            {0x480000: struct.pack("<II", 0x11223344, 0)},
            [4, 5],
        ),
        (
            "bt_mov_bt_movi_bt_addi_bn_addi",
            0x200100,
            ["bt.movi r3, 7", "bt.mov r4, r3", "bt.addi r3, -2", "bn.addi r4, r4, -10"],
            {},
            {},
            [3, 4],
        ),
    ]

    for mnemonic, raw, base in (("bn.lhs", "08e7fe", 0x48adc2), ("bn.lhz", "08e7ff", 0x48adc2),
                                ("bn.lbz", "10e7ff", 0x48adc1)):
        tests.append((mnemonic, 0x200100, bytes.fromhex(raw), {7: base}, {0x48adc0: b"\x80\xff"}, [7]))
    tests.append(("bg.lhz distinct", 0x200100, ["bg.lhz r4,-0x5240(r6)"], {6: 0x490000},
                  {0x48adc0: b"\x80\xff"}, [4, 6]))
    for raw in ("0ce4fd", "0ce4ff", "ece40001", "ece40003", "ece4fffd", "ece4ffff"):
        tests.append(("halfword store " + raw, 0x200100, bytes.fromhex(raw),
                      {4: 0x480004, 7: 0x1234abcd}, {0x480000: b"\xaa" * 12}, [4, 7]))

    for name, pc, insns, init_regs, init_mem, check_regs in tests:
        code = insns if isinstance(insns, bytes) else aeon_asm.assemble(pc, insns, verify=True)
        emu_regs, emu_mem = _run_emu(code, pc, init_regs, init_mem)
        pcode_regs, pcode_mem = _eval_pcode(ctx, code, pc, init_regs, init_mem)
        for r in check_regs:
            assert emu_regs[r] == pcode_regs[r], (
                f"{name}: r{r} mismatch! emu=0x{emu_regs[r]:08X} vs sleigh=0x{pcode_regs[r]:08X}"
            )
        assert emu_mem == pcode_mem, f"{name}: mem mismatch! emu={emu_mem} vs sleigh={pcode_mem}"
        summary = ", ".join(f"r{r}=0x{emu_regs[r]:X}" for r in check_regs)
        print(f"  [PASS] {name:52s} | {summary}")

    _arithmetic(ctx)
    _branches(ctx)

    from aeon_export import discover_all_functions
    import diff_emu
    image = diff_emu.load_runtime_auto(REPO_ROOT / "research/reference/original-8m.bin")
    sites = {}
    seeds = {0x29532C: "Panel", 0x37E825: "Apply", 0x37EBB1: "Dispatch"}
    discover_all_functions(image, 0x200000, seeds, enable_deep_scan=False, direct_calls=sites)
    assert sites[0x389D58] == {0x2956CE, 0x37EA60}, sites[0x389D58]
    print("  [PASS] Two direct factory CALL sites for 0x389D58")
    print("\nALL SLEIGH P-CODE vs AEON EMULATOR SEMANTIC CHECKS PASSED.")


if __name__ == "__main__":
    main()
