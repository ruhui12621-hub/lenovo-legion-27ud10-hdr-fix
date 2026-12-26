#!/usr/bin/env python3
"""
Generic MStar / AEON R2 Declarative Firmware Patch Engine
=========================================================
For MStar dumps using this header and raw DEFLATE format:
  1. Auto-detects the `BE AD DE` compression header (`main_len`, `prefix_len`),
     raw DEFLATE stream and footer at a configured main image offset.
  2. Applies a declarative JSON patch specification supporting:
       - `asm`: AEON R2 instructions assembled & round-trip verified via `aeon_asm.py`
       - `raw_hex`: exact replacement bytes
       - `float32_le`: list of IEEE-754 float32 values (e.g. D65 white point)
       - `copy_from`: copy N bytes from another runtime address (e.g. linear LUT)
     Each entry may include `expect_hex` (precondition guard against wrong firmware).
  3. Automatically routes uncompressed edits in-place and compressed edits
     through `research/deflate_local.py` (equal-length local Huffman rewrite) so
     surrounding stream offsets and untouched Flash sectors remain identical.
  4. Recomputes dual MStar CRC32s (main LE + package BE), re-inflates the full
     patched image to verify bit-exact runtime output, and prints the minimal
     affected 4 KiB Flash sector manifest.
"""

import argparse
import hashlib
import json
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
for p in (str(HERE), str(REPO_ROOT / "research"), str(REPO_ROOT / "research" / "vendor" / "aeon")):
    if p not in sys.path:
        sys.path.insert(0, p)

import aeon_asm
import deflate_local

SECTOR_SIZE = 0x1000
FOOTER_SIZE = 6


def _make_crc_table() -> List[int]:
    table = []
    for byte in range(256):
        word = byte << 24
        for _ in range(8):
            word = ((word << 1) ^ (0x04C11DB7 if word & 0x80000000 else 0)) & 0xFFFFFFFF
        table.append(word)
    return table


CRC_TABLE = _make_crc_table()


def mstar_crc32(data: bytes) -> int:
    value = 0
    for byte in data:
        value = ((value << 8) & 0xFFFFFFFF) ^ CRC_TABLE[(value >> 24) ^ byte]
    return value


@dataclass
class MstarLayout:
    main_start: int
    main_end: int
    prefix_len: int
    deflate_start: int
    deflate_end: int
    inflated_len: int
    runtime_base: int
    main_crc_offset: Optional[int]
    package_crc_offset: Optional[int]


def detect_layout(
    image: bytes,
    main_start: int = 0x40080,
    runtime_base: int = 0x200000,
    main_crc_offset: Optional[int] = 0x10014,
    package_crc_offset: Optional[int] = 0x1D0C40,
) -> MstarLayout:
    """Auto-detect MStar `BE AD DE` compression layout from a Flash dump."""
    if not 0 <= main_start < len(image):
        raise ValueError("Main image start outside Flash")
    for offset in (main_crc_offset, package_crc_offset):
        if offset is not None and not 0 <= offset <= len(image) - 4:
            raise ValueError("CRC field outside Flash")
    search_end = min(len(image), main_start + 0x10000)
    marker = image.find(b"\xbe\xad\xde", main_start, search_end)
    if marker == -1:
        raise ValueError(f"Could not find MStar compression marker BE AD DE in [0x{main_start:X}, 0x{search_end:X})")

    main_len, prefix_len = struct.unpack_from("<II", image, marker + 3)
    main_end = main_start + main_len
    deflate_start = main_start + prefix_len
    deflate_end = main_end - FOOTER_SIZE
    if not (marker + 11 <= deflate_start < deflate_end and main_end <= len(image)):
        raise ValueError(
            f"Invalid detected bounds: main=[0x{main_start:X}, 0x{main_end:X}), deflate_start=0x{deflate_start:X}"
        )

    footer_len = struct.unpack_from("<I", image, deflate_end)[0]
    dec = zlib.decompressobj(-15)
    inflated = dec.decompress(image[deflate_start:deflate_end])
    if not (dec.eof and not dec.unused_data and not dec.unconsumed_tail):
        raise ValueError("Raw DEFLATE stream did not terminate cleanly at detected boundary")
    if len(inflated) != footer_len:
        raise ValueError(f"Inflated length 0x{len(inflated):X} != footer length 0x{footer_len:X}")

    # Auto-verify CRC offsets if present
    if main_crc_offset is not None:
        stored = struct.unpack_from("<I", image, main_crc_offset)[0]
        if stored != mstar_crc32(image[main_start:main_end]):
            raise ValueError(f"Main CRC32 at 0x{main_crc_offset:X} does not match detected main image")
    if package_crc_offset is not None:
        stored = struct.unpack_from(">I", image, package_crc_offset)[0]
        if stored != mstar_crc32(image[:package_crc_offset]):
            raise ValueError(f"Package CRC32 at 0x{package_crc_offset:X} does not match detected package prefix")

    return MstarLayout(
        main_start=main_start,
        main_end=main_end,
        prefix_len=prefix_len,
        deflate_start=deflate_start,
        deflate_end=deflate_end,
        inflated_len=footer_len,
        runtime_base=runtime_base,
        main_crc_offset=main_crc_offset,
        package_crc_offset=package_crc_offset,
    )


