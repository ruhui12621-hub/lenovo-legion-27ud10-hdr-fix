"""Reproducible offline verification of the HDR10 black-level lift root cause and V12 fix.

Runs cleanly from a fresh repository checkout using only the bundled factory reference
(research/reference/original-8m.bin) and in-memory V10/V12 builds. No display or GPU access.

Verifies:
  1. Static 16-segment SC_BK1A luma tables:
       - Neutral linear baseline at 0x471E42 (and RAM templates 0x26D320, 0x26DD94): [8, 24, ..., 248]
       - SDR Dark Boost tables at 0x471DF2..0x471E32: entry 0 <= 12
       - HDR10 mode tables at 0x472365/75/85/95: all four identical [18, 24, ..., 248] (+10 lift at bin 0)
  2. Static disassembly of HDR_ApplyModeAndColor call site (0x37EA8D -> 0x38EE5E),
     HDR_ApplyModeColorTable (0x38EE5E..0x38EEF5), SC_BK1A wrappers (0x3414EF, 0x3418C1),
     and V12's exact 4-byte branch change at 0x38EE94 (b.beqi r7, 0x5, 0x38eeea -> b.j 0x38eeea).
  3. Eliminated suspect #1: static gamut descriptor MinLum = 0.1f (0x25D138/0x25D15E -> 0x26D288)
     is written only in 0x3A747A and has zero code readers across the entire decoded runtime.
  4. Eliminated suspect #2: HDR Dark Enhance (0x3A9C45) is gated off by 0x485EDC == 0
     (never written nonzero anywhere in firmware).
  5. Eliminated suspect #3: full un-stubbed MStar CFD HDR engine (0x3A8FCB) execution on V10
     confirms TMO 513-entry LUT[0] == 0, DMA AutoLoad LUT[0] == 0x00000000, and all CSC
     input/gamut/output offset registers == 0.
  6. 5-mode HDR10 AEON detector replay comparing Factory, V10, and V12:
       - Factory & V10 write [18, 24, ..., 248] and enable SC_BK1A (1) in Auto/Photo/Movie/Game,
         while explicitly disabling SC_BK1A (0) in TB400.
       - V12 disables SC_BK1A (0) with zero curve writes across all 5 modes (Auto..TB400),
         preserving LUT[0] = (0, 0, 0), V10's linear 16*x LUT, D65 white point, and preset LUTs.
  7. Non-HDR10 / Dolby Vision (0x38EEBE) and HDR OFF (mode 5) branch controls match V10 exactly.
"""
import argparse
import struct
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "src"),
    str(ROOT / "src/v8"),
    str(ROOT / "src/v9"),
    str(ROOT / "src/v10"),
    str(ROOT / "src/v12"),
    str(ROOT / "research"),
    str(ROOT / "research/vendor/aeon"),
    str(ROOT / "archive/hdr-auto"),
]

import aeondis
import mst9u6_hdr_repair as repair
import build_v10
import build_v12
import verify_hdr10_maxlum as ml
import verify_v12

BASE = 0x200000
NEUTRAL_16 = [8, 24, 40, 56, 72, 88, 104, 120, 136, 152, 168, 184, 200, 216, 232, 248]
HDR10_LIFT_16 = [18, 24, 40, 56, 72, 88, 104, 120, 136, 152, 168, 184, 200, 216, 232, 248]


def runtime_of(image):
    return bytes(image[repair.MAIN_START:repair.DEFLATE_START]) + repair.inflate(image)


def check_static_tables(rt):
    for addr in (0x471E42, 0x26D320, 0x26DD94):
        tbl = list(rt[addr - BASE:addr - BASE + 16])
        assert tbl == NEUTRAL_16, f"Expected neutral table at 0x{addr:06X}, got {tbl}"

    sdr_entries0 = []
    for addr in range(0x471DF2, 0x471E42, 16):
        tbl = list(rt[addr - BASE:addr - BASE + 16])
        assert tbl[1:] == NEUTRAL_16[1:] or tbl[0] <= 12, f"Unexpected SDR Dark Boost table at 0x{addr:06X}: {tbl}"
        assert tbl[0] <= 12, f"SDR Dark Boost entry 0 exceeds 12 at 0x{addr:06X}: {tbl}"
        sdr_entries0.append(tbl[0])

    for i, addr in enumerate((0x472365, 0x472375, 0x472385, 0x472395)):
        tbl = list(rt[addr - BASE:addr - BASE + 16])
        assert tbl == HDR10_LIFT_16, f"Unexpected HDR10 slot {i} at 0x{addr:06X}: {tbl}"

    print(f"PASS [1] Static SC_BK1A tables: neutral[0]=8, SDR Dark Boost[0]={sdr_entries0} (<=12), "
          f"HDR10 4x slots @ 0x472365..95 all have entry[0]=18 (+10 lift)")


