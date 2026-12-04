"""
JARVIS plugin — Gmail: read, summarize, draft, and send emails via official Gmail API.

Strictly authenticated via Google OAuth 2.0 (PKCE + OS vault in core.integrations).
Sending email is irreversible, so every send parks behind the confirmation gate
(confirm.request) and executes via the Gmail API only after explicit user confirmation.
Never fakes connection status or falls back silently to claiming mail was sent.
"""

from __future__ import annotations

from core import confirm, gemini, integrations, outcome


def _summarize_messages(messages: list[dict], max_items: int = 8) -> str:
    if not messages:
        return "No matching messages in your Gmail inbox."
    lines = []
    for i, m in enumerate(messages[:max_items], 1):
        lines.append(
            f"{i}. From: {m.get('from', '?')} | Subject: {m.get('subject', '(none)')} | "
            f"Date: {m.get('date', '')}\n   Snippet: {m.get('snippet', '')}"
        )
    joined = "\n".join(lines)
    summary = gemini.text(
        "Summarize these real Gmail messages concisely in 3-5 bullet points, "
        "highlighting senders, subjects, and any urgent action items:\n\n" + joined,
        tier=gemini.SMART,
        timeout_ms=30_000,
    )
    if summary and summary.strip():
        return summary.strip()
    return f"Found {len(messages)} Gmail message(s):\n" + joined


def _ensure_ready() -> tuple[bool, str]:
    st = integrations.get_status("gmail")
    if st["state"] == integrations.STATE_NOT_CONFIGURED:
        return False, (
            "Gmail is Not Configured — add a Google Desktop OAuth Client JSON in "
            "Settings → Integrations → Gmail."
        )
    if not st["has_token"]:
        return False, (
            "Gmail is Not Connected — open Settings → Integrations → Gmail and click Connect."
        )
    if st["state"] == integrations.STATE_AUTH_EXPIRED:
        return False, (
            "Gmail authentication has expired — open Settings → Integrations → Gmail and click Reconnect."
        )
    return True, ""


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "").strip().lower()
        to = str(params.get("to") or "").strip()
        subject = str(params.get("subject") or "").strip()
        body = str(params.get("body") or "").strip()
        query = str(params.get("query") or "").strip()
        message_id = str(params.get("message_id") or "").strip()
        max_results = int(params.get("max_results") or 8)

        # Backwards compatibility: if caller supplies `to` without `action`, treat as `send`.
        if not action:
            action = "send" if to else "list_unread"

        if action == "status":
            st = integrations.get_status("gmail")
            acct = f" ({st['account']})" if st.get("account") else ""
            return f"Gmail status: {st['state']}{acct}. {st.get('detail') or ''}".strip()

        ok, err_msg = _ensure_ready()
        if not ok:
            return outcome.failed("gmail_send_email", err_msg)

        if action in ("list_unread", "list_inbox", "summarize"):
            q = query or ("is:unread" if action == "list_unread" else "in:inbox")
            msgs = integrations.gmail_list_messages(query=q, max_results=max_results)
            if not msgs:
                return f"No emails matched '{q}'."
            text = _summarize_messages(msgs, max_items=max_results) if action == "summarize" else (
                f"Found {len(msgs)} email(s) for '{q}':\n" + "\n".join(
                    f"- [{m['id']}] {m['subject']} — {m['from']}" for m in msgs[:max_results]
                )
            )
            if player is not None:
                try:
                    player.show_content("Gmail Inbox", text)
                except Exception:
                    pass
            return text if action == "summarize" else f"Retrieved {len(msgs)} real email(s) from Gmail."

        if action == "read":
            if not message_id:
                msgs = integrations.gmail_list_messages(query=query or "in:inbox", max_results=1)
                if not msgs:
                    return "No matching email found to read."
                message_id = msgs[0]["id"]
            msg = integrations.gmail_read_message(message_id)
            content = (
                f"From: {msg.get('from')}\nTo: {msg.get('to')}\n"
                f"Subject: {msg.get('subject')}\nDate: {msg.get('date')}\n\n"
                f"{msg.get('body') or msg.get('snippet') or '(empty)'}"
            )
            if player is not None:
                try:
                    player.show_content(f"Email: {msg.get('subject', '')}", content)
                except Exception:
                    pass
            summary = gemini.text(
                "Summarize this email in 2 concise sentences:\n\n" + content[:5000],
                tier=gemini.FAST,
                timeout_ms=25_000,
            )
            return summary.strip() if summary else f"Opened email '{msg.get('subject')}' on screen."

        if action == "draft_reply":
            if not to or "@" not in to:
                return outcome.failed("gmail_send_email", "Recipient email address ('to') is required for a draft.")
            if not subject and not body:
                return outcome.failed("gmail_send_email", "Give a subject or body for the Gmail draft.")
            created = integrations.gmail_create_draft(
                to=to,
                subject=subject or "(no subject)",
                body=body or "",
                thread_id=str(params.get("thread_id") or ""),
            )
            return outcome.done("gmail_send_email", action="draft", draft_id=created.get("id", ""), to=to, verified=True)

        if action == "send":
            if not to or "@" not in to:
                return outcome.failed("gmail_send_email", "no recipient email address was given", to=to)
            if not subject and not body:
                return outcome.failed("gmail_send_email", "nothing to send - give a subject or a body", to=to)

            def _do_send() -> str:
                try:
                    res = integrations.gmail_send_message(to=to, subject=subject, body=body)
                    return outcome.done(
                        "gmail_send_email",
                        to=to,
                        subject=subject,
                        message_id=res.get("id", ""),
                        verified=True,
                    )
                except Exception as exc:
                    return outcome.failed("gmail_send_email", f"Gmail API send failed: {exc}", to=to, subject=subject)

            if confirm.pending_title():
                return outcome.ask(
                    "gmail_send_email",
                    "there is already a confirmation waiting on screen - the user has to answer that one first",
                    to=to,
                    subject=subject,
                )

            title = f"Send email to {to}"
            detail = (
                f"To: {to}\nSubject: {subject or '(none)'}\n"
                f"Body: {body[:200]}{'…' if len(body) > 200 else ''}"
            )
            return confirm.request(key="gmail_send_email", title=title, detail=detail, run=_do_send)

        return outcome.failed("gmail_send_email", f"Unknown Gmail action: {action}")
    except PermissionError as exc:
        return outcome.failed("gmail_send_email", str(exc))
    except Exception as exc:
        return outcome.failed("gmail_send_email", f"Gmail error: {exc}")


