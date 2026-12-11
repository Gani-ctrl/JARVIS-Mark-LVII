"""Auto-update version check, download, SHA-256 verification, and install (Section 9)."""
from __future__ import annotations

import hashlib

import base64
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse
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


class UpdateVerificationError(Exception):
    """Raised when an update manifest or artifact fails security checks."""


@dataclass
class ReleaseManifest:
    product: str
    version: str
    channel: str
    release_date: str
    expires_at: str
    os_name: str
    arch: str
    min_supported_version: str
    download_url: str
    sha256: str
    size_bytes: int
    publisher: str
    signature_b64: str = ""

    def canonical_payload(self) -> bytes:
        data = {
            "product": self.product,
            "version": self.version,
            "channel": self.channel,
            "release_date": self.release_date,
            "expires_at": self.expires_at,
            "os_name": self.os_name,
            "arch": self.arch,
            "min_supported_version": self.min_supported_version,
            "download_url": self.download_url,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "publisher": self.publisher,
        }
        return json.dumps(
            data, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")


class UpdateManager:
    def __init__(
        self,
        version_file: Path,
        state_file: Path,
        pinned_public_key_bytes: bytes,
    ):
        self.version_file = Path(version_file)
        self.state_file = Path(state_file)
        self.pinned_public_key_bytes = pinned_public_key_bytes

        self.state = {"previous_version": "", "history": []}
        if self.state_file.exists():
            try:
                saved = json.loads(self.state_file.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    self.state.update(saved)
                if not isinstance(self.state.get("history"), list):
                    self.state["history"] = []
            except (OSError, ValueError):
                self.state = {"previous_version": "", "history": []}

    @staticmethod
    def _parse_date(value: str) -> datetime:
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if result.tzinfo is None:
                raise ValueError("Timezone is required")
            return result.astimezone(timezone.utc)
        except (AttributeError, TypeError, ValueError) as exc:
            raise UpdateVerificationError("Invalid manifest date.") from exc

    @staticmethod
    def _valid_version(value: str) -> bool:
        return bool(re.fullmatch(r"v?\d+\.\d+\.\d+", value or ""))

    def evaluate_manifest(self, manifest: ReleaseManifest) -> str:
        if manifest.product != "JARVIS":
            raise UpdateVerificationError("Invalid product.")

        if manifest.channel not in ("stable", "beta"):
            raise UpdateVerificationError("Invalid release channel.")

        if not self._valid_version(manifest.version):
            raise UpdateVerificationError("Invalid release version.")

        if not self._valid_version(manifest.min_supported_version):
            raise UpdateVerificationError("Invalid minimum supported version.")

        current = self.version_file.read_text(encoding="utf-8").strip()
        if not self._valid_version(current):
            raise UpdateVerificationError("Installed version is invalid.")

        if parse_semver(manifest.version) <= parse_semver(current):
            raise UpdateVerificationError("Downgrade or duplicate update rejected.")

        if parse_semver(current) < parse_semver(manifest.min_supported_version):
            raise UpdateVerificationError("Installed version is below the supported minimum.")

        now = datetime.now(timezone.utc)
        release_date = self._parse_date(manifest.release_date)
        expires_at = self._parse_date(manifest.expires_at)

        if release_date > now:
            raise UpdateVerificationError("Manifest release date is in the future.")

        if expires_at <= now:
            raise UpdateVerificationError("Manifest has expired.")

        if not isinstance(manifest.size_bytes, int) or isinstance(manifest.size_bytes, bool) or manifest.size_bytes <= 0:
            raise UpdateVerificationError("Invalid artifact size.")

        if not re.fullmatch(r"[0-9a-fA-F]{64}", manifest.sha256 or ""):
            raise UpdateVerificationError("Invalid SHA-256 value.")

        parsed_url = urlparse(manifest.download_url or "")
        if parsed_url.scheme != "https" or not parsed_url.netloc:
            raise UpdateVerificationError("Download URL must use HTTPS.")

        if not manifest.publisher or not manifest.publisher.strip():
            raise UpdateVerificationError("Publisher is missing.")

        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

            signature = base64.b64decode(manifest.signature_b64, validate=True)
            public_key = Ed25519PublicKey.from_public_bytes(
                self.pinned_public_key_bytes
            )
            public_key.verify(signature, manifest.canonical_payload())
        except Exception as exc:
            raise UpdateVerificationError(
                "Manifest signature verification failed."
            ) from exc

        return "update_available"

    def verify_artifact_sha256(self, file_path: Path, expected_hash: str) -> bool:
        if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_hash or ""):
            raise UpdateVerificationError("Invalid expected SHA-256 hash.")

        try:
            actual = hashlib.sha256(Path(file_path).read_bytes()).hexdigest()
        except OSError as exc:
            raise UpdateVerificationError("Could not read update artifact.") from exc

        if actual.lower() != expected_hash.lower():
            raise UpdateVerificationError("Artifact SHA-256 verification failed.")

        return True

    def _save_state(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(
            json.dumps(self.state, indent=2),
            encoding="utf-8",
        )

    def record_rollback(self, failed_version: str, reason: str) -> str:
        previous = self.state.get("previous_version") or "unknown"
        self.state.setdefault("history", []).append({
            "status": "rolled_back",
            "failed_version": failed_version,
            "restored_version": previous,
            "reason": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        self._save_state()
        return f"Rolled back from {failed_version} to {previous}: {reason}"


def download_verified_manifest(manifest_url: str, public_key_b64: str,
                                version_file: Path | None = None,
                                max_bytes: int = 1_000_000_000) -> dict[str, Any]:
    """Fetch a signed JSON ReleaseManifest and download only its verified artifact.

    This deliberately stops at a verified file. Installation is platform/package
    specific and is not launched automatically. The public key must be pinned by
    the distributor, not downloaded from the same server as the manifest.
    """
    import base64
    import requests
    try:
        if not str(manifest_url).startswith("https://"):
            raise UpdateVerificationError("Manifest URL must use HTTPS.")
        key = base64.b64decode(public_key_b64, validate=True)
        response = requests.get(manifest_url, timeout=20)
        response.raise_for_status()
        raw = response.json()
        if not isinstance(raw, dict):
            raise UpdateVerificationError("Manifest must be a JSON object.")
        manifest = ReleaseManifest(**raw)
        ver_file = Path(version_file) if version_file else Path(__file__).resolve().parent.parent / "VERSION"
        state_file = get_data_dir() / "updates" / "signed_update_state.json"
        manager = UpdateManager(ver_file, state_file, key)
        manager.evaluate_manifest(manifest)
        if manifest.size_bytes > int(max_bytes):
            raise UpdateVerificationError("Artifact exceeds the configured download size limit.")
        if manifest.os_name.lower() not in (sys.platform.lower(), __import__('platform').system().lower()):
            raise UpdateVerificationError("This release is not built for the current operating system.")
        import platform
        arch = platform.machine().lower()
        accepted_arch = {arch, "x64" if arch in ("x86_64", "amd64") else arch,
                         "arm64" if arch in ("aarch64", "arm64") else arch}
        if manifest.arch.lower() not in accepted_arch:
            raise UpdateVerificationError("This release is not built for the current architecture.")
        updates = get_data_dir() / "updates"
        updates.mkdir(parents=True, exist_ok=True)
        suffix = Path(urlparse(manifest.download_url).path).suffix or ".bin"
        dest = updates / f"JARVIS-{manifest.version}{suffix}"
        digest = hashlib.sha256(); total = 0
        with requests.get(manifest.download_url, stream=True, timeout=60) as artifact:
            artifact.raise_for_status()
            with dest.open("wb") as out:
                for chunk in artifact.iter_content(65536):
                    if not chunk: continue
                    total += len(chunk)
                    if total > manifest.size_bytes or total > max_bytes:
                        raise UpdateVerificationError("Artifact exceeded the declared size.")
                    digest.update(chunk); out.write(chunk)
        if total != manifest.size_bytes or digest.hexdigest().lower() != manifest.sha256.lower():
            dest.unlink(missing_ok=True)
            raise UpdateVerificationError("Artifact size or SHA-256 does not match the signed manifest.")
        return {"ok": True, "verified": True, "installed": False,
                "path": str(dest), "version": manifest.version,
                "message": "Signed update downloaded and verified. Installation was not started."}
    except Exception as exc:
        return {"ok": False, "verified": False, "installed": False,
                "error": f"{type(exc).__name__}: {exc}"}


def check_github_latest(
    repo: str = "mohitraj8503/JARVIS-Mark-LVII",
    version_file: str | Path = "VERSION",
) -> dict[str, Any]:
    """Check GitHub Releases API for a newer version than the installed VERSION."""
    import requests

    mgr = UpdateManager(version_file, "config/updater_state.json", b"")
    resp = requests.get(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers={"Accept": "application/vnd.github+json"},
        timeout=5,
    )
    resp.raise_for_status()
    data = resp.json()
    latest_tag = str(data.get("tag_name") or "").strip().lstrip("vV")
    cur_ver = Path(version_file).read_text(encoding="utf-8").strip() if Path(version_file).exists() else "0.6.5"
    mgr.state["last_check"] = _utc_now().isoformat()
    if latest_tag and _parse_version(latest_tag) > _parse_version(cur_ver):
        mgr.status = "update_available"
    else:
        mgr.status = "up_to_date"
    mgr._save_state()
    return {"current": cur_ver, "latest": latest_tag, "status": mgr.status}


def start_background_auto_check(repo: str = "mohitraj8503/JARVIS-Mark-LVII") -> threading.Thread | None:
    """Start a non-blocking background update check on application startup."""
    mgr = UpdateManager("VERSION", "config/updater_state.json", b"")
    if not mgr.state.get("auto_check", True):
        return None

    def _worker() -> None:
        try:
            res = check_github_latest(repo=repo)
            print(f"[Updater] Startup check: {res['status']} (current={res['current']}, latest={res['latest']})")
        except Exception as exc:
            print(f"[Updater] Startup check skipped: {exc}")

    t = threading.Thread(target=_worker, name="jarvis-auto-updater", daemon=True)
    t.start()
    return t
