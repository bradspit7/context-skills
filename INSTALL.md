# Installing

`install.sh` seeds this machine's Claude Code folders from this repo, and, if you ask for them, the
Codex and Antigravity ones. It is one-way (repo to live), it never deletes a live file, and it
writes nothing unless you pass `--apply`.

```bash
git clone <this repo> && cd <this repo>
bash install.sh                # dry run: every planned copy, backup and skip; nothing is written
bash install.sh --apply        # install
bash install.sh --verify       # does live still match the repo? exit 1 on drift
```

## Prerequisites

| What | Needed for |
|---|---|
| bash (Windows: Git for Windows' git-bash; macOS's own bash 3.2 works) | running the installer, and the skills' shell helpers |
| Python 3.8+ (3.11+ for the Codex scripts), reachable as `python`, `python3` or `py -3` | the hooks, guards and tools; `--wire-hooks`; the site-tools manifest |
| git | the skills and tools that read project history |
| `cmp` (diffutils; present in git-bash, macOS and most Linux installs) | comparing repo and live files |
| node 20+ | the workflow runnables and their tests |
| the Codex CLI | only the `--with-codex` part |

On Windows the installer never probes `python3`: there it is usually a Microsoft Store alias stub
that opens the Store instead of running anything. It tries `python`, then `py -3`. On macOS and
Linux it tries `python`, then `python3`, then `py -3`, and takes the first one that runs.

## Modes and options

| Flag | What it does |
|---|---|
| `--dry-run` | The default. Prints every file it would write (`NEW`, `REPLACE`), every backup it would make (`BACKUP`) and every skip (`SKIP`, `HELD`). Writes nothing. |
| `--apply` | Installs. Unchanged files are left alone (not even their timestamps move). |
| `--verify` | Compares each repo file with its live copy and reports `DRIFT missing` or `DRIFT differs`. Exits 1 on drift, 0 when live matches. A run that compared nothing exits 1 too: no subjects is not a pass. Add the same `--with-...` and `--wire-hooks` options you install with to check those parts. |
| `--with-global-rules` | Also installs `global/CLAUDE.md` as `~/.claude/CLAUDE.md`. |
| `--with-codex` | Also installs the Codex files. |
| `--with-antigravity` | Also installs `antigravity/GEMINI.md` as `~/.gemini/GEMINI.md`. |
| `--wire-hooks` | Merges the hooks and statusLine of `scripts/settings.example.json` into `~/.claude/settings.json`. |
| `-h`, `--help` | Usage. |

Any other argument exits 2 and runs nothing, and so do two modes at once. A setup script that falls
through to its write path on an unrecognised flag turns a mistyped `--verfiy` into a full install;
this one never does.

## What goes where

| Repo | Installed at |
|---|---|
| `skills/<name>/` | `~/.claude/skills/<name>/` |
| `scripts/*` (flat; not `GUARDS.md` or `TOOLS.md`, which are documentation) | `~/.claude/` |
| `scripts/*.example.*` | `~/.claude/`, under their own names (see below) |
| `skills/design-variants/scripts/compare-choices.py` | also `~/.claude/compare-choices.py`, beside `site-tools/` |
| `site-tools/` (without its `tests/`) | `~/.claude/site-tools/`, then `manifest.json` is written there |
| `commands/*.md`, `project-scans/commands/*.md`, `recall-layer/commands/*.md` | `~/.claude/commands/` |
| `agents/*.md` (not `README.md`) | `~/.claude/agents/` |
| `rules/*.md` (not `README.md`) | `~/.claude/rules/` |
| `recall-layer/hooks/*` | `~/.claude/hooks/` |
| `recall-layer/tools/*` | `~/.claude/memory-sync/` (beside the search databases, as `recall-layer/README.md` lays out) |
| `workflows/` (recipes, their `*.workflow.js` runnables, tests and support folders; not its `README.md`) | `~/.claude/catalog/Workflow-recipes/` |
| `workflows/<name>.js` that declares `export const meta` and is not a `*.workflow.js` or `*.test.js` (a named workflow such as `section-options.js`) | `~/.claude/workflows/` |
| `global/CLAUDE.md` (opt-in) | `~/.claude/CLAUDE.md` |
| `codex/global-AGENTS.md` (opt-in) | `~/.codex/AGENTS.md` |
| `codex/agent-home-AGENTS.md` (opt-in) | `~/.codex-openai/AGENTS.md`, the separate Codex home `codex-ask.py` runs its calls in |
| `codex/agents/*.toml` (opt-in) | `~/.codex/agents/` |
| `codex/skills/<name>/` (opt-in) | `~/.agents/skills/<name>/` |
| `skills/update-context/scripts/sanction-packet.py` (opt-in, with the Codex files) | also `~/.agents/skills/update-context/scripts/`: one source, two destinations, so the two copies cannot drift |
| `codex/codex-triggers.example.json` (opt-in) | `~/.claude/codex-triggers.example.json` |
| `antigravity/GEMINI.md` (opt-in) | `~/.gemini/GEMINI.md` |