def inflate_runtime(image: bytes, layout: MstarLayout) -> bytes:
    dec = zlib.decompressobj(-15)
    comp = dec.decompress(image[layout.deflate_start:layout.deflate_end])
    if not (dec.eof and not dec.unused_data and not dec.unconsumed_tail):
        raise ValueError("DEFLATE stream boundary mismatch")
    if len(comp) != layout.inflated_len:
        raise ValueError(f"Inflated length mismatch: 0x{len(comp):X} != 0x{layout.inflated_len:X}")
    return image[layout.main_start:layout.deflate_start] + comp


def _number(value):
    return int(value, 0) if isinstance(value, str) else value


def layout_from_spec(image, spec):
    # Omitted fields use the 27UD-10 defaults. JSON null means no such CRC.
    return detect_layout(image, **{key: _number(spec[key]) for key in
                         ("main_start", "runtime_base", "main_crc_offset", "package_crc_offset")
                         if key in spec})


def _resolve_patch_bytes(entry: dict, orig_runtime: bytes, runtime_base: int) -> Tuple[int, bytes]:
    addr = _number(entry["address"])
    if "asm" in entry:
        insns = entry["asm"] if isinstance(entry["asm"], list) else [entry["asm"]]
        pad_to = _number(entry.get("pad_to"))
        new_bytes = aeon_asm.assemble(addr, insns, pad_to=pad_to, verify=True)
    elif "raw_hex" in entry:
        new_bytes = bytes.fromhex(entry["raw_hex"])
    elif "float32_le" in entry:
        vals = entry["float32_le"]
        new_bytes = struct.pack(f"<{len(vals)}f", *vals)
    elif "copy_from" in entry:
        src_addr = _number(entry["copy_from"])
        length = _number(entry["length"])
        src_off = src_addr - runtime_base
        if src_off < 0 or length <= 0 or src_off + length > len(orig_runtime):
            raise ValueError(f"copy_from 0x{src_addr:X} length {length} out of bounds")
        new_bytes = orig_runtime[src_off : src_off + length]
    else:
        raise ValueError(f"Patch entry at 0x{addr:X} must specify asm, raw_hex, float32_le, or copy_from")

    if "expect_hex" in entry:
        expected = bytes.fromhex(entry["expect_hex"])
        off = addr - runtime_base
        actual = orig_runtime[off : off + len(expected)]
        if actual != expected:
            raise ValueError(
                f"Precondition mismatch at 0x{addr:06X}: expected {expected.hex()}, found {actual.hex()}"
            )
    return addr, new_bytes


