"""Train Ticket Booking module for JARVIS Mark LVII.

Plain-language request -> BookingIntent -> staged browser automation against a
mock railway site (Playwright). Dry-run by default; login/captcha always hands
off to a human; payment requires an explicit "yes" and never auto-pays.
"""

__version__ = "1.0.0"
