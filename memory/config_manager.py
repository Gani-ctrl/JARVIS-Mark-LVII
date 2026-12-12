import json
import os
import re
import sys
from pathlib import Path


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        from core.paths import get_data_dir
        return get_data_dir()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR    = get_base_dir()
CONFIG_DIR  = BASE_DIR / "config"
CONFIG_FILE = CONFIG_DIR / "api_keys.json"
SECRETS_DIR = CONFIG_DIR / "secrets"

_DEFAULT_CONFIG_DIR  = CONFIG_DIR
_DEFAULT_SECRETS_DIR = SECRETS_DIR


def _secrets_dir() -> Path:
    if SECRETS_DIR != _DEFAULT_SECRETS_DIR:
        return SECRETS_DIR
    if CONFIG_DIR != _DEFAULT_CONFIG_DIR:
        return CONFIG_DIR / "secrets"
    return get_base_dir() / "config" / "secrets"


def ensure_config_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def config_exists() -> bool:
    return CONFIG_FILE.exists() or _gemini_secret_exists()


# ── Encrypted Windows DPAPI / Fernet Credential Storage ──────────────────────

class _SecretVault:
    """Stores an API key encrypted at rest under Windows DPAPI or Fernet."""

    def __init__(self, secret_name: str, description: str) -> None:
        self._name = secret_name
        self._description = description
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
            raw_k = kpath.read_bytes().strip()
        else:
            raw_k = Fernet.generate_key()
            kpath.write_bytes(raw_k)
            if os.name != "nt":
                try:
                    os.chmod(kpath, 0o600)
                except OSError:
                    pass
        return Fernet(raw_k)

    def _paths(self) -> tuple[Path, Path]:
        sdir = _secrets_dir()
        return sdir / f"{self._name}.dpapi", sdir / f"{self._name}.enc"

    def save(self, api_key: str) -> None:
        sdir = _secrets_dir()
        sdir.mkdir(parents=True, exist_ok=True)
        dp, ep = self._paths()
        raw = api_key.strip().encode("utf-8")
        if self._dpapi is not None:
            blob = self._dpapi.CryptProtectData(raw, self._description, None, None, None, 0)
            dp.write_bytes(blob)
            if ep.exists():
                ep.unlink(missing_ok=True)
        else:
            token = self._fernet().encrypt(raw)
            ep.write_bytes(token)
            if os.name != "nt":
                try:
                    os.chmod(ep, 0o600)
                except OSError:
                    pass

    def load(self) -> str | None:
        dp, ep = self._paths()
        try:
            if self._dpapi is not None and dp.exists():
                _, plain = self._dpapi.CryptUnprotectData(dp.read_bytes(), None, None, None, 0)
                val = plain.decode("utf-8").strip()
                return val or None
            if ep.exists():
                plain = self._fernet().decrypt(ep.read_bytes())
                val = plain.decode("utf-8").strip()
                return val or None
        except Exception:
            return None
        return None

    def delete(self) -> None:
        dp, ep = self._paths()
        for p in (dp, ep):
            try:
                if p.exists():
                    p.unlink()
            except OSError:
                pass

    def exists(self) -> bool:
        dp, ep = self._paths()
        return dp.is_file() or ep.is_file()


class _GeminiVault(_SecretVault):
    """Stores the user's Gemini API key encrypted at rest under Windows DPAPI."""

    def __init__(self) -> None:
        super().__init__("gemini", "JARVIS:gemini_api_key")


_gemini_vault = _GeminiVault()
_openrouter_vault = _SecretVault("openrouter", "JARVIS:openrouter_api_key")


def _gemini_secret_exists() -> bool:
    return _gemini_vault.exists()


def gemini_vault_backend() -> str:
    return _gemini_vault.backend_name()


def openrouter_vault_backend() -> str:
    return _openrouter_vault.backend_name()


