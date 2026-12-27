#!/usr/bin/env python3
"""
Generic Differential AEON R2 Simulator (`diff_emu.py`)
======================================================
Runs a base firmware image and a candidate firmware image side-by-side through
the AEON R2 emulator (`research/vendor/aeon/aeonemu.py`) across a sweep of
input states (e.g. picture modes 0..5 or 0..255), comparing:
  - return register `r3` or an explicit stop PC
  - watched RAM addresses
  - watched function-call / hook hits (with captured arguments `r3..r5`)

Designed to catch unintended side effects across modes (such as TB400 changing
when only HDR Auto was intended to change) on supported AEON R2 paths.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
VENDOR_AEON = REPO_ROOT / "research" / "vendor" / "aeon"
for p in (str(HERE), str(VENDOR_AEON)):
    if p not in sys.path:
        sys.path.insert(0, p)

import aeonemu
import mstar_patch_engine as engine


RETURN_PC = 0xDEAD0000


def load_runtime_auto(path: Path, runtime_base: int = 0x200000, image_format="auto", main_start=0x40080) -> bytes:
    raw = path.read_bytes()
    if image_format == "flash" or (image_format == "auto" and len(raw) == 0x800000):
        layout = engine.detect_layout(raw, main_start=main_start, runtime_base=runtime_base,
                                      main_crc_offset=None, package_crc_offset=None)
        return engine.inflate_runtime(raw, layout)
    return raw


def _register(name):
    name = name.strip().lower()
    if not name.startswith("r") or not name[1:].isdigit() or int(name[1:]) not in range(1, 32):
        raise ValueError(f"Invalid writable register {name}")
    if int(name[1:]) == 9:
        raise ValueError("r9 is reserved for the return address")
    return int(name[1:])


def _values(rhs):
    if ".." in rhs:
        lo, hi = (int(v, 0) for v in rhs.split(".."))
        if hi < lo:
            raise ValueError("Empty sweep range")
        return range(lo, hi + 1)
    return [int(x, 0) for x in rhs.split(",")]


def _parse_sweep(spec: str):
    lhs, rhs = spec.lower().split("=", 1)
    lhs = lhs.strip()
    vals = _values(rhs)
    bounds = (vals[0], vals[-1]) if isinstance(vals, range) else (min(vals), max(vals))
    if lhs.startswith("mem1:"):
        if not 0 <= bounds[0] <= bounds[1] <= 255:
            raise ValueError("mem1 values must be 0..255")
        return "mem1", int(lhs.split(":")[1], 0), vals
    if bounds[0] < -(1 << 31) or bounds[1] >= 1 << 32:
        raise ValueError("register values must fit in 32 bits")
    return "reg", _register(lhs), vals


class _TracingCPU(aeonemu.CPU):
    """Record executed indirect calls using the instruction decoded by the emulator."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.observed_calls = []

    def _exec(self, ins, pc, nxt):
        super()._exec(ins, pc, nxt)
        if ins["mnem"] == "b.jalr":
            self.observed_calls.append([f"0x{pc:08X}", f"0x{self.pc:08X}"])


