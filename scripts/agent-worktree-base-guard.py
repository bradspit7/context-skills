#!/usr/bin/env python
"""agent-worktree-base-guard.py -- PreToolUse guard: an Agent call with `isolation: "worktree"`,
dispatched from a checkout whose local HEAD holds commits the harness's worktree base lacks,
gets its prompt prefixed with the local HEAD sha and the reset that puts the helper on it
(UPGRADE-QUEUE 2026-10-07).

THE TRAP. Worktree isolation does not start from the dispatcher's local HEAD. Measured in
one project 2026-10-06: 14 agents dispatched while local `master` was ~20 commits ahead of
`origin/master` all started at `fb94e32`; five were messaged mid-build to rebase, two
cherry-picks conflicted, one built against engine code missing work it needed. A memory note,
this repo's HANDOFF and a website project's HANDOFF all said so, and none fired. The hook knows the
trap when the dispatcher does not.

THE BASE THE HARNESS USES (read from the Claude Code 2.1.293 bundle; 2.1.289 carries the same
`baseRef==="head"` switch and Task->Agent alias, the rest of it not re-read). The
Agent tool's worktree path calls its worktree creator with no `fromHead`, which then falls
back to the `worktree.baseRef` setting: "fresh" (the default) branches from
origin/<default branch>, "head" from local HEAD. The default branch is the target of
refs/remotes/origin/HEAD when that remote-tracking ref exists, else origin/main, else
origin/master, else "main". The harness refetches that branch first when FETCH_HEAD is over
24 hours old, and with no such remote-tracking ref it fetches and falls back to local HEAD
only when the fetch fails. It is NOT the current branch's upstream (`@{u}`): a feature branch
tracking origin/feat still gets a worktree cut from origin/main.

So the hook, with `git -C <cwd>` (GIT_* stripped, each call bounded): reads worktree.baseRef
from the user, project and local settings files (managed settings and `--settings` are not
read); resolves the default branch the same way from LOCAL refs only (never fetches); counts
`git rev-list --count refs/remotes/origin/<branch>..HEAD`; acts only when that count is > 0.

THE ACTION. A PreToolUse command hook may return `hookSpecificOutput.updatedInput` with no
permissionDecision; the harness validates it against the tool's input schema and replaces
the call's input with it (refused only for account-memory-server tools). This hook returns
the original tool_input with ONLY `prompt` changed -- the instruction block in front of the
dispatcher's text -- and an `additionalContext` line so the dispatcher sees what happened.
No permissionDecision, so the permission flow is unchanged. The instruction checks the
worktree's HEAD first and accepts a base that already contains the sha, so a base the
harness refetched past the local remote-tracking ref is not reset backwards.

The prompt is left alone when it already carries the full local sha (the dispatcher handled
it), when the effective baseRef is "head", and on every non-match.

OUT OF REACH, by construction:
  - Workflow-tool worktrees (`agent(..., {isolation: 'worktree'})` inside a Workflow script)
    are not Agent tool calls, so no Agent PreToolUse hook sees them. Recovery there stays
    the memory note `reference_workflow_worktree_base.md` (pass the base sha in args).
  - An agent definition whose frontmatter declares `isolation: worktree`, called with no
    `isolation` in tool_input: the harness reads `isolation ?? agent.isolation`, the hook
    reads only tool_input. None on this estate (2026-10-08).
  - A remote with no local remote-tracking ref for its default branch: the harness would
    fetch it, the hook cannot know what it would get, so it allows.

START_SESSION (UPGRADE-QUEUE 2026-10-20). The desktop app's `mcp__ccd_session__start_session`
tool with `use_worktree: true` creates the new session's worktree at origin/<default branch>
too, so a side session started while local `main` is ahead builds on older code. Measured: 6
of 6 side sessions on one project, even with `source_branch: "main"`; the `worktree.baseRef:
head` setting does NOT reach this tool, so configured_base_ref() is not consulted on this
path. Only an ancestry step at the top of the brief caught it. The tool's input cannot carry
a base sha, so this path DENIES instead of rewriting: the reason names origin/<default>, the
count, the intended ref and sha, and gives paste-ready lines (`git merge-base --is-ancestor
<sha> HEAD`, else `git merge --ff-only <sha>` on a branch with no commits of its own, never
sync_with_base_branch). Those lines carry `merge-base --is-ancestor`, so the re-sent call
passes. The merge names the sha, never the ref: a legal branch name can hold `$`, quotes or
parentheses, which a shell would expand in a pasted command, and a branch that moves after
the deny would change the target. The ref appears only in the prose.

It denies only when ALL of: `use_worktree` is literally true; `context` is absent or
"fresh"; none of `cwd`, `host`, `preset`, `environment`, `repository` is a non-empty string
and `target` is absent or "local" (the session runs on this machine, from the hook's cwd);
no `proposal_id`; `prompt` or `background` is a non-empty string and neither carries
`merge-base --is-ancestor`; and the intended base is ahead of refs/remotes/origin/<default>
(default_branch(), local refs only). The intended base is refs/heads/<source_branch> when
`source_branch` is given (it must resolve, or the call is allowed), else the local HEAD
(ref `refs/heads/<branch>`, or the bare sha when HEAD is detached).

It leaves alone, and why:
  - `use_worktree` omitted: the app decides from the session's own worktree history, which
    the hook cannot see.
  - the hook's cwd a LINKED worktree and no `source_branch`: the app then cuts from "this
    session's base branch", which the hook cannot know.
  - another place (`cwd`, `host`, `preset`, `environment`, `repository`, a non-local
    `target`): the hook's git state says nothing about that checkout.
  - `proposal_id` starts and title-only offers: there is no brief to add a step to, so a
    deny could never be satisfied.
  - `context: "fork"`: the session continues this conversation, not a fresh brief.

MEMORY HEADROOM (UPGRADE-QUEUE 2026-11-12). Every start_session call that starts a session ON THIS
MACHINE is first checked against the memory floors, through machine_load.py beside this script
(check_headroom: commit headroom and available physical memory against ~/.claude/machine-headroom.json,
defaults 6 GB and 4 GB). A live session holds about 1.5 to 2 GB of commit, and the sessions are where
the memory goes: a desktop 2026-11-12, 80 `claude` processes held 39.7 GB while commit headroom fell
to 1.2 GB and free physical memory to 0.9 GB; a laptop blue-screened twice the same day at 89%
commit. Under either floor the call is DENIED with a reason naming both numbers, both floors and what
to finish or archive first; the worktree-base check above does not run. Over the floors the call goes
on to that check exactly as before (no output of its own: the input and decision are untouched). A
reading that fails (or a missing machine_load.py) never blocks and never reads as room: it is said, as
additionalContext, or appended to a worktree-base deny. Not checked, because no session starts here
now: `initiation: "own_initiative"` (a card the user may start later), a non-local `target`, and a
given `host`, `environment` or `repository`. `context: "fork"`, `proposal_id` starts, `offer`s and
other `cwd`s all start a session on this machine and are checked. The Agent tool is never checked: a
subagent runs inside its session's own process. Each headroom deny is one rule-event line, card
"memory-headroom".

STARTED-SESSION RECORD (UPGRADE-QUEUE 2026-11-12; the naming line 2026-11-18). A session that
starts another session has to learn when it finished and what it left. Measured: four hand-written
waiter scripts in one week, and five times a starting session gave the user a started session's
OLD state, because a report is true only as of when it was written. And the user reads the
desktop app's sidebar by title: every session is to show
`<device><m|s> <M/D> <h:mm><am|pm> <task>`, `m` (main) for a session the user started and `s`
(sub) for one another session started (the user's ruling of 2026-11-20), and for a session
another session started the time is when IT started (the user's ruling of 2026-11-18). Only
that session knows its own start
time, so it names itself as it starts, and the one reliable way to tell it so is a line in its
brief, which is why the line names the `s` form.

So a brief has to carry TWO markers: RECORD_MARKER (`run/started-sessions/`: it names a record
path) and NAME_MARKER (`name this session: call mcp__ccd_session_mgmt__set_session_title`: the
directive that opens the naming line, so the brief TELLS the new session to name itself). The
bare tool name is not the marker. It was until 2026-11-18, and a brief whose task only mentions
the tool ("Review mcp__ccd_session_mgmt__set_session_title handling") passed with no naming line:
such a brief is now denied like any other without the line, and passes once the line is pasted
above it.

The marker alone does not make a naming line current (2026-11-20). Every earlier NAME_LINE opens
with the same marker, so a running session that still holds one in its context and pastes it
passed with no correction, and the new session named itself `PC` or `LT` without the `s`. So a
brief WITH NAME_MARKER is still handed the line when its naming line carries a fragment of an
earlier one (LEGACY_NAME_FRAGMENTS: frozen literals from each earlier NAME_LINE, never derived from
the live one) or when its naming line names no sub form (no `<device>s`, and neither `PCs` nor
`LTs` as a word). That deny tells the starting session to REPLACE the brief's naming line with
NAME_LINE, never to add it above the old one, which would leave the old line in the brief.
Both tests read only the naming line: each LINE of `prompt` that holds NAME_MARKER (from the
newline before it, or the start, to the newline after it, or the end), never the whole brief.
NAME_LINE and every earlier naming line are one line each. Read on the whole brief (until the
Codex review 20261120-124621-5a9ca4), a brief that already held NAME_LINE but whose task quoted
an earlier line's words, to review or migrate this very check, was denied and handed the line it
already held, so every re-send was denied again. With several naming lines, each is read: one
holding an earlier line's words denies the brief even under a current one, and the sub form
counts only when some naming line names it, never when only the task does.

A start_session call whose `prompt` is without either marker, or whose naming line is out of date
in that way, is DENIED once, card "started-session-record", with a reason that carries only what
the brief is missing, in this order:
  1. the naming line (NAME_LINE), to paste first at the top of `prompt` when NAME_MARKER is
     missing, or to put in place of the brief's own naming line when that is an earlier one or
     names no sub form: call mcp__ccd_session_mgmt__set_session_title with session_id "self"
     and the title "<device>s <M/D> <h:mm><am|pm> <task>", from this machine and the local time
     now (PCs on a desktop, LTs on a laptop, the s for a session another session started, no
     leading zeros, a lowercase am or pm); load the tool with ToolSearch when it is listed as
     deferred, and go on without it where it does not exist.
     <device>, the date, the time and <task> stay slots for the NEW session to fill at its start:
     the hook computes none of them, and the reason says the line goes in as it is.
  2. two lines to paste at the top of `prompt`, when RECORD_MARKER is missing: write your record to
     ~/.claude/run/started-sessions/<first 8 characters of this session's id>/<name>.md when you
     finish or stop on a blocker (what you did, the commit shas and branch, what is left), and
     until then append a `PHASE: <what is done; what is next>` line to it at each phase boundary
     (2026-11-22, sweep A3: wait-started-sessions.py reads PHASE lines alone as not finished and
     prints the last one under MISSING); and list any follow-up in that record, never propose it
     as a card or start it. <name> is left as a slot, and the reason says the starting session
     fills it with a short name. Only RECORD_MARKER is looked for: a brief whose record lines
     carry no PHASE instruction (written before it) passes as before.
  3. one line for the STARTING session, not to paste, only beside the two record lines: wait with
     `python "<this hook's folder>/wait-started-sessions.py" <seconds> --record
     "<that folder>/{name}.md" <name>...` (wait-started-sessions.py, installed beside this hook),
     and read that session's latest messages (or `git log <checked sha>..<branch>`) before
     relaying or recording its state.
That is ONE deny in one of three shapes, and its opening sentence says in plain words which:
  - both markers missing: the naming line, the two record lines, then the wait line;
  - only NAME_MARKER missing: the naming line alone, with no wait line;
  - only RECORD_MARKER missing: the two record lines and the wait line.
An out-of-date naming line takes the place of a missing NAME_MARKER in the first two shapes: the
same lines, but the opening sentence says the naming line is an earlier one or names no sub form,
and to replace it rather than keep both.
The waiter is named by its REAL path, resolved when the hook runs: the file of that name in the
folder this hook file is in, written with forward slashes and in double quotes. Never
`python ~/.claude/...`: Windows PowerShell 5.1 hands a leading ~ to python as written, python
exits 2 ("can't open file") before the waiter starts, and the waiter's own exit 2 means a command
line it cannot run, so the failure reads as one. The --record value keeps its ~ (the waiter expands
it, and it sits in double quotes for both shells). Resolving the path never raises: on any error
the command keeps the ~/.claude/ form.
The pasted lines carry their own markers (the naming line is built from NAME_MARKER, the record
lines from RECORD_MARKER), and NAME_LINE names the sub form and holds no legacy fragment, so the
re-sent call passes; a brief that holds both markers is refused only for an out-of-date naming
line. A brief's own naming step passes when the line that holds NAME_MARKER holds no legacy
fragment and names PCs or LTs (in its own title, say). NAME_MARKER is matched as written, case
included: a brief that words its own naming step another way, or splits it across lines with the
title below the marker, is denied once and handed the line. Only `prompt` is read: the lines go
at its top.

A deny, not added context: in this harness a PreToolUse hook's additionalContext reaches the
model only after the tool has run, so it could not change the brief, and the deny reason is where
the starting session is sure to read its own line.

It denies only when ALL of: `prompt` is a non-empty string without one of the two markers or
with an out-of-date naming line; the session starts on this machine (the MEMORY HEADROOM test:
`target` absent or "local", and none of `host`, `environment`, `repository` a non-empty string);
and the payload's `session_id` gives a folder name (its first 8 characters, made only of letters,
digits, `_` and `-`, so the path and the waiter command mean the same thing to every shell).

A `proposal_id` exempts nothing here (it did until 2026-11-18): an accepted offer sends its brief
together with a `proposal_id`, so those briefs were never checked. A `proposal_id` call with no
`prompt` (a card started exactly as proposed) still passes, by the no-prompt rule below. The
worktree-base check above keeps its own `proposal_id` exemption.

Order. The memory-headroom deny still comes first and alone. When the worktree-base deny fires on
the same call there is ONE deny: its paste-ready block is the ancestry step and then whichever of
these lines are missing (one, two or three of them), so one re-send satisfies both, and it is one
rule-event line, card "agent-worktree-base", with the reason code "with-started-session-record".
A deny this check makes alone, in any of its three shapes, is one rule-event line, card
"started-session-record".

It leaves alone, and why:
  - a title-only call (no `prompt`, or a blank one), with a `proposal_id` or without: that call
    holds no brief to add the lines to, so a deny could never be satisfied.
  - a session on another machine (a non-local `target`, a `host`, `environment` or
    `repository`): this machine's ~/.claude/run/ is not that one's, so nothing here could wait
    on the record.
  - a payload whose `session_id` is missing or gives no folder name: there is no path to name.
  - the Agent tool: a subagent's last message comes back to its dispatcher by itself.
`use_worktree`, `context: "fork"`, `initiation`, `cwd`, `preset` and `proposal_id` do not matter
to it: each such call still starts a session here whose record the starting session will want.

PROPOSAL_ID DENIES (2026-12-01). A start_session call with a `proposal_id` comes after the user
accepted an offer card, and by then the app has already opened that session, empty. A second call
with the same `proposal_id` is refused as no longer pending, so a deny that says "call
start_session again" sends the agent hunting for a retry while the user finds an empty session
(a website project 2026-11-30: two memory-headroom denies, then a record deny; another project
2026-11-18). So when
the denied call's `proposal_id` is a non-blank string, the deny ends with a blank line and
PROPOSAL_NOTE: the session is already open with no brief, another call with this `proposal_id`
will be refused, so send the brief (with any lines the deny asks for) to that session as a message
instead, found with list_sessions by the offer's title and sent with SendMessage or send_message,
or archive it if the work is dropped. Two denies can fire on such a call: the memory-headroom deny
and the record deny. The worktree-base deny cannot (its `proposal_id` exemption above), but the
note is added on the same line that writes it, so it would carry the note too. A deny of a call
without a `proposal_id`, or with a blank one, is unchanged, byte for byte.

Wiring: settings.example.json, PreToolUse, matcher MATCHER. Claude Code reads a matcher made
only of [A-Za-z0-9_|, -] as a list of exact names, each mapped through its legacy-name table
(`Task` -> `Agent`). Every isolation call in this estate's transcripts is named `Agent`
(33 of 33, 2026-10-08); `Task` is the older name of the same tool and costs nothing to list.

Contract, as the sibling guards: a rewrite or a deny is JSON on stdout, exit 0; a memory reading
that could not be read on an otherwise allowed start_session call is JSON additionalContext only;
otherwise nothing on stdout, exit 0. Each rewrite or deny is one metadata-only line in
~/.claude/run/rule-events/<session>.jsonl via hooklib (never the prompt). Fail OPEN: bad JSON,
missing fields, no git, no repo, no remote, a git error or timeout, or any exception -> exit
0, nothing on stdout; a missing hooklib or an unwritable log skips only the log line.
ASCII-only (project hook rule).
"""
import json
import os
import re
import subprocess
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "agent-worktree-base-guard"
CARD = "agent-worktree-base"
SESSION_TOOL = "mcp__ccd_session__start_session"
TOOLS = ("Agent", "Task", SESSION_TOOL)
MATCHER = "Agent|Task|mcp__ccd_session__start_session"
REMOTE_PREFIX = "refs/remotes/origin/"
FALLBACK_BRANCHES = ("main", "master")
GIT_TIMEOUT = 2.0     # seconds per git call
DEADLINE = 3.5        # seconds for all git calls together; bootstrap wires a 5 s hook timeout
MARK = "[agent-worktree-base-guard]"

