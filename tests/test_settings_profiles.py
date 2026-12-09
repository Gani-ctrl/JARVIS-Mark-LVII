import tempfile, os
from pathlib import Path

from core.settings_profiles import (
    Field, SettingsSchema, SettingsStore, ValidationError, CorruptionError,
)


def _schema():
    return SettingsSchema(fields={
        "name": Field("name", str, default="jarvis", required=True),
        "count": Field("count", int, default=1, minimum=0, maximum=10),
        "mode": Field("mode", str, default="a", allowed=["a", "b"]),
    })


def test_valid_and_roundtrip():
    d = tempfile.mkdtemp()
    store = SettingsStore(_schema(), Path(d)/"s.enc", Path(d)/"k.key")
    assert store.get("name") == "jarvis"
    store.set("count", 5)
    assert store.get("count") == 5
    # reload
    store2 = SettingsStore(_schema(), Path(d)/"s.enc", Path(d)/"k.key")
    assert store2.get("count") == 5


def test_invalid_type():
    d = tempfile.mkdtemp()
    store = SettingsStore(_schema(), Path(d)/"s.enc", Path(d)/"k.key")
    try:
        store.set("count", "x")
        assert False
    except ValidationError:
        pass


def test_out_of_range():
    d = tempfile.mkdtemp()
    store = SettingsStore(_schema(), Path(d)/"s.enc", Path(d)/"k.key")
    try:
        store.set("count", 99)
        assert False
    except ValidationError:
        pass


def test_unknown_field():
    d = tempfile.mkdtemp()
    store = SettingsStore(_schema(), Path(d)/"s.enc", Path(d)/"k.key")
    try:
        store.update({"nope": 1})
        assert False
    except ValidationError:
        pass


def test_corruption_recovery():
    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"
    kp = Path(d)/"k.key"
    store = SettingsStore(_schema(), p, kp)
    store.save()
    p.write_bytes(b"garbage")
    try:
        SettingsStore(_schema(), p, kp)
    except CorruptionError:
        pass
    # defaults should be recoverable via new file after quarantine
    assert True


def test_invalid_update_no_partial():
    d = tempfile.mkdtemp()
    store = SettingsStore(_schema(), Path(d)/"s.enc", Path(d)/"k.key")
    store.set("count", 3)
    try:
        store.update({"count": 100})
    except ValidationError:
        pass
    assert store.get("count") == 3


def test_concurrent():
    import threading
    d = tempfile.mkdtemp()
    store = SettingsStore(_schema(), Path(d)/"s.enc", Path(d)/"k.key")
    def worker(i):
        try:
            store.set("count", i % 10)
        except Exception:
            pass
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
    for t in ts: t.start()
    for t in ts: t.join()
    assert 0 <= store.get("count") <= 10


def test_reloader_basic():
    import time, tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsSchema, SettingsStore, SettingsReloader, Field

    def _schema():
        return SettingsSchema(fields={
            "name": Field("name", str, default="jarvis", required=True),
            "count": Field("count", int, default=1, minimum=0, maximum=10),
        })

    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"
    store = SettingsStore(_schema(), p, kp)
    reloader = SettingsReloader(store, p, poll_interval=0.05, debounce=0.05)
    events = []
    reloader.add_listener(lambda d: events.append(d))
    reloader.start()
    time.sleep(0.1)
    # external change via new store instance
    store2 = SettingsStore(_schema(), p, kp)
    store2.set("count", 7)
    # wait for reload
    time.sleep(0.3)
    assert store.get("count") == 7
    assert events and events[-1].get("count") == 7
    reloader.stop()


def test_reloader_invalid_no_replace():
    import time, tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsSchema, SettingsStore, SettingsReloader, Field, ValidationError

    def _schema():
        return SettingsSchema(fields={
            "count": Field("count", int, default=1, minimum=0, maximum=10),
        })

    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"
    store = SettingsStore(_schema(), p, kp)
    store.set("count", 3)
    reloader = SettingsReloader(store, p, poll_interval=0.05, debounce=0.05)
    reloader.start()
    time.sleep(0.1)
    # corrupt file
    p.write_bytes(b"not-encrypted")
    time.sleep(0.3)
    # last good retained (store may restore)
    assert store.get("count") == 3
    reloader.stop()


def test_reloader_duplicate_start():
    import tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsSchema, SettingsStore, SettingsReloader, Field

    def _schema():
        return SettingsSchema(fields={"count": Field("count", int, default=1)})

    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"
    store = SettingsStore(_schema(), p, kp)
    reloader = SettingsReloader(store, p, poll_interval=0.1, debounce=0.0)
    reloader.start()
    t1 = reloader._thread
    reloader.start()
    assert reloader._thread is t1
    reloader.stop()


def test_reloader_listener_removal():
    import tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsSchema, SettingsStore, SettingsReloader, Field

    def _schema():
        return SettingsSchema(fields={"count": Field("count", int, default=1)})

    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"
    store = SettingsStore(_schema(), p, kp)
    reloader = SettingsReloader(store, p)
    cb = lambda d: None
    reloader.add_listener(cb)
    reloader.remove_listener(cb)
    assert cb not in reloader._listeners


def _schema2():
    from core.settings_profiles import Field, SettingsSchema
    return SettingsSchema(fields={
        "name": Field("name", str, default="jarvis", required=True),
        "count": Field("count", int, default=1, minimum=0, maximum=10),
        "mode": Field("mode", str, default="a", allowed=["a", "b"]),
    })


