<div align="center">
  <img src="config/jarvis-128.png" alt="Mark-LVII-Jarvis Logo" width="96" />
  <h1>Mark-LVII-Jarvis</h1>
  <p><strong>A Python desktop AI voice assistant and automation agent with a PyQt6 HUD, Gemini Live &amp; local Ollama support, Whisper STT, Piper TTS, and extensible plugins.</strong></p>

  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-CC%20BY--NC%204.0-blue.svg" alt="License: CC BY-NC 4.0"></a>
    <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB.svg?logo=python&logoColor=white" alt="Python 3.10+">
    <img src="https://img.shields.io/badge/Platform-Linux%20%7C%20Windows%20%7C%20macOS-lightgrey.svg" alt="Platform">
    <a href="https://github.com/mohitraj8503/Mark-LVII-Jarvis/stargazers"><img src="https://img.shields.io/github/stars/mohitraj8503/Mark-LVII-Jarvis?style=social" alt="GitHub Stars"></a>
    <a href="https://github.com/mohitraj8503/Mark-LVII-Jarvis/commits/main"><img src="https://img.shields.io/github/last-commit/mohitraj8503/Mark-LVII-Jarvis" alt="Last Commit"></a>
  </p>
</div>

---

**Mark-LVII-Jarvis** is a personalized fork of [FatihMakes/Mark-LVII](https://github.com/FatihMakes/Mark-LVII). It combines a real-time PyQt6 holographic-style HUD with voice interaction, desktop and browser automation, local RAG, and modular plugins for daily workflows.

## Screenshots

<p align="center">
  <img src="docs/screenshots/hud.png" alt="Mark-LVII-Jarvis HUD" width="85%" />
</p>
<p align="center">
  <img src="docs/screenshots/settings.png" alt="Unified Settings" width="48%" />
  <img src="docs/screenshots/wizard.png" alt="First-Run Setup Wizard" width="48%" />
</p>

## Features

- **Voice & Wake Word**: Real-time audio pipeline supporting Gemini Live, local Whisper STT (`providers/stt_whisper.py`), local Piper TTS (`providers/tts_piper.py`), and wake-word detection (`core/wake_word.py`).
- **Desktop & Browser Automation**: Launch apps, control windows, manage files, run terminal/system tasks, and automate web workflows via Playwright (`actions/browser_control.py`, `core/wayland.py`).
- **Modular Plugin System**: Auto-loaded plugins in `plugins/` including Gmail (`gmail.py`), Google Calendar (`calendar.py`), WhatsApp (`whatsapp.py`), and Gesture Studio (`gesture_studio.py`).
- **Memory & Local RAG**: Persistent JSON memory (`memory/memory_manager.py`) and document retrieval (`actions/rag.py`).
- **Dual LLM Support**: Run online with Google Gemini or offline/locally via OpenAI-compatible endpoints such as **Ollama** (`providers/llm_openai.py`, `core/llm_client.py`).
- **Web Companion Dashboard**: Local web UI (`dashboard/server.py`) for remote monitoring and interaction.

## Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/mohitraj8503/Mark-LVII-Jarvis.git
cd Mark-LVII-Jarvis

# 2. Create a virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Run the provider self-test suite (no API key required)
.venv/bin/python providers/_tests.py

# 4. Launch Jarvis
.venv/bin/python main.py
```

## Configuration

Settings and API keys are stored in `config/api_keys.json` (gitignored) and managed through `memory/config_manager.py` or the in-app **Settings** panel (`advanced_settings.py`, `ui.py`).

- **Online Mode (Gemini)**: Add your `GEMINI_API_KEY` in Settings.
- **Offline / Local Mode (Ollama)**: Select `Ollama` / `My Own Setup` in the Providers panel, set the base URL to `http://127.0.0.1:11434/v1`, and specify your local model (e.g. `qwen3:8b`). See [docs/OFFLINE_MODEL.md](docs/OFFLINE_MODEL.md) for details.

## Usage Examples

- _"Open Firefox and search for Python 3.13 release notes."_
- _"Check my unread emails and summarize them."_
- _"Set a reminder for 5 PM to review the pull request."_
- _"What's on my calendar tomorrow?"_

## Architecture Overview

```mermaid
flowchart LR
    Mic[Microphone / Wake Word] --> STT[STT: Whisper / Gemini Live]
    STT --> Core[Engine Pipeline / LLM Client]
    Core --> Online[Gemini API]
    Core --> Local[Ollama / OpenAI-Compatible]
    Core --> Tools[Actions & Plugins]
    Tools --> Desktop[Desktop / Browser / Files]
    Core --> TTS[TTS: Piper / ElevenLabs / System]
    TTS --> Speaker[Speaker]
    Core <--> UI[PyQt6 HUD & Web Dashboard]
```

For a detailed breakdown of modules and threading rules, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Roadmap & Status

- **Capability Audit & Roadmap**: [docs/STATUS.md](docs/STATUS.md)
- **Offline & Uncensored Local Model Guide**: [docs/OFFLINE_MODEL.md](docs/OFFLINE_MODEL.md)

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) before opening a pull request.

## License & Credits

- **License**: [Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)](LICENSE). Commercial use is not permitted.
- **Original Project**: Forked from [FatihMakes/Mark-LVII](https://github.com/FatihMakes/Mark-LVII) by **FatihMakes**.
