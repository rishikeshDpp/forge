#!/bin/sh
# UserPromptSubmit: inject per-session forge context; pause / flag skip for the feature this session drives.
HOME_DIR="${FORGE_HOME:-$HOME/.config/forge}"
exec python3 -I "$(dirname "$0")/prompt_control.py" "$HOME_DIR"
