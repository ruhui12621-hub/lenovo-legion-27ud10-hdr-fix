"""Check or apply the verified HDR dimming repair to the Lenovo 27UD-10 over HDMI.

check reads the Flash. apply may erase and program exactly three 4 KiB sectors.
Both verify the live firmware against built-in reference fingerprints.
"""

import argparse
import json
import os
import struct
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import isp_route
import mst9u6_hdr_repair as repair


CANDIDATE_SHA = '1c18c9a00f2d1a3386bd41a1b46f1622ed48a5df7d299559647c4a819423df46'
# Covers both stored CRC32 fields, all their input bytes, and the last guard sector.
PREFIX_SIZE = 0x1D2000
ORIGINAL_PREFIX_SHA = '0a02409349783d462e7c4322992d3d214d182a975d85e4c7edf702a3716568e1'
CANDIDATE_PREFIX_SHA = 'bcc54ee1062883af4eae55e8f94f87eb624b0625cf3437dc4b3277ca6f17d06f'
# SHA-256 over the ten concatenated sectors in READ_SECTORS order.
ORIGINAL_AUDIT_SHA = 'eb8d49384ef93c2b87cb8326bd1bd4065ee15ffad5b83d27958c0dfc67e0ab76'
CANDIDATE_AUDIT_SHA = 'ed28935cb5f0735afd5198f0ffdd780cdafea01e7f6aae63d7dcd081b2e1f9d2'
PAGE = repair.PAGE
SECTOR = repair.SECTOR
CHUNK = 128
WRITE_ORDER = (0x145000, 0x1D0000, 0x010000)
READ_SECTORS = tuple(sorted(set(repair.VERIFY_SECTORS) | {
    address + delta for address in WRITE_ORDER for delta in (-SECTOR, SECTOR)
}))
ERASED = b'\xff' * SECTOR


@dataclass(frozen=True)
class FlashUpdate:
    name: str
    source_sha: str
    target_sha: str
    source_prefix_sha: str
    target_prefix_sha: str
    source_audit_sha: str
    target_audit_sha: str
    write_order: tuple[int, ...]
    audit_sectors: tuple[int, ...]
    build: Callable[[bytes], bytes]
    audit_mismatch: str
    alternates: tuple['FlashUpdate', ...] = ()


@dataclass(frozen=True)
class ConfirmedPlan:
    edid_sha: str
    source_prefix_sha: str
    target_prefix_sha: str
    write_order: tuple[int, ...]
    route: str = ""


DIMMING_UPDATE = FlashUpdate(
    name='hdr-dimming', source_sha=repair.BASE_SHA, target_sha=CANDIDATE_SHA,
    source_prefix_sha=ORIGINAL_PREFIX_SHA, target_prefix_sha=CANDIDATE_PREFIX_SHA,
    source_audit_sha=ORIGINAL_AUDIT_SHA, target_audit_sha=CANDIDATE_AUDIT_SHA,
    write_order=WRITE_ORDER, audit_sectors=READ_SECTORS, build=repair.build,
    audit_mismatch='The ten Flash sectors do not match the reference or the installed repair.',
)


