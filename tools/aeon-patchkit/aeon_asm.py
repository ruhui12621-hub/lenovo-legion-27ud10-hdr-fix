#!/usr/bin/env python3
"""
Generic AEON R2 Mini-Assembler & Round-Trip Disassembly Verifier
================================================================
Encodes the core AEON R2 (16/24/32-bit big-endian instruction) patch primitives
and round-trip verifies every emitted instruction against the bundled AEON R2
disassembler (`research/vendor/aeon`).

Supported instructions:
  - `bt.nop`                      (2B)
  - `bt.jr r<D>` / `ret`          (2B; `ret` is an alias for `bt.jr r9`)
  - `bt.mov r<D>, r<A>`           (2B)
  - `bt.movi r<D>, <simm5>`       (2B; simm5 in [-16, 15])
  - `bt.addi r<D>, <simm5>`       (2B; simm5 in [-16, 15])
  - `bn.addi r<D>, r<A>, <simm8>` (3B; simm8 in [-128, 127])
  - `bn.bf <target>`              (3B; signed 16-bit relative offset)
  - `bn.bnf <target>`             (3B; signed 16-bit relative offset)
  - `bn.jal <target>`             (3B; signed 18-bit relative offset)
  - `bn.j <target>`               (3B; signed 18-bit relative offset)
  - `bg.movhi r<D>, <uimm16>`     (4B; loads uimm16 << 16 into rD)
  - `bg.addi r<D>, r<A>, <simm16>`(4B; signed 16-bit immediate)
  - `bg.lbz|bg.lhz|bg.lhs|bg.lwz r<D>, <off>(r<A>)` (4B loads)
  - `bg.sb|bg.sh|bg.sw <off>(r<A>), r<B>`           (4B stores)
  - `bg.jal <target>`             (4B; signed 25-bit relative offset)
  - `bg.j <target>`               (4B; signed 25-bit relative offset)
  - `bg.bleui|bg.bgtui r<A>, <simm5>, <target>` (4B; unsigned comparison, signed 5-bit imm + signed 13-bit rel)
  - `bg.blesi|bg.bgtsi|bg.beqi|bg.bnei r<A>, <simm5>, <target>` (4B; signed 5-bit imm + signed 13-bit rel)
"""

import argparse
import re
import sys
from pathlib import Path
from typing import List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
VENDOR_AEON = REPO_ROOT / "research" / "vendor" / "aeon"
if str(VENDOR_AEON) not in sys.path:
    sys.path.insert(0, str(VENDOR_AEON))


def _parse_reg(tok: str) -> int:
    m = re.fullmatch(r"r(\d+)", tok.strip().lower())
    if not m:
        raise ValueError(f"Invalid AEON register: {tok!r}")
    r = int(m.group(1))
    if not (0 <= r <= 31):
        raise ValueError(f"Register out of range [0..31]: r{r}")
    return r


def _parse_int(tok: str) -> int:
    return int(tok.strip(), 0)


def _parse_mem(tok: str) -> Tuple[int, int]:
    """Parse `offset(rA)` -> (offset_int, reg_index)."""
    m = re.fullmatch(r"([^()]+)\(\s*(r\d+)\s*\)", tok.strip(), re.IGNORECASE)
    if not m:
        raise ValueError(f"Invalid memory operand (expected off(rA)): {tok!r}")
    return _parse_int(m.group(1)), _parse_reg(m.group(2))


def _check_signed(val: int, bits: int, label: str):
    lo = -(1 << (bits - 1))
    hi = (1 << (bits - 1)) - 1
    if not (lo <= val <= hi):
        raise ValueError(f"{label} {val:#x} out of signed {bits}-bit range [{lo:#x}, {hi:#x}]")


