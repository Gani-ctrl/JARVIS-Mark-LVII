"""Google Drive incremental sync engine for Mark-LVII-Jarvis.

Handles OAuth 2.0 (drive.readonly), folder scoping, Drive Changes API
page-token tracking, manifest diffing, file download/export, and local
cache management. Contains no UI or LLM calls.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from memory import config_manager

NAMESPACE = "google_drive"
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]

GOOGLE_EXPORT_MIME: dict[str, tuple[str, str]] = {
    "application/vnd.google-apps.document": ("text/plain", ".txt"),
    "application/vnd.google-apps.spreadsheet": ("text/csv", ".csv"),
    "application/vnd.google-apps.presentation": ("text/plain", ".txt"),
}

DEFAULT_ENABLED_TYPES = {
    "application/pdf",
    "application/vnd.google-apps.document",
    "application/vnd.google-apps.spreadsheet",
    "application/vnd.google-apps.presentation",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/json",
    "image/jpeg",
    "image/png",
}

_FOLDER_URL_RE = re.compile(r"/folders/([a-zA-Z0-9_-]+)")


def _base_dir() -> Path:
    return config_manager.get_base_dir()


def get_cache_dir() -> Path:
    cfg = config_manager.get_plugin_config(NAMESPACE)
    raw = cfg.get("cache_dir") or "data/drive_cache"
    p = Path(raw)
    return p if p.is_absolute() else _base_dir() / p


def get_token_path() -> Path:
    cfg = config_manager.get_plugin_config(NAMESPACE)
    raw = cfg.get("token_file") or "config/drive_token.json"
    p = Path(raw)
    return p if p.is_absolute() else _base_dir() / p


def get_credentials_path() -> Path:
    return _base_dir() / "config" / "credentials_drive.json"


def get_manifest_path() -> Path:
    return get_cache_dir() / "manifest.json"


def parse_folder_ids(raw: Any) -> list[str]:
    """Extract clean Google Drive folder IDs from a list or newline-separated string."""
    if not raw:
        return []
    items = raw.splitlines() if isinstance(raw, str) else list(raw)
    ids: list[str] = []
    for item in items:
        s = str(item).strip()
        if not s:
            continue
        m = _FOLDER_URL_RE.search(s)
        ids.append(m.group(1) if m else s)
    return ids


def _load_manifest() -> dict[str, dict[str, Any]]:
    path = get_manifest_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_manifest(manifest: dict[str, dict[str, Any]]) -> None:
    path = get_manifest_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def _load_page_token() -> str | None:
    token = config_manager.get_plugin_setting(NAMESPACE, "page_token")
    return str(token) if token else None


def _save_page_token(token: str) -> None:
    config_manager.save_plugin_config(NAMESPACE, {"page_token": token})


def _secure_chmod(path: Path) -> None:
    try:
        if os.name != "nt":
            os.chmod(path, 0o600)
    except OSError:
        pass


def connect() -> str:
    """Run interactive OAuth 2.0 flow (PKCE + state) via core.integrations and verify API."""
    from core import integrations
    res = integrations.connect_google("google_drive")
    if res.get("connected"):
        return res.get("detail") or "Google Drive connected and verified (read-only)."
    return res.get("error") or res.get("detail") or "Google Drive connection did not complete."


def _get_credentials():
    try:
        from core import integrations
        return integrations._load_google_credentials("google_drive", auto_refresh=True)
    except PermissionError:
        raise
    except Exception:
        pass

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_path = get_token_path()
    if not token_path.exists():
        raise RuntimeError("Google Drive is not connected. Open Settings -> Integrations -> Google Drive and press Connect.")

    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        token_path.write_text(creds.to_json(), encoding="utf-8")
        _secure_chmod(token_path)
    if not creds.valid:
        raise RuntimeError("Google Drive token is invalid or revoked. Please reconnect.")
    return creds


def _build_service():
    from googleapiclient.discovery import build

    creds = _get_credentials()
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _in_scope(file_meta: dict[str, Any], folder_ids: set[str]) -> bool:
    if not folder_ids:
        return False
    parents = set(file_meta.get("parents") or [])
    return bool(parents & folder_ids)


def _diff_changes(
    changes: list[dict[str, Any]],
    manifest: dict[str, dict[str, Any]],
    folder_ids: set[str],
) -> dict[str, list[dict[str, Any]]]:
    """Classify change events into new, modified, and deleted."""
    todo: dict[str, list[dict[str, Any]]] = {"new": [], "modified": [], "deleted": []}
    for ch in changes:
        fid = ch.get("fileId")
        if not fid:
            continue
        fmeta = ch.get("file") or {}
        if ch.get("removed") or fmeta.get("trashed"):
            if fid in manifest:
                todo["deleted"].append({"id": fid, **manifest[fid]})
            continue
        if not _in_scope(fmeta, folder_ids):
            continue
        prev = manifest.get(fid)
        if prev is None:
            todo["new"].append(fmeta)
        else:
            changed_time = fmeta.get("modifiedTime") != prev.get("modifiedTime")
            changed_md5 = (
                fmeta.get("md5Checksum") is not None
                and fmeta.get("md5Checksum") != prev.get("md5Checksum")
            )
            if changed_time or changed_md5:
                todo["modified"].append(fmeta)
    return todo


def _safe_filename(fid: str, name: str, ext: str = "") -> str:
    clean = re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "untitled"
    if ext and not clean.lower().endswith(ext.lower()):
        clean = f"{clean}{ext}"
    return f"{fid[:8]}_{clean}"


def _fetch_file(svc: Any, fmeta: dict[str, Any], cache_dir: Path, max_bytes: int) -> dict[str, Any]:
    """Download or export a single Drive file into cache_dir."""
    from googleapiclient.http import MediaIoBaseDownload

    fid = fmeta["id"]
    name = fmeta.get("name", fid)
    mime = fmeta.get("mimeType", "")
    size = int(fmeta.get("size") or 0)

    if size > max_bytes:
        return {"id": fid, "name": name, "status": "skipped", "reason": "too large"}

    cache_dir.mkdir(parents=True, exist_ok=True)
    if mime in GOOGLE_EXPORT_MIME:
        export_mime, ext = GOOGLE_EXPORT_MIME[mime]
        request = svc.files().export_media(fileId=fid, mimeType=export_mime)
        dest = cache_dir / _safe_filename(fid, name, ext)
    else:
        request = svc.files().get_media(fileId=fid)
        dest = cache_dir / _safe_filename(fid, name)

    buf = io.BytesIO()
    downloader = MediaIoBaseDownload(buf, request)
    done = False
    while not done:
        _, done = downloader.next_chunk()
    dest.write_bytes(buf.getvalue())
    return {
        "id": fid,
        "name": name,
        "mimeType": mime,
        "modifiedTime": fmeta.get("modifiedTime"),
        "md5Checksum": fmeta.get("md5Checksum"),
        "local_path": str(dest),
        "indexed_at": datetime.now(timezone.utc).isoformat(),
        "status": "ok",
    }


def _full_listing(svc: Any, start_token: str, folder_ids: set[str], max_bytes: int) -> dict[str, Any]:
    """List all files in scoped folders, rebuild manifest, and save start_token."""
    _save_page_token(start_token)
    manifest = _load_manifest()
    cache_dir = get_cache_dir()
    new_files: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for folder_id in folder_ids:
        q = f"'{folder_id}' in parents and trashed = false"
        page_token = None
        while True:
            resp = svc.files().list(
                q=q,
                fields="nextPageToken,files(id,name,mimeType,parents,modifiedTime,md5Checksum,size)",
                pageToken=page_token,
            ).execute()
            for fmeta in resp.get("files", []):
                res = _fetch_file(svc, fmeta, cache_dir, max_bytes)
                if res["status"] == "ok":
                    manifest[fmeta["id"]] = res
                    new_files.append(res)
                else:
                    skipped.append(res)
            page_token = resp.get("nextPageToken")
            if not page_token:
                break

    _save_manifest(manifest)
    _reindex_cache(cache_dir)
    return {
        "mode": "full",
        "counts": {"new": len(new_files), "modified": 0, "deleted": 0, "skipped": len(skipped)},
        "files": new_files,
        "skipped": skipped,
    }


def _reindex_cache(cache_dir: Path) -> None:
    try:
        from actions.rag import rag_add_folder

        if cache_dir.exists():
            rag_add_folder(str(cache_dir))
    except Exception:
        pass


def sync(force_full: bool = False) -> dict[str, Any]:
    """Run an incremental (or full) sync of configured Google Drive folders."""
    from core import integrations

    cfg = config_manager.get_plugin_config(NAMESPACE)
    folder_ids = set(parse_folder_ids(cfg.get("folder_ids")))
    if not folder_ids:
        raise RuntimeError("No Google Drive folders configured. Add folder IDs or links in Settings.")

    max_mb = float(cfg.get("max_file_mb") or 20)
    max_bytes = int(max_mb * 1024 * 1024)
    try:
        svc = _build_service()

        token = None if force_full else _load_page_token()
        if not token:
            start = svc.changes().getStartPageToken().execute()["startPageToken"]
            res = _full_listing(svc, start, folder_ids, max_bytes)
            c = res["counts"]
            integrations.record_drive_sync_result(
                True,
                f"Full sync completed: {c['new']} file(s) synced, {c['skipped']} skipped.",
            )
            return res

        fields = (
            "nextPageToken,newStartPageToken,"
            "changes(fileId,removed,file(id,name,mimeType,parents,modifiedTime,md5Checksum,size,trashed))"
        )
        changed: list[dict[str, Any]] = []
        new_token = token
        try:
            req = svc.changes().list(pageToken=token, includeRemoved=True, fields=fields)
            while req is not None:
                page = req.execute()
                changed.extend(page.get("changes", []))
                new_token = page.get("newStartPageToken", new_token)
                req = svc.changes().list_next(req, page)
        except Exception as exc:
            if "410" in str(exc):
                start = svc.changes().getStartPageToken().execute()["startPageToken"]
                res = _full_listing(svc, start, folder_ids, max_bytes)
                c = res["counts"]
                integrations.record_drive_sync_result(
                    True,
                    f"Full sync completed: {c['new']} file(s) synced, {c['skipped']} skipped.",
                )
                return res
            raise

        # Bookmark first, work second.
        _save_page_token(new_token)

        manifest = _load_manifest()
        todo = _diff_changes(changed, manifest, folder_ids)
        cache_dir = get_cache_dir()

        fetched: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for fmeta in todo["new"] + todo["modified"]:
            res = _fetch_file(svc, fmeta, cache_dir, max_bytes)
            if res["status"] == "ok":
                manifest[fmeta["id"]] = res
                fetched.append(res)
            else:
                skipped.append(res)

        for dmeta in todo["deleted"]:
            fid = dmeta["id"]
            local_path = dmeta.get("local_path")
            if local_path and Path(local_path).exists():
                try:
                    Path(local_path).unlink()
                except OSError:
                    pass
            manifest.pop(fid, None)

        _save_manifest(manifest)
        _reindex_cache(cache_dir)
        out = {
            "mode": "incremental",
            "counts": {
                "new": len(todo["new"]),
                "modified": len(todo["modified"]),
                "deleted": len(todo["deleted"]),
                "skipped": len(skipped),
            },
            "files": fetched,
            "skipped": skipped,
        }
        c = out["counts"]
        integrations.record_drive_sync_result(
            True,
            f"Incremental sync completed: {c['new']} new, {c['modified']} updated, {c['deleted']} deleted.",
        )
        return out
    except Exception as exc:
        integrations.record_drive_sync_result(False, "Sync failed.", error=str(exc))
        raise


def purge() -> str:
    """Delete local Drive cache and reset page_token."""
    cache_dir = get_cache_dir()
    if cache_dir.exists():
        shutil.rmtree(cache_dir, ignore_errors=True)
    config_manager.save_plugin_config(NAMESPACE, {"page_token": ""})
    return "Local Google Drive cache purged."


def status() -> dict[str, Any]:
    """Return current Drive plugin status backed by real integration state."""
    from core import integrations
    cfg = config_manager.get_plugin_config(NAMESPACE)
    manifest = _load_manifest()
    st = integrations.get_status(NAMESPACE)
    return {
        "connected": bool(st["connected"]),
        "state": st["state"],
        "account": st["account"],
        "last_checked": st["last_checked"],
        "last_sync": st["last_sync"],
        "error": st["error"],
        "folders": parse_folder_ids(cfg.get("folder_ids")),
        "cached_files": len(manifest),
        "has_page_token": bool(_load_page_token()),
    }
