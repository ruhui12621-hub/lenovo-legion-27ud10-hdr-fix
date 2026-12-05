"""Build an offline candidate and audit the matching live Flash sectors.

Target: Lenovo Legion Pro 27UD-10, the exact firmware identified by BASE_SHA.
The live path uses the read transactions documented in tools/ADLMstarFullFirmwareReader.cpp.
It has no erase/program/Flash status-write commands.
"""

import argparse
import ctypes as ct
import hashlib
import json
import struct
import sys
import time
import zlib
from datetime import datetime
from pathlib import Path


BASE_SHA = 'aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc'
SIZE = 0x800000
PAGE = 0x100
SECTOR = 0x1000
MAIN_START, MAIN_END = 0x40080, 0x1A0C22
DEFLATE_START, DEFLATE_END = 0xCEAF8, 0x1A0C1C
MAIN_CRC, PACKAGE_CRC = 0x10014, 0x1D0C40
RUNTIME_BASE, CALL = 0x28EA78, 0x38190F
OLD_CALL = bytes.fromhex('e4 00 71 de')
SKIP_CALL = bytes.fromhex('80 01 80 01')
COMPRESSED_OFFSET = 0x145983
OLD_COMPRESSED = bytes.fromhex('2d473c7f3138b2e388b154b4f6e6624d57968acf1fe6')
NEW_COMPRESSED = bytes.fromhex('ad9ed493c1cdcd71c4582a5a7b73b1a62b4b055e2ee4')
FOOTER = bytes.fromhex('b0 59 1f 00 db 6b')
EXPECTED_JEDEC = bytes.fromhex('c2 20 17')
VERIFY_SECTORS = (0x10000, 0x145000, 0x1A0000, 0x1D0000)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def make_crc_table():
    words = []
    for byte in range(256):
        word = byte << 24
        for _ in range(8):
            word = ((word << 1) ^ (0x04C11DB7 if word & 0x80000000 else 0)) & 0xFFFFFFFF
        words.append(word)
    return words


CRC_TABLE = make_crc_table()


def mstar_crc32(data):
    value = 0
    for byte in data:
        value = ((value << 8) & 0xFFFFFFFF) ^ CRC_TABLE[(value >> 24) ^ byte]
    return value


def inflate(image):
    decoder = zlib.decompressobj(-15)
    runtime = decoder.decompress(image[DEFLATE_START:DEFLATE_END])
    require(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail,
            'The raw DEFLATE stream does not end at the original boundary.')
    require(len(runtime) == 0x1F59B0, 'Unexpected runtime image size.')
    return runtime


def validate_known_checksums(image):
    main = struct.unpack_from('<I', image, MAIN_CRC)[0]
    package = struct.unpack_from('>I', image, PACKAGE_CRC)[0]
    require(main == mstar_crc32(image[MAIN_START:MAIN_END]), 'Main image CRC32 disagrees.')
    require(package == mstar_crc32(image[:PACKAGE_CRC]), 'Package CRC32 disagrees.')
    return main, package


def load_reference(path):
    original = path.read_bytes()
    require(len(original) == SIZE and sha(original) == BASE_SHA,
            'Reference must match the exact verified 8 MiB dump by SHA-256.')
    require(original[DEFLATE_END:MAIN_END] == FOOTER, 'Unexpected DEFLATE footer.')
    validate_known_checksums(original)
    return original


def build(original):
    patched = bytearray(original)
    end = COMPRESSED_OFFSET + len(OLD_COMPRESSED)
    require(original[COMPRESSED_OFFSET:end] == OLD_COMPRESSED, 'Compressed window differs.')
    patched[COMPRESSED_OFFSET:end] = NEW_COMPRESSED
    before = inflate(original)
    after = inflate(patched)
    offset = CALL - RUNTIME_BASE
    require(before[offset:offset + 4] == OLD_CALL, 'Original AEON call has changed.')
    require(after == before[:offset] + SKIP_CALL + before[offset + 4:],
            'Inflated candidate differs outside the intended instruction.')
    struct.pack_into('<I', patched, MAIN_CRC, mstar_crc32(patched[MAIN_START:MAIN_END]))
    struct.pack_into('>I', patched, PACKAGE_CRC, mstar_crc32(patched[:PACKAGE_CRC]))
    validate_known_checksums(patched)
    return bytes(patched)


