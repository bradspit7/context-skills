# Maintenance tools and slash commands

The tools in this folder install **flat** into `~/.claude/` (`~/.claude/sync-skills.py`, not
`~/.claude/scripts/sync-skills.py`): several of them load a sibling module from their own
directory, so keep them together. The slash commands in `../commands/` install as
`~/.claude/commands/<name>.md`.

Everything here needs **Python 3.10 or later** (`python`, never bare `python3` on Windows, where that
name opens the Microsoft Store stub) and, for most tools, **git** on `PATH`. Every CLI reconfigures
its output to UTF-8, so a Windows console in cp1252 cannot crash it on a non-ASCII name.

Configuration in one place (most of these also have a per-run flag; `CLAUDE_TIER_JOBS`, `CLAUDE_HEADROOM_SETTINGS` and `SESSION_TITLE_HOSTS` do not):

| Variable | Tool | Meaning | Default |
|---|---|---|---|
| `SYNC_SKILLS_CENTRAL_ROOT` | sync-skills | the central tooling repo (private) | `~/projects/central-tooling` |
| `SYNC_SKILLS_MIRROR_ROOT` | sync-skills | the private mirror's skills dir | `<central>/claude-infra/skills` |
| `SYNC_SKILLS_PUBLIC_ROOT` | sync-skills | the public repo's root | `~/projects/context-skills` |
| `SYNC_SKILLS_CATALOG_ROOT` | sync-skills | the catalog | `~/.claude/catalog` |
| `UPGRADE_LEDGER_REPO` | upgrade-ledger | the central tooling repo holding the ledger | `~/projects/central-tooling` |
| `UPGRADE_LEDGER_PROJECTS_PARENT` | upgrade-ledger | the folder whose child folders are your projects | the central repo's parent |
| `SESSION_TITLE_HOSTS` | session-title-prefix | `hostname=TAG` pairs, comma-separated | built-in aliases only |
| `CLAUDE_TIER_JOBS` | machine_load | this machine's suite concurrency | 8 with 24 GB of RAM or more and 16 or more logical CPUs, 4 with that RAM and fewer, else 1 |
| `CLAUDE_HEADROOM_SETTINGS` | machine_load | the memory-floor file | `~/.claude/machine-headroom.json` |

---

## Tools

### file-inbox.py

**What it does.** Files ONE new file as a commit on a named branch of a shared git repo, safely
while two to four Claude sessions commit to the same checkout. It never touches the shared index
(it builds the tree in a throwaway index), targets the branch by name, and moves the branch with a
compare-and-swap `update-ref`, retrying when another session moved the tip first. Before filing it
refuses a name already taken on any of three surfaces: the committed tree, the index of the
worktree that has the branch checked out, and that worktree's disk. If the branch is checked out,
the new file is then added to that worktree too, so `git status` stays clean. Its own commits carry
the running session's `Claude-Session` trailer when the session ids are in the environment.

**When to run it.** Whenever a session must add a file to a repo other sessions are committing to:
an inbox filing, a guard card, a handback. Never use a bare `git add` + `git commit` in a shared
checkout: that sweeps another session's staged files into your commit.

**Main flags.**
- `--repo PATH --branch NAME --message TEXT --content FILE`: always required.
- `--dest REL/PATH`: the path to create (a collision fails closed, exit 1).
- `--auto-name --project NAME [--date YYYY-MM-DD]`: allocate
  `DOCKET-INBOX-<date>-<project>-<host>.md` instead, with the next free `-2`, `-3` ... on a repeat.
  The host part keeps two unsynced machines from ever choosing the same name.
- `--lesson`: the content must open with lesson front matter (`origin_project`, `route` a/b/c/d,
  `mechanism`, `target`, and for route b `second_bite: <project>:<row id>`); a refused lesson writes
  nothing.

The receipt is the stdout line `FILED <sha> <branch>:<path>`.

**Needs.** A git that has the global `--attr-source` option (check: `git --attr-source=HEAD status`
runs without an "unknown option" error). `--lesson` needs `upgrade_bar.py` beside
it; a route-b lesson also needs `skills/analyze-context/scripts/docket_corpus.py` (installed as
`~/.claude/skills/analyze-context/...`).

### git_child_env.py

