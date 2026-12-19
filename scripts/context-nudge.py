#!/usr/bin/env python3
"""Claude Code UserPromptSubmit hook: start a fresh session at the right moment, and hand
big jobs to lean helpers.

Every prompt it reads the session's context fill and where the session stands:

  fresh     on the user's prompt at a RECORDED BOUNDARY (below), when the fill is FRESH_PCT
            or more of the AUTO-COMPACT WINDOW (below, "The window") or the session has
            compacted FRESH_COMPACTIONS times or more (its transcript's compact_boundary
            records, auto and manual alike; a helper's side-chain lines are not read). Mid-task
            it is quiet, however full the session is. The user's line names what fired
            ("Context 60% full", "This session has compacted 2 times", or both) and says a big
            new task will open in a fresh session. The model's text names the window and tells
            it to move a new job of about 10 tool calls or more to a fresh session by itself,
            giving the user the link, and to keep a quick ask or work under way here. A prompt
            that is not the user's (the delegate level's reading, below) gets no fresh line; one
            whose origin cannot be told counts as the user's.
  delegate  asked on every prompt. Its miss (both shapes below) is said only on a prompt
            that opens a REQUEST (below), the user's own: a host-sent prompt (a report
            from a session this one started, a linked-sessions note), a peer message and a
            helper's task-notification continue the request in force, so the line would
            only say the same numbers again. (Until 2026-11-30 only a prompt opening with
            NOT_A_PROMPT was skipped: one session heard "the last request ran 28 tool
            calls here" ten times in half an hour on 2026-11-22, each on another session's
            report, while those turns ran no tools.) Which prompt is being submitted is
            read two ways:
              origin  when the transcript already ends with its record (nothing replied
                      after it, and its text is the payload's prompt), that record's
                      turnOrigin, as REQUEST reads it;
              text    else the payload's prompt, on positive evidence only: not the user's
                      when what follows its <system-reminder> blocks opens with
                      NOT_THE_OWNERS (a side-sessions event, a peer message), or when nothing
                      follows them and one is another session's report (HOST_REPORT_RE, a
                      block opening 'The session "<title>"'). The prefix alone does not
                      decide: the app puts the same reports and linked-session notes above
                      the user's own words (in that session 4 user prompts open
                      with a reminder block whose text starts "The session", like its 22
                      host-sent ones), and user words after the blocks make it the user's
                      prompt. Replayed over that session either way (record written or not):
                      the line on 0 of its 22 host-sent prompts, where it was on 18, and on
                      the same 8 of 16 user prompts. Other blocks alone are the user's too:
                      a screenshot sent with no words reaches the hook as the app's
                      linked-sessions note and nothing else (a website project's user prompt,
                      2026-11-28, turnOrigin "human", an image and that one block). Until
                      2026-11-30 any blocks with nothing after them read as host-sent, which
                      silenced the line on that prompt whenever its record was not yet
                      written. Replayed over both transcripts, the text reading now calls 26
                      of their 27 host-sent prompts host-sent (all 26 by the side-sessions
                      event; the 27th, plain words under a note, is read by its turnOrigin
                      only) and 0 of their 26 user prompts.
            A prompt opening with NOT_A_PROMPT gets nothing at all; the intro below is said
            on a session's first prompt whoever sent it (a started session's brief can
            arrive host-sent). The level speaks to the model only: its text says not to
            tell the user, and it adds no systemMessage. When a line
            above speaks too it is said BESIDE that line, not dropped: it follows the
            line's paragraph in additionalContext after a blank line, and the systemMessage
            stays the line's own. (Until 2026-11-16 it was asked only when neither line
            spoke, so a session past FRESH_PCT at a boundary, or past the then URGENT_PCT,
            stopped hearing it just when a big job done in place costs the most.)
            Two moments:
              intro  the session's first prompt (no assistant reply in the transcript yet,
                     started sessions included): a job expected to need DELEGATE_MIN_TOOLS
                     or more tool calls goes out. The intro and miss name CODEX_HELPER for
                     reading or analysis and CODEX_BUILD for a bounded build with a clear
                     done line, with its hard limits beside it (CODEX_BUILD_LIMITS); any
                     other build goes to lean-builder. A lean Claude reading helper is only
                     for what Codex cannot do, its brief opening with a `Route: Claude --
                     <reason>` line (the codex-route card denies one without it); helpers
                     are briefed from BRIEF_PATH. The intro also names CODEX_ROUTES.
              miss   the prompt after a request that did a big job itself, in one of two
                     shapes. A hand-out is a DELEGATE_TOOLS call or a Bash or PowerShell
                     call running codex-ask.py through Python in helper or implement mode.
                       nothing handed out, and DELEGATE_MIN_TOOLS or more tool calls
                         (all of them, task-list calls included): that request's tool
                         calls, the context it started from, the tokens it re-read, and
                         about what a lean helper starting at LEAN_START_TOKENS would
                         have re-read;
                       work handed out, and still DELEGATE_MIN_TOOLS plus HANDED_ALLOWANCE
                         for each hand-out call, or more, tool calls made in place (the
                         request's tool calls less its hand-out calls and its task-list
                         calls, PLAN_TOOL and WRAP_UP_TOOL): the calls made in place, the
                         calls handed out, the context it started from and the tokens it
                         re-read, and to put the reading, the edits and the checks in the
                         helper's brief too. No lean-helper estimate: the re-read figure
                         covers the replies that briefed and waited on the helpers, so
                         it would be unsound for a request done partly in place.
                     (Until 2026-11-16 one hand-out call marked the whole request as
                     handed out, however many tool calls the session then ran itself.)
            A REQUEST is the delegate level's own span, not the boundary reader's turn. One
            opens at a user prompt whose turnOrigin is absent, "human" or "sdk", and at a
            message the user sent while the session was busy (a queued_command attachment
            from origin kind "human"). Anything else continues the request in force: a host
            reminder (turnOrigin "host_synthetic"), a helper's task-notification, a peer
            message, a queued task-notification; a session's first host-sent brief lands in
            the initial request.
  test tier a RED last test tier of the project the session's cwd is in (machine_load.py's
            last-tier record, written by every bootstrap-script `--test` / `--verify` tier
            when it ends): one "[test tier] RED on <sha7> ..." line naming the failing suites,
            once per session for each record, and one "green again" line once when a green
            record follows a red one this session was told of. Nothing for no record, or for a
            green one the session never saw red. What a session was told is kept in
            <tiers dir>/seen/<session id>.json. Said BESIDE any line above (after a blank line
            in additionalContext, no systemMessage of its own). UPGRADE-QUEUE 2026-11-22: a
            tier came back red 50 minutes after a wrap's commit and the session the user was
            in by then never heard of it. Any error here means no line, never a failed prompt.
  quiet     anything else: a session in the middle of its work, however full, included.

The delegate numbers, made with transcript-mining/delegation-metrics.py on a desktop: first
over 2026-11-01 to 15 (232 sessions, 428 helpers; docs/2026-11-15-delegate-by-default.md),
re-measured 2026-12-06 with the estimator corrected (a reply copied into a forked or resumed
session's file counted once, and each moved call's saving capped at its own context; Codex
20261206-123816-8f2da9) over that window and over the 14 days to 2026-12-06 12:45 UTC:
  DELEGATE_MIN_TOOLS  requests of 10 or more tool calls hold 97% of the saving a helper
                      offers over 11-01 to 15 (the correction moved it by 0.1 point) and 92%
                      over the later 14 days. Requests of 5 to 9 cost 2% of all usage there
                      and 5% here. Handing out 1 to 4 nets a gain in dollars (15% and 18% of
                      those requests' cost), but in only 45 of 135 and 71 of 270 of them:
                      "it loses usage" held in the price index the first measurement used.
  LEAN_START_TOKENS   the median first request of lean helpers: 6.7K over 11-01 to 15 (103
                      helpers), 14K over the later 14 days (196); the constant is the later.
A "call" in the re-read figures is one reply: the app writes one reply as several
transcript lines that repeat its usage, so the reader keeps each message id once, with its
last line's usage (summing lines overcounted about 2.4 times).

The numbers for a request that handed work out, measured on a laptop 2026-11-17 with
this file's reader over 830 main transcripts touched since 2026-10-01 (3,647 requests;
made with transcript-mining/hand-out-scan.py): 580 requests handed work out and still ran
a median 25.5 tool calls in place, task-list calls left out (a quarter 13 or fewer, a
quarter 58 or more). A bar of 10 in place would speak on 485 of the 580; 10 plus 10 for
each hand-out speaks on 301.
  HANDED_ALLOWANCE    a judgment, not a measurement: a job handed out by the book still
                      costs the main session its spec reads, the worktree, the landing and
                      a check, and 10 tool calls for each hand-out is the room given for
                      them. The scan counts how often a bar speaks, not which bar is right.

A RECORDED BOUNDARY, read from the main transcript alone. "The last turn" is the span
after the last real prompt, or the one before it when the transcript already ends with
the prompt being submitted. All four must hold:
  1. the last turn recorded its work: a git commit (hooklib's executable-text reading,
     shared with the git guard) or a committing script (land-build.py, file-inbox.py,
     park-worktree.py) RUN by a Python interpreter or as the command itself -- never a
     script merely named as an argument -- FINISHED there: a foreground call with no
     error, or a background one whose completion notification arrived;
  2. no file was edited after the last record, by an edit tool or by a shell command (the
     harness's bashEditDiff; a git pull, checkout or merge brings committed bytes and does
     not count); scratchpad, temp, memory and ~/.claude/run writes are durable as written
     and do not count;
  3. nothing the session started is still running: every background shell, agent and
     workflow call has its terminal notification, matched by its tool-use id or by the
     task id its launch returned (some agent notifications carry only the task id), or
     was stopped by a TaskStop that did not error (a stop writes no notification); a call
     that ended other than "completed" (killed, stopped, failed) counts as an edit under
     rule 2, because what it wrote is unknown;
  4. the task list is closed: no task-list update after the last wrap-up box.
Anything the reader cannot establish (hooklib missing, an unreadable transcript) counts
as NOT at a boundary: quiet.
Not read: sessions this one started (their state is not in its own transcript reliably),
so a coordinator whose started sessions are still working can be told at its own commit.

The window. The fill is the latest reply's input tokens (the payload's context_window when
it carries tokens; the Desktop app's UserPromptSubmit payload carries no context_window at
all, measured 2026-12-05) over the AUTO-COMPACT WINDOW, Claude Code's precedence as its docs
give it (code.claude.com/docs/en/model-config, "Set the auto-compact window"):
  1. CLAUDE_CODE_AUTO_COMPACT_WINDOW in the environment (it overrides every settings file);
     a bare number is tokens, k or M may follow it, and a value under 100K is read as 100K
     (ENV_MIN_WINDOW), as Claude Code treats it;
  2. else the first settings file that sets a window, highest scope first: the project's
     .claude/settings.local.json, its .claude/settings.json, then the user's settings.json
     (in CLAUDE_CONFIG_DIR, else ~/.claude). The project is CLAUDE_PROJECT_DIR, which Claude
     Code exports to its hooks (in a Desktop worktree session that is the main checkout,
     where the app reads project settings from, while the payload's cwd is the worktree),
     else the payload's cwd. In a file, the model's own modelSettings.<model>.autoCompactWindow
     (where /autocompact saves it; the model id is the latest reply's message.model, as
     written and then without a [1m]-style suffix; an app-written "<synthetic>" reply is
     skipped) comes before the top-level autoCompactWindow; "auto" in either asks for the
     default (3) and ends the search, as /autocompact auto does;
  3. else the default, "auto": AUTO_WINDOW, 400K, on current models with a native 1M window
     from Claude Code v2.1.334 (AUTO_SINCE). A transcript whose lines name an older version
     gets the model's window, as before it; one that names none is taken to run a current
     Claude Code;
  4. capped at the model's window (the payload's context_window_size, else MODEL_WINDOW, 1M).
Not read: managed settings and the --autocompact flag (neither is used on these machines); a
model alias as the modelSettings key; CLAUDE_CODE_DISABLE_1M_CONTEXT and the 200K models
(Sonnet 4.6 and Opus 4.6 without extended context: with no context_window in the payload the
model's window is taken as 1M); a session moved with /cd (Claude Code then reads the new
directory's project settings, while CLAUDE_PROJECT_DIR stays where the session started).
Which of two files wins when the user's sets a model's own entry and the project's only a
top-level key is not in the docs: the higher scope does here. One desktop sets
modelSettings.claude-opus-5-5.autoCompactWindow 500000 (the user, 2026-12-05); every other
model there runs at the 400K default. (The build that landed first, 834e7d8, read "nothing
set" as the model's 1M, read project settings under the payload's cwd only and took an
environment value under 100K as it stood: Codex 20261205-183000-12b854.)

The two numbers, re-checked on that desktop 2026-12-05 over the 914 main transcripts on the
machine (written 2026-08-03 to 2026-12-05; 5,846 prompts) with
transcript-mining/context-boundary-scan.py --window 500000, which replays this file's
reader, window and decide() (re-run after the fix-forward, which also places each
compaction before or after a prompt by its line, not its call count). What was MEASURED:
  - a fresh session's first call is a median 156K tokens (106K of it written to the cache),
    and its fill when its second prompt arrives a median 243K;
  - 122 compactions, all auto, 105 of them after an idle hour, at a median 432K; the first
    call after one is a median 181K. 58 sessions compacted once, 20 twice, 8 three times
    or more;
  - past FRESH_PCT of a 500K window (250K) at a recorded boundary: 1,291 prompts in 514
    sessions, followed by a median 4 calls (quartiles 0, 4, 34) before the session ended,
    sat idle an hour, compacted, or reached 500K. On re-reads alone a fresh start comes out
    ahead on 24% of them when its start is counted to its second prompt and 45% when only
    its first call is; the break-even at 250K is 539 and 23 calls;
  - at a recorded boundary after exactly 2 compactions: 26 prompts in 17 sessions, at a
    median 328K, followed by a median 9 calls; a fresh start comes out ahead on 19% / 38%;
  - under the 500K window the line speaks on 1,295 of the 5,846 prompts (1,266 on the fill,
    4 on compactions alone, 25 on both); the 1M rule (fresh from 50% of 1M at a boundary,
    URGENT from 75%) spoke on 642. With the windows the hook resolves today, 1,011: 500K
    for claude-opus-5-5 (3,131 prompts), the 400K default for the other models in
    transcripts from Claude Code 2.1.334 on (19), and 1M for the rest, written before it
    (2,696).
What is JUDGMENT, not measurement:
  FRESH_PCT         half the window. The re-read sums above do not justify it alone: they
                    count no compaction (the summary call and its cost are not in the
                    transcript) and no re-read after an idle hour, which is where a fresh
                    start saves most, and they cannot weigh a summary's lost detail. The
                    user ruled on 2026-12-05 that a fresh start at a finished task is
                    cheaper and cleaner than continuing into summaries of summaries; half the
                    window is the point the user approved.
  FRESH_COMPACTIONS two: the second summary is a summary of a summary. Under a 500K window
                    it adds 4 prompts to the fill rule's; sessions that compact on an idle
                    hour below half the window are the ones it is for, and their count will
                    change now that sessions also compact at 500K.
Re-measure with that scan (no --window: each prompt against the window the hook resolves
for it today; --window N: every prompt against N).

The desktop app renders neither custom statuslines nor hook systemMessages, so the
fresh level's instruction is delivered via hookSpecificOutput.additionalContext: it injects
into the model's turn, and the model moves the user's message to a fresh session or answers
it here. systemMessage carries the user's line for surfaces (e.g. the terminal CLI) that do
render it. The delegate level carries none of its own: it is for the model, and the user
never sees it. Beside the fresh line the systemMessage is that line's alone.
"""
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

