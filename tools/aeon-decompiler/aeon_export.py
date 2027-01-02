#!/usr/bin/env python3
"""
AEON R2 Zero-JDK Full-Firmware Decompiler & Exporter
====================================================
Standalone tool that decompiles AEON R2 firmware binaries (e.g. Lenovo Legion Pro
27UD-10 / MStar MST9U6) into pseudo-C with ZERO Java / ZERO JDK.

Uses:
  - Locally installed `pypcode` (SLEIGH) for AEON R2 disassembly, P-code lifting,
    and automatic function discovery (recursive descent + pointer/prologue scan).
  - Locally installed native C++ `decompile.exe` (Ghidra 12.2 decompiler engine) via its
    binary IPC protocol with exact AEON R2 mixed-endianness (`endian=little`,
    `instructionEndian=big`) and `aeon.cspec` calling convention.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from typing import Dict, List, NamedTuple, Optional, Set, Tuple

from aeon_language import AEON_DIR, RUNTIME_DIR, new_context, pypcode

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
DECOMPILE_EXE = os.path.join(RUNTIME_DIR, "decompile.exe")
IDS_JSON = os.path.join(ROOT_DIR, "runtime", "ghidra_ids.json")

with open(IDS_JSON, "r", encoding="utf-8") as _f:
    _IDS = json.load(_f)
ELEM: Dict[str, int] = {k: v[1] for k, v in _IDS["elements"].items()}
ELEM_BY_ID: Dict[int, Tuple[str, str]] = {v[1]: (k, v[0]) for k, v in _IDS["elements"].items()}
ATTR: Dict[str, int] = {k: v[1] for k, v in _IDS["attributes"].items()}

# Ghidra AddrSpaceManager space indices (0=const, 1=OTHER is hardcoded!)
SPC_CONST = 0
SPC_OTHER = 1
SPC_RAM = 2
SPC_REGISTER = 3
SPC_UNIQUE = 4

SPACE_NAME_TO_IDX = {
    "const": SPC_CONST,
    "ram": SPC_RAM,
    "register": SPC_REGISTER,
    "unique": SPC_UNIQUE,
}

# PackedFormat constants (from Ghidra marshal.hh)
HEADER_MASK = 0xC0
ELEMENT_START = 0x40
ELEMENT_END = 0x80
ATTRIBUTE = 0xC0
HEADEREXTEND_MASK = 0x20
ELEMENTID_MASK = 0x1F
RAWDATA_MASK = 0x7F
RAWDATA_MARKER = 0x80
TYPECODE_SHIFT = 4
LENGTHCODE_MASK = 0x0F

TYPECODE_BOOLEAN = 1
TYPECODE_SIGNEDINT_POSITIVE = 2
TYPECODE_SIGNEDINT_NEGATIVE = 3
TYPECODE_UNSIGNEDINT = 4
TYPECODE_ADDRESSSPACE = 5
TYPECODE_SPECIALSPACE = 6
TYPECODE_STRING = 7
SPECIAL_STACK = 0
SPECIAL_JOIN = 1


# ==================== PackedEncode / PackedDecode ====================

class PackedEncoder:
    __slots__ = ("buf",)

    def __init__(self):
        self.buf = bytearray()

    def _write_header(self, header_type: int, elem_id: int):
        if elem_id > 0x1F:
            self.buf.append(header_type | HEADEREXTEND_MASK | (elem_id >> 7))
            self.buf.append((elem_id & RAWDATA_MASK) | RAWDATA_MARKER)
        else:
            self.buf.append(header_type | elem_id)

    def _write_integer(self, type_byte: int, val: int):
        if val == 0:
            self.buf.append(type_byte)
            return
        chunks = []
        v = val
        while v > 0:
            chunks.append((v & RAWDATA_MASK) | RAWDATA_MARKER)
            v >>= 7
        chunks.reverse()
        self.buf.append(type_byte | len(chunks))
        self.buf.extend(chunks)

    def open_element(self, elem_id: int):
        self._write_header(ELEMENT_START, elem_id)

    def close_element(self, elem_id: int):
        self._write_header(ELEMENT_END, elem_id)

    def write_bool(self, attr_id: int, val: bool):
        self._write_header(ATTRIBUTE, attr_id)
        self.buf.append((TYPECODE_BOOLEAN << TYPECODE_SHIFT) | (1 if val else 0))

    def write_signed(self, attr_id: int, val: int):
        self._write_header(ATTRIBUTE, attr_id)
        if val < 0:
            self._write_integer(TYPECODE_SIGNEDINT_NEGATIVE << TYPECODE_SHIFT, -val)
        else:
            self._write_integer(TYPECODE_SIGNEDINT_POSITIVE << TYPECODE_SHIFT, val)

    def write_unsigned(self, attr_id: int, val: int):
        self._write_header(ATTRIBUTE, attr_id)
        self._write_integer(TYPECODE_UNSIGNEDINT << TYPECODE_SHIFT, val & 0xFFFFFFFFFFFFFFFF)

    def write_string(self, attr_id: int, val: str):
        raw = val.encode("utf-8")
        self._write_header(ATTRIBUTE, attr_id)
        self._write_integer(TYPECODE_STRING << TYPECODE_SHIFT, len(raw))
        self.buf.extend(raw)

    def write_space(self, attr_id: int, space_idx: int):
        self._write_header(ATTRIBUTE, attr_id)
        self._write_integer(TYPECODE_ADDRESSSPACE << TYPECODE_SHIFT, space_idx)

    def write_special_space(self, attr_id: int, kind: int):
        self._write_header(ATTRIBUTE, attr_id)
        self.buf.append((TYPECODE_SPECIALSPACE << TYPECODE_SHIFT) | kind)

    def write_opcode(self, attr_id: int, opcode: int):
        self._write_header(ATTRIBUTE, attr_id)
        self._write_integer(TYPECODE_SIGNEDINT_POSITIVE << TYPECODE_SHIFT, opcode)

    def write_addr(self, space_idx: int, offset: int, size: Optional[int] = None):
        self.open_element(ELEM["ELEM_ADDR"])
        self.write_space(ATTR["ATTRIB_SPACE"], space_idx)
        self.write_unsigned(ATTR["ATTRIB_OFFSET"], offset)
        if size is not None:
            self.write_signed(ATTR["ATTRIB_SIZE"], size)
        self.close_element(ELEM["ELEM_ADDR"])

    def get_bytes(self) -> bytes:
        return bytes(self.buf)


# Only explicitly specified scalar, register-only signatures. The AEON general
# registers form a low-word-first sequence, including unaligned register pairs.
_TYPES = {
    "int": ("int", 4), "uint": ("uint", 4), "float": ("float", 4),
    "double": ("float", 8), "longlong": ("int", 8), "ulonglong": ("uint", 8),
    "void*": ("ptr", 4),
}


class Prototype(NamedTuple):
    result: str
    params: Tuple[str, ...]


def parse_prototypes(raw, functions, base, length):
    """Reject unsupported storage rather than silently truncating a signature."""
    if not isinstance(raw, dict):
        raise ValueError("prototypes must be an address map")
    parsed = {}
    for key, desc in raw.items():
        addr = int(key, 0)
        if addr in parsed or addr not in functions or not base <= addr < base + length:
            raise ValueError(f"Duplicate, unnamed or out-of-image prototype at {key}")
        if not isinstance(desc, dict) or set(desc) != {"return", "params"}:
            raise ValueError(f"Expected return and params at {key}")
        result, params = desc["return"], desc["params"]
        if (not isinstance(params, list) or not isinstance(result, str)
                or (result != "void" and result not in _TYPES)
                or any(not isinstance(t, str) or t not in _TYPES for t in params)):
            raise ValueError(f"Invalid prototype types at {key}")
        if sum(_TYPES[t][1] for t in params) > 24:
            raise ValueError(f"Prototype at {key} exceeds r3-r8")
        parsed[addr] = Prototype(result, tuple(params))
    return parsed


def _encode_type(enc, name):
    if name == "void":
        enc.open_element(ELEM["ELEM_VOID"])
        enc.close_element(ELEM["ELEM_VOID"])
        return
    meta, size = _TYPES[name]
    enc.open_element(ELEM["ELEM_TYPE"])
    enc.write_string(ATTR["ATTRIB_NAME"], "" if meta == "ptr" else name)
    enc.write_signed(ATTR["ATTRIB_SIZE"], size)
    enc.write_string(ATTR["ATTRIB_METATYPE"], meta)
    if meta == "ptr":
        _encode_type(enc, "void")
    enc.close_element(ELEM["ELEM_TYPE"])


def _encode_storage(enc, registers, name, reg):
    if name == "void":
        enc.open_element(ELEM["ELEM_ADDR"])
        enc.close_element(ELEM["ELEM_ADDR"])
    elif _TYPES[name][1] == 4:
        enc.write_addr(SPC_REGISTER, *registers[f"r{reg}"])
    else:
        # JoinSpace consumes the most significant piece first.
        enc.open_element(ELEM["ELEM_ADDR"])
        enc.write_special_space(ATTR["ATTRIB_SPACE"], SPECIAL_JOIN)
        enc.write_string(ATTR["ATTRIB_PIECE"], f"r{reg + 1}")
        enc.write_string(ATTR["ATTRIB_PIECE"] + 1, f"r{reg}")
        enc.close_element(ELEM["ELEM_ADDR"])


def _encode_prototype(enc, registers, addr, proto):
    # The one-byte map claims only the entry, not a guessed function extent.
    # Ghidra Funcdata stores inputs as category-zero local symbols. Their
    # usepoint is the byte before entry, even for variable-length instructions.
    enc.write_signed(ATTR["ATTRIB_SIZE"], 1)
    enc.write_addr(SPC_RAM, addr)
    enc.open_element(ELEM["ELEM_LOCALDB"])
    enc.write_bool(ATTR["ATTRIB_LOCK"], False)
    enc.write_special_space(ATTR["ATTRIB_MAIN"], SPECIAL_STACK)
    enc.open_element(ELEM["ELEM_SCOPE"])
    enc.open_element(ELEM["ELEM_PARENT"])
    enc.write_unsigned(ATTR["ATTRIB_ID"], 0)
    enc.close_element(ELEM["ELEM_PARENT"])
    enc.open_element(ELEM["ELEM_RANGELIST"])
    enc.close_element(ELEM["ELEM_RANGELIST"])
    enc.open_element(ELEM["ELEM_SYMBOLLIST"])
    reg = 3
    for i, name in enumerate(proto.params):
        enc.open_element(ELEM["ELEM_MAPSYM"])
        enc.open_element(ELEM["ELEM_SYMBOL"])
        enc.write_string(ATTR["ATTRIB_NAME"], f"param_{i + 1}")
        enc.write_bool(ATTR["ATTRIB_TYPELOCK"], True)
        enc.write_signed(ATTR["ATTRIB_CAT"], 0)
        enc.write_unsigned(ATTR["ATTRIB_INDEX"], i)
        _encode_type(enc, name)
        enc.close_element(ELEM["ELEM_SYMBOL"])
        _encode_storage(enc, registers, name, reg)
        reg += _TYPES[name][1] // 4
        enc.open_element(ELEM["ELEM_RANGELIST"])
        enc.open_element(ELEM["ELEM_RANGE"])
        enc.write_space(ATTR["ATTRIB_SPACE"], SPC_RAM)
        enc.write_unsigned(ATTR["ATTRIB_FIRST"], (addr - 1) & 0xffffffff)
        enc.write_unsigned(ATTR["ATTRIB_LAST"], (addr - 1) & 0xffffffff)
        enc.close_element(ELEM["ELEM_RANGE"])
        enc.close_element(ELEM["ELEM_RANGELIST"])
        enc.close_element(ELEM["ELEM_MAPSYM"])
    enc.close_element(ELEM["ELEM_SYMBOLLIST"])
    enc.close_element(ELEM["ELEM_SCOPE"])
    enc.close_element(ELEM["ELEM_LOCALDB"])
    enc.open_element(ELEM["ELEM_PROTOTYPE"])
    enc.write_string(ATTR["ATTRIB_MODEL"], "default")
    enc.write_bool(ATTR["ATTRIB_CUSTOM"], True)
    enc.write_bool(ATTR["ATTRIB_VOIDLOCK"], not proto.params)
    enc.open_element(ELEM["ELEM_RETURNSYM"])
    enc.write_bool(ATTR["ATTRIB_TYPELOCK"], True)
    _encode_storage(enc, registers, proto.result, 3)
    _encode_type(enc, proto.result)
    enc.close_element(ELEM["ELEM_RETURNSYM"])
    enc.close_element(ELEM["ELEM_PROTOTYPE"])


class PackedNode:
    __slots__ = ("elem_id", "attrs", "children")

    def __init__(self, elem_id: int):
        self.elem_id = elem_id
        self.attrs = {}
        self.children = []


def decode_packed_tree(data: bytes) -> PackedNode:
    pos = 0
    n = len(data)

    def read_id(b1: int) -> int:
        nonlocal pos
        eid = b1 & ELEMENTID_MASK
        if b1 & HEADEREXTEND_MASK:
            eid = (eid << 7) | (data[pos] & RAWDATA_MASK)
            pos += 1
        return eid

    def read_int(length: int) -> int:
        nonlocal pos
        res = 0
        for _ in range(length):
            res = (res << 7) | (data[pos] & RAWDATA_MASK)
            pos += 1
        return res

    def parse_elem() -> PackedNode:
        nonlocal pos
        b1 = data[pos]
        pos += 1
        if (b1 & HEADER_MASK) != ELEMENT_START:
            raise ValueError(f"Expected ELEMENT_START, got 0x{b1:02x} at {pos - 1}")
        eid = read_id(b1)
        node = PackedNode(eid)
        while pos < n and (data[pos] & HEADER_MASK) == ATTRIBUTE:
            ab1 = data[pos]
            pos += 1
            aid = read_id(ab1)
            tb = data[pos]
            pos += 1
            tc = tb >> TYPECODE_SHIFT
            lc = tb & LENGTHCODE_MASK
            if tc == TYPECODE_BOOLEAN:
                val = bool(lc)
            elif tc == TYPECODE_SIGNEDINT_POSITIVE:
                val = read_int(lc)
            elif tc == TYPECODE_SIGNEDINT_NEGATIVE:
                val = -read_int(lc)
            elif tc == TYPECODE_UNSIGNEDINT:
                val = read_int(lc)
            elif tc == TYPECODE_ADDRESSSPACE:
                val = ("space", read_int(lc))
            elif tc == TYPECODE_SPECIALSPACE:
                val = ("specialspace", lc)
            elif tc == TYPECODE_STRING:
                slen = read_int(lc)
                val = data[pos:pos + slen].decode("utf-8", errors="replace")
                pos += slen
            else:
                raise ValueError(f"Unknown typecode {tc}")
            node.attrs[aid] = val
        while pos < n and (data[pos] & HEADER_MASK) == ELEMENT_START:
            node.children.append(parse_elem())
        eb1 = data[pos]
        pos += 1
        if (eb1 & HEADER_MASK) != ELEMENT_END:
            raise ValueError(f"Expected ELEMENT_END, got 0x{eb1:02x}")
        close_id = read_id(eb1)
        if close_id != eid:
            raise ValueError(f"Mismatched close {close_id} != {eid}")
        return node

    return parse_elem()


def render_clang_document(root: PackedNode) -> str:
    E_CLANG = ELEM["ELEM_CLANG_DOCUMENT"]
    E_FUNC = ELEM["ELEM_FUNCTION"]
    E_BREAK = ELEM["ELEM_BREAK"]
    A_CONTENT = ATTR["ATTRIB_CONTENT"]
    A_INDENT = ATTR["ATTRIB_INDENT"]
    A_NAME = ATTR["ATTRIB_NAME"]

    clang_node = None
    if root.elem_id == E_CLANG:
        clang_node = root
    else:
        for ch in root.children:
            if ch.elem_id == E_CLANG:
                clang_node = ch
                break
            if ch.elem_id == E_FUNC and A_NAME not in ch.attrs:
                clang_node = ch
    if clang_node is None:
        return ""

    out: List[str] = []

    def walk(node: PackedNode):
        if node.elem_id == E_BREAK:
            indent = node.attrs.get(A_INDENT, 0)
            out.append("\n" + (" " * indent))
            return
        if A_CONTENT in node.attrs:
            out.append(str(node.attrs[A_CONTENT]))
        for ch in node.children:
            walk(ch)

    walk(clang_node)
    return "".join(out).lstrip("\n")


# ==================== Zero-JDK Function Discovery ====================

def _looks_like_prologue(ctx: pypcode.Context, fw: bytes, base_addr: int, addr: int) -> bool:
    """Strict AEON R2 function prologue check (filters out data-table false positives)."""
    off = addr - base_addr
    if off < 0 or off + 24 > len(fw):
        return False
    try:
        dis = ctx.disassemble(fw[off:off + 24], addr, max_instructions=4)
    except Exception:
        return False
    if len(dis.instructions) < 2:
        return False
    i0 = dis.instructions[0]
    m0 = i0.mnem
    frame = re.fullmatch(r"r1, (?:r1, )?-(0x[0-9a-fA-F]+|[0-9]+)", i0.body)
    if m0.endswith(".addi") and frame and int(frame[1], 0) % 4 == 0:
        return any(i.mnem.endswith((".sw", ".sh", ".sb")) and "(r1)" in i.body
                   for i in dis.instructions[1:])
    return m0.endswith(".sw") and re.search(r"\(r1\),\s*r9$", i0.body) is not None


def _key(v):
    return v.space.name, v.offset, v.size


def _affine(ins, read):
    """Evaluate k*x + n, with x the index, loaded entry, or absent (k=0)."""
    op = pypcode.OpCode
    code, args = ins.opcode, ins.inputs
    if code == op.COPY:
        return read(args[0])
    if code not in (op.INT_ADD, op.INT_LEFT, op.INT_OR):
        return None
    a, b = map(read, args)
    if a is None or b is None:
        return None
    if code == op.INT_ADD:
        k, n = a[0] + b[0], a[1] + b[1]
    elif code == op.INT_LEFT and b[0] == 0 and b[1] < 32:
        k, n = a[0] << b[1], a[1] << b[1]
    elif code == op.INT_OR and a[0] == b[0] == 0:
        k, n = 0, a[1] | b[1]
    else:
        return None
    return k, n & 0xffffffff


def _switch_cases(ctx, fw, base, guard, fallthrough, prev, state):
    """Follow only the edge bounded by an unsigned comparison of this index."""
    op = pypcode.OpCode
    cond = guard[-1].inputs[1]
    inverted = len(guard) == 3 and guard[1].opcode == op.BOOL_NEGATE
    if inverted:
        cond = guard[1].inputs[0]
    if cond.space.name == "register":
        # sf... ; bf/bnf. Never reuse a stale flag across instructions or blocks.
        if len(prev) != 2:
            return None
        compare = prev[1]
    elif len(guard) == 3 and not inverted:
        compare = guard[1]
    else:
        return None
    if compare.output is None or _key(compare.output) != _key(cond):
        return None
    if compare.opcode == op.INT_LESSEQUAL:       # index <= limit
        index, limit = compare.inputs
    elif compare.opcode == op.INT_LESS:          # limit < index
        limit, index = compare.inputs
    else:
        return None
    if index.space.name != "register" or limit.space.name != "const":
        return None
    taken = (compare.opcode == op.INT_LESSEQUAL) != inverted
    start = guard[-1].inputs[0].offset if taken else fallthrough
    count = limit.offset + 1
    pos = start - base
    if not 2 <= count <= len(fw) or not 0 <= pos < len(fw):
        return None
    try:
        block = ctx.translate(fw[pos:pos + 48], start, max_instructions=12,
                              flags=pypcode.TranslateFlags.BB_TERMINATING).ops
    except Exception:
        return None
    if not block or block[-1].opcode not in (op.BRANCHIND, op.CALLIND):
        return None

    regs = {_key(index): (1, 0)}
    # A compiler can copy the index and pre-scale another copy before the guard.
    source, factor = state.get(_key(index), (None, None))
    if source not in (None, 0, 1, _STACK) and factor == 1:
        regs.update((key, (scale, 0)) for key, (tag, scale) in state.items() if tag is source)
    temps = {}

    def read(v):
        if v.space.name == "const":
            return 0, v.offset
        return (temps if v.space.name == "unique" else regs).get(_key(v))

    width = 0
    signed = False
    for ins in block[:-1]:
        code, args, out = ins.opcode, ins.inputs, ins.output
        if code == op.IMARK:
            pc = args[0].offset
            temps.clear()
            continue
        if out is None:
            return None
        # Ordinary adds/subtracts also set CY and OV. A read of a flag later
        # still fails the affine proof, so carry-dependent indices stay unknown.
        if out.space.name == "register" and out.size == 1 and out.getRegisterName() in ("CY", "OV"):
            continue
        if code == op.LOAD:
            stride, table = read(args[1]) or (0, 0)
            if width or stride != out.size or stride not in (1, 2, 4):
                return None
            width = stride
            off = table - base
            if not 0 <= off <= len(fw) - width * count:
                return None
            # Change variables from index to entry. Do not mix the two.
            regs = {key: val for key, val in regs.items() if not val[0]}
            temps.clear()
            value = (1, 0)
        elif code in (op.INT_SEXT, op.INT_ZEXT):
            if args[0].size != width or read(args[0]) != (1, 0) or out.size != 4:
                return None
            signed = code == op.INT_SEXT
            value = (1, 0)
        else:
            value = _affine(ins, read)
            if value is None or out.size != 4:
                return None
        dest = temps if out.space.name == "unique" else regs
        dest[_key(out)] = value
    jump = block[-1]
    scale, origin = read(jump.inputs[0]) or (0, 0)
    if not width or not scale:
        return None
    fmt = {1: "B", 2: "H", 4: "I"}[width]
    entries = struct.unpack_from(f"<{count}{fmt.lower() if signed else fmt}", fw, off)
    targets = tuple((origin + scale * v) & 0xffffffff for v in entries)
    if all(base <= t < base + len(fw) - 1 and not table <= t < table + width * count
           for t in targets):
        return pc, targets, jump.opcode == op.CALLIND
    return None


_STACK = object()


def _calling_convention(ctx):
    """Only carry non-argument, non-link registers declared preserved by the ABI."""
    spec = ET.parse(os.path.join(AEON_DIR, "aeon.cspec"))
    args = {x.get("name") for x in spec.findall(".//prototype/input//register")}
    saved = {_key(ctx.registers[x.get("name")]) for x in spec.findall(".//unaffected/register")
             if x.get("name") not in args | {"r9"}}
    return saved, {_key(ctx.registers[name]): name for name in args}


class _Address(NamedTuple):
    """Argument or image base followed by word loads and a pending displacement."""
    root: int | str
    loads: tuple = ()
    offset: int = 0
    stride: int = 0

    def load(self):
        return _Address(self.root, self.loads + ((self.offset, self.stride),))

    def bind(self, argument):
        """Substitute a caller's argument into the first address calculation."""
        (off, stride), *rest = (*self.loads, (self.offset, self.stride))
        if stride and argument.stride:
            return None
        step = ((argument.offset + off) & 0xffffffff, argument.stride or stride)
        steps = (*argument.loads, step, *rest)
        return _Address(argument.root, steps[:-1], *steps[-1])

    def expression(self):
        text = self.root if isinstance(self.root, str) else f"0x{self.root:08X}"
        index = 0
        for i, (off, stride) in enumerate((*self.loads, (self.offset, self.stride))):
            if off:
                text += f" + {off:#x}" if off < 2**31 else f" - {2**32 - off:#x}"
            if stride:
                text += f" + i{index}*{stride:#x}"
                index += 1
            if i < len(self.loads):
                text = f"load32({text})"
        return text


