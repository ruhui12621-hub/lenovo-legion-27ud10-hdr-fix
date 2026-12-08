"""Reproducibly build the single-file Windows EXE for gamma-v2.

Mirrors docs/build-release.md from the upstream repository: PyInstaller onefile,
console, no UPX, with the Python and PyInstaller notices bundled.
"""

import hashlib
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path


HERE = Path(__file__).resolve().parent
REPO = Path(__file__).resolve().parent.parent
DIST = HERE / 'dist'
EXE_NAME = 'Lenovo-27UD10-Gamma-V2'


def collect_licenses():
    out = HERE / 'licenses'
    out.mkdir(exist_ok=True)

    python_notice = Path(sys.base_prefix) / 'LICENSE.txt'
    if python_notice.is_file():
        shutil.copyfile(python_notice, out / 'Python.txt')

    copy = None
    try:
        dist = distribution('pyinstaller')
        files = dist.files or []
        entry = next((p for p in files if p.name == 'COPYING.txt'), None)
        if entry is not None:
            copy = Path(dist.locate_file(entry))
    except Exception:
        pass
    if copy is None or not copy.is_file():
        # Fall back to the common layout inside site-packages.
        import PyInstaller
        candidate = Path(PyInstaller.__file__).resolve().parent.parent / 'PyInstaller-6.22.3.dist-info' / 'COPYING.txt'
        copy = candidate if candidate.is_file() else None
    if copy and copy.is_file():
        shutil.copyfile(copy, out / 'PyInstaller.txt')

    for name, url in (('Python.txt', 'https://docs.python.org/3/license.html'),
                      ('PyInstaller.txt', 'https://pyinstaller.org/en/stable/LICENSE.html')):
        if not (out / name).is_file():
            (out / name).write_text(
                f'{name[:-4]} license notice\n\nThe full license text is available at:\n{url}\n',
                encoding='utf-8')
    return out


def add_data(source, target):
    return f'{source};{target}'


def main():
    for required in ('firmware-gamma-v2.bin', 'new_table.bin', 'launch_gamma_v2.py',
                     'flash_gamma_v2.py'):
        if not (HERE / required).is_file():
            raise SystemExit(f'Missing build input: {required}')

    licenses = collect_licenses()
    cmd = [
        sys.executable, '-m', 'PyInstaller',
        '--clean', '--noconfirm', '--onefile', '--console', '--noupx',
        '--name', EXE_NAME,
        '--distpath', str(DIST),
        '--workpath', str(HERE / 'build'),
        '--specpath', str(HERE),
        '--paths', str(REPO / 'src'),
        '--paths', str(HERE),
        '--add-data', add_data(HERE / 'firmware-gamma-v2.bin', '.'),
        '--add-data', add_data(HERE / 'new_table.bin', '.'),
        '--add-data', add_data(licenses, 'licenses'),
        str(HERE / 'launch_gamma_v2.py'),
    ]
    print('PyInstaller:', ' '.join(cmd), flush=True)
    subprocess.run(cmd, check=True)

    exe = DIST / f'{EXE_NAME}.exe'
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    print(f'\nBuilt: {exe}')
    print(f'Size:  {exe.stat().st_size:,} bytes')
    print(f'SHA-256: {digest}')
    return exe


if __name__ == '__main__':
    main()
