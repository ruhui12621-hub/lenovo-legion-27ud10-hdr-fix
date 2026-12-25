# HDR Auto Fix V10

The selectable V10 updater packages two immutable firmware targets:
1. **Dimming-Auto dual-v1.0.1** (original release)
2. **HDR Auto Fix V10** (strictly linear HDR10 1D LUT + D65 `0x25D138` white point + factory Dolby Vision / `0x293576` behavior)

| File | Purpose |
| --- | --- |
| `build_v10.py` | Rebuilds V10 from exact V9 by setting `0x25D156/0x25D15A` to D65 `(0.3127, 0.3290)` and recomputing checksums |
| `gen_flash_select.py` | Rebuilds all supported source images (factory through V10) and generates `flash_select.py` |
| `flash_select.py` | Generated fingerprints and Flash update plans |
| `launch_select.py` | Menu, read-only audit, and `APPLY` confirmation |
| `build_exe_select.py` | Bundles `dual-v1.0.1` and `V10` into `Lenovo-27UD10-HDR-Select-V10.exe` |
| `verify_v10.py` | End-to-end AEON emulation of HDR10 HDR Auto (`W = D65`, `RGBGain = 0`, `3×1024 = 16×x`) plus boot check |
| `verify_flash_select.py` | Exercises all 48 source × target × check/apply paths in simulated SPI Flash |

### Build and verify

```powershell
py -3.12 src/v10/gen_flash_select.py
py -3.12 src/v10/verify_v10.py
py -3.12 src/v10/verify_flash_select.py
py -3.12 src/v10/build_exe_select.py
.\src\v10\dist\Lenovo-27UD10-HDR-Select-V10.exe --self-test
.\src\v10\dist\Lenovo-27UD10-HDR-Select-V10.exe --target v10 --verify-reference .\src\v10\firmware-v9.bin
```
