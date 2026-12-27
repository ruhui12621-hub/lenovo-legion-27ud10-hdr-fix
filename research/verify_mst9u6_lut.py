"""Compare the static panel LUT paths on four known MST9U6 builds, offline."""
import argparse
import csv
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
from typing import NamedTuple
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools/aeon-patchkit"), str(ROOT / "src/v10")]
import mstar_patch_engine as engine
from aeonemu import CPU
from build_v10 import build_v10

SHA256 = {
    "033": "7ece5d07e3b8b0f528c7d5fbae2566162d5f4924ba5df18aeab0c278468ebe14",
    "120": "b5f93752dbe94d04937d26bb68302e121f4f0bd78d34f1361a988da730e0e7c6",
    "factory": "aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc",
    "V10": "3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92",
}
BASE = 0x200000
LUT = 0xC23840


class PathSpec(NamedTuple):
    red: int
    load: int
    setter: int
    apply: int
    unpack: int
    status_read: int
    wait_high: int
    window_mask: int


LENOVO = PathSpec(0x20B5F0, 0x2952B4, 0x3A88A6, 0x3A959C, 0x297788, 0x347C74, 0x29832C, 0x564C76)
MSI = {
    "033": PathSpec(0x20B9D0, 0x2DF2F2, 0x3F2608, 0x3F32FE, 0x2E0901, 0x38B1F8, 0x2E0CE8, 0x5B3FBE),
    "120": PathSpec(0x20B9D0, 0x2DF2F2, 0x3F2672, 0x3F3368, 0x2E0901, 0x38B228, 0x2E0CE8, 0x5B3FBE),
}


def decode(key, image):
    if hashlib.sha256(image).hexdigest() != SHA256[key]:
        raise ValueError(f"Unexpected {key} image, see docs/mst9u6-comparison.md")
    start, base, _, end, _, _, _, _, tail = struct.unpack_from("<9I", image, 0x10000)
    layout = engine.detect_layout(image, start, base, 0x10014, tail)
    assert base == BASE and start == 0x40080 and end == layout.main_end
    assert image[0xFF00:0xFF06] == b"MST9U6"
    print(key, image[0xFF00:0xFF18], hex(layout.deflate_start), hex(tail), "both CRCs OK")
    return engine.inflate_runtime(image, layout)


def simulate(image, path, red=None):
    cpu = CPU(image, size=0xE00000)
    cpu.stubs.clear()
    offset = cpu._off
    cpu._off = lambda a, n: offset(a & 0x7FFFFFFF, n)
    cpu.sh(path.window_mask, 1)
    start = path.red - BASE
    if red is not None:
        assert len(red) == 320
        cpu.mem[start:start + 320] = red
    expected = cpu.mem[start:start + 960]
    touched = set()
    sources = []
    channels = []
    step = cpu.step

    def trace():
        if cpu.pc == path.setter:
            src = cpu._off(cpu.r[4], 960)
            sources.append(cpu.mem[src:src + 960])
        elif cpu.pc == path.unpack:
            src = cpu._off(cpu.r[3], 320)
            channels.append(cpu.mem[src:src + 320])
        step()

    def store(addr, value):
        physical = addr & 0x7FFFFFFF
        if LUT <= physical < LUT + 6144:
            touched.add(physical)
        CPU.sb(cpu, addr, value)

    # Supply the status pulse at the polling loop. LUT operations run in AEON.
    def status(c):
        c.r[3] = int(c.r[9] == path.wait_high)
        c.pc = c.r[9]

    cpu.step = trace
    cpu.sb = store
    cpu.stubs[path.status_read] = status
    cpu.call(path.load, 0, sp=0x680000, limit=500000)
    assert sources == [expected]
    result = cpu.call(path.apply, 0, sp=0x680000, limit=500000)
    assert result == 1 and len(touched) == 6144
    assert channels == [expected[i:i + 320] for i in (0, 320, 640)]
    return [cpu.lh(LUT + 2 * i) for i in range(3072)]


def export(key, runtime, out):
    binary = out / (key + ".rt")
    binary.write_bytes(runtime)
    # Empty extra RAM map avoids inheriting the Lenovo preset.
    subprocess.run([
        sys.executable, str(ROOT / "tools/aeon-decompiler/aeon_export.py"),
        "-i", str(binary), "-o", str(out / key), "--base", hex(BASE),
        "--ram", ",", "--strict", "--workers", "6",
    ], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("msi_zip", type=Path, help="MSI MAG 273QP QD-OLED X24 FW.033/120 ZIP")
    parser.add_argument("--out", type=Path, default=ROOT / "work/mst9u6")
    parser.add_argument("--decompile", action="store_true", help="Also export both MSI runtimes without symbols")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    factory = decode("factory", (ROOT / "research/reference/original-8m.bin").read_bytes())
    v10 = decode("V10", build_v10())
    linear = factory[0x3177:0x32B7]
    assert v10[0xB5F0:0xB9B0] == linear * 3
    rows = {"factory": simulate(factory, LENOVO), "V10": simulate(v10, LENOVO)}
    assert rows["factory"][1023::1024] == [15727, 15963, 16304]
    assert rows["V10"] == [16 * i for i in range(1024)] * 3
    controls = {}
    with ZipFile(args.msi_zip) as archive:
        for key, path in MSI.items():
            name, = [n for n in archive.namelist() if "FW" + key in n and n.endswith(".bin")]
            runtime = decode(key, archive.read(name))
            assert runtime[0x3177:0x32B7] == linear
            assert runtime[0xB9D0:0xBD90] == linear * 3
            rows[key] = simulate(runtime, path)
            assert rows[key] == rows["V10"]
            control = simulate(runtime, path, red=factory[0xB5F0:0xB730])
            assert control == rows["factory"][:1024] + rows[key][1024:]
            changed = sum(x != y for x, y in zip(control, rows[key]))
            assert changed == 1023
            controls[key + "_control"] = control
            print(key, "3072/3072 linear. Red-only control changed", changed, "entries")
            if args.decompile:
                export(key, runtime, args.out)
    rows.update(controls)
    with (args.out / "mst9u6_lut.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["x"] + [key + "_" + ch for key in rows for ch in "RGB"])
        for i in range(1024):
            writer.writerow([i] + [v[i + c * 1024] for v in rows.values() for c in range(3)])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    main()
