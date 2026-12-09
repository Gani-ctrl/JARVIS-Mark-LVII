"""Auto-update version check, download, SHA-256 verification, and install (Section 9)."""
from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path
from typing import Any

from core.paths import get_data_dir, get_version
from core.proc import popen_hidden

REPO_API_LATEST = "https://api.github.com/repos/mohitraj8503/JARVIS-Mark-LVII/releases/latest"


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


def check_for_update(manifest_url: str = REPO_API_LATEST) -> dict[str, Any]:
    """Check GitHub Releases API for a newer version and return matching installer asset."""
    try:
        import requests
        r = requests.get(manifest_url, timeout=8)
        r.raise_for_status()
        data = r.json()
        tag = str(data.get("tag_name", ""))
        assets = data.get("assets") or []
        setup_url = ""
        setup_name = ""
        sha_url = ""
        for a in assets:
            name = str(a.get("name", ""))
            dl = str(a.get("browser_download_url", ""))
            if name.lower().endswith(".exe") and "setup" in name.lower():
                setup_url = dl
                setup_name = name
            elif name.upper() == "SHA256SUMS.TXT":
                sha_url = dl
        return {
            "ok": True,
            "current": get_version(),
            "latest": tag.lstrip("v"),
            "update_available": is_newer_version(tag),
            "url": data.get("html_url", ""),
            "setup_url": setup_url,
            "setup_name": setup_name,
            "sha_url": sha_url,
        }
    except Exception as exc:
        return {"ok": False, "current": get_version(), "update_available": False, "error": str(exc)}


def download_and_install_update(manifest_url: str = REPO_API_LATEST) -> dict[str, Any]:
    """Download the latest release, verify SHA-256, and apply/pull it."""
    # If running from a git checkout on Linux/macOS, fast-forward pull directly
    repo_root = Path(__file__).resolve().parent.parent
    if sys.platform != "win32" and (repo_root / ".git").exists():
        try:
            from core.proc import run_hidden
            res = run_hidden(["git", "-C", str(repo_root), "pull", "--ff-only"], capture_output=True, text=True, timeout=30)
            if res.returncode == 0:
                out = (res.stdout or "").strip() or "Already up to date."
                return {"ok": True, "installed": "Already up to date" not in out, "message": f"Git update: {out}"}
        except Exception:
            pass

    info = check_for_update(manifest_url)
    if not info.get("ok"):
        return info
    if not info.get("update_available"):
        return {"ok": True, "installed": False, "message": f"Already up to date (v{info['current']})."}
    setup_url = info.get("setup_url") or ""
    if not setup_url:
        return {"ok": False, "error": f"Release v{info['latest']} has no Windows .exe installer asset yet."}

    try:
        import requests
        upd_dir = get_data_dir() / "updates"
        upd_dir.mkdir(parents=True, exist_ok=True)
        dest = upd_dir / (info.get("setup_name") or f"Jarvis-Setup-{info['latest']}.exe")

        with requests.get(setup_url, stream=True, timeout=60) as r:
            r.raise_for_status()
            with dest.open("wb") as f:
                for chunk in r.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)

        if info.get("sha_url"):
            sha_text = requests.get(info["sha_url"], timeout=10).text
            for line in sha_text.splitlines():
                if dest.name in line:
                    expected = line.split()[0]
                    if not verify_sha256(dest, expected):
                        dest.unlink(missing_ok=True)
                        return {"ok": False, "error": "SHA-256 verification failed; update aborted."}
                    break

        if sys.platform == "win32":
            popen_hidden([str(dest), "/SILENT", "/NORESTART"])
            return {"ok": True, "installed": True, "path": str(dest), "version": info["latest"]}
        return {"ok": True, "installed": False, "path": str(dest), "version": info["latest"], "message": f"Downloaded to {dest}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
