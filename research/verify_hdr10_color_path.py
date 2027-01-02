"""Replay HDR10 Auto vs HDR Game color paths across Factory, V4, V5, V9 and V10.

Run from the repository root with Python 3.12 and assertions enabled.
Verifies:
  1. Disassembly of the 0x5787B9 gate (0x37D3FE clears it; 0x3AB8D2/0x3AB8D6
     gates 0x3AC222 -> 0x3A8B04 -> 0x3AD384).
  2. Per-unit RGB gain (0x48DF08..0B) is populated in RAM on factory Auto but
     never applied to hardware in ordinary HDR10 unless 0x5787B9 is forced
     nonzero (positive control).
  3. V4 vs V5 (differing only at 0x2956CE): V4 bypasses static descriptor
     0x25D138 and keeps RGB-equal new_table.bin, whereas V5 activates both the
     (0.3265, 0.3310) 3x3 matrix (-14.0% red) and the factory static 1D LUT
     0x20B5F0/0x20B730/0x20B870 (-4.1% red, -3.0% green at x=512).
  4. Even when V4's simulated calibration white point equals HDR Game's
     (0.3265, 0.3310), V4 and V5 share the exact same 3x3 matrix while V5's
     retained static 1D LUT still cuts Red and Green relative to Blue.
  5. Factory HDR Game, V9 Auto and V10 Auto matrix and final LUT controls.
"""
import hashlib
from pathlib import Path
import struct
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / "src"),
    str(ROOT / "src/v8"),
    str(ROOT / "src/v9"),
    str(ROOT / "src/v10"),
    str(ROOT / "archive/hdr-auto"),
    str(ROOT / "research"),
    str(ROOT / "research/vendor/aeon"),
]

import aeondis
import build as g2_build
import build_v3
import build_v4
import build_v5
import build_v9
import build_v10
import verify_gamma_e2e as gamma
from verify_hdr10_maxlum import FACTORY_SHA, ToneCPU

V10_SHA = "3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92"


def patch_runtime(base_rt, edits):
    buf = bytearray(base_rt)
    for addr, old, new in edits:
        off = addr - 0x200000
        assert buf[off:off + len(old)] == old, f"Mismatch at 0x{addr:X}"
        buf[off:off + len(new)] = new
    return bytes(buf)


def build_v4_v5_runtimes(rt_factory):
    """Build exact V4 and V5 runtimes in memory from the repository constants."""
    blob = (ROOT / "archive/hdr-auto/new_table.bin").read_bytes()
    assert len(blob) == 0x140
    rt = bytearray(rt_factory)
    for desc in (0x2032B8, 0x203E04, 0x203E1C):
        for ptr in struct.unpack_from("<3I", rt_factory, desc - 0x200000):
            off = ptr - 0x200000
            rt[off:off + 0x140] = blob
    edits = [
        (0x38190F, bytes.fromhex("e4 00 71 de"), bytes.fromhex("80 01 80 01")),
        (0x380D3F, bytes.fromhex("20 c1 00"), bytes.fromhex("20 c3 bc")),
        (g2_build.CAL_FORCE_ADDR, g2_build.OLD_BEQ, g2_build.NEW_BEQ),
        *[(addr, old, new) for addr, old, new, _ in build_v3.CT_PATCHES],
        *[(addr, old, new) for addr, old, new, _ in build_v4.WHITEPOINT_PATCHES],
    ]
    rt_v4 = patch_runtime(bytes(rt), edits)
    rt_v5 = patch_runtime(rt_v4, [(build_v5.CALL_SITE, build_v5.OLD, build_v5.new_bytes())])
    return rt_v4, rt_v5


def check_disassembly(rt_factory):
    ins_clear = aeondis.decode(rt_factory, 0x37D3FE - 0x200000, 0x37D3FE)
    assert ins_clear["mnem"] == "b.sb" and ins_clear["ops"] == "0x1bb(r1),r0", ins_clear
    ins_load = aeondis.decode(rt_factory, 0x3AB8D2 - 0x200000, 0x3AB8D2)
    assert ins_load["mnem"] == "b.lbz" and ins_load["ops"] == "r7,0xc5(r12)", ins_load
    ins_br = aeondis.decode(rt_factory, 0x3AB8D6 - 0x200000, 0x3AB8D6)
    assert ins_br["mnem"] == "b.bnei" and ins_br["target"] == 0x3AC216, ins_br
    ins_call = aeondis.decode(rt_factory, 0x3AC222 - 0x200000, 0x3AC222)
    assert ins_call["mnem"] == "b.jal" and ins_call["target"] == 0x3A8B04, ins_call
    ins_call_dv = aeondis.decode(rt_factory, 0x3AC240 - 0x200000, 0x3AC240)
    assert ins_call_dv["mnem"] == "b.jal" and ins_call_dv["target"] == 0x3A8B04, ins_call_dv


