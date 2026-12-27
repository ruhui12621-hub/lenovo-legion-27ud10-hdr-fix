"""27UD-10 only. Compare blind xrefs with independent registration and dispatch runs."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor/aeon"))
import aeondis
import aeonemu


def verify(runtime, refs):
    base = 0x200000

    def fresh():
        cpu = aeonemu.CPU(runtime, base=base, size=0x400000)
        cpu.stubs.clear()
        return cpu

    sites = refs["indirect_calls"]
    sources = refs["indirect_sources"]
    for key, info in sites.items():
        pc = int(key, 16)
        assert aeondis.decode(runtime, pc - base, pc)["mnem"] == "b.jalr", key
        assert info["slots"] or info["candidates"] or sources.get(key), key

    cpu = fresh()
    for entry in (0x380DA3, 0x37C381, 0x396C89):
        cpu.call(entry, sp=0x57FE00, limit=3000)
    for slot in (0x550184, 0x550188, 0x55018C, 0x550190, 0x550194, 0x55013C, 0x550140, 0x550148):
        key, target = f"0x{slot:08X}", f"0x{cpu.lw(slot):08X}"
        assert cpu.lw(slot) and set(refs["callback_stores"][key]) == {target}, key
        for info in sites.values():
            if info["slots"] == [key]:
                assert info["candidates"] == [target], (key, info)

    # Test the setter with explicit inputs. These rows are test cases only.
    pattern = "load32(0x0056296C + 0x47c + i0*0x4a0)"
    indexed = refs["indexed_callback_stores"][pattern]
    for index, callback in ((1, 0x2E5EFC), (3, 0x309FF8)):
        cpu.call(0x33241C, index, callback, sp=0x57FE00, limit=3000)
        assert cpu.lw(0x56296C + index * 0x4A0 + 0x47C) == callback
        assert f"0x{callback:08X}" in indexed
    assert set(sites["0x00335C46"]["candidates"]) == set(indexed)

    # Two real descriptor pointers flow through the same call instruction.
    assert "0x0036B81B: load32(r4 + 0xc)" in sources["0x0036B837"]
    assert "load32(load32(0x0022FDF0 + 0x8 + i0*0x1c) + 0xc)" in sources["0x0036B837"]
    for index, expected in ((2, 0x376B8B), (3, 0x376BA2)):
        cpu = fresh()
        descriptor = cpu.lw(0x22FDF0 + index * 28 + 8)
        cpu.r[1], cpu.r[4], cpu.r[9] = 0x57FE00, descriptor, aeonemu.RET_MAGIC
        cpu.pc = 0x36C8AF
        for _ in range(3000):
            pc = cpu.pc
            cpu.step()
            if pc == 0x36B837:
                assert cpu.pc == cpu.lw(descriptor + 12) == expected
                break
        else:
            raise AssertionError(f"Descriptor {index} never reached jalr")
    print(f"PASS: {len(sites)} indirect sites, 8 slots, 2 indexed stores, 2 descriptor calls")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: verify_callback_discovery.py runtime.bin export/xrefs.json")
    verify(Path(sys.argv[1]).read_bytes(), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
