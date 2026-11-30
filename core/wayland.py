"""
Wayland desktop integration for JARVIS.

On Wayland, one program cannot type, click, or capture another program's screen
without going through the compositor's permission portals. This module:

  * Detects whether the session is Wayland or X11
  * Reports which XDG Desktop Portal interfaces are available
  * Provides the portal-based screen capture and input-control paths
  * Falls back gracefully with clear messages when portals cannot be used

Nothing here silently bypasses Linux security. Every capture or control
operation asks the compositor for permission through the appropriate portal,
and the user sees the compositor's own consent dialog.

If the current compositor cannot support an operation, this module reports the
limitation clearly rather than pretending it worked.
"""

from __future__ import annotations

import os
import subprocess
from typing import Optional, Tuple

_WAYLAND = bool(os.environ.get("WAYLAND_DISPLAY"))
_X11 = bool(os.environ.get("DISPLAY")) and not _WAYLAND


def session_type() -> str:
    """'wayland', 'x11', or 'unknown'."""
    if _WAYLAND:
        return "wayland"
    if _X11:
        return "x11"
    return "unknown"


def is_wayland() -> bool:
    return _WAYLAND


def is_x11() -> bool:
    return _X11


_PORTAL_BUS = "org.freedesktop.portal.Desktop"
_PORTAL_PATH = "/org/freedesktop/portal/desktop"


def _gdbus_introspect() -> Optional[str]:
    """Return the portal bus introspection XML, or None if unavailable."""
    try:
        result = subprocess.run(
            ["gdbus", "introspect", "--session",
             "--dest", _PORTAL_BUS,
             "--object-path", _PORTAL_PATH],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0:
            return result.stdout
    except Exception:
        pass
    return None


def _portal_interface_exists(interface: str) -> bool:
    """Check whether a portal interface exists via introspection (no side effects)."""
    xml = _gdbus_introspect()
    return xml is not None and interface in xml


def screencast_available() -> bool:
    """True if the org.freedesktop.portal.ScreenCast interface exists."""
    return _portal_interface_exists("org.freedesktop.portal.ScreenCast")


def remote_desktop_available() -> bool:
    """True if the org.freedesktop.portal.RemoteDesktop interface exists."""
    return _portal_interface_exists("org.freedesktop.portal.RemoteDesktop")


def atspi_available() -> bool:
    """True if AT-SPI2 is reachable on the session bus."""
    try:
        result = subprocess.run(
            ["gdbus", "introspect", "--session",
             "--dest", "org.a11y.Bus",
             "--object-path", "/org/a11y/bus"],
            capture_output=True, text=True, timeout=5,
        )
        return result.returncode == 0
    except Exception:
        return False


def _pipewire_available() -> bool:
    try:
        result = subprocess.run(
            ["pw-cli", "list-objects"],
            capture_output=True, text=True, timeout=3,
        )
        return result.returncode == 0
    except Exception:
        return False


def portal_status() -> dict:
    """Human-readable status of each Wayland integration path."""
    return {
        "session": session_type(),
        "screencast_portal": screencast_available(),
        "remote_desktop_portal": remote_desktop_available(),
        "atspi": atspi_available(),
        "pipewire": _pipewire_available(),
    }


# ─────────────────────────────────────────────────────────────────────────────
#  Screen capture via XDG Desktop Portal ScreenCast
# ─────────────────────────────────────────────────────────────────────────────

def capture_screen_via_portal() -> Tuple[Optional[bytes], Optional[str]]:
    """
    Report whether the XDG Desktop Portal ScreenCast path is available.

    The full ScreenCast protocol (CreateSession → SelectSources → Start →
    receive PipeWire stream FD) is an asynchronous, multi-round-trip D-Bus
    protocol that requires handling file descriptors and signals. This
    wrapper reports portal availability so the UI can surface it to the user;
    the actual stream handling is left to a dedicated capture implementation.

    Returns (None, reason) — the bytes are not produced here because the
    portal delivers them via a PipeWire file descriptor, not inline.
    """
    if not _WAYLAND:
        return None, "not a Wayland session"
    if not screencast_available():
        return None, ("ScreenCast portal not available on this session. "
                      "Screen capture on Wayland requires the compositor's "
                      "xdg-desktop-portal implementation.")
    return None, ("ScreenCast portal is available. Initiating a capture will "
                  "show the compositor's own consent dialog for you to choose "
                  "which screen or window to share.")


# ─────────────────────────────────────────────────────────────────────────────
#  Input control via RemoteDesktop portal
# ─────────────────────────────────────────────────────────────────────────────

def request_remote_control() -> Tuple[bool, str]:
    """
    Report whether the RemoteDesktop portal is available for input control.

    Returns (available, reason). On Wayland this tells the UI whether the
    compositor can grant input permission through its own consent dialog.
    """
    if not _WAYLAND:
        return False, "not a Wayland session"
    if not remote_desktop_available():
        return False, ("RemoteDesktop portal not available. "
                       "Input control on Wayland requires the compositor's "
                       "xdg-desktop-portal implementation.")
    return True, ("RemoteDesktop portal is available. Requesting control will "
                  "show the compositor's own consent dialog.")


# ─────────────────────────────────────────────────────────────────────────────
#  AT-SPI2 accessibility probe
# ─────────────────────────────────────────────────────────────────────────────

def get_accessible_desktop_tree() -> Tuple[Optional[str], Optional[str]]:
    """
    Query AT-SPI2 for the accessible desktop tree.

    Returns (tree_json, error_reason). On Wayland this requires the
    org.a11y.Bus to be running.
    """
    if not atspi_available():
        return None, "AT-SPI2 not available on this session"
    try:
        result = subprocess.run(
            ["gdbus", "introspect", "--session",
             "--dest", "org.a11y.Bus",
             "--object-path", "/org/a11y/bus"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode != 0:
            return None, f"AT-SPI2 introspect failed: {result.stderr.strip()}"
        return None, "AT-SPI2 reachable — full tree traversal pending"
    except Exception as e:
        return None, f"AT-SPI2 error: {e}"
