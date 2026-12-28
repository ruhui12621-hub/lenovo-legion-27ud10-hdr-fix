"""Run the complete updater against a modeled ISP bridge and SPI NOR, without hardware."""

import argparse
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import call, patch

import launch_mst9u6_neutral as neutral_launcher
import launch_mst9u6_repair as launcher
import mst9u6_flash as updater
import mst9u6_hdr_neutral as neutral
import mst9u6_hdr_repair as repair


SFDP = bytes.fromhex(
    '53464450000101ff00000109300000ffc2000104600000ff' + 'ff' * 24
    + 'e520f1ffffff ff0344eb086b083b04bbeeffffffffff00ffffff00ff0c205210d800ff'
    .replace(' ', '')
).ljust(128, b'\xff')


class SimulatedIsp(updater.FlashIsp):
    def __init__(self, original, fault=None):
        self.t = self  # Transport for the shared writer. The archived writer uses _xfer.
        self.armed = self.mutation_attempted = False
        self.data = bytearray(original)
        self.pending = None
        self.isp = False
        self.status = 0
        self.busy = 0
        self.security = 0
        self.resets = 0
        self.writes = []
        self.fault = fault
        self.guard_reads = 0

    def edid(self):
        block = bytes.fromhex('00 ff ff ff ff ff ff 00 30 ae ce 68').ljust(127, b'\0')
        return block + bytes([-sum(block) % 256])

    def xfer(self, tx, rx_len=0):
        return self._xfer(b'\x92' + tx, rx_len)

    def read_sector(self, offset):
        data = super().read_sector(offset)
        if self.fault == 'unstable_guard_read' and offset == 0x1D1000:
            self.guard_reads += 1
            if self.guard_reads == 2:
                return bytes([data[0] ^ 1]) + data[1:]
        return data

    def _xfer(self, sent, size=0):
        if sent == b'\x92MSTAR':
            self.isp = True
            return b''
        assert self.isp and sent[0] == 0x92
        if sent[1] == 0x10:
            assert self.pending is None and len(sent) <= 134
            self.pending = sent[2:]
            return b''
        if sent[1] == 0x24:
            assert self.pending is None
            self.isp = False
            self.resets += 1
            return b''
        if sent[1] == 0x12:
            command, self.pending = self.pending, None
            if command and command[0] in (0x04, 0x06, 0x20, 0x02):
                self.write_command(command)
            return b''
        assert sent == b'\x92\x11' and self.pending is not None
        opcode = self.pending[0]
        if opcode == 0x9f:
            return repair.EXPECTED_JEDEC
        if opcode == 0x05:
            value = self.status | (1 if self.busy else 0)
            self.busy = max(0, self.busy - 1)
            return bytes([value])
        if opcode == 0x2b:
            return bytes([self.security])
        if opcode == 0x15:
            return b'\x00'
        if opcode == 0x5a:
            if self.fault == 'wrong_erase_size':
                return SFDP[:49] + b'\xd8' + SFDP[50:]
            return SFDP
        assert opcode == 3
        address = int.from_bytes(self.pending[1:4], 'big')
        if self.fault != 'truncated_payload':
            address += len(self.pending) - 4
        return bytes(self.data[address:address + size])

    def write_command(self, command):
        opcode = command[0]
        address = int.from_bytes(command[1:4], 'big')
        self.writes.append((opcode, address))
        if opcode == 6:
            if self.fault != 'write_enable_rejected':
                self.status = 2
            return
        if opcode == 4:
            self.status = 0
            return
        assert self.status == 2 and opcode in (0x02, 0x20)
        self.status, self.busy = 0, 1
        if opcode == 0x20:
            assert address % repair.SECTOR == 0 and len(command) == 4
            if self.fault == 'wrong_sector_erased':
                self.data[address - repair.SECTOR:address] = updater.ERASED
            if self.fault == 'late_guard_corruption' and address == updater.WRITE_ORDER[-1]:
                self.data[0x146000] ^= 1
            if self.fault != 'erase_ignored':
                self.data[address:address + repair.SECTOR] = updater.ERASED
            return
        assert address % updater.CHUNK == 0 and len(command) == updater.CHUNK + 4
        if self.fault == 'program_rejected':
            self.security = 0x20
            return
        desired = command[4:]
        if self.fault in ('short_program', 'link_lost_mid_write'):
            desired = desired[:32]
        for i, value in enumerate(desired):
            self.data[address + i] &= value
        if self.fault == 'link_lost_mid_write':
            raise RuntimeError('Simulated link loss during page programming.')


