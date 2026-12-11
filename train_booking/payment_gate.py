"""Fare gate: show the breakdown, require an explicit 'yes', never auto-pay."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import LayoutChangeError, PaymentDeclinedError
from .search import _tb


@dataclass
class FareBreakdown:
    base_fare: int
    reservation_charge: int
    superfast_charge: int
    gst: int
    convenience_fee: int

    @property
    def total(self) -> int:
        return (self.base_fare + self.reservation_charge + self.superfast_charge
                + self.gst + self.convenience_fee)


def _amount(text: str) -> int:
    m = re.search(r"₹?\s*([\d,]+)", text or "")
    return int(m.group(1).replace(",", "")) if m else 0


def read_fare(page) -> FareBreakdown:
    _tb(page, "fare-card")
    def val(key):
        el = page.locator(f'[data-tb="{key}"]')
        return _amount(el.inner_text()) if el.count() else 0
    return FareBreakdown(
        base_fare=val("fare-base"),
        reservation_charge=val("fare-res"),
        superfast_charge=val("fare-sf"),
        gst=val("fare-gst"),
        convenience_fee=val("fare-conv"),
    )


def describe(fare: FareBreakdown) -> str:
    return (f"Base fare ₹{fare.base_fare}, reservation ₹{fare.reservation_charge}, "
            f"superfast ₹{fare.superfast_charge}, GST ₹{fare.gst}, "
            f"convenience ₹{fare.convenience_fee} — TOTAL ₹{fare.total}")


def approve(fare: FareBreakdown, ask=None, dry_run: bool = True) -> bool:
    """Ask for explicit approval. Anything but 'yes' stops the run.

    In dry-run mode we NEVER click pay — approval just records intent.
    """
    if ask is None:
        def ask(q):
            return input(q)
    answer = ask(f"Fare: {describe(fare)}. Type 'yes' to approve, anything "
                 "else to stop: ")
    if (answer or "").strip().lower() != "yes":
        raise PaymentDeclinedError(
            "Payment not approved — run stopped before any payment.")
    return True
