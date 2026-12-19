#!/usr/bin/env python
"""baseline-metrics.py -- pre-registered baselines for the upgrade-loop redesign (U0).

Written for a redesign of the upgrade loop (its spec's sections 2.5 and 3/U0, in the source
repo): every later unit (U1-U6) is measured against the numbers this script prints, so the
DEFINITIONS below are the contract: change a definition and you have changed the
baseline, which means re-running it on the old window before comparing (G#361 --
a re-measurement must reproduce the original's quantity and estimator first).

Read-only. Aggregates only: it never prints or writes any transcript text.

Usage:
  python baseline-metrics.py --days 30
  python baseline-metrics.py --days 30 --json <metrics-dir>/baseline-<date>-<host>.json
  python baseline-metrics.py --projects-root <dir> --until 2026-09-22T00:00:00Z

METRICS
-------
Common terms.
  period       [until - days, until), compared on each EVENT's own timestamp (UTC),
               never on file mtime. File mtime is used only to skip files that cannot
               hold an in-period event (a file last written before the period start).
  transcript   a main session  <root>/<slug>/<session>.jsonl, or a subagent
               <root>/<slug>/<session>/subagents/agent-*.jsonl (Task/Agent tool) or
               <root>/<slug>/<session>/subagents/workflows/<wf>/agent-*.jsonl (Workflow).
               journal.jsonl files are workflow journals, not transcripts, and are skipped.
  call         one API response. A response is written as several jsonl lines sharing
               message.id; it is counted ONCE, using the LAST line's usage (fleet
               records carry growing usage snapshots). Model "<synthetic>" is skipped.
  prompt(c)    input_tokens + cache_creation_input_tokens + cache_read_input_tokens.
  tokens(c)    prompt(c) + output_tokens.
  agent type   the "agentType" field of the subagent's sibling <agent>.meta.json.
               Missing/unreadable meta -> group "unknown" (printed as its own group).
  sensitive    any transcript whose path contains one of the markers listed (comma-separated)
               in the TRANSCRIPT_SENSITIVE_PROJECTS environment variable, compared
               case-insensitively: the projects that handle sensitive personal data. Unset,
               nothing is sensitive. For these
               the script reads ONLY usage fields, tool names, Skill input.skill, the
               structural fields type/isMeta/isSidechain/origin/timestamp,
               attachment.type / attachment.origin.kind, and the command NAME from a
               command line's leading markup (content is a str that STARTS WITH
               <command-message> or <command-name>; only the markup before
               <command-args> is read, never the args). It never searches or classifies
               message text: no regex runs over a sensitive transcript's free text.
  command line a user line whose content is a str that STARTS WITH <command-message>
               (a prompt command or skill, e.g. /update-context) or <command-name> (a
               built-in client command, e.g. /model, /goal). Anchored at position 0 --
               a tag quoted later in a prompt is not a command line.

a. always_loaded_bytes
   Byte size of: ~/.claude/CLAUDE.md (live global), the central repo's committed copy of it
   (UPGRADE_LOOP_RULEBOOK, default global/CLAUDE.md under the repo; the mirror, reported for drift, NOT added to the per-session sum), and for
   every ACTIVE project (a project slug with >= 1 main-session event in the period):
   <projects-parent>/<project>/CLAUDE.md and <root>/<slug>/memory/MEMORY.md, the latter
   counted as min(size, 25 KiB = 25600 B) because only its head is loaded.
   per_session(p) = live global + project CLAUDE.md + capped MEMORY.md.
   ABSENT vs UNKNOWN: a file that does not exist while its location resolves counts
   0 B (nothing is loaded). The locations are ~/.claude (live global), the project
   checkout the slug maps to (project CLAUDE.md) and <root>/<slug> (MEMORY.md; a
   missing memory/ dir is absent, not unknown). A location that cannot be resolved --
   no checkout under --projects-parent maps to the slug, or a file exists but its size
   cannot be read -- makes that term and per_session(p) UNKNOWN, and p is left out of
   the median / max. Denominator: active projects with a known per_session (printed).

b. first_request_tokens
   prompt() of the FIRST non-sidechain call in each transcript, for transcripts whose
   first call falls in the period, taken from that call's LAST jsonl line (the same
   final-usage rule as "call"; the timestamp is the call's first line). Median / p90
   (nearest rank) / n, reported for main sessions and for subagents grouped by agent
   type. The four groups of interest are always printed (workflow-subagent = the
   default Workflow agent, Explore, Plan, lean-reader); an empty group prints UNKNOWN.

c. window_tokens (analyze-context briefing, update-context wrap)
   A window OPENS at (1) an assistant Skill tool_use whose input.skill is the name (or
   ends with ":<name>"), or (2) a genuine-human command line whose command name is the
   name. It CLOSES at the next genuine human message, or at end of transcript.
   A genuine human message is, on the main thread (not isSidechain):
     - a user line that is not isMeta, not a compact summary, carries no tool_result
       block, and is NOT a built-in command line, whose origin.kind is "human" when an
       origin field is present; or
     - an attachment line with attachment.type "queued_command" and
       attachment.origin.kind "human" (a message typed while Claude was busy, delivered
       mid-turn; the prompt text itself is never read).
   User lines WITHOUT an origin field are client-written markup, not typed prose:
   command lines, <local-command-stdout> echoes, and "[Request interrupted" markers
   (plus, on some client versions, a plain typed prompt). A prompt command line counts
   as human; for non-sensitive lines a text fallback rejects task-notification /
   local-command / system-reminder / bash output / hook / compact-summary /
   "[Request interrupted" / "Caveat:" prefixes and accepts the rest; for sensitive lines
   with no origin the fallback is OFF and the line is NOT human.
   Built-in commands: a LOCAL-ONLY command (/model, /clear ...) does NOT close a window
   -- it changes client state and is not a new request to the model. A built-in command
   that injects a prompt (e.g. /goal, which is followed by an isMeta user line before any
   assistant call) IS a new request and closes the window at the command line's
   timestamp. Discriminator, structural only: an isMeta user line arriving after a
   built-in command line and before the next assistant line.
   Opening a different window closes the open one. A repeat opener for the SAME name
   inside an open window does not restart it.
   window tokens = sum of tokens(c) over main-thread calls whose first line comes after
   the opening line and before the close, PLUS tokens (all calls) of every subagent
   attributed to the window: a subagent whose meta toolUseId is a tool_use id emitted
   inside the window, else one whose first event timestamp lies in [open, close) of a
   window in its own parent session. Windows are counted when they OPEN in the period.
   Reported: median, p90, n, total, and share = total / total_tokens(period).

d. total_tokens
   Sum of tokens(c) over every call whose timestamp is in the period, split main
   (non-sidechain calls in main transcripts) vs subagent (subagent transcripts and any
   legacy isSidechain lines). With no in-period call, total/main/subagent are UNKNOWN
   (JSON null), never 0; "calls" carries the count.

e. behaviour rates (NON-SENSITIVE transcripts only, main + subagent; tool_use timestamp in
   the period). Each shell tool_use (Bash or PowerShell) is paired with its tool_result
   by tool_use_id within the same file. "errored" = tool_result.is_error is true.
   e1 bare_python3: command runs the executable token `python3` (start of line, after
      ; & | ( ` { , after then/do/else/exec/env, or after VAR=val). Rate per 1,000
      shell calls; errored = is_error or the result carries the Microsoft Store
      "Python was not found" message.
   e2 charmap crash: an inline-python call (`python`/`python3`/`py` followed only by
      flags up to -c, a bare -, or a << heredoc) whose result contains both
      "Traceback" and "UnicodeEncodeError: 'charmap' codec". Split into accidental and
      deliberate (command mentions cp1252 / PYTHONIOENCODING / charmap). Rate =
      accidental per 1,000 inline-python calls.
   e3 masked background launch: a Bash call with run_in_background true whose LAST
      top-level join (outside quotes, (), $(), {}, [[ ]], heredoc bodies and comments;
      a top-level newline counts as ;, and a ; directly before fi/done/esac/then/do/
      else/elif is compound syntax, not a join) is ; || or |. Per 1,000 background
      Bash launches.
      PowerShell is excluded (different join semantics).
   e4 heredoc EOF: a Bash command containing a heredoc (<<WORD, <<-WORD, <<'WORD',
      not <<<) whose result contains "unexpected EOF while looking for matching".
      Per 1,000 heredoc commands.
   e5 grep exit 134: a shell command invoking grep/egrep/fgrep whose result starts with
      "Exit code 134". Count, and per 1,000 grep-bearing commands.

Any metric whose denominator is 0 prints UNKNOWN, never 0.
"""
import argparse
import datetime
import json
import os
import re
import socket
import statistics
import sys
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
# The central tooling repo: UPGRADE_LOOP_REPO, else the folder above this one.
REPO = os.environ.get("UPGRADE_LOOP_REPO") or os.path.dirname(HERE)
# Its committed copy of the global rulebook, relative to REPO.
MIRROR_GLOBAL = os.path.join(REPO, os.environ.get("UPGRADE_LOOP_RULEBOOK", "global/CLAUDE.md"))
# Projects whose transcripts are read structurally only (they handle sensitive personal data):
# comma-separated path markers, matched case-insensitively. Unset, none.
SENSITIVE_MARKERS = tuple(m.strip().upper() for m in
                          os.environ.get("TRANSCRIPT_SENSITIVE_PROJECTS", "").split(",") if m.strip())
