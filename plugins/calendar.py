"""
JARVIS plugin — Google Calendar: retrieve real schedules, sync, and create confirmed events.

Uses Google OAuth 2.0 credentials encrypted via core.integrations.
Creating a calendar event always requires explicit CONFIRM on screen before anything
is written to Google Calendar. Never returns dummy schedule entries.
"""

from __future__ import annotations

from core import confirm, integrations, outcome


def _ensure_ready() -> tuple[bool, str]:
    st = integrations.get_status("calendar")
    if st["state"] == integrations.STATE_NOT_CONFIGURED:
        return False, (
            "Google Calendar is Not Configured — add a Google Desktop OAuth Client JSON in "
            "Settings → Integrations → Google Calendar."
        )
    if not st["has_token"]:
        return False, (
            "Google Calendar is Not Connected — open Settings → Integrations → Google Calendar and click Connect."
        )
    if st["state"] == integrations.STATE_AUTH_EXPIRED:
        return False, (
            "Google Calendar authentication has expired — open Settings → Integrations → Google Calendar and click Reconnect."
        )
    return True, ""


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        params = parameters or {}
        action = str(params.get("action") or "").strip().lower()
        title = str(params.get("title") or "").strip()
        start_iso = str(params.get("start_iso") or "").strip()
        end_iso = str(params.get("end_iso") or "").strip()
        description = str(params.get("description") or "").strip()
        days_ahead = int(params.get("days_ahead") or 7)
        max_results = int(params.get("max_results") or 12)
        reminder_minutes = params.get("reminder_minutes", 15)

        if not action:
            action = "create" if title else "list_upcoming"

        if action == "status":
            st = integrations.get_status("calendar")
            acct = f" ({st['account']})" if st.get("account") else ""
            return f"Google Calendar status: {st['state']}{acct}. {st.get('detail') or ''}".strip()

        ok, err_msg = _ensure_ready()
        if not ok:
            return outcome.failed("calendar_create_event", err_msg)

        if action in ("list_upcoming", "sync"):
            events = integrations.calendar_list_events(days_ahead=days_ahead, max_results=max_results)
            if not events:
                msg = f"No upcoming events on your Google Calendar in the next {days_ahead} day(s)."
                if player is not None:
                    try:
                        player.show_content("Google Calendar", msg)
                    except Exception:
                        pass
                return msg

            lines = [f"Upcoming Google Calendar events (next {days_ahead} day(s)):"]
            for ev in events:
                loc = f" @ {ev['location']}" if ev.get("location") else ""
                lines.append(f"- {ev['start']} — {ev['summary']}{loc}")
            text = "\n".join(lines)
            if player is not None:
                try:
                    player.show_content("Google Calendar Schedule", text)
                except Exception:
                    pass
            return text

        if action == "create":
            if not title:
                return outcome.failed("calendar_create_event", "no event title was given", title=title)
            if not start_iso:
                return outcome.failed(
                    "calendar_create_event",
                    "no start time was given - provide an ISO-8601 timestamp",
                    title=title,
                )

            def _do_create() -> str:
                try:
                    rem = int(reminder_minutes) if reminder_minutes is not None else None
                    ev = integrations.calendar_create_event(
                        title=title,
                        start_iso=start_iso,
                        end_iso=end_iso,
                        description=description,
                        reminder_minutes=rem,
                    )
                    return outcome.done(
                        "calendar_create_event",
                        title=title,
                        start=start_iso,
                        event_id=ev.get("id", ""),
                        verified=True,
                    )
                except Exception as exc:
                    return outcome.failed(
                        "calendar_create_event",
                        f"Calendar API create failed: {exc}",
                        title=title,
                        start=start_iso,
                    )

            if confirm.pending_title():
                return outcome.ask(
                    "calendar_create_event",
                    "there is already a confirmation waiting on screen - the user has to answer that one first",
                    title=title,
                    start=start_iso,
                )

            title_line = f"Create calendar event: {title}"
            detail = (
                f"Title: {title}\nStart: {start_iso}\n"
                f"End: {end_iso or '(auto +1h)'}\n"
                f"Reminder: {reminder_minutes} min before\n"
                f"Description: {description[:200]}{'…' if len(description) > 200 else ''}"
            )
            return confirm.request(key="calendar_create_event", title=title_line, detail=detail, run=_do_create)

        return outcome.failed("calendar_create_event", f"Unknown Calendar action: {action}")
    except PermissionError as exc:
        return outcome.failed("calendar_create_event", str(exc))
    except Exception as exc:
        return outcome.failed("calendar_create_event", f"Google Calendar error: {exc}")


PLUGIN = {
    "name": "calendar_create_event",
    "description": (
        "Access real Google Calendar via OAuth 2.0: list/sync upcoming schedules "
        "('list_upcoming', 'sync'), check connection status ('status'), or create "
        "an event with reminder ('create'). Creating events requires pressing CONFIRM "
        "on screen first. Never claim an event was created until status=done."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["list_upcoming", "sync", "create", "status"],
                "description": "Calendar operation. Defaults to 'create' if 'title' is given, else 'list_upcoming'.",
            },
            "title": {"type": "STRING", "description": "Event title, e.g. 'Team Standup'."},
            "start_iso": {"type": "STRING", "description": "Start time in ISO-8601."},
            "end_iso": {"type": "STRING", "description": "End time in ISO-8601 (optional)."},
            "description": {"type": "STRING", "description": "Optional event description."},
            "days_ahead": {"type": "INTEGER", "description": "Days ahead to fetch for list_upcoming/sync (default 7)."},
            "max_results": {"type": "INTEGER", "description": "Max upcoming events to fetch (default 12)."},
            "reminder_minutes": {"type": "INTEGER", "description": "Popup reminder minutes before event (default 15)."},
        },
        "required": [],
    },
    "tier": "extra",
    "brief": "Read, sync, and create Google Calendar events with OAuth 2.0.",
}

PLUGIN_SETTINGS = {
    "namespace": "calendar",
    "title": "Google Calendar",
    "fields": [],
    "action": {
        "label": "Test Calendar Connection",
        "run": lambda _vals: (
            (res := integrations.test_connection("calendar"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
