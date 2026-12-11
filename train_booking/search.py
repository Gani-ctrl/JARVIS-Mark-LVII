"""Open the search page, fill it, and read the results grid off the screen."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .errors import LayoutChangeError, NetworkError


def _tb(page, selector: str, timeout: int = 10000):
    """Locate by data-tb attribute; raise LayoutChangeError if absent."""
    loc = page.locator(f'[data-tb="{selector}"]')
    try:
        loc.first.wait_for(state="visible", timeout=timeout)
    except Exception as exc:
        raise LayoutChangeError(
            f"Expected element [data-tb={selector}] not found — the page "
            "layout may have changed.") from exc
    return loc.first


def goto(page, url: str, retries: int = 2) -> None:
    for attempt in range(retries + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            return
        except Exception as exc:
            if attempt == retries:
                raise NetworkError(f"Could not load {url}: {exc}") from exc


@dataclass
class TrainResult:
    number: str
    name: str
    departure: str
    arrival: str
    duration: str
    days: str
    classes: dict = field(default_factory=dict)  # class -> raw status text

    @classmethod
    def from_row(cls, row) -> "TrainResult":
        def txt(sel):
            el = row.locator(sel)
            return el.inner_text().strip() if el.count() else ""
        num = row.get_attribute("data-num") or ""
        name_el = row.locator("td span.hint")
        name = name_el.inner_text().strip() if name_el.count() else ""
        tds = row.locator("td")
        cells = [tds.nth(i).inner_text().strip() for i in range(tds.count())]
        # cells: num+name, dep, arr, dur, days, 1A 2A 3A CC SL 2S, button
        classes = {}
        for i, k in enumerate(["1A", "2A", "3A", "CC", "SL", "2S"]):
            idx = 5 + i
            if idx < len(cells):
                classes[k] = cells[idx]
        return cls(number=num, name=name,
                   departure=cells[1] if len(cells) > 1 else "",
                   arrival=cells[2] if len(cells) > 2 else "",
                   duration=cells[3] if len(cells) > 3 else "",
                   days=cells[4] if len(cells) > 4 else "",
                   classes=classes)


def open_search(page, base_url: str, origin: str, dest: str, date_iso: str,
                travel_class: str, quota: str = "GN", passengers: int = 1,
                tatkal: bool = False) -> None:
    goto(page, base_url + "#/search")
    _tb(page, "search-form")
    page.fill('[data-tb="search-form"] #tb-from', origin)
    page.fill('[data-tb="search-form"] #tb-to', dest)
    page.fill('[data-tb="search-form"] #tb-date', date_iso)
    page.select_option('[data-tb="search-form"] #tb-class', travel_class)
    page.select_option('[data-tb="search-form"] #tb-quota', quota)
    page.fill('[data-tb="search-form"] #tb-pax', str(passengers))
    if tatkal:
        page.check('[data-tb="search-form"] #tb-tatkal')
    _tb(page, "search-btn").click()
    _tb(page, "results", timeout=15000) if False else None
    # results page marker: first train row
    try:
        page.locator('[data-tb^="train-"]').first.wait_for(
            state="visible", timeout=15000)
    except Exception as exc:
        raise LayoutChangeError(
            "Search submitted but no train rows appeared — layout changed?") from exc


def read_results(page) -> list[TrainResult]:
    rows = page.locator("tr.train")
    count = rows.count()
    return [TrainResult.from_row(rows.nth(i)) for i in range(count)]


def select_train(page, train_number: str) -> None:
    row = page.locator(f'tr.train[data-num="{train_number}"]')
    if not row.count():
        raise LayoutChangeError(f"Train {train_number} not present in results.")
    row.first.click()
    _tb(page, "availability-card", timeout=15000)
