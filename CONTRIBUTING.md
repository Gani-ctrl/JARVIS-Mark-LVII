# Contributing to Mark-LVII-Jarvis

Thank you for your interest in contributing to **Mark-LVII-Jarvis**!

## Development Setup

1. Fork and clone the repository:
   ```bash
   git clone https://github.com/mohitraj8503/Mark-LVII-Jarvis.git
   cd Mark-LVII-Jarvis
   ```
2. Create a virtual environment and install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Run the provider test suite before making changes:
   ```bash
   .venv/bin/python providers/_tests.py
   ```

## Coding Guidelines

- **Threading**: Tools in `actions/` and `plugins/` run on worker threads and must **never** create or mutate PyQt6 widgets directly. Use thread-safe methods on `player` (`player.write_log`, `player.show_content`, `player.show_quiz`, `player.show_review`, `player.show_video`).
- **Plugins**: Place new plugins in `plugins/<name>.py` (no leading underscore) with a `PLUGIN` dict and `def run(parameters: dict, player=None, session_memory=None) -> str`.
- **Secrets**: Never commit `config/api_keys.json`, OAuth tokens, or `.env` files.
- **License**: All contributions are subject to the repository's **CC BY-NC 4.0** license (non-commercial).

## Pull Requests

1. Create a feature branch from `main`.
2. Keep commits focused and descriptive.
3. Run `.venv/bin/python providers/_tests.py` and `python -m py_compile` on modified files.
4. Fill out the Pull Request template completely.