def assemble_one(pc: int, text: str) -> bytes:
    """Assemble a single AEON R2 instruction at virtual address `pc`."""
    clean = text.split(";")[0].split("#")[0].strip()
    if not clean:
        return b""
    parts = clean.split(None, 1)
    mnem = parts[0].lower()
    args = [a.strip() for a in parts[1].split(",")] if len(parts) > 1 else []

    if mnem in ("bt.nop", "nop"):
        if args:
            raise ValueError(f"{mnem} takes no operands")
        return (0x8001).to_bytes(2, "big")

    if mnem == "ret":
        if args:
            raise ValueError("ret takes no operands")
        return ((0x21 << 10) | (9 << 5) | 0x09).to_bytes(2, "big")

    if mnem == "bt.jr":
        if len(args) != 1:
            raise ValueError("bt.jr requires 1 register operand")
        rd = _parse_reg(args[0])
        return ((0x21 << 10) | (rd << 5) | 0x09).to_bytes(2, "big")

    if mnem == "bt.mov":
        if len(args) != 2:
            raise ValueError("bt.mov requires rD, rA")
        rd, ra = _parse_reg(args[0]), _parse_reg(args[1])
        return ((0x22 << 10) | (rd << 5) | ra).to_bytes(2, "big")

    if mnem == "bt.movi":
        if len(args) != 2:
            raise ValueError("bt.movi requires rD, simm5")
        rd = _parse_reg(args[0])
        imm = _parse_int(args[1])
        _check_signed(imm, 5, "simm5")
        return ((0x26 << 10) | (rd << 5) | (imm & 0x1F)).to_bytes(2, "big")

    if mnem == "bt.addi":
        if len(args) != 2:
            raise ValueError("bt.addi requires rD, simm5")
        rd = _parse_reg(args[0])
        imm = _parse_int(args[1])
        _check_signed(imm, 5, "simm5")
        return ((0x27 << 10) | (rd << 5) | (imm & 0x1F)).to_bytes(2, "big")

    if mnem == "bn.addi":
        if len(args) != 3:
            raise ValueError("bn.addi requires rD, rA, simm8")
        rd, ra, imm = _parse_reg(args[0]), _parse_reg(args[1]), _parse_int(args[2])
        _check_signed(imm, 8, "simm8")
        return ((0x07 << 18) | (rd << 13) | (ra << 8) | (imm & 0xFF)).to_bytes(3, "big")

    if mnem == "bg.movhi":
        if len(args) != 2:
            raise ValueError("bg.movhi requires rD, uimm16")
        rd, imm = _parse_reg(args[0]), _parse_int(args[1])
        if not (0 <= imm <= 0xFFFF):
            raise ValueError(f"bg.movhi uimm16 {imm:#x} out of [0..0xFFFF]")
        return ((0x30 << 26) | (rd << 21) | ((imm & 0xFFFF) << 5) | 0x01).to_bytes(4, "big")

    if mnem == "bg.addi":
        if len(args) != 3:
            raise ValueError("bg.addi requires rD, rA, simm16")
        rd, ra, imm = _parse_reg(args[0]), _parse_reg(args[1]), _parse_int(args[2])
        _check_signed(imm, 16, "simm16")
        return ((0x3F << 26) | (rd << 21) | (ra << 16) | (imm & 0xFFFF)).to_bytes(4, "big")

    if mnem in ("bg.lhs", "bg.lhz"):
        if len(args) != 2:
            raise ValueError(f"{mnem} requires rD, off(rA)")
        rd = _parse_reg(args[0])
        off, ra = _parse_mem(args[1])
        if off % 2 != 0:
            raise ValueError(f"{mnem} offset must be 2-byte aligned: {off:#x}")
        _check_signed(off >> 1, 15, f"{mnem} off>>1")
        bit0 = 0 if mnem == "bg.lhs" else 1
        word = (0x3A << 26) | (rd << 21) | (ra << 16) | (((off >> 1) & 0x7FFF) << 1) | bit0
        return word.to_bytes(4, "big")

    if mnem == "bg.lwz":
        if len(args) != 2:
            raise ValueError("bg.lwz requires rD, off(rA)")
        rd = _parse_reg(args[0])
        off, ra = _parse_mem(args[1])
        if off % 4 != 0:
            raise ValueError(f"bg.lwz offset must be 4-byte aligned: {off:#x}")
        _check_signed(off >> 2, 14, "bg.lwz off>>2")
        word = (0x3B << 26) | (rd << 21) | (ra << 16) | (((off >> 2) & 0x3FFF) << 2) | 2
        return word.to_bytes(4, "big")

    if mnem == "bg.lbz":
        if len(args) != 2:
            raise ValueError("bg.lbz requires rD, off(rA)")
        rd = _parse_reg(args[0])
        off, ra = _parse_mem(args[1])
        if rd == 0:
            raise ValueError("bg.lbz r0 encodes bg.pclwz")
        _check_signed(off, 16, "bg.lbz off")
        return ((0x3C << 26) | (rd << 21) | (ra << 16) | (off & 0xFFFF)).to_bytes(4, "big")

    if mnem in ("bg.sb", "bg.sbz"):
        if len(args) != 2:
            raise ValueError(f"{mnem} requires off(rA), rB")
        off, ra = _parse_mem(args[0])
        rb = _parse_reg(args[1])
        _check_signed(off, 16, f"{mnem} off")
        return ((0x3E << 26) | (rb << 21) | (ra << 16) | (off & 0xFFFF)).to_bytes(4, "big")

    if mnem == "bg.sh":
        if len(args) != 2:
            raise ValueError("bg.sh requires off(rA), rB")
        off, ra = _parse_mem(args[0])
        rb = _parse_reg(args[1])
        if off % 2 != 0:
            raise ValueError(f"bg.sh offset must be 2-byte aligned: {off:#x}")
        _check_signed(off >> 1, 15, "bg.sh off>>1")
        word = (0x3B << 26) | (rb << 21) | (ra << 16) | (((off >> 1) & 0x7FFF) << 1) | 1
        return word.to_bytes(4, "big")

    if mnem == "bg.sw":
        if len(args) != 2:
            raise ValueError("bg.sw requires off(rA), rB")
        off, ra = _parse_mem(args[0])
        rb = _parse_reg(args[1])
        if off % 4 != 0:
            raise ValueError(f"bg.sw offset must be 4-byte aligned: {off:#x}")
        _check_signed(off >> 2, 14, "bg.sw off>>2")
        word = (0x3B << 26) | (rb << 21) | (ra << 16) | (((off >> 2) & 0x3FFF) << 2) | 0
        return word.to_bytes(4, "big")

    if mnem in ("bn.bf", "bn.bnf"):
        if len(args) != 1:
            raise ValueError(f"{mnem} requires target address")
        target = _parse_int(args[0])
        delta = target - pc
        _check_signed(delta, 16, f"{mnem} delta")
        subop = 1 if mnem == "bn.bf" else 3
        word = (0x08 << 18) | ((delta & 0xFFFF) << 2) | subop
        return word.to_bytes(3, "big")

    if mnem in ("bn.jal", "bn.j"):
        if len(args) != 1:
            raise ValueError(f"{mnem} requires target address")
        target = _parse_int(args[0])
        delta = target - pc
        _check_signed(delta, 18, f"{mnem} delta")
        opcode = 0x0A if mnem == "bn.jal" else 0x0B
        word = (opcode << 18) | (delta & 0x3FFFF)
        return word.to_bytes(3, "big")

    if mnem in ("bg.jal", "bg.j"):
        if len(args) != 1:
            raise ValueError(f"{mnem} requires target address")
        target = _parse_int(args[0])
        delta = target - pc
        _check_signed(delta, 25, f"{mnem} delta")
        bit0 = 0 if mnem == "bg.jal" else 1
        word = (0x39 << 26) | ((delta & 0x1FFFFFF) << 1) | bit0
        return word.to_bytes(4, "big")

    cmp_branch_subops = {
        "bg.blesi": 0b000,
        "bg.bleui": 0b001,
        "bg.beqi":  0b010,
        "bg.bgtsi": 0b100,
        "bg.bgtui": 0b101,
        "bg.bnei":  0b110,
    }
    if mnem in cmp_branch_subops:
        if len(args) != 3:
            raise ValueError(f"{mnem} requires rA, imm5, target")
        ra = _parse_reg(args[0])
        imm = _parse_int(args[1])
        target = _parse_int(args[2])
        # ISA operand I is signed even for comparisons of unsigned values.
        subop = cmp_branch_subops[mnem]
        _check_signed(imm, 5, f"{mnem} simm5")
        delta = target - pc
        _check_signed(delta, 13, f"{mnem} delta")
        word = (0x34 << 26) | (ra << 21) | ((imm & 0x1F) << 16) | ((delta & 0x1FFF) << 3) | subop
        return word.to_bytes(4, "big")

    raise ValueError(f"Unsupported AEON R2 mnemonic: {mnem!r}")