**What it does.** A library, no command line. It gives the environment a git child process should
run with: the caller's environment minus every variable that binds git to one repository
(`GIT_DIR`, `GIT_INDEX_FILE`, `GIT_WORK_TREE` and the rest of `git rev-parse --local-env-vars`).
A git hook run from a linked worktree exports those, and every child inherits them, so a tool that
runs `git -C <dir>` from inside a hook would otherwise answer for the wrong repository; a self-test
that runs `git init` in a temp dir could even re-initialise the real one. `init_own_repo(root)`
wraps `git init` with a check before (refuse a `root` that already holds a `.git`) and after (the
new repo must be root's own).

**When to use it.** Import it in any tool that starts git with `-C`. `sync-skills.py`,
`upgrade-ledger.py` and `wait-started-sessions.py` require it.

**Needs.** git. Install it beside the tools that import it.

### gpu-pref-check.py

**What it does.** On Windows, reports when the per-app graphics-chip preference set for Claude
points at a copy of the app that no longer exists. Windows keys that setting by the app's full
path, and every Claude update installs to a new versioned folder, so the setting silently stops
applying. It prints one line per lapsed entry with the steps to set it again (and the newest
installed copy's path when it can find one). It stays silent for an entry the user has already
re-set, for a package-wide (Store app) entry that covers every version, and for the CLI, which uses
no graphics chip. It only reads the registry; it never changes anything.

**When to run it.** From an installer or a bootstrap's verify step, or by hand after a blue screen
or a graphics slowdown.

**Main flags.** `--explain` adds one line saying what was read and why nothing (or something) was
printed. `--registry-json FILE` reads an injected listing instead of the registry (tests).

**Needs.** Windows for a real reading. Elsewhere, or on any read failure, it prints nothing and
exits 0.

### line-ending-profile.py

**What it does.** Counts LONE carriage returns (a CR not followed by LF) in every tracked text file
and compares them with a committed per-project baseline, `.line-ending-baseline.json`. A stranded CR
mid-line passes content checks, greps, diffs and parsers; only a byte count shows it. A count that
differs from the baseline in either direction is a finding. Files are enumerated by git, the
working-tree bytes are counted, and a file git treats as binary is skipped and counted, never
silently dropped.

**When to run it.** In a project's test suite or pre-commit gate, especially on Windows where a
CRLF file is patched with `split("\n")`.

**Main flags.** `--repo DIR`, `--baseline FILE`, `--verbose` (lists mixed-ending files),
`--write-baseline` (accept the current counts deliberately), `--selftest`. Exit 0 clean, 1
findings, 2 invalid (not a repo, unreadable baseline, or zero files scanned).

**Needs.** git.

### machine_load.py

**What it does.** Two things. **Memory headroom:** reads available physical memory and commit
headroom (commit limit minus commit charge) and compares both with this machine's floors; a guard
that starts sessions or landings can refuse new work under the floor, because the memory goes to live sessions
and a machine that runs out blue-screens. **A machine-wide test-tier lock:** `tier-run` runs a test
command while holding an OS file lock, so tiers take turns instead of thrashing; it keeps a record
per run (pid, session, cwd, log) so a session can prove a process is its own before stopping it,
caps nesting at 3 levels, and keeps each project's last tier result (green, RED or INVALID) with
any red suite carried forward until a tier runs it again.

**When to run it.** `headroom` before starting another session or a test tier. `tier-run` around
every full test tier. `whose PID` before killing any process you did not start. `tier-last` at
session start to see the project's last result.

**Main commands.** `headroom [--for TEXT]` (exit 0 room, 3 low, 4 unreadable);
`tier-run [--label T] [--log P] [--cwd D] [--expected-sha ID] -- COMMAND...`;
`tier-status [--session ID|mine]`; `tier-last [--cwd DIR]`; `whose PID...`; `tier-jobs`.

**Configure.** The floors are per machine: `~/.claude/machine-headroom.json` (or the file named by
`CLAUDE_HEADROOM_SETTINGS`) holds `{"commit_floor_gb": N, "available_floor_gb": N}`; 0 switches one
check off; the defaults are 6 and 4 GB. `CLAUDE_TIER_JOBS` sets `tier-jobs` explicitly.
`CLAUDE_TEST_TIERS_DIR` moves the tier records (default `~/.claude/run/test-tiers`).

**Needs.** Windows for the headroom reading (elsewhere it reports `unsupported` and never blocks);
the lock works on Windows and POSIX. git for the last-tier record's commit.

### session-title-prefix.py

**What it does.** Prints the canonical sidebar title prefix for a session:
`<device><m|s> <M/D> <h:mm><am|pm>[ <task>]`, for example `PCm 11/18 9:05pm Docket pass`. `m` is a
session the user started, `s` one another session started. With `--keep "<current title>"` an
existing valid prefix is kept verbatim (device, role letter and start time), so a title never
drifts once set.

**When to run it.** When a session names or renames itself.

**Main flags.** `--device TAG`, `--hostname NAME`, `--role main|sub`, `--start <ISO or epoch>`,
`--keep TITLE`, `--task TEXT`. Exit 2 on a bad value.

**Configure.** Map each machine's hostname to its tag with
`SESSION_TITLE_HOSTS="MY-DESKTOP=PC,MY_LAPTOP=LT"`. Unmapped hostnames fall back: one containing
`laptop` is `LT`, one ending in `_pc` is `PC`, anything else is the cleaned hostname. The tag
`Laptop` is retired and refused.

**Needs.** Nothing beyond Python.

### skill-updates.py

**What it does.** Audits every installed skill (`~/.claude/skills/`, `~/.agents/skills/`) against
the `source:` its catalog entry records (`~/.claude/catalog/Skills/<name>.md`), then checks GitHub
for a newer upstream. Each skill reads UPDATE, RETIRED-UPSTREAM (no update can satisfy it), a GAP
(installed but missing from the catalog, or no `source:`), `local` (first-party; never update it) or
current. It prints the exact update command per repo, or a catalog entry's own `update-command:`.
It also audits installed plugins.

**When to run it.** Through `/skill-updates`, every week or two, or before trusting a skill's
behaviour.

**Main flags.** `--json` for machine-readable output. It has no `--help`: any other argument runs
the plain report.

**Needs.** An authenticated `gh` CLI for the freshness column (without it the source and gap audit
still runs and the column reads `n/a`); the catalog folder.

### sync-skills.py

**What it does.** The three-way skill sync: live `~/.claude/skills/` ↔ a private mirror in the
central tooling repo ↔ the public repo. Report mode (the default, read-only) prints each skill's
state, two-way pairs, single-copy watched folders, slash commands and out-of-roster harness copies,
and exits 0 only when every copy is in sync AND committed ("propagated"). Apply mode copies one
skill in a chosen direction and re-verifies parity. The publish gate scans everything bound for the
public repo against a denylist of private names and blocks on any hit; there is no bypass. A
deliberately generalized public copy is recorded once as a sanctioned divergence and stops reading
as drift until either side changes.

**When to run it.** Through `/sync-skills`, after any skill edit and before publishing.

**Main flags.** Report: bare, or `--skill NAME [--verbose]`. Apply: `--apply --skill NAME
--direction live-to-all|mirror-to-all|public-to-all|live-to-mirror`, `--apply-pair NAME
--direction ...`, `--dry-run`, `--force` (the recent-write guard only). Sanctions: `--sanction NAME
--reason TEXT`, `--unsanction NAME`, and the `-command` forms. Roots: `--live-root`,
`--mirror-root`, `--public-root`, `--commands-*-root`, `--denylist`, `--sanctions`. Legs:
`--no-pairs` / `--pairs-json FILE`, `--no-watched` / `--watched-json FILE`, `--no-alt` /
`--alt-root NAME=DIR`, `--no-commands`.

**Configure.** Set the `SYNC_SKILLS_*` variables in the table above. Copy
`sync-skills-denylist.example.txt` to `sync-skills-denylist.txt` in the mirror's sibling `scripts/`
folder and fill in your own names, codenames, machine names and private path forms; keep it, and
the `sync-skills-sanctions.json` record the engine writes beside it, out of any public repo. With
no denylist the report warns that the leak gate is INERT.

**Needs.** git; `git_child_env.py` beside it; bash for the public repo's own `validate.sh`, which
an apply that touched public runs as its destination gate.

### upgrade-ledger.py

**What it does.** The fires-to-outcome ledger for the upgrade-reflection loop. A nudge hook logs
each FIRE; `record` adds the RESPONSE; the report joins them, so a dismissed nudge (a fire with no
response) is measurable. It also tracks each filed candidate's lifecycle: a deploy is DERIVED from
an `Upgrade: <sentence>` commit trailer in the repo where the change landed, and later `confirmed`
(it caught something) or `recurrence` (the defect came back) events say whether it worked.

**When to run it.** `record` at the end of every reflection (the reflect-upgrades skill calls it);
`--sync` then the report through `/upgrade-ledger`; `built` from a briefing or wrap.

**Main commands.** `record --layer nudge|wrap|manual --status <status> --candidate
"<ref>@central|project|catalog,..." --reason TEXT`; `event --candidate <project>:<id> --owner
<project> --event confirmed|recurrence|retracted ...`; `built`; `--sync`; the bare report
(`--legacy` for per-receipt detail); `import-self-audit`. `--repo` and `--projects-parent` override
the configured paths.

**Configure.** `UPGRADE_LEDGER_REPO` (the central tooling repo; snapshots go in its
`upgrade-loop/ledger/`) and `UPGRADE_LEDGER_PROJECTS_PARENT` (scanned for `Upgrade:` trailers).
`UPGRADE_LEDGER_RUN_DIR` moves the live logs (default `~/.claude/run/upgrade-nudge`).

**Needs.** git; `git_child_env.py` beside it; optionally `docket_corpus.py` from the
analyze-context skill for docket lookups beyond a project's root `roadmap.md` and `HANDOFF.md`.

### upgrade_bar.py

**What it does.** A library, no command line. It holds the bar a docket row must clear to target
the always-loaded global rulebook (the global `CLAUDE.md`, or Codex's global `AGENTS.md`): the row
must declare `gate: second-bite (<projectA>, <projectB>)` (the same mechanism measured in two
different projects) or `gate: unscopeable (<layer>)` (a platform property no project can own). It
also checks a lesson's front matter for `file-inbox.py --lesson`, including that a route-b second
bite is a real row in another project's docket.

**When to use it.** Loaded by path by `file-inbox.py --lesson` and by a docket-filing tool; you do
not run it directly.

**Needs.** `skills/analyze-context/scripts/docket_corpus.py` for the second-bite lookup (looked up
beside the installed file first, then in the repo layout). Without it a route-b lesson is refused
("cannot verify"): fail closed.

### wait-started-sessions.py

**What it does.** Waits, in ONE call, for the sessions this session started. Each started session
writes a record file when it finishes or stops on a blocker; this waits for every record up to a
deadline and names the ones that never came, with the last `PHASE:` progress line of each
unfinished one. In branch mode a record counts only once it is committed on that session's branch.
`--archive-ready <conductor folder>` instead lists finished records whose branch is fully merged
(`ARCHIVE-READY`) and the ones needing a manual look (`CHECK-BY-HAND`). It only reads.

**When to run it.** In a conductor session, instead of hand-writing a polling loop.

**Main flags.** `<deadline seconds> --record <pattern with {name}> [--branch <pattern>
[--repo DIR]] [--interval S] <name>...`; `--archive-ready FOLDER [--repo DIR] [--main REF]` (default `main`). Exit 0
all done, 1 deadline passed, 2 usage. A record is true only as of when it was written: read the
session's latest messages before relaying its state.

**Needs.** git for branch mode; `git_child_env.py` beside it.

---

## Slash commands

### /catalog

**What it does.** Queries the user's tool catalog at `~/.claude/catalog/` (one Markdown entry per
tool, ten categories): no argument lists the categories with counts, a category name lists its
entries, and anything else is a tag search ranked by fit, then rating.

**When to run it.** Before installing or recommending a tool.

**Arguments.** `[category] [use-case keywords]`.

**Needs.** A catalog laid out as `~/.claude/catalog/<Category>/<name>.md` with a `_index.md` per
category and `tags:`, `rating:` and `status:` in each entry's frontmatter.

### /pc-triage

**What it does.** A read-only Windows diagnostic sweep for a misbehaving machine (no sound, dead
apps, crashes, slowness, no internet). It runs two fixed PowerShell blocks (state and config, then
event history), interprets them section by section, and PROPOSES fixes as commands for the user to
run. It never changes a setting, service, device or driver itself. Its first probe is tuned for
the "a virtual audio device was left as the default output" class, where every setting looks
untouched.

**When to run it.** When the user reports a machine fault, before anyone changes anything.

**Arguments.** None; it asks for the symptom and its onset first.

**Needs.** Windows 11 with Windows PowerShell 5.1 (non-elevated is enough; two optional deep reads
need an elevated prompt the user runs). It needs no script from this folder.

### /skill-updates

**What it does.** Runs `skill-updates.py`, summarizes updates by repo, retired-upstream skills and
catalog gaps, and offers the exact commands, applying only what the user confirms.

**When to run it.** Every week or two, or when a skill misbehaves.

**Needs.** `~/.claude/skill-updates.py`, `gh` (optional), the catalog.

### /sync-skills

**What it does.** Drives `sync-skills.py` through report → adjudicate → apply → verify, with every
guard explained: what IN-SYNC means, how to choose a direction, when to sanction a deliberate
generalization, and why the denylist and sanction blocks have no bypass.

**When to run it.** After editing a skill, and before publishing one.

**Needs.** `~/.claude/sync-skills.py` with its `SYNC_SKILLS_*` configuration and a filled-in
denylist.

### /upgrade-ledger

**What it does.** Syncs this machine's upgrade-reflection logs into the central tooling repo, prints
the reconciliation, and interprets it briefly: no-response streaks, stale docket rows, candidate
lifecycle states, the fire-signal distribution. Report-only.

**When to run it.** Weekly, or when tuning the reflection nudge's threshold.

**Needs.** `~/.claude/upgrade-ledger.py` with `UPGRADE_LEDGER_REPO` set (or `--repo`).
