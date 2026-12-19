---
name: signoff
description: End-of-night sign-off across every open Claude Code session on this machine. Fires on /signoff, "sign off for the night", "wrap everything up and shut down", or "sign everything off and turn the PC off". Lists this machine's sessions, asks those with unfinished or uncertain work to wrap and push with at most one session pushing each repo, waits a bounded time for each answer, checks every touched repo is clean and pushed, writes a short report, then shuts the PC down with a cancel window. A session that never answers and a repo left dirty or ahead are named in the report and do not stop the shutdown. For one project's departure without a shutdown use device-handoff.
---

# Sign-off

One command at the end of the night: sessions with unfinished or uncertain work on this machine wrap and push, this session checks the result, writes a report, and turns the PC off with a cancel window. `device-handoff` does the wrap and push for ONE project from inside its own session; this skill runs it across all of them and then powers off.

The app's session tools (`mcp__ccd_session_mgmt__list_sessions`, `mcp__ccd_session_mgmt__send_message`, `mcp__ccd_session_mgmt__get_session`) can only be called by this session, so this skill calls them, and the bundled script `signoff.py` does everything else: the plan, the bounded waits, the repo checks, the report and the shutdown. The shutdown is Windows' `shutdown.exe`.

`signoff.py` loads two helpers that install flat into `~/.claude/` from this repo's `scripts/`: `~/.claude/git_child_env.py` (git calls that cannot be bound to the wrong repository) and `~/.claude/wait-started-sessions.py` (the bounded record wait). Without them `plan` exits 2 and names the missing file.

**This machine's sessions only.** `list_sessions` lists the sessions of the app on this PC; the sign-off messages those and nothing else, never a session on another machine, and checks only repos on this disk.

## When to fire / not fire

Fire on `/signoff`, "sign off for the night", "wrap everything up and shut down", "sign everything off and turn the PC off".

Do NOT fire for one project's departure with the PC left on (that is `device-handoff`), or for a context save (`update-context`). "What would signoff do", "dry run the sign-off" → Steps 1 and 2 with `--dry-run`, show the plan, stop: a dry run sends, writes and shuts down nothing.

## Step 1 — List this machine's sessions

Call `mcp__ccd_session_mgmt__list_sessions`. Leave out archived sessions. Where a session's working folder or the session that started it is unclear, `mcp__ccd_session_mgmt__get_session` gives its folder, worktree and branch; the sessions this session started are the ones `list_sessions {"linked": true}` returns.

Write the sessions file with the Write tool, in a scratch folder (never in a repo), paths with forward slashes:

```json
{"sessions": [
  {"id": "local_...", "title": "...", "cwd": "<projects-root>/...", "self": true,
   "isRunning": true, "lastActivityAt": "2026-11-25T23:00:00Z"},
  {"id": "local_...", "title": "...", "cwd": "<projects-root>/...",
   "isRunning": false, "lastActivityAt": "2026-11-25T23:00:00Z",
   "transcript": "<home>/.claude/projects/<project slug>/<cli id>.jsonl"},
  {"id": "local_...", "title": "...", "cwd": "<projects-root>/...", "parent": "local_...",
   "isRunning": true, "lastActivityAt": "2026-11-25T23:00:00Z"}
 ],
 "extra_repos": ["<projects-root>/..."]}
```

- `self: true` on THIS session, and on no other. This session still wraps in Step 4 unless its folder is gone.
- Copy `isRunning` and `lastActivityAt` from the app for every session. Keep missing values missing; never guess that a session is idle. Times may be ISO with a zone, epoch seconds or epoch milliseconds.
- `transcript` (optional): the current CLI transcript's path, when known. Otherwise the script finds the CLI id in the session's `Claude-Session` stamp and looks for its JSONL file under `~/.claude/projects/`. Never substitute a transcript from another session.
- `parent` on a session another listed session started from the app: information only, shown in the plan and the report. A started session shows in the sidebar (a background helper never appears in `list_sessions` at all), and its parent's wrap never stops one that is still running (update-context), so nothing else would wrap it: when asked, it gets its message, its wave and its record like any other session, and one that never answers is named under Needs attention. A parent is never a reason to skip it.
- `repos` (optional, per session): other repos you know it committed into.
- `extra_repos`: every cross-project filing or inbox target your global or project instructions name, so a filing committed there is checked even when no session sits in that repo.

The plan asks running sessions and sessions with work after their newest stamped wrap. It lists idle sessions with a wrap already on their upstream and no later work as **already wrapped, not asked**, with the count. Their repos are still checked. It names a session whose folder is gone as **folder gone, not asked** and never messages it.

A wrap has a `Session update` subject and a matching `Claude-Session` trailer. The script reads at most 512 recent commits per work tree, once per plan, and checks the wrap against the local upstream ref without fetching. It reads the session's transcript and its helpers for later writes. Unknown tool calls, malformed or stale evidence, a wrap outside that history, and unreadable transcripts all mean **ask**. Each transcript is limited to 64 MiB; exceeding that also means ask. A session's age alone never skips it.

## Step 2 — Plan

```bash
python ~/.claude/skills/signoff/scripts/signoff.py plan --sessions <sessions file>
```

From PowerShell write `$HOME/.claude/...` (PowerShell 5.1 hands a leading `~` to python as written), or use the Bash tool. Defaults: each wave waits up to 900 s (`--wait`), the shutdown's cancel window is 120 s (`--cancel`, at least 30). Take the user's words when they give them ("give them half an hour" is `--wait 1800`).

