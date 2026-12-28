# V11 selector for HDR Auto Fix V10

The [V11 build](../../docs/build-release.md#build-the-v11-selector) keeps the two firmware images from the original V10 release. This directory follows the firmware version.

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

Run from the repository root with Python 3.12 and assertions enabled. The offline steps need no monitor. Keep the archive directories, which supply the older builders, calibration fixture and SPI model. Only the packaging step needs Windows x64 and PyInstaller (see [release build](../../docs/build-release.md)).

```powershell
py -3.12 src/v10/gen_flash_select.py
py -3.12 src/v10/verify_v10.py
py -3.12 src/v10/verify_flash_select.py
py -3.12 src/v10/verify_isp.py
py -3.12 src/v10/test_guards.py
py -3.12 src/test_isp_routes.py
py -3.12 research/verify_dual_audit.py --native-boot --self-test-negative
py -3.12 src/v10/build_exe_select.py
.\src\v10\dist\Lenovo-27UD10-HDR-Select-V11.exe --self-test
.\src\v10\dist\Lenovo-27UD10-HDR-Select-V11.exe --target v10 --verify-reference .\src\v10\firmware-v9.bin
```

The source build binds the second session to the [selected route](../README.md#display-routes), checked EDID, source and target prefix fingerprints and ordered sector list. Disconnect other identical monitors before the first check. Devices may share EDIDs. The program never saves a backup or restores factory firmware. V11 includes these launcher changes. The original V10 EXE predates them.

- `--check` double-reads the 26 audit sectors. `--check-full` also reads the full 1,908,736-byte prefix even when the target already appears installed. Both are live, read-only checks.
- `--verify-reference IMAGE` requires exact 8 MiB identity. `--check-backup IMAGE` checks the same prefix as a live update and reports any different tail. Both work offline.
- `verify_isp.py` exercises 48 transitions and 13 faults through the low-level SPI model. `test_guards.py` checks the launcher, journal errors, unequal backup tails and release identity.
