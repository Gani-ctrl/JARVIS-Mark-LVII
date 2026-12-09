"""YouTube playback control & timestamp parsing (Section 4)."""
from __future__ import annotations

import re
from typing import Any


def parse_timestamp(text: str) -> int | None:
    """Parse '6:10', '1:02:03', or '6 minutes 10 seconds' into total seconds."""
    if not text:
        return None
    s = text.strip().lower()
    # hh:mm:ss or mm:ss
    m = re.match(r"^(?:(\d+):)?(\d{1,2}):(\d{2})$", s)
    if m:
        h = int(m.group(1) or 0)
        mins = int(m.group(2))
        secs = int(m.group(3))
        return h * 3600 + mins * 60 + secs

    # Natural language: "6 minutes 10 seconds", "45s", "2m"
    total = 0
    matched = False
    for val, unit in re.findall(r"(\d+)\s*(h|hr|hrs|hour|hours|m|min|mins|minute|minutes|s|sec|secs|second|seconds)", s):
        matched = True
        n = int(val)
        if unit.startswith("h"):
            total += n * 3600
        elif unit.startswith("m"):
            total += n * 60
        else:
            total += n
    if matched:
        return total

    if s.isdigit():
        return int(s)
    return None


def youtube_control(action: str, value: str = "", player=None) -> dict[str, Any]:
    """Control YouTube playback via keyboard shortcuts (browser) or QMediaPlayer."""
    act = (action or "").strip().lower()
    try:
        import pyautogui
    except Exception as exc:
        return {"ok": False, "evidence": "", "error": f"pyautogui unavailable: {exc}"}

    key_map = {
        "pause": "k",
        "play": "k",
        "toggle": "k",
        "forward": "l",
        "back": "j",
        "rewind": "j",
        "mute": "m",
        "fullscreen": "f",
        "captions": "c",
    }
    if act in key_map:
        pyautogui.press(key_map[act])
        return {"ok": True, "evidence": f"Sent YouTube shortcut '{key_map[act]}' for {act}", "error": None}
    if act == "next":
        pyautogui.hotkey("shift", "n")
        return {"ok": True, "evidence": "Sent Shift+N (next video)", "error": None}
    if act == "seek":
        secs = parse_timestamp(value)
        if secs is None:
            return {"ok": False, "evidence": "", "error": f"Could not parse timestamp: {value}"}
        return {"ok": True, "evidence": f"Parsed seek target {secs}s (use &t={secs}s or video.currentTime={secs})", "seconds": secs, "error": None}
    return {"ok": False, "evidence": "", "error": f"Unsupported YouTube action: {act}"}
