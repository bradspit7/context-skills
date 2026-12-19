# Website handoff in Codex

Codex's side of website work. Each website checkout keeps its rules for Claude
(`CLAUDE.md`, `.claude/skills/`, `.claude/hooks/`). This installer gives Codex the
same rules without copying them: an instruction pointer, a wrapper per project
skill, and one hook adapter that calls the checkout's own tracked hook scripts.

Run it from your copy of this repo on each machine:

```powershell
copy codex/website/sites.example.json codex/website/sites.json   # then edit it
python codex/website/install.py
python codex/website/install.py --apply
```

The installer checks the files it writes and their wiring only. The live test that runs every
registered launcher against its tracked scripts is not published here; until you have one, check a
site's launcher by hand once after installing.

## The site list

`sites.json` (beside `install.py`, or `--sites FILE`, or `WEBSITE_SITES_FILE`)
lists your website checkouts. `sites.example.json` shows the shape:

- each key under `sites` is a checkout's folder name under `--projects-root`;
- `skills` lists the project skills in that checkout's `.claude/skills/` that get
  a Codex wrapper. It must match the checkout exactly, or the run stops so you
  review the wrappers;
- `hooks` is the hook set the checkout's `.claude/settings.json` registers:
  `edit` (the file-edit guard and the guard self-test check), `standard` (also the
  build-script guard, the YAML front-matter lint, the uncommitted-state check and
  the date-bomb check) or `full` (also the HTML compliance lint and the cache-bump
  check). A mismatch stops the run;
- a site with no skills gets an instruction pointer (`AGENTS.md`) only;
- `descriptions` holds the one line Codex sees for each skill.

The projects root defaults to `WEBSITE_PROJECTS_ROOT`, else `~/projects`. Use
`--projects-root` to set it.

## What the installer guarantees

The first command checks every listed checkout. It returns 0 for a match, 1 for
drift and 2 on an error or an unrecognized local edit.

The installer only writes untracked or ignored project files. It leaves tracked
site files, Git history, credentials, `.codex/config.toml` and hook trust alone.
It checks every project before writing and records changed originals in
`~/.codex/backups/continuity-website/<UTC timestamp>/` with a list of newly
created paths in `created.json`. A first migration accepts the specific old
imports listed in `legacy.json` (`"<site>/<path>": "<sha256>"`; this repo ships it
empty, so list your own older hand-made adapters there before migrating them).
Later installs check local changes against the manifest in
`.codex/hooks/website-files.json`. Inspect unexpected changes before migrating
them. The installer never deletes an old script or helper. Only commands listed in
the current `.codex/hooks.json` are registered.

**Restart Codex and review the hooks in each affected project.** Open each
checkout with a hook set separately, inspect the commands and confirm the project
hooks are enabled and trusted. A pointer-only site needs no review. Repeat this
review when a command changes. A test can run the registered command lines
directly, but only a real Codex session can confirm the host dispatched them.

## End-of-turn messages

At the end of a turn the Codex adapter shows counts for uncommitted project
notes and settings. Run `git status --short -- HANDOFF.md continuation/ CLAUDE.md .claude/settings.json .claude/launch.json`
in the project for the current list. Routine checkout banners are quiet.

Long nonblocking notices show a summary and a path to the full details.
The latest expanded notice per check and session lives under
`~/.codex/website-checks/<project>/` on this machine. If the file cannot be
saved, Codex receives the original message. A deferred check has no verdict.
The adapter leaves deadlines, retry records, tests and blocking errors intact.
This changes future hook messages. It cannot resize messages already in a chat.

## What stays current

`AGENTS.md` points to the project's `CLAUDE.md`. Each project skill entry opens
the corresponding `.claude/skills/<name>/SKILL.md` procedure and uses its
helpers. The hook adapter (`website-hook.py`) calls the checkout's tracked
`.claude/hooks/` scripts and implements the inline project-state reminder.
Existing policy changes take effect without copying their bodies. A new skill or
hook registration needs an explicit Codex adaptation (a new entry in
`sites.json`). Rerun the check after project updates and after changing the
Python installation.

The adapter checks each patch path, including both sides of a move. It
aggregates removed text across a patch, so a project rule that judges a whole
page's removed text sees all of it. It also forwards generator commands and
recognizes literal shell writes such as Set-Content, redirection and Move-Item.
A shell can compute paths, run scripts or invoke an interpreter, which the
adapter cannot see: use native patches for edits. Keep Git hooks, the project
ship checks and the user's approval requirements in force.

The central tooling repo keeps a continuity test for this installer. Its default
run uses disposable checkouts: it mutates a temporary adapter to route a
protected patch to README.md and checks that the protected-page assertion
fails. Its live run adds local checks of the registered launchers and tracked
scripts. The Stop self-test batteries run only in disposable repositories with
synthetic changes. That test covers their dispatch and failure reporting; each
website's own test suites remain separate.
