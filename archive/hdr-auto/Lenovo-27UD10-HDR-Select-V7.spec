# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['C:/Users/admin/WorkBuddy/2026-12-07-22-25-57/lenovo-legion-27ud10-hdr-fix/gamma_patch/launch_select.py'],
    pathex=['C:/Users/admin/WorkBuddy/2026-12-07-22-25-57/lenovo-legion-27ud10-hdr-fix/src', 'C:/Users/admin/WorkBuddy/2026-12-07-22-25-57/lenovo-legion-27ud10-hdr-fix/gamma_patch'],
    binaries=[],
    datas=[('C:/Users/admin/WorkBuddy/2026-12-07-22-25-57/lenovo-legion-27ud10-hdr-fix/gamma_patch/firmware-dual-v1.0.1.bin', '.'), ('C:/Users/admin/WorkBuddy/2026-12-07-22-25-57/lenovo-legion-27ud10-hdr-fix/gamma_patch/firmware-v7.bin', '.'), ('C:/Users/admin/WorkBuddy/2026-12-07-22-25-57/lenovo-legion-27ud10-hdr-fix/gamma_patch/licenses', 'licenses')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Lenovo-27UD10-HDR-Select-V7',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
