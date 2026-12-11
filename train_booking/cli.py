"""Command line entry: python -m train_booking "book 2 tickets ..." [--resume ID]"""
from __future__ import annotations

import argparse
import sys

from .errors import BookingError
from .runner import resume_booking, run_booking


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="train_booking",
        description="JARVIS train ticket booking module (dry-run by default).")
    ap.add_argument("request", nargs="?", default="",
                    help="Plain-language booking request")
    ap.add_argument("--resume", metavar="RUN_ID",
                    help="Resume a saved run from its state file")
    ap.add_argument("--base-url", default=None,
                    help="Override booking target (default: mock site)")
    args = ap.parse_args(argv)

    try:
        if args.resume:
            state = resume_booking(args.resume)
        else:
            if not args.request:
                ap.error("provide a request or --resume RUN_ID")
            state = run_booking(args.request,
                                base_url_override=args.base_url)
    except BookingError as e:
        print(f"Booking stopped: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nInterrupted — run state was saved; resume with --resume.")
        return 130

    fare = state.fare or {}
    print(f"\nDone. PNR: {state.pnr or '(dry run — none)'}")
    print(f"Fare total: Rs.{fare.get('total', 0)}")
    print(f"Itinerary: {state.itinerary_path}")
    print(f"Replay log: ./replay/{state.run_id}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
