#!/usr/bin/env python3
# Locked, atomic edits of <folder>/state.json, plus session binding and the stage-10 lock. Run with no args for usage.
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hooks"))
from constants import (CONFIG_FILE, EXIT_BAD_STATE, EXIT_LEASED, EXIT_LOCKED, EXIT_OK, EXIT_USAGE, MODE_DRIVE,
                       MODE_WATCH, PATH_TOKEN_RE, RENDER_SCRIPT, SESSION_FLAG, STAGE10_FLOCK_FILE, STAGE10_LOCK_FILE,
                       STAGE10_TTL_SECONDS, STATE_FILE, STATE_TEMPLATE, TAKEOVER_FLAG, WATCH_FLAG)
from forge_lib import (LeaseError, StateError, atomic_write, bind, flocked, forge_home, guarded_update, lease_live,
                       lease_owner, lock_path, now, read_json_file, read_lease, read_state, valid_session)

USAGE = """usage:
  state.py <folder> get [path]
  state.py <folder> set <path> <json> [set|append <path> <json> ...] --session <id>
  state.py <folder> append <path> <json> [...] --session <id>
  state.py <folder> heartbeat --session <id>
  state.py <folder> init --session <id>
  state.py <folder> bind --session <id> [--takeover|--watch]
  state.py <folder> stage10 acquire|release --session <id>
--session: the id from the injected "forge: session=" line. Writes succeed only for the session holding the feature's
  lease (or a free lease with a drive binding to this folder) and refresh the lease; else exit 4. Without --session a
  write is allowed only when no live lease exists (legacy, warns). get is open to all.
path: dotted keys; [x] is a key with dots or a list item (index or "id" match), e.g.
  current.checkpoint  stages[04-grilling].status  questions[Q1.2].answer  tests[TF-A.1]
json: a JSON value; strings need quotes, e.g. '"done"'. Mutating ops re-render tracker.html."""
TEMPLATE = os.path.join(os.path.dirname(HERE), *STATE_TEMPLATE)
RENDER = os.path.join(HERE, RENDER_SCRIPT)


def fail(msg, code=EXIT_USAGE):
    print("state.py: %s" % msg, file=sys.stderr)
    sys.exit(code)


def tokens(path):
    toks = [m.group(1) if m.group(1) is not None else m.group(2) for m in PATH_TOKEN_RE.finditer(path)]
    if not toks or "".join(toks) == "":
        fail("bad path %r" % path)
    return toks


def child(node, tok, create):
    # Step one path token into node; create missing dict keys when asked.
    if isinstance(node, list):
        if tok.isdigit() and int(tok) < len(node):
            return node, int(tok)
        for i, item in enumerate(node):
            if isinstance(item, dict) and str(item.get("id")) == tok:
                return node, i
        fail("no list item %r" % tok, EXIT_BAD_STATE)
    if isinstance(node, dict):
        if tok not in node and create:
            node[tok] = {}
        if tok not in node:
            fail("no key %r" % tok, EXIT_BAD_STATE)
        return node, tok
    fail("cannot step into %r at %r" % (type(node).__name__, tok), EXIT_BAD_STATE)


def resolve(s, path, create=False):
    # Returns (container, key) for the last token.
    toks = tokens(path)
    node = s
    for t in toks[:-1]:
        c, k = child(node, t, create)
        node = c[k]
    last = toks[-1]
    if isinstance(node, list):
        return child(node, last, False)
    if not isinstance(node, dict):
        fail("cannot set %r inside a %s" % (last, type(node).__name__), EXIT_BAD_STATE)
    return node, last


def parse_value(raw):
    try:
        return json.loads(raw)
    except ValueError:
        fail("value %r is not JSON; quote strings, e.g. '\"%s\"'" % (raw, raw))


def parse_ops(args):
    ops = []
    while args:
        op = args[0]
        if op not in ("set", "append") or len(args) < 3:
            fail("expected 'set|append <path> <json>', got %r" % " ".join(args[:3]))
        ops.append((op, args[1], parse_value(args[2])))
        args = args[3:]
    return ops


def apply(s, ops):
    for op, path, val in ops:
        if op == "set":
            c, k = resolve(s, path, create=True)
            c[k] = val
        else:
            c, k = resolve(s, path, create=True)
            if isinstance(c, dict) and k not in c:
                c[k] = []
            if not isinstance(c[k], list):
                fail("%s is not a list" % path, EXIT_BAD_STATE)
            c[k].append(val)


def render(folder):
    r = subprocess.run([sys.executable, "-I", RENDER, folder], capture_output=True, text=True)
    if r.returncode != 0:
        print("state.py: warning: tracker not rendered: %s" % r.stderr.strip(), file=sys.stderr)
    elif r.stderr.strip():
        print(r.stderr.strip(), file=sys.stderr)


def warn(msg):
    if msg:
        print("state.py: warning: %s" % msg, file=sys.stderr)


def guarded(folder, sid, fn):
    # Lease-checked locked update; exit 4 when this session may not write, 3 on bad state.
    try:
        _, w = guarded_update(forge_home(), folder, sid, fn)
    except LeaseError as e:
        fail("leased: %s" % e, EXIT_LEASED)
    except StateError as e:
        fail(str(e), EXIT_BAD_STATE)
    warn(w)


def cmd_mutate(folder, ops, sid):
    guarded(folder, sid, lambda s: apply(s, ops))
    render(folder)


def cmd_heartbeat(folder, sid):
    if sid is None:
        fail("usage: state.py <folder> heartbeat --session <id>")
    guarded(folder, sid, None)
    print("heartbeat: lease refreshed for session %s" % sid)


