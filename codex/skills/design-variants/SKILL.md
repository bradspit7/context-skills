---
name: design-variants
description: "Build isolated visual alternatives for comparison, then apply the selected design and verify it. Use for /design-variants or a request to choose among visual directions."
---

# Compare visual designs in Codex

Read and follow `~/.claude/skills/design-variants/SKILL.md` and `~/.claude/skills/design-variants/references/taste-rubric.md` before building. Use their current scope, count, frozen baseline, quality, selection and cleanup rules. Apply the following Codex adaptations.

- Build isolated candidates directly. Use the approved Codex worktree location for checkouts. Do not launch another Codex bridge. Reserve `codex_call` and its outcome for a real call ID. Attribute direct work accurately. Keep the original first, including uncommitted edits, deletions and renames.
- Only for a stacked page that inlines variants, run `& "C:/Program Files/Git/bin/bash.exe" "$HOME/.claude/skills/design-variants/references/check-harness-scripts.sh" "$stackedPage"` and resolve failures. The generated picker has its own scripts. Follow the shared live comparison checks with `compare-choices.py` for web pages or `compare-images.py` for images.
- Use a persistent local server for the user. In PowerShell pass `--owner "$env:CODEX_THREAD_ID"` with the current nonblank thread ID. Give the user the printed comparison URL only after the page answers. Open only the REVIEW link yourself. If persistent serving or thread binding is unavailable, provide labeled screenshots and disclose the limitation.
- Stop for the user's choice. Codex cannot assume a Claude hook delivered it. Check `python "$HOME/.claude/compare-choices.py" picks "$manifest"` against this round's actual manifest, including the generated image manifest where applicable. Honor the user's explicit selection or mix. Do not act on stale, conflicting or missing choices.
- Recheck both committed and uncommitted changes against the pin or dirty snapshot. Apply only the selected work. Inspect fresh renders of the actual target on desktop and mobile, strip labels and test interaction safely. Use test fixtures for submissions unless a live action is authorized. Preserve required independent reviews and report any unavailable check. Applying a choice grants no push, deployment or publication authority.
