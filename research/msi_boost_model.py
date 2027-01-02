"""Numerical reconstruction of the X24 EOTF Boost LUT for non-black statistics."""

from dataclasses import dataclass
import struct


def f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def lookup(table, index):
    # The firmware uses truncation and round-to-nearest, not ceil.
    if index >= 100:
        return table[100]
    low, high = int(index), int(index + 0.5)
    if high == low:
        return table[low]
    return f32(table[low] + f32((index - low) * f32(table[high] - table[low])))


@dataclass
class Curve:
    mean_percent: float
    white: float
    energy: float
    selected: float
    gain: float
    table_gain: float
    start: int
    end: int
    points: list
    target: list


def calculate(table, mean, peak, weight=0, reference=975.0):
    """Model the observed 8-bit statistics, 101-entry reference and 14-bit output."""
    if not 0 < mean <= peak <= 255:
        raise ValueError("Expected positive mean <= peak <= 255")
    apl = f32(f32(mean) / 255 * 100)
    white = f32(f32(apl * 255) / peak)
    if apl < 10 and 1 <= weight <= 12:
        white = f32(f32(f32(white * (12 - weight)) + f32(apl * weight)) / 12)
    power = (peak / 255) ** 2.2
    energy = f32(power * white)
    product = f32(white * f32(reference * power))
    selected = white
    if energy > 3 and white >= 0.25:
        best = 100000.0
        for i in range(1, int(white * 4) + 1):
            index = i / 4
            error = abs(f32(f32(product / index) - lookup(table, index)))
            if error < best:
                selected, best = index, error
    gain = f32(f32(selected / white) ** (1 / 2.2) * 255 / peak)
    if energy <= 3 or gain < 1:
        gain = selected = 1.0
    gain = min(gain, f32(7.9))
    ratio = f32(min(lookup(table, selected), reference) / reference) ** (1 / 2.2)
    table_gain = f32(1 / ratio)
    end = peak * 1023 // 255
    start = int(ratio * 1023)
    if end < start:
        start = end * 90 // 100
    points = []
    if abs(f32(gain - table_gain)) < f32(0.02) or end <= start:
        start = end = int(f32(1023 / gain))
        lo = hi = 16383
    else:
        hi = min(int(f32(gain * end) * 16), 16383)
        if min(int(f32(table_gain * start) * 16), 16383) < hi:
            start = start * 90 // 100
            low_float = f32(table_gain * start) * 16
            lo = min(int(low_float), 16383)
        else:
            lo = hi * 90 // 100
            start = int(f32(lo / (table_gain * 16)))
            low_float = f32(table_gain * start) * 16
        if lo != hi:
            delta = f32(hi - low_float)
            for i in range(1, 6):
                # Five samples of a sigmoid. 2.7182 is the binary's constant.
                value = delta / (1 + 1 / 2.7182**i)
                points.append(int(f32(low_float + 2 * (value - 0.5 * delta))))
    # Spread the five equal-width intervals over whole input codes.
    step = (end - start) // 5
    end = start + step * 5
    target = []

    def line(x0, x1, y0, y1):
        for x in range(x0, x1):
            y = y0 + int((y1 - y0) * (x - x0) / (x1 - x0))
            target.append(min(16383, max(y, target[-1] if target else 0)))

    line(0, start, 0, lo)
    for n, y in enumerate(points):
        line(start + n * step, start + (n + 1) * step, points[n - 1] if n else lo, y)
    line(end, 1023, hi, 16383)
    target.append(16383)
    assert len(target) == 1024
    return Curve(apl, white, energy, selected, gain, table_gain, start, end, points, target)


def update(target, previous):
    """Only for the Boost preset's observed step exponent 1."""
    assert len(target) == len(previous) == 1024
    return [min(y, old + 2) for y, old in zip(target[:-1], previous[:-1])] + [16383]
