# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec file for Results Processing System (RPS)
Builds a standalone Windows executable with all dependencies.
"""

import sys
from pathlib import Path

# Get project root directory
project_root = Path(SPECPATH)
src_path = project_root / 'src'

block_cipher = None

a = Analysis(
    [str(src_path / 'main.py')],
    pathex=[str(src_path)],
    binaries=[],
    datas=[
        # Include resources (icons, etc.)
        (str(project_root / 'resources'), 'resources'),
    ],
    hiddenimports=[
        # SQLAlchemy dialects
        'sqlalchemy.dialects.sqlite',
        'sqlalchemy.sql.default_comparator',
        # PyQt6 modules
        'PyQt6.QtPrintSupport',
        'PyQt6.QtSvg',
        'PyQt6.sip',
        # Pandas/NumPy backends
        'pandas._libs.tslibs.timedeltas',
        'pandas._libs.tslibs.nattype',
        'pandas._libs.tslibs.np_datetime',
        'pandas._libs.skiplist',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Exclude unnecessary modules to reduce size
        'matplotlib',
        'IPython',
        'jupyter',
        'notebook',
        'tkinter',
        'PIL',
        'PIL.Image',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='RPS',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,  # Windowed application (no console)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(project_root / 'resources' / 'icons' / 'RPS.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='RPS',
)

# Exchange receipts read the producer version from <app>/pyproject.toml
# (services/exchange_receipt.py resolves it two levels above the module, i.e. next to RPS.exe).
# PyInstaller only collects data under _internal, so copy it beside the executable.
import shutil

shutil.copy2(project_root / 'pyproject.toml', Path(DISTPATH) / 'RPS' / 'pyproject.toml')

# The code and dependency identity of this build (utils/provenance.py), read by the frozen
# app instead of Git. Refuses (fails the build) unless the environment matches Pipfile.lock.
sys.path.insert(0, str(src_path))
from utils.provenance import BUILD_IDENTITY, write_build_identity

write_build_identity(project_root, Path(DISTPATH) / 'RPS' / BUILD_IDENTITY)
