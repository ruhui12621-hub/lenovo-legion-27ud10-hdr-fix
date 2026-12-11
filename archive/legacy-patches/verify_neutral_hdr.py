"""Reproduce the HDR saturation patch and exercise its firmware branches offline."""

import argparse
import sys
from pathlib import Path

legacy = Path(__file__).resolve().parent
research = legacy.parents[1] / 'research'
sys.path[:0] = [str(legacy), str(research / 'vendor' / 'aeon'), str(research)]
import mst9u6_hdr_neutral as neutral
import mst9u6_hdr_repair as repair
import runtime_fixtures as fw
from deflate_local import encode_exact, parse
from verify_boot import run_loader


def verify_encoding(installed, candidate):
    start, end = repair.DEFLATE_START, repair.DEFLATE_END
    original = installed[start:end]
    blocks, tokens, _ = parse(original)
    bit_start, bit_end = 4_089_112, 4_092_895
    window = {token.bit: (index, token) for index, token in enumerate(tokens)
              if token.bit in (bit_start, bit_end)}
    first, left = window[bit_start]
    last, right = window[bit_end]
    block = next(b for b in blocks if b.start <= first <= last < b.end)
    width = bit_end - bit_start
    replacement = encode_exact(repair.inflate(candidate), left.output, right.output,
                               width, block.literals, block.distances)
    assert replacement is not None and right.output - left.output == 738
    a, b = bit_start // 8, (bit_end + 7) // 8
    shift = bit_start % 8
    mask = ((1 << width) - 1) << shift
    existing = int.from_bytes(original[a:b], 'little')
    encoded = ((existing & ~mask) | (replacement << shift)).to_bytes(b - a, 'little')
    assert original[:a] + encoded + original[b:] == candidate[start:end]


def capture(image, preset, dolby):
    fw.IMAGE = image[repair.MAIN_START:repair.DEFLATE_START] + repair.inflate(image)
    cpu, wire, edges = fw.fixture(preset, 1)
    cpu.sb(fw.SETTINGS + 0x138, int(dolby))
    for axis in range(6):
        cpu.sb(fw.SETTINGS + 0x14D + axis, 40 + axis)
        cpu.sb(fw.SETTINGS + 0x153 + axis, 60 + axis)
    inputs = {0: [], 1: []}

    def log_slider(c):
        kind, value, _ = c.r[3:6]
        inputs[kind].append(value)
        fw.return_value(value)(c)

    cpu.stubs[0x384575] = log_slider
    for address in (0x34143B, 0x3419BA, 0x3415F1, 0x3414EB):
        cpu.stubs[address] = fw.return_value(0)
    cpu.call(0x38DA6F, 0, preset, int(dolby), sp=fw.STACK, limit=3000)
    assert not wire and not edges
    cpu.call(0x380CF6, 0, sp=fw.STACK, limit=350)
    cpu.call(0x341E71, 50, sp=fw.STACK, limit=500)
    assert edges == ['start', 'stop', 'start', 'stop']
    return inputs, tuple(wire)


def verify_presets(installed, candidate):
    for preset, name in enumerate(('HDR Photo', 'HDR Movie', 'HDR Game', 'TB400'), 1):
        for dolby in (False, True):
            before, original_panel = capture(installed, preset, dolby)
            after, actual_panel = capture(candidate, preset, dolby)
            assert len(before[0]) == len(before[1]) == 6
            assert before[0] == after[0] and original_panel == actual_panel
            assert after[1] == ([50] * 6 if preset <= 3 and not dolby else before[1])
            print(f'{name}, Dolby software HDR {dolby}: {before[1]} -> {after[1]}', flush=True)
        cpu, wire, edges = fw.display_fixture(preset)
        cpu.sh(fw.SECONDS, 2400)
        fw.run_sampled_second(cpu)
        assert not wire and not edges


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('--native', action='store_true', help='Also execute the original firmware inflater.')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Run with Python assertions enabled.')
    installed = repair.build(repair.load_reference(args.reference))
    candidate = neutral.build(installed)
    assert repair.sha(candidate) == neutral.TARGET_IMAGE_SHA
    verify_encoding(installed, candidate)
    verify_presets(installed, candidate)
    print('Equal-length compression, hue and gain controls, and the dimming threshold passed.', flush=True)
    if args.native:
        boot = run_loader(candidate, native=True, entry=0x257B, follow_ap_startup=True)
        assert boot['full_runtime_verified'] and boot['bytes_inflated'] == 2054576 and boot['handoff'] == '0x200100'
        print(f'Native boot verified {boot["bytes_inflated"]:,} decoded bytes and handoff {boot["handoff"]}.')


if __name__ == '__main__':
    main()
