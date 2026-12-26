"""Selectable Windows flasher for the Lenovo Legion Pro 27UD-10.

Select dual-v1.0.1 or V10. V10 routes HDR Auto through 0x2953DB, replaces the
three static 1D LUTs at 0x20B5F0/0x20B730/0x20B870 with the factory linear
table 0x203177, sets HDR Auto's white-point descriptor 0x25D138 to standard
D65 (0.3127, 0.3290), and keeps Dolby Vision / 0x293576 fallback paths at
factory bytes.
"""
import argparse
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import flash_select as plan


def resource_root():
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else Path(__file__).resolve().parent


def show_licenses():
    notices = sorted((resource_root() / "licenses").glob("*.txt"))
    for path in notices:
        print(f"\n--- {path.stem} ---\n{path.read_text(encoding='utf-8', errors='replace')}")
    if not notices:
        print("Third-party notices are bundled in the Windows executable.")
    return 0


def runtime_of(image):
    return bytes(image[repair.MAIN_START:repair.DEFLATE_START]) + repair.inflate(image)


def self_test(target):
    """Verify one bundled image and every source/target plan without monitor access."""
    image = plan.load_candidate(target)
    full = runtime_of(image)
    checks = []

    def chk(name, ok, detail=""):
        checks.append((name, bool(ok), detail))

    def at(address, size=4):
        return full[address - 0x200000:address - 0x200000 + size]

    auto = at(0x25D138, 0x26)
    game = at(0x25D15E, 0x26)
    wx, wy = struct.unpack_from("<2f", auto, 0x1E)
    gx, gy = struct.unpack_from("<2f", game, 0x1E)

    chk("sha256", repair.sha(image) == plan.TARGETS[target]["sha"],
        plan.TARGETS[target]["sha"][:16] + "...")
    chk("prefix_sha256", repair.sha(image[:flash.PREFIX_SIZE]) == plan.TARGETS[target]["prefix_sha"])
    chk("audit_sha256", plan.audit_sha(image) == plan.TARGETS[target]["audit_sha"])
    chk("mstar_crc32", True, "validated by load_candidate")
    chk("source_plan_count", len(plan.PLANS[target]) == len(plan.SOURCES) - 1,
        f"{len(plan.PLANS[target])} non-self sources")
    required_sources = set(plan.SOURCES) - {target}
    chk("source_plans", plan.WRITES[target].keys() == required_sources)
    chk("two_targets", tuple(plan.TARGETS) == ("DUAL", "V10"))
    chk("dual_base_patches",
        at(0x380D3F, 3) == bytes.fromhex("20c3bc")
        and at(0x38190F) == bytes.fromhex("80018001"))

    if target == "DUAL":
        chk("original_dual_white_point",
            abs(wx - 0.3150) < 1e-4 and abs(wy - 0.3350) < 1e-4,
            f"HDR Auto white point = ({wx:.4f}, {wy:.4f})")
        chk("original_dual_gamma_branch", at(0x2935B9) == bytes.fromhex("d46700ca"))
        chk("original_dual_colour_path", at(0x2956CE) == bytes.fromhex("e41e8d14"))
    else:
        dual = plan.load_candidate("DUAL")
        chk("d65_auto_white_point",
            abs(wx - 0.3127) < 1e-6 and abs(wy - 0.3290) < 1e-6,
            f"HDR Auto white point = ({wx:.4f}, {wy:.4f})")
        chk("game_white_point_unchanged",
            abs(gx - 0.3265) < 1e-6 and abs(gy - 0.3310) < 1e-6,
            f"HDR Game white point = ({gx:.4f}, {gy:.4f})")
        chk("dv_gamma_branch_factory", at(0x2935B9) == bytes.fromhex("d46700ca"))
        chk("fallback_descriptors_factory",
            image[0x43000:0x44000] == dual[0x43000:0x44000],
            "sector 0x43000 untouched (factory)")
        chk("hdr_auto_game_path_call",
            at(0x2956CE) == plan.V5_CALL_BYTES
            and at(0x29D4BC) == bytes.fromhex("98 61 85 29"),
            "0x2956CE retargeted to return 1")
        chk("v3_branches_factory",
            at(0x3ABB60) == plan.V3_FACTORY_A and at(0x293174) == plan.V3_FACTORY_B)
        linear = dual[plan.LINEAR_TABLE_OFFSET:plan.LINEAR_TABLE_OFFSET + 0x140]
        chk("static_1d_luts_strict_linear",
            all(image[off:off + 0x140] == linear for off in plan.STATIC_1D_LUT_OFFSETS),
            "0x20B5F0/0x20B730/0x20B870 match factory linear table 0x203177")
        chk("v9_to_v10_three_sectors",
            plan.WRITES["V10"]["V9"] == (0x10000, 0x9D000, 0x1D0000))
        chk("dual_v10_cross_flash",
            plan.WRITES["V10"]["DUAL"] == plan.WRITES["DUAL"]["V10"])

    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {target}/{name}  {detail}")
    passed = all(ok for _, ok, _ in checks)
    print(f"Self-test {target}: {'PASS' if passed else 'FAIL'}")
    return passed


