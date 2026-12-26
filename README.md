# Lenovo Legion Pro 27UD-10 HDR firmware patch

This firmware update skips the HDR brightness drop at **40:01** and switches **HDR Auto** to the brighter panel profile.

> [!IMPORTANT]
> **Requires 64-bit Windows and direct HDMI from an AMD GPU.** [Check the HDMI route](docs/backup.md#check-the-hdmi-route)
>
> **Only exact firmware builds are supported.** Even another Lenovo Legion Pro 27UD-10 can have different firmware, so compatibility may be limited to a small subset of units. Before erasing, the updater checks that the first 1.82 MiB of Flash matches a supported SHA-256 fingerprint. A mismatch stops the update before any erase.

**Patching another firmware or porting a driver?** Start with the [AI task guide](AGENTS.md) and [firmware path index](#function-chain-and-register). Use the [zero-JDK AEON decompiler](tools/aeon-decompiler/README.md) to locate code and the [Patchkit](tools/aeon-patchkit/README.md) for runtime extraction, assembly, equal-length repacking and driver adapters. These tools work independently of the historical V10 release build.

## Downloads

Each updater is a single Windows EXE file for 64-bit Windows. Nothing is written until the read-only check passes and you type `APPLY`.

| Release | Windows EXE | Release notes and SHA-256 | Contents |
| --- | --- | --- | --- |
| **HDR Auto Fix V10** (latest) | [Lenovo-27UD10-HDR-Select-V10.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/hdrauto-v10/Lenovo-27UD10-HDR-Select-V10.exe) | [hdrauto-v10](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v10) | Choose the original Dual v1.0.1 image or V10 with strictly linear HDR10 1D LUTs (three copies of the factory table at `0x203177`), D65 `0x25D138` white point (`0.3127, 0.3290`), and factory Dolby Vision fallback. [What V10 changes](docs/v10-handoff.md) |
| Dimming-Auto dual-v1.0.1 (original release) | [Lenovo-27UD10-HDR-Dimming-Auto.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/dual-v1.0.1/Lenovo-27UD10-HDR-Dimming-Auto.exe) | [dual-v1.0.1](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/dual-v1.0.1) | Skips the HDR brightness drop at 40:01 and switches HDR Auto to the brighter panel profile |

> [!CAUTION]
> **Both menu choices install modified firmware. Neither restores stock.** Save a [backup of your own unit](docs/backup.md) before updating. The tools do not save a recovery image. Board-level recovery on this model remains unverified.
>
> **A failed or interrupted flash can brick the monitor and may affect warranty coverage.** [Risks and recovery](docs/technical.md#risks-and-recovery)

The downloadable EXEs above predate the source changes on main. [Build the current selector](docs/build-release.md#build-the-current-v10-selector) for confirmation bound to the checked display and sector plan, full read-only checks and backup prefix comparison. The firmware images are unchanged.

[Reproduce the project and check firmware and GPU compatibility](docs/reproduce.md) · [AI Agent Patching Playbook (`AGENTS.md`)](AGENTS.md) · [Dual Cross-Verification Workflow & Porting Guide](docs/dual-verification-workflow.md)

## Quick start

1. Disconnect other identical displays before checking the route. Close monitor-control apps. Keep the same display, HDMI port and GPU connected throughout both sessions. Double-click the EXE. With the selectable updater, enter `1` for the original dual-v1.0.1 image or `2` for V10.
2. Review the selected target and the reported plan. The current source build will stop if the EDID, source fingerprint, target fingerprint or sector list changes. Identical displays can share an EDID. Type `APPLY` only if the plan is correct. Keep power and HDMI connected until the updater reports that the selected image was written and verified.

## Function chain and register

Use **AEON runtime addresses** for the code and RAM below. Results are from the 27UD-10 emulator fixtures.

| Behavior | Entry and decision | What to check |
| --- | --- | --- |
| Timed dimming | Tick `0x397165` sets the one-second flag `0x48AD6F`. Handler `0x3814E7` reaches `0x38190F`. | Factory calls `0x3851FE`. Dual and V10 resume at `0x381913`. [Timed writes to `0x005E`](#gain-timeline) fall from 111 to 0 in the 45:01 test. |
| Manual brightness | Setter `0x341E71` still reaches the shared panel writer `0x38142E`. | [Ordinary gain writes](docs/research-record.md#firmware-map-and-patch) to `0x005E` still work. |
| HDR Auto brightness profile | Selector `0x380CF6` branches at `0x380D3F`. Dual and V10 take `0x380D2E`. | [Panel register `0x001E`](research/verify_dual_audit.py) changes from profile 1 to 0 for Auto. TB400 keeps profile 1. |
| HDR10 Auto panel LUT | Start at `0x297497` with Auto selected (setting 0). Dispatcher `0x37EBB1` calls `0x37E825(win, 1)` at `0x37F0B9` for HDR10. | [Trace the RGB sources and writes](#hdr10-auto-trace). V8 misses the linear target at 3,062 of 3,072 points. V9 and V10 match every point in this test. |

**Identify the input before tracing LUT writes.** [Dolby Vision mode `0xC`](docs/v8-handoff.md#区分模式和写表路径) can also write `0xC23840`. Starting at `0x37EE40` skips the mode decision and led to the V8 misidentification.

## What changes after 40 minutes

In the HDR Photo and HDR TB400 simulations, the original firmware starts at **1023**, first drops to **1019 at 40:01**, and reaches **578 at 41:51**. The patched firmware holds **1023** throughout the same timed test. Ordinary HDR and SDR brightness controls passed separate simulator checks.

### Gain timeline

The table shows the original firmware's internal gain (0–255) alongside simulated values for OLED panel register **`0x005E`**. **Held** means the timer left the previous register value in effect.

| Time in stable HDR | Original internal gain (0–255) | Original `0x005E` | Patched `0x005E` |
| --- | ---: | --- | --- |
| 30:00 | 255 | Held 1023 (`0x03FF`) | Held 1023 (`0x03FF`) |
| 35:00 | 255 | Held 1023 (`0x03FF`) | Held 1023 (`0x03FF`) |
| 39:59 | 255 | Held 1023 (`0x03FF`) | Held 1023 (`0x03FF`) |
| 40:00 | 255 | Held 1023 (`0x03FF`) | Held 1023 (`0x03FF`) |
| **40:01** | **254** | **First write 1019 (`0x03FB`)** | Held 1023 (`0x03FF`) |
| 40:10 | 245 | Write 983 (`0x03D7`) | Held 1023 (`0x03FF`) |
| 40:30 | 225 | Write 903 (`0x0387`) | Held 1023 (`0x03FF`) |
| 41:00 | 195 | Write 782 (`0x030E`) | Held 1023 (`0x03FF`) |
| 41:30 | 165 | Write 662 (`0x0296`) | Held 1023 (`0x03FF`) |
| **41:51** | **144** | **Final write 578 (`0x0242`)** | Held 1023 (`0x03FF`) |
| 41:52–45:01 | 144 | Held 578 (`0x0242`) | Held 1023 (`0x03FF`) |

The [full gain trace](docs/research-record.md#firmware-map-and-patch) covers gain RAM `0x48418A`, wrapper `0x341E4A`, scaling at `0x3DD694`, indirect dispatch through RAM `0x55018C` and the I²C transfer at `0x3503AF` to panel address `0x30`.

### What the patch changes

| Source and target | Different stored bytes including CRCs | 4 KiB sectors |
| --- | ---: | ---: |
| Factory → Dual v1.0.1 | 41 | 3 |
| Factory → V10 | 1,040 | 6 |
| Dual v1.0.1 → V10 | 1,007 | 5 |
| V8 → V10 | 996 | 5 |
| V9 → V10 | 14 | 3 |

The following byte windows describe **factory to Dual v1.0.1**. See [V10](#hdr-auto-fix-v10) for the additional changes.

#### Deployed changes in SPI Flash

| SPI Flash offsets | Original → patched bytes | Meaning |
| --- | --- | --- |
| `0x1452A0–0x1452AA` | `C0 57 D0 D2 65 F4 7D 0F D2 66 82` → `8C 2E 68 E9 12 08 3D 48 9F FA 8A` | Equal-length DEFLATE rewrite for the HDR Auto branch |
| `0x145983–0x145998` | `2D 47 3C 7F 31 38 B2 E3 88 B1 54 B4 F6 E6 62 4D 57 96 8A CF 1F E6` → `AD 9E D4 93 C1 CD CD 71 C4 58 2A 5A 7B 73 B1 A6 2B 4B 05 5E 2E E4` | Equal-length DEFLATE rewrite for the dimming call |
| `0x010014–0x010017` | `C9 3B DC E6` → `DB B9 5A E7` | Main image CRC32, little-endian |
| `0x1D0C40–0x1D0C43` | `81 67 08 74` → `EE AF 31 06` | Package CRC32, big-endian |

The factory and dual-patch images differ by **41 stored bytes** across three 4 KiB sectors. The compressed stream keeps its original length and position. [Checksum coverage and write checks](docs/technical.md#repair-design)

#### Changes in the decompressed AEON code

| AEON address | Original | Patched |
| --- | --- | --- |
| `0x38190F` | `E4 00 71 DE` calls the timed dimming routine at `0x3851FE` | `80 01 80 01` skips the call and resumes at `0x381913` |
| `0x380D3F` | `20 C1 00` branches to the panel profile `1` path for HDR Auto | `20 C3 BC` branches to `0x380D2E`, the existing profile `0` path |

The HDR profile selector starts at `0x380CF6`. It sends the selected profile to OLED panel register `0x001E`. The dimming routine writes the separate gain register `0x005E`.

### Firmware compression layout

The main firmware image occupies Flash `[0x040080, 0x1A0C22)`. In the table, the end of each range is exclusive.

| Flash range or field | Contents | What the loader uses |
| --- | --- | --- |
| `[0x040080, 0x0CEAF8)` | Uncompressed prefix, `0x8EA78` bytes | Loads at AEON address `0x200000`. |
| `0x0411C7` inside the prefix | `BE AD DE` compression marker | The 32-bit little-endian fields at `0x0411CA` and `0x0411CE` give the main image length `0x160BA2` and the prefix length `0x8EA78`. |
| `[0x0CEAF8, 0x1A0C1C)` | Raw DEFLATE stream, 860,452 bytes | Expands to 2,054,576 bytes beginning at AEON address `0x28EA78`. |
| `[0x1A0C1C, 0x1A0C22)` | Footer `B0 59 1F 00 DB 6B` | The first four bytes encode the decoded length `0x1F59B0` in little-endian order. The patch keeps all six bytes. |

### Decompress and rebuild offline

Run the V10 verifier from the repository root with Python 3.12 and assertions enabled. It uses the [included original 8 MiB firmware](research/reference/README.md) and checks the generated V10 image, rebuilding it in memory on a fresh checkout. It checks both published SHA-256 values and the six changed sectors. Add `--native-boot --self-test-negative` to execute the firmware inflater and a broken control. The default uses host inflation. Static byte checks run separately from the [optional decompiler](tools/aeon-decompiler/README.md).

```powershell
py -3.12 research/verify_dual_audit.py
```

Or run the standalone dual-v1.0.1 native boot verifier:

```powershell
py -3.12 research/verify_dimming_auto.py --native
```

It builds the dual-patch image and exercises the panel profile selector, the Flash writer, and the firmware's own inflater. [Build the Windows EXE](docs/build-release.md)

#### How the offline builder works

1. **Extract and decompress.** Slice the Flash dump from `0x0CEAF8` up to `0x1A0C1C` and use raw DEFLATE mode with `zlib.decompressobj(wbits=-15)`. Verify that the decoder reaches the end of the stream, consumes the full slice, and produces the length stored in the footer. Prepend the uncompressed prefix to recover the image loaded at `0x200000`. The [extraction script](research/extract_regions.py) saves that combined image as `aeon-loaded-at-0x200000.bin`.
2. **Edit the decoded instructions.** Within the decompressed stream, runtime address `0x38190F` is at offset `0x0F2E97` from `0x28EA78`. Replace `E4 00 71 DE` with `80 01 80 01` at that offset. For the dual patch, also replace the HDR Auto branch listed above.
3. **Re-encode the affected DEFLATE tokens.** The [local encoder](research/deflate_local.py) parses the original Huffman blocks and finds the tokens that produce the edited bytes. It extends the window to include later length-distance copies that use those bytes, then searches for replacement literals and copies using the original block's Huffman tables. For this patch, it re-encodes a 39-byte decoded window into **exactly 164 bits**, fitting the original bit span. The surrounding bits, total stream length, and Flash offsets stay fixed. A fresh whole-stream zlib compression at level 9 produced 860,901 bytes for this edit, while the original stream occupies 860,452 bytes.
4. **Validate and rebuild the image.** Inflate the new stream again and compare the entire output with the expected patched runtime. Reuse the prefix and footer at their original offsets. Recompute the main image CRC32 first, then the package CRC32, which covers the updated main checksum field. The offline builder applies the verified compressed bytes and checks the decoded result and both CRC32 values.

### How the firmware runs in the emulator

**Emulator source.** The AEON R2 emulator came from `niklas389`'s public Dough ES07D03 firmware research project. This repository bundles the interpreter, disassembler, and instruction table from upstream commit `a809b6c`. The bundled files match the pinned upstream files. The custom code for the 27UD-10 lives in separate Python test scripts. [Upstream source and licenses](research/vendor/aeon/README.md)

**Load the firmware and set up HDR.** The runtime harness joins the uncompressed prefix and decoded main stream, loads the result at `0x200000`, and provides RAM for the settings and stack. It sets up the HDR input and picture mode, then executes the original HDR initialization branch at `0x37D2BA` to initialize the gain and timer state. The fixtures hold unrelated input activity and hardware status steady. [Runtime fixtures](research/runtime_fixtures.py)

**Advance time with the firmware's own timer.** A control runs all 1,000 millisecond ticks and confirms exactly when the one-second event is raised. The longer test moves the countdown to the final millisecond of each interval. The real tick routine at `0x397165` raises the event, and the real handler at `0x3814E7` consumes it. This runs 45:01 of simulated HDR without a wall-clock wait of 45 minutes.

```python
def run_sampled_second(cpu):
    cpu.sh(TICK_COUNTDOWN, 1)
    run_millisecond_tick(cpu)
    assert cpu.lb(SECOND_PENDING) == 1 and cpu.lh(TICK_COUNTDOWN) == 1000
    for event in range(0x48AD68, SECOND_PENDING):
        cpu.sb(event, 0)
    cpu.call(DISPLAY_UPDATE, sp=STACK, limit=1600)
    assert cpu.lb(SECOND_PENDING) == 0
```

**Capture the panel writes.** Hooks record the I²C start, outgoing bytes, and stop, while the firmware still chooses the register and calculates the gain. The byte-sending hook records the low eight bits of `r3`.

```python
hook(0x34FFF8, lambda c: bytes_on_bus.append(c.r[3] & 255))
```

In both HDR Photo and TB400, the original produced 111 timed writes and the patch produced zero. The address trace captured `60 00 5E 03 FB` at the first reduction and `60 00 5E 02 42` at the final reduction. [Runtime checks](research/verify_runtime.py) · [I²C address trace](research/trace_gain_path.py)

**Check that the loader can unpack the patch.** A separate `BootCpu` subclass models Flash, SRAM, DDR readiness, memory-mapped registers, and BDMA copies. The quick run uses Python zlib for inflation. With `--native --entry 0x257B`, the emulator executes the firmware's own inflater from the normal bank-selection checkpoint. The test checks both the handoff at `0x200100` and all 2,054,576 bytes of inflated output. A short-size control showed that the handoff can still occur with incomplete output. [Boot harness](research/verify_boot.py) · [Recorded loader controls](docs/research-record.md#loader-controls)

[Run the emulator checks](#decompress-and-rebuild-offline)

### AMD ADL read and write commands

Both paths use `ADL2_Display_DDCBlockAccess_Get` in an open ISP session. The tested route uses adapter `0`, display `4`, and option `0x10` when receiving bytes or `0x00` for send-only calls. The frames start with `0x92`, the address byte for the MStar ISP bridge at 7-bit address `0x49`.

```python
self.transfer = self.dll.ADL2_Display_DDCBlockAccess_Get
result = self.transfer(
    self.context, 0, 4, 0x10 if size else 0, 0,
    len(sent), tx, ct.byref(length), rx,
)
```

**Read a 256-byte Flash page.** SPI command `0x03` takes a three-byte address. The bridge accepts the command with `0x10`, returns the data with `0x11`, and ends the transaction with `0x12`.

```python
try:
    self._xfer(b'\x92\x10\x03' + address.to_bytes(3, 'big'))
    page = self._xfer(b'\x92\x11', 256)
finally:
    self._xfer(b'\x92\x12')
```

**Program one 128-byte chunk.** After `APPLY` and the pre-write audit, the writer sends Write Enable (`0x06`) and checks the latch, sends SPI command `0x02`, and polls Flash status. The guarded `_write_spi` sends `b'\x92\x10' + command` and ends with `b'\x92\x12'`.

```python
self._enable_write()
self._write_spi(b'\x02' + address.to_bytes(3, 'big') + data)
self._finish_mutation(0.5)
```

[ADL transport and reader](src/mst9u6_hdr_repair.py) · [Guarded writer with erase and readback checks](src/mst9u6_flash.py)

[Dual Cross-Verification Workflow & Porting Guide](docs/dual-verification-workflow.md) · [Technical notes](docs/technical.md) · [Research handoff and extended tests](docs/research-record.md) · [Build the Windows release from source](docs/build-release.md)

## License

The original program code is available under the [BSD Zero Clause License (0BSD)](LICENSE). You are welcome to use, copy, modify, and redistribute it for any purpose, including commercial use, without attribution.

The bundled AEON tools and instruction table retain their upstream licenses. The 0BSD grant covers this project's original software. Vendor firmware and third-party components retain their own terms. [AEON license notices](research/vendor/aeon/README.md)

---

## HDR saturation filter test table

These values describe the factory firmware in the AEON simulation. The current patch preserves these color values. Saturation is shown on the firmware's 0–100 scale, with **50** as neutral. The six axes are listed in firmware call order. [Reference firmware](research/reference/README.md)

The four preset columns show ordinary HDR. The last column shows Dolby Vision when active.

| Parameter | HDR Photo | HDR Movie | HDR Game | TB400 | Dolby Vision |
| --- | --- | --- | --- | --- | --- |
| Saturation 1 | 78 | 83 | 95 | 50 | 50 |
| Saturation 2 | 40 | 65 | 50 | 50 | 50 |
| Saturation 3 | 45 | 60 | 62 | 50 | 50 |
| Saturation 4 | 55 | 78 | 60 | 50 | 50 |
| Saturation 5 | 68 | 60 | 60 | 50 | 50 |
| Saturation 6 | 78 | 83 | 99 | 50 | 50 |
| RGB Gamma LUT addresses (channel order unknown) | `0x267410` / `0x267C10` / `0x268410` | `0x268C10` / `0x269410` / `0x269C10` | `0x26A410` / `0x26AC10` / `0x26B410` | `0x261410` / `0x261C10` / `0x262410` | Shared calibration |
| Gamma at input code 256 | 4840 / 4840 / 4840 | 4420 / 4132 / 4132 | 3564 / 3564 / 3564 | 4056 / 4118 / 4169 | Read from calibration |
| Gamma at input code 512 | 9188 / 9188 / 9188 | 8624 / 8240 / 8240 | 7480 / 7480 / 7480 | 7778 / 7943 / 8012 | Read from calibration |
| Gamma at input code 768 | 13032 / 13032 / 13032 | 12611 / 12324 / 12324 | 11756 / 11756 / 11756 | 11654 / 11880 / 11974 | Read from calibration |
| Panel luminance profile `0x001E` | 0 | 0 | 0 | 1 | `0` for Photo, Movie, and Game. `1` for TB400 |
| Panel gain `0x005E` | 1023 | 1023 | 1023 | 1023 | 1023 |

TB400 uses saved saturation and Gamma settings. Its column shows the factory defaults, including the three shared 1024-entry Gamma LUTs selected by slot `2`.

In the tested Dolby Vision path, `0x37D200` → `0x293655` → `0x34186D` → `0x29D2B3` replaces the active Gamma RAM at `0xC23840` with the curves read from shared calibration. The loader uses a firmware fallback if the calibration fails validation. In visual checks, profile `0` looked brighter than profile `1` with Dolby Vision active.

---

## HDR Auto Fix V10

The results below describe firmware parameters and simulated writes. The physical white point, peak luminance, EOTF and sustained brightness still need instrument measurements on V10. See the [measurement protocol](docs/technical.md#v10-measurement-record).

The V10 updater offers `1` for the original Dual v1.0.1 firmware and `2` for V10. Its checkbox menu shows the changes included in each image. Both choices use the same Flash checks and write procedure.

### What V10 changes

| Area | V10 behaviour |
| --- | --- |
| HDR brightness | Keeps the Dual v1.0.1 changes. It skips the timed dimming at 40:01 (`0x38190F`) and uses the brighter profile `0` in HDR Auto (`0x380D3F`). |
| Colour path and white point | HDR Auto still requests the panel record at `0x293211`. The `0x2956CE` retarget selects `0x2953DB`, which uses static gamut and LUT data and skips per-unit RGB gain. Sets `0x25D138` to standard **D65 `(0.3127, 0.3290)`**, as the matrix white-point input. |
| HDR10 1D LUT | The V9 and V10 builders copy the factory linear table at `0x203177` into three 320-byte slots (Flash `0x4B670–0x4BA2F` inclusive). The loader still reads the same three runtime addresses. |
| Dolby Vision / `0x293576` fallback | Kept at factory bytes (`0x2935B9`, `0x203E04`, `0x203E1C`, sectors `0x43000` and `0xD0000` untouched). TB400 keeps its factory preset Gamma tables. See [why the V8 fallback change missed HDR10 Auto](docs/v8-handoff.md#区分模式和写表路径). |

Relative to V9, V10 modifies only three 4 KiB sectors (`0x10000`, `0x9D000`, `0x1D0000`). Relative to Dual v1.0.1, V10 modifies five sectors.

### HDR10 Auto trace

The [detector test](src/v8/verify_gamma_v8.py) starts at `0x297497` with synthetic HDR10 metadata, Auto selected, a valid panel record, window 0, write mask 1 and inversion off.

| Stage | Checkpoints in execution order |
| --- | --- |
| Select | `0x29532C` requests the record via `0x293211`. On success, `0x2956CE` calls `0x29D4BC`, which returns 1. Both success and failure reach the static path at `0x2953DB`. |
| Load | `0x2952B4` reads R `0x20B5F0`, G `0x20B730` and B `0x20B870`. `0x3A88A6` receives the 960 bytes. V8 changed fallback descriptors `0x203E04` and `0x203E1C`, leaving these inputs unchanged. |
| Write | `0x3A959C` selects `0x29D2B3`. `0x29CE18` builds the values. Capture the `0x3FFF` masked writes at `0x347B47` to `0xC23840 + channel × 0x800 + 2 × x`. |

**V10 result.** For all three channels and `x = 0…1023`, every value equals `16 × x`. Restoring only the original non-linear red table at `0x20B5F0` in emulator memory reproduces V8's red output while green and blue stay linear. [Reproduce the comparison and check its limits](docs/v10-handoff.md#hdr10-auto-replay).

### Supported sources and switching

Both options recognise exact images of the factory firmware, dimming-only repair, Dual v1.0.1, Gamma V2, V3 through V9, and V10. Selecting the installed target skips writing. V9 → V10 rewrites three sectors, V8 → V10 and Dual v1.0.1 ↔ V10 rewrite five, and Factory → V10 rewrites six.

### Integrity and verification

[`verify_v10.py`](src/v10/verify_v10.py) runs panel initialization (`0x29532C`) and LUT application (`0x3A959C`) separately. It checks the D65 input, `RGBGain = 0`, all 3,072 LUT values and boot handoff. The [detector replay](#hdr10-auto-trace) also exercises the upstream mode decision. `verify_flash_select.py` passed all 48 simulated Flash cases, repeated `V9 → V10 → Dual → V10` switching, and unknown-source rejection. The packaged EXE passed `--self-test` and offline reference verification.

[V10 technical handoff and checksums](docs/v10-handoff.md) · [Build and verify V10](src/v10/README.md) · [V9 handoff](docs/v9-handoff.md) · [V8 handoff](docs/v8-handoff.md) · [Previous versions](archive/README.md)
