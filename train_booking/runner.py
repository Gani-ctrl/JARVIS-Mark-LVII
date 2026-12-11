"""BookingRunner: staged state machine that drives the mock site via Playwright.

Every stage saves state + a replay entry, so `--resume <run_id>` picks up
exactly where a run stopped (e.g. after a login/captcha handoff).
"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from . import availability as avail
from . import handoff, passengers as pax_mod, payment_gate, pnr as pnr_mod
from .errors import IntentError
from . import search as search_mod
from .config import base_url, dry_run, headless, itinerary_path, replay_dir, state_dir
from .errors import (BookingError, DuplicateBookingError, LayoutChangeError,
                     NetworkError, NoSeatsError, PaymentDeclinedError,
                     SessionTimeoutError, TatkalWindowError)
from .intent import BookingIntent, Passenger
from .replay import ReplayLogger
from .state import STAGES, BookingState, StateStore, new_run_id
from .stations import resolve_station


def _hash_query(state: BookingState) -> str:
    """Rebuild the mock site's query string from saved state."""
    i = state.intent
    parts = [
        f"from={state.origin_code}", f"to={state.dest_code}",
        f"date={i.get('date', '')}", f"cls={i.get('class', '')}",
        f"quota={i.get('quota', 'GN')}", f"pax={i.get('passenger_count', 1)}",
    ]
    if i.get("tatkal"):
        parts.append("tatkal=1")
    if state.chosen_train.get("number"):
        parts.append(f"train={state.chosen_train['number']}")
    return "&".join(parts)


