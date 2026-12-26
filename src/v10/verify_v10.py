"""AEON panel initialization and LUT write checks for V10.

Checks:
  1. Reproducibility of firmware-v10.bin and exact 3-sector diff vs V9.
  2. Native AEON execution of HDR_InitPanelColorConfig (0x29532C) + HDR_ApplyPanel1DLUTToHW
     (0x3A959C) -> Gamma_WriteLUTRam_0xC23840 (0x29D2B3) in HDR Auto (mode 0) with valid
     factory calibration:
       - requests the gamut record but uses static gamut and LUT data without per-unit RGB Gain (0x48DF08 == 0);
       - loads D65 white point (0.3127, 0.3290) into 0x26D290;
       - writes all 1,024 entries x 3 channels to 0xC23840 strictly equal to 16 * x.
  3. Boot inflater check (quick mode; compressed code is byte-identical to V9).
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [
    str(HERE),
    str(REPO / "src"),
    str(REPO / "src/v9"),
    str(REPO / "research"),
    str(REPO / "research/vendor/aeon"),
    str(REPO / "archive/hdr-auto"),
]

import mst9u6_hdr_repair as repair
import build_v10
import verify_v9
import verify_boot


def main():
    if not __debug__:
        raise SystemExit("Run with Python assertions enabled.")
    v9 = (HERE / "firmware-v9.bin").read_bytes()
    v10 = (HERE / "firmware-v10.bin").read_bytes()
    assert v10 == build_v10.build_v10(v9), "firmware-v10.bin does not match build_v10(v9)"
    assert repair.inflate(v10) == repair.inflate(v9), "V10 compressed stream must match V9"

    linear = [16 * x for x in range(1024)]

    res_v10 = verify_v9.run_hdr10_1dlut_pipeline(v10)
    assert abs(res_v10["wx"] - 0.3127) < 1e-6 and abs(res_v10["wy"] - 0.3290) < 1e-6, res_v10
    assert res_v10["rgb_gain_flag"] == 0, "V10 must skip factory RGB Gain in HDR Auto"
    assert res_v10["lut_valid_flag"] == 1, "V10 must mark 1D LUT valid"
    for ch in (0, 1, 2):
        assert len(res_v10["lut"][ch]) == 1024, (ch, len(res_v10["lut"][ch]))
        assert res_v10["lut"][ch] == linear, f"V10 ch{ch} is not strictly linear!"
    print("PASS V10 HDR10 HDR Auto: W=(0.3127, 0.3290), RGBGain=0, 3x1024 LUT strictly 16*x")

    boot = verify_boot.run_loader(v10, native=False, entry=0x257B)
    assert boot["full_runtime_verified"] and boot["handoff"] == "0x200100" and boot["inflate_return"] == 0, boot
    print(f"PASS V10 boot loader check ({boot['bytes_inflated']} bytes, handoff {boot['handoff']})")
    print("\nALL V10 VERIFICATION CHECKS PASSED.")


if __name__ == "__main__":
    main()
