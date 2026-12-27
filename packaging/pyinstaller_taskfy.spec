# -*- mode: python ; coding: utf-8 -*-

import re
import sys
from pathlib import Path

block_cipher = None
root = Path.cwd()
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "packaging"))
import acesso  # noqa: E402
import licencas  # noqa: E402
import sqlite  # noqa: E402
from taskfy_evolution.runtime import pack_source  # noqa: E402

# The program carries its own source, which is where the self-improvement starts from.
source = root / "build" / "fonte"
source.mkdir(parents=True, exist_ok=True)
(source / "fonte.id").write_text(pack_source(root, source / "fonte.zip"), encoding="utf-8")
# The window imports the pages by name, when they are opened.
pages = [f"taskfy.ui.pages.{path.stem}" for path in (root / "taskfy" / "ui" / "pages").glob("*_page.py")]

a = Analysis(
    [str(root / "taskfy_evolution" / "__main__.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / "taskfy" / "resources"), "taskfy/resources"), (str(source), "taskfy_evolution"), (str(acesso.helper(root / "build" / "acesso")), "acesso"), (str(licencas.write(root / "build" / "licencas" / "LICENCAS.txt")), "licencas")],
    hiddenimports=pages,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "pytest", "tkinter"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
# OpenCV brings its own video reader, which the app does not use. Qt records and plays the videos.
a.binaries = [item for item in a.binaries if "opencv_videoio_ffmpeg" not in item[0]]
# The virtual keyboard of Qt is GPL, and only it needs QML. Taskfy uses neither.
a.binaries = [item for item in a.binaries if not re.search(r"VirtualKeyboard|Qt6(Quick|Qml)", item[0], re.I)]
fixed = str(sqlite.library(root / "build" / "sqlite"))
assert any(item[0].lower() == "sqlite3.dll" for item in a.binaries)
a.binaries = [(item[0], fixed, item[2]) if item[0].lower() == "sqlite3.dll" else item for item in a.binaries]
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="Taskfy",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    icon=str(root / "packaging" / "taskfy.ico"),
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
