"""Real integration backend, OS credential vault, OAuth 2.0 PKCE, and live verification.

Single source of truth for external integration states:
  - google_drive
  - gmail
  - calendar
  - whatsapp (official WhatsApp Business Platform Cloud API)

Strict invariants:
  * Never treat plugin enablement (`plugins_enabled`) as account connection.
  * Never report Connected on startup without verifying the live external API.
  * Store OAuth/API tokens in an OS-protected encrypted vault (Windows DPAPI
    via win32crypt, or Fernet fallback with 0o600 key) and never expose raw
    secrets in public state dicts, logs, or UI widgets.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any

from memory import config_manager

# ── Honest Connection States ──────────────────────────────────────────────────

STATE_NOT_CONFIGURED = "Not Configured"
STATE_DISCONNECTED = "Disconnected"
STATE_CONNECTING = "Connecting"
STATE_CONNECTED = "Connected"
STATE_CONNECTION_ERROR = "Connection Error"
STATE_AUTH_EXPIRED = "Authentication Expired"
STATE_PERMISSION_REQUIRED = "Permission Required"

ALL_STATES = (
    STATE_NOT_CONFIGURED,
    STATE_DISCONNECTED,
    STATE_CONNECTING,
    STATE_CONNECTED,
    STATE_CONNECTION_ERROR,
    STATE_AUTH_EXPIRED,
    STATE_PERMISSION_REQUIRED,
)

INTEGRATIONS_META: dict[str, dict[str, Any]] = {
    "google_drive": {
        "id": "google_drive",
        "name": "Google Drive",
        "domain": "drive.google.com",
        "kind": "google_oauth",
        "description": "Sync chosen folders, read PDFs/Docs/Sheets, and index files for local RAG.",
        "scopes": ["https://www.googleapis.com/auth/drive.readonly"],
        "setup_hint": (
            "Requires a Google Cloud Desktop OAuth Client JSON (config/credentials_google.json "
            "or config/credentials_drive.json) with the Google Drive API enabled."
        ),
    },
    "gmail": {
        "id": "gmail",
        "name": "Gmail",
        "domain": "mail.google.com",
        "kind": "google_oauth",
        "description": "Read unread inbox messages, summarize threads, create drafts, and send confirmed replies.",
        "scopes": [
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/gmail.compose",
            "https://www.googleapis.com/auth/gmail.send",
        ],
        "setup_hint": (
            "Requires a Google Cloud Desktop OAuth Client JSON with the Gmail API enabled "
            "and your account added as a Test User if the app is in Testing mode."
        ),
    },
    "calendar": {
        "id": "calendar",
        "name": "Google Calendar",
        "domain": "calendar.google.com",
        "kind": "google_oauth",
        "description": "Sync real upcoming schedules, inspect calendar events, and create confirmed events with reminders.",
        "scopes": [
            "https://www.googleapis.com/auth/calendar.readonly",
            "https://www.googleapis.com/auth/calendar.events",
        ],
        "setup_hint": (
            "Requires a Google Cloud Desktop OAuth Client JSON with the Google Calendar API enabled."
        ),
    },
    "whatsapp": {
        "id": "whatsapp",
        "name": "WhatsApp",
        "domain": "graph.facebook.com",
        "kind": "whatsapp_cloud",
        "description": "Official WhatsApp Business Platform Cloud API for verified messaging and webhooks.",
        "scopes": ["whatsapp_business_messaging", "whatsapp_business_management"],
        "setup_hint": (
            "Requires a Meta Developer App, WhatsApp Business Phone Number ID, "
            "permanent System User Access Token, and Webhook Verify Token."
        ),
    },
}

_STATE_LOCK = threading.RLock()
_MOCK_HANDLERS: dict[str, Any] = {}


def _is_test_mock_enabled() -> bool:
    """Mocks are strictly limited to an explicitly labelled test environment."""
    return (
        os.environ.get("JARVIS_ENV") == "test"
        and os.environ.get("JARVIS_ALLOW_MOCK_INTEGRATIONS") == "1"
    )


def register_test_mock(integration_id: str, handler: Any | None) -> None:
    """Register a test-only handler when running under JARVIS_ENV=test."""
    if not _is_test_mock_enabled():
        raise RuntimeError("Mock integrations are blocked outside JARVIS_ENV=test.")
    if handler is None:
        _MOCK_HANDLERS.pop(integration_id, None)
    else:
        _MOCK_HANDLERS[integration_id] = handler


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _base_dir() -> Path:
    return config_manager.get_base_dir()


def _secrets_dir() -> Path:
    return _base_dir() / "config" / "secrets"


def _state_file() -> Path:
    return _base_dir() / "config" / "integrations_state.json"


# ── OS Credential Vault ───────────────────────────────────────────────────────

class _SecureVault:
    """Stores sensitive integration secrets encrypted on disk."""

    def __init__(self) -> None:
        self._dpapi = None
        if os.name == "nt":
            try:
                import win32crypt  # type: ignore
                self._dpapi = win32crypt
            except Exception:
                self._dpapi = None

    def backend_name(self) -> str:
        return "Windows DPAPI" if self._dpapi is not None else "Fernet Encrypted Vault"

    def _fernet(self):
        from cryptography.fernet import Fernet

        sdir = _secrets_dir()
        sdir.mkdir(parents=True, exist_ok=True)
        kpath = sdir / ".master.key"
        if kpath.exists():
            key = kpath.read_bytes().strip()
        else:
            key = Fernet.generate_key()
            kpath.write_bytes(key)
            if os.name != "nt":
                try:
                    os.chmod(kpath, 0o600)
                except OSError:
                    pass
        return Fernet(key)

    def _path(self, integration_id: str) -> Path:
        ext = "dpapi" if self._dpapi is not None else "enc"
        return _secrets_dir() / f"{integration_id}.{ext}"

    def save_secret(self, integration_id: str, payload: dict[str, Any]) -> None:
        sdir = _secrets_dir()
        sdir.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(payload).encode("utf-8")
        if self._dpapi is not None:
            blob = self._dpapi.CryptProtectData(raw, f"JARVIS:{integration_id}", None, None, None, 0)
            out_path = sdir / f"{integration_id}.dpapi"
            out_path.write_bytes(blob)
        else:
            token = self._fernet().encrypt(raw)
            out_path = sdir / f"{integration_id}.enc"
            out_path.write_bytes(token)
            if os.name != "nt":
                try:
                    os.chmod(out_path, 0o600)
                except OSError:
                    pass

    def load_secret(self, integration_id: str) -> dict[str, Any] | None:
        sdir = _secrets_dir()
        dpapi_path = sdir / f"{integration_id}.dpapi"
        enc_path = sdir / f"{integration_id}.enc"
        try:
            if self._dpapi is not None and dpapi_path.exists():
                _, plain = self._dpapi.CryptUnprotectData(dpapi_path.read_bytes(), None, None, None, 0)
                data = json.loads(plain.decode("utf-8"))
                return data if isinstance(data, dict) else None
            if enc_path.exists():
                plain = self._fernet().decrypt(enc_path.read_bytes())
                data = json.loads(plain.decode("utf-8"))
                return data if isinstance(data, dict) else None
        except Exception:
            return None
        return None

    def delete_secret(self, integration_id: str) -> None:
        sdir = _secrets_dir()
        for p in (sdir / f"{integration_id}.dpapi", sdir / f"{integration_id}.enc"):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass

    def has_secret(self, integration_id: str) -> bool:
        sdir = _secrets_dir()
        return (sdir / f"{integration_id}.dpapi").exists() or (sdir / f"{integration_id}.enc").exists()


_vault = _SecureVault()


def vault_backend() -> str:
    return _vault.backend_name()


# ── Google OAuth Client Discovery ─────────────────────────────────────────────

def find_google_oauth_client() -> Path | None:
    """Locate a valid Google Desktop App OAuth client JSON without exposing secrets."""
    candidates: list[Path] = []
    env_p = os.environ.get("JARVIS_GOOGLE_OAUTH_CLIENT", "").strip()
    if env_p:
        p = Path(env_p)
        candidates.append(p if p.is_absolute() else _base_dir() / p)

    cfg_path = str(config_manager.get_plugin_setting("google_oauth", "client_json_path", "") or "").strip()
    if cfg_path:
        p = Path(cfg_path)
        candidates.append(p if p.is_absolute() else _base_dir() / p)

    candidates.extend([
        _base_dir() / "config" / "credentials_google.json",
        _base_dir() / "config" / "credentials_drive.json",
        _base_dir() / "config" / "client_secret.json",
    ])
    for c in candidates:
        if c.is_file():
            try:
                raw = json.loads(c.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and ("installed" in raw or "web" in raw):
                    return c
            except Exception:
                continue
    return None


def import_google_oauth_client(source_path: str) -> tuple[bool, str]:
    """Validate and copy a Google Cloud Desktop OAuth client JSON into config/."""
    src = Path(source_path).expanduser()
    if not src.is_file():
        return False, "Selected OAuth client file does not exist."
    try:
        raw = json.loads(src.read_text(encoding="utf-8"))
        block = raw.get("installed") or raw.get("web")
        if not isinstance(block, dict) or not block.get("client_id"):
            return False, "Invalid Google OAuth client JSON (missing 'installed.client_id')."
    except Exception as exc:
        return False, f"Could not parse OAuth client JSON: {exc}"

    dest = _base_dir() / "config" / "credentials_google.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    config_manager.save_plugin_config("google_oauth", {"client_json_path": "config/credentials_google.json"})
    return True, f"OAuth client imported ({dest.name})."


# ── Non-Secret Connection State Persistence ───────────────────────────────────

def _load_all_persisted() -> dict[str, dict[str, Any]]:
    path = _state_file()
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _save_all_persisted(data: dict[str, dict[str, Any]]) -> None:
    path = _state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# Runtime verification flags per process (prevents stale disk "Connected" claims)
_RUNTIME_VERIFIED: dict[str, bool] = {}
_RUNTIME_STATE: dict[str, str] = {}


def _has_config_for(integration_id: str) -> tuple[bool, str]:
    """Return (configured?, missing_reason) strictly from real backend config."""
    meta = INTEGRATIONS_META[integration_id]
    if meta["kind"] == "google_oauth":
        client = find_google_oauth_client()
        if client is None:
            return False, "Missing Google OAuth Desktop Client JSON (config/credentials_google.json)."
        return True, ""

    if integration_id == "whatsapp":
        cfg = config_manager.get_plugin_config("whatsapp")
        secret = _vault.load_secret("whatsapp") or {}
        phone_id = str(cfg.get("phone_number_id") or os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or "").strip()
        token = str(secret.get("access_token") or os.environ.get("WHATSAPP_ACCESS_TOKEN") or "").strip()
        missing = []
        if not phone_id:
            missing.append("Phone Number ID")
        if not token:
            missing.append("Permanent Access Token")
        if missing:
            return False, "Missing required WhatsApp Cloud API settings: " + ", ".join(missing) + "."
        return True, ""

    return False, "Unknown integration."


def _has_token_for(integration_id: str) -> bool:
    if integration_id == "whatsapp":
        secret = _vault.load_secret("whatsapp") or {}
        return bool(secret.get("access_token") or os.environ.get("WHATSAPP_ACCESS_TOKEN"))
    if _vault.has_secret(integration_id):
        return True
    if integration_id == "google_drive":
        legacy = _base_dir() / "config" / "drive_token.json"
        return legacy.is_file()
    return False


def _update_persisted(
    integration_id: str,
    *,
    state: str,
    verified: bool,
    account: str = "",
    detail: str = "",
    error: str = "",
    last_checked: str | None = None,
    last_sync: str | None = None,
    permissions: list[str] | None = None,
) -> dict[str, Any]:
    with _STATE_LOCK:
        _RUNTIME_VERIFIED[integration_id] = bool(verified and state == STATE_CONNECTED)
        _RUNTIME_STATE[integration_id] = state
        all_s = _load_all_persisted()
        cur = dict(all_s.get(integration_id) or {})
        # Never store "Connected" as blind truth for future runs — keep metadata,
        # while runtime verified gate enforces live check per launch.
        cur["last_known_state"] = state
        if account:
            cur["account"] = account
        elif state in (STATE_DISCONNECTED, STATE_NOT_CONFIGURED):
            cur["account"] = ""
        cur["detail"] = detail
        cur["error"] = error
        if last_checked is not None:
            cur["last_checked"] = last_checked
        if last_sync is not None:
            cur["last_sync"] = last_sync
        if permissions is not None:
            cur["permissions"] = list(permissions)
        all_s[integration_id] = cur
        _save_all_persisted(all_s)
        return get_status(integration_id)


def get_status(integration_id: str) -> dict[str, Any]:
    """Return non-secret public status for one integration.

    Never reads `plugins_enabled` and never treats unverified stored tokens as
    live-Connected without a successful API check in this runtime.
    """
    if integration_id not in INTEGRATIONS_META:
        raise ValueError(f"Unknown integration: {integration_id}")

    meta = INTEGRATIONS_META[integration_id]
    with _STATE_LOCK:
        persisted = _load_all_persisted().get(integration_id) or {}
        configured, missing_msg = _has_config_for(integration_id)
        has_tok = _has_token_for(integration_id)

        if not configured:
            state = STATE_NOT_CONFIGURED
            verified = False
            detail = missing_msg
            error = missing_msg
        elif integration_id in _RUNTIME_STATE:
            state = _RUNTIME_STATE[integration_id]
            verified = bool(_RUNTIME_VERIFIED.get(integration_id, False))
            if state == STATE_CONNECTED and not verified:
                state = STATE_DISCONNECTED
            detail = str(persisted.get("detail") or "")
            error = str(persisted.get("error") or "")
        else:
            # Cold startup: never claim Connected without real API verification.
            verified = False
            prev = str(persisted.get("last_known_state") or "")
            if prev in (STATE_AUTH_EXPIRED, STATE_PERMISSION_REQUIRED, STATE_CONNECTION_ERROR) and has_tok:
                state = prev
                detail = str(persisted.get("detail") or "Verification required.")
                error = str(persisted.get("error") or "")
            elif has_tok:
                state = STATE_DISCONNECTED
                detail = "Saved credentials found — verifying connection with live API."
                error = ""
            else:
                state = STATE_DISCONNECTED
                detail = "Not connected. Click Connect to authenticate."
                error = ""

        return {
            "id": integration_id,
            "name": meta["name"],
            "domain": meta["domain"],
            "description": meta["description"],
            "kind": meta["kind"],
            "scopes": list(meta["scopes"]),
            "setup_hint": meta["setup_hint"],
            "state": state,
            "connected": bool(state == STATE_CONNECTED and verified),
            "configured": configured,
            "has_token": has_tok,
            "account": str(persisted.get("account") or ""),
            "detail": detail,
            "error": error,
            "last_checked": str(persisted.get("last_checked") or ""),
            "last_sync": str(persisted.get("last_sync") or ""),
            "permissions": list(persisted.get("permissions") or []),
            "vault_backend": _vault.backend_name(),
        }


def get_all_statuses() -> list[dict[str, Any]]:
    return [get_status(k) for k in INTEGRATIONS_META]


def _migrate_legacy_drive_token_if_needed() -> None:
    if _vault.has_secret("google_drive"):
        return
    legacy = _base_dir() / "config" / "drive_token.json"
    if legacy.is_file():
        try:
            data = json.loads(legacy.read_text(encoding="utf-8"))
            if isinstance(data, dict) and (data.get("token") or data.get("refresh_token")):
                _vault.save_secret("google_drive", data)
        except Exception:
            pass


# ── Google Credential Management (Refresh, Revoke, Error Mapping) ─────────────

def _load_google_credentials(integration_id: str, auto_refresh: bool = True):
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    if integration_id == "google_drive":
        _migrate_legacy_drive_token_if_needed()

    secret = _vault.load_secret(integration_id)
    if not secret:
        raise PermissionError(f"{INTEGRATIONS_META[integration_id]['name']} has no stored OAuth credentials.")

    scopes = INTEGRATIONS_META[integration_id]["scopes"]
    creds = Credentials.from_authorized_user_info(secret, scopes=scopes)
    if creds.expired:
        if not auto_refresh or not creds.refresh_token:
            _update_persisted(
                integration_id,
                state=STATE_AUTH_EXPIRED,
                verified=False,
                detail="Access token expired and no valid refresh token is available.",
                error="Authentication expired — please reconnect your Google account.",
                last_checked=_now_iso(),
            )
            raise PermissionError("Authentication expired — please reconnect your Google account.")
        try:
            creds.refresh(Request())
            refreshed = json.loads(creds.to_json())
            _vault.save_secret(integration_id, refreshed)
        except RefreshError as exc:
            _update_persisted(
                integration_id,
                state=STATE_AUTH_EXPIRED,
                verified=False,
                detail="Google rejected the refresh token (revoked or expired).",
                error=f"Token refresh failed: {exc}",
                last_checked=_now_iso(),
            )
            raise PermissionError(f"Authentication expired: {exc}") from exc
    if not creds.valid:
        _update_persisted(
            integration_id,
            state=STATE_AUTH_EXPIRED,
            verified=False,
            detail="Stored credentials are invalid.",
            error="Credentials invalid — please reconnect.",
            last_checked=_now_iso(),
        )
        raise PermissionError("Stored Google credentials are invalid. Please reconnect.")
    return creds


def connect_google(integration_id: str, timeout_seconds: int = 120) -> dict[str, Any]:
    """Run official Google OAuth 2.0 Desktop flow (PKCE + state), save to vault, and verify live."""
    if integration_id not in INTEGRATIONS_META or INTEGRATIONS_META[integration_id]["kind"] != "google_oauth":
        raise ValueError(f"{integration_id} is not a Google OAuth integration.")

    if _is_test_mock_enabled() and integration_id in _MOCK_HANDLERS:
        res = _MOCK_HANDLERS[integration_id]("connect")
        return res

    client_path = find_google_oauth_client()
    if client_path is None:
        return _update_persisted(
            integration_id,
            state=STATE_NOT_CONFIGURED,
            verified=False,
            detail="Google OAuth Desktop Client JSON not found.",
            error="Configure config/credentials_google.json or import a Google OAuth client JSON first.",
            last_checked=_now_iso(),
        )

    _update_persisted(
        integration_id,
        state=STATE_CONNECTING,
        verified=False,
        detail="Waiting for Google sign-in and consent in browser…",
        error="",
    )

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        return _update_persisted(
            integration_id,
            state=STATE_CONNECTION_ERROR,
            verified=False,
            detail="google-auth-oauthlib is not installed.",
            error=str(exc),
            last_checked=_now_iso(),
        )

    scopes = INTEGRATIONS_META[integration_id]["scopes"]
    state_nonce = secrets.token_urlsafe(32)
    try:
        client_cfg = json.loads(client_path.read_text(encoding="utf-8"))
        flow = InstalledAppFlow.from_client_config(
            client_cfg,
            scopes=scopes,
            autogenerate_code_verifier=True,
        )
        creds = flow.run_local_server(
            host="localhost",
            port=0,
            access_type="offline",
            prompt="consent",
            include_granted_scopes="true",
            state=state_nonce,
            timeout_seconds=timeout_seconds,
            success_message=(
                "JARVIS authorization complete. You can close this browser tab and return to JARVIS."
            ),
        )
        token_dict = json.loads(creds.to_json())
        _vault.save_secret(integration_id, token_dict)
        if integration_id == "google_drive":
            # Keep drive_sync compatibility path synced only if directory exists,
            # while vault remains authoritative.
            try:
                tp = _base_dir() / "config" / "drive_token.json"
                tp.parent.mkdir(parents=True, exist_ok=True)
                tp.write_text(json.dumps(token_dict), encoding="utf-8")
            except OSError:
                pass
    except Exception as exc:
        msg = str(exc)
        st = STATE_PERMISSION_REQUIRED if ("access_denied" in msg.lower() or "403" in msg) else STATE_CONNECTION_ERROR
        return _update_persisted(
            integration_id,
            state=st,
            verified=False,
            detail="Google OAuth flow did not complete.",
            error=msg[:280],
            last_checked=_now_iso(),
        )

    # Mandatory live API verification before reporting Connected
    return test_connection(integration_id)


def disconnect(integration_id: str) -> dict[str, Any]:
    """Revoke tokens where applicable, wipe encrypted vault entry, and mark Disconnected."""
    if integration_id not in INTEGRATIONS_META:
        raise ValueError(f"Unknown integration: {integration_id}")

    if _is_test_mock_enabled() and integration_id in _MOCK_HANDLERS:
        res = _MOCK_HANDLERS[integration_id]("disconnect")
        return res

    meta = INTEGRATIONS_META[integration_id]
    secret = _vault.load_secret(integration_id)
    if meta["kind"] == "google_oauth" and secret:
        tok = secret.get("refresh_token") or secret.get("token")
        if tok:
            try:
                import requests
                requests.post(
                    "https://oauth2.googleapis.com/revoke",
                    params={"token": tok},
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=8,
                )
            except Exception:
                pass

    _vault.delete_secret(integration_id)
    if integration_id == "google_drive":
        legacy = _base_dir() / "config" / "drive_token.json"
        try:
            if legacy.exists():
                legacy.unlink()
        except OSError:
            pass

    configured, missing_msg = _has_config_for(integration_id)
    return _update_persisted(
        integration_id,
        state=STATE_DISCONNECTED if configured else STATE_NOT_CONFIGURED,
        verified=False,
        account="",
        detail="Disconnected and stored credentials removed." if configured else missing_msg,
        error="" if configured else missing_msg,
        last_checked=_now_iso(),
        permissions=[],
    )


# ── Real API Verification (Test Connection) ───────────────────────────────────

def _classify_http_failure(integration_id: str, status_code: int, body: str) -> tuple[str, str]:
    low = body.lower()
    if status_code == 401 or "invalid_grant" in low or "invalid authentication" in low or "expired" in low:
        return STATE_AUTH_EXPIRED, f"HTTP {status_code}: Authentication expired or revoked. Reconnect required."
    if status_code == 403 or "insufficient" in low or "permission" in low or "accessnotconfigured" in low:
        return STATE_PERMISSION_REQUIRED, f"HTTP {status_code}: Missing API permissions or API not enabled in Cloud Console."
    return STATE_CONNECTION_ERROR, f"HTTP {status_code}: {body[:220]}"


def test_connection(integration_id: str) -> dict[str, Any]:
    """Perform a real, harmless live API verification call and update connection state."""
    if integration_id not in INTEGRATIONS_META:
        raise ValueError(f"Unknown integration: {integration_id}")

    if _is_test_mock_enabled() and integration_id in _MOCK_HANDLERS:
        return _MOCK_HANDLERS[integration_id]("test")

    configured, missing_msg = _has_config_for(integration_id)
    if not configured:
        return _update_persisted(
            integration_id,
            state=STATE_NOT_CONFIGURED,
            verified=False,
            detail=missing_msg,
            error=missing_msg,
            last_checked=_now_iso(),
        )

    if not _has_token_for(integration_id):
        return _update_persisted(
            integration_id,
            state=STATE_DISCONNECTED,
            verified=False,
            detail="No authenticated account credentials stored.",
            error="Not authenticated yet. Click Connect first.",
            last_checked=_now_iso(),
        )

    if integration_id == "gmail":
        return _test_gmail()
    if integration_id == "google_drive":
        return _test_drive()
    if integration_id == "calendar":
        return _test_calendar()
    if integration_id == "whatsapp":
        return _test_whatsapp()
    raise ValueError(f"Unsupported integration: {integration_id}")


def verify_all_saved_async(on_each: Any | None = None) -> threading.Thread:
    """Verify any integration that has saved credentials in the background without blocking startup."""
    def _worker() -> None:
        for iid in INTEGRATIONS_META:
            try:
                configured, _ = _has_config_for(iid)
                if configured and _has_token_for(iid):
                    st = test_connection(iid)
                else:
                    st = get_status(iid)
                if callable(on_each):
                    on_each(st)
            except Exception:
                pass

    t = threading.Thread(target=_worker, daemon=True, name="jarvis-integration-verify")
    t.start()
    return t


def _test_gmail() -> dict[str, Any]:
    import requests
    try:
        creds = _load_google_credentials("gmail")
    except PermissionError as exc:
        return get_status("gmail") if get_status("gmail")["state"] == STATE_AUTH_EXPIRED else _update_persisted(
            "gmail", state=STATE_AUTH_EXPIRED, verified=False,
            detail="Gmail authentication required.", error=str(exc), last_checked=_now_iso(),
        )
    except Exception as exc:
        return _update_persisted(
            "gmail", state=STATE_CONNECTION_ERROR, verified=False,
            detail="Failed loading Gmail credentials.", error=str(exc), last_checked=_now_iso(),
        )

    try:
        resp = requests.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=12,
        )
        if resp.status_code == 200:
            data = resp.json()
            email = str(data.get("emailAddress") or "")
            total = data.get("messagesTotal")
            scopes = list(creds.scopes or INTEGRATIONS_META["gmail"]["scopes"])
            return _update_persisted(
                "gmail",
                state=STATE_CONNECTED,
                verified=True,
                account=email,
                detail=f"Verified Gmail API access for {email} ({total} messages)." if email else "Verified Gmail API.",
                error="",
                last_checked=_now_iso(),
                permissions=scopes,
            )
        st, err = _classify_http_failure("gmail", resp.status_code, resp.text)
        return _update_persisted(
            "gmail", state=st, verified=False, detail="Gmail API verification failed.",
            error=err, last_checked=_now_iso(),
        )
    except Exception as exc:
        return _update_persisted(
            "gmail", state=STATE_CONNECTION_ERROR, verified=False,
            detail="Could not reach Gmail API.", error=str(exc), last_checked=_now_iso(),
        )


def _test_drive() -> dict[str, Any]:
    import requests
    try:
        creds = _load_google_credentials("google_drive")
    except PermissionError as exc:
        return get_status("google_drive") if get_status("google_drive")["state"] == STATE_AUTH_EXPIRED else _update_persisted(
            "google_drive", state=STATE_AUTH_EXPIRED, verified=False,
            detail="Google Drive authentication required.", error=str(exc), last_checked=_now_iso(),
        )
    except Exception as exc:
        return _update_persisted(
            "google_drive", state=STATE_CONNECTION_ERROR, verified=False,
            detail="Failed loading Drive credentials.", error=str(exc), last_checked=_now_iso(),
        )

    try:
        resp = requests.get(
            "https://www.googleapis.com/drive/v3/about",
            params={"fields": "user(emailAddress,displayName),storageQuota(usage,limit)"},
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=12,
        )
        if resp.status_code == 200:
            data = resp.json()
            user = data.get("user") or {}
            email = str(user.get("emailAddress") or user.get("displayName") or "")
            scopes = list(creds.scopes or INTEGRATIONS_META["google_drive"]["scopes"])
            return _update_persisted(
                "google_drive",
                state=STATE_CONNECTED,
                verified=True,
                account=email,
                detail=f"Verified Drive read-only access for {email}." if email else "Verified Google Drive API.",
                error="",
                last_checked=_now_iso(),
                permissions=scopes,
            )
        st, err = _classify_http_failure("google_drive", resp.status_code, resp.text)
        return _update_persisted(
            "google_drive", state=st, verified=False, detail="Google Drive API verification failed.",
            error=err, last_checked=_now_iso(),
        )
    except Exception as exc:
        return _update_persisted(
            "google_drive", state=STATE_CONNECTION_ERROR, verified=False,
            detail="Could not reach Google Drive API.", error=str(exc), last_checked=_now_iso(),
        )


def _test_calendar() -> dict[str, Any]:
    import requests
    try:
        creds = _load_google_credentials("calendar")
    except PermissionError as exc:
        return get_status("calendar") if get_status("calendar")["state"] == STATE_AUTH_EXPIRED else _update_persisted(
            "calendar", state=STATE_AUTH_EXPIRED, verified=False,
            detail="Calendar authentication required.", error=str(exc), last_checked=_now_iso(),
        )
    except Exception as exc:
        return _update_persisted(
            "calendar", state=STATE_CONNECTION_ERROR, verified=False,
            detail="Failed loading Calendar credentials.", error=str(exc), last_checked=_now_iso(),
        )

    try:
        resp = requests.get(
            "https://www.googleapis.com/calendar/v3/calendars/primary",
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=12,
        )
        if resp.status_code == 200:
            data = resp.json()
            cal_id = str(data.get("id") or "primary")
            tz = str(data.get("timeZone") or "")
            scopes = list(creds.scopes or INTEGRATIONS_META["calendar"]["scopes"])
            return _update_persisted(
                "calendar",
                state=STATE_CONNECTED,
                verified=True,
                account=cal_id,
                detail=f"Verified primary calendar ({cal_id}, {tz}).",
                error="",
                last_checked=_now_iso(),
                permissions=scopes,
            )
        st, err = _classify_http_failure("calendar", resp.status_code, resp.text)
        return _update_persisted(
            "calendar", state=st, verified=False, detail="Google Calendar API verification failed.",
            error=err, last_checked=_now_iso(),
        )
    except Exception as exc:
        return _update_persisted(
            "calendar", state=STATE_CONNECTION_ERROR, verified=False,
            detail="Could not reach Google Calendar API.", error=str(exc), last_checked=_now_iso(),
        )


def _test_whatsapp() -> dict[str, Any]:
    import requests

    cfg = config_manager.get_plugin_config("whatsapp")
    secret = _vault.load_secret("whatsapp") or {}
    phone_id = str(cfg.get("phone_number_id") or os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or "").strip()
    token = str(secret.get("access_token") or os.environ.get("WHATSAPP_ACCESS_TOKEN") or "").strip()
    if not phone_id or not token:
        return _update_persisted(
            "whatsapp",
            state=STATE_NOT_CONFIGURED,
            verified=False,
            detail="Missing WhatsApp Business Phone Number ID or Access Token.",
            error="Enter your Meta Business Phone Number ID and Access Token in Configure.",
            last_checked=_now_iso(),
        )

    try:
        resp = requests.get(
            f"https://graph.facebook.com/v20.0/{phone_id}",
            params={"fields": "display_phone_number,verified_name,quality_rating"},
            headers={"Authorization": f"Bearer {token}"},
            timeout=12,
        )
        if resp.status_code == 200:
            data = resp.json()
            disp = str(data.get("display_phone_number") or phone_id)
            vname = str(data.get("verified_name") or "Business Account")
            qual = str(data.get("quality_rating") or "")
            return _update_persisted(
                "whatsapp",
                state=STATE_CONNECTED,
                verified=True,
                account=f"{vname} ({disp})",
                detail=f"Verified Meta Cloud API ({vname}, {disp}" + (f", quality {qual})" if qual else ")"),
                error="",
                last_checked=_now_iso(),
                permissions=["whatsapp_business_messaging"],
            )

        err_msg = resp.text
        err_code = None
        try:
            err_obj = resp.json().get("error") or {}
            err_msg = str(err_obj.get("message") or resp.text)
            err_code = err_obj.get("code")
        except Exception:
            pass

        if resp.status_code == 401 or err_code == 190:
            st = STATE_AUTH_EXPIRED
        elif resp.status_code == 403 or err_code in (10, 200):
            st = STATE_PERMISSION_REQUIRED
        else:
            st = STATE_CONNECTION_ERROR
        return _update_persisted(
            "whatsapp",
            state=st,
            verified=False,
            detail="WhatsApp Cloud API verification failed.",
            error=f"Meta API ({resp.status_code}): {err_msg[:220]}",
            last_checked=_now_iso(),
        )
    except Exception as exc:
        return _update_persisted(
            "whatsapp",
            state=STATE_CONNECTION_ERROR,
            verified=False,
            detail="Could not reach Meta Graph API.",
            error=str(exc),
            last_checked=_now_iso(),
        )


# ── Real Feature Operations (Gmail, Drive, Calendar, WhatsApp) ───────────────

def _decode_b64url(data: str) -> str:
    if not data:
        return ""
    pad = "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(data + pad).decode("utf-8", errors="replace")
    except Exception:
        return ""


def _extract_gmail_body(payload: dict[str, Any]) -> str:
    if not isinstance(payload, dict):
        return ""
    mime = str(payload.get("mimeType") or "")
    body_data = (payload.get("body") or {}).get("data")
    if mime == "text/plain" and body_data:
        return _decode_b64url(body_data)
    for part in payload.get("parts") or []:
        txt = _extract_gmail_body(part)
        if txt:
            return txt
    if body_data:
        return _decode_b64url(body_data)
    return ""


def gmail_list_messages(query: str = "is:unread", max_results: int = 10) -> list[dict[str, Any]]:
    import requests

    creds = _load_google_credentials("gmail")
    headers = {"Authorization": f"Bearer {creds.token}"}
    resp = requests.get(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages",
        params={"q": query, "maxResults": max(1, min(25, int(max_results)))},
        headers=headers,
        timeout=15,
    )
    if resp.status_code != 200:
        st, err = _classify_http_failure("gmail", resp.status_code, resp.text)
        _update_persisted("gmail", state=st, verified=False, error=err, last_checked=_now_iso())
        raise RuntimeError(err)

    items = resp.json().get("messages") or []
    out: list[dict[str, Any]] = []
    for item in items:
        mid = item.get("id")
        if not mid:
            continue
        m_resp = requests.get(
            f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}",
            params={"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]},
            headers=headers,
            timeout=12,
        )
        if m_resp.status_code != 200:
            continue
        mdata = m_resp.json()
        hdrs = {
            h.get("name", "").lower(): h.get("value", "")
            for h in (mdata.get("payload") or {}).get("headers") or []
        }
        out.append({
            "id": mid,
            "threadId": mdata.get("threadId", ""),
            "from": hdrs.get("from", ""),
            "subject": hdrs.get("subject", "(no subject)"),
            "date": hdrs.get("date", ""),
            "snippet": mdata.get("snippet", ""),
        })
    return out


def gmail_read_message(message_id: str) -> dict[str, Any]:
    import requests

    creds = _load_google_credentials("gmail")
    resp = requests.get(
        f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{message_id}",
        params={"format": "full"},
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=15,
    )
    if resp.status_code != 200:
        st, err = _classify_http_failure("gmail", resp.status_code, resp.text)
        _update_persisted("gmail", state=st, verified=False, error=err, last_checked=_now_iso())
        raise RuntimeError(err)

    mdata = resp.json()
    hdrs = {
        h.get("name", "").lower(): h.get("value", "")
        for h in (mdata.get("payload") or {}).get("headers") or []
    }
    return {
        "id": mdata.get("id", message_id),
        "threadId": mdata.get("threadId", ""),
        "from": hdrs.get("from", ""),
        "to": hdrs.get("to", ""),
        "subject": hdrs.get("subject", "(no subject)"),
        "date": hdrs.get("date", ""),
        "snippet": mdata.get("snippet", ""),
        "body": _extract_gmail_body(mdata.get("payload") or {})[:8000],
    }


def gmail_create_draft(to: str, subject: str, body: str, thread_id: str = "") -> dict[str, Any]:
    import requests

    creds = _load_google_credentials("gmail")
    mime = MIMEText(body)
    mime["to"] = to
    mime["subject"] = subject
    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
    msg_obj: dict[str, Any] = {"raw": raw}
    if thread_id:
        msg_obj["threadId"] = thread_id

    resp = requests.post(
        "https://gmail.googleapis.com/gmail/v1/users/me/drafts",
        headers={"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json"},
        json={"message": msg_obj},
        timeout=15,
    )
    if resp.status_code not in (200, 201):
        st, err = _classify_http_failure("gmail", resp.status_code, resp.text)
        _update_persisted("gmail", state=st, verified=False, error=err, last_checked=_now_iso())
        raise RuntimeError(err)
    return resp.json()


def gmail_send_message(to: str, subject: str, body: str) -> dict[str, Any]:
    import requests

    creds = _load_google_credentials("gmail")
    mime = MIMEText(body)
    mime["to"] = to
    mime["subject"] = subject
    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode()
    resp = requests.post(
        "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
        headers={"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json"},
        json={"raw": raw},
        timeout=20,
    )
    if resp.status_code != 200:
        st, err = _classify_http_failure("gmail", resp.status_code, resp.text)
        _update_persisted("gmail", state=st, verified=False, error=err, last_checked=_now_iso())
        raise RuntimeError(err)
    return resp.json()


def calendar_list_events(days_ahead: int = 7, max_results: int = 15) -> list[dict[str, Any]]:
    import requests

    creds = _load_google_credentials("calendar")
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=max(1, min(90, int(days_ahead))))
    resp = requests.get(
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
        params={
            "timeMin": now.isoformat(),
            "timeMax": end.isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": max(1, min(50, int(max_results))),
        },
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=15,
    )
    if resp.status_code != 200:
        st, err = _classify_http_failure("calendar", resp.status_code, resp.text)
        _update_persisted("calendar", state=st, verified=False, error=err, last_checked=_now_iso())
        raise RuntimeError(err)

    events = []
    for ev in resp.json().get("items") or []:
        start = ev.get("start") or {}
        end_o = ev.get("end") or {}
        events.append({
            "id": ev.get("id", ""),
            "summary": ev.get("summary", "(untitled event)"),
            "start": start.get("dateTime") or start.get("date") or "",
            "end": end_o.get("dateTime") or end_o.get("date") or "",
            "location": ev.get("location", ""),
            "description": ev.get("description", ""),
            "htmlLink": ev.get("htmlLink", ""),
        })

    _update_persisted(
        "calendar",
        state=STATE_CONNECTED,
        verified=True,
        last_sync=_now_iso(),
        last_checked=_now_iso(),
        detail=f"Synced {len(events)} upcoming event(s).",
        error="",
    )
    return events


def calendar_create_event(
    title: str,
    start_iso: str,
    end_iso: str = "",
    description: str = "",
    reminder_minutes: int | None = 15,
) -> dict[str, Any]:
    import requests

    creds = _load_google_credentials("calendar")
    if not end_iso:
        try:
            dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
            end_iso = (dt + timedelta(hours=1)).isoformat()
        except Exception:
            end_iso = start_iso

    def _time_obj(iso_s: str) -> dict[str, str]:
        if "T" in iso_s:
            has_tz = iso_s.endswith("Z") or "+" in iso_s[10:] or "-" in iso_s[10:]
            return {"dateTime": iso_s} if has_tz else {"dateTime": iso_s, "timeZone": "UTC"}
        return {"date": iso_s}

    payload: dict[str, Any] = {
        "summary": title,
        "description": description or "",
        "start": _time_obj(start_iso),
        "end": _time_obj(end_iso),
    }
    if reminder_minutes is not None and reminder_minutes >= 0:
        payload["reminders"] = {
            "useDefault": False,
            "overrides": [{"method": "popup", "minutes": int(reminder_minutes)}],
        }

    resp = requests.post(
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
        headers={"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json"},
        json=payload,
        timeout=20,
    )
    if resp.status_code not in (200, 201):
        st, err = _classify_http_failure("calendar", resp.status_code, resp.text)
        _update_persisted("calendar", state=st, verified=False, error=err, last_checked=_now_iso())
        raise RuntimeError(err)
    return resp.json()


def drive_list_folders(max_results: int = 25) -> list[dict[str, str]]:
    """List actual folders from the user's Google Drive for UI folder selection."""
    import requests

    creds = _load_google_credentials("google_drive")
    resp = requests.get(
        "https://www.googleapis.com/drive/v3/files",
        params={
            "q": "mimeType = 'application/vnd.google-apps.folder' and trashed = false",
            "fields": "files(id,name,modifiedTime)",
            "orderBy": "modifiedTime desc",
            "pageSize": max(1, min(100, int(max_results))),
        },
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=15,
    )
    if resp.status_code != 200:
        st, err = _classify_http_failure("google_drive", resp.status_code, resp.text)
        _update_persisted("google_drive", state=st, verified=False, error=err, last_checked=_now_iso())
        raise RuntimeError(err)
    return [
        {"id": f["id"], "name": f.get("name", f["id"]), "modifiedTime": f.get("modifiedTime", "")}
        for f in (resp.json().get("files") or [])
        if f.get("id")
    ]