A folder this checkout does not have is skipped with a `SKIP` line, never silently. These stay in
the repo and run from there: `global/working-style.md` and `global/platform-traps.md` (reading),
`codex/skill_sources.py`, `codex/skill_parity.py`, `codex/wrap_verify.py` and `codex/guards/` (see
`codex/guards/README.md` to install the guards).

**Example files are never copied over a real config.** `settings.example.json`,
`mcp-read-allowlist.example.json`, `sync-skills-denylist.example.txt` and
`codex-triggers.example.json` install under their own names. Making the real file from one is your
step; the installer's closing "Next" list names each example whose real file is missing.

## What is opt-in, and why

- **`~/.claude/CLAUDE.md`** (`--with-global-rules`): Claude Code loads it in every session of every
  project, and installing it replaces your own global rulebook. The previous one is backed up first
  (below), but if you already have one, consider merging the sections you want instead
  (`global/README.md`). A later `--apply` without the flag leaves it alone; `--verify` checks it only
  with the flag.
- **Codex** (`--with-codex`) and **Antigravity** (`--with-antigravity`): they replace those
  harnesses' global rules, and they are useful only if you run those tools.
- **Hooks** (`--wire-hooks`): `~/.claude/settings.json` is yours, and a hook runs on every matching
  tool call. Without the flag the installer does not touch it and prints the one command to run.

## Hook wiring (`--wire-hooks`)

A small Python step merges `scripts/settings.example.json` into `~/.claude/settings.json`; nothing
edits the file as text.

- Every existing entry and key is kept. A hook is added only when the same event does not already
  run the same script under the same matcher (the script's file name is matched as a path component,
  never as any substring).
- When you already run that script under a **different** matcher, yours is kept and the example's
  is not added (`KEPT`), because both would run and the guard would fire twice.
- A hook whose script is not installed is **not** wired (`SKIP`). A hook command whose script is
  missing fails on every call, and for a `PreToolUse` hook Python's exit 2 ("can't open file") is a
  blocking error, so one such entry would block every matching tool call. Install the missing piece
  and run again.
- An existing `statusLine` is kept; the example's is added only when there is none.
- When the installer's Python is not `python` (for example `python3` on a Mac), the hook commands
  use the one it found.
- A `settings.json` that is not valid JSON, or whose `hooks` are not the expected shape, is refused
  and left untouched (exit 1).
- The file is backed up before it is replaced, then re-read; if the merged file does not parse, the
  previous one is put back. The merged file is re-serialized with two-space indentation.
- Running it again adds nothing. `--verify --wire-hooks` exits 1 when a hook the example lists (and
  whose script is installed) is not wired.

The guard that `mcp-read-allowlist-guard.py` wires for fails closed: without your own
`~/.claude/mcp-read-allowlist.json` it denies every tool of the servers its matcher names. Edit the
matcher and the allowlist together (`scripts/GUARDS.md`).

## Backups, and how to undo

Before any live file that differs from the repo is replaced, the installer copies it to

```
~/.claude/install-backups/<YYYYMMDD-HHMMSS>/<its path under your home folder>
```

and compares the copy with `cmp` before the live file is touched. If the backup cannot be written,
or is not byte-identical, the run stops (exit 1) and that file is not replaced. Files are written by
copying to a temp file beside the target and renaming it over the target, so a script another
session is running keeps its old bytes instead of reading on into new ones; when the rename is
refused (a process holds the file open) the file is reported `LEFT`, keeps its old bytes, and the run
exits 1.