class FlashIsp(repair.ReadOnlyIsp):
    readable_sectors = range(0, PREFIX_SIZE, SECTOR)
    update = DIMMING_UPDATE

    def __init__(self, transport, update=DIMMING_UPDATE, *, read_edid=None):
        super().__init__(transport, read_edid=read_edid)
        self.update = update
        self.armed = False
        self.mutation_attempted = False

    def register(self, opcode):
        return self._read_spi(bytes([opcode]), 1)[0]

    def sfdp(self):
        return self._read_spi(b'\x5a\x00\x00\x00\x00', 128)

    def read_page(self, address):
        repair.require(address % PAGE == 0 and address // SECTOR * SECTOR in self.update.audit_sectors,
                       'Page outside the audit range.')
        return self._read_spi(b'\x03' + address.to_bytes(3, 'big'), PAGE)

    def probe_chunk_transport(self, reference):
        # Clock a full programming-sized payload under the read-array opcode.
        # Comparing the following bytes proves the extra clocks reached SPI.
        address = 0x145000
        expected = reference[CHUNK:CHUNK + 48]
        repair.require(expected != reference[:48], 'Ambiguous transport test pattern.')
        reply = self._read_spi(b'\x03' + address.to_bytes(3, 'big') + bytes(CHUNK), len(expected))
        repair.require(reply == expected, 'The complete 128-byte payload did not reach the SPI bridge.')

    def _write_spi(self, command):
        repair.require(self.armed and command[0] in (0x04, 0x06, 0x20, 0x02),
                       'Flash writes require an authorized opcode and a successful apply audit.')
        try:
            self._exchange(b'\x10' + command)
        finally:
            self._exchange(b'\x12')

    def _enable_write(self):
        repair.require(self.register(0x05) == 0, 'Flash status changed before Write Enable.')
        self._write_spi(b'\x06')
        repair.require(self.register(0x05) == 2, 'Flash did not accept Write Enable.')

    def probe_write_latch(self):
        try:
            self._enable_write()
        finally:
            self._write_spi(b'\x04')
        repair.require(self.register(0x05) == 0, 'Write Disable did not clear the latch.')

    def _finish_mutation(self, timeout):
        deadline = time.monotonic() + timeout
        while True:
            status = self.register(0x05)
            repair.require(status & 0xfc == 0, f'Unexpected Flash status 0x{status:02x}.')
            if status & 1 == 0:
                break
            repair.require(time.monotonic() < deadline, 'Flash is still busy after the operation timeout.')
            time.sleep(0.005)
        repair.require(status == 0, 'Flash did not clear the write-enable latch after the operation.')
        security = self.register(0x2b)
        repair.require(security & 0xfc == 0, f'Flash reported a failure or protection mode (0x{security:02x}).')

    def erase_sector(self, address):
        repair.require(address in self.update.write_order, 'Erase outside the allowed target sectors.')
        self._enable_write()
        self.mutation_attempted = True
        self._write_spi(b'\x20' + address.to_bytes(3, 'big'))
        self._finish_mutation(2.0)

    def program_chunk(self, address, data):
        repair.require(address % CHUNK == 0 and len(data) == CHUNK
                       and address // SECTOR * SECTOR in self.update.write_order,
                       'Program outside an aligned 128-byte range in the target sectors.')
        self._enable_write()
        self._write_spi(b'\x02' + address.to_bytes(3, 'big') + data)
        self._finish_mutation(0.5)


def parse_sfdp(data):
    repair.require(len(data) == 128 and data[:4] == b'SFDP' and data[5] == 1 and data[8] == 0
                   and data[10] == 1 and data[11] >= 9 and data[15] == 0xff,
                   'Unrecognized SFDP basic parameter table.')
    offset = int.from_bytes(data[12:15], 'little')
    repair.require(16 <= offset <= len(data) - 36, 'SFDP parameter table is outside the read buffer.')
    flags, density = struct.unpack_from('<II', data, offset)
    erase_types = [data[i:i + 2] for i in range(offset + 28, offset + 36, 2)]
    repair.require(density == repair.SIZE * 8 - 1 and (flags >> 17) & 3 == 0
                   and flags & 3 == 1 and (flags >> 8) & 0xff == 0x20 and b'\x0c\x20' in erase_types,
                   'SFDP must advertise 8 MiB, three-byte addressing, and 4 KiB erase opcode 0x20.')


def verify_device(link, log):
    ids = [link.jedec() for _ in range(2)]
    repair.require(ids == [repair.EXPECTED_JEDEC] * 2, 'Wrong or unstable JEDEC ID.')
    sfdp, duplicate = link.sfdp(), link.sfdp()
    repair.require(sfdp == duplicate, 'SFDP reads disagree.')
    parse_sfdp(sfdp)
    registers = {hex(op): [link.register(op) for _ in range(2)] for op in (0x05, 0x2b, 0x15)}
    log('identity', jedec=ids[0].hex(), sfdp=sfdp.hex(), registers=registers)
    status, security, config = (registers[hex(op)] for op in (0x05, 0x2b, 0x15))
    repair.require(status == config == [0, 0] and security[0] == security[1] and security[0] & 0xfc == 0,
                   'Flash is busy, protected, or has a mode/failure flag outside the validated settings.')


def sector(image, address):
    return image[address:address + SECTOR]


def read_prefix(link, phase, log):
    log('prefix_read_start', phase=phase, offset='0x0', length=PREFIX_SIZE)
    print(f'{phase}: reading {PREFIX_SIZE:,} bytes. This may take minutes.', flush=True)
    data = bytearray()
    for address in range(0, PREFIX_SIZE, SECTOR):
        block = link.read_sector(address)
        repair.require(len(block) == SECTOR, f'Short Flash read at 0x{address:06x}.')
        data.extend(block)
        done = len(data)
        if done % 0x40000 == 0 or done == PREFIX_SIZE:
            print(f'{phase}: {done * 100 // PREFIX_SIZE}% read.', flush=True)
    return bytes(data)


