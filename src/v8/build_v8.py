"""Redirect V7's cfg3 and cfg4 fallback gamma descriptors to the default LUT."""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "archive/hdr-auto")]

import build_v7
import mst9u6_hdr_repair as repair
from build_v6 import finish

V7_SHA = "d2d88198a2f9a05f6cb7b5a441f15ca9fe0d35136411ffcd13d5d495f5071799"
DEFAULT = (0x203177,) * 3
DESCRIPTORS = {
    0x203E04: (0x2032C4, 0x203404, 0x203544),
    0x203E1C: (0x203684, 0x2037C4, 0x203904),
}
V7_V8_SECTORS = (0x10000, 0x43000, 0x1D0000)


def build_v8(v7, out_path=None):
    repair.require(repair.sha(v7) == V7_SHA, "Input must be the exact V7 release image.")
    repair.validate_known_checksums(v7)
    candidate = bytearray(v7)
    rgb = struct.Struct("<3I")
    offset_of = build_v7.flash_offset
    repair.require(rgb.unpack_from(v7, offset_of(0x2032B8)) == DEFAULT,
                   "Unexpected V7 default gamma descriptor.")

    allowed = set()
    for address, original in DESCRIPTORS.items():
        offset = offset_of(address)
        repair.require(rgb.unpack_from(v7, offset) == original,
                       f"Unexpected V7 gamma descriptor at 0x{address:06X}.")
        rgb.pack_into(candidate, offset, *DEFAULT)
        allowed.update(range(offset, offset + rgb.size))

    for offset in (repair.MAIN_CRC, repair.PACKAGE_CRC):
        allowed.update(range(offset, offset + 4))
    result = finish(candidate)
    changed = {offset for offset, (old, new) in enumerate(zip(v7, result)) if old != new}
    repair.require(changed <= allowed, "V8 changed bytes outside the descriptors and checksums.")
    sectors = tuple(sorted({offset // repair.SECTOR * repair.SECTOR for offset in changed}))
    repair.require(sectors == V7_V8_SECTORS, "Unexpected V7 to V8 write sectors.")

    if out_path is not None:
        out_path.write_bytes(result)
        print(f"V8 SHA-256: {repair.sha(result)}")
    return result


if __name__ == "__main__":
    build_v8(build_v7.build_v7(), Path(__file__).resolve().with_name("firmware-v8.bin"))