_OPENROUTER_KEY_RE = re.compile(r"sk-or-v1-[A-Za-z0-9_-]{6,}")
_BEARER_KEY_RE = re.compile(r"(?i)(Bearer\s+)sk-or-[A-Za-z0-9_-]{4,}")


def mask_api_key(api_key: str | None) -> str:
    """Return a masked display representation of an API key; never returns the full secret."""
    clean = (api_key or "").strip()
    if not clean:
        return ""
    if len(clean) <= 10:
        return "•" * len(clean)
    return f"{clean[:6]}...{clean[-4:]}"


def scrub_secret(text: str, secret: str | None = None) -> str:
    """Redact any explicit secret or OpenRouter key pattern from logs and error messages."""
    out = str(text or "")
    clean = (secret or "").strip()
    if clean:
        out = out.replace(clean, "[REDACTED]")
    out = _OPENROUTER_KEY_RE.sub("[REDACTED]", out)
    out = _BEARER_KEY_RE.sub(r"\1[REDACTED]", out)
    return out


def save_api_keys(gemini_api_key: str) -> None:
    """Encrypt and store the user's Gemini API key, stripping any plaintext copy from JSON."""
    clean = (gemini_api_key or "").strip()
    if not clean:
        delete_gemini_key()
        return

    _gemini_vault.save(clean)

    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data.pop("gemini_api_key", None)
    data.setdefault("os_system", "windows" if os.name == "nt" else sys.platform)
    CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def delete_gemini_key() -> None:
    """Safely remove stored Gemini API key from secure vault and JSON."""
    _gemini_vault.delete()
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "gemini_api_key" in data:
                data.pop("gemini_api_key", None)
                CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass


def load_api_keys() -> dict:
    if not CONFIG_FILE.exists():
        return {}
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"Failed to load api_keys.json: {e}")
        return {}


def get_gemini_key() -> str | None:
    """Retrieve Gemini API key from DPAPI vault; migrates any legacy plaintext key once."""
    val = _gemini_vault.load()
    if val:
        return val
    legacy = str(load_api_keys().get("gemini_api_key") or "").strip()
    if legacy:
        save_api_keys(legacy)
        return legacy
    return None


def is_configured() -> bool:
    key = get_gemini_key()
    return bool(key and len(key.strip()) > 15)


def _strip_plaintext_openrouter_key(data: dict) -> bool:
    """Remove any plaintext OpenRouter API key from parsed api_keys.json dict.

    Returns True when any field was removed so callers only rewrite on change.
    """
    changed = False
    if "openrouter_api_key" in data:
        data.pop("openrouter_api_key", None)
        changed = True
    prov = data.get("providers")
    if isinstance(prov, dict):
        creds = prov.get("creds")
        if isinstance(creds, dict):
            or_cfg = creds.get("openrouter")
            if isinstance(or_cfg, dict) and "api_key" in or_cfg:
                or_cfg.pop("api_key", None)
                changed = True
    return changed


def save_openrouter_key(api_key: str) -> None:
    """Encrypt and store the user's OpenRouter API key, stripping any plaintext copy from JSON."""
    clean = (api_key or "").strip()
    if not clean:
        delete_openrouter_key()
        return

    _openrouter_vault.save(clean)

    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}
    _strip_plaintext_openrouter_key(data)
    data.setdefault("os_system", "windows" if os.name == "nt" else sys.platform)
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


def delete_openrouter_key() -> None:
    """Safely remove stored OpenRouter API key from the encrypted vault and JSON."""
    _openrouter_vault.delete()
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and _strip_plaintext_openrouter_key(data):
                CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")
        except Exception:
            pass


def has_openrouter_vault_key() -> bool:
    return _openrouter_vault.exists()


