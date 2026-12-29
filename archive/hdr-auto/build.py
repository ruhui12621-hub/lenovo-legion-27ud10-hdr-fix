"""Build the new firmware: dual-patch base + new gamma fallback tables +
forced fallback branch, with full verification.

Patch set (on top of the released dual-patch image):
  A. Replace all 7 compressed fallback gamma tables (320 bytes each) with the
     new BT.2390-style shoulder curve. Covers default descriptor and both
     panel-conditional descriptors so every fallback path loads the new curve.
  B. Retarget the checksum branch at 0x2935B9 so both outcomes enter the
     fallback copy at 0x2935BD. This only affects callers of 0x293576.
     Gamma V2 can reach it in HDR10 Auto with a valid gamut record.
     V6–V8 bypass it in HDR10 Auto and use static panel tables instead.
"""
import struct, sys, zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"), str(Path(__file__).parent)]
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
from reencode import rewrite

HERE = Path(__file__).parent

# --- patch A: gamma tables -------------------------------------------------
RUNTIME_RT0 = 0x200000            # runtime address of flash MAIN_START
HEAD_FLASH = 0x40080
DESCS = (0x2032B8, 0x203E04, 0x203E1C)   # default, panel cfg 3, panel cfg 4
CAL_FORCE_ADDR = 0x2935B9        # beq r3,r7,0x2935d2 -> beq r3,r7,0x2935bd
OLD_BEQ = bytes.fromhex("d4 67 00 ca")
NEW_BEQ = bytes.fromhex("d4 67 00 22")   # BOTH taken and fall-through now land
                                         # on the fallback copy at 0x2935BD


def flash_off(runtime):
    return runtime - RUNTIME_RT0 + HEAD_FLASH


def apply_gamma(base_image, out_path=None):
    """Apply the gamma patch to ANY exact dual-patch image (stock-derived,
    dimming-derived, or the user's currently installed dual-patch release).
    This is the compatibility layer for upgrading from the live firmware."""
    candidate = bytearray(base_image)
    repair.require(repair.sha(candidate) == dual.TARGET_SHA,
                   "Input must be the exact released dual-patch image.")
    runtime = (bytes(candidate[repair.MAIN_START:repair.DEFLATE_START])
               + repair.inflate(candidate))   # full decompressed image, base 0x200000

    # verify descriptors and collect table addresses
    tables = []
    for desc in DESCS:
        ptrs = struct.unpack_from("<3I", runtime, desc - RUNTIME_RT0)
        print(f"descriptor 0x{desc:06X}: {[hex(p) for p in ptrs]}")
        for p in ptrs:
            tables.append(p)
    tables = sorted(set(tables))
    blob = (HERE / "new_table.bin").read_bytes()
    assert len(blob) == 0x140
    for t in tables:
        fo = flash_off(t)
        old = candidate[fo:fo + 0x140]
        assert len(old) == 0x140
        candidate[fo:fo + 0x140] = blob
        print(f"table 0x{t:06X} (flash 0x{fo:06X}): replaced, old head {old[:8].hex(' ')}")

    # patch B: forced fallback via local deflate rewrite
    off = CAL_FORCE_ADDR - repair.RUNTIME_BASE
    stream = bytes(candidate[repair.DEFLATE_START:repair.DEFLATE_END])
    before = repair.inflate(candidate)
    assert before[off:off + 4] == OLD_BEQ, f"beq bytes differ: {before[off:off+4].hex()}"
    new_stream = rewrite(stream, before, off, NEW_BEQ)
    repair.require(new_stream is not None, "Local DEFLATE re-encode failed for the branch patch.")
    repair.require(len(new_stream) == len(stream), "DEFLATE stream length changed.")
    candidate[repair.DEFLATE_START:repair.DEFLATE_END] = new_stream
    after = repair.inflate(candidate)
    repair.require(after == before[:off] + NEW_BEQ + before[off + 4:],
                   "Inflated image differs outside the branch patch.")
    diff = sum(a != b for a, b in zip(stream, new_stream))
    print(f"forced-fallback branch patch applied at runtime 0x2935B9 "
          f"(deflate ok, {diff} compressed bytes changed)")

    # re-verify tables survived the deflate swap (they are in the head)
    for t in tables:
        fo = flash_off(t)
        assert candidate[fo:fo + 0x140] == blob

    # checksums
    struct.pack_into("<I", candidate, repair.MAIN_CRC,
                     repair.mstar_crc32(candidate[repair.MAIN_START:repair.MAIN_END]))
    struct.pack_into(">I", candidate, repair.PACKAGE_CRC,
                     repair.mstar_crc32(candidate[:repair.PACKAGE_CRC]))
    repair.validate_known_checksums(candidate)
    result = bytes(candidate)
    if out_path:
        out_path.write_bytes(result)
        print("candidate sha256:", repair.sha(result))
        print("wrote", out_path)
    return result


def build_from_stock(original, out_path=None):
    """Upgrade path A: factory-original 8 MiB image -> new gamma firmware."""
    return apply_gamma(dual.build_offline(original), out_path)


def build_from_current(current, out_path=None):
    """Upgrade path B: the user's installed dual-patch 8 MiB image -> same result."""
    return apply_gamma(current, out_path)


if __name__ == "__main__":
    image = repair.load_reference(REPO / "research/reference/original-8m.bin")
    build_from_stock(image, HERE / "firmware-gamma-v2.bin")
