"""Comprehensive offline/emulator verification for firmware-v7.

V7 is V6 with D65 HDR Auto white-point values and factory fallback gamma tables.
The V6 forced fallback and HDR Auto -> Game colour path must remain active.
"""
import json
import struct
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HERE = Path(__file__).parent
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"),
                str(REPO / "research/vendor/aeon"), str(HERE)]

import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import aeondis
import diff_mode
import verify_all as va
import verify_v6 as v6check
import build_v7

RESULTS = {}


def check(name, fn):
    fn()
    RESULTS[name] = "PASS"
    print(f"[PASS] {name}", flush=True)


def runtime_of(image):
    return bytes(image[repair.MAIN_START:repair.DEFLATE_START]) + repair.inflate(image)


def at(runtime, address, size=4):
    return runtime[address - 0x200000:address - 0x200000 + size]


def images():
    original = repair.load_reference(REPO / "research/reference/original-8m.bin")
    base = dual.build_offline(original)
    v6 = (HERE / "firmware-v6.bin").read_bytes()
    candidate = (HERE / "firmware-v7.bin").read_bytes()
    repair.require(repair.sha(v6) == build_v7.V6_SHA, "V6 release image changed")
    repair.require(repair.sha(candidate) == repair.sha(build_v7.build_v7()),
                   "V7 is not reproducible from source")
    repair.validate_known_checksums(candidate)
    return original, base, v6, candidate


def structure(original, base, v6, candidate):
    stock_rt, base_rt = runtime_of(original), runtime_of(base)
    v6_rt, after = runtime_of(v6), runtime_of(candidate)
    assert at(after, 0x2956CE) == bytes.fromhex("e4 00 fb dc")
    decoded = aeondis.decode(after, 0x2956CE - 0x200000, 0x2956CE)
    assert decoded["target"] == 0x29D4BC
    assert at(after, 0x29D4BC) == bytes.fromhex("98 61 85 29")
    assert at(after, 0x25D156, 8) == struct.pack("<2f", 0.3127, 0.3290)
    assert at(after, 0x25D17C, 8) == at(stock_rt, 0x25D17C, 8)  # HDR Game Wxy
    for address in (0x3ABB60, 0x293174):
        assert at(after, address) == at(stock_rt, address) == at(base_rt, address)
    assert at(after, 0x2935B9) == bytes.fromhex("d4 67 00 22")
    assert at(after, 0x38190F) == repair.SKIP_CALL
    assert at(after, 0x380D3F, 3) == dual.BRIGHT_BRANCH
    for table in build_v7.TABLES:
        assert at(after, table, 0x140) == at(stock_rt, table, 0x140), hex(table)

    allowed = set(range(0x25D156, 0x25D15E))
    for table in build_v7.TABLES:
        allowed.update(range(table, table + 0x140))
    differences = sorted(i + 0x200000 for i, (a, b) in enumerate(zip(v6_rt, after)) if a != b)
    unexpected = [a for a in differences if a not in allowed]
    assert differences and not unexpected, [hex(a) for a in unexpected[:20]]

    changed = sorted({i // repair.SECTOR * repair.SECTOR
                      for i, (a, b) in enumerate(zip(base, candidate)) if a != b})
    assert changed == [0x10000, 0x9D000, 0xD0000, 0xD1000, 0x1D0000], changed
    changed_v6 = sorted({i // repair.SECTOR * repair.SECTOR
                         for i, (a, b) in enumerate(zip(v6, candidate)) if a != b})
    assert changed_v6 == [0x10000, 0x43000, 0x9D000, 0x1D0000], changed_v6

    for name, address in (("Photo", 0x267410), ("Movie", 0x268C10),
                          ("Game", 0x26A410), ("TB400", 0x261410)):
        assert at(after, address, 0x1800) == at(stock_rt, address, 0x1800), name

    RESULTS["structure"] = {
        "candidate_sha256": repair.sha(candidate),
        "v6_to_v7_runtime_differences": len(differences),
        "changed_sectors_vs_dual": [hex(a) for a in changed],
        "changed_sectors_vs_v6": [hex(a) for a in changed_v6],
        "white_point": [0.3127, 0.3290],
        "factory_tables": 7,
        "preset_tables_unchanged": ["Photo", "Movie", "Game", "TB400"],
    }


