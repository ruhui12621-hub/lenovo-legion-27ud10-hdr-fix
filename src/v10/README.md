# Historical V11 selector for HDR Auto Fix V10

> Superseded by [V12 (`src/v12/`)](../v12/README.md). Retained so older builders and `src/test_isp_routes.py` remain reproducible.

The historical [V11 release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/hdrauto-v11) kept the two firmware images from the original V10 release. This directory follows the firmware version.

1. **Dimming-Auto dual-v1.0.1** (original release)
2. **HDR Auto Fix V10** (strictly linear HDR10 1D LUT + D65 `0x25D138` white point + factory Dolby Vision / `0x293576` behavior)

| File | Purpose |
| --- | --- |
| `build_v10.py` | Rebuilds V10 from exact V9 by setting `0x25D156/0x25D15A` to D65 `(0.3127, 0.3290)` and recomputing checksums |
| `gen_flash_select.py` | Rebuilds all supported source images (factory through V10) and generates `flash_select.py` |
| `flash_select.py` | Generated fingerprints and Flash update plans |
| `launch_select.py` | Menu, read-only audit, and `APPLY` confirmation |
| `build_exe_select.py` | Bundles `dual-v1.0.1` and `V10` into `Lenovo-27UD10-HDR-Select-V11.exe` |
| `verify_v10.py` | End-to-end AEON emulation of HDR10 HDR Auto (`W = D65`, `RGBGain = 0`, `3×1024 = 16×x`) plus boot check |
| `verify_flash_select.py` | Exercises all 48 source × target × check/apply paths in simulated SPI Flash |

### Build and verify

1. Follow [the offline procedure](../../docs/reproduce.md#reproduce-the-published-images-offline) at the repository root. It covers the clean-tree audit, image generation, selector self-test, hashes and full regression suite. Generate before testing transitions. Keep the archived builders and models in place.
2. Use [`release/build-v11.ps1`](../../release/build-v11.ps1) for historical V11 reproduction, or [build V12](../../docs/build-release.md#build-the-v12-selector) for the current release. To package a local V11 build with Windows x64 and PyInstaller after generation, use the commands below.
3. For current live checks see [V12 command scope](../../README.md#supported-sources-and-switching) and [confirmation and exit](../../docs/isp.md#what-v12-verifies). For saved files see [prefix versus exact identity](../../docs/backup.md#verify-an-existing-backup).

```powershell
python src/v10/build_exe_select.py
if ($LASTEXITCODE) { throw 'Packaging failed' }
.\src\v10\dist\Lenovo-27UD10-HDR-Select-V11.exe --self-test
if ($LASTEXITCODE) { throw 'Packaged self-test failed' }
.\src\v10\dist\Lenovo-27UD10-HDR-Select-V11.exe --target v10 --verify-reference .\src\v10\firmware-v9.bin
if ($LASTEXITCODE) { throw 'V9 reference check failed' }
```
