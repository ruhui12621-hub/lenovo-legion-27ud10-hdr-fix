"""Build firmware-v9 from dual-v1.0.1.

V9 keeps dual-v1.0.1's anti-dimming (0x38190F) and HDR Auto brighter profile 0
(0x380D3F), plus the HDR Auto -> 0x2953DB colour-path retarget (0x2956CE), and:
  * replaces the three static compressed 1D LUTs loaded by 0x2952B4
    (0x20B5F0, 0x20B730, 0x20B870) with the factory strictly-linear table from
    0x203177 (320 bytes each), so ordinary HDR10 HDR Auto writes
    R[x] = G[x] = B[x] = 16 * x across all 1,024 entries to 0xC23840;
  * leaves HDR Auto's white-point descriptor 0x25D138 at factory bytes
    (0.3150, 0.3350);
  * leaves Dolby Vision / 0x293576 forced-fallback branch (0x2935B9) and
    fallback Gamma descriptors (0x203E04, 0x203E1C) at factory bytes.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "research"), str(ROOT / "archive/hdr-auto")]

import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import build_v6
import build_v7

LINEAR_SRC = 0x203177
STATIC_1D_LUTS = (0x20B5F0, 0x20B730, 0x20B870)
TABLE_SIZE = 0x140
FACTORY_CHECKS = {
    0x2935B9: bytes.fromhex("d4 67 00 ca"),  # Cal_ReadOrFallbackGammaLUT checksum branch (factory)
    0x3ABB60: bytes.fromhex("d0 e0 3b d6"),  # V3 path A (factory)
    0x293174: bytes.fromhex("d4 e3 00 f2"),  # V3 path B (factory)
}


def build_v9(factory=None, out_path=None):
    if factory is None:
        factory = repair.load_reference(ROOT / "research/reference/original-8m.bin")
    base_dual = dual.build_offline(factory)
    repair.require(repair.sha(base_dual) == dual.TARGET_SHA,
                   "Rebuilt dual-v1.0.1 differs from the original release.")
    candidate = bytearray(base_dual)

    offset_of = build_v7.flash_offset
    linear_off = offset_of(LINEAR_SRC)
    linear_blob = factory[linear_off:linear_off + TABLE_SIZE]
    repair.require(len(linear_blob) == TABLE_SIZE, "Short factory linear table at 0x203177.")

    # 1. Replace the three static 1D LUTs loaded by 0x2952B4 with the factory linear table.
    for addr in STATIC_1D_LUTS:
        off = offset_of(addr)
        candidate[off:off + TABLE_SIZE] = linear_blob

    # 2. Retarget 0x2956CE -> 0x29D4BC (return 1) so HDR Auto takes the 0x2953DB path.
    build_v6.retarget_call(candidate)

    result = build_v6.finish(candidate)

    # Verify factory bytes are untouched where requested.
    runtime = repair.inflate(result)
    for addr, expected in FACTORY_CHECKS.items():
        got = runtime[addr - repair.RUNTIME_BASE:addr - repair.RUNTIME_BASE + len(expected)]
        repair.require(got == expected, f"0x{addr:06X} is not factory: {got.hex(' ')}")

    for addr in (0x2032B8, 0x203E04, 0x203E1C, 0x25D138):
        off = offset_of(addr)
        size = 0x26 if addr == 0x25D138 else 12
        repair.require(result[off:off + size] == factory[off:off + size],
                       f"Prefix data at 0x{addr:06X} differs from factory.")

    sectors = tuple(sorted({i // repair.SECTOR * repair.SECTOR
                            for i, (a, b) in enumerate(zip(base_dual, result)) if a != b}))
    print(f"V9 vs dual-v1.0.1 sectors ({len(sectors)}): {[hex(s) for s in sectors]}")

    if out_path is not None:
        out_path.write_bytes(result)
        print(f"V9 SHA-256: {repair.sha(result)}")
    return result


if __name__ == "__main__":
    build_v9(out_path=Path(__file__).resolve().with_name("firmware-v9.bin"))
