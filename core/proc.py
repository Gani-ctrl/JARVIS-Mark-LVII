"""Hidden subprocess helpers so helper binaries never flash a console on Windows."""
from __future__ import annotations

import subprocess
import sys
from typing import Any


def hidden_popen_kwargs() -> dict[str, Any]:
    """Return kwargs that hide console windows for child processes on Windows."""
    if sys.platform != "win32":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
    return {
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        "startupinfo": si,
    }


def run_hidden(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
    """Run a subprocess without flashing a console window on Windows."""
    merged = hidden_popen_kwargs()
    merged.update(kwargs)
    return subprocess.run(cmd, **merged)


def popen_hidden(cmd: list[str], **kwargs: Any) -> subprocess.Popen:
    """Start a background subprocess without flashing a console window on Windows."""
    merged = hidden_popen_kwargs()
    merged.update(kwargs)
    return subprocess.Popen(cmd, **merged)
