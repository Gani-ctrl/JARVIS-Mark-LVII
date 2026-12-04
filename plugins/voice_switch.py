"""Voice switching plugin — lets the user change and audition JARVIS voices live."""

from __future__ import annotations

import threading
from typing import Any

from memory.config_manager import AVAILABLE_VOICES, get_voice, save_voice

PLUGIN = {
    "name": "change_voice",
    "description": (
        "Switch JARVIS's speaking voice live and demonstrate it to the user. "
        "Use whenever the user says 'change your voice', 'apna voice change karo', "
        "'doosri awaaz mein bolo', 'try another voice', or names a voice "
        "(Charon, Puck, Kore, Fenrir, Aoede)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["next", "set", "list"],
                "description": "next = cycle to the next voice; set = switch to voice_name; list = list voices.",
            },
            "voice_name": {
                "type": "STRING",
                "description": "Target voice when action=set: Charon, Puck, Kore, Fenrir, or Aoede.",
            },
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    """Switch voice in config and trigger live session rebuild in the new voice."""
    try:
        action = str((parameters or {}).get("action") or "next").lower()
        current = get_voice()

        if action == "list":
            return f"Currently using {current}. Available voices: {', '.join(AVAILABLE_VOICES)}."

        if action == "set":
            raw = str((parameters or {}).get("voice_name") or "").strip().capitalize()
            if raw not in AVAILABLE_VOICES:
                return f"Unknown voice '{raw}'. Available voices are: {', '.join(AVAILABLE_VOICES)}."
            target = raw
        else:
            idx = AVAILABLE_VOICES.index(current) if current in AVAILABLE_VOICES else 0
            target = AVAILABLE_VOICES[(idx + 1) % len(AVAILABLE_VOICES)]

        save_voice(target)
        if player is not None:
            try:
                player.write_log(f"SYS: Switching voice from {current} to {target}…")
            except Exception:
                pass
            cb = getattr(player, "on_voice_change", None)
            if callable(cb):
                threading.Timer(0.15, cb).start()
                return f"Switching voice to {target} now."

        return f"Voice saved as {target}."
    except Exception as exc:
        return f"Could not switch voice: {exc}"
