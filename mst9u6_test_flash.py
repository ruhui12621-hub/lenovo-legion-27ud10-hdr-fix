"""Run the complete updater against a modeled ISP bridge and SPI NOR, without hardware."""

import argparse
from pathlib import Path

import mst9u6_flash as updater
import mst9u6_hdr_repair as repair


SFDP = bytes.fromhex(
    '53464450000101ff00000109300000ffc2000104600000ff' + 'ff' * 24
    + 'e520f1ffffff ff0344eb086b083b04bbeeffffffffff00ffffff00ff0c205210d800ff'
    .replace(' ', '')
).ljust(128, b'\xff')


class SimulatedIsp(updater.FlashIsp):
    def __init__(self, original, fault=None):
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

    def edid(self):
        return b'simulated EDID'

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


def test(reference):
    original = repair.load_reference(reference)
    candidate = repair.build(original)

    def run(link, apply=True):
        events = []

        def log(event, **values):
            events.append((event, values))

        try:
            _, status = updater.run_session(link, original, candidate, apply, log, settle=lambda _: None)
        except RuntimeError as error:
            status = str(error)
        return status, events

    link = SimulatedIsp(original)
    assert run(link, False)[0] == 'read_only_checks_passed'
    assert link.writes == [] and link.resets == 1 and link.data == original
    print('check: no write-enable, erase or program commands')

    link = SimulatedIsp(original)
    assert run(link)[0] == 'repair_written_and_verified'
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
        ('unexpected_live_contents', 'live sectors do not consistently match', 1, 0),
        ('write_enable_rejected', 'did not accept Write Enable', 1, 0),
        ('erase_ignored', 'Erase verification failed', 0, 1),
        ('wrong_sector_erased', 'Erase changed neighboring sector', 0, 1),
        ('program_rejected', 'reported a failure or protection mode', 0, 1),
        ('short_program', 'Page verification failed', 0, 1),
        ('link_lost_mid_write', 'Simulated link loss', 0, 1),
    ):
        link = SimulatedIsp(original, fault)
        if fault == 'unexpected_live_contents':
            link.data[0x145100] ^= 1
        if fault == 'protected':
            link.status = 4
        outcome, events = run(link)
        assert error in outcome, (fault, outcome)
        assert link.resets == reset and sum(op == 0x20 for op, _ in link.writes) == erase_count
        assert bool([event for event, _ in events if event == 'isp_reset_withheld']) == (reset == 0)
        print(f'{fault}: stopped at expected check, reset count {reset}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with Python assertions enabled.')
    test(args.reference)
