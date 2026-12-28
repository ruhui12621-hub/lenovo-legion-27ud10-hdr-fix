"""Check the repair's fixed AMD HDMI route using EDID alone."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from isp_adl import AdlIspTransport
from mst9u6_hdr_repair import validate_edid


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    if sys.platform != 'win32':
        print('The ADL route check requires 64-bit Windows with AMD graphics drivers.', file=sys.stderr)
        return 1

    try:
        with AdlIspTransport() as transport:
            validate_edid(transport.read_edid())
    except (AttributeError, OSError, RuntimeError) as error:
        print(f'ADL route check failed: {error}', file=sys.stderr)
        return 1

    print('ADL route matched: LEN68CE with valid EDID on adapter 0 / display 4.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
