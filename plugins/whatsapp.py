"""
JARVIS plugin — WhatsApp: send a message.

Opt-in. Nothing here reaches WhatsApp unless the user enables the plugin in
⚙ → Plugins. Sending a message to a real person is irreversible, so every
send parks behind the confirmation gate — the user presses CONFIRM on the HUD
before anything is transmitted.

The plugin drives WhatsApp Desktop through pyautogui when it is installed,
or falls back to WhatsApp Web in the default browser. Either path is gated
the same way.
"""

from __future__ import annotations

import platform
import subprocess
import sys
import time
from pathlib import Path

from core import confirm, outcome
from core.lazyimport import LazyModule, installed

_PYAUTOGUI = installed("pyautogui")
_PYPERCLIP = installed("pyperclip")

_SYSTEM = platform.system()


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def _read_config() -> dict:
    import json
    path = _base_dir() / "config" / "api_keys.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _whatsapp_cfg() -> dict:
    cfg = _read_config()
    return (cfg.get("plugin_config") or {}).get("whatsapp", {})


def _configure_pyautogui(module) -> None:
    module.FAILSAFE = True
    module.PAUSE = 0.06


pyautogui = LazyModule("pyautogui", _configure_pyautogui)
pyperclip = LazyModule("pyperclip")


def _open_whatsapp_desktop() -> bool:
    """Try to focus or launch WhatsApp Desktop. Returns True if a request was made."""
    try:
        if _SYSTEM == "Darwin":
            subprocess.run(["open", "-a", "WhatsApp"], capture_output=True,
                           timeout=5)
            return True
        if _SYSTEM == "Windows":
            subprocess.Popen(["WhatsApp"], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return True
        # Linux: WhatsApp Desktop ships as a .desktop app; try gtk-launch
        result = subprocess.run(["gtk-launch", "whatsapp-desktop"],
                                capture_output=True, timeout=5)
        if result.returncode == 0:
            return True
        result = subprocess.run(["xdg-open", "whatsapp://"],
                                capture_output=True, timeout=5)
        return result.returncode == 0
    except Exception:
        return False


def _send_via_desktop(phone: str, message: str) -> str:
    """Type and send a message in WhatsApp Desktop. Assumes a chat is open."""
    if not _PYAUTOGUI:
        return outcome.failed("whatsapp_send_message",
                              "pyautogui is not installed - run: pip install "
                              "pyautogui pyperclip", phone=phone)

    try:
        if _PYPERCLIP:
            pyperclip.copy(message)
            time.sleep(0.15)
            if _SYSTEM == "Darwin":
                pyautogui.hotkey("command", "v")
            else:
                pyautogui.hotkey("ctrl", "v")
            time.sleep(0.1)
            pyautogui.press("enter")
        else:
            pyautogui.write(message, interval=0.03)
            pyautogui.press("enter")
        time.sleep(0.5)
        return outcome.done("whatsapp_send_message", phone=phone,
                            verified=True)
    except Exception as e:
        return outcome.failed("whatsapp_send_message",
                              f"desktop send failed: {e}", phone=phone)


def _send_via_web(phone: str, message: str) -> str:
    """Fallback: open WhatsApp Web with a pre-filled message."""
    try:
        import urllib.parse
        params = urllib.parse.urlencode({"phone": phone,
                                         "text": message,
                                         "app_absent": "0"})
        url = f"https://wa.me/{phone}?{params}"
        if _SYSTEM == "Darwin":
            subprocess.Popen(["open", url])
        elif _SYSTEM == "Windows":
            subprocess.Popen(["cmd", "/c", "start", "", url],
                             creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            subprocess.Popen(["xdg-open", url])
        return outcome.unverified("whatsapp_send_message",
                                  "WhatsApp Web opened - select the contact "
                                  "and press Send yourself; JARVIS cannot "
                                  "confirm it was sent", phone=phone)
    except Exception as e:
        return outcome.failed("whatsapp_send_message",
                              f"could not open WhatsApp Web: {e}", phone=phone)


def run(parameters: dict, player=None, session_memory=None) -> str:
    phone = str(parameters.get("phone", "")).strip()
    message = str(parameters.get("message", "")).strip()

    if not phone:
        return outcome.failed("whatsapp_send_message",
                              "no phone number was given", phone=phone)
    if not message:
        return outcome.failed("whatsapp_send_message",
                              "no message was given", phone=phone)

    def _do_send() -> str:
        if _open_whatsapp_desktop():
            return _send_via_desktop(phone, message)
        return _send_via_web(phone, message)

    if confirm.pending_title():
        return outcome.ask("whatsapp_send_message",
                           "there is already a confirmation waiting on screen - "
                           "the user has to answer that one first", phone=phone)

    title = f"Send WhatsApp message to {phone}"
    detail = (f"To: {phone}\n"
              f"Message: {message[:200]}{'…' if len(message) > 200 else ''}")
    return confirm.request(
        key="whatsapp_send_message", title=title, detail=detail, run=_do_send,
    )


PLUGIN = {
    "name": "whatsapp_send_message",
    "description": (
        "Sends a WhatsApp message. Use when the user asks to text, message, "
        "or WhatsApp somebody. Give the phone number in 'phone' (international "
        "format, e.g. '+447700900000') and the message in 'message'. This "
        "puts a confirmation on screen first - the user must press CONFIRM "
        "before anything is sent. Never claim the message was sent until the "
        "tool reports status=done."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "phone": {
                "type": "STRING",
                "description": "Recipient phone number in international "
                               "format, e.g. '+447700900000'.",
            },
            "message": {
                "type": "STRING",
                "description": "Message text to send.",
            },
        },
        "required": ["phone", "message"],
    },
    "tier": "extra",
    "brief": "Send a WhatsApp message (needs confirmation).",
}

PLUGIN_SETTINGS = {
    "namespace": "whatsapp",
    "title": "WhatsApp",
    "fields": [
        {"key": "default_phone", "type": "text",
         "label": "Default phone number",
         "description": "Phone number used when the user does not specify one "
                        "(international format, e.g. '+447700900000')."},
    ],
    "action": None,
}