def record_drive_sync_result(ok: bool, summary: str, error: str = "") -> dict[str, Any]:
    if ok:
        return _update_persisted(
            "google_drive",
            state=STATE_CONNECTED,
            verified=True,
            detail=summary,
            error="",
            last_sync=_now_iso(),
            last_checked=_now_iso(),
        )
    low = error.lower()
    if "403" in low or "permission" in low or "insufficient" in low:
        st = STATE_PERMISSION_REQUIRED
    elif "expired" in low or "401" in low or "reconnect" in low:
        st = STATE_AUTH_EXPIRED
    else:
        st = STATE_CONNECTION_ERROR
    return _update_persisted(
        "google_drive",
        state=st,
        verified=False,
        detail="Drive synchronization failed.",
        error=error[:280],
        last_checked=_now_iso(),
    )


def whatsapp_configure(
    *,
    app_id: str = "",
    phone_number_id: str = "",
    waba_id: str = "",
    access_token: str = "",
    verify_token: str = "",
    app_secret: str = "",
    webhook_url: str = "",
    default_phone: str = "",
) -> dict[str, Any]:
    """Save WhatsApp Business Cloud API config; secrets go only to encrypted vault."""
    cfg_patch = {
        "app_id": app_id.strip(),
        "phone_number_id": phone_number_id.strip(),
        "waba_id": waba_id.strip(),
        "webhook_url": webhook_url.strip(),
        "default_phone": default_phone.strip(),
    }
    config_manager.save_plugin_config("whatsapp", cfg_patch)

    existing_sec = _vault.load_secret("whatsapp") or {}
    if access_token.strip():
        existing_sec["access_token"] = access_token.strip()
    if verify_token.strip():
        existing_sec["verify_token"] = verify_token.strip()
    if app_secret.strip():
        existing_sec["app_secret"] = app_secret.strip()
    if existing_sec:
        _vault.save_secret("whatsapp", existing_sec)

    configured, missing_msg = _has_config_for("whatsapp")
    if not configured:
        return _update_persisted(
            "whatsapp",
            state=STATE_NOT_CONFIGURED,
            verified=False,
            detail=missing_msg,
            error=missing_msg,
        )
    return _update_persisted(
        "whatsapp",
        state=STATE_DISCONNECTED,
        verified=False,
        detail="Configuration saved. Click Test Connection to verify with Meta Cloud API.",
        error="",
    )


