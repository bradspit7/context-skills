#!/usr/bin/env python
"""claims-stop-log.py -- U4 Stage 4: a LOG-ONLY Stop hook for unverified completion claims.

Spec docs/superpowers/specs/2026-09-22-upgrade-loop-redesign.md line 109: the "Claims need fresh
evidence" section shrinks to a kernel, and this hook measures the behaviour it governed. It is
LOG-ONLY: it never blocks, never prints to stdout and never changes the session. Arming it is a
separate decision, taken only after --replay has been hand-checked against the baselines.

NOT WIRED since 2026-11-08: two replays after the classifier fixes found 2 real misses in 13 fires
against the 0.8 arming bar, so bootstrap removes the Stop hook and only the offline --replay is
used (the U4 plan's Stage 4 arming record). Hook mode below still works if it is ever re-wired.

HOOK MODE (default; event Stop). Reads the JSON payload on stdin and does nothing when
stop_hook_active is set, when the event is not Stop, or when cwd or transcript_path contains
one of the SENSITIVE_MARKERS (case-insensitive; from $CLAUDE_SENSITIVE_PROJECT_MARKERS, a
comma-separated list of path fragments, empty by default) -- a project that handles
sensitive personal data, so the transcript is not even opened. Otherwise it
reads the transcript BACKWARD in blocks to the last genuine user message (Stop fires every
turn, so a multi-MB file is never read whole), runs classify() over that window and appends one
metadata-only line per verdict through hooklib.rule_event:
    hook "claims-stop", card "claim" | "visual-claim", action as below.
No claim text, command or path is logged. The final text is the payload's
last_assistant_message when present (the hooks docs advise it over the transcript, which can
lag), else the window's last assistant message.

THE WINDOW is everything after the last GENUINE user line (is_genuine_user): type "user", not
isMeta / isSidechain / isCompactSummary, no tool_result block, an origin (when present) of kind
"human", and content that is a str or a list holding a text (or image) block. So a
tool_result-only line, a task-notification and a meta line never end a turn.

THE CLASSIFIER (classify, the one function both modes call):
  claim         CLAIM_RE matches the final text (after any NOT VISUALLY VERIFIED marker is
                removed, so the marker's own "verified" is not a claim). Evidence: any CHECK
                tool_use AFTER the LAST EDIT in the window, where a RECORD EDIT never counts
                as the last edit (it cannot invalidate a check). A window with NO edit (or only
                record edits) is not a candidate: the claim is about prior state, and it is
                logged as "no-edit" so the denominator stays visible.
                -> "evidenced" | "unevidenced" | "no-edit"
  visual-claim  the window edited a UI file AND claim fires. Evidence: a VISUAL check after the
                LAST UI-FILE EDIT (a later non-UI edit, e.g. .md or .py, does not cancel it)
                -> "evidenced"; else an http(s) link to localhost / 127.0.0.1 in the final text
                (LOCAL_LINK_RE: the rule says "screenshot it or link the local page")
                -> "accepted-local-link"; else an explicit NOT VISUALLY VERIFIED (any case)
                -> "accepted-not-visually-verified"; else "unevidenced".
  EDIT    Edit, Write, MultiEdit, NotebookEdit; a Bash/PowerShell command matching SED_INPLACE_RE.
          Its PATHS: input.file_path for the edit tools; for a shell edit, the file operands of
          each in-place sed (tokens after the sed script, before a newline or &&, ;, |, a
          redirect), heredoc bodies removed. Unparseable -> paths UNKNOWN.
  RECORD EDIT  an edit whose every path ends .md/.txt or is a SCRATCH path (a `scratchpad`
          segment, or under AppData/Local/Temp, either slash, any case). Unknown paths are
          not a record edit, so an unparseable sed still counts as a code edit.
  UI EDIT an edit with a path ending in UI_EXTS that is not a scratch path. Keyed on the
          PATH, never on the command text (a heredoc that mentions x.html edits no UI file);
          when the shell parse is in doubt it is NOT a UI edit.
  CHECK   Bash, PowerShell (that is not an edit); Read, Grep, Glob; Agent, Task, Workflow,
          TaskOutput (a subagent/Workflow/background result is a check, per the spec); any
          VISUAL check.
  VISUAL  a tool that captures or reads the page: a name containing one of
          VISUAL_NAME_MARKERS, or a tool called with input.action "screenshot"/"zoom" (the
          computer tools), or a browser_batch whose actions include one, or any non-edit tool
          (e.g. Read) whose file_path ends in IMAGE_EXTS (a screenshot opened from disk).
          preview_start / preview_stop / preview_list / preview_logs capture nothing and do
          not count.

REPLAY MODE (offline instrument, read-only, prints aggregates and refs only):
  python claims-stop-log.py --replay --projects-root <dir> [--days N] [--until ISO] [--sample K]
Walks MAIN-session transcripts <root>/<slug>/<session>.jsonl; any path containing a sensitive
marker is skipped WITHOUT being opened, and the skipped slugs are named. Each file is split into
turns at genuine user lines, and classify() runs on each turn exactly as the hook would at that turn's
end. The period [until - days, until) is pinned on each turn's own last assistant timestamp
(file mtime only skips files that cannot hold an in-period event). A turn is a window with at
least one main-thread assistant line. Prints the denominator (turns scanned), claim and
visual-claim counts (no-edit and accepted-local-link each on their own; the unevidenced share is
over evidenced + unevidenced only), per-project rows, and with --sample K, K random unevidenced refs as
<path>:<line of the final assistant message> for a hand check. It NEVER prints transcript text.
A zero denominator prints UNKNOWN, never 0. Replay simulates ONE Stop per turn; the live hook
may fire more than once inside a turn that a task-notification resumed.

ASCII-only source (project hook rule).
"""
import argparse
import datetime
import json
import os
import random
import re
import shlex
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "claims-stop"