def replay(rt_bytes, factory_img, picture_mode, *, record_ok=True, cal_wp=(3127, 3290),
           cal_prim=(6800, 3100, 2500, 7120, 1450, 620), force_5787b9=False):
    g = gamma.g
    with patch.object(g, "CPU2", ToneCPU), patch.object(g.diff_mode, "runtime", return_value=rt_bytes):
        cpu, _, _, _ = g.make_cpu(factory_img, "valid")

    original_offset = cpu._off
    cpu.mem.extend(bytes(0x3000000))

    def offset(address, length):
        if 0x80000000 <= address and address + length <= 0x83000000:
            return 0x800000 + address - 0x80000000
        return original_offset(address, length)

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
        fields = (1000, 4200000, *cal_prim, *cal_wp)
        for i, value in enumerate(fields):
            c.sw(c.r[3] + 4 * i, value)
        c.r[3] = int(record_ok)
        c.pc = c.r[9]

    def zero(c):
        c.r[3] = 0
        c.pc = c.r[9]

    cpu._off = offset
    for address in (0x347AFF, 0x347AF3, 0x347B0B, 0x347B47):
        del cpu.stubs[address]

    services = (
        0x241708, 0x20E375, 0x23F9EE, 0x34F340, 0x2F6496, 0x2F8013, 0x3D254E,
        0x3AAECA, 0x3DA99B, 0x3DA889, 0x350ECA, 0x380CF6, 0x33FE2E, 0x3A1BA9,
        0x397471, 0x3AA72C, 0x3A8FCB, 0x341E71,
    )
    cpu.stubs.update(dict.fromkeys(services, zero))
    cpu.stubs.update({0x3A94DA: metadata, 0x293211: gamut, 0x3E2B99: fill})

    cpu.sb(g.SETTINGS + 0x9D, picture_mode)
    cpu.sb(g.SETTINGS + 0x144, 1)
    cpu.sb(g.SETTINGS + 0x3D, 1)
    cpu.sb(g.SETTINGS + 0x52, 1)
    cpu.sb(g.SETTINGS + 0xA7, 0)
    cpu.sb(g.SETTINGS + 0xAB, 3)
    cpu.sh(g.LUT_FLAG, 1)
    cpu.sb(0x22720C, 2)
    cpu.sb(0x227210, 0)
    cpu.sb(0x561027, 0)

    descriptors, matrix_q10 = set(), []
    gain_apply_calls, gain_hw_calls, hw_gain_writes = [], [], []
    pass1, pass2 = 0, 0
    cpu.r[1], cpu.r[3], cpu.r[9] = g.STACK, 0, g.RET_MAGIC
    cpu.pc = 0x297497

    for _ in range(3_000_000):
        pc = cpu.pc
        if pc == g.RET_MAGIC:
            break
        if pc == 0x3AB62C and force_5787b9:
            # Diagnostic positive control: force User Pref Color Temp flag nonzero.
            cpu.sb(0x5787B9, 1)
        if pc in (0x37BE8A, 0x37BEA5):
            descriptors.add(cpu.r[4])
        if pc == 0x3AD1BE:
            matrix_q10.append([
                struct.unpack("<h", struct.pack("<H", cpu.lh(cpu.r[4] + 2 * i)))[0]
                for i in range(9)
            ])
        if pc == 0x3A8B04:
            gain_apply_calls.append(cpu.r[9] - 4)
        if pc == 0x3AD384:
            gain_hw_calls.append(cpu.r[9] - 4)
        if pc == 0x29D69A:
            hw_gain_writes.append((cpu.r[4], cpu.r[5], cpu.r[6]))
        if pc == 0x347B47 and g.LUT <= cpu.r[3] < g.LUT + 0x1800:
            pass1 += 1
        if pc == 0x347B81 and g.LUT <= cpu.r[3] < g.LUT + 0x1800:
            pass2 += 1
        cpu.step()
    else:
        raise AssertionError(f"Stalled at {cpu.pc:#x}")

    assert len(matrix_q10) == 1
    m = matrix_q10[0]
    row_sums = tuple(sum(m[r * 3:r * 3 + 3]) / 1024.0 for r in range(3))
    base = 0x80000000 | g.LUT
    lut = {c: [cpu.lh(base + c * 0x800 + 2 * x) & 0x3FFF for x in range(1024)] for c in range(3)}
    return {
        "descriptors": descriptors,
        "matrix": m,
        "row_sums": row_sums,
        "lut512": tuple(lut[c][512] for c in range(3)),
        "lut1023": tuple(lut[c][1023] for c in range(3)),
        "writes": (pass1, pass2),
        "gain_flag": cpu.lb(0x48DF08),
        "gate_5787b9": cpu.lb(0x5787B9),
        "gain_apply_calls": gain_apply_calls,
        "gain_hw_calls": gain_hw_calls,
        "hw_gain_writes": hw_gain_writes,
    }