INSTRUCTION = (
    MARK + " Your isolation worktree was cut from origin/{branch}, which lacks {count} "
    "commit(s) of the dispatching checkout's local HEAD {sha}. Before any other step, in "
    "your worktree:\n"
    "1. Run `git rev-parse HEAD`. If it prints {sha}, or "
    "`git merge-base --is-ancestor {sha} HEAD` succeeds, go on with the task.\n"
    "2. Otherwise run `git merge-base --is-ancestor HEAD {sha} && git reset --keep {sha}`, "
    "then confirm `git rev-parse HEAD` prints {sha}.\n"
    "3. If that fails, stop and report it. Never `git switch` or `git checkout` a branch.\n"
    "--- the dispatcher's prompt follows ---\n\n"
)
CONTEXT = (
    HOOK + ": this Agent call's isolation worktree starts at origin/{branch}, {count} "
    "commit(s) behind local HEAD {short}; its prompt now opens with a reset to {short}. "
    "Check the helper's report for the HEAD it built on."
)

ANCESTRY_STEP = "merge-base --is-ancestor"
ELSEWHERE_KEYS = ("cwd", "host", "preset", "environment", "repository")
# A session that runs on another machine (MEMORY HEADROOM). `cwd` and `preset` are absent: another
# folder, or a preset that may well be local, still starts a session HERE.
HEADROOM_ELSEWHERE_KEYS = ("host", "environment", "repository")
HEADROOM_CARD = "memory-headroom"
HEADROOM_REASON = (
    HOOK + ": this machine is short of memory, so start_session is refused. {line}"
)
SESSION_STEP = (
    "Before any other step, in your worktree: run `git merge-base --is-ancestor {sha} HEAD`. "
    "If it succeeds, go on. If it fails and your branch has no commits of its own and a clean "
    "tree, run `git merge --ff-only {sha}`, then confirm `git merge-base --is-ancestor {sha} "
    "HEAD` succeeds. Never use sync_with_base_branch. If the merge fails, stop and report."
)
SESSION_REASON = (
    HOOK + ": this session's worktree will start at origin/{branch}, which lacks {count} "
    "commit(s) of {ref} ({short}), so the new session would build on older code. Add these "
    "lines at the top of `prompt` and call start_session again:\n\n" + SESSION_STEP
)

