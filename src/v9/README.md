# HDR Auto Fix V9

The selectable V9 updater packages two immutable firmware targets:
1. **Dimming-Auto dual-v1.0.1** (original release)
2. **HDR Auto Fix V9** (strictly linear HDR10 1D LUT + factory `0x25D138` white point + factory Dolby Vision / `0x293576` behavior)

| File | Purpose |
| --- | --- |
| `build_v9.py` | Rebuilds V9 from `dual-v1.0.1` by retargeting `0x2956CE` and replacing `0x20B5F0/0x20B730/0x20B870` with the factory linear table `0x203177` |
| `gen_flash_select.py` | Rebuilds all supported source images (factory through V9) and generates `flash_select.py` |
| `flash_select.py` | Generated fingerprints and Flash update plans |
| `launch_select.py` | Menu, read-only audit, and `APPLY` confirmation |
| `build_exe_select.py` | Bundles `dual-v1.0.1` and `V9` into `Lenovo-27UD10-HDR-Select-V9.exe` |
| `verify_v9.py` | End-to-end AEON emulation of HDR10 HDR Auto `0x29532C` → `0x2952B4` → `0x3A959C` → `0xC23840` plus boot check |
| `verify_flash_select.py` | Exercises all 44 source × target × check/apply paths in simulated SPI Flash |

### Build and verify

```powershell
py -3.12 src/v9/gen_flash_select.py
py -3.12 src/v9/verify_v9.py
py -3.12 src/v9/verify_flash_select.py
py -3.12 src/v9/build_exe_select.py
.\src\v9\dist\Lenovo-27UD10-HDR-Select-V9.exe --self-test
.\src\v9\dist\Lenovo-27UD10-HDR-Select-V9.exe --target v9 --verify-reference .\src\v9\firmware-v8.bin
```
