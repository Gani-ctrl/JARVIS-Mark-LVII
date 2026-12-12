"""OpenRouter LLM provider — dynamic model discovery, SSE streaming, and automatic fallback.

Uses OpenRouter's official v1 API (https://openrouter.ai/api/v1):
  - GET  /key          Safe key validation (read-only)
  - GET  /models/user  Key-scoped model catalog (falls back to GET /models)
  - POST /chat/completions  Sync and streaming SSE chat completions + tool calls

Heavy HTTP imports (`httpx`) are deferred to runtime helpers / class init so
importing or discovering this module costs nothing until OpenRouter is used.
"""
from __future__ import annotations

import base64
from importlib.util import find_spec
import json
import re
import time
from typing import Any, AsyncIterator, Callable, Optional

from memory.config_manager import (
    get_gemini_key,
    get_openrouter_key,
    get_provider_config,
    scrub_secret,
)
from .base import DEFAULT_CAPS, Field, FunctionCall
from .llm_openai import OpenAICompatLLM, _ToolCallBuffer, _int_or, _terse

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_REFERER = "https://github.com/mohitraj8503/JARVIS-Mark-LVII"
OPENROUTER_TITLE = "JARVIS Mark LVII"

_NON_RETRYABLE_STATUS = frozenset({400, 401, 402, 403, 422})
_RETRYABLE_STATUS = frozenset({404, 408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524, 525, 526, 529})
_LEADING_STATUS_RE = re.compile(r"^(\d{3})(?:\s+|$)")
_HTTP_STATUS_PREFIX_RE = re.compile(
    r"(?<![\w:.-])(?:HTTP(?:/[12](?:\.\d)?)?\s+|status(?:\s+code|_code)?[:=\s]+|error\s+code[:=\s]+)(\d{3})(?!\d)",
    re.IGNORECASE,
)

# In-memory model catalog cache per base URL: base -> (monotonic_ts, [model_dict, ...])
_MODEL_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_MODEL_CACHE_TTL_S = 300.0


