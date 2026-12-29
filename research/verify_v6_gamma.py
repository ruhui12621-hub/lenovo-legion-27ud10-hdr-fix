"""Check the V6 highlight curve in ordinary HDR10 Auto and DV mode 0xC.

Run from the repository root with Python 3.12. All controls stay in memory.
"""
from hashlib import sha256
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/v8"))
from verify_gamma_v8 import HDR10_STATIC_TRACE, build_v7, build_v8, gamma, run_hdr10_detector

V8_SHA = "deb5a7238fff197cff9c72ecc0515a3ecddcfe7a50d177058b38a4d980af3837"


def restore_tables(v6):
    """Keep V6's white point and code, restoring only seven tables and the CRCs."""
    image = bytearray(v6)
    assert len(build_v7.TABLES) == 7
    for address in build_v7.TABLES:
        start = build_v7.flash_offset(address)
        slot = slice(start, start + 320)
        assert image[slot] == gamma.NEW_TABLE
        image[slot] = gamma.STOCK[slot]
    return build_v7.build_v6.finish(image)


def auto(image, *, record_ok=True, red=None):
    result = run_hdr10_detector(image, 0, red, record_ok=record_ok)
    # A failed record read skips the call at 0x2956CE and its return-one target.
    skipped = set() if record_ok else {0x2956CE, 0x29D4BC}
    assert result.trace == [pc for pc in HDR10_STATIC_TRACE if pc not in skipped]
    assert result.sources == [result.static] and not result.preset_slots
    # Check both the ordered writes and the independent RAM read at detector return.
    assert result.writes == [
        (0x347B47, gamma.g.LUT + 0x800 * c + 2 * x, result.lut[c][x])
        for c in range(3) for x in range(1024)
    ]
    return result.lut


def mode_c(image):
    result = gamma.run(image, "dv_mode_c", "valid", selector=(0, 3))
    assert result["err"] is None
    assert all(None not in result["lut"][c] for c in range(3))
    return result["lut"]


def differences(a, b):
    return sum(x != y for c in range(3) for x, y in zip(a[c], b[c], strict=True))


def check_shoulder(values):
    """Check the digital step and truncation examples in docs/hdr-auto-fix.md."""
    assert values[:769] == [16 * x for x in range(769)]
    assert values[-4:] == [16380] * 4
    for lo, hi, expected in ((768, 896, (16, 22, 41, 129)),
                             (896, 960, (13, 20, 18, 63)),
                             (960, 1023, (0, 13, 7, 28))):
        segment = values[lo:hi + 1]
        steps = [b - a for a, b in zip(segment, segment[1:])]
        counts = [len({v >> bits for v in segment}) for bits in (6, 4)]
        assert (min(steps), max(steps), *counts) == expected


def main():
    v6 = build_v7.build_v6.build_v6()
    assert sha256(v6).hexdigest() == build_v7.V6_SHA
    control = restore_tables(v6)
    baseline = auto(v6)
    for ok in (True, False):
        original = baseline if ok else auto(v6, record_ok=False)
        restored = auto(control, record_ok=ok)
        assert original == restored == baseline
        print(f"HDR10 Auto record_ok={ok}: 0/3072 entries changed", flush=True)

    shoulder = mode_c(v6)
    assert shoulder[0] == shoulder[1] == shoulder[2]
    assert gamma.key(shoulder) == [0, 4096, 8192, 12288, 14856, 15940, 16380]
    check_shoulder(shoulder[0])
    assert differences(shoulder, mode_c(control)) == 3068
    print("DV mode 0xC cfg3: 3068/3072 entries changed", flush=True)
    samples = {512: (7436, 7524, 7756), 768: (11785, 11953, 12284),
               896: (13790, 13995, 14351), 960: (14771, 14983, 15364),
               1023: (15727, 15963, 16304)}
    for x, expected in samples.items():
        assert tuple(baseline[c][x] for c in range(3)) == expected
        print(x, "Auto RGB", expected, "DV", shoulder[0][x])

    # Positive control. Move the shoulder to the red static slot in emulator RAM.
    assert auto(v6, red=gamma.NEW_TABLE) == {0: shoulder[0], 1: baseline[1], 2: baseline[2]}
    game = run_hdr10_detector(v6, 3)
    assert [v for pc, _, v in game.writes if pc == 0x347B47] == [
        v for c in range(3) for v in baseline[c]]
    assert game.preset_slots == [0x26C154 + 3 * 12]
    assert sum(pc == 0x347B81 for pc, _, _ in game.writes) == 3072
    assert [game.lut[c][512] for c in range(3)] == [7480] * 3
    assert baseline != game.lut
    print("PASS static red control and V6 Game preset reload", flush=True)

    # The restored control differs from the V7 release only in white xy and CRCs.
    candidate = bytearray(control)
    struct.pack_into("<2f", candidate, build_v7.flash_offset(build_v7.WHITE_X), *build_v7.D65)
    v7 = build_v7.build_v6.finish(candidate)
    assert sha256(v7).hexdigest() == build_v8.V7_SHA
    v8 = build_v8.build_v8(v7)
    assert sha256(v8).hexdigest() == V8_SHA
    assert auto(v7) == auto(v8) == baseline
    print("PASS V6, V7 and V8 HDR10 Auto RAM matches at all 3072 entries")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    main()