def disassemble_check(pc: int, raw: bytes) -> List[Tuple[int, int, str]]:
    """
    Disassemble `raw` at `pc` using the bundled AEON R2 disassembler (`aeondis.py`)
    to round-trip verify every encoded instruction.
    """
    import aeondis

    out: List[Tuple[int, int, str]] = []
    total = 0
    for item in aeondis.disasm(raw, pc, pc + len(raw), base=pc):
        addr, insn_bytes, info = item[0], item[1], item[2]
        length = len(insn_bytes) if isinstance(insn_bytes, (bytes, bytearray)) else int(insn_bytes)
        if isinstance(info, dict):
            if not info.get("name") or info.get("len") != length:
                raise ValueError(f"Invalid or truncated instruction at 0x{addr:X}")
            text = f"{info.get('name', '?')} {info.get('ops', '')}".strip()
        else:
            text = str(info)
        if not length or text.startswith((".byte", "???", "db ")):
            raise RuntimeError(f"Round-trip decode failed at 0x{addr:06X}: {text}")
        out.append((addr, length, text))
        total += length
    if total != len(raw):
        raise RuntimeError(f"Round-trip length mismatch: decoded {total} != {len(raw)} bytes")
    return out


def _canonical(instruction: str):
    """Normalize source aliases and vendor disassembler spelling for verification."""
    parts = instruction.split("#")[0].strip().lower().split(None, 1)
    op = {"bg.sbz": "bg.sb", "nop": "bt.nop"}.get(parts[0], parts[0])
    if op == "ret":
        return ("bt.jr", ["r9"])
    args = []
    for token in parts[1].split(",") if len(parts) > 1 else []:
        token = token.strip()
        if "(" in token:
            args.append(_parse_mem(token))
        elif token.startswith("r"):
            args.append(f"r{_parse_reg(token)}")
        else:
            args.append(_parse_int(token))
    if op == "bt.addi" and len(args) == 2:
        args.insert(0, args[0])
    if op == "bt.nop" and not args:
        args = [0]
    return op, args