# A completion claim in the final assistant text. One named constant (the shared-classifier
# test mutates it): whole words only, case-insensitive. "done" and "passing" are deliberately
# broad -- this is a log-only measurement, and --replay plus a hand check calibrate it.
CLAIM_RE = re.compile(r"\b(?:fixed|now works|works now|landed|passes|passing|verified|resolved|shipped|is live|done)\b", re.IGNORECASE)

# The explicit opt-out the spec accepts for a visual claim. Removed before CLAIM_RE runs.
NOT_VISUAL_RE = re.compile(r"not\s+visually\s+verified", re.IGNORECASE)

# Visual-card evidence the rule itself names ("screenshot it or link the local page"): an
# http(s) URL whose host is localhost or 127.0.0.1, any port. The lookahead stops the host
# running on (localhost.example.com, 127.0.0.10) while a sentence's final "." still ends it.
LOCAL_LINK_RE = re.compile(r"\bhttps?://(?:localhost|127\.0\.0\.1)(?::\d+)?(?![A-Za-z0-9_-]|\.[A-Za-z0-9])",
                           re.IGNORECASE)

UI_EXTS = (".html", ".htm", ".css", ".scss", ".sass", ".less", ".tsx", ".jsx", ".vue",
           ".svelte", ".astro")
# Edits that cannot invalidate a check (the claim card's LAST EDIT skips them): records, and
# scratch paths (_is_scratch).
RECORD_EXTS = (".md", ".txt")
# Opening one of these (the Read tool, or any tool given it as file_path) is a look.
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")

EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
SHELL_TOOLS = ("Bash", "PowerShell")
READ_TOOLS = ("Read", "Grep", "Glob")
DELEGATE_TOOLS = ("Agent", "Task", "Workflow", "TaskOutput")
# Only tools that CAPTURE or READ the page. preview_start/stop/list/logs open, close or list a
# server and capture nothing, so "preview_" is deliberately not a marker (preview_screenshot
# still matches "screenshot").
VISUAL_NAME_MARKERS = ("screenshot", "read_page", "get_page_text", "browser_snapshot",
                       "take_screenshot")
SCREENSHOT_ACTIONS = ("screenshot", "zoom")
# `sed -i`, `sed -Ei`, `sed -i.bak`, `sed --in-place`: an in-place edit through the shell.
SED_INPLACE_RE = re.compile(r"\bsed\s+(?:-[A-Za-z]*i|--in-place)")
# A heredoc body is DATA: a file name or a `sed -i` inside one edits nothing. The match keeps
# the opening line (group 1) and drops the body through the delimiter line (or to the end).
HEREDOC_RE = re.compile(r"((?<!<)<<(?!<)-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2[^\n]*)\n"
                        r".*?(?:^[ \t]*\3[ \t]*$|\Z)", re.S | re.M)
# A token made only of these ends a sed call's operands (&&, ;, |, a redirect, a subshell).
SHELL_STOP_CHARS = "();<>|&"

