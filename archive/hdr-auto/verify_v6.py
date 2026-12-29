"""Check V6 panel initialization and the shared Gamma loader separately.

The historical emulator_hdr_auto_equals_game key covers initialization only.
For the LUT at detector return use research/verify_v6_gamma.py.
"""
import json
import struct
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"),
                str(REPO / "research/vendor/aeon"), str(HERE)]

import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import aeondis
import diff_mode
import verify_all as va

RESULTS = {}


def check(name, fn):
    fn()
    RESULTS[name] = "PASS"
    print(f"[PASS] {name}", flush=True)


def runtime_of(image):
    return bytes(image[repair.MAIN_START:repair.DEFLATE_START]) + repair.inflate(image)


def at(rt, addr, n=4):
    return rt[addr - 0x200000:addr - 0x200000 + n]


def build_images():
    original = repair.load_reference(REPO / "research/reference/original-8m.bin")
    base = dual.build_offline(original)
    candidate = (HERE / "firmware-v6.bin").read_bytes()
    repair.require(len(candidate) == repair.SIZE, "candidate size")
    repair.validate_known_checksums(candidate)
    return original, base, candidate


def structure(original, base, candidate):
    original_rt, before, after = runtime_of(original), runtime_of(base), runtime_of(candidate)
    # v5 call retarget
    assert at(after, 0x2956CE) == bytes.fromhex("e4 00 fb dc")
    x = aeondis.decode(after, 0x2956CE - 0x200000, 0x2956CE)
    assert x["target"] == 0x29D4BC, x
    assert at(after, 0x29D4BC) == bytes.fromhex("98 61 85 29")
    # v4 white point
    assert at(after, 0x25D156, 8) == bytes.fromhex("02 2b a7 3e d5 78 a9 3e")
    # v3 instructions are factory bytes again
    for addr in (0x3ABB60, 0x293174):
        assert at(after, addr) == at(original_rt, addr) == at(before, addr), hex(addr)
    # gamma-v2 retained
    assert at(after, 0x2935B9) == bytes.fromhex("d4 67 00 22")
    assert at(after, 0x38190F) == repair.SKIP_CALL
    assert at(after, 0x380D3F, 3) == dual.BRIGHT_BRANCH
    blob = (HERE / "new_table.bin").read_bytes()
    for t in (0x203177, 0x2032C4, 0x203404, 0x203544, 0x203684, 0x2037C4, 0x203904):
        assert at(after, t, 0x140) == blob, hex(t)
    # the inflated image differs from the dual-patch base only at the intended instructions
    diffs = sorted(i + 0x200000 for i, (a, b) in enumerate(zip(before, after)) if a != b)
    allowed = (set(range(0x2935B9, 0x2935BD)) | set(range(0x2956CE, 0x2956D2))
               | set(range(0x25D156, 0x25D15D))                      # v4 white point
               | {t + i for t in (0x203177, 0x2032C4, 0x203404, 0x203544, 0x203684, 0x2037C4, 0x203904)
                  for i in range(0x140)})                           # gamma-v2 tables
    bad = [d for d in diffs if d not in allowed]
    assert diffs and not bad, [hex(d) for d in bad[:20]]
    # ... and differs from firmware-v5 only at the two v3 instructions
    v5 = runtime_of((HERE / "firmware-v5.bin").read_bytes())
    d5 = sorted(i + 0x200000 for i, (a, b) in enumerate(zip(v5, after)) if a != b)
    bad5 = [d for d in d5 if not (0x3ABB60 <= d < 0x3ABB64 or 0x293174 <= d < 0x293178)]
    assert d5 and not bad5, [hex(d) for d in bad5[:20]]
    RESULTS["structure"] = {"candidate_sha256": repair.sha(candidate),
                            "differs_from_dual_base_bytes": len(diffs),
                            "differs_from_v5_at": [hex(d) for d in d5]}


