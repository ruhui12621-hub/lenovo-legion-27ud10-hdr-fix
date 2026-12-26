# AGENTS.md — AI Agent Playbook for AEON R2 / MST9U6 Firmware Patching

> **Audience**: Autonomous coding & reverse-engineering AI agents (Codex, Antigravity, Claude Code, Cursor, etc.) asked to analyze a new firmware build, design a new patch, or port the flasher to another GPU/OS driver.
>
> **Core Rule**: You must **independently drive BOTH the zero-JDK decompiler AND the AEON R2 emulator** to design, build, and cross-verify every patch. Never trust a static-only guess, and never trust an emulator-only test without full-firmware static cross-references.

---

## 1. Mandatory Toolchain (Already in This Repo)

| Role | Tool in Repo | When You Must Use It |
| --- | --- | --- |
| **Static Decompiler (Zero-JDK)** | [`tools/aeon-decompiler/aeon_export.py`](tools/aeon-decompiler/README.md) | Full-firmware pseudo-C export (`all_functions.c` with inline ASCII strings, ~70s) and fast post-patch single-function re-decompilation (`--only`, ~1.5s). **No JDK required.** |
| **Firmware Unpacker** | [`research/extract_regions.py`](research/extract_regions.py) | Split 8 MiB SPI Flash dump into uncompressed prefix + raw DEFLATE runtime (`wbits=-15`) loaded at `0x200000`. |
| **Equal-Length DEFLATE Re-encoder** | [`research/deflate_local.py`](research/deflate_local.py) | Whenever a patch falls inside the DEFLATE-compressed runtime, compute a bit-exact same-length local rewrite touching only 1–2 Flash sectors. |
| **AEON R2 Mini-Assembler & Patchkit** | [`tools/aeon-patchkit/`](tools/aeon-patchkit/README.md) (`aeon_asm.py`, `mstar_patch_engine.py`, `isp_transport.py`) | Assemble & round-trip verify AEON R2 patch instructions (never hand-encode relative branch bitfields!), apply declarative JSON patch specs across uncompressed + compressed regions with auto dual-CRC32, and implement new GPU/OS I²C transports via `IspTransport`. |
| **Dynamic AEON R2 Emulator** | [`research/vendor/aeon/`](research/vendor/aeon/README.md) + [`research/runtime_fixtures.py`](research/runtime_fixtures.py) | Execute real AEON R2 instructions on your **exact candidate binary** (Bootloader inflation, 45:01 timer, I²C panel writes, 3×1024 HW LUT RAM). |
| **Dual Audit Gate Template** | [`research/verify_dual_audit.py`](research/verify_dual_audit.py) | Reference harness combining Stage A (static) + Stage B (dynamic emulator on `--patched`) + `--self-test-negative`. |

---

## 2. Mandatory Autonomous Patching & Cross-Verification Protocol

When a user gives you a **new firmware dump** or asks you to **create/modify a patch**, execute these 6 stages in order. Do **not** skip any stage.

### Stage 1 — Unpack & Map the Target Firmware
1. Locate the `BE AD DE` compression header in the 8 MiB Flash dump; read the little-endian 32-bit `main_len` and `prefix_len` immediately following it.
2. Inflate the raw DEFLATE stream (`zlib.decompressobj(-15)`), verify it consumes the exact slice and matches the 6-byte footer length, and concatenate `prefix + inflated` into `aeon-loaded-at-0x200000.bin`.
3. Never assume addresses from the reference 27UD-10 build (`BASE_SHA = aa4284d0...`) apply to a different firmware build.

### Stage 2 — Static Full-Firmware Decompilation (Zero-JDK)
1. Run the bundled zero-JDK decompiler on the target runtime binary:
   ```powershell
   py -3.12 tools/aeon-decompiler/aeon_export.py --input aeon-loaded-at-0x200000.bin --out out_decompiled --workers 6
   ```
   *(For a different firmware build, omit `--symbols` so you do not apply stale 27UD-10 addresses.)*
2. Locate target routines in `out_decompiled/all_functions.c` using **invariant anchors** (never hardcoded addresses):
   - 40-min dimming: search `0x960` (2400 s) or strings `"[msAPI_SetRealBrightness]"`, `"OLEDAdjustBrightness"`, `"BrightnessReg"`.
   - Panel luminance profile selector: search writes to panel register `0x001E` with mode checks `0 / 1 / 2 / 4 / 5`.
   - HDR color init & 1D LUT loader: search `0x140` (320-byte) 3-channel LUT copy loops and writes toward HW LUT RAM (`0xC23840`).
   - Strictly linear reference LUT: search the 320-byte constant-step (`0x10`) pattern `00 00 10 10 10 00 10 10 10 10 00 10 ... 10 0c`.
   - White point table: search paired IEEE-754 float32 chromaticity values near `(0.30..0.33, 0.31..0.35)` with stride `0x26`.
