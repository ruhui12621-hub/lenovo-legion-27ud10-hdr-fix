"""Windows flasher for the Lenovo 27UD-10 firmware-v5 (HDR Auto yellow cast fix).

The 8 MiB candidate is bundled inside the single-file EXE. Supported sources:
factory firmware, dual-v1.0.1, gamma-v2, v3, or v4. All converge on the same image.
Nothing is written until you type APPLY after a read-only audit.

v5 keeps every earlier patch and adds the real fix. When factory calibration
data is present, the HDR configuration routine sent HDR Auto (picture mode 0)
down the panel calibration path (native, warm white point) because a
picture-mode check underflows: `mode - 1` becomes 0xFF for mode 0. The call at
runtime 0x2956CE is retargeted so HDR Auto uses the same static panel setup
as Game. The later Game preset reload remains separate.
"""

import argparse
import json
import os
import struct
import sys
from datetime import datetime
from pathlib import Path

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import flash_v5 as plan


def resource_root():
    base = getattr(sys, '_MEIPASS', None)
    return Path(base) if base else Path(__file__).resolve().parent


def show_licenses():
    notices = sorted((resource_root() / 'licenses').glob('*.txt'))
    for path in notices:
        print(f'\n--- {path.stem} ---\n{path.read_text(encoding="utf-8", errors="replace")}')
    if not notices:
        print('Third-party notices are bundled in the Windows executable.')
    return 0


def self_test():
    """Verify the bundled image, fingerprints and patches. No monitor access."""
    image = plan.load_candidate()
    full = image[repair.MAIN_START:repair.DEFLATE_START] + repair.inflate(image)
    table = plan.resource(plan.TABLE_NAME).read_bytes()
    checks = []

    def chk(name, ok, detail=''):
        checks.append((name, bool(ok), detail))

    # white point: runtime 0x25D138 (HDR Auto) must now equal 0x25D15E (HDR Game)
    auto = full[0x25D138 - 0x200000:0x25D138 - 0x200000 + 0x26]
    game = full[0x25D15E - 0x200000:0x25D15E - 0x200000 + 0x26]
    wx = struct.unpack_from('<f', auto, 0x1E)[0]
    wy = struct.unpack_from('<f', auto, 0x22)[0]

    chk('sha256', repair.sha(image) == plan.TARGET_SHA, plan.TARGET_SHA[:16] + '...')
    chk('prefix_sha256', repair.sha(image[:flash.PREFIX_SIZE]) == plan.TARGET_PREFIX_SHA)
    chk('audit_sha256', plan.audit_sha(image) == plan.TARGET_AUDIT_SHA)
    chk('mstar_crc32', True, 'validated by load_candidate')
    chk('7_gamma_tables',
        len(table) == 0x140 and all(image[a:a + 0x140] == table for a in plan.TABLE_OFFSETS),
        f'{len(plan.TABLE_OFFSETS)} x 0x140 bytes')
    chk('forced_fallback_branch',
        full[0x2935B9 - 0x200000:0x2935BD - 0x200000] == bytes.fromhex('d4670022'))
    chk('ct_gain_neutral_branch',
        full[0x293174 - 0x200000:0x293178 - 0x200000] == bytes.fromhex('d4e30022'))
    chk('ct_colourmap_neutral_branch',
        full[0x3ABB60 - 0x200000:0x3ABB64 - 0x200000] == bytes.fromhex('d0e03796'))
    chk('hdr_auto_bright_profile',
        full[0x380D3F - 0x200000:0x380D42 - 0x200000] == bytes.fromhex('20c3bc'))
    chk('no_40min_dimming',
        full[0x38190F - 0x200000:0x381913 - 0x200000] == bytes.fromhex('80018001'))
    chk('hdr_auto_white_point',
        auto == game and abs(wx - 0.3265) < 1e-4 and abs(wy - 0.3310) < 1e-4,
        f'HDR Auto white point = ({wx:.4f}, {wy:.4f})')
    chk('hdr_auto_game_path_call',
        full[0x2956CE - 0x200000:0x2956D2 - 0x200000] == plan.V5_CALL_BYTES
        and full[0x29D4BC - 0x200000:0x29D4C0 - 0x200000] == bytes.fromhex('98 61 85 29'),
        'jal 0x389D58 -> jal 0x29D4BC (returns 1)')
    chk('audit_sectors', len(plan.AUDIT_SECTORS) == 23, f'{len(plan.AUDIT_SECTORS)} sectors')
    chk('write_orders',
        plan.WRITE_V4 == (0xD1000, 0x10000, 0x1D0000)
        and plan.WRITE_V3 == (0x9D000, 0xD1000, 0x10000, 0x1D0000)
        and len(plan.WRITE_FACTORY) == 8 and len(plan.WRITE_DUAL) == 7
        and len(plan.WRITE_GAMMAV2) == 6)

    for name, ok, detail in checks:
        print(f'  {"PASS" if ok else "FAIL"}  {name}  {detail}')
    passed = all(ok for _, ok, _ in checks)
    print(f'Self-test: {"PASS" if passed else "FAIL"} | bundled SHA-256 {plan.TARGET_SHA}')
    return 0 if passed else 1


