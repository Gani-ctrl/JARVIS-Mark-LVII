"""Auto-update version check, SHA-256 verification, and manifest logic (Section 9)."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from core.paths import get_version


def parse_semver(ver: str) -> tuple[int, ...]:
    cleaned = ver.strip().lstrip("vV")
    parts = []
    for p in cleaned.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits or 0))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def is_newer_version(remote_ver: str, local_ver: str | None = None) -> bool:
    local = local_ver or get_version()
    return parse_semver(remote_ver) > parse_semver(local)


def verify_sha256(file_path: Path, expected_hex: str) -> bool:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower() == expected_hex.strip().lower()


def check_for_update(manifest_url: str = "https://api.github.com/repos/mohitraj8503/JARVIS-Mark-LVII/releases/latest") -> dict[str, Any]:
    """Check GitHub Releases API for a newer version."""
    try:
        import requests
        r = requests.get(manifest_url, timeout=8)
        r.raise_for_status()
        data = r.json()
        tag = str(data.get("tag_name", ""))
        return {
            "ok": True,
            "current": get_version(),
            "latest": tag.lstrip("v"),
            "update_available": is_newer_version(tag),
            "url": data.get("html_url", ""),
        }
    except Exception as exc:
        return {"ok": False, "current": get_version(), "update_available": False, "error": str(exc)}