LIVE_GLOBAL = os.path.expanduser("~/.claude/CLAUDE.md")
MEMORY_CAP = 25 * 1024
WINDOW_SKILLS = ("analyze-context", "update-context")
GROUPS_OF_INTEREST = ("workflow-subagent", "Explore", "Plan", "lean-reader")
SHELL_TOOLS = ("Bash", "PowerShell")

# ---------------------------------------------------------------- small helpers


def ts_key(s):
    """Normalise an ISO timestamp to a sortable UTC 'YYYY-MM-DDTHH:MM:SS' key, or None."""
    if not isinstance(s, str) or len(s) < 19:
        return None
    if s.endswith("Z"):
        return s[:19]
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(datetime.timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def prompt_tokens(u):
    return ((u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0)
            + (u.get("cache_read_input_tokens") or 0))


def is_sensitive(path):
    return any(m in path.upper() for m in SENSITIVE_MARKERS)


def classify_path(rel_parts):
    """rel_parts: path parts relative to the projects root. Returns kind or None."""
    name = rel_parts[-1]
    if not name.endswith(".jsonl") or name == "journal.jsonl":
        return None
    if len(rel_parts) == 2:
        return "main"
    if len(rel_parts) == 4 and rel_parts[2] == "subagents":
        return "task"
    if len(rel_parts) == 6 and rel_parts[2] == "subagents" and rel_parts[3] == "workflows":
        return "workflow"
    return None


def median(xs):
    return statistics.median(xs) if xs else None


def p90(xs):
    if not xs:
        return None
    s = sorted(xs)
    k = -(-9 * len(s) // 10)  # ceil(0.9 n), nearest rank
    return s[max(0, k - 1)]


def fmt_num(v):
    if v is None:
        return "UNKNOWN"
    if isinstance(v, float) and not v.is_integer():
        return "{:,.1f}".format(v)
    return "{:,}".format(int(v))


def rate(num, den, per=1000):
    """Rate per `per` exposures, or None when the denominator is 0 (printed UNKNOWN)."""
    if not den:
        return None
    return num * per / den


def fmt_rate(num, den, per=1000, unit="1,000"):
    r = rate(num, den, per)
    if r is None:
        return "UNKNOWN (%s / 0)" % fmt_num(num)
    return "%.1f per %s  (%s / %s)" % (r, unit, fmt_num(num), fmt_num(den))


# ---------------------------------------------------------------- command classifiers

_PY3 = re.compile(
    r"(?:^|[;&|(`{]\s*|\b(?:then|do|else|exec|env|time)\s+|\b\w+=\S*\s+)python3(?:\.exe)?(?=\s|$|[;)|&])",
    re.M)
_PY_EXE = re.compile(r"(?:^|(?<=[\s;&|(`{]))(?:python3?|py)(?:\.exe)?(?=\s|$)", re.M)
_HEREDOC = re.compile(r"(?<!<)<<-?\s*(['\"]?)([A-Za-z_][\w.-]*)\1")
_GREP = re.compile(r"(?:^|(?<=[\s;&|(`{]))[ef]?grep(?:\.exe)?(?=\s)", re.M)
_DELIBERATE_ENC = re.compile(r"cp1252|PYTHONIOENCODING|charmap", re.I)


def is_bare_python3(cmd):
    return bool(_PY3.search(cmd or ""))


def is_inline_python(cmd):
    """python/python3/py followed only by flags up to -c, a bare -, or a heredoc."""
    cmd = cmd or ""
    for m in _PY_EXE.finditer(cmd):
        rest = cmd[m.end():]
        line = rest.split("\n", 1)[0]
        toks = line.split()
        i = 0
        while i < len(toks):
            t = toks[i]
            if t == "-c" or (t.startswith("-") and not t.startswith("--") and t.endswith("c") and len(t) > 2 and t[1:].isalpha()):
                return True
            if t == "-" or t.startswith("<<"):
                return True
            if t in ("-X", "-W", "-3"):
                i += 1 if t == "-3" else 2
                continue
            if t.startswith("-") and not t.startswith("--"):
                i += 1
                continue
            break
    return False


def has_heredoc(cmd):
    return bool(_HEREDOC.search(cmd or ""))


def invokes_grep(cmd):
    return bool(_GREP.search(cmd or ""))


def last_top_level_join(cmd):
    """Last top-level join operator that has a command after it: one of
    ';' '&&' '||' '|' '&', or None when the command has no top-level join.
    Quotes, (), $(), {}, [[ ]], heredoc bodies and # comments are skipped;
    a top-level newline counts as ';'."""
    s = cmd or ""
    n = len(s)
    i = 0
    depth = 0
    heredocs = []
    pending = None
    last = None
    in_word = False  # whether we are inside a token (for #, { and } recognition)
    seen = False     # any command content yet? (a leading newline/op is not a join)

    def content():
        nonlocal pending, last, seen
        seen = True
        if pending is not None:
            last = pending
            pending = None

    while i < n:
        c = s[i]
        if c == "\\" and i + 1 < n:
            content()
            i += 2
            in_word = True
            continue
        if c == "'":
            content()
            j = s.find("'", i + 1)
            i = n if j < 0 else j + 1
            in_word = True
            continue
        if c == '"':
            content()
            j = i + 1
            while j < n and s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            i = j + 1
            in_word = True
            continue
        if c == "`":
            content()
            j = s.find("`", i + 1)
            i = n if j < 0 else j + 1
            in_word = True
            continue
        if c == "#" and not in_word:
            j = s.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "<" and s.startswith("<<", i) and not s.startswith("<<<", i):
            m = re.match(r"<<(-?)\s*(['\"]?)([^\s'\";&|<>()]+)\2", s[i:])
            if m:
                heredocs.append((m.group(3), m.group(1) == "-"))
                content()
                i += m.end()
                in_word = True
                continue
        if c == "\n":
            in_word = False
            j = i + 1
            if heredocs:
                # skip every pending heredoc body, terminator line included
                for word, dash in heredocs:
                    while j < n:
                        k = s.find("\n", j)
                        line = s[j:] if k < 0 else s[j:k]
                        j = n if k < 0 else k + 1
                        line = line.rstrip("\r")
                        if (line.lstrip("\t") if dash else line) == word:
                            break
                heredocs = []
            # a newline right after an operator is a continuation, not a new join
            if depth == 0 and seen and pending is None:
                pending = ";"
            i = j
            continue
        if c in " \t\r":
            in_word = False
            i += 1
            continue
        if s.startswith("[[", i) and not in_word:
            depth += 1
            content()
            i += 2
            in_word = True
            continue
        if s.startswith("]]", i) and depth > 0:
            depth -= 1
            i += 2
            in_word = True
            continue
        if c == "(":
            depth += 1
            content()
            i += 1
            in_word = False
            continue
        if c == ")":
            depth = max(0, depth - 1)
            i += 1
            in_word = True
            continue
        if c == "{" and not in_word and (i + 1 >= n or s[i + 1] in " \t\n"):
            depth += 1
            content()
            i += 1
            continue
        if c == "}" and not in_word and depth > 0:
            depth -= 1
            i += 1
            in_word = True
            continue
        if depth == 0:
            op = None
            if s.startswith("&&", i):
                op, w = "&&", 2
            elif s.startswith("||", i):
                op, w = "||", 2
            elif s.startswith("|&", i):
                op, w = "|", 2
            elif c == "|":
                op, w = "|", 1
            elif c == ";":
                op, w = ";", 2 if s.startswith(";;", i) else 1
            elif c == "&":
                prev = s[i - 1] if i > 0 else ""
                nxt = s[i + 1] if i + 1 < n else ""
                if prev not in "<>" and nxt != ">":
                    op, w = "&", 1
            if op:
                if seen:
                    pending = op
                i += w
                in_word = False
                continue
        if c in "|;&<>":
            in_word = False
            i += 1
            continue
        if pending == ";" and not in_word and _RESERVED_AFTER_SEMI.match(s, i):
            # `a; fi`, `a; done`, `x; then` -- the ; is compound-command syntax, not a join
            pending = None
        content()
        in_word = True
        i += 1
    return last


MASKING_JOINS = (";", "||", "|")
_RESERVED_AFTER_SEMI = re.compile(r"(?:fi|done|esac|then|do|else|elif)(?![\w-])")

# ---------------------------------------------------------------- human-message detection

_CMD_HEADS = ("<command-message>", "<command-name>")
_CMD_NAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_:.-")
_NON_HUMAN_PREFIX = ("<task-notification", "<local-command", "<system-reminder",
                     "<bash-stdout", "<bash-stderr", "<user-prompt-submit-hook",
                     "[Request interrupted", "This session is being continued",
                     "Caveat:")


def _content_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content
                        if isinstance(b, dict) and b.get("type") == "text")
    return ""


def command_line(content):
    """(kind, name) for a command line, else None. kind is "prompt" (content starts with
    <command-message>: a prompt command or skill) or "builtin" (starts with
    <command-name>: a client built-in such as /model or /goal).

    Structural anchor, safe for a sensitive transcript: the content must be a str that STARTS WITH one of
    the two tags; only the markup before <command-args> is read (plain str.find on the
    tag delimiters, no regex over free text), and the args are never looked at."""
    if not isinstance(content, str) or not content.startswith(_CMD_HEADS):
        return None
    stop = content.find("<command-args>", 0, 4000)
    head = content[:stop] if stop >= 0 else content[:4000]
    i = head.find("<command-name>")
    if i < 0:
        return None
    i += len("<command-name>")
    j = head.find("</command-name>", i)
    if j < 0:
        return None
    name = head[i:j].strip()
    if name.startswith("/"):
        name = name[1:]
    if not name or not set(name) <= _CMD_NAME_CHARS:
        return None
    return ("prompt" if content.startswith("<command-message>") else "builtin"), name


def command_name(content):
    """The command name of a command line (see command_line), else None."""
    c = command_line(content)
    return c[1] if c else None


def has_tool_result(content):
    return isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in content)


