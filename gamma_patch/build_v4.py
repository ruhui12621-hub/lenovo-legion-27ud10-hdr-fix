"""Build firmware-v4: gamma-v2 + v3 colour-temp patches + the real fix for the
HDR-Auto yellow cast.

Root cause (finally pinned down): the HDR colour-space table used by HDR Auto
(picture_mode 0) carries a WARM white point. The colour-space definition tables
live in the uncompressed prefix, one per picture-mode class:

  0x25D138  (picture_mode 0 / >=4)  -> used by HDR Auto  -> warm white point
  0x25D15E  (picture_mode 1-3)      -> used by HDR Game  -> standard white

Both are 0x26 (38) bytes: two pad bytes, then R/G/B primaries as floats, then
the white point xy. The R/G/B primaries are IDENTICAL (same panel gamut); only
the white point differs:

  HDR Auto  white point x,y = 0.3150, 0.3350   (warm ~5700K)
  HDR Game  white point x,y = 0.3265, 0.3310   (standard ~D65)

This patch copies HDR Game's white point over HDR Auto's, making every mode
neutral. It is 8 bytes in the uncompressed prefix — no DEFLATE re-encode.

  runtime 0x25D156  x:  ae 47 a1 3e  ->  02 2b a7 3e   (0.315 -> 0.3265)
  runtime 0x25D15A  y:  1f 85 ab 3e  ->  d5 78 a9 3e   (0.335 -> 0.331)
"""
import struct, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"), str(Path(__file__).parent)]
import mst9u6_hdr_repair as repair
import build_v3 as v3b

HERE = Path(__file__).parent

# (runtime addr, old 4 bytes, new 4 bytes, label)
WHITEPOINT_PATCHES = (
    (0x25D156, bytes.fromhex("ae 47 a1 3e"), bytes.fromhex("02 2b a7 3e"),
     "HDR Auto white point x: 0.315 -> 0.3265"),
    (0x25D15A, bytes.fromhex("1f 85 ab 3e"), bytes.fromhex("d5 78 a9 3e"),
     "HDR Auto white point y: 0.335 -> 0.331"),
)


def build_v4(out_path=None):
    # start from the exact v3 result
    candidate = bytearray(v3b.build_v3())

    prefix = bytes(candidate[repair.MAIN_START:repair.DEFLATE_START])
    for addr, old, new, label in WHITEPOINT_PATCHES:
        flash_off = repair.MAIN_START + (addr - 0x200000)
        assert flash_off < repair.DEFLATE_START, "white point is in the prefix"
        cur = candidate[flash_off:flash_off + 4]
        assert cur == old, \
            f"{label}: bytes differ at 0x{addr:06X}: {cur.hex(' ')}"
        candidate[flash_off:flash_off + 4] = new
        print(f"{label}: applied at flash 0x{flash_off:06X} "
              f"({old.hex(' ')} -> {new.hex(' ')})")

    # recompute CRCs
    struct.pack_into("<I", candidate, repair.MAIN_CRC,
                     repair.mstar_crc32(candidate[repair.MAIN_START:repair.MAIN_END]))
    struct.pack_into(">I", candidate, repair.PACKAGE_CRC,
                     repair.mstar_crc32(candidate[:repair.PACKAGE_CRC]))
    repair.validate_known_checksums(candidate)

    result = bytes(candidate)
    if out_path:
        out_path.write_bytes(result)
        print("firmware-v4 sha256:", repair.sha(result))
        print("wrote", out_path)
    return result


if __name__ == "__main__":
    build_v4(HERE / "firmware-v4.bin")