def verify_reference(path):
    """Build and verify the candidate offline from an exact 8 MiB image."""
    image = path.read_bytes()
    repair.require(len(image) == repair.SIZE, 'The reference must be an exact 8 MiB image.')
    for item in plan.PLANS:
        if repair.sha(image[:flash.PREFIX_SIZE]) == item.source_prefix_sha:
            candidate = item.build(image)
            repair.require(repair.sha(candidate) == plan.TARGET_SHA,
                           'The offline build differs from the bundled candidate.')
            print(f'Offline candidate verified. Source: {item.name}.')
            print(f'SHA-256 {repair.sha(candidate)}')
            return 0
    print('Unsupported source image. Expected factory, dual-v1.0.1, gamma-v2, v3, or v4.',
          file=sys.stderr)
    return 1


def run_core(operation):
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    logs = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'Lenovo27UD10HDRFix' / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    journal = logs / f'v5-{operation}-{stamp}.jsonl'
    try:
        flash.main([operation, '--journal', str(journal)], update=plan.V4_UPDATE)
    except (OSError, RuntimeError, KeyboardInterrupt) as error:
        print(f'Stopped. {error or type(error).__name__}')
        print(f'Journal: {journal}')
        if journal.is_file() and '"isp_reset_withheld"' in journal.read_text(encoding='utf-8'):
            print('Keep the monitor powered and connected. Save the journal before taking further action.')
        return None
    records = [json.loads(line) for line in journal.read_text(encoding='utf-8').splitlines()]
    return records[-1]['outcome'] if records and records[-1]['event'] == 'complete' else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Read-only Flash audit (no writes).')
    mode.add_argument('--verify-reference', type=Path, metavar='IMAGE',
                      help='Build and verify the candidate offline from an exact 8 MiB image.')
    mode.add_argument('--self-test', action='store_true',
                      help='Verify the bundled firmware and constants without a monitor.')
    mode.add_argument('--licenses', action='store_true', help='Print bundled third-party notices.')
    parser.add_argument('--version', action='version',
                        version=f'Lenovo 27UD-10 HDR Auto Flasher {plan.VERSION}')
    args = parser.parse_args(argv)

    if args.licenses:
        return show_licenses()
    if args.self_test:
        return self_test()
    if args.verify_reference is not None:
        return verify_reference(args.verify_reference)

    repair.require(sys.platform == 'win32', 'Monitor access requires Windows with AMD ADL.')
    print(f'Lenovo 27UD-10 HDR Auto flasher {plan.VERSION}')
    print('HDR Auto uses static panel tables and the same panel white point as Game.')
    print('Auto keeps the panel LUT. Game later reloads its own Gamma preset.')
    print('Keeps the gamma-v2, v3 and v4 patches. Supported sources: factory, dual-v1.0.1,')
    print('gamma-v2, v3, or v4.')
    print('Use direct HDMI from the supported AMD GPU. Close HDRReset and other monitor tools.')
    print('The read-only check briefly interrupts the display.')
    outcome = run_core('check')
    if outcome == 'already_repaired':
        print('The audited Flash sectors already match the v5 update.')
        return 0
    if outcome != 'read_only_checks_passed':
        return 1
    print('Read-only audit passed for a supported source firmware.')
    if args.check:
        return 0

    print()
    print('WARNING: this update erases 3 sectors from v4, 4 from v3, 6 from gamma-v2,')
    print('7 from dual-v1.0.1, or 8 from factory firmware. A failed or interrupted write')
    print('can brick the monitor. The tool saves no recovery image.')
    print('Keep the computer and monitor powered and the HDMI cable connected.')
    try:
        answer = input('Type APPLY to proceed, or press Enter to exit: ').strip()
    except EOFError:
        return 0
    if answer != 'APPLY':
        print('Exited without writing firmware.')
        return 0

    outcome = run_core('apply')
    if outcome == 'repair_written_and_verified':
        print('v5 update written and verified. The same EDID returned after ISP exit.')
        return 0
    if outcome == 'already_repaired':
        print('The audited Flash sectors already match the v5 update.')
        return 0
    return 1


if __name__ == '__main__':
    try:
        status = main()
    except (OSError, RuntimeError, KeyboardInterrupt) as error:
        print(f'Stopped. {error or type(error).__name__}', file=sys.stderr)
        status = 1
    if len(sys.argv) == 1:
        try:
            input('Press Enter to close.')
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(status)
