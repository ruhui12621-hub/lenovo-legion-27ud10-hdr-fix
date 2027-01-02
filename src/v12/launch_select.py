"""Choose Dual v1.0.1 or HDR Auto Fix V12 for the Lenovo Legion Pro 27UD-10.

Both include the HDR brightness fixes. Dual keeps factory color processing.
V12 includes all V10 HDR10 color fixes and disables the HDR10 SC_BK1A
black-level lift curve across all HDR10 modes so pure black turns off OLED pixels.
"""
import argparse
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if not getattr(sys, "_MEIPASS", None):
    sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import isp_route
import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import flash_select as plan


TITLE = f"Lenovo Legion Pro 27UD-10  |  HDR firmware selector {plan.VERSION}"
TARGET_NAMES = {"DUAL": "Dual v1.0.1", "V12": "HDR Auto Fix V12"}
BRIGHTNESS_DETAILS = """All five HDR10 modes skip the gradual brightness drop that starts
    after 40 min 1 sec of stable HDR.
    HDR Auto switches from profile 1 to the brighter profile 0.
    Photo, Movie and Game keep profile 0. TB400 keeps profile 1."""
TARGET_DETAILS = {
    "DUAL": f"""Skip timed dimming and brighten HDR Auto
    {BRIGHTNESS_DETAILS}
    Dual uses the factory color processing logic.""",
    "V12": """Same brightness changes as Dual + HDR10 color + true-black fix
    Auto and TB400 use fixed gamut data, linear RGB tables (1D LUTs)
    and a D65 white-point setting. Both skip per-panel RGB gain.
    Photo, Movie and Game reload their factory gamma presets.
    All HDR10 modes disable the factory dark-lift curve (entry 0 raised from 8 to 18),
    matching TB400's bypass path to eliminate raised black glow.
    SDR Dark Boost and Dolby Vision calibration stay unchanged.""",
}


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
    chk("two_targets", tuple(plan.TARGETS) == ("DUAL", "V12"))
    chk("dual_base_patches",
        at(0x380D3F, 3) == bytes.fromhex("20c3bc")
        and at(0x38190F) == bytes.fromhex("80018001"))

    if target == "DUAL":
        chk("original_dual_white_point",
            abs(wx - 0.3150) < 1e-4 and abs(wy - 0.3350) < 1e-4,
            f"HDR Auto white point = ({wx:.4f}, {wy:.4f})")
        chk("original_dual_gamma_branch", at(0x2935B9) == bytes.fromhex("d46700ca"))
        chk("original_dual_colour_path", at(0x2956CE) == bytes.fromhex("e41e8d14"))
        chk("original_dual_bk1a_branch", at(0x38EE94) == plan.V12_BK1A_OLD)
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
        chk("v12_bk1a_disabled_in_hdr10",
            at(0x38EE94) == plan.V12_BK1A_NEW,
            "0x38EE94 patched to b.j 0x38eeea (disable SC_BK1A in all HDR10 modes)")
        chk("v10_to_v12_three_sectors",
            plan.WRITES["V12"]["V10"] == (0x10000, 0x14C000, 0x1D0000))
        chk("dual_v12_cross_flash",
            plan.WRITES["V12"]["DUAL"] == plan.WRITES["DUAL"]["V12"])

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
    print("\nOFFLINE CHECK  |  No display access")
    print(f"  File       {path.name}")
    print(f"  Source     {plan.SOURCE_LABELS[source]}")
    print(f"  Target     {TARGET_NAMES[target]}")
    match = "Exact 8 MiB image" if exact else f"First {flash.PREFIX_SIZE:,} bytes only"
    print(f"  Match      {match}")
    if not exact:
        print("  The remaining bytes differ. The updater leaves that region untouched.")
        repair.require(allow_tail, "Use --check-backup for a prefix compatibility check.")
    if source == target:
        print("The checked firmware already matches the target. No changes proposed.")
        return 0
    item = next(item for item in plan.PLANS[target] if item.source_prefix_sha == digest)
    candidate = item.build(image if exact else prefix)
    expected = plan.TARGETS[target]["sha" if exact else "prefix_sha"]
    repair.require(repair.sha(candidate) == expected, "Offline candidate fingerprint mismatch.")
    print("Offline candidate verified." if exact else "Offline candidate prefix verified.")
    print(f"SHA-256 ({'image' if exact else 'prefix'})\n  {expected}")
    return 0


def select_target(value=None):
    if value:
        return value.upper()
    choices = {str(number): target for number, target in enumerate(plan.TARGET_LABELS, 1)}
    print(f"\n{TITLE}")
    print("-" * 72)
    print("V12 adds the HDR10 true-black fix on top of V10 (V11 was a selector-only release).")
    for number, target in choices.items():
        print(f"\n[{number}] {TARGET_NAMES[target]}  |  {TARGET_DETAILS[target]}")
    print("\nDolby Vision calibration stays unchanged with either option.")
    print("Both options install modified firmware. Neither restores factory firmware.")
    print("No automatic backup. Selecting a version does not write firmware.\n")
    try:
        answer = input("Choose 1 or 2, or press Enter to exit > ").strip()
    except EOFError:
        return None
    return choices.get(answer)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-full", action="store_true",
                      help=f"Check the first {flash.PREFIX_SIZE:,} firmware bytes without writing.")
    mode.add_argument("--check", action="store_true",
                      help=f"Read {len(plan.AUDIT_SECTORS)} sectors twice without writing.")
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
    isp_route.add_arguments(parser)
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

    route = isp_route.select(args)
    if args.target:
        print(f"{TITLE}\n{TARGET_NAMES[target]}  |  {TARGET_DETAILS[target]}")
        if target == "V12":
            print(f"    {BRIGHTNESS_DETAILS}")
    labels = {entry["prefix_sha"]: name if name.startswith("V") else plan.SOURCE_LABELS[name]
              for name, entry in plan.SOURCES.items()}
    return flash.interactive_update(plan.UPDATES[target], TARGET_NAMES[target],
                                    route=route, check=args.check, full_check=args.check_full,
                                    source_labels=labels)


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
