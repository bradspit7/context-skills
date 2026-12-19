---
name: reflect-upgrades
description: Use after substantial work or a real finding to decide where each lesson should act - reuse an existing tool, fix the code, add a check the project already runs, a shared guard, a path rule, a skill step or a note - and to build one per session, early (never at a wrap). Fires on "did we learn anything that would help build or upgrade our tools", "reflect on upgrades", "/reflect-upgrades", at every update-context wrap, or proactively when a session produced durable learnings. A lesson stays in its own project unless it is a platform trap, a verified second bite, a fix to a shared artifact, or catastrophic-if-wrong.
---

<!-- canonical: ~/.claude/skills/reflect-upgrades/SKILL.md · version: 2026-12-13.1 -->
<!-- Version-stamped so cross-estate reconciliations diff against a stamp, not archaeology.
     Bump the date-tag on any substantive edit; a fork adds its own provenance line here. -->

# Reflect-upgrades — put each lesson where it can act

The question worth asking by hand every session: *did we learn anything that should change our
tools?* This skill answers it **by changing them**, not by writing a row about them. It runs three
ways: `update-context` invokes it at every wrap (the only automatic path; a wrap never builds), the
bundled `upgrade-reflection-nudge` hook suggests it mid-session after repeated failures or real
commits (see *Companion hook*), and the user can invoke it by name. A session's one build starts
early -- after its briefing, or at a mid-session firing (Step 5).

