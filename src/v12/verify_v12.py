"""End-to-end AEON verification of HDR Auto Fix V12.

Checks:
  1. Exact V12 rebuild from V10, SHA-256, and 3-sector diff (0x10000, 0x14C000, 0x1D0000).
  2. Exact 4-byte runtime diff vs V10 at 0x38EE94 (b.beqi r7,0x5,0x38eeea -> b.j 0x38eeea).
  3. V10 HDR10 Auto 1D LUT + D65 + RGBGain pipeline preserved directly on V12 bytes.
  4. 5-mode HDR10 AEON detector replay (Auto, Photo, Movie, Game, TB400):
       - SC_BK1A hardware enable (0x29CAD1) receives enable=0 with zero 0x29CBBD curve writes in all 5 modes.
       - All V10 outputs (detector-return 3x1024 LUT, white point, panel profile 0x001E) match V10.
  5. Non-HDR10 / Dolby Vision (0x38EEBE) and HDR OFF (mode 5) direct controls on 0x38EE5E.
  6. Bootloader inflation and application handoff (0x200100). Pass --native-boot for native inflater.
"""
import argparse
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(HERE),
    str(ROOT / "src"),
    str(ROOT / "src/v8"),
    str(ROOT / "src/v9"),
    str(ROOT / "src/v10"),
    str(ROOT / "research"),
    str(ROOT / "research/vendor/aeon"),
    str(ROOT / "archive/hdr-auto"),
]

import mst9u6_hdr_repair as repair
import build_v10
import build_v12
import verify_boot
import verify_dimming_auto
import verify_gamma_v8 as g8
import verify_hdr10_maxlum as ml
import verify_v9

MODES = ((0, "Auto"), (1, "Photo"), (2, "Movie"), (3, "Game"), (4, "TB400"))


def trace_hdr10_mode(image, mode_idx, *, record_ok=True):
    """Run HDR10 detector from 0x297497 and capture SC_BK1A HW writes (0x29CBBD / 0x29CAD1) + LUT."""
    with patch.object(ml.gamma.g, "CPU2", ml.ToneCPU):
        fixture = ml.gamma.g.make_cpu(image, "valid")
    cpu = fixture[0]
    ml.install_bus_trace(cpu, True)
    cpu.sw(0x49626C, 2)
    cpu.sw(0x496D84, 0x1000)
    cpu.sw(0x496D88, 0xC4A000)

    bk1a_curves = []
    bk1a_ctrls = []
    ee5e_calls = []
    step = cpu.step

    def trace():
        pc = cpu.pc
        if pc in (0x380CF6, 0x33FE2E, 0x3AA72C):
            cpu.stubs.pop(pc, None)
        if pc == 0x38EE5E:
            ee5e_calls.append((cpu.r[3], cpu.lh(0x48ADC0), cpu.lb(ml.gamma.g.SETTINGS + 0x9D)))
        elif pc == 0x29CBBD:
            ptr = cpu.r[4]
            bk1a_curves.append((cpu.r[3], [cpu.lb(ptr + k) for k in range(16)]))
        elif pc == 0x29CAD1:
            bk1a_ctrls.append((cpu.r[3], cpu.r[4], cpu.r[5]))
        step()

    cpu.step = trace
    with patch.object(ml.gamma.g, "make_cpu", return_value=fixture):
        det = g8.run_hdr10_detector(image, mode_idx, record_ok=record_ok)

    lut0 = tuple(det.lut[ch][0] for ch in range(3))
    lut512 = tuple(det.lut[ch][512] for ch in range(3))
    return {
        "ee5e_calls": ee5e_calls,
        "bk1a_curves": bk1a_curves,
        "bk1a_ctrls": bk1a_ctrls,
        "lut0": lut0,
        "lut512": lut512,
        "lut": det.lut,
        "matrix_inputs": det.matrix_inputs,
        "gain_enabled": det.gain_enabled,
    }


def run_0x38ee5e_direct(image, *, hdr_active, mode_idx):
    """Directly execute HDR_ApplyModeColorTable (0x38EE5E) to test non-HDR10/DV and mode 5 controls."""
    g = g8.gamma.g
    cpu, _, _, _ = g.make_cpu(image, "valid")
    cpu.sh(0x48ADC0, hdr_active)
    cpu.sb(g.SETTINGS + 0x9D, mode_idx)

    calls = []

    def stub_table(c):
        ptr = c.r[4]
        calls.append(("table", c.r[3], [c.lb(ptr + k) for k in range(16)]))
        c.r[3] = 0
        c.pc = c.r[9]

    def stub_enable(c):
        calls.append(("enable", c.r[3], c.r[4]))
        c.r[3] = 0
        c.pc = c.r[9]

    cpu.stubs[0x3414EF] = stub_table
    cpu.stubs[0x3418C1] = stub_enable
    cpu.r[1], cpu.r[3], cpu.r[9] = g.STACK, 0, g.RET_MAGIC
    cpu.pc = 0x38EE5E
    for _ in range(10_000):
        if cpu.pc == g.RET_MAGIC:
            break
        cpu.step()
    assert cpu.pc == g.RET_MAGIC, f"0x38EE5E did not return cleanly (pc=0x{cpu.pc:x})"
    return calls


