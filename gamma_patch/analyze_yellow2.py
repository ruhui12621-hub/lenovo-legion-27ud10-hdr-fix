"""Follow-up: locate the unit calibration record, decode its 3 channel curves,
and find every caller of the shared gamma loader. Read-only."""
import sys, struct
from pathlib import Path

R = Path(__file__).resolve().parent.parent
G = Path(__file__).resolve().parent
sys.path[:0] = [str(R / "src"), str(R / "research"),
                str(R / "research/vendor/aeon"), str(G)]
import mst9u6_hdr_repair as m
from aeonemu import CPU
import aeondis

orig = (R / "research/reference/original-8m.bin").read_bytes()
cand = (G / "firmware-gamma-v2.bin").read_bytes()


def runtime(img):
    return bytes(img[m.MAIN_START:m.DEFLATE_START]) + m.inflate(img)


d0 = runtime(orig)

print("=== 1. calibration base from 0x29065C ===")
w = struct.unpack_from("<I", d0, 0x20B5E4 - 0x200000)[0]
addr = (w + 0x1B1E) & 0xFFFFFFFF
print("  word @0x20B5E4 =", hex(w), " cal runtime =", hex(addr))
fo = 0x40080 + (addr - 0x200000) if 0x200000 <= addr < 0x28EA78 else None
print("  flash offset =", hex(fo) if fo is not None else "outside head mapping")
if fo is not None and fo + 0x3CA <= len(orig):
    rec = orig[fo:fo + 0x3CA]
    print("  header      :", rec[:8].hex(" "))
    print("  checksum fld:", rec[0x3C8:0x3CA].hex(" "))
    SRC, DEST = 0x570000, 0x571000
    luts = []
    for k in range(3):
        t = rec[8 + 0x140 * k:8 + 0x140 * (k + 1)]
        print(f"  ch{k} head   :", t[:16].hex(" "),
              "allFF", t == b"\xff" * 0x140, "all00", t == b"\x00" * 0x140)
        cpu = CPU(d0, base=0x200000, size=0x800000)
        cpu.mem[SRC - cpu.base:SRC - cpu.base + 0x140] = t
        cpu.call(0x297788, SRC, DEST, sp=0x57F000, limit=100000)
        ctrl = [cpu.lw(DEST + 4 * i) for i in range(257)]
        luts.append(ctrl)
        print(f"           ctrl:", [(i, ctrl[i]) for i in (0, 64, 128, 192, 256)],
              "monotonic", all(a <= b for a, b in zip(ctrl, ctrl[1:])))
    print("  three channels identical?", luts[0] == luts[1] == luts[2])
    print("  max spread:", max(abs(a - b) for x in luts for a, b in zip(luts[0], x)))
    # checksum recompute using the firmware checksum fn 0x2900F4 over 0x3C8 bytes
    cpu = CPU(d0, base=0x200000, size=0x800000)
    BUF = 0x553514
    cpu.mem[BUF - cpu.base:BUF - cpu.base + 0x3CA] = rec
    cpu.call(0x2900F4, BUF, 0x3C8, sp=0x57F000, limit=100000)
    calc = cpu.r[3] & 0xFFFF
    stored = rec[0x3C8] | (rec[0x3C9] << 8)
    print(f"  checksum calc=0x{calc:04X} stored=0x{stored:04X} valid={calc == stored}")

print()
print("=== 2. all callers of the shared gamma loader 0x293655 ===")
hits = []
for x, b, i in aeondis.disasm(d0, 0x36F000, 0x383000, 0x200000):
    if i.get("target") == 0x293655:
        hits.append(hex(x))
print(" ", hits)

print()
print("=== 3. gamma-v2 vs dual: does it touch preset LUT regions? ===")
import mst9u6_hdr_dimming_auto as dual
base = dual.build_offline(orig)
for name, a in (("Photo", 0x267410), ("Movie", 0x268C10),
                ("Game", 0x26A410), ("TB400/slot2", 0x261410)):
    f = 0x40080 + (a - 0x200000)
    diff = sum(x != y for x, y in zip(base[f:f + 0x1800], cand[f:f + 0x1800]))
    print(f"  {name:12s} flash 0x{f:06X} sector 0x{f // 0x1000 * 0x1000:05X}"
          f"  changed bytes: {diff}")
