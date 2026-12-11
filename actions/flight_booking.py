"""Dry-run flight booking workflow with an explicit HUD approval gate."""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
from datetime import date, datetime, time, timedelta
from pathlib import Path

from core import confirm
from core.paths import get_data_dir

_LOG = logging.getLogger(__name__)
_LOCK = threading.RLock()
_PENDING_REVIEWS: dict[str, dict] = {}
_SCENARIOS = {
    "normal",
    "no_flights",
    "price_change",
    "hold_expired",
    "seat_map_unavailable",
    "payment_declined",
}
_CABIN_BASE = {
    "economy": 129,
    "premium_economy": 245,
    "business": 610,
    "first": 980,
}
_SEAT_COLUMNS = "ABCDEF"
_OCCUPIED_SEATS = {"1C", "2A", "2F"}
_AVAILABLE_SEATS = {
    f"{row}{letter}"
    for row in range(1, 7)
    for letter in _SEAT_COLUMNS
    if f"{row}{letter}" not in _OCCUPIED_SEATS
}
_SEARCH_TTL = timedelta(minutes=10)
_REVIEW_TTL = timedelta(seconds=90)
_MAX_REPLAY_EVENTS = 500


def _data_dir() -> Path:
    directory = get_data_dir() / "flight_bookings"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _atomic_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    try:
        temporary.chmod(0o600)
    except OSError as exc:
        _LOG.warning("Could not restrict permissions on local flight data %s: %s", path, exc)
    os.replace(temporary, path)


def _read_json(path: Path, default: object) -> object:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read saved flight data at {path}: {exc}") from exc


def _record_event(action: str, details: dict | None = None) -> None:
    path = _data_dir() / "replay.json"
    with _LOCK:
        events = _read_json(path, [])
        if not isinstance(events, list):
            raise ValueError("The flight replay log has an invalid format.")
        events.append({
            "at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "action": action,
            "details": details or {},
        })
        _atomic_json(path, events[-_MAX_REPLAY_EVENTS:])


