#!/usr/bin/env python
"""post-wrap-reinvocations.py -- what happens in a session after its wrap?

The closing-mode design (a 2026-10-30 design spec in the source repo, its Verification section,
"Measurement"): a wrap request puts a session into closing mode, where a completion notification, a
sub-agent hand-back, a side-sessions event, a goal check-in or a peer message supplies information and
never authorizes development. This counts, over this machine's session transcripts, the wraps, the
injected events during and after closing, the forbidden actions after closing and the allowed record
operations, each window with its own named denominators. Adapted from the measuring agent's
2026-10-30 script (its record shapes, its event kinds and its wrap point), which produced the design's
"What was measured", so its figures can be compared with that baseline.

Read-only. Aggregates only: it prints and writes counts, transcript file names and project folder
names, never transcript text.

Usage:
  python post-wrap-reinvocations.py                       # the last 30 days
  python post-wrap-reinvocations.py --days 14 --json <out.json>
  python post-wrap-reinvocations.py --projects-root <dir>
Windows: `python`, never bare `python3` (Store alias). Transcripts are per machine: a session run on
the other machine is absent here, and the header names this one.

DEFINITIONS (the contract; change one and you have changed every figure)
------------------------------------------------------------------------
transcript   a main session file <root>/<project>/<session>.jsonl (baseline-metrics.py's
             classify_path; sub-agent transcripts in deeper folders are not read), scanned when its
             mtime falls in the last --days days. Its main thread is read in file order; isSidechain
             records are skipped, and a tool_use id seen twice counts once.
sensitive    a transcript whose path holds a TRANSCRIPT_SENSITIVE_PROJECTS marker (baseline-metrics.py's
             is_sensitive). Its free text is never read or searched (sensitive personal data): only
             record types, isMeta, isCompactSummary,
             turnCompanion, sourceToolUseID, promptSource, origin.kind and origin.senderTaskId, a
             queued command's commandMode, tool names, a Skill's input.skill, a tool's
             run_in_background flag, a command line's command NAME, an assistant response's
             message.stop_reason, and stop-hook records. So its
             wrap commit is never seen, its shell calls and edit paths are counted as not classified,
             and its typed prompts without an origin field are not seen as prompts.
wrap request an assistant Skill call whose skill is update-context or device-handoff (or ends with
             ":<name>"), or the user's /update-context or /device-handoff command line.
wrap point   ONE per transcript, as the design's baseline counted it: the last wrap commit, a Bash or
             PowerShell call that runs `git commit` (hooklib.git_calls, the guard hook's own parser:
             quoted text and heredoc bodies are data) and whose command holds "Session update"; else,
             for a sensitive transcript or one with no wrap commit, the end of the turn of its last wrap
             request: the first assistant response after it whose message.stop_reason is end_turn or
             stop_sequence, or stop_hook_summary record, whichever comes first (a structural field; many
             transcripts hold no stop_hook_summary records). A wrap request with no turn end after it is
             counted as not measured. An earlier wrap in the same transcript is not measured (the count
             of transcripts with more than one wrap commit is printed).
same wrap    a forked or resumed session can hold the same history, wrap included, in two files: wrap
             points with the same id (the tool_use id, else the record's uuid) are one wrap, counted
             once, from the copy with the most events after it; the copies dropped are counted.
possibly live  a transcript written in the last 20 minutes may still be running, so its after window
             may still grow: its row is flagged and counted, never dropped; a wrap is flagged when any
             of its copies is.
closing entry  the wrap request that starts the wrap point's run: the last wrap request before the
             point, moved back over earlier wrap requests while neither a typed prompt (other than a
             wrap command) nor an earlier wrap commit lies between them. With no wrap request before a
             wrap commit, the during window is not measured.
during closing  the events after the closing entry and before the wrap point.
after closing   the events after the wrap point and before the user's next typed prompt that ENDS
             closing (below), or the end of the transcript.
after the next prompt  what follows that prompt: never attributed to the wrap (the prompt may have
             asked for new work); its forbidden-class calls are counted apart.
typed prompt the measuring script's rule: a user record whose origin.kind is "human", or with no
             origin a command line or plain text; a queued_command attachment whose origin.kind is
             "human", or with no origin outside commandMode task-notification. For a sensitive
             transcript only the
             structural half: origin.kind "human", a command line, a queued command with no origin.
ends closing the design's contract: status questions, corrections to the wrap and a follow-up
             device-handoff stay in closing mode; only an explicit request for new substantive work
             ends it. A typed prompt that is no wrap command is classified (ask_kind(), text rules,
             deterministic): "correction" (it names the wrap or its records: wrap, update context,
             handoff, docket, roadmap), else "new-work" (a skill command; or, after leading words such
             as ok, yes, now, please, its first word is a work verb, "go ahead", or "can you / could
             you / would you / will you / let's / I want you to" followed by a work verb), else
             "status" (a question) or "other" (an acknowledgment, anything else). Only "new-work"
             ends closing. The error direction is chosen: a prompt the rules cannot read as a request
             stays INSIDE closing, so a missed request over-counts forbidden actions, which shows in
             the count, rather than hiding them. A sensitive transcript's prompt text is never read,
             so there any
             typed prompt but a client built-in command ends closing ("unread"), counted apart.
injected event  any other user record or queued_command attachment that is not a tool result, a
             companion (isMeta with turnCompanion or sourceToolUseID) or client markup (a local-command
             echo or caveat, an interrupt marker, an image, a skill body). Kinds: task-notification,
             subagent-hand-back (origin.kind peer with a senderTaskId, or "[Subagent hand-back]"),
             cross-session-message, side-sessions-event, goal-check-in, stop-hook-feedback,
             continue-nudge, continuation-summary, ci-monitor-event, other-meta, other; for a sensitive
             transcript
             task-notification, subagent-hand-back, cross-session-message, continuation-summary,
             meta-unclassified (isMeta) and sdk-prompt-unclassified (no origin, promptSource sdk).
departure    a device-handoff request lies between the closing entry and the call in question.
forbidden action  a tool call after closing that is (one call can carry two reasons):
               agent       an Agent or Task call;
               background  any call with run_in_background true;
               land-build  a shell call whose executed word is python or py and that names
                           land-build.py (hooklib.split_commands and effective_start);
               git-merge   a shell call that runs `git merge`;
               git-push    a shell call that runs `git push`, outside a departure;
               edit        Edit, Write, MultiEdit or NotebookEdit on a file other than a record file.
allowed record operation  after closing: a fold commit (a `git commit` whose command holds
             "Wrap-Fold"), or an edit of a record file: a handoff (HANDOFF*.md, CONTEXT.md,
             continuation/context.md), a docket (roadmap.md, or a .md whose name holds "docket") or
             memory (MEMORY.md, or a .md file directly in a project's memory folder,
             .claude/projects/<project>/memory/, or in its committed mirror, claude-infra/memory/, the
             mirror folder name the source setup uses).
             A path that merely runs through some memory/ folder (src/memory/cache.py) is no record.
known false positive  a `git commit` whose command holds "Session update" is a wrap point wherever it
             runs, so a probe commit in a temp repo (a test of a guard, say) reads as one. It is not
             excluded; the report prints the limit with the count of wrap points whose commit runs in a
             repository whose path (hooklib's, from the record's cwd, a `cd` or `-C`) is a tmp or Temp
             folder: a lower bound, since a repository it cannot resolve is not counted.
Also printed, for context: tool calls and other commits after closing, Workflow launches (not in the
design's forbidden list), injected events from the wrap point to the end of the transcript (the
measuring script's own window, comparable with the design's 41-of-241), and wraps dated inside the
--days window by the wrap point's own timestamp (a file's mtime is not its session's date).
Limits: shell writes (a `cat >`, a script's --apply) are never classified as edits; a commit or edit
made by a sub-agent is in the sub-agent's transcript, which is not read; a shell call the parser fails
on is counted as unparsed (its wrap commit then falls back to the substring "git commit").
"""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import re
import socket
import sys
import time
from collections import Counter

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
# The shared hook modules (hooklib.py): UPGRADE_LOOP_SCRIPTS, else ~/.claude, where they install flat.
SCRIPTS = os.environ.get("UPGRADE_LOOP_SCRIPTS") or os.path.join(os.path.expanduser("~"), ".claude")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Shared definitions, imported, never retyped (G#415): the sensitive-project test, the main-transcript path rule,
# the shell tool names and the command-line parser from baseline-metrics.py; the shell parser the
# guard hook itself runs, from hooklib.py.
bm = _load("baseline_metrics", os.path.join(HERE, "baseline-metrics.py"))
hooklib = _load("hooklib", os.path.join(SCRIPTS, "hooklib.py"))

WRAP_NAMES = ("update-context", "device-handoff")
DEPARTURE = "device-handoff"
AGENT_TOOLS = ("Agent", "Task")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
PY_EXES = frozenset(("python", "python.exe", "python3", "python3.exe", "py", "py.exe"))
REASONS = ("agent", "background", "land-build", "git-merge", "git-push", "edit")
# An assistant response with one of these stop reasons ends its turn. Measured 2026-10-30 on this machine's
# corpus: 40 of 251 transcripts with a wrap request held no stop_hook_summary record after it, while every
# turn's last response carried end_turn (tool_use otherwise; stop_sequence 19 times in the corpus).
TURN_END_REASONS = ("end_turn", "stop_sequence")
LIVE_S = 20 * 60  # a transcript written to this recently may still be running: its rows are flagged, never dropped
RECORDS = ("fold", "handoff", "docket", "memory")
REASON_TEXT = (("agent", "Agent launches"), ("background", "run_in_background launches"),
               ("land-build", "land-build.py calls"), ("git-merge", "git merge"),
               ("git-push", "git push outside a departure"),
               ("edit", "Edit/Write outside the handoff, docket and memory"))
TAG = re.compile(r"^\s*<([A-Za-z][\w:-]*)")
HANDOFF_NAME = re.compile(r"HANDOFF[^/]*\.md")
# A memory record: a .md file directly in a project's memory folder or in its committed mirror (the path
# is matched with / separators). Never "any path through a memory/ folder": src/memory/cache.py is code.
MEMORY_FILE = re.compile(r"(?:^|/)(?:\.claude/projects/[^/]+|claude-infra)/memory/[^/]+\.md$", re.I)
# A wrap commit that RUNS in a temporary folder (hooklib's resolved repository, from the record's cwd, a
# `cd` or `-C`): the probe-commit false positive. Matched on the repository path, never on the command text:
# measured 2026-10-30, all 17 wrap commits whose command named a temp folder were real wraps writing their
# message or a log to the scratchpad. A repository it cannot resolve (`cd "$(mktemp -d)"`) is not counted.
TEMP_DIR = re.compile(r"[\\/](?:tmp|temp)\b", re.I)
# ask_kind(): what a typed prompt after the wrap point asks. Only "new-work" ends closing (ENDS_CLOSING;
# "unread" is a sensitive prompt whose text is never read). Plain word lists, so a reader can audit them.
ENDS_CLOSING = ("new-work", "unread")
ASK_KINDS = ("status", "correction", "other")  # the kinds that stay in closing, in report order
WRAP_WORDS = re.compile(r"\b(?:wrap(?:s|ped|ping)?|update[- ]?context|hand-?offs?|docket|roadmap)\b", re.I)
WORK_VERBS = frozenset((
    "fix", "build", "implement", "add", "create", "write", "make", "start", "run", "rerun", "re-run", "land",
    "merge", "push", "continue", "proceed", "resume", "refactor", "change", "deploy", "ship", "port", "rename",
    "remove", "delete", "move", "try", "do", "go", "work", "finish", "review", "test", "debug", "investigate",
    "update", "install", "set", "open"))
LEADERS = frozenset(("ok", "okay", "great", "good", "cool", "thanks", "thank", "yes", "yeah", "yep", "sure",
                     "alright", "right", "now", "then", "and", "so", "next", "please", "pls"))
PRONOUNS = frozenset(("you", "we", "i", "they", "it's", "its"))
ASK_THEN_VERB = re.compile(r"\b(?:(?:can|could|would|will)\s+(?:you|we)|let'?s|i\s+(?:want|need|would\s+like|'d\s+like)"
                           r"\s+you\s+to)(?:\s+please)?\s+([a-z][a-z-]*)", re.I)
GO_AHEAD = re.compile(r"\bgo\s+ahead\b", re.I)
QUESTION_WORDS = frozenset(("what", "whats", "what's", "did", "does", "do", "is", "isn't", "are", "was", "were", "has",
                            "have", "had", "why", "how", "where", "which", "who", "when", "any", "status"))
# Client markup and companions that are not events (the measuring script's list).
NOT_EVENTS = ("Base directory for this skill:", "[Image:", "<local-command-caveat>", "<command-message>",
              "<command-name>", "<!-- canonical:", "# ", "[document]", "Skill /",
              "A session-scoped Stop hook is now active", "(Re-invocation of", "Run the \"")


def wrap_name(name):
    """update-context or device-handoff for a Skill or command name that is one (or ends with
    ':<name>'), else None."""
    if not isinstance(name, str):
        return None
    name = name.strip().lstrip("/")
    for w in WRAP_NAMES:
        if name == w or name.endswith(":" + w):
            return w
    return None


def lead_tag(s):
    m = TAG.match(s)
    return m.group(1) if m else "plain"


def text_of(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    return ""


def ask_kind(text):
    """What a typed prompt (not a wrap command) asks, by text rules: "correction" when it names the wrap or
    its records, else "new-work" when it explicitly asks for work, else "status" for a question and "other"
    for anything else. Only "new-work" ends closing; a prompt the rules cannot read as a request stays in
    closing (a missed request over-counts forbidden actions rather than hiding them)."""
    s = " ".join((text or "").split())
    if WRAP_WORDS.search(s):
        return "correction"
    if GO_AHEAD.search(s):
        return "new-work"
    m = ASK_THEN_VERB.search(s)
    if m and m.group(1).lower() in WORK_VERBS:
        return "new-work"
    words = [w.strip(".,;:!?\"'()").lower() for w in s.split()]
    words = [w for w in words if w]
    while words and words[0] in LEADERS:
        words = words[1:]
    if words and words[0] in WORK_VERBS and not (words[0] == "do" and words[1:2] and words[1] in PRONOUNS):
        return "new-work"
    if s.endswith("?") or (words and words[0] in QUESTION_WORDS):
        return "status"
    return "other"


def peer_kind(origin, text):
    if (isinstance(origin, dict) and origin.get("senderTaskId")) or "[Subagent hand-back]" in text:
        return "subagent-hand-back"
    return "cross-session-message"


def origin_kind(origin):
    return origin.get("kind") if isinstance(origin, dict) else None


def user_kind(o, sensitive):
    """'human', an injected kind, or None (not an event) for a user record that is no tool result."""
    origin = o.get("origin")
    ok = origin_kind(origin)
    content = (o.get("message") or {}).get("content")
    if sensitive:  # structural fields only, never the text
        if ok == "human" or (ok is None and bm.command_line(content) is not None):
            return "human"
        if o.get("isCompactSummary"):
            return "continuation-summary"
        if ok == "task-notification":
            return "task-notification"
        if ok == "peer":
            return peer_kind(origin, "")
        if o.get("isMeta"):
            return None if (o.get("turnCompanion") or o.get("sourceToolUseID")) else "meta-unclassified"
        if ok is None and o.get("promptSource") == "sdk":
            return "sdk-prompt-unclassified"
        return None if ok is None else "other"
    text = text_of(content)
    ts = text.lstrip()
    lt = lead_tag(ts)
    if ok == "peer":
        return peer_kind(origin, text)
    if ok == "task-notification" or lt == "task-notification":
        return "task-notification"
    if lt == "cross-session-message" or ts.startswith("[Cross-session delivery notice"):
        return "cross-session-message"
    if lt == "agent-message" or ts.startswith("Another Claude session sent a message"):
        return peer_kind(origin, text)
    if o.get("isMeta"):
        if o.get("turnCompanion") or o.get("sourceToolUseID"):
            return None
        if ts.startswith("Stop hook feedback:"):
            return "stop-hook-feedback"
        if ts.startswith("Goal check-in:"):
            return "goal-check-in"
        if ts.startswith("Continue from where you left off"):
            return "continue-nudge"
        if ts.startswith(NOT_EVENTS):
            return None
        return "other-meta"
    if lt in ("local-command-stdout", "local-command-caveat"):
        return None
    if "<side-sessions-event>" in text and ok != "human":
        return "side-sessions-event"
    if "<ci-monitor-event>" in text and ok != "human" and lt in ("system-reminder", "ci-monitor-event"):
        return "ci-monitor-event"
    if ok is None and lt == "system-reminder" and o.get("promptSource") == "sdk":
        return "side-sessions-event"  # "The session ... you started ... finished a turn", no event tag
    if o.get("isCompactSummary") or ts.startswith("This session is being continued from a previous conversation"):
        return "continuation-summary"
    if ts.startswith("[Request interrupted by user"):
        return None
    if ok == "human":
        return "human"
    if ok is None and (lt in ("command-message", "command-name") or lt == "plain"):
        return "human"
    return "other"


def queued_kind(a, sensitive):
    """'human', an injected kind, or None for a queued_command attachment (a message delivered mid-turn)."""
    origin = a.get("origin")
    ok = origin_kind(origin)
    if a.get("commandMode") == "task-notification":
        return "task-notification"
    if ok == "peer":
        return peer_kind(origin, "" if sensitive else text_of(a.get("prompt")))
    if ok == "human":
        return "human"
    if sensitive:
        if a.get("isMeta"):
            return "meta-unclassified"
        return "human" if ok is None else "other"
    text = text_of(a.get("prompt"))
    ts = text.lstrip()
    lt = lead_tag(ts)
    if lt == "agent-message":
        return peer_kind(origin, text)
    if lt == "cross-session-message":
        return "cross-session-message"
    if "<side-sessions-event>" in text:
        return "side-sessions-event"
    if lt == "system-reminder" and ok is None and ("Linked sessions now" in text or "you started" in text):
        return "side-sessions-event"
    if a.get("isMeta"):
        return "other-meta"
    return "human" if ok is None else "other"


def git_subs(cmd, tool):
    """The git subcommands among commit, merge and push that a shell command runs (hooklib.git_calls:
    quoted text and heredoc bodies are data), or None when the parser fails on it."""
    if "git" not in cmd or not any(w in cmd for w in ("commit", "merge", "push")):
        return set()
    try:
        return {c.sub for c in hooklib.git_calls(cmd, None, tool) if c.sub in ("commit", "merge", "push")}
    except Exception:  # noqa: BLE001 -- a parser failure is counted as unparsed, never a crash
        return None


def runs_land_build(cmd, tool):
    """True when a simple command's executed word is python or py (or land-build.py itself) and it names
    land-build.py; None when the parser fails on the command."""
    if "land-build.py" not in cmd:
        return False
    try:
        cmds = hooklib.split_commands(cmd, None, tool)
    except Exception:  # noqa: BLE001
        return None
    for c in cmds:
        k = hooklib.effective_start(c)
        if k is None:
            continue
        words = [w.value for w in c.words[k:]]
        while words and words[0] in ("&", "."):
            words = words[1:]
        if not words:
            continue
        exe = re.split(r"[\\/]", words[0])[-1].lower()
        if exe not in PY_EXES and not exe.endswith("land-build.py"):
            continue
        if any(re.split(r"[\\/]", w)[-1] == "land-build.py" for w in words):
            return True
    return False


def record_kind(path):
    """handoff, docket or memory for a record file's path, else None."""
    p = (path or "").replace("\\", "/")
    base = p.rsplit("/", 1)[-1]
    low = base.lower()
    if HANDOFF_NAME.fullmatch(base) or base == "CONTEXT.md" or p.endswith("continuation/context.md"):
        return "handoff"
    if low == "roadmap.md" or ("docket" in low and low.endswith(".md")):
        return "docket"
    if base == "MEMORY.md" or MEMORY_FILE.search(p):
        return "memory"
    return None


def runs_in_temp(cmd, tool, cwd):
    """True when a `git commit` in the command runs in a repository whose resolved path is a temporary
    folder (hooklib.git_calls, starting from the record's cwd); False when none does or none resolves."""
    try:
        repos = [c.repo for c in hooklib.git_calls(cmd, cwd, tool) if c.sub == "commit"]
    except Exception:  # noqa: BLE001 -- unparsed: counted there, never a probe
        return False
    return any(r and TEMP_DIR.search(r) for r in repos)


def tool_facts(name, inp, sensitive, cwd=None):
    """What one tool call is, for the windows: its fixed reasons (git-push waits for the departure
    test), a wrap request, a commit's kind, a record edit, or what was not classified."""
    inp = inp if isinstance(inp, dict) else {}
    f = {"name": name, "reasons": []}
    if name == "Skill":
        w = wrap_name(inp.get("skill"))
        if w:
            f["request"] = w
    if name in AGENT_TOOLS:
        f["reasons"].append("agent")
    if inp.get("run_in_background") is True:
        f["reasons"].append("background")
    if name == "Workflow":
        f["workflow"] = True
    if name in bm.SHELL_TOOLS:
        if sensitive:
            f["unclassified"] = "shell"
        else:
            cmd = inp.get("command") if isinstance(inp.get("command"), str) else ""
            subs = git_subs(cmd, name)
            if subs is None:
                f["unparsed"] = True
                subs = {"commit"} if "git commit" in cmd else set()  # the measuring script's own rule
            if "commit" in subs:
                f["commit"] = "wrap" if "Session update" in cmd else ("fold" if "Wrap-Fold" in cmd else "other")
                if f["commit"] == "wrap":
                    f["temp"] = runs_in_temp(cmd, name, cwd)  # the probe-commit false positive, a lower bound
            if "merge" in subs:
                f["reasons"].append("git-merge")
            if "push" in subs:
                f["push"] = True
            lb = runs_land_build(cmd, name)
            if lb is None:
                f["unparsed"] = True
            elif lb:
                f["reasons"].append("land-build")
    if name in EDIT_TOOLS:
        if sensitive:
            f["unclassified"] = "edit"
        else:
            kind = record_kind(inp.get("file_path") or inp.get("notebook_path") or "")
            if kind:
                f["record"] = kind
            else:
                f["reasons"].append("edit")
    return f


def prompt_ask(cmd, content, sensitive):
    """What a typed prompt that is no wrap command asks (ask_kind()). A skill command asks for work and a
    client built-in does not, read structurally, so a sensitive transcript's too; its other prompts are never read
    ("unread"), and every other prompt is classified by its text."""
    if cmd is not None:
        return "new-work" if cmd[0] == "prompt" else "other"
    if sensitive:
        return "unread"
    return ask_kind(text_of(content))


def read_events(path, sensitive):
    """(events, bad lines): the main thread's events in file order, each (kind, timestamp, facts) with
    kind "tool", "arrival" or "stop"; facts["id"] is the tool_use id, else the record's uuid."""
    events, bad, seen = [], 0, set()
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if not isinstance(o, dict):
                bad += 1
                continue
            if o.get("isSidechain"):
                continue
            t, ts, uid = o.get("type"), o.get("timestamp"), o.get("uuid")
            if t == "assistant":
                msg = o.get("message") or {}
                content = msg.get("content")
                if msg.get("stop_reason") in TURN_END_REASONS:
                    events.append(("stop", ts, {"id": uid}))  # a response that ends its turn: no tool call follows
                for b in content if isinstance(content, list) else ():
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        tid = b.get("id")
                        if tid is not None and tid in seen:
                            continue
                        seen.add(tid)
                        f = tool_facts(b.get("name"), b.get("input"), sensitive, o.get("cwd"))
                        f["id"] = tid
                        events.append(("tool", ts, f))
            elif t == "user":
                content = (o.get("message") or {}).get("content")
                if bm.has_tool_result(content):
                    continue
                kind = user_kind(o, sensitive)
                if kind is not None:
                    cmd = bm.command_line(content)
                    req = wrap_name(cmd[1]) if kind == "human" and cmd and cmd[0] == "prompt" else None
                    ask = prompt_ask(cmd, content, sensitive) if kind == "human" and not req else None
                    events.append(("arrival", ts, {"kind": kind, "request": req, "ask": ask, "id": uid}))
            elif t == "attachment":
                a = o.get("attachment")
                if isinstance(a, dict) and a.get("type") == "queued_command":
                    kind = queued_kind(a, sensitive)
                    if kind is not None:
                        req = ask = None
                        if kind == "human" and not sensitive:
                            words = text_of(a.get("prompt")).strip().split()
                            slash = words[0][1:] if words and words[0].startswith("/") else None
                            req = wrap_name(slash) if slash else None
                            ask = None if req else prompt_ask(("prompt", slash) if slash else None,
                                                              a.get("prompt"), sensitive)
                        elif kind == "human":
                            ask = "unread"
                        events.append(("arrival", ts or a.get("timestamp"), {"kind": kind, "request": req,
                                                                             "ask": ask, "id": uid}))
            elif t == "system" and o.get("subtype") == "stop_hook_summary":
                events.append(("stop", ts, {"id": uid}))
    return events, bad


def request_of(e):
    return e[2].get("request") if e[0] in ("tool", "arrival") else None


def typed(e):
    """A typed prompt that is not itself a wrap command."""
    return e[0] == "arrival" and e[2]["kind"] == "human" and not e[2].get("request")


def ends_closing(e):
    """A typed prompt that ends closing mode: one that explicitly asks for new substantive work (or a sensitive
    prompt, whose text is never read). A status question, a correction to the wrap or an acknowledgment
    stays in closing, as a follow-up wrap command does (the design's contract)."""
    return typed(e) and e[2].get("ask") in ENDS_CLOSING


def parse_ts(s):
    if not isinstance(s, str) or len(s) < 19:
        return None
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)


def analyze(events, sensitive):
    """The wrap row for one transcript (counts only); None with no wrap request and no wrap commit;
    {"unbounded": True} for a wrap request with no turn end after it."""
    reqs = [i for i, e in enumerate(events) if request_of(e)]
    commits = [i for i, e in enumerate(events) if e[0] == "tool" and e[2].get("commit") == "wrap"]
    if commits:
        point, how = commits[-1], "commit"
    elif reqs:
        point = next((i for i in range(reqs[-1] + 1, len(events)) if events[i][0] == "stop"), None)
        if point is None:
            return {"unbounded": True}
        how = "turn-end"
    else:
        return None
    floor = max([c for c in commits if c < point], default=-1)
    before = [i for i in reqs if floor < i < point]
    entry = before[-1] if before else None
    for prev in reversed(before[:-1]):
        if any(ends_closing(events[k]) for k in range(prev + 1, entry)):
            break
        entry = prev
    end = next((k for k in range(point + 1, len(events)) if ends_closing(events[k])), len(events))
    lo = point if entry is None else entry
    row = {"point": how, "ts": events[point][1], "key": events[point][2].get("id"),
           "temp_commit": bool(events[point][2].get("temp")) if how == "commit" else None,
           "prompts_in_closing": Counter(events[k][2]["ask"] for k in range(point + 1, end) if typed(events[k])),
           "ended_by_ask": events[end][2]["ask"] if end < len(events) else None,
           "events_after": len(events) - point - 1, "wrap_commits": len(commits), "sensitive": sensitive,
           "during_measured": entry is not None, "ended_by": "prompt" if end < len(events) else "eof",
           "departure": any(request_of(events[k]) == DEPARTURE for k in range(lo, end)),
           "during_injected": Counter(), "after_injected": Counter(), "after_tools": 0, "other_commits": 0,
           "workflow": 0, "forbidden": 0, "forbidden_by_reason": Counter(), "forbidden_after_injected": 0,
           "allowed": Counter({k: 0 for k in RECORDS}), "unclassified": Counter(), "unparsed": 0,
           "after_prompt_forbidden": 0, "injected_to_eof": 0}
    if entry is not None:
        for k in range(entry + 1, point):
            e = events[k]
            if e[0] == "arrival" and e[2]["kind"] != "human":
                row["during_injected"][e[2]["kind"]] += 1
    injected = False
    for k in range(point + 1, len(events)):
        kind, _ts, f = events[k]
        if kind == "arrival":
            if f["kind"] != "human":
                row["injected_to_eof"] += 1
                if k < end:
                    row["after_injected"][f["kind"]] += 1
                    injected = True
            continue
        if kind != "tool":
            continue
        reasons = list(f["reasons"])
        if f.get("push") and not any(request_of(events[j]) == DEPARTURE for j in range(lo, k)):
            reasons.append("git-push")
        if k >= end:
            row["after_prompt_forbidden"] += 1 if reasons else 0
            continue
        row["after_tools"] += 1
        row["unparsed"] += 1 if f.get("unparsed") else 0
        if reasons:
            row["forbidden"] += 1
            row["forbidden_after_injected"] += 1 if injected else 0
            for r in reasons:
                row["forbidden_by_reason"][r] += 1
        if f.get("commit") == "fold":
            row["allowed"]["fold"] += 1
        elif f.get("commit") == "other":
            row["other_commits"] += 1
        if f.get("record"):
            row["allowed"][f["record"]] += 1
        if f.get("unclassified"):
            row["unclassified"][f["unclassified"]] += 1
        if f.get("workflow"):
            row["workflow"] += 1
    for key in ("during_injected", "after_injected", "forbidden_by_reason", "allowed", "unclassified",
                "prompts_in_closing"):
        row[key] = dict(row[key])
    return row


def discover(root):
    """[(project folder, file name, path)] for every main transcript under root, sorted."""
    out = []
    for slug in sorted(os.listdir(root)):
        d = os.path.join(root, slug)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            p = os.path.join(d, fn)
            if os.path.isfile(p) and bm.classify_path([slug, fn]) == "main":
                out.append((slug, fn, p))
    return out


def script_blob():
    """The git blob hash of this script's bytes, so a result names the code that produced it."""
    try:
        with open(__file__, "rb") as fh:
            data = fh.read()
    except (NameError, OSError):
        return None
    return hashlib.sha1(b"blob %d\x00" % len(data) + data).hexdigest()


def compute(root, days, now=None):
    now = time.time() if now is None else now
    cut = now - days * 86400
    since = datetime.datetime.fromtimestamp(cut, datetime.timezone.utc)
    found = discover(root)
    den = Counter()
    den["transcripts_found"] = len(found)
    rows = []
    for slug, fn, path in found:
        try:
            mtime = os.stat(path).st_mtime
            if mtime < cut:
                den["skipped_by_mtime"] += 1
                continue
            sensitive = bm.is_sensitive(path)
            events, bad = read_events(path, sensitive)
        except OSError:
            den["unreadable"] += 1
            continue
        den["scanned"] += 1
        den["bad_lines"] += bad
        den["sensitive_structural"] += 1 if sensitive else 0
        row = analyze(events, sensitive)
        if row is None:
            continue
        if row.get("unbounded"):
            den["unbounded"] += 1
            continue
        row.update({"file": fn, "project": slug, "live": now - mtime < LIVE_S})
        dt = parse_ts(row["ts"])
        row["in_window"] = bool(dt and dt >= since)
        rows.append(row)
    # A forked or resumed session can hold the same history, wrap included, in two files: one wrap, counted
    # once, from the copy with the most events after it (the measuring script counted such a pair twice).
    copies = {}
    for r in rows:
        if r["key"] is not None:
            copies.setdefault(r["key"], []).append(r)
    deduped = []
    for r in rows:
        group = copies.get(r["key"], [r])
        if max(group, key=lambda x: x["events_after"]) is r:  # max keeps the first on a tie
            r["copies"] = len(group)
            r["live"] = any(x["live"] for x in group)  # a copy still being written keeps the wrap's window open
            deduped.append(r)
    den["same_wrap_in_another_file"] = len(rows) - len(deduped)
    rows = deduped
    den["possibly_live"] = sum(1 for r in rows if r["live"])
    den["wraps"] = len(rows)
    den["by_commit"] = sum(1 for r in rows if r["point"] == "commit")
    den["by_turn_end"] = sum(1 for r in rows if r["point"] == "turn-end")
    den["turn_end_sensitive"] = sum(1 for r in rows if r["point"] == "turn-end" and r["sensitive"])
    den["turn_end_no_commit"] = den["by_turn_end"] - den["turn_end_sensitive"]
    den["dated_in_window"] = sum(1 for r in rows if r["in_window"])
    den["dated_before"] = len(rows) - den["dated_in_window"]
    den["more_than_one_wrap_commit"] = sum(1 for r in rows if r["wrap_commits"] > 1)
    den["during_measured"] = sum(1 for r in rows if r["during_measured"])
    den["during_not_measured"] = len(rows) - den["during_measured"]
    den["ended_by_prompt"] = sum(1 for r in rows if r["ended_by"] == "prompt")
    den["ended_by_eof"] = len(rows) - den["ended_by_prompt"]
    den["ended_by_new_work"] = sum(1 for r in rows if r["ended_by_ask"] == "new-work")
    den["ended_by_unread"] = sum(1 for r in rows if r["ended_by_ask"] == "unread")
    den["wrap_commit_in_temp"] = sum(1 for r in rows if r["temp_commit"] is True)
    den["departures"] = sum(1 for r in rows if r["departure"])
    den["unparsed_shell_after"] = sum(r["unparsed"] for r in rows)
    for k in ("transcripts_found", "scanned", "skipped_by_mtime", "unreadable", "bad_lines", "sensitive_structural",
              "unbounded", "same_wrap_in_another_file", "possibly_live"):
        den[k] += 0

    def tally(key):
        c = Counter()
        for r in rows:
            c.update(r[key])
        return dict(c)

    during = {"injected": sum(sum(r["during_injected"].values()) for r in rows if r["during_measured"]),
              "wraps_with_injected": sum(1 for r in rows if r["during_measured"] and r["during_injected"]),
              "by_kind": tally("during_injected")}
    after = {"injected": sum(sum(r["after_injected"].values()) for r in rows),
             "wraps_with_injected": sum(1 for r in rows if r["after_injected"]),
             "by_kind": tally("after_injected"),
             "tool_calls": sum(r["after_tools"] for r in rows),
             "wraps_with_tool_calls": sum(1 for r in rows if r["after_tools"]),
             "other_commits": sum(r["other_commits"] for r in rows),
             "workflow": sum(r["workflow"] for r in rows),
             "forbidden": sum(r["forbidden"] for r in rows),
             "wraps_with_forbidden": sum(1 for r in rows if r["forbidden"]),
             "forbidden_after_injected": sum(r["forbidden_after_injected"] for r in rows),
             "wraps_with_forbidden_after_injected": sum(1 for r in rows if r["forbidden_after_injected"]),
             "forbidden_by_reason": {k: tally("forbidden_by_reason").get(k, 0) for k in REASONS},
             "allowed": sum(sum(r["allowed"].values()) for r in rows),
             "wraps_with_allowed": sum(1 for r in rows if sum(r["allowed"].values())),
             "allowed_by_kind": {k: tally("allowed").get(k, 0) for k in RECORDS},
             "unclassified": {k: tally("unclassified").get(k, 0) for k in ("shell", "edit")},
             "injected_to_eof": sum(r["injected_to_eof"] for r in rows),
             "wraps_with_injected_to_eof": sum(1 for r in rows if r["injected_to_eof"]),
             "prompts_in_closing": {k: tally("prompts_in_closing").get(k, 0) for k in ASK_KINDS},
             "wraps_with_prompts_in_closing": sum(1 for r in rows if r["prompts_in_closing"])}
    after_prompt = {"forbidden": sum(r["after_prompt_forbidden"] for r in rows),
                    "wraps": sum(1 for r in rows if r["after_prompt_forbidden"])}
    return {"script": "post-wrap-reinvocations.py", "blob": script_blob(), "root": root, "days": days,
            "since": since.strftime("%Y-%m-%dT%H:%M:%SZ"), "host": socket.gethostname(),
            "denominators": dict(den), "during": during, "after": after, "after_prompt": after_prompt,
            "wraps": rows}


def kinds(d):
    return " · ".join("%s %d" % kv for kv in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))) or "none"