def get_openrouter_key() -> str | None:
    """Retrieve OpenRouter API key from encrypted vault; migrates legacy plaintext or reads env fallback."""
    val = _openrouter_vault.load()
    if val:
        return val
    cfg = load_api_keys()
    legacy = str(cfg.get("openrouter_api_key") or "").strip()
    if not legacy:
        prov = cfg.get("providers")
        creds = prov.get("creds") if isinstance(prov, dict) else None
        or_cfg = creds.get("openrouter") if isinstance(creds, dict) else None
        if isinstance(or_cfg, dict):
            legacy = str(or_cfg.get("api_key") or "").strip()
    if legacy:
        save_openrouter_key(legacy)
        return legacy
    env_key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    return env_key or None


def is_openrouter_configured() -> bool:
    key = get_openrouter_key()
    return bool(key and len(key.strip()) >= 8)


def is_any_engine_configured() -> bool:
    """True when Gemini is configured OR pipeline mode has a configured LLM."""
    if is_configured():
        return True
    if get_provider_mode() == PROVIDER_MODE_PIPELINE:
        llm = str(get_pipeline().get("llm") or "").strip()
        if not llm:
            return False
        if llm == "openrouter":
            return is_openrouter_configured()
        return True
    return False


def verify_openrouter_api_key(
    api_key: str,
    timeout: float = 12.0,
    base_url: str = "https://openrouter.ai/api/v1",
) -> tuple[str, bool, str]:
    """Safely validate an OpenRouter API key via GET /api/v1/key without leaking secrets.

    Returns (status_label, ok, detail_message).
    """
    clean = (api_key or "").strip()
    if not clean:
        return "Invalid API Key.", False, "Please enter an OpenRouter API key."

    root = (base_url or "https://openrouter.ai/api/v1").strip().rstrip("/")
    headers = {
        "Authorization": f"Bearer {clean}",
        "HTTP-Referer": "https://github.com/mohitraj8503/JARVIS-Mark-LVII",
        "X-Title": "JARVIS Mark LVII",
    }

    try:
        import httpx

        with httpx.Client(timeout=timeout) as client:
            resp = client.get(f"{root}/key", headers=headers)
    except Exception as exc:
        msg = scrub_secret(str(exc), clean)
        low = msg.lower()
        if any(k in low for k in ("timeout", "timed out")):
            return "Network Timeout.", False, "Timed out contacting OpenRouter API."
        return "Network Error.", False, "Could not reach OpenRouter API. Check your internet connection."

    status = resp.status_code
    if status == 200:
        try:
            payload = resp.json()
        except Exception:
            return "Unexpected Response.", False, "OpenRouter returned a malformed key verification response."
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
            return "Unexpected Response.", False, "OpenRouter key response is missing expected metadata."
        info = payload["data"]
        if info.get("disabled") is True:
            return "API Key Disabled.", False, "This OpenRouter API key is disabled."
        details: list[str] = []
        label = str(info.get("label") or info.get("name") or "").strip()
        if label:
            details.append(f"key: {scrub_secret(label, clean)}")
        rem = info.get("limit_remaining")
        if isinstance(rem, (int, float)):
            details.append(f"remaining limit: ${rem:.2f}")
        elif info.get("is_free_tier"):
            details.append("free tier")
        suffix = f" ({', '.join(details)})" if details else ""
        return "Connected Successfully.", True, f"Authenticated with OpenRouter{suffix}."

    if status == 401:
        return "Invalid API Key.", False, "OpenRouter rejected this API key. Check your key at openrouter.ai/keys."
    if status == 403:
        return "API Access Restricted.", False, "OpenRouter denied access for this key (403 Forbidden)."
    if status == 402:
        return "Insufficient Credits.", False, "OpenRouter account or key has insufficient credits (402)."
    if status == 429:
        return "Rate Limited.", False, "OpenRouter rate limit reached (429). Try again shortly."
    if status >= 500:
        return "Service Unavailable.", False, f"OpenRouter service is temporarily unavailable (HTTP {status})."
    detail = scrub_secret((resp.text or "")[:160], clean)
    return "Verification Failed.", False, f"OpenRouter returned HTTP {status}{': ' + detail if detail else '.'}"


