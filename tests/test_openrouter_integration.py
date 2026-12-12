"""Comprehensive tests for OpenRouter integration across config, provider, streaming, fallback, and UI."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memory import config_manager
from providers import llm_openai, registry
from providers.engine_pipeline import PipelineEngine
from providers.llm_openrouter import (
    OpenRouterError,
    OpenRouterLLM,
    clear_model_cache,
    discover_models,
)


class _IsolatedConfigMixin:
    """Redirect config_manager file & secret vault paths into a temporary directory."""

    def _setup_isolated_config(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self._cfg_dir = base / "config"
        self._sec_dir = self._cfg_dir / "secrets"
        self._api_file = self._cfg_dir / "api_keys.json"
        self._patches = [
            patch.object(config_manager, "BASE_DIR", base),
            patch.object(config_manager, "CONFIG_DIR", self._cfg_dir),
            patch.object(config_manager, "CONFIG_FILE", self._api_file),
            patch.object(config_manager, "SECRETS_DIR", self._sec_dir),
            patch.object(config_manager, "get_base_dir", return_value=base),
        ]
        for p in self._patches:
            p.start()
        clear_model_cache()
        registry.reset()

    def _teardown_isolated_config(self) -> None:
        clear_model_cache()
        registry.reset()
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()


def _sse_bytes(chunks: list[str]) -> bytes:
    return "".join(chunks).encode("utf-8")


class _AsyncTransportHTTPX:
    """Thin drop-in httpx replacement binding an httpx.MockTransport cleanly."""

    def __init__(self, handler, raise_on_stream=None):
        self._handler = handler
        self._raise_on_stream = raise_on_stream
        self.TimeoutException = httpx.TimeoutException
        self.RequestError = httpx.RequestError
        self.ConnectError = httpx.ConnectError

    def Client(self, *args, **kwargs):
        return httpx.Client(transport=httpx.MockTransport(self._handler), *args, **kwargs)

    def AsyncClient(self, *args, **kwargs):
        outer = self

        class _Client(httpx.AsyncClient):
            def __init__(self_inner):
                super().__init__(transport=httpx.MockTransport(outer._handler), *args, **kwargs)

            def stream(self_inner, method, url, **req_kwargs):
                if outer._raise_on_stream is not None:
                    req_model = ""
                    try:
                        req_model = (req_kwargs.get("json") or {}).get("model", "")
                    except Exception:
                        pass
                    exc = outer._raise_on_stream(req_model)
                    if exc is not None:
                        raise exc
                return super().stream(method, url, **req_kwargs)

        return _Client()


class TestOpenRouterKeyManagement(_IsolatedConfigMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._setup_isolated_config()

    def tearDown(self) -> None:
        self._teardown_isolated_config()

    def test_missing_key_states(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENROUTER_API_KEY", None)
            self.assertIsNone(config_manager.get_openrouter_key())
            self.assertFalse(config_manager.is_openrouter_configured())
            lbl, ok, detail = config_manager.verify_openrouter_api_key("")
            self.assertFalse(ok)
            self.assertIn("Invalid", lbl)
            self.assertIn("openrouter api key", detail.lower())

    def test_save_update_remove_and_no_plaintext_leak(self) -> None:
        secret1 = "sk-or-v1-first-secret-value-1234567890"
        secret2 = "sk-or-v1-updated-secret-value-0987654321"

        config_manager.save_openrouter_key(secret1)
        self.assertTrue(config_manager.is_openrouter_configured())
        self.assertEqual(config_manager.get_openrouter_key(), secret1)
        if self._api_file.exists():
            self.assertNotIn(secret1, self._api_file.read_text(encoding="utf-8"))

        # Saving openrouter config via provider config must intercept plaintext api_key
        config_manager.save_provider_config(
            "openrouter",
            {"api_key": secret2, "model": "openai/gpt-4o-mini"},
        )
        self.assertEqual(config_manager.get_openrouter_key(), secret2)
        raw_json = self._api_file.read_text(encoding="utf-8")
        self.assertNotIn(secret1, raw_json)
        self.assertNotIn(secret2, raw_json)

        # Saving blank api_key preserves vaulted key
        config_manager.save_provider_config(
            "openrouter",
            {"api_key": "", "model": "anthropic/claude-3.5-sonnet"},
        )
        self.assertEqual(config_manager.get_openrouter_key(), secret2)

        # Update key again cleanly -> encrypted with Fernet when DPAPI is absent (Linux/macOS path)
        orig_dpapi = config_manager._openrouter_vault._dpapi
        try:
            config_manager._openrouter_vault._dpapi = None
            config_manager.save_openrouter_key("sk-or-v1-fernet-crossplatform-99")
            self.assertEqual(config_manager.get_openrouter_key(), "sk-or-v1-fernet-crossplatform-99")
            enc_file = self._sec_dir / "openrouter.enc"
            self.assertTrue(enc_file.exists())
            self.assertNotIn(b"sk-or-v1-fernet-crossplatform-99", enc_file.read_bytes())
        finally:
            config_manager._openrouter_vault._dpapi = orig_dpapi

        # Delete cleanly
        config_manager.delete_openrouter_key()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENROUTER_API_KEY", None)
            self.assertFalse(config_manager.is_openrouter_configured())
            self.assertIsNone(config_manager.get_openrouter_key())

    def test_masking_and_secret_scrubbing(self) -> None:
        key = "sk-or-v1-verysecretvalue9999"
        masked = config_manager.mask_api_key(key)
        self.assertNotIn("verysecretvalue", masked)
        self.assertTrue(masked.startswith("sk-or-"))
        self.assertTrue(masked.endswith("9999"))
        self.assertEqual(config_manager.mask_api_key(""), "")
        self.assertEqual(config_manager.mask_api_key("short"), "•••••")

        msg = f"Bearer {key} failed at endpoint"
        scrubbed = config_manager.scrub_secret(msg, key)
        self.assertNotIn(key, scrubbed)
        self.assertIn("[REDACTED]", scrubbed)

    def test_verify_openrouter_key_responses(self) -> None:
        test_key = "sk-or-v1-testkey-1234567890"
        real_client = httpx.Client

        def _client_for(handler):
            return real_client(transport=httpx.MockTransport(handler))

        # Valid key
        with patch("httpx.Client", side_effect=lambda **kw: _client_for(
            lambda req: httpx.Response(200, json={"data": {"label": "intern-key", "is_free_tier": False}})
        )):
            lbl, ok, detail = config_manager.verify_openrouter_api_key(test_key)
            self.assertTrue(ok)
            self.assertIn("Connected", lbl)
            self.assertIn("intern-key", detail)

        # Disabled key
        with patch("httpx.Client", side_effect=lambda **kw: _client_for(
            lambda req: httpx.Response(200, json={"data": {"disabled": True}})
        )):
            lbl, ok, _detail = config_manager.verify_openrouter_api_key(test_key)
            self.assertFalse(ok)
            self.assertIn("Disabled", lbl)

        # 401 Invalid key (ensure key isn't echoed in detail)
        with patch("httpx.Client", side_effect=lambda **kw: _client_for(
            lambda req: httpx.Response(401, json={"error": {"message": f"Invalid token {test_key}"}})
        )):
            lbl, ok, detail = config_manager.verify_openrouter_api_key(test_key)
            self.assertFalse(ok)
            self.assertIn("Invalid", lbl)
            self.assertNotIn(test_key, detail)

        # 402 Insufficient credits, 429 rate limited, 503 server error
        for status, expected_lbl in [(402, "Credits"), (429, "Rate"), (503, "Unavailable")]:
            with patch("httpx.Client", side_effect=lambda **kw: _client_for(
                lambda req, st=status: httpx.Response(st, json={"error": {"message": "fail"}})
            )):
                lbl, ok, _detail = config_manager.verify_openrouter_api_key(test_key)
                self.assertFalse(ok)
                self.assertIn(expected_lbl, lbl)

        # Timeout
        def _raise_timeout(req):
            raise httpx.ReadTimeout("timed out")

        with patch("httpx.Client", side_effect=lambda **kw: _client_for(_raise_timeout)):
            lbl, ok, _detail = config_manager.verify_openrouter_api_key(test_key)
            self.assertFalse(ok)
            self.assertIn("Timeout", lbl)

    def test_is_any_engine_configured_recognizes_openrouter(self) -> None:
        self.assertFalse(config_manager.is_any_engine_configured())
        config_manager.save_openrouter_key("sk-or-v1-active-key-1234")
        config_manager.save_providers(
            mode="pipeline",
            pipeline={"stt": "", "llm": "openrouter", "tts": ""},
            creds={"openrouter": {"model": "openai/gpt-4o-mini"}},
        )
        self.assertTrue(config_manager.is_any_engine_configured())


class TestOpenRouterModelDiscovery(_IsolatedConfigMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._setup_isolated_config()

    def tearDown(self) -> None:
        self._teardown_isolated_config()

    def test_no_duplicate_openrouter_catalog_entry(self) -> None:
        ids = {e["id"] for e in llm_openai.CATALOG}
        self.assertNotIn("openrouter", ids)
        decls = registry.discover("llm")
        self.assertIn("openrouter", {d["id"] for d in decls})

    def test_discover_models_user_and_public_fallback(self) -> None:
        calls: list[str] = []

        def handler(req: httpx.Request) -> httpx.Response:
            calls.append(req.url.path)
            if req.url.path.endswith("/models/user"):
                return httpx.Response(404, json={"error": {"message": "Not found"}})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "anthropic/claude-sonnet-4",
                            "name": "Anthropic: Claude Sonnet 4",
                            "context_length": 200000,
                            "architecture": {"input_modalities": ["text", "image"]},
                            "supported_parameters": ["tools", "temperature"],
                            "pricing": {"prompt": "0.000003", "completion": "0.000015"},
                        },
                        {
                            "id": "meta-llama/llama-3.3-70b-instruct:free",
                            "name": "Meta: Llama 3.3 70B Instruct (free)",
                            "context_length": 131072,
                            "architecture": {"input_modalities": ["text"]},
                            "supported_parameters": ["tools"],
                            "pricing": {"prompt": "0", "completion": "0"},
                        },
                    ]
                },
            )

        real_client = httpx.Client
        with patch("httpx.Client", side_effect=lambda **kw: real_client(transport=httpx.MockTransport(handler))):
            models = discover_models(api_key="sk-or-v1-key-1234", user_filtered=True)

        self.assertEqual(calls, ["/api/v1/models/user", "/api/v1/models"])
        self.assertEqual(len(models), 2)
        claude = next(m for m in models if m["id"] == "anthropic/claude-sonnet-4")
        self.assertTrue(claude["supports_vision"])
        self.assertTrue(claude["supports_tools"])
        self.assertIn("anthropic/claude-sonnet-4", claude["display_label"])
        llama = next(m for m in models if m["id"].endswith(":free"))
        self.assertTrue(llama["is_free"])
        self.assertIn(llama["id"], llama["display_label"])

    def test_discover_models_empty_and_failure(self) -> None:
        real_client = httpx.Client
        with patch("httpx.Client", side_effect=lambda **kw: real_client(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"data": []}))
        )):
            self.assertEqual(discover_models(api_key=""), [])

        with patch("httpx.Client", side_effect=lambda **kw: real_client(
            transport=httpx.MockTransport(lambda req: httpx.Response(503, json={"error": {"message": "down"}}))
        )):
            with self.assertRaises(OpenRouterError) as ctx:
                discover_models(api_key="sk-or-v1-secret-123456")
            self.assertTrue(ctx.exception.retryable)
            self.assertNotIn("sk-or-v1-secret-123456", str(ctx.exception))

    def test_model_selection_persistence_via_registry(self) -> None:
        config_manager.save_openrouter_key("sk-or-v1-persisted-123456")
        config_manager.save_provider_config(
            "openrouter",
            {
                "model": "anthropic/claude-sonnet-4",
                "fallback_model": "openai/gpt-4o-mini",
                "fallback_provider": "gemini",
            },
        )
        cfg = config_manager.get_provider_config("openrouter")
        self.assertEqual(registry.missing_fields("openrouter", cfg), [])
        inst = registry.build("openrouter", cfg)
        self.assertEqual(inst.model, "anthropic/claude-sonnet-4")
        self.assertEqual(inst.fallback_model, "openai/gpt-4o-mini")
        self.assertEqual(inst.fallback_provider, "gemini")


class TestOpenRouterStreaming(_IsolatedConfigMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._setup_isolated_config()
        config_manager.save_openrouter_key("sk-or-v1-stream-test-12345")

    def tearDown(self) -> None:
        self._teardown_isolated_config()

    def _run(self, coro):
        return asyncio.run(coro)

    def test_streaming_multiple_chunks_with_keepalives_and_malformed_lines(self) -> None:
        sse = _sse_bytes([
            ": OPENROUTER PROCESSING\n\n",
            "data: {not-valid-json}\n\n",
            'data: {"choices":[{"delta":{"content":"Hello "}}]}\n\n',
            'data: {"choices":[{"delta":{"content":"world"}}]}\n\n',
            'data: {"choices":[{"delta":{"content":"!"},"finish_reason":"stop"}]}\n\n',
            "data: [DONE]\n\n",
        ])

        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=sse)

        llm = OpenRouterLLM({"model": "openai/gpt-4o-mini"})
        llm._httpx = _AsyncTransportHTTPX(handler)

        async def collect():
            return [ev async for ev in llm.chat([{"role": "user", "content": "hi"}])]

        events = self._run(collect())
        chunks = [ev["text"] for ev in events if ev.get("text")]
        self.assertEqual(chunks, ["Hello ", "world", "!"])
        self.assertEqual("".join(chunks), "Hello world!")

    def test_empty_stream_returns_cleanly(self) -> None:
        sse = _sse_bytes([": keepalive\n\n", "data: [DONE]\n\n"])
        llm = OpenRouterLLM({"model": "openai/gpt-4o-mini"})
        llm._httpx = _AsyncTransportHTTPX(
            lambda req: httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=sse)
        )

        async def collect():
            return [ev async for ev in llm.chat([{"role": "user", "content": "hi"}])]

        self.assertEqual(self._run(collect()), [])

    def test_mid_stream_error_does_not_duplicate_partial_output(self) -> None:
        sse = _sse_bytes([
            'data: {"choices":[{"delta":{"content":"Partial "}}]}\n\n',
            'data: {"error":{"code":502,"message":"Upstream provider dropped"}}\n\n',
        ])
        called_models: list[str] = []

        def handler(req: httpx.Request) -> httpx.Response:
            body = json.loads(req.content.decode("utf-8"))
            called_models.append(body["model"])
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=sse)

        llm = OpenRouterLLM({
            "model": "openai/gpt-4o-mini",
            "fallback_model": "google/gemini-2.5-flash",
        })
        llm._httpx = _AsyncTransportHTTPX(handler)

        received: list[str] = []

        async def collect():
            async for ev in llm.chat([{"role": "user", "content": "hi"}]):
                if ev.get("text"):
                    received.append(ev["text"])

        with self.assertRaises(OpenRouterError) as ctx:
            self._run(collect())
        self.assertTrue(ctx.exception.partial)
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(received, ["Partial "])
        # Fallback must NOT re-run after partial output was emitted
        self.assertEqual(called_models, ["openai/gpt-4o-mini"])

    def test_mid_stream_network_drop_raises_partial(self) -> None:
        class _DroppingStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'data: {"choices":[{"delta":{"content":"First chunk "}}]}\n\n'
                raise httpx.ReadError("socket reset")

        llm = OpenRouterLLM({
            "model": "openai/gpt-4o-mini",
            "fallback_model": "google/gemini-2.5-flash",
        })
        llm._httpx = _AsyncTransportHTTPX(
            lambda req: httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=_DroppingStream())
        )

        chunks: list[str] = []

        async def collect():
            async for ev in llm.chat([{"role": "user", "content": "hi"}]):
                if ev.get("text"):
                    chunks.append(ev["text"])

        with self.assertRaises(OpenRouterError) as ctx:
            self._run(collect())
        self.assertTrue(ctx.exception.partial)
        self.assertEqual(chunks, ["First chunk "])

    def test_pipeline_engine_emits_progressive_stream_chunks_and_ends_cleanly(self) -> None:
        sse = _sse_bytes([
            'data: {"choices":[{"delta":{"content":"Hello from the first chunk. "}}]}\n\n',
            'data: {"choices":[{"delta":{"content":"And the second OpenRouter chunk!"}}]}\n\n',
            "data: [DONE]\n\n",
        ])
        llm = OpenRouterLLM({"model": "openai/gpt-4o-mini"})
        llm._httpx = _AsyncTransportHTTPX(
            lambda req: httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=sse)
        )

        logs: list[str] = []
        engine = PipelineEngine(llm=llm, stt=None, tts=None, log=logs.append)

        async def drive():
            await engine.send_client_content(
                turns={"role": "user", "parts": [{"text": "hello"}]},
                turn_complete=True,
            )
            out = []
            async for msg in engine.receive():
                out.append(msg)
                if msg.server_content and msg.server_content.turn_complete:
                    break
            await engine.close()
            return out

        msgs = self._run(drive())
        streamed = [m.server_content.stream_chunk for m in msgs if m.server_content and m.server_content.stream_chunk]
        self.assertGreaterEqual(len(streamed), 2)
        self.assertEqual(
            "".join(streamed),
            "Hello from the first chunk. And the second OpenRouter chunk!",
        )

    def test_pipeline_engine_partial_stream_failure_ends_turn_without_duplication(self) -> None:
        class _MidDropStream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'data: {"choices":[{"delta":{"content":"Halfway "}}]}\n\n'
                raise httpx.ReadError("connection dropped")

        llm = OpenRouterLLM({
            "model": "openai/gpt-4o-mini",
            "fallback_model": "google/gemini-2.5-flash",
        })
        llm._httpx = _AsyncTransportHTTPX(
            lambda req: httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=_MidDropStream())
        )

        logs: list[str] = []
        engine = PipelineEngine(llm=llm, stt=None, tts=None, log=logs.append)

        async def drive():
            await engine.send_client_content(
                turns={"role": "user", "parts": [{"text": "hello"}]},
                turn_complete=True,
            )
            out = []
            async for msg in engine.receive():
                out.append(msg)
                if msg.server_content and msg.server_content.turn_complete:
                    break
            await engine.close()
            return out

        msgs = self._run(drive())
        streamed = [m.server_content.stream_chunk for m in msgs if m.server_content and m.server_content.stream_chunk]
        said = [m.server_content.output_transcription.text for m in msgs if m.server_content and m.server_content.output_transcription]
        self.assertEqual(streamed, ["Halfway "])
        self.assertEqual(said, [])
        self.assertTrue(any(m.server_content and m.server_content.turn_complete for m in msgs))
        self.assertTrue(any("Something went wrong" in line or "openrouter" in line.lower() for line in logs))


class TestOpenRouterFallback(_IsolatedConfigMixin, unittest.TestCase):
    def setUp(self) -> None:
        self._setup_isolated_config()
        config_manager.save_openrouter_key("sk-or-v1-fallback-test-12345")

    def tearDown(self) -> None:
        self._teardown_isolated_config()

    def _run(self, coro):
        return asyncio.run(coro)

    def test_primary_success_does_not_invoke_fallback(self) -> None:
        called: list[str] = []

        def handler(req: httpx.Request) -> httpx.Response:
            body = json.loads(req.content.decode("utf-8"))
            called.append(body["model"])
            return httpx.Response(200, json={"choices": [{"message": {"content": "Primary answer"}}]})

        llm = OpenRouterLLM({"model": "openai/gpt-4o-mini", "fallback_model": "google/gemini-2.5-flash"})
        llm._httpx = _AsyncTransportHTTPX(handler)
        text, calls = llm.complete([{"role": "user", "content": "hi"}])
        self.assertEqual(text, "Primary answer")
        self.assertEqual(calls, [])
        self.assertEqual(called, ["openai/gpt-4o-mini"])
        self.assertEqual(llm.last_model_used, "openai/gpt-4o-mini")
        self.assertEqual(llm.fallback_history, [])

    def test_retryable_failure_triggers_fallback_model_and_logs_notice(self) -> None:
        called: list[str] = []
        logs: list[str] = []

        def handler(req: httpx.Request) -> httpx.Response:
            body = json.loads(req.content.decode("utf-8"))
            called.append(body["model"])
            if body["model"] == "openai/gpt-4o-mini":
                return httpx.Response(429, json={"error": {"message": "Rate limit exceeded"}})
            sse = _sse_bytes([
                'data: {"choices":[{"delta":{"content":"Backup "}}]}\n\n',
                'data: {"choices":[{"delta":{"content":"reply"}}]}\n\n',
                "data: [DONE]\n\n",
            ])
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=sse)

        llm = OpenRouterLLM({
            "model": "openai/gpt-4o-mini",
            "fallback_model": "google/gemini-2.5-flash",
            "log": logs.append,
        })
        llm._httpx = _AsyncTransportHTTPX(handler)

        async def collect():
            return [ev async for ev in llm.chat([{"role": "user", "content": "hi"}])]

        events = self._run(collect())
        self.assertEqual(called, ["openai/gpt-4o-mini", "google/gemini-2.5-flash"])
        self.assertEqual("".join(e["text"] for e in events if e.get("text")), "Backup reply")
        notices = [e["notice"] for e in events if e.get("notice")]
        self.assertEqual(len(notices), 1)
        self.assertIn("google/gemini-2.5-flash", notices[0])
        self.assertTrue(any("falling back" in l.lower() for l in logs))
        self.assertEqual(llm.last_model_used, "google/gemini-2.5-flash")

    def test_fallback_to_ollama_provider_on_openrouter_outage(self) -> None:
        called: list[tuple[str, str]] = []

        def handler(req: httpx.Request) -> httpx.Response:
            called.append((str(req.url), req.url.host or ""))
            return httpx.Response(503, json={"error": {"message": "OpenRouter unavailable"}})

        class _FakeOllama:
            def __init__(self, cfg):
                self.model = cfg["model"]

            async def chat(self, messages, tools, stream=True, temperature=None):
                yield {"text": "Local Ollama fallback"}

        llm = OpenRouterLLM({
            "model": "openai/gpt-4o-mini",
            "fallback_model": "google/gemini-2.5-flash",
            "fallback_provider": "ollama",
            "fallback_provider_model": "qwen3:8b",
        })
        llm._httpx = _AsyncTransportHTTPX(handler)

        with patch("providers.llm_openrouter.OpenAICompatLLM", _FakeOllama):
            async def collect():
                return [ev async for ev in llm.chat([{"role": "user", "content": "hi"}])]

            events = self._run(collect())

        self.assertEqual(len(called), 2)
        self.assertEqual(llm.last_provider_used, "ollama")
        self.assertEqual(llm.last_model_used, "qwen3:8b")
        self.assertEqual("".join(e["text"] for e in events if e.get("text")), "Local Ollama fallback")

    def test_non_retryable_auth_or_validation_never_falls_back(self) -> None:
        for status in (401, 403, 400, 422):
            called: list[str] = []

            def handler(req: httpx.Request, st=status) -> httpx.Response:
                body = json.loads(req.content.decode("utf-8"))
                called.append(body["model"])
                return httpx.Response(st, json={"error": {"message": f"HTTP {st} failure"}})

            llm = OpenRouterLLM({
                "model": "openai/gpt-4o-mini",
                "fallback_model": "google/gemini-2.5-flash",
                "fallback_provider": "gemini",
            })
            llm._httpx = _AsyncTransportHTTPX(handler)
            with self.assertRaises(OpenRouterError) as ctx:
                llm.complete([{"role": "user", "content": "hi"}])
            self.assertFalse(ctx.exception.retryable)
            self.assertEqual(called, ["openai/gpt-4o-mini"])

    def test_both_primary_and_fallback_fail_no_infinite_loop(self) -> None:
        called: list[str] = []

        def handler(req: httpx.Request) -> httpx.Response:
            body = json.loads(req.content.decode("utf-8"))
            called.append(body["model"])
            return httpx.Response(502, json={"error": {"message": "Bad gateway"}})

        # Configure identical primary + fallback to also test deduplication / finite loop guard
        llm = OpenRouterLLM({
            "model": "openai/gpt-4o-mini",
            "fallback_model": "google/gemini-2.5-flash",
        })
        llm._httpx = _AsyncTransportHTTPX(handler)
        with self.assertRaises(OpenRouterError) as ctx:
            llm.complete([{"role": "user", "content": "hi"}])
        self.assertEqual(called, ["openai/gpt-4o-mini", "google/gemini-2.5-flash"])
        self.assertIn("Primary and fallback models failed", str(ctx.exception))

    def test_core_gemini_skips_retrying_non_retryable_sidecar_auth_error(self) -> None:
        from core import gemini as gem

        gem._cooldown.clear()
        auth_err = OpenRouterError("Invalid API key", status_code=401, code="auth", retryable=False)

        with patch.object(gem, "api_key", return_value=""), \
             patch.object(gem, "_provider_rungs", return_value=("prov:openrouter",)), \
             patch.object(gem, "_provider_first", return_value=True), \
             patch.object(gem, "_provider_call", side_effect=auth_err) as p_call:
            res = gem.call("hello", gem.FAST)

        self.assertIsNone(res)
        self.assertEqual(p_call.call_count, 1)
        self.assertIn("prov:openrouter", gem._cooldown)
        gem._cooldown.clear()


class TestOpenRouterUI(_IsolatedConfigMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from PyQt6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._setup_isolated_config()

    def tearDown(self) -> None:
        self._teardown_isolated_config()

    def test_log_widget_streaming_chunks_and_queue_flush_without_duplication(self) -> None:
        import ui

        w = ui.LogWidget()
        w.append_stream_chunk("JARVIS", "First ")
        w.append_log("SYS: Switched to fallback")
        w.append_stream_chunk("JARVIS", "Second")
        self.assertIn("JARVIS: First Second", w.toPlainText())
        # Queued SYS line must wait until stream completes
        self.assertNotIn("Switched to fallback", w.toPlainText())

        w.end_stream(cancelled=False)
        self._app.processEvents()
        # Flush timer for queued line
        w._flush_typewriter()
        plain = w.toPlainText()
        self.assertEqual(plain.count("JARVIS: First Second"), 1)
        self.assertIn("SYS: Switched to fallback", plain)

        # Cancelled stream appends [stopped] marker cleanly
        w.append_stream_chunk("JARVIS", "Cut off")
        w.end_stream(cancelled=True)
        self.assertIn("JARVIS: Cut off [stopped]", w.toPlainText())

    def test_providers_overlay_masks_key_loads_models_and_preserves_vault(self) -> None:
        import ui

        secret = "sk-or-v1-ui-secret-9988776655"
        config_manager.save_openrouter_key(secret)
        config_manager.save_providers(
            mode="pipeline",
            pipeline={"stt": "", "llm": "openrouter", "tts": ""},
            creds={"openrouter": {"model": "retired/old-model"}},
        )

        ov = ui.ProvidersOverlay()
        self.addCleanup(ov.deleteLater)
        key_widget, _ = ov._edits["openrouter"]["api_key"]
        # Raw secret must NEVER be placed into widget text
        self.assertEqual(key_widget.text(), "")
        self.assertNotIn(secret, key_widget.placeholderText())
        self.assertIn("9988776655"[-4:], key_widget.placeholderText())

        # _values skips empty api_key so vaulted key is preserved
        vals = ov._values("openrouter")
        self.assertNotIn("api_key", vals)

        # Receiving dynamically discovered models updates dropdown & warns on unavailable saved model
        ov.show()
        ov._on_models_ready(
            "openrouter",
            [
                ("openai/gpt-4o-mini", "GPT-4o mini (openai/gpt-4o-mini)"),
                ("anthropic/claude-sonnet-4", "Claude Sonnet 4 (anthropic/claude-sonnet-4)"),
            ],
            "",
        )
        status_text = ov._status["openrouter"].text()
        self.assertIn("retired/old-model", status_text)
        model_box, _ = ov._edits["openrouter"]["model"]
        idx = model_box.findData("openai/gpt-4o-mini")
        self.assertGreaterEqual(idx, 0)
        model_box.setCurrentIndex(idx)
        self.assertEqual(ov._values("openrouter")["model"], "openai/gpt-4o-mini")

        # Remove key clears vaulted secret
        ov._remove_provider_key("openrouter")
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENROUTER_API_KEY", None)
            self.assertFalse(config_manager.is_openrouter_configured())

    def test_settings_workspace_openrouter_controls_and_persistence(self) -> None:
        from gui.modern_shell import SettingsWorkspace

        cb_calls: list[str] = []
        with patch("core.integrations.verify_all_saved_async"):
            ws = SettingsWorkspace({"on_engine_changed": lambda: cb_calls.append("changed")})
            self.addCleanup(ws.deleteLater)

        eui = ws._engine_ui
        idx = eui["mode_cb"].findData("openrouter")
        self.assertGreaterEqual(idx, 0)
        eui["mode_cb"].setCurrentIndex(idx)

        ws._on_or_models_loaded(
            [
                {
                    "id": "openai/gpt-4o-mini",
                    "name": "GPT-4o mini",
                    "display_label": "GPT-4o mini (openai/gpt-4o-mini)",
                },
                {
                    "id": "google/gemini-2.5-flash",
                    "name": "Gemini 2.5 Flash",
                    "display_label": "Gemini 2.5 Flash (google/gemini-2.5-flash)",
                },
            ],
            "",
        )
        m_idx = eui["or_model_cb"].findData("openai/gpt-4o-mini")
        self.assertGreaterEqual(m_idx, 0)
        eui["or_model_cb"].setCurrentIndex(m_idx)

        fb_idx = eui["or_fb_model_cb"].findData("google/gemini-2.5-flash")
        self.assertGreaterEqual(fb_idx, 0)
        eui["or_fb_model_cb"].setCurrentIndex(fb_idx)

        prov_idx = eui["or_fb_prov_cb"].findData("gemini")
        eui["or_fb_prov_cb"].setCurrentIndex(prov_idx)

        config_manager.save_openrouter_key("sk-or-v1-ws-valid-key-7777")
        eui["save_btn"].click()

        self.assertEqual(config_manager.get_provider_mode(), "pipeline")
        self.assertEqual(config_manager.get_pipeline().get("llm"), "openrouter")
        saved_or = config_manager.get_provider_config("openrouter")
        self.assertEqual(saved_or.get("model"), "openai/gpt-4o-mini")
        self.assertEqual(saved_or.get("fallback_model"), "google/gemini-2.5-flash")
        self.assertEqual(saved_or.get("fallback_provider"), "gemini")
        self.assertEqual(cb_calls, ["changed"])

    def test_main_receive_audio_streams_without_duplicate_write_log(self) -> None:
        from main import JarvisLive
        from providers.base import Msg

        class _FakeUI:
            def __init__(self):
                self.chunks: list[tuple[str, str]] = []
                self.ends: list[bool] = []
                self.logs: list[str] = []

            def stream_chunk(self, text: str, speaker: str = "JARVIS") -> None:
                self.chunks.append((speaker, text))

            def stream_end(self, cancelled: bool = False) -> None:
                self.ends.append(cancelled)

            def write_log(self, text: str) -> None:
                self.logs.append(text)

        class _FakeSession:
            def __init__(self, msgs):
                self._msgs = msgs
                self._done = False

            async def receive(self):
                if self._done:
                    raise RuntimeError("end_test")
                self._done = True
                for m in self._msgs:
                    yield m

        j = JarvisLive.__new__(JarvisLive)
        j.ui = _FakeUI()
        j._asst_name = "JARVIS"
        j._streaming_active = False
        j._interrupted = False
        j._last_out_logged = ""
        j._session_log = []
        j._dashboard = None
        j._turn_done_event = None
        j._vision_close_pending = False
        j._vision_busy = False
        j._clear_stall = lambda: None
        j._visemes = type("_V", (), {"feed_text": lambda *a: None, "reset": lambda *a: None})()
        j.session = _FakeSession([
            Msg.stream("Hel"),
            Msg.stream("lo!"),
            Msg.said("Hello!"),
            Msg.turn_end(),
        ])

        with self.assertRaises(RuntimeError):
            asyncio.run(j._receive_audio())

        self.assertEqual(j.ui.chunks, [("JARVIS", "Hel"), ("JARVIS", "lo!")])
        self.assertEqual(j.ui.ends, [False])
        # Streamed text must NOT be written again as a duplicate JARVIS: log line
        self.assertEqual(j.ui.logs, [])
        self.assertEqual(j._session_log, ["JARVIS: Hello!"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
