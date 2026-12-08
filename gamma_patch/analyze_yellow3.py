"""Decode the calibration-record checksum algorithm and locate the record.
Read-only static analysis."""
import sys, struct
from pathlib import Path

R = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(R / "src"), str(R / "research"), str(R / "research/vendor/aeon")]
import mst9u6_hdr_repair as m
import aeondis

orig = (R / "research/reference/original-8m.bin").read_bytes()
d0 = bytes(orig[m.MAIN_START:m.DEFLATE_START]) + m.inflate(orig)

for a0, a1, label in (
    (0x2900C0, 0x290100, "checksum fn 0x2900F4"),
    (0x2906C0, 0x290740, "cal pointer helpers"),
    (0x355185, 0x3551F0, "low-level read A"),
    (0x358F41, 0x358FA0, "low-level read B"),
):
    print(f"--- {label} ---")
    for x, b, i in aeondis.disasm(d0, a0, a1, 0x200000):
        print(f"  {x:08X}: {b.hex(' '):<14} {i['mnem']:<12} {i['ops']}")

print()
print("--- flash bytes at candidate calibration offsets ---")
for off in (0x127300, 0x12CAF8, 0x1B1E, 0x2D91, 0x1D2000):
    if off + 0x20 <= len(orig):
        print(f"  {off:#08x}: {orig[off:off+0x20].hex(' ')}")

print()
print("--- search dump for a self-consistent 0x3CA record (16-bit sum) ---")
# candidate checksums: 16-bit add of bytes, or 16-bit add of 16-bit words
rec_len, data_len = 0x3CA, 0x3C8
found_add8, found_add16 = [], []
n = len(orig)
# sliding 16-bit byte sum
S = sum(orig[0:data_len]) & 0xFFFF
for p in range(0, n - rec_len):
    stored = orig[p + 0x3C8] | (orig[p + 0x3C9] << 8)
    if (S & 0xFFFF) == stored:
        found_add8.append(p)
    if p + rec_len < n:
        S += orig[p + data_len] - orig[p]
print("  byte-sum matches:", [hex(x) for x in found_add8[:12]], "count", len(found_add8))
