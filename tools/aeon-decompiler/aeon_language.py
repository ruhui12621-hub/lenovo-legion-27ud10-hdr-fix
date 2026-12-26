"""Load the same checkout's AEON specification in the exporter and semantic tests."""
from functools import lru_cache
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
AEON_DIR = ROOT / "sleigh"
RUNTIME_DIR = Path(os.environ.get("AEON_RUNTIME") or ROOT / "runtime").resolve()
sys.path.insert(0, str(RUNTIME_DIR / "pylibs"))

try:
    import pypcode
except ImportError as exc:
    pypcode = None
    import_error = str(exc)


@lru_cache(maxsize=1)
def _compile():
    if pypcode is None:
        raise RuntimeError(f"Cannot load pypcode ({import_error}). Check AEON_RUNTIME/pylibs.")
    compiler = Path(pypcode.__file__).parent / "bin" / ("sleigh.exe" if os.name == "nt" else "sleigh")
    if not compiler.is_file():
        compiler = shutil.which("sleigh")
    if not compiler:
        raise RuntimeError("Install pypcode with its SLEIGH compiler or put sleigh on PATH.")
    # Keep the private directory alive for all contexts in this worker.
    temp = tempfile.TemporaryDirectory(prefix="aeon-")
    target = Path(temp.name) / "aeon.sla"
    result = subprocess.run([compiler, AEON_DIR / "aeon.slaspec", target], capture_output=True)
    if result.returncode or not target.is_file():
        raise RuntimeError((result.stdout + result.stderr).decode(errors="replace"))
    spec = ET.parse(AEON_DIR / "aeon.ldefs").find("language")
    spec.set("slafile", str(target.resolve()))
    return temp, pypcode.ArchLanguage(str(AEON_DIR), spec)


def new_context():
    _, language = _compile()
    return pypcode.Context(language)
