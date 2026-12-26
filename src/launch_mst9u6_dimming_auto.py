"""Install the factory-based HDR dimming and HDR Auto brightness patches."""

import argparse
from pathlib import Path
import sys

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
from mst9u6_hdr_dimming_auto import DUAL_UPDATE, build_offline


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--check-full', action='store_true', help='Read the full prefix without writing.')
    modes.add_argument('--check', action='store_true', help='Run the read-only Flash audit.')
    modes.add_argument('--verify-reference', type=Path, metavar='IMAGE',
                       help='Build and verify the dual-patch image from an exact supported 8 MiB image.')
    modes.add_argument('--licenses', action='store_true', help='Print bundled third-party notices.')
    parser.add_argument('--version', action='version', version='Lenovo 27UD-10 HDR Dimming and Auto Bright 1.0.1')
    args = parser.parse_args(argv)
    if args.licenses:
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
        for path in sorted((root / 'licenses').glob('*.txt')):
            print(path.read_text(encoding='utf-8', errors='replace'))
        return 0
    if args.verify_reference is not None:
        candidate = build_offline(args.verify_reference.read_bytes())
        print(f'Offline candidate verified. SHA-256 {repair.sha(candidate)}')
        return 0

    repair.require(sys.platform == 'win32', 'Monitor access requires Windows with AMD ADL.')
    print('Lenovo 27UD-10 HDR Dimming and Auto Bright')
    print('Installs the dimming repair and the bright HDR Auto profile on the factory-based firmware.')
    print('Upgrading from HDR Auto Bright restores the factory TB400, saturation, and Movie Gamma settings.')
    print('Use direct HDMI from the supported AMD GPU. Close HDRReset and other monitor tools.')
    print('The read-only check briefly interrupts the display.')
    labels = {plan.source_prefix_sha: plan.name for plan in DUAL_UPDATE.alternates}
    labels[DUAL_UPDATE.source_prefix_sha] = 'Factory'
    return flash.interactive_update(DUAL_UPDATE, 'Dual v1.0.1', check=args.check,
                                    full_check=args.check_full, source_labels=labels)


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