class BookingRunner:
    def __init__(self, intent: BookingIntent, ask=None, inp=input,
                 base_url_override: str | None = None, run_id: str | None = None,
                 replay_base: Path | None = None, store: StateStore | None = None,
                 page=None):
        self.intent = intent
        self.ask = ask or (lambda q: input(q))
        self.inp = inp
        self.base_url = base_url_override or base_url()
        self.run_id = run_id or new_run_id()
        self.replay = ReplayLogger(replay_base or replay_dir(), self.run_id)
        self.store = store or StateStore(state_dir())
        self.state = self.store.load(self.run_id) or BookingState(
            run_id=self.run_id, intent=intent.to_dict())
        self._pw = None
        self._browser = None
        self.page = page          # injected page is used as-is, not owned
        self._owns_browser = page is None
        self._dry = dry_run()

    # -- lifecycle ---------------------------------------------------------
    def _ensure_browser(self):
        if self.page is not None:
            return self.page
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=headless())
        ctx = self._browser.new_context(viewport={"width": 1280, "height": 900})
        self.page = ctx.new_page()
        return self.page

    def close(self):
        if not self._owns_browser:
            self.page = None
            return
        try:
            if self._browser:
                self._browser.close()
        finally:
            if self._pw:
                self._pw.stop()
            self._browser = self._pw = self.page = None

    # -- stage helpers -----------------------------------------------------
    def _save(self, detail=None):
        self.store.save(self.state)
        if detail is not None:
            self.replay.step(self.state.stage, detail, page=self.page)

    def _stage_search(self):
        i = self.intent
        search_mod.open_search(
            self.page, self.base_url, self.state.origin_code,
            self.state.dest_code, i.travel_date.isoformat(),
            i.travel_class, quota=i.quota, passengers=i.passenger_count,
            tatkal=i.tatkal)
        # Tatkal banner on the mock site -> hard stop with guidance.
        warn = self.page.locator(".banner.warn")
        if i.quota != "GN" and warn.count() and "Tatkal" in warn.first.inner_text():
            raise TatkalWindowError(warn.first.inner_text().strip())
        results = search_mod.read_results(self.page)
        self.state.results = [vars(r) for r in results]
        chosen = self._pick_train(results)
        self.state.chosen_train = vars(chosen)
        self.state.advance()   # -> availability
        self._save({"trains": len(results), "chosen": chosen.number})

    def _pick_train(self, results):
        want = self.intent.travel_class.upper()
        need = self.intent.passenger_count
        for r in results:
            st = avail.parse_status(r.classes.get(want, ""))
            if st.bookable and (st.count is None or st.count >= need):
                return r
        # nothing bookable in requested class -> suggest alternatives
        suggestions = []
        for r in results:
            for cls, raw in r.classes.items():
                st = avail.parse_status(raw)
                if st.bookable and (st.count is None or st.count >= need):
                    suggestions.append(f"{r.number} {r.name}: {cls} {raw}")
        raise NoSeatsError(
            f"No bookable {want} seats found on {self.state.origin_code} -> "
            f"{self.state.dest_code} on {self.intent.travel_date}.",
            suggestions=suggestions[:6])

    def _stage_availability(self):
        num = self.state.chosen_train["number"]
        # On resume we may already be on the availability page.
        if not self.page.locator('[data-tb="availability-card"]').count():
            search_mod.select_train(self.page, num)
        statuses = avail.read_availability(self.page)
        avail.requested_status(statuses, self.intent.travel_class,
                               self.intent.passenger_count)
        # continue to login page
        self.page.locator('[data-tb="continue-btn"]').first.click()
        self.state.advance()   # -> login_handoff
        self._save({"train": num,
                    "requested": self.intent.travel_class})

    def _stage_login_handoff(self):
        handoff.login_handoff(self.page, self.state, self.store, self.replay,
                              self.base_url, inp=self.inp)
        self._save({"resumed": True})

    def _stage_passengers(self):
        # self.state.passengers holds dicts; rebuild Passenger objects
        passengers = [Passenger(name=p["name"], age=int(p["age"]),
                                gender=p["gender"], berth=p["berth"])
                      for p in self.state.passengers] or \
                     [Passenger(p.name, p.age, p.gender, p.berth)
                      for p in self.intent.passengers]
        try:
            pax_mod.fill_passengers(self.page, passengers)
        except NetworkError:
            # mock site dropped mid-form: go back and retry once from state
            retry = self.page.locator('[data-tb="net-retry"]')
            if retry.count():
                retry.first.click()
                pax_mod.fill_passengers(self.page, passengers)
            else:
                raise
        self.state.passengers = [p.to_dict() if hasattr(p, "to_dict") else
                                 {"name": p.name, "age": p.age,
                                  "gender": p.gender, "berth": p.berth}
                                 for p in passengers]
        self.state.advance()   # -> recheck
        self._save({"passengers": len(passengers)})

    def _stage_recheck(self):
        q = _hash_query(self.state)
        # go to recheck view of the availability page
        self.page.goto(f"{self.base_url}#/recheck?{q}",
                       wait_until="domcontentloaded", timeout=20000)
        info = avail.recheck(self.page)
        want = self.intent.travel_class.upper()
        need = self.intent.passenger_count
        now = info["statuses"].get(want)
        before = avail.parse_status(
            next((r["classes"].get(want, "")
                  for r in self.state.results
                  if r.get("number") == self.state.chosen_train.get("number")), ""))
        rank = {"AVL": 0, "RAC": 1, "WL": 2, "NONE": 3}
        worse = False
        if now is not None and before.kind != "NONE":
            count_short = now.count is not None and now.count < need
            worse = (rank.get(now.kind, 3) > rank.get(before.kind, 3)
                     or now.kind == "NONE" or count_short)
        if worse:
            raise NoSeatsError(
                f"Availability changed on re-check: {want} was {before.raw} "
                f"at search, now {now.raw if now else 'unavailable'} for "
                f"{need} passenger(s). Please pick another class/train.",
                suggestions=avail._suggest(info["statuses"], need))
        # back to fare page
        self.page.goto(f"{self.base_url}#/fare?{q}",
                       wait_until="domcontentloaded", timeout=20000)
        self.state.advance()   # -> payment
        self._save({"recheck": {"changed": info["changed"],
                                "note": info["note"]}})

    def _stage_payment(self):
        fare = payment_gate.read_fare(self.page)
        self.state.fare = {
            "base_fare": fare.base_fare,
            "reservation_charge": fare.reservation_charge,
            "superfast_charge": fare.superfast_charge,
            "gst": fare.gst,
            "convenience_fee": fare.convenience_fee,
            "total": fare.total,
        }
        self._save({"fare": self.state.fare})
        approved = payment_gate.approve(
            fare, ask=self.ask, dry_run=dry_run())
        self.state.advance()   # -> pnr
        self._save({"approved": approved})

    def _stage_pnr(self):
        if dry_run():
            # Never click pay in dry run. Simulate the confirmation the pay
            # button would produce, then read/verify it like a real one.
            pnr_num = str(1000000000 + (uuid.uuid4().int % 9000000000))
            q = _hash_query(self.state)
            self.page.goto(f"{self.base_url}#/confirmation?pnr={pnr_num}&{q}",
                           wait_until="domcontentloaded", timeout=20000)
        else:
            self.page.locator('[data-tb="pay-btn"]').first.click()
        pnr_num = pnr_mod.read_pnr(self.page)
        details = pnr_mod.verify_pnr(self.page, pnr_num, self.state)
        self.state.pnr = pnr_num
        self.state.advance()   # -> itinerary
        self._save({"pnr": pnr_num, "details": details})

    def _stage_itinerary(self):
        if self.state.itinerary_path and Path(self.state.itinerary_path).exists():
            self._save({"itinerary": self.state.itinerary_path})
            return
        path = pnr_mod.write_itinerary(self.state, self.state.pnr,
                                       self.state.fare, itinerary_path(),
                                       dry_run=self._dry)
        self.state.itinerary_path = str(path)
        self._save({"itinerary": str(path)})

    _STAGE_FNS = {
        "search": "_stage_search",
        "availability": "_stage_availability",
        "login_handoff": "_stage_login_handoff",
        "passengers": "_stage_passengers",
        "recheck": "_stage_recheck",
        "payment": "_stage_payment",
        "pnr": "_stage_pnr",
    }

    _RESUME_HASH = {
        "availability": "#/availability?",
        "login_handoff": "#/login?",
        "passengers": "#/passengers?",
        "payment": "#/fare?",
        "pnr": "#/fare?",
    }

    def _navigate_for_stage(self, state: BookingState) -> None:
        """On resume the browser is blank — land on the page this stage needs."""
        if "index.html" in (self.page.url or ""):
            return
        prefix = self._RESUME_HASH.get(state.stage)
        if not prefix:
            return
        self.page.goto(f"{self.base_url}{prefix}{_hash_query(state)}",
                       wait_until="domcontentloaded", timeout=20000)

    # stages 'intent', 'stations' are handled inline in run()
    def run(self, resume: bool = False) -> BookingState:
        state = self.state
        try:
            # --- intent stage (parse already done; record it) ---
            if state.stage == "intent":
                self._ensure_browser()
                self._save({"intent": state.intent})
                state.advance()          # -> stations
                self._save()

            # --- stations stage ---
            if state.stage == "stations":
                origin = resolve_station(state.intent.get("origin", ""),
                                         ask=self.ask)
                dest = resolve_station(state.intent.get("destination", ""),
                                       ask=self.ask)
                if origin.code == dest.code:
                    raise BookingError("Origin and destination are the same "
                                       "station.")
                state.origin_code, state.dest_code = origin.code, dest.code
                state.advance()          # -> search
                self._save({"origin": origin.code, "dest": dest.code})

            # Collect real passenger details once per run (one question each).
            if not self.state.passengers:
                pax = pax_mod.prompt_passengers(
                    self.intent.passenger_count, ask=self.ask)
                self.intent.passengers = pax
                self.state.intent = self.intent.to_dict()
                self.state.passengers = [
                    {"name": p.name, "age": p.age, "gender": p.gender,
                     "berth": p.berth} for p in pax]
                self.store.save(self.state)

            # Tatkal window + past-date check on every run, not just the mock.
            avail.check_tatkal_window(self.intent.travel_date,
                                      self.intent.travel_class,
                                      self.intent.quota)

            # duplicate check before any browser work
            self._check_duplicate()

            self._ensure_browser()
            self._navigate_for_stage(state)
            # land on the search page for stages that need it
            if state.stage == "search":
                self._stage_search()

            # run remaining stages in order
            guard = 0
            while state.stage in self._STAGE_FNS and guard < 20:
                guard += 1
                fn = getattr(self, self._STAGE_FNS[state.stage])
                fn()
            if state.stage == "itinerary":
                self._stage_itinerary()
            return state
        except PaymentDeclinedError:
            self._save({"stopped": "payment_declined"})
            raise
        except BookingError:
            # screenshot the failure for the replay log, then re-raise
            try:
                self.replay.step(f"error:{state.stage}", page=self.page)
            except Exception:
                pass
            self.store.save(state)
            raise
        finally:
            self.close()

    def _check_duplicate(self):
        path = itinerary_path()
        if not path.exists():
            return
        try:
            records = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(records, dict):
                records = [records]
        except (json.JSONDecodeError, OSError):
            return
        i = self.state.intent
        for rec in records:
            if rec.get("dry_run"):
                continue   # dry-run entries never block a real booking
            ri = rec.get("intent", {})
            if (ri.get("origin", "").lower() == i.get("origin", "").lower()
                    and ri.get("destination", "").lower()
                    == i.get("destination", "").lower()
                    and ri.get("date") == i.get("date")
                    and ri.get("class") == i.get("class")
                    and ri.get("passenger_count") == i.get("passenger_count")):
                raise DuplicateBookingError(
                    f"This exact booking (PNR {rec.get('pnr')}) is already "
                    "in the local itinerary. Not booking again.")


