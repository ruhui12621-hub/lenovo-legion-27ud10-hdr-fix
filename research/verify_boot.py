"""Exercise the resident MST9U6 AEON loader with modeled Flash, DRAM and BDMA."""

import argparse
import json
import struct
import sys
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mst9u6_hdr_repair as repair

try:
    from aeonemu import CPU, Stop, A
except ModuleNotFoundError as error:
    if error.name != 'aeonemu':
        raise
    raise SystemExit('Set PYTHONPATH to the pinned AEON tools directory. See docs/research-record.md.') from error


STAGE2_SOURCE = 0x87BD
STAGE2_ENTRY = 0x01000100
DEFLATE_BUFFER = 0x01100000
HANDOFF = 0x200100
BDMA_BASE = 0xA0201200
SRAM_BASE = 0xB0000000


def relocated(address):
    return STAGE2_ENTRY + address - STAGE2_SOURCE


class BootCpu(CPU):
    def __init__(self, image, native=False):
        super().__init__(image, base=0, size=0x02C00000)
        self.flash = bytes(image)
        self.stubs.clear()
        self.bus = {}
        self.copies = []
        self.inflate_args = None
        self.inflate_return = None
        self.inflater_status = None
        self.bytes_inflated = None
        self.footer_length_reads = []
        self.crc_results = []
        self.logs = []
        self.native = native
        self.stubs.update({
            0x5D8B: self.log_message, 0x5DA4: self.log_message,
            0x621C: self.return_to_caller, 0x6714: self.return_to_caller,
            0x5168: self.ddr_ready, 0x543D: self.ddr_ready, 0x615D: self.bdma_crc32,
        })
        if not native:
            self.stubs[relocated(0xBC23)] = self.inflate
        self.stubs[relocated(0x8BCC)] = self.log_inflate_return
        self.decoded_instructions = {}

    @staticmethod
    def mapped(address):
        if SRAM_BASE <= address < SRAM_BASE + 0x2000:
            return address - SRAM_BASE + 0x01B00000
        return address

    def read(self, address, size):
        if 0xA0000000 <= address < 0xA1000000:
            return sum(self.bus.get(address + i, 0) << (8 * i) for i in range(size))
        if 0xC0000000 <= address < 0xC0000000 + len(self.flash):
            offset = address - 0xC0000000
            return int.from_bytes(self.flash[offset:offset + size], 'little')
        if address >= DEFLATE_BUFFER and relocated(0x8B94) <= self.pc <= relocated(0x8BB2):
            self.footer_length_reads.append(address - DEFLATE_BUFFER)
        offset = self._off(self.mapped(address), size)
        return int.from_bytes(self.mem[offset:offset + size], 'little')

    def write(self, address, value, size):
        value &= (1 << (8 * size)) - 1
        data = value.to_bytes(size, 'little')
        if 0xA0000000 <= address < 0xA1000000:
            for i, byte in enumerate(data):
                self.bus[address + i] = byte
            if address == BDMA_BASE and value == 1:
                self.do_bdma()
            if address == 0xA0005840 and value & 2:
                self.bus[0xA0005844] = 1
            return
        offset = self._off(self.mapped(address), size)
        self.mem[offset:offset + size] = data

    def lb(self, address): return self.read(address, 1)
    def lh(self, address): return self.read(address, 2)
    def lw(self, address): return self.read(address, 4)
    def sb(self, address, value): self.write(address, value, 1)
    def sh(self, address, value): self.write(address, value, 2)
    def sw(self, address, value): self.write(address, value, 4)

    def return_to_caller(self, _):
        self.pc = self.r[9]

    def ddr_ready(self, _):
        self.r[3] = 1
        self.pc = self.r[9]

    def log_message(self, _):
        start = self.r[3]
        end = self.mem.index(0, start)
        self.logs.append(bytes(self.mem[start:end]).decode('ascii', 'backslashreplace').strip())
        self.pc = self.r[9]

    def bdma_crc32(self, _):
        start, length, polynomial, seed = self.r[3:7]
        assert polynomial == 0x04C11DB7 and seed == 0
        assert start + length <= len(self.mem)
        result = repair.mstar_crc32(self.mem[start:start + length])
        self.crc_results.append([start, length, result])
        self.r[3] = result
        self.pc = self.r[9]

    def do_bdma(self):
        def split_word(register):
            return self.lh(BDMA_BASE + register) | self.lh(BDMA_BASE + register + 4) << 16

        mode = self.lh(BDMA_BASE + 8)
        source = split_word(0x10)
        target = split_word(0x18)
        count = split_word(0x20)
        assert mode in (0x4005, 0x4045, 0x4040), hex(mode)
        origin = self.mem if mode == 0x4040 else self.flash
        assert source + count <= len(origin) and target + count <= len(self.mem)
        self.mem[target:target + count] = origin[source:source + count]
        self.copies.append([mode, source, target, count])
        self.bus[BDMA_BASE + 4] = 8

    def inflate(self, _):
        # The real stream initialization and loader control flow run in AEON.
        # Only inflate(..., Z_FINISH) is substituted to avoid emulating millions of instructions.
        stream = self.r[3]
        self.record_inflate_args()
        source, input_size, target, output_size = self.inflate_args
        data = self.mem[source:source + input_size]
        decoder = zlib.decompressobj(-15)
        try:
            decoded = decoder.decompress(data, output_size)
        except zlib.error:
            self.r[3] = 0xFFFFFFFD
        else:
            self.mem[target:target + len(decoded)] = decoded
            self.sw(stream + 0x14, len(decoded))
            self.r[3] = 1 if decoder.eof else 0xFFFFFFFB
        self.pc = self.r[9]

    def record_inflate_args(self):
        stream = self.r[3]
        assert self.r[4] == 4
        self.inflate_args = [self.lw(stream + offset) for offset in (0, 4, 12, 16)]

    def log_inflate_return(self, _):
        self.inflate_return = self.r[3]
        del self.stubs[self.pc]

    def _exec(self, instruction, pc, next_pc):
        if instruction['name'].endswith(('.invalidate_line', '.syncwritebuffer')):
            return
        super()._exec(instruction, pc, next_pc)

    def step(self):
        pc = self.pc
        if self.native and pc == relocated(0xBC23):
            self.record_inflate_args()
        if pc == relocated(0x8A7C):
            self.inflater_status = self.r[3]
            self.bytes_inflated = self.lw(self.r[1] + 0x14)
        if pc in self.stubs:
            self.stubs[pc](self)
            return
        instruction = self.decoded_instructions.get(pc)
        if instruction is None:
            instruction = A.decode(self.mem, self._off(pc, 1), pc)
            if instruction is None or instruction['name'] is None:
                raise Stop(f'invalid instruction at {pc:#x}')
            self.decoded_instructions[pc] = instruction
        self.steps += 1
        self.pc = pc + instruction['len']
        self._exec(instruction, pc, self.pc)
        self.r[0] = 0


