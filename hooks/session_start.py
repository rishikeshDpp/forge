# SessionStart: after /clear, tell the model how to re-attach; prune old session bindings.
import json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from constants import CLEAR_SOURCE, DEFAULT_HOME, SESSION_FILE_TTL_SECONDS, SESSION_ID_RE, SESSION_START_EVENT, SESSIONS_DIR

CLEAR_NOTE = "forge: /clear started a new session; run /forge resume <name> to re-attach (it will offer takeover from the cleared session)"


def prune(home):
    # Remove session binding files untouched for longer than the TTL.
    d = os.path.join(home, SESSIONS_DIR)
    cutoff = time.time() - SESSION_FILE_TTL_SECONDS
    try:
        names = os.listdir(d)
    except OSError:
        return
    for n in names:
        p = os.path.join(d, n)
        try:
            if SESSION_ID_RE.match(n) and os.path.isfile(p) and os.path.getmtime(p) < cutoff:
                os.unlink(p)
        except OSError:
            pass


def main(home, stdin):
    try:
        data = json.load(stdin)
        source = data.get("source") if isinstance(data, dict) else None
    except Exception:
        source = None
    prune(home)
    if source == CLEAR_SOURCE:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": SESSION_START_EVENT, "additionalContext": CLEAR_NOTE}}))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(DEFAULT_HOME), sys.stdin)
