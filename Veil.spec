# -*- mode: python ; coding: utf-8 -*-
"""Ultra-lightweight PyInstaller spec for Veil v2 CLI Harness (zero CUDA/Whisper/Kokoro bloat)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)

datas = [(str(ROOT / "veil" / "assets"), "veil/assets")]
for pkg in ("certifi", "truststore"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

hiddenimports = [
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebChannel",
    "PySide6.QtNetwork",
    "comtypes.stream",
    *collect_submodules("comtypes"),
    *collect_submodules("mss"),
]

a = Analysis(
    [str(ROOT / "veil" / "__main__.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "pytest", "faster_whisper", "ctranslate2", "kokoro_onnx", "onnxruntime", "torch", "nvidia", "av"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Veil", console=False, icon=str(ROOT / "veil" / "assets" / "veil.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="Veil")
