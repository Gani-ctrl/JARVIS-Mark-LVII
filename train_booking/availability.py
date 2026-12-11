"""Per-class availability: parse AVL / RAC / WL, and re-check before commit."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .errors import LayoutChangeError, NoSeatsError, TatkalWindowError
from .search import _tb

STATUS_RE = re.compile(r"^(AVL|RAC|WL|REGRET|CAN|TQ)\s*(\d+)?$", re.IGNORECASE)

# AC classes open Tatkal at 10:00, non-AC at 11:00, one day before travel.
AC_CLASSES = {"1A", "2A", "3A", "CC", "EC", "3E"}
TATKAL_AC_OPEN = time(10, 0)
TATKAL_NONAC_OPEN = time(11, 0)


@dataclass
class ClassStatus:
    kind: str      # AVL / RAC / WL / NONE
    count: int | None
    raw: str

    @property
    def bookable(self) -> bool:
        return self.kind in ("AVL", "RAC")


def parse_status(raw: str) -> ClassStatus:
    m = STATUS_RE.match((raw or "").strip())
    if not m:
        return ClassStatus("NONE", None, raw or "")
    kind = m.group(1).upper()
    if kind == "TQ":
        kind = "AVL"
    return ClassStatus(kind, int(m.group(2)) if m.group(2) else None, raw)


def read_availability(page) -> dict[str, ClassStatus]:
    """Read the availability table on the availability/recheck page."""
    _tb(page, "availability-card")
    out: dict[str, ClassStatus] = {}
    for cls in ["1A", "2A", "3A", "CC", "SL", "2S", "EC", "FC", "3E"]:
        cells = page.locator(f'[data-tb="avail-{cls}"] td')
        if cells.count() >= 2:
            out[cls] = parse_status(cells.nth(1).inner_text().strip())
    if not out:
        raise LayoutChangeError("Availability table found but no class rows "
                                "could be read — layout may have changed.")
    return out


def requested_status(statuses: dict[str, ClassStatus], travel_class: str,
                     passengers: int) -> ClassStatus:
    st = statuses.get(travel_class.upper())
    if st is None or st.kind == "NONE":
        raise NoSeatsError(
            f"Class {travel_class} is not available on this train.",
            suggestions=_suggest(statuses, passengers))
    if st.kind == "WL" and (st.count or 0) < passengers:
        raise NoSeatsError(
            f"Only WL {st.count or 0} in {travel_class} — less than the "
            f"{passengers} passenger(s) requested.",
            suggestions=_suggest(statuses, passengers))
    if st.kind == "RAC" and (st.count or 0) < passengers:
        raise NoSeatsError(
            f"RAC {st.count or 0} cannot seat {passengers} passenger(s) "
            "together.", suggestions=_suggest(statuses, passengers))
    return st


def _suggest(statuses: dict[str, ClassStatus], passengers: int) -> list[str]:
    out = []
    for cls, st in statuses.items():
        if st.bookable and (st.count is None or st.count >= passengers):
            out.append(f"{cls}: {st.raw}")
    return out


def recheck(page) -> dict[str, ClassStatus]:
    """Re-read availability just before commit. If the requested status got
    worse, raise NoSeatsError so the caller can tell the user."""
    statuses = read_availability(page)
    note = page.locator("#tb-recheck-note")
    note_text = note.inner_text().strip() if note.count() else ""
    return {"statuses": statuses, "note": note_text,
            "changed": "changed" in note_text.lower()}


def check_tatkal_window(travel_date: date, travel_class: str,
                        quota: str, now: datetime | None = None) -> None:
    """Warn/block when a Tatkal request falls outside the booking window.

    Tatkal for a date opens at 10:00 (AC) / 11:00 (non-AC) one day before.
    Requests earlier than that raise TatkalWindowError; requests for a past
    date are rejected outright.
    """
    now = now or datetime.now()
    today = now.date()
    if travel_date < today:
        raise TatkalWindowError(f"Travel date {travel_date} is in the past.")
    if quota == "GN":
        return
    open_time = TATKAL_AC_OPEN if travel_class.upper() in AC_CLASSES \
        else TATKAL_NONAC_OPEN
    # Tatkal for travel_date opens at open_time on (travel_date - 1 day).
    opens_at = datetime.combine(travel_date - timedelta(days=1), open_time)
    if now < opens_at:
        raise TatkalWindowError(
            f"Tatkal for {travel_date} ({travel_class}) opens at "
            f"{open_time.strftime('%H:%M')} on "
            f"{(travel_date - timedelta(days=1)).isoformat()}. Please try "
            "again after it opens, or book under the General quota.")