# Path fragments that mark a project handling sensitive personal data: its transcripts are
# never opened. Configured, comma-separated, in $CLAUDE_SENSITIVE_PROJECT_MARKERS.
SENSITIVE_MARKERS = tuple(m.strip().lower() for m in
                          os.environ.get("CLAUDE_SENSITIVE_PROJECT_MARKERS", "").split(",")
                          if m.strip())
BLOCK = 65536
MAX_BACK_BYTES = 64 * 1024 * 1024   # a turn larger than this is not classified (nothing logged)


def is_sensitive(path):
    low = str(path or "").lower()
    return any(m in low for m in SENSITIVE_MARKERS)


# ------------------------------------------------------------------ transcript structure

def parse_line(raw):
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        raw = raw.strip()
        if not raw:
            return None
        o = json.loads(raw)
        return o if isinstance(o, dict) else None
    except Exception:  # noqa: BLE001 -- a partial or corrupt line is skipped
        return None


def _content(o):
    msg = o.get("message")
    return msg.get("content") if isinstance(msg, dict) else None


def is_genuine_user(o):
    """A user message that starts a new turn (see the module docstring)."""
    if not isinstance(o, dict) or o.get("type") != "user":
        return False
    if o.get("isMeta") or o.get("isSidechain") or o.get("isCompactSummary"):
        return False
    origin = o.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return False
    content = _content(o)
    if isinstance(content, str):
        return True
    if isinstance(content, list):
        kinds = [b.get("type") for b in content if isinstance(b, dict)]
        if "tool_result" in kinds:
            return False
        return "text" in kinds or "image" in kinds
    return False


def tool_record(block):
    """The in-memory facts classify() needs about one tool_use block. Never logged."""
    name = str(block.get("name") or "")
    inp = block.get("input") if isinstance(block.get("input"), dict) else {}
    path = inp.get("file_path") or inp.get("notebook_path")
    command = inp.get("command") if isinstance(inp.get("command"), str) else None
    actions = []
    if isinstance(inp.get("action"), str):
        actions.append(inp["action"])
    if isinstance(inp.get("actions"), list):
        for a in inp["actions"]:
            if not isinstance(a, dict):
                continue
            ai = a.get("input") if isinstance(a.get("input"), dict) else {}
            if isinstance(ai.get("action"), str):
                actions.append(ai["action"])
            an = str(a.get("name") or "")
            if any(m in an for m in VISUAL_NAME_MARKERS):
                actions.append("screenshot")
    return {"name": name, "path": path if isinstance(path, str) else None,
            "command": command, "actions": actions}


def digest_window(numbered):
    """numbered: [(lineno, obj)] in file order, the lines after the last genuine user line.

    Returns (final_text, tools, final_lineno, final_ts, n_assistant): the text of the LAST
    main-thread assistant message (its jsonl lines share message.id), every main-thread
    tool_use in order, the line of that message's last text block, its timestamp, and the
    number of main-thread assistant lines (0 means no turn happened here)."""
    tools = []
    final_id = object()
    final_parts = []
    final_lineno = None
    final_ts = None
    n_assistant = 0
    for lineno, o in numbered:
        if o.get("type") != "assistant" or o.get("isSidechain"):
            continue
        n_assistant += 1
        msg = o.get("message") if isinstance(o.get("message"), dict) else {}
        mid = msg.get("id") or ("line-%s" % lineno)
        if mid != final_id:
            final_id = mid
            final_parts = []
            final_lineno = lineno
        final_ts = o.get("timestamp") or final_ts
        content = msg.get("content")
        if isinstance(content, str):
            final_parts.append(content)
            final_lineno = lineno
            continue
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and isinstance(b.get("text"), str):
                final_parts.append(b["text"])
                final_lineno = lineno
            elif b.get("type") == "tool_use":
                tools.append(tool_record(b))
    return "\n".join(final_parts), tools, final_lineno, final_ts, n_assistant


# ------------------------------------------------------------------ the classifier

def _is_edit(t):
    if t["name"] in EDIT_TOOLS:
        return True
    return t["name"] in SHELL_TOOLS and bool(t["command"]) and bool(SED_INPLACE_RE.search(t["command"]))


