"""Flash-upgrade plan for the gamma-v2 firmware.

Verifies both upgrade paths converge to the same image, and computes the
sector set / write order / audit neighbors needed by the AMD ADL flasher.
This does NOT touch hardware.
"""
import sys, json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HERE = Path(__file__).parent
sys.path[:0] = [str(REPO / "src"), str(HERE)]
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import mst9u6_flash as flash
import build as gbuild


def changed_sectors(a, b):
    return sorted({i // repair.SECTOR * repair.SECTOR
                   for i, (x, y) in enumerate(zip(a, b)) if x != y})


def main():
    original = repair.load_reference(REPO / "research/reference/original-8m.bin")
    dual_image = dual.build_offline(original)
    candidate = (HERE / "firmware-gamma-v2.bin").read_bytes()

    # Path A: stock -> gamma-v2 ; Path B: installed dual-patch -> gamma-v2
    from_stock = gbuild.build_from_stock(original)
    from_current = gbuild.build_from_current(dual_image)
    assert from_stock == from_current == candidate, "upgrade paths diverge"
    print("Both upgrade paths converge to", repair.sha(candidate))

    # Firmware live flash is the dual-patch release (confirmed via ISP read).
    src_live_sha = dual.TARGET_PREFIX_SHA
    # The flasher works on the first PREFIX_SIZE bytes; emulate that.
    prefix_len = flash.PREFIX_SIZE
    live_prefix = dual_image[:prefix_len]
    cand_prefix = candidate[:prefix_len]
    repair.require(repair.sha(live_prefix) == src_live_sha, "live prefix mismatch")
    new_prefix_sha = repair.sha(cand_prefix)

    sectors = changed_sectors(dual_image[:prefix_len], candidate[:prefix_len])
    print("changed sectors:", [hex(s) for s in sectors])
    # Released dual-patch write_order does not cover the two new sectors.
    old_order = set(dual.DUAL_UPDATE.write_order)
    missing = [s for s in sectors if s not in old_order]
    print("new sectors not in released write_order:", [hex(s) for s in missing])

    # CRC fields are inside these sectors; order writes so data lands before CRCs.
    order = sorted(sectors, key=lambda s: (s == repair.MAIN_CRC & ~0xFFF, s))
    # Ensure MAIN_CRC sector (0x10000) and PACKAGE_CRC sector (0x1D0000) last.
    def rank(s):
        if s == 0x010000: return 2   # main CRC
        if s == 0x1D0000: return 3   # package CRC
        return 1
    order = sorted(sectors, key=rank)
    audit = tuple(sorted(set(flash.READ_SECTORS) | {
        s + d for s in order for d in (-repair.SECTOR, 0, repair.SECTOR)
    }))

    plan = {
        "candidate_sha256": repair.sha(candidate),
        "candidate_prefix_sha256": new_prefix_sha,
        "source_prefix_sha256": {"factory": flash.ORIGINAL_PREFIX_SHA,
                                  "installed_dual_patch": dual.TARGET_PREFIX_SHA},
        "both_paths_converge": True,
        "changed_sectors": [hex(s) for s in sectors],
        "new_sectors_requiring_erase": [hex(s) for s in missing],
        "recommended_write_order": [hex(s) for s in order],
        "recommended_audit_sectors": [hex(s) for s in audit],
        "warning": "The released flasher's write_order lacks these sectors; "
                   "extend FlashUpdate.write_order and audit_sectors before applying. "
                   "Do NOT apply until the candidate is verified on real hardware "
                   "in a read-only preflight.",
        "hardware_write_performed": False,
    }
    (HERE / "flash-plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    print(json.dumps(plan, indent=2))
    return plan


if __name__ == "__main__":
    main()
