"""Flash plans for firmware-v6 (v5 with the two v3 colour-temperature patches
returned to factory bytes).

Six supported source baselines converge on one 8 MiB image.  All fingerprints are
computed from the real images by gen_flash_v6.py; write orders are the sectors
that actually differ between each source and the candidate.

* installed factory  -> 7 rewritten sector(s)
* installed dual     -> 6 rewritten sector(s)
* installed gammav2  -> 4 rewritten sector(s)
* installed v3       -> 6 rewritten sector(s)
* installed v4       -> 5 rewritten sector(s)
* installed v5       -> 4 rewritten sector(s)

"""

from dataclasses import replace
from pathlib import Path
import sys

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual


VERSION = '6.0.0'

TARGET_SHA = 'd6c0c57b2e11cbbbf89a8a8e104c59294b1c8cf4b995860d221d7c5de45d96e0'
TARGET_PREFIX_SHA = 'df75ab48bbbab3844dd9e72057ced9f2e983f3303b9bde55d3bff5c565b2572a'
TARGET_AUDIT_SHA = 'ccdc61c2e3efb4eb9cfcbc674098e4bc6b8951df3d68e4c936973e744388a178'

FACTORY_SHA = 'aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc'
FACTORY_PREFIX_SHA = '0a02409349783d462e7c4322992d3d214d182a975d85e4c7edf702a3716568e1'
FACTORY_AUDIT_SHA = 'ad1193586ba4b1ba0c7d1964aedcbec1046ee2cc2183055d5d2e078bcf9200cb'
DUAL_SHA = '3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6'
DUAL_PREFIX_SHA = '7aafea577c2f75589505fd8634d5ea29b07bfbc1133aed98161d1614401a1438'
DUAL_AUDIT_SHA = '4460738147358d8fe160e106a8f2984632df3aba6e785aa56001955e308e2f73'
GAMMAV2_SHA = 'aef16da81e90cb3ef8dbd780ede460e835ea72bdc8ee1bf24679b8486a340617'
GAMMAV2_PREFIX_SHA = '78e74fbbdcce2cb65de3382a7eaa30c8dee7f6ea2ae7e638512103d95abc26e3'
GAMMAV2_AUDIT_SHA = '2aa88f489d844d8458363ceba796185c5c498bdcf9b9c493481f06ab6b9d7ee5'
V3_SHA = 'd9c1dffbf7808638728528c9e480d89518f4fc1a71a8c55771b93063f4b30bce'
V3_PREFIX_SHA = 'e42fb5ac197318744578f83db010c66506ae986453c59f0fcb1b4f8efd8f9237'
V3_AUDIT_SHA = '3fe92755a20e9b285ca83d4db73a10b3d33610577af5ecd67443072f88537295'
V4_SHA = 'e415df66ceb875431c4148b8074093cbf6c952b344b9f6aa8cc213df82ccf3a4'
V4_PREFIX_SHA = '264164712846f0808a4f9ad19fef94d1c46f00889c2e8f9f1c73670c19ddb327'
V4_AUDIT_SHA = '9d253914fd34ef4a569ec3fc4e6bd631b47e4167d83c06ebf1c14232ddac5cda'
V5_SHA = '6bc08ea82e7d1fd10a9949a269d7daf3e64de600430365ea4cb2f52d19f9390d'
V5_PREFIX_SHA = '2c54493c66b6c990d631a6901afb5347613def00adbd7f2a1e2bb126597bf3cd'
V5_AUDIT_SHA = '5db74aeaf70ab7d7f6252e3677ca0515f58df7dae37ea032b8b4c26e40412a38'

SECTOR = flash.SECTOR

WRITE_FACTORY = (65536, 274432, 643072, 851968, 856064, 1331200, 1900544)
WRITE_DUAL = (65536, 274432, 643072, 851968, 856064, 1900544)
WRITE_GAMMAV2 = (65536, 643072, 856064, 1900544)
WRITE_V3 = (65536, 643072, 851968, 856064, 1425408, 1900544)
WRITE_V4 = (65536, 851968, 856064, 1425408, 1900544)
WRITE_V5 = (65536, 851968, 1425408, 1900544)
AUDIT_SECTORS = (61440, 65536, 69632, 270336, 274432, 278528, 638976, 643072, 647168, 847872, 851968, 856064, 860160, 1327104, 1331200, 1335296, 1421312, 1425408, 1429504, 1703936, 1896448, 1900544, 1904640)

