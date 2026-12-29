"""Build firmware-v7 from the released V6 image.

V7 keeps V6's shared fallback branch and static panel selection. HDR10 Auto
bypasses that fallback and retains V6's static LUTs. V7 makes two data edits.
  * Set the panel white-point parameter shared by Auto and TB400 to D65
    (x=0.3127, y=0.3290).
  * Restore each of the seven fallback gamma tables to its own factory bytes.
    The default table is linear (output code = 16 * input code). The six
    panel-specific tables are not overwritten with the default table.

No TMO, Hard Clip, Panel Peak, HDR Game white point, or fixed preset gamma table
is changed.
"""
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"), str(HERE)]

import mst9u6_hdr_repair as repair
import build_v6

V6_SHA = "d6c0c57b2e11cbbbf89a8a8e104c59294b1c8cf4b995860d221d7c5de45d96e0"
WHITE_X = 0x25D156
WHITE_Y = 0x25D15A
D65 = (0.3127, 0.3290)
V6_WHITE = bytes.fromhex("02 2b a7 3e d5 78 a9 3e")
TABLES = (0x203177, 0x2032C4, 0x203404, 0x203544,
          0x203684, 0x2037C4, 0x203904)


def flash_offset(runtime_address):
    return repair.MAIN_START + runtime_address - 0x200000


def build_v7(out_path=None):
    original = repair.load_reference(REPO / "research/reference/original-8m.bin")
    v6 = build_v6.build_v6()
    repair.require(repair.sha(v6) == V6_SHA, "The rebuilt V6 base differs from the release.")
    candidate = bytearray(v6)

    white = struct.pack("<2f", *D65)
    white_offset = flash_offset(WHITE_X)
    repair.require(candidate[white_offset:white_offset + 8] == V6_WHITE,
                   "The V6 HDR Auto white point differs from the expected release bytes.")
    candidate[white_offset:white_offset + 8] = white

    for table in TABLES:
        offset = flash_offset(table)
        factory = original[offset:offset + 0x140]
        repair.require(len(factory) == 0x140, f"Short factory table at 0x{table:06X}.")
        candidate[offset:offset + 0x140] = factory

    # Only the two D65 floats and the seven factory tables may differ from V6
    # before the two checksum words are recomputed.
    allowed = set(range(white_offset, white_offset + 8))
    for table in TABLES:
        offset = flash_offset(table)
        allowed.update(range(offset, offset + 0x140))
    allowed.update(range(repair.MAIN_CRC, repair.MAIN_CRC + 4))
    allowed.update(range(repair.PACKAGE_CRC, repair.PACKAGE_CRC + 4))

    result = bytearray(build_v6.finish(candidate))
    unexpected = [i for i, (a, b) in enumerate(zip(v6, result)) if a != b and i not in allowed]
    repair.require(not unexpected, f"Unexpected V7 changes at {unexpected[:16]}.")
    repair.validate_known_checksums(result)

    # Check the inflated code too: V7 and V6 must have identical instructions.
    repair.require(repair.inflate(result) == repair.inflate(v6),
                   "V7 changed the compressed runtime image; only prefix data may differ.")

    result = bytes(result)
    if out_path:
        out_path.write_bytes(result)
        print("firmware-v7 sha256:", repair.sha(result))
        print("wrote", out_path)
    return result


if __name__ == "__main__":
    build_v7(HERE / "firmware-v7.bin")
