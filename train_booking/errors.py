"""Error types for the train booking module."""


class BookingError(Exception):
    """Base class for all train-booking failures."""


class IntentError(BookingError):
    """The request could not be understood well enough to proceed."""


class StationResolutionError(BookingError):
    """A station/city could not be resolved unambiguously."""


class NoSeatsError(BookingError):
    """No availability in the requested class; carries suggestions."""

    def __init__(self, message: str, suggestions: list | None = None):
        super().__init__(message)
        self.suggestions = suggestions or []


class TatkalWindowError(BookingError):
    """The request is inside (or before) the Tatkal booking window."""


class SessionTimeoutError(BookingError):
    """The browser session expired mid-flow; re-login handoff required."""


class LayoutChangeError(BookingError):
    """An expected element/selector was not found on the page."""


class NetworkError(BookingError):
    """A page load or request failed; safe to retry from saved state."""


class DuplicateBookingError(BookingError):
    """The same intent already exists in the local itinerary."""


class PaymentDeclinedError(BookingError):
    """The user did not approve the fare (anything but an explicit 'yes')."""
