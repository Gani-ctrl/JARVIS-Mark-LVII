"""
JARVIS plugin — Gmail: send an email.

Opt-in. Nothing here reaches Google unless the user enables the plugin in
⚙ → Plugins and fills in credentials. Sending mail is irreversible, so every
send parks behind the confirmation gate — the user presses CONFIRM on the HUD
before anything is transmitted.

The plugin talks to Gmail through Google's API when the libraries are
installed; otherwise it falls back to opening compose in the default browser
so the user can review and hit send themselves. Either path is gated the same
way.
"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from pathlib import Path

from core import confirm, outcome
from core.lazyimport import installed

_REQUESTS = installed("requests")

_SYSTEM = platform.system()


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def _read_config() -> dict:
    path = _base_dir() / "config" / "api_keys.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _gmail_creds() -> dict:
    cfg = _read_config()
    return (cfg.get("plugin_config") or {}).get("gmail", {})


def _send_via_api(to: str, subject: str, body: str) -> str:
    """Send through Gmail API. Returns an outcome string."""
    if not _REQUESTS:
        return outcome.failed("gmail_send_email",
                              "the 'requests' library is not installed, so the "
                              "Gmail API path is unavailable - run: pip install "
                              "requests google-auth google-api-python-client",
                              to=to, subject=subject)

    creds = _gmail_creds()
    access_token = creds.get("access_token")
    if not access_token:
        return outcome.failed("gmail_send_email",
                              "no Gmail access token stored - open ⚙ → Plugins → "
                              "Gmail and connect an account first", to=to,
                              subject=subject)

    try:
        requests = __import__("requests")
        url = ("https://gmail.googleapis.com/gmail/v1/users/me/messages/send")
        import base64
        from email.mime.text import MIMEText
        mime = MIMEText(body)
        mime["to"] = to
        mime["subject"] = subject
        raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {access_token}",
                     "Content-Type": "application/json"},
            json={"raw": raw}, timeout=20,
        )
        if resp.status_code == 200:
            return outcome.done("gmail_send_email", to=to, subject=subject,
                                verified=True)
        return outcome.failed("gmail_send_email",
                              f"Gmail API returned {resp.status_code}: "
                              f"{resp.text[:200]}", to=to, subject=subject)
    except Exception as e:
        return outcome.failed("gmail_send_email", f"send failed: {e}",
                              to=to, subject=subject)


def _send_via_browser(to: str, subject: str, body: str) -> str:
    """Fallback: open Gmail compose in the default browser. The user clicks send."""
    try:
        import urllib.parse
        params = urllib.parse.urlencode({"to": to, "su": subject, "body": body})
        url = f"https://mail.google.com/mail/?view=compose&{params}"
        if _SYSTEM == "Darwin":
            subprocess.Popen(["open", url])
        elif _SYSTEM == "Windows":
            subprocess.Popen(["cmd", "/c", "start", "", url],
                             creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            subprocess.Popen(["xdg-open", url])
        return outcome.unverified("gmail_send_email",
                                  "Gmail compose opened in your browser - review "
                                  "and press Send yourself; JARVIS cannot confirm "
                                  "it was sent", to=to, subject=subject)
    except Exception as e:
        return outcome.failed("gmail_send_email", f"could not open compose: {e}",
                              to=to, subject=subject)


def run(parameters: dict, player=None, session_memory=None) -> str:
    to = str(parameters.get("to", "")).strip()
    subject = str(parameters.get("subject", "")).strip()
    body = str(parameters.get("body", "")).strip()

    if not to or "@" not in to:
        return outcome.failed("gmail_send_email",
                              "no recipient email address was given", to=to)
    if not subject and not body:
        return outcome.failed("gmail_send_email",
                              "nothing to send - give a subject or a body",
                              to=to)

    def _do_send() -> str:
        if _REQUESTS and _gmail_creds().get("access_token"):
            return _send_via_api(to, subject, body)
        return _send_via_browser(to, subject, body)

    if confirm.pending_title():
        return outcome.ask("gmail_send_email",
                           "there is already a confirmation waiting on screen - "
                           "the user has to answer that one first", to=to,
                           subject=subject)

    title = f"Send email to {to}"
    detail = (f"To: {to}\nSubject: {subject or '(none)'}\n"
              f"Body: {body[:200]}{'…' if len(body) > 200 else ''}")
    return confirm.request(
        key="gmail_send_email", title=title, detail=detail, run=_do_send,
    )


PLUGIN = {
    "name": "gmail_send_email",
    "description": (
        "Sends an email through Gmail. Use when the user asks to email, mail, "
        "or send a message to an email address. Give the recipient in 'to', "
        "the subject in 'subject', and the message in 'body'. This puts a "
        "confirmation on screen first - the user must press CONFIRM before "
        "anything is sent. Never claim the mail was sent until the tool reports "
        "status=done."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "to": {
                "type": "STRING",
                "description": "Recipient email address, e.g. sarah@example.com",
            },
            "subject": {
                "type": "STRING",
                "description": "Email subject line.",
            },
            "body": {
                "type": "STRING",
                "description": "Email message body.",
            },
        },
        "required": ["to"],
    },
    "tier": "extra",
    "brief": "Send an email through Gmail (needs confirmation).",
}

PLUGIN_SETTINGS = {
    "namespace": "gmail",
    "title": "Gmail",
    "fields": [
        {"key": "access_token", "type": "password",
         "label": "Gmail access token",
         "description": "OAuth 2.0 access token for the Gmail API. Leave blank "
                        "to use the browser compose fallback instead."},
    ],
    "action": "connect_gmail",
}