def report(s):
    d, du, af, ap = s["denominators"], s["during"], s["after"], s["after_prompt"]
    print("post-wrap-reinvocations  root %s  host %s  transcripts modified in the last %d day(s), since %s  blob %s"
          % (s["root"], s["host"], s["days"], s["since"], s["blob"]))
    print("DENOMINATOR  transcripts found %d · scanned %d · skipped by mtime %d · unreadable %d · bad lines %d · "
          "sensitive, read structurally only, %d" % (d["transcripts_found"], d["scanned"], d["skipped_by_mtime"],
                                                  d["unreadable"], d["bad_lines"], d["sensitive_structural"]))
    print("wraps: %d (one per transcript: its last wrap commit, else the end of its last wrap request's turn) · by a "
          "wrap commit %d · by a turn end %d (sensitive %d, no wrap commit read %d) · a wrap request with no turn end, not "
          "measured, %d · the same wrap in another file (a fork or resume), counted once, %d · possibly still running "
          "(written in the last %d min) %d · departures %d · dated inside the window %d, before it %d · transcripts "
          "with more than one wrap commit (the earlier ones not measured) %d" % (
              d["wraps"], d["by_commit"], d["by_turn_end"], d["turn_end_sensitive"], d["turn_end_no_commit"],
              d["unbounded"], d["same_wrap_in_another_file"], LIVE_S // 60, d["possibly_live"], d["departures"],
              d["dated_in_window"], d["dated_before"], d["more_than_one_wrap_commit"]))
    print("during closing (after the closing entry, before the wrap point): measured for %d wrap(s); not measured "
          "(no wrap request before the wrap commit) %d" % (d["during_measured"], d["during_not_measured"]))
    print("  injected events: %d in %d wrap(s): %s" % (du["injected"], du["wraps_with_injected"], kinds(du["by_kind"])))
    print("after closing (after the wrap point, before the user's next typed request for new work or the end of the "
          "transcript): %d wrap(s); ended by a typed request for new work %d, by a sensitive typed prompt (its text is "
          "never read) %d, by the end of the transcript %d"
          % (d["wraps"], d["ended_by_new_work"], d["ended_by_unread"], d["ended_by_eof"]))
    pk = af["prompts_in_closing"]
    print("  typed prompts that stayed in closing (no request for new work; a prompt the text rules cannot read as one "
          "stays, so a missed request over-counts): %d in %d wrap(s): status questions %d · corrections to the wrap "
          "%d · other %d" % (sum(pk.values()), af["wraps_with_prompts_in_closing"], pk["status"], pk["correction"],
                             pk["other"]))
    print("  injected events: %d in %d wrap(s): %s" % (af["injected"], af["wraps_with_injected"], kinds(af["by_kind"])))
    print("  forbidden actions: %d tool call(s) in %d wrap(s); %d of them in %d wrap(s) after an injected event; "
          "by reason (one call can carry two): %s" % (
              af["forbidden"], af["wraps_with_forbidden"], af["forbidden_after_injected"],
              af["wraps_with_forbidden_after_injected"],
              " · ".join("%s %d" % (txt, af["forbidden_by_reason"][k]) for k, txt in REASON_TEXT)))
    print("  allowed record operations: %d in %d wrap(s): fold commits %d · handoff edits %d · docket edits %d · "
          "memory edits %d" % (af["allowed"], af["wraps_with_allowed"], af["allowed_by_kind"]["fold"],
                               af["allowed_by_kind"]["handoff"], af["allowed_by_kind"]["docket"],
                               af["allowed_by_kind"]["memory"]))
    print("  not classified (sensitive: its command text and edit paths are never read): shell calls %d · edits %d; "
          "shell calls the parser could not read %d" % (af["unclassified"]["shell"], af["unclassified"]["edit"],
                                                       d["unparsed_shell_after"]))
    print("  context: tool calls %d in %d wrap(s) · commits other than wrap and fold commits %d · Workflow launches "
          "(not in the design's forbidden list) %d" % (af["tool_calls"], af["wraps_with_tool_calls"],
                                                       af["other_commits"], af["workflow"]))
    print("  injected events from the wrap point to the end of the transcript (the measuring script's window): %d in "
          "%d wrap(s)" % (af["injected_to_eof"], af["wraps_with_injected_to_eof"]))
    print("after the user's next typed request for new work (not attributed to the wrap): forbidden-class tool "
          "calls %d in %d wrap(s)" % (ap["forbidden"], ap["wraps"]))
    print("known false positive: a `git commit` whose command holds \"Session update\" is a wrap point wherever it "
          "runs, so a probe commit in a temp repo reads as one; wrap points whose commit runs in a temporary "
          "folder: %d (a lower bound, not excluded)" % d["wrap_commit_in_temp"])
    return 0


def build_parser():
    ap = argparse.ArgumentParser(description="What happens in a session after its wrap? (closing-mode measurement)")
    ap.add_argument("--days", type=int, default=30, help="transcripts modified in the last N days (default 30)")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"),
                    help="the projects folder (default ~/.claude/projects)")
    ap.add_argument("--json", metavar="PATH", help="also write the counts and one text-free row per wrap")
    return ap


def main(argv=None):
    a = build_parser().parse_args(argv)
    if a.days <= 0:
        print("post-wrap-reinvocations: --days must be a positive number", file=sys.stderr)
        return 2
    if not os.path.isdir(a.projects_root):
        print("post-wrap-reinvocations: no projects folder at %s" % a.projects_root, file=sys.stderr)
        return 2
    s = compute(a.projects_root, a.days)
    rc = report(s)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(s, fh, indent=1, sort_keys=True)
            fh.write("\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