def is_queued_human(o):
    """A message typed while Claude was busy: an attachment line of type queued_command
    whose origin.kind is "human". Structural fields only; the prompt is never read."""
    if o.get("type") != "attachment":
        return False
    a = o.get("attachment")
    if not isinstance(a, dict) or a.get("type") != "queued_command":
        return False
    origin = a.get("origin")
    return isinstance(origin, dict) and origin.get("kind") == "human"


def is_human(o, allow_text):
    """Genuine human user message? See METRICS c. Returns (bool, decided_by_text)."""
    if o.get("type") != "user" or o.get("isMeta") or o.get("isCompactSummary"):
        return False, False
    content = (o.get("message") or {}).get("content")
    if has_tool_result(content):
        return False, False
    cmd = command_line(content)
    if cmd and cmd[0] == "builtin":
        return False, False  # local-only unless it injects a prompt (scan_transcript)
    origin = o.get("origin")
    if isinstance(origin, dict) and "kind" in origin:
        return origin.get("kind") == "human", False
    if cmd:
        return True, False
    if not allow_text:
        return False, False
    txt = _content_text(content).lstrip()
    if not txt:
        return False, True
    return (not txt.startswith(_NON_HUMAN_PREFIX)), True


def target_window(name):
    if not isinstance(name, str):
        return None
    for w in WINDOW_SKILLS:
        if name == w or name.endswith(":" + w) or name == "/" + w:
            return w
    return None


