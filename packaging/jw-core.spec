# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

root = Path(SPECPATH).parent
src_dir = root / "src"

binaries = []
for pkg in ("vosk", "ctranslate2", "onnxruntime", "sounddevice"):
    binaries += collect_dynamic_libs(pkg)

datas = []
datas += collect_data_files("faster_whisper")
datas += [(str(root / "config"), "config")]

a = Analysis(
    [str(src_dir / "john_wick" / "sidecar_main.py")],
    pathex=[str(src_dir)],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        "win32clipboard",
        "win32con",
        "pyttsx3.drivers",
        "pyttsx3.drivers.sapi5",
        "websockets",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PySide6", "PyQt6", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="jw-core-x86_64-pc-windows-msvc",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
