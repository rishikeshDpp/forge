# 01 ClickUp story

If the user says "no clickup" at any point: `<state> <folder> set clickup.enabled false set 'stages[01-clickup-story].status' '"skipped"' --session <sid>`, skip this stage and all later ClickUp work, use branches `<type>/<slug>` (CI may flag the missing id; accepted).

1. **CP 01.1** Story already given at intake: reuse it. Otherwise a subagent creates a user story via the `skills.clickup` skill from `prd-source.md`.
2. **CP 01.2** Subagent assigns `clickup.default_assignee` from config (or whoever the user names this run); sets status "in progress". Record via `<state> <folder> set clickup.story '"<id>"' set clickup.story_url '"<url>"' --session <sid>` (this is the last checkpoint: also mark the stage done, see SKILL.md).
