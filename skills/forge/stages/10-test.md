# 10 Test

Local only. drisp cannot pass login/OTP screens headlessly, so the target env must be local with an OTP bypass. Never point it at a shared or production env.

0. **CP 10.0** Local stacks use fixed ports, so one feature runs this stage at a time per machine. Take the lock: `<state> <folder> stage10 acquire --session <sid>`. Exit 5 means another feature holds it: tell the user which feature and session hold it, and wait or ask. Release it when the stage ends or stops: `<state> <folder> stage10 release --session <sid>`. A lock idle for 6 hours is stale and is taken.
1. **CP 10.1** Per repo, check out the LAST branch of its PR chain in its worktree (one branch per repo). Start the local stack; get the app URL from `repos.<name>.local_url`.
2. **CP 10.2** In a background subagent, per frontend:
   ```
   <drisp.bin> exec "<prompt>" --workflow=<drisp.workflow> <drisp.flags> \
     --timeout-ms=<drisp.timeout_ms> --output-last-message <folder>/walkthrough/drisp-<repo>.md \
     --project-dir <worktree>
   ```
   The prompt lists the URL and each TF id with its arrow chain, and asks for one pass/fail line per TF id plus a screenshot per step. Exit codes: 0 ok, 2 usage, 3 bootstrap, 4 runtime, 5 non-interactive policy, 6 timeout, 7 output write. Outputs: `e2e-plan/*`, `test-cases/*`, Playwright specs.
3. **CP 10.3** Record each: `<state> <folder> set 'tests[<TF>]' '{"status":"pass|fail","note":"…"}' --session <sid>`. Long drisp runs: heartbeat (SKILL.md) while waiting.
4. **CP 10.4** On a failure: fix in the PR branch that owns the file; carry it up the chain with plain merges (no rebase); push normally; retest. Loop until every TF passes.
5. **CP 10.5** Run audit #3 (`11-audit.md`), then release the stage-10 lock.
