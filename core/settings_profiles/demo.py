"""Runnable demo for settings profiles module (uses temp dirs only)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from core.settings_profiles.schema import Field, SettingsSchema
from core.settings_profiles.store import SettingsStore
from core.settings_profiles.profiles import ProfileManager
from core.settings_profiles.reloader import SettingsReloader
from core.settings_profiles.launch_at_login import is_enabled


def _schema():
    return SettingsSchema(fields={
        "name": Field("name", str, default="jarvis", required=True),
        "count": Field("count", int, default=1, minimum=0, maximum=10),
        "mode": Field("mode", str, default="a", allowed=["a", "b"]),
    })


def main() -> None:
    d = tempfile.mkdtemp()
    p = Path(d) / "s.enc"
    kp = Path(d) / "k.key"
    sp = Path(d) / "profiles.json"
    store = SettingsStore(_schema(), p, kp)
    pm = ProfileManager(store, sp)
    print("initial:", store.get_all())
    for prof in ("work", "gaming", "dev"):
        pm.switch_profile(prof)
        print(prof, "->", store.get_all())
    events = []
    reloader = SettingsReloader(store, p, poll_interval=0.05, debounce=0.05)
    reloader.add_listener(lambda d: events.append(d))
    reloader.start()
    store.set("count", 2)
    import time
    time.sleep(0.2)
    reloader.stop()
    print("reloaded events:", len(events))
    print("launch at login status:", is_enabled())


if __name__ == "__main__":
    main()