class OpenRouterError(RuntimeError):
    """Structured OpenRouter failure indicating retry/fallback eligibility."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str = "error",
        retryable: bool = False,
        model: str = "",
        partial: bool = False,
        provider_name: str = "openrouter",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.retryable = retryable
        self.model = model
        self.partial = partial
        self.provider_name = provider_name


def _normalise_base(url: str) -> str:
    clean = (url or OPENROUTER_BASE_URL).strip().rstrip("/")
    return clean or OPENROUTER_BASE_URL


def _openrouter_headers(api_key: str, referer: str = "", title: str = "") -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "HTTP-Referer": (referer or OPENROUTER_REFERER).strip(),
        "X-Title": (title or OPENROUTER_TITLE).strip(),
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def classify_http_error(
    status_code: int | None,
    body_text: str,
    model: str = "",
    secret: str = "",
) -> OpenRouterError:
    """Classify an HTTP or mid-stream JSON error into retryable vs permanent."""
    detail = scrub_secret(_terse(body_text or ""), secret)
    code_int: int | None = None
    try:
        if status_code is not None:
            code_int = int(status_code)
    except (TypeError, ValueError):
        code_int = None

    # Extract nested OpenRouter error.code if status wasn't supplied or is generic
    if body_text:
        try:
            obj = json.loads(body_text)
            if isinstance(obj, dict):
                err = obj.get("error", obj)
                if isinstance(err, dict):
                    if code_int is None and err.get("code") is not None:
                        try:
                            code_int = int(err["code"])
                        except (TypeError, ValueError):
                            pass
                    if err.get("message"):
                        detail = scrub_secret(_terse(str(err["message"])), secret)
        except Exception:
            pass

    model_tag = f" for '{model}'" if model else ""

    if code_int == 401:
        return OpenRouterError(
            f"401 Unauthorized: OpenRouter rejected the API key{model_tag}. {detail}".strip(),
            status_code=401, code="auth", retryable=False, model=model,
        )
    if code_int == 403:
        return OpenRouterError(
            f"403 Forbidden: OpenRouter denied access{model_tag}. {detail}".strip(),
            status_code=403, code="forbidden", retryable=False, model=model,
        )
    if code_int == 402:
        return OpenRouterError(
            f"402 Payment Required: insufficient OpenRouter credits{model_tag}. {detail}".strip(),
            status_code=402, code="insufficient_credits", retryable=False, model=model,
        )
    if code_int in (400, 422):
        return OpenRouterError(
            f"{code_int} Invalid Request{model_tag}: {detail or 'malformed request'}",
            status_code=code_int, code="bad_request", retryable=False, model=model,
        )
    if code_int == 404:
        return OpenRouterError(
            f"404 Model Unavailable{model_tag}: {detail or 'model or endpoint not found'}",
            status_code=404, code="model_unavailable", retryable=True, model=model,
        )
    if code_int == 408:
        return OpenRouterError(
            f"408 Request Timeout{model_tag}: {detail or 'upstream timed out'}",
            status_code=408, code="timeout", retryable=True, model=model,
        )
    if code_int == 429:
        return OpenRouterError(
            f"429 Rate Limit{model_tag}: {detail or 'too many requests'}",
            status_code=429, code="rate_limit", retryable=True, model=model,
        )
    if code_int is not None and (code_int in _RETRYABLE_STATUS or code_int >= 500):
        return OpenRouterError(
            f"{code_int} Service Unavailable{model_tag}: {detail or 'temporary upstream error'}",
            status_code=code_int, code="server_error", retryable=True, model=model,
        )

    return OpenRouterError(
        f"HTTP {code_int or 'error'}{model_tag}: {detail or 'request failed'}",
        status_code=code_int,
        code="error",
        retryable=code_int not in _NON_RETRYABLE_STATUS if code_int is not None else False,
        model=model,
    )


def _extract_http_status(exc: Exception, msg: str) -> int | None:
    """Extract an HTTP status code only from structured fields or explicit status tokens."""
    resp = getattr(exc, "response", None)
    if resp is not None:
        val = getattr(resp, "status_code", None)
        if isinstance(val, int) and 100 <= val < 600:
            return val
    for attr in ("status_code", "status", "code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int) and 400 <= val < 600:
            return val

    lead = _LEADING_STATUS_RE.match(msg)
    if lead:
        code = int(lead.group(1))
        if 400 <= code < 600:
            return code

    pref = _HTTP_STATUS_PREFIX_RE.search(msg)
    if pref:
        code = int(pref.group(1))
        if 400 <= code < 600:
            return code
    return None


def classify_exception(exc: Exception, model: str = "", secret: str = "") -> OpenRouterError:
    """Normalise transport / timeout / parsing exceptions into OpenRouterError."""
    if isinstance(exc, OpenRouterError):
        return exc

    msg = scrub_secret(" ".join(str(exc).split()), secret) or type(exc).__name__
    low = msg.lower()
    name = type(exc).__name__.lower()

    status = _extract_http_status(exc, msg)
    if status is not None and (status in _NON_RETRYABLE_STATUS or status in _RETRYABLE_STATUS or status >= 500):
        resp = getattr(exc, "response", None)
        body = ""
        if resp is not None:
            try:
                body = getattr(resp, "text", "") or ""
            except Exception:
                body = ""
        return classify_http_error(status, body or msg, model=model, secret=secret)

    if "timeout" in name or "timed out" in low or "deadline" in low:
        return OpenRouterError(
            f"OpenRouter request timed out for '{model or 'model'}': {msg}",
            code="timeout", retryable=True, model=model,
        )
    if any(k in name for k in ("connect", "network", "protocol", "readerror", "writeerror")) or any(
        k in low for k in ("connection", "getaddrinfo", "dns", "reset by peer", "eof", "ssl")
    ):
        return OpenRouterError(
            f"OpenRouter network error for '{model or 'model'}': {msg}",
            code="network", retryable=True, model=model,
        )

    return OpenRouterError(
        f"OpenRouter error for '{model or 'model'}': {msg}",
        code="error", retryable=False, model=model,
    )


def _parse_model_entry(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    mid = str(raw.get("id") or "").strip()
    if not mid:
        return None
    name = str(raw.get("name") or mid).strip()
    arch = raw.get("architecture") if isinstance(raw.get("architecture"), dict) else {}
    in_mods = [str(m).lower() for m in (arch.get("input_modalities") or [])]
    modality = str(arch.get("modality") or "").lower()
    supports_vision = ("image" in in_mods) or ("image" in modality)

    supported_params = raw.get("supported_parameters")
    if isinstance(supported_params, list):
        supports_tools = "tools" in [str(p).lower() for p in supported_params]
    else:
        supports_tools = True

    pricing = raw.get("pricing") if isinstance(raw.get("pricing"), dict) else {}
    is_free = mid.endswith(":free") or (
        str(pricing.get("prompt", "")).strip() == "0"
        and str(pricing.get("completion", "")).strip() == "0"
    )

    ctx_len = raw.get("context_length")
    try:
        ctx_len = int(ctx_len) if ctx_len is not None else None
    except (TypeError, ValueError):
        ctx_len = None

    label = f"{name}  ({mid})" if name and name != mid else mid
    return {
        "id": mid,
        "name": name,
        "display_label": label,
        "context_length": ctx_len,
        "supports_vision": supports_vision,
        "supports_tools": supports_tools,
        "is_free": is_free,
    }


def discover_models(
    api_key: str = "",
    base_url: str = OPENROUTER_BASE_URL,
    timeout: float = 10.0,
    *,
    user_filtered: bool = True,
    use_cache: bool = False,
) -> list[dict[str, Any]]:
    """Fetch available OpenRouter models dynamically via GET /models/user or /models."""
    import httpx

    base = _normalise_base(base_url)
    key = (api_key or "").strip()

    if use_cache and base in _MODEL_CACHE:
        ts, cached = _MODEL_CACHE[base]
        if (time.monotonic() - ts) < _MODEL_CACHE_TTL_S and cached:
            return [dict(m) for m in cached]

    headers = _openrouter_headers(key)
    endpoints = [f"{base}/models/user", f"{base}/models"] if (key and user_filtered) else [f"{base}/models"]

    last_err: Exception | None = None
    data: Any = None
    try:
        with httpx.Client(timeout=timeout) as cl:
            for idx, url in enumerate(endpoints):
                resp = cl.get(url, headers=headers)
                if resp.status_code in (404, 405) and idx + 1 < len(endpoints):
                    continue
                if resp.status_code >= 400:
                    raise classify_http_error(resp.status_code, resp.text, secret=key)
                try:
                    data = resp.json()
                except Exception as exc:
                    raise OpenRouterError(
                        "OpenRouter returned malformed JSON from the models endpoint.",
                        code="malformed_response", retryable=True,
                    ) from exc
                break
    except OpenRouterError:
        raise
    except Exception as exc:
        last_err = exc
        raise classify_exception(last_err, secret=key) from None

    rows = data.get("data") if isinstance(data, dict) else data
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        raise OpenRouterError(
            "OpenRouter models response had an unexpected structure.",
            code="malformed_response", retryable=True,
        )

    seen_ids: set[str] = set()
    parsed: list[dict[str, Any]] = []
    for row in rows:
        item = _parse_model_entry(row)
        if item and item["id"] not in seen_ids:
            seen_ids.add(item["id"])
            parsed.append(item)

    parsed.sort(key=lambda m: (m["name"].lower(), m["id"].lower()))
    if parsed:
        _MODEL_CACHE[base] = (time.monotonic(), [dict(m) for m in parsed])
    else:
        _MODEL_CACHE.pop(base, None)
    return parsed


def cached_model_info(model_id: str, base_url: str = OPENROUTER_BASE_URL) -> Optional[dict[str, Any]]:
    base = _normalise_base(base_url)
    entry = _MODEL_CACHE.get(base)
    if not entry:
        return None
    for m in entry[1]:
        if m.get("id") == model_id:
            return dict(m)
    return None


def clear_model_cache() -> None:
    _MODEL_CACHE.clear()


class OpenRouterLLM:
    """OpenRouter LLM provider supporting streaming, model discovery, and fallback."""

    def __init__(self, cfg: dict | None = None) -> None:
        import httpx

        cfg = cfg or {}
        self._httpx = httpx
        self.base = _normalise_base(str(cfg.get("base_url") or OPENROUTER_BASE_URL))
        self.model = str(cfg.get("model") or "").strip()
        self.fallback_model = str(cfg.get("fallback_model") or "").strip()
        self.fallback_provider = str(cfg.get("fallback_provider") or "none").strip().lower()
        self.fallback_provider_model = str(cfg.get("fallback_provider_model") or "").strip()
        self.key = str(cfg.get("api_key") or get_openrouter_key() or "").strip()
        self.timeout = float(cfg.get("timeout") or 60.0)
        self.referer = str(cfg.get("http_referer") or OPENROUTER_REFERER).strip()
        self.app_title = str(cfg.get("app_title") or OPENROUTER_TITLE).strip()
        self._log: Optional[Callable[[str], None]] = cfg.get("log") if callable(cfg.get("log")) else None

        self.last_model_used: str = ""
        self.last_provider_used: str = ""
        self.fallback_history: list[dict[str, str]] = []
        self.last_vision_conclusive: Optional[bool] = None

        max_tools = _int_or(cfg.get("max_tools"), None)
        max_chars = _int_or(cfg.get("max_tool_chars"), None)

        self.caps = dict(DEFAULT_CAPS)
        self.caps.update({
            "tools": bool(cfg.get("tools", True)),
            "tool_format": "openai",
            "vision": bool(cfg.get("vision", False)),
            "max_tools": max_tools,
            "max_tool_chars": max_chars,
        })

        self._vision_known = (
            str(cfg.get("vision_model") or "").strip()
            if cfg.get("vision_model") else ""
        )
        if self._vision_known and self._vision_known != self.model:
            self._vision_known = ""

    def __repr__(self) -> str:
        return f"OpenRouterLLM(model={self.model!r}, fallback_model={self.fallback_model!r}, base={self.base!r})"

    def _emit_log(self, msg: str) -> None:
        safe = scrub_secret(msg, self.key)
        print(f"[OpenRouter] {safe}")
        if self._log is not None:
            try:
                self._log(f"SYS: {safe}")
            except Exception:
                pass

    def _headers(self) -> dict[str, str]:
        return _openrouter_headers(self.key, self.referer, self.app_title)

    def _body(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        stream: bool,
        temperature: float | None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": stream,
        }
        if tools and self.caps["tools"]:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if temperature is not None:
            body["temperature"] = temperature
        return body

    @staticmethod
    def _resolve_ollama_cfg() -> dict[str, Any]:
        """Resolve local Ollama URL & model across both SettingsWorkspace ('ollama') and ProvidersOverlay ('openai_compat')."""
        compat = dict(get_provider_config("openai_compat") or {})
        ollama = dict(get_provider_config("ollama") or {})
        merged: dict[str, Any] = {}
        compat_url = str(compat.get("base_url") or "")
        is_compat_ollama = compat.get("catalog") == "ollama" or (
            compat
            and not compat.get("api_key")
            and compat.get("catalog") in ("", None)
            and (not compat_url or "11434" in compat_url or "localhost" in compat_url or "127.0.0.1" in compat_url)
        )
        if is_compat_ollama:
            merged.update(compat)
        for k, v in ollama.items():
            if v not in ("", None):
                merged[k] = v
        merged["base_url"] = str(merged.get("base_url") or "http://127.0.0.1:11434/v1").strip()
        return merged

    def _fallback_targets(self) -> list[tuple[str, str]]:
        """Ordered, finite, deduplicated list of (provider_kind, model_name) targets."""
        targets: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()

        def _add(kind: str, model_name: str) -> None:
            k = (kind, model_name.strip())
            if k[1] and k not in seen:
                seen.add(k)
                targets.append(k)

        _add("openrouter", self.model)
        if self.fallback_model:
            _add("openrouter", self.fallback_model)
        if self.fallback_provider == "ollama":
            oc_cfg = self._resolve_ollama_cfg()
            fb_m = self.fallback_provider_model or str(oc_cfg.get("model") or "qwen3:8b").strip()
            _add("ollama", fb_m)
        elif self.fallback_provider == "gemini":
            fb_m = self.fallback_provider_model or "gemini-2.5-flash"
            _add("gemini", fb_m)
        return targets

    # ── Model discovery ───────────────────────────────────────────────────────

    def model_details(self, timeout: float = 10.0) -> list[dict[str, Any]]:
        """Fetch full OpenRouter model metadata entries dynamically."""
        return discover_models(
            api_key=self.key,
            base_url=self.base,
            timeout=timeout,
            user_filtered=bool(self.key),
        )

    def models(self, timeout: float = 10.0) -> list[str]:
        """Return sorted model IDs offered by OpenRouter."""
        return [m["id"] for m in self.model_details(timeout=timeout)]

    def model_choices(self, timeout: float = 10.0) -> list[tuple[str, str]]:
        """Return [(model_id, display_label), ...] for UI selectors."""
        return [(m["id"], m["display_label"]) for m in self.model_details(timeout=timeout)]

    # ── Synchronous one-shot completion (core/gemini.py & core/tasks/brain.py) ─

    def _complete_openrouter_once(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        timeout: float,
        temperature: float | None,
    ) -> tuple[str, list[FunctionCall]]:
        if not self.key:
            raise OpenRouterError(
                "OpenRouter API key is missing.",
                status_code=401, code="auth", retryable=False, model=model,
            )
        if not model:
            raise OpenRouterError(
                "No OpenRouter model selected.",
                status_code=400, code="bad_request", retryable=False, model=model,
            )

        try:
            with self._httpx.Client(timeout=timeout) as cl:
                r = cl.post(
                    f"{self.base}/chat/completions",
                    headers=self._headers(),
                    json=self._body(model, messages, tools, False, temperature),
                )
        except Exception as exc:
            raise classify_exception(exc, model=model, secret=self.key) from None

        if r.status_code >= 400:
            raise classify_http_error(r.status_code, r.text, model=model, secret=self.key)

        try:
            data = r.json()
        except Exception:
            raise OpenRouterError(
                f"Malformed JSON response from OpenRouter for '{model}'.",
                code="malformed_response", retryable=True, model=model,
            )

        if not isinstance(data, dict):
            raise OpenRouterError(
                f"Unexpected response shape from OpenRouter for '{model}'.",
                code="malformed_response", retryable=True, model=model,
            )
        if data.get("error"):
            err = data["error"]
            code = err.get("code") if isinstance(err, dict) else None
            raise classify_http_error(code, json.dumps(data), model=model, secret=self.key)

        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise OpenRouterError(
                f"OpenRouter response for '{model}' contained no choices.",
                code="malformed_response", retryable=True, model=model,
            )
        choice = choices[0] or {}
        if isinstance(choice, dict) and choice.get("error"):
            err = choice["error"]
            code = err.get("code") if isinstance(err, dict) else None
            raise classify_http_error(code, json.dumps({"error": err}), model=model, secret=self.key)

        msg = choice.get("message") or {}
        text = msg.get("content") or ""
        buf = _ToolCallBuffer()
        buf.feed([{"index": i, **tc} for i, tc in enumerate(msg.get("tool_calls") or [])])
        return text, buf.drain()

    def _complete_fallback_provider(
        self,
        kind: str,
        model_name: str,
        messages: list[dict],
        tools: list[dict] | None,
        timeout: float,
        temperature: float | None,
    ) -> tuple[str, list[FunctionCall]]:
        if kind == "ollama":
            oc_cfg = self._resolve_ollama_cfg()
            oc_cfg["model"] = model_name
            llm = OpenAICompatLLM(oc_cfg)
            return llm.complete(messages, tools=tools, timeout=timeout, temperature=temperature)

        if kind == "gemini":
            g_key = get_gemini_key()
            if not g_key:
                raise OpenRouterError(
                    "Gemini fallback unavailable: no Gemini API key configured.",
                    status_code=401, code="auth", retryable=False,
                    model=model_name, provider_name="gemini",
                )
            return _gemini_complete(g_key, model_name, messages, tools, timeout, temperature)

        raise OpenRouterError(
            f"Unsupported fallback provider {kind!r}.",
            code="bad_request", retryable=False, model=model_name, provider_name=kind,
        )

    def complete(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        *,
        timeout: float | None = None,
        temperature: float | None = None,
    ) -> tuple[str, list[FunctionCall]]:
        """Run one completion, automatically falling back on retryable failures."""
        if not self.key:
            raise OpenRouterError(
                "OpenRouter API key is missing.",
                status_code=401, code="auth", retryable=False, model=self.model,
            )
        if not self.model:
            raise OpenRouterError(
                "No OpenRouter model selected.",
                status_code=400, code="bad_request", retryable=False, model="",
            )

        targets = self._fallback_targets()
        self.fallback_history = []
        eff_timeout = float(timeout or self.timeout)
        errors: list[str] = []

        for idx, (kind, model_name) in enumerate(targets):
            try:
                if kind == "openrouter":
                    res = self._complete_openrouter_once(
                        model_name, messages, tools, eff_timeout, temperature,
                    )
                else:
                    res = self._complete_fallback_provider(
                        kind, model_name, messages, tools, eff_timeout, temperature,
                    )
                self.last_provider_used = kind
                self.last_model_used = model_name
                return res
            except Exception as exc:
                err = exc if isinstance(exc, OpenRouterError) else classify_exception(
                    exc, model=model_name, secret=self.key,
                )
                errors.append(f"{kind}:{model_name} -> {err}")
                if not err.retryable or idx + 1 >= len(targets):
                    if len(errors) > 1:
                        raise OpenRouterError(
                            f"Primary and fallback models failed: {'; '.join(errors)}",
                            status_code=err.status_code,
                            code=err.code,
                            retryable=err.retryable,
                            model=model_name,
                            provider_name=kind,
                        ) from None
                    raise err from None

                nxt_kind, nxt_model = targets[idx + 1]
                notice = (
                    f"Model '{model_name}' failed ({err.code}); "
                    f"falling back to {nxt_kind} model '{nxt_model}'."
                )
                self.fallback_history.append({
                    "from_provider": kind,
                    "from_model": model_name,
                    "to_provider": nxt_kind,
                    "to_model": nxt_model,
                    "reason": str(err),
                })
                self._emit_log(notice)

        raise OpenRouterError(
            "No OpenRouter target succeeded.",
            code="error", retryable=False, model=self.model,
        )

    # ── Async real-time streaming (PipelineEngine) ────────────────────────────

    async def _stream_openrouter_once(
        self,
        model: str,
        messages: list[dict],
        tools: list[dict] | None,
        stream: bool,
        temperature: float | None,
    ) -> AsyncIterator[dict]:
        if not self.key:
            raise OpenRouterError(
                "OpenRouter API key is missing.",
                status_code=401, code="auth", retryable=False, model=model,
            )
        if not model:
            raise OpenRouterError(
                "No OpenRouter model selected.",
                status_code=400, code="bad_request", retryable=False, model=model,
            )

        body = self._body(model, messages, tools, stream, temperature)
        emitted_any = False

        try:
            async with self._httpx.AsyncClient(timeout=self.timeout) as cl:
                if not stream:
                    r = await cl.post(
                        f"{self.base}/chat/completions",
                        headers=self._headers(),
                        json=body,
                    )
                    if r.status_code >= 400:
                        raise classify_http_error(r.status_code, r.text, model=model, secret=self.key)
                    try:
                        data = r.json()
                    except Exception:
                        raise OpenRouterError(
                            f"Malformed JSON response from OpenRouter for '{model}'.",
                            code="malformed_response", retryable=True, model=model,
                        )
                    if isinstance(data, dict) and data.get("error"):
                        err = data["error"]
                        code = err.get("code") if isinstance(err, dict) else None
                        raise classify_http_error(code, json.dumps(data), model=model, secret=self.key)
                    msg = ((data.get("choices") or [{}])[0].get("message") or {})
                    if msg.get("content"):
                        emitted_any = True
                        yield {"text": msg["content"]}
                    if msg.get("tool_calls"):
                        buf = _ToolCallBuffer()
                        buf.feed([{"index": i, **tc} for i, tc in enumerate(msg["tool_calls"])])
                        calls = buf.drain()
                        if calls:
                            emitted_any = True
                            yield {"tool_calls": calls}
                    return

                buf = _ToolCallBuffer()
                saw_done = False
                saw_finish = False
                async with cl.stream(
                    "POST",
                    f"{self.base}/chat/completions",
                    headers=self._headers(),
                    json=body,
                ) as r:
                    if r.status_code >= 400:
                        raw_body = (await r.aread()).decode("utf-8", "replace")
                        raise classify_http_error(r.status_code, raw_body, model=model, secret=self.key)

                    async for line in r.aiter_lines():
                        if not line or line.startswith(":") or not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if not payload:
                            continue
                        if payload == "[DONE]":
                            saw_done = True
                            break
                        try:
                            chunk = json.loads(payload)
                        except Exception:
                            # Tolerate malformed keepalive / partial SSE comments
                            continue
                        if not isinstance(chunk, dict):
                            continue
                        if chunk.get("error"):
                            err = chunk["error"]
                            code = err.get("code") if isinstance(err, dict) else None
                            classified = classify_http_error(
                                code, json.dumps(chunk), model=model, secret=self.key,
                            )
                            if emitted_any:
                                classified = OpenRouterError(
                                    f"Stream interrupted mid-response: {classified}",
                                    status_code=classified.status_code,
                                    code="stream_interrupted",
                                    retryable=False,
                                    model=model,
                                    partial=True,
                                )
                            raise classified

                        choices = chunk.get("choices") or []
                        choice = choices[0] if choices and isinstance(choices[0], dict) else {}
                        if choice.get("error"):
                            err = choice["error"]
                            code = err.get("code") if isinstance(err, dict) else None
                            classified = classify_http_error(
                                code, json.dumps({"error": err}), model=model, secret=self.key,
                            )
                            if emitted_any:
                                classified = OpenRouterError(
                                    f"Stream interrupted mid-response: {classified}",
                                    status_code=classified.status_code,
                                    code="stream_interrupted",
                                    retryable=False,
                                    model=model,
                                    partial=True,
                                )
                            raise classified

                        delta = choice.get("delta") or {}
                        if isinstance(delta, dict):
                            if delta.get("content"):
                                emitted_any = True
                                yield {"text": delta["content"]}
                            if delta.get("tool_calls"):
                                buf.feed(delta["tool_calls"])

                        finish_reason = choice.get("finish_reason")
                        if finish_reason == "error":
                            raise OpenRouterError(
                                f"OpenRouter stream terminated with error for '{model}'.",
                                status_code=502,
                                code="stream_interrupted" if emitted_any else "server_error",
                                retryable=not emitted_any,
                                model=model,
                                partial=emitted_any,
                            )
                        if finish_reason:
                            saw_finish = True

                if not saw_done and not saw_finish:
                    if emitted_any:
                        raise OpenRouterError(
                            f"OpenRouter stream ended unexpectedly before completion for '{model}'.",
                            code="stream_interrupted",
                            retryable=False,
                            model=model,
                            partial=True,
                        )
                    calls = buf.drain()
                    if calls:
                        raise OpenRouterError(
                            f"OpenRouter stream ended unexpectedly before tool call completion for '{model}'.",
                            code="stream_interrupted",
                            retryable=True,
                            model=model,
                            partial=False,
                        )
                    # Empty stream (clean close with zero chunks) returns safely without raising
                    return

                calls = buf.drain()
                if calls:
                    emitted_any = True
                    yield {"tool_calls": calls}

        except OpenRouterError:
            raise
        except Exception as exc:
            classified = classify_exception(exc, model=model, secret=self.key)
            if emitted_any:
                raise OpenRouterError(
                    f"Connection interrupted mid-stream for '{model}': {classified}",
                    status_code=classified.status_code,
                    code="stream_interrupted",
                    retryable=False,
                    model=model,
                    partial=True,
                ) from None
            raise classified from None

    async def _stream_fallback_provider(
        self,
        kind: str,
        model_name: str,
        messages: list[dict],
        tools: list[dict] | None,
        stream: bool,
        temperature: float | None,
    ) -> AsyncIterator[dict]:
        if kind == "ollama":
            oc_cfg = self._resolve_ollama_cfg()
            oc_cfg["model"] = model_name
            llm = OpenAICompatLLM(oc_cfg)
            async for ev in llm.chat(messages, tools=tools, stream=stream, temperature=temperature):
                yield ev
            return

        if kind == "gemini":
            g_key = get_gemini_key()
            if not g_key:
                raise OpenRouterError(
                    "Gemini fallback unavailable: no Gemini API key configured.",
                    status_code=401, code="auth", retryable=False,
                    model=model_name, provider_name="gemini",
                )
            async for ev in _gemini_stream_async(
                g_key, model_name, messages, tools, self.timeout, temperature, stream=stream,
            ):
                yield ev
            return

        raise OpenRouterError(
            f"Unsupported fallback provider {kind!r}.",
            code="bad_request", retryable=False, model=model_name, provider_name=kind,
        )

    async def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        *,
        stream: bool = True,
        temperature: float | None = None,
    ) -> AsyncIterator[dict]:
        """Stream response events with automatic, non-duplicating fallback."""
        if not self.key:
            raise OpenRouterError(
                "OpenRouter API key is missing.",
                status_code=401, code="auth", retryable=False, model=self.model,
            )
        if not self.model:
            raise OpenRouterError(
                "No OpenRouter model selected.",
                status_code=400, code="bad_request", retryable=False, model="",
            )

        targets = self._fallback_targets()
        self.fallback_history = []
        errors: list[str] = []

        for idx, (kind, model_name) in enumerate(targets):
            emitted_for_target = False
            try:
                if idx > 0:
                    prev = self.fallback_history[-1]
                    yield {
                        "notice": (
                            f"Primary model '{prev['from_model']}' unavailable "
                            f"({prev['reason'][:90]}); using fallback '{model_name}'."
                        )
                    }

                stream_iter = (
                    self._stream_openrouter_once(model_name, messages, tools, stream, temperature)
                    if kind == "openrouter"
                    else self._stream_fallback_provider(
                        kind, model_name, messages, tools, stream, temperature,
                    )
                )
                async for ev in stream_iter:
                    if ev.get("text") or ev.get("tool_calls"):
                        emitted_for_target = True
                    yield ev

                self.last_provider_used = kind
                self.last_model_used = model_name
                return
            except Exception as exc:
                err = exc if isinstance(exc, OpenRouterError) else classify_exception(
                    exc, model=model_name, secret=self.key,
                )
                if emitted_for_target or err.partial:
                    # Never restart a partially displayed response on fallback (avoids duplicate output)
                    raise OpenRouterError(
                        str(err),
                        status_code=err.status_code,
                        code="stream_interrupted",
                        retryable=False,
                        model=model_name,
                        partial=True,
                        provider_name=kind,
                    ) from None

                errors.append(f"{kind}:{model_name} -> {err}")
                if not err.retryable or idx + 1 >= len(targets):
                    if len(errors) > 1:
                        raise OpenRouterError(
                            f"Primary and fallback models failed: {'; '.join(errors)}",
                            status_code=err.status_code,
                            code=err.code,
                            retryable=err.retryable,
                            model=model_name,
                            provider_name=kind,
                        ) from None
                    raise err from None

                nxt_kind, nxt_model = targets[idx + 1]
                notice = (
                    f"Model '{model_name}' failed ({err.code}); "
                    f"falling back to {nxt_kind} model '{nxt_model}'."
                )
                self.fallback_history.append({
                    "from_provider": kind,
                    "from_model": model_name,
                    "to_provider": nxt_kind,
                    "to_model": nxt_model,
                    "reason": str(err),
                })
                self._emit_log(notice)

    # ── Vision & probe ────────────────────────────────────────────────────────

    _PIXEL = OpenAICompatLLM._PIXEL

    def _probe_vision(self, timeout: float = 25.0) -> tuple[bool, bool]:
        """Probe image support, distinguishing unsupported vs inconclusive failures."""
        try:
            self._complete_openrouter_once(
                self.model,
                [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Reply with one word: ok"},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{self._PIXEL}"}},
                    ],
                }],
                None,
                timeout,
                None,
            )
            return True, True
        except Exception as exc:
            err = exc if isinstance(exc, OpenRouterError) else classify_exception(
                exc, model=self.model, secret=self.key,
            )
            low = str(err).lower()
            is_unsupported = err.status_code in (400, 422) or (
                err.status_code == 404
                and any(tok in low for tok in ("image", "vision", "multimodal", "modality", "media"))
            )
            if is_unsupported:
                return False, True
            return False, False

    def can_see(self, timeout: float = 25.0) -> bool:
        return self._probe_vision(timeout=timeout)[0]

    def ensure_vision_known(self, save=None, *, probe_if_missing: bool = False) -> bool:
        if self._vision_known == self.model:
            self.last_vision_conclusive = True
            return bool(self.caps.get("vision"))

        info = cached_model_info(self.model, self.base)
        if info is None and self.model and not probe_if_missing:
            # Cold startup: use lightweight metadata discovery instead of a billable image completion probe.
            try:
                discover_models(
                    api_key=self.key,
                    base_url=self.base,
                    timeout=5.0,
                    user_filtered=bool(self.key),
                    use_cache=True,
                )
                info = cached_model_info(self.model, self.base)
            except Exception:
                self.last_vision_conclusive = False
                return False

        if info is not None:
            seen, conclusive = bool(info.get("supports_vision")), True
        elif probe_if_missing and self.key and self.model:
            seen, conclusive = self._probe_vision()
        else:
            seen, conclusive = False, False

        self.last_vision_conclusive = conclusive
        if not conclusive:
            return False

        self.caps["vision"] = seen
        self._vision_known = self.model
        if save is not None:
            try:
                save({"vision": "1" if seen else "", "vision_model": self.model})
            except Exception:
                pass
        return seen

    def probe(self, check_vision: bool = True) -> tuple[bool, str]:
        """Validate OpenRouter API key, model availability, and reachability."""
        if not self.key:
            return False, "No OpenRouter API key configured."
        if not self.model:
            return False, "No OpenRouter model selected."

        from memory.config_manager import verify_openrouter_api_key

        status_lbl, key_ok, detail = verify_openrouter_api_key(self.key, timeout=12.0, base_url=self.base)
        if not key_ok:
            return False, detail

        t0 = time.monotonic()
        try:
            self._complete_openrouter_once(
                self.model,
                [{"role": "user", "content": "Reply with the single word: ok"}],
                None,
                20.0,
                None,
            )
        except Exception as exc:
            return False, scrub_secret(str(exc), self.key)[:140]

        took = time.monotonic() - t0
        note = ""
        if check_vision:
            self._vision_known = ""
            seen = self.ensure_vision_known(probe_if_missing=True)
            if self.last_vision_conclusive is False:
                note = "  |  vision unknown"
            else:
                note = "  |  can see images" if seen else "  |  text only"
        return True, f"Answered in {took:.2f}s{note}"


# ── Gemini direct fallback adapter (never imports core/gemini ladder) ─────────

def _gemini_parts_for_message(content: Any, gtypes: Any) -> list[Any]:
    if isinstance(content, str):
        return [gtypes.Part.from_text(text=content)] if content else []
    if not isinstance(content, list):
        txt = str(content or "")
        return [gtypes.Part.from_text(text=txt)] if txt else []
    parts: list[Any] = []
    for item in content:
        if not isinstance(item, dict):
            continue
        itype = item.get("type")
        if itype == "text":
            txt = str(item.get("text") or "")
            if txt:
                parts.append(gtypes.Part.from_text(text=txt))
        elif itype == "image_url":
            url = str((item.get("image_url") or {}).get("url") or "")
            if url.startswith("data:") and ";base64," in url:
                header, b64_data = url.split(";base64,", 1)
                mime = header[5:] or "image/png"
                try:
                    parts.append(gtypes.Part.from_bytes(data=base64.b64decode(b64_data), mime_type=mime))
                except Exception:
                    pass
    return parts


def _gemini_tools_from_openai(tools: list[dict] | None, gtypes: Any) -> list[Any] | None:
    if not tools:
        return None
    decls: list[Any] = []
    for item in tools:
        if not isinstance(item, dict):
            continue
        fn = item.get("function") if item.get("type") == "function" else item
        if not isinstance(fn, dict):
            continue
        name = str(fn.get("name") or "").strip()
        if not name:
            continue
        kw: dict[str, Any] = {
            "name": name,
            "description": str(fn.get("description") or ""),
        }
        params = fn.get("parameters")
        if isinstance(params, dict) and params:
            kw["parameters_json_schema"] = params
        decls.append(gtypes.FunctionDeclaration(**kw))
    return [gtypes.Tool(function_declarations=decls)] if decls else None


def _gemini_build_request(
    messages: list[dict],
    tools: list[dict] | None,
    temperature: float | None,
    gtypes: Any,
) -> tuple[list[Any], Any]:
    sys_parts: list[str] = []
    contents: list[Any] = []
    tool_names_by_id: dict[str, str] = {}

    for m in messages:
        role = str(m.get("role") or "user").strip().lower()
        if role == "system":
            txt = str(m.get("content") or "").strip()
            if txt:
                sys_parts.append(txt)
            continue

        if role == "assistant":
            parts = _gemini_parts_for_message(m.get("content"), gtypes)
            for tc in (m.get("tool_calls") or []):
                if not isinstance(tc, dict):
                    continue
                fn = tc.get("function") or {}
                fname = str(fn.get("name") or "").strip()
                if not fname:
                    continue
                tc_id = str(tc.get("id") or "")
                if tc_id:
                    tool_names_by_id[tc_id] = fname
                raw_args = fn.get("arguments") or "{}"
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except Exception:
                    parsed_args = {}
                parts.append(gtypes.Part.from_function_call(name=fname, args=parsed_args or {}))
            if parts:
                contents.append(gtypes.Content(role="model", parts=parts))
            continue

        if role == "tool":
            tc_id = str(m.get("tool_call_id") or "")
            tname = str(m.get("name") or tool_names_by_id.get(tc_id) or tc_id or "tool")
            raw_content = m.get("content")
            if isinstance(raw_content, dict):
                resp_obj = raw_content
            else:
                try:
                    loaded = json.loads(str(raw_content or ""))
                    resp_obj = loaded if isinstance(loaded, dict) else {"result": loaded}
                except Exception:
                    resp_obj = {"result": str(raw_content or "")}
            part = gtypes.Part.from_function_response(name=tname, response=resp_obj)
            contents.append(gtypes.Content(role="user", parts=[part]))
            continue

        parts = _gemini_parts_for_message(m.get("content"), gtypes)
        if parts:
            contents.append(gtypes.Content(role="user", parts=parts))

    if not contents:
        contents = [gtypes.Content(role="user", parts=[gtypes.Part.from_text(text="Hello")])]

    cfg_kw: dict[str, Any] = {}
    if sys_parts:
        cfg_kw["system_instruction"] = "\n\n".join(sys_parts)
    if temperature is not None:
        cfg_kw["temperature"] = float(temperature)
    g_tools = _gemini_tools_from_openai(tools, gtypes)
    if g_tools:
        cfg_kw["tools"] = g_tools
    cfg = gtypes.GenerateContentConfig(**cfg_kw) if cfg_kw else None
    return contents, cfg


def _extract_gemini_tool_calls(resp: Any, start_idx: int = 0) -> list[FunctionCall]:
    calls: list[FunctionCall] = []
    fcs = list(getattr(resp, "function_calls", None) or [])
    if not fcs:
        for cand in (getattr(resp, "candidates", None) or []):
            content = getattr(cand, "content", None)
            for part in (getattr(content, "parts", None) or []):
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    fcs.append(fc)
    for idx, fc in enumerate(fcs):
        name = str(getattr(fc, "name", "") or "").strip()
        if not name:
            continue
        raw_args = getattr(fc, "args", None) or {}
        args = dict(raw_args) if isinstance(raw_args, dict) else {}
        cid = str(getattr(fc, "id", "") or f"gem_call_{start_idx + idx}")
        calls.append(FunctionCall(id=cid, name=name, args=args))
    return calls


def _gemini_complete(
    api_key: str,
    model_name: str,
    messages: list[dict],
    tools: list[dict] | None,
    timeout: float,
    temperature: float | None,
) -> tuple[str, list[FunctionCall]]:
    from google import genai
    from google.genai import types as gtypes

    try:
        cl = genai.Client(
            api_key=api_key,
            http_options=gtypes.HttpOptions(timeout=max(10_000, int(timeout * 1000))),
        )
        contents, cfg = _gemini_build_request(messages, tools, temperature, gtypes)
        resp = cl.models.generate_content(
            model=model_name or "gemini-2.5-flash",
            contents=contents,
            config=cfg,
        )
        return (getattr(resp, "text", None) or "").strip(), _extract_gemini_tool_calls(resp)
    except Exception as exc:
        err = classify_exception(exc, model=model_name, secret=api_key)
        err.provider_name = "gemini"
        raise err from None


async def _gemini_stream_async(
    api_key: str,
    model_name: str,
    messages: list[dict],
    tools: list[dict] | None,
    timeout: float,
    temperature: float | None,
    *,
    stream: bool = True,
) -> AsyncIterator[dict]:
    import asyncio
    import threading
    from google import genai
    from google.genai import types as gtypes

    if not stream or not hasattr(genai.models.Models, "generate_content_stream"):
        text, calls = await asyncio.to_thread(
            _gemini_complete, api_key, model_name, messages, tools, timeout, temperature,
        )
        if text:
            yield {"text": text}
        if calls:
            yield {"tool_calls": calls}
        return

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()

    def _run_stream() -> None:
        try:
            cl = genai.Client(
                api_key=api_key,
                http_options=gtypes.HttpOptions(timeout=max(10_000, int(timeout * 1000))),
            )
            contents, cfg = _gemini_build_request(messages, tools, temperature, gtypes)
            all_calls: list[FunctionCall] = []
            for chunk in cl.models.generate_content_stream(
                model=model_name or "gemini-2.5-flash",
                contents=contents,
                config=cfg,
            ):
                txt = getattr(chunk, "text", None)
                if txt:
                    loop.call_soon_threadsafe(queue.put_nowait, ("text", txt))
                chunk_calls = _extract_gemini_tool_calls(chunk, start_idx=len(all_calls))
                if chunk_calls:
                    all_calls.extend(chunk_calls)
            if all_calls:
                loop.call_soon_threadsafe(queue.put_nowait, ("calls", all_calls))
        except Exception as exc:
            loop.call_soon_threadsafe(queue.put_nowait, ("err", exc))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

    threading.Thread(target=_run_stream, daemon=True).start()
    while True:
        kind, val = await queue.get()
        if kind == "done":
            return
        if kind == "err":
            err = classify_exception(val, model=model_name, secret=api_key)
            err.provider_name = "gemini"
            raise err from None
        if kind == "text":
            yield {"text": val}
        elif kind == "calls":
            yield {"tool_calls": val}


def missing_fields(cfg: dict) -> list[str]:
    """Check required OpenRouter fields, resolving the encrypted API key from the vault."""
    missing: list[str] = []
    key = str((cfg or {}).get("api_key") or get_openrouter_key() or "").strip()
    model = str((cfg or {}).get("model") or "").strip()
    if not key:
        missing.append("API key")
    if not model:
        missing.append("Model")
    return missing


def _make(cfg: dict) -> OpenRouterLLM:
    return OpenRouterLLM(cfg)


PROVIDER = {
    "id": "openrouter",
    "kind": "llm",
    "label": "OpenRouter",
    "hint": "Cloud · hundreds of models behind one key (openrouter.ai)",
    "requires": ("httpx",),
    "install": "httpx",
    "catalog": (
        {
            "id": "openrouter",
            "label": "OpenRouter",
            "note": "cloud · many models · auto-fallback",
            "local": False,
            "values": {"base_url": OPENROUTER_BASE_URL},
        },
    ),
    "needs": (
        Field("api_key", "API key", kind="secret", required=True,
              hint="Encrypted locally — get one at openrouter.ai/keys"),
        Field("model", "Model", kind="choice", choices=(),
              hint="Discovered dynamically from OpenRouter — or enter a model slug"),
        Field("fallback_model", "Fallback model", kind="choice", choices=(),
              required=False,
              hint="Automatic model fallback on rate limit, timeout, or outage"),
        Field("fallback_provider", "Fallback provider", kind="choice",
              choices=("none", "gemini", "ollama"), default="none",
              required=False,
              hint="Provider fallback if OpenRouter fails (none | gemini | ollama)"),
        Field("base_url", "API Base URL", kind="text",
              default=OPENROUTER_BASE_URL, required=False, advanced=True,
              hint="Default: https://openrouter.ai/api/v1"),
        Field("vision", "Can see images", kind="bool",
              default=False, required=False, advanced=True,
              hint="Detected automatically from OpenRouter metadata or TEST"),
        Field("max_tools", "Tool limit", kind="number", default=0,
              required=False, advanced=True,
              hint="0 = no limit"),
        Field("max_tool_chars", "Tool prompt limit", kind="number", default=0,
              required=False, advanced=True,
              hint="0 = no limit"),
    ),
    "caps": {"tools": True, "tool_format": "openai"},
    "factory": _make,
}


def available() -> bool:
    return all(find_spec(m) is not None for m in PROVIDER["requires"])