Each `--apply` that writes anything gets its own folder, with `install-log.txt` listing every file
it wrote: `new` or `replaced`, the live path, and the backup path. To undo a run:

```bash
cd ~/.claude/install-backups/<stamp>
cat install-log.txt                              # what the run did
cp -R .claude/. ~/.claude/                       # put back every replaced ~/.claude file
cp -R .codex/. ~/.codex/ 2>/dev/null             # ...and the Codex, agents and Gemini ones, if any
cp -R .codex-openai/. ~/.codex-openai/ 2>/dev/null
cp -R .agents/. ~/.agents/ 2>/dev/null
cp -R .gemini/. ~/.gemini/ 2>/dev/null
```

then delete the files the log marks `new`. The installer never deletes anything, including old
backup folders; remove those yourself when you no longer need them.

## Holding something back: `PROPAGATION-HOLD`

To keep one unit out of live (your own edited copy of a skill, or a change you have not reviewed),
create `PROPAGATION-HOLD` at the repo root, or point `INSTALL_HOLD_FILE` at a file elsewhere:

```
# one entry per line: <key> [reason]
update-context        my local edits, not merged yet
codex-device-sync     reviewing the Codex adapter
global-CLAUDE.md      I keep my own rulebook
```

Keys: a skill folder name (`skills/<name>/`, which also holds that skill's second destinations, such
as `compare-choices.py`), `codex-<name>` for a Codex skill, and the reserved keys `global-CLAUDE.md`,
`global-AGENTS.md`, `agent-home-AGENTS.md`, `global-GEMINI.md` and `codex-sanction-packet`. A held
unit is skipped loudly with its reason, in every mode. `--verify` reports it as held, not as a match
and not as drift: calling it a match would launder a deliberate hold into a clean result, and calling
it drift would train you to ignore a real one.

- A hold stops new writes; it does not roll live back.
- An entry that names nothing is reported as a stale entry: it protects nothing.
- A key that would name two things (a Claude skill called `codex-<x>` beside a Codex skill `<x>`, or
  a skill named like a reserved key) fails the run, because a hold on it would freeze both.
- If `INSTALL_HOLD_FILE` names a file that does not exist, the run stops before doing anything:
  treating a missing hold file as "no holds" would fail open.

The hold exists because an installer is a one-way seed from whatever is checked out. Measured once in
the setup this repo comes from: running it from a work-in-progress branch put an unreviewed helper,
and the instructions that route sessions into it, straight into live. The hold keys on what you
declare, not on the branch name.

## After installing

1. **Restart Claude Code** when the run says `RESTART Claude Code`: the global `CLAUDE.md`, commands,
   rules and named workflows are loaded at session start (or not yet measured to arrive mid-session).
   Skills, hook and tool scripts, agent types and the `settings.json` hooks reach a running session
   on their own; the run lists those on a `Live now` line. Restart Codex or Antigravity when the run
   names them.
2. **Register your connectors (MCP servers) and plugins yourself.** The installer does not, and some
   tools and guards here name a server you will need to adjust (the matchers in
   `settings.example.json`, the Microsoft 365 connector name in `agents/lean-browser.md`).
3. **Configure the example files**: `mcp-read-allowlist.json`, `codex-triggers.json`, the sync
   denylist. Each example's own notes say what goes in it and where the real file lives.
4. **Fill in the placeholders** in the rulebooks you installed: `<central-repo>` and the hostname
   table in `global/CLAUDE.md`, `codex/global-AGENTS.md` and `antigravity/GEMINI.md`. Edit the repo
   copy and re-run `--apply`: a live edit is overwritten by the next install (after a backup).
5. **Recall layer**: choose your corpus roots before you rely on auto-recall (by default every
   project's memory is indexed, so one project's session can surface another's notes; see
   `recall-layer/README.md`), then build the index with
   `python ~/.claude/memory-sync/build-search-index.py --rebuild`. The semantic half (Ollama and a
   venv) is a manual opt-in described there.
6. **Codex** (with `--with-codex`): create the agent home's sign-in and minimal `config.toml` by hand
   (`codex/README.md` section 10, step 1), then run its step 4 checks.
7. **Check it**: `bash install.sh --verify`, with the same options you installed with.
