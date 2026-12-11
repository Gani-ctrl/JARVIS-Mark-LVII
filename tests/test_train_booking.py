"""Tests for the train_booking module (mock site + unit tests)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from train_booking import availability as avail
from train_booking.errors import (DuplicateBookingError, IntentError,
                                  LayoutChangeError, NoSeatsError,
                                  PaymentDeclinedError, StationResolutionError,
                                  TatkalWindowError)
from train_booking.intent import parse_intent
from train_booking.payment_gate import FareBreakdown, approve
from train_booking.stations import resolve_station

TODAY = date.today()


def _next_weekday():
    d = TODAY.fromordinal(TODAY.toordinal() + 7)
    return d.strftime("%d %b")


class IntentTests(unittest.TestCase):
    def test_full_request(self):
        intent = parse_intent(
            f"Book 2 tickets Pune to Delhi on {_next_weekday()} in 3A")
        self.assertEqual(intent.origin_raw.lower(), "pune")
        self.assertEqual(intent.destination_raw.lower(), "delhi")
        self.assertEqual(intent.travel_class, "3A")
        self.assertEqual(intent.passenger_count, 2)
        self.assertEqual(len(intent.passengers), 2)

    def test_missing_date_asks_one_question(self):
        questions = []

        def ask(q):
            questions.append(q)
            return "20 Dec"

        intent = parse_intent("book tickets Pune to Delhi in 3A", ask=ask)
        self.assertEqual(len(questions), 1)
        self.assertIn("date", questions[0].lower())
        self.assertEqual(intent.travel_date.month, 12)

    def test_missing_everything_raises_single_question(self):
        with self.assertRaises(IntentError) as ctx:
            parse_intent("book train tickets")
        self.assertIn("stations", str(ctx.exception).lower())


class StationTests(unittest.TestCase):
    def test_code(self):
        st = resolve_station("NDLS")
        self.assertEqual(st.code, "NDLS")

    def test_misspelling_dilli(self):
        st = resolve_station("Dilli")
        self.assertEqual(st.code, "DLI")

    def test_ambiguous_city_asks(self):
        questions = []

        def ask(q):
            questions.append(q)
            return "NDLS"

        st = resolve_station("Delhi", ask=ask)
        self.assertEqual(st.code, "NDLS")
        self.assertEqual(len(questions), 1)
        self.assertIn("NDLS", questions[0])

    def test_ambiguous_city_without_ask_raises(self):
        # 'Delhi' maps to several stations -> must ask, and without an ask
        # callback it raises instead of guessing.
        with self.assertRaises(StationResolutionError):
            resolve_station("Delhi")


class PaymentGateTests(unittest.TestCase):
    def _fare(self):
        return FareBreakdown(base_fare=2500, reservation_charge=120,
                             superfast_charge=90, gst=140,
                             convenience_fee=20)

    def test_no_stops(self):
        with self.assertRaises(PaymentDeclinedError):
            approve(self._fare(), ask=lambda q: "no")

    def test_empty_stops(self):
        with self.assertRaises(PaymentDeclinedError):
            approve(self._fare(), ask=lambda q: "")

    def test_yes_continues(self):
        self.assertTrue(approve(self._fare(), ask=lambda q: "yes"))

    def test_case_insensitive_yes(self):
        self.assertTrue(approve(self._fare(), ask=lambda q: " YES "))


class TatkalTests(unittest.TestCase):
    def test_ac_opens_1000(self):
        # Travel tomorrow; now 09:00 -> blocked for AC.
        now = datetime.combine(TODAY, time(9, 0))
        with self.assertRaises(TatkalWindowError):
            avail.check_tatkal_window(TODAY.fromordinal(TODAY.toordinal() + 1),
                                      "3A", "TQ", now=now)

    def test_after_window_ok(self):
        now = datetime.combine(TODAY, time(10, 30))
        avail.check_tatkal_window(TODAY.fromordinal(TODAY.toordinal() + 1),
                                  "3A", "TQ", now=now)  # should not raise

    def test_general_quota_never_blocked(self):
        now = datetime.combine(TODAY, time(0, 0))
        avail.check_tatkal_window(TODAY.fromordinal(TODAY.toordinal() + 1),
                                  "SL", "GN", now=now)

    def test_premium_tatkal_is_pt_not_tq(self):
        intent = parse_intent(
            f"book 1 ticket Pune to Delhi on {_next_weekday()} "
            "in 3A premium tatkal")
        self.assertEqual(intent.quota, "PT")
        self.assertTrue(intent.tatkal)


class ReplayResumeTests(unittest.TestCase):
    def test_step_counter_continues_after_resume(self):
        from train_booking.replay import ReplayLogger
        with tempfile.TemporaryDirectory() as td:
            r1 = ReplayLogger(td, "run_x")
            r1.step("a", screenshot=b"\x89PNG fake")
            r1.step("b", screenshot=b"\x89PNG fake")
            # simulate resume: new logger on same run dir
            r2 = ReplayLogger(td, "run_x")
            entry = r2.step("c", screenshot=b"\x89PNG fake")
            self.assertEqual(entry["step"], 3)
            self.assertTrue((r2.run_dir / "step_03.png").exists())
            self.assertTrue((r2.run_dir / "step_01.png").exists())


class PassengerPromptTests(unittest.TestCase):
    def test_collects_real_details(self):
        from train_booking.passengers import prompt_passengers
        answers = iter(["Ravi Kumar, 34, M, LK", ""])
        pax = prompt_passengers(2, ask=lambda q: next(answers, ""))
        self.assertEqual(pax[0].name, "Ravi Kumar")
        self.assertEqual(pax[0].age, 34)
        self.assertEqual(pax[0].gender, "M")
        self.assertEqual(pax[1].name, "Passenger 2")  # blank -> default

    def test_invalid_details_fall_back(self):
        from train_booking.passengers import prompt_passengers
        pax = prompt_passengers(1, ask=lambda q: "yes")
        self.assertEqual(pax[0].name, "Passenger 1")


class DuplicateTests(unittest.TestCase):
    def test_duplicate_detected(self):
        with tempfile.TemporaryDirectory() as td:
            it = Path(td) / "itinerary.json"
            it.write_text(json.dumps([{
                "pnr": "1234567890",
                "intent": {"origin": "Pune", "destination": "Delhi",
                           "date": "2026-12-20", "class": "3A",
                           "passenger_count": 2},
            }]))
            os.environ["ITINERARY_PATH"] = str(it)
            from train_booking.runner import BookingRunner
            from train_booking.intent import BookingIntent, Passenger
            intent = BookingIntent("Pune", "Delhi", date(2026, 12, 20), "3A",
                                   passengers=[Passenger("A", 30, "M", "LK"),
                                               Passenger("B", 28, "F", "UB")])
            r = BookingRunner.__new__(BookingRunner)
            r.intent = intent
            r.state = __import__("train_booking.state", fromlist=["BookingState"]) \
                .BookingState(run_id="t", intent=intent.to_dict())
            r.store = None
            try:
                r._check_duplicate()
                self.fail("expected DuplicateBookingError")
            except DuplicateBookingError:
                pass
            finally:
                os.environ.pop("ITINERARY_PATH", None)


# ---------------- Browser tests against the mock site ----------------

MOCK_URL = (Path(__file__).resolve().parent.parent
            / "train_booking" / "mock_site" / "index.html").resolve().as_uri()


@unittest.skipUnless(
    __import__("shutil").which("chromium") or True, "playwright required")
class MockSiteTests(unittest.TestCase):
    """End-to-end dry runs against train_booking/mock_site/index.html."""

    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import sync_playwright
        cls._pw = sync_playwright().start()
        cls.browser = cls._pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls._pw.stop()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["SCREENSHOT_DIR"] = str(Path(self.tmp.name) / "replay")
        os.environ["STATE_DIR"] = str(Path(self.tmp.name) / "state")
        os.environ["ITINERARY_PATH"] = str(Path(self.tmp.name) / "itinerary.json")
        os.environ["DRY_RUN"] = "true"
        self.ctx = self.browser.new_context()
        self.page = self.ctx.new_page()

    def tearDown(self):
        self.ctx.close()
        self.tmp.cleanup()
        for k in ("SCREENSHOT_DIR", "STATE_DIR", "ITINERARY_PATH", "DRY_RUN"):
            os.environ.pop(k, None)

    @staticmethod
    def _smart_ask(extra=()):
        """Answer clarifying questions by content; `extra` answers the payment
        gate ('yes'/'no') which is the only non-station question."""
        extra = iter(extra)

        def ask(q):
            q = str(q)
            if "fare" in q.lower() or "type 'yes'" in q.lower():
                return next(extra, "yes")
            if "NDLS" in q:
                return "NDLS"
            if "PUNE" in q:
                return "PUNE"
            return ""   # passenger prompts etc -> defaults
        return ask

    def _runner(self, text, ask_answers=None, inp_answers=None):
        """Build a runner. ask_answers feed the payment approval; inp_answers
        feed the human handoff Enter presses."""
        from train_booking.intent import parse_intent
        from train_booking.runner import BookingRunner
        ask = self._smart_ask(ask_answers or ["yes"])
        inp_it = iter(inp_answers or [""])

        def inp(prompt=""):
            # Simulate the human finishing login/captcha in the browser.
            next(inp_it, "")
            try:
                self.page.evaluate(
                    "location.hash = '#/passengers?' + "
                    "(location.hash.split('?')[1] || '')")
            except Exception:
                pass
            return ""

        intent = parse_intent(text, ask=ask)
        return BookingRunner(intent, ask=ask, inp=inp,
                             base_url_override=MOCK_URL, page=self.page)

    STATION_ANSWERS = ["yes"]  # only the payment gate asks now

    def test_dry_run_full_flow_reaches_payment_and_stops(self):
        runner = self._runner(
            f"book 2 tickets Pune to Delhi on {_next_weekday()} in 3A",
            ask_answers=["yes"],
            inp_answers=[""])
        state = runner.run()
        self.assertTrue(state.pnr)
        self.assertTrue(Path(state.itinerary_path).exists())
        # replay folder has numbered screenshots + jsonl
        run_dir = Path(os.environ["SCREENSHOT_DIR"]) / state.run_id
        shots = sorted(run_dir.glob("step_*.png"))
        self.assertGreaterEqual(len(shots), 5)
        self.assertTrue((run_dir / "log.jsonl").exists())

    def test_payment_no_stops_run(self):
        runner = self._runner(
            f"book 1 ticket Pune to Delhi on {_next_weekday()} in SL",
            ask_answers=["no"],
            inp_answers=[""])
        with self.assertRaises(PaymentDeclinedError):
            runner.run()

    def _case_ctx(self, case):
        self.ctx.close()
        self.ctx = self.browser.new_context()
        self.ctx.add_init_script(f"localStorage.setItem('tb_case','{case}')")
        self.page = self.ctx.new_page()

    def test_avl_to_wl_recheck_blocks(self):
        # case=flip: search shows AVL, recheck flips to WL -> NoSeatsError
        self._case_ctx("flip")
        runner = self._runner(
            f"book 1 ticket Pune to Delhi on {_next_weekday()} in 3A",
            ask_answers=["yes"],
            inp_answers=[""])
        with self.assertRaises(NoSeatsError):
            runner.run()

    def test_no_seats_case(self):
        self._case_ctx("no_seats")
        runner = self._runner(
            f"book 1 ticket Pune to Delhi on {_next_weekday()} in 3A",
            ask_answers=["yes"],
            inp_answers=[""])
        with self.assertRaises(NoSeatsError):
            runner.run()

    def test_login_handoff_resume(self):
        # Simulate a human: when input() is called, navigate past login.
        seen = []

        def human_input(prompt=""):
            seen.append(prompt)
            self.page.evaluate(
                "location.hash = '#/passengers?' + "
                "(location.hash.split('?')[1] || '')")
            return ""

        from train_booking.intent import parse_intent
        from train_booking.runner import BookingRunner
        ask = self._smart_ask(["yes"])
        intent = parse_intent(
            f"book 1 ticket Pune to Delhi on {_next_weekday()} in SL",
            ask=ask)
        runner = BookingRunner(intent, ask=ask,
                               inp=human_input, base_url_override=MOCK_URL,
                               page=self.page)
        state = runner.run()
        self.assertTrue(len(seen) >= 1)   # handoff asked the human once
        self.assertTrue(state.pnr)

    def test_session_timeout_relogin(self):
        prompts = []

        def human_input(prompt=""):
            prompts.append(prompt)
            if "timed out" in prompt.lower() or "log in again" in prompt.lower():
                # human clicks relogin, then completes the login form
                self.page.click('[data-tb="relogin-btn"]', timeout=5000)
                self.page.wait_for_selector('[data-tb="login-btn"]',
                                            timeout=5000)
                self.page.click('[data-tb="login-btn"]')
                self.page.wait_for_selector('[data-tb="passengers-card"]',
                                            timeout=5000)
            else:
                # after 'completing' login the session turns out to be dead
                self.page.evaluate(
                    "location.hash = '#/session-timeout?' + "
                    "(location.hash.split('?')[1] || '')")
                self.page.wait_for_selector('[data-tb="timeout-card"]',
                                            timeout=5000)
            return ""

        self._case_ctx("timeout")
        from train_booking.intent import parse_intent
        from train_booking.runner import BookingRunner
        ask = self._smart_ask(["yes"])
        intent = parse_intent(
            f"book 1 ticket Pune to Delhi on {_next_weekday()} in SL",
            ask=ask)
        runner = BookingRunner(intent, ask=ask,
                               inp=human_input, base_url_override=MOCK_URL,
                               page=self.page)
        state = runner.run()
        self.assertTrue(state.pnr)
        self.assertGreaterEqual(len(prompts), 2)

    def test_layout_change_fails_cleanly(self):
        self._case_ctx("layout")
        runner = self._runner(
            f"book 1 ticket Pune to Delhi on {_next_weekday()} in SL",
            ask_answers=["yes"],
            inp_answers=[""])
        with self.assertRaises(LayoutChangeError):
            runner.run()

    def test_network_drop_retries_from_state(self):
        self._case_ctx("network")
        runner = self._runner(
            f"book 1 ticket Pune to Delhi on {_next_weekday()} in SL",
            ask_answers=["yes"],
            inp_answers=[""])
        state = runner.run()
        self.assertTrue(state.pnr)


if __name__ == "__main__":
    unittest.main()
