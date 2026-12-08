"""Static forensics: is the new gamma RGB-balanced, and why does HDR Auto
look yellower than HDR Game?

Read-only analysis of the factory 8 MiB reference + the gamma-v2 candidate.
No firmware is modified and no hardware is touched.
"""
import sys, struct
from pathlib import Path

R = Path(__file__).resolve().parent.parent
G = Path(__file__).resolve().parent
sys.path[:0] = [str(R / "src"), str(R / "research"),
                str(R / "research/vendor/aeon"), str(G)]
import mst9u6_hdr_repair as m
import mst9u6_hdr_dimming_auto as dual
from aeonemu import CPU
import aeondis

orig = (R / "research/reference/original-8m.bin").read_bytes()
cand = (G / "firmware-gamma-v2.bin").read_bytes()
blob = (G / "new_table.bin").read_bytes()


def runtime(img):
    return bytes(img[m.MAIN_START:m.DEFLATE_START]) + m.inflate(img)


print("=" * 74)
print("A. gamma-v2 NEW table: strict 3-channel balance")
print("=" * 74)
d = runtime(cand)
SRC = 0x570000
new_luts = []
for ch in range(3):
    cpu = CPU(d, base=0x200000, size=0x800000)
    cpu.mem[SRC - cpu.base:SRC - cpu.base + 320] = blob
    cpu.sh(0x564C4C + 0x2A, 1)                 # non-inverted mode
    cpu.sw(0x486190, 0)
    for c in range(3):
        cpu.sw(0x571000 + 4 * c, SRC)           # all 3 pointers -> same table
    writes = []

    def wr(c):
        writes.append(c.r[4])
        c.pc = c.r[9]

    def ret(c):
        c.pc = c.r[9]

    cpu.stubs[0x347B47] = wr
    cpu.stubs[0x3488A1] = ret
    cpu.call(0x29CE18, 0, ch, 0x571000, sp=0x57F000, limit=200000)
    new_luts.append(writes)
print("  LUT lengths:", [len(x) for x in new_luts])
print("  ch0 == ch1 == ch2:", new_luts[0] == new_luts[1] == new_luts[2])
print("  max per-code channel spread:",
      max(abs(a - b) for x in new_luts for a, b in zip(new_luts[0], x)))
for i in (0, 256, 512, 768, 896, 960, 1008, 1023):
    print(f"   code {i:4d}: {new_luts[0][i]:5d} / {new_luts[1][i]:5d} / {new_luts[2][i]:5d}")

print()
print("=" * 74)
print("B. factory preset FIXED gamma LUTs: per-channel imbalance")
print("=" * 74)
d0 = runtime(orig)
groups = {
    "HDR Photo":   (0x267410, 0x267C10, 0x268410),
    "HDR Movie":   (0x268C10, 0x269410, 0x269C10),
    "HDR Game":    (0x26A410, 0x26AC10, 0x26B410),
    "TB400/slot2": (0x261410, 0x261C10, 0x262410),
}


def read_lut(data, a):
    return list(struct.unpack_from("<1024H", data, a - 0x200000))


for name, addrs in groups.items():
    ch = [read_lut(d0, a) for a in addrs]
    print(f"  {name:14s} addrs {[hex(a) for a in addrs]}")
    for code in (256, 512, 768, 1023):
        print(f"     code {code:4d}: {[c[code] for c in ch]}")
    spread = [max(abs(a - b) for a, b in zip(ch[0], c)) for c in ch]
    mean = [round(sum(abs(a - b) for a, b in zip(ch[0], c)) / 1024, 1) for c in ch]
    print(f"     max spread vs ch0: {spread}  mean: {mean}  balanced: {ch[0] == ch[1] == ch[2]}")

print()
print("=" * 74)
print("C. calibration source address construction")
print("=" * 74)
for a0, a1 in ((0x29065C, 0x2906C0), (0x29300D, 0x293070)):
    print(f"  --- 0x{a0:X} ---")
    for x, b, i in aeondis.disasm(d0, a0, a1, 0x200000):
        print(f"   {x:08X}: {b.hex(' '):<14} {i['mnem']:<12} {i['ops']}")

print()
print("=" * 74)
print("D. search the raw dump for the 0x3CA calibration record")
print("=" * 74)
# record: 0x3CA bytes; payload 3 x 0x140 compressed gamma tables starting +8;
# 16-bit checksum at +0x3C8. A compressed table's first sample is absolute and
# group ctrl bytes are mostly 0 in quantised curves -> look for the 0x140 stride.
hits = []
for p in range(0, len(orig) - 0x3CA, 1):
    # cheap prefilter: three tables should start with a control byte whose low
    # 2 bits encode sample0 bits; table length 0x140 stride
    a, b, c = orig[p + 8:p + 12], orig[p + 8 + 0x140:p + 12 + 0x140], orig[p + 8 + 0x280:p + 12 + 0x280]
    if a[0] == 0 and b[0] == 0 and c[0] == 0 and a[1] == b[1] == c[1] == 0:
        hits.append(p)
print("  candidate offsets (flash):", [hex(x) for x in hits[:20]], "count", len(hits))
