# Upgrade loop: the tools behind a self-improving Claude Code setup

This folder publishes the reusable tools of a setup that improves itself from its own work. Every
session can leave a lesson behind; the loop decides where each lesson should act, builds one fix per
session, records what happened, and measures from the session transcripts whether the fixes paid off.

The skill that drives the loop ships in this repo as [`skills/reflect-upgrades/`](../skills/reflect-upgrades/SKILL.md)
(its build step is `build-step.md` beside it). The tools here are the machinery around it: the docket
tools of the central tooling repo, the checks that keep the always-loaded rulebook honest while it
shrinks, and the transcript miners that measure the whole thing. They are Python 3, standard library
only (one optional oracle needs a small virtual environment, below).

## How the loop works

1. **A session hits something.** A failure that repeats, a denied tool call, a commit, an edit to a
   memory file, a run of file edits. The `UserPromptSubmit` hook
   `skills/reflect-upgrades/hooks/upgrade-reflection-nudge.py` reads those signals from the transcript
   and suggests a reflection: once per piece of work for the work signals, once per session for each
   kind of trouble.
2. **Reflect.** `/reflect-upgrades` runs when nudged, when asked, and at every `update-context` wrap.
   Each lesson is looked up first (does a tool already do this? is it already on a list?), then judged
   by one rule: build it only when it has a credible benefit to real work, the fix can deliver it, and
   nothing simpler would do better. Every lesson ends in one outcome: reused, built, queued, filed
   centrally, noted, strengthened an existing entry, or zero.
3. **Route.** A lesson stays in its own project unless it is a platform trap, a second project has
   verifiably hit the same mechanism, the fix edits a shared artifact, or a mistake would be
   catastrophic. A project keeps three lists at its root, one entry per heading:
   - `UPGRADE-QUEUE.md`: build next, about ten, in build order;
   - `UPGRADE-NEXT.md`: up next, in order;
   - `UPGRADE-NOTES.md`: recorded, not owed a build.

   A central lesson becomes a new committed `DOCKET-INBOX-<date>-<project>-<host>.md` in the central
   tooling repo, written by `scripts/file-inbox.py --lesson` (never an edit to a live central file).
   `scripts/upgrade_bar.py` refuses a lesson that targets the always-loaded rulebook without a second
   bite or a stated reason no project can own it.
4. **Record.** Every verdict is one row through `scripts/upgrade-ledger.py record`; a later catch or a
   recurrence is an `event`. The ledger's logs live under `~/.claude/run/upgrade-nudge/` and sync, per
   machine, into the central repo's `upgrade-loop/ledger/`.
5. **Build one per session, early.** The next briefing (`analyze-context`) shows the queue. The first
   entry that still passes the rule is built in the background by a small helper in its own worktree,
   or by Codex and then checked by a fresh Claude helper. The session lands it with
   `skills/reflect-upgrades/scripts/land-build.py`, which removes the queue entry and adds an
   `Upgrade:` trailer in one commit. A wrap never builds.
6. **Adopt and confirm.** An upgrade moves filed, built, adopted (an ordinary request reaches it), then
   confirmed (a later session records it catching something). The ledger derives "built" from the
   trailer and keeps the rest as events.
7. **The central docket.** The central tooling repo keeps one docket, `roadmap.md`, with numbered rows
   (`G#N`), an open section ordered by value and a closed section. Inbox filings are indexed
   (`backlog-index.py`), filed as rows (`file-row.py`), amended (`amend-row.py`), closed
   (`close-row.py`), counted (`count-docket.py`), and rotated out to archives (`rotate-docket.py`,
   `split-candidates.py`). The writers check their result before they write: the row writers verify
   both directions (the rows they meant to change changed, and every other row survived byte for
   byte), and nothing is written unless every check passes.
8. **Keep the rulebook small without losing rules.** Incident stories move out of the global rulebook
   into a provenance reference, leaving a pointer (`rotate-prose.py`); `rule-inventory.py` proves no
   rule clause, heading or reference was lost or severed; `conservation-check.py` proves a bigger cut
   moved every rule unit somewhere that acts; `rule-loads.py` shows whether the path rules that took
   them actually load.
9. **Measure.** The transcript miners replay the shipped hooks over real sessions before and after a
   change (`nudge-replay.py`, `guard-replay.py`, `context-boundary-scan.py`, `hand-out-scan.py`), time
   the wraps (`wrap-timing.py`, `wrap-output-split.py`, `post-wrap-reinvocations.py`), check that
   session-start builds start (`session-start-build-scan.py`), count which skills fire
   (`skill-usage-scan.py`), and show where usage goes (`usage-*.py`, `delegation-metrics.py`,
   `fresh-session.py`, `tool-output-scan.py`). `extract-user-messages.py` turns the corpus into
   per-project digests of what the user typed, for mining corrections and repeated workflows.

