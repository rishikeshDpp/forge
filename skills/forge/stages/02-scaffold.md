# 02 Scaffold

1. **CP 02.1** A subagent creates the folder from `templates/folder/`:
   - `README.md`: status + next step. The only index.
   - `context.md`: requirements + verified code facts (`path:line`, no pasted code).
   - `questions.md`: live numbered question tree.
   - `decisions.md`: append-only, one line each, linked to its Q id.
   - `plan.md`, `test-flows.md`, `audit.md`, `walkthrough/`, `prd-source.md`. `state.json` already exists (00); never overwrite it.
   One fact lives in one file; link, don't copy.
2. **CP 02.2** Subagent picks the repos touched (from `config.repos` + the PRD). Per repo, next to the repo:
   - `git fetch origin`; if it fails with "cannot lock ref" (another session fetching), wait a few seconds and retry once.
   - If worktree `<repo>-<feature>` already exists (`git worktree list`), reuse it. Else if `<branch>` exists, `git worktree add <repo>-<feature> <branch>`. Else `git worktree add <repo>-<feature> -b <branch> origin/<default_branch>`.
   - Record each: `<state> <folder> append repos '{"name":"<repo>","worktree":"<path>","branch":"<branch>"}' --session <sid>`.