def _patch_deflate_local(stream: bytes, offset: int, replacement: bytes, max_context: int = 200, max_span: int = 4096) -> Optional[bytes]:
    """Try fast local DEFLATE rewrite first, then widen search window if needed."""
    res = deflate_local.patch_local(stream, offset, replacement)
    if res is not None:
        return res

    from bisect import bisect_left, bisect_right

    original = zlib.decompress(stream, -15)
    data = original[:offset] + replacement + original[offset + len(replacement):]
    blocks, tokens, output = deflate_local.parse(stream)
    if output != len(original):
        return None
    outputs = [token.output for token in tokens]
    first = bisect_right(outputs, offset) - 1
    last = bisect_left(outputs, offset + len(replacement))
    changed = {pos for pos in range(offset, offset + len(replacement)) if data[pos] != original[pos]}
    for i in range(last, len(tokens)):
        t = tokens[i]
        if t.output > offset + len(replacement) + 32768:
            break
        if t.distance and any(t.output - t.distance <= pos < t.output - t.distance + t.size for pos in changed):
            last = i + 1
    block = next((b for b in blocks if b.start <= first and last < b.end), None)
    if block is None or tokens[last].output - tokens[first].output > max_span:
        return None

    for context in range(16, max_context):
        for before in range(context + 1):
            after = context - before
            i, j = first - before, last + after
            if i < block.start or j >= block.end:
                continue
            t1, t2 = tokens[i], tokens[j]
            if t2.output - t1.output > max_span:
                continue
            count = t2.bit - t1.bit
            encoded = deflate_local.encode_exact(data, t1.output, t2.output, count, block.literals, block.distances)
            if encoded is None:
                continue
            a, b = t1.bit // 8, (t2.bit + 7) // 8
            low = t1.bit % 8
            mask = ((1 << count) - 1) << low
            old = int.from_bytes(stream[a:b], "little")
            diff = ((old & ~mask) | (encoded << low)).to_bytes(b - a, "little")
            patched = stream[:a] + diff + stream[b:]
            if zlib.decompress(patched, -15) == data:
                return patched
    return None


def apply_patch_spec(image: bytes, spec: dict) -> Tuple[bytes, MstarLayout, List[int]]:
    """Apply a declarative patch spec to `image`, returning (patched_bytes, layout, touched_sectors)."""
    layout = layout_from_spec(image, spec)

    if "base_sha256" in spec:
        got_sha = hashlib.sha256(image).hexdigest()
        if got_sha != spec["base_sha256"].lower():
            raise ValueError(f"Base image SHA-256 mismatch: got {got_sha}, expected {spec['base_sha256']}")

    orig_runtime = inflate_runtime(image, layout)
    expected_runtime = bytearray(orig_runtime)
    patched = bytearray(image)

    compressed_base = layout.runtime_base + layout.prefix_len
    comp_stream = bytes(patched[layout.deflate_start:layout.deflate_end])

    for entry in spec.get("patches", []):
        desc = str(entry.get("name", entry.get("address")))
        addr, new_bytes = _resolve_patch_bytes(entry, orig_runtime, layout.runtime_base)
        rt_off = addr - layout.runtime_base
        if rt_off < 0 or rt_off + len(new_bytes) > len(expected_runtime):
            raise ValueError(f"Patch {desc!r} at 0x{addr:X} out of runtime range")

        expected_runtime[rt_off : rt_off + len(new_bytes)] = new_bytes

        if addr + len(new_bytes) <= compressed_base:
            # Uncompressed prefix: direct in-place Flash write
            flash_off = layout.main_start + rt_off
            patched[flash_off : flash_off + len(new_bytes)] = new_bytes
            print(f"  [UNCOMP    ] {desc:32s} @ 0x{addr:06X} ({len(new_bytes):3d}B) -> Flash 0x{flash_off:06X}")
        elif addr >= compressed_base:
            # DEFLATE-compressed runtime: equal-length local Huffman rewrite
            comp_off = addr - compressed_base
            updated_stream = _patch_deflate_local(comp_stream, comp_off, new_bytes)
            if updated_stream is None:
                raise RuntimeError(
                    f"Equal-length local DEFLATE rewrite failed for {desc!r} at 0x{addr:06X} ({len(new_bytes)}B)"
                )
            if len(updated_stream) != len(comp_stream):
                raise RuntimeError("DEFLATE stream length changed")
            comp_stream = updated_stream
            print(f"  [COMPRESSED] {desc:32s} @ 0x{addr:06X} ({len(new_bytes):3d}B) -> local equal-length DEFLATE OK")
        else:
            raise ValueError(f"Patch {desc!r} crosses uncompressed/compressed boundary 0x{compressed_base:X}")

    patched[layout.deflate_start:layout.deflate_end] = comp_stream

    # Recompute dual MStar CRC32s
    if layout.main_crc_offset is not None:
        new_main_crc = mstar_crc32(bytes(patched[layout.main_start:layout.main_end]))
        struct.pack_into("<I", patched, layout.main_crc_offset, new_main_crc)
    if layout.package_crc_offset is not None:
        new_pkg_crc = mstar_crc32(bytes(patched[:layout.package_crc_offset]))
        struct.pack_into(">I", patched, layout.package_crc_offset, new_pkg_crc)

    # Full round-trip inflation verification
    patched_bytes = bytes(patched)
    if layout_from_spec(patched_bytes, spec) != layout:
        raise RuntimeError("Patch changed the image layout")
    actual_runtime = inflate_runtime(patched_bytes, layout)
    if actual_runtime != bytes(expected_runtime):
        raise RuntimeError("Re-inflated patched runtime differs from expected bytes!")

    sectors = sorted({i & ~(SECTOR_SIZE - 1) for i in range(len(image)) if image[i] != patched_bytes[i]})
    return patched_bytes, layout, sectors


