# Changelog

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
