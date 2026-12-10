# Lenovo Legion Pro 27UD-10 HDR firmware patch

This firmware update skips the HDR brightness drop at **40:01** and switches **HDR Auto** to the brighter panel profile.

> [!IMPORTANT]
> **Requires 64-bit Windows and direct HDMI from an AMD GPU.** [Check the HDMI route](docs/backup.md#check-the-hdmi-route)
>
> **Only exact firmware builds are supported.** Even another Lenovo Legion Pro 27UD-10 can have different firmware, so compatibility may be limited to a small subset of units. Before erasing, the updater checks that the first 1.82 MiB of Flash matches a supported SHA-256 fingerprint. A mismatch stops the update before any erase.

## Downloads

Each updater is a single Windows EXE file for 64-bit Windows. Nothing is written until the read-only check passes and you type `APPLY`.

| Release | Windows EXE | Release notes and SHA-256 | Contents |
| --- | --- | --- | --- |
| **Selectable dual / V7** (latest) | [Lenovo-27UD10-HDR-Select-V7.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/hdrauto-v7/Lenovo-27UD10-HDR-Select-V7.exe) | [hdrauto-v7](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v7) | Choose the unchanged dual-v1.0.1 image or V7 with D65 white-point values and factory fallback gamma. Supports upgrades from V6 and switching in either direction. [What V7 changes](#selectable-dual--v7) |
| HDR Auto Fix V6 | [Lenovo-27UD10-HDRAuto-Fix-V6.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/hdrauto-v6/Lenovo-27UD10-HDRAuto-Fix-V6.exe) | [hdrauto-v6](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v6) | Everything in dual-v1.0.1, plus the HDR Auto white-point fix and the highlight gamma curve. [What V6 changes](#hdr-auto-fix-v6) |
| Dimming-Auto dual-v1.0.1 (original release) | [Lenovo-27UD10-HDR-Dimming-Auto.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/dual-v1.0.1/Lenovo-27UD10-HDR-Dimming-Auto.exe) | [dual-v1.0.1](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/dual-v1.0.1) | Skips the HDR brightness drop at 40:01 and switches HDR Auto to the brighter panel profile |

> [!CAUTION]
> **A failed or interrupted flash can brick the monitor and may affect warranty coverage.** [Risks and recovery](docs/technical.md#risks-and-recovery)

## Quick start

1. Close monitor-control apps and double-click the EXE. With the selectable updater, enter `1` for the original dual-v1.0.1 image or `2` for V7.
2. When the check passes, type `APPLY`. Keep power and HDMI connected until the updater reports that the selected image was written and verified.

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

### Function chain and register

The timed dimming path and ordinary brightness controls use the same panel writer. The flowchart shows where the original and patched firmware diverge.

```mermaid
flowchart TD
    accTitle: Original and patched HDR gain paths
    accDescr: The one-second timer leads to a call that lowers panel gain in the original firmware. The patch skips that call, while ordinary brightness controls can still reach the shared OLED register writer.
    tick["Tick · 0x397165<br/>1 s flag · RAM 0x48AD6F"]
    callsite["Handler · 0x3814E7<br/>Timed call · 0x38190F"]
    ramp["Timed ramp · 0x3851FE<br/>Gain RAM · 0x48418A"]
    resume["Resume · 0x381913<br/>No timed write"]
    scale["8-bit wrapper · 0x341E4A<br/>10-bit scaling · 0x3DD694"]
    normal["Ordinary brightness<br/>Setter · 0x341E71"]
    writer["Panel writer · 0x38142E<br/>I²C send · 0x3503AF"]
    panel["OLED I²C · 0x30<br/>Gain register · 0x005E"]

    tick --> callsite
    callsite -->|Original| ramp
    callsite -.->|Patched| resume
    ramp --> scale --> writer
    normal --> writer
    writer --> panel
```

The function labels describe observed behavior in the AEON firmware. `OLEDAdjustBrightness` and `BrightnessReg` are diagnostic strings from the converter at `0x3DD694`. [Full call trace and captured I²C bytes](docs/research-record.md#firmware-map-and-patch)

### What the patch changes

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

Run the verifier from the repository root with Python 3.12. It uses the [included original 8 MiB firmware](research/reference/README.md).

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

[Technical notes](docs/technical.md) · [Research handoff and extended tests](docs/research-record.md) · [Build the Windows release from source](docs/build-release.md)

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

## HDR Auto Fix V6

The V6 release keeps both dual-v1.0.1 changes and adds a fix for the yellow cast of HDR Auto and a highlight gamma curve. [Research record](docs/hdr-auto-fix.md) · [Source and tests](gamma_patch/README.md)

### What V6 changes

| Area | Factory firmware | V6 |
| --- | --- | --- |
| White point of HDR Auto | Warm. With valid factory calibration data, HDR Auto builds its colour tables from the panel calibration, and its colour-space table holds white point x, y = 0.315, 0.335 | Matches HDR Game: x, y = 0.3265, 0.331, and HDR Auto takes the same colour path as HDR Game |
| White point of HDR Photo, HDR Movie, and HDR Game | x, y = 0.3265, 0.331 | Unchanged |
| Gamma in Dolby Vision and HDR Auto | Factory calibration record when it is valid | A highlight curve with the same maximum output. Input codes up to 768 keep the factory response, and codes 768 to 1023 use a smooth shoulder |
| Gamma in HDR Photo, HDR Movie, HDR Game, and TB400 | Fixed preset tables | Unchanged |
| HDR brightness drop at 40:01 and HDR Auto panel profile | Drops to 578 at 41:51 | Unchanged from dual-v1.0.1: brightness holds at 1023 |

The highlight curve does not raise peak brightness. It gives input codes 768 to about 944 more separate levels and codes above about 944 fewer, which moves visible detail from the very top of the range into the upper highlights. [Curve values and level distribution](docs/hdr-auto-fix.md#the-highlight-gamma-curve)

### Install V6

Use the same procedure as the [Quick start](#quick-start). When the check passes, type `APPLY` and wait for `v6 update written and verified.`

The updater accepts the factory firmware, dual-v1.0.1, and the earlier test builds as the installed firmware, and writes the same V6 image from each. It erases 7 sectors from the factory firmware and 6 from dual-v1.0.1. The [risks](docs/technical.md#risks-and-recovery) and the [HDMI requirement](docs/backup.md#check-the-hdmi-route) are the same as for dual-v1.0.1.

### Verification status

- **Emulator checks pass for the released build.** HDR Auto and HDR Game produce identical colour output, the firmware's own boot-time inflater unpacks the image, and the highlight curve is written for every tested entry point and calibration state.
- **The HDR Auto white-point fix was confirmed on one physical monitor** with the build that preceded V6. V6 differs from it only in two colour-temperature instructions that are back at their factory bytes.
- **V6 itself has not yet been flashed to a monitor.** The monitor's factory calibration data could not be read, so the difference between the highlight curve and the factory calibration curve is not measured.

## Selectable dual / V7

The selectable updater contains two complete, independently verified targets. Option 1 is the original dual-v1.0.1 image byte-for-byte; option 2 is V7. The V6 release and its separate updater are not overwritten.

### The two menu options

| Option | Target | Behaviour |
| --- | --- | --- |
| `1` | Dimming-Auto dual-v1.0.1 (original release) | Exactly the original released image. It skips the 40:01 brightness drop and selects the brighter HDR Auto panel profile. |
| `2` | HDR Auto Fix V7 | Based on V6. HDR Auto's panel-native white-point description is set to D65 x, y = 0.3127, 0.3290. All seven fallback gamma tables are restored individually to their own factory bytes, while V6's forced-fallback branch and HDR Auto colour-path call remain active. |

The default factory fallback gamma table is linear: output code = 16 × input code for all 1,024 entries. The other six tables are panel-configuration-specific factory tables, not copies of that linear table. V7 restores each one separately.

V7 does **not** change TMO, Hard Clip, Panel Peak, HDR Game's white point, or the fixed Photo/Movie/Game/TB400 gamma tables. D65 here describes the numeric firmware parameter; the final optical white point still requires instrument measurement.

### Supported sources and switching

Both targets accept exact images of the factory firmware, dimming-only repair, dual-v1.0.1, Gamma V2, V3, V4, V5, V6, and V7. An unknown fingerprint is rejected before erase. Selecting the already installed target performs no write.

| Installed source | Sectors erased for dual | Sectors erased for V7 |
| --- | ---: | ---: |
| Factory | 3 | 6 |
| Dimming-only | 3 | 6 |
| dual-v1.0.1 | Already installed | 5 |
| Gamma V2 | 4 | 5 |
| V3 | 5 | 7 |
| V4 | 6 | 7 |
| V5 | 7 | 6 |
| V6 | 6 | 4 |
| V7 | 5 | Already installed |

This includes V6 → V7, V6 → dual, V7 → dual, and dual → V7. To switch versions, run the same selectable EXE again and choose the other option.

### Integrity and verification

| Deliverable | SHA-256 |
| --- | --- |
| `Lenovo-27UD10-HDR-Select-V7.exe` | `c75a6714508978803c34fac5e614b4da9570e505396bb717402add729a1ec75a` |
| Bundled original `firmware-dual-v1.0.1.bin` | `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6` |
| Bundled `firmware-v7.bin` | `d2d88198a2f9a05f6cb7b5a441f15ca9fe0d35136411ffcd13d5d495f5071799` |

- The Python 3.12 packaged EXE passes both target self-tests, bundled license checks, and all 18 source/target offline reference checks.
- All 36 source × target × check/apply simulations pass through the production audit, erase, program, and readback code. A repeated V6 → V7 → dual → V7 → dual → V7 chain and unknown-source rejection without writes also pass.
- V7 passes the native boot inflater, anti-dimming, mode-dispatch, calibration-state, colour-path, and colour-temperature tests. End-to-end gamma tests execute the real firmware entry points and compare all 1,024 points in all three channels.
- **V7 and the selectable EXE have not been flashed to a physical monitor.** These results establish offline reproducibility and simulated behaviour, not physical display measurements or hardware flashing validation.