def cmd_get(folder, args):
    try:
        s = read_state(folder)
    except StateError as e:
        fail(str(e), EXIT_BAD_STATE)
    if args:
        c, k = resolve(s, args[0])
        if isinstance(c, dict) and k not in c:
            fail("no key %r" % k, EXIT_BAD_STATE)
        s = c[k]
    print(json.dumps(s, indent=2))


def clickup_enabled(cfg):
    # config clickup.enabled if set; else on when config has a clickup section.
    c = cfg.get("clickup") if isinstance(cfg, dict) else None
    if isinstance(c, dict) and isinstance(c.get("enabled"), bool):
        return c["enabled"]
    return isinstance(c, dict) and bool(c)


def cmd_init(folder, sid):
    os.makedirs(folder, exist_ok=True)
    with flocked(lock_path(folder)):
        if os.path.exists(os.path.join(folder, STATE_FILE)):
            fail("%s already exists; not changed" % os.path.join(folder, STATE_FILE), EXIT_BAD_STATE)
        lease = read_lease(folder)
        if lease_live(lease) and lease_owner(lease) != sid:
            fail("leased: %s is driven by session %s (lease at %s); not created" % (folder, lease_owner(lease), lease.get("at")), EXIT_LEASED)
        w = None if sid else "no --session given; legacy init"
        with open(TEMPLATE) as f:
            s = json.load(f)
        s.setdefault("clickup", {})["enabled"] = clickup_enabled(read_json_file(os.path.join(forge_home(), CONFIG_FILE)))
        atomic_write(os.path.join(folder, STATE_FILE), json.dumps(s, indent=2) + "\n")
    warn(w)
    render(folder)
    print(os.path.join(folder, STATE_FILE))


def cmd_bind(folder, args):
    if not args or not valid_session(args[0]) or len(args) > 2 or (len(args) == 2 and args[1] not in (TAKEOVER_FLAG, WATCH_FLAG)):
        fail("usage: state.py <folder> bind --session <id> [--takeover|--watch]")
    if not os.path.isfile(os.path.join(folder, STATE_FILE)):
        fail("%s has no state.json" % folder, EXIT_BAD_STATE)
    sid, flag = args[0], (args[1] if len(args) > 1 else "")
    mode = MODE_WATCH if flag == WATCH_FLAG else MODE_DRIVE
    ok, lease = bind(forge_home(), sid, folder, mode, takeover=(flag == TAKEOVER_FLAG))
    if not ok:
        print("leased: %s is driven by session %s (lease at %s). Ask the user: take over (--takeover) or watch read-only (--watch)?"
              % (folder, lease.get("session_id"), lease.get("at")))
        sys.exit(EXIT_LEASED)
    print("bound: session %s -> %s (%s)" % (sid, os.path.abspath(folder), "driver" if mode == MODE_DRIVE else "read-only"))


def cmd_stage10(folder, args):
    if len(args) != 2 or args[0] not in ("acquire", "release") or not valid_session(args[1]):
        fail("usage: state.py <folder> stage10 acquire|release --session <id>")
    home = forge_home()
    os.makedirs(home, exist_ok=True)
    path = os.path.join(home, STAGE10_LOCK_FILE)
    feature = os.path.abspath(folder)
    with flocked(os.path.join(home, STAGE10_FLOCK_FILE)):
        cur = read_json_file(path)
        try:
            live = bool(cur) and now() - int(cur.get("at", 0) or 0) < STAGE10_TTL_SECONDS
        except (TypeError, ValueError):
            live = False
        mine = bool(cur) and cur.get("session_id") == args[1] and cur.get("feature") == feature
        if args[0] == "release":
            if mine:
                os.unlink(path)
            print("released" if mine else "not held by this session")
            return
        if live and not mine:
            print("locked: stage 10 is running for %s (session %s, at %s); wait or ask the user" % (cur.get("feature"), cur.get("session_id"), cur.get("at")))
            sys.exit(EXIT_LOCKED)
        atomic_write(path, json.dumps({"session_id": args[1], "feature": feature, "at": now()}) + "\n")
        print("acquired: stage 10 lock for %s" % feature)


def pop_session(argv):
    # Removes "--session <id>" from argv; returns (argv, id or None).
    if SESSION_FLAG not in argv:
        return argv, None
    i = argv.index(SESSION_FLAG)
    if i + 1 >= len(argv) or not valid_session(argv[i + 1]) or SESSION_FLAG in argv[i + 2:]:
        fail("%s needs one valid session id" % SESSION_FLAG)
    return argv[:i] + argv[i + 2:], argv[i + 1]


def main(argv):
    argv, sid = pop_session(argv)
    if len(argv) < 2:
        fail(USAGE)
    folder, op, rest = os.path.abspath(argv[0]), argv[1], argv[2:]
    if op == "get":
        cmd_get(folder, rest)
    elif op in ("set", "append", "heartbeat"):
        if not os.path.isdir(folder):
            fail("%s is not a directory" % folder, EXIT_BAD_STATE)
        if op == "heartbeat":
            if rest:
                fail("usage: state.py <folder> heartbeat --session <id>")
            cmd_heartbeat(folder, sid)
        else:
            cmd_mutate(folder, parse_ops(argv[1:]), sid)
    elif op == "init":
        cmd_init(folder, sid)
    elif op == "bind":
        cmd_bind(folder, ([sid] if sid else []) + rest)
    elif op == "stage10":
        cmd_stage10(folder, rest + ([sid] if sid else []))
    else:
        fail(USAGE)
    sys.exit(EXIT_OK)


if __name__ == "__main__":
    main(sys.argv[1:])
