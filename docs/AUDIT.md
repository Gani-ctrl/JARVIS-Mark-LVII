# JARVIS-Mark-LVII — Agent Reliability & Windows Readiness Audit

> **Status**: Audit completed on `0.6.1`.  
> **Note**: Terminal execution in this session was bound to a moved directory, so code edits and `docs/AUDIT.md` were authored directly against `/home/mohitraj8503/Documents/GitHub/JARVIS-Mark-LVII`. Git branching, pytest runs, and Windows CI builds must be run from a terminal opened in `/home/mohitraj8503/Documents/GitHub/JARVIS-Mark-LVII`.

---

## Section 1 — App Launching (`actions/open_app.py`, `core/appidentity.py`)
- **Current Behavior**: `open_app.py` resolves executables via `shutil.which` / OS handlers and falls back to `_desktop_search` (Win key + type + Enter), then polls the process table for up to 12s.
- **Root Cause**:
  1. UWP / Microsoft Store apps (e.g. WhatsApp Desktop) and Registry `App Paths` / Start Menu `.lnk` shortcuts are not queried directly before falling back to GUI search.
  2. Verification checks the process table rather than polling top-level windows (`win32gui` / `pywinauto`) and bringing an already-running window to the foreground.
- **Planned Fix**: Add structured resolver chain: (a) user-extendable aliases, (b) Registry `App Paths` + Start Menu `.lnk` fuzzy match, (c) PowerShell `Get-StartApps` + `explorer.exe shell:AppsFolder\<AppID>`, (d) `os.startfile` / `where.exe` / `shutil.which`, (e) Win-key search fallback; verify via top-level window polling (8s) + foreground restore, returning `{ok, method_used, window_title}`.

## Section 2 — WhatsApp Messaging (`plugins/whatsapp.py`)
- **Current Behavior**: Supports Meta Cloud API (`send`) and `https://wa.me/<phone>?text=` (`open_chat`), which explicitly says *"Please review and press Send in WhatsApp — the message has not been sent automatically."*
- **Root Cause**: No UI-automation flow to open WhatsApp Desktop, search/select contact, send, and verify delivery via UIA or screenshot vision check.
- **Planned Fix**: Add `send_and_verify` flow: open WhatsApp -> `Ctrl+F` -> select contact (or ask if ambiguous/missing) -> send -> verify last outgoing bubble + sent tick via UIA/vision, retrying once before reporting `"Sent to <name>: '<text>'"`.

## Section 3 — Browser Control (`actions/browser_control.py`)
- **Current Behavior**: Uses Playwright (`async_playwright`) lazily. If Playwright or Chromium is missing, `importlib.util.find_spec("playwright")` raises `ImportError` at discovery time and drops the tool.
- **Root Cause**: No fallback to driving the user's installed Chrome via keyboard shortcuts (`Ctrl+L`, `Ctrl+T`, `Ctrl+W`) when Playwright is unavailable or fails, and no persistent-profile Chrome attachment by default.
- **Planned Fix**: Prefer Playwright with persistent user profile; fall back to `chrome.exe` + `pyautogui` shortcuts, verifying page title/URL/screenshot after each action.

## Section 4 — YouTube Control (`actions/youtube_video.py`, `gui/`)
- **Current Behavior**: `youtube_video.py` opens URLs (`_open_url`), scrapes search results, and fetches transcripts, but has no playback control (pause, seek `+10s`, seek to `6:10`, speed, mute, fullscreen, captions).
- **Root Cause**: Missing playback-control action routing to both `QMediaPlayer` (in-app) and browser player shortcuts / Playwright JS (`document.querySelector('video').currentTime = ...`).
- **Planned Fix**: Add timestamp parser (`"6:10"` / `"6 minutes 10 seconds"` -> `370s`), in-app `QMediaPlayer` controls, and browser `K`/`J`/`L`/JS `video.currentTime` controls with `paused`/`currentTime` verification.

## Section 5 — "Always Attempt" Agent Behavior (`main.py`)
- **Current Behavior**: System prompt enforces language rules and tool declarations, but tools return plain strings without `{ok, evidence, error}` structure, and the model can give up after one failed attempt.
- **Root Cause**: No explicit plan -> act -> observe -> verify -> retry loop (max 8 steps) or structured tool evidence contract.
- **Planned Fix**: Update system prompt with the "never say you cannot do something until you have tried at least two different approaches" rule, and standardize tool results to `{ok, evidence, error}`.

## Section 6 — Screen-Aware Tasks (YouTube -> Circuit Diagram)
- **Current Behavior**: `screen_process` captures screenshots, but there is no dedicated workflow to pause a video, extract components/wiring via vision, and output SVG/PNG/netlist + `.ino` code.
- **Root Cause**: Missing `circuit_diagram` / screen-to-diagram action.
- **Planned Fix**: Add action that pauses playback, captures screen (`mss`), extracts components/pins/code via `core.gemini`, renders SVG/PNG (`schemdraw` / `matplotlib` / `graphviz` fallback) to `Documents/JARVIS`, and offers `.ino` export.

## Section 7 — Autonomous Research Mode (`core/tasks/`, `agents/`)
- **Current Behavior**: `web_search` returns search snippets.
- **Root Cause**: No multi-step `research(topic)` agent that reads top pages, extracts INR prices/sources/projects, saves Markdown/DOCX reports, and opens grouped browser tabs.
- **Planned Fix**: Add `research(topic)` agent using `web_search` + `browser_control`, saving a cited Markdown report to `%APPDATA%\Jarvis\reports` and opening grouped tabs.

## Section 8 — Persistent Memory & Faces (`memory/`, `core/paths.py`)
- **Current Behavior**: `core/paths.py` resolves `%APPDATA%\Jarvis`, but legacy `memory/` paths and face-recognition state may still reference `BASE_DIR` (read-only Program Files or PyInstaller `_MEIPASS`).
- **Root Cause**: Inconsistent use of `get_data_dir()` / `get_memory_dir()` across `memory/` modules and no atomic write + face-embedding persistence.
- **Planned Fix**: Route all memory/face storage through `core/paths.py` (`%APPDATA%\Jarvis\memory`), write atomically, and add `enroll` / `who is this?` / `forget <name>` with cosine-distance matching.

## Section 9 — Auto-Update (`.github/workflows/windows-release.yml`, `VERSION`)
- **Current Behavior**: Manual `.exe` installer (`installer/jarvis.iss`) and portable ZIP built on tag push, with no in-app auto-updater.
- **Root Cause**: No update checker, `latest.json` manifest, or background `updater.exe` helper.
- **Planned Fix**: Custom lightweight updater checking GitHub Releases `latest.json` against `VERSION`, verifying SHA-256, downloading to `%LOCALAPPDATA%`, applying via `updater.exe` on exit, with rollback and `docs/RELEASING.md`.

## Section 10 — Startup Annoyances (`subprocess`, `jarvis.spec`, `installer/jarvis.iss`)
- **Current Behavior**: `jarvis.spec` uses `console=False`, but some `subprocess.Popen`/`run` calls (e.g. `actions/youtube_video.py`, `actions/open_app.py`) lack `CREATE_NO_WINDOW` / `SW_HIDE`.
- **Root Cause**: Missing `creationflags=subprocess.CREATE_NO_WINDOW` on Windows helper subprocesses.
- **Planned Fix**: Centralize hidden-process helper (`startupinfo` + `CREATE_NO_WINDOW` on `win32`) and audit all `subprocess` calls.