FRESH_PCT = 50
FRESH_COMPACTIONS = 2

# The delegate level (module docstring; re-measured 2026-12-06): requests of 10+ tool calls
# hold 92 to 97% of the saving; a lean helper's median first request is 14K tokens (196
# helpers, the 14 days to 2026-12-06; 6.7K over 2026-11-01 to 15).
DELEGATE_MIN_TOOLS = 10
LEAN_START_TOKENS = 14000
# A request that handed work out may still make this many tool calls in place for each
# hand-out, on top of DELEGATE_MIN_TOOLS, before it is reminded. A judgment, not a
# measurement (module docstring).
HANDED_ALLOWANCE = 10
DELEGATE_TOOLS = frozenset(("Agent", "Task", "Workflow", "mcp__ccd_session__start_session",
                            "mcp__ccd_session__hand_off_to_session"))
BRIEF_PATH = "~/.claude/skills/orchestrate/helper-brief.md"   # named in the line, never opened
# The Codex helper (the user, 2026-12-07: "Yes, build it", on the Codex helper routing revision
# in the central tooling repo): the intro and the miss name
# it for reading and analysis jobs. The intro also names the routing table. Named, never run.
CODEX_HELPER = "python $HOME/.claude/codex-ask.py --kind helper --task <task>"
CODEX_BUILD = "python $HOME/.claude/codex-ask.py --kind implement --risk <routine|high>"
# The build route's hard limits (codex-ask.py --routes), named beside it in both lines.
CODEX_BUILD_LIMITS = "not rulebook, skill or memory edits, personal data, money or secrets"
CODEX_ROUTES = "codex-ask.py --routes"
# These codex-ask modes take precedence over --kind.
CODEX_NON_LAUNCH = frozenset(("--routes", "--status", "--report", "--receipt", "--outcome",
                              "--rules", "--holders", "--help", "-h", "--effort-check",
                              "--fix-forward", "--burn", "--burn-clear"))
