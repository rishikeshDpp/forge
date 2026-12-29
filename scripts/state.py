#!/usr/bin/env python3
# Locked, atomic edits of <folder>/state.json, plus session binding and the stage-10 lock. Run with no args for usage.
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hooks"))
from constants import (EXIT_BAD_STATE, EXIT_LEASED, EXIT_LOCKED, EXIT_OK, EXIT_USAGE, MODE_DRIVE, MODE_WATCH,
                       PATH_TOKEN_RE, RENDER_SCRIPT, STAGE10_FLOCK_FILE, STAGE10_LOCK_FILE, STAGE10_TTL_SECONDS,
                       STATE_FILE, STATE_TEMPLATE, TAKEOVER_FLAG, WATCH_FLAG)
from forge_lib import (StateError, atomic_write, bind, flocked, forge_home, lock_path, now, read_json_file, read_state,
                       valid_session, write_state)

USAGE = """usage:
  state.py <folder> get [path]
  state.py <folder> set <path> <json> [set|append <path> <json> ...]
  state.py <folder> append <path> <json> [...]
  state.py <folder> init
  state.py <folder> bind <session_id> [--takeover|--watch]
  state.py <folder> stage10 acquire|release <session_id>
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


def cmd_mutate(folder, ops):
    with flocked(lock_path(folder)):
        try:
            s = read_state(folder)
        except StateError as e:
            fail(str(e), EXIT_BAD_STATE)
        apply(s, ops)
        write_state(folder, s)
    render(folder)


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


def cmd_init(folder):
    os.makedirs(folder, exist_ok=True)
    with flocked(lock_path(folder)):
        if os.path.exists(os.path.join(folder, STATE_FILE)):
            fail("%s already exists; not changed" % os.path.join(folder, STATE_FILE), EXIT_BAD_STATE)
        with open(TEMPLATE) as f:
            atomic_write(os.path.join(folder, STATE_FILE), f.read())
    render(folder)
    print(os.path.join(folder, STATE_FILE))


def cmd_bind(folder, args):
    if not args or not valid_session(args[0]) or len(args) > 2 or (len(args) == 2 and args[1] not in (TAKEOVER_FLAG, WATCH_FLAG)):
        fail("usage: state.py <folder> bind <session_id> [--takeover|--watch]")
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
        fail("usage: state.py <folder> stage10 acquire|release <session_id>")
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


def main(argv):
    if len(argv) < 2:
        fail(USAGE)
    folder, op, rest = os.path.abspath(argv[0]), argv[1], argv[2:]
    if op == "get":
        cmd_get(folder, rest)
    elif op in ("set", "append"):
        if not os.path.isdir(folder):
            fail("%s is not a directory" % folder, EXIT_BAD_STATE)
        cmd_mutate(folder, parse_ops(argv[1:]))
    elif op == "init":
        cmd_init(folder)
    elif op == "bind":
        cmd_bind(folder, rest)
    elif op == "stage10":
        cmd_stage10(folder, rest)
    else:
        fail(USAGE)
    sys.exit(EXIT_OK)


if __name__ == "__main__":
    main(sys.argv[1:])