# ---------------------------------------------------------------- per-transcript scan


def _result_text(b):
    c = b.get("content")
    if isinstance(c, list):
        return " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return c if isinstance(c, str) else ""


def scan_transcript(path, kind, start_k, end_k):
    """Stream one transcript. Returns a dict of raw per-transcript facts (no text)."""
    sensitive = is_sensitive(path)
    res = {
        "path": path, "kind": kind, "sensitive": sensitive, "readable": True, "bad_lines": 0,
        "in_window": False, "first": None, "calls": {}, "windows": [],
        "first_event": None, "last_event": None, "beh": Counter(), "human_by_text": 0,
        "closes": Counter(),
    }
    calls = res["calls"]
    beh = res["beh"]
    pending = {}
    win = None

    def close(at):
        """Close the open window at `at`; True when one was open."""
        nonlocal win
        if win is not None:
            win["end"] = at
            res["windows"].append(win)
            win = None
            return True
        return False

    def open_(name, at):
        nonlocal win
        if win is not None and win["name"] == name:
            return
        close(at)
        win = {"name": name, "start": at, "end": None, "calls": [], "tool_ids": set()}

    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        res["readable"] = False
        return res
    anon = 0
    first_call = None     # (message id, timestamp) of the first counted call
    pending_cmd = None    # timestamp of a built-in command line awaiting its verdict
    with fh:
        for line in fh:
            if ('"assistant"' not in line and '"user"' not in line
                    and '"queued_command"' not in line):
                continue
            try:
                o = json.loads(line)
            except ValueError:
                res["bad_lines"] += 1
                continue
            if not isinstance(o, dict):
                continue
            t = o.get("type")
            if t == "attachment":
                # a queued human message closes a window (METRICS c); timestamps of
                # attachment lines do not enter first/last event or the period test
                if kind == "main" and not o.get("isSidechain") and is_queued_human(o):
                    atk = ts_key(o.get("timestamp"))
                    closed = close(atk)
                    if atk is not None and start_k <= atk < end_k:  # counters: in-period only
                        res["closes"]["queued_human_messages"] += 1
                        if closed:
                            res["closes"]["windows_closed_by_queued_human"] += 1
                    pending_cmd = None
                continue
            if t not in ("user", "assistant"):
                continue
            tk = ts_key(o.get("timestamp"))
            if tk:
                if res["first_event"] is None or tk < res["first_event"]:
                    res["first_event"] = tk
                if res["last_event"] is None or tk > res["last_event"]:
                    res["last_event"] = tk
                if start_k <= tk < end_k:
                    res["in_window"] = True
            in_period = tk is not None and start_k <= tk < end_k
            side = kind != "main" or bool(o.get("isSidechain"))
            msg = o.get("message") or {}
            content = msg.get("content")
            if t == "assistant":
                if kind == "main" and not side:
                    pending_cmd = None  # a model turn began: the built-in was local-only
                u = msg.get("usage")
                if isinstance(u, dict) and msg.get("model") != "<synthetic>":
                    mid = msg.get("id")
                    if not mid:
                        anon += 1
                        mid = "_anon%d" % anon
                    rec = calls.get(mid)
                    if rec is None:
                        calls[mid] = [tk, prompt_tokens(u), u.get("output_tokens") or 0, side]
                        if first_call is None and not (kind == "main" and side):
                            first_call = (mid, tk)
                        if win is not None and not side:
                            win["calls"].append(mid)
                    else:
                        rec[1] = prompt_tokens(u)
                        rec[2] = u.get("output_tokens") or 0
                if isinstance(content, list):
                    for b in content:
                        if not isinstance(b, dict) or b.get("type") != "tool_use":
                            continue
                        name = b.get("name")
                        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                        if kind == "main" and not side:
                            if name == "Skill":
                                w = target_window(inp.get("skill"))
                                if w:
                                    open_(w, tk)
                            if win is not None and b.get("id"):
                                win["tool_ids"].add(b.get("id"))
                        if sensitive or not in_period or name not in SHELL_TOOLS:
                            continue
                        cmd = inp.get("command")
                        if not isinstance(cmd, str):
                            cmd = ""
                        flags = {"py3": is_bare_python3(cmd), "inline": is_inline_python(cmd),
                                 "delib": bool(_DELIBERATE_ENC.search(cmd)),
                                 "heredoc": name == "Bash" and has_heredoc(cmd),
                                 "grep": invokes_grep(cmd)}
                        beh["shell_calls"] += 1
                        if flags["py3"]:
                            beh["py3_calls"] += 1
                        if flags["inline"]:
                            beh["inline_py_calls"] += 1
                        if flags["heredoc"]:
                            beh["heredoc_cmds"] += 1
                        if flags["grep"]:
                            beh["grep_cmds"] += 1
                        if name == "Bash" and inp.get("run_in_background") is True:
                            beh["bg_launches"] += 1
                            j = last_top_level_join(cmd)
                            beh["bg_join:" + (j or "none")] += 1
                            if j in MASKING_JOINS:
                                beh["bg_masked"] += 1
                        if b.get("id"):
                            pending[b["id"]] = flags
            else:  # user
                if not sensitive and pending and isinstance(content, list):
                    for b in content:
                        if not isinstance(b, dict) or b.get("type") != "tool_result":
                            continue
                        flags = pending.pop(b.get("tool_use_id"), None)
                        if flags is None:
                            continue
                        beh["paired"] += 1
                        txt = _result_text(b)
                        err = b.get("is_error") is True
                        if flags["py3"] and (err or "Python was not found" in txt):
                            beh["py3_errored"] += 1
                        charmap = ("UnicodeEncodeError: 'charmap' codec" in txt
                                   and "Traceback" in txt)
                        if charmap:
                            beh["charmap_any_shell"] += 1
                            if flags["inline"]:
                                beh["charmap_inline_deliberate" if flags["delib"]
                                    else "charmap_inline_accidental"] += 1
                        if flags["heredoc"] and "unexpected EOF while looking for matching" in txt:
                            beh["heredoc_eof"] += 1
                        if re.match(r"\s*Exit code 134\b", txt[:200]):
                            beh["exit134_any_shell"] += 1
                            if flags["grep"]:
                                beh["grep_134"] += 1
                if kind == "main" and not side:
                    human, by_text = is_human(o, allow_text=not sensitive)
                    if by_text:
                        res["human_by_text"] += 1
                    cmd = command_line(content)
                    if human:
                        close(tk)
                        pending_cmd = None
                        w = target_window(cmd[1]) if cmd else None
                        if w:
                            open_(w, tk)
                    elif o.get("isMeta"):
                        if pending_cmd is not None:
                            # the built-in injected a prompt: it was a new request
                            if close(pending_cmd):
                                res["closes"]["windows_closed_by_prompting_builtin"] += 1
                            pending_cmd = None
                    elif cmd and cmd[0] == "builtin" and not has_tool_result(content):
                        pending_cmd = tk
                        if win is not None:
                            res["closes"]["builtin_command_lines_inside_window"] += 1
    close(res["last_event"])
    if first_call is not None:
        # the first call's FINAL usage line (same rule as every other call)
        res["first"] = (calls[first_call[0]][1], first_call[1])
    beh["unpaired"] += len(pending)
    return res