def plan(original, candidate):
    changes = (
        (MAIN_CRC, 4, 'main CRC32'),
        (COMPRESSED_OFFSET, len(OLD_COMPRESSED), 'same-length DEFLATE rewrite'),
        (PACKAGE_CRC, 4, 'package CRC32'),
    )
    restored = bytearray(candidate)
    for offset, count, _ in changes:
        restored[offset:offset + count] = original[offset:offset + count]
    require(restored == original, 'Unexpected image edits outside the approved windows.')
    windows = []
    for offset, count, purpose in changes:
        old = original[offset:offset + count]
        new = candidate[offset:offset + count]
        windows.append({
            'purpose': purpose, 'offset': f'0x{offset:06x}', 'old': old.hex(), 'new': new.hex(),
            'sector': f'0x{offset - offset % SECTOR:06x}',
            'contains_zero_to_one_bits': any(new_byte & ~old_byte for old_byte, new_byte in zip(old, new)),
            'modified_bytes': sum(old_byte != new_byte for old_byte, new_byte in zip(old, new)),
        })
    return windows


class AdlReadOnly:
    """Only supports EDID verification and the previous reader's SPI read path."""

    readable_sectors = VERIFY_SECTORS

    def __init__(self):
        self.dll = ct.WinDLL(r'C:\Windows\System32\atiadlxx.dll')
        self.crt = ct.CDLL('msvcrt')
        self.crt.malloc.argtypes = [ct.c_size_t]
        self.crt.malloc.restype = ct.c_void_p
        allocator_type = ct.WINFUNCTYPE(ct.c_void_p, ct.c_int)
        self.allocator = allocator_type(self.crt.malloc)
        create = self.dll.ADL2_Main_Control_Create
        create.argtypes = [allocator_type, ct.c_int, ct.POINTER(ct.c_void_p)]
        create.restype = ct.c_int
        self.destroy = self.dll.ADL2_Main_Control_Destroy
        self.destroy.argtypes = [ct.c_void_p]
        self.destroy.restype = ct.c_int
        self.transfer = self.dll.ADL2_Display_DDCBlockAccess_Get
        self.transfer.argtypes = [
            ct.c_void_p, ct.c_int, ct.c_int, ct.c_int, ct.c_int, ct.c_int,
            ct.c_void_p, ct.POINTER(ct.c_int), ct.c_void_p,
        ]
        self.transfer.restype = ct.c_int
        self.context = ct.c_void_p()
        result = create(self.allocator, 1, ct.byref(self.context))
        require(result == 0 and self.context, f'AMD ADL initialization failed (rc {result}).')

    def _xfer(self, sent, size=0):
        tx = (ct.c_ubyte * len(sent)).from_buffer_copy(sent)
        rx = (ct.c_ubyte * size)() if size else None
        length = ct.c_int(size)
        result = self.transfer(
            self.context, 0, 4, 0x10 if size else 0, 0, len(sent), tx, ct.byref(length), rx,
        )
        require(result == 0 and length.value == size,
                f'ADL transaction failed (rc {result}, rx {length.value}/{size}).')
        return bytes(rx) if size else b''

    def edid(self):
        data = self._xfer(b'\xa0\x00', 128)
        require(data[:12] == bytes.fromhex('00 ff ff ff ff ff ff 00 30 ae ce 68')
                and sum(data) % 256 == 0, 'Valid LEN68CE EDID not found on adapter 0/display 4.')
        return data

    def enter_isp(self):
        self._xfer(b'\x92MSTAR')

    def exit_isp(self):
        self._xfer(b'\x92\x24')

    def _read_spi(self, select, size):
        try:
            self._xfer(b'\x92\x10' + select)
            return self._xfer(b'\x92\x11', size)
        finally:
            self._xfer(b'\x92\x12')

    def jedec(self):
        return self._read_spi(b'\x9f', 3)

    def read_sector(self, offset):
        require(offset in self.readable_sectors, 'Sector outside the inspection allowlist.')
        return b''.join(self._read_spi(b'\x03' + address.to_bytes(3, 'big'), PAGE)
                        for address in range(offset, offset + SECTOR, PAGE))

    def close(self):
        require(self.destroy(self.context) == 0, 'Failed to close the ADL context.')