def run(link, apply=True):
    events = []

    def log(event, **values):
        events.append((event, values))

    try:
        with redirect_stdout(StringIO()):
            _, status = updater.run_session(link, apply, log, settle=lambda _: None)
    except RuntimeError as error:
        status = str(error)
    return status, events


def test(reference):
    original = repair.load_reference(reference)
    candidate = repair.build(original)
    assert repair.sha(original[:updater.PREFIX_SIZE]) == updater.ORIGINAL_PREFIX_SHA
    assert repair.sha(candidate[:updater.PREFIX_SIZE]) == updater.CANDIDATE_PREFIX_SHA
    assert repair.build(original[:updater.PREFIX_SIZE]) == candidate[:updater.PREFIX_SIZE]
    for image, digest in ((original, updater.ORIGINAL_AUDIT_SHA), (candidate, updater.CANDIDATE_AUDIT_SHA)):
        audited = b''.join(updater.sector(image, address) for address in updater.READ_SECTORS)
        assert repair.sha(audited) == digest

    link = SimulatedIsp(original)
    result, events = run(link, False)
    assert result == 'read_only_checks_passed' and all(event != 'prefix_read_start' for event, _ in events)
    assert link.writes == [] and link.resets == 1 and link.data == original
    print('check without backup: no write-enable, erase or program commands')

    link = SimulatedIsp(original)
    result, events = run(link)
    assert result == 'repair_written_and_verified' and sum(event == 'prefix_read_start' for event, _ in events) == 1
    assert link.data == candidate and link.resets == 1
    assert tuple(address for op, address in link.writes if op == 0x20) == updater.WRITE_ORDER
    page_programs = sum(op == 2 for op, _ in link.writes)
    write_count = len(link.writes)
    assert run(link)[0] == 'already_repaired' and len(link.writes) == write_count
    assert link.resets == 2
    print(f'apply: exact 8 MiB result, three erases, {page_programs} partial-page programs, repeat is a no-op')

    for fault, error, reset, erase_count in (
        ('wrong_erase_size', 'SFDP must advertise', 1, 0),
        ('protected', 'Flash is busy, protected', 1, 0),
        ('truncated_payload', 'payload did not reach', 1, 0),
        ('unexpected_live_contents', 'ten Flash sectors do not match', 1, 0),
        ('unexpected_outside_old_audit', 'live firmware range does not match', 1, 0),
        ('mixed_original_and_candidate', 'ten Flash sectors do not match', 1, 0),
        ('unstable_guard_read', 'Repeated Flash reads disagree', 1, 0),
        ('write_enable_rejected', 'did not accept Write Enable', 1, 0),
        ('erase_ignored', 'Erase verification failed', 0, 1),
        ('wrong_sector_erased', 'Erase changed neighboring sector', 0, 1),
        ('program_rejected', 'reported a failure or protection mode', 0, 1),
        ('short_program', 'Page verification failed', 0, 1),
        ('link_lost_mid_write', 'Simulated link loss', 0, 1),
        ('late_guard_corruption', 'Final readback differs at 0x146000', 0, 3),
    ):
        link = SimulatedIsp(original, fault)
        if fault == 'unexpected_live_contents':
            link.data[0x145100] ^= 1
        if fault == 'unexpected_outside_old_audit':
            link.data[0x80000] ^= 1
            assert run(link, False)[0] == 'read_only_checks_passed'
            link.resets = 0
        if fault == 'mixed_original_and_candidate':
            link.data[0x145000:0x146000] = candidate[0x145000:0x146000]
        if fault == 'protected':
            link.status = 4
        outcome, events = run(link)
        assert error in outcome, (fault, outcome)
        assert link.resets == reset and sum(op == 0x20 for op, _ in link.writes) == erase_count
        if erase_count == 0 and fault != 'write_enable_rejected':
            assert link.writes == [], (fault, link.writes)
        assert bool([event for event, _ in events if event == 'isp_reset_withheld']) == (reset == 0)
        print(f'{fault}: stopped at expected check, reset count {reset}')

    with patch.object(launcher.sys, 'platform', 'win32'), redirect_stdout(StringIO()):
        with patch.object(launcher, 'run_core', return_value='read_only_checks_passed') as core:
            assert launcher.main(['--check']) == 0
            core.assert_called_once_with('check', None)
        with patch('builtins.input', return_value=''), \
                patch.object(launcher, 'run_core', return_value='read_only_checks_passed') as core:
            assert launcher.main([]) == 0
            core.assert_called_once_with('check', None)
        with patch('builtins.input', return_value='APPLY'), \
                patch.object(launcher, 'run_core', side_effect=['read_only_checks_passed',
                                                               'repair_written_and_verified']) as core:
            assert launcher.main([]) == 0
            assert core.call_args_list == [call('check', None), call('apply', None)]
    print('launcher without backup: check only, cancel, and explicit APPLY verified')