# STARTED-SESSION RECORD. The two markers are the only things looked for in a brief. The folder the
# pasted record lines name is built from RECORD_MARKER and the naming line from NAME_MARKER, so the
# pasted lines always carry the marker they answer.
RECORD_CARD = "started-session-record"
RECORD_MARKER = "run/started-sessions/"
RECORD_FOLDER = "~/.claude/" + RECORD_MARKER + "{sid}/"
RECORD_ID_LEN = 8
RECORD_ALSO_CODE = "with-" + RECORD_CARD      # the `reason` of a worktree-base deny that carries both
# The naming marker is the DIRECTIVE that opens the naming line, never the bare tool name: a
# brief that only mentions the tool ("Review mcp__ccd_session_mgmt__set_session_title handling")
# tells the new session nothing, and the bare name let it pass. The line is pasted as it is:
# <device>, the date, the time and <task> are the NEW session's to fill when it starts (only it
# knows its own start time), so nothing here is computed or formatted.
NAME_MARKER = "name this session: call mcp__ccd_session_mgmt__set_session_title"
NAME_LINE = (
    "First, " + NAME_MARKER + " with session_id "
    "\"self\" and the title \"<device>s <M/D> <h:mm><am|pm> <task>\", from this machine and the "
    "local time now: PCs on a desktop, LTs on a laptop (the s says another session started this "
    "one), no leading zeros, a lowercase am or pm, for example \"LTs 11/18 11:49am Sidebar look\". "
    "The tool may be listed as deferred: load it with ToolSearch first. If it does not exist here, "
    "go on without it."
)
# Every EARLIER naming line also opens with NAME_MARKER, so a session that still holds one in its
# context and pastes it into a brief passes the marker test, and the new session names itself
# without the s. These are fragments of each earlier NAME_LINE as git holds it (9cc92e9, unchanged
# through 8b45365), each one the current line does not contain. They are frozen literals, never
# derived from NAME_LINE: what they match is text the live line no longer holds, so nothing in the
# live line could produce them, and a later rewording must ADD its predecessor's fragment here.
LEGACY_NAME_FRAGMENTS = (
    "PC on a desktop, LT on a laptop",
    "\"<device> <M/D>",
    "\"PC 11/18 9:05pm",
)
# A naming instruction names the sub form when it holds the `<device>s` slot or PCs or LTs as a
# word; a brief with NAME_MARKER and none of them would have the new session name itself without
# the s.
_SUB_FORM_RE = re.compile(r"<device>s|\b(?:PCs|LTs)\b")


