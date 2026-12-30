# Shared helpers: locked atomic state writes, feature leases and per-session binding.
import contextlib, fcntl, json, os, stat, tempfile, time

from constants import (DEFAULT_HOME, HOME_ENV, LEASE_FILE, LEASE_TTL_SECONDS, LEGACY_ACTIVE_FILE, MODE_DRIVE,
                       MODE_WATCH, NEW_FILE_MODE, SESSION_ID_RE, SESSIONS_DIR, STATE_FILE, STATE_LOCK_FILE, TMP_PREFIX)


class StateError(Exception):
    pass


class LeaseError(StateError):
    # A session may not write this feature; lease is the current lease or None.
    def __init__(self, msg, lease=None):
        super().__init__(msg)
        self.lease = lease


def forge_home():
    return os.environ.get(HOME_ENV) or os.path.expanduser(DEFAULT_HOME)


def valid_session(sid):
    return isinstance(sid, str) and bool(SESSION_ID_RE.match(sid))


def now():
    return int(time.time())


@contextlib.contextmanager
def flocked(path):
    # Exclusive advisory lock held for the with-block.
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def file_mode(path):
    # Keep the target's mode; new files get the umask default.
    try:
        return stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        mask = os.umask(0)
        os.umask(mask)
        return NEW_FILE_MODE & ~mask


def atomic_write(path, text):
    # Temp file in the same dir, fsync, then rename over the target.
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=TMP_PREFIX, dir=d)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, file_mode(path))
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def lock_path(folder):
    return os.path.join(folder, STATE_LOCK_FILE)


def read_state(folder):
    path = os.path.join(folder, STATE_FILE)
    try:
        with open(path) as f:
            text = f.read()
    except FileNotFoundError:
        raise StateError("%s is missing" % path)
    except OSError as e:
        raise StateError("cannot read %s: %s" % (path, e))
    if not text.strip():
        raise StateError("%s is empty; not changed" % path)
    try:
        s = json.loads(text)
    except ValueError as e:
        raise StateError("%s is not valid JSON (%s); not changed" % (path, e))
    if not isinstance(s, dict):
        raise StateError("%s is not a JSON object; not changed" % path)
    return s


def write_state(folder, s):
    atomic_write(os.path.join(folder, STATE_FILE), json.dumps(s, indent=2) + "\n")


def read_json_file(path):
    try:
        with open(path) as f:
            v = json.load(f)
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def read_lease(folder):
    return read_json_file(os.path.join(folder, LEASE_FILE))


def lease_live(lease, at_now=None):
    # True if a lease exists and is younger than the TTL.
    if not lease or not lease.get("session_id"):
        return False
    try:
        at = int(lease.get("at", 0))
    except (TypeError, ValueError):
        return False
    return (at_now or now()) - at < LEASE_TTL_SECONDS


def lease_holder(folder):
    # Session id holding a live lease, or None.
    lease = read_lease(folder)
    return lease.get("session_id") if lease_live(lease) else None


def write_lease(folder, sid):
    atomic_write(os.path.join(folder, LEASE_FILE), json.dumps({"session_id": sid, "at": now()}) + "\n")


def take_lease(folder, sid, takeover=False):
    # Returns (taken, lease): taken unless another session holds a live lease and takeover is False.
    with flocked(lock_path(folder)):
        lease = read_lease(folder)
        if lease_live(lease) and lease.get("session_id") != sid and not takeover:
            return False, lease
        write_lease(folder, sid)
        return True, read_lease(folder)


def lease_owner(lease):
    return (lease or {}).get("session_id") or None


def claim_lease(home, folder, sid):
    # Prompt path: refresh or take the lease only if it is free or this session's own; else flip the binding to watch.
    with flocked(lock_path(folder)):
        lease = read_lease(folder)
        if lease_owner(lease) in (None, sid):
            write_lease(folder, sid)
            return True, read_lease(folder)
    write_binding(home, sid, folder, MODE_WATCH)
    return False, lease