def preflight(original):
    link = AdlReadOnly()
    records = []
    try:
        edid = link.edid()
        try:
            link.enter_isp()
            time.sleep(0.25)
            ids = [link.jedec(), link.jedec()]
            require(ids == [EXPECTED_JEDEC] * 2, f'Unexpected SPI identification: {ids!r}')
            sectors = {offset: link.read_sector(offset) for offset in VERIFY_SECTORS}
            for offset, data in sectors.items():
                duplicate = link.read_sector(offset)
                reference = original[offset:offset + SECTOR]
                match = data == duplicate == reference
                records.append({
                    'offset': f'0x{offset:06x}', 'length': SECTOR,
                    'first_sha256': sha(data), 'second_sha256': sha(duplicate),
                    'reference_sha256': sha(reference), 'identical': match,
                })
                print(f'0x{offset:06x}: both reads match reference = {match}', file=sys.stderr, flush=True)
        finally:
            link.exit_isp()
    finally:
        link.close()
    return records, wait_for_edid(edid)


def wait_for_edid(edid, link_factory=AdlReadOnly):
    for _ in range(18):
        time.sleep(0.5)
        link = link_factory()
        try:
            try:
                after = link.edid()
            except RuntimeError:
                continue
            return {'valid': True, 'same_bytes': edid == after,
                    'before_sha256': sha(edid), 'after_sha256': sha(after)}
        finally:
            link.close()
    return {'valid': False}


def write_new(path, contents):
    with path.open('xb') as output:
        output.write(contents)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('operation', choices=('build', 'preflight'))
    args.add_argument('reference', type=Path)
    args.add_argument('--candidate', type=Path, help='New file for the offline candidate, build only.')
    args.add_argument('--audit', type=Path, help='New JSON report.')
    options = args.parse_args()
    if options.candidate and options.operation != 'build':
        args.error('--candidate is only available for build')
    original = load_reference(options.reference)
    candidate = build(original)
    report = {
        'timestamp': datetime.now().astimezone().isoformat(timespec='seconds'),
        'reference_sha256': BASE_SHA, 'candidate_sha256': sha(candidate),
        'runtime_call': '0x38190f', 'windows': plan(original, candidate),
        'compression_trailer': {
            'stored_bytes': FOOTER[-2:].hex(),
            'observed_boot_behavior': 'No separate comparison in the emulated normal AEON SPI boot path.',
            'included_in_known_crcs': True,
        },
        'hardware_flash_write_allowed': False,
        'unverified': [
            'Hardware boot through all board components and any other boot path.',
            'Physical erase, program and readback on the target Flash.',
            'Recovery path that works if the HDMI ISP no longer responds.',
        ],
    }
    if options.operation == 'preflight':
        report['live_sectors'], report['edid_after_isp'] = preflight(original)
        report['reference_match'] = all(record['identical'] for record in report['live_sectors'])
    if options.candidate:
        write_new(options.candidate, candidate)
    result = json.dumps(report, indent=2)
    if options.audit:
        write_new(options.audit, (result + '\n').encode('utf-8'))
    print(result)
    if options.operation == 'preflight':
        edid_after = report['edid_after_isp']
        if not (report['reference_match'] and edid_after.get('same_bytes')):
            return 1
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, zlib.error) as error:
        print(f'Audit failed: {error}', file=sys.stderr)
        sys.exit(1)
