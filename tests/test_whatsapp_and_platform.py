"""
tests/test_whatsapp_and_platform.py — Unit and integration tests for
WhatsApp (Cloud API + wa.me click-to-chat) and the cross-platform adapter layer.
"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

import requests

from core import integrations, platform_adapter
from plugins import whatsapp


class TestWhatsAppHelpers(unittest.TestCase):
    def test_normalize_phone_valid(self):
        self.assertEqual(whatsapp.normalize_phone("+91 76542-12171"), "917654212171")
        self.assertEqual(whatsapp.normalize_phone("001 (415) 555-2671"), "14155552671")

    def test_normalize_phone_invalid(self):
        for bad in ("", "123", "abc", "1" * 16):
            with self.assertRaises(ValueError):
                whatsapp.normalize_phone(bad)

    def test_build_click_to_chat_url(self):
        self.assertEqual(
            whatsapp.build_click_to_chat_url("+91 7654212171"),
            "https://wa.me/917654212171",
        )
        self.assertEqual(
            whatsapp.build_click_to_chat_url("+91 7654212171", "Hello JARVIS!"),
            "https://wa.me/917654212171?text=Hello%20JARVIS%21",
        )


class TestWhatsAppPlugin(unittest.TestCase):
    def test_open_whatsapp_desktop_and_web_fallback(self):
        mock_adapter = MagicMock()
        mock_adapter.open_app.return_value = (True, "Launched WhatsApp")
        with patch("core.platform_adapter.get_adapter", return_value=mock_adapter):
            res = whatsapp.run({"action": "open"})
        self.assertIn("Opened WhatsApp", res)

        mock_adapter.open_app.return_value = (False, "Not installed")
        mock_adapter.open_url.return_value = (True, "Opened in browser")
        with patch("core.platform_adapter.get_adapter", return_value=mock_adapter):
            res = whatsapp.run({"action": "open"})
        self.assertIn("WhatsApp Web", res)

    def test_open_chat_success_and_honest_reporting(self):
        mock_adapter = MagicMock()
        mock_adapter.open_url.return_value = (True, "Opened")
        with patch("core.platform_adapter.get_adapter", return_value=mock_adapter):
            res = whatsapp.run({"action": "open_chat", "phone": "+91 7654212171", "message": "Hi there"})
        mock_adapter.open_url.assert_called_once_with("https://wa.me/917654212171?text=Hi%20there")
        self.assertIn("not been sent automatically", res)

    def test_open_chat_invalid_phone(self):
        res = whatsapp.run({"action": "open_chat", "phone": "123", "message": "Hi"})
        self.assertIn("Invalid phone number", res)

    def test_send_not_configured_requires_cloud_api_and_open_chat_is_manual(self):
        mock_adapter = MagicMock()
        mock_adapter.open_url.return_value = (True, "Opened")

        with patch("core.integrations.get_status", return_value={
            "state": integrations.STATE_NOT_CONFIGURED, "has_token": False
        }):
            result = whatsapp.run({
                "action": "send", "phone": "+917654212171", "message": "Hi"
            })
            self.assertIn("Not Configured", result)

        with patch("core.platform_adapter.get_adapter", return_value=mock_adapter):
            result = whatsapp.run({
                "action": "open_chat", "phone": "+917654212171", "message": "Hi"
            })

        self.assertIn("Opened WhatsApp chat", result)
        self.assertIn("not been sent automatically", result)
    def test_send_confirmation_and_delivery_success(self):
        with (
            patch("core.integrations.get_status", return_value={"state": integrations.STATE_CONNECTED, "has_token": True}),
            patch("core.confirm.pending_title", return_value=""),
            patch("core.confirm.request", side_effect=lambda **kw: kw["run"]()),
            patch("core.integrations.whatsapp_send_message", return_value={"messages": [{"id": "wamid.123"}]}),
        ):
            res = whatsapp.run({"action": "send", "phone": "+917654212171", "message": "Hello"})
        self.assertIn("wamid.123", res)

    def test_cloud_api_timeout_and_connection_error(self):
        with (
            patch("memory.config_manager.get_plugin_config", return_value={"phone_number_id": "12345"}),
            patch("core.integrations._vault.load_secret", return_value={"access_token": "tok"}),
        ):
            with patch("requests.post", side_effect=requests.exceptions.Timeout("timed out")):
                with self.assertRaises(RuntimeError) as ctx:
                    integrations.whatsapp_send_message("+917654212171", "Hi")
                self.assertIn("timed out", str(ctx.exception))

            with patch("requests.post", side_effect=requests.exceptions.ConnectionError("offline")):
                with self.assertRaises(RuntimeError) as ctx:
                    integrations.whatsapp_send_message("+917654212171", "Hi")
                self.assertIn("No internet connectivity", str(ctx.exception))


class TestPlatformAdapters(unittest.TestCase):
    def test_factory_returns_expected_adapter(self):
        self.assertIsInstance(platform_adapter.get_adapter("Windows"), platform_adapter.WindowsAdapter)
        self.assertIsInstance(platform_adapter.get_adapter("Linux"), platform_adapter.LinuxAdapter)
        self.assertIsInstance(platform_adapter.get_adapter("Darwin"), platform_adapter.MacOSAdapter)

    def test_linux_adapter_open_url_and_metrics(self):
        adapter = platform_adapter.LinuxAdapter()
        with patch("shutil.which", return_value="/usr/bin/xdg-open"), patch("subprocess.Popen") as popen:
            popen.return_value.poll.return_value = None
            ok, _ = adapter.open_url("https://wa.me/917654212171")
            self.assertTrue(ok)
        metrics = adapter.get_system_metrics()
        self.assertEqual(metrics["os"], "Linux")
        self.assertIn("cpu_percent", metrics)
        self.assertIn("ram_percent", metrics)

    def test_macos_adapter_open_app_and_notify(self):
        adapter = platform_adapter.MacOSAdapter()
        with patch("subprocess.run") as run_mock:
            run_mock.return_value.returncode = 0
            ok_app, _ = adapter.open_app("WhatsApp")
            ok_not, _ = adapter.notify("JARVIS", "Ready")
        self.assertTrue(ok_app)
        self.assertTrue(ok_not)

    def test_windows_adapter_open_app(self):
        adapter = platform_adapter.WindowsAdapter()
        with patch("subprocess.Popen") as popen:
            ok, _ = adapter.open_app("WhatsApp")
        self.assertTrue(ok)
        popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