## Setting up

The tools expect to sit one folder down inside the central tooling repo (for example
`<central-repo>/transcript-mining/`): the docket tools treat the folder above as the repo. Copy
`tools/` there, or run them from this checkout with `UPGRADE_LOOP_REPO` set. Tools that use each other
load their siblings from their own folder, so keep the folder whole.

Transcripts are read from `~/.claude/projects/<project-folder>/<session>.jsonl` (helpers under
`<session>/subagents/`); most miners take `--root` or `--projects-root` to point elsewhere.
Transcripts are per machine: a session run on another machine is not seen.

| Variable | Default | What it sets |
|---|---|---|
| `UPGRADE_LOOP_REPO` | the folder above `tools/` | the central tooling repo (docket, rulebook copy, inbox history) |
| `UPGRADE_LOOP_RULEBOOK` | `global/CLAUDE.md` | the repo's committed copy of the global rulebook, relative to the repo |
| `UPGRADE_LOOP_PROVENANCE` | `global/provenance.md` | where rotated incident prose goes, relative to the repo |
| `UPGRADE_LOOP_RULES_DIR` | `rules` | the repo's path-rule folder |
| `UPGRADE_LOOP_MEMORY_DIR` | `memory` | the repo's memory mirror (catalog-lint scans it) |
| `UPGRADE_LOOP_AGENTS_MD` | `codex/global-AGENTS.md` | Codex's global rulebook copy (catalog-lint) |
| `UPGRADE_LOOP_SKILLS_DIR` | `skills` | the repo's skills folder (conservation-check) |
| `UPGRADE_LOOP_CARDS_MODULE` | `scripts/guard_cards.py` | the guard-card module, relative to the repo (conservation-check) |
| `UPGRADE_LOOP_SCRIPTS` | `~/.claude` | where the shared hook modules are loaded from: `hooklib.py`, `guard_cards.py`, `context-nudge.py`, `upgrade-reflection-nudge.py`, `upgrade_bar.py`. Point it at a repo's `scripts/` folder to measure or mutation-test a change before it installs |
| `TRANSCRIPT_SENSITIVE_PROJECTS` | none | comma-separated folder-name markers of projects that handle sensitive personal data. Their transcripts are read structurally only (usage, tool names, record types), skipped entirely by the guard replay and the build scan, and never quoted by the miners that read it (two extractors do not: see below) |
| `CLAUDE_PROJECTS_PREFIX` | none | the encoded projects-root prefix of a transcript folder name (for example `C--Users-me-code-`), trimmed for display |
| `SKILL_TRACES_EXCLUDE_SESSIONS` | none | session ids `extract-skill-traces.py` leaves out (the audit session itself) |
| `CLAUDE_RULE_EVENTS_DIR` | `~/.claude/run/rule-events` | where `rule-loads.py` reads rule-load events |
| `LEDGER_UNDER_TEST` | `~/.claude/upgrade-ledger.py` | the ledger copy `test-upgrade-ledger.py` tests |
| `REWRITE_ORACLE_SHFMT` | the oracle's venv | the `shfmt` binary for `guard-replay.py --rewrite-check` |

Set `TRANSCRIPT_SENSITIVE_PROJECTS` before running any miner on a machine that holds such a project.
Two miners do NOT read it: `extract-user-messages.py` and `extract-skill-traces.py` quote what the user
typed in every project, sensitive ones included, into `extracts/` and `skill-traces/` beside themselves.
`tools/.gitignore` keeps both out of commits; keep those digests on the machine and hand them only to a
helper of the same model, never to an outside model or service.

`guard-replay.py --rewrite-check` checks the commit-trailer card against independent parsers:
PowerShell's own (`oracle-powershell.ps1`) and mvdan/sh's `shfmt`, from a test-only virtual
environment under `~/.claude/run/rewrite-oracle-venv` built from `rewrite-oracle-requirements.txt`
(the tool prints the exact command when the venv is missing).

Comments in these scripts keep `G#NNN` tokens: opaque citations of the source setup's docket rows,
explained in the repo README's *Provenance markers* section. The comment beside each one states its
rationale in full.

## The tools

Each line: what it does, its main command, what it reads. Most write nothing; the writers say so.

