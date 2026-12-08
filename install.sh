#!/bin/sh
# Install Connect 4 for the current user only (no root required).

set -eu

SRC_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$DATA_DIR/applications"
ICON_DIR="$DATA_DIR/icons/hicolor/512x512/apps"

mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICON_DIR"

cp "$SRC_DIR/connect4.py" "$BIN_DIR/connect4"
chmod 755 "$BIN_DIR/connect4"
cp "$SRC_DIR/connect4.png" "$ICON_DIR/"

# Point Exec at the absolute path: sessions started from the app menu often do
# not have ~/.local/bin on PATH.
sed "s|^Exec=connect4$|Exec=$BIN_DIR/connect4|" \
    "$SRC_DIR/connect4.desktop" > "$APPS_DIR/connect4.desktop"
chmod 644 "$APPS_DIR/connect4.desktop"

if command -v desktop-file-validate >/dev/null 2>&1; then
    desktop-file-validate "$APPS_DIR/connect4.desktop" ||
        echo "Warning: $APPS_DIR/connect4.desktop failed validation." >&2
fi

if command -v gtk4-update-icon-cache >/dev/null 2>&1; then
    gtk4-update-icon-cache -q -t -f "$DATA_DIR/icons/hicolor"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q "$APPS_DIR"
fi

case ":${PATH:-}:" in
    *":$BIN_DIR:"*) ;;
    *)
        echo "Note: $BIN_DIR is not on your PATH; add it to run 'connect4' directly." >&2
        echo "      You can also start the game from your application menu." >&2
        ;;
esac