# ---------------------------------------------------------------- discovery + aggregation


def discover(root, start_ts):
    """Yield (path, kind, rel_parts). Counts go into the returned Counter."""
    found = []
    counts = Counter()
    start_epoch = start_ts.timestamp()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in ("tool-results", "memory", "workflows")
                       or os.path.basename(dirpath) == "subagents"]
        for fn in filenames:
            if not fn.endswith(".jsonl"):
                continue
            p = os.path.join(dirpath, fn)
            rel = os.path.relpath(p, root).replace("\\", "/").split("/")
            kind = classify_path(rel)
            if kind is None:
                counts["ignored_jsonl"] += 1
                continue
            counts["found"] += 1
            try:
                if os.path.getmtime(p) < start_epoch:
                    counts["skipped_by_mtime"] += 1
                    continue
            except OSError:
                pass
            found.append((p, kind, rel))
    return found, counts


def read_meta(path):
    mp = path[:-len(".jsonl")] + ".meta.json"
    try:
        with open(mp, encoding="utf-8") as fh:
            m = json.load(fh)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def slug_for(path):
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(path))


def file_size(p):
    """Size in bytes, or None when the file is missing or unreadable (report-only use)."""
    try:
        return os.path.getsize(p)
    except OSError:
        return None


def loaded_size(path, location):
    """Bytes a file contributes to the always-loaded sum (METRICS a).
    0 when the file is absent but its `location` dir resolves (nothing is loaded);
    None (UNKNOWN) when the location is unresolved (None / not a dir) or the file
    exists but its size cannot be read."""
    if not location or not os.path.isdir(location):
        return None
    if not os.path.lexists(path):
        return 0
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def always_loaded(root, projects_parent, active_slugs):
    live = loaded_size(LIVE_GLOBAL, os.path.dirname(LIVE_GLOBAL))
    mirror = file_size(MIRROR_GLOBAL)
    by_slug = {}
    if os.path.isdir(projects_parent):
        for d in sorted(os.listdir(projects_parent)):
            full = os.path.join(projects_parent, d)
            if os.path.isdir(full):
                by_slug[slug_for(full).lower()] = (d, full)
    projects = []
    for slug in sorted(active_slugs):
        name, full = by_slug.get(slug.lower(), (None, None))
        proj_md = loaded_size(os.path.join(full, "CLAUDE.md"), full) if full else None
        mem_raw = loaded_size(os.path.join(root, slug, "memory", "MEMORY.md"),
                              os.path.join(root, slug))
        mem = min(mem_raw, MEMORY_CAP) if mem_raw is not None else None
        terms = (live, proj_md, mem)
        per = None if any(x is None for x in terms) else sum(terms)
        projects.append({"slug": slug, "project_dir": name, "project_claude_md": proj_md,
                         "memory_md_raw": mem_raw, "memory_md_counted": mem,
                         "per_session": per})
    known = [p["per_session"] for p in projects if p["per_session"] is not None]
    return {"live_global_claude_md": live, "mirror_global_claude_md": mirror,
            "memory_cap_bytes": MEMORY_CAP, "active_projects": projects,
            "per_session_known": len(known),
            "per_session_unknown": len(projects) - len(known),
            "per_session_median": median(known),
            "per_session_max": max(known) if known else None}