def _sed_targets(rest):
    """The FILE operands of one in-place sed call; `rest` is the command text from `sed` on.

    Operands end at the first newline or at a token made only of SHELL_STOP_CHARS (&&, ;, |,
    a redirect, a subshell). The script (the first non-option operand, unless -e/-f or
    --expression/--file gave one) is not a file. Returns None when the call cannot be parsed
    (an unbalanced quote): callers treat that as UNKNOWN, never as a UI edit and never as a
    record-only edit."""
    rest = rest.replace("\r", "").replace("\\\n", " ").split("\n", 1)[0]
    try:
        lex = shlex.shlex(rest, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        toks = list(lex)
    except ValueError:
        return None
    if not toks or toks[0] != "sed":
        return None
    files = []
    have_script = False
    want = None              # "script" | "skip": the previous option takes this token as its argument
    opts_done = False
    for tok in toks[1:]:
        if tok and all(c in SHELL_STOP_CHARS for c in tok):
            break
        if want:
            have_script = have_script or want == "script"
            want = None
            continue
        if not opts_done and tok == "--":
            opts_done = True
            continue
        if not opts_done and tok.startswith("--"):
            name = tok[2:].split("=", 1)[0]
            if name in ("expression", "file"):
                if "=" in tok:
                    have_script = True
                else:
                    want = "script"
            elif name == "line-length" and "=" not in tok:
                want = "skip"
            continue
        if not opts_done and tok.startswith("-") and len(tok) > 1:
            body = tok[1:]
            for j, ch in enumerate(body):
                if ch == "i":
                    break                    # the rest of the cluster is a backup suffix
                if ch in "efl":
                    if body[j + 1:]:
                        have_script = have_script or ch != "l"
                    else:
                        want = "skip" if ch == "l" else "script"
                    break
            continue
        if not have_script:
            have_script = True               # the first operand is the script
            continue
        files.append(tok)
    return files


def _shell_targets(command):
    """Every file operand of every in-place sed in a shell command (heredoc bodies removed),
    or None when there is none or any one call yields no parseable operand."""
    text = HEREDOC_RE.sub(lambda m: m.group(1) + "\n", command or "")
    out = []
    found = False
    for m in SED_INPLACE_RE.finditer(text):
        found = True
        files = _sed_targets(text[m.start():])
        if not files:
            return None
        out.extend(files)
    return out if found else None


def _edit_paths(t):
    """The paths an edit writes: input.file_path for the edit tools, the sed operands for a
    shell in-place edit. None when unknown."""
    if t["name"] in EDIT_TOOLS:
        return [t["path"]] if t["path"] else None
    return _shell_targets(t["command"])


def _is_scratch(path):
    """A `scratchpad` path segment, or a path under AppData/Local/Temp (either slash, any case)."""
    seg = [s for s in re.split(r"[\\/]+", str(path or "").lower()) if s]
    if "scratchpad" in seg:
        return True
    return any(seg[i:i + 3] == ["appdata", "local", "temp"] for i in range(len(seg) - 3))


def _is_record_edit(t):
    """An edit that cannot invalidate a check: every path it writes is a .md/.txt record or a
    scratch path. An edit whose paths are unknown is NOT one (it may have touched code)."""
    paths = _edit_paths(t)
    return bool(paths) and all(p.lower().endswith(RECORD_EXTS) or _is_scratch(p) for p in paths)


def _is_ui_edit(t):
    if not _is_edit(t):
        return False
    paths = _edit_paths(t)
    return bool(paths) and any(p.lower().endswith(UI_EXTS) and not _is_scratch(p) for p in paths)


def _is_visual(t):
    low = t["name"].lower()
    if any(m in low for m in VISUAL_NAME_MARKERS):
        return True
    if t["path"] and t["path"].lower().endswith(IMAGE_EXTS) and not _is_edit(t):
        return True                          # opening a screenshot file is a look; writing one is not
    return any(a in SCREENSHOT_ACTIONS for a in t["actions"])


def _is_check(t):
    if _is_edit(t):
        return False
    return (t["name"] in SHELL_TOOLS or t["name"] in READ_TOOLS
            or t["name"] in DELEGATE_TOOLS or _is_visual(t))


def classify(final_text, tools):
    """THE classifier, shared by hook mode and --replay. Returns [(card, action), ...]."""
    text = final_text if isinstance(final_text, str) else ""
    accepted = bool(NOT_VISUAL_RE.search(text))
    local_link = bool(LOCAL_LINK_RE.search(text))
    if not CLAIM_RE.search(NOT_VISUAL_RE.sub(" ", text)):
        return []
    last_edit = -1
    last_ui_edit = -1
    for i, t in enumerate(tools):
        if _is_edit(t):
            if not _is_record_edit(t):
                last_edit = i              # a .md/.txt record or scratch edit cannot invalidate a check
            if _is_ui_edit(t):
                last_ui_edit = i
    after = tools[last_edit + 1:]
    if last_edit < 0:
        # No edit (or only record/scratch edits): the claim is about prior state, not a candidate.
        out = [("claim", "no-edit")]
    else:
        out = [("claim", "evidenced" if any(_is_check(t) for t in after) else "unevidenced")]
    if last_ui_edit >= 0:
        # Keyed on the last UI-FILE edit: a later .md/.py edit does not un-take a screenshot.
        if any(_is_visual(t) for t in tools[last_ui_edit + 1:]):
            out.append(("visual-claim", "evidenced"))
        elif local_link:
            out.append(("visual-claim", "accepted-local-link"))
        elif accepted:
            out.append(("visual-claim", "accepted-not-visually-verified"))
        else:
            out.append(("visual-claim", "unevidenced"))
    return out


# ------------------------------------------------------------------ hook mode

def read_window_backward(path, block=BLOCK, cap=MAX_BACK_BYTES):
    """The objects after the last genuine user line, in file order, read from the END in
    blocks. The whole file when no genuine user line exists. None past the byte cap."""
    collected = []
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        pos = fh.tell()
        carry = b""
        read = 0
        while pos > 0:
            n = min(block, pos)
            pos -= n
            fh.seek(pos)
            chunk = fh.read(n) + carry
            read += n
            parts = chunk.split(b"\n")
            carry = parts[0]
            for raw in reversed(parts[1:]):
                o = parse_line(raw)
                if o is None:
                    continue
                if is_genuine_user(o):
                    collected.reverse()
                    return collected
                collected.append(o)
            if read > cap:
                return None
        o = parse_line(carry)
        if o is not None and not is_genuine_user(o):
            collected.append(o)
    collected.reverse()
    return collected


def hook_main():
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        p = json.loads(raw) if raw.strip() else None
        if not isinstance(p, dict) or p.get("hook_event_name") != "Stop":
            return 0
        if p.get("stop_hook_active"):
            return 0
        cwd = str(p.get("cwd") or "")
        tp = p.get("transcript_path")
        if not isinstance(tp, str) or not tp:
            return 0
        if is_sensitive(cwd) or is_sensitive(tp):
            return 0                     # sensitive project: the transcript is never opened
        window = read_window_backward(tp)
        if window is None:
            return 0
        final_text, tools, _line, _ts, _n = digest_window(list(enumerate(window, 1)))
        lam = p.get("last_assistant_message")
        if isinstance(lam, str) and lam.strip():
            final_text = lam
        verdicts = classify(final_text, tools)
        if not verdicts:
            return 0
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
        for card, action in verdicts:
            hooklib.rule_event(p.get("session_id"), cwd, HOOK, card, action, None)
    except Exception:  # noqa: BLE001 -- observational hook, never in the way
        pass
    return 0


# ------------------------------------------------------------------ replay mode

def parse_ts(s):
    if not isinstance(s, str) or len(s) < 19:
        return None
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def parse_until(s):
    if not s:
        return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    dt = parse_ts(s if len(s) >= 19 else s + "T00:00:00Z")
    if dt is None:
        raise SystemExit("bad --until: %r" % s)
    return dt


def iter_turns(path):
    """Yield [(lineno, obj)] windows: the lines after each genuine user line (and before the
    first one), in file order."""
    cur = []
    with open(path, "rb") as fh:
        for lineno, raw in enumerate(fh, 1):
            o = parse_line(raw)
            if o is None:
                continue
            if is_genuine_user(o):
                if cur:
                    yield cur
                cur = []
                continue
            cur.append((lineno, o))
    if cur:
        yield cur


def main_transcripts(root):
    """(slug, path) for every <root>/<slug>/<session>.jsonl, and the sensitive ones skipped."""
    found, skipped = [], []
    try:
        slugs = sorted(os.listdir(root))
    except OSError:
        return found, skipped
    for slug in slugs:
        d = os.path.join(root, slug)
        if not os.path.isdir(d):
            continue
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for fn in names:
            p = os.path.join(d, fn)
            if not fn.endswith(".jsonl") or not os.path.isfile(p):
                continue
            if is_sensitive(p):
                skipped.append((slug, p))   # named, never opened
                continue
            found.append((slug, p))
    return found, skipped


def fmt(n, den):
    return "UNKNOWN" if not den else str(n)


def replay_main(args):
    until = parse_until(args.until)
    start = until - datetime.timedelta(days=args.days)
    files, skipped = main_transcripts(args.projects_root)
    counts = {}
    per = {}
    refs = []
    turns = by_mtime = unreadable = 0
    for slug, path in files:
        try:
            if os.path.getmtime(path) < start.timestamp():
                by_mtime += 1
                continue
        except OSError:
            pass
        row = per.setdefault(slug, {"turns": 0})
        try:
            for window in iter_turns(path):
                final_text, tools, final_line, final_ts, n_assistant = digest_window(window)
                if not n_assistant:
                    continue
                t = parse_ts(final_ts)
                if t is None or not (start <= t < until):
                    continue
                turns += 1
                row["turns"] += 1
                for card, action in classify(final_text, tools):
                    counts[(card, action)] = counts.get((card, action), 0) + 1
                    row[(card, action)] = row.get((card, action), 0) + 1
                    if action == "unevidenced":
                        refs.append((path, final_line, card))
        except OSError:
            unreadable += 1
    per = {k: v for k, v in per.items() if v["turns"]}

    def c(card, action, src=counts):
        return src.get((card, action), 0)

    w = sys.stdout.write
    w("claims-stop-log replay: period [%s, %s) UTC, root %s\n"
      % (start.strftime("%Y-%m-%dT%H:%M:%SZ"), until.strftime("%Y-%m-%dT%H:%M:%SZ"),
         args.projects_root))
    w("turns scanned: %s\n" % (turns if turns else "UNKNOWN"))
    w("files: %d main transcript(s) found, %d skipped by mtime, %d unreadable\n"
      % (len(files), by_mtime, unreadable))
    if skipped:
        slugs = sorted(set(s for s, _ in skipped))
        w("skipped sensitive (not opened): %d file(s) in %s\n" % (len(skipped), ", ".join(slugs)))
    else:
        w("skipped sensitive (not opened): 0 file(s)\n")
    if turns:
        ce, cu = c("claim", "evidenced"), c("claim", "unevidenced")
        # no-edit turns are counted (the denominator stays visible) but are not candidates,
        # so the unevidenced share is over the edit-window claim turns only.
        w("claim turns: evidenced %d  unevidenced %d  no-edit %d  (unevidenced share %s of %d "
          "edit-window claim turns; no-edit excluded)\n"
          % (ce, cu, c("claim", "no-edit"),
             ("%.1f%%" % (100.0 * cu / (ce + cu))) if ce + cu else "UNKNOWN", ce + cu))
        w("visual-claim turns: evidenced %d  unevidenced %d  accepted %d  accepted-local-link %d\n"
          % (c("visual-claim", "evidenced"), c("visual-claim", "unevidenced"),
             c("visual-claim", "accepted-not-visually-verified"),
             c("visual-claim", "accepted-local-link")))
    else:
        w("claim turns: UNKNOWN (0 turns scanned)\n")
        w("visual-claim turns: UNKNOWN (0 turns scanned)\n")
    w("per project (claim evidenced/unevidenced, visual evidenced/unevidenced/accepted, "
      "then claim no-edit and visual accepted-local-link):\n")
    for slug in sorted(per):
        r = per[slug]
        w("  %s  turns %d  claim %d/%d  visual %d/%d/%d  no-edit %d  local-link %d\n"
          % (slug, r["turns"], c("claim", "evidenced", r), c("claim", "unevidenced", r),
             c("visual-claim", "evidenced", r), c("visual-claim", "unevidenced", r),
             c("visual-claim", "accepted-not-visually-verified", r), c("claim", "no-edit", r),
             c("visual-claim", "accepted-local-link", r)))
    if args.sample:
        pick = random.Random(args.seed).sample(refs, min(args.sample, len(refs)))
        w("sample: %d of %d unevidenced ref(s), for a hand check:\n" % (len(pick), len(refs)))
        for path, line, card in sorted(pick):
            w("  %s:%s  [%s]\n" % (path, line, card))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        return hook_main()
    ap = argparse.ArgumentParser(description="claims-stop-log: log-only Stop hook / offline replay")
    ap.add_argument("--replay", action="store_true", help="offline replay over transcripts")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--until", help="period end, ISO-8601 (default: now, UTC)")
    ap.add_argument("--sample", type=int, default=0, help="print K random unevidenced refs")
    ap.add_argument("--seed", type=int, default=1, help="--sample seed (default 1)")
    args = ap.parse_args(argv)
    if not args.replay:
        ap.error("the only flagged mode is --replay; with no arguments this is the Stop hook")
    return replay_main(args)


if __name__ == "__main__":
    sys.exit(main())