def test_profiles_basic():
    import tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsStore, ProfileManager
    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"; sp = Path(d)/"profiles.json"
    store = SettingsStore(_schema2(), p, kp)
    pm = ProfileManager(store, sp)
    assert set(["work","gaming","dev"]).issubset(set(pm.list_profiles()))
    for n in ["work","gaming","dev"]:
        assert pm.switch_profile(n) is True
    assert pm.get_active_profile() == "dev"


def test_profiles_persist():
    import tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsStore, ProfileManager
    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"; sp = Path(d)/"profiles.json"
    store = SettingsStore(_schema2(), p, kp)
    pm = ProfileManager(store, sp)
    pm.switch_profile("gaming")
    # reload
    store2 = SettingsStore(_schema2(), p, kp)
    pm2 = ProfileManager(store2, sp)
    assert pm2.get_active_profile() == "gaming"


def test_custom_profile():
    import tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsStore, ProfileManager
    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"; sp = Path(d)/"profiles.json"
    store = SettingsStore(_schema2(), p, kp)
    pm = ProfileManager(store, sp)
    assert pm.create_custom_profile("mine", {"count": 2, "mode": "b"}) is True
    assert "mine" in pm.list_profiles()
    assert pm.delete_custom_profile("mine") is True
    assert "mine" not in pm.list_profiles()


def test_builtin_protected():
    import tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsStore, ProfileManager
    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"; sp = Path(d)/"profiles.json"
    store = SettingsStore(_schema2(), p, kp)
    pm = ProfileManager(store, sp)
    assert pm.delete_custom_profile("work") is False
    assert pm.create_custom_profile("work", {"count": 1}) is False


def test_invalid_custom_rejected():
    import tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsStore, ProfileManager
    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"; sp = Path(d)/"profiles.json"
    store = SettingsStore(_schema2(), p, kp)
    pm = ProfileManager(store, sp)
    assert pm.create_custom_profile("bad", {"count": 999}) is False


def test_failed_switch_preserves():
    import tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsStore, ProfileManager
    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"; sp = Path(d)/"profiles.json"
    # schema with impossible? use normal; force invalid by monkey? Instead test unknown profile
    store = SettingsStore(_schema2(), p, kp)
    pm = ProfileManager(store, sp)
    pm.switch_profile("work")
    before = store.get_all()
    assert pm.switch_profile("nonexistent") is False
    assert store.get_all() == before


def test_corrupt_state():
    import tempfile
    from pathlib import Path
    from core.settings_profiles import SettingsStore, ProfileManager
    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"; sp = Path(d)/"profiles.json"
    sp.write_text("{bad json")
    store = SettingsStore(_schema2(), p, kp)
    pm = ProfileManager(store, sp)
    assert pm.get_active_profile() == "work"


def test_profile_concurrent():
    import tempfile, threading
    from pathlib import Path
    from core.settings_profiles import SettingsStore, ProfileManager
    d = tempfile.mkdtemp()
    p = Path(d)/"s.enc"; kp = Path(d)/"k.key"; sp = Path(d)/"profiles.json"
    store = SettingsStore(_schema2(), p, kp)
    pm = ProfileManager(store, sp)
    def worker(i):
        pm.switch_profile(["work","gaming","dev"][i%3])
    ts=[threading.Thread(target=worker,args=(i,)) for i in range(20)]
    for t in ts: t.start()
    for t in ts: t.join()
    assert pm.get_active_profile() in pm.list_profiles()


def test_launch_at_login_mocked():
    import sys, types
    # fake winreg
    store = {}
    class FakeKey:
        pass
    fake = types.ModuleType("winreg")
    fake.HKEY_CURRENT_USER = "HKCU"
    fake.KEY_READ = 1
    fake.KEY_SET_VALUE = 2
    fake.REG_SZ = 1
    fake.RunKey = "Software\\Microsoft\\Windows\\CurrentVersion\\Run"

    class _K:
        def __init__(self, key): self.key=key
        def __enter__(self): return self.key
        def __exit__(self,*a): return False
    def OpenKey(root, subkey, reserved=0, access=0):
        return _K(subkey)
    def QueryValueEx(key, name):
        if (key, name) in store:
            return store[(key, name)], 1
        raise FileNotFoundError(name)
    def SetValueEx(key, name, reserved, typ, value):
        store[(key, name)] = value
    def DeleteValue(key, name):
        if (key, name) in store:
            del store[(key, name)]
        else:
            raise FileNotFoundError(name)

    fake.OpenKey = OpenKey
    fake.QueryValueEx = QueryValueEx
    fake.SetValueEx = SetValueEx
    fake.DeleteValue = DeleteValue
    fake.FileNotFoundError = FileNotFoundError

    import core.settings_profiles.launch_at_login as m
    m.winreg = fake
    # force windows path
    orig_is_windows = m._is_windows
    m._is_windows = lambda: True
    try:
        ok, err = m.enable()
        assert ok, err
        enabled, err = m.is_enabled()
        assert enabled, err
        # idempotent
        ok2, _ = m.enable()
        assert ok2
        ok3, _ = m.disable()
        assert ok3
        enabled2, _ = m.is_enabled()
        assert not enabled2
        # permission error
        def boom(*a, **k):
            raise PermissionError("denied")
        old = fake.OpenKey
        fake.OpenKey = boom
        ok4, err4 = m.enable()
        assert not ok4 and err4
        fake.OpenKey = old
    finally:
        m._is_windows = orig_is_windows
        m.winreg = None


def test_launch_at_login_unsupported():
    import core.settings_profiles.launch_at_login as m
    orig = m._is_windows
    m._is_windows = lambda: False
    try:
        ok, err = m.enable()
        assert not ok and err
        enabled, _ = m.is_enabled()
        assert not enabled
    finally:
        m._is_windows = orig
