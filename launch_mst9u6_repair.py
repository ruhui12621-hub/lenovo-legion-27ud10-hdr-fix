"""Console and file-picker entry point for the 27UD-10 HDR firmware repair."""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair


def choose_backup():
    from tkinter import Tk, filedialog

    window = Tk()
    window.withdraw()
    try:
        selected = filedialog.askopenfilename(parent=window, title='Choose the original 8 MiB Flash backup',
                                              filetypes=[('Firmware backup', '*.bin'), ('All files', '*.*')])
    finally:
        window.destroy()
    return Path(selected) if selected else None


def log_directory():
    local = Path(os.environ.get('LOCALAPPDATA') or Path.home())
    logs = local / 'Lenovo27UD10HDRFix' / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    return logs


def run_core(operation, backup):
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    journal = log_directory() / f'{operation}-{stamp}.jsonl'
    argv = sys.argv
    try:
        sys.argv = [argv[0], operation, str(backup), '--journal', str(journal)]
        flash.main()
    except (OSError, RuntimeError, KeyboardInterrupt) as error:
        print(f'Stopped. {error or type(error).__name__}')
        print(f'Journal: {journal}')
        if journal.is_file() and '"isp_reset_withheld"' in journal.read_text(encoding='utf-8'):
            print('Keep the monitor powered and connected. Save the journal before taking further action.')
        return None
    finally:
        sys.argv = argv
    records = [json.loads(line) for line in journal.read_text(encoding='utf-8').splitlines()]
    return records[-1]['outcome'] if records and records[-1]['event'] == 'complete' else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backup', nargs='?', type=Path, help='Original 8 MiB SPI Flash backup.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='Read-only monitor check.')
    mode.add_argument('--verify-backup', action='store_true', help='Validate and build the candidate offline.')
    mode.add_argument('--licenses', action='store_true', help='Print bundled third-party license notices.')
    args = parser.parse_args()
    if args.licenses:
        notices = sorted((Path(__file__).resolve().parent / 'licenses').glob('*.txt'))
        for path in notices:
            print(f'\n--- {path.stem} ---\n{path.read_text(encoding="utf-8", errors="replace")}')
        if not notices:
            print('Bundled notices are available in the Windows executable.')
        return 0
    if args.verify_backup:
        if args.backup is None:
            parser.error('--verify-backup requires a path to the backup')
        candidate = repair.build(repair.load_reference(args.backup))
        repair.require(repair.sha(candidate) == flash.CANDIDATE_SHA, 'Candidate hash does not match.')
        print(f'Backup and offline patch verified. Candidate SHA-256 is {flash.CANDIDATE_SHA}.')
        return 0

    repair.require(sys.platform == 'win32', 'Monitor access requires Windows with AMD ADL.')
    print('Lenovo Legion Pro 27UD-10 HDR firmware repair')
    print('Close HDRReset and any other monitor control tools. The read-only check may briefly reconnect the monitor.')
    backup = args.backup or choose_backup()
    if backup is None:
        print('No backup selected. Flash was not erased or written.')
        return 0
    outcome = run_core('check', backup.resolve())
    if outcome == 'already_repaired':
        print('The audited Flash sectors already match the repair.')
        return 0
    if outcome != 'read_only_checks_passed':
        return 1
    if args.check:
        return 0

    print('\nRead-only check passed. Flashing erases three sectors and can leave this monitor unable to boot.')
    print('Keep the computer and monitor powered and the HDMI cable connected.')
    if input('Type APPLY and press Enter to flash, or press Enter to exit.\n> ').strip() != 'APPLY':
        print('Exited. Flash was not erased or written.')
        return 0
    outcome = run_core('apply', backup.resolve())
    if outcome == 'repair_written_and_verified':
        print('Programming and sector readback passed. The same EDID returned after ISP exit.')
        return 0
    return 0 if outcome == 'already_repaired' else 1


if __name__ == '__main__':
    status = 1
    try:
        status = main()
    except (EOFError, KeyboardInterrupt, OSError, RuntimeError) as error:
        print(f'Stopped. {error or type(error).__name__}')
    if len(sys.argv) == 1:
        try:
            input('\nPress Enter to close.')
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(status)
