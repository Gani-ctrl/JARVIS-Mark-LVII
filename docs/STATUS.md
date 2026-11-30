# Mark-LVII-Jarvis — Capability Audit & Roadmap

> **Scoring Method**: Each capability is scored 0–100% based on code inspection and executed tests (`providers/_tests.py`). Overall completion is the unweighted mean across all 12 core Jarvis-class capabilities.

## 1. Capability Audit

| Capability | Status | Score | Justification | Evidence (File / Symbol) |
|---|---|---|---|---|
| **Voice Input (STT)** | Done | 90% | Supports Gemini Live audio and local Whisper STT (`faster-whisper` / `stt_whisper.py`). | `providers/stt_whisper.py`, `core/stt.py` |
| **Voice Output (TTS)** | Done | 90% | Supports Piper ONNX local voices (`en_US-lessac-medium.onnx`, `ar_JO-kareem-low.onnx`), ElevenLabs, and system TTS with language detection. | `providers/tts_piper.py`, `providers/tts_elevenlabs.py`, `core/tts.py` |
| **Wake Word** | Partial | 70% | Wake word listener exists, but accuracy/false-positive tuning varies by mic hardware. | `core/wake_word.py`, `core/audio_devices.py` |
| **Memory & RAG** | Partial | 75% | Long-term JSON memory (`long_term.json`) and local RAG exist; lacks vector DB scaling and automatic memory pruning. | `memory/memory_manager.py`, `actions/rag.py`, `actions/memory_tools.py` |
| **System Control & App Launching** | Done | 85% | Cross-platform app launching, desktop control, Wayland support, and system monitoring. | `actions/open_app.py`, `actions/desktop.py`, `actions/computer_control.py`, `core/wayland.py` |
| **Web Search & Browser Automation** | Done | 85% | Web search and Playwright-based browser control. | `actions/web_search.py`, `actions/browser_control.py` |
| **File Operations** | Done | 85% | Read, write, search, and file processing tools. | `actions/file_controller.py`, `actions/file_processor.py` |
| **Vision / Screen Awareness** | Partial | 70% | Screen capture/processing and vision capability detection in `providers/llm_openai.py`, but local vision models require manual setup. | `actions/screen_processor.py`, `core/screenview.py`, `core/screenact.py` |
| **Calendar, Email & Messaging** | Partial | 75% | Custom plugins for Gmail, Google Calendar, and WhatsApp exist, but require manual OAuth/credentials setup. | `plugins/gmail.py`, `plugins/calendar.py`, `plugins/whatsapp.py` |
| **Gesture Control** | Partial | 65% | Gesture Studio plugin integrated from upstream PR #167; requires webcam + MediaPipe/OpenCV tuning. | `core/gesture_engine.py`, `plugins/gesture_studio.py` |
| **Multi-Step Planning & Background Tasks** | Partial | 70% | Background monitor, routines, and task engine exist, but complex multi-step tool chains depend heavily on model quality. | `actions/background_tasks.py`, `actions/routines.py`, `core/tasks/` |
| **Smart Home** | Missing | 10% | No dedicated Home Assistant / MQTT / IoT integration; would require a custom plugin. | — |

**Overall Completion**: **~72%** (mean of the 12 capabilities above).

## 2. Known Bugs, Fragile Areas & Security Risks

- **Security — Unchecked Command/Desktop Execution**: `actions/computer_control.py`, `actions/desktop.py`, and `actions/dev_agent.py` can execute system commands or UI actions. When paired with an uncensored local model, missing confirmation gates (`core/confirm.py`) pose a high risk.
- **Security — Credential Storage**: `config/api_keys.json` stores plaintext keys locally (now gitignored, but not OS-keychain encrypted).
- **Fragility — `ui.py` Monolith**: `ui.py` is >7,000 lines, making UI merges and theme updates brittle.
- **Fragility — Heavy `actions/browser_control.py`**: Playwright profile/tab handling can fail if browser processes crash or lock the profile directory.
- **Tech Debt — Windows vs. Linux Parity**: Some scripts (`setup.py`, `main.py`) have Windows-specific workarounds (`CREATE_NO_WINDOW`, `cp1252` UTF-8 reconfigure) alongside Linux Wayland helpers (`core/wayland.py`).

## 3. Fork Provenance: Original vs. Upstream PRs

### Original to `Mark-LVII-Jarvis`
- Custom plugins: `plugins/calendar.py`, `plugins/gmail.py`, `plugins/whatsapp.py`.
- Linux Wayland support (`core/wayland.py`), `mark-liv.desktop`, `run.sh`.
- Custom `advanced_settings.py`, `actions/rag.py`, `actions/memory_tools.py`, `actions/system_assistant.py`.
- Bundled Piper ONNX voices (`en_US-lessac-medium.onnx`, `ar_JO-kareem-low.onnx`).
- Heavily customized `ui.py`, `main.py`, and `actions/browser_control.py`.

### Integrated from `FatihMakes/Mark-LVII` (branch `integrate-upstream-prs`)
- **PR #167**: Gesture Studio (`core/gesture_engine.py`, `plugins/gesture_studio.py`, `GESTURE_STUDIO.md`).
- **PR #169**: Default startup briefing to off (`memory/config_manager.py`).
- **PR #147**: Fixed `.gitignore` patterns.
- **PR #116**: UTF-8 stdout/stderr reconfigure in `main.py` and `pip-system-certs` in `requirements.txt`.
- **PR #89**: Fixed `setup.py` `UnicodeEncodeError` on Windows consoles.

## 4. Prioritized Implementation Plan

| Priority | Item | Effort | Dependencies |
|---|---|---|---|
| **P0** | Add mandatory confirmation gates (`core/confirm.py`) & command allowlist for shell/destructive tools when using uncensored local models | 1–2 days | None |
| **P0** | Add dedicated `ollama` provider preset & health-check/auto-fallback in `core/llm_client.py` | 1 day | `providers/llm_openai.py` |
| **P1** | Split `ui.py` monolith into modular `gui/` components | 3–5 days | None |
| **P1** | Add automated integration tests for `actions/` and `plugins/` (currently only `providers/_tests.py` has 105 unit tests) | 2–3 days | None |
| **P2** | Add Home Assistant / MQTT smart-home plugin | 2 days | `core/plugin_loader.py` |
| **P2** | Upgrade `actions/rag.py` to use a lightweight vector index (e.g., FAISS / Chroma) | 2–3 days | None |
