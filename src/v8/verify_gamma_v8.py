"""Check the RGB LUT written by the native gamma loaders in V8."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "archive/hdr-auto")]

import build_v8
import verify_gamma_e2e as gamma


def select_alternate(cpu):
    cpu.r[3] = 1
    cpu.pc = cpu.r[9]


def main():
    v7 = (HERE / "firmware-v7.bin").read_bytes()
    v8 = (HERE / "firmware-v8.bin").read_bytes()
    assert v8 == build_v8.build_v8(v7)
    linear = [16 * code for code in range(1024)]
    cases = 0
    loaders = [(entry, {}, gamma.g.LUT) for entry in gamma.ENTRIES]
    loaders.append(("hdr_auto", {0x294C75: select_alternate}, 0xC25040))
    for entry, overrides, lut_base in loaders:
        for selector in ((0, 0), (0, 3), (0, 4)):
            for state in gamma.STATES:
                result = gamma.run(v8, entry, state, selector=selector, extra=overrides, lut_base=lut_base)
                assert result["err"] is None, (entry, selector, state, result["err"])
                assert result["tables"] == ["default"] * 3, (entry, selector, state)
                assert all(channel == linear for channel in result["lut"].values()), (
                    entry, selector, state)
                cases += 1
                print(f"PASS {entry} {selector} {state} RAM {lut_base:#x}", flush=True)

    for config in (3, 4):
        control = gamma.run(v7, "hdr_auto", "valid", selector=(0, config))
        assert control["err"] is None
        assert control["tables"] == [f"cfg{config}-{channel}" for channel in "RGB"]
        assert any(channel != linear for channel in control["lut"].values())
        print(f"PASS V7 cfg{config} control", flush=True)

    for entry, overrides, lut_base in loaders:
        if entry == "hdr_auto":
            disabled = gamma.run(v8, entry, "valid", selector=(0, 3),
                                 enable=0, extra=overrides, lut_base=lut_base)
            assert disabled["err"] is None
            assert all(value is None for channel in disabled["lut"].values() for value in channel)
    print(f"All {cases} V8 gamma cases passed, plus two V7 controls and both disabled HDR Auto paths.")


if __name__ == "__main__":
    main()
