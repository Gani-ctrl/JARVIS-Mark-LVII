"""Google Drive Document Intelligence plugin for Mark-LVII-Jarvis."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from core import drive_sync, gemini, integrations
from memory import config_manager

PLUGIN = {
    "name": "google_drive",
    "description": (
        "Read files from the user's chosen Google Drive folders: sync now, report "
        "what changed since yesterday, and answer questions from the text of those "
        "files. Use for 'what is new in my drive', 'read the file I shared', "
        "'summarise today's uploads'. Does NOT upload, move or delete anything."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["connect", "sync_now", "whats_new", "ask", "status", "purge"],
            },
            "question": {
                "type": "STRING",
                "description": "For action=ask",
            },
            "days": {
                "type": "INTEGER",
                "description": "For action=whats_new, default 1",
            },
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "google_drive",
    "title": "Google Drive",
    "fields": [
        {
            "key": "folder_ids",
            "type": "text",
            "label": "Folder links or IDs",
            "description": "Only these folders are read. One per line.",
        },
        {
            "key": "sync_hour",
            "type": "text",
            "label": "Daily sync time",
            "description": "24-hour clock, local time. Default 08:00.",
        },
        {
            "key": "max_file_mb",
            "type": "number",
            "label": "Largest file to read (MB)",
        },
        {
            "key": "summarise",
            "type": "boolean",
            "label": "Summarise with the model",
            "description": "Off = index only, nothing leaves the machine.",
        },
    ],
    "action": "connect_drive",
}


def _log(player: Any, msg: str) -> None:
    if player is not None:
        try:
            player.write_log(f"JARVIS: {msg}")
        except Exception:
            pass


def _show(player: Any, title: str, text: str) -> None:
    if player is not None:
        try:
            player.show_content(title, text)
        except Exception:
            pass


def _summarise_file(entry: dict[str, Any]) -> str:
    """Summarise a single cached file via core.gemini, returning a short line."""
    if not config_manager.get_plugin_setting(drive_sync.NAMESPACE, "summarise", True):
        return "Indexed (summarise off)."

    local_path = entry.get("local_path")
    if not local_path or not Path(local_path).exists():
        return "Cached."

    try:
        raw = Path(local_path).read_text(encoding="utf-8", errors="ignore")[:6000]
    except Exception:
        return "Downloaded."

    if not raw.strip():
        return "No extractable text (may be scanned or binary)."

    prompt = (
        f"Summarise the file '{entry.get('name', 'document')}' in 1-2 concise sentences. "
        "Mention any deadlines, marks, or action items if present.\n\n"
        f"{raw}"
    )
    summary = gemini.text(prompt, tier=gemini.SMART, timeout_ms=45_000)
    return summary.strip() if summary else "Summary pending (model unavailable)."


def _format_digest(result: dict[str, Any]) -> str:
    c = result.get("counts", {})
    lines = [
        f"Drive sync ({result.get('mode', 'incremental')}) finished: "
        f"{c.get('new', 0)} new, {c.get('modified', 0)} updated, "
        f"{c.get('deleted', 0)} deleted, {c.get('skipped', 0)} skipped."
    ]
    for f in result.get("files", []):
        summary = f.get("summary") or _summarise_file(f)
        lines.append(f"- {f.get('name')}: {summary}")
    for s in result.get("skipped", []):
        lines.append(f"- {s.get('name')} (skipped: {s.get('reason', 'filtered')})")
    return "\n".join(lines)


def _run_sync_bg(player: Any) -> None:
    try:
        res = drive_sync.sync()
        digest = _format_digest(res)
        _log(player, digest.splitlines()[0])
        _show(player, "Google Drive Digest", digest)
    except Exception as exc:
        _log(player, f"Google Drive sync failed: {exc}")


def _run_connect_bg(player: Any) -> None:
    try:
        msg = drive_sync.connect()
        _log(player, msg)
    except Exception as exc:
        _log(player, f"Google Drive connect failed: {exc}")


def _whats_new(days: int) -> str:
    manifest = drive_sync._load_manifest()
    if not manifest:
        return "No Google Drive files are cached yet. Say 'sync my drive' first."
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, days))
    recent: list[str] = []
    for entry in manifest.values():
        ts = entry.get("indexed_at")
        try:
            dt = datetime.fromisoformat(ts) if ts else None
        except ValueError:
            dt = None
        if dt is None or dt >= cutoff:
            summary = entry.get("summary") or "Cached"
            recent.append(f"- {entry.get('name')}: {summary}")
    if not recent:
        return f"No Google Drive updates in the last {days} day(s)."
    return f"Google Drive updates (last {days} day(s)):\n" + "\n".join(recent[:20])


def _ask_drive(question: str) -> str:
    if not question.strip():
        return "Please ask a specific question about your Drive files."
    try:
        from actions.rag import rag_search

        hits = rag_search(question, top_k=5)
    except Exception as exc:
        return f"Could not search Drive index: {exc}"

    if not hits or "No relevant" in hits:
        return "I couldn't find anything matching that in your cached Drive files."

    prompt = (
        "Answer the user's question using ONLY the excerpts below from their Google Drive. "
        "Cite the file names.\n\n"
        f"Question: {question}\n\nExcerpts:\n{hits}"
    )
    answer = gemini.text(prompt, tier=gemini.SMART, timeout_ms=45_000)
    return answer.strip() if answer else hits


def run(parameters: dict, player=None, session_memory=None) -> str:
    """Entry point for the google_drive plugin."""
    try:
        action = (parameters or {}).get("action", "status")
        if action == "connect":
            threading.Thread(target=_run_connect_bg, args=(player,), daemon=True).start()
            return "Opening browser to connect Google Drive (read-only)."

        if action == "sync_now":
            threading.Thread(target=_run_sync_bg, args=(player,), daemon=True).start()
            return "Syncing your Google Drive folders in the background."

        if action == "whats_new":
            days = int((parameters or {}).get("days") or 1)
            text = _whats_new(days)
            _show(player, "Google Drive — What's New", text)
            return text.splitlines()[0]

        if action == "ask":
            question = str((parameters or {}).get("question") or "")
            answer = _ask_drive(question)
            _show(player, "Google Drive Answer", answer)
            return answer

        if action == "status":
            st = drive_sync.status()
            state_lbl = st.get("state") or ("Connected" if st["connected"] else "Not Connected")
            return (
                f"Google Drive is {state_lbl.lower() if state_lbl.lower() != 'connected' else 'connected'}. "
                f"{len(st['folders'])} folder(s) configured, {st['cached_files']} file(s) cached."
            )

        if action == "purge":
            return drive_sync.purge()

        return f"Unknown Google Drive action: {action}"
    except Exception as exc:
        return f"Google Drive plugin error: {exc}"