**Every surviving lesson ends in exactly one outcome:** `reused` (an existing tool already does it),
`built` (this session's one build), `queued` (on the list: this project's `UPGRADE-QUEUE.md` or
`UPGRADE-NEXT.md`), `filed-central` (a committed inbox lesson, routes a-d below), `noted` (recorded, not
owed a build: `UPGRADE-NOTES.md`, or a project memory note for the user's rulings and preferences),
`strengthened-existing` / `dedup-existing` (it is already somewhere), or `zero`.
"Surfaced in chat" is not an outcome: chat scrolls away.

## When to fire / not fire

Fire when the session produced substantive work — edits, commits, a debugged gotcha, a manual step
done more than once, friction hit more than once. Do NOT fire on pure Q&A or trivial sessions; return
the empty verdict rather than manufacturing lessons.

## Step 1 — Gather the session signal

List what the session actually produced: shipped artifacts, decisions, debugged gotchas, repeated
manual sequences, friction hit more than once, memory files written. If `update-context` already
computed shipped / learned / decided / deferred, reuse it.

The signal is **reactive**: what the session *hit*. That is two kinds of evidence — a **failure** it
ran into, and **work it repeated** (a sequence run twice by hand, the same fix applied across sites, a
check re-derived because nothing invokes it). A repeat needs no failure incident: say the count out
loud ("ran this 3x by hand this session"), because that number is the justification. A capability the
project ought to have but never needed here is the generative question — `/opportunity-scan`'s job,
not this one.

**Reasoning misses** (a blind spot, a wrong reading you corrected, an assumption that bit) are their
own stream: append one dated, transcript-verifiable line to the self-audit log in the central tooling
repo (`SELF-AUDIT.md` at its root; create it on first use) with its two tags — `incident:`
(was this occurrence corrected?) and `system:` (`unmitigated` / `candidate-filed(<ref>)` /
`guard-deployed` / `recurrence-seen(<prior-date>; <ref>)`). Run the Step 2 search on the miss's
mechanism **before** appending: a hit on an entry already at `guard-deployed` means the guard failed —
the new entry ends `system: recurrence-seen(...)` and the recurrence is recorded (Step 6); a hit at
`candidate-filed` or `unmitigated` makes the new entry a recurrence of that one, strengthening it. The
log is append-only; never edit a prior entry.

## Step 2 — Look it up first: reuse, then de-dup

One pass per lesson, **before** designing anything:

```bash
python $HOME/.claude/skills/reflect-upgrades/scripts/capability-index.py query "<what the fix would do>"
python $HOME/.claude/skills/analyze-context/scripts/docket_corpus.py search -i '<term1>|<term2>' --scope all
```

- **Capability first, by what it does — never by filename.** The same capability has been built twice
  under two names by projects that did not know about each other; a same-name check found neither. A
  live hit that already does the job → **rung 0: adopt or port it** (outcome `reused`). A hit that is
  a sibling copy of the tool you are about to fix → the fix goes to its shared owner, once.
- **Then the corpus, by 2-3 terms naming the failure mechanism.** The helper searches every project's
  real docket files (including split-out row-body files, archives, pending `DOCKET-INBOX-*.md` filings,
  the self-audit log and the three upgrade lists of Step 4) and prints its denominator. A hit →
  `strengthened-existing` or `dedup-existing`: record the occurrence against the existing entry (a new
  date, project or wording does not make a new upgrade). A central hit is recorded from any project
  through the ledger (Step 6), **never by editing the central docket or another session's pending
  inbox file** — that is the uncommitted-edit-to-a-live-central-doc class. A project hit is recorded
  in that project's own docket.

## Step 3 — The rule: does it earn a build?

Finding something true does not mean owing it a build. This rule decides:

> **Build automatically when the change has a credible, worthwhile benefit to real work, the fix can actually deliver that benefit, and a simpler response wouldn't do the job better.**

Each candidate gets three short answers, in plain words, from evidence already in its entry:

1. **What real work improves, and what's the evidence?** Something the user asked for, a step the user repeats, a failure that happened, or a serious risk someone has actually shown is reachable.
2. **Why is this fix worth its full cost?** Building, testing, upkeep, and anything it adds to normal sessions. Could removing or simplifying something do it instead?
3. **How does an ordinary request get the benefit?** A result the user or a session would see, not just a new warning, a passing test or a sentence in a skill.

**Machinery isn't banned.** It's judged the same way. A true lesson that doesn't pass is recorded, not
built (Step 4).

**Target project alive** — a lesson whose remedy targets a discontinued project is dead work (check
wherever you track project lifecycle status, if you do). Its platform kernel, if any, still routes (a).

**The five fields are the build spec, not the test.** Filling them in passes nothing; a lesson that
passes names them so it can be built: **current behaviour** (what happens today), **implementation
target** (the file that changes), **expected improvement** (a step removed, a failure detected, a
capability gained), **recurring cost** (context bytes, hook latency, maintenance — text loaded into every
session of every project is the most expensive shape there is), and a **concrete acceptance check** (what
you would run to see it work). Target = the file, acceptance check = the RED condition, current behaviour
= the incident command and output.

## Step 4 — Pick the rung, then the route

**The ladder — first match wins:**

| Rung | Home | Use when |
|---|---|---|
| 0 | **Reuse** | Step 2 found something that already does it: a project's own script or test, a sibling's copy, the catalog, an installed skill |
| 1 | **Fix the code** | the defect lives in code this project owns |
| 2 | **A check the project already runs** | its tests / pre-commit / ship-check — enrolled so it actually executes (a network check cannot be a pre-commit gate; hook it to an `analyze-context`/`update-context` step keyed on project state instead) |
| 3 | **A shared guard hook** | an OS / shell / git / harness trap any project can hit |
| 4 | **A path rule** | `.claude/rules/*.md` with `paths:` — a file-type authoring rule that should load only when a matching file is read |
| 5 | **A step in a skill that measurably fires** | only `update-context`, `analyze-context`, `receiving-code-review`; or code/constants inside a Workflow runnable (never prose in `orchestrate`) |
| 6 | **A project memory note** | the user's rulings and preferences; a technical lesson only as a holding pen that names its queued build item |
| 7 | **One line in the always-loaded core** | only behaviour that must fire everywhere with no trigger, and only through the bar below |
| 8 | **Reference** | searchable, never auto-loaded: incidents and worked examples |

**The route — a lesson stays in its project unless:** (a) it is a **platform / OS / harness trap**;
(b) a **second project** has the same mechanism — a **verified** row, checked with
`docket_corpus.py state <project> <id>` (it must not return `absent`), never a self-declared claim;
(c) the fix **edits a shared artifact** — a shared skill, hook, runnable, catalog entry or shared-toolkit
script; or (d) it is **catastrophic-if-wrong** (live external writes, sensitive or regulated personal
data, credentials, pushes/deploys, data destruction) → shared on the **first** bite, written at
mechanism level only, with no incident detail.

**Route by the ownership of the remedy, not by what the incident touched.** Having *used* a shared skill
while hitting a problem does not make the remedy shared; a fix confined to this project's own code,
checks or instructions stays here. A fix that genuinely edits a shared artifact is route (c) even when
one project has felt it. Split into two lessons only when an independent project-local change also
exists.

**The global-rulebook bar.** Rung 7 — or any lesson whose target is the global `CLAUDE.md` /
`AGENTS.md` — needs one of two gates, named in the lesson: **second bite** (route b, verified) or
**structurally unscopeable** (a platform/toolchain/harness property no project can own; name the
layer). A once-measured kernel is not wrong — it belongs where one data point lives, with a
`promote-on: second bite` note. The flat `~/.claude/upgrade_bar.py` module enforces this mechanically
at filing (`file-inbox.py --lesson`) and again at ingest, when the central tooling repo files the
lesson into its docket.

**Central lessons (routes a-d) are filed as a new committed inbox file** at the central tooling repo's
root (`DOCKET-INBOX-<date>-<project>-<host>.md`), never an uncommitted edit to a live central doc,
through the atomic filer, which refuses a lesson without valid front matter:

```bash
python $HOME/.claude/file-inbox.py --repo <central-repo> --branch main \
  --auto-name --project <this project> --lesson --message "<msg>" --content <tmpfile>
```

The filer builds the commit in a *temporary* index rather than the shared one (`git read-tree` →
`git update-index --add` the single file → `git write-tree` → `git commit-tree` → a compare-and-swap
`git update-ref`), so it is sweep-immune in both directions (no other session's staged work rides
along, and yours never rides on theirs), lands on the branch you name regardless of what is checked
out, and retries a concurrent tip move instead of losing it. `--auto-name` adds this machine's name, so
two machines filing on the same day never pick the same file name.

```markdown
---
origin_project: <this project>
route: <a|b|c|d>
second_bite: <other project>:<row id>
mechanism: <one line naming the failure mechanism>
target: <the file or tool that would change>
---
<the lesson: the five fields from Step 3; for route d, mechanism only>
```

`second_bite` is required for route b and omitted otherwise.

Show the receipt (path + short sha): "filed" means a quotable commit. The next central session
processes the inbox under these same rules — builds it, lists it, notes it, or hands it back.

**Recording is separate from queuing.** A project lesson that is not this session's build goes in one of
three files at the project root, all in one form: a `## YYYY-MM-DD · <title>` heading per item, then
`- **Lesson:**`, `- **Better because:**` (one line in plain words, no file names), `- **Target:**`,
`- **RED:**`, `- **Source:**` bullets (plus `- **Partial:**` once a stopped helper's work is parked, Step 5
item 4, and an optional `- **Needs own session:** <why>`, Step 5).

- **`UPGRADE-QUEUE.md`: Build next, about 10. File order is build order.** What the user has chosen comes
  first, unless something is seriously broken right now. **The user's picks go to the top.** Everything
  else competes on benefit, full cost and confidence; age only breaks ties.
- **`UPGRADE-NEXT.md`: Up next, in order.** A lesson that passes Step 3 goes in `UPGRADE-NEXT.md`, or in
  `UPGRADE-QUEUE.md` at its place in the order if it beats what's there.
- **`UPGRADE-NOTES.md`: recorded, not owed a build.** Anything else goes in `UPGRADE-NOTES.md`, findable by
  Step 2's search, with a one-line reason. Recording stays free. Another sighting adds a date and is a
  reason to look again, not automatic approval. A session that hits a problem held here is told it's
  already known.

A full list shows as one briefing line and is never a question for the user: a full list sends a new
lesson to `UPGRADE-NEXT.md` or notes, unless it beats an entry there, which then moves down (Step 5 item 2).

## Step 5 — Build one per session, early (never at a wrap)

**A wrap never builds, and neither does a departure.** A session's one build starts early: after its
briefing, or at a mid-session firing. The rest of this step lives, with its numbered items, in
`build-step.md` beside this file, so "Step 5 item N" here and in other skills means item N there.
Before choosing, starting, checking, landing or parking a build, moving entries onto the build list or
recording a build's adoption, read `~/.claude/skills/reflect-upgrades/build-step.md` whole and follow it.

## Step 6 — Report and record

Lead with plain-language outcome lines first — one short line per surviving lesson, never a
pipe-delimited machine row or a multi-column table: put any action or decision the user owes first,
then state in plain words what changed or was decided and why from this session's evidence, its call
(`built`, `queued`, `noted`, `filed`, `strengthened`, `dedup`, or `reused`), and its honesty label,
with technical receipts (commit sha, filed path, route, or rung) after the plain outcome.

**Honesty labels are mandatory:** `proven-need` (this session hit it), `solid-extension` (real value,
no forcing incident), `speculative` (plausible, unproven). A session realistically yields 0-2 lessons;
at most one `speculative`, and 3+ items means the rule was not applied — re-run Step 3. Nothing
survives → one line: "No tooling upgrades warranted this session." That is a common, valid result.

**Record the verdict, whatever it is** (Bash tool only — line-continued fence):

```bash
python ~/.claude/upgrade-ledger.py record --layer <nudge|wrap|manual> \
  --status <built|queued|reused|noted|filed-central|filed-project|filed-catalog|strengthened-existing|dedup-existing|zero|other> \
  --candidate "<ref>@<central|project|catalog>[,...]" --reason "<short>" [--session <uuid>]
```

`--status` is the strongest outcome; list every ref, each tagged with where it **actually** landed
(`-` when none); `--reason` is required for `zero`/`other`. `--layer` is `wrap` from update-context,
`nudge` when prompted by `[upgrade-reflection]`, `manual` otherwise. A later **catch** or
**recurrence** is an event, with a repo-qualified id and an explicit owner — one name per meaning:

- it **caught, removed or prevented** something → `--event confirmed` (binds to the deploy it names;
  for a trailer-built upgrade `--mechanism-key upgrade-trailer --commit <sha>`, as the report prints it):
  `python $HOME/.claude/upgrade-ledger.py event --candidate <project>:<id> --owner <project> --event confirmed --mechanism-key <key> --commit <sha> --evidence-ref <where> --note "<what ran and what it caught>"`
- the **defect came back** after it shipped → `--event recurrence` (marks the mechanism ineffective):
  `python $HOME/.claude/upgrade-ledger.py event --candidate <project>:<id> --owner <project> --event recurrence --evidence-ref <where> --note "<how the defect came back>"`

A row recorded under the wrong name is corrected append-only, never edited:
`--event retracted --supersedes <its exact field-1 stamp> --note "<why>"`. The old name `observed` is
refused (it was written for both meanings; existing rows still read as recurrences).
If the tool is missing or fails, say so in the report — never silently skip.

**Never drop a surviving lesson.** `UPGRADE-NOTES.md` satisfies this: not owed a build is not lost. Each
named non-reason licensed a real near-drop: *"the docket is on
rotation-hold"* (a hold blocks structural rotation, never a queue line or an inbox filing); *"keep the
wrap diff small"*; *"context is high, wrap fast"*. Catching an unrecorded lesson in your own report
means going back and recording it before finishing — the user should never have to say "file it".

## Do NOT
- Build more than one upgrade per session, build on the main thread, or start a build at a wrap or a
  departure.
- Hold a wrap open for a build, leave one running at a wrap, or land one in closing mode: a wrap stops
  and parks a running build, as a departure does, and records a returned one (Step 5 item 4)
  (except a Codex build still writing: `build-step.md` item 4).
- Edit a live-write project's forbidden files (Step 5 item 6).
- Manufacture lessons to seem productive — Step 3 is the gate.
- Emit an unlabeled lesson or a raw pipe-delimited row, or re-propose something Step 2 found.
- Convert a lesson into an offer ("say the word and I'll queue it") — record it, then report.

## Companion hook

`hooks/upgrade-reflection-nudge.py` is a `UserPromptSubmit` hook that suggests this reflection
mid-session when the session produces a NEW signal, read from tool calls paired with their results in
the main transcript and every subagent and workflow agent transcript (structural fields only, never the
text of a result): `fail:<tool>` (3 or more errored calls of one tool in the main thread), `denied:<kind>`
(a hook, permission or user denial), `commit` (a `git commit` that ran and did not error; a background
one counts by its completion notice), `memory-write` (an edit to a `*/memory/*.md` file) and `edits`
(3 or more successful file edits). The work signals share **one nudge per piece of work** (one request of
the user's, through to the commit that lands it; a later piece fires at 25 file edits after a new
request); each trouble signal fires once per session. It injects a one-line non-blocking nudge naming
the new signals and the session id for the Step 6 record. Wire it in `~/.claude/settings.json` under
`UserPromptSubmit`. It needs `~/.claude/hooklib.py` (installed from this repo's `scripts/` folder;
without it the hook is silent). Env tunables: `UPGRADE_NUDGE_EDIT_THRESHOLD` (default 3),
`UPGRADE_NUDGE_FAIL_THRESHOLD` (default 3), `UPGRADE_NUDGE_PIECE_THRESHOLD` (default 25),
`UPGRADE_NUDGE_SCAN_BUDGET_S` (default 3); `UPGRADE_NUDGE_DISABLE=1` silences it. Pure stdlib,
ASCII-only, fails open; its state and a `fires.log` row per fire live under
`~/.claude/run/upgrade-nudge/`.

## Related
- `update-context` — invokes this at every wrap (Steps 1-4 and 6; a wrap starts no build, and stops
  and parks a running one per Step 5 item 4); its shipped / learned / decided signal feeds Step 1.
- `hooks/upgrade-reflection-nudge.py` — the mid-session `UserPromptSubmit` suggestion keyed on real
  failure and commit signals (tool results paired with their calls, subagent transcripts included;
  above).
- `analyze-context` — prints each project's pending inbox filings, upgrade queue and recent `Upgrade:`
  trailers in every briefing, so nothing here waits on anyone remembering it; a non-empty queue there
  is where a session's build starts (Step 5).
- `SELF-AUDIT.md` (central tooling repo root) — the own-miss stream (Step 1).
- `/opportunity-scan` (ships in this repo's `project-scans/`) — the generative counterpart:
  capabilities a project should have but has never been hurt for lacking.
- Shared tools this skill calls, each installed flat into `~/.claude/` from this repo's `scripts/`
  folder: `upgrade-ledger.py` (Step 6), `file-inbox.py` and `upgrade_bar.py` (Step 4), `hooklib.py`
  (the companion hook), and, for builds (`build-step.md`), `codex-ask.py` with its `codex_budget.py`,
  `git_child_env.py` and the optional `machine_load.py`.
