# UserPromptSubmit: inject forge context for this session's feature; apply pause / flag skip when this session drives it.
import datetime, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from constants import CONFIG_FILE, DEFAULT_HOME, FORGE_CMD_RE, HOOK_EVENT, MODE_DRIVE, MODE_WATCH, PAUSE_RE, SKIP_RE, STATE_FILE
from forge_lib import (StateError, bind, lease_holder, read_binding, read_lease, read_legacy_active, read_state,
                       state_exists, take_lease, touch_binding, update_state, valid_session)


def is_forge_cmd(prompt):
    return bool(FORGE_CMD_RE.match(prompt or ""))


def is_pause(prompt):
    return bool(PAUSE_RE.match(prompt or ""))


def skip_token(prompt):
    m = SKIP_RE.match(prompt or "")
    return m.group(1).lower() if m else None


def out(lines):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": HOOK_EVENT, "additionalContext": "\n".join(lines)}}))
    sys.exit(0)


def when(lease):
    try:
        return datetime.datetime.fromtimestamp(int(lease.get("at", 0))).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError, AttributeError):
        return "?"


def parse_stdin(stdin):
    try:
        data = json.load(stdin)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def unbound_note(legacy):
    # Read-only display of the legacy feature for a session that is not bound to it.
    name = os.path.basename(legacy.rstrip("/"))
    try:
        cur = read_state(legacy).get("current")
        stage = (cur.get("stage") if isinstance(cur, dict) else "") or "-"
    except StateError:
        stage = "?"
    return "forge: unbound: last active feature %s (stage %s) is not bound to this session; run /forge resume %s to drive it" % (name, stage, name)


def resolve(home, sid, notes, cmd):
    # Returns (folder, mode, unbound note) for this session; auto-binds the free legacy pointer only on a /forge command.
    if not valid_session(sid):
        return read_legacy_active(home), None, None
    folder, mode = read_binding(home, sid)
    if folder:
        touch_binding(home, sid)
        return folder, mode, None
    legacy = read_legacy_active(home)
    if not state_exists(legacy):
        return None, None, None
    if not cmd:
        return None, None, unbound_note(legacy)
    holder = lease_holder(legacy)
    ok = holder in (None, sid) and bind(home, sid, legacy)[0]
    if ok:
        notes.append("forge: bound this session to %s (last active feature)." % legacy)
        return legacy, MODE_DRIVE, None
    notes.append("forge: last active feature %s is driven by session %s; not bound here." % (legacy, holder or lease_holder(legacy)))
    return None, None, None


def role_for(folder, sid, mode):
    # Returns (driver, holder lease); refreshes the lease when this session drives.
    if mode == MODE_DRIVE:
        ok, lease = take_lease(folder, sid)
        return ok, lease
    lease = read_lease(folder)
    holder = lease_holder(folder)
    return (mode is None and holder is None), lease


def main(home, stdin):
    data = parse_stdin(stdin)
    sid, prompt = data.get("session_id"), data.get("prompt") or ""
    try:
        with open(os.path.join(home, CONFIG_FILE)) as f:
            cfg = json.load(f)
    except Exception:
        out(["forge: no config"])
    ctx = ["forge: docs_root=%s" % cfg.get("docs_root", "")]
    a = (cfg.get("clickup") or {}).get("default_assignee") or {}
    if a.get("name"):
        ctx.append("forge: clickup default_assignee=%s (id %s)" % (a.get("name"), a.get("id")))
    head = ["forge: session=%s" % sid] if valid_session(sid) else ["forge: warning: no valid session id from Claude Code; using the legacy active pointer, no lease"]
    notes, unbound = [], None
    try:
        d, mode, unbound = resolve(home, sid, notes, is_forge_cmd(prompt))
    except (OSError, StateError) as e:
        d, mode = None, None
        notes.append("forge: warning: session binding failed: %s" % e)
    if not state_exists(d):
        msg = unbound or ("forge: no feature bound to this session; run /forge resume <name>" if valid_session(sid) else "forge: no active feature")
        out(head + [msg] + ctx + notes)
    path = os.path.join(d, STATE_FILE)
    name = os.path.basename(d.rstrip("/"))
    try:
        driver, lease = role_for(d, sid, mode)
    except OSError as e:
        driver, lease = False, None
        notes.append("forge: warning: lease check failed: %s" % e)
    try:
        s = read_state(d)
    except StateError as e:
        out(head + ["forge: active=%s" % d, "forge: warning: %s" % e] + ctx + notes)
    if driver:
        role = "forge: role=driver"
    else:
        other = (lease or {}).get("session_id") or "?"
        role = "forge: role=read-only (feature driven by session %s, last active %s)" % (other, when(lease))
        if mode == MODE_WATCH:
            notes.append("forge: this session watches %s read-only: do not write state or run stages. To drive it: /forge resume %s --takeover" % (d, name))
        elif mode == MODE_DRIVE:
            notes.append("forge: %s is driven by another session (%s, last active %s). This session is read-only: do not write state or run stages. Ask the user: take over (/forge resume %s --takeover) or watch read-only (/forge resume %s --watch)?" % (d, other, when(lease), name, name))
    if is_pause(prompt):
        if driver:
            try:
                s = update_state(d, lambda st: st.__setitem__("pause", True))
                notes.append("forge: pause flag set in %s. Finish the current step, write state and folder files, then stop at the next checkpoint. Do not start new steps." % path)
            except (OSError, StateError) as e:
                notes.append("forge: warning: pause not saved: %s" % e)
        else:
            notes.append("forge: pause ignored: this session does not drive %s." % d)
    tokens = {}
    for st in s.get("stages", []) if isinstance(s.get("stages"), list) else []:
        sid_ = str(st.get("id", "")) if isinstance(st, dict) else ""
        if not sid_:
            continue
        num, _, nm = sid_.partition("-")
        for t in (sid_, num, nm, nm.split("-")[0]):
            tokens[t.lower()] = sid_
    stage = tokens.get(skip_token(prompt))
    if stage:
        if driver:
            notes.append("forge: user asked to skip stage %s in %s. Set its status to skipped with the reason from the prompt via state.py, re-render the tracker, and move on." % (stage, d))
        else:
            notes.append("forge: skip ignored: this session does not drive %s." % d)
    cur = s.get("current") if isinstance(s.get("current"), dict) else {}
    body = ["forge: active=%s" % d, role,
            "forge: stage=%s checkpoint=%s pause=%s" % (cur.get("stage", ""), cur.get("checkpoint", "") or "-", str(bool(s.get("pause"))).lower())]
    out(head + body + ctx + notes)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(DEFAULT_HOME), sys.stdin)
