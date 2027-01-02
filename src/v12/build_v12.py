"""Build firmware-v12 from V10.

V12 keeps all of V10's changes (dual-v1.0.1 anti-dimming and profile 0,
0x2956CE -> 0x2953DB static colour path, strictly linear 0x20B5F0/0x20B730/0x20B870
1D LUTs, D65 white-point descriptor at 0x25D156/0x25D15A, and factory Dolby Vision
fallback bytes) and adds one 4-byte code change:

  0x38EE94 inside HDR_ApplyModeColorTable (0x38EE5E):
    Before: d0 e5 02 b2   b.beqi r7,0x5,0x38eeea
    After:  e4 00 00 ad   b.j    0x38eeea

This routes all HDR10 picture modes (Auto, Photo, Movie, Game, TB400, Off) to
0x38EEEA -> 0x3418C1(win, 0), disabling the SC_BK1A 16-segment dark-lift curve
([18, 24, 40, ..., 248]) that previously lifted pure black in modes 0..3.
The non-HDR10 / Dolby Vision branch (0x38EEBE) and SDR Dark Boost (0x385FAC)
remain unchanged.

Release V11 updated only the Windows selector while shipping V10 firmware, so
this firmware image and its selector are both named V12.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [
    str(REPO / "src"),
    str(REPO / "src/v9"),
    str(REPO / "src/v10"),
    str(REPO / "research"),
    str(REPO / "research/vendor/aeon"),
    str(REPO / "archive/hdr-auto"),
    str(REPO / "tools/aeon-patchkit"),
]

import mst9u6_hdr_repair as repair
import build_v6
import build_v10
import aeon_asm
import aeondis
from reencode import rewrite

V10_SHA = "3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92"
V12_SHA = "26ba75c2266f36564858f75c886432a99275a08f48a992e030dae992d6b39c77"
PATCH_ADDR = 0x38EE94
OLD_BYTES = bytes.fromhex("d0 e5 02 b2")  # b.beqi r7,0x5,0x38eeea
TARGET_ADDR = 0x38EEEA
V10_V12_SECTORS = (0x10000, 0x14C000, 0x1D0000)


def build_v12(v10=None, out_path=None):
    if v10 is None:
        v10 = build_v10.build_v10()
    repair.require(repair.sha(v10) == V10_SHA, "Input must be the exact V10 image.")
    repair.validate_known_checksums(v10)

    new_bytes = aeon_asm.assemble_one(PATCH_ADDR, f"bg.j 0x{TARGET_ADDR:x}")
    repair.require(new_bytes == bytes.fromhex("e4 00 00 ad"),
                   f"Unexpected assembled bytes: {new_bytes.hex(' ')}")
    dec = aeondis.decode(new_bytes, 0, PATCH_ADDR)
    repair.require(dec and dec["mnem"] == "b.j" and dec["target"] == TARGET_ADDR,
                   f"Round-trip disasm mismatch: {dec}")

    candidate = bytearray(v10)
    before = repair.inflate(candidate)
    off = PATCH_ADDR - repair.RUNTIME_BASE
    repair.require(before[off:off + 4] == OLD_BYTES,
                   f"Unexpected original bytes at 0x{PATCH_ADDR:06X}: {before[off:off + 4].hex(' ')}")

    stream = bytes(candidate[repair.DEFLATE_START:repair.DEFLATE_END])
    new_stream = rewrite(stream, before, off, new_bytes, max_context=200, max_span=4096)
    repair.require(new_stream is not None, "Local DEFLATE re-encode failed.")
    repair.require(len(new_stream) == len(stream), "DEFLATE stream length changed.")
    candidate[repair.DEFLATE_START:repair.DEFLATE_END] = new_stream

    result = build_v6.finish(candidate)
    after = repair.inflate(result)
    repair.require(after == before[:off] + new_bytes + before[off + 4:],
                   "Inflated runtime differs outside 0x38EE94..0x38EE97.")

    changed = [i for i, (a, b) in enumerate(zip(v10, result)) if a != b]
    sectors = tuple(sorted({i // repair.SECTOR * repair.SECTOR for i in changed}))
    repair.require(sectors == V10_V12_SECTORS,
                   f"Unexpected V10->V12 sectors: {[hex(s) for s in sectors]}")
    repair.require(repair.sha(result) == V12_SHA,
                   f"Unexpected V12 SHA-256: {repair.sha(result)}")

    if out_path is not None:
        out_path.write_bytes(result)
        print(f"V12 SHA-256: {repair.sha(result)}")
    return result


if __name__ == "__main__":
    build_v12(out_path=HERE / "firmware-v12.bin")
