# Tests for per-session binding, feature leases, locked state writes, SessionStart and the status line.
import json, os, subprocess, sys, tempfile, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "hooks"))
from constants import EXIT_LEASED, LEASE_FILE, LEASE_TTL_SECONDS, SESSIONS_DIR, SESSION_FILE_TTL_SECONDS

HOOK = os.path.join(ROOT, "hooks", "prompt-control.sh")
START = os.path.join(ROOT, "hooks", "session-start.sh")
STATE = os.path.join(ROOT, "scripts", "state.py")
STATUS = os.path.join(ROOT, "scripts", "statusline.sh")
STAGES = ["00-intake", "04-grilling", "05-rewrite-folder", "07-build"]
WRITERS, ROUNDS = 20, 5


def read_json(path):
    with open(path) as f:
        return json.load(f)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        os.makedirs(self.home)
        with open(os.path.join(self.home, "config.json"), "w") as f:
            json.dump({"docs_root": self.tmp.name}, f)
        self.env = dict(os.environ, FORGE_HOME=self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def feature(self, name, stage="04-grilling"):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "state.json"), "w") as f:
            json.dump({"feature": name, "pause": False, "current": {"stage": stage}, "stages": [{"id": s, "status": "pending"} for s in STAGES]}, f)
        return d

    def state(self, *args, check=True):
        r = subprocess.run([sys.executable, STATE] + list(args), capture_output=True, text=True, env=self.env)
        if check:
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        return r

    def hook(self, sid, prompt="hello"):
        data = {"prompt": prompt} if sid is None else {"session_id": sid, "prompt": prompt}
        r = subprocess.run(["sh", HOOK], input=json.dumps(data), capture_output=True, text=True, env=self.env, check=True)
        return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]

    def status(self, sid):
        r = subprocess.run(["sh", STATUS], input=json.dumps({"session_id": sid}), capture_output=True, text=True, env=self.env, check=True)
        return r.stdout.strip()

    def paused(self, d):
        return read_json(os.path.join(d, "state.json"))["pause"]

    def set_legacy(self, d):
        with open(os.path.join(self.home, "active"), "w") as f:
            f.write(d + "\n")

    def age_lease(self, d, seconds):
        p = os.path.join(d, LEASE_FILE)
        lease = read_json(p)
        lease["at"] = int(time.time()) - seconds
        with open(p, "w") as f:
            json.dump(lease, f)


class BindingTest(Base):
    def test_each_session_gets_its_own_feature(self):
        a, b = self.feature("feat-a"), self.feature("feat-b", "07-build")
        self.state(a, "bind", "sess-A")
        ctx_a1 = self.hook("sess-A")
        self.state(b, "bind", "sess-B")
        ctx_a, ctx_b = self.hook("sess-A"), self.hook("sess-B")
        self.assertIn("forge: active=%s" % a, ctx_a)
        self.assertIn("forge: session=sess-A", ctx_a)
        self.assertIn("forge: role=driver", ctx_a)
        self.assertIn("forge: active=%s" % b, ctx_b)
        self.assertIn("stage=07-build", ctx_b)
        self.assertEqual(ctx_a1, ctx_a)

    def test_pause_only_hits_own_feature(self):
        a, b = self.feature("feat-a"), self.feature("feat-b")
        self.state(a, "bind", "sess-A")
        self.state(b, "bind", "sess-B")
        ctx = self.hook("sess-B", "/forge pause")
        self.assertIn("pause flag set in %s/state.json" % b, ctx)
        self.assertTrue(self.paused(b))
        self.assertFalse(self.paused(a))

    def test_skip_names_folder_and_respects_session(self):
        a, b = self.feature("feat-a"), self.feature("feat-b")
        self.state(a, "bind", "sess-A")
        self.state(b, "bind", "sess-B")
        self.assertIn("skip stage 05-rewrite-folder in %s." % b, self.hook("sess-B", "/forge skip 05 not needed"))

    def test_unbound_session_gets_resume_note(self):
        self.feature("feat-a")
        ctx = self.hook("sess-X")
        self.assertIn("no feature bound to this session; run /forge resume <name>", ctx)
        self.assertFalse(os.path.exists(os.path.join(self.home, SESSIONS_DIR, "sess-X")))

    def test_unsafe_session_id_not_used_in_path(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "../evil", check=False)
        ctx = self.hook("../../x", "/forge pause")
        self.assertIn("no valid session id", ctx)
        self.assertFalse(self.paused(a))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "x")))


