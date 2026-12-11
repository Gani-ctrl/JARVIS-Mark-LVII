import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from actions import flight_booking


def _future(day_offset=30):
    return (date.today() + timedelta(days=day_offset)).isoformat()


def _search_params(**overrides):
    params = {
        "operation": "search",
        "trip_type": "one_way",
        "segments": [{
            "origin": "Seattle (SEA)",
            "destination": "San Francisco (SFO)",
            "date": _future(),
        }],
        "cabin": "economy",
        "adults": 1,
        "children": 0,
        "infants": 0,
        "flexibility_days": 1,
        "dry_run": True,
        "scenario": "normal",
    }
    params.update(overrides)
    return params


def _review_params(search_id, offer_id, **overrides):
    params = {
        "operation": "review",
        "search_id": search_id,
        "choices": [{"leg": 1, "offer_id": offer_id}],
        "passenger_names": ["Taylor Traveler"],
        "contact_email": "taylor@example.test",
        "contact_phone": "+1 555 010 1234",
        "seats": [],
    }
    params.update(overrides)
    return params


class Player:
    def __init__(self):
        self.content = []

    def show_content(self, title, text):
        self.content.append((title, text))


class FlightBookingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_patch = patch.object(flight_booking, "_data_dir", return_value=Path(self.temp_dir.name))
        self.data_patch.start()
        flight_booking._PENDING_REVIEWS.clear()
        self.addCleanup(self.data_patch.stop)
        self.addCleanup(self.temp_dir.cleanup)

    def _search(self, **overrides):
        response = flight_booking.flight_booking(_search_params(**overrides))
        search_id = response.split("Search ID: ", 1)[1].split(" ", 1)[0]
        path = Path(self.temp_dir.name) / "searches" / f"{search_id}.json"
        return response, search_id, json.loads(path.read_text(encoding="utf-8"))

    def test_search_builds_fare_grid_and_prices_by_passenger_count(self):
        response, search_id, search = self._search(adults=2, children=1, flexibility_days=3)
        self.assertEqual(len(search["offers_by_leg"]), 1)
        self.assertEqual(len(search["offers_by_leg"][0]), 3)
        self.assertEqual(search["offers_by_leg"][0][0]["price"], round(129 * 2.75))
        self.assertLessEqual(len(search["fare_grid"]), 7)
        self.assertIn(f"search_id={search_id}", response)

    def test_return_and_multicity_validate_leg_order_and_continuity(self):
        return_search = _search_params(
            trip_type="return",
            segments=[
                {"origin": "Seattle", "destination": "San Francisco", "date": _future()},
                {"origin": "San Francisco", "destination": "Seattle", "date": _future(35)},
            ],
        )
        self.assertIn("return", flight_booking.flight_booking(return_search))
        multi_city = _search_params(
            trip_type="multi_city",
            segments=[
                {"origin": "Seattle", "destination": "San Francisco", "date": _future()},
                {"origin": "San Francisco", "destination": "Los Angeles", "date": _future(35)},
            ],
        )
        self.assertIn("Leg 2", flight_booking.flight_booking(multi_city))
        multi_city["segments"][1]["origin"] = "Portland"
        self.assertIn("previous leg's destination", flight_booking.flight_booking(multi_city))

    def test_no_flights_scenario_returns_no_options(self):
        response = flight_booking.flight_booking(_search_params(scenario="no_flights"))
        self.assertIn("No flights found for this leg", response)
        self.assertIn("No bookable results", response)

    def test_review_approval_saves_sample_itinerary_without_personal_data(self):
        _, search_id, search = self._search()
        player = Player()
        review_text = flight_booking.flight_booking(
            _review_params(search_id, search["offers_by_leg"][0][0]["id"]),
            player=player,
        )
        review_id = review_text.split("Review ID: ", 1)[1].split(".", 1)[0]
        self.assertIn("Taylor Traveler", review_text)
        self.assertIn("taylor@example.test", review_text)

        captured = {}

        def fake_request(**kwargs):
            captured.update(kwargs)
            return "approval pending"

        with patch.object(flight_booking.confirm, "pending_title", return_value=""), \
                patch.object(flight_booking.confirm, "request", side_effect=fake_request):
            result = flight_booking.flight_booking(
                {"operation": "confirm", "review_id": review_id},
                player=player,
            )
        self.assertEqual(result, "approval pending")
        self.assertIn("No card details are requested", captured["detail"])
        self.assertFalse((Path(self.temp_dir.name) / "itineraries").exists())
        with patch.object(flight_booking, "_schedule_checkin_reminders", return_value=[
            {"leg": 1, "scheduled": True, "status": "Reminder set for test."}
        ]):
            completion = captured["run"]()
        self.assertIn("No real ticket was issued", completion)
        itinerary_dir = Path(self.temp_dir.name) / "itineraries"
        itineraries = list(itinerary_dir.glob("JV*.json"))
        self.assertEqual(len(itineraries), 1)
        saved = json.loads(itineraries[0].read_text(encoding="utf-8"))
        self.assertEqual(saved["payment_status"], "simulated_approved_no_charge")
        self.assertEqual(saved["segments"][0]["fare_rules"]["baggage"], search["offers_by_leg"][0][0]["baggage"])
        self.assertEqual(saved["segments"][0]["fare_rules"]["web_checkin"], search["offers_by_leg"][0][0]["web_checkin"])
        self.assertNotIn("Taylor Traveler", itineraries[0].read_text(encoding="utf-8"))
        self.assertNotIn("taylor@example.test", itineraries[0].read_text(encoding="utf-8"))
        replay = (Path(self.temp_dir.name) / "replay.json").read_text(encoding="utf-8")
        self.assertNotIn("Taylor Traveler", replay)
        self.assertNotIn("taylor@example.test", replay)

    def test_price_change_requires_a_fresh_review_and_never_saves(self):
        _, search_id, search = self._search(scenario="price_change")
        review = flight_booking.flight_booking(_review_params(search_id, search["offers_by_leg"][0][0]["id"]))
        review_id = review.split("Review ID: ", 1)[1].split(".", 1)[0]
        captured = {}
        with patch.object(flight_booking.confirm, "pending_title", return_value=""), \
                patch.object(flight_booking.confirm, "request", side_effect=lambda **kwargs: captured.update(kwargs) or "pending"):
            flight_booking.flight_booking({"operation": "confirm", "review_id": review_id})
        result = captured["run"]()
        self.assertIn("fare changed", result)
        self.assertFalse((Path(self.temp_dir.name) / "itineraries").exists())

    def test_payment_declined_and_expired_hold_do_not_save(self):
        for scenario, expected in (("payment_declined", "declined"), ("hold_expired", "expired")):
            with self.subTest(scenario=scenario):
                flight_booking._PENDING_REVIEWS.clear()
                _, search_id, search = self._search(scenario=scenario)
                review = flight_booking.flight_booking(_review_params(search_id, search["offers_by_leg"][0][0]["id"]))
                review_id = review.split("Review ID: ", 1)[1].split(".", 1)[0]
                captured = {}
                with patch.object(flight_booking.confirm, "pending_title", return_value=""), \
                        patch.object(flight_booking.confirm, "request", side_effect=lambda **kwargs: captured.update(kwargs) or "pending"):
                    flight_booking.flight_booking({"operation": "confirm", "review_id": review_id})
                self.assertIn(expected, captured["run"]().lower())
        self.assertFalse((Path(self.temp_dir.name) / "itineraries").exists())

    def test_unavailable_seat_map_allows_booking_without_seat(self):
        _, search_id, search = self._search(scenario="seat_map_unavailable")
        unavailable = flight_booking.flight_booking(_review_params(
            search_id,
            search["offers_by_leg"][0][0]["id"],
            seats=[{"leg": 1, "seat": "3A"}],
        ))
        self.assertIn("seat map is unavailable", unavailable)
        review = flight_booking.flight_booking(_review_params(search_id, search["offers_by_leg"][0][0]["id"]))
        self.assertIn("Seat: not selected", review)
        self.assertIn("Seat map unavailable", review)

    def test_google_flights_url_uses_requested_route_and_no_stale_route(self):
        from urllib.parse import parse_qs, urlparse
        from actions.flight_finder import _build_google_flights_url

        url = _build_google_flights_url(
            "Seattle, WA",
            "San Francisco",
            _future(),
            return_date=_future(35),
            passengers=2,
            cabin="business",
        )
        query = parse_qs(urlparse(url).query)
        self.assertIn("Flights from Seattle, WA to San Francisco", query["q"][0])
        self.assertIn(_future(), query["q"][0])
        self.assertEqual(query["adults"], ["2"])
        self.assertEqual(query["cabin"], ["3"])
        self.assertNotIn("tfs", query)

    def test_seat_map_operation_shows_grid_and_respects_unavailable_scenario(self):
        _, search_id, _ = self._search()
        seat_map = flight_booking.flight_booking({"operation": "seat_map", "search_id": search_id})
        self.assertIn("Row 1: 1A 1B  X", seat_map)
        self.assertIn("3A", seat_map)

        _, unavail_id, _ = self._search(scenario="seat_map_unavailable")
        unavailable = flight_booking.flight_booking({"operation": "seat_map", "search_id": unavail_id})
        self.assertIn("Seat map unavailable", unavailable)

    def test_tradeoff_explanation_and_zero_flexibility_fare_grid(self):
        response, _, search = self._search(flexibility_days=0)
        self.assertEqual(search["fare_grid"], [])
        self.assertNotIn("Nearby-date fare grid", response)
        self.assertIn("nonstop vs 1 stop(s)", response)
        self.assertIn("faster", response)
        self.assertIn("Check-in:", response)

    def test_saved_and_replay_operations_return_records(self):
        self.assertIn("No sample flight itineraries", flight_booking.flight_booking({"operation": "saved"}))
        _, search_id, search = self._search()
        review = flight_booking.flight_booking(_review_params(search_id, search["offers_by_leg"][0][0]["id"]))
        review_id = review.split("Review ID: ", 1)[1].split(".", 1)[0]
        captured = {}
        with patch.object(flight_booking.confirm, "pending_title", return_value=""), \
                patch.object(flight_booking.confirm, "request", side_effect=lambda **kwargs: captured.update(kwargs) or "pending"):
            flight_booking.flight_booking({"operation": "confirm", "review_id": review_id})
        with patch.object(flight_booking, "_schedule_checkin_reminders", return_value=[]):
            captured["run"]()
        saved = flight_booking.flight_booking({"operation": "saved"})
        self.assertIn("JV", saved)
        self.assertIn("Seattle (SEA) → San Francisco (SFO)", saved)
        replay = flight_booking.flight_booking({"operation": "replay"})
        self.assertIn("search", replay)
        self.assertIn("confirm_requested", replay)
        self.assertIn("sample_itinerary_saved", replay)

    def test_validation_rejects_invalid_passenger_counts_and_past_dates(self):
        past = flight_booking.flight_booking(_search_params(segments=[{
            "origin": "SEA", "destination": "SFO", "date": "2020-01-01",
        }]))
        self.assertIn("cannot be in the past", past)
        infants = flight_booking.flight_booking(_search_params(adults=1, infants=2))
        self.assertIn("more infants than adult", infants)

    def test_intent_route_includes_flight_booking(self):
        from providers.schema import intent_route

        decls = [
            {"name": "save_memory", "description": "", "parameters": {"type": "OBJECT", "properties": {}}},
            {"name": "recall_memory", "description": "", "parameters": {"type": "OBJECT", "properties": {}}},
            {"name": "system_assistant", "description": "", "parameters": {"type": "OBJECT", "properties": {}}},
            {"name": "flight_finder", "description": "", "parameters": {"type": "OBJECT", "properties": {}}},
            {"name": "flight_booking", "description": "", "parameters": {"type": "OBJECT", "properties": {}}},
        ]
        routed = [d["name"] for d in intent_route("book a flight and check seat map", decls)]
        self.assertIn("flight_booking", routed)


if __name__ == "__main__":
    unittest.main()
