"""Rebuild and check the Windows V11 selector without access to a monitor."""

import hashlib
import subprocess
import sys
from pathlib import Path

from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "src/v10"
sys.path[:0] = [str(HERE), str(ROOT / "src")]

import build_exe_select as package
import flash_select as plan
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import build_v10
import build_v9

# Pinned separately from the generated plans, from the hdrauto-v10 release.
PINS = {
    "firmware-v10.bin": "3070ade705f88d7451c37a04b7c0d4426cbd122a654c0cb4d0f27bb366af7f92",
    "firmware-dual-v1.0.1.bin": "3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6",
}
V10_EXE = "3812eb79edaf02f1d23838e121de53c77607bcc15ce950701c5924cb73aaa18d"


def verify_payloads(exe, original=None):
    archive = CArchiveReader(str(exe))
    baseline = None
    if original is not None:
        repair.require(repair.sha(original.read_bytes()) == V10_EXE, "Unexpected V10 reference EXE")
        baseline = CArchiveReader(str(original))
    repair.require({name for name in archive.toc if name.endswith(".bin")} == set(PINS),
                   "Unexpected bundled payload list")
    for name, digest in PINS.items():
        data = archive.extract(name)
        repair.require(len(data) == repair.SIZE and repair.sha(data) == digest, f"{name} hash mismatch")
        repair.require(data == (HERE / name).read_bytes(), f"{name} packaging mismatch")
        if baseline is not None:
            repair.require(data == baseline.extract(name), f"{name} differs from the published V10 image")
        print(f"PASS {name}  {digest}")


def build():
    if not __debug__ or sys.version_info[:3] != (3, 12, 10) or sys.platform != "win32":
        raise SystemExit("Use release/build-v11.ps1 with assertions enabled.")
    repair.require(plan.VERSION == "11.0.0" and set(plan.TARGET_FILES.values()) == set(PINS),
                   "Unexpected selector version or targets")
    # Only the two bundled targets and V9 (input for the existing V10 verifier)
    # are needed. Always recompute them from the checked-in reference dump.
    factory = repair.load_reference(ROOT / "research/reference/original-8m.bin")
    v9 = build_v9.build_v9(factory)
    (HERE / "firmware-v9.bin").write_bytes(v9)
    for name, image in (("firmware-dual-v1.0.1.bin", dual.build_offline(factory)),
                        ("firmware-v10.bin", build_v10.build_v10(v9))):
        repair.require(len(image) == repair.SIZE and repair.sha(image) == PINS[name],
                       f"Unexpected firmware build: {name}")
        repair.validate_known_checksums(image)
        (HERE / name).write_bytes(image)

    for test in ("src/v10/verify_v10.py", "src/test_isp_routes.py"):
        subprocess.run([sys.executable, ROOT / test], cwd=ROOT, check=True)
    exe = package.main()
    verify_payloads(exe)
    version = subprocess.check_output([exe, "--version"], text=True).strip()
    repair.require(version.endswith(" 11.0.0"), f"Wrong version: {version}")
    subprocess.run([exe, "--self-test"], check=True)
    subprocess.run([exe, "--target", "v10", "--verify-reference", HERE / "firmware-v9.bin"], check=True)
    subprocess.run([exe, "--target", "dual", "--verify-reference", HERE / "firmware-v10.bin"], check=True)
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (exe.parent / "SHA256SUMS.txt").write_text(f"{digest}  {exe.name}\n", encoding="ascii", newline="\n")
    print(f"PASS {version}  {digest}")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--compare-v10":
        verify_payloads(package.DIST / f"{package.EXE_NAME}.exe", Path(sys.argv[2]))
    elif len(sys.argv) == 1:
        build()
    else:
        raise SystemExit("Expected no arguments or --compare-v10 PATH")