def verify_gemini_api_key(api_key: str) -> tuple[str, bool, str]:
    """Perform a harmless live Gemini API request to verify key validity without leaking secrets.

    Returns (status_label, ok, detail_message).
    """
    clean = (api_key or "").strip()
    if not clean:
        return "Invalid API Key.", False, "Please enter a Gemini API key."

    def _scrub(text: str) -> str:
        return text.replace(clean, "[REDACTED]") if clean else text

    try:
        from google import genai
        from google.genai import types as gtypes

        client = genai.Client(
            api_key=clean,
            http_options=gtypes.HttpOptions(timeout=12_000),
        )
        pager = client.models.list(config={"page_size": 1})
        # Iterate at most 1 item to confirm actual authenticated API access
        model_name = ""
        for m in pager:
            model_name = str(getattr(m, "name", "") or "")
            break
        suffix = f" ({model_name.split('/')[-1]} reachable)" if model_name else ""
        return "Connected Successfully.", True, f"Authenticated with Google Gemini API{suffix}."
    except Exception as exc:
        msg = _scrub(str(exc))
        low = msg.lower()
        if any(k in low for k in ("api_key_invalid", "api key not valid", "invalid api key", "401", "unauthenticated")):
            return "Invalid API Key.", False, "Google Gemini rejected this API key. Check it in Google AI Studio."
        if any(k in low for k in ("permission_denied", "403", "restricted", "referrer", "blocked")):
            return "API Access Restricted.", False, "This key lacks access or is restricted by API/IP rules."
        if any(k in low for k in ("resource_exhausted", "429", "quota", "billing")):
            return "Quota or Billing Issue.", False, "Gemini quota limit or billing issue detected for this key."
        if any(k in low for k in ("503", "500", "unavailable", "overloaded")):
            return "Service Unavailable.", False, "Google Gemini service is temporarily unavailable."
        if any(k in low for k in ("timeout", "timed out", "getaddrinfo", "connection", "network", "dns", "ssl")):
            return "Network Error.", False, "Could not reach Google Gemini API. Check your internet connection."
        return "Invalid API Key.", False, f"Verification failed: {msg[:180]}"


def get_assistant_name() -> str:
    """Return the configured assistant name, or 'JARVIS' if not set."""
    return load_api_keys().get("assistant_name", "JARVIS") or "JARVIS"


def get_user_name() -> str:
    """Return the configured user name for addressing."""
    return load_api_keys().get("user_name", "")


def save_assistant_config(assistant_name: str, user_name: str) -> None:
    """Persist assistant name and user name to config."""
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data["assistant_name"] = assistant_name.strip() or "JARVIS"
    data["user_name"] = user_name.strip()
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


# ── Assistant voice ──────────────────────────────────────────────────────────
# Gemini Live prebuilt voices. Names are proper nouns — identical in every
# language, so this list is safe to show verbatim in any locale.
AVAILABLE_VOICES = ["Charon", "Puck", "Kore", "Fenrir", "Aoede"]
DEFAULT_VOICE    = "Charon"


def get_voice() -> str:
    """Return the configured Live voice, falling back to the default if unset
    or if the stored value is not a voice we recognise."""
    v = load_api_keys().get("voice_name", DEFAULT_VOICE) or DEFAULT_VOICE
    return v if v in AVAILABLE_VOICES else DEFAULT_VOICE


def save_voice(voice_name: str) -> None:
    """Persist the chosen Live voice. Unknown names collapse to the default so a
    bad value can never reach the API and break the session."""
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    v = (voice_name or "").strip()
    data["voice_name"] = v if v in AVAILABLE_VOICES else DEFAULT_VOICE
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


def get_wake_word_enabled() -> bool:
    """Whether local wake-word gating is on (assistant sleeps until 'Hey Jarvis')."""
    return load_api_keys().get("wake_word_enabled", False)


def save_wake_word_enabled(enabled: bool) -> None:
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data["wake_word_enabled"] = bool(enabled)
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