def check_disassembly(rt_fac, rt_v12):
    def ins_at(rt, addr):
        ins = aeondis.decode(rt, addr - BASE, addr)
        assert ins and ins["name"], f"Failed to decode 0x{addr:06X}"
        return ins

    call_ee5e = ins_at(rt_fac, 0x37EA8D)
    assert call_ee5e["target"] == 0x38EE5E, call_ee5e

    fac_94 = ins_at(rt_fac, 0x38EE94)
    fac_98 = ins_at(rt_fac, 0x38EE98)
    v12_94 = ins_at(rt_v12, 0x38EE94)
    assert fac_94["mnem"] == "b.beqi" and fac_94["target"] == 0x38EEEA, fac_94
    assert fac_98["mnem"] == "b.beqi" and fac_98["target"] == 0x38EEEA, fac_98
    assert v12_94["mnem"] == "b.j" and v12_94["target"] == 0x38EEEA, v12_94

    # Verify 0x38EEEA disables SC_BK1A via 0x3418C1(win, 0)
    targets_ea = []
    p = 0x38EEEA - BASE
    while p < 0x38EEF8 - BASE:
        ins = aeondis.decode(rt_fac, p, BASE + p)
        assert ins and ins["name"]
        if ins.get("target"):
            targets_ea.append((BASE + p, ins["mnem"], ins["target"]))
        p += ins["len"]
    assert any(t == 0x3418C1 for _, _, t in targets_ea), targets_ea

    # Verify 0x3414EF -> 0x29CBBD and 0x3418C1 -> 0x29CAD1
    def calls_in(start, end):
        out = set()
        pos = start - BASE
        while pos < end - BASE:
            ins = aeondis.decode(rt_fac, pos, BASE + pos)
            if not ins or not ins["name"]:
                pos += 1
                continue
            if ins.get("target"):
                out.add(ins["target"])
            pos += ins["len"]
        return out

    assert 0x29CBBD in calls_in(0x3414EF, 0x341540), "0x3414EF does not call 0x29CBBD"
    assert 0x29CAD1 in calls_in(0x3418C1, 0x341900), "0x3418C1 does not call 0x29CAD1"
    print("PASS [2] Disassembly: 0x37EA8D->0x38EE5E, factory 0x38EE94/98 bypass modes 5 & 4 (TB400), "
          "V12 0x38EE94=b.j 0x38eeea -> 0x3418C1(win, 0) -> 0x29CAD1")


def check_eliminated_static_suspects(rt):
    # Suspect 1: MinLum = 0.1f at 0x25D138 and 0x25D15E -> stored to 0x26D288 (gp - 0x2d78)
    for addr in (0x25D138, 0x25D15E):
        min_lum = struct.unpack_from("<f", rt, addr - BASE)[0]
        assert abs(min_lum - 0.1) < 1e-6, f"Expected MinLum=0.1f at 0x{addr:06X}, got {min_lum}"

    minlum_refs = []
    dark_enh_refs = []
    pos = 0x28EA78 - BASE
    end_off = 0x468000 - BASE
    while pos < end_off:
        pc = BASE + pos
        ins = aeondis.decode(rt, pos, pc)
        if not ins or not ins["name"]:
            pos += 1
            continue
        ops = ins["ops"]
        if "-0x2d78" in ops or "-0x2d74" in ops or "0xd288" in ops:
            minlum_refs.append((pc, ins["mnem"], ops))
        if "0x5edc" in ops:
            dark_enh_refs.append((pc, ins["mnem"], ops))
        pos += ins["len"]

    # Every reference to 0x26D288 (-0x2d78 / -0x2d74) must be a store inside 0x3A747A..0x3A74A5 (zero readers!)
    assert len(minlum_refs) == 2, f"Unexpected 0x26D288 refs: {minlum_refs}"
    for pc, mnem, _ in minlum_refs:
        assert 0x3A747A <= pc <= 0x3A74A5 and mnem.startswith("b.s"), f"Unexpected reader of 0x26D288: {pc:#x} {mnem}"
    print(f"PASS [3] Eliminated suspect MinLum=0.1f (0x25D138/0x25D15E -> 0x26D288): "
          f"only 2 stores at {[hex(x[0]) for x in minlum_refs]}, 0 readers in firmware")

    # Suspect 2: HDR Dark Enhance flag 0x485EDC (offset 0x5edc) must never be stored nonzero
    assert len(dark_enh_refs) >= 1, "Expected at least one read of 0x485EDC"
    for pc, mnem, _ in dark_enh_refs:
        assert mnem.startswith("b.l"), f"Unexpected write to 0x485EDC at 0x{pc:06X}: {mnem}"
    print(f"PASS [4] Eliminated suspect HDR Dark Enhance (0x485EDC): "
          f"read-only refs {[hex(x[0]) for x in dark_enh_refs]}, 0 writers (stays 0)")


