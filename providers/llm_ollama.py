"""Ollama local LLM provider built on OpenAICompatLLM."""
from __future__ import annotations

import httpx

from providers.llm_openai import OpenAICompatLLM

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434/v1"
DEFAULT_OLLAMA_MODEL = "qwen3:8b"


def check_ollama_health(base_url: str = DEFAULT_OLLAMA_BASE_URL, timeout: float = 2.0) -> tuple[bool, list[str]]:
    """Return (is_running, available_model_names) by querying Ollama's /api/tags endpoint."""
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    try:
        resp = httpx.get(f"{root}/api/tags", timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        return True, models
    except Exception:
        return False, []


class OllamaLLM(OpenAICompatLLM):
    """Local Ollama provider using OpenAI-compatible streaming and tool calls."""

    def __init__(self, cfg: dict | None = None) -> None:
        merged = {
            "base_url": DEFAULT_OLLAMA_BASE_URL,
            "model": DEFAULT_OLLAMA_MODEL,
            "api_key": "ollama",
            **(cfg or {}),
        }
        super().__init__(merged)