class LeaseTest(Base):
    def test_second_session_refused_then_takeover(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        r = self.state(a, "bind", "sess-B", check=False)
        self.assertEqual(r.returncode, EXIT_LEASED)
        self.assertIn("driven by session sess-A", r.stdout)
        self.assertEqual(read_json(os.path.join(a, LEASE_FILE))["session_id"], "sess-A")
        self.state(a, "bind", "sess-B", "--takeover")
        self.assertEqual(read_json(os.path.join(a, LEASE_FILE))["session_id"], "sess-B")
        ctx_a = self.hook("sess-A", "/forge pause")
        self.assertIn("role=read-only", ctx_a)
        self.assertIn("take over (/forge resume feat-a --takeover)", ctx_a)
        self.assertIn("pause ignored", ctx_a)
        self.assertFalse(self.paused(a))
        self.assertIn("skip ignored", self.hook("sess-A", "/forge skip 05"))
        self.assertIn("pause flag set", self.hook("sess-B", "/forge pause"))
        self.assertTrue(self.paused(a))

    def test_watch_session_is_read_only(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.state(a, "bind", "sess-W", "--watch")
        ctx = self.hook("sess-W", "/forge pause")
        self.assertIn("role=read-only", ctx)
        self.assertIn("watches %s read-only" % a, ctx)
        self.assertFalse(self.paused(a))
        self.assertEqual(read_json(os.path.join(a, LEASE_FILE))["session_id"], "sess-A")

    def test_stale_lease_taken_without_asking(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.age_lease(a, LEASE_TTL_SECONDS + 60)
        self.state(a, "bind", "sess-B")
        self.assertEqual(read_json(os.path.join(a, LEASE_FILE))["session_id"], "sess-B")

    def test_holder_refreshes_lease(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.age_lease(a, 600)
        self.hook("sess-A")
        self.assertGreater(read_json(os.path.join(a, LEASE_FILE))["at"], int(time.time()) - 60)

    def test_clear_gives_new_id_and_resume_note(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-old")
        r = subprocess.run(["sh", START], input=json.dumps({"session_id": "sess-new", "source": "clear"}), capture_output=True, text=True, env=self.env, check=True)
        self.assertIn("/clear started a new session; run /forge resume <name>", json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"])
        ctx = self.hook("sess-new", "/forge pause")
        self.assertIn("no feature bound to this session", ctx)
        self.assertFalse(self.paused(a))
        self.assertEqual(self.state(a, "bind", "sess-new", check=False).returncode, EXIT_LEASED)
        self.state(a, "bind", "sess-new", "--takeover")
        self.assertIn("role=driver", self.hook("sess-new"))

    def test_session_start_other_sources_silent_and_prunes(self):
        os.makedirs(os.path.join(self.home, SESSIONS_DIR))
        old, new = (os.path.join(self.home, SESSIONS_DIR, n) for n in ("old-sess", "new-sess"))
        for p in (old, new):
            with open(p, "w") as f:
                f.write("/x\ndrive\n")
        past = time.time() - SESSION_FILE_TTL_SECONDS - 60
        os.utime(old, (past, past))
        r = subprocess.run(["sh", START], input=json.dumps({"session_id": "s", "source": "startup"}), capture_output=True, text=True, env=self.env, check=True)
        self.assertEqual(r.stdout.strip(), "")
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(new))

    def test_rebind_releases_old_lease(self):
        a, b = self.feature("feat-a"), self.feature("feat-b")
        self.state(a, "bind", "sess-A")
        self.state(b, "bind", "sess-A")
        self.assertFalse(os.path.exists(os.path.join(a, LEASE_FILE)))
        self.state(a, "bind", "sess-C")


class LegacyTest(Base):
    def assert_unbound(self, a, sid):
        self.assertFalse(os.path.exists(os.path.join(self.home, SESSIONS_DIR, sid)))
        self.assertFalse(os.path.exists(os.path.join(a, LEASE_FILE)))

    def test_legacy_auto_binds_on_forge_command(self):
        for i, prompt in enumerate(("/forge status", "/forge:forge status", "  /forge", "/FORGE status")):
            with self.subTest(prompt=prompt):
                a = self.feature("feat-%d" % i)
                self.set_legacy(a)
                sid = "sess-%d" % i
                ctx = self.hook(sid, prompt)
                self.assertIn("bound this session to %s" % a, ctx)
                self.assertIn("role=driver", ctx)
                with open(os.path.join(self.home, SESSIONS_DIR, sid)) as f:
                    self.assertEqual(f.readline().strip(), a)
                self.assertEqual(read_json(os.path.join(a, LEASE_FILE))["session_id"], sid)

    def test_plain_prompt_never_binds_legacy(self):
        a = self.feature("feat-a")
        self.set_legacy(a)
        for prompt in ("hello", "please pause the forge run", "pause", "skip 05"):
            with self.subTest(prompt=prompt):
                ctx = self.hook("sess-X", prompt)
                self.assertIn("forge: unbound: last active feature feat-a (stage 04-grilling)", ctx)
                self.assertIn("run /forge resume feat-a to drive it", ctx)
                self.assertNotIn("role=", ctx)
                self.assertNotIn("pause flag set", ctx)
                self.assertNotIn("skip stage", ctx)
                self.assertFalse(self.paused(a))
                self.assert_unbound(a, "sess-X")
        self.assertIn("forge: role=driver", self.hook("sess-R", "/forge resume feat-a"))
        self.assertEqual(read_json(os.path.join(a, LEASE_FILE))["session_id"], "sess-R")

    def test_forge_mid_text_or_pasted_never_binds(self):
        a = self.feature("feat-a")
        self.set_legacy(a)
        for prompt in ("run /forge status for me", "/forgepause", "/forge:forgex status", "x\n/forge pause",
                       '<pasted_content lines="1">/forge pause</pasted_content>', 'log <pasted_content lines="1">/forge status</pasted_content>'):
            with self.subTest(prompt=prompt):
                ctx = self.hook("sess-X", prompt)
                self.assertIn("forge: unbound:", ctx)
                self.assertFalse(self.paused(a))
                self.assert_unbound(a, "sess-X")

    def test_no_legacy_pointer_keeps_no_binding_note(self):
        self.feature("feat-a")
        for prompt in ("hello", "/forge status"):
            with self.subTest(prompt=prompt):
                ctx = self.hook("sess-X", prompt)
                self.assertIn("no feature bound to this session; run /forge resume <name>", ctx)
                self.assertNotIn("unbound:", ctx)
                self.assertFalse(os.path.exists(os.path.join(self.home, SESSIONS_DIR, "sess-X")))

    def test_no_auto_bind_when_leased_elsewhere(self):
        a = self.feature("feat-a")
        self.set_legacy(a)
        self.hook("sess-A", "/forge status")
        ctx = self.hook("sess-B", "/forge pause")
        self.assertIn("no feature bound to this session", ctx)
        self.assertIn("driven by session sess-A", ctx)
        self.assertFalse(self.paused(a))
        self.assertFalse(os.path.exists(os.path.join(self.home, SESSIONS_DIR, "sess-B")))
        self.assertEqual(read_json(os.path.join(a, LEASE_FILE))["session_id"], "sess-A")
        self.assertIn("forge: unbound: last active feature feat-a", self.hook("sess-B", "hello"))
        self.assertEqual(self.state(a, "bind", "sess-B", check=False).returncode, EXIT_LEASED)
        self.state(a, "bind", "sess-W", "--watch")
        self.assertIn("watches %s read-only" % a, self.hook("sess-W", "/forge status"))
        self.state(a, "bind", "sess-B", "--takeover")
        self.assertIn("role=driver", self.hook("sess-B", "hello"))
        self.assertEqual(read_json(os.path.join(a, LEASE_FILE))["session_id"], "sess-B")

    def test_forge_pause_from_unbound_binds_then_pauses_own_feature(self):
        a, b = self.feature("feat-a"), self.feature("feat-b")
        self.state(b, "bind", "sess-B")
        self.set_legacy(a)
        ctx = self.hook("sess-A", "/forge pause")
        self.assertIn("bound this session to %s" % a, ctx)
        self.assertIn("pause flag set in %s/state.json" % a, ctx)
        self.assertTrue(self.paused(a))
        self.assertFalse(self.paused(b))
        self.assertEqual(read_json(os.path.join(a, LEASE_FILE))["session_id"], "sess-A")

    def test_bound_session_ignores_legacy(self):
        a, b = self.feature("feat-a"), self.feature("feat-b")
        self.state(a, "bind", "sess-A")
        self.state(b, "bind", "sess-B")
        with open(os.path.join(self.home, "active")) as f:
            self.assertEqual(f.readline().strip(), b)
        self.assertIn("forge: active=%s" % a, self.hook("sess-A"))


class WriterTest(Base):
    def test_state_ops(self):
        a = self.feature("feat-a")
        self.state(a, "set", "current.checkpoint", '"04.A1"', "set", "stages[04-grilling].status", '"running"',
                   "append", "questions", '{"id": "Q1.2", "text": "t"}', "set", "tests[TF-A.1]", '{"status": "pending"}')
        s = read_json(os.path.join(a, "state.json"))
        self.assertEqual(s["current"]["checkpoint"], "04.A1")
        self.assertEqual(s["stages"][1]["status"], "running")
        self.assertEqual(s["tests"]["TF-A.1"]["status"], "pending")
        self.assertEqual(json.loads(self.state(a, "get", "questions[Q1.2].text").stdout), "t")
        self.assertTrue(os.path.isfile(os.path.join(a, "tracker.html")))

    def test_bad_input_never_truncates(self):
        a = self.feature("feat-a")
        p = os.path.join(a, "state.json")
        self.assertNotEqual(self.state(a, "set", "x", "notjson", check=False).returncode, 0)
        self.assertNotEqual(self.state(a, "set", "stages[99-nope].status", '"x"', check=False).returncode, 0)
        with open(p, "w") as f:
            f.write('{"broken": ')
        r = self.state(a, "set", "x", "1", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not valid JSON", r.stderr)
        with open(p) as f:
            self.assertEqual(f.read(), '{"broken": ')
        os.unlink(p)
        self.assertIn("missing", self.state(a, "set", "x", "1", check=False).stderr)
        self.assertFalse(os.path.exists(p))

    def test_init_refuses_existing(self):
        a = self.feature("feat-a")
        self.assertNotEqual(self.state(a, "init", check=False).returncode, 0)
        n = os.path.join(self.tmp.name, "new-feat")
        self.state(n, "init")
        self.assertIn("stages", read_json(os.path.join(n, "state.json")))

    def run_writers(self, d, rnd, extra=None, session=()):
        procs = [subprocess.Popen([sys.executable, STATE, d, "set", "keys[r%d-k%d]" % (rnd, i), str(i)] + list(session), env=self.env,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for i in range(WRITERS)]
        if extra:
            extra()
        for p in procs:
            self.assertEqual(p.wait(), 0, p.stderr.read())
            p.stderr.close()

    def test_parallel_writers_lose_nothing(self):
        a = self.feature("feat-a")
        for rnd in range(ROUNDS):
            with self.subTest(round=rnd):
                self.run_writers(a, rnd)
                s = read_json(os.path.join(a, "state.json"))
                for r in range(rnd + 1):
                    for i in range(WRITERS):
                        self.assertEqual(s["keys"]["r%d-k%d" % (r, i)], i)

    def test_hook_pause_survives_parallel_writers(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        for rnd in range(ROUNDS):
            with self.subTest(round=rnd):
                self.state(a, "set", "pause", "false", "--session", "sess-A")
                self.run_writers(a, rnd, lambda: self.assertIn("pause flag set", self.hook("sess-A", "/forge pause")), ("--session", "sess-A"))
                s = read_json(os.path.join(a, "state.json"))
                self.assertTrue(s["pause"])
                self.assertEqual(len([k for k in s["keys"] if k.startswith("r%d-" % rnd)]), WRITERS)

    def test_hook_survives_corrupt_or_empty_state(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        for body in ("", '{"pause": ', "[1, 2]"):
            with self.subTest(body=body):
                with open(os.path.join(a, "state.json"), "w") as f:
                    f.write(body)
                ctx = self.hook("sess-A", "/forge pause")
                self.assertIn("forge: warning:", ctx)
                self.assertIn("forge: docs_root=", ctx)
                with open(os.path.join(a, "state.json")) as f:
                    self.assertEqual(f.read(), body)


class StatusLineTest(Base):
    def test_sessions_show_their_own_feature(self):
        a, b = self.feature("feat-a", "04-grilling"), self.feature("feat-b", "07-build")
        self.state(a, "bind", "sess-A")
        self.state(b, "bind", "sess-B")
        self.assertTrue(self.status("sess-A").startswith("feat-a · 04-grilling · CP - · 0 open Qs"))
        self.assertTrue(self.status("sess-B").startswith("feat-b · 07-build · CP - · 0 open Qs"))

    def test_status_line_never_binds(self):
        a = self.feature("feat-a")
        self.set_legacy(a)
        self.assertTrue(self.status("sess-Z").startswith("feat-a"))
        self.assertTrue(self.status("sess-Z").endswith(" · unbound"))
        self.assertFalse(os.path.exists(os.path.join(self.home, SESSIONS_DIR, "sess-Z")))
        self.assertFalse(os.path.exists(os.path.join(a, LEASE_FILE)))


if __name__ == "__main__":
    unittest.main()