PLUGIN = {
    "name": "gmail_send_email",
    "description": (
        "Access the user's real Gmail account via Google OAuth 2.0: read unread or "
        "inbox emails ('list_unread', 'list_inbox', 'read'), summarize real messages "
        "('summarize'), create drafts ('draft_reply'), check connection ('status'), "
        "or send an email ('send'). Sending email always requires clicking CONFIRM "
        "on screen first. Never claim a mail was sent until status=done."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["send", "list_unread", "list_inbox", "read", "summarize", "draft_reply", "status"],
                "description": "Gmail operation to perform. Defaults to 'send' if 'to' is provided, else 'list_unread'.",
            },
            "to": {"type": "STRING", "description": "Recipient email address (for send / draft_reply)."},
            "subject": {"type": "STRING", "description": "Email subject line."},
            "body": {"type": "STRING", "description": "Email message body."},
            "query": {"type": "STRING", "description": "Gmail search query (e.g. 'is:unread', 'from:boss')."},
            "message_id": {"type": "STRING", "description": "Specific Gmail message ID for action='read'."},
            "max_results": {"type": "INTEGER", "description": "Maximum messages to fetch (default 8)."},
        },
        "required": [],
    },
    "tier": "extra",
    "brief": "Read, summarize, draft, and send Gmail messages via OAuth 2.0.",
}

PLUGIN_SETTINGS = {
    "namespace": "gmail",
    "title": "Gmail",
    "fields": [],
    "action": {
        "label": "Test Gmail Connection",
        "run": lambda _vals: (
            (res := integrations.test_connection("gmail"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
