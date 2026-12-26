#!/usr/bin/env python3
"""
AEON R2 Semantic Cross-Check: Disassembly vs SLEIGH P-code vs AEON Emulator
===========================================================================
Verifies that the loaded AEON R2 SLEIGH specification (`aeon.sla` via `pypcode`)
produces the EXACT same register and memory semantics as the AEON R2 emulator
(`research/vendor/aeon/aeonemu.py`), including regression checks for the P0
`rD == rA` load-clobber bug (`bg.lhz`, `bg.lhs`, `bg.lbz`, `bn.lh`, `bn.lbz`).
"""

import os
import struct
import sys
from pathlib import Path
from typing import Dict, List, Tuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
VENDOR_AEON = REPO_ROOT / "research" / "vendor" / "aeon"
for p in (str(HERE), str(VENDOR_AEON)):
    if p not in sys.path:
        sys.path.insert(0, p)

# Optional AEON_RUNTIME / local pylibs discovery for pypcode
_rt = os.environ.get("AEON_RUNTIME")
if _rt:
    _pl = Path(_rt) / "pylibs"
    if _pl.is_dir() and str(_pl) not in sys.path:
        sys.path.insert(0, str(_pl))
_default_pl = REPO_ROOT / "tools" / "aeon-decompiler" / "runtime" / "pylibs"
if _default_pl.is_dir() and str(_default_pl) not in sys.path:
    sys.path.insert(0, str(_default_pl))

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
    regs = {i: cpu.r[i] & 0xFFFFFFFF for i in range(32)}
    mem_out = {addr: int.from_bytes(bytes(cpu.lb(addr + k) for k in range(len(blob))), "little") for addr, blob in init_mem.items()}
    return regs, mem_out


def _eval_pcode(ctx, code: bytes, pc: int, init_regs: Dict[int, int], init_mem: Dict[int, bytes]) -> Tuple[Dict[int, int], Dict[int, int]]:
    """Minimal concrete P-code evaluator for AEON R2 straight-line/load/store/ALU ops."""
    import pypcode

    reg_bytes = bytearray(0x2000)
    for r, v in init_regs.items():
        struct.pack_into("<I", reg_bytes, 0x1000 + r * 4, v & 0xFFFFFFFF)
    unique_bytes: Dict[int, int] = {}
    ram = bytearray()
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

    regs = {i: struct.unpack_from("<I", reg_bytes, 0x1000 + i * 4)[0] for i in range(32)}
    mem_out = {addr: int.from_bytes(bytes(mem_map[addr + k] for k in range(len(blob))), "little") for addr, blob in init_mem.items()}
    return regs, mem_out


def main():
    try:
        import pypcode
        ctx = pypcode.Context("aeon:LE:32:default")
    except Exception as e:
        print(f"[SKIP] pypcode with aeon:LE:32:default not available ({e}); set AEON_RUNTIME or install pypcode.")
        return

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

    for name, pc, insns, init_regs, init_mem, check_regs in tests:
        code = aeon_asm.assemble(pc, insns, verify=True)
        emu_regs, emu_mem = _run_emu(code, pc, init_regs, init_mem)
        pcode_regs, pcode_mem = _eval_pcode(ctx, code, pc, init_regs, init_mem)
        for r in check_regs:
            assert emu_regs[r] == pcode_regs[r], (
                f"{name}: r{r} mismatch! emu=0x{emu_regs[r]:08X} vs sleigh=0x{pcode_regs[r]:08X}"
            )
        assert emu_mem == pcode_mem, f"{name}: mem mismatch! emu={emu_mem} vs sleigh={pcode_mem}"
        summary = ", ".join(f"r{r}=0x{emu_regs[r]:X}" for r in check_regs)
        print(f"  [PASS] {name:52s} | {summary}")

    print("\nALL SLEIGH P-CODE vs AEON EMULATOR SEMANTIC CHECKS PASSED.")


if __name__ == "__main__":
    main()