def main():
    factory_img = (ROOT / "research/reference/original-8m.bin").read_bytes()
    assert hashlib.sha256(factory_img).hexdigest() == FACTORY_SHA
    rt_factory = gamma.runtime(factory_img)
    check_disassembly(rt_factory)

    rt_v4, rt_v5 = build_v4_v5_runtimes(rt_factory)
    v9_img = build_v9.build_v9()
    v10_img = build_v10.build_v10()
    assert hashlib.sha256(v10_img).hexdigest() == V10_SHA
    rt_v9 = gamma.runtime(v9_img)
    rt_v10 = gamma.runtime(v10_img)

    # 1. Factory Auto: RAM RGB gain flag is set, but 0x5787B9 == 0 gates off 0x3A8B04/0x3AD384.
    fac_auto = replay(rt_factory, factory_img, 0, record_ok=True, cal_wp=(3127, 3290))
    assert fac_auto["descriptors"] == set()
    assert fac_auto["gain_flag"] == 1 and fac_auto["gate_5787b9"] == 0
    assert fac_auto["gain_apply_calls"] == [] and fac_auto["gain_hw_calls"] == []
    assert fac_auto["matrix"] == [787, 219, 17, 44, 989, -9, 11, 80, 931]
    assert fac_auto["writes"] == (3072, 0)

    # 2. Positive & negative controls on the 0x5787B9 gate.
    fac_auto_forced = replay(rt_factory, factory_img, 0, record_ok=True, force_5787b9=True)
    assert fac_auto_forced["gain_apply_calls"] == [0x3AC222]
    assert fac_auto_forced["gain_hw_calls"] == [0x3A8B39]
    assert len(fac_auto_forced["hw_gain_writes"]) == 1
    v5_forced = replay(rt_v5, factory_img, 0, record_ok=True, force_5787b9=True)
    assert v5_forced["gain_flag"] == 0
    assert v5_forced["gain_apply_calls"] == [0x3AC222]
    assert v5_forced["gain_hw_calls"] == [] and v5_forced["hw_gain_writes"] == []

    # 3. V4 vs V5 (only 0x2956CE differs):
    #    - With cal_wp == D65, V4 ignores 0x25D138 and keeps RGB-equal new_table.bin.
    #    - Even with cal_wp == (0.3265, 0.3310) matching HDR Game, V4 and V5 get the
    #      same 3x3 matrix while V5 switches 0xC23840 to static 0x20B5F0/730/870.
    v4_d65 = replay(rt_v4, factory_img, 0, record_ok=True, cal_wp=(3127, 3290))
    v4_gamewp = replay(rt_v4, factory_img, 0, record_ok=True, cal_wp=(3265, 3310))
    v5_auto = replay(rt_v5, factory_img, 0, record_ok=True, cal_wp=(3127, 3290))
    assert v4_d65["descriptors"] == set() and v4_gamewp["descriptors"] == set()
    assert v5_auto["descriptors"] == {0x25D138}
    assert v4_d65["lut512"] == (8192, 8192, 8192) and v4_d65["lut1023"] == (16380, 16380, 16380)
    assert v4_gamewp["lut512"] == (8192, 8192, 8192)
    assert v4_gamewp["matrix"] == v5_auto["matrix"] == [677, 188, 14, 43, 966, -9, 11, 80, 931]
    assert v5_auto["lut512"] == (7436, 7524, 7756) and v5_auto["lut1023"] == (15727, 15963, 16304)
    assert v5_auto["writes"] == (3072, 0)

    # 4. Factory HDR Game, V9 Auto and V10 Auto controls.
    fac_game = replay(rt_factory, factory_img, 3, record_ok=True, cal_wp=(3127, 3290))
    v9_auto = replay(rt_v9, factory_img, 0, record_ok=True, cal_wp=(3127, 3290))
    v10_auto = replay(rt_v10, factory_img, 0, record_ok=True, cal_wp=(3127, 3290))
    assert fac_game["descriptors"] == {0x25D15E}
    assert fac_game["matrix"] == v5_auto["matrix"]
    assert fac_game["writes"] == (3072, 3072) and fac_game["lut512"] == (7480, 7480, 7480)
    assert v9_auto["matrix"] == [759, 211, 16, 42, 939, -8, 11, 80, 931]
    assert v9_auto["lut512"] == (8192, 8192, 8192) and v9_auto["lut1023"] == (16368, 16368, 16368)
    assert v10_auto["matrix"] == [787, 219, 17, 44, 989, -9, 11, 80, 931]
    assert v10_auto["lut512"] == (8192, 8192, 8192) and v10_auto["lut1023"] == (16368, 16368, 16368)

    for label, res in (
        ("Factory Auto (cal D65)", fac_auto),
        ("Factory Game", fac_game),
        ("V4 Auto (cal D65)", v4_d65),
        ("V4 Auto (cal Game WP)", v4_gamewp),
        ("V5 Auto", v5_auto),
        ("V9 Auto", v9_auto),
        ("V10 Auto", v10_auto),
    ):
        rs = res["row_sums"]
        l5 = res["lut512"]
        print(
            f"{label:22s} row_sums={[round(x, 4) for x in rs]} "
            f"R/B={rs[0]/rs[2]:.4f} LUT@512={l5} "
            f"48DF08={res['gain_flag']} 5787B9={res['gate_5787b9']} "
            f"3A8B04={len(res['gain_apply_calls'])} 3AD384={len(res['gain_hw_calls'])}",
            flush=True,
        )
    print("PASS HDR10 color path: 0x5787B9 gate, 3x3 matrix weights, static 1D LUT and V4/V5 controls")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    main()
