# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Jarvis (Mark LVII) — onedir, windowed."""
import sys
from pathlib import Path

ROOT = Path(SPECPATH)
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

datas = [
    (str(ROOT / "VERSION"), "."),
    (str(ROOT / "config" / "jarvis.ico"), "config"),
    (str(ROOT / "assets" / "icons"), "assets/icons"),
    (str(ROOT / "config" / "jarvis-16.png"), "config"),
    (str(ROOT / "config" / "jarvis-32.png"), "config"),
    (str(ROOT / "config" / "jarvis-48.png"), "config"),
    (str(ROOT / "config" / "jarvis-64.png"), "config"),
    (str(ROOT / "config" / "jarvis-128.png"), "config"),
    (str(ROOT / "config" / "jarvis-256.png"), "config"),
    (str(ROOT / "config" / "jarvis-512.png"), "config"),
    (str(ROOT / "config" / "api_keys.example.json"), "config"),
    (str(ROOT / "ui_kit"), "ui_kit"),
    (str(ROOT / "agents"), "agents"),
    (str(ROOT / "actions"), "actions"),
    (str(ROOT / "plugins"), "plugins"),
    (str(ROOT / "core" / "face_model.obj"), "core"),
    (str(ROOT / "core" / "prompt.txt"), "core"),
    (str(ROOT / "dashboard" / "static"), "dashboard/static"),
]

# Include Piper voice models if present
voices_dir = ROOT / "providers" / "voices"
if voices_dir.exists():
    datas.append((str(voices_dir), "providers/voices"))

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "core.platform_adapter",
        "core.identity_store",
        "core.identity_engine",
        "core.updater",
        "core.paths",
        "core.avatar",
        "core.avatar_mesh",
        "core.drive_sync",
        "core.integrations",
        "gui.icons",
        "gui.modern_shell",
        "gui.reactor",
        "gui.color_picker",
        "gui.onboarding",
        "win32crypt",
        "cryptography",
        "sklearn.feature_extraction.text",
        "sklearn.metrics.pairwise",
        "wmi",
        "pynvml",
        "psutil",
        "pyautogui",
        "pyscreeze",
        "pytweening",
        "mouseinfo",
        "pymsgbox",
        "pygetwindow",
        "pyrect",
        "pyperclip",
        "pywinauto",
        "comtypes",
        "win32api",
        "win32gui",
        "win32con",
        "yt_dlp",
        "mss",
        "cv2",
        "youtube_transcript_api",
        "providers.llm_ollama",
        "providers.llm_openai",
        "providers.llm_openrouter",
        "providers.engine_pipeline",
        "plugins.circuit_diagram",
        "platformdirs",
        "googleapiclient.discovery",
        "google_auth_oauthlib.flow",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "tkinter",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Jarvis",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "config" / ("jarvis.ico" if sys.platform == "win32" else "jarvis-256.png")),
    version=str(ROOT / "installer" / "version_info.txt") if sys.platform == "win32" else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Jarvis",
)
