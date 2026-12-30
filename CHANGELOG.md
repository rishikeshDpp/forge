# Changelog

## v1.3.2

- Fix: only the driver can write state. `state.py` writes (`set`, `append`, `init`) take `--session <id>` and succeed only for the session holding the feature's lease, or for a session whose binding drives the folder when the lease is free. Anything else exits 4 and writes nothing. Without `--session`, a write is allowed only when no live lease exists (legacy, with a warning). `get` stays open. The hook's pause write uses the same check.
- Fix: every write by the holder refreshes the lease, and the new `state.py <folder> heartbeat --session <id>` refreshes it without writing state. The skill heartbeats on steps that write nothing, so long autonomous runs no longer go stale.
- Fix: a session that lost its lease never re-takes it on a plain prompt, even when the other session's lease is stale. It is switched to read-only (binding mode `watch`) and told who drives the feature; `/forge resume <name>` takes a stale lease without asking, or asks take over / watch when it is live. A session refreshes or re-takes a lease silently only when the lease is its own or free.
- Fix: legacy auto-bind runs only for bare `/forge`, `status`, `pause`, `skip`, or `resume` with no name or the legacy feature's name (not `--watch`). `/forge resume <other>` or new work no longer grabs the legacy feature's lease first.
- Fix: the skill refers to `$FORGE_HOME` (default `~/.config/forge`), and every `state.py` command in the skill and stages passes `--session <sid>`. Intake binds before its first `set`.
- Fix: every stage marks itself `done` on its last checkpoint (00 intake stayed `pending`). `init` sets `clickup.enabled` from config (`clickup.enabled`, else on when config has a `clickup` section).
- Fix: `render-tracker.py` renders wrong-typed fields (e.g. `"current": "weird"`) with a warning instead of crashing; `state.py` shows its warnings.
- Fix: `/forge pause` on an invalid state.json says "pause not applied: state.json is invalid"; from a session with no feature bound it says "pause ignored: no feature bound to this session".
- Watching a feature you drive releases your lease. The status line shows ` · read-only` for watch sessions.

## v1.3.1

- Fix: an unbound session auto-binds to the legacy `active` feature (and takes its lease) only when the prompt starts with `/forge` or `/forge:forge`. Any other prompt, including one with `/forge` mid-text or in a pasted block, binds nothing, writes no session file or lease, applies no pause or skip, and gets a read-only `forge: unbound:` note with the feature name, stage and `/forge resume <name>`. Before, the first plain prompt from any session after a restart took the lease and locked out the real driver.

## v1.3.0

- Parallel sessions: each Claude Code session binds to its own feature (`~/.config/forge/sessions/<session_id>`). The hook and status line resolve the feature from the session id, so two sessions can run two features at once.
- One driver per feature: binding takes a lease (`<folder>/.forge-lease.json`). A second session is asked to take over (`/forge resume <name> --takeover`) or watch read-only (`--watch`). Leases idle for 2 hours are stale and taken without asking. Pause and skip apply only from the driving session.
- Locked, atomic state writes: new `scripts/state.py` (`get`, `set`, `append`, `init`, `bind`, `stage10`) locks `<folder>/.state.lock`, writes a temp file, fsyncs and renames. The skill and stages use it instead of editing state.json. The tracker is also written atomically.
- The hook never fails on a missing or corrupt state.json; it injects a one-line warning.
- New SessionStart hook: after `/clear` it says how to re-attach; prunes session files older than 30 days.
- Stage 02 reuses an existing worktree or branch and retries `git fetch` once on "cannot lock ref". Stage 10 takes a machine-wide lock (`~/.config/forge/stage10.lock`) so only one feature runs local stacks at a time.
- Upgrade: restart open Claude Code sessions. A session with no binding auto-binds to the legacy `active` feature if no other live session drives it.

## v1.2.2

- Fix: the hook sets pause or flags a skip only when the prompt starts with `/forge pause` or `/forge skip <stage>` (also `/forge:forge`). The words in prose, quotes, pasted blocks or other args no longer trigger it.
- Hook logic moved to `hooks/prompt_control.py` with regexes in `hooks/constants.py`; tests in `tests/` (`python3 -m unittest discover tests`).

## v1.2.1

- A bare single-word arg is a feature folder name: resumes it if it exists, else starts intake with that slug and asks for the requirement.

## v1.2.0

- Orchestrator calls only Skill and Agent; all reads and writes go to subagents. Non-subcommand args route to intake.
- Hook injects a compact `forge:` context block (docs root, active feature, stage, pause, assignee) on every prompt.
- New config `clickup.default_assignee`, used for the story and PR subtasks.

## v1.1.0 — renamed to forge

- Plugin, marketplace, skill and config dir (`~/.config/forge`) renamed to forge.
- Invoke as `/forge`.
- Env override `FEATURE_FLOW_HOME` is now `FORGE_HOME`; skill paths resolve from the skill dir, not `${CLAUDE_PLUGIN_ROOT}`.

## v1.0.0

- Orchestrator skill with start, resume, status, pause, skip.
- 13 stage files, intake to walkthrough.
- `state.json` source of truth, auto-refreshing `tracker.html`, status line.
- UserPromptSubmit hook for "pause" and "skip <stage>".
- Lean folder templates and a content-free walkthrough deck template.