def naming_lines(prompt):
    """Every line of `prompt` that holds NAME_MARKER, from the newline before it (or the start)
    to the newline after it (or the end). The naming checks read only these lines, never the
    whole brief: NAME_LINE and every earlier naming line are one line each, and a TASK that
    quotes an earlier line's words (a session started to review or migrate this very feature)
    is not a naming line. Read on the whole prompt, such a brief was denied and handed the
    NAME_LINE it already held, and every re-send was denied again (Codex review
    20261120-124621-5a9ca4)."""
    return [line for line in prompt.split("\n") if NAME_MARKER in line]


RECORD_LINES = (
    "When you finish, or stop on a blocker, write your record to {folder}<name>.md: what you "
    "did, the commit shas and the branch if you have one, and what is left. Until then, at each "
    "phase boundary append one line to that file: `PHASE: <what is done; what is next>`, for "
    "example `PHASE: committed abc1234; landing next`. A file of PHASE lines alone reads as not "
    "finished.\n"
    "List any follow-up you would suggest in that record; never propose it as a card and never "
    "start it yourself."
)
RECORD_WAIT = (
    "For you, not to paste: wait with `python {waiter} <seconds> "
    "--record \"{folder}{{name}}.md\" <name>...`, and read that session's latest messages (or "
    "`git log <checked sha>..<branch>`) before you relay or record its state."
)
WAITER_NAME = "wait-started-sessions.py"
WAITER_TILDE = "~/.claude/" + WAITER_NAME     # only when this hook's own folder cannot be found
# What the brief is missing ("name", "record" or "both") -> the opening sentence of a deny this
# check makes alone. The lines to paste follow it, then the wait line when the record lines do.
NAME_AS_IT_IS = "the new session fills in <device>, the date, the time and <task> when it starts"
# When the brief HAS a naming line, but an earlier one or one that never names the sub form, the
# line handed back replaces it: a second line above the old one leaves the old one in the brief.
NAME_OUTDATED = ("this brief's naming line is an earlier one, or does not name the sub form "
                 "(<device>s, PCs or LTs), so the new session would title itself as if the user "
                 "had started it")
