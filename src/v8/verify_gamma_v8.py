"""Distinguish V8 fallback loaders from ordinary HDR10 Auto detection."""
import json
import struct
import sys
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "archive/hdr-auto")]

import build_v7
import build_v8
import verify_gamma_e2e as gamma
import aeondis


def select_alternate(cpu):
    cpu.r[3] = 1
    cpu.pc = cpu.r[9]


HDR10_STATIC_TRACE = [
    0x297497, 0x37EBB1, 0x37F0B9, 0x37E825, 0x29532C, 0x293211, 0x2956CE,
    0x29D4BC, 0x2953DB, 0x2952B4, 0x3A88A6, 0x3A959C, 0x29D2B3,
]


class DetectorResult(NamedTuple):
    trace: list
    sources: list
    static: bytes
    writes: list  # (writer PC, destination, 14-bit value) in execution order
    lut: dict     # emulated memory at detector return
    descriptors: set
    matrix_inputs: list  # (panel xy, mapping target xy) at 0x3A8C11
    gain_enabled: int
    preset_slots: list


def run_hdr10_detector(image, picture_mode, red_override=None, *, record_ok=True,
                       force_native_at_mapping=False):
    """Inject HDR10 metadata, a sample panel record and window 0 with LUT mask 1.

    Simulate hardware, system services and unrelated brightness/tone processing.
    Execute detection, mode selection, panel LUT selection and writes natively.
    The red override, record failure and native-white controls only affect the fixture.
    """
    g = gamma.g
    cpu, _, _, _ = g.make_cpu(image, "valid")
    static = 0x20B5F0 - cpu.base
    if red_override is not None:
        assert len(red_override) == 0x140
        cpu.mem[static:static + 0x140] = red_override

    # Map the high RAM used by the upstream detector into the emulator buffer.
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
        # Same in-range sample as the V9 panel configuration test.
        fields = (1000, 10000000, 6800, 3100, 2500, 7120, 1450, 620, 3250, 3450)
        for i, value in enumerate(fields):
            c.sw(c.r[3] + 4 * i, value)
        c.r[3] = int(record_ok)
        c.pc = c.r[9]

    def zero(c):
        c.r[3] = 0
        c.pc = c.r[9]

    cpu._off = offset
    # Use the mapped 0x80C23840 alias. Execute clears, byte operations and both
    # masked writers natively, including the 0x347B81 preset writes after 0x347B47.
    for address in (0x347AFF, 0x347AF3, 0x347B0B, 0x347B47):
        del cpu.stubs[address]
    services = (
        0x241708, 0x20E375, 0x23F9EE, 0x34F340, 0x2F6496, 0x2F8013, 0x3D254E,
        0x3AAECA, 0x3DA99B, 0x3DA889, 0x350ECA, 0x380CF6, 0x33FE2E, 0x3A1BA9,
        0x397471, 0x3AA72C, 0x3A8FCB, 0x341E71,
    )
    cpu.stubs.update(dict.fromkeys(services, zero))
    cpu.stubs.update({0x3A94DA: metadata, 0x293211: gamut, 0x3E2B99: fill})
    cpu.sb(g.SETTINGS + 0x9D, picture_mode)  # distinct from input mode 1
    cpu.sb(g.SETTINGS + 0x144, 1)
    cpu.sb(g.SETTINGS + 0x3D, 1)
    cpu.sb(g.SETTINGS + 0x52, 1)
    cpu.sb(g.SETTINGS + 0xA7, 0)
    cpu.sb(g.SETTINGS + 0xAB, 3)  # cfg3 distinguishes V7 and V8 on fallback
    cpu.sh(g.LUT_FLAG, 1)
    cpu.sb(0x22720C, 2)
    cpu.sb(0x227210, 0)
    cpu.sb(0x561027, 0)

    watch = {0x2956D6, 0x2935E3} | set(HDR10_STATIC_TRACE) | {0x37EE40, 0x293576, 0x290184, 0x2931E4, 0x3A8851}
    trace, sources, writes = [], [], []
    descriptors, preset_slots, matrix_inputs = set(), [], []
    native_copy = False
    cpu.r[1], cpu.r[3], cpu.r[9] = g.STACK, 0, g.RET_MAGIC
    cpu.pc = 0x297497
    for _ in range(2_000_000):
        if cpu.pc == g.RET_MAGIC:
            break
        if cpu.pc in watch:
            trace.append(cpu.pc)
        if cpu.pc == 0x37E825:
            assert tuple(cpu.r[3:5]) == (0, 1)
        if cpu.pc == 0x3A88A6:
            src = offset(cpu.r[4], 960)
            sources.append(bytes(cpu.mem[src:src + 960]))
        if cpu.pc in (0x37BE8A, 0x37BEA5):
            descriptors.add(cpu.r[4])
        if cpu.pc == 0x3AB62C and force_native_at_mapping:
            # Artificial branch control after settings initialization, not an OSD setting.
            cpu.sb(0x578797, 1)
            cpu.sb(0x578798, 1)
        if cpu.pc == 0x3AC2DA:
            native_copy = True
        if cpu.pc == 0x3A8C11:
            assert cpu.r[9] == 0x3ABDC0
            pair = []
            for ptr, source in zip(cpu.r[4:6], (0x26D290, 0x48DFA1)):
                pos, src = offset(ptr, 33), offset(source, 33)
                assert cpu.mem[pos:pos + 33] == cpu.mem[src:src + 33]
                pair.append(struct.unpack_from("<2f", cpu.mem, pos + 0x19))
            matrix_inputs.append(tuple(pair))
        if cpu.pc == 0x38EE18:
            preset_slots.append(cpu.r[4])
        if cpu.pc in (0x347B47, 0x347B81):
            address, value, mask = cpu.r[3:6]
            if g.LUT <= address < g.LUT + 0x1800:
                assert mask == 0x3FFF
                writes.append((cpu.pc, address, value & mask))
        cpu.step()
    else:
        raise AssertionError(f"HDR10 detector stalled at {cpu.pc:#x}")
    prefix = HDR10_STATIC_TRACE[:7] if record_ok else HDR10_STATIC_TRACE[:6] + [0x2953DB]
    assert trace[:7] == prefix and 0x37EE40 not in trace, [hex(pc) for pc in trace]
    assert cpu.lw(0x48DF10) == 1 and cpu.lb(g.SETTINGS + 0x9D) == picture_mode
    assert native_copy == force_native_at_mapping
    assert sum(pc == 0x347B47 for pc, _, _ in writes) == 3072
    base = 0x80000000 | g.LUT
    lut = {c: [cpu.lh(base + c * 0x800 + 2 * x) & 0x3FFF for x in range(1024)]
           for c in range(3)}
    return DetectorResult(trace, sources, bytes(cpu.mem[static:static + 960]), writes, lut,
                          descriptors, matrix_inputs, cpu.lb(0x48DF08), preset_slots)


