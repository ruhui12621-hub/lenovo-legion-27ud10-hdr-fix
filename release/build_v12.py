"""Rebuild and check the Windows V12 selector without access to a monitor."""

import hashlib
import subprocess
import sys
from pathlib import Path

from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "src/v12"
sys.path[:0] = [str(HERE), str(ROOT / "src/v10"), str(ROOT / "src/v9"), str(ROOT / "src")]

import build_exe_select as package
import flash_select as plan
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import build_v9
import build_v10
import build_v12

# Pinned separately from the generated plans.
PINS = {
    "firmware-v12.bin": "26ba75c2266f36564858f75c886432a99275a08f48a992e030dae992d6b39c77",
    "firmware-dual-v1.0.1.bin": "3ddc94372232237d466ed7c3fd57b6e36434af39ef1a95662ee50ccc8cd15ae6",
}


def verify_payloads(exe):
    archive = CArchiveReader(str(exe))
    repair.require({name for name in archive.toc if name.endswith(".bin")} == set(PINS),
                   "Unexpected bundled payload list")
    for name, digest in PINS.items():
        data = archive.extract(name)
        repair.require(len(data) == repair.SIZE and repair.sha(data) == digest, f"{name} hash mismatch")
        repair.require(data == (HERE / name).read_bytes(), f"{name} packaging mismatch")
        print(f"PASS {name}  {digest}")


def build():
    if not __debug__ or sys.version_info[:3] != (3, 12, 10) or sys.platform != "win32":
        raise SystemExit("Use release/build-v12.ps1 with assertions enabled.")
    repair.require(plan.VERSION == "12.0.0" and set(plan.TARGET_FILES.values()) == set(PINS),
                   "Unexpected selector version or targets")
    # Recompute Dual, V10 (reference input for V12 verifier), and V12 cleanly
    # from the checked-in reference dump.
    factory = repair.load_reference(ROOT / "research/reference/original-8m.bin")
    v9 = build_v9.build_v9(factory)
    v10 = build_v10.build_v10(v9)
    (HERE / "firmware-v10.bin").write_bytes(v10)
    for name, image in (("firmware-dual-v1.0.1.bin", dual.build_offline(factory)),
                        ("firmware-v12.bin", build_v12.build_v12(v10))):
        repair.require(len(image) == repair.SIZE and repair.sha(image) == PINS[name],
                       f"Unexpected firmware build: {name}")
        repair.validate_known_checksums(image)
        (HERE / name).write_bytes(image)

    for test in ("src/v12/verify_v12.py", "research/verify_hdr10_black_level.py", "src/test_isp_routes.py"):
        args = [sys.executable, ROOT / test]
        if test.endswith("verify_hdr10_black_level.py"):
            args.append("--skip-cfd")
        subprocess.run(args, cwd=ROOT, check=True)
    exe = package.main()
    verify_payloads(exe)
    version = subprocess.check_output([exe, "--version"], text=True).strip()
    repair.require(version.endswith(" 12.0.0"), f"Wrong version: {version}")
    subprocess.run([exe, "--self-test"], check=True)
    subprocess.run([exe, "--target", "v12", "--verify-reference", HERE / "firmware-v10.bin"], check=True)
    subprocess.run([exe, "--target", "dual", "--verify-reference", HERE / "firmware-v12.bin"], check=True)
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (exe.parent / "SHA256SUMS.txt").write_text(f"{digest}  {exe.name}\n", encoding="ascii", newline="\n")
    print(f"PASS {version}  {digest}")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        build()
    else:
        raise SystemExit("Expected no arguments.")
