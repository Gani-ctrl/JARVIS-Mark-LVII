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


class TestOpenRouterHardeningFixes(_IsolatedConfigMixin, unittest.TestCase):
    """Regression tests specifically validating all HIGH, MEDIUM, and LOW audit fixes."""

    @classmethod
    def setUpClass(cls) -> None:
        from PyQt6.QtWidgets import QApplication

        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._setup_isolated_config()

    def tearDown(self) -> None:
        self._teardown_isolated_config()

    def _run(self, coro):
        return asyncio.run(coro)

    def test_high1_verify_captures_key_on_main_thread_before_worker(self) -> None:
        import threading
        import time
        from gui.modern_shell import SettingsWorkspace

        worker_started = threading.Event()
        allow_finish = threading.Event()
        verified_candidates: list[str] = []

        def fake_verify(key: str):
            verified_candidates.append(key)
            worker_started.set()
            allow_finish.wait(timeout=3.0)
            return ("Connected Successfully.", True, "ok")

        with patch("core.integrations.verify_all_saved_async"):
            ws = SettingsWorkspace({})
            self.addCleanup(ws.deleteLater)

        eui = ws._engine_ui
        eui["or_key_in"].setText("sk-or-v1-captured-before-thread")
        idx = eui["mode_cb"].findData("openrouter")
        eui["mode_cb"].setCurrentIndex(idx)

        with patch.object(config_manager, "verify_openrouter_api_key", side_effect=fake_verify):
            eui["save_btn"].click()
            self.assertTrue(worker_started.wait(timeout=2.0))
            # Mutate the QLineEdit on the Qt main thread while the worker is mid-flight:
            # the worker must still emit and persist only the captured key.
            eui["or_key_in"].setText("sk-or-v1-mutated-too-late")
            allow_finish.set()
            deadline = time.monotonic() + 3.0
            while not eui["save_btn"].isEnabled() and time.monotonic() < deadline:
                self._app.processEvents()
                time.sleep(0.01)

        self.assertEqual(verified_candidates, ["sk-or-v1-captured-before-thread"])
        self.assertEqual(config_manager.get_openrouter_key(), "sk-or-v1-captured-before-thread")

    def test_high2_no_premature_openrouter_save_on_missing_or_invalid_key(self) -> None:
        import time
        from gui.modern_shell import SettingsWorkspace

        with patch("core.integrations.verify_all_saved_async"):
            ws = SettingsWorkspace({})
            self.addCleanup(ws.deleteLater)

        eui = ws._engine_ui
        # Start in Gemini mode with an existing valid vaulted OpenRouter key
        config_manager.save_provider_mode("gemini")
        config_manager.save_openrouter_key("sk-or-v1-existing-valid-key-9999")

        # 1) Entering an INVALID new OpenRouter key while selecting OpenRouter must NOT
        # overwrite mode or existing valid OpenRouter key.
        eui["mode_cb"].setCurrentIndex(eui["mode_cb"].findData("openrouter"))
        eui["or_key_in"].setText("sk-or-v1-bad-candidate-key")

        with patch.object(
            config_manager,
            "verify_openrouter_api_key",
            return_value=("Invalid API Key.", False, "Rejected by OpenRouter"),
        ):
            eui["save_btn"].click()
            deadline = time.monotonic() + 3.0
            while not eui["save_btn"].isEnabled() and time.monotonic() < deadline:
                self._app.processEvents()
                time.sleep(0.01)

        self.assertEqual(config_manager.get_provider_mode(), "gemini")
        self.assertEqual(config_manager.get_openrouter_key(), "sk-or-v1-existing-valid-key-9999")
        self.assertIn("not overwritten", eui["status"].text().lower())

        # 2) Selecting OpenRouter with NO stored key and empty input must refuse activation
        config_manager.delete_openrouter_key()
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENROUTER_API_KEY", None)
            eui["or_key_in"].clear()
            eui["save_btn"].click()
            self.assertEqual(config_manager.get_provider_mode(), "gemini")
            self.assertIn("cannot be activated", eui["status"].text().lower())

    def test_high2_saves_both_openrouter_and_gemini_keys_in_single_save(self) -> None:
        import time
        from gui.modern_shell import SettingsWorkspace

        cb_calls: list[str] = []
        with patch("core.integrations.verify_all_saved_async"):
            ws = SettingsWorkspace({
                "on_gemini_configured": lambda: cb_calls.append("gemini"),
                "on_engine_changed": lambda: cb_calls.append("engine"),
            })
            self.addCleanup(ws.deleteLater)

        eui = ws._engine_ui
        eui["mode_cb"].setCurrentIndex(eui["mode_cb"].findData("openrouter"))
        eui["or_key_in"].setText("sk-or-v1-both-openrouter-valid-1234")
        eui["gem_key_in"].setText("AIzaSyBothValidGeminiKey1234567890")

        with patch.object(
            config_manager,
            "verify_openrouter_api_key",
            return_value=("Connected Successfully.", True, "ok"),
        ), patch.object(
            config_manager,
            "verify_gemini_api_key",
            return_value=("Connected Successfully.", True, "ok"),
        ):
            eui["save_btn"].click()
            deadline = time.monotonic() + 3.0
            while not eui["save_btn"].isEnabled() and time.monotonic() < deadline:
                self._app.processEvents()
                time.sleep(0.01)

        self.assertEqual(config_manager.get_openrouter_key(), "sk-or-v1-both-openrouter-valid-1234")
        self.assertEqual(config_manager.get_gemini_key(), "AIzaSyBothValidGeminiKey1234567890")
        self.assertEqual(config_manager.get_provider_mode(), "pipeline")
        self.assertEqual(config_manager.get_pipeline().get("llm"), "openrouter")
        self.assertEqual(cb_calls, ["gemini", "engine"])

    def test_high3_ollama_fallback_reads_custom_ollama_config_over_unrelated_compat(self) -> None:
        config_manager.save_openrouter_key("sk-or-v1-ollama-cfg-test-1234")
        # Unrelated cloud provider stored in openai_compat must NOT hijack Ollama fallback
        config_manager.save_provider_config(
            "openai_compat",
            {"catalog": "groq", "base_url": "https://api.groq.com/openai/v1", "api_key": "gsk_unrelated", "model": "llama-3.1-8b"},
        )
        # SettingsWorkspace saves Ollama configuration under "ollama"
        config_manager.save_provider_config(
            "ollama",
            {"base_url": "http://192.168.1.77:11435/v1", "model": "llama3.2:latest"},
        )

        captured_cfgs: list[dict] = []

        class _CaptureOllama:
            def __init__(self, cfg):
                captured_cfgs.append(dict(cfg))

            async def chat(self, messages, tools, stream=True, temperature=None):
                yield {"text": "Custom Ollama reply"}

        llm = OpenRouterLLM({
            "model": "openai/gpt-4o-mini",
            "fallback_provider": "ollama",
        })
        llm._httpx = _AsyncTransportHTTPX(
            lambda req: httpx.Response(503, json={"error": {"message": "down"}})
        )

        with patch("providers.llm_openrouter.OpenAICompatLLM", _CaptureOllama):
            async def collect():
                return [ev async for ev in llm.chat([{"role": "user", "content": "hi"}])]
            events = self._run(collect())

        self.assertEqual("".join(ev["text"] for ev in events if ev.get("text")), "Custom Ollama reply")
        self.assertEqual(len(captured_cfgs), 1)
        self.assertEqual(captured_cfgs[0]["base_url"], "http://192.168.1.77:11435/v1")
        self.assertEqual(captured_cfgs[0]["model"], "llama3.2:latest")

    def test_medium1_gemini_fallback_preserves_roles_tools_and_streams_chunks(self) -> None:
        config_manager.save_openrouter_key("sk-or-v1-gem-fallback-1234")
        config_manager.save_api_keys("AIzaSyFakeGeminiKeyForTest1234567890")

        recorded: dict = {}

        class _FakeModels:
            def generate_content_stream(self, *, model, contents, config):
                recorded["model"] = model
                recorded["contents"] = contents
                recorded["config"] = config

                Chunk = type("_Chunk", (), {})
                c1 = Chunk()
                c1.text = "Gem stream 1 "
                c1.function_calls = []
                c2 = Chunk()
                c2.text = "Gem stream 2"
                fc = type("_FC", (), {"id": "call_1", "name": "get_weather", "args": {"city": "Delhi"}})()
                c2.function_calls = [fc]
                return iter([c1, c2])

            def generate_content(self, *, model, contents, config):
                recorded["sync_called"] = True
                return type("_Resp", (), {"text": "ok", "function_calls": []})()

        class _FakeGenAIClient:
            def __init__(self, *args, **kwargs):
                self.models = _FakeModels()

        llm = OpenRouterLLM({
            "model": "openai/gpt-4o-mini",
            "fallback_provider": "gemini",
            "fallback_provider_model": "gemini-2.5-flash",
        })
        llm._httpx = _AsyncTransportHTTPX(
            lambda req: httpx.Response(429, json={"error": {"message": "rate limit"}})
        )

        sample_tools = [
            {
                "type": "function",
                "function": {
                    "name": "get_weather",
                    "description": "Get weather",
                    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
                },
            }
        ]
        sample_msgs = [
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Check Mumbai"},
            {"role": "assistant", "content": "Checking.", "tool_calls": [{"id": "tc1", "function": {"name": "get_weather", "arguments": '{"city":"Mumbai"}'}}]},
            {"role": "tool", "tool_call_id": "tc1", "name": "get_weather", "content": '{"temp": 30}'},
            {"role": "user", "content": "Now Delhi"},
        ]

        with patch("google.genai.Client", _FakeGenAIClient):
            async def collect():
                return [ev async for ev in llm.chat(sample_msgs, tools=sample_tools)]
            events = self._run(collect())

        texts = [ev["text"] for ev in events if ev.get("text")]
        calls = [tc for ev in events if ev.get("tool_calls") for tc in ev["tool_calls"]]
        self.assertEqual(texts, ["Gem stream 1 ", "Gem stream 2"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].name, "get_weather")
        self.assertEqual(calls[0].args, {"city": "Delhi"})
        # Structured roles & tools passed to Gemini SDK
        roles = [c.role for c in recorded["contents"]]
        self.assertEqual(roles, ["user", "model", "user", "user"])
        self.assertEqual(recorded["config"].system_instruction, "Be concise.")
        self.assertTrue(recorded["config"].tools)

    def test_medium2_classify_exception_structured_status_and_no_false_substrings(self) -> None:
        from providers.llm_openrouter import classify_exception

        req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        for status, expected_retryable in [
            (400, False), (401, False), (402, False), (403, False), (422, False),
            (404, True), (408, True), (429, True), (500, True),
        ]:
            resp = httpx.Response(status, json={"error": {"message": f"status {status}"}}, request=req)
            exc = httpx.HTTPStatusError(f"HTTP error {status}", request=req, response=resp)
            err = classify_exception(exc, model="test/model")
            self.assertEqual(err.status_code, status)
            self.assertEqual(err.retryable, expected_retryable)

            # Leading status formatted by OpenAICompatLLM also parses accurately
            err_str = classify_exception(RuntimeError(f"{status} upstream error"), model="test/model")
            self.assertEqual(err_str.status_code, status)
            self.assertEqual(err_str.retryable, expected_retryable)

        # Ports, request IDs, and plain numbers MUST NOT match HTTP status codes
        for benign in (
            RuntimeError("Connection refused at http://127.0.0.1:5000/v1"),
            RuntimeError("Request identifier 4000 exceeded limit"),
            ValueError("Expected 401 items, found 404 records on port 500"),
        ):
            err = classify_exception(benign, model="test/model")
            self.assertIsNone(err.status_code, f"False positive status for {benign!r}")

    def test_medium3_vision_cold_start_and_inconclusive_probe_not_cached_false(self) -> None:
        config_manager.save_openrouter_key("sk-or-v1-vision-probe-1234")
        saved_updates: list[dict] = []

        # 1) Cold start with transient network failure: no completion probe fired,
        # inconclusive result is NOT permanently saved as vision=False.
        llm = OpenRouterLLM({"model": "vendor/new-model"})
        with patch("providers.llm_openrouter.discover_models", side_effect=OpenRouterError("down", code="network", retryable=True)), \
             patch.object(llm, "_complete_openrouter_once") as p_complete:
            seen = llm.ensure_vision_known(save=saved_updates.append)
        self.assertFalse(seen)
        self.assertFalse(llm.last_vision_conclusive)
        self.assertEqual(saved_updates, [])
        self.assertEqual(llm._vision_known, "")
        p_complete.assert_not_called()

        # 2) Explicit probe with transient 503: inconclusive, NOT cached as unsupported
        llm._httpx = _AsyncTransportHTTPX(
            lambda req: httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})
        )
        with patch.object(
            llm,
            "_complete_openrouter_once",
            side_effect=[
                ("ok", []),  # text probe ok
                OpenRouterError("503 Service Unavailable", status_code=503, code="server_error", retryable=True),
            ],
        ), patch("memory.config_manager.verify_openrouter_api_key", return_value=("Connected", True, "ok")):
            ok, msg = llm.probe(check_vision=True)
        self.assertTrue(ok)
        self.assertIn("vision unknown", msg)
        self.assertFalse(llm.last_vision_conclusive)
        self.assertEqual(llm._vision_known, "")

        # 3) Explicit probe rejecting image modality (400): conclusively text-only, cached!
        with patch.object(
            llm,
            "_complete_openrouter_once",
            side_effect=[
                ("ok", []),
                OpenRouterError("400 Invalid Request: image input unsupported", status_code=400, code="bad_request", retryable=False),
            ],
        ), patch("memory.config_manager.verify_openrouter_api_key", return_value=("Connected", True, "ok")):
            ok, msg = llm.probe(check_vision=True)
        self.assertTrue(ok)
        self.assertIn("text only", msg)
        self.assertTrue(llm.last_vision_conclusive)
        self.assertEqual(llm._vision_known, "vendor/new-model")

        # 4) Catalog metadata populates vision cleanly on cold start with zero completion calls
        clear_model_cache()
        llm2 = OpenRouterLLM({"model": "vendor/vision-model"})
        with patch(
            "providers.llm_openrouter.discover_models",
            side_effect=lambda **kw: providers_seed_cache("vendor/vision-model", vision=True),
        ), patch.object(llm2, "_complete_openrouter_once") as p_complete2:
            seen2 = llm2.ensure_vision_known(save=saved_updates.append)
        self.assertTrue(seen2)
        self.assertTrue(llm2.last_vision_conclusive)
        self.assertEqual(saved_updates[-1], {"vision": "1", "vision_model": "vendor/vision-model"})
        p_complete2.assert_not_called()

    def test_medium4_incomplete_sse_eof_after_partial_output_raises_without_fallback(self) -> None:
        config_manager.save_openrouter_key("sk-or-v1-eof-test-12345")
        # Truncated HTTP 200 SSE stream: sends one token then closes WITHOUT [DONE] or finish_reason
        truncated_sse = _sse_bytes([
            'data: {"choices":[{"delta":{"content":"Partial token "}}]}\n\n',
        ])
        called_models: list[str] = []

        def handler(req: httpx.Request) -> httpx.Response:
            body = json.loads(req.content.decode("utf-8"))
            called_models.append(body["model"])
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=truncated_sse)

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

        self.assertEqual(received, ["Partial token "])
        self.assertEqual(ctx.exception.code, "stream_interrupted")
        self.assertTrue(ctx.exception.partial)
        self.assertFalse(ctx.exception.retryable)
        self.assertEqual(called_models, ["openai/gpt-4o-mini"])

    def test_low_interrupt_ignores_late_stream_chunks_and_clears_for_next_turn(self) -> None:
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
        # User interrupted previous turn just before a late buffered chunk & turn_end arrived
        j._interrupted = True
        j._last_out_logged = ""
        j._session_log = []
        j._dashboard = None
        j._turn_done_event = None
        j._vision_close_pending = False
        j._vision_busy = False
        j._clear_stall = lambda: None
        j._visemes = type("_V", (), {"feed_text": lambda *a: None, "reset": lambda *a: None})()
        j.session = _FakeSession([
            Msg.stream("Late stale chunk"),  # must be dropped while _interrupted=True
            Msg.turn_end(),                  # clears _interrupted for next turn
            Msg.stream("Fresh reply."),
            Msg.said("Fresh reply."),
            Msg.turn_end(),
        ])

        with self.assertRaises(RuntimeError):
            asyncio.run(j._receive_audio())

        self.assertEqual(j.ui.chunks, [("JARVIS", "Fresh reply.")])
        self.assertEqual(j._session_log, ["JARVIS: Fresh reply."])
        self.assertFalse(j._interrupted)

    def test_low_providers_overlay_test_scrubs_arbitrary_secret(self) -> None:
        import time
        import ui

        config_manager.save_providers(
            mode="pipeline",
            pipeline={"stt": "", "llm": "openrouter", "tts": ""},
        )
        ov = ui.ProvidersOverlay()
        self.addCleanup(ov.deleteLater)
        ov._edits["openrouter"]["api_key"][0].setText("custom-token-abc-xyz-987654")
        ov.show()

        with patch.object(
            ov._registry,
            "build",
            side_effect=RuntimeError("boom with custom-token-abc-xyz-987654 in body"),
        ):
            ov._test("openrouter")
            deadline = time.monotonic() + 3.0
            while "openrouter" in ov._testing and time.monotonic() < deadline:
                self._app.processEvents()
                time.sleep(0.01)
            self._app.processEvents()

        status_msg = ov._status["openrouter"].text()
        self.assertNotIn("custom-token-abc-xyz-987654", status_msg)
        self.assertIn("[REDACTED]", status_msg)

    def test_low_pipeline_engine_interrupt_emits_turn_end(self) -> None:
        class _SlowLLM:
            caps = {"tools": False, "vision": False}
            model = "slow/model"

            async def chat(self, messages, tools=None):
                yield {"text": "First long chunk that exceeds filter holdback."}
                await asyncio.sleep(5.0)
                yield {"text": "Never reached."}

        engine = PipelineEngine(llm=_SlowLLM(), stt=None, tts=None)

        async def drive():
            await engine.send_client_content(
                turns={"role": "user", "parts": [{"text": "hello"}]},
                turn_complete=True,
            )
            first_msg = await asyncio.wait_for(engine._queue.get(), timeout=2.0)
            engine.interrupt()
            end_msg = await asyncio.wait_for(engine._queue.get(), timeout=2.0)
            await engine.close()
            return first_msg, end_msg

        m1, m2 = self._run(drive())
        self.assertIsNotNone(m1.server_content.stream_chunk)
        self.assertTrue(m2.server_content.turn_complete)


def providers_seed_cache(model_id: str, *, vision: bool) -> list[dict]:
    from providers import llm_openrouter
    entry = {
        "id": model_id,
        "name": model_id,
        "display_label": model_id,
        "context_length": 128000,
        "supports_vision": vision,
        "supports_tools": True,
        "is_free": False,
    }
    llm_openrouter._MODEL_CACHE[llm_openrouter.OPENROUTER_BASE_URL] = (
        llm_openrouter.time.monotonic(),
        [entry],
    )
    return [entry]


if __name__ == "__main__":
    unittest.main(verbosity=2)