def _indirect_sources(paths, arguments, fw, base, slots, indirect, discovered, indexed):
    """Substitute arguments through short wrappers. Never guess array bounds."""
    sources = {}
    for pc, origins in paths.items():
        records = set()
        work = [(entry, path, 0) for entry, path in origins]
        seen = set()
        while work:
            entry, path, depth = work.pop()
            if (entry, path) in seen:
                continue
            seen.add((entry, path))
            if isinstance(path.root, str):
                records.add((entry, path.expression()))
                if depth < 4:
                    for caller, arg in arguments.get((entry, path.root), ()):
                        bound = path.bind(arg)
                        if bound:
                            work.append((caller, bound, depth + 1))
                continue
            # Direct argument values need branch-sensitive registration replay.
            # Binding every caller here would mix mutually exclusive selectors.
            if not path.loads:
                continue
            records.add((None, path.expression()))
            if path in indexed:
                indirect[pc].update(indexed[path])
            value = path.root
            for i, (off, stride) in enumerate(path.loads):
                if stride:
                    break
                addr = (value + off) & 0xffffffff
                if i == len(path.loads) - 1 and not path.offset and not path.stride:
                    slots.setdefault(pc, set()).add(addr)
                if not base <= addr <= base + len(fw) - 4:
                    break
                value = struct.unpack_from("<I", fw, addr - base)[0]
            else:
                target = (value + path.offset) & 0xffffffff
                if not path.stride and target in discovered:
                    indirect[pc].add(target)
        sources[f"0x{pc:08X}"] = sorted(
            f"0x{entry:08X}: {expr}" if entry is not None else expr for entry, expr in records)
    return sources


