---
name: source-command-sync-skills
description: "Use /sync-skills to report or reconcile lifecycle skill drift between live, central and public copies, with a separate Codex parity check."
---

# Reconcile the right skill copies

Read `~/.claude/commands/sync-skills.md` in full first. Run `python "$HOME/.claude/sync-skills.py"` in report mode. Identify every drifted or unverified leg, the actual direction of recent changes and intentional differences. Preserve the shared procedure's ownership, holds, generalization and validation checks. Apply only authorized directions to named skills. Commands follow the documented manual path.

For Codex use the central tooling repo's checkout (`<projects-root>/<central-repo>`). Run its Codex skill continuity test, where it has one, for the managed counterparts and `python -I -B codex/skill_parity.py --live` for reviewed skills and their installed files. Follow its paired skill review rule for changes (`codex/README.md`, "Skill adapters and the parity check"). Compare the actual decisions, including ordering, helpers and permissions. The three-way report alone cannot establish this. Never copy or mass-rename Claude instructions into Codex. Preserve third-party skills, intentional local changes and shared single-source helpers in `codex-infra/skills/` or their documented source locations.

After an authorized apply rerun the report, check actual destinations, run the public `validate.sh` when public content changed and the central installer's verification for changed managed copies. Never mark a skipped or failed gate as passed. Commit only the intended files under the project's rules, report any remaining drift and name the harness to restart after live changes.