NAME_NOT_BOTH = "never keep the old naming line beside the new one"
RECORD_REASON = {
    "name": (
        HOOK + ": this brief does not tell the new session to name itself, so the sidebar would "
        "not show which machine it is on or when it started. Add this line at the top of "
        "`prompt` as it is (" + NAME_AS_IT_IS + "), and call start_session again:"
    ),
    "record": (
        HOOK + ": this brief gives the new session nowhere to write its record, so nothing can "
        "wait for it or re-read what it reported. Add these two lines at the top of `prompt`, "
        "with <name> replaced by a short name for the new session, and call start_session again:"
    ),
    "both": (
        HOOK + ": this brief does not tell the new session to name itself and gives it nowhere "
        "to write its record, so the sidebar would not show which machine it is on or when it "
        "started, and nothing can wait for it or re-read what it reported. Add these three lines "
        "at the top of `prompt`, the first as it is (" + NAME_AS_IT_IS + ") and the other two "
        "with <name> replaced by a short name for the new session, and call start_session again:"
    ),
    "replace-name": (
        HOOK + ": " + NAME_OUTDATED + ". Replace the brief's naming line with this one, as it is ("
        + NAME_AS_IT_IS + "); " + NAME_NOT_BOTH + ", and call start_session again:"
    ),
    "replace-both": (
        HOOK + ": " + NAME_OUTDATED + ", and the brief gives it nowhere to write its record, so "
        "nothing can wait for it or re-read what it reported. Replace the brief's naming line "
        "with these three lines, the first as it is (" + NAME_AS_IT_IS + ") and the other two "
        "with <name> replaced by a short name for the new session; " + NAME_NOT_BOTH + ", and "
        "call start_session again:"
    ),
}
# The same, as the sentence a worktree-base deny adds under its paste-ready block (one, two or
# three more lines than the ancestry step).
RECORD_ALSO = {
    "name": (
        "The last of those lines is there because the brief does not tell the new session to "
        "name itself: paste it as it is (" + NAME_AS_IT_IS + ")."
    ),
    "record": (
        "The last two of those lines are there because the brief gives the new session nowhere "
        "to write its record: replace <name> in them with a short name for the new session."
    ),
    "both": (
        "The last three of those lines are there because the brief does not tell the new session "
        "to name itself and gives it nowhere to write its record: paste the first of the three "
        "as it is (" + NAME_AS_IT_IS + "), and replace <name> in the other two with a short name "
        "for the new session."
    ),
    "replace-name": (
        "The last of those lines is there because " + NAME_OUTDATED + ": paste it as it is ("
        + NAME_AS_IT_IS + ") to replace the brief's naming line; " + NAME_NOT_BOTH + "."
    ),
    "replace-both": (
        "The last three of those lines are there because " + NAME_OUTDATED + ", and the brief "
        "gives it nowhere to write its record: paste the first of the three as it is ("
        + NAME_AS_IT_IS + ") to replace the brief's naming line (" + NAME_NOT_BOTH + "), and "
        "replace <name> in the other two with a short name for the new session."
    ),
}