def assemble(pc: int, instructions: List[str], pad_to: Optional[int] = None, verify: bool = True) -> bytes:
    """
    Assemble a sequence of AEON R2 instructions starting at `pc`.
    If `pad_to` is specified, pads remaining even bytes with `bt.nop` (`80 01`).
    If `verify` is True, round-trip disassembles and asserts exact length & decodability.
    """
    buf = bytearray()
    cur_pc = pc
    for line in instructions:
        for sub in line.split(";"):
            sub = sub.strip()
            if not sub:
                continue
            enc = assemble_one(cur_pc, sub)
            if verify and enc:
                [(_, _, decoded)] = disassemble_check(cur_pc, enc)
                if _canonical(sub) != _canonical(decoded):
                    raise ValueError(f"At 0x{cur_pc:x} decoded as {decoded}, expected {sub}")
            buf.extend(enc)
            cur_pc += len(enc)

    if pad_to is not None:
        if len(buf) > pad_to:
            raise ValueError(f"Assembled {len(buf)} bytes exceeds pad_to={pad_to}")
        rem = pad_to - len(buf)
        if rem % 2 != 0:
            raise ValueError(f"Cannot pad odd remainder ({rem} bytes) with 2-byte bt.nop")
        for _ in range(rem // 2):
            buf.extend(b"\x80\x01")

    raw = bytes(buf)
    if verify and raw:
        disassemble_check(pc, raw)
    return raw


def _self_test():
    """Verify against known 27UD-10 instruction encodings."""
    cases = [
        (0x38190F, ["bt.nop; bt.nop"], "80018001"),
        (0x38190F, ["bg.jal 0x3851FE"], "e40071de"),
        (0x2956CE, ["bg.jal 0x29D4BC"], "e400fbdc"),
        (0x29D4BC, ["bt.movi r3, 1", "ret"], "98618529"),
        (0x38523D, ["bg.j 0x341E4A"], "e7f7981b"),
        (0x38520A, ["bn.bf 0x385241"], "2000dd"),
        (0x385234, ["bt.addi r3, -1"], "9c7f"),
        (0x2956CE, ["bg.bleui r3, 3, 0x2953DB"], "d063e869"),
        (0x3851FE, ["bg.movhi r4, 0x48", "bg.lhz r3, 0x418a(r4)"], "c0800901e864418b"),
        (0x38EE7A, ["bg.movhi r7, 0x49", "bg.lhz r7, -0x5240(r7)"], "c0e00921e8e7adc1"),
        (0x200100, ["bt.mov r3, r4", "bn.addi r1, r1, -16", "bg.addi r3, r3, 0x1234"], "88641c21f0fc631234"),
        (0x200100, ["bg.lbz r5, 0x9d(r3)", "bg.sb 0x10(r4), r5", "bg.lwz r6, 0x14(r1)", "bg.sw 0x18(r1), r6"], "f0a3009df8a40010ecc10016ecc10018"),
    ]
    for pc, insns, expected_hex in cases:
        got = assemble(pc, insns, verify=True)
        if got.hex() != expected_hex:
            raise ValueError(f"0x{pc:06X} {insns}: got {got.hex()} != {expected_hex}")
        dis = disassemble_check(pc, got)
        print(f"  [PASS] 0x{pc:06X} {insns!r:34s} -> {got.hex():10s} | {[t for _, _, t in dis]}")
    print("ALL AEON R2 MINI-ASSEMBLER SELF-TESTS PASSED.")


def main():
    parser = argparse.ArgumentParser(description="Generic AEON R2 Mini-Assembler & Verifier")
    parser.add_argument("--pc", type=lambda s: int(s, 0), help="Virtual PC address (e.g. 0x38190F)")
    parser.add_argument("--asm", nargs="+", help="One or more AEON R2 instructions")
    parser.add_argument("--pad-to", type=int, default=None, help="Pad output to N bytes with bt.nop")
    parser.add_argument("--self-test", action="store_true", help="Run built-in verification tests")
    args = parser.parse_args()

    if args.self_test:
        _self_test()
        return
    if args.pc is None or not args.asm:
        parser.error("Provide --pc and --asm, or --self-test")
    raw = assemble(args.pc, args.asm, pad_to=args.pad_to, verify=True)
    dis = disassemble_check(args.pc, raw)
    print(f"HEX: {raw.hex()}")
    for a, ln, txt in dis:
        print(f"  0x{a:06X} ({ln}B): {txt}")


if __name__ == "__main__":
    main()
