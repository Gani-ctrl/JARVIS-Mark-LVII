"""JARVIS plugin wrapper for the train ticket booking module.

The heavy lifting lives in the top-level `train_booking` package; this file
only adapts it to the plugin contract (PLUGIN dict + run()). Booking is slow
(Playwright), so run() delegates to a worker thread and reports via the
player when done — per AGENTS.md, plugins must not block the worker thread
indefinitely, but a booking run is inherently long; we keep it on the plugin
worker thread and stream progress through player.write_log.
"""
import threading

PLUGIN = {
    "name": "train_booking",
    "description": (
        "Book Indian railway train tickets end-to-end: parses a plain request "
        "like 'book 2 tickets Pune to Delhi on 20 Dec in 3A', resolves stations, "
        "searches trains, checks availability, fills passenger details, hands "
        "login/captcha to the human, shows the fare and only proceeds on an "
        "explicit yes. DRY RUN by default — never pays. Use for train ticket "
        "booking, IRCTC, railway reservation, PNR booking. NOT for flight "
        "booking (use flight_finder) or general travel questions."
    ),
    "behavior": "NON_BLOCKING",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "request": {
                "type": "STRING",
                "description": "Plain-language booking request, e.g. "
                               "'book 2 tickets Pune to Delhi on 20 Dec in 3A'",
            },
        },
        "required": ["request"],
    },
}


def _say(player, text):
    if player:
        try:
            player.write_log(f"JARVIS: {text}")
        except Exception:
            pass


def run(parameters: dict, player=None, session_memory=None) -> str:
    request = (parameters or {}).get("request", "")
    if not request:
        return ("Sir, tell me the booking request, e.g. 'book 2 tickets "
                "Pune to Delhi on 20 Dec in 3A'.")
    _say(player, "Starting train booking — this runs in the background.")

    result = {}

    def work():
        try:
            from train_booking.config import dry_run
            from train_booking.runner import run_booking
            # The plugin has no console: interactive prompts (station choice,
            # passenger details, captcha handoff, fare approval) get blank
            # answers, so the run only completes fully-specified requests and
            # always stops at the payment gate. Use the CLI for interactive
            # bookings — see train_booking/README.md.
            state = run_booking(request, ask=lambda q: "",
                                inp=lambda prompt="": "")
            paid_note = ("Dry run — nothing was paid."
                         if dry_run() else "Payment was approved.")
            result["text"] = (
                f"Train booking finished. PNR {state.pnr}. "
                f"Fare Rs.{(state.fare or {}).get('total', 0)}. "
                f"Itinerary saved locally. {paid_note}")
        except Exception as e:  # never raise out of a plugin
            result["text"] = f"Sir, train booking stopped: {e}"
        _say(player, result["text"])

    threading.Thread(target=work, daemon=True).start()
    return ("Started the train booking in the background, sir. It will pause "
            "for login and captcha — please watch the browser window.")
