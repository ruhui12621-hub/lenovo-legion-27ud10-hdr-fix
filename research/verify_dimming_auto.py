"""Verify the dual patch with the bundled AEON and SPI Flash models."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'archive' / 'legacy-patches')]

import mst9u6_hdr_dimming_auto as dual
import mst9u6_hdr_repair as repair
from mst9u6_test_flash import SimulatedIsp, run
from verify_boot import run_loader
import runtime_fixtures as fw


def panel_profiles(image):
    fw.IMAGE = image[repair.MAIN_START:repair.DEFLATE_START] + repair.inflate(image)
    profiles = []
    for mode in range(5):
        cpu, wire, _ = fw.fixture(mode, 1)
        cpu.call(0x380CF6, 0, sp=fw.STACK, limit=500)
        assert wire[:4] == [0x60, 0, 0x1E, 0]
        profiles.append(wire[4])
    return profiles


def verify_flash(image, expected, write_order):
    link = SimulatedIsp(image)
    link.update = dual.DUAL_UPDATE
    assert run(link, False)[0] == 'read_only_checks_passed' and not link.writes
    status, events = run(link)
    assert status == 'repair_written_and_verified', status
    assert ('all_sectors_verified', {'count': 27}) in events
    assert tuple(address for opcode, address in link.writes if opcode == 0x20) == write_order
    assert link.data == expected
    writes = link.writes.copy()
    assert run(link)[0] == 'already_repaired' and link.writes == writes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, help='Exact prior HDR Auto Bright 8 MiB image.')
    parser.add_argument('--native', action='store_true', help='Execute the firmware inflater.')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with Python assertions enabled.')

    original = repair.load_reference(ROOT / 'research' / 'reference' / 'original-8m.bin')
    candidate = dual.build_offline(original)
    before, after = map(repair.inflate, (original, candidate))
    changed = {repair.RUNTIME_BASE + i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b}
    assert changed == {0x380D40, 0x380D41, *range(0x38190F, 0x381913)}
    assert panel_profiles(original) == [1, 0, 0, 0, 1]
    assert panel_profiles(candidate) == [0, 0, 0, 0, 1]
    for preset in (0, 1, 4):
        cpu, wire, _ = fw.display_fixture(preset)
        cpu.sh(fw.SECONDS, 2400)
        fw.run_sampled_second(cpu)
        assert not wire and cpu.lh(fw.GAIN) == 255
    verify_flash(original, candidate, dual.STOCK_UPDATE.write_order)
    verify_flash(repair.build(original), candidate, dual.DIMMING_UPDATE.write_order)
    if args.previous:
        previous = args.previous.read_bytes()
        assert dual.build_offline(previous) == candidate
        verify_flash(previous, candidate, dual.MIGRATION_ORDER)
    boot = run_loader(candidate, native=args.native, entry=0x257B, follow_ap_startup=True)
    assert boot['full_runtime_verified'] and boot['ap_startup_entered'] == '0x396fd0'
    print(f'Dual-patch offline verification passed. SHA-256 {repair.sha(candidate)}')


if __name__ == '__main__':
    main()
