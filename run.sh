#!/usr/bin/env bash
# One-click launcher for MARK LIV — sets the env vars needed to avoid the
# Qt GTK-theme/GSettings crash on minimal Linux desktops.
cd "$(dirname "$0")"
export QT_QPA_PLATFORM=xcb
export QT_STYLE_OVERRIDE=Fusion
export LD_LIBRARY_PATH="$(dirname "$0")/.venv/lib/portaudio:${LD_LIBRARY_PATH:-}"
unset XDG_CURRENT_DESKTOP
exec .venv/bin/python main.py "$@"
