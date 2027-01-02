"""Exercise every selectable source -> target flash path for dual-v1.0.1 and V12
in an in-memory SPI Flash. No monitor or hardware is accessed.
"""
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(REPO / "src"), str(HERE)]

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import flash_select as plan

PAGE, SECTOR = flash.PAGE, flash.SECTOR


class SimFlash:
    def __init__(self, image, target):
        self.mem = bytearray(image)
        self.update = plan.UPDATES[target]
        self.armed = False
        self.mutation_attempted = False
        self.erases = []
        self.programs = []
        self.edid_bytes = b"Select-SIM-EDID".ljust(256, b"\0")

    def edid(self):
        return self.edid_bytes

    def enter_isp(self):
        pass

    def exit_isp(self):
        pass

    def read_sector(self, address):
        repair.require(0 <= address and address + SECTOR <= flash.PREFIX_SIZE,
                       f"Read outside prefix at 0x{address:06x}")
        return bytes(self.mem[address:address + SECTOR])

    def read_page(self, address):
        return bytes(self.mem[address:address + PAGE])

    def probe_chunk_transport(self, reference):
        pass

    def probe_write_latch(self):
        pass

    def erase_sector(self, address):
        repair.require(address in self.update.write_order,
                       f"Erase outside selected plan: 0x{address:06x}")
        self.mutation_attempted = True
        self.erases.append(address)
        self.mem[address:address + SECTOR] = b"\xff" * SECTOR

    def program_chunk(self, address, data):
        repair.require(address % flash.CHUNK == 0 and len(data) == flash.CHUNK
                       and address // SECTOR * SECTOR in self.update.write_order,
                       f"Program outside selected plan: 0x{address:06x}")
        self.mutation_attempted = True
        self.programs.append(address)
        self.mem[address:address + len(data)] = data


def run(image, target, apply):
    link = SimFlash(image, target)
    events = []

    def log(event, **details):
        events.append(event)

    original_verify = flash.verify_device
    flash.verify_device = lambda link, log: None
    try:
        edid, outcome = flash.run_session(link, apply, log, settle=lambda _: None)
    finally:
        flash.verify_device = original_verify
    return link, outcome, edid, events


def source_images():
    images = {}
    for source in plan.SOURCES:
        filename = plan.TARGET_FILES.get(source, f"firmware-{source.lower()}.bin")
        image = (HERE / filename).read_bytes()
        repair.require(repair.sha(image) == plan.SOURCES[source]["sha"], source)
        images[source] = image
    return images


def main():
    if not __debug__:
        raise SystemExit("Run with Python assertions enabled.")
    images = source_images()
    targets = {target: plan.load_candidate(target) for target in plan.TARGETS}
    assert tuple(targets) == ("DUAL", "V12")
    assert set(images) == {
        "FACTORY", "DIMMING", "DUAL", "GAMMAV2",
        "V3", "V4", "V5", "V6", "V7", "V8", "V9", "V10", "V12",
    }
    report = {"cases": {}, "chain": [], "all_passed": False}
    passed = True

    for target in plan.TARGETS:
        for source, image in images.items():
            for apply in (False, True):
                is_self = source == target
                tag = f"{target}<-{source}/{'apply' if apply else 'check'}"
                link, outcome, edid, events = run(image, target, apply)
                expected = ("already_repaired" if is_self else
                            ("repair_written_and_verified" if apply else "read_only_checks_passed"))
                expected_erases = () if is_self else plan.WRITES[target][source]
                checks = {
                    "outcome": outcome == expected,
                    "edid": edid == link.edid_bytes,
                    "erase_order": tuple(link.erases) == expected_erases if apply else link.erases == [],
                    "prefix": (bytes(link.mem[:flash.PREFIX_SIZE]) == targets[target][:flash.PREFIX_SIZE]
                               if apply else True),
                    "suffix_unchanged": bytes(link.mem[flash.PREFIX_SIZE:]) == image[flash.PREFIX_SIZE:],
                    "readback_logged": "all_sectors_verified" in events if apply and not is_self else True,
                }
                ok = all(checks.values())
                passed &= ok
                report["cases"][tag] = {
                    "outcome": outcome, "erased_sectors": [hex(a) for a in link.erases],
                    "programmed_chunks": len(link.programs), "checks": checks, "passed": ok,
                }
                print(f"{'PASS' if ok else 'FAIL'} {tag}: {outcome}; "
                      f"{len(link.erases)} erase(s)", flush=True)
                if not ok:
                    raise AssertionError((tag, checks))

    # Upgrade V10 -> V12 and switch repeatedly between V12 and Dual v1.0.1.
    current = images["V10"]
    for target in ("V12", "DUAL", "V12", "DUAL", "V12"):
        link, outcome, _, _ = run(current, target, True)
        assert outcome == "repair_written_and_verified", (target, outcome)
        assert bytes(link.mem[:flash.PREFIX_SIZE]) == targets[target][:flash.PREFIX_SIZE]
        current = bytes(link.mem)
        report["chain"].append({"target": target, "outcome": outcome,
                                "prefix_sha256": repair.sha(current[:flash.PREFIX_SIZE])})
        print(f"PASS chain -> {target}", flush=True)

    # An unknown fingerprint must stop before any erase, even in apply mode.
    unknown = bytearray(images["FACTORY"])
    unknown[plan.AUDIT_SECTORS[1]] ^= 1
    rejected_targets = []
    for target in plan.TARGETS:
        link = SimFlash(unknown, target)
        original_verify = flash.verify_device
        flash.verify_device = lambda link, log: None
        try:
            try:
                flash.run_session(link, True, lambda *a, **k: None, settle=lambda _: None)
            except RuntimeError:
                rejected = True
            else:
                rejected = False
        finally:
            flash.verify_device = original_verify
        assert rejected and not link.mutation_attempted and not link.erases and not link.programs
        rejected_targets.append(target)
        print(f"PASS unknown source rejected without write: {target}", flush=True)
    report["unknown_source_rejected_without_write"] = rejected_targets

    report["all_passed"] = passed
    out = HERE / "verification-v12-flash-select.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nALL SELECTABLE FLASH SIMULATIONS PASSED -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
