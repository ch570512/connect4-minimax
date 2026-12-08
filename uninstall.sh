#!/bin/sh
# Remove the per-user installation of Connect 4 (no root required).

set -eu

DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$DATA_DIR/applications"

rm -f "$BIN_DIR/connect4"
rm -f "$APPS_DIR/connect4.desktop"
rm -f "$DATA_DIR/icons/hicolor/512x512/apps/connect4.png"

if command -v gtk4-update-icon-cache >/dev/null 2>&1; then
    gtk4-update-icon-cache -q -t -f "$DATA_DIR/icons/hicolor"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q "$APPS_DIR"
fi