def _address(value):
    if value:
        tag, n = value
        if tag == 0:
            return _Address(n)
        if tag == 1:
            return _Address(n).load()
        if isinstance(tag, _Address) and n == 1:
            return tag
    return None


def _sum(a, b):
    if not a or not b:
        return None
    if a[0] in (0, _STACK) and b[0] == 0:
        return a[0], (a[1] + b[1]) & 0xffffffff
    addr = _address(a)
    if addr is None:
        return None
    if b[0] == 0:
        return addr._replace(offset=(addr.offset + b[1]) & 0xffffffff), 1
    # A scaled unknown describes layout, never the number of valid rows.
    if b[0] not in (1, _STACK) and 1 < b[1] < 0x10000 and not addr.stride:
        return addr._replace(stride=b[1]), 1
    return None


def _track_values(ops, regs, pc, base, end, refs=None, indirect=None, slots=None, saved=(),
                  paths=None, entry=None):
    """Track one path up to a call. Values are (0, constant), (1, slot)
    or (identity, scale) for copies of an otherwise unknown register.
    """
    op = pypcode.OpCode
    temps = {}

    def read(v):
        if v.space.name == "const":
            return 0, v.offset
        return (temps if v.space.name == "unique" else regs).get(_key(v))

    def constant(v):
        val = read(v)
        return val if val and val[0] == 0 else None

    for ins in ops[1:]:
        code, out = ins.opcode, ins.output
        if code == op.CBRANCH and ins.inputs[0].space.name == "const":
            # Intra-instruction P-code (e.g. cmov) has mutually exclusive
            # assignments. Sequentially applying both would invent a constant.
            for arm in ops[1:]:
                if arm.output and arm.output.space.name == "register":
                    regs.pop(_key(arm.output), None)
            return
        if code == op.STORE:
            addr, val = map(read, ins.inputs[1:])
            size = ins.inputs[2].size
            if addr and addr[0] is _STACK:
                # Stack-relative spill, with byte/halfword writes killing old values.
                for n in range(-3, size):
                    regs.pop((_STACK, (addr[1] + n) & 0xffffffff), None)
                if val and size == 4:
                    regs[addr] = val
            elif size == 4:
                return addr, val
            continue
        if code == op.CALLIND and indirect is not None:
            targets = indirect.setdefault(pc, set())
            val = read(ins.inputs[0])
            if val:
                k, addr = val
                if k == 1:
                    slots.setdefault(pc, set()).add(addr)
                elif k == 0 and base <= addr < end - 1:
                    targets.add(addr)
                elif paths is not None and isinstance(k, _Address) and addr == 1:
                    paths.setdefault(pc, set()).add((entry, k))
        if code in (op.CALL, op.CALLIND):
            for key in list(regs):
                if key not in saved:
                    del regs[key]
            return
        if out is None:
            continue
        dest = temps if out.space.name == "unique" else regs
        value = None
        if out.size == 4:
            if code == op.LOAD:
                addr = read(ins.inputs[1])
                if addr and addr[0] is _STACK:
                    value = regs.get(addr)
                    if value is None and addr[1] < 2**31 and paths is not None:
                        value = _Address("r1", offset=addr[1]).load(), 1
                elif addr and not addr[0]:
                    value = (1, addr[1])
                elif (path := _address(addr)) is not None:
                    value = path.load(), 1
            elif code == op.INT_ADD:
                a, b = map(read, ins.inputs)
                value = _sum(a, b) or _sum(b, a)
            elif code == op.INT_MULT:
                a, b = map(constant, ins.inputs)
                if a and b:
                    value = 0, (a[1] * b[1]) & 0xffffffff
                elif a or b:
                    value = (object(), (a or b)[1]) if (a or b)[1] else (0, 0)
            elif code in (op.COPY, op.INT_LEFT) and ins.inputs[0].space.name == "register":
                src = _key(ins.inputs[0])
                if src not in regs:
                    regs[src] = (object(), 1)
                tag, n = regs[src]
                if code == op.COPY:
                    value = tag, n
                else:
                    shift = constant(ins.inputs[1])
                    if tag not in (1, _STACK) and shift and shift[1] < 32:
                        value = tag, (n << shift[1]) & 0xffffffff
            else:
                value = _affine(ins, constant)
        if value is None:
            dest.pop(_key(out), None)
        else:
            dest[_key(out)] = value
            # movhi alone often coincides with an unrelated segment entry.
            if (refs is not None and dest is regs and not value[0]
                    and base <= value[1] < end and code != op.INT_LEFT
                    and ops[-1].opcode not in (op.CALL, op.CALLIND)):
                refs.setdefault(value[1], {})[pc] = (pc + ops[0].inputs[0].size, regs.copy())


def _stackless_entry(ctx, fw, base, addr):
    """Check the fallthrough path of possible stackless callbacks."""
    try:
        ops = ctx.translate(fw[addr-base:addr-base+128], addr, max_instructions=32).ops
    except Exception:
        return False
    sp = _key(ctx.registers["r1"])
    op = pypcode.OpCode
    if len(ops) > 1 and ops[1].opcode == op.BRANCH:
        dest = ops[1].inputs[0]
        return (dest.space.name == "ram" and dest.offset != addr
                and _looks_like_prologue(ctx, fw, base, dest.offset))
    for ins in ops:
        if ins.opcode == op.IMARK:
            mark = ins.inputs[0]
            fallthrough = mark.offset + mark.size
        if (ins.opcode == op.BRANCH and ins.inputs[0].space.name == "ram"
                and ins.inputs[0].offset == fallthrough):
            continue  # End of one arm of an instruction such as cmov.
        if ins.opcode == op.RETURN:
            return True
        if (ins.opcode in (op.CALL, op.CALLIND, op.BRANCH, op.BRANCHIND, op.CALLOTHER)
                or (ins.output and _key(ins.output) == sp)):
            break
    return False


def _taken(ops, regs):
    """Evaluate a local branch when both operands are known, otherwise fork."""
    if len(ops) != 3 or not ops[1].output or _key(ops[1].output) != _key(ops[-1].inputs[1]):
        return None
    op = pypcode.OpCode
    test = ops[1]
    if test.opcode not in (op.INT_EQUAL, op.INT_NOTEQUAL, op.INT_LESS, op.INT_LESSEQUAL):
        return None
    values = [(0, v.offset) if v.space.name == "const" else regs.get(_key(v)) for v in test.inputs]
    if any(not val or val[0] != 0 for val in values):
        return None
    a, b = (val[1] for val in values)
    return {op.INT_EQUAL: a == b, op.INT_NOTEQUAL: a != b,
            op.INT_LESS: a < b, op.INT_LESSEQUAL: a <= b}[test.opcode]


def _callback_stores(ctx, fw, base, visited, discovered, refs, tables, interior, indirect):
    """Follow address-taking paths into short registration wrappers.

    Stop at returns, unknown transfers or a lost pointer. A match is only
    a possible writer: different branches or later writes can change a slot.
    """
    op = pypcode.OpCode
    stores, indexed = {}, {}
    saved, _ = _calling_convention(ctx)
    zero = _key(ctx.registers["r0"])
    for target in refs:
        if target not in discovered and (interior[target-base] or not _stackless_entry(ctx, fw, base, target)):
            continue
        for start, state in refs[target].values():
            queue = [(start, state.copy())]
            seen = set()
            while queue:
                pc, regs = queue.pop()
                while (pc in visited and pc not in seen and len(seen) < 96
                       and (0, target) in regs.values()):
                    seen.add(pc)
                    regs[zero] = (0, 0)
                    ops = ctx.translate(fw[pc-base:pc-base+16], pc, max_instructions=1).ops
                    last = ops[-1]
                    if last.opcode in (op.CALL, op.BRANCH, op.CBRANCH):
                        dest = last.inputs[0]
                        if last.opcode == op.CALL:
                            # Continue after a helper only with ABI-preserved registers.
                            preserved = {k: v for k, v in regs.items() if k in saved}
                            if (0, target) in preserved.values():
                                queue.append((pc + ops[0].inputs[0].size, preserved))
                            regs.pop(_key(ctx.registers["r9"]), None)
                        taken = _taken(ops, regs) if last.opcode == op.CBRANCH else True
                        if taken is not False and dest.space.name == "ram":
                            queue.append((dest.offset, regs.copy()))
                        if taken:
                            break
                    elif last.opcode == op.BRANCHIND:
                        # Use the concrete selected row only, never all switch arms.
                        ptr = regs.get(_key(last.inputs[0]))
                        if ptr and ptr[0] == 1 and base <= ptr[1] <= base + len(fw) - 4:
                            dest = struct.unpack_from("<I", fw, ptr[1] - base)[0]
                            if dest in tables.get(pc, ()):
                                queue.append((dest, regs))
                        break
                    elif last.opcode == op.CALLIND:
                        # Some registration functions immediately invoke the argument.
                        inferred = {}
                        _track_values(ops, regs, pc, base, base + len(fw), indirect=inferred, slots={})
                        if target in inferred.get(pc, ()):
                            indirect.setdefault(pc, set()).add(target)
                        break
                    elif last.opcode == op.RETURN:
                        break
                    store = _track_values(ops, regs, pc, base, base + len(fw))
                    if store:
                        addr, value = store
                        if value == (0, target) and addr:
                            if not addr[0]:
                                stores.setdefault(addr[1], {}).setdefault(target, set()).add(pc)
                            elif (path := _address(addr)) and path.stride and isinstance(path.root, int):
                                indexed.setdefault(path.load(), {}).setdefault(target, set()).add(pc)
                    pc += ops[0].inputs[0].size
    return stores, indexed


