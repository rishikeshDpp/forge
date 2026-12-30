---
name: forge
description: Staged, pausable feature pipeline from ticket to tested PRs. Use for "/forge <ticket|doc|text>", "/forge resume|status|pause|skip <stage> [reason]", or when the user starts a feature end to end.
argument-hint: "<ticket url|doc|text> | <folder-name> | resume [feature] [--takeover|--watch] | status | pause | skip <stage> [reason]"
---

# /forge

Runs the stages in `<skill>/stages/` in order. One file per stage; read a stage file only when entering it.

## Setup
- Paths: `<skill>` is this skill's base directory. Repo root: `<root>` = `$(realpath <skill>)/../..`.
- Forge home: `$FORGE_HOME` (default `~/.config/forge`). Config: `$FORGE_HOME/config.json` (shape: `<root>/config.example.json`). Read from injected context; `forge: no config` means ask the user to copy and fill it; stop.
- Feature folder: `<docs_root>/<feature>/`.
- `<state>` means `python3 "<root>/scripts/state.py"`. `<sid>` is the id from the injected `forge: session=<id>` line; pass it in every subagent brief that runs `<state>`.
- Source of truth: `<folder>/state.json` (shape: `templates/state.json`). Never Write/Edit state.json directly; every change goes through `<state>`, which locks, writes atomically and re-renders the tracker:
  - `<state> <folder> set <path> <json> [set|append <path> <json> ...] --session <sid>` (all ops in one call are one atomic update)
  - `<state> <folder> append <path> <json> --session <sid>` · `<state> <folder> get [path] --session <sid>` · `<state> <folder> init --session <sid>` (new folder from the template) · `<state> <folder> heartbeat --session <sid>` (refreshes the lease, writes nothing)
  - `<path>`: dotted keys; `[x]` is a key with dots, or a list item by index or `id`: `current.checkpoint`, `stages[04-grilling].status`, `questions[Q1.2].answer`, `tests[TF-A.1]`. `<json>` is JSON: quote strings, e.g. `'"done"'`. Single-quote any path with `[` so the shell does not glob it.
  - Exit 3 means state.json is missing or corrupt: report it, never recreate it by hand.
  - Exit 4 on a write means this session does not drive the feature (another session holds the lease, or it is not bound): nothing was written. Stop writing, tell the user who drives it, and offer `/forge resume <name>` (with `--takeover` if the lease is live).

## Sessions: one driver per feature
- Each Claude Code session binds to one feature. Injected context gives `forge: session=<id>`, `forge: active=<folder>` and `forge: role=driver|read-only`. Pass `<sid>` and the folder in every subagent brief that binds or writes state.
- Bind (start, resume): `<state> <folder> bind --session <sid>` takes the feature's lease (`<folder>/.forge-lease.json`). Exit 4 means another live session drives it: ask the user one question, "take over or watch read-only?", then rerun with `--takeover` or `--watch`. A lease idle for 2 hours is stale and is taken without asking.
- Only the lease holder can write state; every write by it refreshes the lease. A session that lost the lease is switched to read-only and gets it back only through `/forge resume <name>`.
- Read-only sessions (`role=read-only`) answer questions only: no state writes, no stages, no pause or skip.
- `forge: no feature bound to this session` or `forge: unbound: ...` means run `/forge resume <name>` (or start a feature). After `/clear` the session id changes, so resume offers takeover from the cleared session.
- Never write `$FORGE_HOME/active` or `$FORGE_HOME/sessions/*` by hand; `bind` maintains them.
- Starting or resuming `/forge` is the user's approval to write that feature's folder for the run.

## Subcommands
- `<input>`: a link (ClickUp URL/id, doc URL, file path) or requirement text (more than one word). Start at `00-intake`.
- `<name>`: a single word/slug, no link, not a subcommand below, is a feature folder name. The bootstrap subagent (or injected context) checks `<docs_root>/<name>/`: exists → same as `resume <name>`; missing → start `00-intake` with `<name>` as the preset slug.
- `resume [feature] [--takeover|--watch]`: a subagent matches the folder, runs `<state> <folder> bind --session <sid> [flag]`, then (driver only) `<state> <folder> set pause false --session <sid>`, and returns a summary; continue at `current.stage`/`current.checkpoint`. On exit 4 ask "take over or watch read-only?".
- `status`: answer from injected context; if more is needed, one subagent summarises state.json in 5 lines with the tracker path.
- `pause`: the hook sets `pause: true` for the driver session's feature; stop at the next checkpoint. Read-only sessions are told it was ignored.
- `skip <stage> [reason]`: `<state> <folder> set 'stages[<stage>].status' '"skipped"' set 'stages[<stage>].reason' '"<reason>"' --session <sid>`. The hook flags it only when the prompt starts with `/forge skip <stage>` and names the folder.

## Main thread rules
- Main thread does product Q&A only. Its only tool calls are Skill and Agent. Every lookup, edit, build, test, PR or ClickUp action runs in a subagent with a full brief (goal, paths, config values, what is ruled out, output wanted). Run independent subagents in parallel, always.
- Never read config, session bindings, state.json, `pause`, folder matches or args inline. Use the hook-injected `forge:` context block, or one quick bootstrap subagent returning at most 5 lines.
- Relay results short, organised, in product language. State a subagent claim as fact only if it says it read or ran it; otherwise label it unverified.
- Never ask the user a fact a subagent can look up.

## Checkpoints and pause
- Each stage lists small checkpoints. After each: one `<state>` call updates `current`, the stage's `checkpoints[]` and results, e.g. `<state> <folder> set current '{"stage":"07-build","checkpoint":"07.2"}' append 'stages[07-build].checkpoints' '{"id":"07.2","done":true}' --session <sid>`; then update the folder files. A cleared context loses nothing.
- Stage status: the first checkpoint call of a stage also sets `stages[<id>].status` to `"running"`; the call for its last checkpoint also sets it to `"done"`, e.g. `... set 'stages[00-intake].status' '"done"' --session <sid>`. Every stage, including 00 and the ones with no state writes of their own.
- Heartbeat: every write refreshes the lease. Before each step that writes no state (long builds, tests, subagent waits), run `<state> <folder> heartbeat --session <sid>` so the lease (2-hour TTL) stays live.
- Before each step, check `pause` from injected context or the last subagent's report. If true: a subagent writes state; report where it stopped, end the turn.
- After grilling (stage 04) ends, run every later stage without stopping for the user, except the test-flow approval gate (06) and pauses.

## Git and safety
- Branches: `<type>/CU-<id>-<slug>`; with ClickUp off: `<type>/<slug>`. Worktrees off latest `origin/<default_branch>`.
- Before test-flow approval: no commit, push or PR without the user's explicit yes.
- After approval: commit, plain push and PR creation on this feature's own branches proceed only if the user's own instructions pre-approve them; otherwise ask.
- Never merge, label, close, force-push, rebase or bypass hooks. Never touch shared or production environments; tests run locally only.
- No `Co-Authored-By` lines.

## Stages
`00-intake` → `01-clickup-story` → `02-scaffold` → `03-research` → `04-grilling` → `05-rewrite-folder` → `06-test-flows` → `07-build` → `08-review` → `09-prs` → `10-test` → `12-walkthrough`. `11-audit` runs after 05, 07 and 10.

Templates (under `<skill>`): `templates/folder/` (folder files incl. test-flow and audit formats), `templates/state.json`, `templates/walkthrough.html`.
