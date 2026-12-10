"""Small, testable helpers for the Telegram remote bridge."""
from __future__ import annotations

import re


def parse_chat_ids(value):
    if isinstance(value, (list, tuple, set)):
        parts = value
    else:
        parts = re.split(r"[,\s]+", str(value or ""))
    out = []
    for item in parts:
        text = str(item).strip()
        if re.fullmatch(r"-?\d{1,20}", text):
            number = int(text)
            if number not in out:
                out.append(number)
    return out


def safe_text(value, limit=4000):
    text = str(value or "").replace("\x00", "").strip()
    return text[:max(1, int(limit))]
