"""JARVIS action — Check for updates on GitHub Releases and download/apply."""
from __future__ import annotations

from core.updater import check_for_update, download_and_install_update

ACTION = {
    "name": "check_updates",
    "description": (
        "Check GitHub Releases for a newer version of JARVIS. "
        "Set install=true to download, verify SHA-256, and install the latest update automatically."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "install": {
                "type": "BOOLEAN",
                "description": "If true and an update is available, download and install it.",
            },
        },
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    install = bool((parameters or {}).get("install", False))
    if install:
        res = download_and_install_update()
        if not res.get("ok"):
            msg = f"Update failed: {res.get('error', 'unknown error')}"
        elif res.get("installed"):
            msg = f"Downloading and installing JARVIS v{res['version']} silently now."
        else:
            msg = res.get("message") or f"Downloaded update to {res.get('path', '')}."
    else:
        res = check_for_update()
        if not res.get("ok"):
            msg = f"Could not check for updates: {res.get('error', 'network error')} (current: v{res.get('current')})."
        elif res.get("update_available"):
            msg = f"Update available: v{res['latest']} (you are on v{res['current']}). Say 'install update' to update automatically."
        else:
            msg = f"JARVIS is up to date (v{res.get('current')}, latest: v{res.get('latest')})."

    if player is not None:
        player.write_log(f"SYS: {msg}")
    return msg
