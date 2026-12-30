# Tests for lease-checked state writes, heartbeat, displaced sessions, legacy auto-bind rules, hook notes and the tracker.
import json, os, re, shutil, subprocess, sys, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "hooks"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from constants import EXIT_LEASED, EXIT_USAGE, LEASE_FILE, LEASE_TTL_SECONDS, SESSIONS_DIR
from test_sessions import STATE, WRITERS, Base, read_json

RENDER = os.path.join(ROOT, "scripts", "render-tracker.py")
SKILL = os.path.join(ROOT, "skills", "forge")


class GuardBase(Base):
    def lease(self, d):
        p = os.path.join(d, LEASE_FILE)
        return read_json(p) if os.path.exists(p) else None

    def raw(self, d):
        with open(os.path.join(d, "state.json")) as f:
            return f.read()

    def binding(self, sid):
        p = os.path.join(self.home, SESSIONS_DIR, sid)
        if not os.path.exists(p):
            return None
        with open(p) as f:
            return f.read().splitlines()


class WriteGuardTest(GuardBase):
    def test_non_holder_set_and_append_refused(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        before = self.raw(a)
        for args in (("set", "x", "1"), ("append", "questions", '{"id":"Q1"}'), ("set", "pause", "true")):
            with self.subTest(args=args):
                r = self.state(a, *args, "--session", "sess-B", check=False)
                self.assertEqual(r.returncode, EXIT_LEASED)
                self.assertIn("driven by session sess-A", r.stderr)
                self.assertEqual(self.raw(a), before)
        self.assertEqual(self.lease(a)["session_id"], "sess-A")

    def test_holder_write_refreshes_lease(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.age_lease(a, 3600)
        self.state(a, "set", "x", "1", "--session", "sess-A")
        self.assertEqual(read_json(os.path.join(a, "state.json"))["x"], 1)
        self.assertGreater(self.lease(a)["at"], int(time.time()) - 60)

    def test_free_lease_needs_drive_binding(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        os.unlink(os.path.join(a, LEASE_FILE))
        self.assertEqual(self.state(a, "set", "x", "1", "--session", "sess-U", check=False).returncode, EXIT_LEASED)
        self.state(a, "bind", "sess-W", "--watch")
        self.assertEqual(self.state(a, "set", "x", "1", "--session", "sess-W", check=False).returncode, EXIT_LEASED)
        self.assertIsNone(self.lease(a))
        self.state(a, "set", "x", "2", "--session", "sess-A")
        self.assertEqual(self.lease(a)["session_id"], "sess-A")
        self.assertEqual(read_json(os.path.join(a, "state.json"))["x"], 2)

    def test_no_session_refused_with_live_lease(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        before = self.raw(a)
        r = self.state(a, "set", "x", "1", check=False)
        self.assertEqual(r.returncode, EXIT_LEASED)
        self.assertEqual(self.raw(a), before)
        self.age_lease(a, LEASE_TTL_SECONDS + 60)
        r = self.state(a, "set", "x", "1")
        self.assertIn("legacy write allowed", r.stderr)

    def test_stale_lease_of_other_session_not_retaken_by_write(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.state(a, "bind", "sess-B", "--takeover")
        self.age_lease(a, LEASE_TTL_SECONDS + 60)
        r = self.state(a, "set", "x", "1", "--session", "sess-A", check=False)
        self.assertEqual(r.returncode, EXIT_LEASED)
        self.assertIn("stale", r.stderr)
        self.assertEqual(self.lease(a)["session_id"], "sess-B")

    def test_get_open_to_everyone(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.assertEqual(json.loads(self.state(a, "get", "feature", "--session", "sess-B").stdout), "feat-a")
        self.assertEqual(json.loads(self.state(a, "get", "feature").stdout), "feat-a")

    def test_bad_session_flag_is_usage_error(self):
        a = self.feature("feat-a")
        for args in (("set", "x", "1", "--session", "../x"), ("set", "x", "1", "--session")):
            with self.subTest(args=args):
                self.assertEqual(self.state(a, *args, check=False).returncode, EXIT_USAGE)

    def test_heartbeat(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A", )
        self.age_lease(a, 3600)
        before = self.raw(a)
        self.assertIn("lease refreshed", self.state(a, "heartbeat", "--session", "sess-A").stdout)
        self.assertGreater(self.lease(a)["at"], int(time.time()) - 60)
        self.assertEqual(self.raw(a), before)
        self.assertEqual(self.state(a, "heartbeat", "--session", "sess-B", check=False).returncode, EXIT_LEASED)
        self.assertEqual(self.lease(a)["session_id"], "sess-A")
        self.assertEqual(self.state(a, "heartbeat", check=False).returncode, EXIT_USAGE)

    def test_bind_and_stage10_accept_session_flag(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "--session", "sess-A")
        self.assertEqual(self.lease(a)["session_id"], "sess-A")
        self.assertIn("acquired", self.state(a, "stage10", "acquire", "--session", "sess-A").stdout)
        self.assertIn("released", self.state(a, "stage10", "release", "--session", "sess-A").stdout)

    def test_watch_rebind_releases_own_lease(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.state(a, "bind", "sess-A", "--watch")
        self.assertIsNone(self.lease(a))
        self.assertEqual(self.state(a, "set", "x", "1", "--session", "sess-A", check=False).returncode, EXIT_LEASED)

    def test_init_clickup_enabled_from_config(self):
        cases = ({"docs_root": "/x"}, {"clickup": {"default_assignee": {"name": "N", "id": 1}}},
                 {"clickup": {"enabled": False, "default_assignee": {"name": "N"}}}, {"clickup": {"enabled": True}})
        for i, (cfg, want) in enumerate(zip(cases, (False, True, False, True))):
            with self.subTest(cfg=cfg):
                with open(os.path.join(self.home, "config.json"), "w") as f:
                    json.dump(cfg, f)
                n = os.path.join(self.tmp.name, "new-%d" % i)
                self.state(n, "init", "--session", "sess-I")
                self.assertIs(read_json(os.path.join(n, "state.json"))["clickup"]["enabled"], want)

    def test_init_then_bind_then_set(self):
        n = os.path.join(self.tmp.name, "new-feat")
        self.state(n, "init", "--session", "sess-I")
        self.assertEqual(self.state(n, "set", "feature", '"new-feat"', "--session", "sess-I", check=False).returncode, EXIT_LEASED)
        self.state(n, "bind", "--session", "sess-I")
        self.state(n, "set", "feature", '"new-feat"', "set", "stages[00-intake].status", '"done"', "--session", "sess-I")
        s = read_json(os.path.join(n, "state.json"))
        self.assertEqual(s["stages"][0]["status"], "done")


class ConcurrencyTest(GuardBase):
    def spawn(self, d, sid, tag):
        return [subprocess.Popen([sys.executable, STATE, d, "set", "keys[%s-%d]" % (tag, i), str(i), "--session", sid], env=self.env,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for i in range(WRITERS)]

    def wait(self, procs):
        codes = []
        for p in procs:
            codes.append(p.wait())
            p.stderr.close()
        return codes

    def test_parallel_holder_writes_keep_everything(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.assertEqual(self.wait(self.spawn(a, "sess-A", "h")), [0] * WRITERS)
        keys = read_json(os.path.join(a, "state.json"))["keys"]
        self.assertEqual(keys, {"h-%d" % i: i for i in range(WRITERS)})
        self.assertEqual(self.lease(a)["session_id"], "sess-A")

    def test_parallel_non_holder_writes_all_refused(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        before, lease = self.raw(a), self.lease(a)
        self.assertEqual(self.wait(self.spawn(a, "sess-B", "n")), [EXIT_LEASED] * WRITERS)
        self.assertEqual(self.raw(a), before)
        self.assertEqual(self.lease(a), lease)

    def test_mixed_parallel_writers(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        hp, np_ = self.spawn(a, "sess-A", "h"), self.spawn(a, "sess-B", "n")
        self.assertEqual(self.wait(hp), [0] * WRITERS)
        self.assertEqual(self.wait(np_), [EXIT_LEASED] * WRITERS)
        keys = read_json(os.path.join(a, "state.json"))["keys"]
        self.assertEqual(sorted(keys), sorted("h-%d" % i for i in range(WRITERS)))


class DisplacedTest(GuardBase):
    def test_displaced_session_does_not_retake_stale_lease(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.state(a, "bind", "sess-B", "--takeover")
        self.age_lease(a, LEASE_TTL_SECONDS + 60)
        ctx = self.hook("sess-A", "hello")
        self.assertIn("role=read-only", ctx)
        self.assertIn("was taken by session sess-B", ctx)
        self.assertIn("/forge resume feat-a", ctx)
        self.assertEqual(self.lease(a)["session_id"], "sess-B")
        self.assertEqual(self.binding("sess-A"), [a, "watch"])
        self.assertTrue(self.status("sess-A").endswith(" · read-only"))
        ctx = self.hook("sess-A", "/forge pause")
        self.assertIn("role=read-only", ctx)
        self.assertIn("is stale: /forge resume feat-a takes it without asking", ctx)
        self.assertIn("pause ignored", ctx)
        self.assertFalse(self.paused(a))
        self.assertEqual(self.lease(a)["session_id"], "sess-B")
        self.state(a, "bind", "sess-A")
        self.assertEqual(self.lease(a)["session_id"], "sess-A")
        self.assertIn("role=driver", self.hook("sess-A", "hello"))

    def test_displaced_session_with_live_lease_asks(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.state(a, "bind", "sess-B", "--takeover")
        ctx = self.hook("sess-A", "hello")
        self.assertIn("take over (/forge resume feat-a --takeover) or watch read-only", ctx)
        self.assertEqual(self.binding("sess-A"), [a, "watch"])
        self.assertEqual(self.state(a, "bind", "sess-A", check=False).returncode, EXIT_LEASED)
        self.state(a, "bind", "sess-A", "--takeover")
        self.assertIn("role=driver", self.hook("sess-A"))

    def test_own_stale_lease_refreshed_on_prompt(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        self.age_lease(a, LEASE_TTL_SECONDS + 60)
        self.assertIn("role=driver", self.hook("sess-A"))
        self.assertGreater(self.lease(a)["at"], int(time.time()) - 60)

    def test_missing_lease_taken_by_drive_binding_on_prompt(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        os.unlink(os.path.join(a, LEASE_FILE))
        self.assertIn("role=driver", self.hook("sess-A"))
        self.assertEqual(self.lease(a)["session_id"], "sess-A")


class AutoBindTest(GuardBase):
    def test_refused_resume_leaves_no_stray_lease(self):
        a, b = self.feature("feat-a"), self.feature("feat-b")
        self.state(b, "bind", "sess-B")
        self.set_legacy(a)
        ctx = self.hook("sess-X", "/forge resume feat-b")
        self.assertIn("not auto-bound", ctx)
        self.assertIsNone(self.binding("sess-X"))
        self.assertIsNone(self.lease(a))
        self.assertEqual(self.state(b, "bind", "sess-X", check=False).returncode, EXIT_LEASED)
        self.assertIsNone(self.binding("sess-X"))
        self.assertIsNone(self.lease(a))
        self.assertEqual(self.lease(b)["session_id"], "sess-B")

    def test_auto_bind_subcommand_rules(self):
        a = self.feature("feat-a")
        self.set_legacy(a)
        yes = ["/forge", "/forge status", "/forge pause", "/forge skip 05 why", "/forge resume", "/forge resume feat-a",
               "/forge resume feat-a --takeover", "/forge:forge STATUS"]
        no = ["/forge resume --watch", "/forge resume feat-a --watch", "/forge resume feat-b", "/forge resume --takeover feat-b", "/forge feat-b", "/forge https://app.clickup.com/t/abc",
              "/forge build the export flow", "/forge new-feature", "/forge\nbuild the export flow"]
        for i, prompt in enumerate(yes + no):
            with self.subTest(prompt=prompt):
                sid = "sess-%d" % i
                self.hook(sid, prompt)
                if prompt in yes:
                    self.assertEqual(self.binding(sid)[0], a)
                    self.assertEqual(self.lease(a)["session_id"], sid)
                    os.unlink(os.path.join(a, LEASE_FILE))
                    self.state(a, "set", "pause", "false")
                else:
                    self.assertIsNone(self.binding(sid))
                    self.assertIsNone(self.lease(a))
                    self.assertFalse(self.paused(a))


class NotesTest(GuardBase):
    def test_corrupt_state_pause_note(self):
        a = self.feature("feat-a")
        self.state(a, "bind", "sess-A")
        with open(os.path.join(a, "state.json"), "w") as f:
            f.write('{"pause": ')
        ctx = self.hook("sess-A", "/forge pause")
        self.assertIn("pause not applied: state.json is invalid", ctx)
        self.assertNotIn("pause not applied", self.hook("sess-A", "hello"))

    def test_unbound_pause_note(self):
        a = self.feature("feat-a")
        self.assertIn("pause ignored: no feature bound to this session", self.hook("sess-X", "/forge pause"))
        self.state(a, "bind", "sess-A")
        self.set_legacy(a)
        ctx = self.hook("sess-Y", "/forge pause")
        self.assertIn("pause ignored: no feature bound to this session", ctx)
        self.assertFalse(self.paused(a))
        self.assertNotIn("pause ignored", self.hook("sess-Z", "/forge status"))


class TrackerTest(GuardBase):
    def test_render_tolerates_bad_types(self):
        a = self.feature("feat-a")
        bad = {"feature": "feat-a", "current": "weird", "clickup": "x", "stages": [{"id": "00-intake", "checkpoints": "x"}, "junk"],
               "questions": {"Q1": 1}, "decisions": "x", "prs": [1], "tests": ["TF-A.1"], "audits": [{"point": 1, "prd_not_built": "one"}]}
        with open(os.path.join(a, "state.json"), "w") as f:
            json.dump(bad, f)
        r = subprocess.run([sys.executable, RENDER, a], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("warning", r.stderr)
        with open(os.path.join(a, "tracker.html")) as f:
            self.assertIn("00-intake", f.read())
        self.state(a, "bind", "sess-A")
        r = self.state(a, "set", "current", '"weird"', "--session", "sess-A")
        self.assertIn("current is str", r.stderr)
        self.assertNotIn("not rendered", r.stderr)


class DocsTest(unittest.TestCase):
    def docs(self):
        files = [os.path.join(SKILL, "SKILL.md")] + [os.path.join(SKILL, "stages", n) for n in sorted(os.listdir(os.path.join(SKILL, "stages")))]
        for p in files:
            with open(p) as f:
                yield os.path.basename(p), f.read()

    def test_every_state_command_passes_session(self):
        n = 0
        for name, text in self.docs():
            for cmd in re.findall(r"`(<state> <folder> [^`]*)`", text):
                n += 1
                with self.subTest(doc=name, cmd=cmd):
                    self.assertIn("--session <sid>", cmd)
        self.assertGreater(n, 15)

    def test_no_hardcoded_forge_home(self):
        for name, text in self.docs():
            with self.subTest(doc=name):
                self.assertEqual(text.count("~/.config/forge"), 1 if name == "SKILL.md" else 0)
                self.assertNotIn("<session_id>", text)

    def test_stages_mark_done(self):
        docs = dict(self.docs())
        self.assertIn("""set 'stages[00-intake].status' '"done"'""", docs["00-intake.md"])
        self.assertIn("call for its last checkpoint also sets it to `\"done\"`", docs["SKILL.md"])
        self.assertIn("heartbeat --session <sid>", docs["SKILL.md"])


if __name__ == "__main__":
    unittest.main()