def check_writer(home, folder, sid):
    # Call under the state lock. Returns a warning or None; raises LeaseError if sid may not write folder.
    lease = read_lease(folder)
    owner, live = lease_owner(lease), lease_live(lease)
    if sid is None:
        if live:
            raise LeaseError("%s is driven by session %s (lease at %s); writes need --session <id> of the driver" % (folder, owner, lease.get("at")), lease)
        return "no --session given; legacy write allowed because no live lease exists"
    if owner == sid:
        return None
    if owner:
        raise LeaseError("%s is driven by session %s (lease at %s, %s); not written. Run /forge resume %s to drive it"
                         % (folder, owner, lease.get("at"), "live" if live else "stale", os.path.basename(folder.rstrip("/"))), lease)
    bound, mode = read_binding(home, sid)
    if bound and mode == MODE_DRIVE and os.path.abspath(bound) == os.path.abspath(folder):
        return None
    raise LeaseError("session %s is not bound to drive %s; run bind first" % (sid, folder), lease)


def guarded_update(home, folder, sid, fn=None):
    # Locked: check the writer, apply fn to state (None: heartbeat only), then refresh the writer's lease. Returns (state, warning).
    with flocked(lock_path(folder)):
        warn = check_writer(home, folder, sid)
        s = None
        if fn is not None:
            s = read_state(folder)
            fn(s)
            write_state(folder, s)
        if sid is not None:
            write_lease(folder, sid)
        return s, warn


def release_lease(folder, sid):
    with flocked(lock_path(folder)):
        lease = read_lease(folder)
        if lease and lease.get("session_id") == sid:
            with contextlib.suppress(OSError):
                os.unlink(os.path.join(folder, LEASE_FILE))


def session_file(home, sid):
    return os.path.join(home, SESSIONS_DIR, sid)


def read_binding(home, sid):
    # (folder, mode) for the session, or (None, None).
    if not valid_session(sid):
        return None, None
    try:
        with open(session_file(home, sid)) as f:
            lines = f.read().splitlines()
    except OSError:
        return None, None
    folder = lines[0].strip() if lines else ""
    mode = lines[1].strip() if len(lines) > 1 else MODE_DRIVE
    return (folder or None), (mode if mode in (MODE_DRIVE, MODE_WATCH) else MODE_DRIVE)


def write_binding(home, sid, folder, mode):
    os.makedirs(os.path.join(home, SESSIONS_DIR), exist_ok=True)
    atomic_write(session_file(home, sid), "%s\n%s\n" % (folder, mode))


def touch_binding(home, sid):
    with contextlib.suppress(OSError):
        os.utime(session_file(home, sid))


def read_legacy_active(home):
    try:
        with open(os.path.join(home, LEGACY_ACTIVE_FILE)) as f:
            return f.readline().strip() or None
    except OSError:
        return None


def write_legacy_active(home, folder):
    os.makedirs(home, exist_ok=True)
    atomic_write(os.path.join(home, LEGACY_ACTIVE_FILE), folder + "\n")


def bind(home, sid, folder, mode=MODE_DRIVE, takeover=False):
    # Bind a session to a folder; drive mode takes the lease. Returns (ok, lease).
    if not valid_session(sid):
        raise StateError("invalid session id %r" % sid)
    folder = os.path.abspath(folder)
    old, _ = read_binding(home, sid)
    lease = None
    if mode == MODE_DRIVE:
        ok, lease = take_lease(folder, sid, takeover)
        if not ok:
            return False, lease
    if old and os.path.abspath(old) != folder and os.path.isdir(old):
        release_lease(old, sid)
    if mode == MODE_WATCH:
        release_lease(folder, sid)
    write_binding(home, sid, folder, mode)
    if mode == MODE_DRIVE:
        write_legacy_active(home, folder)
    return True, lease


def state_exists(folder):
    return bool(folder) and os.path.isfile(os.path.join(folder, STATE_FILE))
