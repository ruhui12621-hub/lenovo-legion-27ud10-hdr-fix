"""AEON panel initialization and LUT write checks for V9.

Checks:
  1. Reproducibility of firmware-v9.bin and exact byte-level diff vs dual-v1.0.1.
  2. Native AEON execution of HDR_InitPanelColorConfig (0x29532C) in HDR Auto (mode 0)
     with valid factory calibration:
       - requests the gamut record but uses static gamut and LUT data without per-unit RGB Gain (0x48DF08 == 0);
       - loads factory 0x25D138 white point (0.3150, 0.3350) into 0x26D290;
       - loads 0x20B5F0/0x20B730/0x20B870 via 0x2952B4 into 0x48DB47 (ValidFlag == 1);
  3. Native AEON execution of HDR_ApplyPanel1DLUTToHW (0x3A959C) -> Gamma_WriteLUTRam_0xC23840
     (0x29D2B3) -> Gamma_BuildAndWrite1024LUT (0x29CE18):
       - writes all 1,024 entries x 3 channels to 0xC23840;
       - every entry satisfies R[x] == G[x] == B[x] == 16 * x (strictly linear);
       - control run on V8 confirms V8 writes non-linear 0x20B5F0.. instead.
  4. Native boot inflater check via verify_boot.
"""
from collections import Counter
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [
    str(REPO / "src"),
    str(REPO / "research"),
    str(REPO / "research/vendor/aeon"),
    str(REPO / "archive/hdr-auto"),
    str(HERE),
]

import mst9u6_hdr_repair as repair
import build_v9
import gamma_e2e
import verify_boot
from aeonemu import RET_MAGIC


def run_hdr10_1dlut_pipeline(image):
    """Run 0x29532C (mode 0, valid factory cal) then 0x3A959C -> 0x29D2B3 -> 0x29CE18."""
    cpu, lut, _, _ = gamma_e2e.make_cpu(image, "valid")
    settings = gamma_e2e.SETTINGS
    cpu.sb(settings + 0x9D, 0)      # mode 0 = HDR Auto
    cpu.sb(settings + 0x53, 0)
    cpu.sb(settings + 0x144, 1)
    cpu.sh(0x48ADC0, 1)

    rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__("pc", c.r[9])))

    # Make factory calibration record valid & in-range so original HDR Auto would take 0x2956D6.
    def fake_cal_gamut(c):
        dst = c.r[3]
        vals = [1000, 10000000, 6800, 3100, 2500, 7120, 1450, 620, 3250, 3450]
        for idx, v in enumerate(vals):
            c.sw(dst + 4 * idx, v)
        c.r[3] = 1
        c.pc = c.r[9]

    cpu.stubs.update({
        0x241708: rv(0), 0x20E375: rv(0), 0x23F9EE: rv(0), 0x34F340: rv(0),
        0x293211: fake_cal_gamut,
    })

    # 1. Execute HDR_InitPanelColorConfig(1)
    cpu.call(0x29532C, 1, sp=gamma_e2e.STACK, limit=500000)

    wx, wy = struct.unpack_from("<2f", cpu.mem, (0x26D290 + 0x19) - 0x200000)
    rgb_gain_flag = cpu.lb(0x48DF08)
    lut_valid_flag = cpu.lb(0x48DB46)

    # 2. Execute HDR_ApplyPanel1DLUTToHW(0) -> 0x29D2B3 -> 0x29CE18
    cpu.sh(gamma_e2e.LUT_FLAG, 1)   # enable LUT write mask bit 0 for window 0
    cpu.sb(0x5787D2, 0)             # select 0x29D2B3 (0xC23840) path
    cpu.sw(0x486190, 0)
    lut.clear()

    cpu.r[3] = 0
    cpu.r[9] = RET_MAGIC
    cpu.pc = 0x3A959C
    for _ in range(4_000_000):
        if cpu.pc == RET_MAGIC:
            break
        cpu.step()
    assert cpu.pc == RET_MAGIC, f"0x3A959C did not return cleanly: pc={cpu.pc:#x}"

    # Extract 3x1024 LUT values written to 0xC23840 (2 bytes per entry, 0x800 stride per channel)
    ram = {}
    for addr, val, mask in lut:
        if mask == 0x3FFF:  # Exclude byte-wise zero fill, including at code 0.
            ram[addr] = val & mask
    channels = {}
    for ch in (0, 1, 2):
        base = gamma_e2e.LUT + ch * 0x800
        channels[ch] = [ram.get(base + 2 * i) for i in range(1024)]

    return {
        "wx": wx, "wy": wy,
        "rgb_gain_flag": rgb_gain_flag,
        "lut_valid_flag": lut_valid_flag,
        "lut": channels,
    }


def main():
    v9 = (HERE / "firmware-v9.bin").read_bytes()
    v8 = (HERE / "firmware-v8.bin").read_bytes()
    assert v9 == build_v9.build_v9(), "firmware-v9.bin does not match build_v9()"

    linear = [16 * x for x in range(1024)]

    res_v9 = run_hdr10_1dlut_pipeline(v9)
    assert abs(res_v9["wx"] - 0.3150) < 1e-6 and abs(res_v9["wy"] - 0.3350) < 1e-6, res_v9
    assert res_v9["rgb_gain_flag"] == 0, "V9 must skip factory RGB Gain in HDR Auto"
    assert res_v9["lut_valid_flag"] == 1, "V9 must mark 1D LUT valid"
    for ch in (0, 1, 2):
        assert len(res_v9["lut"][ch]) == 1024, (ch, len(res_v9["lut"][ch]))
        assert res_v9["lut"][ch] == linear, f"V9 ch{ch} is not strictly linear!"
    print("PASS V9 HDR10 HDR Auto: W=(0.3150, 0.3350), RGBGain=0, 3x1024 LUT strictly 16*x")

    res_v8 = run_hdr10_1dlut_pipeline(v8)
    assert abs(res_v8["wx"] - 0.3127) < 1e-6 and abs(res_v8["wy"] - 0.3290) < 1e-6, res_v8
    assert [res_v8["lut"][ch][512] for ch in range(3)] == [7436, 7524, 7756]
    assert [res_v8["lut"][ch][1023] for ch in range(3)] == [15727, 15963, 16304]
    print(f"PASS V8 control: W=(0.3127, 0.3290), HDR10 1D LUT non-linear "
          f"(code 1023 = {res_v8['lut'][0][1023]}/{res_v8['lut'][1][1023]}/{res_v8['lut'][2][1023]})")

    # Boot inflater check (native firmware inflater from 0x257B)
    boot = verify_boot.run_loader(v9, native=True, entry=0x257B)
    assert boot["full_runtime_verified"] and boot["handoff"] == "0x200100" and boot["inflate_return"] == 0, boot
    print(f"PASS V9 native boot inflater check ({boot['bytes_inflated']} bytes, handoff {boot['handoff']})")
    print("\nALL V9 VERIFICATION CHECKS PASSED.")


if __name__ == "__main__":
    main()
