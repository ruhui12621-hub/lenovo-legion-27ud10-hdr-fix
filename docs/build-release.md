# Build the official Windows releases

[Back to the repair README](../README.md) · [Dual-patch release](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/dual-v1.0.1)

## Build the current V10 selector

Use the main branch for the updated launcher. From a clean checkout, use 64-bit Python 3.12 on Windows and install PyInstaller in a virtual environment. See the [offline reproduction guide](reproduce.md) and [V10 build and test sequence](../src/v10/README.md#build-and-verify). The last two steps below only inspect bundled data.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install pyinstaller==6.22.3
python src/v10/gen_flash_select.py
if ($LASTEXITCODE) { throw 'Generation failed' }
python src/v10/build_exe_select.py
if ($LASTEXITCODE) { throw 'Packaging failed' }
.\src\v10\dist\Lenovo-27UD10-HDR-Select-V10.exe --self-test
.\src\v10\dist\Lenovo-27UD10-HDR-Select-V10.exe --target v10 --verify-reference src/v10/firmware-v9.bin
```

The executable hash changes with launcher code and packaging. Compare both firmware hashes against the [release pins](v10-handoff.md#交付与验证).

## Historical standalone release

The source for the published standalone Dual EXE is tag `dual-v1.0.1`. Build it on Windows x64 with Git and the 64-bit installer for CPython 3.12.10, including `py` and `pip`. The original build used PyInstaller 6.22.3 and hooks 2026.10. The commands below pin the other build dependencies and bundle both notices found in the published EXE. [Python installer](https://www.python.org/downloads/release/python-31210/)

## Build the Dual v1.0.1 EXE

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

## Build V8

The historical V8 package uses the Windows x64 Python 3.12 and PyInstaller 6.22.3 toolchain. The bundle contains the exact Dual v1.0.1 and V8 target images. See the [V8 build commands](../src/v8/README.md) and [V8 technical handoff](v8-handoff.md) for verification and checksums.

The previous V7 instructions are preserved in the [V7 tag](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/blob/hdrauto-v7/docs/build-release.md). Other historical builds are listed in the [archive](../archive/README.md).