def check_sectors(link, log):
    update = link.update
    sectors = {}
    for address in update.audit_sectors:
        first, second = link.read_sector(address), link.read_sector(address)
        log('audit_sector', address=hex(address), length=SECTOR, first_sha256=repair.sha(first),
            second_sha256=repair.sha(second), identical=first == second)
        repair.require(len(first) == SECTOR and first == second,
                       f'Repeated Flash reads disagree or were short at 0x{address:06x}.')
        sectors[address] = first
    digest = repair.sha(b''.join(sectors.values()))
    log('sector_fingerprint', sha256=digest)
    if digest == update.target_audit_sha:
        return sectors, update, False
    for plan in (update, *update.alternates):
        if digest == plan.source_audit_sha:
            return sectors, plan, True
    raise RuntimeError(update.audit_mismatch)


def replace_sector(link, address, current, candidate, log):
    before, after = sector(current, address), sector(candidate, address)
    repair.require(link.read_sector(address) == before, f'0x{address:06x} changed since the preflight.')
    neighbors = (address - SECTOR, address + SECTOR)
    for guard in neighbors:
        repair.require(link.read_sector(guard) == sector(current, guard),
                       f'0x{guard:06x} changed before the erase at 0x{address:06x}.')
    log('erase_start', address=hex(address), original_sha256=repair.sha(before),
        expected_sha256=repair.sha(after))
    link.erase_sector(address)
    repair.require(link.read_sector(address) == ERASED, f'Erase verification failed at 0x{address:06x}.')
    # Verify both neighbors before starting to program the erased sector.
    for guard in neighbors:
        repair.require(link.read_sector(guard) == sector(current, guard),
                       f'Erase changed neighboring sector 0x{guard:06x}.')
    # Once erased, finish and verify this sector even if the journal disk fails.
    # Never start another erase with an incomplete journal.
    log_error = None

    def page_log(event, **details):
        nonlocal log_error
        if log_error is None:
            try:
                log(event, **details)
            except OSError as error:
                log_error = error

    for offset in range(0, SECTOR, PAGE):
        page_address = address + offset
        page = after[offset:offset + PAGE]
        page_log('page_start', address=hex(page_address), sha256=repair.sha(page))
        for chunk_offset in range(0, PAGE, CHUNK):
            chunk = page[chunk_offset:chunk_offset + CHUNK]
            if chunk != ERASED[:CHUNK]:
                link.program_chunk(page_address + chunk_offset, chunk)
        repair.require(link.read_page(page_address) == page, f'Page verification failed at 0x{page_address:06x}.')
        page_log('page_verified', address=hex(page_address))
    repair.require(link.read_sector(address) == after, f'Final sector verification failed at 0x{address:06x}.')
    if log_error is not None:
        raise OSError(f'Journal failed during sector 0x{address:06x}. '
                      'Sector verified, stopping before further erases.') from log_error
    log('sector_verified', address=hex(address), sha256=repair.sha(after))


