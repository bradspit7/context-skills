---
name: execute-plan
description: "Execute an approved written plan, especially for coupled or sequential tasks. Use for /execute-plan or a request to implement a plan. Route independent work to orchestrate."
---

# Execute a plan in Codex

Read and follow the current `~/.claude/skills/execute-plan/SKILL.md` in full on every run. Read the plan, check the spec and run Step 1 in the intended checkout before task 1. In PowerShell, with the plan path in `$plan`, run

```powershell
python "$HOME/.claude/skills/execute-plan/scripts/plan-preflight.py" "$plan"
```

- A stale path, command or revision means a stale plan: stop and surface the preflight report before executing, unless the plan shows that line was misread. Distinguish an unreadable plan from a readable plan with nothing parsed. Only the latter takes the shared manual-check fallback. Measure behavioral premises separately and investigate remaining gaps when a premise fails.
- Use the same plan revision for block placement and verification. For helpers, freeze the plan before dispatch and give each one the same frozen file and its task text. Use Codex orchestrate for independent work. Apply Step 2's exact block placement for both new and existing files. Set `$frozen` to the stable plan copy and use `python "$HOME/.claude/skills/execute-plan/scripts/plan-blocks.py" index "$frozen"` and the documented operation. After building, run `python "$HOME/.claude/skills/execute-plan/scripts/plan-blocks.py" check "$frozen" "$built"` with `$built` set to the actual output file or folder. Explain every unmatched block.
- Keep the plan's checkboxes and deviations current, verify each task before marking it complete, and retain the mandatory write-path review. Apply the current project review requirements. On the second failure on the same step, use systematic debugging and a separate read-only Codex investigator in parallel where available. Give it the shared reproduction brief and test its explanation. Report unavailable help. Never launch a nested paid call by copying Claude's command.
- Keep the shared stop conditions and integrated verification. Use available Codex equivalents for the closing steps. A plan alone grants no permission to send, publish or push.
