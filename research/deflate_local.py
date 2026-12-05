"""Inspect and locally re-encode one region of a raw DEFLATE stream."""

import argparse
import sys
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import zlib

LENGTH_BASE = (3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
               35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258)
LENGTH_EXTRA = (0,) * 8 + tuple(i for i in range(1, 6) for _ in range(4)) + (0,)
DISTANCE_BASE = tuple(i + 1 if i < 4 else ((2 + (i & 1)) << (i // 2 - 1)) + 1
                      for i in range(30))
DISTANCE_EXTRA = tuple(max(0, i // 2 - 1) for i in range(30))
ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)


class BitReader:
    def __init__(self, data):
        self.data = data + b'\0\0\0'
        self.pos = 0

    def peek(self):
        i = self.pos // 8
        return (self.data[i] | self.data[i + 1] << 8 | self.data[i + 2] << 16) >> (self.pos % 8)

    def take(self, size):
        value = self.peek() & ((1 << size) - 1)
        self.pos += size
        return value


class Huffman:
    def __init__(self, lengths):
        self.width = max(lengths)
        self.mask = (1 << self.width) - 1
        self.table = [None] * (self.mask + 1)
        self.code = {}
        index = 0
        for length in range(1, self.width + 1):
            index <<= 1
            for symbol, size in enumerate(lengths):
                if size != length:
                    continue
                bits = int(f'{index:0{length}b}'[::-1], 2)
                self.code[symbol] = bits, length
                for key in range(bits, len(self.table), 1 << length):
                    self.table[key] = symbol, length
                index += 1

    def read(self, reader):
        symbol, size = self.table[reader.peek() & self.mask]
        reader.pos += size
        return symbol


@dataclass(frozen=True, slots=True)
class Token:
    output: int
    bit: int
    size: int
    distance: int


@dataclass(frozen=True, slots=True)
class Block:
    literals: Huffman | None
    distances: Huffman | None
    start: int
    end: int


def dynamic_tables(reader):
    num_lit = 257 + reader.take(5)
    num_dist = 1 + reader.take(5)
    num_code = 4 + reader.take(4)
    widths = [0] * 19
    for symbol in ORDER[:num_code]:
        widths[symbol] = reader.take(3)
    codes = Huffman(widths)
    lengths = []
    while len(lengths) < num_lit + num_dist:
        symbol = codes.read(reader)
        if symbol < 16:
            lengths.append(symbol)
        elif symbol == 16:
            lengths.extend([lengths[-1]] * (reader.take(2) + 3))
        elif symbol == 17:
            lengths.extend([0] * (reader.take(3) + 3))
        else:
            lengths.extend([0] * (reader.take(7) + 11))
    return Huffman(lengths[:num_lit]), Huffman(lengths[num_lit:])


def parse(stream):
    reader = BitReader(stream)
    blocks = []
    tokens = []
    output = 0
    final = 0
    while not final:
        final = reader.take(1)
        kind = reader.take(2)
        first = len(tokens)
        if kind == 0:
            reader.pos = (reader.pos + 7) & ~7
            size = reader.take(16)
            if reader.take(16) != size ^ 65535:
                raise ValueError('Invalid stored DEFLATE block')
            reader.pos += size * 8
            output += size
            continue
        if kind == 1:
            literals = Huffman([8] * 144 + [9] * 112 + [7] * 24 + [8] * 8)
            distances = Huffman([5] * 32)
        elif kind == 2:
            literals, distances = dynamic_tables(reader)
        else:
            raise ValueError('Invalid DEFLATE block type')
        while True:
            pos = reader.pos
            symbol = literals.read(reader)
            if symbol == 256:
                break
            distance = 0
            size = 1
            if symbol >= 257:
                code = symbol - 257
                size = LENGTH_BASE[code] + reader.take(LENGTH_EXTRA[code])
                code = distances.read(reader)
                distance = DISTANCE_BASE[code] + reader.take(DISTANCE_EXTRA[code])
            tokens.append(Token(output, pos, size, distance))
            output += size
        blocks.append(Block(literals, distances, first, len(tokens)))
    if (reader.pos + 7) // 8 != len(stream):
        raise ValueError('DEFLATE extent mismatch')
    return blocks, tokens, output


def encoding_options(data, begin, end, literals, distances):
    occurrences = defaultdict(list)
    for pos in range(max(0, begin - 32768), end):
        occurrences[data[pos:pos + 3]].append(pos)
    result = {}
    for pos in range(begin, end):
        options = {}
        if data[pos] in literals.code:
            bits, size = literals.code[data[pos]]
            options[1, size] = bits
        if end - pos >= 3:
            starts = occurrences[data[pos:pos + 3]]
            lo = bisect_left(starts, pos - 32768)
            hi = bisect_left(starts, pos)
            for start in reversed(starts[lo:hi]):
                distance = pos - start
                dcode = bisect_right(DISTANCE_BASE, distance) - 1
                if dcode not in distances.code:
                    continue
                dbits, dsize = distances.code[dcode]
                limit = min(end - pos, 258)
                size = 3
                while size < limit and data[start + size] == data[pos + size]:
                    size += 1
                for length in range(3, size + 1):
                    code = bisect_right(LENGTH_BASE, length) - 1
                    if code + 257 not in literals.code:
                        continue
                    bits, n = literals.code[code + 257]
                    bits |= (length - LENGTH_BASE[code]) << n
                    n += LENGTH_EXTRA[code]
                    bits |= dbits << n
                    n += dsize
                    bits |= (distance - DISTANCE_BASE[dcode]) << n
                    n += DISTANCE_EXTRA[dcode]
                    options.setdefault((length, n), bits)
        result[pos] = [(length, size, bits) for (length, size), bits in options.items()]
    return result


def encode_exact(data, begin, end, bit_count, literals, distances):
    options = encoding_options(data, begin, end, literals, distances)
    states = {begin: {0: 0}}
    for pos in range(begin, end):
        for used, value in states.pop(pos, {}).items():
            for length, width, bits in options[pos]:
                if used + width <= bit_count:
                    choices = states.setdefault(pos + length, {})
                    choices.setdefault(used + width, value | (bits << used))
    return states.get(end, {}).get(bit_count)


def patch_local(stream, offset, replacement):
    original = zlib.decompress(stream, -15)
    data = original[:offset] + replacement + original[offset + len(replacement):]
    blocks, tokens, output = parse(stream)
    if output != len(original):
        raise ValueError('DEFLATE token length mismatch')
    outputs = [token.output for token in tokens]
    first = bisect_right(outputs, offset) - 1
    last = bisect_left(outputs, offset + len(replacement))
    # Include later tokens whose dictionary lookup touches the edited bytes.
    changed = {pos for pos in range(offset, offset + len(replacement)) if data[pos] != original[pos]}
    for i in range(last, len(tokens)):
        t = tokens[i]
        if t.output > offset + len(replacement) + 32768:
            break
        if t.distance and any(t.output - t.distance <= pos < t.output - t.distance + t.size for pos in changed):
            last = i + 1
    block = next((b for b in blocks if b.start <= first and last < b.end), None)
    if block is None or tokens[last].output - tokens[first].output > 256:
        return None
    for context in range(16):
        for before in range(context + 1):
            after = context - before
            i, j = first - before, last + after
            if i < block.start or j >= block.end:
                continue
            t1, t2 = tokens[i], tokens[j]
            if t2.output - t1.output > 256:
                continue
            count = t2.bit - t1.bit
            encoded = encode_exact(data, t1.output, t2.output, count, block.literals, block.distances)
            if encoded is None:
                continue
            a, b = t1.bit // 8, (t2.bit + 7) // 8
            low = t1.bit % 8
            mask = ((1 << count) - 1) << low
            old = int.from_bytes(stream[a:b], 'little')
            diff = ((old & ~mask) | (encoded << low)).to_bytes(b - a, 'little')
            patched = stream[:a] + diff + stream[b:]
            if zlib.decompress(patched, -15) == data:
                return patched
    return None


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
    import mst9u6_hdr_repair as repair

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path, help='Exact original 8 MiB backup.')
    args = parser.parse_args()
    image = repair.load_reference(args.reference)
    stream = image[repair.DEFLATE_START:repair.DEFLATE_END]
    encoded = patch_local(stream, repair.CALL - repair.RUNTIME_BASE, repair.SKIP_CALL)
    candidate = repair.build(image)
    repair.require(encoded == candidate[repair.DEFLATE_START:repair.DEFLATE_END],
                   'The local encoder did not reproduce the released DEFLATE stream.')
    print(f'Reproduced the released DEFLATE stream ({len(stream):,} bytes).')
    print(f'Candidate SHA-256 {repair.sha(candidate)}')


if __name__ == '__main__':
    main()
