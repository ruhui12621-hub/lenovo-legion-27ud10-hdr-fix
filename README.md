# Lenovo Legion Pro 27UD-10 HDR firmware selector V11

> [!IMPORTANT]
> Flashing requires **Windows 10 or 11 x64, direct HDMI from a supported AMD GPU and a recognized firmware fingerprint**. Monitors with the same model name can differ. [Check the HDMI route](docs/backup.md#check-the-hdmi-route) · [Supported connections](docs/reproduce.md#firmware-and-gpu-compatibility)

> [!CAUTION]
> [Back up your monitor](docs/backup.md) before updating. Both options install modified firmware. The selector cannot save a backup or restore factory firmware. An interrupted flash can brick the monitor. Board-level recovery remains unverified. [Risks and warranty](docs/technical.md#risks-and-recovery)

**[Download V11 for Windows x64](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/hdrauto-v11/Lenovo-27UD10-HDR-Select-V11.exe)** · [Firmware options](#firmware-options) · [Release notes](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v11) · [SHA-256](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/download/hdrauto-v11/SHA256SUMS.txt)

Both firmware options skip the timed brightness drop at **40:01** of stable HDR and use the brighter HDR Auto profile. Choose **`1` Dual v1.0.1** to keep factory color processing or **`2` HDR Auto Fix** for linear RGB lookup tables and a D65 white-point setting in HDR10 Auto and TB400.

**V11 updates the Windows selector and leaves both firmware images unchanged.** If your monitor already has the option you want, you can skip this update.

[Quick start](#quick-start) · [Verify the download](#integrity-and-verification) · [Choose firmware](#firmware-options) · [Gain timeline](#gain-timeline)

## Documentation

| Task | Start here | Details and evidence |
| --- | --- | --- |
| Check a monitor or backup | [Compatibility](docs/reproduce.md#firmware-and-gpu-compatibility) · [Backup guide](docs/backup.md) | [Entering ISP / 进入 ISP](docs/isp.md) · [Interpret the journal](docs/isp.md#exit-and-journal) |
| Investigate dimming without flashing | [Factory menu and prior tests](docs/research-record.md#previously-tested-dimming-controls) | [HDR 拦截与计时器清零](docs/research-record.md#hdr-gating-by-vcp-command) · [HDRReset timing](docs/research-record.md#hdrreset-vcp-and-alternative-leads) |
| Trace firmware behavior | [Technical notes](docs/technical.md) · [Factory image](research/reference/README.md) | [Research scripts by topic](research/README.md) · [HDR10 模式对照](docs/v10-handoff.md#hdr10-mode-evidence) · [HDR Auto color path](docs/hdr-auto-fix.md#root-cause-of-the-hdr-auto-yellow-cast) |
| Understand the 420-nit setting | [HDR10 MaxLum and Hard Clip](docs/hdr-auto-fix.md#hdr10-maxlum-and-hard-clip) · [参数来源与曲线选择](docs/v10-handoff.md#maxlum-与-hard-clip) | [Offline curve tests](research/verify_hdr10_maxlum.py) |
| Rebuild or verify a release | [Reproduce the images offline](docs/reproduce.md) · [Build V11](docs/build-release.md#build-the-v11-selector) | [Source map](src/README.md) · [Earlier releases](archive/README.md) |
| Adapt to a new GPU or firmware | [Driver interface](docs/isp.md#porting-a-driver) · [Tool map](tools/README.md) | [移植与交叉验证](docs/dual-verification-workflow.md) · [Lenovo and MSI comparison](docs/mst9u6-comparison.md) · [Peak 1000 与 EOTF Boost](docs/mst9u6-comparison.md#peak-1000-and-eotf-boost) · [Knee Ratio 曲线](docs/mst9u6-comparison.md#knee-ratio-with-two-zero-fields) · [黑场与增益](docs/mst9u6-comparison.md#boost-history-and-gain-writes) |

## What’s new in V11

The selector shows the detected source, target, display fingerprint and exact sector order. After confirmation it rechecks the [route and plan](docs/isp.md#what-v11-verifies), then reports read progress and verified sectors. You can also [check the full prefix or an existing backup](#supported-sources-and-switching) without writing.

## Quick start

1. Disconnect other identical displays and close monitor-control apps. [Verify the download](#integrity-and-verification) and [save a backup](docs/backup.md). Keep the same monitor, HDMI port and GPU throughout the update.
2. Open `Lenovo-27UD10-HDR-Select-V11.exe` and [choose a firmware option](#firmware-options). Selecting `1` or `2` starts a read-only check. The screen may briefly go blank.
3. Review the proposed update. If the checked data already matches your selection, V11 exits without writing. Otherwise, press Enter to exit or type `APPLY` to confirm the displayed plan.
4. Keep power and HDMI connected until **UPDATE COMPLETE**. The message `100% read` marks the end of a read operation. Writing and verification can still be in progress.

### Supported sources and switching

V11 recognizes [12 source builds](docs/reproduce.md#firmware-and-gpu-compatibility). Switching between the two menu options rewrites five 4 KiB sectors in either direction. Before any erase, V11 verifies the first **1,908,736 bytes** of Flash.

Run one command in PowerShell from the download folder. Choose a target when prompted or add `--target dual` or `--target v10`. The target name follows the firmware version.

| V11 command | Monitor access | Scope |
| --- | --- | --- |
| `.\Lenovo-27UD10-HDR-Select-V11.exe --check-backup .\backup.bin` | None | [Check your existing 8 MiB file](docs/backup.md#verify-an-existing-backup) by prefix and report tail differences. |
| `.\Lenovo-27UD10-HDR-Select-V11.exe --check` | Read-only ISP | Read 26 sectors twice and identify the proposed changes. |
| `.\Lenovo-27UD10-HDR-Select-V11.exe --check-full` | Read-only ISP | Also verify the full prefix, even if the target appears installed. |

Both live checks may briefly interrupt the display. If a check fails, see [ISP stages and logs](docs/isp.md#exit-and-journal).

## Firmware options

| Feature | `1` Dual v1.0.1 | `2` HDR Auto Fix |
| --- | --- | --- |
| Timed HDR dimming | Skips the gain reduction at 40:01 | Same as Dual |
| HDR Auto brightness | Uses panel profile `0` instead of `1` | Same as Dual |
| Panel calibration in HDR10 Auto | Keeps factory selection based on the panel record | Selects static gamut and 1D LUT data (skips calibration RAM load; per-unit RGB gain is already gated off by `0x5787B9 == 0` in ordinary HDR10) |
| HDR Auto panel white point | Uses a valid panel record or the factory fallback | Sets the panel descriptor to **D65 (0.3127, 0.3290)** |
| HDR10 Auto panel LUT | Keeps factory tables | Uses three linear table copies (`16 × x`) |
| Dolby Vision calibration and fallback | Keeps factory behavior | Keeps factory behavior |

The [standalone Dual v1.0.1 updater](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/dual-v1.0.1) remains available. Use V11 to switch between the two options.

**TB400 shares the panel initialization path with HDR Auto.** With option `2`, HDR Auto Fix preserves TB400's brightness profile `1` and fixed preset Gamma tables. With a valid simulated panel record, TB400 switches from per-unit calibration to the static gamut descriptor and static panel LUT (per-unit RGB gain is already gated off in ordinary HDR10 by `0x5787B9 == 0`). [Mode comparison](#hdr10-picture-modes-with-hdr-auto-fix) · [Color path and gate analysis](docs/hdr-auto-fix.md#root-cause-of-the-hdr-auto-yellow-cast) · [Branch control experiment](research/verify_hdr10_modes.py)

These results describe firmware settings and simulated writes. Measuring the panel’s actual white point, peak luminance, EOTF and sustained brightness requires instruments.

## Integrity and verification

[GitHub Actions](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/actions/runs/52233040356) rebuilt and published V11 from the [`hdrauto-v11` tag](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/tree/hdrauto-v11). An independent Windows build from [the same commit](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/commit/401359ee539212419d03b0a62e944c3e7dfe650b) matched the downloaded EXE byte for byte (10,118,566 bytes). The updated Dual menu explains both brightness changes. Both firmware images are unchanged.

| V11 file | SHA-256 |
| --- | --- |
| Windows selector EXE | `d8eeec8b194789aeae798f99477c2d5bae80aae276e7e6a845ccfec969bb003d` |
| Option 1 · Dual v1.0.1 (8 MiB) | `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6` |
| Option 2 · HDR Auto Fix (8 MiB) | `3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92` |

To check the download and test both bundled images without contacting a monitor, run these commands in PowerShell. Compare the first result with the EXE hash above before running the second command.

```powershell
Get-FileHash -Algorithm SHA256 .\Lenovo-27UD10-HDR-Select-V11.exe
.\Lenovo-27UD10-HDR-Select-V11.exe --self-test
```

## What changes after 40 minutes

In the HDR Photo and HDR TB400 simulations, the original firmware starts at **1023**, first drops to **1019 at 40:01**, and reaches **578 at 41:51**. The patched firmware holds **1023** throughout the same timed test. The shared gain writer still works. [Normal HDR can reject a VCP brightness request before it reaches that writer](docs/research-record.md#commands-rejected-at-entry).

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

Both images skip the timer call at `0x38190F` and keep the writer for register `0x005E`. The [runtime checkpoints](docs/technical.md#function-chain-and-register) separate gain, profile, LUT and white point. See [VCP gating](docs/research-record.md#hdr-gating-by-vcp-command) for the different effect of reapplying an HDR preset on factory firmware.

## HDR10 Auto and Gamma

### HDR10 Auto trace

Option `2` loads three copies of the factory linear table. In the [HDR10 Auto replay](docs/technical.md#hdr10-auto-trace), all 3,072 entries matched `16 × x`. Option `1` keeps factory color processing.

### HDR10 picture modes with HDR Auto Fix

**Photo, Movie and Game reload their factory presets.** All five modes first write `16 × x` to the same LUT in this [HDR10 simulation](#hdr10-auto-trace). Modes 1–3 then clear it and write another 3,072 entries. For Game, the three values at input 512 change from 8192 to 7480.

| Mode comparison | Auto | Photo | Movie | Game | TB400 |
| --- | --- | --- | --- | --- | --- |
| Panel profile `0x001E`, factory | 1 | 0 | 0 | 0 | 1 |
| Panel profile `0x001E`, HDR Auto Fix | 0 | 0 | 0 | 0 | 1 |
| Panel white xy (`r4`) | D65 | 0.3265, 0.3310 | 0.3265, 0.3310 | 0.3265, 0.3310 | D65 |
| Mapping target xy (`r5`) | D65 | D65 | D65 | D65 | D65 |
| LUT at `0xC23840` | Linear | Photo preset | Movie preset | Game preset | Linear |
| Values at input 512 | 8192 / 8192 / 8192 | 9188 / 9188 / 9188 | 8624 / 8240 / 8240 | 7480 / 7480 / 7480 | 8192 / 8192 / 8192 |

The matrix takes two white points. In this test, Game uses `(0.3265, 0.3310)` for the panel and D65 `(0.3127, 0.3290)` for the target. Forcing the native-white branch in emulator memory changes the target to the panel value. Neither parameter measures the light emitted by the display.

The LUT rows show memory when the detector returns. TB400 did not load its saved Gamma slot during this call. Later settings changes are outside the test.

[Five-mode replay](research/verify_hdr10_presets.py) · [Saturation, preset tables and Dolby Vision](docs/technical.md#preset-gamma-and-saturation)

## Reverse engineering and verification

### Deployed changes in SPI Flash

Factory → HDR Auto Fix changes [six Flash sectors](docs/technical.md#deployed-changes-in-spi-flash). Factory → Dual changes [three](docs/technical.md#dual-v101-flash-bytes). For the launcher checks, see [how V11 identifies a source](docs/isp.md#what-v11-verifies).

### Changes in the decompressed AEON code

The [instruction comparison](docs/technical.md#changes-in-the-decompressed-aeon-code) shows the two brightness edits shared by both images and the additional calibration change in option `2`.

### Firmware compression layout

The [Flash and RAM map](docs/research-record.md#firmware-map-and-patch) identifies the uncompressed prefix, DEFLATE stream and footer. The [offline builder](docs/research-record.md#how-the-offline-builder-works) preserves the compressed length.

### Decompress and rebuild offline

From a clean checkout run `python research/verify_dual_audit.py` with Python 3.12. It reconstructs HDR Auto Fix in memory if absent. See [rebuild both targets and verify switching](docs/reproduce.md#reproduce-the-published-images-offline) for the full procedure. No GPU or monitor is required.

## AI development tools

Start with [AGENTS.md](AGENTS.md) for prior-work checks and the [analysis workflow](docs/firmware-analysis.md) for a verified native export. The [AEON R2 decompiler](tools/aeon-decompiler/README.md) reads decoded runtimes. [Patchkit](tools/aeon-patchkit/README.md) handles extraction, assembly, repacking and differential simulation.

## License

The original program code is available under the [BSD Zero Clause License (0BSD)](LICENSE). You are welcome to use, copy, modify, and redistribute it for any purpose, including commercial use, without attribution.

The bundled AEON tools and instruction table retain their upstream licenses. The 0BSD grant covers this project's original software. Vendor firmware and third-party components retain their own terms. [AEON license notices](research/vendor/aeon/README.md)