# PROPOSAL_ID DENIES: the last paragraph of any deny of a start_session call with a proposal_id.
PROPOSAL_NOTE = (
    "This call carries a proposal_id: the user has already accepted that offer, so the session it "
    "opened is already open and has no brief. Another start_session call with this proposal_id "
    "will be refused as no longer pending, so do not call start_session again, whatever the lines "
    "above say. After a memory deny, free memory first as the lines above say: the open session "
    "wakes when the brief arrives. Then send the brief to that session as a message instead, with "
    "any lines asked for above: find it with list_sessions by the offer's title, then use SendMessage (or "
    "send_message) to its id. If the work is dropped, archive that session instead."
)

_RECORD_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
_POSIX_DRIVE_RE = re.compile(r"^/([a-zA-Z])(?=/|$)")


def native_path(p):
    """On Windows, a git-bash `/c/...` path as `C:/...`; any other path unchanged."""
    if p and os.name == "nt":
        return _POSIX_DRIVE_RE.sub(lambda m: m.group(1).upper() + ":", p)
    return p


class Git(object):
    """`git -C <cwd>` with GIT_* stripped, no prompts, and one shared deadline."""

    def __init__(self, cwd):
        self.cwd = cwd
        self.start = time.monotonic()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env["GIT_TERMINAL_PROMPT"] = "0"
        self.env["GIT_OPTIONAL_LOCKS"] = "0"

    def run(self, *args):
        """stdout stripped, or None on a non-zero exit, a timeout, a missing git or any error."""
        remaining = DEADLINE - (time.monotonic() - self.start)
        if remaining <= 0:
            return None
        try:
            r = subprocess.run(["git", "-C", self.cwd] + list(args), capture_output=True,
                               stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                               timeout=min(GIT_TIMEOUT, remaining), env=self.env)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        if r.returncode != 0:
            return None
        return r.stdout.strip()