def run_session(link, apply, log, settle=time.sleep, *, confirmed=None, full_check=False, on_plan=None, route=""):
    original_update = link.update
    link.mutation_attempted = False
    edid = link.edid()
    edid_sha = repair.sha(edid)
    log('edid_before', sha256=edid_sha)
    if confirmed is not None:
        repair.require(confirmed.route == route, 'Display route changed since confirmation. No erase started.')
        repair.require(confirmed.edid_sha == edid_sha,
                       'Display EDID changed since confirmation. Start a new check. No erase started.')
    final_verified = False
    try:
        link.enter_isp()
        settle(0.25)
        verify_device(link, log)
        sectors, update, is_original = check_sectors(link, log)
        link.update = update
        link.probe_chunk_transport(sectors[0x145000])
        log('audit_passed', state='original' if is_original else 'already_repaired', transfer_payload=CHUNK)
        source = update.source_prefix_sha if is_original else update.target_prefix_sha
        selected = ConfirmedPlan(edid_sha, source, update.target_prefix_sha,
                                 update.write_order if is_original else (), route)
        log('selected_update', repair=update.name, source_prefix_sha256=source,
            target_prefix_sha256=selected.target_prefix_sha,
            write_order=[hex(address) for address in selected.write_order])
        if confirmed is not None:
            repair.require(confirmed == selected,
                           'Source, target or sector plan changed. Start a new check. No erase started.')
        if on_plan is not None:
            on_plan(selected)
        result = 'read_only_checks_passed' if is_original else 'already_repaired'
        if not full_check and (not apply or not is_original):
            return edid, result

        live = read_prefix(link, 'Pre-write audit' if apply else 'Full read-only audit', log)
        live_sha = repair.sha(live)
        log('prefix_audit', sha256=live_sha, length=len(live))
        repair.require(live_sha == source,
                       'The live firmware range does not match the exact reference. No erase was started.')
        for address, data in sectors.items():
            repair.require(sector(live, address) == data, f'0x{address:06x} changed during the pre-write audit.')
        if not apply or not is_original:
            return edid, result

        candidate = update.build(live)
        repair.require(len(candidate) == len(live) and repair.sha(candidate) == update.target_prefix_sha,
                       'The candidate differs from the verified repair.')
        link.armed = True
        link.probe_write_latch()
        log('write_latch_verified')
        current = bytearray(live)
        for address in update.write_order:
            replace_sector(link, address, current, candidate, log)
            # A neighboring sector may already contain verified candidate bytes.
            current[address:address + SECTOR] = sector(candidate, address)
        for address in update.audit_sectors:
            repair.require(link.read_sector(address) == sector(candidate, address),
                           f'Final readback differs at 0x{address:06x}.')
        final_verified = True
        log('all_sectors_verified', count=len(update.audit_sectors))
        return edid, 'repair_written_and_verified'
    finally:
        link.armed = False
        link.update = original_update
        if link.mutation_attempted and not final_verified:
            print('WARNING: Flash may be incomplete. ISP reset withheld. Keep the monitor powered '
                  'and connected. Save the journal if available.', file=sys.stderr, flush=True)
            log('isp_reset_withheld', reason='An erase or program operation may be incomplete.')
        else:
            errors_pending = sys.exc_info()[0] is not None
            try:
                link.exit_isp()
            except Exception as error:
                log('isp_exit_failed', error=str(error))
                if not errors_pending:
                    raise


def _show_write_progress(event, details, order):
    """Report completed checks without making console output part of the journal."""
    try:
        if event == 'write_latch_verified':
            print('\nWRITING  |  Keep power and HDMI connected.', flush=True)
        elif event == 'sector_verified':
            address = int(details['address'], 16)
            index = order.index(address) + 1
            print(f'  {index}/{len(order)}  Sector 0x{address:06X} written and verified', flush=True)
        elif event == 'all_sectors_verified':
            print('  Final readback passed. Waiting for the display to return.', flush=True)
    except (OSError, ValueError):
        # A closed console must never stop a write between verified sectors.
        pass


def main(argv=None, *, update=DIMMING_UPDATE, confirmed=None, full_check=False, route=None, interactive=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('check', 'apply'))
    parser.add_argument('reference', nargs='?', type=Path, help='Optional exact 8 MiB image checked before live device access.')
    parser.add_argument('--journal', type=Path, help='New journal path. Defaults to a unique file in the current folder.')
    if route is None:
        isp_route.add_arguments(parser)
    args = parser.parse_args(argv)
    if route is None:
        route = isp_route.select(args)
    route.require_operation(args.operation)
    if args.reference is not None:
        original = args.reference.read_bytes()
        repair.require(len(original) == repair.SIZE and repair.sha(original) == update.source_sha,
                       'The reference must match the exact verified 8 MiB input image.')
        repair.validate_known_checksums(original)
        candidate = update.build(original)
        repair.require(repair.sha(original[:PREFIX_SIZE]) == update.source_prefix_sha and
                       repair.sha(candidate[:PREFIX_SIZE]) == update.target_prefix_sha and
                       repair.sha(candidate) == update.target_sha,
                       'Backup or candidate differs from the verified Flash fingerprints.')
    journal = (args.journal.open('x', encoding='utf-8') if args.journal else tempfile.NamedTemporaryFile(
        mode='w', encoding='utf-8', dir=Path.cwd(), prefix='mst9u6-flash-', suffix='.jsonl', delete=False))
    print(f'Journal: {Path(journal.name).resolve()}', flush=True)
    with journal, route.protect():
        def log(event, **details):
            record = {'time': datetime.now().astimezone().isoformat(timespec='milliseconds'),
                      'event': event, **details}
            journal.write(json.dumps(record) + '\n')
            journal.flush()
            os.fsync(journal.fileno())
            if interactive and confirmed is not None:
                _show_write_progress(event, details, confirmed.write_order)

        log('start', operation=args.operation, repair=update.name, route=route.name,
            candidate_prefix_sha256=update.target_prefix_sha, prefix_length=PREFIX_SIZE,
            full_check=full_check)
        if update.alternates:
            log('supported_reference_prefixes', sha256=[plan.source_prefix_sha
                                                        for plan in (update, *update.alternates)])
        try:
            with route.factory() as transport:
                link = FlashIsp(transport, update)
                observed = []
                edid, outcome = run_session(link, args.operation == 'apply', log,
                                            confirmed=confirmed, full_check=full_check,
                                            on_plan=observed.append, route=route.name)
            after = repair.wait_for_edid(edid, route.factory)
            log('edid_after', **after)
            repair.require(after.get('same_bytes'), f'{outcome}, but the same EDID did not return after reset.')
        except (OSError, RuntimeError, KeyboardInterrupt) as error:
            log('stopped', error=str(error) or type(error).__name__)
            raise
        log('complete', outcome=outcome)
        if not interactive:
            print(outcome)
        return outcome, observed[0]


