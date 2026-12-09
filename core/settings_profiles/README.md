# Settings and Profiles Module

Encrypted settings store with schema validation, hot reload, profiles, and launch-at-login helpers.

## Features
- Encrypted at-rest storage (Fernet)
- Schema validation with types, defaults, allowed values, min/max, required, unknown rejection
- Thread-safe store API
- Hot reload with debounce and last-known-good retention
- Built-in profiles: work, gaming, dev
- Custom profiles
- Launch at login (Windows registry, current user)

## Dependencies
- cryptography (already in requirements.txt)
- stdlib only otherwise

## Public API
SettingsStore, SettingsSchema, Field, SettingsReloader, ProfileManager, BUILTIN_PROFILES, launch_at_login functions.

## Usage
See demo.py.

## Encryption
Fernet key stored at config/secrets/.settings.key (mode 0600). Atomic file writes.

## Schema validation
Validate before save/load/update.

## Hot reload
Polls file mtime/size, debounces, validates, retains last good on failure, notifies listeners.

## Profiles
- work: balanced
- gaming: performance (max count)
- dev: developer mode (mode b)
Custom profiles validated.

## Launch at login
Windows HKCU Run key. Standalone API; integration with settings store not forced due protected files.

## Security
No hardcoded keys, no plaintext secrets, no secrets in logs.

## Known limitations
- Polling-based reload
- Windows-only launch at login
- Profile settings limited to schema fields

## Tests
python3 -c "import tests.test_settings_profiles as t; [getattr(t,n)() for n in dir(t) if n.startswith('test_')]; print('ALL PASS')"
