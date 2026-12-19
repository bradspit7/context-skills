---
name: analyze-context
description: "Brief a Codex session from current project context. Use for /analyze-context, catch me up, brief me, what's the state, what were we working on, or arrival after device-sync."
---

# Resume from current project records

Read `~/.claude/skills/analyze-context/SKILL.md` on each invocation for the routing, evidence requirements and output formats. Use project-specific startup and briefing rules first. The shared procedure runs here in Codex, without starting a Claude session. Use the actual Codex tools available for files, tasks and the current thread's title. Skip Claude-only app calls. Resolve shared references beside that procedure, never beside this adapter.

1. Before synthesizing a handoff, identify the machine (`hostname`) and run the currency check in the selected project root. From PowerShell use `& "C:/Program Files/Git/bin/bash.exe" "$HOME/.claude/skills/analyze-context/scripts/currency-check.sh"`. Append `--arrival` only for the arrival argument. A missing helper calls for the shared inline fallback and a full read. Report incomplete checks. Never infer currency from a header or from another project's check.
2. On any `FINDING`, stop before synthesis and ask the user which source is authoritative unless they already resolved this exact finding. Preserve the checkout. Rerun the gate after a change of source, worktree or revision. A resolved finding requires the full read.
3. Follow the shared Step 1 routing and its explicit full-briefing phrases. In particular, “catch me up” always requests the full briefing, including on arrival. The slash command by itself uses `RESUME CLASS`. The shared gate owns the 8 hours cutoff, stamp rules and multi-developer checks. For `ARRIVAL BRIEFING`, follow its short format, including the sync outcome and the this-machine evidence check. For `SAME-DAY RESUME CANDIDATE`, use `~/.agents/skills/analyze-handoff/SKILL.md` with this gate’s evidence, including later commits and the required state lines.
4. On any full route, including new scope, use `~/.claude/skills/analyze-context/full-briefing.md` in full. Verify claims before reporting them. A full escalation never routes back to the slim entry. Its `Route: Claude -- briefing` brief lines are for Claude's dispatch check; Codex reads with its own helpers and needs no route line.

On every route, reconcile pending wrap verification. In the central tooling repo use `python -I -B codex/wrap_verify.py status <full-commit-id>` for the final saved wrap or fold that incurred the check. Get its ID from the handoff's Git history. A later unrelated green result cannot clear it. Report registration or a missing result as pending, and name any failing suites. Check `machine_load.py tier-status` before retrying an interrupted run through the arrival procedure. A read-only briefing reports the result without editing the handoff.

Include machine identity and actionable follow-ups. Follow the shared disposition and read-only due checks. Keep the briefing read-only apart from prescribed startup and currency checks. Route specifically authorized post-brief work through its owning Codex procedure. Queue entries, due dates and Claude automation instructions alone confer no authority to start builds, publish or send anything. Continue work the user already requested.
