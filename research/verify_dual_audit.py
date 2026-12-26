#!/usr/bin/env python3
"""
Dual Cross-Verification Audit Runner (Static + Dynamic Emulator)
================================================================
Runs the repository's full dual cross-verification gates directly on the
EXACT `--factory` and `--patched` firmware images passed on the CLI:

  [Stage A - Static Binary, Code-Site, Compression, LUT & White-Point Audit]
    1. Exact Flash SHA-256 & MStar dual CRC32 validation (0x10014 LE, 0x1D0C40 BE)
    2. Equal-length raw DEFLATE integrity & footer check
    3. Exact diff range inventory (uncompressed vs compressed) & affected 4 KiB sectors
    4. Static code-site verification on `--patched`:
         - 0x2956CE..0x2956D1: HDR_InitPanelColorConfig branch calls 0x29D4BC (returns 1)
         - 0x380D3F..0x380D41: HDR Auto panel profile branches to profile 0 (0x380D2E)
         - 0x38190F..0x381912: 40-min timed dimming call replaced with `bt.nop; bt.nop`
    5. Mathematical check of static 1D LUT tables (0x20B5F0/0x20B730/0x20B870 == 0x203177)
       and HDR Auto D65 white point (0x25D156/0x25D15A)

  [Stage B - Dynamic AEON R2 Emulator Cross-Verification ON `--patched` BYTES]
    6. Executes `verify_v9.run_hdr10_1dlut_pipeline(patched_bytes)` with populated
       non-linear factory calibration: asserts W=(0.3127, 0.3290), RGBGain=0,
       lut_valid_flag=1, and all 3x1024 HW LUT entries at 0xC23840 == 16 * x.
    7. Executes `verify_boot.run_loader(patched_bytes)` to verify inflation &
       handoff to 0x200100.
    8. Executes `verify_runtime` dimming & HDR Auto panel profile checks directly
       on `patched_bytes`.

  Use `--self-test-negative` to construct a deliberately broken control image
  (linear LUTs + D65 preserved, but 0x2956CE restored to factory) and prove that
  BOTH Stage A and Stage B reject it.
"""

import argparse
import hashlib
import struct
import sys
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [
    str(REPO_ROOT / "src"),
    str(REPO_ROOT / "src" / "v9"),
    str(REPO_ROOT / "src" / "v10"),
    str(REPO_ROOT / "research"),
    str(REPO_ROOT / "research" / "vendor" / "aeon"),
    str(REPO_ROOT / "archive" / "hdr-auto"),
]

MAIN_START, MAIN_END = 0x40080, 0x1A0C22
DEFLATE_START, DEFLATE_END = 0xCEAF8, 0x1A0C1C
MAIN_CRC, PACKAGE_CRC = 0x10014, 0x1D0C40
FOOTER = bytes.fromhex("b0 59 1f 00 db 6b")
RUNTIME_BASE = 0x200000
COMPRESSED_BASE = 0x28EA78
SECTOR_SIZE = 0x1000
# Independent release pins. Never import these from a regenerated plan.
FACTORY_SHA = "aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc"
V10_SHA = "3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92"
V10_SECTORS = {0x010000, 0x04B000, 0x09D000, 0x0D1000, 0x145000, 0x1D0000}


def check_identity(fac, pat, *, research=False):
    if len(fac) != 0x800000 or len(pat) != 0x800000:
        raise ValueError("Expected two full 8 MiB images")
    if hashlib.sha256(fac).hexdigest() != FACTORY_SHA:
        raise ValueError("Factory SHA-256 differs from the published reference")
    sectors = {a for a in range(0, len(fac), SECTOR_SIZE)
               if fac[a:a + SECTOR_SIZE] != pat[a:a + SECTOR_SIZE]}
    print("Changed sectors:", ", ".join(hex(a) for a in sorted(sectors)))
    if research:
        print("[RESEARCH] Release identity NOT enforced. Extra sectors:",
              [hex(a) for a in sorted(sectors - V10_SECTORS)],
              "Missing:", [hex(a) for a in sorted(V10_SECTORS - sectors)])
        return
    if sectors != V10_SECTORS:
        raise ValueError("Unexpected V10 sector set. Symmetric difference: " +
                         ", ".join(hex(a) for a in sorted(sectors ^ V10_SECTORS)))
    if hashlib.sha256(pat).hexdigest() != V10_SHA:
        raise ValueError("V10 SHA-256 differs from the published image")
    print("[PASS] Exact factory and V10 SHA-256 and changed sectors")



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


