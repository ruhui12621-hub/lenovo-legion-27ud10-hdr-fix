# Lenovo Legion Pro 27UD-10 HDR firmware patch

**HDR Auto Fix V10** skips the timed HDR brightness drop at **40:01**, selects the brighter panel profile for HDR Auto and sets its panel white-point descriptor to D65. In the [HDR10 Auto simulation](#hdr10-auto-trace), all 3,072 entries in the RGB lookup tables (LUTs) matched the linear target `16 × x`.

## Downloads

**V11 updates the selector.** Both firmware images are identical to those in the V10 release. If your preferred target is already installed, no reflash is needed.

| Windows x64 download | Firmware choices | Release notes and SHA-256 |
| --- | --- | --- |
| **[Download V11 selector](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/hdrauto-v11/Lenovo-27UD10-HDR-Select-V11.exe)** | Choose `2` for HDR Auto Fix V10 or `1` for Dual v1.0.1. | [V11 release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v11) · [SHA-256](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/hdrauto-v11/SHA256SUMS.txt) |
| **[Original V10 selector](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/hdrauto-v10/Lenovo-27UD10-HDR-Select-V10.exe)** | Choose **`2` for V10** or `1` for Dual v1.0.1. | [V10 release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v10) |
| **[Download original Dual v1.0.1](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/dual-v1.0.1/Lenovo-27UD10-HDR-Dimming-Auto.exe)** | Standalone updater with the two brightness fixes. To switch from V10 to Dual, use option `1` in the V11 selector. | [Dual v1.0.1 release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/dual-v1.0.1) |

> [!IMPORTANT]
> The Windows updaters require **64-bit Windows, direct HDMI from an AMD GPU and a supported firmware fingerprint**. Units with the same model name can differ. [Check the HDMI route](docs/backup.md#check-the-hdmi-route) · [Check compatibility](docs/reproduce.md#firmware-and-gpu-compatibility)

> [!CAUTION]
> These updaters install modified firmware. They cannot restore stock or save a backup. [Back up your own unit](docs/backup.md) before updating. An interrupted flash can brick the monitor. Board-level recovery remains unverified. [Risks and warranty](docs/technical.md#risks-and-recovery)

[V10 changes](#hdr-auto-fix-v10) · [Firmware paths](#function-chain-and-register) · [Offline verification](#decompress-and-rebuild-offline) · [AI development tools](#ai-development-tools)

## Quick start

1. Disconnect other identical displays and close monitor-control apps. Use the same monitor, HDMI port and GPU for the check and the update.
2. Open the downloaded EXE. In the V11 or V10 selector, choose `2` for V10 or `1` for Dual. The standalone Dual updater has one target.
3. Review the read-only check and proposed update. Type `APPLY` only if the target and plan are correct. Keep power and HDMI connected until verification finishes.

### Supported sources and switching

The **V11 selector** recognizes exact builds of the factory image, Dual v1.0.1 and V10. It can switch between V10 and Dual. Selecting the installed target skips writing. Before erasing, it verifies the first 1,908,736 bytes of Flash against the supported source fingerprint. [Source and target matrix](docs/v10-handoff.md#兼容范围与扇区数)

V11 uses the [new display transport architecture](src/README.md#display-routes). It checks the display route, EDID and write plan again after confirmation. It distinguishes reading from writing and shows each verified sector. Windows 10/11 x64 retains the AMD ADL route. Linux I²C is limited to read-only checks from source. The original V10 and Dual releases remain available.

[Build V11 independently](docs/build-release.md#build-the-v11-selector) · [Release workflow](.github/workflows/release-v11.yml)

## HDR Auto Fix V10

Choose **Dual v1.0.1** to keep factory color processing with both brightness fixes. Choose **V10** to add linear HDR10 Auto panel LUTs and a D65 white-point input.

| Feature | Original Dual v1.0.1 | V10 |
| --- | --- | --- |
| Timed HDR dimming | Skips the gain reduction at 40:01 | Same as Dual |
| HDR Auto brightness | Uses panel profile `0` instead of `1` | Same as Dual |
| Panel calibration in HDR10 Auto | Keeps factory selection based on the panel record | Selects static gamut and 1D LUT data and skips per-unit RGB gain |
| HDR Auto panel white point | Uses a valid panel record or the factory fallback | Sets the panel descriptor to **D65 (0.3127, 0.3290)** |
| HDR10 Auto panel LUT | Keeps factory tables | Uses three linear table copies (`16 × x`) |
| Dolby Vision calibration and fallback | Keeps factory behavior | Keeps factory behavior |

**TB400 shares the panel initialization path with HDR Auto.** V10 preserves TB400's brightness profile `1` and fixed preset Gamma tables. With a valid simulated panel record, TB400 switches from per-unit calibration to the static panel LUT and skips per-unit RGB gain. [Mode comparison](#hdr10-picture-modes-in-v10) · [Branch control experiment](research/verify_hdr10_modes.py)

These results describe firmware settings and simulated writes. V10's physical white point, peak luminance, EOTF and sustained brightness still need [instrument measurements](docs/technical.md#v10-measurement-record).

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

Use **AEON runtime addresses** for the code and RAM below. Results are from the 27UD-10 emulator fixtures.

| Behavior | Entry and decision | What to check |
| --- | --- | --- |
| Timed dimming | Tick `0x397165` sets the one-second flag `0x48AD6F`. Handler `0x3814E7` reaches `0x38190F`. | Factory calls `0x3851FE`. Dual and V10 resume at `0x381913`. [Timed writes to `0x005E`](#gain-timeline) fall from 111 to 0 in the 45:01 test. |
| Manual brightness | Setter `0x341E71` still reaches the shared panel writer `0x38142E`. | [Ordinary gain writes](docs/research-record.md#firmware-map-and-patch) to `0x005E` still work. |
| HDR Auto brightness profile | Selector `0x380CF6` branches at `0x380D3F`. Dual and V10 take `0x380D2E`. | [Panel register `0x001E`](research/verify_dual_audit.py) changes from profile 1 to 0 for Auto. TB400 keeps profile 1. |
| HDR10 Auto panel LUT | Start at `0x297497` with Auto selected (setting 0). Dispatcher `0x37EBB1` calls `0x37E825(win, 1)` at `0x37F0B9` for HDR10. | [Trace the RGB sources and writes](#hdr10-auto-trace). V10 matches the linear target at all 3,072 points in this test. |
| White point | `0x37BE5E` selects a static descriptor by picture mode. `0x3AB62C` prepares the [two matrix inputs](docs/v10-handoff.md#hdr10-mode-evidence). | At `0x3ABDBC` inspect both the panel (`r4`) and mapping target (`r5`) passed to `0x3A8C11`. |
| Preset Gamma reload | After panel setup, `0x37EA60` still calls `0x389D58`. Modes 1–3 call `0x38EDD1` at `0x37EB89`. | Track both `0x347B47` and `0x347B81`. [Read the LUT at detector return](#hdr10-picture-modes-in-v10). |

**Identify the input before tracing LUT writes.** Dolby Vision mode `0xC` can also write `0xC23840`, so start at `0x297497` rather than `0x37EE40` to preserve the mode decision.

The [full gain trace](docs/research-record.md#firmware-map-and-patch) covers gain RAM `0x48418A`, wrapper `0x341E4A`, scaling at `0x3DD694`, indirect dispatch through RAM `0x55018C` and the I²C transfer at `0x3503AF` to panel address `0x30`.

## HDR10 Auto and Gamma

### HDR10 Auto trace

The [HDR10 Auto replay](docs/v10-handoff.md#hdr10-auto-replay) starts at `0x297497` with synthetic HDR10 metadata, Auto selected, a valid panel record, cfg3, window 0, write mask 1 and inversion off.

| Stage | Checkpoints in execution order |
| --- | --- |
| Select | `0x29532C` requests the record via `0x293211`. On success, `0x2956CE` calls `0x29D4BC`, which returns 1. Both success and failure reach the static path at `0x2953DB`. |
| Load | `0x2952B4` reads R `0x20B5F0`, G `0x20B730` and B `0x20B870`. `0x3A88A6` receives the 960 bytes. |
| Write | `0x3A959C` selects `0x29D2B3`. `0x29CE18` builds the values. Capture the `0x3FFF` masked writes at `0x347B47` to `0xC23840 + channel × 0x800 + 2 × x`. |

The target is **`16 × x`** for each channel at every input code from 0 to 1023. V10 copies 320 bytes from factory address `0x203177` into each RGB slot and sets the panel white-point descriptor to D65. At runtime the loader reads the three slots, producing `8192 / 8192 / 8192` at input 512 with **0 of 3,072** values outside target.

### HDR10 picture modes in V10

**Photo, Movie and Game reload their factory presets.** All five modes first write `16 × x` to the same LUT in this [HDR10 simulation](#hdr10-auto-trace). Modes 1–3 then clear it and write another 3,072 entries. For Game, the three values at input 512 change from 8192 to 7480.

| Mode comparison | Auto | Photo | Movie | Game | TB400 |
| --- | --- | --- | --- | --- | --- |
| Panel profile `0x001E`, factory | 1 | 0 | 0 | 0 | 1 |
| Panel profile `0x001E`, V10 | 0 | 0 | 0 | 0 | 1 |
| Panel white xy (`r4`) | D65 | 0.3265, 0.3310 | 0.3265, 0.3310 | 0.3265, 0.3310 | D65 |
| Mapping target xy (`r5`) | D65 | D65 | D65 | D65 | D65 |
| LUT at `0xC23840` | Linear | Photo preset | Movie preset | Game preset | Linear |
| Values at input 512 | 8192 / 8192 / 8192 | 9188 / 9188 / 9188 | 8624 / 8240 / 8240 | 7480 / 7480 / 7480 | 8192 / 8192 / 8192 |

The matrix takes two white points. In this test, Game uses `(0.3265, 0.3310)` for the panel and D65 `(0.3127, 0.3290)` for the target. Forcing the native-white branch in emulator memory changes the target to the panel value. Neither parameter measures the light emitted by the display.

The LUT rows show memory when the detector returns. TB400 did not load its saved Gamma slot during this call. Later settings changes are outside the test.

[Decompiled paths and test conditions](docs/v10-handoff.md#hdr10-mode-evidence) · [Five-mode replay](research/verify_hdr10_presets.py) · [Saturation, preset tables and Dolby Vision](docs/technical.md#preset-gamma-and-saturation)

## Reverse engineering and verification

### Deployed changes in SPI Flash

From factory to V10, the updater changes six 4 KiB sectors. These are **Flash offsets** for the reference image.

| Sector | Contents |
| --- | --- |
| `0x010000` | Main image CRC32 at `0x010014` |
| `0x04B000` | Three 320-byte static tables at `0x04B670–0x04BA2F` inclusive |
| `0x09D000` | D65 coordinates at `0x09D1D6` (AEON `0x25D156` and `0x25D15A` in descriptor `0x25D138`) |
| `0x0D1000` | Compressed code for the panel calibration decision |
| `0x145000` | Compressed code for the two original Dual fixes |
| `0x1D0000` | Package CRC32 at `0x1D0C40` |

### Changes in the decompressed AEON code

| Runtime address | Factory | V10 |
| --- | --- | --- |
| `0x38190F` | `E4 00 71 DE` calls the dimming routine | `80 01 80 01` resumes at `0x381913` |
| `0x380D3F` | `20 C1 00` selects profile 1 for Auto | `20 C3 BC` selects profile 0 via `0x380D2E` |
| `0x2956CE` | `E4 1E 8D 14` calls `0x389D58` | `E4 00 FB DC` calls `0x29D4BC` to select the static path |

### Firmware compression layout

The uncompressed prefix starts at Flash `0x040080` and loads at AEON `0x200000`. The raw DEFLATE stream at `[0x0CEAF8, 0x1A0C1C)` expands to 2,054,576 bytes at `0x28EA78`. V10 preserves the stream length and the six-byte footer.

[Compression and local rewriting](docs/research-record.md#how-the-offline-builder-works) · [Original Dual byte changes](docs/technical.md#dual-v101-flash-bytes) · [AMD ADL commands](docs/technical.md#amd-adl-read-and-write-commands)

### Decompress and rebuild offline

Run from the repository root with Python 3.12 and assertions enabled. The audit uses the [bundled reference](research/reference/README.md) and decompresses the firmware on the host by default. If the generated V10 image is missing, the audit rebuilds it in memory. No GPU or monitor is required.

```powershell
py -3.12 research/verify_dual_audit.py
```

### Integrity and verification

- [V10 audit](research/verify_dual_audit.py) checks the factory and V10 image hashes, sector differences, decoded edits, panel LUT writes, boot handoff, profiles and timed dimming. Add `--native-boot --self-test-negative` to run the firmware inflater and a deliberately broken control.
- [V10 verifier](src/v10/verify_v10.py) runs panel initialization and LUT application separately. The [detector replay](docs/v10-handoff.md#hdr10-auto-replay) also checks the upstream input decision.
- [Flash simulation](src/v10/verify_flash_select.py) covers 48 source, target and check/apply combinations, repeated switching and unknown-source rejection.

[Reproduce the releases](docs/reproduce.md) · [V10 checksums](docs/v10-handoff.md) · [Emulator details](docs/research-record.md#how-the-firmware-runs-in-the-emulator)

## AI development tools

Start with [AGENTS.md](AGENTS.md) and the [tool map](tools/README.md) to see which tools to reuse, configure or adapt for another firmware build, monitor or GPU driver. The [zero-JDK AEON R2 decompiler](tools/aeon-decompiler/README.md) works on decoded runtimes. [Patchkit](tools/aeon-patchkit/README.md) handles extraction, assembly, repacking, differential simulation and transport adapters. Relocate the [27UD-10 checkpoints](#function-chain-and-register) before applying them to another build.

[Lenovo and MSI MST9U6 comparison](docs/mst9u6-comparison.md) · [Porting and verification workflow](docs/dual-verification-workflow.md) · [Build the Windows updater](docs/build-release.md) · [Source and tests](src/v10/README.md)

## License

The original program code is available under the [BSD Zero Clause License (0BSD)](LICENSE). You are welcome to use, copy, modify, and redistribute it for any purpose, including commercial use, without attribution.

The bundled AEON tools and instruction table retain their upstream licenses. The 0BSD grant covers this project's original software. Vendor firmware and third-party components retain their own terms. [AEON license notices](research/vendor/aeon/README.md)
