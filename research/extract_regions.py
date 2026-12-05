"""Extract the verified main image, early Flash, tail, and AEON runtime for analysis."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import mst9u6_hdr_repair as repair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('backup', type=Path)
    parser.add_argument('directory', type=Path, help='New output directory for local analysis files.')
    args = parser.parse_args()
    image = repair.load_reference(args.backup)
    runtime = repair.inflate(image)
    args.directory.mkdir()
    outputs = {
        'flash-head.bin': image[:0x40000],
        'main-image.bin': image[repair.MAIN_START:repair.MAIN_END],
        'tail-image.bin': image[repair.MAIN_END:repair.PACKAGE_CRC],
        'aeon-loaded-at-0x200000.bin': image[repair.MAIN_START:repair.DEFLATE_START] + runtime,
    }
    for filename, data in outputs.items():
        repair.write_new(args.directory / filename, data)
        print(f'{filename} {len(data)} bytes SHA-256 {repair.sha(data)}')


if __name__ == '__main__':
    main()
