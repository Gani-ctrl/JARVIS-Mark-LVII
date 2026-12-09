"""JARVIS action — Check for updates on GitHub Releases and download/apply."""
from __future__ import annotations

from core.updater import check_for_update

ACTION = {
    "name": "check_updates",
    "description": "Check GitHub Releases for a newer version of JARVIS and report current vs latest version.",
    "parameters": {
        "type": "OBJECT",
        "properties": {},
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    res = check_for_update()
    if not res.get("ok"):
        msg = f"Could not check for updates: {res.get('error', 'network error')} (current: v{res.get('current')})."
    elif res.get("update_available"):
        msg = f"Update available: v{res['latest']} (you are on v{res['current']}). Download at {res.get('url', '')}"
    else:
        msg = f"JARVIS is up to date (v{res.get('current')}, latest: v{res.get('latest')})."
    if player is not None:
        player.write_log(f"SYS: {msg}")
    return msg
