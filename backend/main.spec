# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path

qt_extra_trees = []
qt_imports = []
if sys.platform.startswith("linux"):
    import PySide6

    qt_imports = ["webview.platforms.qt", "qtpy", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets"]
    pyside6_qt_dir = Path(PySide6.__file__).resolve().parent / "Qt"
    for subdir in ("lib", "plugins", "qml"):
        qt_path = pyside6_qt_dir / subdir
        if qt_path.exists():
            qt_extra_trees.append(Tree(str(qt_path), prefix=f"PySide6/Qt/{subdir}"))

block_cipher = None


a = Analysis(
    ["main.py", "cli.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("./web/index.html", "web/."),
        ("./web/favicon.ico", "web/."),
        ("./web/logo.svg", "web/."),
        ("./web/assets", "web/assets"),
        ("./assets", "assets"),
        ("./task_agent/system_skills", "task_agent/system_skills"),
    ],
    hiddenimports=[
        "api",
        "background_task",
        "models",
        "utilities",
        "worker",
        "workflow_runtime",
        "task_agent",
        "vv_agent",
        "tiktoken_ext.openai_public",
        "tiktoken_ext",
        "pyecharts",
        *qt_imports,
    ],
    hookspath=["./hooks"],
    hooksconfig={},
    runtime_hooks=[],
    # These packages are outside the desktop runtime contract. NLTK's runtime
    # hook imports scipy.stats, while PyAudio belongs to the removed backend
    # speaker path.
    excludes=["nltk", "pyaudio"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
for qt_tree in qt_extra_trees:
    a.datas += qt_tree

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    [script for script in a.scripts if script[0] != "cli"],
    [],
    exclude_binaries=True,
    name="VectorVein",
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
    icon="web/assets/favicon.ico",
)
cli_exe = EXE(
    pyz,
    [script for script in a.scripts if script[0] != "main"],
    [],
    exclude_binaries=True,
    name="VectorVeinCLI",
    console=True,
    strip=False,
    upx=True,
)

coll = COLLECT(
    exe,
    cli_exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="vector-vein",
)