def trace_hdr10(image, picture_mode, red_override=None):
    """Return the ordered writes and the LUT remaining after any preset reload."""
    result = run_hdr10_detector(image, picture_mode, red_override)
    values = [(a, v) for _, a, v in result.writes]
    return result.trace, result.sources, result.static, values, result.lut


def hdr10_auto(image, red_override=None):
    trace, sources, static, values, lut = trace_hdr10(image, 0, red_override)
    assert len(values) == 3072
    assert trace == HDR10_STATIC_TRACE, [hex(pc) for pc in trace]
    assert sources == [static]
    return lut


def check_hdr10(v7, v8, linear):
    # Guard the original misidentification against the actual mode dispatch.
    preset = ROOT / "tools/aeon-decompiler/presets/symbols_27ud10.json"
    labels = json.loads(preset.read_text(encoding="utf-8"))["functions"]
    mode_c = gamma.ENTRIES["dv_mode_c"][0]
    assert labels[f"0x{mode_c:X}"] == "DV_ModeC_LoadGammaEntry"
    runtime = gamma.runtime(v8)
    for pc, mode in ((0x37EE1D, 0xC), (0x37F0B7, 1)):
        arg = aeondis.decode(runtime, pc - 0x200000, pc)
        call = aeondis.decode(runtime, pc + 2 - 0x200000, pc + 2)
        assert arg["mnem"] == "b.movi" and arg["ops"] == f"r4,{mode:#x}", arg
        assert call["mnem"] == "b.jal" and call["target"] == 0x37E825, call

    lut = hdr10_auto(v8)
    assert lut == hdr10_auto(v7)
    assert [lut[c][512] for c in range(3)] == [7436, 7524, 7756]
    assert [lut[c][1023] for c in range(3)] == [15727, 15963, 16304]
    errors = [sum(x != y for x, y in zip(lut[c], linear)) for c in range(3)]
    assert errors == [1023, 1023, 1016], errors
    # Changing only 0x20B5F0 must linearize red and preserve green and blue.
    start = 0x203177 - 0x200000
    table = gamma.runtime(gamma.STOCK)[start:start + 0x140]
    assert hdr10_auto(v8, table) == {0: linear, 1: lut[1], 2: lut[2]}
    print("PASS HDR10 Auto: V7 == V8, 3062/3072 non-linear entries, red-only control passed.")


def main():
    if not __debug__:
        raise SystemExit("Run without -O")
    path7, path8 = HERE / "firmware-v7.bin", HERE / "firmware-v8.bin"
    v7 = path7.read_bytes() if path7.is_file() else build_v7.build_v7()
    v8 = build_v8.build_v8(v7)
    assert build_v8.repair.sha(v8) == "deb5a7238fff197cff9c72ecc0515a3ecddcfe7a50d177058b38a4d980af3837"
    if path8.is_file():
        assert v8 == path8.read_bytes()
    linear = [16 * code for code in range(1024)]
    check_hdr10(v7, v8, linear)
    cases = 0
    loaders = [(entry, {}, gamma.g.LUT) for entry in gamma.ENTRIES]
    loaders.append(("dv_mode_c", {0x294C75: select_alternate}, 0xC25040))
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
        control = gamma.run(v7, "dv_mode_c", "valid", selector=(0, config))
        assert control["err"] is None
        assert control["tables"] == [f"cfg{config}-{channel}" for channel in "RGB"]
        assert any(channel != linear for channel in control["lut"].values())
        print(f"PASS V7 cfg{config} control", flush=True)

    for entry, overrides, lut_base in loaders:
        if entry == "dv_mode_c":
            disabled = gamma.run(v8, entry, "valid", selector=(0, 3),
                                 enable=0, extra=overrides, lut_base=lut_base)
            assert disabled["err"] is None
            assert all(value is None for channel in disabled["lut"].values() for value in channel)
    print(f"All {cases} V8 fallback cases passed, plus two V7 controls and both disabled mode 0xC paths.")


if __name__ == "__main__":
    main()