def whatsapp_send_message(phone: str, message: str) -> dict[str, Any]:
    """Send a real WhatsApp text message via official Meta Graph Cloud API."""
    import requests

    cfg = config_manager.get_plugin_config("whatsapp")
    secret = _vault.load_secret("whatsapp") or {}
    phone_id = str(cfg.get("phone_number_id") or os.environ.get("WHATSAPP_PHONE_NUMBER_ID") or "").strip()
    token = str(secret.get("access_token") or os.environ.get("WHATSAPP_ACCESS_TOKEN") or "").strip()
    if not phone_id or not token:
        raise PermissionError("WhatsApp Cloud API is not configured.")

    clean_to = "".join(ch for ch in phone if ch.isdigit())
    if not clean_to or len(clean_to) < 7 or len(clean_to) > 15:
        raise ValueError(
            "Invalid recipient phone number. Provide an international number with country code (7-15 digits)."
        )

    try:
        resp = requests.post(
            f"https://graph.facebook.com/v20.0/{phone_id}/messages",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={
                "messaging_product": "whatsapp",
                "to": clean_to,
                "type": "text",
                "text": {"preview_url": False, "body": message},
            },
            timeout=20,
        )
    except requests.exceptions.Timeout as exc:
        raise RuntimeError("WhatsApp Cloud API request timed out after 20s.") from exc
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError("No internet connectivity or unable to reach graph.facebook.com.") from exc
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"WhatsApp Cloud API network error: {exc}") from exc

    if resp.status_code not in (200, 201):
        st, err = _classify_http_failure("whatsapp", resp.status_code, resp.text)
        _update_persisted("whatsapp", state=st, verified=False, error=err, last_checked=_now_iso())
        raise RuntimeError(err)
    return resp.json()


