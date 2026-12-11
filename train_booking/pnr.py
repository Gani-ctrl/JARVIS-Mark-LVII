"""Read the PNR off the confirmation page, verify it, write itinerary.json."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .errors import LayoutChangeError
from .search import _tb

PNR_RE = re.compile(r"^\d{10}$")


def read_pnr(page) -> str:
    _tb(page, "confirmation-card", timeout=15000)
    el = page.locator('[data-tb="pnr"]')
    if not el.count():
        raise LayoutChangeError("Confirmation page has no PNR element.")
    pnr = el.inner_text().strip()
    if not PNR_RE.match(pnr):
        raise LayoutChangeError(f"PNR '{pnr}' is not a valid 10-digit PNR.")
    return pnr


def verify_pnr(page, pnr: str, state) -> dict:
    """Check the confirmation page details match the intent/state."""
    details = {}
    for key, sel in (("train", "pnr-train"), ("date", "pnr-date")):
        el = page.locator(f'[data-tb="{sel}"]')
        details[key] = el.inner_text().strip() if el.count() else ""
    problems = []
    if state.chosen_train.get("number") and details["train"] and \
            details["train"] != state.chosen_train["number"]:
        problems.append(f"train mismatch: page={details['train']} "
                        f"expected={state.chosen_train['number']}")
    if state.intent.get("date") and details["date"] and \
            details["date"] != state.intent["date"]:
        problems.append(f"date mismatch: page={details['date']} "
                        f"expected={state.intent['date']}")
    if problems:
        raise LayoutChangeError("PNR verification failed: " + "; ".join(problems))
    return details


def write_itinerary(state, pnr: str, fare: dict, path: Path,
                    dry_run: bool = True) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "pnr": pnr,
        "run_id": state.run_id,
        "booked_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dry_run": dry_run,
        "intent": state.intent,
        "origin": state.origin_code,
        "destination": state.dest_code,
        "train": state.chosen_train,
        "passengers": state.passengers,
        "fare": fare,
    }
    existing = []
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(existing, list):
                existing = [existing]
        except (json.JSONDecodeError, OSError):
            existing = []
    existing.append(record)
    path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return path
