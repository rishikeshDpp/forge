# 00 Intake

Input: ClickUp ticket URL, doc path/URL, or pasted text. Or a preset folder name only: first ask the user for the requirement (ticket link, doc or text).

1. **CP 00.1** Subagent fetches the input (ClickUp via the configured skill/tools; docs read in full). Pasted text is used as-is.
2. **CP 00.2** Use the preset folder name as the `feature` slug if given; otherwise pick a short kebab-case slug and confirm it with the user in one line.
3. **CP 00.3** A subagent (given `<sid>`) runs `<state> <folder> init --session <sid>` (sets `clickup.enabled` from config: `clickup.enabled` if present, else on when config has a `clickup` section), binds with `<state> <folder> bind --session <sid>`, then in one call `<state> <folder> set feature '"<slug>"' set title '"<title>"' set source '"<source>"' set current '{"stage":"00-intake","checkpoint":"00.3"}' append 'stages[00-intake].checkpoints' '{"id":"00.3","done":true}' set 'stages[00-intake].status' '"done"' --session <sid>` (ticket input: also `set clickup.story '"<id>"'`; 01 then reuses it), and saves the raw input verbatim as `prd-source.md` (the PRD; never edited later). Bind must come before any `set`: writes need the lease.
