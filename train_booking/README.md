# Train Ticket Booking (`train_booking`)

A JARVIS module that books Indian railway tickets end-to-end from a plain
request — "book 2 tickets Pune to Delhi on 20 Dec in 3A" — through a staged
Playwright pipeline: intent parsing, station resolution, train search,
availability checks, passenger details, login/captcha handoff to a human,
fare approval, PNR verification and a local itinerary file.

## What it does

- Parses free text into a `BookingIntent` (from, to, date, class, passengers)
  and asks **one** clarifying question per missing field.
- Resolves station codes, spelling variants ("Dilli", "N Delhi") and
  multi-station cities (Delhi, Mumbai, Pune).
- Reads the results grid and per-class availability (AVL / RAC / WL), and
  **re-checks availability just before commit**.
- Fills passenger details, pauses for human login/captcha, shows a fare
  breakup and requires an explicit `yes` — anything else stops the run.
- Verifies the 10-digit PNR and writes `itinerary.json` locally.

## Setup

```bash
pip install -r requirements.txt      # playwright is already a dependency
python -m playwright install chromium
cp .env.example .env                  # then edit if needed
```

## Config (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `DRY_RUN` | `true` | Dry run is the default: no real submit, no real payment. |
| `HEADLESS` | `false` | `true` hides the browser window. |
| `SCREENSHOT_DIR` | `./replay` | Replay screenshots + `log.jsonl` per run. |
| `STATE_DIR` | `./replay` | Saved stage state for `--resume`. |
| `ITINERARY_PATH` | `./itinerary.json` | Local booking ledger (duplicate check). |
| `BOOKING_BASE_URL` | mock site | Optional booking target. **Setting this forces dry run** — an untested adapter can never reach a real payment. |
| `IRCTC_USERNAME` / `IRCTC_PASSWORD` | empty | Placeholders for a real adapter; never committed. |

## How to run

```bash
# Dry run against the bundled mock site (default)
python -m train_booking "book 2 tickets Pune to Delhi on 20 Dec in 3A"

# Resume a run that stopped at login/captcha
python -m train_booking --resume run_1730000000

# Tests
python -m unittest tests.test_train_booking -v
```

Inside JARVIS the `train_booking` plugin exposes the same flow as a tool —
but **only the command-line version supports the interactive steps**
(station choice, passenger details, captcha handoff, fare approval). The
plugin runs with blank answers, so it completes only fully-specified
requests and always stops at the payment gate. Use
`python -m train_booking` for real bookings.

## Safety

- **Dry run is the default** (`DRY_RUN=true`): the pay button is never clicked.
- Login and captcha **always hand off to a human** — captcha is never solved
  by automation; the run saves state and resumes on Enter.
- Payment requires an explicit `yes`; `no` or an empty answer stops the run.
- A custom `BOOKING_BASE_URL` forces dry run — untested adapters never pay.
- Dry-run itinerary entries are ignored by the duplicate-booking check, so
  practising a request never blocks a later real booking.

## Replay & resume

Every step writes `replay/<run_id>/step_NN.png` and a JSON line in
`log.jsonl`. State is saved after each stage, so `--resume <run_id>`
continues exactly where a run stopped.

## Known limits

- The demo runs against `mock_site/index.html`, a local mock of the booking
  flow — **not** the real IRCTC site. A real-site adapter is not implemented
  or tested.
- The station list (`stations_data.json`) is curated and partial.
- Tatkal handling warns/blocks outside the booking window but is not
  exhaustively tested against the real quota rules.
- The mock's PNR is synthetic; real PNR formats may vary.
- Network-drop retry covers the passenger-submit step only.
- Dates are only understood after the word "on" — "Pune to Delhi 20 Dec 3A"
  will ask for the date.
- Run IDs are timestamp-based (one per second); two runs started in the same
  second could collide.