DELEGATE_TAG = "[context-monitor hook | delegate] For you, not the user (do not mention it): "
# A user prompt with one of these turnOrigins opens a request (None: the field is absent).
REQUEST_ORIGINS = (None, "human", "sdk")

DEBUG_MARKER = os.path.expanduser("~/.claude/.statusline-debug")
DEBUG_DUMP = os.path.expanduser("~/.claude/.context-hook-last.json")
# The model's own window when the payload does not give one: the cap on any auto-compact window
# (Claude Code caps the setting at the model's window).
MODEL_WINDOW = 1_000_000
# The auto-compact window (module docstring, "The window"): the environment variable first, then
# each settings file, highest scope first; in a file the model's own entry, then the top level;
# else the default.
WINDOW_ENV = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
WINDOW_KEY = "autoCompactWindow"
ENV_MIN_WINDOW = 100_000     # an environment value under it is read as it (Claude Code's floor)
AUTO = "auto"                # a settings value asking for the default, as /autocompact auto does
AUTO_WINDOW = 400_000        # the default, "auto", on current models with a native 1M window ...
AUTO_SINCE = (2, 1, 334)     # ... from this Claude Code version; before it, the model's window
VERSION_RE = re.compile(r"^\s*(\d+)\.(\d+)\.(\d+)")
# Where the project's settings are read from: CLAUDE_PROJECT_DIR (exported to hooks; a Desktop
# worktree session's main checkout), else the payload's cwd.
PROJECT_ENV = "CLAUDE_PROJECT_DIR"
SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([kKmM]?)\s*$")
MODEL_SUFFIX_RE = re.compile(r"\[[^\]]*\]$")    # claude-opus-5-5[1m] -> claude-opus-5-5

RECORD_SCRIPT_RE = re.compile(r"\b(?:land-build|file-inbox|park-worktree)\.py\b")
RECORD_SCRIPTS = frozenset(("land-build.py", "file-inbox.py", "park-worktree.py"))
NOT_A_RECORD_RE = re.compile(r"--dry-run\b|--help\b|--selftest\b")
PYTHON_RE = re.compile(r"^(?:python(?:\d+(?:\.\d+)?)?|py)(?:\.exe)?$")
PYTHON_ARG_OPTS = frozenset(("-W", "-X", "-Q"))   # options whose next word is their value
NOTE_OPEN = "<task-notification>"
NOTE_BLOCK_RE = re.compile(r"<task-notification>(.*?)</task-notification>", re.DOTALL)
NOTE_TOOL_ID_RE = re.compile(r"<tool-use-id>\s*([^<\s]+)\s*</tool-use-id>")
NOTE_TASK_ID_RE = re.compile(r"<task-id>\s*([^<\s]+)\s*</task-id>")
NOTE_STATUS_RE = re.compile(r"<status>\s*([A-Za-z_-]+)\s*</status>")
EDIT_TOOLS = frozenset(("Edit", "Write", "MultiEdit", "NotebookEdit"))
SHELL_TOOLS = frozenset(("Bash", "PowerShell"))
STOP_TOOLS = frozenset(("TaskStop", "KillShell"))
DURABLE_ON_WRITE_RE = re.compile(
    r"/(?:temp|tmp)/|/scratchpad/|/\.claude/projects/[^/]+/memory/|/\.claude/run/",
    re.IGNORECASE)
PLAN_TOOL = "mcp__ccd_turn__update_plan"
WRAP_UP_TOOL = "mcp__ccd_turn__wrap_up"
# Bookkeeping, not work a helper could have taken: left out of a request's in-place count.
TASK_LIST_TOOLS = frozenset((PLAN_TOOL, WRAP_UP_TOOL))
NOT_A_PROMPT = ("<task-notification>", "Base directory for this skill:",
                "<local-command-stdout>", "Caveat: The messages below")
# The fresh and delegate levels read the app's opening reminder blocks and what follows them
# to recognize a host-sent prompt.
REMINDER_BLOCK_RE = re.compile(r"\s*<system-reminder>.*?</system-reminder>", re.DOTALL)
# One of those blocks that is another session's report: 'The session "<title>" you started ...'.
HOST_REPORT_RE = re.compile(r'\s*<system-reminder>\s*The session "')
NOT_THE_OWNERS =("<side-sessions-event>", "<cross-session-message", "<agent-message")


