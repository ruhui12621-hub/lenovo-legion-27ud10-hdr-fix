"""Build firmware-v10 from V9.

V10 keeps all of V9's changes (dual-v1.0.1 anti-dimming and profile 0,
0x2956CE -> 0x2953DB colour path, strictly linear 0x20B5F0/0x20B730/0x20B870
1D LUTs, and factory Dolby Vision / 0x293576 fallback bytes) and sets only
HDR Auto's white-point descriptor 0x25D138 (0x25D156/0x25D15A) to standard
D65 (x=0.3127, y=0.3290).
"""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "src"),
    str(ROOT / "src/v9"),
    str(ROOT / "research"),
    str(ROOT / "archive/hdr-auto"),
]

import mst9u6_hdr_repair as repair
import build_v6
import build_v7
import build_v9

V9_SHA = "2405832a5c1c46f80e6ead9cb18a0cbea08ff80d1b8db4b5ba976fe34d9a4afa"
WHITE_X = 0x25D156
D65 = (0.3127, 0.3290)
FACTORY_WHITE = struct.pack("<2f", 0.3150, 0.3350)
V9_V10_SECTORS = (0x10000, 0x9D000, 0x1D0000)


def build_v10(v9=None, out_path=None):
    if v9 is None:
        v9 = build_v9.build_v9()
    repair.require(repair.sha(v9) == V9_SHA, "Input must be the exact V9 image.")
    repair.validate_known_checksums(v9)
    candidate = bytearray(v9)

    white_off = build_v7.flash_offset(WHITE_X)
    repair.require(candidate[white_off:white_off + 8] == FACTORY_WHITE,
                   "Unexpected V9 white-point bytes at 0x25D156.")
    candidate[white_off:white_off + 8] = struct.pack("<2f", *D65)

    result = build_v6.finish(candidate)

    allowed = set(range(white_off, white_off + 8))
    allowed.update(range(repair.MAIN_CRC, repair.MAIN_CRC + 4))
    allowed.update(range(repair.PACKAGE_CRC, repair.PACKAGE_CRC + 4))
    changed = {i for i, (a, b) in enumerate(zip(v9, result)) if a != b}
    repair.require(changed <= allowed, "V10 changed bytes outside 0x25D156..0x25D15D and checksums.")
    sectors = tuple(sorted({i // repair.SECTOR * repair.SECTOR for i in changed}))
    repair.require(sectors == V9_V10_SECTORS, f"Unexpected V9->V10 sectors: {[hex(s) for s in sectors]}")
    repair.require(repair.inflate(result) == repair.inflate(v9),
                   "V10 changed compressed runtime code; only prefix white point may differ.")

    if out_path is not None:
        out_path.write_bytes(result)
        print(f"V10 SHA-256: {repair.sha(result)}")
    return result


if __name__ == "__main__":
    build_v10(out_path=Path(__file__).resolve().with_name("firmware-v10.bin"))