def get_push_to_talk_enabled() -> bool:
    """Hold-a-key-to-speak. When on, the mic is closed unless the chord is held."""
    return load_api_keys().get("push_to_talk_enabled", False)


def save_push_to_talk_enabled(enabled: bool) -> None:
    _save_flag("push_to_talk_enabled", enabled)


HUD_STYLES = ("face", "core")


def get_hud_style() -> str:
    """Which centrepiece the HUD draws: the animated head, or the reactor core.

    Taste, not capability — both render in the same software painter and cost
    about the same. Defaults to the head because that is what MARK LIV shipped
    with; anyone who preferred the older look can switch back in ⚙ and the
    choice survives a restart.
    """
    v = str(load_api_keys().get("hud_style", "face")).strip().lower()
    return v if v in HUD_STYLES else "face"


def save_hud_style(style: str) -> None:
    s = str(style or "").strip().lower()
    _save_flag("hud_style", s if s in HUD_STYLES else "face")


# ── Live-session tuning ──────────────────────────────────────────────────────
# Everything here is optional and has a working default, so an untouched
# config behaves exactly like a configured one. Each value is also a way out:
# if a future model dislikes one of these, set it back and nothing else changes.

def get_thinking_enabled() -> bool:
    """Whether the Live model may spend tokens thinking before it answers.

    Off by default. A voice assistant is judged on how fast it starts talking,
    and the reasoning that actually needs deliberation in this app is delegated
    to the planning tools, which run on a separate non-Live model.
    """
    return bool(load_api_keys().get("thinking_enabled", False))


def save_thinking_enabled(enabled: bool) -> None:
    _save_flag("thinking_enabled", enabled)


def get_turn_tuning() -> dict:
    """How eagerly the server decides you have stopped speaking.

    OFF by default, and that default was earned. Cutting turns shorter looks
    like a free speed win and is not: proactive audio has to judge whether an
    utterance was even addressed to the assistant, and a turn clipped early
    gives it less to judge, so it stays quiet — and the reply to your first
    sentence only arrives once your second one has given it enough context.
    That reads as the assistant being a turn behind, which is far worse than
    the fraction of a second the tuning saves.

    Turn it on with "turn_tuning": {"enabled": true} if your own microphone and
    speaking pace suit it. `silence_ms` is the one that is felt: the pause the
    server sits through before accepting your turn is over.
    """
    cfg = load_api_keys().get("turn_tuning")
    cfg = cfg if isinstance(cfg, dict) else {}

    def _int(key, default, lo, hi):
        try:
            return max(lo, min(hi, int(cfg.get(key, default))))
        except (TypeError, ValueError):
            return default

    return {
        "enabled":    bool(cfg.get("enabled", False)),
        "silence_ms": _int("silence_ms", 550, 200, 3000),
        "prefix_ms":  _int("prefix_ms", 150, 0, 1000),
        # "high" = quicker to decide speech has ended.
        "end_sensitivity":   str(cfg.get("end_sensitivity", "high")).lower(),
        "start_sensitivity": str(cfg.get("start_sensitivity", "default")).lower(),
    }


def save_turn_tuning(values: dict) -> None:
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    cur = data.get("turn_tuning")
    cur = dict(cur) if isinstance(cur, dict) else {}
    cur.update(values or {})
    data["turn_tuning"] = cur
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


def get_proactive_audio_enabled() -> bool:
    """Whether the model gets to decide an utterance was not aimed at it and
    stay quiet.

    On by default — it is what stops the assistant answering the room. But it
    is also the first thing to switch off if replies ever seem to arrive a turn
    late: what looks like lag is usually the model having judged your previous
    sentence as not addressed to it, and only changing its mind once the next
    one arrives.
    """
    return bool(load_api_keys().get("proactive_audio", True))


def save_proactive_audio_enabled(enabled: bool) -> None:
    _save_flag("proactive_audio", enabled)


