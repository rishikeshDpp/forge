# Tests for hooks/prompt-control.sh: pause/skip fire only on an explicit /forge subcommand.
import json, os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "prompt-control.sh")
STAGES = ["00-intake", "04-grilling", "05-rewrite-folder", "07-build"]

PAUSE_YES = ["/forge pause", "/forge:forge pause", "  /forge pause", "/forge pause please"]
SKIP_YES = ["/forge skip 05-rewrite-folder reason", "/forge:forge skip 05-rewrite-folder not needed", "/forge skip 05"]
NEGATIVE = [
    "the word pause causes the pause, it's a bug",
    "it got paused",
    "should we skip 05-rewrite-folder?",
    "skip 05",
    "/forge resume pause",
    "/forge resume skip 05",
    "here is the log:\n/forge pause\n/forge skip 05-rewrite-folder x",
    'bug report <pasted_content lines="3">/forge pause and skip 05-rewrite-folder</pasted_content>',
    '<pasted_content lines="1">/forge pause</pasted_content>',
    '<pasted_content lines="1">/forge skip 05-rewrite-folder</pasted_content>',
    "/forgepause",
]


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def read_json(path):
    with open(path) as f:
        return json.load(f)


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        home, feat = os.path.join(self.tmp.name, "home"), os.path.join(self.tmp.name, "feat")
        os.makedirs(home)
        os.makedirs(feat)
        self.home, self.state = home, os.path.join(feat, "state.json")
        write(os.path.join(home, "config.json"), json.dumps({"docs_root": self.tmp.name}))
        write(os.path.join(home, "active"), feat + "\n")
        self.reset_state()

    def reset_state(self):
        write(self.state, json.dumps({"pause": False, "current": {"stage": "04-grilling"}, "stages": [{"id": s} for s in STAGES]}))

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, prompt):
        env = dict(os.environ, FORGE_HOME=self.home)
        r = subprocess.run(["sh", HOOK], input=json.dumps({"prompt": prompt}), capture_output=True, text=True, env=env, check=True)
        ctx = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
        return ctx, read_json(self.state)["pause"]

    def test_pause_fires(self):
        for p in PAUSE_YES:
            with self.subTest(p=p):
                self.reset_state()
                ctx, paused = self.run_hook(p)
                self.assertTrue(paused)
                self.assertIn("pause flag set", ctx)

    def test_skip_fires(self):
        for p in SKIP_YES:
            with self.subTest(p=p):
                ctx, paused = self.run_hook(p)
                self.assertIn("skip stage 05-rewrite-folder", ctx)
                self.assertFalse(paused)

    def test_no_trigger(self):
        for p in NEGATIVE:
            with self.subTest(p=p):
                ctx, paused = self.run_hook(p)
                self.assertFalse(paused)
                self.assertNotIn("pause flag set", ctx)
                self.assertNotIn("skip stage", ctx)

    def test_unknown_stage_not_flagged(self):
        ctx, _ = self.run_hook("/forge skip nonsense")
        self.assertNotIn("skip stage", ctx)


if __name__ == "__main__":
    unittest.main()
