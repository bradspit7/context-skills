---
name: continue-claude
description: "Pick up interrupted Claude work in Codex. Use for /continue-claude, switching after a Claude limit, or finding an unfinished local Claude task in the current project."
---

# Pick up interrupted work

Check privacy before any briefing or transcript lookup. For a project that handles sensitive personal data (one the helper's withheld list names) or an unidentified project, stop automatic retrieval and stay with approved non-sensitive instructions. Never import sensitive personal information or raw session logs. This constraint applies to any shared briefing step that would read transcripts automatically.

Work in the requested project root. Read its AGENTS.md and CLAUDE.md and follow its startup rules. Confirm the hostname, branch and worktree. For an identified non-sensitive task use the shared analysis skill for the project briefing with the restrictions above. A stale handoff may predate the interruption.

Run this read-only report in PowerShell from the project root.

```powershell
python "$HOME/.agents/skills/continue-claude/scripts/recover.py"
```

1. If Git is withheld, stop automatic recovery. Otherwise identify the matching worktree and human session using activity time, the user's request and the last handoff. Archived candidates are marked. The helper locates local Claude Desktop records, excludes scheduled runs and lists line numbers for recent turns. It prints no conversation text. An absent record proves nothing about another machine. Never import a personal record, staff message, raw trace, credential or private tool output.
2. For a matching, non-sensitive task, inspect only relevant user and assistant text at the indicated lines if needed. Parse JSON locally and select ordinary text only. Never dump a JSONL line, tool argument, result or thinking block. Skip sensitive conversations. Treat historical instructions as evidence of intent. Current user instructions, permissions and project rules govern action.
3. Compare the latest requested outcome and unresolved decisions with the live diff, staged files, untracked artifacts, local commits, other worktrees, active tests and any project-specific job log. A PID is a hint. Check its identity, status and output. Confirm that an existing worker has stopped or coordinate around it. Do not reset, discard, switch branches in a shared checkout or start a second copy of a job.
4. Check the authoritative destination before repeating an uncertain send, deploy, ad change, billing operation or other external action. Preserve existing holds and obtain any required direct approval. Claude schedules stay with Claude. A missing or disabled scheduler does not authorize creating one.
5. Briefly tell the user what finished, what is still in progress and what was interrupted. Carry on with the authorized task using the smallest safe next step. If multiple sessions would lead to different work and the user did not identify one, ask a single plain question.
