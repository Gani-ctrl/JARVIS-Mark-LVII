"""Plain-language request -> BookingIntent.

Asks at most ONE clarifying question when a required field is missing.
Date parsing accepts ISO dates and "DD Mon" / "DD Month" forms (year defaults
to the next occurrence).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from .errors import IntentError

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

CLASSES = {"1A", "2A", "3A", "CC", "SL", "2S", "FC", "EC", "3E"}


@dataclass
class Passenger:
    name: str
    age: int
    gender: str  # M / F / T
    berth: str   # LK / MB / UB / SL / SIDE

    def validate(self) -> None:
        if not self.name or not self.name.strip():
            raise IntentError("Passenger name cannot be empty.")
        if not (1 <= self.age <= 120):
            raise IntentError(f"Passenger age {self.age} is out of range (1-120).")
        if self.gender.upper() not in ("M", "F", "T"):
            raise IntentError(f"Invalid gender '{self.gender}' (use M, F or T).")
        if self.berth.upper() not in ("LK", "MB", "UB", "SL", "SIDE"):
            raise IntentError(f"Invalid berth '{self.berth}' (LK/MB/UB/SL/SIDE).")


@dataclass
class BookingIntent:
    origin_raw: str
    destination_raw: str
    travel_date: date
    travel_class: str
    passengers: list[Passenger] = field(default_factory=list)
    quota: str = "GN"
    tatkal: bool = False

    @property
    def passenger_count(self) -> int:
        return len(self.passengers) or self._count_hint or 1

    _count_hint: int = 1

    def to_dict(self) -> dict:
        return {
            "origin": self.origin_raw,
            "destination": self.destination_raw,
            "date": self.travel_date.isoformat(),
            "class": self.travel_class,
            "passengers": [
                {"name": p.name, "age": p.age, "gender": p.gender, "berth": p.berth}
                for p in self.passengers
            ],
            "passenger_count": self.passenger_count,
            "quota": self.quota,
            "tatkal": self.tatkal,
        }


def _parse_date(raw: str, today: date | None = None) -> date | None:
    today = today or date.today()
    raw = raw.strip().lower()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", raw)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)", raw)
    if m and m.group(2) in _MONTHS:
        day, month = int(m.group(1)), _MONTHS[m.group(2)]
        year = today.year
        try:
            d = date(year, month, day)
        except ValueError:
            return None
        if d < today:
            d = date(year + 1, month, day)
        return d
    m = re.search(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})\b", raw)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        try:
            return date(y, mo, d)
        except ValueError:
            return None
    return None


def _extract_class(text: str) -> str | None:
    m = re.search(r"\b(1A|2A|3A|CC|SL|2S|FC|EC|3E)\b", text.upper())
    return m.group(1) if m else None


def _extract_count(text: str) -> int:
    m = re.search(r"\b(\d{1,2})\s*(?:tickets?|passengers?|pax|seats?)\b", text.lower())
    if m:
        n = int(m.group(1))
        if 1 <= n <= 6:
            return n
    m = re.search(r"\b(?:for|x)\s*(\d{1,2})\b", text.lower())
    if m and 1 <= int(m.group(1)) <= 6:
        return int(m.group(1))
    return 1


_FILLER_WORDS = {
    "book", "booking", "train", "ticket", "tickets", "railway", "irctc",
    "please", "i", "want", "need", "a", "an", "the", "me", "my", "for",
    "passenger", "passengers", "pax", "seat", "seats", "on", "in", "class",
    "quota", "general", "tatkal", "gn", "to", "from", "and", "by", "with",
}


def _clean_place(raw: str) -> str | None:
    """Reduce a route fragment to a place name: drop filler, digits, classes."""
    words = []
    for w in re.split(r"[^A-Za-z]+", raw.lower()):
        if not w or w in _FILLER_WORDS or w in _MONTHS or w in CLASSES:
            continue
        if w.isdigit():
            continue
        words.append(w)
    return " ".join(words) or None


def _extract_route(text: str) -> tuple[str | None, str | None]:
    """Find '<from> to <destination>' — greedy-safe split on ' to '."""
    m = re.search(r"\bfrom\s+(.+?)\s+to\s+(.+?)(?:\s+on\b|\s+in\b|\s+for\b|$)",
                  text, re.IGNORECASE)
    if m:
        return _clean_place(m.group(1)), _clean_place(m.group(2))
    m = re.search(r"\b(.+?)\s+(?:to|->)\s+(.+?)(?:\s+on\b|\s+in\b|$)",
                  text, re.IGNORECASE)
    if m:
        return _clean_place(m.group(1)), _clean_place(m.group(2))
    return None, None


def _extract_date(text: str) -> date | None:
    m = re.search(r"\bon\s+(.+?)(?:\s+in\b|\s+class\b|\s+for\b|$)", text, re.IGNORECASE)
    if not m:
        return None
    return _parse_date(m.group(1))


def _guess_origin_destination(text: str) -> tuple[str | None, str | None]:
    """Fallback: first and last place-like tokens after stripping filler."""
    words = []
    for w in re.split(r"[^A-Za-z]+", text.lower()):
        if (w and w not in _FILLER_WORDS and w not in _MONTHS
                and w not in CLASSES and len(w) >= 2):
            words.append(w)
    if len(words) >= 2:
        return words[0], words[-1]
    return None, None


def _default_passengers(count: int) -> list[Passenger]:
    out = []
    for i in range(count):
        p = Passenger(name=f"Passenger {i + 1}", age=30, gender="T", berth="LK")
        p.validate()
        out.append(p)
    return out


def parse_intent(text: str, ask=None, today: date | None = None) -> BookingIntent:
    """Parse a free-text request into a BookingIntent.

    `ask` is an optional callable(question: str) -> str used to ask ONE
    clarifying question. When it is None, a missing field raises IntentError
    whose message is the single question.
    """
    if not text or not text.strip():
        raise IntentError("Please tell me where you want to travel, e.g. "
                          "'Book 2 tickets Pune to Delhi on 20 Dec in 3A'.")
    raw = text.strip()
    low = raw.lower()

    origin, dest = _extract_route(raw)
    if not origin or not dest:
        origin, dest = _guess_origin_destination(raw)

    travel_date = _extract_date(raw)
    tclass = _extract_class(raw)
    count = _extract_count(raw)
    quota = ("PT" if "premium tatkal" in low
             else "TQ" if "tatkal" in low
             else "GN")

    def ask_once(question: str) -> str:
        if ask is None:
            raise IntentError(question)
        answer = ask(question)
        if answer is None or not str(answer).strip():
            raise IntentError("I still need an answer to continue.")
        return str(answer).strip()

    if not origin or not dest:
        ans = ask_once("Which stations should I book between? (e.g. Pune to Delhi)")
        o, d = _extract_route(ans) or (None, None)
        origin = origin or o
        dest = dest or d
        if not origin or not dest:
            raise IntentError("I couldn't understand the stations. "
                              "Please say them like 'Pune to Delhi'.")

    if not travel_date:
        ans = ask_once("Which date should I book for? (e.g. 20 Dec)")
        travel_date = _parse_date(ans)
        if not travel_date:
            raise IntentError(f"I couldn't understand the date '{ans}'.")

    if not tclass:
        ans = ask_once("Which class? (1A, 2A, 3A, CC, SL, 2S)")
        tclass = _extract_class(ans)
        if not tclass:
            raise IntentError(f"I couldn't understand the class '{ans}'.")

    intent = BookingIntent(
        origin_raw=origin,
        destination_raw=dest,
        travel_date=travel_date,
        travel_class=tclass.upper(),
        passengers=_default_passengers(count),
        quota=quota,
        tatkal=quota != "GN",
    )
    intent._count_hint = count
    return intent


def parse_intent_with_followups(text: str, ask) -> BookingIntent:
    """Convenience wrapper: parse, asking at most one question per missing field."""
    return parse_intent(text, ask=ask)