def _load_hooklib():
    """hooklib.py lives beside this file (bootstrap's flat install). Missing, the
    boundary cannot be read: the fresh line stays quiet, and the hook never wedges."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import hooklib
    return hooklib


def main():
    raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        data = {}
    if not isinstance(data, dict):
        data = {}

    if os.path.exists(DEBUG_MARKER):
        try:
            with open(DEBUG_DUMP, "w", encoding="utf-8") as fh:
                fh.write(raw)
        except OSError:
            pass

    path = data.get("transcript_path")
    try:
        reading = read_transcript(path, _load_hooklib())
    except Exception:
        reading = None
    if reading is not None:
        # The fill against the auto-compact window this session runs under (never raises).
        reading["window"] = effective_window(data, reading.get("model"),
                                             version=reading.get("version"))
        tokens = _tokens_from_payload(data.get("context_window"))
        if tokens is None:
            tokens = reading["tokens"]
        reading["pct"] = fill_pct(tokens, reading["window"])
    pct = reading["pct"] if reading is not None else None
    prompt_text = data.get("prompt")
    emit(beside_tier(combine(decide(pct, reading, prompt_text),
                             delegate(reading, prompt_text)), data))


# --------------------------------------------------------------------------- #
# The test tier level: a red last tier of this session's project, said once
# --------------------------------------------------------------------------- #

TIER_TAG = "[test tier] "


def _load_machine_load():
    """machine_load.py lives beside this file (bootstrap's flat install), like hooklib."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import machine_load
    return machine_load


def tier_line(data):
    """The test tier line for this prompt, or None. Raises on an error (beside_tier says nothing then).
    A line is said only once what was said is recorded for the session, so it cannot repeat."""
    cwd, session = data.get("cwd"), data.get("session_id")
    if not (isinstance(cwd, str) and cwd and isinstance(session, str) and session):
        return None
    ml = _load_machine_load()
    rec = ml.last_record(cwd)
    if rec is None:
        return None
    key, rid = str(rec.get("key") or ml.project_key(rec["project"])), str(rec.get("id"))
    seen_path = ml.tiers_dir() / ml.SEEN_DIR / (re.sub(r"[^A-Za-z0-9._-]", "_", session)[:120] + ".json")
    seen = ml._read_json(seen_path) or {}
    told = seen.get(key) if isinstance(seen.get(key), dict) else {}
    if told.get("id") == rid:
        return None                         # this record was already said in this session
    verdict = ml.tier_verdict(rec)
    where = "%s (%s, ended %s)" % (ml.short_sha(rec), ml.tier_name(rec), ml.ended_text(rec))
    if verdict == ml.GREEN:
        if not told.get("red"):
            return None                     # never told of a red one: nothing to clear
        line = (TIER_TAG + "green again on %s: the red test tier said earlier in this session is "
                "cleared. Tell the user in one line." % where)
    else:
        line = (TIER_TAG + "RED on %s: %s -- the project's last test tier, which may "
                "predate your work. Tell the user in one line." % (where, ml.failing_text(rec)))
    seen[key] = {"id": rid, "red": verdict != ml.GREEN}
    ml._write_json(seen_path, seen)
    return line


def beside_tier(said, data):
    """said with the test tier line after its additionalContext (a blank line between), or
    the line alone. Never raises: any error means said as it is."""
    try:
        line = tier_line(data)
        if not line:
            return said
        if not said:
            return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                           "additionalContext": line}}
        both = dict(said)
        both["hookSpecificOutput"] = dict(said["hookSpecificOutput"])
        both["hookSpecificOutput"]["additionalContext"] = "\n\n".join(
            (said["hookSpecificOutput"]["additionalContext"], line))
        return both
    except Exception:
        return said


def combine(said, reminder):
    """One output for the prompt, from decide()'s (the fresh line, or {}) and delegate()'s
    (the reminder, or {}). Either alone is returned as it is. When both speak the reminder
    follows the line's paragraph in additionalContext after a blank line, and the
    systemMessage stays the line's own, so the user still sees only the line.
    Never raises: an error while joining them means the line alone, so the reminder cannot
    cost a session its fresh line."""
    if not reminder:
        return said
    if not said:
        return reminder
    try:
        line, extra = said["hookSpecificOutput"], reminder["hookSpecificOutput"]
        both = dict(said)
        both["hookSpecificOutput"] = dict(line)
        both["hookSpecificOutput"]["additionalContext"] = "\n\n".join(
            (line["additionalContext"], extra["additionalContext"]))
        return both
    except Exception:
        return said


def decide(pct, reading, prompt_text=None):
    """Give the user's prompt the fresh instructions at a recorded boundary when either
    the fill reaches FRESH_PCT or the compaction count reaches FRESH_COMPACTIONS. An
    unreadable transcript gives no boundary. An unknown prompt origin counts as the
    user's, including when the boundary scan calls without a prompt."""
    if reading is None or not reading["boundary"]:
        return {}
    full = pct is not None and pct >= FRESH_PCT
    compacted = reading.get("compactions", 0) >= FRESH_COMPACTIONS
    if not (full or compacted):
        return {}
    try:
        owner = owners_prompt(reading, prompt_text)
    except Exception:
        owner = True
    if not owner:
        return {}
    return message(pct, reading.get("compactions", 0), reading.get("window"), full, compacted)


def delegate(reading, prompt_text):
    """The delegate level's output, asked on every prompt (main() says it beside decide()'s
    line when both speak): the intro at a session's first prompt; after a request that
    handed nothing out, the miss at DELEGATE_MIN_TOOLS or more tool calls (all of them,
    task-list calls included); after a request that did hand work out, the reminder at
    DELEGATE_MIN_TOOLS plus HANDED_ALLOWANCE for each hand-out, or more, calls made in
    place; else {}. A prompt whose text opens with NOT_A_PROMPT (a helper's
    task-notification) gets {}, the intro included; after the intro, so does any prompt
    owners_prompt() says is not the user's. A missing or non-string prompt counts as the
    user's.
    Never raises: any error here means {}, so this level cannot cost the others."""
    try:
        if reading is None:
            return {}
        if reading["first_prompt"]:
            if not_a_prompt(prompt_text):
                return {}
            return delegate_message(
                "a job you expect to need %d or more tool calls goes out: a reading or "
                "analysis job (trace, analyze, draft tests, research, challenge) to the Codex "
                "helper, %s in the background (the routes: %s); a bounded build with a clear "
                "done line to a Codex build, %s (%s); any other build to lean-builder in its "
                "own worktree; a lean Claude reading helper only for what Codex cannot do, its "
                "brief's first line Route: Claude -- <reason>; brief a helper from %s; "
                "questions, decisions and small edits stay here."
                % (DELEGATE_MIN_TOOLS, CODEX_HELPER, CODEX_ROUTES, CODEX_BUILD,
                   CODEX_BUILD_LIMITS, BRIEF_PATH))
        if not owners_prompt(reading, prompt_text):
            return {}
        handed = reading["turn_handed"]
        if handed == 0 and reading["turn_tools"] >= DELEGATE_MIN_TOOLS:
            return delegate_message(
                "the last request ran %d tool calls here, from %s of context, and re-read "
                "%s tokens; a lean helper would have re-read about %s. Hand the next job of "
                "%d or more tool calls to the Codex helper for reading or analysis (%s in "
                "the background), to a Codex build for a bounded build with a clear done line "
                "(%s; %s) or to lean-builder for any other build; a lean Claude reading helper "
                "only for what Codex cannot do, its brief's first line Route: Claude -- "
                "<reason>, briefed from %s."
                % (reading["turn_tools"], tokens_text(reading["turn_start_tokens"]),
                   tokens_text(reading["turn_reread"]),
                   tokens_text(reading["turn_lean_estimate"]), DELEGATE_MIN_TOOLS,
                   CODEX_HELPER, CODEX_BUILD, CODEX_BUILD_LIMITS, BRIEF_PATH))
        allowed = DELEGATE_MIN_TOOLS + HANDED_ALLOWANCE * handed
        if handed >= 1 and reading["turn_in_place"] >= allowed:
            # No lean-helper estimate in this line: the request's re-read figure covers the
            # replies that briefed and waited on its helpers too, so what a helper would
            # have re-read for the part done in place cannot be told from it.
            return delegate_message(
                "the last request ran %d tool calls here beside %d handed out, from %s of "
                "context, and re-read %s tokens. Put the reading, the edits and the checks "
                "in the helper's brief too (%s); keep the brief, the landing and the answer "
                "here."
                % (reading["turn_in_place"], handed,
                   tokens_text(reading["turn_start_tokens"]),
                   tokens_text(reading["turn_reread"]), BRIEF_PATH))
        return {}
    except Exception:
        return {}


