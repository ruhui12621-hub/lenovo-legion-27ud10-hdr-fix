"""Build the factory-based HDR dimming and bright HDR Auto firmware."""

from dataclasses import replace
import struct

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
from mst9u6_hdr_dimming_auto_restore import RESTORE_WINDOWS


AUTO_BRANCH = 0x380D3F
OLD_BRANCH = bytes.fromhex('20c100')
BRIGHT_BRANCH = bytes.fromhex('20c3bc')
AUTO_FLASH_OFFSET = 0x1452A0
OLD_COMPRESSED = bytes.fromhex('c057d0d265f47d0fd26682')
BRIGHT_COMPRESSED = bytes.fromhex('8c2e68e912083d489ffa8a')

TARGET_SHA = '3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6'
TARGET_PREFIX_SHA = '7aafea577c2f75589505fd8634d5ea29b07bfbc1133aed98161d1614401a1438'
TARGET_AUDIT_SHA = '957fc0d7a0d0610907bfb53debe05ea08afbf242e72c9bd4a5647d27e9577344'
STOCK_AUDIT_SHA = '2b2b057555051d4f2b560b203db9e62a5d5cb930c02d0f25626e5fcc86fb8c25'
DIMMING_AUDIT_SHA = '2d43d8505862e820fce7abdc2636da452b7386539532386dc36f648e3359aded'
PRIOR_SHA = 'debc620ce15324b79494703fd4486c475f20bfe5d728bce40efa3282cef5a231'
PRIOR_PREFIX_SHA = 'd16ab65d2bd81af762f89411f2048392ecf91cae0e362ff84292c7c44e7eda2b'
PRIOR_AUDIT_SHA = '28a1454dae00df2d0347fd502f21e6c7098b360e93f3438c4513ff800a3068a5'

MIGRATION_ORDER = (0x041000, 0x125000, 0x129000, 0x142000, 0x143000,
                   0x145000, 0x14A000, 0x14B000, 0x14C000, 0x1D0000, 0x010000)
AUDIT_SECTORS = tuple(sorted(set(flash.READ_SECTORS) | {
    address + delta for address in MIGRATION_ORDER for delta in (-flash.SECTOR, 0, flash.SECTOR)
}))


def verify_source(image, prefix_sha):
    repair.require(len(image) in (flash.PREFIX_SIZE, repair.SIZE)
                   and repair.sha(image[:flash.PREFIX_SIZE]) == prefix_sha,
                   'The input differs from the exact supported firmware.')
    repair.validate_known_checksums(image)


def finish(candidate):
    struct.pack_into('<I', candidate, repair.MAIN_CRC,
                     repair.mstar_crc32(candidate[repair.MAIN_START:repair.MAIN_END]))
    struct.pack_into('>I', candidate, repair.PACKAGE_CRC,
                     repair.mstar_crc32(candidate[:repair.PACKAGE_CRC]))
    repair.validate_known_checksums(candidate)
    repair.require(repair.sha(candidate[:flash.PREFIX_SIZE]) == TARGET_PREFIX_SHA,
                   'The built firmware differs from the verified dual-patch image.')
    return bytes(candidate)


def build_from_dimming(image):
    verify_source(image, flash.CANDIDATE_PREFIX_SHA)
    runtime = repair.inflate(image)
    branch = AUTO_BRANCH - repair.RUNTIME_BASE
    end_branch = branch + len(OLD_BRANCH)
    repair.require(runtime[branch:end_branch] == OLD_BRANCH, 'The original HDR Auto branch differs.')
    end_window = AUTO_FLASH_OFFSET + len(OLD_COMPRESSED)
    repair.require(image[AUTO_FLASH_OFFSET:end_window] == OLD_COMPRESSED,
                   'The original HDR Auto DEFLATE window differs.')
    candidate = bytearray(image)
    candidate[AUTO_FLASH_OFFSET:end_window] = BRIGHT_COMPRESSED
    repair.require(repair.inflate(candidate) == runtime[:branch] + BRIGHT_BRANCH + runtime[end_branch:],
                   'The decoded image differs outside the approved HDR Auto branch.')
    return finish(candidate)


def build_from_stock(image):
    verify_source(image, flash.ORIGINAL_PREFIX_SHA)
    return build_from_dimming(repair.build(image))


def migrate_from_prior(image):
    verify_source(image, PRIOR_PREFIX_SHA)
    candidate = bytearray(image)
    for address, target in RESTORE_WINDOWS:
        candidate[address:address + len(target)] = target
    return finish(candidate)


STOCK_UPDATE = flash.FlashUpdate(
    name='factory firmware', source_sha=repair.BASE_SHA, target_sha=TARGET_SHA,
    source_prefix_sha=flash.ORIGINAL_PREFIX_SHA, target_prefix_sha=TARGET_PREFIX_SHA,
    source_audit_sha=STOCK_AUDIT_SHA, target_audit_sha=TARGET_AUDIT_SHA,
    write_order=flash.WRITE_ORDER, audit_sectors=AUDIT_SECTORS, build=build_from_stock,
    audit_mismatch='Live Flash matches neither a supported firmware version nor the installed dual-patch update.',
)
DIMMING_UPDATE = replace(STOCK_UPDATE, name='dimming repair only', source_sha=flash.CANDIDATE_SHA,
                         source_prefix_sha=flash.CANDIDATE_PREFIX_SHA, source_audit_sha=DIMMING_AUDIT_SHA,
                         build=build_from_dimming)
PRIOR_UPDATE = replace(STOCK_UPDATE, name='previous HDR Auto Bright firmware', source_sha=PRIOR_SHA,
                       source_prefix_sha=PRIOR_PREFIX_SHA, source_audit_sha=PRIOR_AUDIT_SHA,
                       write_order=MIGRATION_ORDER, build=migrate_from_prior)
DUAL_UPDATE = replace(STOCK_UPDATE, name='hdr-dimming-auto', alternates=(DIMMING_UPDATE, PRIOR_UPDATE))


def build_offline(image):
    digest = repair.sha(image)
    for plan in (STOCK_UPDATE, *DUAL_UPDATE.alternates):
        if digest == plan.source_sha:
            candidate = plan.build(image)
            repair.require(repair.sha(candidate) == TARGET_SHA, 'Full candidate hash differs.')
            return candidate
    raise RuntimeError('Use an exact supported 8 MiB image for offline verification.')
