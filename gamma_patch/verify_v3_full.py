"""Comprehensive verification for firmware-v3 (gamma-v2 + neutral colour temp).

Reuses every gamma-v2 check from verify_all.py against firmware-v3.bin, then
adds the two colour-temperature patch verifications:
  PATH A: 0x3ABB60 colour-space map warm->unit matrix
  PATH B: 0x293174 colour-temp RGB gain cal->neutral (R=G=B=0x80)
and asserts the two new DEFLATE rewrites + the new changed sector 0x15c000.
"""
import sys, json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HERE = Path(__file__).parent
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"),
                str(REPO / "research/vendor/aeon"), str(HERE)]

import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import runtime_fixtures as fw
from aeonemu import CPU
import aeondis
import verify_all as va

RESULTS = {}


def check(name, fn):
    fn()
    RESULTS[name] = "PASS"
    print(f"[PASS] {name}", flush=True)


def runtime_of(image):
    return bytes(image[repair.MAIN_START:repair.DEFLATE_START]) + repair.inflate(image)


def build_images():
    original = repair.load_reference(REPO / "research/reference/original-8m.bin")
    base = dual.build_offline(original)
    candidate = (HERE / "firmware-v3.bin").read_bytes()
    repair.require(len(candidate) == repair.SIZE, "candidate size")
    repair.validate_known_checksums(candidate)
    return original, base, candidate


def structure_v3(original, base, candidate):
    """gamma-v2 structure check, adapted for v3 (three branch patches, not one)."""
    repair.validate_known_checksums(candidate)
    before, after = repair.inflate(base), repair.inflate(candidate)
    # the three DEFLATE branch patches, each byte-exact in isolation
    patches = {
        0x2935B9: (bytes.fromhex("d4 67 00 ca"), bytes.fromhex("d4 67 00 22")),
        0x293174: (bytes.fromhex("d4 e3 00 f2"), bytes.fromhex("d4 e3 00 22")),
        0x3ABB60: (bytes.fromhex("d0 e0 3b d6"), bytes.fromhex("d0 e0 37 96")),
    }
    for addr, (old, new) in patches.items():
        off = addr - repair.RUNTIME_BASE
        assert before[off:off + 4] == old, hex(addr)
        assert after[off:off + 4] == new, hex(addr)
    # anti-dimming + bright HDR Auto patches both retained
    d = runtime_of(candidate)
    assert d[0x38190F - 0x200000:0x38190F - 0x200000 + 4] == repair.SKIP_CALL
    assert d[0x380D3F - 0x200000:0x380D3F - 0x200000 + 3] == dual.BRIGHT_BRANCH
    # all 7 fallback tables replaced
    blob = (HERE / "new_table.bin").read_bytes()
    for t in (0x203177, 0x2032C4, 0x203404, 0x203544,
              0x203684, 0x2037C4, 0x203904):
        fo = t - 0x200000 + repair.MAIN_START
        assert candidate[fo:fo + 0x140] == blob, hex(t)
    RESULTS["structure"] = {"candidate_sha256": repair.sha(candidate),
                            "base_sha256": repair.sha(base),
                            "tables_replaced": 7,
                            "branch_patches": {
                                "gamma_forced_fallback": "0x2935B9 ca->22",
                                "ct_gain_neutral": "0x293174 f2->22",
                                "ct_colourmap_neutral": "0x3ABB60 3bd6->3796"}}


def ct_patches(original, base, candidate):
    rt = runtime_of(candidate)
    # PATH A
    ins = aeondis.decode(rt, 0x3ABB60 - 0x200000, 0x3ABB60)
    assert ins["target"] == 0x3AC252, (ins["mnem"], ins["ops"])
    # PATH B
    ins2 = aeondis.decode(rt, 0x293174 - 0x200000, 0x293174)
    assert ins2["target"] == 0x293178, (ins2["mnem"], ins2["ops"])
    # gamma-v2 branch patch retained
    assert rt[0x2935B9 - 0x200000:0x2935B9 - 0x200000 + 4] == bytes.fromhex("d4 67 00 22")
    RESULTS["ct_patches"] = {
        "path_a": "0x3ABB60 d0 e0 3b d6 -> d0 e0 37 96 (warm 0x3AC2DA -> unit 0x3AC252)",
        "path_b": "0x293174 d4 e3 00 f2 -> d4 e3 00 22 (cal 0x293192 -> neutral 0x293178)",
        "gamma_v2_branch_retained": True}


def ct_gain_neutral(original, base, candidate):
    d = runtime_of(candidate)
    cpu = CPU(d, base=0x200000, size=0x800000)
    # force calibration checksum mismatch -> neutral fallback path
    def noop(c):
        c.pc = c.r[9]
    def bad_csum(c):
        c.r[3] = 0x5A5A
        c.pc = c.r[9]
    cpu.stubs[0x29067E] = noop
    cpu.stubs[0x29300D] = noop
    cpu.stubs[0x2900F4] = bad_csum
    cpu.call(0x293147, 0, sp=0x57FE00, limit=20000)
    r, g, b = cpu.lb(0x484018), cpu.lb(0x484019), cpu.lb(0x48401A)
    assert (r, g, b) == (0x80, 0x80, 0x80), (r, g, b)
    RESULTS["ct_gain_neutral"] = {"rgb_gain": [r, g, b],
                                  "neutral": "R==G==B==0x80"}


def changed_sectors(original, base, candidate):
    changed = sorted({i // repair.SECTOR * repair.SECTOR
                      for i, (a, b) in enumerate(zip(base, candidate)) if a != b})
    # v3 adds 0x15c000 (PATH A deflate bytes) to the gamma-v2 set
    assert changed == [0x10000, 0x43000, 0xD0000, 0x15C000, 0x1D0000], \
        [hex(x) for x in changed]
    RESULTS["changed_sectors"] = [hex(x) for x in changed]


def main():
    original, base, candidate = build_images()

    # gamma-v2 inherited checks (candidate = v3)
    check("structure", lambda: structure_v3(original, base, candidate))
    check("native_decompressor_boot", lambda: va.native_boot(original, base, candidate))
    check("anti_dimming_and_mode_switching",
          lambda: va.anti_dimming_and_modes(original, base, candidate))
    check("forced_fallback_new_gamma", lambda: va.forced_fallback(original, base, candidate))
    check("gamma_luts_full", lambda: va.gamma_luts(original, base, candidate))
    check("dolby_and_hdr_auto_dispatch", lambda: va.dispatch_paths(original, base, candidate))
    check("dolby_vision_mode_open", lambda: va.dolby_vision_mode(original, base, candidate))

    # colour-temperature checks (new in v3)
    check("colour_temperature_patches", lambda: ct_patches(original, base, candidate))
    check("colour_temperature_neutral_gain", lambda: ct_gain_neutral(original, base, candidate))
    check("changed_sectors_v3", lambda: changed_sectors(original, base, candidate))

    out = HERE / "verification-v3-report.json"
    out.write_text(json.dumps(RESULTS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\nALL V3 CHECKS PASSED ->", out)
    print(json.dumps({"candidate_sha256": repair.sha(candidate),
                      "checks": {k: ("PASS" if isinstance(v, str) else v)
                                 for k, v in RESULTS.items()}},
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
