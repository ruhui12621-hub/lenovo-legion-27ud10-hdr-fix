"""Verify the exact offline candidate with the existing AEON harness and a Flash fault model."""

import argparse
import itertools
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mst9u6_hdr_repair as repair


def verify_callbacks(original, candidate):
    import runtime_fixtures as fw

    cases = []
    for label, image in (('reference', original), ('candidate', candidate)):
        fw.IMAGE = image[repair.MAIN_START:repair.DEFLATE_START] + repair.inflate(image)
        fw.test_tick_period()
        for name, preset in (('HDR Photo', 1), ('TB400', 4)):
            cpu, wire, edges = fw.display_fixture(preset)
            writes = []
            for second in range(1, 2702):
                wire.clear()
                edges.clear()
                fw.run_sampled_second(cpu)
                assert cpu.r[1] == fw.STACK
                assert cpu.lb(fw.SETTINGS + 0x9D) == preset
                assert cpu.lh(fw.HDR_INPUT) & 1
                if wire:
                    assert edges == ['start', 'stop']
                    writes.append((second, fw.gain_word(wire)))
                else:
                    assert not edges
            expected = [] if label == 'candidate' else [
                (2400 + step, ((255 - step) * 1023 + 127) // 255)
                for step in range(1, 112)
            ]
            assert writes == expected, (label, name, writes)
            cases.append({'image': label, 'preset': name, 'seconds': 2701,
                          'dimming_writes': len(writes), 'first': next(iter(writes), None),
                          'last': next(iter(reversed(writes)), None)})
            print(f'{label} / {name}: {len(writes)} dimming writes in 2701 simulated seconds',
                  flush=True)

    fw.test_panel_profiles()
    fw.test_same_preset_reset_to_panel()
    fw.test_independent_power_preference()
    fw.test_idle_hdr()
    fw.test_temperature_waits()

    fw.IMAGE = original[repair.MAIN_START:repair.DEFLATE_START] + repair.inflate(original)
    fw.test_guards()
    fw.test_before_ramp()
    fw.test_during_ramp()
    fw.test_after_completed_ramp()
    fw.test_thirty_minute_refresh_schedule()
    fw.test_hdr_configuration()
    fw.test_brightness_command()
    return {'timed_callbacks': cases, 'normal_gain_and_profiles': 'pass',
            'same_preset_reset': 'pass', 'oled_maintenance_fixtures': 'pass',
            'original_firmware_reset_and_guard_cases': 'pass',
            'full_board_boot_emulated': False}


def verify_interrupted_updates(original, candidate):
    sectors = sorted({int(window['sector'], 16) for window in repair.plan(original, candidate)})
    outcomes = {}
    orders = []

    def examine(image):
        key = repair.sha(image)
        if key not in outcomes:
            try:
                repair.validate_known_checksums(image)
                outcomes[key] = 'known CRC32 fields pass'
            except RuntimeError as error:
                outcomes[key] = str(error)
        return outcomes[key]

    assert examine(original) == examine(candidate) == 'known CRC32 fields pass'
    for order in itertools.permutations(sectors):
        image = bytearray(original)
        trace = []
        for offset in order:
            end = offset + repair.SECTOR
            image[offset:end] = b'\xff' * repair.SECTOR
            erased = examine(image)
            image[offset:offset + repair.PAGE] = candidate[offset:offset + repair.PAGE]
            first_page = examine(image)
            image[offset:end] = candidate[offset:end]
            complete = examine(image)
            assert erased != 'known CRC32 fields pass'
            trace.append({'sector': f'0x{offset:06x}', 'after_erasing': erased,
                          'after_one_page': first_page, 'after_sector_complete': complete})
        assert image == candidate and complete == 'known CRC32 fields pass'
        orders.append(trace)
    return {'scope': '4 KiB sector erase and first 256-byte page snapshots, known CRC32 fields only',
            'orders': orders, 'hardware_recovery_tested': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with Python assertions enabled.')
    original = repair.load_reference(args.reference)
    candidate = args.candidate.read_bytes()
    repair.require(candidate == repair.build(original), 'Candidate differs from the audited build.')
    try:
        emulation = verify_callbacks(original, candidate)
    except ModuleNotFoundError as error:
        if error.name not in ('aeonemu', 'aeondis'):
            raise
        parser.error('Set PYTHONPATH to the pinned AEON tools directory. See docs/research-record.md.')
    report = {'reference_sha256': repair.BASE_SHA, 'candidate_sha256': repair.sha(candidate),
              'emulation': emulation,
              'flash_interruption_model': verify_interrupted_updates(original, candidate)}
    repair.write_new(args.report, (json.dumps(report, indent=2) + '\n').encode('utf-8'))
    print(f'Wrote {args.report}')


if __name__ == '__main__':
    main()
