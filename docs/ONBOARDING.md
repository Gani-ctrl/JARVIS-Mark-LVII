# Onboarding — the first conversation

The first time JARVIS is switched on (after the API-key wizard), it introduces
itself and asks five short, optional questions, then remembers the answers and
actually uses them in conversation.

## What it asks (and nothing else)

| # | Question | Stored as (`identity.*`) | How the assistant uses it |
|---|----------|--------------------------|---------------------------|
| 1 | What should I call you? | `name` (+ `user_name` in config) | Addresses you by name |
| 2 | What do you do? | `job` | Fits suggestions to your day |
| 3 | What would you most like help with? | `help_wanted` | "Mainly wants help with: …" |
| 4 | Usual working hours? | `working_hours` | Treats times outside as free time for reminders |
| 5 | Preferred reply language? | `preferred_language` | Replies in it unless you write in another |

No age, gender, address, phone or anything else is asked.

## Rules and where each is implemented

| Rule | Implementation |
|------|----------------|
| Every question skippable | `Skip` button, empty answer, or typing "skip" → `OnboardingFlow.skip()`; `Skip the rest` → `skip_all()` |
| Never ask the same thing twice | A step is *done* if answered, skipped **or already in memory** (`is_done`) |
| Resume if interrupted | Progress saved atomically after every step (`<memory file>.onboarding.json`); closing the window or killing the app resumes at the next undone question and doesn't repeat the intro |
| Stored locally, with a plain note | Shown on every screen (`storage_note()`), includes the real file path |
| Editable later | Settings → **👤 What I know about you** → edit + Save (`OnboardingFlow.edit()`); clearing a field forgets it |
| Visible "what I know" screen | Same screen; also lists everything else learned in conversation, each with ✕ |
| One-click delete | **Delete everything I know** (one button + a yes/no safety prompt) → memory file, progress file and saved name removed |
| Actually used in conversation | Answers go through `memory_manager.update_memory`, which `format_memory_for_prompt` injects into the system prompt; the `recall_memory` tool can also find them |

## Files

* `core/onboarding_flow.py` — all logic, no Qt (unit-tested)
* `gui/onboarding_chat.py` — `FirstConversationDialog` and `AboutYouDialog`
* `memory/memory_manager.py` — `delete_all_memory()` + prompt phrasing for the new facts
* `ui.py` — launches the dialog after setup / on start if unfinished; adds the settings button
* `tests/test_onboarding_flow.py` — 18 tests

## Setup, config, run

No new dependencies and **no new environment variables or keys** — the existing
`.env.example` is unchanged (it already contains only placeholders).

```
pip install -r requirements.txt
python main.py                      # first run: key wizard, then the conversation
python -m pytest tests/test_onboarding_flow.py -q
```

To see the flow again: Settings → What I know about you → *Delete everything*,
then restart.

## Known limits

* Answers reach the model when a conversation session is (re)started; if the
  Gemini Live session was already connected when you answered, the new facts
  apply from the next reconnect/launch.
* Working hours and language are free text (with quick-pick chips); they are
  passed to the model as guidance, not parsed into a schedule.
* With face recognition on, answers are stored per recognised person; the
  saved display name (`user_name`) is only synced for the default profile.
* Voice-driven onboarding (answering by speaking) is not included.
* Questions are English-only; answers can be in any language.
