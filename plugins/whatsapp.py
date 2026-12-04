"""
JARVIS plugin — Official WhatsApp Business Platform Cloud API integration.

Never fakes connectivity or pretends unofficial UI automation is an official
Cloud API connection. If Meta Business Phone Number ID + System User Access Token
are not configured and verified against graph.facebook.com, status stays
Not Configured / Disconnected and message sends report an honest setup requirement.
Every send requires explicit user CONFIRM on screen before calling the Meta API.
"""

from __future__ import annotations

from core import confirm, integrations, outcome
from memory import config_manager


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

        st = integrations.get_status("whatsapp")
        if st["state"] == integrations.STATE_NOT_CONFIGURED:
            return outcome.failed(
                "whatsapp_send_message",
                "WhatsApp Business Cloud API is Not Configured. Open Settings → Integrations → WhatsApp "
                "and configure Meta App ID, Business Phone Number ID, Permanent Access Token, and Webhook Verify Token.",
                phone=phone,
            )

        if not st["has_token"]:
            return outcome.failed(
                "whatsapp_send_message",
                "WhatsApp Cloud API access token is missing. Configure it in Settings → Integrations → WhatsApp.",
                phone=phone,
            )

        if not phone:
            return outcome.failed("whatsapp_send_message", "no recipient phone number was given", phone=phone)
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
        "Send a message via the official WhatsApp Business Platform Cloud API (Meta Graph API). "
        "Requires confirmed Meta Phone Number ID and Access Token in Settings → Integrations. "
        "Puts a confirmation banner on screen first — never claim sent until status=done."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["send", "status"],
                "description": "Operation to perform (default: 'send').",
            },
            "phone": {
                "type": "STRING",
                "description": "Recipient phone number with country code, e.g. '+917654212171'.",
            },
            "message": {
                "type": "STRING",
                "description": "Message text to deliver.",
            },
        },
        "required": [],
    },
    "tier": "extra",
    "brief": "Send WhatsApp message via official Meta Cloud API (needs confirmation).",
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