def not_a_prompt(prompt_text):
    return isinstance(prompt_text, str) and prompt_text.lstrip().startswith(NOT_A_PROMPT)


def owners_prompt(reading, prompt_text):
    """A NOT_A_PROMPT prefix never opens a request. Otherwise use the matching transcript
    record's turnOrigin when available, or look for host-sent text in the payload."""
    if not_a_prompt(prompt_text):
        return False
    tail = reading.get("tail_prompt")
    if tail is not None and same_prompt(tail[1], prompt_text):
        return tail[0] in REQUEST_ORIGINS
    return not host_sent_text(prompt_text)


def same_prompt(blocks, prompt_text):
    """The payload's prompt is this record's text: all its text blocks, or its last one
    (whitespace not compared)."""
    if not isinstance(prompt_text, str) or not blocks:
        return False
    want = " ".join(prompt_text.split())
    return bool(want) and want in (" ".join("\n".join(blocks).split()),
                                   " ".join(blocks[-1].split()))


def host_sent_text(text):
    """A prompt's text that is not the user's, on positive evidence of a host report only:
    one of NOT_THE_OWNERS (a side-sessions event, a peer message) first once its opening
    <system-reminder> blocks are skipped, or those blocks and nothing after them when one of
    them is another session's report (HOST_REPORT_RE). Blocks alone that hold no report
    (the linked-sessions note the app sends with a user's screenshot and no words) are the
    user's prompt; so are the user's own words after the blocks (the app puts
    linked-session notes and reports above them), and a prompt with a reminder block later
    in its text."""
    if not isinstance(text, str):
        return False
    rest, blocks = text, []
    m = REMINDER_BLOCK_RE.match(rest)
    while m:
        blocks.append(m.group(0))
        rest = rest[m.end():]
        m = REMINDER_BLOCK_RE.match(rest)
    rest = rest.strip()
    reported = any(HOST_REPORT_RE.match(b) for b in blocks)
    return (reported and not rest) or rest.startswith(NOT_THE_OWNERS)


def delegate_message(text):
    """For the model only: no systemMessage, so no surface shows it to the user."""
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                   "additionalContext": DELEGATE_TAG + text}}


def tokens_text(n):
    """840K under a million, 11.2M from there."""
    k = int(round(n / 1000.0))
    return "%dK" % k if k < 1000 else "%.1fM" % (n / 1000000.0)


def size_text(n):
    """A window's size: 500K, 1M (whole millions without the .0), else as tokens_text."""
    if n >= 1000000 and n % 1000000 == 0:
        return "%dM" % (n // 1000000)
    return tokens_text(n)


def message(pct, compactions, window, full, compacted):
    """Name the fill or compaction trigger in the user's line. Give the assistant the
    session state and the instructions for moving a big new task or keeping the work here."""
    if full and compacted:
        why = f"Context {pct}% full after {compactions} compactions, and the last work is committed"
    elif full:
        why = f"Context {pct}% full and the last work is committed"
    else:
        why = f"This session has compacted {compactions} times and the last work is committed"
    line = f"{why}. A big new task will open in a fresh session; quick asks stay here."
    if pct is None:
        state = f"The session has compacted {compactions} times; its current fill is not known yet."
    else:
        state = (f"The session's context is {pct}% of its {size_text(window or MODEL_WINDOW)} "
                 f"auto-compact window")
        state += (f", and it has compacted {compactions} time{'s' if compactions != 1 else ''}."
                  if compactions else ".")
    return {
        "systemMessage": line,
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": (
                f"[context-monitor hook | fresh] {state} "
                "The user's standing instruction (2026-12-09, asked whether a big new task in "
                "a long session should start in a fresh one by itself: \"Yes, build that\"). "
                "Judge the message you are answering:\n\n"
                "MOVE IT when it asks for a new piece of work that will take about 10 tool calls "
                "or more: a build, a multi-step fix, a review, a batch. A yes to a big new job "
                "you offered counts as asking for it. Do none of it here. Call "
                "mcp__ccd_session__start_session (load it with ToolSearch if it is deferred) "
                "with initiation \"user_asked\", context \"fresh\" and a brief that stands on "
                "its own: the user's request word for word, what was already found or ruled "
                "here that it needs, the files or area, anything left uncommitted, and what done "
                "looks like. Then tell the user in one line what moved, with the new session's "
                "link.\n\n"
                "KEEP IT HERE, and do not mention this notice, when it is a question, a status "
                "check, a quick edit, an answer about work already under way here, a wrap or "
                "handoff, or a step that only makes sense with this session's unfinished work, "
                "or when the user says to do it here. A question or an idea is not a request "
                "to start. If the tool is missing or refuses, do the task here and say why in "
                "one line."
            ),
        },
    }


# --------------------------------------------------------------------------- #
# Transcript reading: fill and the boundary in one forward pass
# --------------------------------------------------------------------------- #

def read_transcript(path, hooklib):
    """{'pct', 'tokens', 'boundary', 'why'} for a main transcript, plus the delegate
    level's 'turn_tools', 'turn_handed', 'turn_in_place', 'turn_delegated',
    'turn_start_tokens', 'turn_reread', 'turn_lean_estimate' (the REQUEST that just ended,
    which is not always the turn the boundary reads), 'first_prompt' and 'tail_prompt';
    or None."""
    if not path or not os.path.isfile(str(path)):
        return None
    reader = BoundaryReader(hooklib)
    with open(str(path), "rb") as fh:
        for line in fh:
            reader.feed_line(line)
    return reader.result()


