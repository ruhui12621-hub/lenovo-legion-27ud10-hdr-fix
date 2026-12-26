"""Offline 27UD-10 control experiment. Build temporary variants in memory only."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools/aeon-patchkit"), str(ROOT / "src/v8")]
from mstar_patch_engine import apply_patch_spec
from verify_gamma_v8 import trace_hdr10


def experiment():
    original = (ROOT / "research/reference/original-8m.bin").read_bytes()
    variants = {
        "factory": None,
        "auto": ("e41e8d14d060e84e", ["bt.nop", "bt.nop", "bg.bleui r3,3,0x2953DB"]),
        "forced": ("e41e8d14", ["bg.jal 0x29D4BC"]),
    }
    records = {}
    for name, patch in variants.items():
        image = original
        if patch:
            expected, code = patch
            spec = {"patches": [{"address": "0x2956CE", "expect_hex": expected, "asm": code}]}
            image, _, _ = apply_patch_spec(original, spec)
        for mode in (0, 4):
            trace, sources, static, writes, _ = trace_hdr10(image, mode)
            use_static = name == "forced" or (name == "auto" and mode == 0)
            assert (0x2952B4 in trace) == use_static and (0x2935E3 in trace) != use_static
            assert len(sources) == 1
            if use_static:
                assert sources == [static]
            records[name, mode] = writes
            print(name, mode, "static" if use_static else "calibrated", len(writes), flush=True)

    assert records["factory", 0] != records["auto", 0] == records["forced", 0]
    assert records["factory", 4] == records["auto", 4] != records["forced", 4]
    print("PASS HDR10 detector to LUT writes, valid sample calibration, window 0")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    experiment()
