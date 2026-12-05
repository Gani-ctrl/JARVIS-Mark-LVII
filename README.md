<div align="center">
  <img src="assets/icons/jarvis-128.png" alt="JARVIS — MARK LVII Logo" width="96" />
  <h1>JARVIS — MARK LVII</h1>
  <p><strong>Windows AI Desktop Assistant · 3D Holographic HUD · Voice &amp; Screen Automation · Real Integrations</strong></p>

  <p>
    <a href="https://github.com/mohitraj8503/Mark-LVII-Jarvis/releases/latest"><img src="https://img.shields.io/badge/Release-v0.6.0-7770ea.svg" alt="Release v0.6.0"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-CC%20BY--NC%204.0-blue.svg" alt="License: CC BY-NC 4.0"></a>
    <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6.svg?logo=windows&logoColor=white" alt="Windows">
    <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg?logo=python&logoColor=white" alt="Python 3.11+">
  </p>
</div>

---

## Install & Run (Windows)

```mermaid
flowchart LR
    A["Download JARVIS-Setup.exe"] --> B["Install (Per-User, No Admin)"]
    B --> C["Launch JARVIS"]
    C --> D["Enter & Verify Gemini API Key"]
    D --> E["Use Voice, HUD & Automation"]
```

1. Download **`JARVIS-Setup.exe`** from [Releases](https://github.com/mohitraj8503/Mark-LVII-Jarvis/releases/latest).
2. Run the installer (per-user install to `%LOCALAPPDATA%\Programs\Jarvis`, no Python or Node.js required).
3. Launch **JARVIS** and complete the 4-step **Onboarding Wizard** (API key encrypted locally via Windows DPAPI in `%APPDATA%\Jarvis`).

---

## Screenshots

<p align="center">
  <img src="docs/screenshots/hud.png" alt="JARVIS — MARK LVII Holographic HUD" width="92%" />
</p>
<p align="center">
  <img src="docs/screenshots/wizard.png" alt="Welcome to JARVIS — Onboarding Wizard" width="48%" />
  <img src="docs/screenshots/ready.png" alt="JARVIS Is Ready — DPAPI Verified" width="48%" />
</p>
<p align="center">
  <img src="docs/screenshots/engine.png" alt="AI Engine &amp; Models" width="48%" />
  <img src="docs/screenshots/appearance.png" alt="Appearance &amp; Hologram Accent" width="48%" />
</p>
<p align="center">
  <img src="docs/screenshots/memory.png" alt="Memory &amp; Context" width="48%" />
</p>

---

## System Architecture

```mermaid
flowchart TD
    UI["PyQt6 Holographic HUD (ui.py / gui/)"] -->|Thread-Safe Signals| CORE["Voice & Agent Core (main.py)"]
    CORE --> LLM["AI Engine (core/gemini.py · Ollama)"]
    CORE --> AUTO["Windows Automation (pyautogui · pywinauto · mss)"]
    CORE --> MEDIA["In-App YouTube Player (yt-dlp · QtMultimedia)"]
    CORE --> INT["Integrations Manager (core/integrations.py)"]
    INT --> GMAIL["Gmail (OAuth2)"]
    INT --> DRIVE["Google Drive (OAuth2)"]
    INT --> CAL["Google Calendar (OAuth2)"]
    INT --> WA["WhatsApp Desktop"]
```

---

## Integration Connection Lifecycle

```mermaid
stateDiagram-v2
    [*] --> NotConnected
    NotConnected --> Connecting: Click Connect
    Connecting --> Connected: API & Identity Verified
    Connecting --> ConnectionError: Auth / Network Failed
    Connected --> Enabled: Toggle ON
    Enabled --> Connected: Toggle OFF (Keeps Auth)
    Connected --> NotConnected: Disconnect (Revokes & Clears)
```

---

## Key Capabilities

| Module | What It Does |
|---|---|
| **3D Holographic HUD** | Real-time audio-reactive 3D mesh, custom Hue Wheel accent, system telemetry (CPU/RAM/GPU/Temp/Disk) |
| **Voice & Wake Word** | Gemini Live, local Whisper STT, Piper TTS, push-to-talk & wake-word |
| **Windows Screen Control** | Mouse, keyboard, clipboard, window management, and UI Automation |
| **In-App YouTube** | Search and play YouTube videos directly inside the JARVIS HUD |
| **Real Integrations** | Explicit OAuth2 connection + independent Enable/Disable for Gmail, Drive, Calendar & WhatsApp |

---

## Developer Setup (From Source)

```powershell
git clone https://github.com/mohitraj8503/Mark-LVII-Jarvis.git
cd Mark-LVII-Jarvis
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

---

---

## What's New & Improved (Beyond Original Base)

- **Modern Dark Holographic UI & Theme Engine**: Redesigned PyQt6 shell (`gui/modern_shell.py`), custom Indigo (`#7770ea`) theme, crash-free live Hue Wheel accent picker (`gui/color_picker.py`), `What Can I Do?` capabilities showcase, Developer Support quick-links, and real-time system telemetry (CPU, RAM, GPU, Temp, Disk).
- **Windows-First Packaging & Branding**: Per-user `JARVIS-Setup.exe` (Inno Setup + PyInstaller onedir) with multi-resolution `jarvis.ico` (`16`–`256`), `AppUserModelID` taskbar grouping, and zero manual Python/Node setup.
- **DPAPI Onboarding & Secret Security**: 4-screen `OnboardingWizard` (`gui/onboarding.py`) with live Gemini API key verification, Windows DPAPI encrypted key storage in `%APPDATA%\Jarvis`, and Limited Mode fallback.
- **Real OAuth2 Integrations (`core/integrations.py`)**: Replaced all default-ON fake toggles with an explicit `Not Connected -> Connecting -> Connected -> Enabled` lifecycle, live API/identity verification, and real Disconnect/Revoke for Gmail, Google Drive, Google Calendar, and WhatsApp.
- **Release-Blocking Authenticode Pipeline**: Updated `.github/workflows/windows-release.yml` with inner-then-outer `signtool` + `signtool verify /pa /v` verification and `SHA256SUMS.txt` checksums.
- **Full Desktop & Media Automation**: Bundled `pyautogui`, `pyperclip`, `pywinauto`, `mss`, `cv2`, and `yt-dlp` in `jarvis.spec` for in-app YouTube playback and Windows screen/UI automation.

<p align="center">
  Made by <strong>Mohit Raj</strong> · Initially forked from <a href="https://github.com/FatihMakes/Mark-LVII">FatihMakes/Mark-LVII</a> (CC BY-NC 4.0) and extensively upgraded.
</p>
