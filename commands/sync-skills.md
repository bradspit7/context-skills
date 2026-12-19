# /sync-skills — 3-way lifecycle-skill sync (report → adjudicate → apply → verify)

Mechanizes the propagate + codename-scrub + parity-verify ritual for the process/lifecycle
skill suite. The engine is `~/.claude/sync-skills.py` (its committed copy lives in the central
tooling repo's `claude-infra/scripts/`).

## Configuration (once per machine)

The three copies are live `~/.claude/skills/`, a private mirror in the central tooling repo, and
the public repo. The engine finds the repos through environment variables, each with a neutral
default. Per-run flags exist too: `--public-root` takes the public repo's `skills/` folder (not the repo root), and `--central-root` moves the pair table only, not the mirror:

| Variable | Meaning | Default |
|---|---|---|
| `SYNC_SKILLS_CENTRAL_ROOT` | the central tooling repo (private) | `~/projects/central-tooling` |
| `SYNC_SKILLS_MIRROR_ROOT` | the mirror's skills dir | `<central>/claude-infra/skills` |
| `SYNC_SKILLS_PUBLIC_ROOT` | the public repo's root (skills in `skills/`, published commands in `project-scans/commands/`) | `~/projects/context-skills` |
| `SYNC_SKILLS_CATALOG_ROOT` | the catalog (pair leg; the watched leg is always `~/.claude/catalog/Workflow-recipes` unless `--watched-json`) | `~/.claude/catalog` |

The publish denylist (`sync-skills-denylist.txt`) and the sanction record
(`sync-skills-sanctions.json`) live in the mirror's sibling `scripts/` dir. Start the denylist
from `sync-skills-denylist.example.txt`: one case-insensitive regex per line, `#` for comments,
listing your own names, project codenames, machine names and private path forms. Keep the real
denylist and the sanction record private: they are themselves lists of what must not be published.

## Procedure

1. **Report first (read-only):**
   ```bash
   python ~/.claude/sync-skills.py
   ```
   Per skill: 3-way state (live / mirror / public), newest-mtime advisories, git advisories
   (uncommitted mirror/public copies), RECENT-WRITE warnings, denylist hits already in public,
   and the 2-way pairs (review-fleet catalog↔dev). Exit 0 = all in sync AND propagated.

   **`IN-SYNC` means propagated, not content-equal.** A skill or pair copy that matches
   its siblings byte-for-byte but carries uncommitted working-tree changes reports
   `[NOT PROPAGATED: uncommitted in <role>]` and the run exits 1 — the other machine's `git pull`
   or bootstrap would not see it. Committing the copy clears the flag. (Bit live 2026-07-09: the
   catalog `review-fleet.workflow.js` matched its dev twin for 3 days, uncommitted, under an
   `ALL IN SYNC` verdict.) An already-*drifted* skill's uncommitted copy stays a plain advisory —
   drift fails the report on its own, and there the dirt is usually a sibling session's live work.

   **A copy whose `git status` FAILS reports `[PROPAGATION UNKNOWN: git status failed …]`**
   (skills, pairs and watched legs alike, drifted skills included) and the run exits 1. A
   failing status prints nothing, which used to read as "nothing uncommitted" — an uncommitted
   copy in a broken repo got `ALL IN SYNC`. Committing does not clear it: run `git status` in that
   repo, repair it (corrupt index, broken repo), then re-report.

   **The report also covers `commands/` and NAMES its own denominator.** Two legs
   sit below the skills roster:
   - **`-- commands --`** — live `~/.claude/commands/` ↔ the mirror's `claude-infra/commands/` (+ the
     recall-layer's own `commands/`) ↔ the public repo's `project-scans/commands/`. Commands
     are **not** a uniform 3-way: only the published project-scans have a public copy, so an
     unpublished command reports `NOT-PUBLISHED (live=mirror only)` and is checked 2-way.
     Absence from the **mirror** is drift (it would never reach the other machine); absence from
     **public** is not. A published command whose public copy is **deliberately generalized**
     (personal paths, model names, the `G#` scheme) is adjudicated once with
     `--sanction-command <name> --reason "..."` and thereafter reports `SANCTIONED-DIVERGENT`;
     changing either side re-flags it `sanction STALE`. `--unsanction-command` drops the record.
     Commands have **no `--apply` path yet** — propagate a flagged one by hand.
     `--commands-public-root` points the leg at another public commands dir.
   - **`-- out-of-roster harness copies --`** — the estate has a **fourth** copy of many skills at
     `~/.agents/skills/` (the Codex harness), and the roster's verdict could never speak to it.
     That leg **enumerates and reports** them (`MATCHES-ROSTER` / `DIFFERS` / `ALT-ONLY`) and
     **appends the scope to the verdict**, so an unqualified `ALL IN SYNC` can no longer be
     printed over a copy nobody checked. It deliberately **does not touch the exit code**: Codex
     copies are separately authored for some skills (measured 2026-08-03: 15 of 23 name-shared
     copies differ), so failing on divergence would ship a gate that is red on arrival. What was
     fixed is the *silent* scope, not the divergence. `--no-alt` / `--no-commands` skip either leg.

2. **Adjudicate direction per drifted skill — evidence, not guesswork.** Content diffs can't
   prove direction; use the report's mtime + git advisories, session knowledge, and `diff` of
   the copies. Typical: live newest → `live-to-all`; public ahead (web-UI/standalone edits,
   committed) → `public-to-all` (the documented recovery direction). A THREE-WAY divergence
   with substantive content on both sides → STOP and ask the user which source wins (one-line
   prose question, single recommendation); never silently merge or pick.

   **Deliberate generalization → record it, don't re-pay it.** When the adjudication
   is "the public copy differs ON PURPOSE" (codenames stripped, personal voice removed):
   ```bash
   python ~/.claude/sync-skills.py --sanction <name> --reason "why the public copy differs"
   ```
   The report then shows `SANCTIONED-DIVERGENT (adjudicated <date>: <reason>)` instead of
   drift — until either the mirror or the public copy changes, when it re-flags with a
   `STALE` note (re-adjudicate, then `--sanction` again or `--unsanction`). Only the exact
   shape `live=mirror, public differs` is sanctionable; resolve any live drift first.
   Records: `sync-skills-sanctions.json` in the mirror's sibling `scripts/` dir (committed,
   cross-machine).