def run_loader(image, decompression_passes=True, native=False, entry=0x100, follow_ap_startup=False):
    cpu = BootCpu(image, native)
    cpu.pc = entry
    cpu.r[1] = SRAM_BASE + 0x1FEC
    # r11 is only needed when starting at the bank-selection checkpoint.
    cpu.r[11] = 0xA0000000
    limit = 150_000_000 if native else 30000
    while cpu.steps < limit and cpu.pc != HANDOFF:
        cpu.step()
    assert cpu.pc == HANDOFF, hex(cpu.pc)
    stream_size = struct.unpack_from('<I', image, 0x411CA)[0] - (repair.DEFLATE_START - repair.MAIN_START) - 6
    assert sorted(cpu.footer_length_reads) == list(range(stream_size, stream_size + 4))
    runtime = repair.inflate(image)
    if decompression_passes:
        assert cpu.inflate_return == 0 and cpu.bytes_inflated == len(runtime)
        assert cpu.mem[repair.RUNTIME_BASE:repair.RUNTIME_BASE + len(runtime)] == runtime
    else:
        assert cpu.bytes_inflated == 0x1000 and cpu.bytes_inflated < len(runtime)
        assert cpu.mem[repair.RUNTIME_BASE:repair.RUNTIME_BASE + cpu.bytes_inflated] == runtime[:cpu.bytes_inflated]
    ap_startup = None
    if follow_ap_startup:
        for _ in range(2_000_000):
            if cpu.pc == 0x396FD0:
                break
            cpu.step()
        assert cpu.pc == 0x396FD0, hex(cpu.pc)
        ap_startup = hex(cpu.pc)
    return {'inflate_args': cpu.inflate_args, 'inflate_return': cpu.inflate_return,
            'firmware_inflater_status': cpu.inflater_status, 'bytes_inflated': cpu.bytes_inflated,
            'full_runtime_verified': decompression_passes,
            'footer_byte_reads_relative_to_buffer': cpu.footer_length_reads,
            'entry': hex(entry), 'handoff': hex(HANDOFF), 'ap_startup_entered': ap_startup,
            'bdma_copies': cpu.copies,
            'bank_crc_engine_calls': cpu.crc_results, 'sboot_log': cpu.logs,
            'aeon_instructions': cpu.steps, 'native_inflate': native}


