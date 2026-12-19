---
name: device-handoff
description: "Wrap and push the documented project repositories for a device switch. Use only for /device-handoff or an explicit departure request. Use update-context for a local save."
---

# Departure to another machine

Read `~/.claude/skills/device-handoff/SKILL.md` each time. Use its ordered checks and reporting in Codex. A request to explain, preview or save context alone does not trigger departure. An actual device-handoff authorizes the documented repository pushes. Honor narrower user instructions, applicable deliberate holds, required checks and the single confirmation for a documented per-push side effect.

1. Run the Codex wrap at `~/.agents/skills/update-context/SKILL.md` through its local commit, then probe from the project root using `& "C:/Program Files/Git/bin/bash.exe" "$HOME/.claude/skills/device-handoff/scripts/probe-sync.sh"`. Identify this machine, the exact worktree and all documented repositories. Reconcile any changed state before acting.
2. Apply the departure transport order. Respect tracked memory and project mirror rules. For an unambiguous matching bucket, pass the probe's literal values to `python "$HOME/.claude/skills/device-handoff/scripts/bucket-sync.py" --direction departure --live "$live" --bucket "$bucket" --project "$project"`. Never bulk-copy memory or sync Codex-generated memory. Follow the shared refusals and conflict handling. Preserve both sides on ambiguity and report incomplete transport.
3. Apply the shared Step 4 push set to the current repo, every documented sibling and any outside repository this session committed into. Never push a started session’s branch. Report machine-local work, including uncommitted and ignored outputs. Check each branch, intended remote, scope, required verification and per-push side effects. Run `~/.claude/skills/device-handoff/scripts/push-hold-check.sh` with each repository path in Git Bash, joined to its authorized push with `&&`. A hold or a failed scan stops that push. Never force a push.
4. Reconcile actual local and upstream tips. Follow the shared post-push record procedure and verify each record-only fold reached its upstream. Lead with `HANDOFF INCOMPLETE` for a held or failed push. Report any unverified legs and machine-local work before claiming readiness. No shutdown or deployment is implied.
5. Launch any deferred wrap check after the authorized transport and record steps. In the central tooling repo run `python -I -B codex/wrap_verify.py start <full-final-commit-id>` for an owed quick run. Report the registration and return without waiting for the tier. A failed start, interrupted run or power-off leaves verification open for arrival. Never defer a required pre-push check.
