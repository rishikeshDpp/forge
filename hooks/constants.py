# Constants for the forge UserPromptSubmit hook.
import re

HOOK_EVENT = "UserPromptSubmit"
DEFAULT_HOME = "~/.config/forge"
# Command prefix: /forge or /forge:forge at the very start of the prompt (leading whitespace allowed).
FORGE_CMD = r"\A\s*/forge(?::forge)?\s+"
# First arg exactly "pause".
PAUSE_RE = re.compile(FORGE_CMD + r"pause(?=\s|\Z)", re.I)
# First arg exactly "skip", then the stage token.
SKIP_RE = re.compile(FORGE_CMD + r"skip\s+([\w-]+)(?=\s|\Z)", re.I)
