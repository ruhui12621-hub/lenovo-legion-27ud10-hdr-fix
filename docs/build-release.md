# Build the Windows release from source

[Back to the repair README](../README.md) · [Release v0.2.0](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/v0.2.0)

The source for the published single-file EXE is tag `v0.2.0`, commit `65034104973ea007de0a2b8d17faff1baeaa11ac`. Build it on Windows x64 with Git and the 64-bit installer for CPython 3.12.10, including `py` and `pip`. The original build used PyInstaller 6.22.3 and hooks 2026.10. The commands below pin the other build dependencies and bundle both notices found in the published EXE. [Python installer](https://www.python.org/downloads/release/python-31210/)

## Build the EXE

Open PowerShell in a folder where you want to put the build checkout. Dependency installation needs network access.

```powershell
git clone --branch v0.2.0 --single-branch https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix.git 27ud10-release-build
if ($LASTEXITCODE -ne 0) { throw 'Could not clone v0.2.0.' }
Set-Location .\27ud10-release-build
if ((git rev-parse HEAD) -ne '65034104973ea007de0a2b8d17faff1baeaa11ac') {
    throw 'Unexpected source commit for v0.2.0.'
}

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
    --name Lenovo-27UD10-HDR-Fix --add-data "${licenseDir}:licenses" .\launch_mst9u6_repair.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
```

The output is `dist\Lenovo-27UD10-HDR-Fix.exe`. PyInstaller picks up the launcher and its two repair modules from the tagged source. The only explicitly added files are the notices below. The reference firmware and emulator are separate research files.

| File inside the EXE | SHA-256 from the published package |
| --- | --- |
| `licenses/Python.txt` | `e502c6b880ff58d614901495a9009c136539cd0b1e2a2abb8fc00b934c203419` |
| `licenses/PyInstaller.txt` | `0598064c7d2718e38d7914a7d08343b2fa008e3bea9ebba2aa7a6ffa5900dd64` |

## Verify locally without a monitor

From the build checkout, run the version and resource checks, then use the same reference firmware image as the offline research. The tag predates the addition of that image to the repository. [Original 8 MiB firmware and checksum](../research/reference/README.md)

```powershell
$exe = '.\dist\Lenovo-27UD10-HDR-Fix.exe'
& $exe --version
& $exe --licenses | Select-String '^--- (PyInstaller|Python) ---$'
Invoke-WebRequest -UseBasicParsing 'https://raw.githubusercontent.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/4d391e7534646d782c38f6c56da53aec96c9190e/research/reference/original-8m.bin' -OutFile .\original-8m.bin -ErrorAction Stop
& $exe --verify-backup .\original-8m.bin
if ($LASTEXITCODE -ne 0) { throw 'Offline verification failed.' }
```

Expect version `0.2.0`, two notice headings, and `Backup and offline patch verified.` with candidate SHA-256 `1c18c9a00f2d1a3386bd41a1b46f1622ed48a5df7d299559647c4a819423df46`. This validation builds the candidate in memory and leaves the monitor alone.

The published EXE has SHA-256 `a52f425da235a4028138f74d724d003a43d75fe33fe636e7df2d96500e356dc0`. That checksum verifies the original download. The local verification build matched the packaged launcher, repair modules, and both notices. Its EXE checksum differed. The comparison found a different PE build timestamp and a different entry order in `base_library.zip`. The files inside that ZIP matched. [Published download](https://github.com/ruhui12621-hub/lenovo-legion-27ud10-hdr-fix/releases/tag/v0.2.0)
