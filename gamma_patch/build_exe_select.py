"""Build the selectable dual-v1.0.1 / V7 single-file Windows updater."""
import hashlib
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
DIST = HERE / "dist"
EXE_NAME = "Lenovo-27UD10-HDR-Select-V7"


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
    if copy is None or not copy.is_file():
        import PyInstaller
        candidate = Path(PyInstaller.__file__).resolve().parent.parent / "PyInstaller-6.22.3.dist-info" / "COPYING.txt"
        copy = candidate if candidate.is_file() else None
    if copy and copy.is_file():
        shutil.copyfile(copy, out / "PyInstaller.txt")
    for name, url in (("Python.txt", "https://docs.python.org/3/license.html"),
                      ("PyInstaller.txt", "https://pyinstaller.org/en/stable/LICENSE.html")):
        if not (out / name).is_file():
            (out / name).write_text(
                f"{name[:-4]} license notice\n\nThe full license text is available at:\n{url}\n",
                encoding="utf-8")
    return out


def add_data(source, target):
    return f"{source};{target}"


def main():
    required = ("firmware-dual-v1.0.1.bin", "firmware-v7.bin",
                "launch_select.py", "flash_select.py")
    for name in required:
        if not (HERE / name).is_file():
            raise SystemExit(f"Missing build input: {name}")
    licenses = collect_licenses()
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--clean", "--noconfirm", "--onefile", "--console", "--noupx",
        "--name", EXE_NAME,
        "--distpath", str(DIST),
        "--workpath", str(HERE / "build"),
        "--specpath", str(HERE),
        "--paths", str(REPO / "src"),
        "--paths", str(HERE),
        "--add-data", add_data(HERE / "firmware-dual-v1.0.1.bin", "."),
        "--add-data", add_data(HERE / "firmware-v7.bin", "."),
        "--add-data", add_data(licenses, "licenses"),
        str(HERE / "launch_select.py"),
    ]
    print("PyInstaller:", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)
    exe = DIST / f"{EXE_NAME}.exe"
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    print(f"\nBuilt: {exe}")
    print(f"Size:  {exe.stat().st_size:,} bytes")
    print(f"SHA-256: {digest}")
    return exe


if __name__ == "__main__":
    main()
