# Manual QA Checklist (Windows)

- [ ] **App Launch**: "Open Google Chrome" and "Open WhatsApp" open and bring windows to the foreground.
- [ ] **WhatsApp**: Send a message to a contact and verify delivery tick + `"Sent to <name>"` confirmation.
- [ ] **Browser**: Search in Chrome, open/switch/close tabs, scroll.
- [ ] **YouTube**: Pause, forward 10s, seek to `6:10`, mute, fullscreen.
- [ ] **Screen-Aware**: Pause an Arduino video and generate a circuit diagram + `.ino` file.
- [ ] **Research**: Ask "I want to build X. Research it." -> Markdown report saved + tabs opened.
- [ ] **Face Memory**: Enroll face -> restart app -> "Who is this?" recognizes user.
- [ ] **Auto-Update**: `core/updater.py` detects newer GitHub Release tag and verifies SHA-256.
- [ ] **No Console Flash**: Launch `Jarvis.exe` with zero CMD/PowerShell window flashing.