def run_static_audit(fac: bytes, pat: bytes, fac_label: str = "factory", pat_label: str = "patched"):
    print("=" * 72)
    print("[STAGE A] STATIC BINARY, CODE-SITE, COMPRESSION, LUT & WHITE-POINT AUDIT")
    print("=" * 72)
    assert len(fac) == 0x800000 and len(pat) == 0x800000, "Expected 8 MiB images"

    for label, img in ((fac_label, fac), (pat_label, pat)):
        print(f"{label} SHA-256 {hashlib.sha256(img).hexdigest()}")

    # 1. Dual CRC32 verification
    for label, img in (("Factory", fac), ("Patched", pat)):
        main_stored = struct.unpack_from("<I", img, MAIN_CRC)[0]
        pkg_stored = struct.unpack_from(">I", img, PACKAGE_CRC)[0]
        main_calc = mstar_crc32(img[MAIN_START:MAIN_END])
        pkg_calc = mstar_crc32(img[:PACKAGE_CRC])
        assert main_stored == main_calc, f"{label} main CRC32 mismatch"
        assert pkg_stored == pkg_calc, f"{label} package CRC32 mismatch"
    print("  [PASS] Dual MStar CRC32 (0x10014 LE & 0x1D0C40 BE) valid on both images")

    # 3. Inflate & runtime diff inventory
    rt_fac = inflate_runtime(fac)
    rt_pat = inflate_runtime(pat)
    rt_ranges = group_diffs(rt_fac, rt_pat, RUNTIME_BASE)
    print(f"  [PASS] Equal-length DEFLATE inflation OK ({len(rt_pat):,} bytes runtime)")
    print("  Runtime diff windows:")
    for lo, hi, sz in rt_ranges:
        region = "UNCOMP" if lo < COMPRESSED_BASE else "COMPRESSED"
        print(f"    - [{region:10s}] 0x{lo:06X}..0x{hi:06X} ({sz} bytes)")

    # 4. Static code-site verification on `--patched`
    def rt_slice(addr: int, n: int) -> bytes:
        off = addr - RUNTIME_BASE
        return rt_pat[off : off + n]

    # 0x2956CE..0x2956D1: bg.jal 0x29D4BC (e4 00 fb dc) -> FUN_0029d4bc returns 1
    assert rt_slice(0x2956CE, 4) == bytes.fromhex("e4 00 fb dc"), (
        f"HDR Auto color-path branch at 0x2956CE mismatch: got {rt_slice(0x2956CE, 4).hex()} (expected e400fbdc)"
    )
    assert rt_slice(0x380D3F, 3) == bytes.fromhex("20 c3 bc"), (
        f"HDR Auto panel profile branch at 0x380D3F mismatch: got {rt_slice(0x380D3F, 3).hex()} (expected 20c3bc)"
    )
    assert rt_slice(0x38190F, 4) == bytes.fromhex("80 01 80 01"), (
        f"40-min dimming NOP at 0x38190F mismatch: got {rt_slice(0x38190F, 4).hex()} (expected 80018001)"
    )
    print("  [PASS] Patched AEON code sites verified (0x2956CE, 0x380D3F, 0x38190F)")

    # 5. Verify 3x 320-byte static 1D LUTs == factory strictly linear 0x203177
    ref_linear = rt_fac[0x203177 - RUNTIME_BASE : 0x203177 - RUNTIME_BASE + 320]
    for ch, addr in (("R", 0x20B5F0), ("G", 0x20B730), ("B", 0x20B870)):
        tbl = rt_pat[addr - RUNTIME_BASE : addr - RUNTIME_BASE + 320]
        assert tbl == ref_linear, f"Channel {ch} @ 0x{addr:06X} does not match strictly linear 0x203177!"
    print("  [PASS] Static 1D LUTs (0x20B5F0/0x20B730/0x20B870) == 100% strictly linear 0x203177")

    # 6. Verify D65 white point @ 0x25D156 (Wx) & 0x25D15A (Wy)
    wx, wy = struct.unpack_from("<ff", rt_pat, 0x25D156 - RUNTIME_BASE)
    assert abs(wx - 0.3127) < 1e-4 and abs(wy - 0.3290) < 1e-4, f"Unexpected white point ({wx}, {wy})"
    print(f"  [PASS] HDR Auto white point @ 0x25D156 = ({wx:.4f}, {wy:.4f}) [D65]")