MEDIA_RESOLUTIONS = ("default", "low", "medium", "high")


def get_media_resolution() -> str:
    """How finely the model tokenises the screenshots and camera frames it is
    sent. 'medium' keeps on-screen text readable at a fraction of the tokens a
    full-resolution frame costs; 'low' is cheaper still but starts losing small
    text, which is most of what screen captures are for."""
    v = str(load_api_keys().get("media_resolution", "medium")).strip().lower()
    return v if v in MEDIA_RESOLUTIONS else "medium"


def save_media_resolution(value: str) -> None:
    v = str(value or "").strip().lower()
    _save_flag("media_resolution", v if v in MEDIA_RESOLUTIONS else "medium")


def _save_flag(key: str, value) -> None:
    """Read-modify-write one key without disturbing the rest of the config."""
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data[key] = bool(value) if isinstance(value, bool) else value
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


def get_brief_enabled() -> bool:
    return bool(load_api_keys().get("morning_brief_enabled", False))


def save_brief_enabled(enabled: bool) -> None:
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data["morning_brief_enabled"] = enabled
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


# ── Audio devices ────────────────────────────────────────────────────────────
# Stored as device NAMES, not sounddevice indices. Indices shift every time a
# USB device is plugged in or removed, so a saved index silently starts pointing
# at a different microphone. The empty string means "system default", which is
# both the factory setting and what an unresolvable saved device falls back to —
# so unplugging a headset degrades to the built-in speakers instead of crashing.

def _patch_config(**fields) -> None:
    """Read-modify-write one or more keys in api_keys.json.

    Every setter in this file open-coded this. Collapsing it here means a new
    setting is one line, and there is one place where a corrupt config file is
    handled instead of nine."""
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data.update(fields)
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


def get_input_device() -> str:
    """Microphone device name, or '' for the system default."""
    return (load_api_keys().get("input_device", "") or "").strip()


def save_input_device(name: str) -> None:
    _patch_config(input_device=(name or "").strip())


def get_output_device() -> str:
    """Speaker device name, or '' for the system default."""
    return (load_api_keys().get("output_device", "") or "").strip()


def save_output_device(name: str) -> None:
    _patch_config(output_device=(name or "").strip())


def get_plugin_enabled(plugin_name: str) -> bool:
    """Plugins are enabled by default the moment they're discovered (opt-out model)."""
    return load_api_keys().get("plugins_enabled", {}).get(plugin_name, True)


# ── Per-plugin settings ("tokens" / connection details) ───────────────────────
# Generic store so a plugin can declare its own config fields (PLUGIN_SETTINGS)
# and the settings UI renders + persists them WITHOUT any core edit — keeping the
# drop-in model intact. Values live under plugin_config[<namespace>][<key>].
# A namespace defaults to the plugin name, but a suite of plugins (e.g. the
# several printer plugins) can share ONE namespace.
def get_plugin_config(namespace: str) -> dict:
    """All stored values for a namespace (empty dict if none set yet)."""
    cfg = load_api_keys().get("plugin_config")
    val = cfg.get(namespace) if isinstance(cfg, dict) else None
    return dict(val) if isinstance(val, dict) else {}


def get_plugin_setting(namespace: str, key: str, default=None):
    """A single value from a namespace, or `default` if unset."""
    return get_plugin_config(namespace).get(key, default)


def save_plugin_config(namespace: str, values: dict) -> None:
    """Merge `values` into a namespace's stored config (read-modify-write, like
    every other helper here). Only the provided keys are touched."""
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    pc = data.get("plugin_config")
    if not isinstance(pc, dict):
        pc = {}
    cur = pc.get(namespace)
    if not isinstance(cur, dict):
        cur = {}
    cur.update(values)
    pc[namespace] = cur
    data["plugin_config"] = pc
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


