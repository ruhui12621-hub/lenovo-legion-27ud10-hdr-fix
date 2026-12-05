"""Neutralize six-axis saturation on an installed 27UD-10 HDR dimming repair."""

import argparse
import struct
from pathlib import Path

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair


SATURATION_LOAD = 0x38DB5A - repair.RUNTIME_BASE
OLD_INSTRUCTION = bytes.fromhex('10e700')
NEUTRAL_INSTRUCTION = bytes.fromhex('50e032')
COMPRESSED_OFFSET = 0x14B7D8
SOURCE_WINDOW_SHA = 'f01d76ed061f317de61722b5cce94286ed3fb61a9a90e954674340a468514a8c'
# Equal-length DEFLATE rewrite for the original Huffman block.
NEUTRAL_COMPRESSED = bytes.fromhex(
    '30e2bc75a4caf27bc61a8e6f0e999ca7549638c63a8a2919ad324c674a4219d3'
    '70c63482313dc198648ce949956526630d8ab00e617282999ca18c3584310d63'
    '4c51384625639a8a0367e288994c49b4c89a648ed93a2c21d2c1c1ed8d1c3ede'
    '3a3e32277462e8daf1562632276862b072bc352c32276a6240e4fb1608e77440'
    'f1b47492b261aab26b2af6bcc4b8d1ca5b5345117ecd27d9d9d82a2e470247be'
    '3a073d966edb0a995238abd65da7c7eb6d0b21d30fcedc7527a89a605b2464fa'
    '83eea02e93aa3bb676426600e840ea54546db3b51a320341975337992ad9b71e'
    'c3029633097aafeda307ceb7b643e6efa0f7da5acad25b8b207332f45e7b8ab2'
    'f4d678c87c067aaf7d87b294f900329f85de6b3594a5cc1ac87c0e7aaf8da22c'
    '651a0836b57dbb93fbbfb57178ec8ce18ad9918a39fb9eab933ff801b0ce6700'
    '73372e53e632e77099c771a69e32973982cb3c8133b750e676d948263077238e'
    '32b7eb3c97f911ce8ca0cced3a443281397307656e178ee9cff76eaea41d6d99'
    '0b99a477f351dad19670c824bd9bb7d38e36b7e24cae'
)
WRITE_ORDER = (0x14B000, 0x1D0000, 0x10000)
AUDIT_SECTORS = tuple(sorted(set(flash.READ_SECTORS) | {0x14A000, 0x14B000, 0x14C000}))
TARGET_PREFIX_SHA = 'b06b23d1093ac36a83784c1fc5f3f7ba9f9a7c0b7190d981275697d4ffe995fc'
TARGET_IMAGE_SHA = '7935e79c6d5edb2ad88445f3fbd6559bdf0c28d1c8a817ebceb396fba828161c'


def build(installed):
    repair.require(len(installed) in (flash.PREFIX_SIZE, repair.SIZE)
                   and repair.sha(installed[:flash.PREFIX_SIZE]) == flash.CANDIDATE_PREFIX_SHA,
                   'The source must match the installed HDR dimming repair.')
    repair.validate_known_checksums(installed)
    end = COMPRESSED_OFFSET + len(NEUTRAL_COMPRESSED)
    repair.require(repair.sha(installed[COMPRESSED_OFFSET:end]) == SOURCE_WINDOW_SHA,
                   'The original compressed window differs.')
    before = repair.inflate(installed)
    dimming = repair.CALL - repair.RUNTIME_BASE
    repair.require(before[dimming:dimming + len(repair.SKIP_CALL)] == repair.SKIP_CALL,
                   'The existing dimming patch is missing.')
    repair.require(before[SATURATION_LOAD:SATURATION_LOAD + len(OLD_INSTRUCTION)] == OLD_INSTRUCTION,
                   'The original saturation load differs.')

    candidate = bytearray(installed)
    candidate[COMPRESSED_OFFSET:end] = NEUTRAL_COMPRESSED
    expected = before[:SATURATION_LOAD] + NEUTRAL_INSTRUCTION + before[SATURATION_LOAD + len(OLD_INSTRUCTION):]
    repair.require(repair.inflate(candidate) == expected,
                   'Inflated firmware differs outside the saturation load.')
    struct.pack_into('<I', candidate, repair.MAIN_CRC,
                     repair.mstar_crc32(candidate[repair.MAIN_START:repair.MAIN_END]))
    struct.pack_into('>I', candidate, repair.PACKAGE_CRC,
                     repair.mstar_crc32(candidate[:repair.PACKAGE_CRC]))
    repair.validate_known_checksums(candidate)
    repair.require(repair.sha(candidate[:flash.PREFIX_SIZE]) == TARGET_PREFIX_SHA,
                   'The modified firmware differs from the validated image.')
    return bytes(candidate)


NEUTRAL_UPDATE = flash.FlashUpdate(
    name='hdr-neutral-saturation', source_sha=flash.CANDIDATE_SHA, target_sha=TARGET_IMAGE_SHA,
    source_prefix_sha=flash.CANDIDATE_PREFIX_SHA, target_prefix_sha=TARGET_PREFIX_SHA,
    source_audit_sha='89b9783d9a8f0578ed965f8af82c48f9a7bf02e0a8045443f7e2ca8f29655112',
    target_audit_sha='dd11046d0b6f94c99ea193cd40a24ae00d401dc913775e71398f3966e291a4f1',
    write_order=WRITE_ORDER, audit_sectors=AUDIT_SECTORS, build=build,
    audit_mismatch='The live Flash does not match the installed HDR dimming repair or the installed neutral update.',
)


def build_from_reference(path):
    """Build the saturated-to-neutral update from either recognized full reference."""
    image = path.read_bytes()
    repair.require(len(image) == repair.SIZE, 'Expected a complete 8 MiB firmware image.')
    digest = repair.sha(image)
    if digest == repair.BASE_SHA:
        repair.validate_known_checksums(image)
        image = repair.build(image)
        digest = repair.sha(image)
    repair.require(digest == flash.CANDIDATE_SHA,
                   'Use the original reference dump or the exact image with the dimming repair installed.')
    candidate = build(image)
    repair.require(repair.sha(candidate) == TARGET_IMAGE_SHA, 'Full candidate hash differs.')
    return candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('--candidate', type=Path, help='Save the verified offline image to a new file.')
    args = parser.parse_args()
    candidate = build_from_reference(args.reference)
    if args.candidate is not None:
        repair.write_new(args.candidate, candidate)
    print(f'Candidate firmware SHA-256 {repair.sha(candidate)}')


if __name__ == '__main__':
    main()
