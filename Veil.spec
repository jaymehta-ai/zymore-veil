# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Veil standalone Windows app (with QtWebEngine, Silero VAD, CUDA 12, and Kokoro/Edge TTS)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH)
VENV_SITE = ROOT / ".venv" / "Lib" / "site-packages"

datas = [
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "veil" / "assets"), "veil/assets"),
    (str(ROOT / "veil" / "voice" / "models.json"), "veil/voice"),
]
if (ROOT / "frontend" / "dist").is_dir():
    datas.append((str(ROOT / "frontend" / "dist"), "frontend/dist"))
binaries = []
hiddenimports = [
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebChannel",
    "PySide6.QtNetwork",
    "comtypes.stream",
    "pyaudiowpatch",
    "winpty",
    "pyte",
    "websockets",
    "websockets.asyncio.server",
    "websockets.asyncio.client",
    "websockets.http11",
    "websockets.datastructures",
    "pywebpush",
    "py_vapid",
    "dxcam",
    "winocr",
    "faster_whisper",
    "kokoro_onnx",
    "edge_tts",
    "av",
]

for pkg in ("faster_whisper", "kokoro_onnx", "espeakng_loader", "phonemizer", "certifi", "truststore"):
    try:
        datas += collect_data_files(pkg)
    except Exception:
        pass

for pkg in ("ctranslate2", "onnxruntime", "av", "_sounddevice_data", "pyaudiowpatch", "winpty", "dxcam"):
    try:
        binaries += collect_dynamic_libs(pkg)
        datas += collect_data_files(pkg)
    except Exception:
        pass

# Bundle NVIDIA CUDA 12 runtime DLLs (cublas, cudnn, nvrtc) so GPU acceleration works out of the box.
nvidia_dir = VENV_SITE / "nvidia"
if nvidia_dir.is_dir():
    for bin_dir in nvidia_dir.glob("*/bin"):
        pkg_name = bin_dir.parent.name
        for dll in bin_dir.glob("*.dll"):
            binaries.append((str(dll), f"nvidia/{pkg_name}/bin"))

for pkg in ("comtypes", "av", "kokoro_onnx", "edge_tts", "mss", "websockets", "winrt"):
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
    excludes=["tkinter", "matplotlib", "pytest"],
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