def run_booking(text: str, ask=None, inp=input,
                base_url_override: str | None = None) -> BookingState:
    """Top-level helper: parse intent then run the staged pipeline."""
    from .intent import parse_intent
    intent = parse_intent(text, ask=ask)
    runner = BookingRunner(intent, ask=ask, inp=inp,
                           base_url_override=base_url_override)
    return runner.run()


def resume_booking(run_id: str, ask=None, inp=input) -> BookingState:
    store = StateStore(state_dir())
    state = store.load(run_id)
    if state is None:
        raise BookingError(f"No saved state found for run '{run_id}'.")
    runner = BookingRunner.__new__(BookingRunner)
    runner.intent = None
    runner.ask = ask or (lambda q: input(q))
    runner.inp = inp
    runner.base_url = base_url()
    runner.run_id = run_id
    runner.replay = ReplayLogger(replay_dir(), run_id)
    runner.store = store
    runner.state = state
    runner._pw = runner._browser = runner.page = None
    runner._owns_browser = True
    runner._dry = dry_run()
    # rebuild an intent-like object access: state.intent is a dict, so patch
    # stage fns to read from state.intent dicts where needed.
    runner.intent = _DictIntent(state.intent)
    return runner.run(resume=True)


class _DictIntent:
    """Adapter so resumed runs can use state.intent dicts like a BookingIntent."""
    def __init__(self, d: dict):
        from datetime import date
        self._d = d
        self.travel_date = date.fromisoformat(d["date"])
        self.travel_class = d["class"]
        self.quota = d.get("quota", "GN")
        self.tatkal = d.get("tatkal", False)
        self.passenger_count = d.get("passenger_count", 1)
        self.passengers = [Passenger(p["name"], p["age"], p["gender"], p["berth"])
                           for p in d.get("passengers", [])]
