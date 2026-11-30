#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR="$HOME/.local/share/applications"
ICON_BASE="$HOME/.local/share/icons/hicolor"

mkdir -p "$APP_DIR"
for sz in 16 32 48 64 128 256 512; do
    mkdir -p "$ICON_BASE/${sz}x${sz}/apps"
    if [[ -f "$ROOT/assets/icons/jarvis_${sz}.png" ]]; then
        cp -f "$ROOT/assets/icons/jarvis_${sz}.png" "$ICON_BASE/${sz}x${sz}/apps/jarvis.png"
    fi
done

sed "s|^Exec=.*|Exec=$ROOT/jarvis.sh|" "$ROOT/packaging/jarvis.desktop" > "$APP_DIR/jarvis.desktop"
chmod +x "$ROOT/jarvis.sh" "$APP_DIR/jarvis.desktop"

command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APP_DIR" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f -t "$ICON_BASE" || true
echo "Installed Jarvis desktop entry to $APP_DIR/jarvis.desktop"
