# V12 selector for HDR Auto Fix V12

The [V12 build](../../docs/build-release.md#build-the-v12-selector) replaces V11 and bundles two selectable firmware targets:

1. **Dimming-Auto dual-v1.0.1** (original release)
2. **HDR Auto Fix V12** (V10 + disable the HDR10 `SC_BK1A` dark-lift curve across all HDR10 picture modes; see [HDR10 black-level analysis](../../docs/hdr-black-level.md) and [V12 handoff](../../docs/v12-handoff.md))

V11 was a selector-only release shipping V10 firmware (no `firmware-v11.bin` image was ever published), so this firmware image and its Windows selector are both named **V12**.

| File | Purpose |
| --- | --- |
| `build_v12.py` | Rebuilds V12 from exact V10 by patching `0x38EE94` (`b.beqi r7, 0x5, 0x38eeea` → `b.j 0x38eeea`), preserving DEFLATE length, and recomputing checksums |
| `gen_flash_select.py` | Rebuilds all 13 supported source images (factory through V10, plus V12) and generates `flash_select.py` |
| `flash_select.py` | Generated fingerprints and Flash update plans (29 audit sectors) |
| `launch_select.py` | Two-option menu (`Dual v1.0.1` / `HDR Auto Fix V12`), read-only audit, and `APPLY` confirmation |
| `build_exe_select.py` | Bundles `dual-v1.0.1` and `V12` into `Lenovo-27UD10-HDR-Select-V12.exe` |
| `verify_v12.py` | End-to-end AEON emulation of 5-mode HDR10 (`SC_BK1A` disabled in modes 0..4, V10 LUT/D65/RGBGain/profiles preserved), non-HDR10/DV controls, and boot check |
| `verify_flash_select.py` | Exercises all 52 source × target × check/apply paths in simulated SPI Flash plus multi-hop switching |
| `verify_isp.py` | Low-level `SimulatedIsp` 52-case matrix, 13 fault injections on `V10 → V12`, and device-tail preservation |
| `test_guards.py` | Regression tests for menu output, read-only messages, confirmation-change rejection, and journal failures |

### Build and verify

1. Follow [the offline procedure](../../docs/reproduce.md#reproduce-the-published-images-offline) at the repository root. Generate `src/v12/firmware-*.bin` before running the switching tests. Keep `archive/`, `src/v8/`, `src/v9/`, and `src/v10/` in place.
2. Use [the pinned V12 build](../../docs/build-release.md#build-the-v12-selector) for independent release reproduction. To package a local build with Windows x64 and PyInstaller after generation, run:

```powershell
python src/v12/build_exe_select.py
if ($LASTEXITCODE) { throw 'Packaging failed' }
.\src\v12\dist\Lenovo-27UD10-HDR-Select-V12.exe --self-test
if ($LASTEXITCODE) { throw 'Packaged self-test failed' }
.\src\v12\dist\Lenovo-27UD10-HDR-Select-V12.exe --target v12 --verify-reference .\src\v12\firmware-v10.bin
if ($LASTEXITCODE) { throw 'V10 reference check failed' }
```