class BoundaryReader(object):
    """Feed it a main transcript's lines in order; result() is the hook's reading as of
    the last line fed. transcript-mining/context-boundary-scan.py replays this class
    prompt by prompt, so the measured rule is the shipped one, and
    transcript-mining/hand-out-scan.py reads its per-request counts (req_tools,
    req_handed, req_task_list) by name."""

    def __init__(self, hooklib):
        self.hooklib = hooklib
        self.last_usage = None
        self.compactions = 0      # compact_boundary records: each time the session compacted
        self.model = None         # the latest reply's model id (the window's per-model key)
        self.version = None       # the Claude Code version on the latest line that names one
        self.pending = {}         # tool_use_id -> call summary while in flight
        self.background = {}      # tool_use_id -> call summary, launched, not notified
        self.task_ids = {}        # task / agent id a launch returned -> its tool_use_id
        self.seq = 0
        self.turn_active = [False]
        self.turn_record = [0]    # seq of the last finished record in each turn
        # The delegate level's requests (module docstring): their own list, because a host
        # reminder opens a turn but not a request, and a queued human message the reverse.
        self.req_active = [False]       # any assistant activity in each request
        self.req_tools = [0]            # tool_use blocks in each request
        self.req_handed = [0]           # delegate tools and shell calls that launch Codex work
        self.req_task_list = [0]        # the task-list calls among them (TASK_LIST_TOOLS)
        self.req_calls = [{}]     # each request's replies: message id -> prompt tokens, in order
        self.any_assistant = False
        self.last_prompt = None   # (turnOrigin, text blocks) of the last real prompt
        self.anonymous = 0       # replies with no message id: each its own key
        self.edit_seq = 0
        self.record_seq = 0
        self.plan_seq = 0
        self.wrapup_seq = 0

    def feed_line(self, line):
        line = line.strip()
        if not line:
            return
        try:
            ev = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            return
        if isinstance(ev, dict) and not ev.get("isSidechain"):
            self.feed(ev)

    def feed(self, ev):
        typ = ev.get("type")
        version = ev.get("version")
        if isinstance(version, str) and version:
            self.version = version      # the default window's gate (module docstring)
        if typ == "system" and ev.get("subtype") == "compact_boundary":
            self.last_usage = None
            self.compactions += 1
            return
        for tool_id, task_id, status in _notifications(ev):
            summ = self._finish(tool_id, task_id)
            if summ is None:
                continue
            if status != "completed":
                # Killed, stopped or failed part way: what it wrote is unknown (a mutation
                # battery killed mid-row leaves its mutant in the source). Only a later
                # commit makes a boundary again (Codex 20261113-023719-8dee00).
                self._unknown()
            elif summ.get("record"):
                self._record()
        if typ == "attachment" and _queued_human(ev.get("attachment")):
            self._new_request()
        msg = ev.get("message")
        if not isinstance(msg, dict):
            return
        if typ == "assistant":
            self.turn_active[-1] = True
            self.req_active[-1] = True
            self.any_assistant = True
            model = msg.get("model")
            if isinstance(model, str) and model and not model.startswith("<"):
                self.model = model      # "<synthetic>" is the app's, not a model's
            usage = msg.get("usage")
            if isinstance(usage, dict):
                tokens = sum(usage[k] for k in (
                    "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                    if _num(usage.get(k)))
                if tokens > 0:
                    self.last_usage = tokens
                    self._call(msg, tokens)
            for tu in self.hooklib.tool_uses(ev):
                self._tool_use(tu)
        elif typ == "user":
            results = list(self.hooklib.tool_results(ev))
            for tr in results:
                self._tool_result(tr, ev)
            if not results and _is_real_prompt(ev, msg):
                self.turn_active.append(False)
                self.turn_record.append(0)
                self.last_prompt = (ev.get("turnOrigin"), _text_blocks(msg))
                if ev.get("turnOrigin") in REQUEST_ORIGINS:
                    self._new_request()

    def _new_request(self):
        self.req_active.append(False)
        self.req_tools.append(0)
        self.req_handed.append(0)
        self.req_task_list.append(0)
        self.req_calls.append({})

    def _call(self, msg, tokens):
        """One reply's prompt tokens, kept once per message id: the app writes one reply as
        several lines that repeat its usage, so the last line's figure stands for the reply
        and the reply keeps its first place in the request."""
        key = msg.get("id")
        if not isinstance(key, str) or not key:
            self.anonymous += 1
            key = ("no id", self.anonymous)
        self.req_calls[-1][key] = tokens

    def _tool_use(self, tu):
        name = tu.get("name") or ""
        self.req_tools[-1] += 1
        inp = tu.get("input") if isinstance(tu.get("input"), dict) else {}
        if name in DELEGATE_TOOLS or (name in SHELL_TOOLS and
                                      codex_launch(inp.get("command"), self.hooklib, name)):
            self.req_handed[-1] += 1
        if name in TASK_LIST_TOOLS:
            self.req_task_list[-1] += 1
        if name == PLAN_TOOL:
            self.seq += 1
            self.plan_seq = self.seq
        elif name == WRAP_UP_TOOL:
            self.seq += 1
            self.wrapup_seq = self.seq
        tid = tu.get("id")
        if not isinstance(tid, str) or not tid:
            return
        summ = {"bg": inp.get("run_in_background") is True}
        if name in SHELL_TOOLS:
            cmd = str(inp.get("command") or "")
            summ["record"] = is_record_command(cmd, self.hooklib, name)
            summ["shell"] = not self.hooklib.git_tree_sync(cmd)
        elif name in EDIT_TOOLS:
            path = str(inp.get("file_path") or inp.get("notebook_path") or "")
            summ["edit"] = not durable_on_write(path)
        elif name in STOP_TOOLS:
            summ["stop"] = str(inp.get("task_id") or inp.get("shell_id") or "")
        self.pending[tid] = summ

    def _finish(self, tool_id, task_id):
        """Take a launched call off the running list by its tool-use id or the task id its
        launch returned; its summary, or None when neither names one."""
        key = tool_id if tool_id in self.background else self.task_ids.get(task_id)
        summ = self.background.pop(key, None) if key else None
        for alias in (summ or {}).get("aliases", ()):
            self.task_ids.pop(alias, None)
        return summ

    def _tool_result(self, tr, ev):
        tid = tr.get("tool_use_id")
        summ = self.pending.pop(tid, None)
        if summ is None or self.hooklib.is_error(tr):
            return
        if summ.get("stop"):
            # A stop writes no completion notification (measured: TaskStop in 124 of 715
            # transcripts), so a stopped call would read as running for the rest of the
            # session. It is no longer running, but what it wrote is unknown, as for a
            # killed call: a stopped landing records nothing, and a later commit is needed.
            if self._finish(None, summ["stop"]) is not None:
                self._unknown()
            return
        tur = ev.get("toolUseResult")
        launched = summ["bg"] or bool(self.hooklib.background_task_id(ev)) or (
            isinstance(tur, dict) and (tur.get("isAsync") is True
                                       or tur.get("status") == "async_launched"))
        if launched:
            summ["aliases"] = _launch_ids(tur)
            for alias in summ["aliases"]:
                self.task_ids[alias] = tid
            self.background[tid] = summ
        elif summ.get("record"):
            self._record()
        elif summ.get("edit") or (summ.get("shell") and shell_edited(ev)):
            self._unknown()

    def _unknown(self):
        """The working tree changed (an edit) or may have (work ended part way): a
        boundary needs a commit after this."""
        self.seq += 1
        self.edit_seq = self.seq

    def _record(self):
        self.seq += 1
        self.record_seq = self.seq
        self.turn_record[-1] = self.seq

    def result(self):
        tokens = self.last_usage
        # Against the model's window until main() measures it against the auto-compact window.
        pct = fill_pct(tokens, MODEL_WINDOW)
        # The turn that just ended: the current one, or the one before it when the
        # transcript already ends with the prompt being submitted (nothing after it).
        i = len(self.turn_active) - 1
        if not self.turn_active[i] and i > 0:
            i -= 1
        why = []
        if not self.turn_record[i]:
            why.append("no commit finished in the last turn")
        elif self.edit_seq > self.record_seq:
            why.append("files edited after the last commit")
        if self.background:
            why.append("%d background call(s) still running" % len(self.background))
        if self.plan_seq > self.wrapup_seq:
            why.append("the task list is still open")
        # The request that just ended, for the delegate level, chosen the same way from its
        # own list; its replies' prompt tokens in order.
        j = len(self.req_active) - 1
        if not self.req_active[j] and j > 0:
            j -= 1
        calls = list(self.req_calls[j].values())
        start = calls[0] if calls else 0
        handed = self.req_handed[j]
        return {"pct": pct, "tokens": tokens, "boundary": not why,
                "why": "; ".join(why) or "recorded boundary",
                "compactions": self.compactions, "model": self.model,
                "version": self.version,
                "turn_tools": self.req_tools[j],
                "turn_handed": handed,
                # What the request did itself: not the hand-out calls, not the task list.
                "turn_in_place": self.req_tools[j] - handed - self.req_task_list[j],
                "turn_delegated": handed > 0,
                "turn_start_tokens": start,
                "turn_reread": sum(calls),
                # A lean helper re-reads the job's own growth on a LEAN_START_TOKENS start
                # instead of the main context (a compaction inside the turn adds no less).
                "turn_lean_estimate": sum(max(0, c - start) + LEAN_START_TOKENS for c in calls),
                "first_prompt": not self.any_assistant,
                # The prompt the transcript ends with, nothing replied after it (the one
                # being submitted, when the app has already written it): its turnOrigin and
                # text blocks; else None.
                "tail_prompt": (self.last_prompt if len(self.turn_active) > 1
                                and not self.turn_active[-1] else None)}


def codex_launch(cmd, hooklib, tool):
    """Whether a shell call runs codex-ask.py as a Python script in helper or implement
    mode. Read each simple command's own arguments so quoted examples, heredocs and
    options on a different command cannot count. An unreadable command gives no hand-out."""
    if not isinstance(cmd, str) or "codex-ask.py" not in cmd.lower():
        return False
    try:
        for command in hooklib.split_commands(cmd, tool=tool):
            start = hooklib.effective_start(command)
            if start is None:
                continue
            python = _basename(command.words[start].value)
            if not PYTHON_RE.fullmatch(python):
                continue
            args = iter(w.value for w in command.words[start + 1:])
            script = next(args, "")
            if python in ("py", "py.exe") and re.fullmatch(r"-[23](?:\.\d+)?", script):
                script = next(args, "")
            # Skip interpreter switches that still run the script (-m and -c do not).
            while re.fullmatch(r"-(?:[bBdEiIOPqRsSuvx]+|[WX].*)", script):
                if script in PYTHON_ARG_OPTS:
                    next(args, None)
                script = next(args, "")
            if script == "--":
                script = next(args, "")
            elif script.startswith("-"):
                continue
            if _basename(script) == "codex-ask.py" and _codex_work_kind(list(args)):
                return True
    except Exception:
        return False
    return False


def _codex_work_kind(args):
    """A non-launch mode wins over --kind. For repeated --kind, argparse uses the last."""
    kind = None
    for arg, following in zip(args, args[1:] + [None]):
        option, equals, value = arg.partition("=")
        if option in CODEX_NON_LAUNCH or option == "--":
            return False
        if option == "--kind":
            kind = value if equals else following
    return kind in ("helper", "implement")


def is_record_command(cmd, hooklib, tool=None):
    """A shell command that commits: `git commit` in its EXECUTABLE text (hooklib's
    reading, shared with the git guard: a heredoc body or a quoted string naming a
    commit is data), or a committing script that one of its simple commands RUNS (a
    Python interpreter's script operand, or the command word itself), not a dry run.
    A script only named as an argument (`git diff -- land-build.py`,
    `python -m py_compile land-build.py`) commits nothing."""
    text = hooklib.executable_text(cmd)
    if NOT_A_RECORD_RE.search(text):
        return False
    if hooklib.GIT_COMMIT_RE.search(text):
        return True
    if not RECORD_SCRIPT_RE.search(text):
        return False
    return any(_runs_record_script(c, hooklib) for c in hooklib.split_commands(cmd, tool=tool))


def _runs_record_script(command, hooklib):
    k = hooklib.effective_start(command)
    if k is None:
        return False
    words = [w.value for w in command.words[k:]]
    if not words:
        return False
    name = _basename(words[0])
    if name in RECORD_SCRIPTS:
        return True
    if not PYTHON_RE.match(name):
        return False
    # The script is the first operand after the options (`-m mod` and `-c code` put a
    # module or code there, never a committing script).
    i = 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in PYTHON_ARG_OPTS else 1
    return i < len(words) and _basename(words[i]) in RECORD_SCRIPTS


def _basename(word):
    return re.split(r"[\\/]", word)[-1].lower()


def shell_edited(ev):
    """True when the harness's bashEditDiff on this shell result reports a changed file
    outside the durable-on-write places. A remainder it does not list (moreFiles with no
    full changedFiles list) counts as edited: unknown is not a boundary."""
    tur = ev.get("toolUseResult")
    diff = tur.get("bashEditDiff") if isinstance(tur, dict) else None
    if not isinstance(diff, dict):
        return False
    changed = diff.get("changedFiles")
    paths = []
    if isinstance(changed, list):
        paths += [p if isinstance(p, str) else (p.get("filePath") if isinstance(p, dict)
                                                else None) for p in changed]
    files = diff.get("files")
    if isinstance(files, list):
        paths += [f.get("filePath") for f in files if isinstance(f, dict)]
    if any(isinstance(p, str) and p and not durable_on_write(p) for p in paths):
        return True
    more = diff.get("moreFiles")
    return (not isinstance(changed, list) and _num(more) and more > 0)


def _launch_ids(tur):
    """The ids a background launch's notification may name instead of its tool-use id:
    an agent's agentId, a shell call's backgroundTaskId (both on the launch result)."""
    if not isinstance(tur, dict):
        return []
    ids = (tur.get("agentId"), tur.get("taskId"), tur.get("backgroundTaskId"))
    return sorted(set(i for i in ids if isinstance(i, str) and i))


def _notifications(ev):
    """[(tool_use_id or None, task_id or None, status)] for every task-notification this
    event DELIVERS, through the carriers hooklib.task_notifications reads (a
    queue-operation, a queued-command attachment, a user message whose text STARTS with
    the notification). Unlike that helper it keeps a block with only a <task-id>: some
    agent notifications carry no <tool-use-id> (measured: 9 agents in 715 transcripts
    were never resolved by tool-use id). The same text inside a tool result is data."""
    typ = ev.get("type")
    text = None
    if typ == "queue-operation":
        text = ev.get("content")
    elif typ == "attachment":
        att = ev.get("attachment")
        if isinstance(att, dict) and att.get("type") == "queued_command":
            text = att.get("prompt")
    elif typ == "user":
        msg = ev.get("message")
        text = msg.get("content") if isinstance(msg, dict) else None
    if not isinstance(text, str) or not text.lstrip().startswith(NOTE_OPEN):
        return []
    out = []
    for block in NOTE_BLOCK_RE.findall(text):
        status = NOTE_STATUS_RE.search(block)
        tool_id = NOTE_TOOL_ID_RE.search(block)
        task_id = NOTE_TASK_ID_RE.search(block)
        if status and (tool_id or task_id):
            out.append((tool_id.group(1) if tool_id else None,
                        task_id.group(1) if task_id else None, status.group(1).lower()))
    return out


def durable_on_write(path):
    return bool(DURABLE_ON_WRITE_RE.search(path.replace("\\", "/")))


def _queued_human(att):
    """A message the user sent while the session was busy: a queued_command attachment
    whose origin kind is "human" (a queued task-notification's is "task-notification")."""
    if not isinstance(att, dict) or att.get("type") != "queued_command":
        return False
    origin = att.get("origin")
    return isinstance(origin, dict) and origin.get("kind") == "human"


def _is_real_prompt(ev, msg):
    if ev.get("isMeta") or ev.get("isCompactSummary"):
        return False
    content = msg.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = "\n".join(b.get("text", "") for b in content
                         if isinstance(b, dict) and b.get("type") == "text")
    else:
        return False
    text = text.lstrip()
    return bool(text) and not text.startswith(NOT_A_PROMPT)


def _text_blocks(msg):
    """A prompt record's text: [its content] when that is a string, else its text blocks."""
    content = msg.get("content")
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text"
                and isinstance(b.get("text"), str)]
    return []


# --------------------------------------------------------------------------- #
# Fill: tokens over the auto-compact window the session runs under
# --------------------------------------------------------------------------- #

def fill_pct(tokens, window):
    """tokens as a whole percent of window (0 to 100), or None when either is unknown."""
    if not _num(tokens) or tokens <= 0 or not _num(window) or window <= 0:
        return None
    return _clamp(tokens / window * 100)


def _tokens_from_payload(cw):
    """The context's tokens from a payload's context_window, or None. The Desktop app sends no
    context_window (measured 2026-12-05); a surface that does is read in tokens, so the fill is
    measured against the auto-compact window like the transcript's. A used_percentage with no
    window size to turn it into tokens is not used."""
    if not isinstance(cw, dict):
        return None
    total_in = cw.get("total_input_tokens")
    if _num(total_in) and total_in > 0:
        return total_in
    used, size = cw.get("used_percentage"), cw.get("context_window_size")
    if _num(used) and _num(size) and size > 0:
        return used * size / 100.0
    return None


def effective_window(data, model, env=None, version=None):
    """The auto-compact window this session runs under, in tokens: the setting
    (auto_compact_window, read for the project project_dir() names), else the default
    (default_window(), for the Claude Code `version` the transcript names), capped at the
    model's window (the payload's context_window_size, else MODEL_WINDOW). Never raises: any
    error means MODEL_WINDOW, the largest, so a fault makes the line quieter, never louder."""
    try:
        cw = data.get("context_window") if isinstance(data, dict) else None
        size = cw.get("context_window_size") if isinstance(cw, dict) else None
        model_window = int(size) if _num(size) and size > 0 else MODEL_WINDOW
        found = auto_compact_window(project_dir(data, env), model, env)
        if found is None or found == AUTO:
            found = default_window(version, model_window)
        return min(found, model_window)
    except Exception:
        return MODEL_WINDOW


def default_window(version, model_window=MODEL_WINDOW):
    """The window when nothing sets one: AUTO_WINDOW from Claude Code AUTO_SINCE on, and for a
    transcript that names no version (it is taken to run a current Claude Code); the model's
    window for an older version."""
    found = VERSION_RE.match(version) if isinstance(version, str) else None
    if found and tuple(int(g) for g in found.groups()) < AUTO_SINCE:
        return model_window
    return AUTO_WINDOW


def project_dir(data, env=None):
    """The folder whose .claude settings are the project's: CLAUDE_PROJECT_DIR when Claude
    Code exports it to the hook (a Desktop worktree session's main checkout), else the
    payload's cwd; None when neither is a folder name."""
    env = os.environ if env is None else env
    project = env.get(PROJECT_ENV)
    if isinstance(project, str) and project.strip():
        return project
    cwd = data.get("cwd") if isinstance(data, dict) else None
    return cwd if isinstance(cwd, str) and cwd else None


def auto_compact_window(project, model, env=None):
    """The auto-compact window the settings set for this model: tokens, AUTO (a file asks for
    the default) or None (nothing sets one). WINDOW_ENV first (it overrides every settings
    file; under ENV_MIN_WINDOW it is read as ENV_MIN_WINDOW); then the settings files, highest
    scope first (settings_files()), and the first file that sets one decides: in it the
    model's own modelSettings entry (where /autocompact saves it), then the top-level key."""
    env = os.environ if env is None else env
    value = parse_size(env.get(WINDOW_ENV))
    if value:
        return max(value, ENV_MIN_WINDOW)
    for path in settings_files(project, env):
        value = window_in(_read_settings(path), model)
        if value:
            return value
    return None


def settings_files(project, env=None):
    """The settings files that can set the window, highest scope first: the project's local
    and shared files (project_dir()), then the user's (CLAUDE_CONFIG_DIR, else ~/.claude).
    Managed settings and the --autocompact flag are not read (module docstring)."""
    env = os.environ if env is None else env
    out = []
    if isinstance(project, str) and project:
        out += [os.path.join(project, ".claude", "settings.local.json"),
                os.path.join(project, ".claude", "settings.json")]
    config = env.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    out.append(os.path.join(config, "settings.json"))
    return out


def window_in(settings, model):
    """The window one settings file sets for model: its modelSettings entry for the model id
    (as written, then without a [1m]-style suffix), else its top-level key; tokens, AUTO or
    None."""
    if not isinstance(settings, dict):
        return None
    per_model = settings.get("modelSettings")
    if isinstance(model, str) and model and isinstance(per_model, dict):
        for key in (model, MODEL_SUFFIX_RE.sub("", model)):
            entry = per_model.get(key)
            if isinstance(entry, dict):
                value = setting_value(entry.get(WINDOW_KEY))
                if value:
                    return value
    return setting_value(settings.get(WINDOW_KEY))


def setting_value(value):
    """A settings file's window value: AUTO for "auto" (any case), else parse_size()."""
    if isinstance(value, str) and value.strip().lower() == AUTO:
        return AUTO
    return parse_size(value)


def parse_size(value):
    """A window in tokens from a setting: a number, or a string of digits with an optional k
    or M (500000, "500000", "500k", "0.5M"); None for anything else, zero or less."""
    if _num(value):
        return int(value) if value > 0 else None
    if isinstance(value, str):
        m = SIZE_RE.match(value)
        if m:
            n = float(m.group(1)) * {"": 1, "k": 1000, "m": 1000000}[m.group(2).lower()]
            return int(n) if n > 0 else None
    return None


def _read_settings(path):
    """One settings file's object, or None (absent, unreadable, not JSON, not an object)."""
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            obj = json.load(fh)
    except (OSError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _clamp(value):
    return max(0, min(100, int(round(value))))


def emit(obj):
    try:
        sys.stdout.buffer.write(json.dumps(obj).encode("utf-8"))
        sys.stdout.buffer.flush()
    except (AttributeError, OSError):
        pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        try:
            sys.stdout.buffer.write(b"{}")
        except Exception:
            pass
