# Lenovo Legion Pro 27UD-10 HDR dimming firmware repair

This tool **writes a persistent patch to the monitor's SPI Flash** to skip the routine that lowers HDR brightness after about 40 minutes. HDRReset sends display-control commands from Windows while the monitor is running.

> [!CAUTION]
> **Unofficial firmware flashing can brick the monitor.** The app has no automatic backup or recovery. A failed or interrupted write can leave the monitor unable to start, and recovery may require board-level service. Damage caused by the modification may affect warranty coverage. [Risks and recovery](docs/technical.md#risks-and-recovery) · [Lenovo warranty information](https://iknow.lenovo.com.cn/detail/431230)

> [!IMPORTANT]
> **Only one verified firmware build is supported.** To flash, the monitor's checked 1.82 MiB Flash range must match the reference exactly by SHA-256. Even another 27UD-10 can have different firmware. Any mismatch stops the program before erase, so compatibility may be limited to a subset of units. [Verified Flash range and hashes](docs/technical.md#image-hashes)
>
> **Requires 64-bit Windows and direct HDMI from an AMD GPU.** NVIDIA and Intel display outputs are unsupported. The repair uses fixed AMD driver indices (`adapter=0`, `display=4`). [Check the HDMI route](docs/backup.md#check-the-hdmi-route)

[Download Lenovo-27UD10-HDR-Fix.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/v0.2.0/Lenovo-27UD10-HDR-Fix.exe) · [Release and download checksum](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/v0.2.0)

## Quick start

1. **Open the app.** Close HDRReset and other monitor control apps. Double-click the EXE. No backup file is required.
2. **Wait for `Read-only check passed.`** The app reads ten Flash sectors twice and matches them against the reference. The display may go dark or reinitialize.
3. **Choose whether to flash.** Press Enter to exit. If you accept the risk, type `APPLY` and press Enter. Before the first erase, the app checks the SHA-256 of the whole 1.82 MiB region covered by the firmware checksums and nearby guard sectors. This pass can take several minutes. Keep the PC and monitor powered and the HDMI cable connected until the app finishes.

| What you see | What it means |
| --- | --- |
| `The ten audited Flash sectors already match the repair.` | The checked sectors match the installed patch. There is nothing to flash. |
| `Programming and sector readback passed.` | The app wrote the patch and read it back successfully. |
| `Stopped.` | Save the log at the path shown after `Journal:`. If the app says `Keep the monitor powered and connected`, leave power and HDMI connected. Do not rerun the app or restart the monitor until the log has been reviewed. |

The download is a single executable with Python bundled. Logs are saved in `%LOCALAPPDATA%\Lenovo27UD10HDRFix\logs`. An [optional full Flash backup](docs/backup.md) is a separate procedure and cannot guarantee recovery.

**Reproduce the research offline.** The main branch includes the exact original 8 MiB image. [Run the offline checks](#decompress-and-rebuild-offline) · [Reference firmware and read-only reader](research/reference/README.md)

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

The table shows the bytes stored in the final Flash image, including each CRC32 field in its stored byte order.

| SPI Flash offsets | Original → patched bytes | Meaning |
| --- | --- | --- |
| `0x010014–0x010017` | `C9 3B DC E6` → `46 2C 3A 0C` | Main image CRC32, stored little-endian. Its value changes from `0xE6DC3BC9` to `0x0C3A2C46`. |
| `0x145983–0x145998` | 22-byte sequence below | Same-length DEFLATE rewrite that encodes the instruction change in the next section. |
| `0x1D0C40–0x1D0C43` | `81 67 08 74` → `28 FC FD B3` | Package CRC32, stored big-endian. It covers the updated main image and its checksum field. |

```text
0x145983 original  2D 47 3C 7F 31 38 B2 E3 88 B1 54 B4 F6 E6 62 4D 57 96 8A CF 1F E6
0x145983 patched   AD 9E D4 93 C1 CD CD 71 C4 58 2A 5A 7B 73 B1 A6 2B 4B 05 5E 2E E4
```

The images differ by **30 stored bytes** across three 4 KiB sectors. The updater erases and rewrites those sectors because some changed bits must go from `0` to `1`. [Checksum coverage and write checks](docs/technical.md#repair-design)

#### Changes in the decompressed AEON code

After decompression, the original and patched images differ at just one four-byte instruction.

| AEON runtime address | Original bytes | Patched bytes |
| --- | --- | --- |
| `0x38190F` | `E4 00 71 DE` (`b.jal 0x3851FE`) | `80 01 80 01` (two NOPs) |

The original instruction calls the timed dimming routine at `0x3851FE`. The two replacement NOPs skip that call and let the handler continue at `0x381913`.

### Firmware compression layout

The main firmware image occupies Flash `[0x040080, 0x1A0C22)`. In the table, the end of each range is exclusive.

| Flash range or field | Contents | What the loader uses |
| --- | --- | --- |
| `[0x040080, 0x0CEAF8)` | Uncompressed prefix, `0x8EA78` bytes | Loads at AEON address `0x200000`. |
| `0x0411C7` inside the prefix | `BE AD DE` compression marker | The 32-bit little-endian fields at `0x0411CA` and `0x0411CE` give the main image length `0x160BA2` and the prefix length `0x8EA78`. |
| `[0x0CEAF8, 0x1A0C1C)` | Raw DEFLATE stream, 860,452 bytes | Expands to 2,054,576 bytes beginning at AEON address `0x28EA78`. |
| `[0x1A0C1C, 0x1A0C22)` | Footer `B0 59 1F 00 DB 6B` | The first four bytes encode the decoded length `0x1F59B0` in little-endian order. The patch keeps all six bytes. |

### Decompress and rebuild offline

Use Python 3.12 with the Windows `py` launcher. Open PowerShell in a folder where you want to put the checkout. The first three lines use Git. With the source ZIP, extract it, open PowerShell in the extracted folder, and start at `$reference`. [Python installer](https://www.python.org/downloads/release/python-31210/) · [Source ZIP](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/archive/refs/heads/main.zip)

The tests use the [included original 8 MiB reference](research/reference/README.md) and Python's standard library. They run without a monitor, AMD driver, or `pip install`. Each run puts its outputs in a new `offline-*` folder.

```powershell
git clone --branch main https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix.git
if ($LASTEXITCODE -ne 0) { throw 'Could not clone the repository.' }
Set-Location .\lenovo-legion-27ud10-hdr-fix

$reference = '.\research\reference\original-8m.bin'
if ((Get-FileHash -LiteralPath $reference -Algorithm SHA256).Hash -ne 'aa4284d0e4117760b77be1b2447a08244858262a7c9475f52fe966c3dab3fafc') {
    throw 'Use the exact original 8 MiB image from this checkout.'
}
$out = (New-Item -ItemType Directory ('offline-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff')) -ErrorAction Stop).FullName
$candidate = Join-Path $out 'candidate.bin'

py -3.12 research/extract_regions.py $reference (Join-Path $out 'extracted')
if ($LASTEXITCODE -ne 0) { throw 'Firmware extraction failed.' }
py -3.12 research/deflate_local.py $reference
if ($LASTEXITCODE -ne 0) { throw 'DEFLATE verification failed.' }
py -3.12 mst9u6_hdr_repair.py build $reference --candidate $candidate --audit (Join-Path $out 'build-report.json')
if ($LASTEXITCODE -ne 0) { throw 'Candidate build failed.' }
py -3.12 research/trace_gain_path.py $reference
if ($LASTEXITCODE -ne 0) { throw 'I²C trace failed.' }
py -3.12 research/verify_runtime.py $reference $candidate --report (Join-Path $out 'runtime-results.json')
if ($LASTEXITCODE -ne 0) { throw 'Runtime simulation failed.' }
py -3.12 research/verify_boot.py $reference $candidate --native --entry 0x257B --case candidate --report (Join-Path $out 'native-boot-results.json')
if ($LASTEXITCODE -ne 0) { throw 'Native boot simulation failed.' }
```

The candidate SHA-256 should be `1c18c9a00f2d1a3386bd41a1b46f1622ed48a5df7d299559647c4a819423df46`. In `runtime-results.json`, each HDR preset should show 111 timed writes on the original and zero on the patch. The native boot check can take a few minutes. In `native-boot-results.json`, look for `full_runtime_verified: true`, `bytes_inflated: 2054576`, and `handoff: 0x200100`. The modeled single-image path can log `CRC32 of dual image merge.bin FAIL` before continuing with the original bank layout. [Loader controls](docs/research-record.md#loader-controls)

#### How the offline builder works

1. **Extract and decompress.** Slice the Flash dump from `0x0CEAF8` up to `0x1A0C1C` and use raw DEFLATE mode with `zlib.decompressobj(wbits=-15)`. Verify that the decoder reaches the end of the stream, consumes the full slice, and produces the length stored in the footer. Prepend the uncompressed prefix to recover the image loaded at `0x200000`. The [extraction script](research/extract_regions.py) saves that combined image as `aeon-loaded-at-0x200000.bin`.
2. **Edit the decoded instruction.** Within the decompressed stream, runtime address `0x38190F` is at offset `0x0F2E97` from `0x28EA78`. Replace `E4 00 71 DE` with `80 01 80 01` at that offset.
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

[ADL transport and reader](mst9u6_hdr_repair.py) · [Guarded writer with erase and readback checks](mst9u6_flash.py)

[Technical notes](docs/technical.md) · [Research handoff and extended tests](docs/research-record.md) · [Build the Windows release from source](docs/build-release.md)

## License

The original program code is available under the [BSD Zero Clause License (0BSD)](LICENSE). You are welcome to use, copy, modify, and redistribute it for any purpose, including commercial use, without attribution.

The bundled AEON tools and instruction table retain their upstream licenses. The 0BSD grant covers this project's original software. Vendor firmware and third-party components retain their own terms. [AEON license notices](research/vendor/aeon/README.md)

---

## HDR saturation filter test table

Values come from the original firmware and its AEON simulation. Saturation is shown on the firmware's 0–100 scale, with **50** as neutral. The six axes are listed in firmware call order. [Reference firmware](research/reference/README.md)

### HDR without Dolby Vision

| Parameter | HDR Photo | HDR Movie | HDR Game | TB400 |
| --- | --- | --- | --- | --- |
| Saturation 1 | 78 | 83 | 95 | 50 |
| Saturation 2 | 40 | 65 | 50 | 50 |
| Saturation 3 | 45 | 60 | 62 | 50 |
| Saturation 4 | 55 | 78 | 60 | 50 |
| Saturation 5 | 68 | 60 | 60 | 50 |
| Saturation 6 | 78 | 83 | 99 | 50 |
| RGB Gamma LUT addresses (channel order unknown) | `0x267410` / `0x267C10` / `0x268410` | `0x268C10` / `0x269410` / `0x269C10` | `0x26A410` / `0x26AC10` / `0x26B410` | — |
| Gamma at input code 256 | 4840 / 4840 / 4840 | 4420 / 4132 / 4132 | 3564 / 3564 / 3564 | — |
| Gamma at input code 512 | 9188 / 9188 / 9188 | 8624 / 8240 / 8240 | 7480 / 7480 / 7480 | — |
| Gamma at input code 768 | 13032 / 13032 / 13032 | 12611 / 12324 / 12324 | 11756 / 11756 / 11756 | — |
| Panel luminance profile `0x001E` | 0 | 0 | 0 | 1 |
| Panel gain `0x005E` | 1023 | 1023 | 1023 | 1023 |

TB400 reads saved per-input saturation settings. The first table shows the firmware reset default. A dash means this path loads no preset-specific Gamma LUT. Each listed LUT has 1024 entries.

### Dolby Vision by base preset

| Parameter | HDR Photo | HDR Movie | HDR Game | TB400 |
| --- | --- | --- | --- | --- |
| Saturation, all six axes | 50 each | 50 each | 50 each | 50 each |
| Final Gamma source | Shared calibration | Shared calibration | Shared calibration | Shared calibration |
| Final Gamma at input code 512, using the firmware default | 8192 / 8192 / 8192 | 8192 / 8192 / 8192 | 8192 / 8192 / 8192 | 8192 / 8192 / 8192 |
| Panel luminance profile `0x001E` | **0** | **0** | **0** | **1** |
| Panel gain `0x005E` | 1023 | 1023 | 1023 | 1023 |

The second table covers the tested Dolby software HDR path. Initial HDR setup can load the Photo, Movie, or Game LUT from the first table. Later Dolby setup calls `0x37D200` → `0x293655` → `0x29D2B3`, which clears and reloads the same Gamma RAM starting at `0xC23840`. The loader reads shared calibration data and uses the firmware default if the data fails validation. In the default test, all 3,072 final entries matched across the four presets. Each channel followed `output = 16 × input code`.

With HDR active, `0x380CF6` selects panel profile `0` for Photo, Movie, and Game and profile `1` for TB400. The author observed Photo, Movie, and Game looking brighter than TB400 with Dolby Vision. Physical luminance was unmeasured.

---

## HDR neutral-saturation firmware repair

**Requires the exact firmware with the dimming repair already installed, plus 64-bit Windows and direct HDMI from an AMD GPU.** [Supported HDMI route](docs/backup.md#check-the-hdmi-route)

[Download Lenovo-27UD10-HDR-Neutral-Saturation.exe](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/neutral-saturation-v0.1.0/Lenovo-27UD10-HDR-Neutral-Saturation.exe) · [Release and download checksum](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/neutral-saturation-v0.1.0)

This second firmware update sets all six saturation axes to **50** in HDR Photo, Movie, and Game. It preserves the dimming bypass, hue values, Gamma LUTs, and panel brightness settings. TB400 uses its own saturation settings in ordinary HDR.

Double-click the EXE for a read-only audit. Press Enter to exit, or type `APPLY NEUTRAL` to begin the pre-write checks. Firmware flashing can brick the monitor if the write fails or is interrupted. Keep power and HDMI connected throughout the update. [Usage and offline verification](docs/neutral-saturation.md) · [Risks and recovery](docs/technical.md#risks-and-recovery)

### Changes in decoded code

The shared preset routine at `0x38DA6F` copies a saturation value for each of the six axes. For Photo, Movie, and Game, the patch supplies `0x32` (decimal `50`) at the copy site. The next instruction stores that value, and the separate hue copy still runs.

| AEON address | Before | After |
| --- | --- | --- |
| `0x38DB5A` | `10 E7 00` · `b.lbz r7,0(r7)` | `50 E0 32` · `b.ori r7,r0,0x32` |

| Preset | Original saturation values in firmware call order | Patched values |
| --- | --- | --- |
| HDR Photo | `78, 40, 45, 55, 68, 78` | `50, 50, 50, 50, 50, 50` |
| HDR Movie | `83, 65, 60, 78, 60, 83` | `50, 50, 50, 50, 50, 50` |
| HDR Game | `95, 50, 62, 60, 60, 99` | `50, 50, 50, 50, 50, 50` |

### Changes deployed to SPI Flash

The comparison starts from the dimming-patched image. The re-encoder fits a 738-byte decoded window into the original 3,783-bit span. The compressed stream remains 860,452 bytes and the Flash layout stays fixed.

| SPI Flash offsets | Installed dimming repair → neutral-saturation update | Purpose |
| --- | --- | --- |
| `0x010014–0x010017` | `46 2C 3A 0C` → `47 E8 DE 6F` | Main image CRC32, little-endian |
| `0x14B7D8–0x14B96D` | 395 bytes change in this 406-byte window | Same-length DEFLATE rewrite containing the three decoded instruction bytes |
| `0x1D0C40–0x1D0C43` | `28 FC FD B3` → `18 DB 1C E0` | Package CRC32, big-endian |

The updater checks 13 sectors twice, then verifies the SHA-256 of the whole `0x000000–0x1D1FFF` range before erasing. It rewrites `0x14B000`, `0x1D0000`, then `0x010000`. It verifies each programmed page and all 13 audited sectors before ISP exit. [Exact compressed bytes and fingerprints](mst9u6_hdr_neutral.py)

The firmware's own inflater decoded all 2,054,576 runtime bytes and reached `0x200100` in the boot simulator. On one physical monitor, the update completed with all 13 sectors verified on readback and the same EDID present after ISP exit. The owner reported normal operation after the update. [Reproduce the checks](docs/neutral-saturation.md#patch-and-verification)