def interactive_update(update, target_label, *, route, check=False, full_check=False, source_labels=None):
    # Bind the user's approval to one device fingerprint and one exact transition.
    if not (check or full_check):
        route.require_operation('apply')
    print(f'\nREAD-ONLY CHECK  |  {target_label}')
    print(f'  Connection   {route.name}')
    print('  Use direct HDMI. Close HDRReset and other monitor tools.')
    print('  The screen may go blank briefly. This check does not write firmware.')
    logs = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'Lenovo27UD10HDRFix' / 'logs'
    logs.mkdir(parents=True, exist_ok=True)

    def session(operation, confirmed=None):
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        journal = logs / f'{update.name}-{operation}-{stamp}.jsonl'
        return main([operation, '--journal', str(journal)], update=update,
                    confirmed=confirmed, full_check=full_check, route=route, interactive=True)

    outcome, selected = session('check')
    scope = f'{len(update.audit_sectors)} sectors read twice'
    if full_check:
        scope += f' and the first {PREFIX_SIZE:,} bytes verified'
    if outcome == 'already_repaired':
        print(f'\nMATCH  |  {target_label}')
        print(f'  Checked      {scope}')
        print('The checked data matches the target. No firmware was written.')
        return 0
    repair.require(outcome == 'read_only_checks_passed', 'Read-only audit did not pass.')
    source = (source_labels or {}).get(selected.source_prefix_sha, selected.source_prefix_sha)
    count = len(selected.write_order)
    print('\nCHECK PASSED  |  Proposed update')
    print(f'  Source: {source}  ->  Target: {target_label}')
    print(f'  Checked      {scope}')
    print(f'  To rewrite   {count} sectors x {SECTOR // 1024} KiB = {count * SECTOR // 1024} KiB')
    offsets = [f'0x{address:06X}' for address in selected.write_order]
    for start in range(0, count, 6):
        label = 'Write order' if start == 0 else ''
        print(f'  {label:<13}' + ', '.join(offsets[start:start + 6]))
    print(f'  Display EDID SHA-256\n  {selected.edid_sha}')
    if check or full_check:
        print('\nRead-only check complete. No firmware was written.')
        return 0
    print('\nAfter confirmation, the updater rechecks the display and sector plan.')
    print(f'It verifies the first {PREFIX_SIZE:,} bytes before erasing any sector.')
    print('\nWARNING  An interrupted update can brick the monitor.')
    print('  Exit now if other identical monitors are connected.')
    print('  No automatic backup or recovery. Keep power and HDMI connected.\n')
    try:
        answer = input('Type APPLY to proceed, or press Enter to exit: ').strip()
    except EOFError:
        answer = ''
    if answer != 'APPLY':
        print('Exited without writing firmware.')
        return 0
    print('\nUPDATE  |  Rechecking the display and firmware before writing.')
    print('The percentage tracks reading only. Stay connected through verification.')
    outcome, _ = session('apply', confirmed=selected)
    repair.require(outcome == 'repair_written_and_verified', 'Update did not complete.')
    print(f'\nUPDATE COMPLETE  |  {target_label}')
    print(f'  {count} sectors rewritten and verified. The display EDID matches.')
    return 0


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, KeyboardInterrupt) as error:
        print(f'Stopped: {error or type(error).__name__}. See the journal for the last verified operation.',
              file=sys.stderr)
        sys.exit(1)