def load_observations(rows, fw, base):
    """Collect site/target pairs from matching, completed emulator runs."""
    digest = hashlib.sha256(fw).hexdigest()
    observed = {}
    completed = 0
    if not isinstance(rows, list):
        raise ValueError("Expected a JSON list of emulator runs")
    for row in rows:
        runs = (row["base"], row["candidate"]) if "candidate" in row else (row,)
        for run in runs:
            if run.get("runtime_sha256") != digest or run.get("runtime_base") != base:
                continue
            if run["error"] is not None:
                continue
            completed += 1
            for source, target in run["observed_calls"]:
                pc, addr = int(source, 0), int(target, 0)
                if not all(base <= a < base + len(fw) - 1 for a in (pc, addr)):
                    raise ValueError(f"Observed call outside runtime: {pc:#x} -> {addr:#x}")
                observed.setdefault(pc, set()).add(addr)
    if not completed:
        raise ValueError("No completed indirect-call traces for this runtime and load address")
    ctx = new_context()
    for pc in observed:
        try:
            ops = ctx.translate(fw[pc-base:pc-base+16], pc, max_instructions=1).ops
        except Exception as exc:
            raise ValueError(f"Cannot decode observed site {pc:#x}") from exc
        if not ops or ops[-1].opcode != pypcode.OpCode.CALLIND:
            raise ValueError(f"Observed site {pc:#x} is not an indirect call")
    return observed


def discover_all_functions(
    fw: bytes,
    base_addr: int,
    seed_functions: Dict[int, str],
    enable_deep_scan: bool = True,
    direct_calls: Optional[Dict[int, Set[int]]] = None,
    jump_tables: Optional[Dict[int, Tuple[int, ...]]] = None,
    conflicts: Optional[Dict[int, int]] = None,
    flow: Optional[dict] = None,
) -> Dict[int, str]:
    """
    Zero-JDK AEON R2 function discovery:
      1. Recursive descent from reset then seeds, including bounded switches.
      2. Constructed addresses and 4-byte LE pointers to valid prologues.
      3. Post-return gap scan (valid prologues right after `jr r9` returns).
    """
    ctx = new_context()
    saved, args = _calling_convention(ctx)
    zero = _key(ctx.registers["r0"])
    sp = _key(ctx.registers["r1"])
    paths, arguments = {}, {}
    if jump_tables is None:
        jump_tables = {}
    fw_end = base_addr + len(fw)
    discovered: Dict[int, str] = {}

    # AEON R2 reset vector and optional, regularly spaced exception stubs.
    vector_stride = 0x100
    if base_addr + vector_stride < fw_end:
        discovered[base_addr + vector_stride] = "App_ResetEntry"

    visited_code: Set[int] = set()
    # Interior bytes store the distance back to their instruction start.
    interior = bytearray(len(fw))
    overlaps = {}
    refs, pointers, indirect, slots = {}, {}, {}, {}
    return_ends: List[int] = []

    def run_recursive_descent(initial_worklist: List[int]):
        worklist = list(initial_worklist)
        explored_funcs: Set[int] = set()
        while worklist:
            start = worklist.pop()
            if start in explored_funcs:
                continue
            explored_funcs.add(start)
            inputs = {key: (_Address(name), 1) for key, name in args.items()}
            inputs[sp] = (_STACK, 0)
            bb_queue = [(start, inputs)]
            local_seen: Set[int] = set()
            while bb_queue:
                pc, regs = bb_queue.pop()
                prev = ()
                while pc not in local_seen and base_addr <= pc < fw_end:
                    local_seen.add(pc)
                    off = pc - base_addr
                    if interior[off]:
                        break
                    chunk = fw[off:off + 16]
                    if len(chunk) < 2:
                        break
                    try:
                        tx = ctx.translate(chunk, pc, max_instructions=1)
                    except Exception:
                        break
                    ops = tx.ops
                    inst_len = sum(
                        op.inputs[0].size for op in ops if op.opcode == pypcode.OpCode.IMARK
                    )
                    if inst_len == 0 or pc + inst_len > fw_end:
                        break
                    if pc not in visited_code:
                        for other in range(pc + 1, pc + inst_len):
                            if other in visited_code:
                                overlaps[pc] = other
                                break
                        if pc in overlaps:
                            break
                        visited_code.add(pc)
                        for i in range(1, inst_len):
                            interior[off + i] = i
                    regs[zero] = (0, 0)
                    if ops[-1].opcode == pypcode.OpCode.CALL:
                        callee = ops[-1].inputs[0].offset
                        for key, name in args.items():
                            arg = _address(regs.get(key))
                            if arg is not None:
                                arguments.setdefault((callee, name), set()).add((start, arg))
                    _track_values(ops, regs, pc, base_addr, fw_end, refs, indirect, slots, saved, paths, start)
                    term = False
                    for op in ops:
                        if op.opcode == pypcode.OpCode.CALL:
                            tgt = op.inputs[0]
                            if tgt.space.name == "ram" and base_addr <= tgt.offset < fw_end:
                                if direct_calls is not None:
                                    direct_calls.setdefault(tgt.offset, set()).add(pc)
                                if tgt.offset not in discovered:
                                    discovered[tgt.offset] = f"FUN_{tgt.offset:08x}"
                                    worklist.append(tgt.offset)
                        elif op.opcode == pypcode.OpCode.BRANCH:
                            tgt = op.inputs[0]
                            if tgt.space.name == "ram" and base_addr <= tgt.offset < fw_end:
                                if abs(tgt.offset - start) > 0x2000:
                                    if tgt.offset not in discovered:
                                        discovered[tgt.offset] = f"FUN_{tgt.offset:08x}"
                                        worklist.append(tgt.offset)
                                else:
                                    bb_queue.append((tgt.offset, regs.copy()))
                            term = True
                        elif op.opcode == pypcode.OpCode.CBRANCH:
                            tgt = op.inputs[0]
                            if tgt.space.name == "ram" and base_addr <= tgt.offset < fw_end:
                                bb_queue.append((tgt.offset, regs.copy()))
                                switch = _switch_cases(ctx, fw, base_addr, ops, pc + inst_len, prev, regs)
                                if switch:
                                    jump, cases, is_call = switch
                                    if is_call:
                                        indirect.setdefault(jump, set()).update(cases)
                                    else:
                                        jump_tables[jump] = cases
                                        if jump in local_seen:
                                            bb_queue.extend((t, {}) for t in dict.fromkeys(cases))
                        elif op.opcode == pypcode.OpCode.RETURN:
                            return_ends.append(pc + inst_len)
                            term = True
                        elif op.opcode == pypcode.OpCode.BRANCHIND:
                            bb_queue.extend((t, regs.copy()) for t in dict.fromkeys(jump_tables.get(pc, ())))
                            term = True
                    if term:
                        break
                    prev = ops
                    pc += inst_len

    # Give reachable code precedence over user-supplied guesses. Explicit
    # block entries on instruction boundaries remain valid analysis targets.
    run_recursive_descent(list(discovered.keys()))
    extra = sorted(set(seed_functions) - visited_code, reverse=True)
    discovered.update(seed_functions)
    run_recursive_descent(extra)

    def data_word(addr):
        return all(pc not in visited_code and not interior[pc - base_addr]
                   for pc in range(addr, addr + 4))

    if enable_deep_scan and visited_code:
        # Restrict deep scan to the actual code span reached by Stage 1 (excludes OSD/font/LUT data tails)
        code_lo = min(visited_code)
        code_hi = min(fw_end - 8, max(visited_code) + 0x1000)

        # Repeated exception entries need no function pointer. Require matching
        # initial frame saves in consecutive vector slots following reset.
        first = 2 * vector_stride
        if _looks_like_prologue(ctx, fw, base_addr, base_addr + first):
            prefix = fw[first:first + 12]
            vectors = []
            for off in range(first, len(fw), vector_stride):
                if not fw.startswith(prefix, off) or interior[off]:
                    break
                vectors.append(base_addr + off)
            if len(vectors) >= 2:
                for addr in vectors:
                    discovered.setdefault(addr, f"FUN_{addr:08x}")
                run_recursive_descent(vectors)

        # Stage 2: Code constants and aligned data pointers are leads, not calls.
        for off in range(-base_addr % 4, len(fw) - 3, 4):
            val = struct.unpack_from("<I", fw, off)[0]
            if code_lo <= val < code_hi and data_word(base_addr + off):
                pointers.setdefault(val, set()).add(base_addr + off)

        checked = set()

        def scan_refs():
            while True:
                new_seeds = []
                candidates = (refs.keys() | pointers.keys()) - checked - visited_code - discovered.keys()
                checked.update(candidates)
                for val in sorted(candidates):
                    if (code_lo <= val < code_hi and not interior[val - base_addr]
                            and _looks_like_prologue(ctx, fw, base_addr, val)):
                        discovered[val] = f"FUN_{val:08x}"
                        new_seeds.append(val)
                if not new_seeds:
                    break
                run_recursive_descent(new_seeds)

        scan_refs()

        # Short, stackless callbacks may be separated from reachable code.
        # Require a return immediately before the entry and a data reference
        # outside a run of three or more code pointers (often switch arms).
        # Two adjacent fields can hold a pair of callbacks in one record.
        leaves = {addr for addr in pointers.keys() - visited_code - discovered.keys()
                  if not interior[addr - base_addr] and _stackless_entry(ctx, fw, base_addr, addr)}
        code_slots = {p for a in pointers if a in visited_code or a in leaves for p in pointers[a]}
        def in_pointer_run(p):
            return any(p + a in code_slots and p + b in code_slots
                       for a, b in ((-8, -4), (-4, 4), (4, 8)))

        seeds = []
        for addr in sorted(leaves):
            off = addr - base_addr
            if off < 2 or interior[off - 2]:
                continue
            try:
                prev = ctx.translate(fw[off-2:off], addr - 2, max_instructions=1).ops
            except Exception:
                continue
            if not prev or prev[-1].opcode != pypcode.OpCode.RETURN:
                continue
            if any(data_word(p) and not in_pointer_run(p) for p in pointers[addr]):
                discovered[addr] = f"FUN_{addr:08x}"
                seeds.append(addr)
        if seeds:
            run_recursive_descent(seeds)
            scan_refs()

        # Stage 3: Post-return gap scan (callback/static functions right after `jr r9`)
        for _pass in range(2):
            gap_seeds: List[int] = []
            seen_gaps: Set[int] = set()
            for end_pc in return_ends:
                cand = end_pc
                while cand < code_hi and (cand - end_pc) <= 3:
                    b = fw[cand - base_addr]
                    if b in (0x00, 0xFF):
                        cand += 1
                    else:
                        break
                if (cand >= code_hi or interior[cand - base_addr] or cand in seen_gaps
                        or cand in discovered):
                    continue
                seen_gaps.add(cand)
                if _looks_like_prologue(ctx, fw, base_addr, cand):
                    discovered[cand] = f"FUN_{cand:08x}"
                    gap_seeds.append(cand)
            return_ends.clear()
            if not gap_seeds:
                break
            run_recursive_descent(gap_seeds)
            scan_refs()

    while True:
        stores, indexed = _callback_stores(
            ctx, fw, base_addr, visited_code, discovered, refs, jump_tables, interior, indirect)
        sources = _indirect_sources(paths, arguments, fw, base_addr, slots, indirect, discovered, indexed)
        if not enable_deep_scan:
            break
        # A consumed registration also identifies tiny callbacks with no stack frame.
        targets = {t for sources in slots.values() for addr in sources for t in stores.get(addr, {})}
        targets.update(t for group in indirect.values() for t in group
                       if t in refs and _stackless_entry(ctx, fw, base_addr, t))
        extra = sorted(targets - discovered.keys() - visited_code)
        if not extra:
            break
        for addr in extra:
            discovered[addr] = f"FUN_{addr:08x}"
        run_recursive_descent(extra)

    for addr in list(discovered):
        if base_addr <= addr < fw_end and interior[addr - base_addr]:
            overlaps[addr] = addr - interior[addr - base_addr]
        if addr in overlaps:
            if conflicts is not None:
                conflicts[addr] = overlaps[addr]
            del discovered[addr]
    if flow is not None:
        flow["indirect_sources"] = sources
        for pc, addresses in slots.items():
            for addr in addresses:
                indirect[pc].update(stores.get(addr, {}))
                off = addr - base_addr
                if 0 <= off <= len(fw) - 4:
                    candidate = struct.unpack_from("<I", fw, off)[0]
                    if base_addr <= candidate < fw_end - 1:
                        indirect[pc].add(candidate)

        def addresses(items):
            return [f"0x{x:08X}" for x in sorted(items)]

        flow["function_refs"] = {}
        for addr in discovered:
            data = [p for p in pointers.get(addr, ()) if data_word(p)]
            if data or addr in refs:
                flow["function_refs"][f"0x{addr:08X}"] = {
                    "instructions": addresses(refs.get(addr, ())), "slots": addresses(data)}
        flow["indexed_callback_stores"] = {
            path.expression(): {f"0x{t:08X}": addresses(pcs) for t, pcs in writers.items()}
            for path, writers in indexed.items()}
        flow["callback_stores"] = {
            f"0x{slot:08X}": {f"0x{t:08X}": addresses(pcs) for t, pcs in writers.items()}
            for slot, writers in stores.items()}
        flow["indirect_calls"] = {
            f"0x{pc:08X}": {"candidates": addresses(t for t in targets if not interior[t-base_addr]),
                            "slots": addresses(slots.get(pc, ()))}
            for pc, targets in indirect.items()}
    return discovered


