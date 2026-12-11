"""Passenger details: fill name/age/gender/berth for each passenger."""
from __future__ import annotations

import re

from .errors import LayoutChangeError, NetworkError
from .intent import Passenger


def _tb(page, selector: str, timeout: int = 10000):
    loc = page.locator(f'[data-tb="{selector}"]')
    try:
        loc.first.wait_for(state="visible", timeout=timeout)
    except Exception as exc:
        raise LayoutChangeError(
            f"Expected element [data-tb={selector}] not found.") from exc
    return loc.first


def parse_passenger_line(text: str, index: int) -> Passenger:
    """Parse 'Name, age, gender, berth' -> Passenger. Blank/unparseable input
    falls back to a labelled default; provided values are validated."""
    text = (text or "").strip()
    if not text:
        return Passenger(name=f"Passenger {index}", age=30, gender="T",
                         berth="LK")
    parts = [p.strip() for p in text.split(",")]
    if len(parts) < 4:
        # Not in 'name, age, gender, berth' form: a multi-word answer is a
        # name; anything else (e.g. 'yes') is not usable -> defaults.
        if " " in parts[0]:
            p = Passenger(name=parts[0], age=30, gender="T", berth="LK")
        else:
            return Passenger(name=f"Passenger {index}", age=30, gender="T",
                             berth="LK")
    else:
        try:
            age = int(re.sub(r"\D", "", parts[1]) or "30")
        except ValueError:
            age = 30
        p = Passenger(name=parts[0] or f"Passenger {index}", age=age,
                      gender=parts[2].upper()[:1] or "T",
                      berth=parts[3].upper())
    p.validate()
    return p


def prompt_passengers(count: int, ask=None) -> list[Passenger]:
    """Collect real passenger details, one question per passenger.

    `ask` is a callable(question) -> str. With no ask (or a blank/invalid
    answer) a labelled default passenger is used so automation never stalls.
    """
    out = []
    for i in range(1, count + 1):
        answer = ""
        if ask is not None:
            try:
                answer = ask(
                    f"Passenger {i}: name, age, gender (M/F/T), berth "
                    f"(LK/MB/UB/SL/SIDE) — e.g. 'Ravi Kumar, 34, M, LB'? "
                    "Press Enter for defaults.")
            except Exception:
                answer = ""
        out.append(parse_passenger_line(answer, i))
    return out


def fill_passengers(page, passengers: list[Passenger]) -> None:
    _tb(page, "passengers-card")
    for i, p in enumerate(passengers, start=1):
        p.validate()
        for field, value in (("name", p.name), ("age", str(p.age)),
                             ("gender", p.gender), ("berth", p.berth)):
            sel = f'#tb-pax{i}-{field}'
            el = page.locator(sel)
            if not el.count():
                raise LayoutChangeError(
                    f"Passenger field {sel} missing — layout may have changed.")
            if field in ("gender", "berth"):
                el.select_option(value)
            else:
                el.fill(str(value))
    _tb(page, "pax-submit").click()
    page.wait_for_timeout(300)
    if page.locator('[data-tb="net-retry"]').count():
        raise NetworkError("Connection dropped while submitting passenger "
                           "details.")
    _tb(page, "fare-card", timeout=15000)
