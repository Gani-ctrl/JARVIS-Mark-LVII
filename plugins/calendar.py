"""
JARVIS plugin — Google Calendar: create an event.

Opt-in. Nothing here reaches Google unless the user enables the plugin in
⚙ → Plugins and fills in credentials. Creating a calendar event is
irreversible, so every create parks behind the confirmation gate — the user
presses CONFIRM on the HUD before anything is written to their calendar.

The plugin talks to Google Calendar through Google's API when the libraries
are installed; otherwise it falls back to opening the calendar in the default
browser so the user can create the event themselves. Either path is gated the
same way.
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


def _calendar_creds() -> dict:
    cfg = _read_config()
    return (cfg.get("plugin_config") or {}).get("calendar", {})


def _create_via_api(title: str, start_iso: str, end_iso: str,
                    description: str) -> str:
    """Create through Google Calendar API. Returns an outcome string."""
    if not _REQUESTS:
        return outcome.failed("calendar_create_event",
                              "the 'requests' library is not installed, so the "
                              "Calendar API path is unavailable - run: pip "
                              "install requests google-auth "
                              "google-api-python-client",
                              title=title, start=start_iso)

    creds = _calendar_creds()
    access_token = creds.get("access_token")
    if not access_token:
        return outcome.failed("calendar_create_event",
                              "no Calendar access token stored - open ⚙ → "
                              "Plugins → Calendar and connect an account "
                              "first", title=title, start=start_iso)

    try:
        requests = __import__("requests")
        url = ("https://www.googleapis.com/calendar/v3/calendars/"
               "primary/events")
        event = {
            "summary": title,
            "description": description or "",
            "start": {"dateTime": start_iso, "timeZone": "UTC"},
            "end": {"dateTime": end_iso, "timeZone": "UTC"},
        }
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {access_token}",
                     "Content-Type": "application/json"},
            json=event, timeout=20,
        )
        if resp.status_code in (200, 201):
            return outcome.done("calendar_create_event", title=title,
                                start=start_iso, verified=True)
        return outcome.failed("calendar_create_event",
                              f"Calendar API returned {resp.status_code}: "
                              f"{resp.text[:200]}", title=title,
                              start=start_iso)
    except Exception as e:
        return outcome.failed("calendar_create_event", f"create failed: {e}",
                              title=title, start=start_iso)


def _create_via_browser(title: str, start_iso: str, end_iso: str,
                        description: str) -> str:
    """Fallback: open Google Calendar in the default browser."""
    try:
        import urllib.parse
        params = urllib.parse.urlencode({})
        url = "https://calendar.google.com/calendar/u/0/r/eventedit"
        if _SYSTEM == "Darwin":
            subprocess.Popen(["open", url])
        elif _SYSTEM == "Windows":
            subprocess.Popen(["cmd", "/c", "start", "", url],
                             creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            subprocess.Popen(["xdg-open", url])
        return outcome.unverified("calendar_create_event",
                                  "Google Calendar opened in your browser - "
                                  "create the event yourself; JARVIS cannot "
                                  "confirm it was saved", title=title,
                                  start=start_iso)
    except Exception as e:
        return outcome.failed("calendar_create_event",
                              f"could not open calendar: {e}", title=title,
                              start=start_iso)


def run(parameters: dict, player=None, session_memory=None) -> str:
    title = str(parameters.get("title", "")).strip()
    start_iso = str(parameters.get("start_iso", "")).strip()
    end_iso = str(parameters.get("end_iso", "")).strip()
    description = str(parameters.get("description", "")).strip()

    if not title:
        return outcome.failed("calendar_create_event",
                              "no event title was given", title=title)
    if not start_iso:
        return outcome.failed("calendar_create_event",
                              "no start time was given - provide an ISO-8601 "
                              "timestamp", title=title)

    def _do_create() -> str:
        if _REQUESTS and _calendar_creds().get("access_token"):
            return _create_via_api(title, start_iso, end_iso, description)
        return _create_via_browser(title, start_iso, end_iso, description)

    if confirm.pending_title():
        return outcome.ask("calendar_create_event",
                           "there is already a confirmation waiting on screen - "
                           "the user has to answer that one first", title=title,
                           start=start_iso)

    title_line = f"Create calendar event: {title}"
    detail = (f"Title: {title}\nStart: {start_iso}\n"
              f"End: {end_iso or '(none)'}\n"
              f"Description: {description[:200]}{'…' if len(description) > 200 else ''}")
    return confirm.request(
        key="calendar_create_event", title=title_line, detail=detail,
        run=_do_create,
    )


PLUGIN = {
    "name": "calendar_create_event",
    "description": (
        "Creates an event on Google Calendar. Use when the user asks to add, "
        "schedule, or book an event, appointment, or meeting. Give the title "
        "in 'title', the start time in 'start_iso' (ISO-8601, e.g. "
        "'2026-11-05T14:00:00'), the end time in 'end_iso', and optional "
        "details in 'description'. This puts a confirmation on screen first - "
        "the user must press CONFIRM before anything is written. Never claim "
        "the event was created until the tool reports status=done."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "title": {
                "type": "STRING",
                "description": "Event title, e.g. 'Dinner with Sarah'.",
            },
            "start_iso": {
                "type": "STRING",
                "description": "Start time in ISO-8601, e.g. '2026-11-05T14:00:00'.",
            },
            "end_iso": {
                "type": "STRING",
                "description": "End time in ISO-8601, e.g. '2026-11-05T15:00:00'.",
            },
            "description": {
                "type": "STRING",
                "description": "Optional event description.",
            },
        },
        "required": ["title", "start_iso"],
    },
    "tier": "extra",
    "brief": "Create a Google Calendar event (needs confirmation).",
}

PLUGIN_SETTINGS = {
    "namespace": "calendar",
    "title": "Calendar",
    "fields": [
        {"key": "access_token", "type": "password",
         "label": "Calendar access token",
         "description": "OAuth 2.0 access token for the Google Calendar API. "
                        "Leave blank to use the browser fallback instead."},
    ],
    "action": "connect_calendar",
}
