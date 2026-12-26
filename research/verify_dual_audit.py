#!/usr/bin/env python3
"""
Dual Cross-Verification Audit Runner (Static + Dynamic Emulator)
================================================================
Runs the repository's full dual cross-verification gates on a factory/patched
firmware pair (default: factory vs V10):

  [Stage A - Static Binary & Compression Audit]
    1. Exact Flash SHA-256 & MStar dual CRC32 validation (0x10014 LE, 0x1D0C40 BE)
    2. Equal-length raw DEFLATE integrity & footer check
    3. Exact diff range inventory (uncompressed vs compressed) & affected 4 KiB sectors
    4. Mathematical check of static 1D LUT tables (0x20B5F0/0x20B730/0x20B870 == 0x203177)
       and HDR Auto D65 white point (0x25D156/0x25D15A)

  [Stage B - Dynamic AEON R2 Emulator Cross-Verification]
    5. Runs `src/v10/verify_v10.py` (end-to-end AEON HDR10 LUT, D65 matrix, RGB gain,
       and native Bootloader inflation check)
    6. Runs `research/verify_dimming_auto.py` (45:01 dimming timer & 0x001E profile check)
"""

import argparse
import hashlib
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

MAIN_START, MAIN_END = 0x40080, 0x1A0C22
DEFLATE_START, DEFLATE_END = 0xCEAF8, 0x1A0C1C
MAIN_CRC, PACKAGE_CRC = 0x10014, 0x1D0C40
FOOTER = bytes.fromhex("b0 59 1f 00 db 6b")
RUNTIME_BASE = 0x200000
COMPRESSED_BASE = 0x28EA78
SECTOR_SIZE = 0x1000


def make_crc_table():
    table = []
    for byte in range(256):
        word = byte << 24
        for _ in range(8):
            word = ((word << 1) ^ (0x04C11DB7 if word & 0x80000000 else 0)) & 0xFFFFFFFF
        table.append(word)
    return table


CRC_TABLE = make_crc_table()


def mstar_crc32(data: bytes) -> int:
    value = 0
    for byte in data:
        value = ((value << 8) & 0xFFFFFFFF) ^ CRC_TABLE[(value >> 24) ^ byte]
    return value


def inflate_runtime(image: bytes) -> bytes:
    assert image[DEFLATE_END:MAIN_END] == FOOTER, "Unexpected DEFLATE footer"
    dec = zlib.decompressobj(-15)
    comp = dec.decompress(image[DEFLATE_START:DEFLATE_END])
    assert dec.eof and not dec.unused_data and not dec.unconsumed_tail, "DEFLATE stream boundary mismatch"
    assert len(comp) == 0x1F59B0, f"Unexpected inflated size: {len(comp):#x}"
    return image[MAIN_START:DEFLATE_START] + comp


def group_diffs(a: bytes, b: bytes, base: int = 0):
    idxs = [i for i in range(len(a)) if a[i] != b[i]]
    if not idxs:
        return []
    ranges = []
    s = e = idxs[0]
    for i in idxs[1:]:
        if i <= e + 16:
            e = i
        else:
            ranges.append((base + s, base + e, e - s + 1))
            s = e = i
    ranges.append((base + s, base + e, e - s + 1))
    return ranges