FIRMWARE_NAME = 'firmware-v6.bin'
V5_CALL_BYTES = bytes.fromhex('e4 00 fb dc')   # jal 0x29D4BC
V3_FACTORY_A = bytes.fromhex('d0 e0 3b d6')        # 0x3ABB60, factory
V3_FACTORY_B = bytes.fromhex('d4 e3 00 f2')        # 0x293174, factory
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
    return _build(image, FACTORY_PREFIX_SHA, WRITE_FACTORY)


def build_from_dual(image):
    return _build(image, DUAL_PREFIX_SHA, WRITE_DUAL)


def build_from_gammav2(image):
    return _build(image, GAMMAV2_PREFIX_SHA, WRITE_GAMMAV2)


def build_from_v3(image):
    return _build(image, V3_PREFIX_SHA, WRITE_V3)


def build_from_v4(image):
    return _build(image, V4_PREFIX_SHA, WRITE_V4)


def build_from_v5(image):
    return _build(image, V5_PREFIX_SHA, WRITE_V5)


FACTORY_UPDATE = flash.FlashUpdate(
    name='v6-from-factory', source_sha=repair.BASE_SHA, target_sha=TARGET_SHA,
    source_prefix_sha=flash.ORIGINAL_PREFIX_SHA, target_prefix_sha=TARGET_PREFIX_SHA,
    source_audit_sha=FACTORY_AUDIT_SHA, target_audit_sha=TARGET_AUDIT_SHA,
    write_order=WRITE_FACTORY, audit_sectors=AUDIT_SECTORS, build=build_from_factory,
    audit_mismatch=('Live Flash matches neither the factory firmware, the installed '
                    'dual-patch, the gamma-v2, v3, v4 or v5 updates, nor the v6 candidate.'),
)

DUAL_UPDATE = replace(
    FACTORY_UPDATE, name='v6-from-dual',
    source_sha=DUAL_SHA, source_prefix_sha=DUAL_PREFIX_SHA,
    source_audit_sha=DUAL_AUDIT_SHA, write_order=WRITE_DUAL, build=build_from_dual,
)

GAMMAV2_UPDATE = replace(
    FACTORY_UPDATE, name='v6-from-gammav2',
    source_sha=GAMMAV2_SHA, source_prefix_sha=GAMMAV2_PREFIX_SHA,
    source_audit_sha=GAMMAV2_AUDIT_SHA, write_order=WRITE_GAMMAV2, build=build_from_gammav2,
)

V3_UPDATE = replace(
    FACTORY_UPDATE, name='v6-from-v3',
    source_sha=V3_SHA, source_prefix_sha=V3_PREFIX_SHA,
    source_audit_sha=V3_AUDIT_SHA, write_order=WRITE_V3, build=build_from_v3,
)

V4_UPDATE = replace(
    FACTORY_UPDATE, name='v6-from-v4',
    source_sha=V4_SHA, source_prefix_sha=V4_PREFIX_SHA,
    source_audit_sha=V4_AUDIT_SHA, write_order=WRITE_V4, build=build_from_v4,
)

V5_UPDATE = replace(
    FACTORY_UPDATE, name='v6-from-v5',
    source_sha=V5_SHA, source_prefix_sha=V5_PREFIX_SHA,
    source_audit_sha=V5_AUDIT_SHA, write_order=WRITE_V5, build=build_from_v5,
)

# Primary plan is the v5 path (current install); alternates cover the others.
V6_UPDATE = replace(FACTORY_UPDATE, name='v6',
                    alternates=(V5_UPDATE, V4_UPDATE, V3_UPDATE, GAMMAV2_UPDATE, DUAL_UPDATE))

PLANS = (FACTORY_UPDATE, DUAL_UPDATE, GAMMAV2_UPDATE, V3_UPDATE, V4_UPDATE, V5_UPDATE)
