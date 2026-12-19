---
name: source-command-upgrade-ledger
description: "Run /upgrade-ledger to reconcile local reflection logs with central snapshots and report candidate outcomes, recurrences and evidence gaps."
---

# Read the upgrade ledger in Codex

Read `~/.claude/commands/upgrade-ledger.md` first. Identify the correct central checkout. For a normal reconciliation run `python "$HOME/.claude/upgrade-ledger.py" --sync`, then `python "$HOME/.claude/upgrade-ledger.py"`. The sync merges local records into per-machine snapshots. For a read-only report omit sync and identify the evidence window. Check each command's exit status and report any incomplete coverage.

Interpret counts, ambiguity, stale docket evidence, confirmations, recurrences and outstanding success signals per the shared command. Verify meaningful discrepancies from source. Separate unavailable Codex events from true zero activity. Never invent log events, alter candidate outcomes, commit, push or send a report merely because the ledger was queried.