3. **Static Impact Audit (Mandatory)**:
   - Enumerate **every caller** of the function/branch you plan to edit.
   - Enumerate **every reader/writer** of every global RAM flag touched by that function to rule out hidden side effects.

### Stage 3 — Choose Patch Strategy by Storage Region
1. **Uncompressed region** (`[0x200000, 0x200000 + prefix_len)`): patch in-place directly.
2. **DEFLATE-compressed region**: use `research/deflate_local.py` to find a **same-length local Huffman rewrite** so surrounding stream offsets, footer, and untouched sectors remain byte-for-byte identical. Avoid whole-stream recompression unless no local rewrite exists.
3. Recompute both MStar CRC32s (polynomial `0x04C11DB7`, init `0`): main image CRC32 (LE) first, then package CRC32 (BE).

### Stage 4 — Static Post-Patch Re-Decompilation (Close the Loop!)
1. Inflate your **newly built candidate 8 MiB image** and re-decompile every modified function using `--only`:
   ```powershell
   py -3.12 tools/aeon-decompiler/aeon_export.py --input candidate-runtime.bin --out out_check --only <modified_addrs> --no-deep-scan --workers 1
   ```
2. Verify in the regenerated pseudo-C that:
   - Your intended branch/NOP/table change matches your design line-for-line;
   - No surrounding instructions or stack frames were corrupted;
   - Any data tables (LUTs, white point floats) match exact mathematical expectations.

### Stage 5 — Dynamic AEON R2 Emulator Verification (Directly on Candidate Bytes!)
1. **CRITICAL**: Always pass your **actual candidate bytes** into the AEON R2 emulator — never call a helper that loads a hardcoded reference `.bin`!
2. Execute and assert all relevant runtime paths:
   - **Bootloader**: native/quick inflation succeeds (`inflate_return == 0`), full runtime matches byte-for-byte, handoff reaches `0x200100`.
   - **Functional behavior**: e.g., 45:01 dimming timeline produces 0 writes to `0x005E`; `0x001E` selects expected profiles; HDR10 1D LUT writes 3×1024 entries to `0xC23840` matching `16 * x` even when a **non-linear factory calibration record is populated in simulated flash/RAM**; white point equals target `(Wx, Wy)`.
   - **Real entry points**: prefer entering from the real mode/input handler (not only jumping straight into a low-level register writer with manually forced flags).
3. **Mandatory Negative Control**:
   - Construct at least one deliberately broken control image (e.g., revert your branch patch while keeping table edits, or corrupt one LUT entry) and verify your audit script **FAILS (rejects)** it in both static and emulator checks.

### Stage 6 — Safe Live Flashing & Transport Porting (AMD / NVIDIA / Intel / Linux / SPI)
If porting the flasher to another GPU driver or OS, keep all firmware/verification code unchanged and replace **only** the low-level MStar ISP I²C transport (`7-bit 0x49` / write byte `0x92`):
- **AMD Windows**: `atiadlxx.dll` (`ADL2_Display_DDCBlockAccess_Get`) — implemented in `src/mst9u6_flash.py`.
- **NVIDIA Windows**: `nvapi64.dll` (`NvAPI_I2CWriteEx` / `NvAPI_I2CReadEx`, `i2cDevAddress=0x92`, `bIsDDCPort=1`).
- **Intel Windows**: `ControlLib.dll` (`ctlI2CAccess`).
- **Linux**: `/dev/i2c-N` via `ioctl(I2C_RDWR)` at 7-bit `0x49`.
- **Hardware fallback**: CH341A / Raspberry Pi + `flashrom`.

---

## 3. Hard Red Lines (Never Violate)

1. **Never flash without a strict SHA-256 fingerprint match** on the live readback of the monitor's Flash.
2. **Never enable erase/write on a new GPU/OS driver** until two consecutive full 8 MiB read-only dumps produce identical SHA-256 hashes and pass JEDEC ID + dual CRC32 checks.
3. **Never rely on an unpatched mixed-endian decompiler frontend** (such as stock `rz-ghidra` on AEON R2) — AEON R2 is little-endian data + big-endian instructions; misconfigured endianness shifts byte ops by `<< 24` and silently deletes valid functions.
4. **Never claim a patch is verified** without BOTH: (a) post-patch static decompilation/diff of the candidate binary, AND (b) dynamic AEON emulator execution of that exact candidate binary + a passing negative-control test.
