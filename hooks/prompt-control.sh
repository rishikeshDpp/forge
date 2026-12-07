#!/bin/sh
# UserPromptSubmit: inject forge context; set pause flag / flag skip requests for the active forge run.
HOME_DIR="${FORGE_HOME:-$HOME/.config/forge}"
exec python3 -I "$(dirname "$0")/prompt_control.py" "$HOME_DIR"