def test_neutral(reference):
    original = repair.load_reference(reference)
    installed = repair.build(original)
    expected = neutral.build(installed)
    assert repair.sha(expected) == neutral.TARGET_IMAGE_SHA

    link = SimulatedIsp(installed)
    link.update = neutral.NEUTRAL_UPDATE
    assert run(link, False)[0] == 'read_only_checks_passed'
    assert not link.writes and link.data == installed
    assert run(link)[0] == 'repair_written_and_verified'
    assert link.data == expected
    assert tuple(address for op, address in link.writes if op == 0x20) == neutral.WRITE_ORDER
    writes = list(link.writes)
    assert run(link)[0] == 'already_repaired' and link.writes == writes

    link = SimulatedIsp(original)
    link.update = neutral.NEUTRAL_UPDATE
    assert 'does not match the installed HDR dimming repair' in run(link)[0]
    assert not link.writes and link.resets == 1

    link = SimulatedIsp(installed)
    link.update = neutral.NEUTRAL_UPDATE
    link.data[0x80000] ^= 1
    assert run(link, False)[0] == 'read_only_checks_passed'
    assert 'live firmware range does not match' in run(link)[0]
    assert not link.writes and link.resets == 2

    link = SimulatedIsp(installed, fault='link_lost_mid_write')
    link.update = neutral.NEUTRAL_UPDATE
    result, events = run(link)
    assert 'Simulated link loss' in result and link.resets == 0
    assert any(event == 'isp_reset_withheld' for event, _ in events)

    with patch.object(neutral_launcher.sys, 'platform', 'win32'), redirect_stdout(StringIO()):
        with patch('builtins.input', return_value='APPLY'), \
                patch.object(launcher, 'run_core', return_value='read_only_checks_passed') as core:
            assert neutral_launcher.main([]) == 0
            core.assert_called_once_with('check', None, update=neutral.NEUTRAL_UPDATE)
        with patch('builtins.input', return_value='APPLY NEUTRAL'), \
                patch.object(launcher, 'run_core', side_effect=['read_only_checks_passed',
                                                               'repair_written_and_verified']) as core:
            assert neutral_launcher.main([]) == 0
            assert core.call_args_list == [call('check', None, update=neutral.NEUTRAL_UPDATE),
                                           call('apply', None, update=neutral.NEUTRAL_UPDATE)]
    print('Neutral update checked on installed, stock, already-neutral and interrupted Flash.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with Python assertions enabled.')
    test(args.reference)
    test_neutral(args.reference)
