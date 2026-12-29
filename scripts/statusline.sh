#!/bin/sh
# Prints "feature · stage · CP · open Qs" for the forge feature bound to this Claude Code session.
HOME_DIR="${FORGE_HOME:-$HOME/.config/forge}"
exec python3 -I "$(dirname "$0")/statusline.py" "$HOME_DIR"