def stats(xs):
    return {"n": len(xs), "median": median(xs), "p90": p90(xs),
            "total": sum(xs) if xs else None}


def compute(root, days, until, projects_parent):
    end = until
    start = until - datetime.timedelta(days=days)
    start_k = start.strftime("%Y-%m-%dT%H:%M:%S")
    end_k = end.strftime("%Y-%m-%dT%H:%M:%S")
    files, counts = discover(root, start)

    scanned = unreadable = in_window = sensitive_text_skipped = bad_lines = human_by_text = 0
    closes = Counter()
    first_main = []
    first_sub = defaultdict(list)
    tot_main = tot_sub = n_calls = 0
    beh = Counter()
    active = set()
    mains = []          # (session_id, windows, calls)
    subs = defaultdict(list)  # session_id -> [(first_event, toolUseId, tokens)]

    for path, kind, rel in files:
        scanned += 1
        r = scan_transcript(path, kind, start_k, end_k)
        if not r["readable"]:
            unreadable += 1
            continue
        bad_lines += r["bad_lines"]
        human_by_text += r["human_by_text"]
        closes.update(r["closes"])
        if r["in_window"]:
            in_window += 1
            if r["sensitive"]:
                sensitive_text_skipped += 1
            if kind == "main":
                active.add(rel[0])
        beh.update(r["beh"])
        for tk, pr, out, side in r["calls"].values():
            if tk is not None and start_k <= tk < end_k:
                n_calls += 1
                if side:
                    tot_sub += pr + out
                else:
                    tot_main += pr + out
        f = r["first"]
        if f and f[1] and start_k <= f[1] < end_k:
            if kind == "main":
                first_main.append(f[0])
            else:
                first_sub[read_meta(path).get("agentType") or "unknown"].append(f[0])
        if kind == "main":
            mains.append((os.path.splitext(rel[1])[0], r["windows"], r["calls"]))
        else:
            meta = read_meta(path)
            toks = sum(pr + out for _, pr, out, _ in r["calls"].values())
            subs[rel[1]].append((r["first_event"], meta.get("toolUseId"), toks))

    # windows + attribution
    windows = {w: [] for w in WINDOW_SKILLS}
    windows_main_only = {w: [] for w in WINDOW_SKILLS}
    attributed = {"by_tool_use_id": 0, "by_timestamp": 0}
    for sid, wins, calls in mains:
        pool = list(subs.get(sid, []))
        used = [False] * len(pool)
        for w in wins:
            if not w["start"] or not (start_k <= w["start"] < end_k):
                continue
            mtok = sum(calls[m][1] + calls[m][2] for m in w["calls"] if m in calls)
            stok = 0
            for i, (fe, tuid, toks) in enumerate(pool):
                if used[i]:
                    continue
                if tuid and tuid in w["tool_ids"]:
                    used[i] = True
                    stok += toks
                    attributed["by_tool_use_id"] += 1
                elif fe and w["end"] and w["start"] <= fe < w["end"] and not (
                        tuid and any(tuid in o["tool_ids"] for o in wins)):
                    used[i] = True
                    stok += toks
                    attributed["by_timestamp"] += 1
            windows[w["name"]].append(mtok + stok)
            windows_main_only[w["name"]].append(mtok)

    total = (tot_main + tot_sub) if n_calls else None
    win_out = {}
    for w in WINDOW_SKILLS:
        s = stats(windows[w])
        s["main_thread_only"] = stats(windows_main_only[w])
        s["share_of_total"] = (s["total"] / total) if (s["total"] is not None and total) else None
        win_out[w] = s

    sub_groups = {}
    for g in sorted(set(first_sub) | set(GROUPS_OF_INTEREST), key=lambda g: (-len(first_sub.get(g, [])), g)):
        sub_groups[g] = stats(first_sub.get(g, []))

    behaviour = {
        "shell_calls": beh["shell_calls"],
        "paired_results": beh["paired"],
        "unpaired_tool_uses": beh["unpaired"],
        "bare_python3": {"calls": beh["py3_calls"], "errored": beh["py3_errored"],
                         "per_1000_shell": rate(beh["py3_calls"], beh["shell_calls"]),
                         "errored_share": rate(beh["py3_errored"], beh["py3_calls"], 1)},
        "charmap_crash": {"inline_python_calls": beh["inline_py_calls"],
                          "accidental": beh["charmap_inline_accidental"],
                          "deliberate": beh["charmap_inline_deliberate"],
                          "any_shell_call": beh["charmap_any_shell"],
                          "per_1000_inline_python": rate(beh["charmap_inline_accidental"],
                                                         beh["inline_py_calls"])},
        "background_masked": {"bg_launches": beh["bg_launches"], "masked": beh["bg_masked"],
                              "last_join_counts": {k.split(":", 1)[1]: v for k, v in beh.items()
                                                   if k.startswith("bg_join:")},
                              "per_1000_bg": rate(beh["bg_masked"], beh["bg_launches"])},
        "heredoc_eof": {"heredoc_cmds": beh["heredoc_cmds"], "eof_errors": beh["heredoc_eof"],
                        "per_1000_heredoc": rate(beh["heredoc_eof"], beh["heredoc_cmds"])},
        "grep_exit_134": {"grep_cmds": beh["grep_cmds"], "exit134": beh["grep_134"],
                          "exit134_any_shell": beh["exit134_any_shell"],
                          "per_1000_grep": rate(beh["grep_134"], beh["grep_cmds"])},
    }

    return {
        "period": {"start_utc": start_k + "Z", "end_utc": end_k + "Z", "days": days},
        "denominators": {"transcripts_found": counts["found"],
                         "skipped_by_mtime": counts["skipped_by_mtime"],
                         "ignored_non_transcript_jsonl": counts["ignored_jsonl"],
                         "scanned": scanned, "in_window": in_window,
                         "unreadable": unreadable, "sensitive_text_skipped": sensitive_text_skipped,
                         "unparseable_lines": bad_lines,
                         "human_lines_decided_by_text_fallback": human_by_text,
                         "queued_human_messages": closes["queued_human_messages"],
                         "windows_closed_by_queued_human": closes["windows_closed_by_queued_human"],
                         "builtin_command_lines_inside_window": closes["builtin_command_lines_inside_window"],
                         "windows_closed_by_prompting_builtin": closes["windows_closed_by_prompting_builtin"]},
        "always_loaded_bytes": always_loaded(root, projects_parent, active),
        "first_request_tokens": {"main": stats(first_main), "subagent_by_agent_type": sub_groups},
        "window_tokens": win_out,
        "window_subagent_attribution": attributed,
        "total_tokens": {"total": total, "calls": n_calls,
                         "main": tot_main if n_calls else None,
                         "subagent": tot_sub if n_calls else None},
        "behaviour_non_sensitive": behaviour,
    }