def changed_sectors(original, base, candidate):
    changed = sorted({i // repair.SECTOR * repair.SECTOR
                      for i, (a, b) in enumerate(zip(base, candidate)) if a != b})
    assert changed == [0x10000, 0x43000, 0x9D000, 0xD0000, 0xD1000, 0x1D0000], [hex(x) for x in changed]
    RESULTS["changed_sectors_vs_dual"] = [hex(x) for x in changed]


def fin(mem):
    d = {}
    for a, v, n in mem:
        for i in range(n):
            d[a + i] = (v >> (8 * i)) & 255
    return d


def emulator_auto_equals_game(original, base, candidate):
    rt = runtime_of(candidate)
    orig = diff_mode.runtime
    rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
    out = {}
    for label, extra in (("calibration_valid", {0x293211: rv(1)}), ("no_calibration", {})):
        diff_mode.runtime = lambda im=None: rt
        res = {m: diff_mode.run(None, m, extra_stubs=extra, watch={0x3ABB60, 0x293174}) for m in (0, 1, 2, 3)}
        diff_mode.runtime = orig
        f = {m: fin(r['mem']) for m, r in res.items()}
        for m in (0, 1, 2):
            n = sum(1 for k in set(f[m]) | set(f[3]) if f[m].get(k) != f[3].get(k))
            assert n == 0 and res[m]['wire'] == res[3]['wire'], (label, m, n)
        assert not any(r['hits'] for r in res.values()), "v3 instructions executed"
        out[label] = "Modes 0–3 match during panel initialization. Both v3 instructions were skipped."
    RESULTS["emulator_hdr_auto_equals_game"] = out


def ct_gain_factory_behaviour(original, base, candidate):
    """0x293147 on firmware-v6: calibrated gain when the checksum is good, neutral otherwise."""
    rt = runtime_of(candidate)
    out = {}
    for good in (True, False):
        cpu = diff_mode.CPU2(rt, base=0x200000, size=0x380000)
        cpu.unknown = Counter()
        cpu.stubs.clear()
        gains = (0x70, 0x80, 0x90, 0x78, 0x5A, 0x5A, 0, 0)

        def cal_read(c, gains=gains):
            for i in range(8):
                cpu.sb(c.r[4] + i, gains[i])
            c.pc = c.r[9]
        cpu.stubs.update({0x29067E: rv0, 0x29300D: cal_read, 0x2900F4: (lambda c: (c.r.__setitem__(3, 0x5A5A if good else 0x1234), c.__setattr__('pc', c.r[9])))})
        cpu.call(0x293147, sp=diff_mode.STACK, limit=20000)
        out["checksum_good" if good else "checksum_bad"] = [cpu.lb(0x484018 + i) for i in range(3)]
    assert out["checksum_good"] == [0x70, 0x80, 0x90] and out["checksum_bad"] == [0x80, 0x80, 0x80], out
    RESULTS["ct_gain_0x293147"] = out


def rv0(c):
    c.r[3] = 0
    c.pc = c.r[9]


def main():
    original, base, candidate = build_images()
    check("structure", lambda: structure(original, base, candidate))
    check("native_decompressor_boot", lambda: va.native_boot(original, base, candidate))
    check("anti_dimming_and_mode_switching", lambda: va.anti_dimming_and_modes(original, base, candidate))
    check("forced_fallback_new_gamma", lambda: va.forced_fallback(original, base, candidate))
    check("gamma_luts_full", lambda: va.gamma_luts(original, base, candidate))
    check("dolby_and_mode_c_dispatch", lambda: va.dispatch_paths(original, base, candidate))
    check("dolby_vision_mode_open", lambda: va.dolby_vision_mode(original, base, candidate))
    check("changed_sectors", lambda: changed_sectors(original, base, candidate))
    check("emulator_hdr_auto_equals_game", lambda: emulator_auto_equals_game(original, base, candidate))
    check("ct_gain_factory_behaviour", lambda: ct_gain_factory_behaviour(original, base, candidate))
    out = HERE / "verification-v6-report.json"
    out.write_text(json.dumps(RESULTS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\nALL V6 CHECKS PASSED ->", out)
    print(json.dumps({k: ("PASS" if isinstance(v, str) else v) for k, v in RESULTS.items()}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
