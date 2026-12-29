"""Build firmware-v6 with the v4 white point and v5 static panel selection.

What is kept
  * gamma-v2        shared fallback shoulder, no 40-min dimming, Auto bright profile
  * v4 (part)       HDR Auto white point table 0x25D138 set to the HDR Game values
  * v5              call at 0x2956CE selects the original static panel LUTs

Ordinary HDR10 Auto bypasses the seven fallback tables. The shoulder runs in
the tested Dolby Vision loaders. See research/verify_v6_gamma.py.

What is back to factory
  * v3 PATH A       0x3ABB60  colour-space mapping decision
  * v3 PATH B       0x293174  colour-temperature RGB gain checksum decision

Why this is safe for the v5 fix (verify_v3_revert.py): neither v3 instruction is
executed inside the HDR configuration routine, neither function nor its call sites
read the picture mode, and removing both leaves the captured initialization
output byte-identical for picture modes 0-3. Game later reloads its own preset.
"""
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"), str(Path(__file__).parent)]
import mst9u6_hdr_repair as repair
from reencode import rewrite
import build as g2
import build_v4 as v4b
import v5_patch

HERE = Path(__file__).parent

CALL_SITE = v5_patch.CALL_SITE
OLD_CALL = bytes.fromhex("e4 1e 8d 14")            # jal 0x389D58 (picture-mode predicate)
# the two v3 instructions, which must hold their factory bytes in the result
V3_FACTORY = {
    0x3ABB60: bytes.fromhex("d0 e0 3b d6"),
    0x293174: bytes.fromhex("d4 e3 00 f2"),
}


def retarget_call(candidate):
    """Apply the v5 call retarget inside the DEFLATE stream of `candidate`."""
    before = repair.inflate(candidate)
    off = CALL_SITE - repair.RUNTIME_BASE
    new = v5_patch.jal_word(CALL_SITE, v5_patch.RETURN_ONE).to_bytes(4, "big")
    assert before[off:off + 4] == OLD_CALL, "call site differs: " + before[off:off + 4].hex(" ")
    stream = bytes(candidate[repair.DEFLATE_START:repair.DEFLATE_END])
    new_stream = rewrite(stream, before, off, new, max_context=200, max_span=4096)
    repair.require(new_stream is not None, "local DEFLATE re-encode failed")
    repair.require(len(new_stream) == len(stream), "DEFLATE stream length changed")
    candidate[repair.DEFLATE_START:repair.DEFLATE_END] = new_stream
    after = repair.inflate(candidate)
    repair.require(after == before[:off] + new + before[off + 4:],
                   "inflated image differs outside the patch")
    print(f"v5 call retarget applied at runtime 0x{CALL_SITE:06X} "
          f"({OLD_CALL.hex(' ')} -> {new.hex(' ')})")
    return candidate


def finish(candidate):
    struct.pack_into("<I", candidate, repair.MAIN_CRC,
                     repair.mstar_crc32(candidate[repair.MAIN_START:repair.MAIN_END]))
    struct.pack_into(">I", candidate, repair.PACKAGE_CRC,
                     repair.mstar_crc32(candidate[:repair.PACKAGE_CRC]))
    repair.validate_known_checksums(candidate)
    return bytes(candidate)


def build_v6(out_path=None):
    image = repair.load_reference(REPO / "research/reference/original-8m.bin")
    candidate = bytearray(g2.build_from_stock(image))          # gamma-v2

    # v4: HDR Auto white point table -> HDR Game values (uncompressed prefix)
    for addr, old, new, label in v4b.WHITEPOINT_PATCHES:
        flash_off = repair.MAIN_START + (addr - 0x200000)
        cur = candidate[flash_off:flash_off + 4]
        assert cur == old, f"{label}: bytes differ at 0x{addr:06X}: {cur.hex(' ')}"
        candidate[flash_off:flash_off + 4] = new
        print(f"{label}: applied at flash 0x{flash_off:06X}")

    # v5: Auto uses static panel initialization and skips per-unit gain.
    retarget_call(candidate)

    result = finish(candidate)

    # the two v3 instructions must be factory bytes
    runtime = repair.inflate(result)
    for addr, factory in V3_FACTORY.items():
        got = runtime[addr - repair.RUNTIME_BASE:addr - repair.RUNTIME_BASE + 4]
        assert got == factory, f"0x{addr:06X} is not factory: {got.hex(' ')}"
        print(f"factory bytes kept at runtime 0x{addr:06X}: {factory.hex(' ')}")

    if out_path:
        out_path.write_bytes(result)
        print("firmware-v6 sha256:", repair.sha(result))
        print("wrote", out_path)
    return result


if __name__ == "__main__":
    build_v6(HERE / "firmware-v6.bin")