def configured_base_ref(toplevel):
    """worktree.baseRef as the user, project and local settings files resolve it (later wins),
    or None. Values outside the harness's enum are ignored; an unreadable file is skipped."""
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"),
                                                                     ".claude")
    value = None
    for path in (os.path.join(config_dir, "settings.json"),
                 os.path.join(toplevel, ".claude", "settings.json"),
                 os.path.join(toplevel, ".claude", "settings.local.json")):
        try:
            with open(path, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        worktree = data.get("worktree") if isinstance(data, dict) else None
        if isinstance(worktree, dict) and worktree.get("baseRef") in ("fresh", "head"):
            value = worktree["baseRef"]
    return value


def default_branch(git):
    """The branch a fresh worktree is cut from, resolved from local refs, or None when no
    remote-tracking ref for it exists (the harness would fetch; the hook cannot know)."""
    candidates = []
    target = git.run("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    if target and target.startswith(REMOTE_PREFIX) and len(target) > len(REMOTE_PREFIX):
        candidates.append(target[len(REMOTE_PREFIX):])
    candidates += [b for b in FALLBACK_BRANCHES if b not in candidates]
    listed = git.run("for-each-ref", "--format=%(refname)",
                     *[REMOTE_PREFIX + b for b in candidates])
    if listed is None:
        return None
    present = set(listed.splitlines())
    for branch in candidates:
        if REMOTE_PREFIX + branch in present:
            return branch
    return None


def decide(payload):
    """(updated tool_input, context line) when the prompt must be prefixed, else None."""
    if not isinstance(payload, dict) or payload.get("tool_name") not in TOOLS:
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict) or tool_input.get("isolation") != "worktree":
        return None
    prompt = tool_input.get("prompt")
    cwd = payload.get("cwd")
    if not isinstance(prompt, str) or not isinstance(cwd, str) or not cwd:
        return None
    cwd = native_path(cwd)
    if not os.path.isdir(cwd):
        return None
    git = Git(cwd)
    out = git.run("rev-parse", "--show-toplevel", "HEAD")
    lines = out.splitlines() if out else []
    if len(lines) != 2 or not _SHA_RE.match(lines[1]):
        return None
    toplevel, sha = lines
    if sha in prompt.lower():
        return None                      # the dispatcher already carries the local sha
    if configured_base_ref(toplevel) == "head":
        return None                      # the harness cuts the worktree from local HEAD
    branch = default_branch(git)
    if branch is None:
        return None
    counted = git.run("rev-list", "--count", REMOTE_PREFIX + branch + ".." + sha)
    try:
        count = int(counted)
    except (TypeError, ValueError):
        return None
    if count <= 0:
        return None
    new_input = dict(tool_input)
    new_input["prompt"] = INSTRUCTION.format(branch=branch, count=count, sha=sha) + prompt
    context = CONTEXT.format(branch=branch, count=count, short=sha[:12])
    return new_input, context


def _given(value):
    """A non-empty (not just whitespace) string."""
    return isinstance(value, str) and value.strip() != ""


def _abs_dir(cwd, path):
    """A git-printed dir (relative to cwd, or absolute) as a comparable absolute path."""
    return os.path.normcase(os.path.realpath(os.path.join(cwd, path)))


def decide_session(payload):
    """The deny reason for a start_session call whose new worktree would start behind the
    intended base, else None. See START_SESSION in the module docstring."""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict) or tool_input.get("use_worktree") is not True:
        return None
    if tool_input.get("context") not in (None, "fresh"):
        return None                      # a fork continues this conversation
    if any(_given(tool_input.get(k)) for k in ELSEWHERE_KEYS):
        return None                      # another place: this cwd's git says nothing of it
    if tool_input.get("target") not in (None, "local"):
        return None
    if tool_input.get("proposal_id") is not None:
        return None                      # a proposal start has no brief to fix
    briefs = [v for v in (tool_input.get("prompt"), tool_input.get("background")) if _given(v)]
    if not briefs:
        return None                      # a title-only offer has no brief to fix
    if any(ANCESTRY_STEP in brief for brief in briefs):
        return None                      # the brief already carries the ancestry step
    cwd = payload.get("cwd")
    if not _given(cwd):
        return None
    cwd = native_path(cwd)
    if not os.path.isdir(cwd):
        return None
    git = Git(cwd)
    dirs = git.run("rev-parse", "--git-dir", "--git-common-dir")
    dir_lines = dirs.splitlines() if dirs else []
    if len(dir_lines) != 2:
        return None
    linked = _abs_dir(cwd, dir_lines[0]) != _abs_dir(cwd, dir_lines[1])
    source = tool_input.get("source_branch")
    if _given(source):
        ref = "refs/heads/" + source
        base_sha = git.run("rev-parse", "--verify", "--quiet", ref + "^{commit}")
    elif linked:
        return None                      # the app cuts from this session's base branch
    else:
        base_sha = git.run("rev-parse", "--verify", "--quiet", "HEAD^{commit}")
        ref = git.run("symbolic-ref", "--quiet", "HEAD") or base_sha
    if not base_sha or not _SHA_RE.match(base_sha):
        return None
    base_branch = default_branch(git)
    if base_branch is None:
        return None
    counted = git.run("rev-list", "--count", "%s%s..%s" % (REMOTE_PREFIX, base_branch, base_sha))
    try:
        ahead = int(counted)
    except (TypeError, ValueError):
        return None
    if ahead <= 0:
        return None
    return SESSION_REASON.format(branch=base_branch, count=ahead, ref=ref, short=base_sha[:12],
                                 sha=base_sha)


def headroom(payload):
    """(verdict, line) from machine_load.check_headroom for a start_session call that starts a
    session on THIS machine, else None. See MEMORY HEADROOM in the module docstring."""
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    if tool_input.get("initiation") == "own_initiative":
        return None                      # a card the user may start later: nothing starts now
    if tool_input.get("target") not in (None, "local"):
        return None                      # a cloud or ssh session uses another machine's memory
    if any(_given(tool_input.get(k)) for k in HEADROOM_ELSEWHERE_KEYS):
        return None
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import machine_load
    except Exception as e:  # noqa: BLE001 -- a half-run bootstrap: said, never room
        return machine_load_missing(e)
    return machine_load.check_headroom("another session")


def on_this_machine(tool_input):
    """Whether a start_session call starts its session on THIS machine: the test headroom() makes,
    without its own_initiative exemption (a card started later still wants its record lines)."""
    return (tool_input.get("target") in (None, "local")
            and not any(_given(tool_input.get(k)) for k in HEADROOM_ELSEWHERE_KEYS))


def waiter_script():
    """The waiter as the printed command names it: the file beside this hook, by its real path,
    with forward slashes and in double quotes. PowerShell 5.1 hands python a leading ~ as written,
    so ~/.claude/ is kept only when the path cannot be resolved. Never raises."""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        return '"%s"' % os.path.join(here, WAITER_NAME).replace(os.sep, "/")
    except Exception:  # noqa: BLE001 -- the deny must still be written
        return WAITER_TILDE


