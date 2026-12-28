"""Windows x64 one-file build. All native dependencies come from the pinned CPython package."""

import sys
from pathlib import Path

here = Path(SPECPATH)
sys.path.insert(0, str(here))
from build_exe_select import EXE_NAME, FIRMWARE_FILES

data = [(str(here / name), ".") for name in FIRMWARE_FILES]
data += [(str(here / "licenses" / name), "licenses") for name in ("Python.txt", "PyInstaller.txt")]
a = Analysis([str(here / "launch_select.py")], pathex=[str(here.parent), str(here)], datas=data)

# Windows 10/11 supply the system UCRT. Do not bundle a different Windows
# SDK's forwarding DLLs depending on which SDK the build host has installed.
runtime = Path(sys.base_prefix)
binaries = []
for dest, source, kind in a.binaries:
    name = dest.lower()
    if name == "ucrtbase.dll" or name.startswith("api-ms-win-"):
        continue
    if name == "vcruntime140.dll":
        dest = "vcruntime140.dll"
    paths = (runtime / dest, runtime / "DLLs" / dest)
    pinned = next((p for p in paths if p.is_file()), None)
    if pinned is None:
        raise SystemExit(f"Unexpected native dependency outside the Python runtime: {dest}")
    binaries.append((dest, str(pinned), kind))

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, binaries, a.datas, [], name=EXE_NAME,
          console=True, debug=False, strip=False, upx=False)