# ---------------------------------------------------------------- report


def _stat_line(s):
    return "median %s  p90 %s  n %s" % (fmt_num(s["median"]), fmt_num(s["p90"]), fmt_num(s["n"]))


def report(snap):
    p = snap["period"]
    d = snap["denominators"]
    out = []
    w = out.append
    w("baseline-metrics  period %s .. %s (%d days, event timestamps)" % (p["start_utc"], p["end_utc"], p["days"]))
    w("DENOMINATOR  transcripts found %d / scanned %d (skipped by mtime %d) / in window %d / unreadable %d / sensitive-text-skipped %d"
      % (d["transcripts_found"], d["scanned"], d["skipped_by_mtime"], d["in_window"],
         d["unreadable"], d["sensitive_text_skipped"]))
    w("             unparseable lines %d, human lines decided by text fallback %d"
      % (d["unparseable_lines"], d["human_lines_decided_by_text_fallback"]))
    w("             queued human messages %d (closed a window %d); built-in command lines inside a window %d (prompt-injecting, closed it %d)"
      % (d["queued_human_messages"], d["windows_closed_by_queued_human"],
         d["builtin_command_lines_inside_window"], d["windows_closed_by_prompting_builtin"]))
    a = snap["always_loaded_bytes"]
    w("")
    w("a. always_loaded_bytes")
    w("   live ~/.claude/CLAUDE.md            %s B" % fmt_num(a["live_global_claude_md"]))
    w("   committed rulebook mirror          %s B (drift check, not summed)" % fmt_num(a["mirror_global_claude_md"]))
    w("   active projects: %d (per-session known %d, UNKNOWN %d)   per-session (global + project CLAUDE.md + MEMORY.md<=25KiB) over known: median %s B, max %s B"
      % (len(a["active_projects"]), a["per_session_known"], a["per_session_unknown"],
         fmt_num(a["per_session_median"]), fmt_num(a["per_session_max"])))
    for pr in a["active_projects"]:
        w("     %-58s project %8s  memory %7s (raw %s)  per-session %s"
          % (pr["slug"][:58], fmt_num(pr["project_claude_md"]), fmt_num(pr["memory_md_counted"]),
             fmt_num(pr["memory_md_raw"]), fmt_num(pr["per_session"])))
    fr = snap["first_request_tokens"]
    w("")
    w("b. first_request_tokens (prompt tokens of each transcript's first call)")
    w("   %-38s %s" % ("main sessions", _stat_line(fr["main"])))
    for g, s in fr["subagent_by_agent_type"].items():
        tag = " *" if g in GROUPS_OF_INTEREST else ""
        w("   %-38s %s" % ("subagent " + g + tag, _stat_line(s)))
    w("   (* = group of interest; 'unknown' = no readable meta.json agentType)")
    tot = snap["total_tokens"]
    w("")
    w("c. window_tokens (main-thread calls + attributed subagents)")
    for name, s in snap["window_tokens"].items():
        share = s["share_of_total"]
        w("   %-16s %s  total %s  share %s" % (
            name, _stat_line(s), fmt_num(s["total"]),
            "UNKNOWN" if share is None else "%.2f%%" % (100 * share)))
        w("   %-16s main-thread only: %s" % ("", _stat_line(s["main_thread_only"])))
    at = snap["window_subagent_attribution"]
    w("   subagents attributed: %d by tool_use id, %d by first-event timestamp" % (at["by_tool_use_id"], at["by_timestamp"]))
    w("")
    w("d. total_tokens  %s  (main %s, subagent %s; %s in-period calls)" % (
        fmt_num(tot["total"]), fmt_num(tot["main"]), fmt_num(tot["subagent"]), fmt_num(tot["calls"])))
    b = snap["behaviour_non_sensitive"]
    w("")
    w("e. behaviour rates, NON-SENSITIVE only (%d sensitive transcripts skipped for text metrics)" % d["sensitive_text_skipped"])
    w("   shell calls %d, paired with a result %d, unpaired %d" % (b["shell_calls"], b["paired_results"], b["unpaired_tool_uses"]))
    x = b["bare_python3"]
    w("   e1 bare python3        %s; errored %s" % (fmt_rate(x["calls"], b["shell_calls"]),
                                                 fmt_rate(x["errored"], x["calls"], 1000, "1,000 python3 calls")))
    x = b["charmap_crash"]
    w("   e2 charmap crash       %s accidental; deliberate %d; any shell call %d"
      % (fmt_rate(x["accidental"], x["inline_python_calls"], 1000, "1,000 inline-python"), x["deliberate"], x["any_shell_call"]))
    x = b["background_masked"]
    joins = ", ".join("%s=%d" % kv for kv in sorted(x["last_join_counts"].items()))
    w("   e3 masked bg launch    %s  [last join: %s]" % (fmt_rate(x["masked"], x["bg_launches"], 1000, "1,000 bg launches"), joins or "none"))
    x = b["heredoc_eof"]
    w("   e4 heredoc EOF error   %s" % fmt_rate(x["eof_errors"], x["heredoc_cmds"], 1000, "1,000 heredoc cmds"))
    x = b["grep_exit_134"]
    w("   e5 grep exit 134       count %d; %s; exit 134 on any shell call %d"
      % (x["exit134"], fmt_rate(x["exit134"], x["grep_cmds"], 1000, "1,000 grep cmds"), x["exit134_any_shell"]))
    return "\n".join(out)


