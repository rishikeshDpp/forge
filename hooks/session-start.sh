#!/bin/sh
# SessionStart: after /clear, tell the model how to re-attach; prune old session bindings.
HOME_DIR="${FORGE_HOME:-$HOME/.config/forge}"
exec python3 -I "$(dirname "$0")/session_start.py" "$HOME_DIR"