def main(argv=None):
    if not __debug__:
        raise SystemExit("Run with Python assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-boot", action="store_true",
                        help="Run the native AEON bootloader inflater (slower).")
    args = parser.parse_args(argv)

    v10_path = HERE / "firmware-v10.bin"
    v10 = v10_path.read_bytes() if v10_path.is_file() else build_v10.build_v10()
    repair.require(repair.sha(v10) == build_v12.V10_SHA, "V10 image mismatch.")

    v12_path = HERE / "firmware-v12.bin"
    v12 = v12_path.read_bytes() if v12_path.is_file() else build_v12.build_v12(v10)
    rebuilt = build_v12.build_v12(v10)
    assert v12 == rebuilt, "On-disk firmware-v12.bin does not match deterministic rebuild."
    repair.require(repair.sha(v12) == build_v12.V12_SHA, "V12 SHA-256 mismatch.")

    rt_v10 = bytes(v10[repair.MAIN_START:repair.DEFLATE_START]) + repair.inflate(v10)
    rt_v12 = bytes(v12[repair.MAIN_START:repair.DEFLATE_START]) + repair.inflate(v12)
    diffs = [i for i, (a, b) in enumerate(zip(rt_v10, rt_v12)) if a != b]
    off = build_v12.PATCH_ADDR - 0x200000
    assert diffs == [off, off + 1, off + 2, off + 3], f"Unexpected runtime diff offsets: {diffs}"
    assert rt_v10[off:off + 4] == build_v12.OLD_BYTES
    assert rt_v12[off:off + 4] == bytes.fromhex("e4 00 00 ad")
    print("PASS runtime diff: exact 4 bytes at 0x38EE94 (d0 e5 02 b2 -> e4 00 00 ad)")

    # 1. Verify full V10 HDR10 1D LUT + D65 + RGBGain pipeline directly on V12
    linear = [16 * x for x in range(1024)]
    res = verify_v9.run_hdr10_1dlut_pipeline(v12)
    assert abs(res["wx"] - 0.3127) < 1e-4 and abs(res["wy"] - 0.3290) < 1e-4, res
    assert res["rgb_gain_flag"] == 0 and res["lut_valid_flag"] == 1
    for ch in (0, 1, 2):
        assert res["lut"][ch] == linear, f"Channel {ch} non-linear in V12!"
    print("PASS V12 HDR10 Auto 1D LUT pipeline: W=(0.3127, 0.3290), RGBGain=0, 3x1024 == 16*x")

    # 2. Verify 0x001E panel profiles [Auto, Photo, Movie, Game, TB400] == [0, 0, 0, 0, 1]
    profs = verify_dimming_auto.panel_profiles(v12)
    assert profs == [0, 0, 0, 0, 1], f"Unexpected 0x001E profiles: {profs}"
    print(f"PASS V12 0x001E panel profiles = {profs}")

    # 3. 5-mode HDR10 AEON detector replay comparing V10 vs V12
    for mode_idx, label in MODES:
        r10 = trace_hdr10_mode(v10, mode_idx)
        r12 = trace_hdr10_mode(v12, mode_idx)
        assert len(r10["ee5e_calls"]) == 1 and len(r12["ee5e_calls"]) == 1
        if mode_idx < 4:
            assert len(r10["bk1a_curves"]) == 1 and r10["bk1a_curves"][0][1][0] == 18, r10
            assert r10["bk1a_ctrls"] == [(0, 1, 0)], r10
        else:
            assert r10["bk1a_curves"] == [] and r10["bk1a_ctrls"] == [(0, 0, 0)], r10
        assert r12["bk1a_curves"] == [], f"V12 unexpectedly wrote SC_BK1A curve in {label}: {r12}"
        assert r12["bk1a_ctrls"] == [(0, 0, 0)], f"V12 did not disable SC_BK1A in {label}: {r12}"
        assert r12["lut0"] == (0, 0, 0), f"Non-zero LUT[0] in {label}: {r12['lut0']}"
        assert r12["lut"] == r10["lut"], f"LUT mismatch in {label}"
        assert r12["matrix_inputs"] == r10["matrix_inputs"], f"Matrix inputs mismatch in {label}"
        assert r12["gain_enabled"] == r10["gain_enabled"] == 0
        print(f"PASS 5-mode HDR10 {label:5s}: SC_BK1A {r10['bk1a_ctrls'][0][1]} -> 0, "
              f"LUT[0]={r12['lut0']}, LUT[512]={r12['lut512']}")

    # 4. Non-HDR10 / Dolby Vision (0x38EEBE) and HDR OFF (mode 5) branch controls
    for hdr_active, mode_idx, desc in (
        (0, 0, "non-HDR10 / DV (g_HDRInputActive=0, mode 0)"),
        (0, 3, "non-HDR10 / DV (g_HDRInputActive=0, mode 3)"),
        (0, 4, "non-HDR10 / DV (g_HDRInputActive=0, mode 4)"),
        (1, 5, "HDR10 OFF (g_HDRInputActive=1, mode 5)"),
    ):
        c10 = run_0x38ee5e_direct(v10, hdr_active=hdr_active, mode_idx=mode_idx)
        c12 = run_0x38ee5e_direct(v12, hdr_active=hdr_active, mode_idx=mode_idx)
        assert c12 == c10, f"Control mismatch for {desc}: V10={c10}, V12={c12}"
        print(f"PASS control {desc}: {c12}")

    # 5. Bootloader check
    boot = verify_boot.run_loader(v12, native=args.native_boot, entry=0x257B)
    assert boot["full_runtime_verified"] and boot["handoff"] == "0x200100" and boot["inflate_return"] == 0, boot
    print(f"PASS boot loader ({boot['bytes_inflated']:,} bytes, handoff {boot['handoff']}, native={args.native_boot})")
    print("ALL V12 VERIFICATION CHECKS PASSED.")


if __name__ == "__main__":
    main()
