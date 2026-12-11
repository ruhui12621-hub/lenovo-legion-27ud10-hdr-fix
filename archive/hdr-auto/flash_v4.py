"""Flash plans for firmware-v4 (v3 + HDR Auto white point corrected).

Four supported source baselines converge on one 8 MiB image:

* factory firmware            -> 7 rewritten sectors
* installed dual-v1.0.1       -> 6 rewritten sectors
* installed gamma-v2          -> 5 rewritten sectors
* installed v3                -> 3 rewritten sectors (0x9D000 white point +
                                  re-CRC; the common next-step from v3)

The white-point table is in the uncompressed prefix, so v4 only changes one
extra data sector (0x9D000) beyond v3 — no DEFLATE re-encode.
"""

from dataclasses import replace
from pathlib import Path
import sys

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual


VERSION = '4.0.0'

TARGET_SHA = 'e415df66ceb875431c4148b8074093cbf6c952b344b9f6aa8cc213df82ccf3a4'
TARGET_PREFIX_SHA = '264164712846f0808a4f9ad19fef94d1c46f00889c2e8f9f1c73670c19ddb327'
TARGET_AUDIT_SHA = 'd5d1a804de7cbc5b4e30896761e17e3bd393d794ceaee0aea9c87b7d0e89f2b3'
FACTORY_AUDIT_SHA = '86d059e7c5e38645f1eeadcd04cc36495c807e5c20b778e56d6042402f988243'
DUAL_AUDIT_SHA = 'a0acee3c736a78923225875cda43a97ac75d007e217e4c2161404fb0ab949d64'
GAMMAV2_AUDIT_SHA = '90d7d1abbf9f31e346481e651226767220a15e146ab603e845b63d6bf159af14'
V3_AUDIT_SHA = '36af3cdefa23dff7920af5fc579cab04f8d3c3d999a19b35c76ccc48ec476e1d'

SECTOR = flash.SECTOR

# Data sectors first, CRC sectors last. v4 adds 0x9D000 (white point table).
WRITE_FACTORY = (0x145000, 0x43000, 0xD0000, 0x15C000, 0x9D000, 0x10000, 0x1D0000)
WRITE_DUAL = (0x43000, 0xD0000, 0x15C000, 0x9D000, 0x10000, 0x1D0000)
WRITE_GAMMAV2 = (0xD0000, 0x15C000, 0x9D000, 0x10000, 0x1D0000)
WRITE_V3 = (0x9D000, 0x10000, 0x1D0000)
AUDIT_SECTORS = tuple(sorted(set(flash.READ_SECTORS) | {
    address + delta
    for address in set(WRITE_FACTORY) | set(WRITE_DUAL) | set(WRITE_GAMMAV2) | set(WRITE_V3)
    for delta in (-SECTOR, 0, SECTOR)
}))

FIRMWARE_NAME = 'firmware-v4.bin'
TABLE_NAME = 'new_table.bin'
TABLE_OFFSETS = (0x431F7, 0x43344, 0x43484, 0x435C4, 0x43704, 0x43844, 0x43984)

# v3 fingerprints (source for the primary v3->v4 path)
V3_SHA = 'd9c1dffbf7808638728528c9e480d89518f4fc1a71a8c55771b93063f4b30bce'
V3_PREFIX_SHA = 'e42fb5ac197318744578f83db010c66506ae986453c59f0fcb1b4f8efd8f9237'

# gamma-v2 fingerprints (source for gamma-v2->v4)
GAMMAV2_SHA = 'aef16da81e90cb3ef8dbd780ede460e835ea72bdc8ee1bf24679b8486a340617'
GAMMAV2_PREFIX_SHA = '78e74fbbdcce2cb65de3382a7eaa30c8dee7f6ea2ae7e638512103d95abc26e3'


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
    return _build(image, GAMMAV2_PREFIX_SHA, WRITE_GAMMAV2)


def build_from_v3(image):
    return _build(image, V3_PREFIX_SHA, WRITE_V3)


FACTORY_UPDATE = flash.FlashUpdate(
    name='v4-from-factory', source_sha=repair.BASE_SHA, target_sha=TARGET_SHA,
    source_prefix_sha=flash.ORIGINAL_PREFIX_SHA, target_prefix_sha=TARGET_PREFIX_SHA,
    source_audit_sha=FACTORY_AUDIT_SHA, target_audit_sha=TARGET_AUDIT_SHA,
    write_order=WRITE_FACTORY, audit_sectors=AUDIT_SECTORS, build=build_from_factory,
    audit_mismatch=('Live Flash matches neither the factory firmware, the installed '
                    'dual-patch, the gamma-v2 update, the v3 update, nor the v4 candidate.'),
)

DUAL_UPDATE = replace(
    FACTORY_UPDATE, name='v4-from-dual',
    source_sha=dual.TARGET_SHA, source_prefix_sha=dual.TARGET_PREFIX_SHA,
    source_audit_sha=DUAL_AUDIT_SHA, write_order=WRITE_DUAL, build=build_from_dual,
)

GAMMAV2_UPDATE = replace(
    FACTORY_UPDATE, name='v4-from-gammav2',
    source_sha=GAMMAV2_SHA, source_prefix_sha=GAMMAV2_PREFIX_SHA,
    source_audit_sha=GAMMAV2_AUDIT_SHA, write_order=WRITE_GAMMAV2,
    build=build_from_gammav2,
)

V3_UPDATE = replace(
    FACTORY_UPDATE, name='v4-from-v3',
    source_sha=V3_SHA, source_prefix_sha=V3_PREFIX_SHA,
    source_audit_sha=V3_AUDIT_SHA, write_order=WRITE_V3, build=build_from_v3,
)

# Primary plan is the v3 path (current install); alternates cover the others.
V4_UPDATE = replace(FACTORY_UPDATE, name='v4',
                    alternates=(V3_UPDATE, GAMMAV2_UPDATE, DUAL_UPDATE))

PLANS = (FACTORY_UPDATE, DUAL_UPDATE, GAMMAV2_UPDATE, V3_UPDATE)