def rebuild_known_crc(image):
    struct.pack_into('<I', image, repair.MAIN_CRC,
                     repair.mstar_crc32(image[repair.MAIN_START:repair.MAIN_END]))
    struct.pack_into('>I', image, repair.PACKAGE_CRC, repair.mstar_crc32(image[:repair.PACKAGE_CRC]))
    repair.validate_known_checksums(image)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--native', action='store_true', help='Execute the firmware inflater in AEON.')
    parser.add_argument('--entry', type=lambda value: int(value, 0), choices=(0x100, 0x257B), default=0x100,
                        help='AEON reset entry or the later bank-selection checkpoint.')
    parser.add_argument('--case', choices=('reference', 'candidate', 'candidate_changed_trailer',
                                           'candidate_deliberately_short_output'),
                        help='Run just one case, useful for parallel native runs.')
    parser.add_argument('--report', type=Path, help='New JSON report.')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with Python assertions enabled.')
    original = repair.load_reference(args.reference)
    candidate = args.candidate.read_bytes()
    assert candidate == repair.build(original)
    report = {
        'reference_sha256': repair.sha(original), 'candidate_sha256': repair.sha(candidate),
        'scope': 'Normal single-image SPI boot from AEON code, with modeled clocks, DDR, BDMA and serial log.',
        'physical_boot_tested': False,
    }
    changed_trailer = bytearray(candidate)
    changed_trailer[repair.DEFLATE_END + 4:repair.MAIN_END] = b'\x00\x00'
    bad_size = bytearray(candidate)
    struct.pack_into('<I', bad_size, repair.DEFLATE_END, 0x1000)
    cases = (('reference', original, True), ('candidate', candidate, True),
             ('candidate_changed_trailer', rebuild_known_crc(changed_trailer), True),
             ('candidate_deliberately_short_output', rebuild_known_crc(bad_size), False))
    for label, image, expect_pass in cases:
        if args.case and args.case != label:
            continue
        print(f'Emulating {label}', file=sys.stderr, flush=True)
        result = run_loader(image, expect_pass, args.native, entry=args.entry,
                            follow_ap_startup=expect_pass and label == 'candidate')
        result['input_sha256'] = repair.sha(image)
        result['trailer_bytes'] = image[repair.DEFLATE_END + 4:repair.MAIN_END].hex()
        result['known_crc32_fields'] = [f'0x{value:08x}' for value in repair.validate_known_checksums(image)]
        report[label] = result
    result_json = json.dumps(report, indent=2)
    if args.report:
        repair.write_new(args.report, (result_json + '\n').encode())
    print(result_json)


if __name__ == '__main__':
    main()
