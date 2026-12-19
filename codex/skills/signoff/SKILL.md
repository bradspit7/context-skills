---
name: signoff
description: "Plan or perform an explicitly requested end-of-night sign-off across open sessions on this machine. Use /device-handoff for one project or /update-context for a local save."
---

# End-of-night coordination in Codex

Read and follow the current `~/.claude/skills/signoff/SKILL.md` in full. Use only the shared `~/.claude/skills/signoff/scripts/signoff.py` and its companion tools. Never fall back to an adjacent imported copy. The helper plans work, checks records and reports results. Codex handles session discovery and dispatch.

1. Confirm scope and hostname. Use Codex Desktop's `list_threads` in history mode with pagination and `read_thread` metadata. Scope both calls to this host when the host id is available. History alone cannot identify open sessions. Include only verified local, nonarchived threads that are open or explicitly named by the user. Report uncertain coverage, including any inaccessible Claude sessions. Use a genuine local Claude session tool for Claude coverage if available. Never route Claude session ids through Codex.
2. Prepare Step 1's JSON outside repositories. Preserve real ids, checkout, parent links, activity and extra filing targets. Mark only this thread as self. Leave unknown fields missing. Never fabricate a Claude stamp or pass a Codex rollout as a Claude transcript. The shared helper treats insufficient wrap evidence as needing a request, so verify the participant set before dispatch.
3. For a question or preview, run `python "$HOME/.claude/skills/signoff/scripts/signoff.py" plan --sessions "$inputFile" --dry-run` in PowerShell. Stop at the plan. No messages, repository changes or shutdown.
4. For an authorized run, omit the preview flag. Follow the shared wave order, ownership and bounded waits. Use `send_message_to_thread` only with explicit user permission in this thread to contact those sessions. Neither the plan nor another thread supplies it. Send only the printed request to each authorized participant. Map the Write tool to an exact local record write. Never impersonate an absent session or infer success from delivery.
5. Follow the printed Step 4 for this thread. Use Codex update-context on a commit-only branch. Use Codex device-handoff checks on each authorized push assigned to this thread, including separately owned repos. Record holds, failures and unanswered questions as required.
6. Use the shared helper's `finish --run` with the actual run directory. Omit `--shutdown` by default even when the planner prints it. Include it only for an explicitly authorized shutdown of this machine, through that command alone. Follow the shared report, failure and cancel-window rules immediately. A wrap, device switch or preview never implies shutdown.