def scan_ascii_strings(fw: bytes, base_addr: int, func_addrs: Set[int], min_len: int = 4, max_len: int = 256) -> Dict[int, Tuple[str, bytes]]:
    """
    Fast pre-scan of null-terminated printable ASCII strings in the firmware.
    Returns {addr: (ghidra_style_sym_name, raw_bytes_with_nul)}.
    """
    strings: Dict[int, Tuple[str, bytes]] = {}
    # Match sequences of printable ASCII (plus \t \r \n) terminated by NUL
    rx = re.compile(rb"[\x20-\x7e\t\r\n]{%d,%d}\x00" % (min_len, max_len))
    for m in rx.finditer(fw):
        addr = base_addr + m.start()
        if addr in func_addrs:
            continue
        raw = m.group(0)
        text = raw[:-1].decode("ascii", errors="ignore")
        # Require at least 2 alphanumeric chars so random punctuation runs aren't misclassified
        alnum = sum(1 for c in text if c.isalnum())
        if alnum < 2:
            continue
        sanitized = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:32]
        if not sanitized:
            continue
        sym_name = f"s_{sanitized}_{addr:08x}"
        strings[addr] = (sym_name, raw)
    return strings


# ==================== Single-Worker Decompiler Process ====================

class ZeroJDKDecompilerWorker:
    def __init__(
        self,
        fw: bytes,
        base_addr: int,
        ram_regions: List[Tuple[int, int]],
        functions: Dict[int, str],
        data_labels: Dict[int, str],
        strings: Optional[Dict[int, Tuple[str, bytes]]] = None,
        prototypes: Optional[Dict[int, Prototype]] = None,
    ):
        self.fw = fw
        self.base_addr = base_addr
        self.fw_end = base_addr + len(fw)
        self.ram_regions = ram_regions
        self.functions = functions
        self.data_labels = data_labels
        self.strings = strings or {}
        self.prototypes = prototypes or {}

        self.ctx = new_context()
        self.reg_by_name: Dict[str, Tuple[int, int]] = {}
        self.reg_by_off_size: Dict[Tuple[int, int], str] = {}
        for name, vn in self.ctx.registers.items():
            self.reg_by_name[name] = (vn.offset, vn.size)
            self.reg_by_off_size[(vn.offset, vn.size)] = name

        self._sym_id_counter = 100
        self.proc: Optional[subprocess.Popen] = None
        self.arch_id: Optional[int] = None
        self._start_process()

    def _start_process(self):
        self._kill_process()
        env = os.environ.copy()
        env.pop("JAVA_HOME", None)
        env["PATH"] = ";".join(
            p for p in env.get("PATH", "").split(";")
            if "java" not in p.lower() and "jdk" not in p.lower()
        )
        self.proc = subprocess.Popen(
            [DECOMPILE_EXE],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            bufsize=0,
        )
        try:
            self._register_aeon()
        except Exception:
            self._kill_process()
            raise

    def _kill_process(self):
        if self.proc is not None:
            try:
                self.proc.kill()
                self.proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                pass
            for pipe in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
                if pipe is not None:
                    pipe.close()
            self.proc = None

    def _write(self, data: bytes):
        self.proc.stdin.write(data)

    def _flush(self):
        self.proc.stdin.flush()

    def _write_str(self, s):
        raw = s.encode("utf-8") if isinstance(s, str) else s
        self._write(b"\x00\x00\x01\x0e" + raw + b"\x00\x00\x01\x0f")

    def _write_bytes_stream(self, raw: bytes):
        enc = bytearray(len(raw) * 2)
        for i, b in enumerate(raw):
            enc[i * 2] = 0x41 + (b >> 4)
            enc[i * 2 + 1] = 0x41 + (b & 0x0F)
        self._write(b"\x00\x00\x01\x0c" + bytes(enc) + b"\x00\x00\x01\x0d")

    def _read_byte(self) -> int:
        b = self.proc.stdout.read(1)
        if not b:
            raise EOFError("decompile.exe closed stdout unexpectedly")
        return b[0]

    def _read_to_any_burst(self) -> int:
        while True:
            c = self._read_byte()
            if c == 0:
                while c == 0:
                    c = self._read_byte()
                if c == 1:
                    return self._read_byte()

    def _read_string_payload(self, allow_interleaved: bool = False) -> bytes:
        out = bytearray()
        while True:
            b = self._read_byte()
            if b == 0:
                while b == 0:
                    b = self._read_byte()
                if b == 1:
                    code = self._read_byte()
                    if code == 0x0F:
                        return bytes(out)
                    if code == 0x04 and allow_interleaved:
                        qdata = self._read_string_stream()
                        qend = self._read_to_any_burst()
                        if qend != 0x05:
                            raise RuntimeError(f"Expected query end 0x05, got 0x{qend:02x}")
                        self._handle_query(qdata)
                        continue
                    if code == 0x12 and allow_interleaved:
                        while True:
                            wb = self._read_byte()
                            if wb == 0:
                                while wb == 0:
                                    wb = self._read_byte()
                                if wb == 1:
                                    wc = self._read_byte()
                                    if wc == 0x13:
                                        break
                        continue
                    raise RuntimeError(f"Expected string end 0x0f, got 0x{code:02x}")
                raise RuntimeError(f"Unexpected 0x00 followed by 0x{b:02x}")
            out.append(b)

    def _read_string_stream(self) -> bytes:
        t = self._read_to_any_burst()
        if t != 0x0E:
            raise RuntimeError(f"Expected string start 0x0e, got 0x{t:02x}")
        return self._read_string_payload()

    def _register_aeon(self):
        with open(os.path.join(AEON_DIR, "aeon.pspec"), "r", encoding="utf-8") as f:
            pspec = f.read()
        with open(os.path.join(AEON_DIR, "aeon.cspec"), "r", encoding="utf-8") as f:
            cspec = f.read()

        tspec = (
            '<sleigh bigendian="false" uniqbase="0x10000000">\n'
            '  <spaces defaultspace="ram">\n'
            '    <space_other name="OTHER" index="1" bigendian="false" delay="0" size="4" physical="true"/>\n'
            '    <space name="ram" index="2" bigendian="false" delay="1" size="4" physical="true"/>\n'
            '    <space name="register" index="3" bigendian="false" delay="0" size="4" physical="true"/>\n'
            '    <space_unique name="unique" index="4" bigendian="false" delay="0" size="4" physical="true"/>\n'
            '  </spaces>\n'
            '</sleigh>\n'
        )
        corespec = (
            '<coretypes>\n'
            '  <void/>\n'
            '  <type name="bool" size="1" metatype="bool" id="-9187343239835811839"/>\n'
            '  <type name="byte" size="1" metatype="uint" id="-9187343239835811838"/>\n'
            '  <type name="ushort" size="2" metatype="uint" id="-9187343239835811837"/>\n'
            '  <type name="uint" size="4" metatype="uint" id="-9187343239835811836"/>\n'
            '  <type name="ulonglong" size="8" metatype="uint" id="-9187343239835811835"/>\n'
            '  <type name="char" size="1" metatype="int" char="true" id="-9187343239835811834"/>\n'
            '  <type name="sbyte" size="1" metatype="int" id="-9187343239835811833"/>\n'
            '  <type name="short" size="2" metatype="int" id="-9187343239835811832"/>\n'
            '  <type name="int" size="4" metatype="int" id="-9187343239835811831"/>\n'
            '  <type name="longlong" size="8" metatype="int" id="-9187343239835811830"/>\n'
            '  <type name="float" size="4" metatype="float" id="-9187343239835811829"/>\n'
            '  <type name="double" size="8" metatype="float" id="-9187343239835811828"/>\n'
            '  <type name="undefined1" size="1" metatype="unknown" id="-9187343239835811827"/>\n'
            '  <type name="undefined2" size="2" metatype="unknown" id="-9187343239835811826"/>\n'
            '  <type name="undefined4" size="4" metatype="unknown" id="-9187343239835811825"/>\n'
            '  <type name="undefined8" size="8" metatype="unknown" id="-9187343239835811824"/>\n'
            '  <type name="code" size="1" metatype="code" id="-9187343239835811823"/>\n'
            '</coretypes>\n'
        )

        self._write(b"\x00\x00\x01\x02")
        self._write_str("registerProgram")
        self._write_str(pspec)
        self._write_str(cspec)
        self._write_str(tspec)
        self._write_str(corespec)
        self._write(b"\x00\x00\x01\x03")
        self._flush()
        res_strings, _ = self._process_command_response()
        self.arch_id = int(res_strings[0].decode("utf-8"))

        # Only send C code markup (not full syntax tree)
        self._write(b"\x00\x00\x01\x02")
        self._write_str("setAction")
        self._write_str(str(self.arch_id))
        self._write_str("decompile")
        self._write_str("notree")
        self._write(b"\x00\x00\x01\x03")
        self._flush()
        self._process_command_response()

    def _process_command_response(self) -> Tuple[List[bytes], str]:
        t = self._read_to_any_burst()
        if t != 0x06:
            raise RuntimeError(f"Expected command response start 0x06, got 0x{t:02x}")
        results: List[bytes] = []
        err_msg = ""
        while True:
            t = self._read_to_any_burst()
            if t == 0x07:
                return results, err_msg
            if t == 0x04:
                qdata = self._read_string_stream()
                qend = self._read_to_any_burst()
                if qend != 0x05:
                    raise RuntimeError(f"Expected query end 0x05, got 0x{qend:02x}")
                self._handle_query(qdata)
            elif t == 0x0E:
                results.append(self._read_string_payload(allow_interleaved=True))
            elif t == 0x10:
                ebuf = bytearray()
                while True:
                    b = self._read_byte()
                    if b == 0:
                        while b == 0:
                            b = self._read_byte()
                        if b == 1:
                            c = self._read_byte()
                            if c == 0x11:
                                break
                    ebuf.append(b)
                if ebuf:
                    err_msg = ebuf.decode("utf-8", errors="replace")
            elif t == 0x12:
                while True:
                    b = self._read_byte()
                    if b == 0:
                        while b == 0:
                            b = self._read_byte()
                        if b == 1:
                            c = self._read_byte()
                            if c == 0x13:
                                break
            elif t == 0x0A:
                ex_type = self._read_string_stream().decode("utf-8", errors="replace")
                ex_msg = self._read_string_stream().decode("utf-8", errors="replace")
                self._read_to_any_burst()  # 0x0B
                raise RuntimeError(f"decompile.exe exception [{ex_type}]: {ex_msg}")
            else:
                raise RuntimeError(f"Unexpected burst 0x{t:02x}")

    def _send_query_resp_packed(self, enc: PackedEncoder):
        self._write(b"\x00\x00\x01\x08")
        self._write_str(enc.get_bytes())
        self._write(b"\x00\x00\x01\x09")
        self._flush()

    def _send_query_resp_empty(self):
        self._write(b"\x00\x00\x01\x08\x00\x00\x01\x09")
        self._flush()

    def _send_query_resp_str(self, s: str):
        self._write(b"\x00\x00\x01\x08")
        self._write_str(s)
        self._write(b"\x00\x00\x01\x09")
        self._flush()

    def _read_mem(self, addr: int, size: int) -> Optional[bytes]:
        if self.base_addr <= addr and addr + size <= self.fw_end:
            off = addr - self.base_addr
            return self.fw[off:off + size]
        for lo, hi in self.ram_regions:
            if lo <= addr and addr + size <= hi:
                return bytes(size)
        return None

    def _handle_query(self, qdata: bytes):
        node = decode_packed_tree(qdata)
        qid = node.elem_id

        if qid == ELEM["ELEM_COMMAND_GETREGISTER"]:
            rname = node.attrs[ATTR["ATTRIB_NAME"]]
            if rname in self.reg_by_name:
                off, sz = self.reg_by_name[rname]
                enc = PackedEncoder()
                enc.write_addr(SPC_REGISTER, off, sz)
                self._send_query_resp_packed(enc)
            else:
                self._send_query_resp_empty()

        elif qid == ELEM["ELEM_COMMAND_GETREGISTERNAME"]:
            addr_node = node.children[0]
            off = addr_node.attrs.get(ATTR["ATTRIB_OFFSET"], 0)
            sz = addr_node.attrs.get(ATTR["ATTRIB_SIZE"], 0)
            rname = self.reg_by_off_size.get((off, sz), "")
            if not rname:
                for (roff, rsz), rn in self.reg_by_off_size.items():
                    if roff <= off and off + sz <= roff + rsz:
                        rname = rn
                        break
            self._send_query_resp_str(rname)

        elif qid == ELEM["ELEM_COMMAND_GETUSEROPNAME"]:
            self._send_query_resp_str("")

        elif qid == ELEM["ELEM_COMMAND_GETTRACKEDREGISTERS"]:
            addr_node = node.children[0]
            enc = PackedEncoder()
            enc.open_element(ELEM["ELEM_TRACKED_POINTSET"])
            enc.write_space(ATTR["ATTRIB_SPACE"], SPC_RAM)
            enc.write_unsigned(ATTR["ATTRIB_OFFSET"], addr_node.attrs.get(ATTR["ATTRIB_OFFSET"], 0))
            enc.open_element(ELEM["ELEM_SET"])
            enc.write_space(ATTR["ATTRIB_SPACE"], SPC_REGISTER)
            enc.write_unsigned(ATTR["ATTRIB_OFFSET"], 0x1000)
            enc.write_signed(ATTR["ATTRIB_SIZE"], 4)
            enc.write_unsigned(ATTR["ATTRIB_VAL"], 0)
            enc.close_element(ELEM["ELEM_SET"])
            enc.close_element(ELEM["ELEM_TRACKED_POINTSET"])
            self._send_query_resp_packed(enc)

        elif qid == ELEM["ELEM_COMMAND_GETPCODE"]:
            addr_node = node.children[0]
            addr = addr_node.attrs.get(ATTR["ATTRIB_OFFSET"], 0)
            chunk = self._read_mem(addr, 16)
            if not chunk:
                self._send_query_resp_empty()
                return
            try:
                tx = self.ctx.translate(chunk, addr, max_instructions=1)
            except Exception:
                self._send_query_resp_empty()
                return
            inst_len = 0
            ops = []
            for op in tx.ops:
                if op.opcode == pypcode.OpCode.IMARK:
                    inst_len += op.inputs[0].size
                else:
                    ops.append(op)
            if inst_len == 0:
                self._send_query_resp_empty()
                return

            enc = PackedEncoder()
            enc.open_element(ELEM["ELEM_INST"])
            enc.write_signed(ATTR["ATTRIB_OFFSET"], inst_len)
            enc.write_addr(SPC_RAM, addr)
            for op in ops:
                enc.open_element(ELEM["ELEM_OP"])
                enc.write_signed(ATTR["ATTRIB_SIZE"], len(op.inputs))
                enc.write_opcode(ATTR["ATTRIB_CODE"], int(op.opcode.value))
                if op.output is None:
                    enc.open_element(ELEM["ELEM_VOID"])
                    enc.close_element(ELEM["ELEM_VOID"])
                else:
                    sidx = SPACE_NAME_TO_IDX[op.output.space.name]
                    enc.write_addr(sidx, op.output.offset, op.output.size)
                for idx, vn in enumerate(op.inputs):
                    if idx == 0 and op.opcode in (pypcode.OpCode.LOAD, pypcode.OpCode.STORE):
                        enc.open_element(ELEM["ELEM_SPACEID"])
                        enc.write_space(ATTR["ATTRIB_NAME"], SPC_RAM)
                        enc.close_element(ELEM["ELEM_SPACEID"])
                    else:
                        sidx = SPACE_NAME_TO_IDX[vn.space.name]
                        enc.write_addr(sidx, vn.offset, vn.size)
                enc.close_element(ELEM["ELEM_OP"])
            enc.close_element(ELEM["ELEM_INST"])
            self._send_query_resp_packed(enc)

        elif qid == ELEM["ELEM_COMMAND_GETBYTES"]:
            addr_node = node.children[0]
            addr = addr_node.attrs.get(ATTR["ATTRIB_OFFSET"], 0)
            sz = addr_node.attrs.get(ATTR["ATTRIB_SIZE"], 0)
            raw = self._read_mem(addr, sz)
            if raw is None:
                self._send_query_resp_empty()
            else:
                self._write(b"\x00\x00\x01\x08")
                self._write_bytes_stream(raw)
                self._write(b"\x00\x00\x01\x09")
                self._flush()

        elif qid == ELEM["ELEM_COMMAND_GETMAPPEDSYMBOLS"]:
            addr_node = node.children[0]
            spc = addr_node.attrs.get(ATTR["ATTRIB_SPACE"], ("space", SPC_RAM))[1]
            addr = addr_node.attrs.get(ATTR["ATTRIB_OFFSET"], 0)
            if spc == SPC_RAM and addr in self.functions:
                fname = self.functions[addr]
                self._sym_id_counter += 1
                enc = PackedEncoder()
                enc.open_element(ELEM["ELEM_SCOPE"])
                enc.write_unsigned(ATTR["ATTRIB_ID"], 0)
                enc.open_element(ELEM["ELEM_MAPSYM"])
                proto = self.prototypes.get(addr)
                tag = ELEM["ELEM_FUNCTION"] if proto else ELEM["ELEM_FUNCTIONSHELL"]
                enc.open_element(tag)
                enc.write_string(ATTR["ATTRIB_NAME"], fname)
                enc.write_string(ATTR["ATTRIB_LABEL"], fname)
                enc.write_unsigned(ATTR["ATTRIB_ID"], self._sym_id_counter)
                if proto:
                    _encode_prototype(enc, self.reg_by_name, addr, proto)
                enc.close_element(tag)
                enc.write_addr(SPC_RAM, addr)
                enc.open_element(ELEM["ELEM_RANGELIST"])
                enc.close_element(ELEM["ELEM_RANGELIST"])
                enc.close_element(ELEM["ELEM_MAPSYM"])
                enc.close_element(ELEM["ELEM_SCOPE"])
                self._send_query_resp_packed(enc)
            elif spc == SPC_RAM and addr in self.data_labels:
                dname = self.data_labels[addr]
                self._sym_id_counter += 1
                enc = PackedEncoder()
                enc.open_element(ELEM["ELEM_SCOPE"])
                enc.write_unsigned(ATTR["ATTRIB_ID"], 0)
                enc.open_element(ELEM["ELEM_MAPSYM"])
                enc.open_element(ELEM["ELEM_SYMBOL"])
                enc.write_string(ATTR["ATTRIB_NAME"], dname)
                enc.write_unsigned(ATTR["ATTRIB_ID"], self._sym_id_counter)
                enc.write_bool(ATTR["ATTRIB_NAMELOCK"], True)
                enc.write_bool(ATTR["ATTRIB_TYPELOCK"], False)
                enc.open_element(ELEM["ELEM_TYPE"])
                enc.write_string(ATTR["ATTRIB_NAME"], "undefined1")
                enc.write_signed(ATTR["ATTRIB_SIZE"], 1)
                enc.write_string(ATTR["ATTRIB_METATYPE"], "unknown")
                enc.close_element(ELEM["ELEM_TYPE"])
                enc.close_element(ELEM["ELEM_SYMBOL"])
                enc.write_addr(SPC_RAM, addr)
                enc.open_element(ELEM["ELEM_RANGELIST"])
                enc.close_element(ELEM["ELEM_RANGELIST"])
                enc.close_element(ELEM["ELEM_MAPSYM"])
                enc.close_element(ELEM["ELEM_SCOPE"])
                self._send_query_resp_packed(enc)
            elif spc == SPC_RAM and addr in self.strings:
                sname, raw_str = self.strings[addr]
                slen = len(raw_str)
                self._sym_id_counter += 1
                enc = PackedEncoder()
                enc.open_element(ELEM["ELEM_SCOPE"])
                enc.write_unsigned(ATTR["ATTRIB_ID"], 0)
                enc.open_element(ELEM["ELEM_MAPSYM"])
                enc.open_element(ELEM["ELEM_SYMBOL"])
                enc.write_string(ATTR["ATTRIB_NAME"], sname)
                enc.write_unsigned(ATTR["ATTRIB_ID"], self._sym_id_counter)
                enc.write_bool(ATTR["ATTRIB_NAMELOCK"], True)
                enc.write_bool(ATTR["ATTRIB_TYPELOCK"], True)
                enc.write_bool(ATTR["ATTRIB_READONLY"], True)
                enc.open_element(ELEM["ELEM_TYPE"])
                enc.write_string(ATTR["ATTRIB_NAME"], "")
                enc.write_signed(ATTR["ATTRIB_SIZE"], slen)
                enc.write_string(ATTR["ATTRIB_METATYPE"], "array")
                enc.write_signed(ATTR["ATTRIB_ARRAYSIZE"], slen)
                enc.open_element(ELEM["ELEM_TYPE"])
                enc.write_string(ATTR["ATTRIB_NAME"], "char")
                enc.write_signed(ATTR["ATTRIB_SIZE"], 1)
                enc.write_string(ATTR["ATTRIB_METATYPE"], "int")
                enc.write_bool(ATTR["ATTRIB_CHAR"], True)
                enc.close_element(ELEM["ELEM_TYPE"])
                enc.close_element(ELEM["ELEM_TYPE"])
                enc.close_element(ELEM["ELEM_SYMBOL"])
                enc.write_addr(SPC_RAM, addr)
                enc.open_element(ELEM["ELEM_RANGELIST"])
                enc.close_element(ELEM["ELEM_RANGELIST"])
                enc.close_element(ELEM["ELEM_MAPSYM"])
                enc.close_element(ELEM["ELEM_SCOPE"])
                self._send_query_resp_packed(enc)
            else:
                enc = PackedEncoder()
                enc.open_element(ELEM["ELEM_HOLE"])
                enc.write_space(ATTR["ATTRIB_SPACE"], spc)
                enc.write_unsigned(ATTR["ATTRIB_FIRST"], addr)
                enc.write_unsigned(ATTR["ATTRIB_LAST"], addr)
                enc.close_element(ELEM["ELEM_HOLE"])
                self._send_query_resp_packed(enc)

        elif qid == ELEM["ELEM_COMMAND_GETCOMMENTS"]:
            enc = PackedEncoder()
            enc.open_element(ELEM["ELEM_COMMENTDB"])
            enc.close_element(ELEM["ELEM_COMMENTDB"])
            self._send_query_resp_packed(enc)

        elif qid == ELEM["ELEM_COMMAND_GETCODELABEL"]:
            self._send_query_resp_str("")

        elif qid == ELEM["ELEM_COMMAND_GETEXTERNALREF"]:
            self._send_query_resp_empty()

        elif qid == ELEM["ELEM_COMMAND_GETSTRINGDATA"]:
            addr_node = node.children[0]
            addr = addr_node.attrs.get(ATTR["ATTRIB_OFFSET"], 0)
            max_sz = node.attrs.get(ATTR["ATTRIB_MAXSIZE"], 256)
            if addr in self.strings:
                _, raw_str = self.strings[addr]
                is_trunc = len(raw_str) > max_sz
                payload = raw_str[:max_sz]
                sz = len(payload)
                hdr = bytes([(sz & 0x3F) + 0x20, ((sz >> 6) & 0x3F) + 0x20, 1 if is_trunc else 0])
                enc_nib = bytearray(sz * 2)
                for i, b in enumerate(payload):
                    enc_nib[i * 2] = 0x41 + (b >> 4)
                    enc_nib[i * 2 + 1] = 0x41 + (b & 0x0F)
                self._write(b"\x00\x00\x01\x08\x00\x00\x01\x0c" + hdr + bytes(enc_nib) + b"\x00\x00\x01\x0d\x00\x00\x01\x09")
                self._flush()
            else:
                self._send_query_resp_empty()

        elif qid == ELEM["ELEM_COMMAND_ISNAMEUSED"]:
            self._send_query_resp_str("f")

        elif qid == ELEM["ELEM_COMMAND_GETDATATYPE"]:
            self._send_query_resp_empty()

        elif qid == ELEM["ELEM_COMMAND_GETNAMESPACEPATH"]:
            enc = PackedEncoder()
            enc.open_element(ELEM["ELEM_PARENT"])
            enc.open_element(ELEM["ELEM_VAL"])
            enc.write_string(ATTR["ATTRIB_CONTENT"], "")
            enc.close_element(ELEM["ELEM_VAL"])
            enc.close_element(ELEM["ELEM_PARENT"])
            self._send_query_resp_packed(enc)

        else:
            self._send_query_resp_empty()

    def flush_cache(self):
        self._write(b"\x00\x00\x01\x02")
        self._write_str("flushNative")
        self._write_str(str(self.arch_id))
        self._write(b"\x00\x00\x01\x03")
        self._flush()
        self._process_command_response()

    def decompile_one(self, addr: int, timeout_sec: float = 10.0) -> Tuple[bool, str]:
        timed_out = [False]
        proc_ref = self.proc

        def _on_timeout():
            timed_out[0] = True
            if proc_ref is not None:
                try:
                    proc_ref.kill()
                except Exception:
                    pass

        timer = threading.Timer(timeout_sec, _on_timeout)
        timer.daemon = True
        timer.start()
        try:
            enc = PackedEncoder()
            enc.write_addr(SPC_RAM, addr)
            self._write(b"\x00\x00\x01\x02")
            self._write_str("decompileAt")
            self._write_str(str(self.arch_id))
            self._write_str(enc.get_bytes())
            self._write(b"\x00\x00\x01\x03")
            self._flush()
            res, err_msg = self._process_command_response()
            timer.cancel()
            if not res or not res[0]:
                return False, err_msg or "empty decompile output"
            tree = decode_packed_tree(res[0])
            code = render_clang_document(tree)
            if not code.strip():
                return False, err_msg or "empty C markup"
            return True, code
        except Exception as e:
            timer.cancel()
            reason = f"TIMEOUT (>{timeout_sec:.0f}s)" if timed_out[0] else str(e)
            # Automatically recover by restarting decompile.exe for subsequent functions
            try:
                self._start_process()
            except Exception:
                pass
            return False, reason

    def close(self):
        if self.proc is not None:
            try:
                self._write(b"\x00\x00\x01\x02")
                self._write_str("deregisterProgram")
                self._write_str(str(self.arch_id))
                self._write(b"\x00\x00\x01\x03")
                self._flush()
                self._process_command_response()
            except Exception:
                pass
            self._kill_process()


