"""Replay X24 Boost across ready, black and changing image statistics."""

import argparse
import csv
import hashlib
from pathlib import Path
import struct
from zipfile import ZipFile

from verify_msi_boost import HISTORY, LUT, ROOT, TABLE, Replay, decode
from msi_boost_model import calculate, f32, update
import aeondis

GAIN = (0x24800028, 0x2480002A, 0x2480002C)


def check_calls(runtime, key):
    d, r = (0x6A, 0x30) if key == "120" else (0, 0)
    helper = 0x3843EC + r
    calls = {0x41E399 + d: helper, helper: 0x2E1194}
    calls.update({pc: 0x38BDFA + r for pc in (0x2E123E, 0x2E124F, 0x2E1260)})
    for pc, dest in calls.items():
        ins = aeondis.decode(runtime, pc - 0x200000, pc)
        assert ins["mnem"] == ("b.j" if pc == helper else "b.jal") and ins["target"] == dest
    for pc, ops in ((0x41E395 + d, "r5,r4"), (0x41E397 + d, "r6,r4")):
        ins = aeondis.decode(runtime, pc - 0x200000, pc)
        assert (ins["mnem"], ins["ops"]) == ("b.mov", ops)
    return helper


def grid(last_mean, peak=255):
    return [(64, 160)] * 15 + [(last_mean, peak)]


def session(runtime, key, helper, rows, name, mode=2, diagnostic=False):
    """One CPU per sequence. Only the diagnostic sequence disables the +2 limit."""
    c = Replay(runtime, key, mode, 1000)
    c.watch.add(helper)
    assert c.lh(0x20BDC8) == 1024 and c.lw(0x5B0CEC) == 0 and c.lh(0x5B3FBE) == 1
    assert c.lb(0x4CA163) == 0
    if diagnostic:
        c.sb(0x2D9135, 0)
    table = c.floats(TABLE, 101)
    previous = [16 * i for i in range(1024)]

    def snapshot():
        history = c._off(HISTORY, 2048)
        lut = c._off(LUT, 6144)
        return bytes(c.mem[history:history + 2048]), bytes(c.mem[lut:lut + 6144])

    def tick(label, cells, ready=True):
        nonlocal previous
        before = snapshot()
        gains = c.floats(0x2D9248, 3)
        actual = c.tick(cells, ready)
        history, rgb = snapshot()
        after = c.floats(0x2D9248, 3)
        writes = [(a, v) for a, v, _ in c.writes if a in GAIN]
        mean = sum(avg for avg, _ in cells) / len(cells)
        peak = max(high for _, high in cells)
        active = ready and mode == 2
        zero = active and (mean == 0 or peak == 0)
        assert (actual is not None) == (active and not zero)
        assert ((helper, 0x41E399 + c.delta) in c.events) == zero
        assert ((c.generator, 0x41E764 + c.delta) in c.events) == active
        if mode == 2:
            assert c.lb(0x2D9135) == int(not diagnostic)
        target512 = first_max = ""
        if not active:
            assert gains == after and not writes
        elif zero:
            assert after == tuple(f32(f32(f32(x * 247) + 8) / 255) for x in gains)
            assert writes == [(addr, int(after[2] * 1024)) for addr in GAIN]
        else:
            model = calculate(table, mean, peak)
            assert c.lh(0x5045DC) == peak
            assert (after[2], after[0]) == (model.gain, model.table_gain)
            expected = model.target if diagnostic else update(model.target, previous)
            assert actual == expected and not writes, (key, name, label)
            previous = actual
            target512 = model.target[512]
            first_max = actual.index(16383)
        if actual is None:
            assert before == (history, rgb)
        row = dict(fw=key, sequence=name, event=label, mode=mode, ready=int(ready),
                   cells=len(cells), mean=mean, peak=peak, step=c.lb(0x2D9135),
                   submitted=int(actual is not None), target512=target512,
                   buffer512=c.lh(LUT + 1024), first_max=first_max,
                   h=after[0], aux=after[1], g=after[2], gain_each=writes[0][1] if writes else "",
                   history_sha256=hashlib.sha256(history).hexdigest(),
                   rgb_sha256=hashlib.sha256(rgb).hexdigest())
        rows.append(row)
        print(key, name, label, target512, row["buffer512"], row["gain_each"], flush=True)
        return row

    return tick


def verify(runtime, key):
    helper = check_calls(runtime, key)
    rows = []
    bright, black = [(64, 160)], [(0, 0)]
    tick = session(runtime, key, helper, rows, "peak1000", mode=1)
    tick("color", bright)
    tick("black", black)
    tick = session(runtime, key, helper, rows, "memory")
    tick("color", bright)
    tick("not-ready", black, False)
    assert tick("black-1", black)["gain_each"] == 1612
    assert tick("black-2", black)["gain_each"] == 1594
    resumed = tick("resume", bright)
    assert tick("zero-mean", [(0, 255)])["gain_each"] == 1612
    tick = session(runtime, key, helper, rows, "continuous")
    tick("color", bright)
    assert tick("color-2", bright) == dict(resumed, sequence="continuous", event="color-2")

    for name, a, b, repeats, tail in (
        ("mean", grid(60), grid(61), 6, [8204, 8199, 8201]),
        ("peak", grid(64, 254), grid(64, 255), 8, [8208, 8199, 8201, 8203]),
    ):
        tick = session(runtime, key, helper, rows, name)
        for n in range(repeats):
            tick(f"hold-{n+1}", a)
        tick("outlier", b)
        for n in range(len(tail) - 2):
            tick(f"back-{n+1}", a)
        assert [r["buffer512"] for r in rows[-len(tail):]] == tail

    tick = session(runtime, key, helper, rows, "diagnostic", diagnostic=True)
    for v in (59, 60, 61):
        tick(f"sum-{960+v}", grid(v))
    assert [r["buffer512"] for r in rows[-3:]] == [8199, 12940, 8199]
    for avg in (12, 16, 32, 64):
        tick("fixed-peak", [(avg, 160)])
    base = tick("equal", [(64, 160)] * 16)
    split = tick("split", [(8, 160)] * 8 + [(120, 160)] * 8)
    interleaved = tick("interleaved", [(8, 160), (120, 160)] * 8)
    assert base["rgb_sha256"] == split["rgb_sha256"] == interleaved["rgb_sha256"]
    for high in (200, 254, 255):
        tick("one-peak", grid(64, high))
    assert [r["buffer512"] for r in rows[-3:]] == [13065, 12943, 8199]

    # The integer sweep is model-only. All rows above run the firmware.
    table = struct.unpack_from("<101f", runtime, TABLE - 0x200000)
    for high in (254, 255):
        above = [m for m in range(1, high + 1) if calculate(table, m, high).target[512] > 8199]
        if high == 255:
            assert above == [51, 102, 153, 204, 255]
        else:
            assert len(above) == 217
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("msi_zip", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "work/msi-boost")
    args = parser.parse_args()
    runs = []
    with ZipFile(args.msi_zip) as archive:
        for key in ("033", "120"):
            (name,) = [n for n in archive.namelist() if "FW" + key in n and n.endswith(".bin")]
            runs.append(verify(decode(key, archive.read(name)), key))
    left, right = runs
    assert [dict(row, fw="120") for row in left] == right
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "history.csv").open("w", encoding="utf8", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(left[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(left + right)
    print("PASS", len(left + right), "updates across FW.033 and FW.120")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    main()
