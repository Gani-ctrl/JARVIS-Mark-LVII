"""Secure Telegram bot bridge used by desktop JARVIS and core.cloud.

Pairing: set bot_token and a one-time pairing_code in Plugin Settings. The first
chat must send /pair CODE. Thereafter only stored allowed_chat_ids are accepted.
The poller is single-instance and stop/start safe. No shell/file/screen commands
are exposed by this bridge; messages are passed to the existing assistant turn.
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Any

import requests

from memory.config_manager import get_plugin_config, save_plugin_config
from plugins._telegram_ops import parse_chat_ids, safe_text

PLUGIN = {
    "name": "telegram_remote",
    "description": "Receive text messages from an explicitly paired Telegram chat and talk to JARVIS remotely. Use status to check the bridge; do not claim a message was delivered unless Telegram confirms it.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "start", "stop", "pair_info"]}
        },
        "required": ["action"],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "telegram_remote",
    "title": "Telegram Remote",
    "fields": [
        {"key": "bot_token", "type": "password", "label": "Telegram Bot Token", "description": "Create a bot with BotFather. Keep this token private."},
        {"key": "pairing_code", "type": "password", "label": "One-time pairing code", "description": "Set a long random code before pairing the first chat."},
        {"key": "relay_replies", "type": "checkbox", "label": "Relay assistant replies", "description": "Send assistant replies to the active Telegram conversation."},
    ],
}

_state = {
    "running": False, "stopping": False, "turn_open": False,
    "turn_chat": None, "offset": 0, "thread": None, "stop_event": None,
    "send_queue": None, "send_thread": None, "player": None, "last_error": "",
}
_LOCK = threading.RLock()
_SESSION = requests.Session()


def _cfg() -> dict:
    return get_plugin_config("telegram_remote")


def _parse_ids(value) -> list[int]:
    return parse_chat_ids(value)


def _turn_active() -> bool:
    with _LOCK:
        return bool(_state.get("turn_open") and _state.get("turn_chat") is not None)


def _keyboard(_cfg_value=None) -> dict:
    return {"remove_keyboard": True}


def _api(method: str, payload: dict | None = None, timeout=35) -> dict:
    token = "".join(str(_cfg().get("bot_token") or "").split())
    if not token:
        raise RuntimeError("Telegram bot token is not configured")
    response = _SESSION.post(
        f"https://api.telegram.org/bot{token}/{method}",
        json=payload or {}, timeout=timeout,
    )
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(str(data.get("description") or "Telegram API rejected request"))
    return data


def _enqueue(chat, text: str) -> None:
    q = _state.get("send_queue")
    if q is not None:
        q.put({"kind": "text", "chat": chat, "text": safe_text(text)})


def _put(item: dict) -> None:
    q = _state.get("send_queue")
    if q is not None:
        q.put(dict(item))


def _send_worker(stop_event: threading.Event):
    q = _state.get("send_queue")
    while q is not None and not stop_event.is_set():
        try:
            item = q.get(timeout=0.4)
        except queue.Empty:
            continue
        try:
            kind = item.get("kind", "text")
            chat = item.get("chat")
            if kind == "photo":
                token = "".join(str(_cfg().get("bot_token") or "").split())
                requests.post(f"https://api.telegram.org/bot{token}/sendPhoto",
                    data={"chat_id": chat, "caption": safe_text(item.get("caption"), 1024)},
                    files={"photo": (item.get("name") or "image.jpg", item.get("data") or b"", item.get("mime") or "image/jpeg")}, timeout=90).raise_for_status()
            elif kind == "document":
                token = "".join(str(_cfg().get("bot_token") or "").split())
                requests.post(f"https://api.telegram.org/bot{token}/sendDocument",
                    data={"chat_id": chat, "caption": safe_text(item.get("caption"), 1024)},
                    files={"document": (item.get("name") or "file.bin", item.get("data") or b"", item.get("mime") or "application/octet-stream")}, timeout=90).raise_for_status()
            else:
                payload = {"chat_id": chat, "text": safe_text(item.get("text"))}
                if item.get("markup"):
                    payload["reply_markup"] = item["markup"]
                _api("sendMessage", payload)
        except Exception as exc:
            _state["last_error"] = f"send failed: {type(exc).__name__}"
        finally:
            try: q.task_done()
            except Exception: pass


def _handle_update(update: dict, player=None) -> None:
    message = update.get("message") or update.get("edited_message") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    if chat_id is None:
        return
    text = safe_text(message.get("text") or message.get("caption"))
    if not text:
        return
    cfg = _cfg()
    allowed = _parse_ids(cfg.get("allowed_chat_ids", ""))
    if int(chat_id) not in allowed:
        # Pairing is allowed only when there is no existing approved chat.
        pairing_code = str(cfg.get("pairing_code") or "").strip()
        if not allowed and pairing_code and text.startswith("/pair "):
            supplied = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
            import hmac
            if hmac.compare_digest(supplied.encode(), pairing_code.encode()):
                save_plugin_config("telegram_remote", {
                    "allowed_chat_ids": str(int(chat_id)), "pairing_code": ""
                })
                _api("sendMessage", {"chat_id": chat_id, "text": "JARVIS paired successfully. You can now send messages."})
            else:
                _api("sendMessage", {"chat_id": chat_id, "text": "Pairing code is invalid."})
        return
    if text in ("/start", "/help"):
        _api("sendMessage", {"chat_id": chat_id, "text": "You are connected to JARVIS. Send a message to start a conversation."})
        return
    target = player or _state.get("player")
    callback = getattr(target, "on_text_command", None)
    if not callable(callback):
        _api("sendMessage", {"chat_id": chat_id, "text": "JARVIS is connected but no conversation handler is available."})
        return
    with _LOCK:
        if _state.get("turn_open"):
            _api("sendMessage", {"chat_id": chat_id, "text": "Please wait for the current JARVIS reply before sending another message."})
            return
        _state["turn_chat"] = int(chat_id)
        _state["turn_open"] = True
    try:
        callback(text)
    except Exception:
        with _LOCK:
            _state["turn_open"] = False
            _state["turn_chat"] = None
        raise


def _poll_loop(stop_event: threading.Event, player=None):
    try:
        # Remove any stale webhook before long polling; Telegram rejects getUpdates otherwise.
        _api("deleteWebhook", {"drop_pending_updates": False})
        while not stop_event.is_set():
            try:
                result = _api("getUpdates", {
                    "offset": int(_state.get("offset") or 0),
                    "timeout": 20,
                    "allowed_updates": ["message", "edited_message"],
                }, timeout=30)
                for update in result.get("result", []):
                    _state["offset"] = int(update.get("update_id", 0)) + 1
                    try:
                        _handle_update(update, player)
                    except Exception as exc:
                        _state["last_error"] = f"update failed: {type(exc).__name__}"
            except requests.RequestException as exc:
                _state["last_error"] = f"network error: {type(exc).__name__}"
                stop_event.wait(3)
            except Exception as exc:
                _state["last_error"] = f"poll error: {type(exc).__name__}"
                stop_event.wait(3)
    finally:
        with _LOCK:
            _state["running"] = False
            _state["stopping"] = False
            _state["turn_open"] = False
            _state["turn_chat"] = None
            _state["stop_event"] = None
            _state["thread"] = None
            _state["send_thread"] = None


def run(parameters: dict, player=None, session_memory=None) -> str:
    action = str((parameters or {}).get("action") or "status").lower()
    if action == "status":
        return f"Telegram bridge is {'running' if _state['running'] else 'stopped'}. Approved chats: {len(_parse_ids(_cfg().get('allowed_chat_ids')))}."
    if action == "pair_info":
        return "Set a one-time pairing code in Telegram Remote settings, then send /pair YOUR_CODE from the Telegram account to approve it."
    if action == "start":
        with _LOCK:
            if _state["running"]:
                return "Telegram bridge is already running."
            if not str(_cfg().get("bot_token") or "").strip():
                return "Telegram bot token is missing. Configure it in Plugin Settings."
            stop_event = threading.Event()
            _state.update(running=True, stopping=False, player=player,
                          stop_event=stop_event, send_queue=queue.Queue(), last_error="")
            sender = threading.Thread(target=_send_worker, args=(stop_event,), daemon=True, name="telegram-remote-sender")
            thread = threading.Thread(target=_poll_loop, args=(stop_event, player), daemon=True, name="telegram-remote-poller")
            _state["send_thread"] = sender
            _state["thread"] = thread
            sender.start()
            thread.start()
        return "Telegram remote bridge started."
    if action == "stop":
        with _LOCK:
            event = _state.get("stop_event")
            thread = _state.get("thread")
            _state["stopping"] = True
            if event:
                event.set()
        if thread and thread is not threading.current_thread():
            thread.join(timeout=4)
        sender = _state.get("send_thread")
        if sender and sender is not threading.current_thread():
            sender.join(timeout=2)
        return "Telegram remote bridge stopped." if not _state["running"] else "Telegram bridge is stopping."
    return "Unsupported Telegram action. Use status, start, stop, or pair_info."
