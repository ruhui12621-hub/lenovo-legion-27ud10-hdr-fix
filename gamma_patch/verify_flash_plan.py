"""Offline end-to-end test of the EXE's flash session logic.

Simulates the SPI Flash in memory and drives mst9u6_flash.run_session() through
the real audit, erase, program and readback code. No hardware is touched.
"""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(REPO / 'src'), str(HERE)]

import mst9u6_flash as flash
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import flash_gamma_v2 as plan

PAGE, SECTOR = flash.PAGE, flash.SECTOR


class SimFlash:
    """In-memory SPI Flash with the same callable surface as FlashIsp."""

    def __init__(self, image):
        self.mem = bytearray(image)
        self.update = plan.GAMMA_UPDATE
        self.armed = False
        self.mutation_attempted = False
        self.erases = []
        self.programs = []
        self.edid_bytes = b'GammaV2-SIM-EDID'.ljust(256, b'\0')

    def edid(self):
        return self.edid_bytes

    def enter_isp(self):
        pass

    def exit_isp(self):
        pass

    def read_sector(self, address):
        repair.require(0 <= address and address + SECTOR <= flash.PREFIX_SIZE,
                       f'Read outside the Flash prefix at 0x{address:06x}.')
        return bytes(self.mem[address:address + SECTOR])

    def read_page(self, address):
        return bytes(self.mem[address:address + PAGE])

    def probe_chunk_transport(self, reference):
        pass

    def probe_write_latch(self):
        pass

    def erase_sector(self, address):
        repair.require(address in self.update.write_order,
                       f'Erase outside the allowed target sectors: 0x{address:06x}.')
        self.mutation_attempted = True
        self.erases.append(address)
        self.mem[address:address + SECTOR] = b'\xff' * SECTOR

    def program_chunk(self, address, data):
        repair.require(address % flash.CHUNK == 0 and len(data) == flash.CHUNK
                       and address // SECTOR * SECTOR in self.update.write_order,
                       f'Program outside an allowed aligned range: 0x{address:06x}.')
        self.mutation_attempted = True
        self.programs.append(address)
        self.mem[address:address + len(data)] = data


def run(image, apply, label):
    link = SimFlash(image)
    events = []

    def log(event, **details):
        events.append(event)

    # Device identity/transport checks are unchanged upstream code; stub them.
    original_verify = flash.verify_device
    flash.verify_device = lambda link, log: None
    try:
        edid, outcome = flash.run_session(link, apply, log, settle=lambda _: None)
    finally:
        flash.verify_device = original_verify
    return link, outcome, edid, events


def check(name, condition, detail=''):
    print(f'  {"PASS" if condition else "FAIL"}  {name}  {detail}')
    return bool(condition)


def main():
    orig = (REPO / 'research/reference/original-8m.bin').read_bytes()
    dual_img = dual.build_offline(orig)
    cand = (HERE / 'firmware-gamma-v2.bin').read_bytes()

    report = {'candidate_sha256': plan.TARGET_SHA, 'cases': {}, 'all_passed': False}
    results = []

    cases = (
        ('factory', orig, plan.WRITE_FACTORY),
        ('installed_dual_patch', dual_img, plan.WRITE_DUAL),
        ('already_gamma_v2', cand, ()),
    )
    for label, image, expected_erases in cases:
        for apply in (False, True):
            link, outcome, edid, events = run(image, apply, label)
            tag = f'{label}-{"apply" if apply else "check"}'
            checks = []
            expected_outcome = ('already_repaired' if label == 'already_gamma_v2'
                                else ('repair_written_and_verified' if apply
                                      else 'read_only_checks_passed'))
            checks.append(check(f'{tag}: outcome', outcome == expected_outcome, outcome))
            if label == 'already_gamma_v2' or not apply:
                checks.append(check(f'{tag}: no erase (read-only)', link.erases == []))
            else:
                checks.append(check(f'{tag}: erase order',
                                    tuple(link.erases) == expected_erases,
                                    str([hex(a) for a in link.erases])))
            if apply and label != 'already_gamma_v2':
                checks.append(check(f'{tag}: full prefix matches candidate',
                                    bytes(link.mem[:flash.PREFIX_SIZE]) == cand[:flash.PREFIX_SIZE]))
                checks.append(check(f'{tag}: all sectors verified logged',
                                    'all_sectors_verified' in events))
            checks.append(check(f'{tag}: EDID unchanged', edid == link.edid_bytes))
            results.extend(checks)
            report['cases'][tag] = {
                'outcome': outcome,
                'erased_sectors': [hex(a) for a in link.erases],
                'programmed_chunks': len(link.programs),
                'events': len(events),
                'passed': all(checks),
            }

    report['all_passed'] = all(results)
    (HERE / 'flash-plan-verification.json').write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'\nFlash session simulation: {"PASS" if report["all_passed"] else "FAIL"}')
    return 0 if report['all_passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
