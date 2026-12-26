"""Replay the 27UD-10 HDR10 detector through return, including preset reloads."""
import hashlib
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src/v10"), str(ROOT / "src/v8")]
import build_v10
from verify_gamma_v8 import gamma, run_hdr10_detector

MODES = ("Auto", "Photo", "Movie", "Game", "TB400")
PRESETS = {1: 0x267410, 2: 0x268C10, 3: 0x26A410}
V10_SHA = "3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92"


def check(image, name, mode, *, record_ok=True, native_white=False):
    result = run_hdr10_detector(image, mode, record_ok=record_ok,
                                force_native_at_mapping=native_white)
    calibrated = record_ok and name != "V10" and mode in (0, 4)
    descriptor = 0x25D15E if mode in PRESETS else 0x25D138
    assert result.descriptors == (set() if calibrated else {descriptor})
    assert result.gain_enabled == int(calibrated)
    assert (0x2935E3 in result.trace) == calibrated
    assert len(result.sources) == 1 and (result.sources[0] != result.static) == calibrated
    if calibrated:
        expected_xy = (0.3250, 0.3450)  # Synthetic record, not a physical measurement.
    elif mode in PRESETS:
        expected_xy = (0.3265, 0.3310)
    else:
        expected_xy = (0.3127, 0.3290) if name == "V10" else (0.3150, 0.3350)
    assert len(result.matrix_inputs) == 1
    panel, target = result.matrix_inputs[0]
    assert all(abs(x - y) < 1e-6 for x, y in zip(panel, expected_xy)), panel
    target_xy = expected_xy if native_white else (0.3127, 0.3290)
    assert all(abs(x - y) < 1e-6 for x, y in zip(target, target_xy)), target

    # Each pass must cover every destination once. Check ordering before
    # comparing the last pass with independently read emulated RAM.
    addresses = list(range(0xC23840, 0xC25040, 2))
    writers = [0x347B47] + ([0x347B81] if mode in PRESETS else [])
    assert [(pc, addr) for pc, addr, _ in result.writes] == [
        (pc, addr) for pc in writers for addr in addresses]
    values = [v for _, _, v in result.writes]
    if name == "V10":
        assert values[:3072] == [16 * x for x in range(1024)] * 3
    if mode in PRESETS:
        slot = 0x26C154 + 12 * mode
        assert result.preset_slots == [slot]
        runtime = gamma.runtime(image)
        pointers = struct.unpack_from("<3I", runtime, slot - 0x200000)
        assert pointers == tuple(PRESETS[mode] + c * 0x800 for c in range(3))
        expected = [v for p in pointers for v in struct.unpack_from("<1024H", runtime, p - 0x200000)]
        assert values[3072:] == expected
    else:
        assert not result.preset_slots
    remaining = [v for c in range(3) for v in result.lut[c]]
    assert remaining == values[-3072:]
    label = MODES[mode] if record_ok else MODES[mode] + " (record unavailable)"
    if native_white:
        label += " (forced native branch)"
    print(name, label, "panel", expected_xy, "target", target_xy, "writes", len(values),
          "at 512", values[512:3072:1024], "->", remaining[512::1024], flush=True)
    return values


def main():
    factory = (ROOT / "research/reference/original-8m.bin").read_bytes()
    v10 = build_v10.build_v10()
    assert hashlib.sha256(v10).hexdigest() == V10_SHA
    before, after = gamma.runtime(factory), gamma.runtime(v10)
    for base in (*PRESETS.values(), 0x261410):
        start = base - 0x200000
        assert before[start:start + 0x1800] == after[start:start + 0x1800]
    for mode in range(5):
        old = check(factory, "Factory", mode)
        new = check(v10, "V10", mode)
        assert old[:3072] != new[:3072]
        if mode in PRESETS:
            assert old[3072:] == new[3072:]
    for name, image in (("Factory", factory), ("V10", v10)):
        check(image, name, 0, record_ok=False)
    check(v10, "V10", 3, native_white=True)
    print("PASS HDR10 descriptor selection, write order and LUT RAM at detector return")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    main()