def decide_record(payload):
    """(the lines to paste, the starting session's own line or "", what the brief is missing:
    "name", "record", "both", "replace-name" or "replace-both") for a start_session call whose
    brief is without the naming line, a record path or both, or whose naming line is an earlier
    one or names no sub form, else None. See STARTED-SESSION RECORD in the module docstring."""
    tool_input = payload.get("tool_input")
    prompt = tool_input.get("prompt") if isinstance(tool_input, dict) else None
    if not _given(prompt):
        return None                      # a title-only call has no brief to add the lines to
    need_name = NAME_MARKER not in prompt
    need_record = RECORD_MARKER not in prompt
    # A naming line is there, but an earlier one or one that never names the sub form: the
    # current line goes IN ITS PLACE. Tested on the marker itself, not on need_name, so each of
    # the three tests stands alone. Both read only the lines that hold the marker (naming_lines):
    # an earlier line below the current one is still caught, a task quoting old words is not.
    named = naming_lines(prompt)
    old_line = any(fragment in line for line in named for fragment in LEGACY_NAME_FRAGMENTS)
    no_sub = not any(_SUB_FORM_RE.search(line) for line in named)
    replace = NAME_MARKER in prompt and (old_line or no_sub)
    need_name = need_name or replace
    if not (need_name or need_record):
        return None                      # the brief already names itself and its record path
    if not on_this_machine(tool_input):
        return None                      # another machine's ~/.claude/run/ is out of reach
    sid = payload.get("session_id")
    short = sid.strip()[:RECORD_ID_LEN] if isinstance(sid, str) else ""
    if not _RECORD_ID_RE.match(short):
        return None                      # no session id, or one no folder name can be made of
    folder = RECORD_FOLDER.format(sid=short)
    lines = []
    if need_name:
        lines.append(NAME_LINE)
    if need_record:
        lines.append(RECORD_LINES.format(folder=folder))
    wait = RECORD_WAIT.format(waiter=waiter_script(), folder=folder) if need_record else ""
    missing = "both" if need_name and need_record else "name" if need_name else "record"
    if replace:
        missing = "replace-" + missing   # the deny says to replace the old line, not add one
    return "\n".join(lines), wait, missing


def record_reason(record):
    """The whole reason of a deny the record check makes alone: the opening sentence, the lines to
    paste, then the starting session's own line when there is one."""
    lines, wait, missing = record
    return "\n\n".join(part for part in (RECORD_REASON[missing], lines, wait) if part)


def record_also(record):
    """What the record check adds to a worktree-base deny: its lines under the ancestry step, in
    the same paste-ready block, then why they are there and the starting session's own line."""
    lines, wait, missing = record
    return "\n" + lines + "\n\n" + " ".join(part for part in (RECORD_ALSO[missing], wait) if part)


def machine_load_missing(e):
    return ("UNKNOWN", "memory headroom could not be read (machine_load.py beside this hook could "
                       "not be loaded: %s), so nothing says there is room for another session; not "
                       "blocking on it" % e)


def proposal_note(payload):
    """What every start_session deny adds when the call carries a proposal_id: a blank line and
    PROPOSAL_NOTE. Else "", so a deny of any other call is what it was. See PROPOSAL_ID DENIES in
    the module docstring."""
    tool_input = payload.get("tool_input")
    pid = tool_input.get("proposal_id") if isinstance(tool_input, dict) else None
    if not _given(pid):
        return ""
    return "\n\n" + PROPOSAL_NOTE


def deny(reason):
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}) + "\n")
    sys.stdout.flush()


def session_main(payload):
    """The start_session path: a deny on stdout (and one log line), a could-not-read line, or
    nothing. Memory headroom first and alone; then the worktree base and the naming and record
    lines, as one deny when both fire."""
    head = headroom(payload)
    if head is not None and head[0] == "LOW":
        deny(HEADROOM_REASON.format(line=head[1]) + proposal_note(payload))
        try:
            log_act(payload, "deny", card=HEADROOM_CARD)
        except Exception:  # noqa: BLE001 -- the deny is already written
            pass
        return 0
    unknown = head[1] if head is not None and head[0] == "UNKNOWN" else None
    reason = decide_session(payload)
    record = decide_record(payload)
    if reason is None and record is None:
        if unknown:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": HOOK + ": " + unknown,
            }}) + "\n")
            sys.stdout.flush()
        return 0
    card, why = CARD, None
    if reason is None:
        reason, card = record_reason(record), RECORD_CARD
    elif record is not None:
        # ONE deny for both: the missing lines join the ancestry step's paste-ready block
        reason += record_also(record)
        why = RECORD_ALSO_CODE
    deny(reason + ("\n\n" + unknown if unknown else "") + proposal_note(payload))
    try:
        log_act(payload, "deny", card=card, reason=why)
    except Exception:  # noqa: BLE001 -- the deny is already written
        pass
    return 0


def log_act(payload, action="rewrite", card=CARD, reason=None):
    """One metadata-only rule event for a rewrite or a deny (`reason`: a fixed code, never text
    from the call); any failure (no hooklib) is swallowed."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
    except Exception:  # noqa: BLE001 -- a half-run bootstrap must not cost the rewrite
        return
    def text(key):
        v = payload.get(key)
        return v if isinstance(v, str) else ""
    hooklib.rule_event(text("session_id"), text("cwd"), HOOK, card, action,
                       text("tool_use_id") or None, reason=reason)


def main():
    try:
        raw = sys.stdin.buffer.read()
        payload = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
        if isinstance(payload, dict) and payload.get("tool_name") == SESSION_TOOL:
            return session_main(payload)
        result = decide(payload)
        if result is None:
            return 0
        new_input, context = result
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "updatedInput": new_input,
            "additionalContext": context,
        }}) + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001 -- fail OPEN, see docstring
        return 0
    try:
        log_act(payload)
    except Exception:  # noqa: BLE001 -- the rewrite is already written
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
