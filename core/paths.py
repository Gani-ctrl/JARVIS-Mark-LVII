"""Cross-platform path and resource resolution for Jarvis (Mark LVII).

Works identically in:
- Development (running from source)
- PyInstaller onedir / onefile bundles (``sys._MEIPASS``)
- Windows (``%APPDATA%\\Jarvis``) and Linux (``~/.local/share/Jarvis``)
"""
from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = "Jarvis"
APP_AUTHOR = "Mohit Raj"


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def bundle_dir() -> Path:
    """Return the root directory containing bundled read-only resources."""
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent


def resource_path(relative: str | Path) -> Path:
    """Resolve a bundled resource (fonts, icons, voices, VERSION, etc.)."""
    return bundle_dir() / relative


def get_version() -> str:
    """Read the canonical version string from the VERSION file."""
    ver_file = resource_path("VERSION")
    try:
        return ver_file.read_text(encoding="utf-8").strip() or "0.5.0"
    except OSError:
        return "0.5.0"


def get_data_dir() -> Path:
    """Return the writable per-user data directory.

    On Windows: ``%APPDATA%\\Jarvis`` (never inside Program Files).
    On Linux:   ``~/.local/share/Jarvis`` (or ``$XDG_DATA_HOME/Jarvis``).
    """
    try:
        from platformdirs import user_data_dir
        base = Path(user_data_dir(APP_NAME, appauthor=False, roaming=True))
    except Exception:
        if sys.platform == "win32":
            appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
            base = Path(appdata) / APP_NAME
        else:
            xdg = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
            base = Path(xdg) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_config_dir() -> Path:
    d = get_data_dir() / "config"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_logs_dir() -> Path:
    d = get_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_models_dir() -> Path:
    d = get_data_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_memory_dir() -> Path:
    d = get_data_dir() / "memory"
    d.mkdir(parents=True, exist_ok=True)
    return d


def setup_utf8_and_logging() -> Path:
    """Configure UTF-8 streams (safe in windowed mode) and file logging."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass

    log_file = get_logs_dir() / "jarvis.log"
    root_logger = logging.getLogger()
    if not any(isinstance(h, RotatingFileHandler) for h in root_logger.handlers):
        handler = RotatingFileHandler(
            log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        root_logger.addHandler(handler)
        if root_logger.level == logging.NOTSET:
            root_logger.setLevel(logging.INFO)
    return log_file
