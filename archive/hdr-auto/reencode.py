"""Deterministic, bit-exact local DEFLATE rewrite with a widened search window.

Same safety property as the repo's deflate_local.patch_local: the final
stream must satisfy zlib.decompress(patched) == (original with the requested
byte replacement), and the stream length is unchanged. The wider context
window is needed because the stock encoder is near-optimal around the
calibration-reader branch.
"""
import zlib
from bisect import bisect_left, bisect_right

from deflate_local import parse, encode_exact


def rewrite(stream, original, offset, replacement, max_context=48, max_span=768):
    data = original[:offset] + replacement + original[offset + len(replacement):]
    changed = {p for p in range(offset, offset + len(replacement)) if data[p] != original[p]}
    if not changed:
        return None
    blocks, tokens, output = parse(stream)
    outputs = [t.output for t in tokens]
    first = bisect_right(outputs, offset) - 1
    last = bisect_left(outputs, offset + len(replacement))
    for i in range(last, len(tokens)):
        t = tokens[i]
        if t.output > offset + len(replacement) + 32768:
            break
        if t.distance and any(t.output - t.distance <= p < t.output - t.distance + t.size
                              for p in changed):
            last = i + 1
    block = next((b for b in blocks if b.start <= first and last < b.end), None)
    if block is None:
        return None
    for context in range(max_context + 1):
        for before in range(context + 1):
            after = context - before
            i, j = first - before, last + after
            if i < block.start or j >= block.end:
                continue
            t1, t2 = tokens[i], tokens[j]
            if t2.output - t1.output > max_span:
                continue
            count = t2.bit - t1.bit
            enc = encode_exact(data, t1.output, t2.output, count,
                               block.literals, block.distances)
            if enc is None:
                continue
            a, b = t1.bit // 8, (t2.bit + 7) // 8
            low = t1.bit % 8
            mask = ((1 << count) - 1) << low
            old_int = int.from_bytes(stream[a:b], "little")
            diff = ((old_int & ~mask) | (enc << low)).to_bytes(b - a, "little")
            patched = stream[:a] + diff + stream[b:]
            if len(patched) == len(stream) and zlib.decompress(patched, -15) == data:
                return patched
    return None