# ==================== Parallel Worker Entrypoint ====================

def _worker_batch(args):
    fw_path, base_addr, ram_regions, all_funcs, data_labels, strings, prototypes, target_addrs, timeout_sec = args
    with open(fw_path, "rb") as f:
        fw = f.read()
    worker = ZeroJDKDecompilerWorker(fw, base_addr, ram_regions, all_funcs, data_labels, strings, prototypes)
    results = []
    for idx, addr in enumerate(target_addrs):
        if idx > 0 and idx % 200 == 0:
            try:
                worker.flush_cache()
            except Exception:
                worker._start_process()
        ok, text = worker.decompile_one(addr, timeout_sec=timeout_sec)
        results.append((addr, ok, text))
    worker.close()
    return results


# ==================== CLI ====================

def parse_ram_arg(spec: str) -> List[Tuple[int, int]]:
    regions = []
    if not spec:
        return regions
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        start_s, size_s = item.split(":")
        start = int(start_s, 0)
        size = int(size_s, 0)
        regions.append((start, start + size))
    return regions


def build_xrefs(all_funcs, target_addrs, results_by_addr, data_labels, regions):
    """Heuristic references in successfully rendered C only."""
    callers: Dict[str, List[str]] = {}
    callees: Dict[str, List[str]] = {}
    data_refs: Dict[str, List[str]] = {}
    string_refs: Dict[str, List[str]] = {}
    known_names = set(all_funcs.values())
    rx_call = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
    labels = {name: addr for addr, name in data_labels.items()}
    rx_ram = re.compile(r"\b(?:[a-z]+Ram([0-9a-fA-F]{8})|(0x[0-9a-fA-F]{1,8})[uUlL]*)\b")
    rx_ident = re.compile(r"\b[A-Za-z_]\w*\b")
    rx_literal = re.compile(r'//[^\n]*|/\*.*?\*/|"((?:[^"\\]|\\.)*)"|\'(?:[^\'\\]|\\.)*\'', re.S)
    for addr in target_addrs:
        ok, text = results_by_addr[addr]
        if not ok:
            continue
        fname = all_funcs[addr]
        literals = {m[1] for m in rx_literal.finditer(text) if m[1] and 4 <= len(m[1]) <= 120}
        text = rx_literal.sub(" ", text)
        f_callees = sorted({m for m in rx_call.findall(text) if m in known_names and m != fname})
        if f_callees:
            callees[fname] = f_callees
            for c in f_callees:
                callers.setdefault(c, []).append(fname)
        refs = set()
        for m in rx_ram.finditer(text):
            addr_value = int(m[1] or m[2], 16)
            if addr_value in data_labels or any(lo <= addr_value < hi for lo, hi in regions):
                refs.add(addr_value)
        for token in rx_ident.findall(text):
            key = token if token in labels else token.removeprefix("_")
            if key in labels:
                refs.add(labels[key])
        for ref in sorted(refs):
            data_refs.setdefault(f"0x{ref:08X}", []).append(fname)
        for literal in sorted(literals):
            string_refs.setdefault(literal, []).append(fname)
    return callers, callees, data_refs, string_refs


