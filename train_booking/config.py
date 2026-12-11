"""Shared configuration: env-driven, safe defaults (dry run ON)."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MOCK_SITE = REPO_ROOT / "train_booking" / "mock_site" / "index.html"


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def dry_run() -> bool:
    # A custom BOOKING_BASE_URL points at an untested adapter — always dry run
    # there so it can never reach a real payment.
    if os.environ.get("BOOKING_BASE_URL", "").strip():
        return True
    return _env_bool("DRY_RUN", True)


def headless() -> bool:
    return _env_bool("HEADLESS", False)


def replay_dir() -> Path:
    return Path(os.environ.get("SCREENSHOT_DIR", "./replay"))


def state_dir() -> Path:
    return Path(os.environ.get("STATE_DIR", "./replay"))


def itinerary_path() -> Path:
    return Path(os.environ.get("ITINERARY_PATH", "./itinerary.json"))


def base_url() -> str:
    """Booking target. Defaults to the bundled mock site (file://).

    BOOKING_BASE_URL may point at a real adapter — dry-run only, never pays.
    """
    url = os.environ.get("BOOKING_BASE_URL", "").strip()
    if url:
        return url
    return MOCK_SITE.resolve().as_uri()