def run_dynamic_emulator_audit(fac: bytes, pat: bytes, native_boot: bool = False):
    print("\n" + "=" * 72)
    print("[STAGE B] DYNAMIC AEON R2 EMULATOR CROSS-VERIFICATION (DIRECT ON --patched)")
    print("=" * 72)

    import verify_v9
    import verify_boot
    import verify_runtime
    import verify_dimming_auto

    # 1. End-to-end HDR10 1D LUT + D65 + RGB Gain check directly on `pat` bytes
    linear = [16 * x for x in range(1024)]
    res = verify_v9.run_hdr10_1dlut_pipeline(pat)
    assert abs(res["wx"] - 0.3127) < 1e-4 and abs(res["wy"] - 0.3290) < 1e-4, (
        f"Simulated HDR Auto white point mismatch: W=({res['wx']:.4f}, {res['wy']:.4f})"
    )
    assert res["rgb_gain_flag"] == 0, f"Simulated factory RGB Gain was enabled ({res['rgb_gain_flag']})"
    assert res["lut_valid_flag"] == 1, f"Simulated 1D LUT valid flag != 1 ({res['lut_valid_flag']})"
    for ch in (0, 1, 2):
        got = res["lut"][ch]
        bad = sum(1 for i, v in enumerate(got) if v != linear[i])
        assert len(got) == 1024 and bad == 0, f"Simulated ch{ch} has {bad}/1024 non-linear entries!"
    print(
        f"  [PASS] AEON HDR10 HDR Auto: W=({res['wx']:.4f}, {res['wy']:.4f}), "
        f"RGBGain=0, 3x1024 HW LUT @ 0xC23840 strictly 16*x"
    )

    # 2. Bootloader inflation & handoff check directly on `pat` bytes
    boot = verify_boot.run_loader(pat, native=native_boot, entry=0x257B)
    assert boot["full_runtime_verified"] and boot["handoff"] == "0x200100" and boot["inflate_return"] == 0, boot
    print(f"  [PASS] AEON Bootloader check ({boot['bytes_inflated']:,} bytes, handoff {boot['handoff']}, native={native_boot})")

    # 3. Panel profile selector (0x001E) check directly on `pat` bytes
    profs = verify_dimming_auto.panel_profiles(pat)
    assert profs == [0, 0, 0, 0, 1], f"Unexpected 0x001E profiles [Auto,Photo,Movie,Game,TB400]: {profs}"
    print(f"  [PASS] AEON 0x001E panel profiles [Auto,Photo,Movie,Game,TB400] = {profs}")

    # 4. 40-min dimming timer check directly on `(fac, pat)` bytes
    verify_runtime.verify_callbacks(fac, pat)
    print("  [PASS] AEON 45:01 dimming simulation: 0 writes to 0x005E (held at 1023)")


