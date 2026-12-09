"""Windows application resolver & top-level window verifier (Section 1)."""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from core.proc import popen_hidden, run_hidden

APP_ALIASES: dict[str, str] = {
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "whatsapp": "WhatsApp",
    "vscode": "code",
    "vs code": "code",
    "notepad": "notepad.exe",
    "paint": "mspaint.exe",
    "ms paint": "mspaint.exe",
    "calc": "calc.exe",
    "calculator": "calc.exe",
    "spotify": "Spotify",
    "edge": "msedge.exe",
    "explorer": "explorer.exe",
    "terminal": "wt.exe",
}


def find_start_menu_shortcut(name: str) -> Path | None:
    """Fuzzy-match a .lnk shortcut in Windows Start Menu folders."""
    if sys.platform != "win32":
        return None
    target = name.lower().strip()
    roots = [
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]
    for root in roots:
        if not root.exists():
            continue
        for lnk in root.rglob("*.lnk"):
            if target in lnk.stem.lower():
                return lnk
    return None


def find_uwp_app_id(name: str) -> str | None:
    """Query PowerShell Get-StartApps for Store/UWP AppID (e.g. WhatsApp)."""
    if sys.platform != "win32":
        return None
    try:
        res = run_hidden(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-StartApps | ConvertTo-Json -Compress",
            ],
            capture_output=True,
            text=True,
            timeout=6,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
        items = json.loads(res.stdout)
        if isinstance(items, dict):
            items = [items]
        target = name.lower().strip()
        for item in items:
            app_name = str(item.get("Name", "")).lower()
            if target in app_name:
                return str(item.get("AppID", ""))
    except Exception:
        return None
    return None


def verify_window(name: str, timeout: float = 8.0) -> str | None:
    """Poll top-level windows on Windows; return matching title or None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        user32 = ctypes.windll.user32
        target = name.lower().strip()
        deadline = time.monotonic() + timeout
        found: list[str] = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def _enum_cb(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    title = buf.value
                    if target in title.lower():
                        found.append(title)
                        return False
            return True

        while time.monotonic() < deadline:
            found.clear()
            user32.EnumWindows(_enum_cb, 0)
            if found:
                return found[0]
            time.sleep(0.35)
    except Exception:
        return None
    return None


def resolve_and_launch_windows(name: str) -> dict[str, Any]:
    """Fallback chain for launching any app on Windows and verifying its window."""
    query = APP_ALIASES.get(name.lower().strip(), name.strip())
    method = "none"

    # 1. Existing window check
    existing = verify_window(name, timeout=0.5)
    if existing:
        return {"ok": True, "method_used": "existing_window", "window_title": existing}

    # 2. Direct executable / PATH
    exe = shutil.which(query)
    if exe:
        popen_hidden([exe])
        method = "which"
    else:
        # 3. Start Menu .lnk
        lnk = find_start_menu_shortcut(name)
        if lnk:
            os.startfile(str(lnk))  # type: ignore[attr-defined]
            method = "start_menu_lnk"
        else:
            # 4. UWP / Microsoft Store
            appid = find_uwp_app_id(name)
            if appid:
                popen_hidden(["explorer.exe", f"shell:AppsFolder\\{appid}"])
                method = "uwp_startapps"

    if method == "none":
        return {"ok": False, "method_used": "none", "window_title": None, "error": f"Could not resolve {name}"}

    title = verify_window(name, timeout=8.0)
    if title:
        return {"ok": True, "method_used": method, "window_title": title}
    return {"ok": False, "method_used": method, "window_title": None, "error": f"Launched via {method}, window not verified"}