**Docket (the central repo's `roadmap.md`)**

- `count-docket.py`: the docket's open/closed counter; every row must classify, an unknown marker stops it. `python count-docket.py [--docket PATH] [--expect N] [--json]`. Reads `roadmap.md`, `roadmap-candidates.md` and the rulebook copy.
- `file-row.py`: files adjudicated inbox lessons as new numbered rows at the end of the open section, ids from the docket's own counter, with the rulebook bar applied. `python file-row.py --rows rows.json [--self] [--dry-run]`. Reads and writes `roadmap.md`; loads `upgrade_bar.py`.
- `amend-row.py`: appends text to existing rows in whichever docket file holds the row's body. `python amend-row.py --rows amends.json [--apply]`. Reads and writes the docket.
- `close-row.py`: closes open rows in place, flipping the marker and rewriting the head claim (in both files when a row is split). `python close-row.py --rows closes.json --machine <name> [--apply]`. Reads and writes the docket.
- `rotate-docket.py`: moves closed rows into a dated archive and leaves stubs; for a wrap, use the shipped `skills/update-context/scripts/rotate-docket.py`. `python rotate-docket.py --dry-run | --apply`. Reads and writes `roadmap.md` and `archive/`.
- `split-candidates.py`: moves the bodies of ingested, undecided rows into `roadmap-candidates.md` behind one-line stubs, and promotes them back. `python split-candidates.py [--apply | --promote <id> ...]`. Reads and writes both docket files.
- `backlog-index.py`: the mechanical half of an inbox triage: one row per pending `DOCKET-INBOX-*.md` filing, keyed by creating commit, cited ids resolved. `python backlog-index.py [--out PATH]`. Reads git history and the docket; writes `upgrade-loop/backlog-triage.md`.
- `owed-review-scan.py`: blocks while a mandated review is unpaid, read from standalone `<!-- OWED-REVIEW: ... -->` lines, never from prose. `python owed-review-scan.py [--paths P ...] [--json]`. Reads `HANDOFF.md` and `roadmap.md` (and `git ls-files` for its denominator).
- `filing-loop-scan.py`: measures the inbox-to-docket loop: arrivals, trend, origin split, disposition. `python filing-loop-scan.py`. Reads inbox history from git, `roadmap.md` and `archive/*.md`.
- `atomic_write.py`: the docket writers' shared module: write a temp sibling, read it back, then replace, so a failed write never truncates the target. Library; `python atomic_write.py` runs its selftest.

**Rulebook**

- `rotate-prose.py`: applies a rotation (incident prose out to the provenance reference, a pointer left behind) as one checked, all-or-nothing transaction. `python rotate-prose.py --spans spans.json --dry-run | --apply`. Reads and writes the rulebook copy and the provenance reference.
- `rule-inventory.py`: the rotation's acceptance instrument: headings, bold leads and references before and after, severed anchor/pointer pairs, and references that never had an anchor. `python rule-inventory.py --diff-git HEAD <rulebook>` and `--orphans <rulebook>`. Reads the rulebook (and the docket for pointer-only references).
- `conservation-check.py`: proves a staged rulebook cut dropped no rule: every derived rule unit of the cut sections maps to a destination that exists and acts. `python conservation-check.py <manifest.json> [--ref REV]`. Reads a manifest, the frozen copy, the rulebook, path rules, the reference, guard cards and skills.
- `rule-loads.py`: how often each `CLAUDE.md` and path rule actually loaded, and which installed rules never did. `python rule-loads.py [--days N]`. Reads the rule-event log an `InstructionsLoaded` hook writes (one JSON line per load) and `~/.claude/rules/`.
- `catalog-lint.py`: catalog and rulebook integrity: front matter, wiki links, and retired or unknown model ids. `python catalog-lint.py [--catalog DIR] [--repo DIR]`. Reads `~/.claude/catalog` and the repo's rulebook copies, memory mirror and rules.

**Loop measurement (transcripts)**

- `nudge-replay.py`: replays the old and the shipped reflection-nudge triggers over real sessions; counts only. `python nudge-replay.py [--days N]`. Reads transcripts; loads `upgrade-reflection-nudge.py` and `hooklib.py`.
- `guard-replay.py`: replays every guard card in log mode, measures each card's precision and says which have earned their designed mode; `--rewrite-check` judges the commit-trailer card against independent parsers. `python guard-replay.py [--root DIR] [--json OUT]`. Reads transcripts; loads `guard_cards.py`, `hooklib.py`, `rewrite_oracle.py`.
- `rewrite_oracle.py` with `oracle-powershell.ps1` and `rewrite-oracle-requirements.txt`: the parse-only oracles `guard-replay.py --rewrite-check` uses. Library.
- `session-start-build-scan.py`: a timeline per session of slash commands, skills, background helpers and the briefing's queue line, to see whether the session-start build really started. `python session-start-build-scan.py [--since ISO]`. Reads transcripts.
- `wrap-timing.py`: where a wrap's wall-clock time goes, split by what the session waited on. `python wrap-timing.py [--days N] [--json OUT]`. Reads transcripts.
- `wrap-output-split.py`: what a wrap's output tokens produce (text written twice, whole-file rewrites, the report). `python wrap-output-split.py [--days N]`. Reads transcripts; imports `wrap-timing.py`.
- `post-wrap-reinvocations.py`: what happens after a wrap: injected events, forbidden actions and allowed record edits while the session is closing. `python post-wrap-reinvocations.py [--days N]`. Reads transcripts; loads `hooklib.py`.
- `context-boundary-scan.py`: replays the context-nudge hook's fresh-session line prompt by prompt: fill levels at boundaries, start cost, compactions. `python context-boundary-scan.py [--since DATE]`. Reads transcripts; loads `context-nudge.py`.
- `hand-out-scan.py`: how much work a request still did in place after handing work out, against the hook's reminder rule. `python hand-out-scan.py --since DATE`. Reads transcripts; loads `context-nudge.py`.
- `fresh-nudge-check.py`: whether the fresh-session line pays where it fires, priced by `fresh-session.py`. `python fresh-nudge-check.py --until ISO --all-usage USD`. Reads transcripts. Its `--until` and `--all-usage` defaults reproduce the source measurement window: pass your own.
- `skill-usage-scan.py`: which installed skills actually fire, and what the unused ones cost every session. `python skill-usage-scan.py [days]`. Reads transcripts and `~/.claude/skills`.
- `baseline-metrics.py`: pre-registered baselines (always-loaded bytes, first-request tokens, briefing and wrap tokens, shell-trap rates) to compare a change against. `python baseline-metrics.py --days 30 [--json OUT]`. Reads transcripts, `~/.claude/CLAUDE.md`, project `CLAUDE.md` and `MEMORY.md` files.
- `transcript_window.py`: the shared rule for which transcript events fall inside a reporting window (each event's own timestamp, never the file's mtime). Library.

**Usage and cost (transcripts)**

- `usage-scan.py`: token usage by project, day, model and main session versus workflow agents. `python usage-scan.py [YYYY-MM-DD] [days]`. Reads transcripts.
- `usage-week.py`: one window's usage by component, day, context band, project, session and hour. `python usage-week.py <start> <end>`. Reads transcripts.
- `usage-sessions.py`: one window's usage by session, with idle waits, full re-cache writes, context ceilings and a hand-off replay. `python usage-sessions.py <start> <end>`. Reads transcripts.
- `tool-output-scan.py`: which tool outputs put the most tokens into context and what re-reading them cost. `python tool-output-scan.py <start> <end> [project]`. Reads transcripts.
- `delegation-metrics.py`: how much main-session usage a delegate-by-default rule could move, with the counterfactual's inputs printed. `python delegation-metrics.py --days 14`. Reads transcripts.
- `fresh-session.py`: whether starting a fresh session per new task saves usage, net of what a fresh start costs. `python fresh-session.py --days 14`. Reads transcripts.
- `usage_prices.py`, `usage_records.py`: the shared API-list price table (dated; an unknown model stays unpriced) and transcript discovery. Libraries.

**Mining**

- `extract-user-messages.py`: shrinks the corpus to per-project digests of what the user typed, including messages typed mid-turn, with machine traffic dropped. `python extract-user-messages.py` (no flags). Reads transcripts; writes `extracts/`.
- `extract-skill-traces.py`: per-session traces of skill bodies, skill calls, commands, shell calls and the user's reactions, for judging how skills perform. `python extract-skill-traces.py` (no flags). Reads transcripts; writes `skill-traces/`.

**Tests**

- `test-upgrade-ledger.py`: the fixture suite for `scripts/upgrade-ledger.py` (record, sync, joins, windowing, events). `python test-upgrade-ledger.py`. Reads the ledger it tests; writes only temp folders.

Selftests: `--selftest` on `amend-row.py`, `close-row.py`, `count-docket.py`, `file-row.py`, `rotate-docket.py`, `split-candidates.py`, `rotate-prose.py`, `rule-inventory.py`, `conservation-check.py`, `owed-review-scan.py`, `nudge-replay.py`, `fresh-session.py`, `usage-scan.py` and `wrap-timing.py`. Two depend on where they run: `owed-review-scan.py --selftest` needs a git repo with tracked `.md` files at `UPGRADE_LOOP_REPO`, and `filing-loop-scan.py --selftest` pins rows of the source setup's own docket, so it only runs there.

## Not published

The loop's records stay private: the dated reports and reviews, the inbox-processed logs, the
investigations, the ledger TSVs, the metric snapshots, the extracts and skill traces, the findings
files, the worklists, the backlog triage and the docket itself. They are the output of the tools, not
the tools; they name projects, machines and sessions, and the extracts and traces quote the user's own
words. Publishing them would publish the setup's history and the user's own work, and would teach a
reader nothing the tools and this page do not.

Also left out: scripts written once to re-measure one past review, the builders of one dated rulebook
cut (their inputs were that rulebook's frozen sections), one-off backlog-triage scripts, an analysis of
one past gate, and anything that exists only for an automation that handles sensitive personal data.
