# forge

A Claude Code plugin that runs a feature from ticket to tested PRs as a staged, pausable pipeline. State lives in one `state.json` per feature, so any stage can resume after a crash or context clear.

## Install

```sh
claude plugin marketplace add rishikeshDpp/forge   # or a local clone path
claude plugin install forge@forge
cp config.example.json ~/.config/forge/config.json  # then edit
```

## Commands

| Command | Does |
|---|---|
| `/forge <ticket url\|doc\|text>` | Start a run |
| `/forge <folder-name>` | Resume that feature folder, or start a new one with that name |
| `/forge resume [feature]` | Continue from the last checkpoint |
| `/forge resume <feature> --takeover` | Take over a feature another session drives |
| `/forge resume <feature> --watch` | Watch a feature read-only |
| `/forge status` | Short summary + tracker path |
| `/forge pause` | Stop at the next checkpoint |
| `/forge skip <stage> [reason]` | Skip a stage |

Bare `/forge` resolves to the plugin skill; if it is ambiguous, use `/forge:forge`.

## Parallel sessions

Each Claude Code session drives its own feature, so you can run several features at once in separate sessions.

- **Binding.** Starting or resuming a feature binds the current session to it (`~/.config/forge/sessions/<session_id>`). The hook context, pause, skip and the status line all follow the session.
- **One driver per feature.** Binding takes a lease (`<folder>/.forge-lease.json`). If another live session drives the feature, forge asks: take over (`--takeover`) or watch read-only (`--watch`). Read-only sessions never write state, and pause/skip from them are ignored. A lease idle for 2 hours is stale and is taken without asking.
- **`/clear`.** Claude Code gives the session a new id, so the feature is no longer bound. Run `/forge resume <name>`; it offers takeover from the cleared session. `--resume`, `--continue` and `/compact` keep the id and the binding.
- **State writes.** All changes to `state.json` go through `scripts/state.py`, which locks the file and writes atomically, so parallel subagents never lose updates.
- **Stage 10** takes a machine-wide lock, so only one feature runs local stacks (fixed ports) at a time.
- **Upgrading from 1.2.x:** restart open sessions. The first session to run a `/forge` command auto-binds to the last active feature if nobody else drives it; plain prompts never bind (they show the feature as unbound). Other sessions run `/forge resume <name>`.

## Stages

00 intake · 01 ClickUp story · 02 scaffold (folder + worktrees) · 03 research (no round cap) · 04 grilling · 05 rewrite folder · 06 test flows (approval gate) · 07 build · 08 review · 09 PRs (chained, ≤10 non-test files) · 10 local e2e test via drisp · 11 audit (after 05, 07, 10) · 12 walkthrough.

Each stage is one file in `skills/forge/stages/`; swap or edit them freely.

## Feature folder

`README.md`, `prd-source.md`, `context.md`, `questions.md`, `decisions.md`, `plan.md`, `test-flows.md`, `audit.md`, `walkthrough/`, `state.json`, `tracker.html` (auto-refreshing view of `state.json`).

## Config

`~/.config/forge/config.json` (never committed). See `config.example.json`: docs root, GitHub owner, repos (path, type, local URL), review checklists, repo rules, skill names, ClickUp default assignee, drisp flags, PR size cap.

## Status line

`scripts/statusline.sh` prints `feature · stage · CP · open Qs` for the feature bound to the session (` · read-only` when another session drives it). Add it to your `statusLine` command, or chain it after an existing one.

## Tests

`python3 -m unittest discover tests -v`

## Credits

Stage 04 adapts the `grilling` skill from [mattpocock/skills](https://github.com/mattpocock/skills) (MIT).

## License

MIT
