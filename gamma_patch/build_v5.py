"""Build firmware-v5: v4 + force HDR Auto down the HDR Game colour path.

Why v4 was not enough (found by running the whole HDR configuration routine in
the emulator and diffing picture mode 0 against mode 3):

  * Without factory calibration data the routine is already mode independent
    after v4 (zero difference between HDR Auto and HDR Game).
  * With calibration data present (the real device) the routine branches at
    runtime 0x2956D2 on a picture-mode predicate (0x389D58):

        r3 = picture_mode - 1;  r3 = (unsigned)r3 > 2 ? 0 : 1

    For HDR Game/Movie/Photo (modes 1-3) it returns 1 and the routine uses the
    white point table path (standard white point).  For HDR Auto (mode 0) the
    subtraction underflows to 0xFF, the predicate returns 0 and the routine uses
    the panel calibration path instead, i.e. the panel's native (warm) white
    point.  That is the yellow cast.

The fix retargets the call at 0x2956CE from the predicate to a function that
always returns 1, so HDR Auto takes exactly the HDR Game path.  The predicate's
other caller (0x37EA60, six-axis colour setup for HDR Auto) is untouched.

  runtime 0x2956CE:  e4 1e 8d 14  (jal 0x389D58)  ->  jal 0x29D4BC (movi r3,1; jr r9)

The call site is inside the DEFLATE stream, so it is applied with the same local
re-encode used for the v3 patches.
"""
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"), str(Path(__file__).parent)]
import mst9u6_hdr_repair as repair
from reencode import rewrite
import build_v4 as v4b
import v5_patch

HERE = Path(__file__).parent

CALL_SITE = v5_patch.CALL_SITE
OLD = bytes.fromhex("e4 1e 8d 14")            # jal 0x389D58 (picture-mode predicate)


def new_bytes():
    return v5_patch.jal_word(CALL_SITE, v5_patch.RETURN_ONE).to_bytes(4, "big")


def build_v5(out_path=None):
    candidate = bytearray(v4b.build_v4())

    before = repair.inflate(candidate)
    off = CALL_SITE - repair.RUNTIME_BASE
    new = new_bytes()
    assert before[off:off + 4] == OLD, \
        "call site differs: " + before[off:off + 4].hex(" ")
    stream = bytes(candidate[repair.DEFLATE_START:repair.DEFLATE_END])
    new_stream = rewrite(stream, before, off, new, max_context=200, max_span=4096)
    repair.require(new_stream is not None, "local DEFLATE re-encode failed")
    repair.require(len(new_stream) == len(stream), "DEFLATE stream length changed")
    candidate[repair.DEFLATE_START:repair.DEFLATE_END] = new_stream
    after = repair.inflate(candidate)
    repair.require(after == before[:off] + new + before[off + 4:],
                   "inflated image differs outside the patch")
    diff = sum(a != b for a, b in zip(stream, new_stream))
    print(f"v5: call retarget applied at runtime 0x{CALL_SITE:06X} "
          f"({OLD.hex(' ')} -> {new.hex(' ')}, {diff} compressed bytes changed)")

    struct.pack_into("<I", candidate, repair.MAIN_CRC,
                     repair.mstar_crc32(candidate[repair.MAIN_START:repair.MAIN_END]))
    struct.pack_into(">I", candidate, repair.PACKAGE_CRC,
                     repair.mstar_crc32(candidate[:repair.PACKAGE_CRC]))
    repair.validate_known_checksums(candidate)

    result = bytes(candidate)
    if out_path:
        out_path.write_bytes(result)
        print("firmware-v5 sha256:", repair.sha(result))
        print("wrote", out_path)
    return result


if __name__ == "__main__":
    build_v5(HERE / "firmware-v5.bin")