def _run_one(
    runtime: bytes,
    runtime_base: int,
    entry: int,
    init_regs: Dict[int, int],
    init_mem: Dict[int, bytes],
    watch_mem: List[Tuple[int, int]],
    watch_calls: List[int],
    stub_calls: Dict[int, Optional[int]],
    step_limit: int = 50000,
    *, stop_at=(), memory_size=0x400000, use_riu=False,
    setup_entry=None, trace_indirect=False,
) -> dict:
    if not runtime:
        raise ValueError("Empty runtime")
    if len(runtime) > memory_size:
        raise ValueError("Runtime exceeds --memory-size")
    cpu_type = _TracingCPU if trace_indirect else aeonemu.CPU
    cpu = cpu_type(runtime, base=runtime_base, size=memory_size)
    if not use_riu:
        cpu.stubs.clear()
    cpu.r[1] = runtime_base + min(0x38F000, memory_size - 16)
    for r, v in init_regs.items():
        cpu.r[r] = v & 0xFFFFFFFF
    cpu.r[9] = RETURN_PC
    preparing = setup_entry is not None
    if preparing:
        initial_regs = cpu.r.copy()
    cpu.pc = setup_entry if preparing else entry
    hits = []
    watched = {}
    steps = 0
    error = None
    try:
        for addr, blob in init_mem.items():
            for k, b in enumerate(blob):
                cpu.sb(addr + k, b)
        while steps < step_limit:
            if cpu.pc == RETURN_PC and preparing:
                # Preserve initialized memory, start the test with its own arguments.
                cpu.r[:] = initial_regs
                cpu.f = False
                cpu.pc = entry
                preparing = False
            if cpu.pc == RETURN_PC or (not preparing and cpu.pc in stop_at):
                break
            pc = cpu.pc
            if pc in watch_calls:
                hits.append((f"0x{pc:06X}", *cpu.r[3:6]))
            if pc in stub_calls:
                rv = stub_calls[pc]
                if rv is not None:
                    cpu.r[3] = rv & 0xFFFFFFFF
                cpu.pc = cpu.r[9]
            else:
                cpu.step()
            steps += 1
        if preparing:
            error = "step limit during setup"
        elif cpu.pc != RETURN_PC and cpu.pc not in stop_at:
            error = "step limit"
        elif stop_at and cpu.pc == RETURN_PC:
            error = "returned before requested stop"
        for addr, sz in watch_mem:
            watched[f"0x{addr:06X}"] = int.from_bytes(bytes(cpu.lb(addr + k) for k in range(sz)), "little")
    except aeonemu.Stop as exc:
        error = str(exc)

    return {
        "r3": cpu.r[3] & 0xFFFFFFFF,
        "steps": steps,
        "returned": cpu.pc == RETURN_PC,
        "stop_pc": cpu.pc,
        "error": error,
        "mem": watched,
        "hits": hits,
        **({"observed_calls": cpu.observed_calls, "runtime_base": runtime_base,
            "runtime_sha256": hashlib.sha256(runtime).hexdigest()} if trace_indirect else {}),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generic Differential AEON R2 Simulator")
    parser.add_argument("--base", required=True, type=Path, help="Original 8 MiB Flash or runtime .bin")
    parser.add_argument("--candidate", required=True, type=Path, help="Patched 8 MiB Flash or runtime .bin")
    parser.add_argument("--entry", required=True, type=lambda s: int(s, 0), help="Function entry address (e.g. 0x380CF6)")
    parser.add_argument("--setup-entry", type=lambda s: int(s, 0),
                        help="Run once per case before entry, keeping memory and resetting registers")
    parser.add_argument("--trace-indirect", action="store_true",
                        help="Compare and report executed jalr site/target pairs, including setup")
    parser.add_argument("--runtime-base", default=0x200000, type=lambda s: int(s, 0))
    parser.add_argument("--sweep", required=True, help="Input sweep: e.g. `r3=0..5` or `mem1:0x48009d=0..5`")
    parser.add_argument("--init-reg", action="append", default=[], help="Initial reg `rN=val` (repeatable)")
    parser.add_argument("--init-mem", action="append", default=[], help="Initial mem `0xADDR=hexbytes` (repeatable)")
    parser.add_argument("--watch-mem", action="append", default=[], help="Watch mem `0xADDR:size` (repeatable)")
    parser.add_argument("--watch-call", action="append", default=[], help="Watch call address `0xADDR` (repeatable)")
    parser.add_argument("--stub-call", action="append", default=[], help="Stub call `0xADDR=ret_val` (repeatable)")
    parser.add_argument("--limit", type=int, default=50000, help="Max steps per case")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON report path")
    parser.add_argument("--stop-at", type=lambda x: int(x, 0), action="append", default=[],
                        help="Stop before any listed PC and compare destinations instead of return r3")
    parser.add_argument("--expect-diff", help="Exact changed inputs, e.g. 0,4 or 1..3 or none")
    parser.add_argument("--format", choices=["auto", "flash", "runtime"], default="auto")
    parser.add_argument("--main-start", type=lambda x: int(x, 0), default=0x40080)
    parser.add_argument("--memory-size", type=lambda x: int(x, 0), default=0x400000)
    parser.add_argument("--riu-27ud10", action="store_true", help="Enable vendor emulator's model-specific RIU stubs")
    args = parser.parse_args(argv)
    try:
        return compare(args)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


def compare(args):
    if args.limit <= 0 or args.memory_size < 16 or not 0 <= args.runtime_base <= 2**32 - args.memory_size:
        raise ValueError("Invalid step limit or memory layout")
    if not args.runtime_base <= args.entry < args.runtime_base + args.memory_size:
        raise ValueError("Entry outside emulated memory")
    if args.entry == RETURN_PC or args.entry in args.stop_at or RETURN_PC in args.stop_at:
        raise ValueError("Entry, return sentinel and stop PCs must be distinct")
    if args.setup_entry is not None and (args.setup_entry == RETURN_PC or
            not args.runtime_base <= args.setup_entry < args.runtime_base + args.memory_size):
        raise ValueError("Invalid setup entry")
    expected = None
    if args.expect_diff is not None:
        expected = set() if args.expect_diff == "none" else set(_values(args.expect_diff))

    rt_base = load_runtime_auto(args.base, args.runtime_base, args.format, args.main_start)
    rt_cand = load_runtime_auto(args.candidate, args.runtime_base, args.format, args.main_start)

    sweep_kind, sweep_target, sweep_vals = _parse_sweep(args.sweep)
    base_regs: Dict[int, int] = {}
    for item in args.init_reg:
        k, v = item.split("=", 1)
        base_regs[_register(k)] = int(v, 0)
    base_mem: Dict[int, bytes] = {}
    for item in args.init_mem:
        k, v = item.split("=", 1)
        base_mem[int(k, 0)] = bytes.fromhex(v.replace(" ", ""))
    watch_mem = []
    for item in args.watch_mem:
        a, sz = item.split(":", 1)
        if int(sz, 0) <= 0 or any(addr == int(a, 0) for addr, _ in watch_mem):
            raise ValueError("Each watch address must be unique with positive size")
        watch_mem.append((int(a, 0), int(sz, 0)))
    watch_calls = [int(x, 0) for x in args.watch_call]
    stub_calls: Dict[int, Optional[int]] = {}
    for item in args.stub_call:
        k, v = item.split("=", 1)
        stub_calls[int(k, 0)] = int(v, 0) if v.strip() != "" else None

    print(f"[DiffEmu] Entry: 0x{args.entry:06X} | Sweep: {args.sweep} ({len(sweep_vals)} cases)")
    print(f"{'Case':>8s} | {'Base r3':>10s} | {'Cand r3':>10s} | {'Status':>7s} | Details")
    print("-" * 78)

    report = []
    changed, incomplete = set(), 0
    keys = ("stop_pc" if args.stop_at else "r3", "mem", "hits")
    if args.trace_indirect:
        keys += ("observed_calls",)
    options = dict(stop_at=set(args.stop_at), memory_size=args.memory_size, use_riu=args.riu_27ud10,
                   setup_entry=args.setup_entry, trace_indirect=args.trace_indirect)
    for val in sweep_vals:
        regs = dict(base_regs)
        mem = dict(base_mem)
        if sweep_kind == "reg":
            regs[sweep_target] = val
        else:
            # Preserve neighboring bytes if the sweep starts on an initialized block.
            tail = mem.pop(sweep_target, b"")[1:]
            mem[sweep_target] = bytes([val]) + tail

        r_base, r_cand = [
            _run_one(rt, args.runtime_base, args.entry, regs, mem, watch_mem, watch_calls,
                     stub_calls, args.limit, **options) for rt in (rt_base, rt_cand)
        ]
        if r_base["error"] or r_cand["error"]:
            same, status = None, "ERROR"
            incomplete += 1
            detail = f"base={r_base['error']} candidate={r_cand['error']}"
        else:
            differences = [k for k in keys if r_base[k] != r_cand[k]]
            same = not differences
            status = "SAME" if same else "DIFF"
            if not same:
                changed.add(val)
            detail = "; ".join(f"{k}: {r_base[k]} -> {r_cand[k]}" for k in differences if k != "stop_pc")
        if args.stop_at or same is None:
            detail = f"PC {r_base['stop_pc']:#x} -> {r_cand['stop_pc']:#x} {detail}"
        print(f"{val:8d} | 0x{r_base['r3']:08X} | 0x{r_cand['r3']:08X} | {status:>7s} | {detail}")
        report.append({"input": val, "same": same, "base": r_base, "candidate": r_cand})

    print(f"[DiffEmu] {sum(row['same'] is False for row in report)}/{len(report)} differed, {incomplete} incomplete")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"[DiffEmu] Saved JSON report to {args.json_out}")

    if incomplete:
        return 2
    if expected is not None and expected != changed:
        missing, extra = expected - changed, changed - expected
        print(f"[DiffEmu] Missing {len(missing)}: {sorted(missing)[:16]}, "
              f"unexpected {len(extra)}: {sorted(extra)[:16]} (first 16 each)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