def save_plugin_enabled(plugin_name: str, enabled: bool) -> None:
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    plugins_cfg = data.get("plugins_enabled")
    if not isinstance(plugins_cfg, dict):
        plugins_cfg = {}
    plugins_cfg[plugin_name] = enabled
    data["plugins_enabled"] = plugins_cfg
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")

# ── Providers: local STT/LLM/TTS and non-Gemini APIs ─────────────────────────
# Stored here rather than in a file of their own, for the same reason plugin
# settings are: one config to back up, one already in .gitignore, one place a
# user knows to look.
#
# The important property is what happens when nobody has configured anything.
# `get_provider_mode()` returns "gemini" on a config that has never heard of
# providers, and every caller checks that BEFORE importing the providers
# package — so an ordinary install never executes a line of it. This is the
# whole basis of the claim that the folder costs nothing when unused.
PROVIDER_MODE_GEMINI = "gemini"      # the conversation runs on the Live API
PROVIDER_MODE_PIPELINE = "pipeline"  # STT -> LLM -> TTS, assembled from providers


def get_providers() -> dict:
    """The whole providers block, or an empty dict."""
    val = load_api_keys().get("providers")
    return dict(val) if isinstance(val, dict) else {}


def get_provider_mode() -> str:
    """Which engine holds the conversation. Defaults to Gemini Live."""
    mode = str(get_providers().get("mode", "") or "").strip().lower()
    return mode if mode in (PROVIDER_MODE_GEMINI, PROVIDER_MODE_PIPELINE) \
        else PROVIDER_MODE_GEMINI


def get_provider_config(provider_id: str) -> dict:
    """Stored settings for one provider — address, model, key, limits."""
    creds = get_providers().get("creds")
    val = creds.get(provider_id) if isinstance(creds, dict) else None
    return dict(val) if isinstance(val, dict) else {}


def get_pipeline() -> dict:
    """Which provider fills each slot of the pipeline engine."""
    val = get_providers().get("pipeline")
    return dict(val) if isinstance(val, dict) else {}


def get_sidecar_provider() -> str:
    """The provider id used for one-shot calls when Gemini cannot answer them,
    or '' for none.

    Separate from the conversation on purpose: these are different jobs with
    different failure modes. Gemini's Live quota and its text quota are separate
    pools, and on the free tier it is the text pool that runs out first — which
    kills document reading, screen reasoning and code generation while the
    conversation carries on. Being able to point only those at another model,
    without changing the voice at all, is the cheapest useful thing this whole
    folder does.
    """
    return str(get_providers().get("sidecar", "") or "").strip()


def _patch_providers(**fields) -> None:
    p = get_providers()
    p.update(fields)
    _patch_config(providers=p)


def save_provider_mode(mode: str) -> None:
    mode = (mode or "").strip().lower()
    _patch_providers(mode=mode if mode in (PROVIDER_MODE_GEMINI,
                                           PROVIDER_MODE_PIPELINE)
                     else PROVIDER_MODE_GEMINI)


def save_provider_config(provider_id: str, values: dict) -> None:
    """Merge settings for one provider. Only the given keys are touched, so the
    panel can save one field without reading and rewriting the rest."""
    clean_vals = dict(values or {})
    if provider_id == "openrouter" and "api_key" in clean_vals:
        raw_key = str(clean_vals.pop("api_key") or "").strip()
        if raw_key:
            save_openrouter_key(raw_key)
    p = get_providers()
    creds = p.get("creds")
    if not isinstance(creds, dict):
        creds = {}
    cur = creds.get(provider_id)
    cur = dict(cur) if isinstance(cur, dict) else {}
    cur.update(clean_vals)
    if provider_id == "openrouter":
        cur.pop("api_key", None)
    creds[provider_id] = cur
    p["creds"] = creds
    _patch_config(providers=p)


