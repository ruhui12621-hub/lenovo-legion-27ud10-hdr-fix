#!/usr/bin/env python3
"""
Generic Differential AEON R2 Simulator (`diff_emu.py`)
======================================================
Runs a base firmware image and a candidate firmware image side-by-side through
the AEON R2 emulator (`research/vendor/aeon/aeonemu.py`) across a sweep of
input states (e.g. picture modes 0..5 or 0..255), comparing:
  - return register `r3`
  - watched RAM addresses
  - watched function-call / hook hits (with captured arguments `r3..r5`)

Designed to catch unintended side effects across modes (such as TB400 changing
when only HDR Auto was intended to change) on ANY AEON R2 firmware.
"""

import argparse
import json
import struct
import sys
import zlib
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


def load_runtime_auto(path: Path, runtime_base: int = 0x200000) -> bytes:
    """Load either an 8 MiB MStar SPI Flash dump (auto-inflated) or a raw runtime .bin."""
    raw = path.read_bytes()
    if len(raw) == 0x800000:
        layout = engine.detect_layout(raw, runtime_base=runtime_base, main_crc_offset=None, package_crc_offset=None)
        return engine.inflate_runtime(raw, layout)
    return raw


def _parse_sweep(spec: str) -> Tuple[str, int, List[int]]:
    """
    Parse sweep expression:
      - `r3=0..5` or `r3=0,1,2,4`
      - `mem1:0x48009d=0..5` (1-byte RAM sweep)
    """
    lhs, rhs = spec.split("=", 1)
    lhs = lhs.strip().lower()
    if ".." in rhs:
        lo_s, hi_s = rhs.split("..", 1)
        vals = list(range(int(lo_s, 0), int(hi_s, 0) + 1))
    else:
        vals = [int(x.strip(), 0) for x in rhs.split(",") if x.strip()]
    if lhs.startswith("r"):
        return ("reg", int(lhs[1:]), vals)
    if lhs.startswith("mem1:"):
        return ("mem1", int(lhs.split(":", 1)[1], 0), vals)
    raise ValueError(f"Invalid sweep spec: {spec!r} (use r3=0..5 or mem1:0xADDR=0..5)")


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
) -> dict:
    cpu = aeonemu.CPU(runtime, base=runtime_base, size=0x400000)
    for addr, blob in init_mem.items():
        for k, b in enumerate(blob):
            cpu.sb(addr + k, b)

    hits: List[Tuple[str, int, int, int]] = []
    watch_set = set(watch_calls)
    hooks = {}

    for addr, ret_val in stub_calls.items():
        def _make_stub(a=addr, rv=ret_val):
            def _fn(c):
                if a in watch_set:
                    hits.append((f"0x{a:06X}", c.r[3] & 0xFFFFFFFF, c.r[4] & 0xFFFFFFFF, c.r[5] & 0xFFFFFFFF))
                if rv is not None:
                    c.r[3] = rv & 0xFFFFFFFF
                c.pc = c.r[9]
            return _fn
        hooks[addr] = _make_stub()

    for addr in watch_calls:
        if addr not in hooks:
            def _make_watch(a=addr):
                def _fn(c):
                    hits.append((f"0x{a:06X}", c.r[3] & 0xFFFFFFFF, c.r[4] & 0xFFFFFFFF, c.r[5] & 0xFFFFFFFF))
                return _fn
            hooks[addr] = _make_watch()

    for r, v in init_regs.items():
        cpu.r[r] = v & 0xFFFFFFFF
    cpu.r[1] = 0x58F000  # stack pointer
    cpu.r[9] = 0xDEAD0000
    cpu.pc = entry

    steps = 0
    while cpu.pc != 0xDEAD0000 and steps < step_limit:
        h = hooks.get(cpu.pc)
        if h is not None:
            prev_pc = cpu.pc
            h(cpu)
            if cpu.pc != prev_pc:
                steps += 1
                continue
        cpu.step()
        steps += 1

    watched = {}
    for addr, sz in watch_mem:
        val = int.from_bytes(bytes(cpu.lb(addr + k) for k in range(sz)), "little")
        watched[f"0x{addr:06X}"] = val

    return {
        "r3": cpu.r[3] & 0xFFFFFFFF,
        "steps": steps,
        "returned": cpu.pc == 0xDEAD0000,
        "mem": watched,
        "hits": hits,
    }


