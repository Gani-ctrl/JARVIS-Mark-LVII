"""Launch-at-login support (Windows current-user registry)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional, Tuple

try:
    import winreg  # type: ignore
except Exception:  # pragma: no cover - non-Windows
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "JARVIS-Mark-LVII"


def _launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    main_py = Path(__file__).resolve().parents[2] / "main.py"
    python = sys.executable
    return f'"{python}" "{main_py}"'


def _is_windows() -> bool:
    return os.name == "nt" and winreg is not None


def is_enabled() -> Tuple[bool, Optional[str]]:
    if not _is_windows():
        return False, "unsupported platform"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            try:
                val, _ = winreg.QueryValueEx(key, VALUE_NAME)
                return True, None
            except FileNotFoundError:
                return False, None
    except FileNotFoundError:
        return False, None
    except Exception as exc:
        return False, str(exc)


def enable() -> Tuple[bool, Optional[str]]:
    if not _is_windows():
        return False, "unsupported platform"
    cmd = _launch_command()
    if not cmd:
        return False, "invalid launch command"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, cmd)
        return True, None
    except Exception as exc:
        return False, str(exc)


def disable() -> Tuple[bool, Optional[str]]:
    if not _is_windows():
        return False, "unsupported platform"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass
        return True, None
    except Exception as exc:
        return False, str(exc)


def set_enabled(enabled: bool) -> Tuple[bool, Optional[str]]:
    return enable() if enabled else disable()
