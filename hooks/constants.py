# Constants for the forge hooks and scripts.
import re

HOOK_EVENT = "UserPromptSubmit"
SESSION_START_EVENT = "SessionStart"
DEFAULT_HOME = "~/.config/forge"
HOME_ENV = "FORGE_HOME"
# /forge or /forge:forge at the very start of the prompt (leading whitespace allowed).
FORGE_PREFIX = r"\A\s*/forge(?::forge)?"
# Command prefix followed by an argument.
FORGE_CMD = FORGE_PREFIX + r"\s+"
# Prompt is a forge command: the prefix as a whole word, with or without args.
FORGE_CMD_RE = re.compile(FORGE_PREFIX + r"(?=\s|\Z)", re.I)
# First arg exactly "pause".
PAUSE_RE = re.compile(FORGE_CMD + r"pause(?=\s|\Z)", re.I)
# First arg exactly "skip", then the stage token.
SKIP_RE = re.compile(FORGE_CMD + r"skip\s+([\w-]+)(?=\s|\Z)", re.I)
# Legacy auto-bind runs only for bare /forge or one of these first args.
AUTO_BIND_SUBCOMMANDS = ("status", "pause", "skip")
# resume auto-binds only with no feature name or the legacy feature's name.
RESUME_SUBCOMMAND = "resume"
# Command-line flags start with this.
FLAG_PREFIX = "--"
# Session ids allowed in file paths.
SESSION_ID_RE = re.compile(r"\A[A-Za-z0-9_-]{1,128}\Z")

# Files under FORGE_HOME.
CONFIG_FILE = "config.json"
LEGACY_ACTIVE_FILE = "active"
SESSIONS_DIR = "sessions"
STAGE10_LOCK_FILE = "stage10.lock"
STAGE10_FLOCK_FILE = ".stage10.flock"

# Files inside a feature folder.
STATE_FILE = "state.json"
STATE_LOCK_FILE = ".state.lock"
LEASE_FILE = ".forge-lease.json"
TRACKER_FILE = "tracker.html"
TMP_PREFIX = ".tmp-"
# Mode for newly created files, before the umask.
NEW_FILE_MODE = 0o666

# Session binding modes (second line of the session file).
MODE_DRIVE = "drive"
MODE_WATCH = "watch"

# A lease untouched this long can be taken by an explicit bind without asking; holder writes and heartbeats refresh it.
LEASE_TTL_SECONDS = 2 * 60 * 60
# A stage-10 lock untouched this long can be taken without asking.
STAGE10_TTL_SECONDS = 6 * 60 * 60
# Session binding files older than this are removed at session start.
SESSION_FILE_TTL_SECONDS = 30 * 24 * 60 * 60
# SessionStart source that means a new id replaced the old session.
CLEAR_SOURCE = "clear"

# state.py exit codes.
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BAD_STATE = 3
EXIT_LEASED = 4
EXIT_LOCKED = 5
# state.py option naming the calling session.
SESSION_FLAG = "--session"
# state.py bind flags.
TAKEOVER_FLAG = "--takeover"
WATCH_FLAG = "--watch"
# Paths relative to the plugin root / scripts dir.
STATE_TEMPLATE = ("skills", "forge", "templates", "state.json")
RENDER_SCRIPT = "render-tracker.py"
# Path tokens for state.py: name, or [key/index].
PATH_TOKEN_RE = re.compile(r"\[([^\]]*)\]|([^.\[\]]+)")
