# Claude and Codex: the review-and-build workflow

Claude Code is the centre of this setup. Codex (OpenAI's coding agent) is a second model that
Claude calls for three kinds of work: **reviews** of Claude's work, **briefed builds** that Claude
checks before they land, and **helper jobs** (reading, tracing, analysis, research) that save
Claude's own tokens. All of it runs under a weekly budget on the user's Codex account, and none of
it lets Codex decide what lands.

One script, `codex-ask.py`, is the only way a Claude session starts Codex. It holds the budget,
the model table, the project checks, the prompt prefixes, the run and the call log. Guards close
every other route. Its two read-only printouts are the live source of the rules:

```bash
python ~/.claude/codex-ask.py --rules    # the modes, limits and floors, printed from the policy data
python ~/.claude/codex-ask.py --routes   # which work goes where, and how Claude checks each result
```

Neither makes a model call. Where this page and `--rules` ever differ, `--rules` wins.

A note on words. "The user" is the person whose Codex account this is. Two command-line flags
keep their historical names, `--owner-said` and `--owner-asked`: "owner" there means the account
owner, the user. `G#NNN` tokens in the scripts are opaque provenance citations into the author's
private docket; every rule they mark is stated in full where it appears.

## Contents

1. [The pieces](#1-the-pieces)
2. [Reviews](#2-reviews)
3. [Builds](#3-builds)
4. [Helper jobs](#4-helper-jobs)
5. [The budget](#5-the-budget)
6. [Projects that may hold personal data](#6-projects-that-may-hold-personal-data)
7. [Guards and housekeeping](#7-guards-and-housekeeping)
8. [Codex's own rules](#8-codexs-own-rules)
9. [Prompt style](#9-prompt-style)
10. [Install and use](#10-install-and-use)
11. [Known limits](#11-known-limits)

## 1. The pieces

| File | Installs to | What it does |
|---|---|---|
| `scripts/codex-ask.py` | `~/.claude/` | The one way in: `--kind` runs, `--status`, `--rules`, `--routes`, `--outcome`, `--report`, `--receipt`, `--burn` |
| `scripts/codex_budget.py` | `~/.claude/` | The policy data and the budget gate: meter readings, freshness, caps, the pace line, slots, reserves, burn and credits modes, the status line |
| `scripts/codex_triggers.py` | `~/.claude/` | The queue and worker for automatic commit reviews and plan second opinions, and the per-project privacy rules |
| `scripts/codex-triggers-hook.py` | `~/.claude/` | The hook that turns Claude Code events into trigger submissions and delivers finished reviews |
| `scripts/codex_see.py` | `~/.claude/` | Screenshots on request while a `ui` job runs (Codex's own browser cannot start in its sandbox) |
| `scripts/codex-mcp-guard.py` | `~/.claude/` | Denies every Codex MCP tool call, so `codex-ask.py` stays the only route |
| `scripts/prune-codex-runs.py` | `~/.claude/` | Dry-run-first cleanup of the run folder `~/.claude/run/codex/` |
| `codex/codex-triggers.example.json` | `~/.claude/codex-triggers.json` | Which projects opt in to automatic reviews, and what may never be sent |
| `codex/agent-home-AGENTS.md` | `~/.codex-openai/AGENTS.md` | The rules Codex reads on every `codex-ask` call |
| `codex/global-AGENTS.md` | `~/.codex/AGENTS.md` | The rules for the user's own Codex sessions |
| `codex/agents/*.toml` | `~/.codex/agents/` | Codex's three helper agent types |
| `codex/skills/<name>/` | `~/.agents/skills/<name>/` | Codex adapters of the Claude skills and commands |
| `codex/skill_sources.py`, `codex/skill-sources.json` | stays in the repo | Checks which Codex skill adapts which Claude procedure, and refuses blind copies |
| `codex/skill_parity.py` | stays in the repo | Fails when a paired skill changed on either side without a joint review |
| `codex/wrap_verify.py` | stays in the repo | Starts and reconciles the central repo's test tier after a Codex wrap |
| `codex/guards/` | `~/.codex/continuity-guards/` | A PreToolUse hook that gives Codex sessions the same shell, edit and dispatch guards Claude has |

The scripts import three companion modules that ship in `scripts/` beside them: `hooklib.py`
(hook parsing and rule events), `git_child_env.py` (a clean environment for child git) and
`machine_load.py` (the machine-wide test-tier queue). Screenshots for `ui` jobs and page
sandboxes come from `codex-page.py` in the site tools; landings come from the reflect-upgrades
skill's `land-build.py`.

Every Codex call runs with `CODEX_HOME=~/.codex-openai`, the **agent home**: a separate Codex
home with no trusted-project entries, so a call never inherits the trust the user's own Codex app
grants to their projects. Every call is read-only except `ui`, which writes only inside a
sandbox folder outside any git repo.

**The folder gate.** Codex's read-only sandbox limits writes, not reads, so every call is pointed
at one project folder, and its `--cwd` is checked first, as given and once links and junctions are
resolved. A call is refused (exit 3) when its `--cwd` is the home folder, a drive root or not a
folder at all; when it is a folder whose access list grants nobody but SYSTEM, Administrators and
OWNER RIGHTS (Windows: Codex's sandbox cannot read it, and such a call once ran and "succeeded"
with an answer saying the workspace was blocked; make scratch folders with `mktemp -d` or
`os.makedirs` under Temp, not Python's `tempfile.mkdtemp`); and, for a `ui` call, when it is
inside any git repo, since Codex never writes in a repo.

## 2. Reviews

### 2.1 The review ladder

Claude names the rung out loud before it dispatches any review: unchecked fleets once ran to
40-49% of a week's plan draw, and the dispatch line is the whole guard.

**Step 0, the hedge test, comes first.** Does the target ship its own fresh tests, mutation checks
and a seeded positive? Then it is hedged, even on a contract surface: run the light Claude tier as
the tests-and-coverage lens and escalate only if that lens finds a hole. The hedge test is not a
rung; it decides which rung you enter. (Measured once: a 6-lens, 3-vote fleet ran 133 agents for
about 3 hours and produced zero acted-on findings, because the dispatcher went straight to "write
path, so the top rung" and never read the carve-out.)

Only an unhedged target is sized by the rungs:

1. **The Codex rung**, the default for **sub-contract** review work: docs, prose and process
   diffs, codifications, hedged or already-audited code, logic off the write path. Run only
   through `codex-ask.py --kind review` or `--kind review-deep`. A clean or already-hedged diff
   skips to a minimal light pass or nothing: a second lineage changes which errors get caught,
   not the signal-to-noise floor. When `codex-ask` refuses (budget, slots, policy), the review
   falls to rung 2.
2. **The light Claude tier**, when Codex refuses, and for mechanical or reproduction-bound
   questions: one skeptical pass, or one or two lenses with one or two votes.
3. **The full Claude fleet** leads on contract and safety surfaces (money, keys and secrets,
   auth, database and state files, declared contracts) and on genuinely unaudited write paths
   (matchers, filing and registration gates, attribution: the logic that decides what gets
   written, filed or matched). Codex is **added** there as a cross-vendor lens when its diversity
   earns its 1-3% (roughly what one deep review draws from the weekly meter: a measured median of
   1 point at xhigh, 3 at ultra), and **never substituted** for the fleet. Codex takes the
   sub-contract mass, not the contract surface.

Codex is the review rung's external lineage, **not** a `verifierModel` route: a fleet's verifiers
stay Claude models (prefer a different model from the one that authored the change, and never let
the authoring model be a write-path decision's sole certifier). The completeness critic stays with
Claude too. Review is never every-commit at any rung: pick the rung by the review axis, not by
habit. Adjudication stays with Claude, anchored to the bytes.

### 2.2 The review kinds

| `--kind` | Use it for |
|---|---|
| `review` | an ordinary review: docs, process, codifications, ordinary or hedged code, every Claude-written landing |
| `review-deep` | the added lens on write paths and contract or safety surfaces |
| `second-opinion` | a design or plan before it reaches the user |
| `root-cause` | a stuck bug: on request, and automatically when a plan step fails verification twice |

Each sends Codex the validated minimal prefix, `Review. Dont character limit yourself`, a blank
line, then the prompt file verbatim. The prompt file is Claude's full write-up: repo path,
branch, commits or files, what changed and why, the evidence so far, and for a root cause the
symptom, the reproduction, the logs, each fix tried and its result, and the current hypotheses
labelled as hypotheses. Codex reads the actual diff itself.

### 2.3 When Claude asks without being asked

The skills start these calls in the background at fixed steps, so a review does not depend on
anyone remembering it:

- **brainstorm, Step 1:** before Claude forms a design, it writes the problem (the user's words,
  what done means, constraints, evidence paths, and no design or lean of its own) to a file and
  starts `--kind helper --task propose`. Claude writes its own lean down before opening the
  answer, and the design it presents shows Codex's take beside its own: where they differ and
  what Claude kept or changed.
- **brainstorm, Step 3:** a heavyweight or write-path design gets `--kind second-opinion` on the
  draft before it is presented.
- **write-plan:** a plan of more than a couple of small tasks gets `--kind second-opinion` on the
  saved draft while the self-review runs.
- **execute-plan:** when verification fails twice on the same step, the session starts systematic
  debugging and, at the same moment, `--kind root-cause`. Debugging carries on; when Codex
  returns, the experiment it proposes (or one that tells its explanation from Claude's) runs
  before either explanation is believed.
- **land-build.py:** every Claude-written landing starts `--kind review` on the branch's diff
  against its merge-base, before the commit, and collects it after the verify (a bounded wait,
  15 minutes by default). It prints `CODEX REVIEW RETURNED <call-id> answer=<path>` with the range
  reviewed. A refusal is one line and never blocks the landing. `--no-codex-review` skips a
  trivial or mechanical diff, one Codex already reviewed this session, or content the project's
  rules keep out of a prompt.
- **Before anything is called ready** that someone will sign, post, file or be audited on (legal,
  regulatory, compliance or customer-facing work): `--kind review` on the version about to be
  called ready, never deferred to "the final version". (Measured once: a document set reached
  "ready" with no review, and the late review found about 30 findings, one a legal conflict.)
- **Before a non-trivial plan, verdict or recommendation reaches the user:** `--kind
  second-opinion`. (Measured once: a verdict went out unchecked, and the second opinion run
  afterwards changed the analysis twice.)
- **design-variants on a website project:** when `--status` shows room, one of the variants is
  Codex's (`--kind ui`, below).

### 2.4 Automatic commit reviews and plan second opinions

`codex-triggers-hook.py` watches Claude Code's own events and queues reviews with no prompt from
anyone:

- **A commit** (a `git commit` through the Bash or PowerShell tool, read from the harness's commit
  receipt; for a quiet commit with no receipt, this session's own recent commits that carry its
  `Claude-Session` trailer) queues a commit review.
- **A plan file** written to a `docs/superpowers/plans/` folder queues a plan second opinion.
- **`ExitPlanMode`** queues an advisory second opinion on the plan just shown.

A background worker (`codex_triggers.py worker`) waits for each target to settle (60 seconds for
a commit, 120 for a plan, so a quick amend or a rewrite replaces it), then skips anything not
worth a call:

- a project that has not opted in, or has that trigger turned off, in `~/.claude/codex-triggers.json`;
- a build branch (`codex/...`, `build/...`, or a branch a build call names), a merge commit, a
  commit amended or rebased away, or a commit marked by a wrap or upgrade trailer;
- docs-only or mechanical diffs (`skip_globs`), and changes under `min_churn` (40 lines) unless they
  touch a high-impact path (guards, hooks, budgets, landing code, config);
- a plan with fewer than 3 tasks that names no sensitive subject (write paths, guards, hooks,
  money, payment, keys, secrets, tokens, personal data, credentials);
- anything a manual review in the same session already covered.

It also screens what would be sent: paths under the never-send globs (`.env` files, credentials,
secrets, keys, local config, memory folders) are withheld, the packet says how many, and any
never-send pattern (private keys, API tokens, password assignments, a `codex: never-send` marker)
anywhere in the packet stops it. A packet over 120 KB is cut to its stat plus the first 120 KB.

Admission is stricter than for manual calls: an automatic call starts only while the weekly meter
reads under **70%** (`auto_cap_percent`), since one call can carry usage past the line by its own
size. A target held by the budget or by busy slots waits and retries; it expires after 24 hours
and is dropped after 3 failed attempts.

**Delivery.** A finished review is shown at the start of the next prompt in the session that made
the commit or plan, as one line: what was reviewed, the call id, the answer path, and the
instruction to check each point against the files, fix what holds, and record the outcome. If
that session has been quiet for 30 minutes, another session in the same worktree gets it (a
review made in a since-removed worktree goes to the repo's main checkout). After three showings
with no outcome it is marked unanswered.

### 2.5 How Claude checks a finding

A Codex answer is a claim. Before acting on any point, Claude opens the lines it cites and checks
the point against the real files (receiving-code-review discipline; direct inspection for up to
three or four points, never a reflexive fleet to receive a review). What holds and is worth fixing
now is fixed; a point not fixed on the spot goes through the normal lesson route. A disagreement
reaches the user as one line, `Codex said X; I kept|changed it because Y`, never as a menu. Then
the call gets its mark, the same session:

```bash
python ~/.claude/codex-ask.py --outcome <call-id> changed|nothing-new --note "<what changed, or why not>"
```

`changed` means the user accepted an item or code changed; findings alone are `nothing-new`. The
call log, not anyone's impression, is the scorecard: `--report` counts calls that changed
something, per kind, and the calls still unmarked. A kind whose calls rarely change anything gets
cut back, and the cut is a recorded decision, not a quiet habit change.

## 3. Builds

Codex builds briefed work too, under `--kind implement`. It runs **read-only** and returns a
patch; Claude applies it, proves it and has it checked before it lands.

**What goes to Codex first:** a queue item or fix-forward with a clear "done" line, in any
project: a script, a guard card, a test, a mutation battery, a website tool, a doc that states
facts. **What stays Claude-written:** the rulebook, memory and skill instruction text; anything
touching money, keys, sign-ins or personal data; work that needs a browser, the user's sign-ins
or a question to the user mid-build.

**The brief** (one file, written once) carries: the queue entry, the closed list of files Codex
may change ("plus any file the project's commit hook requires for these, each named in your
report"), the behaviour wanted, the RED and GREEN evidence and mutation rows, the test command,
the project's house checks and lint list as its own runner prints them (never a hand list), and
what done means. **A mutation proof is delivered as a committed harness**, in the project's own
harness folder (the brief names it and a model file) or inside the build's own test file, never
as a scratch run, and the brief's list of files Codex may change includes that harness. (Measured
once: two builds in one project proved their guards from a scratch copy and deleted it; each cost
a second build.)

**The run:**

```bash
git worktree add ../<repo>-<topic> -b codex/<topic> <local HEAD sha>
python ~/.claude/codex-ask.py --kind implement --risk routine|high --task-id <slug> \
       --cwd <that worktree> --prompt-file <brief>          # in the background
```

The `--cwd` must be a linked git worktree's top folder (never a main checkout) with nothing
uncommitted or untracked. It is checked before the slots and again right before Codex starts;
a change of branch, HEAD or cleanliness in between is refused. The prompt names the base commit.
Afterwards the diff in Codex's answer is saved as `<call dir>/patch.diff` and `git apply --check`
runs in the worktree; `codex-ask` never applies it. The last line ends `applies=true` or
`applies=false`, and `applies=false` is no usable build, even at exit 0. A build that names no
`--risk` is treated as `high`: the lighter check is never the silent default.

**The check, by risk** (`--routes` prints the same table):

- **routine** (a reversible build with good tests): one pass by a Claude session other than the
  one that drove the build. It reads the whole patch before anything runs, proves the new test
  fails on the base for the reason the brief names (an import error or a missing option is not
  that reason) and passes on the build, runs the mutation rows and the project's commit hook on
  the staged result, and judges the code. One pass is both proof and review. A docs-only build has
  no test to fail: the checker checks each changed claim against its source instead.
- **high** (stateful writes, filing or matching decisions, money, sign-ins, attribution, shared
  budgets or guards, anything destructive, and every build that named no risk): the same, plus a
  fresh Claude reviewer with no part in the build, challenging the behaviour and the tests
  themselves. A green test written by the same author can encode the same mistake.

Codex's own test runs help it; they are never the proof. **Codex never certifies its own work.**

**The session checks the checker, not the code.** It reads the checker's report, not the diff,
against what the user asked for: the risk is named right, every stage ran, nothing changed outside
the files named, and the tree is the branch tip's. It opens the diff only on a doubt, an exception
or a repair, and never repeats the proof.

**On a failure** the checker says first what failed: the build, the test, the old-code proof, the
machine, or a failure already present on the base. Only a wrong build goes back to Codex, once,
with two or three sentences on the cause (the same `--task-id`, so it is attempt 2 of one task),
and the same checker goes back to the retry. The failing-first proof stays on the original base.
After that the checker repairs it or it is dropped, and a repair makes the checker its author, so
the session reads that repair's diff before the landing.

**The landing.** The check writes a review file outside the worktree whose first line is
`TREE <the branch tip's tree sha>`, with `REVIEWER-SESSION: <id>` and `BUILD-SESSION: <id>` (they
must differ), `BRIEF:`, `CHECKS:` and `VERDICT: PASS`. `land-build.py --build-review <file>` lands
it and refuses a missing, failing or stale review for any `codex/` branch or branch a build call
names. A fix after the review changes the tree and needs a new review. No Codex review starts on a
Codex-written build; Codex keeps reviewing Claude's landings.

**Afterwards:**

```bash
python ~/.claude/codex-ask.py --outcome <call-id> landed-clean|landed-retry|landed-repaired|dropped \
       [--note "..."] [--claude-minutes N] [--claude-tokens N]
python ~/.claude/codex-ask.py --fix-forward <call-id> none|seen [--note "..."]   # 7 days after it lands
```

`landed-repaired` needs a note saying what Claude repaired and how serious. The outcome prints a
`CODEX BUILD SUMMARY` block (model, effort, time, cost, result over every attempt), and the message
that tells the user a Codex build finished carries it.

**A build caught by a wrap.** A Codex build still writing is never stopped: its worktree stays. One
whose patch is back but unchecked is applied, not run, and parked. Either way the queue entry
records the call id, the machine, the risk, the worktree and the base, and the build is picked up
on a branch named `codex/<topic>`, never `build/<topic>`: the call's record names the old branch,
so only the name tells the landing step that Codex wrote it and Claude must check it.

## 4. Helper jobs

Where Claude splits off work, it reads `--routes` first. Hard limits come first, then the cheapest
route for Claude; a cheap route never outweighs a hard limit.

**Hard limits:** work that needs a browser, the user's sign-ins, a connector, or the user mid-job
stays with Claude (Codex may still do a separable reading part). The rulebook, memory and skill
instructions are Claude-written; Codex may research and challenge them. Personal data, money,
keys and sign-ins: Claude writes; Codex reviews the code that handles them, never the data, and
no personal data, credentials or secrets go to Codex.

**Routes:**

| The work | Route | Claude's check before using it |
|---|---|---|
| one lookup, a count, a small edit | Claude directly (a hand-off costs more than the job) | none |
| trace how something works across code, tests, docs and history | `--kind helper --task trace` | open the cited lines it acts on |
| analyze logs, transcripts, call records, spreadsheets | `--kind helper --task analyze` | re-run the number that decides anything; check the cohort and denominator |
| draft tests, fixtures, mutation rows | `--kind helper --task tests` | Claude runs them; each must fail on the old code for the stated reason |
| public research | `--kind helper --task research` | open the sources it actually relies on |
| challenge a plan, a diagnosis or a hypothesis | `--kind helper --task challenge` (or a review kind) | weigh each point against the real files |
| design a change before Claude drafts one | `--kind helper --task propose` | show its design beside Claude's |
| a bounded build with a clear done line | `--kind implement --risk routine\|high` | by its risk (section 3) |
| unclear requirements, the user's decisions, priorities | Claude, with Codex supplying evidence | none |

A helper job is read-only and answers first, then its evidence: every source it opened (file and
line), every command it ran and its result, and what it could not check (the prefix tells it
`Help with this. Change no file.`). Claude opens only the lines it acts on and never redoes the
job. A `tests` job's drafted diff is kept at `<call dir>/patch.diff`, unapplied. Every job is
started in the background; the session carries on or ends its turn, and the completion notice
brings the answer (no waiting loops). Mark it:

```bash
python ~/.claude/codex-ask.py --outcome <call-id> used|corrected-minor|corrected-serious|rejected --note "..."
```

All but `used` need a note. A retry passes the first attempt's id as `--task-id`, so it counts as
attempt 2 of one task, never a second task.

**A Claude reader says why Codex cannot take the job.** A read-only Claude helper's brief starts
with `Route: Claude -- <reason>` (a browser or sign-in, a connector, personal data, money, keys,
secrets or credentials, checking Codex's own work, the user mid-job, briefing speed, a guard,
hook, rulebook or skill text, a review-fleet lens, a review owed, or `Codex refused <call id>`). The shell guard set's
`codex-route` card stops a reader dispatch without it, so a reading job with none of those reasons
goes to the Codex helper instead.

**UI work.** `--kind ui` gives Codex one design variant on a website project, with image
generation on. Its `--cwd` is a plain folder copy of the page outside every git repo (refused
inside one), and it writes only there: the sandbox's temp-folder grants are switched off, because
a write to `..` from a folder under Temp once landed. Codex's own browser cannot start in its
Windows sandbox, so `codex_see.py` renders on request: the prompt names
`python .render/<call-id>/see.py site/page.html`, a watcher outside the sandbox renders through
`codex-page.py shots`, and Codex reads the PNGs. Requests are treated as untrusted (capped in
number, size and time, links refused, UNC paths never resolved). Pass fresh screenshots with
`--image` too. The user's pick is the outcome: `changed` if Codex's variant is picked in whole or
in part, else `nothing-new`. An unfinished brief (one still holding `TODO(Claude)`) is refused,
exit 7.

## 5. The budget

The budget is the account's weekly Codex meter: the percent used of the 7-day window and its reset
time. The user's own direct use of Codex is never gated; it only moves the same meter.

### 5.1 The lines

- **85% for agents.** No agent-started call begins once the meter would pass 85%: the last 15% of
  every week is the user's. A call is admitted while `used + its reserve + the reservations of
  calls already running <= 85`.
- **60% and the pace line for builds and helper jobs.** A build or a helper job is work, not a
  check, so it starts only while the meter is under **60%** and under the **pace line**,
  `10% + 50% x the share of the week gone`. The line reads 10% as a week starts, 22.5% after a
  quarter, 35% at mid-week, 47.5% at three quarters and 60% at the end, so work cannot spend the
  week early. At or over 60%: exit 2 (`build-cap`). Under 60% but over the pace line: exit 6
  (`build-pace`), since the line rises and waiting helps. In a burn, the burn's cap replaces
  **both** lines, the 60% and the pace line, for builds and helper jobs alike; in credits mode
  neither stops anything, as for every kind.
- **70% for automatic triggers** (section 2.4).

These are admission thresholds, not hard ceilings: a call can cost more than its reserve, and the
user's own use and the other machine can move the meter after a call was admitted.

**The reserve** for a call is the 90th percentile of measured per-call costs (meter after minus
before, never under 1.0 point) for its model, kind, effort and speed, once that key has 5 measured
calls. With fewer, it is the model's figure over all its kinds, but never under **3.0** points
(that figure can be built from cheap kinds, and an unmeasured broad call needs a cautious
estimate); a model with fewer than 5 measured calls uses 3.0. Failed and timed-out calls that were
measured count, since a timeout can be the costliest call. Calls that overlapped another, ran in
credits mode or crossed a weekly reset are left out.

**Slots:** 2 calls at once per project and 16 on the machine in normal mode; 4 per project in a
burn; at most **2 builds** at once on the machine, all projects together. A worktree counts as its
main checkout, and a page sandbox as its source repo. Slots are OS-held locks, released by the OS
when their holder exits.

### 5.2 Models, effort and speed per kind

| `--kind` | Default model | May also run | Effort | Speed |
|---|---|---|---|---|
| `second-opinion` | gpt-6.3-astra | gpt-6-astra | xhigh | Fast |
| `root-cause` | gpt-6.3-astra | gpt-6-astra | xhigh | Fast |
| `review-deep` | gpt-6.3-astra | gpt-6-astra | xhigh | Fast |
| `review` | gpt-6.1-sol | gpt-6.3-astra | xhigh | Standard |
| `ui` | gpt-6.1-sol | gpt-6.3-astra | xhigh | Standard |
| `implement` | gpt-6.3-astra | gpt-6.2-astra | xhigh | Standard |
| `helper` | gpt-6.2-sol | gpt-6.3-astra (analyze, challenge, propose only) | xhigh | Fast |

- **The floor.** Nothing runs below xhigh, and a kind runs only the models its row names
  (`ALLOWED_MODELS` is an allow-list, so a new, weaker model is out by default). The rule behind
  it: never base work on a low-effort opinion from a weak model. `--model` may only pick another
  model from the row.
- **Higher effort.** `max` or `ultra` runs only with `--owner-asked "<the user's words>"` for that
  call, or in a burn (which allows them but never raises effort by itself).
- **Speed.** Fast mode (service tier `priority`) is on for every kind except `review`, `ui` and
  `implement`, which run at Standard speed: Fast draws the meter about 2 to 2.5 times as hard, and
  those kinds once took a fresh week from 1% to 59% in under a day. A Standard call is refused while
  the agent home's `config.toml`, or a project `.codex/config.toml` between the `--cwd` and the top
  of its work tree, sets a service tier, so no Fast setting leaks into it.
- **Never a silent downgrade.** When the budget cannot cover a call, it is refused, the caller says
  so in one line and carries on without Codex. Nothing retries on a cheaper model or a lower effort.
  An effort refusal (token `effort-refused`) stops a run of jobs; it never carries on at lower
  effort unless the user says so.
- **Trials.** `--trial build-sol|check-sol|check-astra` runs a named model comparison on its own
  kinds at Standard speed; a trial's model is never allowed as a plain `--model`.

### 5.3 Where the reading comes from

Right before each call, while holding its slots, `codex-ask` takes the account's own meter
reading through Codex's app server (`account/rateLimits/read`, no model call, about a second),
and again after the call to measure its cost. It sends the app server only `initialize`,
`initialized` and that read. When the read fails, the fallback is the newest reading under 30
minutes old in Codex's session logs, else one tiny ping call (`gpt-6-luna` at low effort, its
answer discarded). No usable reading means no call (exit 4): a missing check never authorizes
spend.

### 5.4 Burn mode, credits mode and bank resets

- **Burn mode** spends the user's own 15%. It starts only when the user says "burn" or "spend my
  Codex" as an instruction now (a document or an old prompt that mentions a burn is not one;
  "think big" means wider questions in normal mode):
  `python ~/.claude/codex-ask.py --burn --cap 99 --until "YYYY-MM-DD 23:59" --owner-said "<their words>"`.
  It covers only the project it is set from unless `--machine-wide` and the user's words cover
  more. The cap defaults to 99% (100% only when the user names it); the end defaults to 23:59
  today, or 06:00 when that is more than 18 hours away, and no burn lasts more than 18 hours. In a
  burn no reserve is held for the incoming call, 4 calls run per project, the burn's cap replaces
  both the 60% line and the pace line for builds and helper jobs, and max or ultra are allowed
  without a per-call word. One burn at a time. If the permission layer refuses a burn,
  the session stops and gives the user the exact command; it never works around it.
  `--burn-clear` ends it early.
- **Credits mode** (`--burn --credits --until "<at most 24 hours away>" --owner-said "..."`) runs
  past a full meter on credits the user bought. It starts only when the user says their credits
  are loaded or tells you to use them, as an instruction now; a document or an old prompt that
  mentions credits is not an instruction. It covers every project on the machine and ends by
  itself at its end time, or with `--burn-clear`. The meter stops no call while it is on, and calls
  at once are as in a burn (4 per project, 16 on the machine). Effort is the one thing it does not
  loosen: max or ultra still need the user's words for that call, since credits cost real money.
  Everything else is as in a burn.
- **What no mode changes:** the model floor, the read-only sandbox, that nothing from a sweep is
  built before the user's yes, and that Codex never decides what gets written or filed.
- **Bank resets** (a banked meter reset some plans carry) are the user's, by hand only. No agent
  or script ever spends one; the script never sends that request. Within 2 days of a reset's
  expiry, the first `--status` on the machine mentions it once, as information.

### 5.5 Reading the budget and the log

```bash
python ~/.claude/codex-ask.py --status [--no-ping] [--cwd DIR]   # one line: used %, cap, reset time, mode, slots
python ~/.claude/codex-ask.py --report [--since YYYY-MM-DD]      # calls by kind and model, costs, outcomes, unmarked calls
python ~/.claude/codex-ask.py --receipt [--since TIME] [--cwd DIR]  # what this project's calls did, read-only
python ~/.claude/codex-ask.py --holders --cwd DIR                 # who holds the slots a call here would need
python ~/.claude/codex-ask.py --effort-check max                  # is max effort available now, and why
```

**Exit codes** (every refusal also prints `CODEX-ASK <call-id> <exit> refused=<token>:<reason>`,
so callers read a token, never English): 0 ran; 2 the meter stopped it (`over-cap`, `build-cap`);
3 policy (`policy`, `effort-refused`); 4 no usable reading; 5 Codex failed or timed out; 6 no
room right now, waiting can help (`project-slots`, `machine-slots`, `build-slots`,
`running-reserve`, `build-pace`, `admission-busy`, `cancelled`); 7 an unfinished ui brief; 64 a
usage error. `--wait-lock MIN` waits out an exit 6 in line instead of refusing, in the order
callers queued.

## 6. Projects that may hold personal data

**First, whether private code may go to Codex at all.** Send private project code to Codex only
from an account that does not train on your data. Check that your own
account does not train on your data before you send it private code; if it does, turn that off or
keep private projects out of `codex-triggers.json` and out of your prompts. (The separate agent
home is a different protection: it stops a call inheriting your app's project trust, not
training.) A read-only Codex call still transmits whatever it reads, so each project's own rules
still decide what a prompt may carry.

A project that handles sensitive personal data uses Codex like any other; its own rules decide
what a prompt may carry, and its entry in `~/.claude/codex-triggers.json` isolates it. The example
config's `sensitive-data-project` shows the shape:

- **Plans are off by default** (`"plan": false`). A plan can name people, so a plans-off project's
  plan text is never even written to the trigger store.
- **Reviews and every read-only call run sealed** (`"isolate_cwd": true`). Codex's sandbox stops
  writes, not reads, and pointing it at the repo would let it read logs, records and exports. So
  a sealed call starts Codex in a fresh folder in Temp holding a copy of only the tracked files
  that `send_globs` allows (code files) and neither the never-send globs nor the never-send
  patterns withhold. Any mention of the repo's folders, in any spelling (either slash, `~`,
  `$HOME`, `%USERPROFILE%`, `.` and `..` detours), is rewritten to `.` in the prompt, in every
  copied file and in the environment, which also drops `CLAUDE_PROJECT_DIR`, `OLDPWD` and any
  variable naming those folders. The folder is deleted when the call ends. Builds and `ui` calls
  keep their own folders (a clean worktree; a plain page copy).
- **The seal cannot be skipped.** No flag turns it off. A trigger config that cannot be read, or a
  seal that cannot be made, refuses the call. A prompt that matches a never-send pattern is
  refused and the reason names only the pattern's number. A sealed call takes no `--image` (an
  image cannot be screened), and its `--cwd` must be the repo's top folder.
- **Extra never-send rules** (`extra_never_send_globs`, `extra_never_send_patterns`) withhold the
  project's data folders and data file types and stop on identifiers such as dates of birth.
- **A commit review's label is the short sha alone**, since a commit subject can name a person.

Codex is never told where such a repo is, but its sandbox does not stop it from reading elsewhere
on the disk if it goes looking. The seal keeps the data out of what Codex is handed; it is not a
wall.

## 7. Guards and housekeeping

- **`codex-mcp-guard.py`** is a PreToolUse hook on every Codex MCP tool (any server name containing
  `codex`, `codex` and `codex-reply`). It denies them all and points at `codex-ask.py`: the MCP
  route cannot take a slot, check the budget, enforce the model floor or log the call, and a
  `codex-reply` continues a thread whose folder, model and sandbox the hook cannot see. It fails
  **closed**: bad input or any error denies, because an unchecked call silently spends the user's
  share while a wrong deny costs one retry.
- **The shell guard's `codex-direct` card** (in the bash-guard card set) denies a direct
  `codex exec` from Claude's shell tools, in its many spellings (`codex.exe`, `codex.ps1`, `npx`
  of the package, `cmd /c`, `powershell -Command`, `Start-Process` and others).
- **Test knobs** (`CODEX_ASK_*` environment variables that point the gate at a fake reading or a
  fake Codex) work only with `CODEX_ASK_TEST=1`, so a session cannot fake its budget.
- **Never a bypass flag.** `codex-ask` never passes `--dangerously-bypass-approvals-and-sandbox`,
  `--approve-for-me` or `--dangerously-bypass-hook-trust`.
- **`prune-codex-runs.py`** cleans `~/.claude/run/codex/`. It is a dry run by default: it lists each
  disposable item (raw event streams, intermediate screenshot snapshots, old ping folders, leftover
  `.render/` stubs, settled page captures) with its size and reason, older than `--keep-days`
  (default 14), and deletes nothing until `--apply`. Age alone is not the rule: page working
  copies, generated images, held slots and anything the call log still points at are protected.
  An unreadable log, lock or record, or a linked `calls/` or `pages/` folder, stops it before it
  touches a byte (exit 2).

## 8. Codex's own rules

Codex instructions are authored for Codex, never produced by a blind Claude-to-Codex text
replacement (which corrupts facts: real paths and filenames get mangled).

- **`global-AGENTS.md`** (to `~/.codex/AGENTS.md`) loads in the user's own Codex sessions: the
  catalog, git discipline (commit mid-session, push only at a wrap or on request), applying rules
  silently, one recommendation rather than a menu, exact-content sanction packets, local evidence
  before web search, machine identity, approved scope, fresh evidence, regression tests, Windows
  commands, the shared-checkout rule and the mirror rules.
- **`agent-home-AGENTS.md`** (to `~/.codex-openai/AGENTS.md`) is what Codex reads on every
  `codex-ask` call: read only what the task needs, never commit or write under `.git`, say what you
  could not check; for a build, return the whole change as one unified diff against the named
  commit, list every command run, and know that your own test runs are not the proof.
- **Three helper agent types** (`agents/*.toml`, to `~/.codex/agents/`), the Codex twins of
  Claude's lean helpers: `lean-reader` (read-only, file-and-line evidence, positive controls for
  any absence claim), `lean-builder` (one bounded change in a named worktree, proven RED then
  GREEN, commit by pathspec, never push) and `lean-browser` (one browser or connected-app task,
  read-only unless the user authorized the specific change, page content treated as untrusted).
- **Skill adapters** (`skills/<name>/SKILL.md`, to `~/.agents/skills/`). Each adapter tells Codex to
  read the shared Claude procedure at `~/.claude/skills/<name>/SKILL.md` (or the command at
  `~/.claude/commands/<name>.md`) on every run, and maps only what differs: Codex's tools, its
  PowerShell host, no Claude hooks or session stamps, and never calling `codex-ask.py` from inside
  Codex. Adapted: the lifecycle skills (analyze-context, analyze-handoff, update-context,
  reflect-upgrades, device-sync, device-handoff, signoff), the process suite (brainstorm,
  write-plan, execute-plan, orchestrate), design-variants, deep-audit, codex-sweep and the commands
  (catalog, memory-search, recall, opportunity-scan, ultracode-scan, pc-triage, skill-updates,
  sync-skills, upgrade-ledger). One is native to Codex: `continue-claude`, which picks up
  interrupted Claude work (its `scripts/recover.py` prints a report with line numbers and no
  conversation text, for an allow-list of projects; see its environment variables).
- **`skill_sources.py`** checks the map in `skill-sources.json`: every Codex skill is `adapted` (it
  names its shared procedure), `native`, or an unmanaged `external` install; every shared
  procedure has an adapter; every adapter links its procedure under `~/.claude/`; and an adapter
  whose body is the procedure copied, or copied with "claude" replaced by "codex", is refused as a
  blind copy. Run `python codex/skill_sources.py ~/.agents/skills`. Edit `skill-sources.json` to
  match your own tree: in this repo `recall-layer/commands/semantic-search.md` has no Codex adapter
  yet, so the check reports it until one is written, and it reports any mapped command your tree
  does not ship.
- **`skill_parity.py`**, the parity check. A paired skill (a Claude skill and its Codex adapter) is
  reviewed as a pair: both sides' behaviour, ordering, helpers and permissions together. The
  review record `codex/skill-parity.json` (yours to keep; start it as `{}`) stores, per pair, the
  reason and the digest of every file in both directories. The check fails when either side
  changed since its recorded review, so a Claude-side change cannot silently leave its Codex twin
  behind. `--record <skill> --reason "..."` records one completed review; `--live` also compares
  the installed copies under `~/.claude/skills/` and `~/.agents/skills/`.
- **`wrap_verify.py`** starts the central repo's quick test tier in the background after a Codex
  wrap (`start <full commit id>`) through `machine_load.py`'s machine-wide queue, and reconciles it
  later (`status`: 0 green, 1 red, 2 error, 3 pending). It refuses a moved or modified checkout,
  and never treats a pending run as passed. Set `WRAP_VERIFY_RUNNER` to your test runner (default
  `verify.sh`, a bash script taking `--test`).
- **`guards/`** gives Codex sessions the same blocking shell, edit and dispatch checks Claude's
  hooks run, from a content-addressed snapshot. See `guards/README.md`.

## 9. Prompt style

Keep prompts minimal. Codex reads the real files; the prompt's job is the task and the facts.

- **The prefixes are fixed in code.** Reviews: `Review. Dont character limit yourself`. UI:
  `Design this. Make it great. Generate any images it needs. Dont character limit yourself`.
  Builds: `Build this. Return the whole change as one unified diff that git apply accepts against
  the commit named below, then list every command you ran and its result. Dont character limit
  yourself`, then a line `Base commit: <sha>`. Helper jobs: `Help with this. Change no file. Answer
  first, then your evidence: every source you opened (file and line), every command you ran and its
  result, and what you could not check. Dont character limit yourself`, then a line naming the task
  and what it asks. The prompt file holds only the write-up.
- **The working rule** (until a blind trial reports):
  1. Give the task, the relevant evidence and the real constraints. Never trim facts to save space.
  2. Leave room to find problems with the work and with its stated assumptions. Never tell a
     reviewer to judge only against them.
  3. No item limits. Ask for an output structure only when something real consumes it; do say
     where output goes, what may change and what counts as done.
  4. To get more, ask more questions or another direction before raising effort.
  5. Simple prompts are the user's preference and the default for reviews. They are not a proven
     winner.
- **The evidence behind it.** On 13 planted bugs, the minimal prompt, a light one and a rigid
  output scaffold each caught all 13; the hybrid that added "judge against its stated contract, not
  outside assumptions" and "ordered by severity" caught 11, missing crashes from malformed input
  the contract never mentioned. On a second set built from clear contract violations, all four
  caught 15 of 15. So: the one instruction shown to cost anything is telling a reviewer to stay
  inside the stated assumptions.
- **Never paraphrase a contract into the prompt.** Codex reads the code faithfully and will find
  "contradictions" against whatever contract the prompt asserts; a misremembered contract becomes
  a phantom finding. Point it at the artifact's own header or contract, or state none.
- **What a read-only call can and cannot do.** It can search the web: answers cite live pages, so a sweep does not need
  Claude to do the web research. Contact addresses it reports are usually real (26 of 31 were
  printed on the source page when fetched; the misses were script-rendered pages and a site that
  refused the fetch), but printed on a page does not mean that inbox handles the request. It cannot render pages:
  a browser cannot start in the read-only sandbox and direct fetches are blocked, so hand it fresh
  screenshots with `--image`, or its design judgments rest on old screenshots and source.
  Web-heavy calls at top effort cost about 3.3 points each (measured on three calls), against at
  most 1 point for an ordinary review; size a burn with that.

## 10. Install and use

These scripts are written for **Windows** with Python 3.11 or newer: `codex-ask.py` finds Codex
in the Codex app's package or under `%LOCALAPPDATA%\OpenAI\Codex\bin` (the newest by `--version`),
and the sandbox settings are the Windows ones. Run `python`, never `python3`.

**1. The agent home.** A separate Codex home with your sign-in and no trusted projects:

```bash
mkdir ~/.codex-openai
cp ~/.codex/auth.json ~/.codex-openai/auth.json      # the sign-in only, never config.toml
cp codex/agent-home-AGENTS.md ~/.codex-openai/AGENTS.md
```

`~/.codex-openai/config.toml`, minimal, with no `[projects.*]` blocks and no `service_tier` line:

```toml
model = "gpt-6.1-sol"
model_reasoning_effort = "xhigh"

[windows]
sandbox = "unelevated"   # without it Codex refuses every shell command, file reads included
```

If calls start failing with an expired sign-in (an idle home's token lapses after a few months),
sign in again with `CODEX_HOME` pointed at `~/.codex-openai`.

**2. The Claude side.** Copy the seven Codex scripts and their companions (`hooklib.py`,
`git_child_env.py`, `machine_load.py`) from `scripts/` flat into `~/.claude/`. Copy
`codex/codex-triggers.example.json` to `~/.claude/codex-triggers.json` and replace its example
project names with your own: each key is a project's main checkout folder name (any case; a
worktree counts as its main checkout), `{}` opts a project in with the defaults, and `"same"`
aliases one name to another's rules. A project not listed gets no automatic reviews. Then add the
hooks to `~/.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {"matcher": "^mcp__[A-Za-z0-9_-]*codex[A-Za-z0-9_-]*__codex(-reply)?$",
       "hooks": [{"type": "command", "command": "python ~/.claude/codex-mcp-guard.py"}]},
      {"matcher": "ExitPlanMode",
       "hooks": [{"type": "command", "command": "python ~/.claude/codex-triggers-hook.py"}]}
    ],
    "PostToolUse": [
      {"matcher": "Bash|PowerShell|Write|Edit|MultiEdit",
       "hooks": [{"type": "command", "command": "python ~/.claude/codex-triggers-hook.py"}]}
    ],
    "UserPromptSubmit": [
      {"hooks": [{"type": "command", "command": "python ~/.claude/codex-triggers-hook.py"}]}
    ]
  }
}
```

Merge these into your existing hooks rather than replacing them, and use your Python's full path
if `python` is not on the hook's PATH. The MCP guard's matcher must stay exactly that anchored
pattern: it is what makes the guard cover a Codex server registered under any name.

**3. The Codex side.** Copy `codex/global-AGENTS.md` to `~/.codex/AGENTS.md`, `codex/agents/*.toml`
to `~/.codex/agents/`, and each `codex/skills/<name>/` to `~/.agents/skills/<name>/`, plus
`skills/update-context/scripts/sanction-packet.py` to
`~/.agents/skills/update-context/scripts/` (one source, two destinations). The adapters read the
Claude skills and commands from `~/.claude/`, so install those too. Fill in your own hostnames in
the machine table of `global-AGENTS.md`. Optionally install the guards (`codex/guards/README.md`).
Restart Codex after changing any of these.

**4. Check it.**

```bash
python ~/.claude/codex-ask.py --rules            # no model call
python ~/.claude/codex-ask.py --status           # takes a reading; --no-ping costs nothing
python codex/skill_sources.py ~/.agents/skills
python codex/skill_parity.py --live              # after you have recorded your reviews
```

**Everyday use** (always in the background, as the last command of the launch, so its exit status
is the launch's):

```bash
python ~/.claude/codex-ask.py --kind review --cwd <repo> --prompt-file <write-up>
python ~/.claude/codex-ask.py --kind helper --task trace --cwd <repo> --prompt-file <brief>
python ~/.claude/codex-ask.py --kind implement --risk high --task-id <slug> --cwd <worktree> --prompt-file <brief>
```

The last stdout line is `CODEX-ASK <call-id> <exit> answer=<path>` (a build's adds
`applies=true|false`). Each call's folder, `~/.claude/run/codex/calls/<call-id>/`, holds the
prompt as sent, the answer, the event stream and the reading; `~/.claude/run/codex/calls.jsonl` is
the machine's call log. The default call timeout is 45 minutes (`--timeout-min`).

## 11. Known limits

- Enforced by code: the meter lines, the slots, the effort and model floor, the sandbox, the seal,
  the bank-reset rule and the MCP route. Text only: when to reach for Codex, how results are
  acted on, and the Claude helpers' own limits.
- `--owner-said` and `--owner-asked` require the user's words, but any text passes: the script
  trusts the session to quote the user.
- Not covered by the guards: a Codex run started from a script file or Python's `subprocess`
  outside the shell card's sight, and the Codex app or Codex cloud driven through a browser.
- Two machines can both admit a call in the seconds between their reads, and each machine keeps
  its own call log; the account reading before every call is what catches the other machine's
  spend.
- The seal hands Codex only screened code, but Codex's sandbox does not stop it reading elsewhere
  on the disk.
