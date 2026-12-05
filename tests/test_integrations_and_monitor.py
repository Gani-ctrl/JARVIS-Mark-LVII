"""Comprehensive offline/integration tests for core.integrations, plugins, RAG, and system_monitor."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from actions import rag, system_monitor
from core import confirm, integrations
from memory import config_manager
from plugins import calendar as cal_plugin
from plugins import gmail as gmail_plugin
from plugins import whatsapp as wa_plugin


class _TempWorkspaceMixin:
    def _setup_tmp_workspace(self) -> Path:
        self._tmp_dir = tempfile.TemporaryDirectory()
        root = Path(self._tmp_dir.name)
        (root / "config").mkdir(parents=True, exist_ok=True)
        self._patches = [
            patch.object(config_manager, "BASE_DIR", root),
            patch.object(config_manager, "CONFIG_DIR", root / "config"),
            patch.object(config_manager, "CONFIG_FILE", root / "config" / "api_keys.json"),
            patch.object(config_manager, "get_base_dir", return_value=root),
        ]
        for p in self._patches:
            p.start()
        integrations._RUNTIME_STATE.clear()
        integrations._RUNTIME_VERIFIED.clear()
        return root

    def _teardown_tmp_workspace(self) -> None:
        integrations._RUNTIME_STATE.clear()
        integrations._RUNTIME_VERIFIED.clear()
        for p in reversed(getattr(self, "_patches", [])):
            p.stop()
        if hasattr(self, "_tmp_dir"):
            self._tmp_dir.cleanup()


class TestIntegrationsBackend(unittest.TestCase, _TempWorkspaceMixin):
    def setUp(self) -> None:
        self.root = self._setup_tmp_workspace()

    def tearDown(self) -> None:
        self._teardown_tmp_workspace()

    def test_plugin_enabled_never_fakes_connected_status(self):
        # Even with all plugins enabled in api_keys.json, integrations must NOT show Connected.
        for pname in ("google_drive", "gmail_send_email", "calendar_create_event", "whatsapp_send_message"):
            config_manager.save_plugin_enabled(pname, True)

        for iid in ("google_drive", "gmail", "calendar", "whatsapp"):
            st = integrations.get_status(iid)
            self.assertFalse(st["connected"], f"{iid} falsely reported connected")
            self.assertEqual(st["state"], integrations.STATE_NOT_CONFIGURED)

    def test_oauth_client_present_without_token_is_disconnected(self):
        client_json = self.root / "config" / "credentials_google.json"
        client_json.write_text(json.dumps({"installed": {"client_id": "cid", "client_secret": "csec"}}), encoding="utf-8")

        for iid in ("google_drive", "gmail", "calendar"):
            st = integrations.get_status(iid)
            self.assertEqual(st["state"], integrations.STATE_DISCONNECTED)
            self.assertFalse(st["connected"])
        self.assertEqual(integrations.get_status("whatsapp")["state"], integrations.STATE_NOT_CONFIGURED)

    def test_mock_blocked_in_production_environment(self):
        with patch.dict(os.environ, {"JARVIS_ENV": "production", "JARVIS_ALLOW_MOCK_INTEGRATIONS": "1"}, clear=False):
            with self.assertRaises(RuntimeError):
                integrations.register_test_mock("gmail", lambda _op: {})

    def test_vault_encrypts_secrets_and_never_leaks_to_public_state(self):
        integrations._vault.save_secret("gmail", {"token": "super-secret-oauth-token", "refresh_token": "r-tok"})
        self.assertTrue(integrations._vault.has_secret("gmail"))
        loaded = integrations._vault.load_secret("gmail")
        self.assertEqual(loaded["token"], "super-secret-oauth-token")

        st = integrations.get_status("gmail")
        dumped = json.dumps(st)
        self.assertNotIn("super-secret-oauth-token", dumped)
        self.assertNotIn("r-tok", dumped)

        state_file = integrations._state_file()
        if state_file.exists():
            raw_state = state_file.read_text(encoding="utf-8")
            self.assertNotIn("super-secret-oauth-token", raw_state)

    def test_restart_does_not_claim_connected_before_live_verification(self):
        (self.root / "config" / "credentials_google.json").write_text(
            json.dumps({"installed": {"client_id": "cid", "client_secret": "csec"}}), encoding="utf-8"
        )
        integrations._vault.save_secret("gmail", {
            "token": "valid-tok",
            "refresh_token": "ref-tok",
            "client_id": "cid",
            "client_secret": "csec",
            "token_uri": "https://oauth2.googleapis.com/token",
        })
        integrations._update_persisted(
            "gmail", state=integrations.STATE_CONNECTED, verified=True, account="user@example.com", detail="Verified"
        )
        # Simulate fresh app restart
        integrations._RUNTIME_STATE.clear()
        integrations._RUNTIME_VERIFIED.clear()

        cold = integrations.get_status("gmail")
        self.assertFalse(cold["connected"])
        self.assertEqual(cold["state"], integrations.STATE_DISCONNECTED)

        # Now real API verification runs and succeeds
        fake_resp = SimpleNamespace(
            status_code=200,
            json=lambda: {"emailAddress": "user@example.com", "messagesTotal": 42},
            text="",
        )
        with (
            patch("google.oauth2.credentials.Credentials.from_authorized_user_info", return_value=SimpleNamespace(
                expired=False, valid=True, token="valid-tok", refresh_token="ref-tok", scopes=["s1"], to_json=lambda: "{}"
            )),
            patch("requests.get", return_value=fake_resp),
        ):
            verified = integrations.test_connection("gmail")
        self.assertTrue(verified["connected"])
        self.assertEqual(verified["state"], integrations.STATE_CONNECTED)
        self.assertEqual(verified["account"], "user@example.com")

    def test_test_connection_error_401_and_403_and_disconnect_reconnect(self):
        (self.root / "config" / "credentials_google.json").write_text(
            json.dumps({"installed": {"client_id": "cid", "client_secret": "csec"}}), encoding="utf-8"
        )
        integrations._vault.save_secret("calendar", {"token": "t", "refresh_token": "r"})

        fake_creds = SimpleNamespace(
            expired=False, valid=True, token="t", refresh_token="r", scopes=["cal"], to_json=lambda: '{"token":"t"}'
        )
        with patch("google.oauth2.credentials.Credentials.from_authorized_user_info", return_value=fake_creds):
            with patch("requests.get", return_value=SimpleNamespace(status_code=401, text="invalid auth")):
                st401 = integrations.test_connection("calendar")
            self.assertEqual(st401["state"], integrations.STATE_AUTH_EXPIRED)
            self.assertFalse(st401["connected"])

            with patch("requests.get", return_value=SimpleNamespace(status_code=403, text="insufficient permission")):
                st403 = integrations.test_connection("calendar")
            self.assertEqual(st403["state"], integrations.STATE_PERMISSION_REQUIRED)
            self.assertFalse(st403["connected"])

            with patch("requests.get", side_effect=OSError("DNS failure")):
                st_net = integrations.test_connection("calendar")
            self.assertEqual(st_net["state"], integrations.STATE_CONNECTION_ERROR)
            self.assertFalse(st_net["connected"])

        with patch("requests.post") as post_mock:
            disc = integrations.disconnect("calendar")
        self.assertTrue(post_mock.called)
        self.assertEqual(disc["state"], integrations.STATE_DISCONNECTED)
        self.assertFalse(disc["has_token"])

    def test_google_oauth_connect_uses_pkce_state_and_verifies_live(self):
        (self.root / "config" / "credentials_google.json").write_text(
            json.dumps({"installed": {"client_id": "cid", "client_secret": "csec"}}), encoding="utf-8"
        )
        captured_kwargs = {}
        fake_creds = SimpleNamespace(
            expired=False, valid=True, token="new-access", refresh_token="new-refresh",
            scopes=integrations.INTEGRATIONS_META["google_drive"]["scopes"],
            to_json=lambda: json.dumps({"token": "new-access", "refresh_token": "new-refresh"}),
        )

        class _FakeFlow:
            def run_local_server(self, **kw):
                captured_kwargs.update(kw)
                return fake_creds

        with (
            patch("google_auth_oauthlib.flow.InstalledAppFlow.from_client_config", return_value=_FakeFlow()) as fc_mock,
            patch("google.oauth2.credentials.Credentials.from_authorized_user_info", return_value=fake_creds),
            patch("requests.get", return_value=SimpleNamespace(
                status_code=200,
                json=lambda: {"user": {"emailAddress": "mohit@example.com"}},
                text="",
            )),
        ):
            res = integrations.connect_google("google_drive")

        self.assertTrue(fc_mock.call_args.kwargs.get("autogenerate_code_verifier"))
        self.assertIn("state", captured_kwargs)
        self.assertGreater(len(captured_kwargs["state"]), 16)
        self.assertTrue(res["connected"])
        self.assertEqual(res["account"], "mohit@example.com")

    def test_whatsapp_cloud_api_config_test_and_webhook(self):
        st = integrations.whatsapp_configure(
            app_id="app123",
            phone_number_id="pn999",
            access_token="wa-secret-token",
            verify_token="my-verify",
            app_secret="my-hmac-secret",
        )
        # Saving credentials alone must NOT mark Connected until verified!
        self.assertEqual(st["state"], integrations.STATE_DISCONNECTED)
        self.assertFalse(st["connected"])

        ok_challenge, chal = integrations.whatsapp_verify_webhook("subscribe", "my-verify", "12345")
        self.assertTrue(ok_challenge)
        self.assertEqual(chal, "12345")

        bad_challenge, _ = integrations.whatsapp_verify_webhook("subscribe", "wrong", "12345")
        self.assertFalse(bad_challenge)

        with patch("requests.get", return_value=SimpleNamespace(
            status_code=200,
            json=lambda: {"display_phone_number": "+91 76542 12171", "verified_name": "JARVIS Desk", "quality_rating": "GREEN"},
            text="",
        )):
            res = integrations.test_connection("whatsapp")
        self.assertTrue(res["connected"])
        self.assertEqual(res["state"], integrations.STATE_CONNECTED)
        self.assertIn("JARVIS Desk", res["account"])

    def test_plugins_require_confirmation_for_mutating_actions_and_never_fake(self):
        # WhatsApp unconfigured returns honest failure
        wa_out = wa_plugin.run({"action": "send", "phone": "+917654212171", "message": "Hi"})
        self.assertIn("Not Configured", wa_out)

        # Gmail list_unread & Calendar list_upcoming return real failure if not connected
        self.assertIn("Not Configured", gmail_plugin.run({"action": "list_unread"}))
        self.assertIn("Not Configured", cal_plugin.run({"action": "list_upcoming"}))

        # With credentials, send/create parks behind confirm.request
        (self.root / "config" / "credentials_google.json").write_text(
            json.dumps({"installed": {"client_id": "cid", "client_secret": "csec"}}), encoding="utf-8"
        )
        integrations._vault.save_secret("gmail", {"token": "t", "refresh_token": "r"})
        with patch.object(confirm, "request", return_value="[PENDING_CONFIRM]") as req_mock:
            out = gmail_plugin.run({"action": "send", "to": "a@b.com", "subject": "Hi", "body": "Test"})
        self.assertEqual(out, "[PENDING_CONFIRM]")
        self.assertTrue(req_mock.called)


class TestRagAndSystemMonitor(unittest.TestCase):
    def test_rag_reindexes_existing_folder_and_reads_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "one.txt").write_text("alpha syllabus notes", encoding="utf-8")
            idx = rag.RagIndex()
            idx._load_stored = lambda: None
            idx._save_stored = lambda: None
            idx.add_folder(str(folder))
            self.assertEqual(len(idx.search("alpha")), 1)

            # New file added after sync must be discovered on second add_folder call!
            (folder / "two.txt").write_text("quantum mechanics notes", encoding="utf-8")
            msg = idx.add_folder(str(folder))
            self.assertIn("Re-indexed", msg)
            hits = idx.search("quantum")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["name"], "two.txt")

    def test_system_monitor_requires_sustained_ram_streak_and_never_guesses(self):
        mon = system_monitor.SystemMonitor(thresholds={"ram": 90.0, "cpu": 95.0, "temp": 95.0, "gpu": 98.0})
        high_mem = SimpleNamespace(percent=92.4, used=14.8 * 1024 ** 3, total=16.0 * 1024 ** 3, available=1.2 * 1024 ** 3)
        normal_mem = SimpleNamespace(percent=50.0, used=8.0 * 1024 ** 3, total=16.0 * 1024 ** 3, available=8.0 * 1024 ** 3)

        with (
            patch("psutil.cpu_percent", return_value=20.0),
            patch("psutil.virtual_memory", side_effect=[high_mem, normal_mem, high_mem, high_mem, high_mem]),
            patch.object(system_monitor, "_get_cpu_temp", return_value=-1.0),
            patch.object(system_monitor, "_get_gpu_usage", return_value=-1.0),
            patch.object(system_monitor, "get_top_memory_processes", return_value=[{"name": "chrome.exe", "memory_mb": 2100.0}]),
        ):
            self.assertIsNone(mon.check())  # spike 1
            self.assertIsNone(mon.check())  # recovered
            self.assertIsNone(mon.check())  # streak 1
            self.assertIsNone(mon.check())  # streak 2
            alert = mon.check()            # streak 3 -> verified alert!
            self.assertIsNotNone(alert)
            self.assertIn("92.4%", alert)
            self.assertIn("chrome.exe", alert)
            self.assertIn("NEVER close any program without explicit user permission", alert)

        snap = system_monitor.get_system_status()
        self.assertIn("ram_percent", snap)
        self.assertIn("cpu_percent", snap)
        self.assertIsInstance(snap["top_memory_processes"], list)


class TestHueWheelAndAccentPersistence(unittest.TestCase, _TempWorkspaceMixin):
    def setUp(self) -> None:
        self.root = self._setup_tmp_workspace()

    def tearDown(self) -> None:
        self._teardown_tmp_workspace()

    def test_hue_wheel_dialog_sync_apply_cancel_reset_and_restart(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtCore import QPointF, Qt
        from PyQt6.QtWidgets import QApplication
        from gui.color_picker import DEFAULT_HOLOGRAM_HEX, HologramColorDialog
        import ui as jarvis_ui

        app = QApplication.instance() or QApplication([])
        win = jarvis_ui.MainWindow("core/face_model.obj")
        win.resize(1280, 760)
        win.show()
        app.processEvents()

        # Navigate to Appearance Settings
        win._on_rail_nav("appearance")
        app.processEvents()

        # Click preset swatches and combo without crashing
        win._apply_accent_live("#22c55e")
        self.assertEqual(jarvis_ui.C.HOLO, "#22c55e")
        self.assertEqual(config_manager.get_ui_color(), "#22c55e")

        # Open HologramColorDialog cleanly: test Hue drag, S/V sliders, HEX edit, Cancel revert
        dlg = HologramColorDialog(
            initial_hex="#22c55e",
            on_preview=win._preview_ui_color,
            parent=win,
        )
        dlg.show()
        app.processEvents()

        # Adjust hue ring, saturation/brightness sliders, and HEX input
        dlg._on_ring_hue(0.05)
        dlg._sat_sl.setValue(80)
        dlg._val_sl.setValue(90)
        dlg._on_hex_edited("#ff5522")
        self.assertEqual(dlg.selected_hex(), "#ff5522")
        self.assertEqual(dlg._rgb_spins[0].value(), 255)
        self.assertEqual(dlg._rgb_spins[1].value(), 85)
        self.assertEqual(dlg._rgb_spins[2].value(), 34)
        self.assertEqual(jarvis_ui.C.HOLO, "#ff5522")

        # Cancel must revert preview back to #22c55e without persisting #ff5522
        dlg.reject()
        app.processEvents()
        self.assertEqual(jarvis_ui.C.HOLO, "#22c55e")
        self.assertEqual(config_manager.get_ui_color(), "#22c55e")

        # Open again, test Reset to Default & Apply
        dlg2 = HologramColorDialog(
            initial_hex="#22c55e",
            on_preview=win._preview_ui_color,
            parent=win,
        )
        dlg2.color_applied.connect(win._apply_accent_live)
        dlg2._on_hex_edited("#a855f7")
        self.assertEqual(dlg2.selected_hex(), "#a855f7")
        dlg2._reset_default()
        self.assertEqual(dlg2.selected_hex(), DEFAULT_HOLOGRAM_HEX)
        dlg2._on_hex_edited("#38bdf8")
        dlg2._apply()
        app.processEvents()

        self.assertEqual(jarvis_ui.C.HOLO, "#38bdf8")
        self.assertEqual(config_manager.get_ui_color(), "#38bdf8")

        # Navigate across screens after changing color
        for screen in ("integrations", "monitor", "capabilities", "dashboard"):
            win._on_rail_nav(screen)
            app.processEvents()
        win.hide()

        # Simulate restart: new MainWindow picks up persisted ui_color
        jarvis_ui.apply_ui_accent("#7770ea")
        win2 = jarvis_ui.MainWindow("core/face_model.obj")
        self.assertEqual(jarvis_ui.C.HOLO, "#38bdf8")
        win2.hide()


if __name__ == "__main__":
    unittest.main()
