"""Build the V12 Windows selector with Dual v1.0.1 and HDR Auto Fix V12 payloads."""
import hashlib
import os
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DIST = HERE / "dist"
EXE_NAME = "Lenovo-27UD10-HDR-Select-V12"
FIRMWARE_FILES = ("firmware-dual-v1.0.1.bin", "firmware-v12.bin")


def collect_licenses():
    out = HERE / "licenses"
    out.mkdir(exist_ok=True)
    python_notice = Path(sys.base_prefix) / "LICENSE.txt"
    if python_notice.is_file():
        shutil.copyfile(python_notice, out / "Python.txt")
    copy = None
    try:
        dist = distribution("pyinstaller")
        entry = next((p for p in (dist.files or []) if p.name == "COPYING.txt"), None)
        if entry is not None:
            copy = Path(dist.locate_file(entry))
    except Exception:
        pass
    if copy and copy.is_file():
        shutil.copyfile(copy, out / "PyInstaller.txt")
    for name, url in (("Python.txt", "https://docs.python.org/3/license.html"),
                      ("PyInstaller.txt", "https://pyinstaller.org/en/stable/LICENSE.html")):
        if not (out / name).is_file():
            (out / name).write_text(
                f"{name[:-4]} license notice\n\nThe full license text is available at:\n{url}\n",
                encoding="utf-8")
    return out


def main():
    required = (*FIRMWARE_FILES, "launch_select.py", "flash_select.py")
    for name in required:
        if not (HERE / name).is_file():
            raise SystemExit(f"Missing build input: {name}")
    collect_licenses()
    # Fix Python set iteration and the PE timestamp in the packaging subprocess.
    env = dict(os.environ, PYTHONHASHSEED="0", SOURCE_DATE_EPOCH="1798416000",
               PYINSTALLER_CONFIG_DIR=str(HERE / "build" / "cache"))
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm",
        "--distpath", str(DIST), "--workpath", str(HERE / "build"),
        str(HERE / "selector.spec"),
    ], env=env, check=True)
    exe = DIST / f"{EXE_NAME}.exe"
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    print(f"\nBuilt: {exe}")
    print(f"Size:  {exe.stat().st_size:,} bytes")
    print(f"SHA-256: {digest}")
    return exe


if __name__ == "__main__":
    main()