def check_full_cfd_unstubbed(v10):
    """Run 0x297497 with MStar CFD engine 0x3A8FCB completely un-stubbed on V10."""
    with patch.object(ml.gamma.g, "CPU2", ml.ToneCPU):
        fixture = ml.gamma.g.make_cpu(v10, "valid")
    cpu = fixture[0]
    ml.install_bus_trace(cpu, True)
    cpu.sw(0x49626C, 2)
    cpu.sw(0x496D84, 0x1000)
    cpu.sw(0x496D88, 0xC4A000)

    g = ml.gamma.g
    original_offset = cpu._off
    cpu.mem.extend(bytes(0x3000000))

    def offset(address, length):
        if 0x80000000 <= address and address + length <= 0x83000000:
            return 0x800000 + address - 0x80000000
        return original_offset(address, length)

    cpu._off = offset

    def fill(c):
        dst, value, size = c.r[3:6]
        start = offset(dst, size)
        c.mem[start:start + size] = bytes([value & 255]) * size
        c.pc = c.r[9]

    def metadata(c):
        dst = c.r[3]
        start = offset(dst, 32)
        c.mem[start:start + 32] = bytes(32)
        c.sb(dst + 1, 0x1A)
        c.sb(dst + 3, 2)
        c.sh(dst + 0x16, 1000)
        c.sh(dst + 0x1A, 400)
        c.pc = c.r[9]

    def gamut(c):
        c.r[3] = 0
        c.pc = c.r[9]

    def zero(c):
        c.r[3] = 0
        c.pc = c.r[9]

    for address in (0x347AFF, 0x347AF3, 0x347B0B, 0x347B47):
        cpu.stubs.pop(address, None)
    # Un-stub 0x3A8FCB and let it execute fully!
    for address in (0x3A8FCB, 0x380CF6, 0x33FE2E, 0x3AA72C):
        cpu.stubs.pop(address, None)
    services = (
        0x241708, 0x20E375, 0x23F9EE, 0x34F340, 0x2F6496, 0x2F8013, 0x3D254E,
        0x3AAECA, 0x3DA99B, 0x3DA889, 0x350ECA, 0x3A1BA9, 0x397471, 0x341E71,
    )
    cpu.stubs.update(dict.fromkeys(services, zero))
    cpu.stubs.update({0x3A94DA: metadata, 0x293211: gamut, 0x3E2B99: fill})
    cpu.sb(g.SETTINGS + 0x9D, 0)  # HDR Auto
    cpu.sb(g.SETTINGS + 0x144, 1)
    cpu.sb(g.SETTINGS + 0x3D, 1)
    cpu.sb(g.SETTINGS + 0x52, 1)
    cpu.sb(g.SETTINGS + 0xA7, 0)
    cpu.sb(g.SETTINGS + 0xAB, 3)
    cpu.sh(g.LUT_FLAG, 1)
    cpu.sb(0x22720C, 2)
    cpu.sb(0x227210, 0)
    cpu.sb(0x561027, 0)

    in_fcb = False
    fcb_ret = 0
    fcb_entered = 0
    csc_offsets = {}
    dma_entry0 = None
    csc_offset_regs = {
        0x7B902F20, 0x7B902F24, 0x7B902F28, 0x7B902F2C,
        0x7B902F64, 0x7B902F68, 0x7B902F6A,
        0x7B902F80, 0x7B902F84, 0x7B902F88, 0x7B902F8A,
        0x7B902FE0, 0x7B902FE4, 0x7B902FEC,
    }

    cpu.r[1], cpu.r[3], cpu.r[9] = g.STACK, 0, g.RET_MAGIC
    cpu.pc = 0x297497
    steps = 0
    for steps in range(1, 10_000_001):
        pc = cpu.pc
        if pc == g.RET_MAGIC:
            break
        if pc == 0x3A8FCB:
            in_fcb = True
            fcb_entered += 1
            fcb_ret = cpu.r[9]
        if in_fcb:
            if pc in (0x3A6C1F, 0x3A6E15, 0x348876, 0x3488A1, 0x348629):
                reg, val = cpu.r[3], cpu.r[4]
                if reg in csc_offset_regs:
                    csc_offsets[reg] = val
            elif pc == 0x3B6B49 and cpu.r[3] >= 0x200000:
                off = offset(cpu.r[3], 4)
                dma_entry0 = struct.unpack_from("<I", cpu.mem, off)[0]
        cpu.step()
        if in_fcb and cpu.pc == fcb_ret:
            in_fcb = False
    assert cpu.pc == g.RET_MAGIC, f"Un-stubbed CFD did not finish cleanly (pc=0x{cpu.pc:X})"
    assert fcb_entered >= 1, "0x3A8FCB was never entered"

    # Check 513-entry TMO LUT at 0x579E20 (32-bit entries)
    tmo_off = offset(0x579E20, 20)
    tmo_first5 = struct.unpack_from("<5I", cpu.mem, tmo_off)
    assert tmo_first5[0] == 0, f"Unexpected non-zero TMO LUT[0]: {tmo_first5}"
    assert dma_entry0 == 0, f"Unexpected non-zero DMA AutoLoad LUT[0]: {dma_entry0}"
    assert csc_offsets and all(v == 0 for v in csc_offsets.values()), f"Non-zero CSC offsets: {csc_offsets}"
    print(f"PASS [5] Eliminated suspect MStar CFD engine (0x3A8FCB un-stubbed, {steps:,} steps): "
          f"TMO[0..4]={tmo_first5}, DMA AutoLoad[0]=0x{dma_entry0:08X}, "
          f"{len(csc_offsets)} CSC offset regs all 0x0000")