def main():
    parser = argparse.ArgumentParser(
        description="Zero-JDK AEON R2 Full-Firmware Decompiler & C Exporter"
    )
    parser.add_argument("--input", "-i", required=True, help="Path to AEON R2 binary (e.g. aeon-loaded-at-0x200000.bin)")
    parser.add_argument("--out", "-o", required=True, help="Output directory for exported C files and index")
    parser.add_argument("--base", default=None, help="Base load address (default: 0x200000 or from --symbols)")
    parser.add_argument("--ram", default=None, help="RAM regions as start:size,... (default: 0x480000:0x20000,0x550000:0x40000)")
    parser.add_argument("--trace", metavar="REPORT", action="append", default=[],
                        help="Include executed jalr targets from matching emulator reports (repeatable)")
    parser.add_argument("--symbols", "-s", default=None, help="Optional JSON symbol/preset file (e.g. presets/symbols_27ud10.json)")
    parser.add_argument("--workers", "-w", type=int, default=min(6, max(1, (os.cpu_count() or 4) // 2)), help="Parallel decompile.exe workers (default: auto)")
    parser.add_argument("--timeout", "-t", type=float, default=10.0, help="Per-function decompile timeout in seconds (default: 10)")
    parser.add_argument("--no-deep-scan", action="store_true", help="Disable pointer-table & post-return gap function scan")
    parser.add_argument("--strict", action="store_true",
                        help="Fail after writing the report if any requested function failed")
    parser.add_argument("--only", default=None, help="Decompile only specific comma-separated addresses or symbol names")
    args = parser.parse_args()
    if pypcode is None:
        from aeon_language import import_error
        parser.error(f"Cannot load pypcode ({import_error}). See tools/aeon-decompiler/README.md "
                     "or set AEON_RUNTIME to an installed runtime directory.")
    for path in (DECOMPILE_EXE, os.path.join(AEON_DIR, "aeon.cspec"), os.path.join(AEON_DIR, "aeon.pspec")):
        if not os.path.isfile(path):
            parser.error(f"Missing {path}. See tools/aeon-decompiler/README.md or set AEON_RUNTIME.")

    t_start = time.time()
    base_addr = 0x00200000
    ram_regions = [(0x00480000, 0x004A0000), (0x00550000, 0x00590000)]
    seed_funcs: Dict[int, str] = {}
    data_labels: Dict[int, str] = {}

    sym = {}
    if args.symbols:
        with open(args.symbols, "r", encoding="utf-8-sig") as f:
            sym = json.load(f)
        if "base_addr" in sym:
            base_addr = int(sym["base_addr"], 0)
        if "ram_regions" in sym:
            ram_regions = [
                (int(r["start"], 0), int(r["start"], 0) + int(r["size"], 0))
                for r in sym["ram_regions"]
            ]
        for k, v in sym.get("functions", {}).items():
            seed_funcs[int(k, 0)] = v
        for k, v in sym.get("data_labels", {}).items():
            data_labels[int(k, 0)] = v

    if args.base is not None:
        base_addr = int(args.base, 0)
    if args.ram is not None:
        ram_regions = parse_ram_arg(args.ram)

    with open(args.input, "rb") as f:
        fw = f.read()

    print(f"[AEON-NoJDK] Loaded {args.input} ({len(fw):,} bytes @ 0x{base_addr:08X})")
    print(f"[AEON-NoJDK] Runtime: {DECOMPILE_EXE} (ZERO JDK)")

    try:
        prototypes = parse_prototypes(sym.get("prototypes", {}), seed_funcs, base_addr, len(fw))
    except ValueError as exc:
        parser.error(str(exc))

    # Step 1: Function discovery + ASCII string scan
    t0 = time.time()
    # Explicit addresses can also be outside the automatically discovered graph.
    requested = {tok.strip() for tok in (args.only or "").split(",") if tok.strip()}
    explicit = set()
    for token in requested:
        try:
            address = int(token, 0)
        except ValueError:
            continue
        if not base_addr <= address < base_addr + len(fw):
            parser.error(f"Target outside runtime: {address:#x}")
        seed_funcs.setdefault(address, f"FUN_{address:08x}")
        explicit.add(address)
    observed = {}
    for report in args.trace:
        try:
            with open(report, encoding="utf-8") as stream:
                edges = load_observations(json.load(stream), fw, base_addr)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            parser.error(f"Trace {report}: {exc}")
        for pc, targets in edges.items():
            observed.setdefault(pc, set()).update(targets)
            for target in targets:
                seed_funcs.setdefault(target, f"FUN_{target:08x}")
    direct_calls, jump_tables, conflicts, flow = {}, {}, {}, {}
    all_funcs = discover_all_functions(
        fw, base_addr, seed_funcs, enable_deep_scan=(not args.no_deep_scan),
        direct_calls=direct_calls, jump_tables=jump_tables, conflicts=conflicts, flow=flow
    )
    if observed:
        flow["observed_calls"] = {f"0x{pc:08X}": [f"0x{t:08X}" for t in sorted(targets)]
                                  for pc, targets in observed.items()}
    for addr, owner in sorted(conflicts.items()):
        if addr in seed_funcs:
            msg = f"Entry {addr:#x} ({seed_funcs[addr]}) overlaps the instruction at {owner:#x}"
            if args.strict or addr in explicit or seed_funcs[addr] in requested:
                parser.error(msg)
            print(f"Warning: {msg}, skipping", file=sys.stderr)
    strings = scan_ascii_strings(fw, base_addr, set(all_funcs.keys()))
    print(f"[AEON-NoJDK] Discovered {len(all_funcs):,} functions & {len(strings):,} ASCII strings in {time.time() - t0:.2f}s", flush=True)

    # Filter if --only specified
    if args.only:
        name_to_addr = {v: k for k, v in all_funcs.items()}
        target_addrs = []
        for tok in args.only.split(","):
            tok = tok.strip()
            if not tok:
                continue
            if tok in name_to_addr:
                target_addrs.append(name_to_addr[tok])
            else:
                try:
                    target_addrs.append(int(tok, 0))
                except ValueError:
                    parser.error(f"Unknown target {tok}")
        target_addrs = sorted(set(target_addrs))
    else:
        target_addrs = sorted(all_funcs.keys())

    if not target_addrs:
        parser.error("No functions selected or discovered")

    # Step 2: Parallel decompilation in balanced chunks of 120 functions for live progress
    n_workers = max(1, min(args.workers, len(target_addrs)))
    print(f"[AEON-NoJDK] Decompiling {len(target_addrs):,} functions using {n_workers} parallel worker(s) (timeout={args.timeout:.0f}s/fn)...", flush=True)
    t1 = time.time()

    chunk_size = max(1, min(120, (len(target_addrs) + n_workers - 1) // n_workers))
    chunks = [target_addrs[i:i + chunk_size] for i in range(0, len(target_addrs), chunk_size)]
    tasks = [
        (args.input, base_addr, ram_regions, all_funcs, data_labels, strings, prototypes, ch, args.timeout)
        for ch in chunks
    ]

    results_by_addr: Dict[int, Tuple[bool, str]] = {}
    if len(tasks) == 1:
        for addr, ok, text in _worker_batch(tasks[0]):
            results_by_addr[addr] = (ok, text)
    else:
        done_cnt = 0
        with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
            futs = [pool.submit(_worker_batch, t) for t in tasks]
            for fut in concurrent.futures.as_completed(futs):
                batch = fut.result()
                for addr, ok, text in batch:
                    results_by_addr[addr] = (ok, text)
                done_cnt += len(batch)
                if done_cnt % 600 < chunk_size or done_cnt == len(target_addrs):
                    print(f"  progress: {done_cnt:,}/{len(target_addrs):,} ({time.time()-t1:.1f}s)", flush=True)

    dt_dec = time.time() - t1
    ok_count = sum(1 for ok, _ in results_by_addr.values() if ok)
    fail_count = len(results_by_addr) - ok_count
    print(f"[AEON-NoJDK] Decompiled {ok_count:,}/{len(results_by_addr):,} functions OK ({fail_count} failed) in {dt_dec:.2f}s")

    # Step 3: Write outputs
    os.makedirs(args.out, exist_ok=True)
    idx_path = os.path.join(args.out, "functions_index.txt")
    all_c_path = os.path.join(args.out, "all_functions.c")
    named_c_path = os.path.join(args.out, "named_functions.c")

    with open(idx_path, "w", encoding="utf-8") as f_idx, open(all_c_path, "w", encoding="utf-8") as f_all:
        f_idx.write(f"# AEON R2 Zero-JDK Export Index ({ok_count}/{len(target_addrs)} OK)\n")
        f_idx.write("# Address    Status  Lines  Name\n")
        f_all.write(
            f"/* AEON R2 Full-Firmware Decompilation (Zero-JDK)\n"
            f" * Input: {os.path.basename(args.input)} @ 0x{base_addr:08X}\n"
            f" * Functions: {ok_count}/{len(target_addrs)} decompiled\n"
            f" */\n\n"
        )
        for addr in target_addrs:
            name = all_funcs[addr]
            ok, text = results_by_addr[addr]
            lines = len(text.splitlines()) if ok else 0
            f_idx.write(f"0x{addr:08X}  {'OK  ' if ok else 'FAIL'}  {lines:5d}  {name}\n")
            if ok:
                f_all.write(f"/* ==================== {name} @ 0x{addr:08X} ==================== */\n\n")
                f_all.write(text.rstrip() + "\n\n")
            else:
                f_all.write(f"/* ==================== {name} @ 0x{addr:08X} (FAILED: {text}) ==================== */\n\n")

    if seed_funcs:
        with open(named_c_path, "w", encoding="utf-8") as f_named:
            f_named.write("/* Named Core Functions (Zero-JDK Export) */\n\n")
            for addr in sorted(seed_funcs.keys()):
                if addr in results_by_addr:
                    name = seed_funcs[addr]
                    ok, text = results_by_addr[addr]
                    if ok:
                        f_named.write(f"/* ==================== {name} @ 0x{addr:08X} ==================== */\n\n")
                        f_named.write(text.rstrip() + "\n\n")

    # Step 4: Build Call-Graph & Data/String Cross-Reference Index (xrefs.json)
    xrefs_path = os.path.join(args.out, "xrefs.json")
    callers, callees, data_refs, string_refs = build_xrefs(
        all_funcs, target_addrs, results_by_addr, data_labels, [(base_addr, base_addr + len(fw)), *ram_regions]
    )
    call_sites = {f"0x{target:08X}": [f"0x{pc:08X}" for pc in sorted(sites)]
                  for target, sites in direct_calls.items()}
    with open(xrefs_path, "w", encoding="utf-8") as f_xr:
        json.dump(
            {"callers": callers, "callees": callees, "data_refs": data_refs, "string_refs": string_refs,
             "call_sites": call_sites, **flow,
             "jump_tables": {f"0x{pc:08X}": [f"0x{target:08X}" for target in targets]
                             for pc, targets in jump_tables.items()},
             "scope": {"discovered": len(all_funcs), "requested": len(target_addrs),
                       "decompiled": sum(bool(results_by_addr[a][0]) for a in target_addrs),
                       "call_sites": "direct CALLs in discovery traversal",
                       "jump_tables": "bounded indirect branches in discovery traversal",
                       "function_refs": "possible address constructions and aligned words",
                       "observed_calls": "executed site to targets, only with --trace",
                       "indirect_sources": "symbolic word loads, register roots relative to the indicated entry",
                       "indexed_callback_stores": "possible stores with matching address expressions, index unknown",
                       "callback_stores": "possible function pointer stores by slot and target",
                       "indirect_calls": "static candidates and possible load addresses, not observed calls",
                       "other_indices": "heuristic, successful pseudocode only"}},
            f_xr,
            indent=2,
            sort_keys=True,
        )

    total_dt = time.time() - t_start
    all_mb = os.path.getsize(all_c_path) / (1024 * 1024)
    print(f"[AEON-NoJDK] Done in {total_dt:.2f}s!")
    print(f"  - {idx_path}")
    print(f"  - {all_c_path} ({all_mb:.2f} MB)")
    print(f"  - {xrefs_path} ({len(callers):,} called funcs, {len(data_refs):,} addr xrefs, {len(string_refs):,} strings)")
    if seed_funcs:
        print(f"  - {named_c_path}")
    if args.strict and ok_count != len(target_addrs):
        raise SystemExit(f"Incomplete export. See {idx_path}")


if __name__ == "__main__":
    main()
