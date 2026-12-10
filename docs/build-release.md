# Build the Windows release from source

[Back to the repair README](../README.md) · [Dual-patch release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/dual-v1.0.1)

The source for the published single-file EXE is tag `dual-v1.0.1`. Build it on Windows x64 with Git and the 64-bit installer for CPython 3.12.10, including `py` and `pip`. The original build used PyInstaller 6.22.3 and hooks 2026.10. The commands below pin the other build dependencies and bundle both notices found in the published EXE. [Python installer](https://www.python.org/downloads/release/python-31210/)

## Build the EXE

Open PowerShell in a folder where you want to put the build checkout. Dependency installation needs network access.

```powershell
git clone --branch dual-v1.0.1 --single-branch https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix.git 27ud10-release-build
if ($LASTEXITCODE -ne 0) { throw 'Could not clone dual-v1.0.1.' }
Set-Location .\27ud10-release-build

py -3.12 -c 'import sys, struct; assert sys.version_info[:3] == (3, 12, 10) and struct.calcsize(''P'') == 8, sys.version'
if ($LASTEXITCODE -ne 0) { throw 'Install 64-bit CPython 3.12.10.' }
py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Could not create the build environment.' }
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install 'pyinstaller==6.22.3' 'pyinstaller-hooks-contrib==2026.10' `
    'altgraph==0.17.5' 'packaging==26.4' 'pefile==2024.8.26' 'pywin32-ctypes==0.2.3' 'setuptools==84.2.1'
if ($LASTEXITCODE -ne 0) { throw 'Could not install the pinned build dependencies.' }

$licenseDir = (New-Item -ItemType Directory -Path .\licenses -Force -ErrorAction Stop).FullName
$pythonLicense = & $python -c 'import pathlib, sys; print(pathlib.Path(sys.base_prefix) / ''LICENSE.txt'')'
if ($LASTEXITCODE -ne 0) { throw 'Could not locate the Python notice.' }
$pyinstallerLicense = & $python -c 'from importlib.metadata import distribution; d = distribution(''pyinstaller''); print(d.locate_file(next(p for p in d.files if p.name == ''COPYING.txt'')))'
if ($LASTEXITCODE -ne 0) { throw 'Could not locate the PyInstaller notice.' }
Copy-Item -LiteralPath $pythonLicense -Destination (Join-Path $licenseDir 'Python.txt') -ErrorAction Stop
Copy-Item -LiteralPath $pyinstallerLicense -Destination (Join-Path $licenseDir 'PyInstaller.txt') -ErrorAction Stop

& $python -m PyInstaller --clean --noconfirm --onefile --console --noupx `
    --name Lenovo-27UD10-HDR-Dimming-Auto --add-data "${licenseDir}:licenses" .\src\launch_mst9u6_dimming_auto.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
```

The output is `dist\Lenovo-27UD10-HDR-Dimming-Auto.exe`. PyInstaller picks up the updater modules under `src/` from the tagged source. The only explicitly added files are the notices below. The reference firmware and emulator are separate research files.

| File inside the EXE | SHA-256 from the published package |
| --- | --- |
| `licenses/Python.txt` | `e502c6b880ff58d614901495a9009c136539cd0b1e2a2abb8fc00b934c203419` |
| `licenses/PyInstaller.txt` | `0598064c7d2718e38d7914a7d08343b2fa008e3bea9ebba2aa7a6ffa5900dd64` |

## Verify locally without a monitor

From the build checkout, run the version and resource checks, then use the same reference firmware image as the offline research. [Original 8 MiB firmware and checksum](../research/reference/README.md)

```powershell
$exe = '.\dist\Lenovo-27UD10-HDR-Dimming-Auto.exe'
& $exe --version
& $exe --licenses | Select-String '^--- (PyInstaller|Python) ---$'
& $exe --verify-reference .\research\reference\original-8m.bin
if ($LASTEXITCODE -ne 0) { throw 'Offline verification failed.' }
```

Expect version `1.0.1`, both bundled notices, and `Offline candidate verified.` with candidate SHA-256 `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6`. The command runs without monitor access.

The packaged EXE checksum is listed in the [published release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/dual-v1.0.1). Local builds may differ in PE build metadata.

## Build the selectable dual / V7 release

Use tag `hdrauto-v7` and 64-bit CPython 3.12.10. The published EXE used PyInstaller 6.22.3 with hooks 2026.11. The build reads only source files and the included original 8 MiB reference firmware; it does not access a monitor.

```powershell
git clone --branch hdrauto-v7 --single-branch https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix.git 27ud10-v7-build
if ($LASTEXITCODE -ne 0) { throw 'Could not clone hdrauto-v7.' }
Set-Location .\27ud10-v7-build
py -3.12 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install 'pyinstaller==6.22.3' 'pyinstaller-hooks-contrib==2026.11' `
    'altgraph==0.17.5' 'packaging==26.4' 'pefile==2024.8.26' 'pywin32-ctypes==0.2.3' 'setuptools==84.2.1'
if ($LASTEXITCODE -ne 0) { throw 'Could not install the pinned build dependencies.' }

& $python .\gamma_patch\gen_flash_select.py
if ($LASTEXITCODE -ne 0) { throw 'Firmware or flash-plan generation failed.' }
& $python .\gamma_patch\build_exe_select.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
```

The output is `gamma_patch\dist\Lenovo-27UD10-HDR-Select-V7.exe`. The generator verifies that V6 still matches its released SHA-256 and that the dual target still matches the original dual-v1.0.1 release. It rebuilds V7 from V6, the original factory tables, and the two D65 values, then computes every source/target write plan.

Verify the packaged result without monitor access:

```powershell
$exe = '.\gamma_patch\dist\Lenovo-27UD10-HDR-Select-V7.exe'
& $exe --version
& $exe --self-test
& $exe --licenses
& $exe --target dual --verify-reference .\research\reference\original-8m.bin
& $exe --target v7 --verify-reference .\research\reference\original-8m.bin
& $exe --target dual --verify-reference .\gamma_patch\firmware-v7.bin
& $exe --target v7 --verify-reference .\gamma_patch\firmware-v6.bin
if ($LASTEXITCODE -ne 0) { throw 'Packaged offline verification failed.' }

& $python .\gamma_patch\verify_v7.py
& $python .\gamma_patch\verify_gamma_v7_e2e.py
& $python .\gamma_patch\verify_flash_select.py
if ($LASTEXITCODE -ne 0) { throw 'Firmware verification failed.' }
```

Expected firmware hashes are V6 `d6c0c57b2e11cbbbf89a8a8e104c59294b1c8cf4b995860d221d7c5de45d96e0`, original dual `3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6`, and V7 `d2d88198a2f9a05f6cb7b5a441f15ca9fe0d35136411ffcd13d5d495f5071799`. The published EXE hash is `c75a6714508978803c34fac5e614b4da9570e505396bb717402add729a1ec75a`; a local PyInstaller build may have different PE metadata.

The full flash simulation covers 36 cases and repeated dual/V7 switching. The long gamma test executes every table point in three channels and can take several minutes. None of these commands writes to a monitor.