def main():
    parser = argparse.ArgumentParser(description="Generic MStar / AEON R2 Declarative Firmware Patch Engine")
    parser.add_argument("--input", "-i", type=Path, required=True, help="Input SPI Flash dump")
    parser.add_argument("--spec", "-s", type=Path, help="JSON layout and edits")
    parser.add_argument("--out", "-o", type=Path, default=None, help="Output patched firmware path")
    parser.add_argument("--expect-sha", default=None, help="Optional expected SHA-256 of the built output")
    parser.add_argument("--runtime-out", type=Path, help="Export decoded AEON bytes for the decompiler")
    args = parser.parse_args()
    if not args.spec and (not args.runtime_out or args.out):
        parser.error("Use --spec for patches or --runtime-out to extract a runtime")
    outputs = [p.resolve() for p in (args.input, args.out, args.runtime_out) if p]
    if len(set(outputs)) != len(outputs):
        parser.error("Input, patched image and runtime must use different paths")

    image = args.input.read_bytes()
    spec = json.loads(args.spec.read_text(encoding="utf-8-sig")) if args.spec else {}

    print(f"[MStar-PatchEngine] Input: {args.input} ({len(image):,} bytes)")
    if spec.get("patches"):
        patched, layout, sectors = apply_patch_spec(image, spec)
    else:
        if args.out or not args.runtime_out:
            parser.error("A patch build needs at least one edit")
        patched, layout, sectors = image, layout_from_spec(image, spec), []
    out_sha = hashlib.sha256(patched).hexdigest()

    print(f"[MStar-PatchEngine] Output SHA-256: {out_sha}")
    print(f"[MStar-PatchEngine] Touched 4 KiB sectors ({len(sectors)}): {', '.join(f'0x{s:06X}' for s in sectors)}")

    if args.expect_sha:
        if out_sha != args.expect_sha.lower():
            raise SystemExit(f"FAIL: Output SHA-256 {out_sha} != expected {args.expect_sha.lower()}")
        print("[MStar-PatchEngine] [PASS] Output matches expected SHA-256 bit-for-bit!")

    if args.runtime_out:
        args.runtime_out.parent.mkdir(parents=True, exist_ok=True)
        args.runtime_out.write_bytes(inflate_runtime(patched, layout))
        print(f"Runtime {args.runtime_out} loads at 0x{layout.runtime_base:X}, "
              f"compressed code starts at 0x{layout.runtime_base + layout.prefix_len:X}")

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(patched)
        print(f"[MStar-PatchEngine] Wrote {args.out}")


if __name__ == "__main__":
    main()