def _search_path(search_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{12}", search_id or ""):
        raise ValueError("Search ID must be the 12-character ID returned by flight_booking.")
    return _data_dir() / "searches" / f"{search_id}.json"


def _read_search(search_id: str) -> dict:
    path = _search_path(search_id)
    search = _read_json(path, None)
    if not isinstance(search, dict):
        raise ValueError(f"No saved flight search exists with ID {search_id}.")
    return search


def _parse_search_request(params: dict) -> dict:
    trip_type = str(params.get("trip_type", "")).strip().lower()
    if trip_type not in {"one_way", "return", "multi_city"}:
        raise ValueError("Choose trip_type one_way, return, or multi_city.")

    segments = params.get("segments")
    if not isinstance(segments, list):
        raise ValueError("Provide segments as a list of origin, destination, and ISO date objects.")
    expected = {"one_way": (1, 1), "return": (2, 2), "multi_city": (2, 6)}[trip_type]
    if not expected[0] <= len(segments) <= expected[1]:
        raise ValueError(f"{trip_type} requires {expected[0]} to {expected[1]} flight leg(s).")

    normalized_segments = []
    today = date.today()
    for index, segment in enumerate(segments, start=1):
        if not isinstance(segment, dict):
            raise ValueError(f"Flight leg {index} must be an object.")
        origin = str(segment.get("origin", "")).strip()
        destination = str(segment.get("destination", "")).strip()
        if not origin or not destination:
            raise ValueError(f"Enter both origin and destination for leg {index}.")
        if origin.casefold() == destination.casefold():
            raise ValueError(f"Leg {index} must have different origin and destination cities.")
        try:
            departure = date.fromisoformat(str(segment.get("date", "")))
        except ValueError as exc:
            raise ValueError(f"Leg {index} needs a date in YYYY-MM-DD format.") from exc
        if departure < today:
            raise ValueError(f"Departure date for leg {index} cannot be in the past.")
        normalized_segments.append({
            "origin": origin,
            "destination": destination,
            "date": departure.isoformat(),
        })

    for index in range(1, len(normalized_segments)):
        previous = normalized_segments[index - 1]
        current = normalized_segments[index]
        if current["date"] < previous["date"]:
            raise ValueError("Flight legs must be scheduled in date order.")
        if previous["destination"].casefold() != current["origin"].casefold():
            raise ValueError(f"Leg {index + 1} must depart from the previous leg's destination.")
    if trip_type == "return":
        if (
            normalized_segments[1]["origin"].casefold() != normalized_segments[0]["destination"].casefold()
            or normalized_segments[1]["destination"].casefold() != normalized_segments[0]["origin"].casefold()
        ):
            raise ValueError("A return trip's second leg must return to the original city.")

    cabin = str(params.get("cabin", "economy")).strip().lower().replace(" ", "_")
    if cabin not in _CABIN_BASE:
        raise ValueError("Cabin must be economy, premium_economy, business, or first.")

    passenger_counts = {}
    for kind, default in (("adults", 1), ("children", 0), ("infants", 0)):
        value = params.get(kind, default)
        if isinstance(value, bool) or not isinstance(value, int) or value < (1 if kind == "adults" else 0):
            raise ValueError(f"{kind.capitalize()} must be a valid whole-number passenger count.")
        passenger_counts[kind] = value
    total_passengers = sum(passenger_counts.values())
    if total_passengers > 9:
        raise ValueError("A booking can include at most 9 passengers.")
    if passenger_counts["infants"] > passenger_counts["adults"]:
        raise ValueError("There cannot be more infants than adult passengers.")

    flexibility = params.get("flexibility_days", 0)
    if isinstance(flexibility, bool) or not isinstance(flexibility, int) or flexibility not in (0, 1, 3):
        raise ValueError("Date flexibility must be 0, 1, or 3 days.")
    dry_run = params.get("dry_run", True)
    if not isinstance(dry_run, bool):
        raise ValueError("dry_run must be true or false.")
    scenario = str(params.get("scenario", "normal")).strip().lower()
    if scenario not in _SCENARIOS:
        raise ValueError(f"Choose a supported demo scenario: {', '.join(sorted(_SCENARIOS))}.")
    if not dry_run and scenario != "normal":
        raise ValueError("Failure scenarios are only available in dry-run mode.")

    return {
        "trip_type": trip_type,
        "segments": normalized_segments,
        "cabin": cabin,
        "passengers": passenger_counts,
        "flexibility_days": flexibility,
        "dry_run": dry_run,
        "scenario": scenario,
    }


def _traveler_units(passengers: dict) -> float:
    return passengers["adults"] + passengers["children"] * 0.75 + passengers["infants"] * 0.1


def _add_minutes(start: str, minutes: int) -> str:
    hour, minute = (int(value) for value in start.split(":"))
    total = hour * 60 + minute + minutes
    return f"{(total // 60) % 24:02d}:{total % 60:02d}"


def _build_sample_offers(leg_number: int, segment: dict, search: dict) -> list[dict]:
    base = _CABIN_BASE[search["cabin"]]
    travelers = _traveler_units(search["passengers"])
    carriers = (
        ("Northstar Air", 0, 170, 0, "1 carry-on + 1 checked bag",
         "Changes allowed; fare difference may apply", "Cancel for travel credit",
         "Opens 24h before departure; closes 1h prior"),
        ("Atlas Airways", -38, 245, 1, "1 carry-on; checked bag extra",
         "Changes for a fee", "Non-refundable; taxes may be refundable",
         "Opens 24h before departure; airport counter check-in may incur a fee"),
        ("Cedar Jet", 65, 155, 0, "1 carry-on + 1 checked bag",
         "Changes allowed; no change fee", "Refundable to original payment method",
         "Opens 48h before departure with priority boarding"),
    )
    offers = []
    for index, (airline, adjustment, minutes, stops, baggage, changes, cancellation, web_checkin) in enumerate(carriers, start=1):
        departure = ("08:10", "11:40", "16:20")[(index - 1 + leg_number - 1) % 3]
        amount = round(max(40, base + adjustment + stops * 35) * travelers)
        offers.append({
            "id": f"L{leg_number}-F{index}",
            "airline": airline,
            "departure": departure,
            "arrival": _add_minutes(departure, minutes + stops * 40),
            "duration_minutes": minutes + stops * 40,
            "stops": stops,
            "price": amount,
            "currency": "USD",
            "baggage": baggage,
            "changes": changes,
            "cancellation": cancellation,
            "web_checkin": web_checkin,
            "source": "sample",
        })
    return offers


def _parse_duration_minutes(value: str) -> int:
    match = re.search(r"(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?", value.lower())
    if not match or not any(match.groups()):
        return 0
    return int(match.group(1) or 0) * 60 + int(match.group(2) or 0)


def _live_offers(leg_number: int, segment: dict, search: dict) -> list[dict]:
    from actions.flight_finder import _parse_flights_with_gemini, _search_flights_browser

    cabin = "premium" if search["cabin"] == "premium_economy" else search["cabin"]
    passenger_count = sum(search["passengers"].values())
    raw_text, _ = _search_flights_browser(
        segment["origin"],
        segment["destination"],
        segment["date"],
        None,
        passenger_count,
        cabin,
    )
    if not raw_text:
        return []

    extracted = _parse_flights_with_gemini(
        raw_text,
        segment["origin"],
        segment["destination"],
        segment["date"],
    )
    offers = []
    for index, item in enumerate(extracted, start=1):
        if not isinstance(item, dict):
            continue
        digits = re.sub(r"[^\d]", "", str(item.get("price", "")))
        if not digits:
            continue
        duration = _parse_duration_minutes(str(item.get("duration", "")))
        try:
            stops = max(0, int(item.get("stops", 0)))
        except (TypeError, ValueError):
            stop_match = re.search(r"\d+", str(item.get("stops", "")))
            stops = int(stop_match.group()) if stop_match else 0
        offers.append({
            "id": f"L{leg_number}-F{index}",
            "airline": str(item.get("airline", "Unknown airline"))[:80],
            "departure": str(item.get("departure", "--:--"))[:5],
            "arrival": str(item.get("arrival", "--:--"))[:5],
            "duration_minutes": duration,
            "stops": stops,
            "price": int(digits),
            "currency": str(item.get("currency", "USD"))[:8],
            "baggage": "Confirm baggage allowance with the operating airline",
            "changes": "Fare changes depend on the airline's live fare rules",
            "cancellation": "Confirm cancellation policy with the operating airline",
            "web_checkin": "Confirm web check-in window with the operating airline",
            "source": "Google Flights page parsed by Gemini; verify before travel",
        })
    return offers[:5]


def _fare_grid(search: dict) -> list[dict]:
    flexibility = search["flexibility_days"]
    if flexibility <= 0:
        return []
    depart = date.fromisoformat(search["segments"][0]["date"])
    base = max(40, _CABIN_BASE[search["cabin"]] - 3)
    travelers = _traveler_units(search["passengers"])
    grid = []
    for offset in range(-flexibility, flexibility + 1):
        alternate = depart + timedelta(days=offset)
        if alternate < date.today():
            continue
        weekend = 16 if alternate.weekday() in (5, 6) else 0
        grid.append({
            "date": alternate.isoformat(),
            "offset_days": offset,
            "estimated_total": round((base + abs(offset) * 22 + weekend) * travelers * len(search["segments"])),
            "estimate_only": True,
        })
    return grid


def _format_duration(minutes: int) -> str:
    return f"{minutes // 60}h {minutes % 60}m"


def _format_search(search: dict) -> str:
    fare_label = "estimated sample USD fares" if search["dry_run"] else "page-extracted fares; verify before travel"
    lines = [
        f"Flight options · {search['trip_type'].replace('_', ' ')} · "
        f"{search['cabin'].replace('_', ' ')} · {fare_label}",
        f"Search ID: {search['id']} · Dry run: {'on' if search['dry_run'] else 'off (live search only)'}",
        f"Sample hold expires at {search['hold_expires_at']}. Availability is not reserved.",
        "Prices and baggage details must be confirmed with the airline before travel.",
    ]
    for index, segment in enumerate(search["segments"], start=1):
        lines.extend(("", f"Leg {index}: {segment['origin']} → {segment['destination']} · {segment['date']}"))
        offers = search["offers_by_leg"][index - 1]
        if not offers:
            lines.append("  No flights found for this leg.")
            continue
        cheapest = min(offers, key=lambda offer: (offer["price"], offer["duration_minutes"]))
        fastest = min(offers, key=lambda offer: (offer["duration_minutes"], offer["price"]))
        for offer in sorted(offers, key=lambda candidate: candidate["price"]):
            stop_text = "nonstop" if offer["stops"] == 0 else f"{offer['stops']} stop(s)"
            explanation = _explain_tradeoff(offer, cheapest, fastest)
            lines.append(
                f"  {offer['id']} · {offer['airline']} · "
                f"{offer['departure']}–{offer['arrival']} · "
                f"{_format_duration(offer['duration_minutes'])} · {stop_text} · "
                f"{offer['currency']} {offer['price']} total for this leg"
            )
            lines.append(f"    Bags: {offer['baggage']}. Check-in: {offer['web_checkin']}. {explanation}")
    if search["dry_run"]:
        if search["scenario"] == "seat_map_unavailable":
            lines.extend(("", "Sample seat map: unavailable in this scenario (seat selection can be skipped)."))
        else:
            lines.extend(("", "Sample seat map: rows 1–6 (A–F); occupied: 1C, 2A, 2F (or call operation=seat_map)."))
    if search["fare_grid"]:
        best_date = min(search["fare_grid"], key=lambda item: item["estimated_total"])
        lines.extend(("", "Nearby-date fare grid (estimates, not live quotes):"))
        lines.extend(
            f"  {item['date']} · about USD {item['estimated_total']}"
            for item in search["fare_grid"]
        )
        lines.append(f"  Best estimated date: {best_date['date']} (about USD {best_date['estimated_total']}).")
    return "\n".join(lines)


def _explain_tradeoff(offer: dict, cheapest: dict, fastest: dict | None = None) -> str:
    if offer["id"] == cheapest["id"]:
        if fastest and fastest["id"] != offer["id"]:
            extra_min = offer["duration_minutes"] - fastest["duration_minutes"]
            if extra_min > 0:
                return (
                    f"Lowest price shown; takes {_format_duration(extra_min)} longer "
                    f"than fastest option ({fastest['airline']})."
                )
        return "Lowest price shown; compare the connection and total travel time."
    difference = offer["price"] - cheapest["price"]
    parts = [f"About USD {difference} more than the lowest fare"]
    time_diff = cheapest["duration_minutes"] - offer["duration_minutes"]
    if time_diff > 0:
        parts.append(f"{_format_duration(time_diff)} faster")
    elif time_diff < 0:
        parts.append(f"{_format_duration(-time_diff)} slower")
    if offer["stops"] == 0 and cheapest["stops"] > 0:
        parts.append(f"nonstop vs {cheapest['stops']} stop(s)")
    elif offer["stops"] < cheapest["stops"]:
        parts.append(f"fewer stops ({offer['stops']} vs {cheapest['stops']})")
    if "Refundable" in offer["cancellation"]:
        parts.append("refundable fare")
    elif "no change fee" in offer["changes"].lower():
        parts.append("no change fee")
    return "; ".join(parts) + "."


def _search(params: dict, player=None) -> str:
    request = _parse_search_request(params)
    if request["scenario"] == "no_flights":
        offers_by_leg = [[] for _ in request["segments"]]
    else:
        fetch_offers = _build_sample_offers if request["dry_run"] else _live_offers
        offers_by_leg = [
            fetch_offers(index, segment, request)
            for index, segment in enumerate(request["segments"], start=1)
        ]

    search_id = secrets.token_hex(6)
    now = datetime.now().astimezone()
    search = {
        **request,
        "id": search_id,
        "created_at": now.isoformat(timespec="seconds"),
        "hold_expires_at": (now + _SEARCH_TTL).isoformat(timespec="seconds"),
        "offers_by_leg": offers_by_leg,
        "fare_grid": _fare_grid(request) if request["dry_run"] else [],
    }
    with _LOCK:
        _atomic_json(_search_path(search_id), search)
    _record_event("search", {
        "search_id": search_id,
        "trip_type": request["trip_type"],
        "leg_count": len(request["segments"]),
        "dry_run": request["dry_run"],
        "offer_count": sum(len(offers) for offers in offers_by_leg),
    })
    report = _format_search(search)
    if player:
        player.show_content("Flight Search", report)
    if any(not offers for offers in offers_by_leg):
        return f"{report}\n\nNo bookable results are available for every leg; try alternate dates or routes."
    return (
        f"{report}\n\nChoose one offer ID per leg, then call flight_booking with "
        f"operation=review and search_id={search_id}."
    )


def _validate_review(params: dict) -> dict:
    search_id = str(params.get("search_id", "")).strip().lower()
    search = _read_search(search_id)
    choices = params.get("choices")
    if not isinstance(choices, list) or len(choices) != len(search["segments"]):
        raise ValueError("Provide exactly one {leg, offer_id} choice for every flight leg.")

    selected = []
    seen_legs = set()
    for choice in choices:
        if not isinstance(choice, dict):
            raise ValueError("Each flight choice must include a leg number and offer_id.")
        leg = choice.get("leg")
        if isinstance(leg, bool) or not isinstance(leg, int) or not 1 <= leg <= len(search["segments"]):
            raise ValueError("Flight choice leg numbers start at 1.")
        if leg in seen_legs:
            raise ValueError(f"Choose only one offer for leg {leg}.")
        offer_id = str(choice.get("offer_id", "")).strip()
        offers = search["offers_by_leg"][leg - 1]
        offer = next((item for item in offers if item["id"] == offer_id), None)
        if offer is None:
            raise ValueError(f"Offer {offer_id!r} is not available for leg {leg}.")
        seen_legs.add(leg)
        selected.append({"leg": leg, "segment": search["segments"][leg - 1], "offer": offer})
    selected.sort(key=lambda item: item["leg"])

    names = params.get("passenger_names")
    expected_passengers = sum(search["passengers"].values())
    if not isinstance(names, list) or len(names) != expected_passengers:
        raise ValueError(f"Provide exactly {expected_passengers} passenger name(s) for review.")
    passenger_names = []
    for name in names:
        normalized = re.sub(r"\s+", " ", str(name)).strip()
        if not normalized or len(normalized) > 100:
            raise ValueError("Passenger names must be non-empty and at most 100 characters.")
        passenger_names.append(normalized)

    email = str(params.get("contact_email", "")).strip()
    phone = str(params.get("contact_phone", "")).strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Provide a valid contact email address.")
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 7 or len(digits) > 15:
        raise ValueError("Provide a contact phone number with 7 to 15 digits.")

    seats = params.get("seats", [])
    if not isinstance(seats, list):
        raise ValueError("seats must be a list of {leg, seat} selections.")
    if seats and search["scenario"] == "seat_map_unavailable":
        raise ValueError("The seat map is unavailable in this scenario; continue without choosing seats.")
    if seats and not search["dry_run"]:
        raise ValueError("Live seat maps are not connected; continue without choosing seats.")
    normalized_seats = []
    for seat in seats:
        if not isinstance(seat, dict):
            raise ValueError("Each seat selection must include a leg number and seat.")
        leg = seat.get("leg")
        seat_code = str(seat.get("seat", "")).strip().upper()
        if isinstance(leg, bool) or not isinstance(leg, int) or not 1 <= leg <= len(search["segments"]):
            raise ValueError("Seat selection leg numbers start at 1.")
        if seat_code not in _AVAILABLE_SEATS:
            raise ValueError(f"Seat {seat_code!r} is unavailable in the sample seat map.")
        if any(entry["leg"] == leg for entry in normalized_seats):
            raise ValueError(f"Choose at most one seat for leg {leg}.")
        normalized_seats.append({"leg": leg, "seat": seat_code})

    total = sum(item["offer"]["price"] for item in selected)
    now = datetime.now().astimezone()
    return {
        "id": secrets.token_hex(6),
        "search_id": search_id,
        "expires_at": min(
            now + _REVIEW_TTL,
            datetime.fromisoformat(search["hold_expires_at"]),
        ).isoformat(timespec="seconds"),
        "search": search,
        "selected": selected,
        "total": total,
        "passenger_names": passenger_names,
        "contact_email": email,
        "contact_phone": phone,
        "seats": normalized_seats,
    }


def _review_text(review: dict) -> str:
    search = review["search"]
    lines = [
        "Flight booking review · sample itinerary",
        f"Cabin: {search['cabin'].replace('_', ' ')}",
        f"Travelers: {', '.join(review['passenger_names'])}",
        f"Contact: {review['contact_email']} · {review['contact_phone']}",
    ]
    if search["scenario"] == "seat_map_unavailable":
        lines.append("Seat map unavailable; no seat has been reserved.")
    elif not search["dry_run"]:
        lines.append("Live seat maps are unavailable; no seat has been reserved.")
    seat_by_leg = {item["leg"]: item["seat"] for item in review["seats"]}
    for item in review["selected"]:
        offer = item["offer"]
        segment = item["segment"]
        lines.extend([
            "",
            f"Leg {item['leg']}: {segment['origin']} → {segment['destination']} · {segment['date']}",
            f"{offer['airline']} · {offer['departure']}–{offer['arrival']} · "
            f"{_format_duration(offer['duration_minutes'])} · "
            f"{offer['stops']} stop(s) · {offer['currency']} {offer['price']}",
            f"Seat: {seat_by_leg.get(item['leg'], 'not selected')}",
            f"Baggage: {offer['baggage']}",
            f"Web check-in: {offer.get('web_checkin', 'Verify check-in window with the airline')}",
            f"Changes: {offer['changes']}",
            f"Cancellation: {offer['cancellation']}",
        ])
    lines.extend([
        "",
        f"Sample total: USD {review['total']}",
        "This is a demo handoff only. No card details are requested, no charge is made, "
        "and no live reservation or ticket will be issued.",
        "Passenger names and contact details are held in memory for this review only; "
        "they are not written to the local itinerary or replay log.",
    ])
    return "\n".join(lines)


def _show(player, title: str, text: str) -> None:
    if player:
        player.show_content(title, text)


def _request_review(params: dict, player=None) -> str:
    review = _validate_review(params)
    with _LOCK:
        _PENDING_REVIEWS[review["id"]] = review
    _record_event("review_created", {
        "review_id": review["id"],
        "search_id": review["search_id"],
        "total": review["total"],
        "seat_count": len(review["seats"]),
    })
    report = _review_text(review)
    _show(player, "Flight Booking Review", report)
    return (
        f"{report}\n\nReview ID: {review['id']}. If everything is correct, call "
        f"flight_booking with operation=confirm and review_id={review['id']} to request "
        "approval on the JARVIS HUD."
    )


def _schedule_checkin_reminders(itinerary: dict, player=None) -> list[dict]:
    from actions.reminder import reminder

    reminders = []
    for index, segment in enumerate(itinerary["segments"], start=1):
        target = datetime.combine(
            date.fromisoformat(segment["date"]) - timedelta(days=1),
            time(hour=9),
        )
        if target <= datetime.now():
            reminders.append({"leg": index, "scheduled": False, "reason": "Departure is too soon for a 9 AM prior-day reminder."})
            continue
        try:
            result = reminder(
                {
                    "date": target.strftime("%Y-%m-%d"),
                    "time": target.strftime("%H:%M"),
                    "message": (
                        f"Web check-in reminder for sample PNR {itinerary['pnr']}, "
                        f"leg {index}: {segment['origin']} to {segment['destination']}. "
                        "Verify the airline's check-in window."
                    ),
                },
                player=player,
            )
        except Exception as exc:
            _LOG.exception("Could not schedule check-in reminder for flight leg %s", index)
            result = f"Reminder could not be scheduled: {exc}"
        scheduled = result.startswith("Reminder set for ")
        reminders.append({
            "leg": index,
            "scheduled": scheduled,
            "date": target.strftime("%Y-%m-%d"),
            "time": target.strftime("%H:%M"),
            "status": result,
        })
    return reminders


def _complete_review_impl(review_id: str, player=None) -> str:
    with _LOCK:
        review = _PENDING_REVIEWS.pop(review_id, None)
    if review is None:
        return "This flight review is no longer available. Review the itinerary again before requesting approval."
    if datetime.now().astimezone() > datetime.fromisoformat(review["expires_at"]):
        _record_event("review_expired", {"review_id": review_id, "search_id": review["search_id"]})
        text = "The sample fare hold expired before approval. Search again to get a new sample fare."
        _show(player, "Flight Fare Hold Expired", text)
        return text

    search = review["search"]
    scenario = search["scenario"]
    if scenario == "hold_expired":
        _record_event("hold_expired", {"review_id": review_id, "search_id": review["search_id"]})
        text = "The sample fare hold expired. No itinerary was saved and no payment was attempted."
        _show(player, "Flight Fare Hold Expired", text)
        return text
    if scenario == "payment_declined":
        _record_event("payment_declined", {"review_id": review_id, "search_id": review["search_id"]})
        text = "Simulated payment declined. No itinerary was saved; no real payment was attempted."
        _show(player, "Simulated Payment Declined", text)
        return text
    if scenario == "price_change":
        changed_offer = review["selected"][0]["offer"]
        changed_offer["price"] += 42
        search["scenario"] = "normal"
        with _LOCK:
            _atomic_json(_search_path(search["id"]), search)
        _record_event("price_changed", {
            "review_id": review_id,
            "search_id": review["search_id"],
            "offer_id": changed_offer["id"],
            "new_price": changed_offer["price"],
        })
        text = (
            f"The sample fare changed before handoff. {changed_offer['id']} is now "
            f"{changed_offer['currency']} {changed_offer['price']} for that leg. "
            "No itinerary was saved. Review the updated fare and request approval again."
        )
        _show(player, "Flight Fare Changed", text)
        return text

    pnr = "JV" + secrets.token_hex(4).upper()
    itinerary = {
        "pnr": pnr,
        "sample": True,
        "dry_run": search["dry_run"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "trip_type": search["trip_type"],
        "cabin": search["cabin"],
        "passengers": search["passengers"],
        "segments": [
            {
                **item["segment"],
                "airline": item["offer"]["airline"],
                "departure": item["offer"]["departure"],
                "arrival": item["offer"]["arrival"],
                "duration_minutes": item["offer"]["duration_minutes"],
                "stops": item["offer"]["stops"],
                "price": item["offer"]["price"],
                "currency": item["offer"]["currency"],
                "seat": next((seat["seat"] for seat in review["seats"] if seat["leg"] == item["leg"]), None),
                "fare_rules": {
                    "baggage": item["offer"]["baggage"],
                    "web_checkin": item["offer"].get(
                        "web_checkin",
                        "Verify check-in window with the airline",
                    ),
                    "changes": item["offer"]["changes"],
                    "cancellation": item["offer"]["cancellation"],
                },
            }
            for item in review["selected"]
        ],
        "total": review["total"],
        "currency": "USD",
        "payment_status": "simulated_approved_no_charge",
    }
    path = _data_dir() / "itineraries" / f"{pnr}.json"
    with _LOCK:
        _atomic_json(path, itinerary)
    itinerary["check_in_reminders"] = _schedule_checkin_reminders(itinerary, player)
    reminder_status_saved = True
    try:
        with _LOCK:
            _atomic_json(path, itinerary)
    except OSError:
        reminder_status_saved = False
        _LOG.exception("Itinerary was saved but reminder status could not be persisted")
    replay_saved = True
    try:
        _record_event("sample_itinerary_saved", {
            "pnr": pnr,
            "search_id": review["search_id"],
            "total": review["total"],
            "reminders_scheduled": sum(item["scheduled"] for item in itinerary["check_in_reminders"]),
        })
    except OSError:
        replay_saved = False
        _LOG.exception("Sample itinerary was saved but replay log could not be updated")
    scheduled_count = sum(item["scheduled"] for item in itinerary["check_in_reminders"])
    text = (
        f"Simulated handoff approved. Sample PNR {pnr} was saved locally with the "
        f"itinerary and fare rules (USD {review['total']}). "
        f"{scheduled_count} web check-in reminder(s) were scheduled. "
        "No real ticket was issued and no payment was charged."
    )
    if not reminder_status_saved:
        text += " Reminder scheduling status could not be saved with the itinerary."
    if not replay_saved:
        text += " The replay log could not be updated."
    _show(player, "Sample Flight Itinerary", text)
    return text


def _complete_review(review_id: str, player=None) -> str:
    try:
        return _complete_review_impl(review_id, player)
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        _LOG.exception("Could not complete the simulated flight handoff")
        text = (
            f"The simulated flight handoff could not finish: {exc}. No live payment "
            "or airline ticket is initiated by this tool. Check saved itineraries "
            "before retrying."
        )
        _show(player, "Flight Handoff Error", text)
        return text


def _confirm_review(params: dict, player=None) -> str:
    review_id = str(params.get("review_id", "")).strip().lower()
    if not re.fullmatch(r"[a-f0-9]{12}", review_id):
        return "Provide the review_id returned by the flight_booking review operation."
    with _LOCK:
        review = _PENDING_REVIEWS.get(review_id)
    if review is None:
        return "That flight review expired or is no longer available. Review the itinerary again."
    if datetime.now().astimezone() > datetime.fromisoformat(review["expires_at"]):
        with _LOCK:
            _PENDING_REVIEWS.pop(review_id, None)
        return "That flight review expired. Search and review the itinerary again."
    if confirm.pending_title():
        return "Another approval is already waiting on the HUD. Resolve that first."

    _record_event("confirm_requested", {
        "review_id": review_id,
        "search_id": review["search_id"],
        "total": review["total"],
    })
    return confirm.request(
        key="flight_booking",
        title="Approve simulated flight payment handoff",
        detail=_review_text(review),
        run=lambda: _complete_review(review_id, player),
    )


def _seat_map(params: dict, player=None) -> str:
    search_id = str(params.get("search_id", "")).strip().lower()
    search = _read_search(search_id)
    if search["scenario"] == "seat_map_unavailable" or not search["dry_run"]:
        text = (
            f"Seat map unavailable for search {search_id}. "
            "Continue to review without selecting seats."
        )
        _show(player, "Flight Seat Map", text)
        return text

    leg = params.get("leg")
    if leg is not None:
        if isinstance(leg, bool) or not isinstance(leg, int) or not 1 <= leg <= len(search["segments"]):
            raise ValueError("Seat map leg numbers start at 1.")
        legs = [leg]
    else:
        legs = list(range(1, len(search["segments"]) + 1))

    lines = [f"Sample seat map for search {search_id} (X = occupied):"]
    for leg_num in legs:
        segment = search["segments"][leg_num - 1]
        lines.append(f"Leg {leg_num}: {segment['origin']} → {segment['destination']} · {segment['date']}")
        for row in range(1, 7):
            left = " ".join(f"{row}{c}" if f"{row}{c}" in _AVAILABLE_SEATS else " X" for c in "ABC")
            right = " ".join(f"{row}{c}" if f"{row}{c}" in _AVAILABLE_SEATS else " X" for c in "DEF")
            lines.append(f"  Row {row}: {left}  |  {right}")
    _record_event("seat_map_viewed", {"search_id": search_id, "legs": legs})
    report = "\n".join(lines)
    _show(player, "Flight Seat Map", report)
    return report


def _list_itineraries() -> str:
    directory = _data_dir() / "itineraries"
    if not directory.exists():
        return "No sample flight itineraries have been saved on this device."
    records = []
    for path in sorted(directory.glob("JV*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
        itinerary = _read_json(path, None)
        if not isinstance(itinerary, dict):
            raise ValueError(f"Saved itinerary {path.name} has an invalid format.")
        route = " · ".join(f"{item['origin']} → {item['destination']}" for item in itinerary["segments"])
        records.append(f"{itinerary['pnr']} · {route} · USD {itinerary['total']} · sample only")
    return "\n".join(records) if records else "No sample flight itineraries have been saved on this device."


def _replay_log() -> str:
    events = _read_json(_data_dir() / "replay.json", [])
    if not isinstance(events, list):
        raise ValueError("The flight replay log has an invalid format.")
    if not events:
        return "No flight-booking actions are in the replay log."
    return "\n".join(
        f"{event.get('at', '')} · {event.get('action', '')} · "
        f"{json.dumps(event.get('details', {}), ensure_ascii=False)}"
        for event in events[-30:]
    )


def flight_booking(parameters: dict, player=None, **_context) -> str:
    params = parameters or {}
    operation = str(params.get("operation", "search")).strip().lower()
    try:
        if operation == "search":
            return _search(params, player)
        if operation == "seat_map":
            return _seat_map(params, player)
        if operation == "review":
            return _request_review(params, player)
        if operation == "confirm":
            return _confirm_review(params, player)
        if operation == "saved":
            return _list_itineraries()
        if operation == "replay":
            return _replay_log()
        return "Choose operation search, seat_map, review, confirm, saved, or replay."
    except (ValueError, TypeError) as exc:
        return f"Flight booking could not complete {operation}: {exc}"
    except OSError as exc:
        _LOG.exception("Flight-booking operation %s failed during local I/O", operation)
        return f"Flight booking could not complete {operation}: {exc}"


TOOL = {
    "name": "flight_booking",
    "description": (
        "Run the flight-booking workflow. First search one-way, return, or multi-city "
        "trips with cabin, passenger counts and flexible dates. Choose one offer per leg, "
        "then review passenger/contact details, seats and fare rules. Only call confirm "
        "after the user has reviewed the details; it puts an explicit approval on the "
        "JARVIS HUD. All booking/payment handoffs are simulations: no card is collected, "
        "no charge or live ticket is issued. Use saved or replay to retrieve local demo data."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "operation": {
                "type": "STRING",
                "enum": ["search", "seat_map", "review", "confirm", "saved", "replay"],
                "description": "Workflow step. Defaults to search.",
            },
            "trip_type": {
                "type": "STRING",
                "enum": ["one_way", "return", "multi_city"],
                "description": "Required for search.",
            },
            "segments": {
                "type": "ARRAY",
                "description": "For search: ordered legs with origin, destination and YYYY-MM-DD date.",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "origin": {"type": "STRING"},
                        "destination": {"type": "STRING"},
                        "date": {"type": "STRING"},
                    },
                    "required": ["origin", "destination", "date"],
                },
            },
            "cabin": {
                "type": "STRING",
                "enum": ["economy", "premium_economy", "business", "first"],
                "description": "Cabin class for search.",
            },
            "adults": {"type": "INTEGER", "description": "Adult count, default 1."},
            "children": {"type": "INTEGER", "description": "Child count, default 0."},
            "infants": {"type": "INTEGER", "description": "Infant count, default 0."},
            "flexibility_days": {
                "type": "INTEGER",
                "enum": [0, 1, 3],
                "description": "Estimated date grid radius in days.",
            },
            "dry_run": {
                "type": "BOOLEAN",
                "description": "Defaults true for fictional local sample results. False reads live Google Flights page text; booking stays simulated.",
            },
            "scenario": {
                "type": "STRING",
                "enum": ["normal", "no_flights", "price_change", "hold_expired", "seat_map_unavailable", "payment_declined"],
                "description": "Dry-run failure scenario for testing.",
            },
            "search_id": {"type": "STRING", "description": "ID returned by search."},
            "leg": {"type": "INTEGER", "description": "Optional 1-based leg number for seat_map."},
            "choices": {
                "type": "ARRAY",
                "description": "For review: exactly one {leg, offer_id} selection per leg; legs start at 1.",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "leg": {"type": "INTEGER"},
                        "offer_id": {"type": "STRING"},
                    },
                    "required": ["leg", "offer_id"],
                },
            },
            "passenger_names": {
                "type": "ARRAY",
                "description": "For review only: one full name per passenger; held in memory and never saved to local files.",
                "items": {"type": "STRING"},
            },
            "contact_email": {"type": "STRING", "description": "For review only; not saved."},
            "contact_phone": {"type": "STRING", "description": "For review only; not saved."},
            "seats": {
                "type": "ARRAY",
                "description": "Optional sample seats for review: {leg, seat}, e.g. {leg: 1, seat: 3A}.",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "leg": {"type": "INTEGER"},
                        "seat": {"type": "STRING"},
                    },
                    "required": ["leg", "seat"],
                },
            },
            "review_id": {"type": "STRING", "description": "ID returned by review; required to request approval."},
        },
        "required": [],
    },
    "handler": flight_booking,
}
