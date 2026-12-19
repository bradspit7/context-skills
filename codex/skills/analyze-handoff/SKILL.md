---
name: analyze-handoff
description: "Give a slim Codex pickup summary from a fresh handoff. Use for /analyze-handoff, /handoff, quick resume, where was I, or the same-day path of analyze-context."
---

# Quick pickup

Read `~/.claude/skills/analyze-handoff/SKILL.md` now for document precedence, stale checks, read limits and the summary contract. Use the current Codex thread and project instructions. Skip unavailable Claude app actions.

Identify this machine with `hostname`. Apply the shared 8 hours freshness boundary to the selected pickup doc. If the stamped branch differs, stop the slim path and escalate. Use `~/.agents/skills/analyze-context/SKILL.md` in full-briefing mode for the shared Step 3 and Fail modes escalation conditions, including a disputed summary. A thin summary alone never triggers escalation. For an unreachable handoff commit, stop and resolve the authoritative worktree with the user. Never switch branches on a guess.

When called from analyze-context reuse its currency, rulings and follow-up output. Standalone, stay local without fetching or pulling unless requested. In the project root run the shared probes from PowerShell.

```powershell
& "C:/Program Files/Git/bin/bash.exe" "$HOME/.claude/skills/analyze-context/scripts/rulings-line.sh"
python "$HOME/.claude/skills/analyze-context/scripts/followups.py" due
```

Read the pickup and, when needed, its separate open docket within the shared limits. Keep every open row’s ID and status, all later commits, the unread count, dated rulings and mandatory header evidence. Follow shared Step 4 for the summary. For a pending wrap, use the read-only verification check in the Codex analyze-context adapter even on a standalone pickup. Do not run its currency gate or start a tier on this slim path. Check this project’s due evidence read-only, naming other projects only. Stop after the briefing unless the user also requested work.
