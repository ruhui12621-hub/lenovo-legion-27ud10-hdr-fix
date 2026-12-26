"""Check selected V7 fallback loaders, including DV / mode 0xC.

Reads the final 1024-point RGB LUT writes. With the default selector V7 must use the factory default linear
LUT (y=16x) for every calibration state, while retaining the original per-panel
configuration tables and V6's forced fallback branch.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "research"),
                str(ROOT / "research/vendor/aeon"), str(HERE)]

import verify_gamma_e2e as e
import diff_mode

REPORT = {"entries": {}, "panel_selector": {}, "notes": {}}


def linear(lut):
    return all(lut[c][i] == 16 * i for c in range(3) for i in range(1024))


def main():
    stock = e.STOCK
    v6 = (HERE / "firmware-v6.bin").read_bytes()
    v7 = (HERE / "firmware-v7.bin").read_bytes()
    images = {"factory": stock, "v6": v6, "v7": v7}

    for entry in e.ENTRIES:
        rows = {}
        for firmware, image in images.items():
            for state in e.STATES:
                result = e.run(image, entry, state)
                assert result["err"] is None, (entry, firmware, state, result["err"], result["last"])
                lut = result["lut"]
                tag = f"{firmware}/{state}"
                rows[tag] = {"tables": result["tables"], "key": e.key(lut)}
                print(f"{entry:15s} {tag:18s} tables={result['tables']} key={e.key(lut)}", flush=True)
                if firmware == "v7":
                    assert result["tables"] == ["default"] * 3, (tag, result["tables"])
                    assert linear(lut), tag
                elif firmware == "v6":
                    assert result["tables"] == ["new"] * 3
                    assert e.key(lut) == [0, 4096, 8192, 12288, 14856, 15940, 16380]
                elif state in ("badsum", "absent"):
                    assert linear(lut), tag
        REPORT["entries"][entry] = rows

    # Every original descriptor must be selected exactly as it is on factory fallback.
    for selector in ((0, 0), (0, 1), (0, 3), (0, 4), (2, 3)):
        factory = e.run(stock, "dolby_vision", "absent", selector=selector)
        candidate = e.run(v7, "dolby_vision", "valid", selector=selector)
        assert factory["err"] is None and candidate["err"] is None
        assert candidate["tables"] == factory["tables"], (selector, candidate["tables"], factory["tables"])
        assert e.same(candidate["lut"], factory["lut"]), selector
        expected = {3: ["cfg3-R", "cfg3-G", "cfg3-B"],
                    4: ["cfg4-R", "cfg4-G", "cfg4-B"]}.get(selector[1], ["default"] * 3)
        assert candidate["tables"] == expected
        REPORT["panel_selector"]["/".join(map(str, selector))] = {
            "tables": candidate["tables"], "key": e.key(candidate["lut"]),
            "equals_factory_fallback": True,
        }
        print("selector", selector, candidate["tables"], e.key(candidate["lut"]), flush=True)

    disabled = e.run(v7, "dolby_vision", "valid", enable=0)
    values = sum(value is not None for c in range(3) for value in disabled["lut"][c])
    assert disabled["err"] is None and values == 0 and disabled["raw"] == 6144
    REPORT["enable_bit_clear"] = {"lut_values_written": values, "raw_writes": disabled["raw"]}

    for mask in (1, 2, 3, 0x8001):
        factory = e.run(stock, "dolby_vision", "absent", enable=mask)
        candidate = e.run(v7, "dolby_vision", "valid", enable=mask)
        assert e.same(candidate["lut"], factory["lut"]), hex(mask)
        REPORT.setdefault("enable_masks", {})[hex(mask)] = {
            "key": e.key(candidate["lut"]), "equals_factory_fallback": True,
        }

    # The forced gamma fallback must not reintroduce the calibration colour path.
    rv = lambda value: (lambda c: (c.r.__setitem__(3, value), c.__setattr__("pc", c.r[9])))
    watch = {0x295D89: "panel_table_path_copy", 0x37F121: "dv_mode_c_alt_load"}
    consumers = {}
    for label, extra in (("calibration_valid", {0x293211: rv(1)}), ("no_calibration", {})):
        hits = []
        for mode in range(4):
            result = diff_mode.run(v7, mode, extra_stubs=extra, watch=set(watch))
            hits += [f"mode{mode}:{watch[hit]}" for hit in result["hits"]]
        assert hits == [], (label, hits)
        consumers[label] = hits
    REPORT["calibration_reader_other_consumers"] = consumers

    stock_rt = e.runtime(stock)
    v7_rt = e.runtime(v7)
    for name, address in (("Photo", 0x267410), ("Movie", 0x268C10),
                          ("Game", 0x26A410), ("TB400", 0x261410)):
        assert v7_rt[address - 0x200000:address - 0x200000 + 0x1800] == \
               stock_rt[address - 0x200000:address - 0x200000 + 0x1800], name
    REPORT["preset_tables_unchanged"] = ["Photo", "Movie", "Game", "TB400"]
    REPORT["notes"] = {
        "default_lut": "exactly y=16x at all 1024 points on all three channels",
        "calibration_states": list(e.STATES),
        "entries": list(e.ENTRIES),
        "v6_control": "highlight table and key values unchanged",
    }
    out = HERE / "verification-v7-gamma-e2e.json"
    out.write_text(json.dumps(REPORT, indent=2) + "\n", encoding="utf-8")
    print("\nALL V7 GAMMA E2E CHECKS PASSED ->", out)


if __name__ == "__main__":
    main()
