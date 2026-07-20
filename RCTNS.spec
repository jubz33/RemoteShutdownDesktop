# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path


python_root = Path(sys.base_prefix)
tk_binaries = [
    (str(python_root / 'DLLs' / '_tkinter.pyd'), '.'),
    (str(python_root / 'DLLs' / 'tcl86t.dll'), '.'),
    (str(python_root / 'DLLs' / 'tk86t.dll'), '.'),
]
tk_datas = [
    (str(python_root / 'Lib' / 'tkinter'), 'tkinter'),
    (str(python_root / 'tcl' / 'tcl8.6'), 'tcl/tcl8.6'),
    (str(python_root / 'tcl' / 'tk8.6'), 'tcl/tk8.6'),
]


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=tk_binaries,
    datas=[('firebase_credentials.json', '.')] + tk_datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=['pyi_rth_tkinter_local.py'],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='RCTNS',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['app_icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='RCTNS',
)
