---
name: orchestrate
description: "Coordinate independent tasks, large reads, audits, reviews or parallel plans in Codex. Use for /orchestrate or work that benefits from multiple independent agents."
---

# Coordinate work from Codex

Read and follow the current `~/.claude/skills/orchestrate/SKILL.md` and `~/.claude/skills/orchestrate/helper-brief.md` in full at dispatch. Keep their prompt, evidence, review and integration requirements. Translate the harness operations below. Delegation carries only the original scope and permissions.

1. For a written plan, perform Codex execute-plan Step 1 first and use the same frozen plan for helpers. Check read/write dependencies as well as overlapping file sets. Serialize dependent tasks or isolate them under the active checkout rules. Name absolute output locations, record repository state before and after, and account for unexpected and ignored outputs.
2. Use Codex collaboration tools and available roles within their actual limits. Give each helper a complete brief even when context is inherited. Tell writers they share the checkout and must preserve others' edits. Use Codex's worktree location and attachment rules. Keep user decisions with the main thread. Do not copy Claude-only model settings, launch nested external agents or assume the Workflow tool exists. The shared `Route: Claude -- <reason>` line and the Codex-helper routing govern Claude's dispatches only: Codex reads with its own helpers and never calls `codex-ask.py`.
3. Keep independent reviews read-only. For Recipe 2, use fresh reviewers for spec compliance before code quality, considering the whole task from its recorded base. Recheck fixes. Resolve each `CANNOT_VERIFY_FROM_DIFF` with direct evidence or report the gap. Retain project requirements for a separate reviewer or harness.
4. For long shell jobs retain the session identifier, collect the actual exit status and check the runner's verdict. Do not assume a Claude completion notification will wake a Codex turn. Use native waits and follow-ups. Only for an existing Claude Workflow run, `python "$HOME/.claude/skills/orchestrate/scripts/task-output.py" --list` locates it. Verify its identity before extraction. This helper cannot read Codex tasks.
5. Verify returned claims and missing coverage, then run the shared integration checks yourself. Report what completed, what remains open and any unavailable independent checks.
