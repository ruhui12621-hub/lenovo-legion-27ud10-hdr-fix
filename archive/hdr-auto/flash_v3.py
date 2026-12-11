"""Flash plans for the firmware-v3 (gamma-v2 + neutral colour temperature).

Three supported source baselines converge on one 8 MiB image:

* factory firmware            -> 6 rewritten sectors
* installed dual-v1.0.1       -> 5 rewritten sectors
* installed gamma-v2          -> 4 rewritten sectors (adds the colour-temp
                                  DEFLATE window 0x15C000 + re-CRC)

The candidate is bundled in the EXE. Each build() starts from the live/verified
source image, validates its fingerprint, and refuses to change any sector
outside that plan's write_order.
"""

from dataclasses import replace
from pathlib import Path
import sys

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual


VERSION = '3.0.0'

TARGET_SHA = 'd9c1dffbf7808638728528c9e480d89518f4fc1a71a8c55771b93063f4b30bce'
TARGET_PREFIX_SHA = 'e42fb5ac197318744578f83db010c66506ae986453c59f0fcb1b4f8efd8f9237'
TARGET_AUDIT_SHA = 'cc72032cf96e454a312dd9d6c5e4cf707c0e2a7edd32ee3672e8ed7e6601e7b5'
FACTORY_AUDIT_SHA = 'e96cbb772b74f5183fdae98dfee4f2557ea33a24a6130c884757f671a60e0840'
DUAL_AUDIT_SHA = '927968adfc6c912ecdb826d9b30b702746ef036caac107a74ae2e92fbcf3871f'
# gamma-v2 audit SHA (the immediately-prior release as an upgrade source),
# computed over v3's 19 audit sectors (incl. 0x15C000 and its neighbours).
GAMMAV2_AUDIT_SHA = '79d0f6a098fd1ebd7aad07e31937b7697cbc2cefd099cfc402f8ee5972e13891'

SECTOR = flash.SECTOR

# Data sectors first, CRC sectors last. v3 adds 0x15C000 (PATH A colour-space
# map DEFLATE window). Factory also rewrites 0x145000 (dual-patch DEFLATE).
WRITE_FACTORY = (0x145000, 0x43000, 0xD0000, 0x15C000, 0x10000, 0x1D0000)
WRITE_DUAL = (0x43000, 0xD0000, 0x15C000, 0x10000, 0x1D0000)
WRITE_GAMMAV2 = (0xD0000, 0x15C000, 0x10000, 0x1D0000)
AUDIT_SECTORS = tuple(sorted(set(flash.READ_SECTORS) | {
    address + delta
    for address in set(WRITE_FACTORY) | set(WRITE_DUAL)
    for delta in (-SECTOR, 0, SECTOR)
}))

FIRMWARE_NAME = 'firmware-v3.bin'
TABLE_NAME = 'new_table.bin'
TABLE_OFFSETS = (0x431F7, 0x43344, 0x43484, 0x435C4, 0x43704, 0x43844, 0x43984)


def resource(name):
    base = getattr(sys, '_MEIPASS', None)
    return (Path(base) if base else Path(__file__).resolve().parent) / name


def load_candidate():
    image = resource(FIRMWARE_NAME).read_bytes()
    repair.require(len(image) == repair.SIZE, 'Bundled firmware has the wrong size.')
    repair.require(repair.sha(image) == TARGET_SHA,
                   'Bundled firmware failed its SHA-256 integrity check.')
    repair.validate_known_checksums(image)
    return image


def audit_sha(image):
    return repair.sha(b''.join(image[a:a + SECTOR] for a in AUDIT_SECTORS))


def _build(image, source_prefix_sha, write_order):
    repair.require(len(image) in (flash.PREFIX_SIZE, repair.SIZE),
                   'The image must be a full 8 MiB dump or a 0x1D2000 Flash prefix.')
    repair.require(repair.sha(image[:flash.PREFIX_SIZE]) == source_prefix_sha,
                   'The live firmware does not match this upgrade path.')
    repair.validate_known_checksums(image)
    candidate = load_candidate()[:len(image)]
    changed = [a for a in range(0, len(image), SECTOR)
               if image[a:a + SECTOR] != candidate[a:a + SECTOR]]
    repair.require(all(a in write_order for a in changed),
                   'The candidate would modify a sector outside this plan.')
    expected = (TARGET_PREFIX_SHA if len(image) == flash.PREFIX_SIZE else TARGET_SHA)
    repair.require(repair.sha(candidate) == expected,
                   'The bundled candidate fingerprint does not match this input length.')
    return candidate


def build_from_factory(image):
    return _build(image, flash.ORIGINAL_PREFIX_SHA, WRITE_FACTORY)


def build_from_dual(image):
    return _build(image, dual.TARGET_PREFIX_SHA, WRITE_DUAL)


def build_from_gammav2(image):
    return _build(image, '78e74fbbdcce2cb65de3382a7eaa30c8dee7f6ea2ae7e638512103d95abc26e3',
                  WRITE_GAMMAV2)


FACTORY_UPDATE = flash.FlashUpdate(
    name='v3-from-factory', source_sha=repair.BASE_SHA, target_sha=TARGET_SHA,
    source_prefix_sha=flash.ORIGINAL_PREFIX_SHA, target_prefix_sha=TARGET_PREFIX_SHA,
    source_audit_sha=FACTORY_AUDIT_SHA, target_audit_sha=TARGET_AUDIT_SHA,
    write_order=WRITE_FACTORY, audit_sectors=AUDIT_SECTORS, build=build_from_factory,
    audit_mismatch=('Live Flash matches neither the factory firmware, the installed '
                    'dual-patch, the gamma-v2 update, nor the v3 candidate.'),
)

DUAL_UPDATE = replace(
    FACTORY_UPDATE, name='v3-from-dual',
    source_sha=dual.TARGET_SHA, source_prefix_sha=dual.TARGET_PREFIX_SHA,
    source_audit_sha=DUAL_AUDIT_SHA, write_order=WRITE_DUAL, build=build_from_dual,
)

GAMMAV2_UPDATE = replace(
    FACTORY_UPDATE, name='v3-from-gammav2',
    source_sha='aef16da81e90cb3ef8dbd780ede460e835ea72bdc8ee1bf24679b8486a340617',
    source_prefix_sha='78e74fbbdcce2cb65de3382a7eaa30c8dee7f6ea2ae7e638512103d95abc26e3',
    source_audit_sha=GAMMAV2_AUDIT_SHA, write_order=WRITE_GAMMAV2,
    build=build_from_gammav2,
)

# Primary plan is the gamma-v2 path (most likely current install); alternates
# cover factory and dual-v1.0.1.
V3_UPDATE = replace(FACTORY_UPDATE, name='v3',
                    alternates=(GAMMAV2_UPDATE, DUAL_UPDATE))

PLANS = (FACTORY_UPDATE, DUAL_UPDATE, GAMMAV2_UPDATE)
