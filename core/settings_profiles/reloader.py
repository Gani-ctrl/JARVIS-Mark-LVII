"""Hot-reload watcher for settings files."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Callable, List

from .exceptions import SettingsError
from .store import SettingsStore


Listener = Callable[[dict], None]


class SettingsReloader:
    def __init__(self, store: SettingsStore, path=None, poll_interval: float = 0.5,
                 debounce: float = 0.2):
        self.store = store
        self.path = Path(path) if path is not None else Path(store.path)
        self.poll_interval = max(0.05, float(poll_interval))
        self.debounce = max(0.0, float(debounce))
        self._listeners: List[Listener] = []
        self._lock = threading.RLock()
        self._thread = None
        self._stop_event = threading.Event()
        self._last_signature = None
        self._pending_since = None
        self._last_good = store.get_all()

    def add_listener(self, cb: Listener) -> None:
        with self._lock:
            if cb not in self._listeners:
                self._listeners.append(cb)

    def remove_listener(self, cb: Listener) -> None:
        with self._lock:
            if cb in self._listeners:
                self._listeners.remove(cb)

    def _signature(self):
        try:
            st = self.path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _notify(self, data: dict) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(dict(data))
            except Exception:
                pass

    def reload_now(self) -> bool:
        try:
            data = self.store.load()
        except SettingsError:
            return False
        self._last_good = dict(data)
        self._notify(self._last_good)
        return True

    def _loop(self) -> None:
        self._last_signature = self._signature()
        while not self._stop_event.is_set():
            sig = self._signature()
            if sig != self._last_signature:
                self._last_signature = sig
                self._pending_since = time.monotonic()
            if self._pending_since is not None:
                if time.monotonic() - self._pending_since >= self.debounce:
                    self._pending_since = None
                    # attempt reload
                    prev = dict(self._last_good)
                    try:
                        data = self.store.load()
                    except SettingsError:
                        # retain last good: restore
                        try:
                            self.store.update(prev)
                        except Exception:
                            pass
                        self._last_good = prev
                        continue
                    self._last_good = dict(data)
                    self._notify(self._last_good)
            self._stop_event.wait(self.poll_interval)

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=timeout)
        with self._lock:
            self._thread = None
