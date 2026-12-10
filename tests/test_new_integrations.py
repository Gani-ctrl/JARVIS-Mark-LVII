import unittest
from unittest.mock import patch, Mock

from plugins._telegram_ops import parse_chat_ids, safe_text
from plugins import telegram_remote
from actions.youtube_control import parse_timestamp, youtube_control
from core.plugin_loader import _validate
from plugins import spotify_control, home_assistant


class TestTelegramHelpers(unittest.TestCase):
    def test_parse_chat_ids(self):
        self.assertEqual(parse_chat_ids('123, -456 123'), [123, -456])

    def test_safe_text_removes_null_and_limits(self):
        self.assertEqual(safe_text(' hi\x00there ', 5), 'hithe')

    def test_unapproved_chat_ignored_without_pairing(self):
        with patch.object(telegram_remote, '_cfg', return_value={'allowed_chat_ids': '123'}), patch.object(telegram_remote, '_api') as api:
            telegram_remote._handle_update({'message': {'chat': {'id': 999}, 'text': 'hello'}}, None)
            api.assert_not_called()


class TestPluginDiscovery(unittest.TestCase):
    def test_new_plugins_match_loader_contract(self):
        for module in (telegram_remote, spotify_control, home_assistant):
            record = _validate(module, module.__file__)
            self.assertTrue(record.valid, record.error)

    def test_spotify_missing_credentials_is_reported(self):
        with patch.object(spotify_control, "get_plugin_config", return_value={}):
            result = spotify_control.run({"action": "status"})
        self.assertIn("Configure Spotify", result)

    def test_home_assistant_missing_credentials_is_reported(self):
        with patch.object(home_assistant, "get_plugin_config", return_value={}):
            result = home_assistant.run({"action": "status"})
        self.assertIn("Configure Home Assistant", result)


class TestYoutubeExactSeek(unittest.TestCase):
    def test_timestamp_parse(self):
        self.assertEqual(parse_timestamp('1:02:03'), 3723)

    def test_seek_applies_to_hud_player(self):
        media = Mock()
        sound = Mock()
        player = Mock(_video_player=media, _video_sound=sound)
        result = youtube_control('seek', '1:02', player)
        self.assertTrue(result['ok'])
        media.setPosition.assert_called_once_with(62000)
        sound.setPosition.assert_called_once_with(62000)

    def test_seek_does_not_claim_browser_success(self):
        result = youtube_control('seek', '1:02', object())
        self.assertFalse(result['ok'])
        self.assertIn('JARVIS HUD player', result['error'])


if __name__ == '__main__':
    unittest.main()
