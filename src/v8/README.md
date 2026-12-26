# HDR Auto Fix V8

The release launcher packages two immutable firmware targets. The generated plan supplies expected source fingerprints, target fingerprints, and per-source write sectors to the shared Flash engine.

| File | Purpose |
| --- | --- |
| `build_v8.py` | Rebuilds V8 from exact V7 by redirecting six Gamma descriptor pointers and recomputing checksums |
| `gen_flash_select.py` | Rebuilds historical source images and regenerates the compatibility plan |
| `flash_select.py` | Generated fingerprints and Flash update plans |
| `launch_select.py` | Checkbox menu, audit, and `APPLY` confirmation |
| `build_exe_select.py` | Bundles the Dual and V8 target images |
| `verify_flash_select.py` | Exercises the production read/write flow against simulated Flash |
| `verify_gamma_v8.py` | Checks DV / mode 0xC fallback at both LUT regions and runs ordinary HDR10 Auto from detection with V7 and red-only controls |

V8 redirects the cfg3 and cfg4 fallback descriptors. In the simulated ordinary HDR10 Auto path, V7 and V8 write identical non-linear static LUTs. The older menu label in the published EXE overstated the scope of this change.

### Build and verify

From the repository root on Windows x64 with Python 3.12 and PyInstaller 6.22.3:

```powershell
py -3.12 src/v8/gen_flash_select.py
py -3.12 src/v8/verify_gamma_v8.py
py -3.12 src/v8/verify_flash_select.py
py -3.12 src/v8/build_exe_select.py
.\src\v8\dist\Lenovo-27UD10-HDR-Select-V8.exe --self-test
.\src\v8\dist\Lenovo-27UD10-HDR-Select-V8.exe --target v8 --verify-reference .\src\v8\firmware-v7.bin
```

These commands work offline after the build dependencies are installed. Historical builders remain in [archive/hdr-auto](../../archive/hdr-auto/README.md) because V8 reproduces their exact hashes for migration. [V8 changes and handoff](../../docs/v8-handoff.md)