def whatsapp_verify_webhook(mode: str, token: str, challenge: str) -> tuple[bool, str]:
    """Verify Meta webhook subscription GET challenge."""
    secret = _vault.load_secret("whatsapp") or {}
    expected = str(secret.get("verify_token") or os.environ.get("WHATSAPP_WEBHOOK_VERIFY_TOKEN") or "").strip()
    if mode == "subscribe" and expected and hmac.compare_digest(token, expected):
        return True, challenge
    return False, "Webhook verification token mismatch."


def whatsapp_verify_signature(raw_body: bytes, signature_header: str) -> bool:
    """Validate X-Hub-Signature-256 header when Meta App Secret is configured."""
    secret = _vault.load_secret("whatsapp") or {}
    app_secret = str(secret.get("app_secret") or os.environ.get("WHATSAPP_APP_SECRET") or "").strip()
    if not app_secret:
        return False
    expected = "sha256=" + hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header or "")


def whatsapp_parse_webhook(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Extract inbound WhatsApp messages from a verified Cloud API webhook payload."""
    events: list[dict[str, str]] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            val = change.get("value") or {}
            for msg in val.get("messages") or []:
                events.append({
                    "id": str(msg.get("id") or ""),
                    "from": str(msg.get("from") or ""),
                    "timestamp": str(msg.get("timestamp") or ""),
                    "type": str(msg.get("type") or ""),
                    "text": str((msg.get("text") or {}).get("body") or ""),
                })
    return events