def parse_until(s):
    if not s:
        return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Pre-registered U0 baselines from Claude Code transcripts (aggregates only; "
                    "definitions in the module docstring METRICS block).")
    ap.add_argument("--days", type=int, default=30, help="period length in days (default 30)")
    ap.add_argument("--json", metavar="PATH", help="also write the snapshot as JSON to PATH")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"),
                    help="transcript root (default ~/.claude/projects)")
    ap.add_argument("--projects-parent", default=os.path.dirname(REPO),
                    help="parent dir holding project checkouts (default: this repo's parent)")
    ap.add_argument("--until", help="period end, ISO-8601 (default: now, UTC)")
    args = ap.parse_args(argv)
    if args.days <= 0:
        ap.error("--days must be positive")
    if not os.path.isdir(args.projects_root):
        print("projects root not found: %s" % args.projects_root, file=sys.stderr)
        return 2
    until = parse_until(args.until)
    snap = compute(args.projects_root, args.days, until, args.projects_parent)
    snap["taken_utc"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    snap["host"] = os.environ.get("COMPUTERNAME") or socket.gethostname()
    snap["tool"] = "baseline-metrics.py"
    print(report(snap))
    if args.json:
        parent = os.path.dirname(os.path.abspath(args.json))
        os.makedirs(parent, exist_ok=True)
        with open(args.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(snap, fh, indent=2, sort_keys=True)
            fh.write("\n")
        print("\nwrote %s" % args.json)
    if snap["denominators"]["in_window"] == 0:
        print("INVALID: no transcript had an event in the period", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