3. **Honor the guards — they are the point:**
   - **RECENT-WRITE / uncommitted-public warnings:** another session may be mid-edit
     (measured live 2026-07-05: a sibling session batch-wrote 5 skills mid-session). Check
     for running sessions before applying; coordinate or wait — `--force` only when the
     writer is confirmed done or is this session itself.
   - **DENYLIST block:** never bypassed (no `--force` path exists). Generalize the flagged
     lines in the SOURCE copy first (strip codenames/personal names/private paths), re-run.
     Patterns: `sync-skills-denylist.txt` in the mirror's sibling `scripts/` dir — the repo file
     is the single source both engine copies read (a copy beside the live `~/.claude/` engine is
     never read, so it cannot go missing on one machine and leave the gate inert there).
   - **SANCTION block:** `--apply --direction <role>-to-all` on a skill with a CURRENT
     sanctioned divergence exits 2 — the divergence IS the adjudicated state. `--override-sanction`
     to proceed deliberately (`--force` never bypasses it); afterwards `--sanction` again
     (re-generalized) or `--unsanction` (re-unified).
   - **`--direction live-to-mirror` — the sanctioned-divergence re-sync.** When a
     *sanctioned-divergent* skill's live copy legitimately changes (it carries codenames the public
     fork strips), no `-to-all` direction can restore `live == mirror`: the public leg trips the
     denylist and fail-closes the whole apply (no bypass). `live-to-mirror` writes ONLY the mirror
     leg and **HOLDS public byte-for-byte**, so it never touches the denylist. It is **exempt from
     the SANCTION block** (holding public is the point) and is valid **only** on a skill with a
     sanction record (else it errors, pointing you to `live-to-all`). It reports
     `PUBLIC HELD; RE-ADJUDICATION REQUIRED`, never `VERIFIED IN-SYNC` — because rewriting mirror
     makes the sanction's `{mirror,public}` digest pair **STALE**. The skill stays non-green in the
     report until you re-record it, and the success screen prints the report's own next step:
     when public still holds the adjudicated copy, carry the change to public by hand,
     run the destination gate (`validate.sh`), then `--sanction <name> --reason "…"`; when public
     was already edited, check it carries the change, then the gate and `--sanction`. Either way
     `--unsanction` re-unifies instead.
     This replaces the old manual workaround (hand byte-copy live→mirror, pathspec commit, re-sanction).

4. **Apply per skill, then the report re-verifies parity:**
   ```bash
   python ~/.claude/sync-skills.py --apply --skill <name> --direction live-to-all
   python ~/.claude/sync-skills.py --apply --skill <name> --direction live-to-mirror   # sanctioned skill only
   python ~/.claude/sync-skills.py --apply-pair review-fleet --direction catalog-to-dev
   ```
   `--dry-run` to preview. For the `-to-all` / pair directions expect `VERIFIED IN-SYNC`; anything
   else is a failure to fix, not to report as done. **Exception:** `live-to-mirror` reports
   `PUBLIC HELD; RE-ADJUDICATION REQUIRED` by design — that is success, and the follow-up
   `--sanction` is the step that returns the skill to green.

5. **Close the loop:** commit the mirror (central repo) + public repo locally (NO push unless
   the user is wrapping/said so); if mirror→live changed skills the current session already
   loaded, remind the user to restart Claude Code. Re-run the bare report at the end — the
   verdict line must **start** `ALL IN SYNC` (a check whose recommended action doesn't clear it
   is miswired; that would be a bug to fix in the engine). On a machine that has a Codex harness
   root the verdict then carries a `-- SCOPED TO THE 3-WAY ROSTER: …` suffix: that suffix
   is **permanent and expected**, names what the run did not cover, and is not a failure to clear.
   Committing is part of the loop, not an afterthought: until the copies are committed the report
   reads `NOT PROPAGATED`, by design.

## Notes

- Roster = skill dirs present in the public repo (`<public>/skills/`); mirror-only
  skills are out of scope by design. Dot-dirs are never enrolled as skills.
- Noise (`__pycache__`, `*.pyc`, `*.bak`) is ignored by the engine — never "fix" those by hand.
  The propagation gate ignores the same set, so untracked noise beside a skill never reads as
  an uncommitted change.
- `--pairs-json FILE` (a JSON file holding `{"name": ["catalogPath", "devPath"]}`) overrides the pair table (the suite uses
  it to exercise the pair leg, whose real paths are absolute machine constants; a machine with
  other pairs, or none, uses it too, or `--no-pairs`).
- **Watched leg:** single-copy dirs the estate depends on (default:
  `~/.claude/catalog/Workflow-recipes/`) have no twin, so **commit status is their only
  propagation signal** — any uncommitted file there reports `NOT PROPAGATED` (file named) and
  the run exits 1. Membership is enumerated live from the directory, never a hand-list: a new
  recipe is watched the moment it exists. `--watched-json FILE` (JSON `{"name": "dirPath"}`) overrides;
  `--no-watched` skips (the test sandbox uses it for hermeticity).
- The public copies are byte-identical to live by convention (generalization happens by
  writing skills generically); the denylist gate is what keeps that convention honest.
