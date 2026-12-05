"""
JARVIS plugin — Software Updates & In-App Update Center.
"""

from __future__ import annotations

import json

from core import outcome
from core.updater import UpdateManager

_UPDATER: UpdateManager | None = None


def _get_updater() -> UpdateManager:
    global _UPDATER
    if _UPDATER is None:
        _UPDATER = UpdateManager()
    return _UPDATER


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "status").strip().lower()
        mgr = _get_updater()

        if action == "status":
            return json.dumps(
                {
                    "current_version": mgr.current_version(),
                    "status": mgr.status,
                    "channel": mgr.state.get("channel", "stable"),
                    "auto_check": mgr.state.get("auto_check", True),
                    "auto_download": mgr.state.get("auto_download", True),
                    "auto_install": mgr.state.get("auto_install", False),
                    "last_check": mgr.state.get("last_check"),
                    "last_success": mgr.state.get("last_success"),
                    "restart_required": mgr.state.get("restart_required", False),
                },
                indent=2,
            )

        if action == "set_channel":
            ch = str(params.get("channel") or "stable").strip().lower()
            if ch not in ("stable", "beta"):
                return outcome.failed("software_updates", "channel must be 'stable' or 'beta'.")
            mgr.state["channel"] = ch
            mgr._save_state()
            return f"Update channel set to {ch}."

        if action == "configure":
            for key in ("auto_check", "auto_download", "auto_install"):
                if key in params:
                    mgr.state[key] = bool(params[key])
            mgr._save_state()
            return "Update preferences saved."

        if action == "history":
            return json.dumps(mgr.state.get("history", []), indent=2)

        if action == "rollback":
            reason = str(params.get("reason") or "User-requested rollback")
            return mgr.record_rollback(mgr.current_version(), reason)

        if action == "check":
            return (
                f"Current version: {mgr.current_version()} (channel: {mgr.state.get('channel', 'stable')}). "
                "Update endpoint check requires a published signed release manifest."
            )

        return outcome.failed("software_updates", f"Unknown action: {action}")
    except Exception as exc:
        return outcome.failed("software_updates", f"Updater error: {exc}")


PLUGIN = {
    "name": "software_updates",
    "description": "Manage JARVIS software updates: check status, set channel (stable/beta), configure auto-update, view history, or rollback.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["status", "check", "set_channel", "configure", "history", "rollback"],
            },
            "channel": {"type": "STRING", "enum": ["stable", "beta"]},
            "auto_check": {"type": "BOOLEAN"},
            "auto_download": {"type": "BOOLEAN"},
            "auto_install": {"type": "BOOLEAN"},
            "reason": {"type": "STRING"},
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "In-app software update center.",
}