def forced_fallback(original, base, v6, candidate):
    factory_default = at(runtime_of(original), 0x203177, 0x140)
    scenarios = []
    for checksum, label in ((0x1234, "valid"), (0x9999, "bad_checksum"), (0, "absent")):
        rv, buffer = va.cal_read(candidate, checksum)
        assert rv == 1 and buffer == factory_default, (label, rv)
        scenarios.append({"calibration": label, "factory_default_table": True})
    rv, buffer = va.cal_read(original, 0x1234)
    assert rv == 0 and buffer != factory_default, "factory valid calibration control failed"
    RESULTS["forced_fallback"] = {"candidate": scenarios, "factory_valid_control": "uses calibration"}


def hdr_colour_paths(original, base, v6, candidate):
    runtime = runtime_of(candidate)
    original_runtime = diff_mode.runtime
    rv = lambda value: (lambda c: (c.r.__setitem__(3, value), c.__setattr__("pc", c.r[9])))
    outputs = {}
    try:
        for label, extra in (("calibration_valid", {0x293211: rv(1)}), ("no_calibration", {})):
            diff_mode.runtime = lambda image=None: runtime
            result = {mode: diff_mode.run(None, mode, extra_stubs=extra,
                                          watch={0x3ABB60, 0x293174}) for mode in range(4)}
            final = {mode: v6check.fin(item["mem"]) for mode, item in result.items()}
            for mode in (1, 2):
                assert final[mode] == final[3] and result[mode]["wire"] == result[3]["wire"]
            assert not any(item["hits"] for item in result.values())
            auto_differences = sum(1 for key in set(final[0]) | set(final[3])
                                   if final[0].get(key) != final[3].get(key))
            assert auto_differences > 0, "D65 Auto must differ from the Game white-point configuration"
            outputs[label] = {"auto_vs_game_different_bytes": auto_differences,
                              "photo_movie_equal_game": True}
        valid = outputs["calibration_valid"]
        # Run both calibration states and compare complete mode-0 output directly.
        runs = []
        for extra in ({0x293211: rv(1)}, {}):
            diff_mode.runtime = lambda image=None: runtime
            item = diff_mode.run(None, 0, extra_stubs=extra)
            runs.append((v6check.fin(item["mem"]), item["wire"]))
        assert runs[0] == runs[1], "HDR Auto still depends on calibration data"
        valid["auto_calibration_independent"] = True
    finally:
        diff_mode.runtime = original_runtime
    RESULTS["hdr_colour_paths"] = outputs


def main():
    original, base, v6, candidate = images()
    check("structure", lambda: structure(original, base, v6, candidate))
    check("native_decompressor_boot", lambda: va.native_boot(original, base, candidate))
    check("anti_dimming_and_mode_switching", lambda: va.anti_dimming_and_modes(original, base, candidate))
    check("forced_fallback_factory_gamma", lambda: forced_fallback(original, base, v6, candidate))
    check("dolby_and_hdr_auto_dispatch", lambda: va.dispatch_paths(original, base, candidate))
    check("dolby_vision_mode_open", lambda: va.dolby_vision_mode(original, base, candidate))
    check("hdr_auto_calibration_independent", lambda: hdr_colour_paths(original, base, v6, candidate))
    check("ct_gain_factory_behaviour", lambda: v6check.ct_gain_factory_behaviour(original, base, candidate))
    out = HERE / "verification-v7-report.json"
    out.write_text(json.dumps(RESULTS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\nALL V7 CHECKS PASSED ->", out)
    print(json.dumps(RESULTS, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