def check_five_modes_and_controls(factory, v10, v12):
    for mode_idx, label in verify_v12.MODES:
        # Use record_ok=False on factory to inspect real factory static 1D LUTs (0x20B5F0/730/870);
        # also verify record_ok=True enables the same SC_BK1A lift in factory modes 0..3.
        rf_static = verify_v12.trace_hdr10_mode(factory, mode_idx, record_ok=False)
        rf_cal = verify_v12.trace_hdr10_mode(factory, mode_idx, record_ok=True)
        r10 = verify_v12.trace_hdr10_mode(v10, mode_idx, record_ok=True)
        r12 = verify_v12.trace_hdr10_mode(v12, mode_idx, record_ok=True)
        if mode_idx < 4:
            for rf in (rf_static, rf_cal):
                assert rf["bk1a_curves"] == [(0, HDR10_LIFT_16)] and rf["bk1a_ctrls"] == [(0, 1, 0)]
            assert r10["bk1a_curves"] == [(0, HDR10_LIFT_16)] and r10["bk1a_ctrls"] == [(0, 1, 0)]
        else:
            for rf in (rf_static, rf_cal):
                assert rf["bk1a_curves"] == [] and rf["bk1a_ctrls"] == [(0, 0, 0)]
            assert r10["bk1a_curves"] == [] and r10["bk1a_ctrls"] == [(0, 0, 0)]
        assert r12["bk1a_curves"] == [] and r12["bk1a_ctrls"] == [(0, 0, 0)]
        assert rf_static["lut0"] == r10["lut0"] == r12["lut0"] == (0, 0, 0), (label, rf_static["lut0"], r10["lut0"], r12["lut0"])
        assert r12["lut"] == r10["lut"]
        assert r12["matrix_inputs"] == r10["matrix_inputs"]
    print("PASS [6] 5-mode HDR10 AEON replay (Factory vs V10 vs V12): "
          "SC_BK1A [1,1,1,1,0] -> [0,0,0,0,0]; LUT[0]=(0,0,0); V10 color/LUT preserved")

    for hdr_active, mode_idx in ((0, 0), (0, 3), (0, 4), (1, 5)):
        c10 = verify_v12.run_0x38ee5e_direct(v10, hdr_active=hdr_active, mode_idx=mode_idx)
        c12 = verify_v12.run_0x38ee5e_direct(v12, hdr_active=hdr_active, mode_idx=mode_idx)
        assert c12 == c10, (hdr_active, mode_idx, c10, c12)
    print("PASS [7] Non-HDR10 / DV (0x38EEBE) and HDR OFF (mode 5) branch controls identical to V10")


def main(argv=None):
    if not __debug__:
        raise SystemExit("Run with Python assertions enabled.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-cfd", action="store_true",
                        help="Skip the 3.6M-step un-stubbed CFD engine replay (faster smoke test).")
    args = parser.parse_args(argv)

    factory = repair.load_reference(ROOT / "research/reference/original-8m.bin")
    v10 = build_v10.build_v10()
    v12 = build_v12.build_v12(v10)

    rt_fac = runtime_of(factory)
    rt_v12 = runtime_of(v12)

    check_static_tables(rt_fac)
    check_disassembly(rt_fac, rt_v12)
    check_eliminated_static_suspects(rt_fac)
    if not args.skip_cfd:
        check_full_cfd_unstubbed(v10)
    else:
        print("SKIP [5] Un-stubbed CFD engine replay (--skip-cfd)")
    check_five_modes_and_controls(factory, v10, v12)
    print("\nALL HDR10 BLACK-LEVEL VERIFICATION CHECKS PASSED.")


if __name__ == "__main__":
    main()
