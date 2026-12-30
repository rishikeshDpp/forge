# Status line body: reads session_id from stdin, resolves its feature read-only, prints one line.
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks"))
from constants import DEFAULT_HOME, MODE_WATCH
from forge_lib import lease_holder, read_binding, read_legacy_active, read_state, state_exists, valid_session


def main(home, stdin):
    try:
        data = json.load(stdin)
        sid = data.get("session_id") if isinstance(data, dict) else None
    except Exception:
        sid = None
    d, mode = read_binding(home, sid) if valid_session(sid) else (None, None)
    bound = bool(d)
    if not bound:
        d = read_legacy_active(home)
    if not state_exists(d):
        return
    try:
        s = read_state(d)
    except Exception:
        return
    cur = s.get("current") if isinstance(s.get("current"), dict) else {}
    qs = s.get("questions") if isinstance(s.get("questions"), list) else []
    openq = sum(1 for q in qs if not isinstance(q, dict) or q.get("status") != "answered")
    p = " · PAUSED" if s.get("pause") else ""
    holder = lease_holder(d)
    ro = " · read-only" if (holder and holder != sid) or mode == MODE_WATCH else ""
    unb = " · unbound" if not bound and valid_session(sid) else ""
    print("%s · %s · CP %s · %d open Qs%s%s%s" % (s.get("feature", "?"), cur.get("stage") or "-", cur.get("checkpoint") or "-", openq, p, ro, unb))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(DEFAULT_HOME), sys.stdin)
