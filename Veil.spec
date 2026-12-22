# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Veil standalone Windows app (lightweight CPU-only faster-whisper + Edge TTS + QtWebEngine)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "AGENT.md"), "."),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "veil" / "assets"), "veil/assets"),
    (str(ROOT / "veil" / "voice" / "models.json"), "veil/voice"),
]
binaries = []
hiddenimports = [
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebChannel",
    "PySide6.QtNetwork",
    "comtypes.stream",
    "pyaudiowpatch",
    "faster_whisper",
    "edge_tts",
    "av",
]

for pkg in ("faster_whisper", "certifi", "truststore"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

for pkg in ("ctranslate2", "av", "_sounddevice_data", "pyaudiowpatch"):
    try:
        binaries += collect_dynamic_libs(pkg)
        datas += collect_data_files(pkg)
    except Exception:
        pass

for pkg in ("comtypes", "av", "edge_tts", "mss"):
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception:
        pass

a = Analysis(
    [str(ROOT / "veil" / "__main__.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest", "kokoro_onnx", "onnxruntime", "torch", "nvidia"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Veil",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "veil" / "assets" / "veil.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Veil",
)
