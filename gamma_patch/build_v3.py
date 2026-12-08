"""Build firmware-v3: gamma-v2 (balanced gamma + forced table fallback) plus
forced neutral colour temperature on BOTH colour-temperature paths.

New patches on top of gamma-v2:

  PATH A — colour-space mapping (target white point).
    Decision at 0x3ABB60:
        bnei r7,0,0x3AC2DA   -> NativeWhitePoint (warm, panel native W)
    becomes:
        bnei r7,0,0x3AC252   -> unit 3x3 matrix (neutral / standard white)
    bytes  d0 e0 3b d6  ->  d0 e0 37 96

  PATH B — colour-temperature RGB gain.
    Calibration-gain checksum compare at 0x293174:
        beq r7,r3,0x293192  -> use unit calibration RGB gain (warm)
    becomes:
        beq r7,r3,0x293178  -> always take neutral fallback R=G=B=0x80
    bytes  d4 e3 00 f2  ->  d4 e3 00 22

Both are in the DEFLATE stream, so each is applied with a local bit-exact
re-encode (same machinery as the gamma-v2 branch patch).
"""
import struct, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"), str(Path(__file__).parent)]
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
from reencode import rewrite
import build as g2

HERE = Path(__file__).parent

# --- colour-temperature patch points (all in DEFLATE stream) --------------
# (runtime addr, old 4 bytes, new 4 bytes, label)
CT_PATCHES = (
    (0x3ABB60, bytes.fromhex("d0 e0 3b d6"), bytes.fromhex("d0 e0 37 96"),
     "PATH A: colour-space map warm->neutral (0x3AC2DA -> 0x3AC252)"),
    (0x293174, bytes.fromhex("d4 e3 00 f2"), bytes.fromhex("d4 e3 00 22"),
     "PATH B: colour-temp RGB gain cal->neutral (0x293192 -> 0x293178)"),
)


def build_v3(out_path=None):
    """Build gamma-v2 first, then apply the two colour-temperature patches."""
    # start from the exact gamma-v2 result (fresh from stock)
    image = repair.load_reference(REPO / "research/reference/original-8m.bin")
    candidate = bytearray(g2.build_from_stock(image))   # gamma-v2

    # apply each colour-temp patch with a local DEFLATE rewrite
    runtime = bytes(candidate[repair.MAIN_START:repair.DEFLATE_START]) \
        + repair.inflate(candidate)
    for addr, old, new, label in CT_PATCHES:
        off = addr - repair.RUNTIME_BASE
        before = repair.inflate(candidate)
        assert before[off:off + 4] == old, \
            f"{label}: bytes differ at 0x{addr:06X}: {before[off:off+4].hex(' ')}"
        stream = bytes(candidate[repair.DEFLATE_START:repair.DEFLATE_END])
        new_stream = rewrite(stream, before, off, new)
        repair.require(new_stream is not None,
                       f"{label}: local DEFLATE re-encode failed.")
        repair.require(len(new_stream) == len(stream),
                       f"{label}: DEFLATE stream length changed.")
        candidate[repair.DEFLATE_START:repair.DEFLATE_END] = new_stream
        after = repair.inflate(candidate)
        repair.require(after == before[:off] + new + before[off + 4:],
                       f"{label}: inflated image differs outside the patch.")
        diff = sum(a != b for a, b in zip(stream, new_stream))
        print(f"{label}: applied at runtime 0x{addr:06X} "
              f"({old.hex(' ')} -> {new.hex(' ')}, {diff} compressed bytes changed)")

    # re-verify the gamma-v2 tables survived (they live in the head, not deflate)
    blob = (HERE / "new_table.bin").read_bytes()
    for desc in (0x2032B8, 0x203E04, 0x203E1C):
        ptrs = struct.unpack_from("<3I", runtime, desc - 0x200000)
        for p in ptrs:
            fo = p - 0x200000 + 0x40080
            assert candidate[fo:fo + 0x140] == blob

    # recompute CRCs
    struct.pack_into("<I", candidate, repair.MAIN_CRC,
                     repair.mstar_crc32(candidate[repair.MAIN_START:repair.MAIN_END]))
    struct.pack_into(">I", candidate, repair.PACKAGE_CRC,
                     repair.mstar_crc32(candidate[:repair.PACKAGE_CRC]))
    repair.validate_known_checksums(candidate)

    result = bytes(candidate)
    if out_path:
        out_path.write_bytes(result)
        print("firmware-v3 sha256:", repair.sha(result))
        print("wrote", out_path)
    return result


if __name__ == "__main__":
    build_v3(HERE / "firmware-v3.bin")
