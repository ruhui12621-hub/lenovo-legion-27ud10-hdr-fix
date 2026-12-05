"""Set HDR Photo, Movie, and Game six-axis saturation to neutral."""

import argparse
import sys
from pathlib import Path

import launch_mst9u6_repair as launcher
import mst9u6_hdr_repair as repair
from mst9u6_hdr_neutral import NEUTRAL_UPDATE, build_from_reference


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--check', action='store_true', help='Run the read-only Flash audit.')
    modes.add_argument('--verify-reference', type=Path, metavar='IMAGE',
                       help='Verify the complete update offline using a recognized 8 MiB reference.')
    modes.add_argument('--licenses', action='store_true', help='Print bundled third-party notices.')
    parser.add_argument('--version', action='version', version='Lenovo 27UD-10 HDR Neutral Saturation 0.1.0')
    args = parser.parse_args(argv)
    if args.licenses:
        return launcher.main(['--licenses'])
    if args.verify_reference is not None:
        candidate = build_from_reference(args.verify_reference)
        print(f'Offline candidate verified. SHA-256 {repair.sha(candidate)}')
        return 0

    repair.require(sys.platform == 'win32', 'Monitor access requires Windows with AMD ADL.')
    print('Lenovo 27UD-10 HDR Neutral Saturation')
    print('Requires the existing HDR dimming repair and direct HDMI from an AMD GPU.')
    print('Close HDRReset and other monitor tools. The read-only check can briefly interrupt the display.')
    status = launcher.run_core('check', None, update=NEUTRAL_UPDATE)
    if status == 'already_repaired':
        print('The audited Flash sectors already match the neutral saturation update.')
        return 0
    if status != 'read_only_checks_passed':
        return 1
    print('Read-only audit passed for the installed dimming repair.')
    if args.check:
        return 0

    print('Applying this firmware update erases and rewrites three Flash sectors.')
    print('A failed or interrupted write can brick the monitor. Keep power and HDMI connected.')
    try:
        answer = input('Type APPLY NEUTRAL to proceed, or press Enter to exit: ').strip()
    except EOFError:
        return 0
    if answer != 'APPLY NEUTRAL':
        print('Exited without writing firmware.')
        return 0

    status = launcher.run_core('apply', None, update=NEUTRAL_UPDATE)
    if status == 'repair_written_and_verified':
        print('Neutral saturation update written and verified.')
        return 0
    if status == 'already_repaired':
        print('The audited Flash sectors already match the neutral saturation update.')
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
