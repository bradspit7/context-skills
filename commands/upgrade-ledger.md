---
description: "Sync and report the upgrade-reflection fires-to-outcome ledger (rubber-stamp metric, filed-candidate states, threshold-tuning data)"
---

Run the upgrade-reflection ledger reconciliation (the response side of the nudge loop):

1. **Sync:** `python ~/.claude/upgrade-ledger.py --sync` — merge this machine's live fire/response logs into the central tooling repo's per-machine snapshots (`upgrade-loop/ledger/`). The repo is `$UPGRADE_LEDGER_REPO` (default `~/projects/central-tooling`; pass `--repo` otherwise). Sync is merge-union and never shrinks history.
2. **Report:** `python ~/.claude/upgrade-ledger.py` — print the reconciliation.
3. **Interpret briefly** (a few lines, not an essay):
   - Projects with high **no-response streaks**: the rubber-stamp signal — OR evidence the nudge is being correctly ignored in that project; say which reading the data supports and why.
   - Filed candidates whose `docket-row-state` (doc evidence — read from the project's docket `roadmap.md` first, then `HANDOFF.md`) contradicts their `commits` count (git evidence) — a stale docket row.
   - The **candidate lifecycle** section (post-filing events): any candidate reading `deployed-awaiting-evidence` needs its named success signal checked; any `RECURRENCE-AFTER-DEPLOY` / `rolled-back (mechanism ineffective)` means the deployed guard did not hold — reopen the linked candidate. `confirmed (benefit observed)` is the POSITIVE state: report it separately from awaiting rather than folding both into one number, since a mechanism with a recorded catch should not compete for attention with one nobody has exercised. `UNBOUND-CONFIRMED` means a benefit was claimed with no matching deploy — say so; it is a bookkeeping gap, not a working mechanism. The section's own tally line gives the per-status counts.
   - What the **fire-signal distribution** says about the edit threshold (default 3): firing at session-start noise, or catching real substantial-work moments?
   - The **ambiguous** column: if fallback-join ambiguity is materially blurring the metric, surface the deferred follow-up (add the session id to the nudge text, so each fire joins its response by id instead of by host, project and day).

**Report-only discipline:** never edit state or logs; the only write you may propose is a docket follow-up the user approves. A licensed zero ("data too thin to conclude anything yet") is a valid reading — do not manufacture trends from single-digit counts.
