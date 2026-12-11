# Flight booking action

JARVIS provides two flight actions:

- `flight_finder` reads a single-route Google Flights page and summarizes extracted results.
- `flight_booking` manages a multi-step search, review, and **simulated** approval workflow.

## Workflow

1. Call `flight_booking` with `operation=search`, `trip_type` (`one_way`, `return`, or `multi_city`), ordered `segments`, cabin, traveler counts, date flexibility, and `dry_run=true`.
2. Compare each leg's sample fares, duration, stops, baggage allowance, web check-in window, changes, and cancellation conditions. Optionally inspect available sample seats with `operation=seat_map` and `search_id`. Choose an offer ID for every leg.
3. Call `operation=review` with the search ID, one offer per leg, passenger names, contact details, and optional seat choices. The HUD panel shows the complete review.
4. After the user has reviewed it, call `operation=confirm`. JARVIS places a 90-second approval request on the HUD. Only the user's HUD approval runs the completion callback.
5. On a normal demo scenario, JARVIS stores a sample PNR and itinerary under the per-user `Jarvis/flight_bookings/itineraries` data directory, including fare rules and web check-in details, and schedules local web-check-in reminders via the existing reminder action. Use `operation=saved` to list sample itineraries and `operation=replay` to read recent actions.

`passenger_names`, contact email, and phone are held in process memory until the review is confirmed or expires. They are displayed in the approval detail, but excluded from local itinerary files and replay logs. Do not use real passenger information with this simulation.

## Dry run and live search

`dry_run=true` (the default) uses fictional sample fares and seat availability. Nearby-date fare-grid values are estimates, not quotes.

`dry_run=false` reads a Google Flights page through JARVIS's existing browser-control action and parses its page text with the configured Gemini provider. This is search-only: availability, fare conditions, and baggage must be verified directly with the airline. Live seat maps and fare grids are not connected.

**No mode issues a live reservation or ticket, captures payment details, or charges a payment method.** The HUD approval confirms only the simulated handoff.

## Failure scenarios

Set `scenario` on a dry-run search to `no_flights`, `price_change`, `hold_expired`, `seat_map_unavailable`, or `payment_declined`. A changed fare, expired hold, or declined simulated payment never saves an itinerary.

## Example payloads (dry-run demo)

```json
{"operation": "search", "trip_type": "return", "segments": [{"origin": "DEL", "destination": "BLR", "date": "2026-12-20"}, {"origin": "BLR", "destination": "DEL", "date": "2026-12-24"}], "cabin": "economy", "adults": 1, "flexibility_days": 1, "dry_run": true}
{"operation": "seat_map", "search_id": "<search_id>"}
{"operation": "review", "search_id": "<search_id>", "choices": [{"leg": 1, "offer_id": "L1-F1"}, {"leg": 2, "offer_id": "L2-F1"}], "passenger_names": ["Taylor Traveler"], "contact_email": "taylor@example.test", "contact_phone": "+1 555 010 1234", "seats": [{"leg": 1, "seat": "3A"}]}
{"operation": "confirm", "review_id": "<review_id>"}
{"operation": "saved"}
{"operation": "replay"}
```

## Validation

```powershell
python -m unittest tests/test_flight_booking.py -v
python -m compileall -q actions/flight_booking.py actions/flight_finder.py providers/schema.py tests/test_flight_booking.py
```

No new package or API key is required for dry-run mode. Live search uses the app's configured browser and Gemini provider.
