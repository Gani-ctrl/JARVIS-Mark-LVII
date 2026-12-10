# JARVIS integrations added in this update

This update adds working integration modules, but each third-party service still
requires its own account and credentials. No API keys are bundled.

## Telegram Remote

1. Create a Telegram bot using `@BotFather` and copy its bot token.
2. In JARVIS → Plugin Settings → Telegram Remote, enter the token and a one-time
   pairing code (use a long random value, not a simple PIN).
3. Start the Telegram bridge. From the Telegram account to approve, send
   `/pair YOUR_CODE` to the bot. The first approved chat is saved in
   `allowed_chat_ids`; the one-time code is cleared.
4. Only approved chat IDs can send assistant messages. The bridge does not expose
   shell, file, screenshot, or arbitrary desktop-control commands.

The bridge uses Telegram long polling. Do not run another poller with the same
bot token at the same time. The cloud runtime starts/stops it using the expected
`run`, `_cfg`, `_state`, `_enqueue`, `_put`, `_keyboard`, and `_turn_active` API.

## Spotify Connect

1. Create an app in the Spotify Developer Dashboard.
2. Authorize the Spotify user with scopes `user-read-playback-state`,
   `user-modify-playback-state`, and `user-read-currently-playing`.
3. Save the Client ID, Client Secret, and OAuth refresh token in Plugin Settings
   → Spotify Connect.
4. Open Spotify on a Connect-capable device. Use `status`, `play`, `pause`,
   `next`, `previous`, or `volume`.

A Premium account may be required for some playback-control endpoints. Spotify
must have an active Connect device for playback commands. A 204 response means
there is no active playback session; it is not treated as success.

## Home Assistant

1. In Home Assistant, create a long-lived access token from your profile.
2. Save the base URL and token in Plugin Settings → Home Assistant.
3. Keep TLS verification enabled for HTTPS. Disable it only for a trusted local
   self-signed endpoint.
4. Use exact entity IDs such as `light.living_room`. Supported domains are
   `light`, `switch`, `fan`, `cover`, `climate`, `scene`, `script`,
   `media_player`, and `input_boolean`.

Only the explicit service names `turn_on`, `turn_off`, and `toggle` are exposed;
`activate` is restricted to scenes and scripts. The plugin reports that the API
accepted a service request and does not claim the physical device completed it.

## YouTube exact seek

Exact timestamp seeking is now implemented for video currently playing inside
the JARVIS HUD (`player._video_player`). Browser YouTube keyboard shortcuts do
not support arbitrary-second seeking, so the plugin explicitly reports that it
cannot perform exact browser seeking rather than claiming success.

## Signed updater

`core.updater.download_verified_manifest()` downloads a JSON `ReleaseManifest`
only after verifying its Ed25519 signature against a pinned public key, then
checks the artifact size and SHA-256. It intentionally does **not** execute an
installer automatically. The release publisher must supply a signed manifest
and the public key must be pinned through a trusted distribution channel.

The older GitHub-release updater entry point remains for backwards compatibility;
use the signed-manifest function for verified releases. Automatic platform
installation and rollback orchestration are still separate work.

## Tests

Run the focused integration tests from the project root:

```bash
python -m unittest tests.test_new_integrations tests.test_updater -v
```

Then run the existing WhatsApp/platform tests:

```bash
python -m unittest discover -s tests -p "test_whatsapp_and_platform.py" -v
```
