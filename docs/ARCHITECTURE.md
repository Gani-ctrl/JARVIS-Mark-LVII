# Architecture Overview

## Threading Model

`Mark-LVII-Jarvis` separates UI rendering from voice I/O and tool execution:

1. **Qt Main Thread (`ui.py`)**: Owns the single `QApplication` and renders the PyQt6 HUD, 3D/wireframe avatar (`core/avatar.py`), and settings drawers.
2. **Asyncio Voice Thread (`main.py`)**: Runs the voice session, wake-word loop, and `providers/engine_pipeline.py` turn lifecycle (`hear -> think -> tools -> speak`).
3. **Worker Threads (`actions/`, `plugins/`)**: All tools execute on worker threads. They **must never** create or mutate Qt widgets directly; instead, they call thread-safe methods on `JarvisUI` (`player.write_log`, `player.show_content`, `player.show_quiz`, `player.show_review`, `player.show_video`).

## Core Modules

| Directory / File | Responsibility |
|---|---|
| `main.py` | Entrypoint, asyncio loop, tool registration, and session lifecycle. |
| `ui.py` | PyQt6 HUD, avatar rendering, and thread-safe `JarvisUI` signals. |
| `core/gemini.py` | Gemini API client with deadlines and fallback tiers (`FAST`, `SMART`). |
| `core/llm_client.py` | Unified LLM client wrapper. |
| `core/plugin_loader.py` | Auto-discovers `plugins/*.py` (skipping `_*.py` helpers). |
| `providers/engine_pipeline.py` | Modular turn pipeline connecting STT, LLM, tool dispatch, and TTS. |
| `providers/llm_openai.py` | OpenAI-compatible & Ollama streaming LLM provider with tool-call reassembly. |
| `providers/stt_whisper.py` | Local speech-to-text using Whisper. |
| `providers/tts_piper.py` | Local text-to-speech using Piper ONNX voice models. |
| `actions/` | Built-in tools (browser, desktop, files, reminders, RAG, system monitor). |
| `plugins/` | User plugins (`calendar.py`, `gmail.py`, `whatsapp.py`, `gesture_studio.py`). |
| `memory/` | Persistent configuration (`config_manager.py`) and long-term JSON memory (`memory_manager.py`). |
| `dashboard/` | Local web dashboard (`server.py`, `static/`). |