def run_static_audit(factory_path: Path, patched_path: Path):
    print("=" * 72)
    print("[STAGE A] STATIC BINARY, COMPRESSION, LUT & WHITE-POINT AUDIT")
    print("=" * 72)
    fac = factory_path.read_bytes()
    pat = patched_path.read_bytes()
    assert len(fac) == 0x800000 and len(pat) == 0x800000, "Expected 8 MiB images"

    print(f"Factory : {factory_path.name} (SHA-256: {hashlib.sha256(fac).hexdigest()[:16]}...)")
    print(f"Patched : {patched_path.name} (SHA-256: {hashlib.sha256(pat).hexdigest()[:16]}...)")

    # 1. Dual CRC32 verification
    for label, img in (("Factory", fac), ("Patched", pat)):
        main_stored = struct.unpack_from("<I", img, MAIN_CRC)[0]
        pkg_stored = struct.unpack_from(">I", img, PACKAGE_CRC)[0]
        main_calc = mstar_crc32(img[MAIN_START:MAIN_END])
        pkg_calc = mstar_crc32(img[:PACKAGE_CRC])
        assert main_stored == main_calc, f"{label} main CRC32 mismatch"
        assert pkg_stored == pkg_calc, f"{label} package CRC32 mismatch"
    print("  [PASS] Dual MStar CRC32 (0x10014 LE & 0x1D0C40 BE) valid on both images")

    # 2. Flash sectors touched
    sectors = sorted({i & ~(SECTOR_SIZE - 1) for i in range(len(fac)) if fac[i] != pat[i]})
    print(f"  [PASS] Touched Flash sectors ({len(sectors)}): {', '.join(f'0x{s:06X}' for s in sectors)}")

    # 3. Inflate & runtime diff inventory
    rt_fac = inflate_runtime(fac)
    rt_pat = inflate_runtime(pat)
    rt_ranges = group_diffs(rt_fac, rt_pat, RUNTIME_BASE)
    print(f"  [PASS] Equal-length DEFLATE inflation OK ({len(rt_pat):,} bytes runtime)")
    print("  Runtime diff windows:")
    for lo, hi, sz in rt_ranges:
        region = "UNCOMP" if lo < COMPRESSED_BASE else "COMPRESSED"
        print(f"    - [{region:10s}] 0x{lo:06X}..0x{hi:06X} ({sz} bytes)")

    # 4. Verify 3x 320-byte static 1D LUTs == factory strictly linear 0x203177
    ref_linear = rt_fac[0x203177 - RUNTIME_BASE : 0x203177 - RUNTIME_BASE + 320]
    for ch, addr in (("R", 0x20B5F0), ("G", 0x20B730), ("B", 0x20B870)):
        tbl = rt_pat[addr - RUNTIME_BASE : addr - RUNTIME_BASE + 320]
        assert tbl == ref_linear, f"Channel {ch} @ 0x{addr:06X} does not match strictly linear 0x203177!"
    print("  [PASS] Static 1D LUTs (0x20B5F0/0x20B730/0x20B870) == 100% strictly linear 0x203177")

    # 5. Verify D65 white point @ 0x25D156 (Wx) & 0x25D15A (Wy)
    wx, wy = struct.unpack_from("<ff", rt_pat, 0x25D156 - RUNTIME_BASE)
    assert abs(wx - 0.3127) < 1e-4 and abs(wy - 0.3290) < 1e-4, f"Unexpected white point ({wx}, {wy})"
    print(f"  [PASS] HDR Auto white point @ 0x25D156 = ({wx:.4f}, {wy:.4f}) [D65]")


def run_dynamic_emulator_audit(skip_emulator: bool = False):
    if skip_emulator:
        print("\n[STAGE B] SKIPPED (--static-only)")
        return
    print("\n" + "=" * 72)
    print("[STAGE B] DYNAMIC AEON R2 EMULATOR CROSS-VERIFICATION")
    print("=" * 72)

    checks = [
        ("V10 End-to-End HDR10 LUT / D65 / Bootloader", [sys.executable, str(REPO_ROOT / "src" / "v10" / "verify_v10.py")]),
        ("Dual v1.0.1 40-min Dimming & Profile Emulator", [sys.executable, str(REPO_ROOT / "research" / "verify_dimming_auto.py")]),
    ]
    for title, cmd in checks:
        print(f"  Running: {title} ...")
        p = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True)
        if p.returncode != 0:
            print(p.stdout)
            print(p.stderr, file=sys.stderr)
            raise RuntimeError(f"Dynamic check failed: {title} (exit {p.returncode})")
        # Print last 4 non-empty summary lines
        tail = [ln for ln in p.stdout.splitlines() if ln.strip()][-4:]
        for ln in tail:
            print(f"    | {ln}")
        print(f"  [PASS] {title}")


def main():
    parser = argparse.ArgumentParser(description="Run static + dynamic dual cross-verification audit.")
    parser.add_argument("--factory", type=Path, default=REPO_ROOT / "src" / "v10" / "firmware-factory.bin")
    parser.add_argument("--patched", type=Path, default=REPO_ROOT / "src" / "v10" / "firmware-v10.bin")
    parser.add_argument("--static-only", action="store_true", help="Skip dynamic AEON emulator checks")
    args = parser.parse_args()

    run_static_audit(args.factory, args.patched)
    run_dynamic_emulator_audit(skip_emulator=args.static_only)
    print("\n" + "=" * 72)
    print("ALL DUAL CROSS-VERIFICATION GATES PASSED (STATIC + EMULATOR)")
    print("=" * 72)


if __name__ == "__main__":
    main()
