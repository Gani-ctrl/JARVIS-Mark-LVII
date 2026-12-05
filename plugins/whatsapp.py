"""
JARVIS plugin — Official WhatsApp integration (Meta Cloud API + wa.me Click-to-Chat).

Supports:
1. `send`      — Automated delivery via official Meta WhatsApp Business Cloud API
                 (requires confirmed Meta credentials and explicit user CONFIRM).
2. `open_chat` — Official https://wa.me/<phone>?text=<encoded> click-to-chat link
                 opened in the system's default browser / WhatsApp Desktop.
                 Honest reporting: opening a chat does NOT mean a message was sent.
3. `open`      — Launch WhatsApp Desktop if installed, or fall back to WhatsApp Web.
4. `status`    — Report current Meta Cloud API configuration & connection state.
"""

from __future__ import annotations

from urllib.parse import quote

from core import confirm, integrations, outcome, platform_adapter
from memory import config_manager


def normalize_phone(phone: str) -> str:
    """Normalize a phone number to international E.164 digits (without '+').

    Strips spaces, dashes, brackets, and leading '+' or '00'.
    Raises ValueError if the resulting digit string is not 7-15 digits.
    """
    raw = (phone or "").strip()
    if raw.startswith("00"):
        raw = raw[2:]
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) < 7 or len(digits) > 15:
        raise ValueError(
            "Invalid phone number. Provide an international number with country code (7-15 digits, e.g. +917654212171)."
        )
    return digits


def build_click_to_chat_url(phone: str, message: str = "") -> str:
    """Build an official https://wa.me/ click-to-chat URL."""
    digits = normalize_phone(phone)
    base = f"https://wa.me/{digits}"
    if message:
        return f"{base}?text={quote(message, safe='')}"
    return base


def _open_whatsapp_app() -> str:
    adapter = platform_adapter.get_adapter()
    ok, detail = adapter.open_app("WhatsApp")
    if ok:
        return f"Opened WhatsApp ({detail})."
    ok_web, web_detail = adapter.open_url("https://web.whatsapp.com")
    if ok_web:
        return f"WhatsApp Desktop not found; opened WhatsApp Web in your browser ({web_detail})."
    return outcome.failed("whatsapp_send_message", f"Could not open WhatsApp: {detail}; {web_detail}")


def _open_whatsapp_chat(phone: str, message: str) -> str:
    if not phone:
        return outcome.failed("whatsapp_send_message", "no recipient phone number was given", phone=phone)
    try:
        url = build_click_to_chat_url(phone, message)
    except ValueError as exc:
        return outcome.failed("whatsapp_send_message", str(exc), phone=phone)

    adapter = platform_adapter.get_adapter()
    ok, detail = adapter.open_url(url)
    if not ok:
        return outcome.failed("whatsapp_send_message", f"Failed to open WhatsApp chat URL: {detail}", phone=phone)

    note = "with your pre-filled message" if message else ""
    return (
        f"Opened WhatsApp chat for {phone} {note} in your browser ({detail}). "
        "Please review and press Send in WhatsApp — the message has not been sent automatically."
    ).replace("  ", " ")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "send").strip().lower()
        phone = str(params.get("phone") or "").strip()
        if not phone:
            phone = str(config_manager.get_plugin_setting("whatsapp", "default_phone", "") or "").strip()
        message = str(params.get("message") or "").strip()

        if action == "status":
            st = integrations.get_status("whatsapp")
            acct = f" ({st['account']})" if st.get("account") else ""
            return f"WhatsApp Cloud API status: {st['state']}{acct}. {st.get('detail') or ''}".strip()

        if action == "open":
            return _open_whatsapp_app()

        if action in ("open_chat", "chat", "click_to_chat"):
            return _open_whatsapp_chat(phone, message)

        # Default: action == "send"
        # If Meta Cloud API is not configured, fall back seamlessly to wa.me click-to-chat
        # (when a phone number is given) or opening WhatsApp on screen (for screen control).
        st = integrations.get_status("whatsapp")
        if st["state"] == integrations.STATE_NOT_CONFIGURED or not st["has_token"]:
            if phone:
                return _open_whatsapp_chat(phone, message)
            app_res = _open_whatsapp_app()
            return (
                f"{app_res} Meta Cloud API is not configured, so use screen control "
                "to search the contact and send the message on screen."
            )

        if not phone:
            return outcome.failed("whatsapp_send_message", "no recipient phone number was given", phone=phone)
        try:
            normalize_phone(phone)
        except ValueError as exc:
            return outcome.failed("whatsapp_send_message", str(exc), phone=phone)
        if not message:
            return outcome.failed("whatsapp_send_message", "no message text was given", phone=phone)

        def _do_send() -> str:
            try:
                res = integrations.whatsapp_send_message(phone=phone, message=message)
                msg_id = ""
                msgs = res.get("messages") or []
                if msgs and isinstance(msgs[0], dict):
                    msg_id = str(msgs[0].get("id") or "")
                return outcome.done(
                    "whatsapp_send_message",
                    phone=phone,
                    message_id=msg_id,
                    verified=True,
                )
            except Exception as exc:
                return outcome.failed("whatsapp_send_message", f"WhatsApp Cloud API failed: {exc}", phone=phone)

        if confirm.pending_title():
            return outcome.ask(
                "whatsapp_send_message",
                "there is already a confirmation waiting on screen - the user has to answer that one first",
                phone=phone,
            )

        title = f"Send WhatsApp message to {phone}"
        detail = f"To: {phone}\nVia: Official Meta WhatsApp Cloud API\nMessage: {message[:200]}{'…' if len(message) > 200 else ''}"
        return confirm.request(key="whatsapp_send_message", title=title, detail=detail, run=_do_send)
    except Exception as exc:
        return outcome.failed("whatsapp_send_message", f"WhatsApp error: {exc}")


PLUGIN = {
    "name": "whatsapp_send_message",
    "description": (
        "WhatsApp integration supporting official Meta Business Cloud API ('send', 'status') "
        "and official wa.me click-to-chat ('open_chat', 'open'). "
        "Cloud API 'send' puts a confirmation banner on screen first — never claim sent until status=done. "
        "'open_chat' opens https://wa.me/<phone>?text=<msg> in the browser for the user to send manually."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["send", "open_chat", "open", "status"],
                "description": "Operation to perform (default: 'send'). Use 'open_chat' for wa.me click-to-chat.",
            },
            "phone": {
                "type": "STRING",
                "description": "Recipient phone number with country code, e.g. '+917654212171'.",
            },
            "message": {
                "type": "STRING",
                "description": "Message text to deliver or pre-fill.",
            },
        },
        "required": [],
    },
    "tier": "extra",
    "brief": "Send WhatsApp message via Meta Cloud API or open wa.me click-to-chat.",
}

PLUGIN_SETTINGS = {
    "namespace": "whatsapp",
    "title": "WhatsApp Business Cloud API",
    "fields": [
        {
            "key": "default_phone",
            "type": "text",
            "label": "Default recipient phone",
            "description": "Optional fallback international number (e.g. +917654212171).",
        },
    ],
    "action": {
        "label": "Test WhatsApp Cloud API",
        "run": lambda _vals: (
            (res := integrations.test_connection("whatsapp"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
