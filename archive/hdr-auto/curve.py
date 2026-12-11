"""
Gamma fallback table generator + encoder for MST9U6 firmware.

Curve design (reference: ITU-R BT.2390 Hermite highlight roll-off convention):
  - below knee: y = x * 16  (identical to factory linear fallback)
  - above knee: cubic Hermite from (knee, knee*16) to (1023, 16380),
    start tangent 16 (continuous with linear section), end tangent ~0
    (smooth shoulder, no hard clip at top)
  - endpoint 16380 (0x3FFC) is the maximum encodable value in this format
    (16383 is not representable: value = base*64 + L*4, max base 16320 + 60)

Table format (reverse-engineered from firmware decoder at 0x297788):
  - 62 groups of 5 bytes -> samples 0..247
      byte layout: [ctrl][d0][d1][d2][d3]
      sample 0        : absolute, ((d0<<2)|(ctrl&3))<<4   (must be mult of 16, <=16368)
      sample j (k=1..3 within group, and k=0 of later groups):
          base = prev & ~63
          delta = value - base = H*64 + L*4 + M, 0 <= delta <= 1023
          data byte = H<<4 | L ; ctrl bits 2k..2k+1 = M
  - tail ctrl byte (index 310), 8 data bytes (311..318) -> samples 248..255
      delta must be EVEN: value = base + H*64 + L*4 + bit*2, bit from ctrl byte bit k
  - final byte (319) -> sample 256
      value = (prev>>6 + H)<<6 + L*4   (max 16380)
Firmware afterwards enforces monotonicity (if prev > next: next = prev).

Encoding strategy: quantize every control value to a multiple of 4 and make
sample 0 a multiple of 64. Then every delta is a multiple of 4, so M=0
everywhere and all ctrl bytes are zero.
"""

FULL_SCALE = 16380          # max encodable (0x3FFC)
KNEE_IN = 768               # shoulder starts at input code 768 (75%)
END_TANGENT = 0.0           # slope at top of shoulder (codes per code)


def shoulder_lut(knee=KNEE_IN, end_tangent=END_TANGENT, full=FULL_SCALE):
    """1024-point target LUT: linear below knee, Hermite shoulder above."""
    lut = []
    y0 = knee * 16.0
    y1 = float(full)
    m0 = 16.0               # tangent at knee (continuity with linear part)
    m1 = float(end_tangent) # tangent at top
    w = 1023 - knee
    for x in range(1024):
        if x <= knee:
            lut.append(x * 16)
        else:
            t = (x - knee) / w
            h00 = 2 * t ** 3 - 3 * t ** 2 + 1
            h10 = t ** 3 - 2 * t ** 2 + t
            h01 = -2 * t ** 3 + 3 * t ** 2
            h11 = t ** 3 - t ** 2
            lut.append(h00 * y0 + h10 * m0 * w + h01 * y1 + h11 * m1 * w)
    return lut


def quantize_controls(lut):
    """Sample every 4th point -> 257 control values, quantized to mult of 4,
    monotonic, and encodable (sample0 mult of 64, tail deltas even,
    final <= FULL_SCALE)."""
    vals = [lut[i * 4] if i < 256 else lut[1023] for i in range(257)]
    q = []
    for i, v in enumerate(vals):
        v = int(round(v / 4.0)) * 4
        if i == 0:
            v = int(round(v / 64.0)) * 64
        v = min(v, FULL_SCALE)
        if q and v < q[-1]:
            v = q[-1]
        q.append(v)
    q[256] = min(q[256], FULL_SCALE)
    # repair tail constraints: samples 248..255 delta even (auto if mult of 4),
    # sample 256 delta mult of 4 (auto). Ensure final delta <= 15*64+60.
    assert all(a <= b for a, b in zip(q, q[1:])), "not monotonic"
    return q


def encode(vals):
    """Encode 257 control values into the 320-byte firmware table."""
    assert len(vals) == 257
    out = bytearray(320)

    def put_group_sample(j, v, prev):
        g, k = divmod(j, 4)
        ctrl_idx = g * 5
        data_idx = g * 5 + 1 + k
        if j == 0:
            assert v % 64 == 0 and v <= 16368
            out[data_idx] = v >> 6
            out[ctrl_idx] |= (v >> 4) & 3
            return v
        base = prev & ~63
        delta = v - base
        assert 0 <= delta <= 1023, f"sample {j}: delta {delta}"
        assert delta % 4 == 0, f"sample {j}: delta {delta} not mult of 4"
        out[data_idx] = ((delta >> 6) << 4) | ((delta >> 2) & 0xF)
        out[ctrl_idx] |= (delta & 3) << (2 * k)
        return v

    prev = None
    for j in range(248):
        prev = put_group_sample(j, vals[j], prev)

    # tail: ctrl byte 310 bits 0..7, data bytes 311..318 -> samples 248..255
    for k in range(8):
        j = 248 + k
        v = vals[j]
        base = prev & ~63
        delta = v - base
        assert 0 <= delta <= 1023 and delta % 4 == 0, f"tail {j}: delta {delta}"
        out[311 + k] = ((delta >> 6) << 4) | ((delta >> 2) & 0xF)
        out[310] |= ((delta >> 1) & 1) << k
        prev = v

    # final byte 319 -> sample 256
    v = vals[256]
    base = (prev >> 6) << 6
    delta = v - base
    assert 0 <= delta <= 15 * 64 + 60 and delta % 4 == 0, f"final delta {delta}"
    out[319] = ((delta >> 6) << 4) | ((delta >> 2) & 0xF)
    return bytes(out)


if __name__ == "__main__":
    lut = shoulder_lut()
    ctrl = quantize_controls(lut)
    blob = encode(ctrl)
    print("curve samples (input -> control value):")
    for i in (0, 64, 128, 192, 224, 240, 248, 252, 255, 256):
        print(f"  in {i*4:4d}: {ctrl[i]:5d} (0x{ctrl[i]:04X})")
    print(f"encoded {len(blob)} bytes, sha1-ish check: {sum(blob) & 0xFFFF:04X}")
    with open("new_table.bin", "wb") as fh:
        fh.write(blob)
    print("wrote new_table.bin")
