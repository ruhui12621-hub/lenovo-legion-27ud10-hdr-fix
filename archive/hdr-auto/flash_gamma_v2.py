"""Flash plans for the gamma-v2 firmware, used by the single-file Windows EXE.

Two supported source baselines converge on one 8 MiB image:

* factory firmware            -> 5 rewritten sectors
* installed dual-v1.0.1       -> 4 rewritten sectors

The candidate image is bundled inside the EXE. Each build() call still starts
from the live/verified source image, validates its fingerprint and checksums,
and refuses to change any sector outside that plan's write_order.
"""

from dataclasses import replace
from pathlib import Path
import sys

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual


VERSION = '2.0.0'

TARGET_SHA = 'aef16da81e90cb3ef8dbd780ede460e835ea72bdc8ee1bf24679b8486a340617'
TARGET_PREFIX_SHA = '78e74fbbdcce2cb65de3382a7eaa30c8dee7f6ea2ae7e638512103d95abc26e3'
TARGET_AUDIT_SHA = 'f97ef6f0f9947eb11e53e29e6bce9c2daca764f9c5227137a893407137328654'
FACTORY_AUDIT_SHA = 'ab6cb607df82a999ca0d8bd7da7c28e5b8109fb94ec51265a74265bb4e9e7ffa'
DUAL_AUDIT_SHA = '49904cfe4afd2697c8459c09e5b08035ec6416faa0987f5606470ea929ff3561'

SECTOR = flash.SECTOR

# Data sectors first, CRC sectors last. The factory path also rewrites the
# dual-patch DEFLATE window at 0x145000; the dual path already has it.
WRITE_FACTORY = (0x145000, 0x43000, 0xD0000, 0x10000, 0x1D0000)
WRITE_DUAL = (0x43000, 0xD0000, 0x10000, 0x1D0000)
AUDIT_SECTORS = tuple(sorted(set(flash.READ_SECTORS) | {
    address + delta
    for address in set(WRITE_FACTORY) | set(WRITE_DUAL)
    for delta in (-SECTOR, 0, SECTOR)
}))

FIRMWARE_NAME = 'firmware-gamma-v2.bin'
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


FACTORY_UPDATE = flash.FlashUpdate(
    name='gamma-v2-from-factory', source_sha=repair.BASE_SHA, target_sha=TARGET_SHA,
    source_prefix_sha=flash.ORIGINAL_PREFIX_SHA, target_prefix_sha=TARGET_PREFIX_SHA,
    source_audit_sha=FACTORY_AUDIT_SHA, target_audit_sha=TARGET_AUDIT_SHA,
    write_order=WRITE_FACTORY, audit_sectors=AUDIT_SECTORS, build=build_from_factory,
    audit_mismatch=('Live Flash matches neither the factory firmware, the installed '
                    'dual-patch update, nor the gamma-v2 candidate.'),
)

DUAL_UPDATE = replace(
    FACTORY_UPDATE, name='gamma-v2-from-dual',
    source_sha=dual.TARGET_SHA, source_prefix_sha=dual.TARGET_PREFIX_SHA,
    source_audit_sha=DUAL_AUDIT_SHA, write_order=WRITE_DUAL, build=build_from_dual,
)

# Primary plan is the factory path; the installed dual-patch path is an alternate.
GAMMA_UPDATE = replace(FACTORY_UPDATE, name='gamma-v2', alternates=(DUAL_UPDATE,))

PLANS = (FACTORY_UPDATE, DUAL_UPDATE)