def run_negative_control_self_test(fac: bytes, pat: bytes):
    """
    Construct a deliberately broken control image (keeps V10's 3 linear tables + D65,
    but restores 0x2956CE back to factory branch e4 1e 8d 14) and prove that BOTH
    Stage A and Stage B reject it!
    """
    print("\n" + "=" * 72)
    print("[SELF-TEST] NEGATIVE CONTROL (RESTORE 0x2956CE TO FACTORY)")
    print("=" * 72)
    broken = bytearray(pat)
    # Restore the compressed sector 0x0D1000..0x0D2000 (which holds 0x2956CE) from factory!
    broken[0x0D1000:0x0D2000] = fac[0x0D1000:0x0D2000]
    struct.pack_into("<I", broken, MAIN_CRC, mstar_crc32(broken[MAIN_START:MAIN_END]))
    struct.pack_into(">I", broken, PACKAGE_CRC, mstar_crc32(broken[:PACKAGE_CRC]))
    broken_bytes = bytes(broken)

    # Verify Stage A rejects it
    stage_a_caught = False
    try:
        run_static_audit(fac, broken_bytes, "factory", "broken-control")
    except AssertionError as e:
        stage_a_caught = True
        print(f"  [PASS] Stage A correctly REJECTED broken control: {e}")
    assert stage_a_caught, "Stage A failed to catch broken control image!"

    # Verify Stage B ALSO independently rejects it
    stage_b_caught = False
    try:
        run_dynamic_emulator_audit(fac, broken_bytes, native_boot=False)
    except AssertionError as e:
        stage_b_caught = True
        print(f"  [PASS] Stage B correctly REJECTED broken control: {e}")
    assert stage_b_caught, "Stage B failed to catch broken control image!"


def main():
    parser = argparse.ArgumentParser(description="Run static + dynamic dual cross-verification audit.")
    parser.add_argument("--factory", type=Path, default=REPO_ROOT / "research/reference/original-8m.bin")
    parser.add_argument("--patched", type=Path, help="V10 file. By default use generated V10, or rebuild in memory if absent")
    parser.add_argument("--static-only", action="store_true", help="Skip dynamic AEON emulator checks")
    parser.add_argument("--native-boot", action="store_true", help="Run native AEON bootloader inflater (slower)")
    parser.add_argument("--self-test-negative", action="store_true", help="Also run broken-control negative test")
    parser.add_argument("--research", action="store_true",
                        help="Check V10 behavior on an experimental candidate without release identity")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run with Python assertions enabled.")
    if args.static_only and (args.native_boot or args.self_test_negative):
        parser.error("--static-only cannot run boot or emulator negative controls")
    if args.research and not args.patched:
        parser.error("--research requires an explicit --patched image")

    fac = args.factory.read_bytes()
    path = args.patched or REPO_ROOT / "src/v10/firmware-v10.bin"
    if args.patched is None and not path.exists():
        import build_v10
        print("No generated V10 image. Rebuilding from the bundled reference in memory.")
        pat = build_v10.build_v10()
        label = "rebuilt V10"
    else:
        pat = path.read_bytes()
        label = path.name
    try:
        check_identity(fac, pat, research=args.research)
    except ValueError as error:
        parser.error(str(error))

    run_static_audit(fac, pat, args.factory.name, label)
    if not args.static_only:
        run_dynamic_emulator_audit(fac, pat, native_boot=args.native_boot)
    if args.self_test_negative:
        run_negative_control_self_test(fac, pat)

    print("\n" + "=" * 72)
    scope = "RESEARCH ONLY" if args.research else "V10 RELEASE"
    stages = "STATIC ONLY (emulator skipped)" if args.static_only else (
        "STATIC + EMULATOR (native boot)" if args.native_boot else "STATIC + EMULATOR (host inflation)")
    print(f"{scope} PASSED: {stages}")
    print("=" * 72)


if __name__ == "__main__":
    main()