def verify_reference(target, path, *, allow_tail=False):
    """Distinguish exact reference identity from live-prefix compatibility."""
    image = path.read_bytes()
    repair.require(len(image) == repair.SIZE, "The reference must be an exact 8 MiB image.")
    repair.validate_known_checksums(image)
    prefix = image[:flash.PREFIX_SIZE]
    digest = repair.sha(prefix)
    source = next((name for name, info in plan.SOURCES.items() if info["prefix_sha"] == digest), None)
    repair.require(source is not None, "Unsupported firmware prefix.")
    exact = repair.sha(image) == plan.SOURCES[source]["sha"]
    print(f"Source: {source}. Prefix SHA-256 matched. Exact 8 MiB match: {exact}.")
    if not exact:
        print("Bytes after the verified prefix differ. A live update preserves that region.")
        repair.require(allow_tail, "Use --check-backup for a prefix compatibility check.")
    if source == target:
        print(f"Firmware prefix already matches {plan.TARGET_LABELS[target]}.")
        return 0
    item = next(item for item in plan.PLANS[target] if item.source_prefix_sha == digest)
    candidate = item.build(image if exact else prefix)
    expected = plan.TARGETS[target]["sha" if exact else "prefix_sha"]
    repair.require(repair.sha(candidate) == expected, "Offline candidate fingerprint mismatch.")
    print("Offline candidate verified." if exact else "Offline candidate prefix verified.")
    print(f"Target: {plan.TARGET_LABELS[target]}. SHA-256 {expected}")
    return 0


def select_target(value=None):
    if value:
        return value.upper()
    choices = {str(number): target for number, target in enumerate(plan.TARGET_LABELS, 1)}
    rows = (
        ("Change from factory", "1  Dual v1.0.1", "2  V10"),
        ("Bypass 40-min HDR dimming", "[x]", "[x]"),
        ("Use brighter profile (0) in HDR Auto", "[x]", "[x]"),
        ("Use 0x2953DB colour path in HDR Auto", "", "[x]"),
        ("Strict linear 1D LUT (0x20B5F0..0x20B870)", "", "[x]"),
        ("Set HDR Auto white point to D65 (0.3127,0.3290)", "", "[x]"),
        ("Keep factory Dolby Vision / 0x293576 gamma", "[x]", "[x]"),
    )
    widths = tuple(max(map(len, column)) for column in zip(*rows))
    lines = [" | ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip()
             for row in rows]
    divider = "-+-".join("-" * width for width in widths)

    print("\nSelect firmware. [x] = included setting.")
    print("\n".join((lines[0], divider, *lines[1:])))
    print("\nBoth options are modified firmware. Neither restores factory firmware.\n")
    try:
        answer = input("Enter the firmware number, or press Enter to exit: ").strip()
    except EOFError:
        return None
    return choices.get(answer)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-full", action="store_true", help="Verify full live prefix without writing.")
    mode.add_argument("--check", action="store_true", help="Read-only Flash audit (no writes).")
    mode.add_argument("--check-backup", type=Path, metavar="IMAGE",
                      help="Offline compatibility by prefix. Report any difference in the backup tail.")
    mode.add_argument("--verify-reference", type=Path, metavar="IMAGE",
                      help="Build and verify a selected target offline from an exact 8 MiB image.")
    mode.add_argument("--self-test", action="store_true",
                      help="Verify bundled images and source/target plans without a monitor.")
    mode.add_argument("--licenses", action="store_true", help="Print bundled third-party notices.")
    parser.add_argument("--target", type=str.lower, choices=tuple(key.lower() for key in plan.TARGETS),
                        help="Preselect a firmware target.")
    parser.add_argument("--version", action="version",
                        version=f"Lenovo 27UD-10 Selectable HDR Flasher {plan.VERSION}")
    args = parser.parse_args(argv)

    if args.licenses:
        return show_licenses()
    if args.self_test:
        targets = (args.target.upper(),) if args.target else tuple(plan.TARGETS)
        return 0 if all(self_test(target) for target in targets) else 1

    target = select_target(args.target)
    if target is None:
        print("Exited without writing firmware.")
        return 0
    if args.check_backup is not None:
        return verify_reference(target, args.check_backup, allow_tail=True)
    if args.verify_reference is not None:
        return verify_reference(target, args.verify_reference)

    repair.require(sys.platform == "win32", "Monitor access requires Windows with AMD ADL.")
    print(f"Lenovo 27UD-10 selectable HDR flasher ({plan.VERSION})")
    print(f"Selected: {plan.TARGET_LABELS[target]}")
    print("Supported sources include factory, dimming-only, dual-v1.0.1, gamma-v2, and V3 through V10.")
    print("Use direct HDMI from the supported AMD GPU. Close HDRReset and other monitor tools.")
    print("The read-only check briefly interrupts the display.")
    labels = {entry["prefix_sha"]: name for name, entry in plan.SOURCES.items()}
    return flash.interactive_update(plan.UPDATES[target], plan.TARGET_LABELS[target],
                                    check=args.check, full_check=args.check_full, source_labels=labels)


if __name__ == "__main__":
    try:
        status = main()
    except (OSError, RuntimeError, KeyboardInterrupt) as error:
        print(f"Stopped. {error or type(error).__name__}", file=sys.stderr)
        status = 1
    if len(sys.argv) == 1:
        try:
            input("Press Enter to close.")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(status)
