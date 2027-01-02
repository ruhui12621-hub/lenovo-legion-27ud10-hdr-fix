"""Compare HDR10 curve selection on the MSI X24 and Lenovo V10 offline."""

import argparse
import csv
import hashlib
from pathlib import Path
from zipfile import ZipFile

import verify_hdr10_maxlum as lenovo
from verify_msi_boost import ROOT, Replay, decode
import aeondis


def check_ratio(runtime, key):
    entry, caller = {
        "033": (0x2DED9B, 0x3C337E),
        "120": (0x2DED9B, 0x3C33FC),
        "V10": (0x294C7F, 0x37D4E4),
    }[key]
    site = aeondis.decode(runtime, caller - 0x200000, caller)
    assert site["mnem"] == "b.jal" and site["target"] == entry
    cpu = lenovo.ToneCPU(runtime, size=0xE00000)
    cpu.stubs.clear()
    for target in range(10001):
        percent = cpu.call(entry, target, sp=0x680000, limit=60)
        assert percent == lenovo.knee_ratio(target), (key, target, percent)
    offset = entry - 0x200000
    body = runtime[offset:offset + 51]
    print(key, "ratio 0..10000 OK", hashlib.sha256(body).hexdigest(), flush=True)
    return body


def check_msi(runtime, key):
    rows = []
    curves = {}
    for master, cll in ((4000, 1000), (4000, 2400), (4000, 4000), (4000, 0),
                        (1000, 4000), (0, 2400), (0, 0)):
        cases = [(1, 0), (2, 0)]
        if master == cll == 0:
            cases.extend([(0, 0), (2, 420)])
        for mode, record in cases:
            c = Replay(runtime, key, mode, cll, record, master=master)
            curves[mode, record, master, cll] = c.xy
            # The helper's numeric return alone cannot distinguish Knee Ratio
            # from Hard Clip. Replay observes the actual generator and copies.
            ratio = c.knee_args[2] if c.knee_args else ""
            rows.append([key, mode, record, master, cll, c.target, c.branch, ratio,
                         *[v for point in c.xy for v in point]])
            print(key, mode, master, cll, c.target, c.branch, c.xy[-2:], flush=True)
        assert curves[1, 0, master, cll] == curves[2, 0, master, cll]

    assert curves[1, 0, 4000, 1000] == curves[1, 0, 1000, 4000]
    assert curves[1, 0, 4000, 2400] == curves[1, 0, 0, 2400]
    assert curves[1, 0, 4000, 4000] == curves[1, 0, 4000, 0]
    assert curves[0, 0, 0, 0][4] == (312, 312)
    assert curves[1, 0, 0, 0][-3:] == [(2190, 981), (3876, 994), (10000, 1010)]
    return rows, {420: curves[2, 420, 0, 0], 1010: curves[2, 0, 0, 0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("msi_zip", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "work/msi-boost")
    args = parser.parse_args()
    bodies, observed = [], []
    with ZipFile(args.msi_zip) as archive:
        for key in ("033", "120"):
            (name,) = [n for n in archive.namelist() if "FW" + key in n and n.endswith(".bin")]
            runtime = decode(key, archive.read(name))
            bodies.append(check_ratio(runtime, key))
            observed.append(check_msi(runtime, key))
    left, curves = observed[0]
    right, other = observed[1]
    assert [r[1:] for r in left] == [r[1:] for r in right] and curves == other

    image = lenovo.build_v10.build_v10()
    assert hashlib.sha256(image).hexdigest() == lenovo.V10_SHA
    runtime = lenovo.gamma.runtime(image)
    assert bodies[0] == bodies[1] == check_ratio(runtime, "V10")
    call = aeondis.decode(runtime, 0x3AAA99 - 0x200000, 0x3AAA99)
    assert call["mnem"] == "b.jal" and call["target"] == lenovo.KNEE
    rows = left + right
    # A=1010 changes the descriptor only in the emulator. The detector replay
    # checks the call site, arguments and the copied controller points.
    for target, master, cll, branch in ((420, 0, 0, "knee"), (1010, 0, 0, "knee"),
                                        (420, 4000, 400, "clip"), (420, 4000, 1000, "compress")):
        points, _ = lenovo.replay(image, "V10", 0, a=target, master=master, cll=cll)
        ratio = ""
        if branch == "knee":
            assert points == curves[target]
            ratio = lenovo.knee_ratio(target)
        rows.append(["V10", 0, 0, master, cll, target, branch, ratio,
                     *[v for point in points for v in point]])
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "knee.csv").open("w", encoding="utf8", newline="") as fp:
        writer = csv.writer(fp, lineterminator="\n")
        writer.writerow(["fw", "mode", "synthetic_record", "master", "maxcll", "target", "branch",
                         "knee_percent"] + [f"{axis}{i}" for i in range(12) for axis in "xy"])
        writer.writerows(rows)
    print("PASS", len(rows), "curves, 30003 ratio calls, 12/12 pairs at 420 and 1010")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    main()