def save_pipeline(stt: str = None, llm: str = None, tts: str = None) -> None:
    """Set one or more pipeline slots. `None` leaves a slot alone; '' clears it."""
    p = get_providers()
    pipe = p.get("pipeline")
    pipe = dict(pipe) if isinstance(pipe, dict) else {}
    for slot, value in (("stt", stt), ("llm", llm), ("tts", tts)):
        if value is not None:
            pipe[slot] = str(value).strip()
    p["pipeline"] = pipe
    _patch_config(providers=p)


def save_sidecar_provider(provider_id: str) -> None:
    _patch_providers(sidecar=(provider_id or "").strip())


def get_sidecar_first() -> bool:
    """Whether the side-call provider is tried BEFORE Gemini rather than after.

    Off by default: measured in core/gemini.py, the Gemini rungs answer a short
    request in well under a second, and a local model on ordinary hardware does
    not. On means something specific — 'I would rather this stayed on my
    machine, and I accept it being slower' — so it is a choice someone makes,
    never a default they inherit.
    """
    return bool(get_providers().get("sidecar_first", False))


def save_sidecar_first(enabled: bool) -> None:
    _patch_providers(sidecar_first=bool(enabled))


def save_providers(mode: str = None, pipeline: dict = None, creds: dict = None,
                   sidecar: str = None, sidecar_first: bool = None) -> None:
    """Write the whole providers block in ONE file write.

    The settings panel used to call five setters in a row — one per provider's
    credentials, then the mode, then the pipeline, then the two side-call
    keys — and every one of them was a separate read-modify-write of
    api_keys.json. Five reads and five writes of the same file, in sequence,
    while the panel's own APPLY was already triggering a reconnect that makes
    main.py write to it too. Any interleaving loses whichever key was written
    first, and the one people noticed was the mode: set MY OWN SETUP, save,
    reopen, and it says Gemini again.

    `None` leaves a section alone; `creds` is merged per provider so a panel
    that only edited one does not have to send the others.
    """
    ensure_config_dir()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}

    block = data.get("providers")
    block = dict(block) if isinstance(block, dict) else {}

    if mode is not None:
        m = str(mode).strip().lower()
        block["mode"] = m if m in (PROVIDER_MODE_GEMINI,
                                   PROVIDER_MODE_PIPELINE) else PROVIDER_MODE_GEMINI
    if pipeline is not None:
        current = block.get("pipeline")
        current = dict(current) if isinstance(current, dict) else {}
        current.update({k: str(v or "").strip() for k, v in pipeline.items()})
        block["pipeline"] = current
    if creds is not None:
        store = block.get("creds")
        store = dict(store) if isinstance(store, dict) else {}
        for pid, values in (creds or {}).items():
            clean_vals = dict(values or {})
            if pid == "openrouter" and "api_key" in clean_vals:
                raw_key = str(clean_vals.pop("api_key") or "").strip()
                if raw_key:
                    _openrouter_vault.save(raw_key)
            one = store.get(pid)
            one = dict(one) if isinstance(one, dict) else {}
            one.update(clean_vals)
            if pid == "openrouter":
                one.pop("api_key", None)
            store[pid] = one
        block["creds"] = store
    if sidecar is not None:
        block["sidecar"] = str(sidecar or "").strip()
    if sidecar_first is not None:
        block["sidecar_first"] = bool(sidecar_first)

    data["providers"] = block
    _strip_plaintext_openrouter_key(data)
    CONFIG_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")


def get_ui_color(default: str = "#7770ea") -> str:
    """Return the persisted holographic accent hex color, or `default`."""
    raw = str(load_api_keys().get("ui_color") or "").strip()
    if raw.startswith("#") and len(raw) == 7:
        try:
            int(raw[1:], 16)
            return raw.lower()
        except ValueError:
            pass
    return default.lower()


def save_ui_color(hex_color: str) -> None:
    """Persist the chosen holographic accent color safely via _patch_config."""
    val = str(hex_color or "").strip().lower()
    if val and val.startswith("#") and len(val) == 7:
        try:
            int(val[1:], 16)
        except ValueError:
            return
    else:
        val = ""
    _patch_config(ui_color=val)