The plan prints the asked and not-asked counts and names. For each asked session it prints its project, its repo state (branch, dirty count, ahead count or no upstream), the exact message it gets and its record path; then this session's Step 4 line, the repos checked at the end with their pusher or no pusher, and the shutdown command.

**Every repo with a participating session has exactly one owner, the only session told it may push it:** a work tree's lead (this session where it is in one, else the first being asked); otherwise, for a filing target in `extra_repos`, this session, since it wraps last; otherwise the first participating session that lists the repo in `repos`. Skipped sessions never own pushes. A repo with only skipped sessions is still checked, with no session told to push it. Every message, and this session's own Step 4 line, names each repo that session must NOT push and who pushes it. The others in a work tree are wave 1: they wrap and commit WITHOUT pushing that tree, so their commits are there before its lead pushes in wave 2. A repo that is a linked worktree on a branch with no upstream is pushed by nobody, this session included: its lead commits only (that branch is landed by the session that owns it). The plan fixes who may push, not when another session commits: a commit that lands in a repo after its owner pushed leaves it ahead, and the report names it.

Exit 2 is a refusal (a bad sessions file, a missing helper): nothing was sent; report its line. Then tell the user in a few lines what will happen: the waves, which session pushes which repo, the wait length, and the shutdown with its cancel window. Carry on without asking: the user asked for the sign-off, and shutting the PC down at their explicit request is a regular action, not a risky one to re-confirm (a global rule: unpushed or unsaved state earns one clause while complying, never a precondition).

## Step 3 — Wave 1, then wave 2

For each wave the plan lists (skip a wave with no sessions):

1. Send each of its sessions its `message:` text, exactly as printed, with `mcp__ccd_session_mgmt__send_message` to its id. The message carries the record path the session writes when it is done (`OK`, or `FAILED: <why>`).
2. **Say the wait out loud before waiting:** "Waiting up to <N> minutes for <K> sessions to <commit | wrap and push> (wave <W>)."
3. Run the printed `wait --run <run dir> --wave <W>` command in the background (a wave can outlast a foreground call's time limit) and wait for its notification; do not poll it. Exit 0: every record came. Exit 1: the `MISSING` lines name the sessions that did not answer in time; carry on, the report names them.

A session busy mid-turn reads the message when its turn ends; one still busy at the deadline is named, and the shutdown does not wait for it.

## Step 4 — Wrap this session

If this session's folder is gone, skip this step. Otherwise do what the plan's `step 4` line under THIS SESSION says, telling the wrap this is the sign-off and it must not shut down: Step 5 does that.

- Normally: run `device-handoff` (Skill tool) for this session's own project, pushing only the repos the line names as this session's.
- **COMMIT ONLY** (this session's work tree is a linked worktree on a branch with no upstream): run `update-context` instead (wrap and commit, no push), and do not push or merge that branch. Then push each other repo the line names as this session's the way `device-handoff` Step 4 does, never a bare push: its preflight, then `push-hold-check.sh <repo> && git -C <repo> push`, honouring its documented holds and per-repo push consequences. A repo the check holds, or a push that needs an answer, is written into this session's record as `FAILED: <repo> held: <why>`.

Either way, never push a repo the line says another session pushes, or nobody does. When it is done, write this session's record (the path in the line) with the Write tool: `OK`, or `FAILED: <why>`. If the wrap would stop to ask the user something, do not wait on the answer: write `FAILED: <the question>` and go on.

## Step 5 — Finish: check, report, shut down

```bash
python ~/.claude/skills/signoff/scripts/signoff.py finish --run <run dir> --shutdown
```

It reads the requested records (answered, failed, never answered), lists skipped sessions without expecting answers, checks every repo (`git status --porcelain`, `git rev-list --count @{u}..HEAD`; clean, dirty, ahead N, no upstream, could not check), writes the report to `~/.claude/run/signoff/<YYYY-MM-DD-HHMM>.md` and `~/.claude/run/signoff/latest.md`, and then, as its last act, runs `shutdown /s /t <cancel>`.

Send the final message at once, inside the cancel window: the report path, every `Needs attention` line, and "The PC shuts down at <time>. To cancel, run `shutdown /a` or tell me to." A timed shutdown closes open apps without asking to save; say so if an app with unsaved work is likely open. Exit 1 means the shutdown command failed: the report is written and the PC stays on; say so. Exit 2 wrote nothing; report its line.

**The policy:** a session that fails or never answers, and a repo left dirty, ahead of its remote or with no upstream, are NAMED in the report and do not stop the shutdown. Committed and on-disk work survives a power cycle, and a PC left on all night has no one watching it.

## Do NOT

- **Shut down by hand.** The only shutdown is `finish --shutdown`, so the report is always written first; never type `shutdown /s` yourself. Run `shutdown /a` only when the user asks.
- **Wait without saying how long**, or wait on a session past its deadline.
- **Message, stop, archive or kill a session** beyond the one wrap request each: they are the user's. A started session (`parent`) follows the same filter as any other. Send no message to a session the plan lists as not asked.
- **Let two sessions push one repo.** Send each session the message the plan printed for it, not a message of your own, and in Step 4 push only what the `step 4` line names as this session's.
- **Act on another machine's sessions.**

## Related

- `device-handoff`: the one-project departure every wave-2 lead runs, and this session's own wrap unless it is commit only.
- `update-context`: the wrap a wave-1 session, or a commit-only lead, runs without pushing its work tree.
- `~/.claude/wait-started-sessions.py` (installed from this repo's `scripts/`): the record wait `signoff.py wait` reuses (disk mode: a record is a file that is there and not empty).
