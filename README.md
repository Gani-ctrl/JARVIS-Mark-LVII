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
| **Flight Booking Sandbox** | Compare one-way, return, and multi-city flights; review sample fare rules; confirm simulated booking handoffs on the HUD |
| **Real Integrations** | Explicit OAuth2 connection + independent Enable/Disable for Gmail, Drive, Calendar & WhatsApp |

---

## First Conversation (Onboarding)

After setup, JARVIS asks five optional questions (name, what you do, what you want help with, working hours, language), stores the answers **only on your computer**, and uses them in conversation. Edit or delete everything anytime from Settings → **What I know about you**. Details: [docs/ONBOARDING.md](docs/ONBOARDING.md).

## Developer Setup (From Source)

```powershell
git clone https://github.com/mohitraj8503/JARVIS-Mark-LVII.git
cd JARVIS-Mark-LVII
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

### Flight Booking Sandbox

The `flight_booking` action supports one-way, return, and multi-city searches,
fare comparisons, optional seat-map review, passenger review, and an explicit
HUD approval step. Start JARVIS with `python main.py`, then ask it to search for
a flight or use the `flight_booking` action workflow described in
[docs/FLIGHT_BOOKING.md](docs/FLIGHT_BOOKING.md).

Dry-run mode is enabled by default and uses fictional fares and sample booking
data. Approval only simulates the handoff: the app does not collect card
details, charge a payment method, or issue a live ticket. Passenger and contact
details are not written to the local itinerary or replay log.

Run the focused tests with:

```powershell
python -m unittest tests/test_flight_booking.py -v
```

Live search is search-only and depends on the configured browser and Gemini
provider. Live seat maps and fare grids are not integrated. See the flight
booking guide for workflow examples, failure scenarios, and other limitations.

---

---

## Electrical diagrams

With JARVIS running and an assistant provider configured, type or say
“Draw a 5 V battery, a 330 ohm resistor and an LED in series.” You can also
ask for a block diagram, for example “Draw an electronics block diagram
with a temperature sensor feeding an ESP32 over I2C and the ESP32 sending
readings to an OLED over SPI.”

The tool previews the diagram and lists its components in the HUD. It saves
`circuit_diagram.svg`, `circuit_diagram.png`, and `components.csv` to a new
folder under Desktop → `JARVIS_Circuits` after checking the connections and
reading back the exports. To choose a different directory, set
`JARVIS_DIAGRAM_DIR` in the environment before running `python main.py` (see
`.env.example`). No extra packages or API credentials are needed beyond the
app's normal setup. If you run JARVIS without Gemini, select a model under
**Settings → Engine & Providers → Background Requests** for diagram planning.
Request a Word guide to include a `.docx` file and, when applicable, an
Arduino or ESP32 sketch.

When essential details are missing, JARVIS asks one question. Follow up in the
same conversation. A block request with explicit links such as “Sensor feeds
controller. Controller feeds display.” draws those links directly. The renderer supports up to 10 components and 16 block links,
common two-pin symbols (battery, resistor, capacitor, inductor, diode, LED and
switch), ports, and generic modules with 2–6 named pins. In larger schematics,
matching net labels indicate a connection. Verification checks topology and
file integrity. The tool does not simulate electrical behavior, size components,
or certify designs for construction.

Run the diagram checks with `python -m unittest discover -s tests -p test_electrical_diagram.py -v`.

## How This Is Better Than the Original

- **Install Like Any Normal Windows App**: Before, you had to install Python, run terminal commands, and set up everything manually. Now you just download `JARVIS-Setup.exe`, double-click, and start using it in 30 seconds.
- **Simple Welcome Screen Instead of Editing Files**: Before, you had to open hidden config files to paste your API key. Now a clean welcome screen guides you step-by-step and keeps your key locked safely on your PC.
- **Real Account Status (No Confusion)**: Before, apps like Gmail and Google Drive looked "turned on" even when nothing was connected. Now JARVIS clearly shows whether your account is actually linked or not.
- **Smoother, Crash-Free Look & Feel**: Fixed crashes when picking custom colors, added a "What Can I Do?" guide for beginners, and added quick buttons to message the developer.
- **Everything Works Right After Install**: Ask JARVIS to send a WhatsApp message, organize your files, clean up your Gmail or Google Drive, or play a song or Sourav Joshi vlog right inside the app — everything works out of the box.

<p align="center">
  Made by <strong>Mohit Raj</strong> · Initially forked from <a href="https://github.com/FatihMakes/Mark-LVII">FatihMakes/Mark-LVII</a> (CC BY-NC 4.0) and extensively upgraded.
</p>
