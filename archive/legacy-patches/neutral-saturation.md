# HDR six-axis neutral saturation

[Back to the source archive](README.md)

This separate firmware update sets all six saturation values to **50** in HDR Photo, Movie, and Game. It requires the exact Flash range from the installed HDR dimming repair. The existing dimming bypass stays in the resulting image. The saturation update leaves hue controls, Gamma LUTs, panel luminance profiles, and panel gain in place. TB400 keeps its per-input saturation settings in ordinary HDR.

## Check the monitor

This updater requires Windows x64 and direct HDMI from an AMD GPU on the [supported ADL route](../../docs/backup.md#check-the-hdmi-route). Close HDRReset and other monitor tools first. The following command audits the live Flash and can briefly interrupt the display during ISP exit.

```powershell
.\Lenovo-27UD10-HDR-Neutral-Saturation.exe --check
```

Double-clicking the EXE runs the same read-only check. Press Enter to exit or type **APPLY NEUTRAL** to start a new session with the full pre-write audit. A mismatch stops before erase. Flashing can brick the monitor if the write is interrupted or fails. Keep the PC and monitor powered and HDMI connected. If the updater asks you to keep them connected, save the journal before taking further action. See the [project's risks and recovery notes](../../docs/technical.md#risks-and-recovery).

## Patch and verification

The patch changes the saturation copy at decoded address `0x38DB5A` from `10 E7 00` (`b.lbz r7,0(r7)`) to `50 E0 32` (`b.ori r7,r0,0x32`). Only the three selected HDR presets reach this copy. The separate hue copy remains in the same loop.

The DEFLATE rewrite re-encodes a 738-byte decoded window into its original 3,783-bit span. It changes 395 stored compressed bytes and eight CRC32 bytes. The updater checks thirteen target and guard sectors twice, then verifies the SHA-256 of the live `0x000000–0x1D1FFF` range against the known dimming-patched input. It rewrites sectors `0x14B000`, `0x1D0000`, and `0x010000` in that order. It verifies the erased sector and neighbors, the programmed pages, and the final audited sectors before ISP exit.

From the repository root, run the following in PowerShell with Python 3.12. These commands work offline using the [included reference image](../../research/reference/README.md).

```powershell
$reference = '.\research\reference\original-8m.bin'
py -3.12 archive/legacy-patches/mst9u6_hdr_neutral.py $reference
py -3.12 archive/legacy-patches/verify_neutral_hdr.py $reference --native
py -3.12 archive/legacy-patches/mst9u6_test_flash.py $reference
```

The SHA-256 of the full reference image after both updates is `7935e79c6d5edb2ad88445f3fbd6559bdf0c28d1c8a817ebceb396fba828161c`. The offline builder can also accept the exact 8 MiB dimming-patched image. The AEON harness verifies saturation, hue, gain, the dimming threshold, and native boot decompression. The Flash model verifies installation, repeat runs, and failures.

The live update journal from one monitor records the expected pre-write SHA-256, successful readback of all 13 audited sectors, and the same EDID after ISP exit. The patch was successfully installed on one physical Lenovo Legion Pro 27UD-10 monitor.

To build a Windows EXE, use the [pinned build environment and bundled notices](build-dimming-release.md) with this source checkout and the following entry point.

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --onefile --console --noupx `
    --name Lenovo-27UD10-HDR-Neutral-Saturation --add-data ".\licenses:licenses" .\archive\legacy-patches\launch_mst9u6_neutral.py
```