def main():
    parser = argparse.ArgumentParser(description="Generic Differential AEON R2 Simulator")
    parser.add_argument("--base", required=True, type=Path, help="Original 8 MiB Flash or runtime .bin")
    parser.add_argument("--candidate", required=True, type=Path, help="Patched 8 MiB Flash or runtime .bin")
    parser.add_argument("--entry", required=True, type=lambda s: int(s, 0), help="Function entry address (e.g. 0x380CF6)")
    parser.add_argument("--runtime-base", default=0x200000, type=lambda s: int(s, 0))
    parser.add_argument("--sweep", required=True, help="Input sweep: e.g. `r3=0..5` or `mem1:0x48009d=0..5`")
    parser.add_argument("--init-reg", action="append", default=[], help="Initial reg `rN=val` (repeatable)")
    parser.add_argument("--init-mem", action="append", default=[], help="Initial mem `0xADDR=hexbytes` (repeatable)")
    parser.add_argument("--watch-mem", action="append", default=[], help="Watch mem `0xADDR:size` (repeatable)")
    parser.add_argument("--watch-call", action="append", default=[], help="Watch call address `0xADDR` (repeatable)")
    parser.add_argument("--stub-call", action="append", default=[], help="Stub call `0xADDR=ret_val` (repeatable)")
    parser.add_argument("--limit", type=int, default=50000, help="Max steps per case")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional JSON report path")
    args = parser.parse_args()

    rt_base = load_runtime_auto(args.base, args.runtime_base)
    rt_cand = load_runtime_auto(args.candidate, args.runtime_base)

    sweep_kind, sweep_target, sweep_vals = _parse_sweep(args.sweep)
    base_regs: Dict[int, int] = {}
    for item in args.init_reg:
        k, v = item.split("=", 1)
        base_regs[int(k.strip().lower().lstrip("r"))] = int(v, 0)
    base_mem: Dict[int, bytes] = {}
    for item in args.init_mem:
        k, v = item.split("=", 1)
        base_mem[int(k, 0)] = bytes.fromhex(v.replace(" ", ""))
    watch_mem = []
    for item in args.watch_mem:
        a, sz = item.split(":", 1)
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
    diff_count = 0
    for val in sweep_vals:
        regs = dict(base_regs)
        mem = dict(base_mem)
        if sweep_kind == "reg":
            regs[sweep_target] = val
        else:
            mem[sweep_target] = bytes([val & 0xFF])

        r_base = _run_one(rt_base, args.runtime_base, args.entry, regs, mem, watch_mem, watch_calls, stub_calls, args.limit)
        r_cand = _run_one(rt_cand, args.runtime_base, args.entry, regs, mem, watch_mem, watch_calls, stub_calls, args.limit)
        same = (r_base["r3"] == r_cand["r3"] and r_base["mem"] == r_cand["mem"] and r_base["hits"] == r_cand["hits"])
        if not same:
            diff_count += 1
        detail = ""
        if not same:
            parts = []
            if r_base["hits"] != r_cand["hits"]:
                parts.append(f"hits: {r_base['hits']} -> {r_cand['hits']}")
            if r_base["mem"] != r_cand["mem"]:
                parts.append(f"mem: {r_base['mem']} -> {r_cand['mem']}")
            detail = "; ".join(parts)
        elif r_cand["hits"]:
            detail = f"hits={r_cand['hits']}"
        print(f"{val:8d} | 0x{r_base['r3']:08X} | 0x{r_cand['r3']:08X} | {'SAME' if same else 'DIFF':>7s} | {detail}")
        report.append({"input": val, "same": same, "base": r_base, "candidate": r_cand})

    print("-" * 78)
    print(f"[DiffEmu] Summary: {diff_count}/{len(sweep_vals)} case(s) differed between base and candidate.")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"[DiffEmu] Saved JSON report to {args.json_out}")


if __name__ == "__main__":
    main()
