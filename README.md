# Context skills — a complete Claude Code working setup

This repo publishes one working Claude Code setup in full, generalized so anyone can use it. Claude
Code is the centre. Codex (OpenAI's coding agent) works beside it as a second model for reviews,
briefed builds and helper jobs, and Antigravity is a third harness that shares the same rules.

Everything here came out of daily use across many projects: websites, games and tooling. Each rule, guard and skill step exists because something went
wrong without it. Project names, personal details and the project records themselves are left out;
the mechanisms are all here.

## How the parts fit

```
                 global/CLAUDE.md  (loaded every session: how Claude works, verifies, reports)
                 rules/*.md        (loaded when a matching file is touched: tests, Windows, mutation)
                        |
   session start  ->  work  ->  session end
   device-sync        brainstorm -> write-plan -> execute-plan / orchestrate     update-context
   analyze-context    design-variants (visual)   deep-audit / codex-sweep         reflect-upgrades
   analyze-handoff    agents/ (lean helpers)     codex/ (reviews, builds)         device-handoff
                                                                                  signoff (end of night)
                        |
   scripts/  hooks and guards that stop known traps mechanically, plus the maintenance tools
   workflows/  multi-agent recipes (review fleets, judge gates, sweeps)   catalog/  where tools are looked up
   upgrade-loop/  turns each session's lessons into one built tool       recall-layer/  memory search
```

- **The rulebook** (`global/CLAUDE.md`) sets how Claude behaves everywhere: claims need fresh
  evidence, a check must answer the claim rather than a neighbouring question, green tests are not
  enough on a write path, fail toward the observable direction, Windows and shell traps, model
  routing, and how to talk to the user. `global/working-style.md` and `global/platform-traps.md`
  hold the longer notes behind it.
- **Path rules** (`rules/`) load only when Claude touches a matching file, so test and Windows
  detail costs nothing until it is needed.
- **Skills** (`skills/`) run the day: a session starts by checking that its context is current,
  works through the process suite, and ends by persisting state, reflecting on what to build, and
  handing off to the next machine.
- **Guards and hooks** (`scripts/`, wired by `scripts/settings.example.json`) catch the traps a rule
  alone does not stop: a bare `git commit` in a shared checkout, `python3` on Windows, a helper
  dispatched into the wrong repo, a nudge when the context window fills.
- **Lean helper agents** (`agents/`) start without the rulebook, so a bounded read or build costs a
  small fraction of a full agent. `skills/orchestrate/helper-brief.md` is the brief they rely on.
- **Codex** (`codex/`) is the second model. Claude starts it only through `scripts/codex-ask.py`,
  which holds a weekly budget, picks the model per job, and refuses rather than downgrading. Codex
  reviews, builds briefed items and does read-only helper jobs; Claude checks every result before it
  is used, and Codex never certifies its own work. `codex/README.md` is the full workflow.
- **The upgrade loop** (`skills/reflect-upgrades/`, `upgrade-loop/`, `scripts/upgrade-ledger.py`)
  turns lessons into tools: each lesson is routed to where it should act, at most one build happens
  per session, and a ledger records whether the nudges get answered.

## What is in each folder

| Folder | What it holds | Start at |
|---|---|---|
| `skills/` | 14 skills (listed below) | each `SKILL.md` |
| `global/` | the global rulebook, working style, platform traps | [`global/README.md`](global/README.md) |
| `rules/` | path rules: testing, Windows authoring, mutation batteries | [`rules/README.md`](rules/README.md) |
| `agents/` | the lean-reader, lean-builder and lean-browser helper types | [`agents/README.md`](agents/README.md) |
| `scripts/` | hooks, guards and maintenance tools, installed flat into `~/.claude/` | [`scripts/GUARDS.md`](scripts/GUARDS.md), [`scripts/TOOLS.md`](scripts/TOOLS.md) |
| `commands/` | slash commands: catalog, pc-triage, skill-updates, sync-skills, upgrade-ledger | [`scripts/TOOLS.md`](scripts/TOOLS.md) |
| `codex/` | Codex's rules, helper types, skill adapters, guards, and the review-and-build workflow | [`codex/README.md`](codex/README.md) |
| `antigravity/` | Antigravity's global rules | [`antigravity/README.md`](antigravity/README.md) |
| `workflows/` | multi-agent recipes and runnables, and the LLM-judge gate | [`workflows/README.md`](workflows/README.md) |
| `catalog/` | the structure of a tool catalog Claude consults before recommending anything | [`catalog/README.md`](catalog/README.md) |
| `site-tools/` | website work: section options, comparison pages, CSS hardening, audits | [`site-tools/README.md`](site-tools/README.md) |
| `upgrade-loop/` | the reusable tools of the self-improvement loop | [`upgrade-loop/README.md`](upgrade-loop/README.md) |
| `recall-layer/` | local memory search (SQLite FTS5, optional semantic half) | [`recall-layer/README.md`](recall-layer/README.md) |
| `project-scans/` | `/ultracode-scan` and `/opportunity-scan`: what should this project do next | [`project-scans/README.md`](project-scans/README.md) |
| `mods/` | desktop-app mods (per-project colour themes) | `mods/project-colors/README.md` |
| `install.sh` | the installer: dry run by default, backups before every overwrite | [`INSTALL.md`](INSTALL.md) |

## The skills

**Session lifecycle** — keeping project context sane across sessions, machines and developers:

- **`analyze-context/`** — runs at session START. Checks the persistence layer is *current* (worktrees, branches, cross-machine drift, the docket's rulings and due follow-ups), reads it at the right depth, and produces a briefing. A handoff under 8 hours old gets the short briefing.
- **`analyze-handoff/`** — slim same-day resume: reads only the handoff, about 5K tokens.
- **`update-context/`** — runs at session END. Triages the session's facts into single homes, rotates history out of the hot path, runs memory hygiene, checks the wrap is complete, and leaves the tree provably clean (auto-commit, never push).
- **`reflect-upgrades/`** — after real work, decides where each lesson should act (an existing tool, the code, a check the project already runs, a shared guard, a path rule, a skill step, or a note), and builds at most one per session, early. Bundles the build-landing tool `land-build.py`, the capability index, and a reflection nudge hook.
- **`device-sync/`** and **`device-handoff/`** — one-command arrival and departure across machines: pull and catch up, or wrap, sync memory out and push.
- **`signoff/`** — end-of-night sign-off: every open session on this machine wraps and pushes (one pusher per repo), then a report and a PC shutdown with a cancel window.

**Process suite** — the development loop from idea to integrated code, drop-in replacements for the superpowers plugin's equivalents:

- **`brainstorm/`** — idea to approved design. Evidence before questions, prose questions only, one recommendation, and an optional second model's own take before you form yours.
- **`write-plan/`** — approved design to an executable plan any executor can follow cold: exact paths, complete code, a per-task check from the project's own verify loop.
- **`execute-plan/`** — runs a plan task by task with evidence for every completion claim.
- **`orchestrate/`** — parallel helpers under explicit contracts: read fan-outs with verification quotes, implementer-per-task with two-stage review, review fleets, routing jobs to a second model.

**Visual iteration** — **`design-variants/`**: build N labeled variants of a surface, present them on one comparison page ("Keep as is" first), let the user pick by eye, apply the winner and prove it landed.

**Rationed audits** — **`deep-audit/`**: cheap finders enumerate, a capped few premium verifiers confirm, so the spend is bounded by the cap, not by codebase size. **`codex-sweep/`**: spends a second model on a whole project or grades its docket, and offers a short list the user says yes or no to.

The process suite references a few superpowers skills it does not replace (`systematic-debugging`, `finishing-a-development-branch`). With the plugin installed they route normally; without it, treat each reference as a discipline to apply by hand.

## Install

```bash
bash install.sh            # dry run: prints every planned copy and backup
bash install.sh --apply    # installs skills, scripts, commands, agents, rules, recall layer, site tools, workflows
bash install.sh --verify   # reports drift between this repo and your live install
```

The global rulebook, Codex, Antigravity and the hook wiring are opt-in (`--with-global-rules`,
`--with-codex`, `--with-antigravity`, `--wire-hooks`), because each replaces or edits something you
may already own; every overwrite is backed up first. [`INSTALL.md`](INSTALL.md) has the details.

To take a single skill instead, use the [skills CLI](https://skills.sh):

```bash
npx skills add bradspit7/context-skills -s brainstorm -a claude-code -g -y
```

**Hooks are not auto-discovered: copying is not installing.** A hook script on disk does nothing
until `~/.claude/settings.json` wires it, and the failure is silent. Use `--wire-hooks`, or copy the
blocks you want from `scripts/settings.example.json`. On Windows, call a real `python` (bare
`python3` opens the Microsoft Store) and use absolute paths. Most guards and tools read their
settings from environment variables with neutral defaults; `scripts/GUARDS.md` and
`scripts/TOOLS.md` list them, and the `*.example.*` files show the shapes.

## Lifecycle details

The lifecycle skills were rebuilt from an audit of real projects (200K-token session starts, 75KB
handoff headers, wikis that were 92% history, 103-file unindexed memory dirs). The key mechanisms:

- **Deterministic helper scripts** replace improvised git: `analyze-context/scripts/currency-check.sh` (one-run session-start gate: machine identity, worktree siblings, branch survey, reachability, lag, memory path, rulings, follow-ups) and `update-context/scripts/session-evidence.sh` (one-run wrap evidence: status, untracked triage, rotation thresholds, memory health). Any `FINDING` line blocks the briefing until resolved.
- **Depth router with delegation** — core docs are read directly; heavy read sets go to parallel helpers that return structured extracts with verification quotes.
- **Single-home triage** — every session fact goes to exactly one file (status to the handoff, narrative to the log, rule to memory, decision to a decision doc, queue to the docket); everything else cites it by pointer.
- **Rotation rules** — handoff headers never accrete old summaries; wikis keep the newest pickup points inline and archive the rest.
- **Memory hygiene** — dead-link sweeps, supersession archiving, size and count thresholds.
- **Multi-developer pattern** — per-dev `HANDOFF-<name>.md` files plus a slim shared handoff, one writer per file.
- **Currency before content** — an `Updated:` stamp is advisory; reachability of recent handoff commits from HEAD is the proof.

| Pattern | Detected by | Primary doc |
|---|---|---|
| **multi-dev** | `HANDOFF-<name>.md` files / `coordination/` dir | slim shared HANDOFF + your own per-dev file |
| **monolithic-handoff** | `HANDOFF.md` only | HANDOFF.md (wiki + bridge in one) |
| **running-log** | `continuation/` dir | HANDOFF.md snapshot + `continuation/context.md` wiki |
| **CONTEXT-style** | `CONTEXT.md` + `context/` dir | same as running-log, different filenames |
| **hub / no-git** | context files, no `.git` | as detected; staleness via file mtimes |

## What is deliberately not here

- Personal facts, project names, machine names and accounts. The user's own words are paraphrased;
  only a few short, generic phrases ("Yes, build it") stay, as examples of how a request sounds.
- Project records: handoffs, dockets, ledgers, reports, audits and transcripts.
- Anything that only makes sense for one project. Where a general mechanism came out of one (sealed
  copies for projects with sensitive data, personal-data screens), the mechanism is here under a
  generic name.
- The catalog's own entries (its structure is here) and most of the private test suites. Scripts
  that carry a `--selftest` run it; the rest are published as they run in the setup they came from.

## Provenance markers

Comments in the bundled scripts sometimes carry `G#NNN` tokens (e.g. `G#505`). They cite entries in the maintainer's private engineering docket, the incident record behind the surrounding code. Treat them as opaque citations: the comment beside each one states the rationale in full, so nothing here requires resolving a `G#`. Published `.md` files carry no such tokens.

Scripts also cite past runs the same way: a Codex call id (`20261206-123816-8f2da9`), a workflow run id
(`wf_...`) or a short session id. They name the review or run that found the issue; like a `G#`, they are
opaque here and the comment beside them carries the reason.

## Modify freely

These are starting points. Adapt the trigger phrases, thresholds, budgets, and pattern detection to
your own projects, and cut any rule that does not fit your work.

## License

[MIT](LICENSE) — copy, modify, redistribute, and use commercially; keep the copyright notice. Provided as is, without warranty.
