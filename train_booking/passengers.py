"""Passenger details: fill name/age/gender/berth for each passenger."""
from __future__ import annotations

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
