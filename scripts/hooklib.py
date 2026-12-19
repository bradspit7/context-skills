"""hooklib.py -- shared parsing for the Claude Code hooks installed flat in ~/.claude/.

A PURE LIBRARY: importing it does nothing but define names. No entry point, no I/O at
import time, no stdout reconfigure. Hooks import it from their own directory
(the installer copies these scripts flat into ~/.claude/, so the
script's directory is sys.path[0] for every hook). A hook that imports it must FAIL OPEN
when it is missing -- a half-run bootstrap must never turn a guard bug into a wedge.

Two families of helpers:

  1. SHELL COMMAND PARSING -- `executable_text()` and the git matchers, moved UNCHANGED
     from central-git-guard.py so the git guard and the reflection nudge read a command
     the same way. The nudge's old reading was a raw substring test: `echo "git commit"`
     counted as a commit and `git -C "<path>" commit` did not. GIT_TREE_SYNC_RE /
     git_tree_sync() were added later for the nudge: the files a HEAD-moving git call
     changes (pull, merge, checkout, ...) are not the session's edits.

  2. TRANSCRIPT READING -- the session's transcript files (main + subagent + workflow
     agent), complete-line streaming with a resumable byte offset, and pairing each
     tool_use with its tool_result BY ID ACROSS LINES. Idioms follow
     transcript-mining/baseline-metrics.py (classify_path, the pending-by-id pairing,
     `is_error is True`).

  3. COMMAND STRUCTURE (U3) -- a small shell lexer (`split_commands`), the repository
     each git call actually runs in (`git_calls` / `resolve_git_calls`: `-C`,
     `--git-dir`, `--work-tree`, a `cd <path> &&` earlier in the same command), the
     linked-worktree probe, the metadata-only rule-event log, and the central-checkout
     git verdict shared by central-git-guard.py and bash-guard.py.

ASCII-only (project hook rule).
"""
import json
import os
import posixpath
import re
import socket
import subprocess
import time

# --------------------------------------------------------------------------- #
# 1. Shell command parsing (moved verbatim from central-git-guard.py)
# --------------------------------------------------------------------------- #

# -c/-C args may be quoted paths WITH SPACES ("C:/My Projects/..."), so the
# option-arg alternation must accept quoted strings, not just \S+ (caught RED
# by the committed suite's -C-with-forward-slashes case).
_OPT = r"(?:-[cC]\s+(?:\"[^\"]*\"|'[^']*'|\S+)\s+)*"
GIT_COMMIT_RE = re.compile(r"\bgit\s+" + _OPT + r"commit\b", re.IGNORECASE)
GIT_SWITCH_RE = re.compile(r"\bgit\s+" + _OPT + r"switch\b", re.IGNORECASE)
GIT_CHECKOUT_RE = re.compile(r"\bgit\s+" + _OPT + r"checkout\b", re.IGNORECASE)

# git subcommands that move HEAD or set the working tree to a state that already exists
# (another commit, the index, a stash, a remote). The files they change were not written
# in the session, so the harness's working-tree diff around such a call is not an edit:
# a /device-sync `git pull` that fast-forwarded 114 files fired "edits (114 successful
# file edits)" (session 4af1c4bb, 2026-09-23). `git apply` is not here -- it writes a
# patch the session authored. Whole subcommand names only, so `git merge-base` is not a
# merge.
GIT_TREE_SYNC_RE = re.compile(
    r"\bgit\s+" + _OPT + r"(?:pull|merge|checkout|switch|reset|rebase|stash|cherry-pick"
    r"|revert|restore|clone)(?![\w-])", re.IGNORECASE)


def git_tree_sync(command):
    """True when the command RUNS one of the GIT_TREE_SYNC_RE subcommands. Matched on
    executable_text, so `echo "git pull"` or a heredoc body naming one is data."""
    return bool(GIT_TREE_SYNC_RE.search(executable_text(command)))


# `(?<!<)` and `(?!<)` keep a `<<<word` here-STRING out: read as a heredoc it has no
# terminator, and the unterminated fallback below then treats every later line as data,
# so a git call on the next line vanished (found while building U3's resolver).
HEREDOC_RE = re.compile(r"(?<!<)<<(?!<)(?P<dash>-?)\s*(?P<q>['\"]?)(?P<word>\w+)(?P=q)")


QUOTED_RE = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", re.DOTALL)
SUBST_RE = re.compile(r"\$\([^)]*\)|`[^`]*`", re.DOTALL)


def executable_text(command):
    """The part of the command that can EXECUTE anything. Everything else is DATA,
    and a guard that matches data reports on prose rather than on a command.

    Two data channels, both measured against this very guard:

    1. Heredoc bodies -- everything after a heredoc introducer is fed to stdin.
       Blocked a `python - <<'EOF'` heredoc WRITING DOCUMENTATION about a bare
       commit, minutes after the guard went live (2026-08-08): the G#443
       needle-supplier trap with the guard itself as the victim.

    2. QUOTED STRINGS -- a git command inside quotes cannot execute; it is an
       argument. Blocked a read-only `grep -n 'git add|git commit' <files>`
       TWICE in one session (2026-09-07) while auditing the commit templates
       this guard exists to enforce -- i.e. the search for the defect was
       mistaken for the defect. Same disease as G#425 (`git show --name-only`
       emitting the commit MESSAGE beside the paths, so a leak check greps
       prose): fix the STREAM, never the pattern.

    Command substitution inside a quoted span IS executable, so such a span is
    left INTACT -- `git commit` inside "$(...)" or backticks must still be caught.

    A substitution-free span collapses to a PLACEHOLDER TOKEN, never to nothing:
    `git -C "<path>" commit` must stay detectable, and deleting the path leaves
    `git -C   commit`, where the option pattern's `\\S+` swallows `commit` itself
    and the match silently disappears. The committed guard suite caught exactly
    that when this strip was first written as a deletion."""
    return QUOTED_RE.sub(_collapse_quoted, strip_heredoc_bodies(command))


def _collapse_quoted(match):
    span = match.group(0)
    return span if SUBST_RE.search(span) else "QUOTEDARG"


def strip_heredoc_bodies(command):
    """Remove heredoc BODIES only -- never the rest of the command (G#842).

    v1 truncated at the first heredoc INTRODUCER (`command[:m.start()]`), which
    deletes through the terminator and takes everything after it with the body.
    That is wrong in BOTH directions, and the two were measured together:

      * it removes the ` -- <pathspec>` that follows a heredoc-composed message,
        so `git commit -m "$(cat <<'EOF' ... EOF)" -- <paths>` -- fully
        compliant -- was REFUSED. Stripping is safe for evidence of a violation
        and unsafe for evidence of COMPLIANCE, because removing the former only
        under-reports while removing the latter MANUFACTURES a finding. And
        because the refusal is the safe direction nothing ever went red; it just
        trained the operator toward `CU_GUARD_ALLOW=1`, whose cheapest use
        disables the very protection the guard exists to provide (G#385's
        attractive nuisance).

      * it also removed any git CHAINED AFTER the heredoc, so
        `python - <<'EOF' ... EOF` followed by a bare `git commit` was ALLOWED
        outright -- a fail-OPEN on the G#95 sweep class this guard exists to
        block. That direction had no test arm and was found by probing the
        strip rather than by reading it.

    So the body between the introducer's newline and the terminator line is what
    gets dropped; the introducer's own line (which carries real command text,
    e.g. `cat <<'EOF' | tee x`) and everything from the terminator onward are
    kept. An UNTERMINATED heredoc falls back to v1's conservative truncation:
    with no terminator there is no way to know where the body ends, and treating
    the remainder as data is the direction that cannot manufacture a finding.
    """
    out = []
    pos = 0
    while True:
        m = HEREDOC_RE.search(command, pos)
        if m is None:
            out.append(command[pos:])
            break
        nl = command.find("\n", m.end())
        if nl == -1:
            # Introducer with no following line: there is no body to strip.
            out.append(command[pos:])
            break
        out.append(command[pos:nl + 1])
        term = _heredoc_terminator(command, m, nl + 1)
        if term is None:
            break  # unterminated: remainder treated as body (see docstring)
        pos = term.start()
    return "".join(out)


def _heredoc_terminator(command, m, start):
    """The terminator line of heredoc introducer `m`, searched from `start`, or None."""
    word = re.escape(m.group("word"))
    # `<<-` permits a tab-indented terminator; plain `<<` does not.
    pat = r"^[ \t]*" + word + r"[ \t]*$" if m.group("dash") else r"^" + word + r"[ \t]*$"
    return re.compile(pat, re.MULTILINE).search(command, start)


def heredoc_bodies(command):
    """[(delimiter_quoted, body)] for each heredoc, found exactly as strip_heredoc_bodies
    finds them (same introducer regex, same terminator rule). An unterminated heredoc's
    body runs to the end of the command."""
    out = []
    pos = 0
    while True:
        m = HEREDOC_RE.search(command or "", pos)
        if m is None:
            return out
        nl = command.find("\n", m.end())
        if nl == -1:
            return out
        term = _heredoc_terminator(command, m, nl + 1)
        out.append((bool(m.group("q")), command[nl + 1:term.start() if term else len(command)]))
        if term is None:
            return out
        pos = term.end()


_HD_DELIM_RE = re.compile(r"(['\"]?)([^\s'\";&|<>()]+)\1")
_COMMENT_AFTER = " \t\n;&|("


def _hd_terminator(src, j, delim, dash):
    """Start index of the terminator line of a heredoc whose body starts at j, or None.
    The scanner's own rule (_Scanner._skip_heredocs), so both agree on where a body ends."""
    n = len(src)
    while j < n:
        k = src.find("\n", j)
        line = src[j:] if k < 0 else src[j:k]
        line = line.rstrip("\r")
        if (line.lstrip("\t") if dash else line).rstrip(" \t") == delim:
            return j
        if k < 0:
            return None
        j = k + 1
    return None


def _arith_position(src, i):
    """True when a `((` at i is in command position: at the start, after an operator, or
    after a reserved word that takes a command (if, while, do ...)."""
    j = i - 1
    while j >= 0 and src[j] in " \t":
        j -= 1
    if j < 0 or src[j] in ";&|(\n":
        return True
    k = j
    while k >= 0 and src[k] not in " \t\n;&|(":
        k -= 1
    return src[k + 1:j + 1] in _ARITH_OK


def _heredoc_walk(command):
    """(stripped, segments): bash `command` with every heredoc BODY removed, and the map
    from stripped offsets back to the original ([(stripped_start, original_start, length)]).

    Introducers are found by a walk that knows quotes, $( ), backticks, comments and
    arithmetic, so `"a << b"`, `$((1<<2))` and `((x = 1<<3))` are not heredocs (fleet pri-8:
    HEREDOC_RE read each as one and dropped every git call on the lines after it). A body
    starts after the newline that ends its introducer's line -- which may sit inside a
    `"$(cat <<'EOF'` -- and runs to its terminator line, which is kept so the scanner can
    skip it. Several introducers on one line are skipped in order. An UNTERMINATED heredoc
    makes the rest of the command data, as strip_heredoc_bodies does."""
    src = command or ""
    n = len(src)
    out = []
    segs = []
    size = 0
    copy = 0
    pending = []
    stack = [["code", 0]]           # frames: [kind, open parens]; code, sub ($( ), bt, dq
    i = 0

    def emit(a, b):
        nonlocal size
        if b > a:
            segs.append((size, a, b - a))
            out.append(src[a:b])
            size += b - a

    while i < n:
        c = src[i]
        kind = stack[-1][0]
        if c == "\\":
            i += 2
            continue
        if kind == "dq":
            if c == '"':
                stack.pop()
                i += 1
            elif src.startswith("$((", i):
                k = _match_paren(src, i + 2, n)
                i = n if k < 0 else k + 1
            elif src.startswith("$(", i):
                stack.append(["sub", 0])
                i += 2
            elif c == "`":
                stack.append(["bt", 0])
                i += 1
            else:
                i += 1
            continue
        if c == "\n":
            if not pending:
                i += 1
                continue
            emit(copy, i + 1)
            j = i + 1
            for delim, dash in pending:
                t = _hd_terminator(src, j, delim, dash)
                if t is None:
                    return "".join(out), segs
                k = src.find("\n", t)
                end = n if k < 0 else k + 1
                emit(t, end)
                j = end
            pending = []
            copy = i = j
            continue
        if c == "'":
            k = src.find("'", i + 1)
            if k < 0:
                break
            i = k + 1
            continue
        if c == '"':
            stack.append(["dq", 0])
            i += 1
            continue
        if src.startswith("$((", i):
            k = _match_paren(src, i + 2, n)
            i = n if k < 0 else k + 1
            continue
        if src.startswith("$(", i):
            stack.append(["sub", 0])
            i += 2
            continue
        if c == "`":
            if kind == "bt":
                stack.pop()
            else:
                stack.append(["bt", 0])
            i += 1
            continue
        if src.startswith("$'", i):
            k = i + 2
            while k < n and src[k] != "'":
                k += 2 if src[k] == "\\" else 1
            i = k + 1
            continue
        if c == "(":
            if src.startswith("((", i) and _arith_position(src, i):
                k = _match_paren(src, i + 1, n)
                i = n if k < 0 else k + 1
                continue
            stack[-1][1] += 1
            i += 1
            continue
        if c == ")":
            if stack[-1][1] > 0:
                stack[-1][1] -= 1
            elif kind == "sub":
                stack.pop()
            i += 1
            continue
        if c == "#" and (i == 0 or src[i - 1] in _COMMENT_AFTER):
            k = src.find("\n", i)
            i = n if k < 0 else k
            continue
        if src.startswith("<<<", i):
            i += 3
            continue
        if src.startswith("<<", i):
            j = i + 2
            dash = src.startswith("-", j)
            if dash:
                j += 1
            while j < n and src[j] in " \t":
                j += 1
            m = _HD_DELIM_RE.match(src, j)
            if m:
                pending.append((m.group(2), dash))
                i = m.end()
            else:
                i = j
            continue
        i += 1
    emit(copy, n)
    return "".join(out), segs


def heredoc_segments(command, tool=None):
    """The stripped-to-original offset map split_commands' Word offsets need (see
    _heredoc_walk); PowerShell has no heredocs, so its map is the identity."""
    if tool == "PowerShell":
        return [(0, 0, len(command or ""))]
    return _heredoc_walk(command)[1]


def original_offset(segments, p):
    """The original-command offset of stripped offset `p`, or None when it maps nowhere."""
    for s, o, n in segments:
        if s <= p < s + n:
            return o + (p - s)
    return None


# --------------------------------------------------------------------------- #
# 2. Transcript reading
# --------------------------------------------------------------------------- #

READ_CHUNK = 1 << 20


def session_transcripts(transcript_path):
    """Every transcript file of ONE session: the main file first, then its subagents.

    Layout (baseline-metrics.py classify_path):
      <slug>/<session>.jsonl                                   main
      <slug>/<session>/subagents/*.jsonl                       Task agents
      <slug>/<session>/subagents/workflows/<wf>/*.jsonl        Workflow agents
    `journal.jsonl` is a workflow journal, not a transcript, and is skipped; so is
    every non-.jsonl sibling (agent-*.meta.json). Any other .jsonl name is kept --
    a file that is not a transcript simply carries no tool blocks, while a renamed
    transcript silently dropped would hide work.
    Returns absolute paths; a missing main file yields [].
    """
    main = os.path.abspath(str(transcript_path))
    if not os.path.isfile(main):
        return []
    out = [main]
    sub = os.path.join(os.path.splitext(main)[0], "subagents")
    out.extend(_jsonl_in(sub))
    wf_root = os.path.join(sub, "workflows")
    if os.path.isdir(wf_root):
        try:
            wfs = sorted(os.listdir(wf_root))
        except OSError:
            wfs = []
        for wf in wfs:
            out.extend(_jsonl_in(os.path.join(wf_root, wf)))
    return out


def _jsonl_in(d):
    if not os.path.isdir(d):
        return []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return []
    return [os.path.join(d, n) for n in names
            if n.endswith(".jsonl") and n != "journal.jsonl"
            and os.path.isfile(os.path.join(d, n))]


def iter_complete_lines(path, offset=0):
    """Yield (line_bytes, end_offset) for every COMPLETE line from byte `offset`.

    A trailing line with no newline is still being written (background and workflow
    agents append while a hook runs), so it is NOT yielded and the offset never moves
    past it -- the next read picks it up whole. `end_offset` is the byte just after the
    line's newline, i.e. the offset to resume from. A trailing CR is stripped.
    """
    with open(path, "rb") as fh:
        fh.seek(offset)
        pos = offset
        carry = b""
        while True:
            buf = fh.read(READ_CHUNK)
            if not buf:
                return
            if carry:
                buf = carry + buf
            start = 0
            while True:
                nl = buf.find(b"\n", start)
                if nl == -1:
                    break
                line = buf[start:nl]
                pos += nl + 1 - start
                start = nl + 1
                if line.endswith(b"\r"):
                    line = line[:-1]
                yield line, pos
            carry = buf[start:]


def parse_event(line):
    """One JSONL line -> dict, or None when it does not parse to an object."""
    try:
        ev = json.loads(line)
    except (ValueError, UnicodeDecodeError):
        return None
    return ev if isinstance(ev, dict) else None


def _blocks(event, kind):
    if not isinstance(event, dict):
        return
    msg = event.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == kind:
                yield block


def tool_uses(event):
    """The tool_use blocks of one event (assistant line)."""
    return _blocks(event, "tool_use")


def tool_results(event):
    """The tool_result blocks of one event (user line)."""
    return _blocks(event, "tool_result")


def is_error(result):
    """True only when the result says `is_error: true`.

    ABSENCE OF THE KEY IS SUCCESS: Edit/Write successes carry no is_error key at all,
    while Bash successes carry an explicit false (measured). Testing truthiness of a
    default, or treating "absent" as "unknown", mis-reads every successful edit.
    """
    return isinstance(result, dict) and result.get("is_error") is True


def result_text(result):
    """The text of a tool_result: `content` is either a str or a list of text blocks."""
    c = result.get("content") if isinstance(result, dict) else None
    if isinstance(c, list):
        return " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return c if isinstance(c, str) else ""


def denial_kind(event):
    """`toolDenialKind` lives on the result EVENT, beside `message` -- never inside the
    tool_result block. Seen values: permission-rule (a hook or permission deny),
    user-rejected, automode-unavailable."""
    v = event.get("toolDenialKind") if isinstance(event, dict) else None
    return v if isinstance(v, str) and v else None


def bash_edit_count(event):
    """How many files a shell command wrote, per the harness's `bashEditDiff`.

    An INTERNAL harness field whose stability across CLI versions is unknown, so
    everything here is optional: any unexpected shape counts 0. Seen shapes: `files`
    (a list of {filePath, hunks}), `changedFiles` (a list), `moreFiles` (an int of
    files not listed). Counted as max(len(files) + moreFiles, len(changedFiles)).
    """
    tur = event.get("toolUseResult") if isinstance(event, dict) else None
    bed = tur.get("bashEditDiff") if isinstance(tur, dict) else None
    if not isinstance(bed, dict):
        return 0
    files = bed.get("files")
    listed = len(files) if isinstance(files, list) else 0
    more = bed.get("moreFiles")
    if not isinstance(more, int) or isinstance(more, bool) or more < 0:
        more = 0
    changed = bed.get("changedFiles")
    changed_n = len(changed) if isinstance(changed, list) else 0
    return max(listed + more, changed_n)


def background_task_id(event):
    """The `backgroundTaskId` of a shell LAUNCH result, or None.

    A background shell call's tool_result is written when it is LAUNCHED (is_error
    false, "running in background") and says nothing about how it ends; the outcome
    arrives later in a task-notification. The harness puts this id on the result
    event's toolUseResult for `run_in_background` calls AND for calls it backgrounded
    on its own (measured: 12 of 326 carried no run_in_background in their input).
    Subagent transcripts carry no toolUseResult, so callers also check the input flag.
    """
    tur = event.get("toolUseResult") if isinstance(event, dict) else None
    bid = tur.get("backgroundTaskId") if isinstance(tur, dict) else None
    return bid if isinstance(bid, str) and bid else None


_NOTE_OPEN = "<task-notification>"
_NOTE_BLOCK_RE = re.compile(r"<task-notification>(.*?)</task-notification>", re.DOTALL)
_NOTE_TID_RE = re.compile(r"<tool-use-id>\s*([^<\s]+)\s*</tool-use-id>")
_NOTE_STATUS_RE = re.compile(r"<status>\s*([A-Za-z_-]+)\s*</status>")


def task_notifications(event):
    """[(tool_use_id, status)] for every task-notification this event DELIVERS.

    The harness writes one notification through up to three carriers, and reads of one
    tool_use_id must be deduplicated by the caller (resolve on first sight):
      queue-operation  {"type": "queue-operation", "operation": ..., "content": "<task-notification>..."}
      attachment       {"type": "attachment", "attachment": {"type": "queued_command", "prompt": "..."}}
      user message     {"type": "user", "message": {"content": "<task-notification>..."}}  (a str)
    Only those carriers count, and only when the text STARTS with the notification: the
    same text inside a tool_result (a transcript that was read) or a tool_use input (a
    file being written) is DATA. The status is lower-cased; seen values are completed,
    failed, stopped and killed. A notification with no tool-use-id (an agent or workflow
    task) yields nothing.
    """
    if not isinstance(event, dict):
        return []
    typ = event.get("type")
    text = None
    if typ == "queue-operation":
        text = event.get("content")
    elif typ == "attachment":
        att = event.get("attachment")
        if isinstance(att, dict) and att.get("type") == "queued_command":
            text = att.get("prompt")
    elif typ == "user":
        msg = event.get("message")
        text = msg.get("content") if isinstance(msg, dict) else None
    if not isinstance(text, str) or not text.lstrip().startswith(_NOTE_OPEN):
        return []
    out = []
    for block in _NOTE_BLOCK_RE.findall(text):
        tid = _NOTE_TID_RE.search(block)
        status = _NOTE_STATUS_RE.search(block)
        if tid and status:
            out.append((tid.group(1), status.group(1).lower()))
    return out


class CallPairer(object):
    """Pair each tool_use with its tool_result BY ID, ACROSS LINES.

    Parallel tool_uses are written on separate lines and their results on later
    separate lines, so pairing by position is wrong; only the id links them.

    summarize(tool_use_block) -> a small JSON-serialisable value kept while the call is
    in flight (never the raw input, which may be large or sensitive). `pending` is a
    plain dict {tool_use_id: summary}, so a caller can persist it and resume a pairing
    in a later process.
    feed(event) -> [(summary, tool_result_block, event), ...] for results it paired.
    """

    def __init__(self, summarize, pending=None):
        self.summarize = summarize
        self.pending = dict(pending or {})

    def feed(self, event):
        out = []
        for tu in tool_uses(event):
            tid = tu.get("id")
            if isinstance(tid, str) and tid:
                self.pending[tid] = self.summarize(tu)
        for tr in tool_results(event):
            tid = tr.get("tool_use_id")
            if isinstance(tid, str) and tid in self.pending:
                out.append((self.pending.pop(tid), tr, event))
        return out


def paired_calls(paths, summarize):
    """Stream `paths` in order and yield every paired (summary, result, event)."""
    pairer = CallPairer(summarize)
    for p in paths:
        try:
            for line, _end in iter_complete_lines(p, 0):
                ev = parse_event(line)
                if ev is not None:
                    for item in pairer.feed(ev):
                        yield item
        except OSError:
            continue


# --------------------------------------------------------------------------- #
# 3. Command structure (U3)
# --------------------------------------------------------------------------- #

class Word(object):
    """One shell word. `value` has quotes removed and escapes resolved (a substitution
    stays as written); `raw` is the source text; `quoted` is True when any part was
    quoted; start/end are offsets in the command's `source`."""
    __slots__ = ("value", "raw", "quoted", "start", "end")

    def __init__(self, value, raw, quoted, start, end):
        self.value = value
        self.raw = raw
        self.quoted = quoted
        self.start = start
        self.end = end

    def __repr__(self):
        return "Word(%r)" % (self.raw,)


class SimpleCommand(object):
    """One simple command: prefix NAME=value assignments, argument words (the command word
    first), and redirections [(op, Word or None)].

    sep_before / sep_after: the operator on each side ("", "&&", "||", "|", ";", "&",
    "\\n", "(" or ")"); depth: ( ) subshell depth; nested: True inside $( ), backticks or
    <( ); dir: the directory it runs in when that is knowable (a cd earlier in the same
    command moves it; None when a cd target cannot be resolved); source/start/end: its
    span in the heredoc-stripped command.

    scope: the shell instance it runs in, as a path of the subshells that enclose it -- one
    ("(", offset) per ( ) and one ("$", offset) per $( ), backtick or <( ) -- so sibling
    subshells at one depth differ and a command's shell inherits from every prefix of its
    scope; braces: how many { } groups enclose it in its own shell."""
    __slots__ = ("assigns", "words", "redirects", "sep_before", "sep_after", "depth",
                 "nested", "dir", "vars", "source", "start", "end", "scope", "braces")

    def __init__(self, source):
        self.assigns = []
        self.words = []
        self.redirects = []
        self.sep_before = ""
        self.sep_after = ""
        self.depth = 0
        self.nested = False
        self.dir = None
        self.vars = None            # {NAME: value or None} as the command starts
        self.source = source
        self.start = None
        self.end = None
        self.scope = ()
        self.braces = 0

    @property
    def text(self):
        if self.start is None:
            return ""
        return self.source[self.start:self.end]

    def __repr__(self):
        return "SimpleCommand(%r)" % (self.text,)


_ASSIGN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\[[^\]]*\])?\+?=")
# Words after which `((` still opens an arithmetic command.
_ARITH_OK = frozenset(("if", "elif", "while", "until", "then", "do", "else", "!"))
# PowerShell reads the typographic quotes as quotes (fleet pri-10).
_PS_SQUOTES = "\u2018\u2019"
_PS_DQUOTES = "\u201c\u201d"
_REDIR_OP_RE = re.compile(r"&>>|&>|<<-|<<<|<<|<>|>>|>\||>&|<&|>|<")
_DRIVE_ABS_RE = re.compile(r"[A-Za-z]:[\\/]")
_POSIX_DRIVE_RE = re.compile(r"^/([A-Za-z])(?=/|$)")


def _find_any(src, chars, j, hi):
    """Index of the first character of `chars` in src[j:hi], or -1."""
    while j < hi:
        if src[j] in chars:
            return j
        j += 1
    return -1


def _end_backtick(src, j, hi):
    """Index of the backtick closing one that opened just before j, or -1."""
    while j < hi:
        c = src[j]
        if c == "\\":
            j += 2
            continue
        if c == "`":
            return j
        j += 1
    return -1


def _end_double(src, j, hi):
    """src[j] is a double quote: index just after its closing quote, or -1."""
    j += 1
    while j < hi:
        c = src[j]
        if c == "\\":
            j += 2
            continue
        if c == '"':
            return j + 1
        if c == "$" and src.startswith("$(", j):
            k = _match_paren(src, j + 2, hi)
            if k < 0:
                return -1
            j = k + 1
            continue
        if c == "`":
            k = _end_backtick(src, j + 1, hi)
            j = j + 1 if k < 0 else k + 1
            continue
        j += 1
    return -1


def _match_paren(src, j, hi):
    """Index of the `)` closing an opening `(` that sits just before j, or -1.
    Quotes, backticks and escapes are skipped; nested parentheses are counted."""
    depth = 1
    while j < hi:
        c = src[j]
        if c == "\\":
            j += 2
            continue
        if c == "'":
            k = src.find("'", j + 1, hi)
            if k < 0:
                return -1
            j = k + 1
            continue
        if c == '"':
            k = _end_double(src, j, hi)
            if k < 0:
                return -1
            j = k
            continue
        if c == "`":
            k = _end_backtick(src, j + 1, hi)
            j = j + 1 if k < 0 else k + 1
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return -1


def _match_brace(src, j, hi):
    """Index of the `}` closing a `${` that sits just before j, or -1."""
    depth = 1
    while j < hi:
        c = src[j]
        if c == "\\":
            j += 2
            continue
        if c in "'\"":
            k = src.find(c, j + 1, hi)
            if k < 0:
                return -1
            j = k + 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return -1


class _Scanner(object):
    """The lexer behind split_commands(). Bash rules by default; `ps` switches the escape
    character to the PowerShell backtick (a backslash is then an ordinary character) and
    reads @'...'@ / @"..."@ here-strings as data."""

    def __init__(self, src, ps, out):
        self.src = src
        self.ps = ps
        self.out = out

    def scan(self, lo, hi, base_dir, nested, base_vars=None, base_scope=()):
        src = self.src
        self.dirs = [base_dir]
        self.var_stack = [dict(base_vars) if base_vars is not None else _base_vars()]
        self.scopes = [tuple(base_scope)]
        self.braces = 0
        self.depth = 0
        self.prev_sep = ""
        self.cmd = SimpleCommand(src)
        self.subs = []
        self.pending_hd = []
        self.expect = None          # a redirection operator waiting for its target word
        self.nested = nested
        self.wbuf = None            # value pieces of the word being read, or None
        self.wstart = 0
        self.wquoted = False
        i = lo
        ps = self.ps
        esc = "`" if ps else "\\"
        while i < hi:
            c = src[i]
            if c in " \t\r":
                self._end_word(i)
                i += 1
                continue
            if c == esc:
                if i + 1 < hi and src[i + 1] == "\n":
                    self._end_word(i)
                    i += 2
                    continue
                self._start(i)
                self.wbuf.append(src[i + 1] if i + 1 < hi else c)
                i += 2
                continue
            if c == "\n":
                self._end_word(i)
                self._finish("\n")
                i += 1
                if self.pending_hd:
                    i = self._skip_heredocs(i, hi)
                continue
            if c == "#" and self.wbuf is None:
                k = src.find("\n", i, hi)
                i = hi if k < 0 else k
                continue
            if ps and c == "@" and self.wbuf is None and src[i + 1:i + 2] in ("'", '"') \
                    and src[i + 2:i + 3] in ("\n", "\r"):
                closer = "\n" + src[i + 1] + "@"
                k = src.find(closer, i + 2, hi)
                self._start(i)
                self.wquoted = True
                if k < 0:
                    self.wbuf.append(src[i:hi])
                    i = hi
                else:
                    self.wbuf.append(src[i:k + 3])
                    i = k + 3
                continue
            if ps and c == "<" and self.wbuf is None and src.startswith("<#", i):
                k = src.find("#>", i + 2, hi)     # a PowerShell block comment (fleet pri-10)
                i = hi if k < 0 else k + 2
                continue
            if c == "'" or (ps and c in _PS_SQUOTES):
                self._start(i)
                self.wquoted = True
                k = _find_any(src, (_PS_SQUOTES + "'") if ps else "'", i + 1, hi)
                if k < 0:
                    self.wbuf.append(src[i + 1:hi])
                    i = hi
                else:
                    self.wbuf.append(src[i + 1:k])
                    i = k + 1
                continue
            if not ps and c == "$" and src.startswith("$'", i):
                self._start(i)
                self.wquoted = True
                k = i + 2
                while k < hi and src[k] != "'":
                    k += 2 if src[k] == "\\" else 1
                self.wbuf.append(src[i + 2:min(k, hi)])
                i = min(k + 1, hi)
                continue
            if c == '"' or (ps and c in _PS_DQUOTES):
                self._start(i)
                self.wquoted = True
                i = self._double(i, hi)
                continue
            if c == "$" and src.startswith("$(", i):
                self._start(i)
                k = _match_paren(src, i + 2, hi)
                if k < 0:
                    self.wbuf.append(src[i:hi])
                    i = hi
                    continue
                if not src.startswith("$((", i):
                    self.subs.append((i + 2, k))
                else:
                    self._record_subs(i + 3, k)
                self.wbuf.append(src[i:k + 1])
                i = k + 1
                continue
            if c == "$" and src.startswith("${", i):
                self._start(i)
                k = _match_brace(src, i + 2, hi)
                k = hi - 1 if k < 0 else k
                self.wbuf.append(src[i:k + 1])
                i = k + 1
                continue
            if c == "`" and not ps:
                k = _end_backtick(src, i + 1, hi)
                self._start(i)
                if k < 0:
                    self.wbuf.append(c)
                    i += 1
                else:
                    self.subs.append((i + 1, k))
                    self.wbuf.append(src[i:k + 1])
                    i = k + 1
                continue
            if c in "<>" and src.startswith("(", i + 1) and self.wbuf is None:
                k = _match_paren(src, i + 2, hi)
                self._start(i)
                if k < 0:
                    self.wbuf.append(src[i:hi])
                    i = hi
                else:
                    self.subs.append((i + 2, k))
                    self.wbuf.append(src[i:k + 1])
                    i = k + 1
                continue
            if src.startswith("&&", i) or src.startswith("||", i):
                self._end_word(i)
                self._finish(src[i:i + 2])
                i += 2
                continue
            if c in "<>" or src.startswith("&>", i):
                if self.wbuf is not None and not self.wquoted and "".join(self.wbuf).isdigit():
                    self.wbuf = None        # `2>`: the fd number belongs to the operator
                else:
                    self._end_word(i)
                m = _REDIR_OP_RE.match(src, i)
                op = m.group(0)
                i = m.end()
                if op in ("<<", "<<-"):
                    i = self._heredoc_word(i, hi, op)
                else:
                    self.expect = op
                continue
            if c in ";|&":
                self._end_word(i)
                if src.startswith(";;", i):
                    op, w = ";", 2
                elif src.startswith("|&", i):
                    op, w = "|", 2
                else:
                    op, w = c, 1
                self._finish(op)
                i += w
                continue
            if c == "(" and not ps and self.wbuf is not None and not self.wquoted \
                    and _ASSIGN_RE.fullmatch(src, self.wstart, i):
                # `NAME=(...)` / `NAME+=(...)` (also after declare, local, export ...) is an
                # array literal: its words are data, never a subshell's commands (fleet pri-9).
                k = _match_paren(src, i + 1, hi)
                self.wbuf.append(src[i:hi] if k < 0 else src[i:k + 1])
                self._record_subs(i + 1, hi if k < 0 else k)    # its $( ) still run (Codex)
                i = hi if k < 0 else k + 1
                continue
            if c == "(" and not ps and self.wbuf is None and src.startswith("((", i) \
                    and all(not w.quoted and w.value in _ARITH_OK for w in self.cmd.words):
                # `(( ... ))` in command position is arithmetic: a `<<` inside it is a shift,
                # never a heredoc that would turn every later line into data (fleet pri-8).
                k = _match_paren(src, i + 1, hi)
                self._start(i)
                self.wquoted = True
                self.wbuf.append(src[i:hi] if k < 0 else src[i:k + 1])
                self._record_subs(i + 2, hi if k < 0 else k)    # an arithmetic $( ) runs too
                i = hi if k < 0 else k + 1
                continue
            if c == "(":
                self._end_word(i)
                self._finish("(")
                self.dirs.append(self.dirs[-1])
                self.var_stack.append(dict(self.var_stack[-1]))
                self.scopes.append(self.scopes[-1] + (("(", i),))
                self.depth += 1
                i += 1
                continue
            if c == ")":
                self._end_word(i)
                self._finish(")")
                if self.depth > 0:
                    self.depth -= 1
                    self.dirs.pop()
                    self.var_stack.pop()
                    self.scopes.pop()
                i += 1
                continue
            self._start(i)
            self.wbuf.append(c)
            i += 1
        self._end_word(hi)
        self._finish("")

    def _record_subs(self, lo, hi):
        """Record the command substitutions inside src[lo:hi] -- a span consumed as one word
        (an array literal, an arithmetic expression), whose literal words are data but whose
        $( ), backticks and <( ) / >( ) still execute. Single quotes are data; double quotes
        are searched; an arithmetic $(( )) is searched inside."""
        src = self.src
        j = lo
        while j < hi:
            c = src[j]
            if c == "\\":
                j += 2
            elif c == "'":
                k = src.find("'", j + 1, hi)
                j = hi if k < 0 else k + 1
            elif src.startswith("$((", j):
                k = _match_paren(src, j + 2, hi)
                if k < 0:
                    return
                self._record_subs(j + 3, k)
                j = k + 1
            elif src.startswith("$(", j) or (c in "<>" and src.startswith("(", j + 1)):
                k = _match_paren(src, j + 2, hi)
                if k < 0:
                    return
                self.subs.append((j + 2, k))
                j = k + 1
            elif c == "`":
                k = _end_backtick(src, j + 1, hi)
                if k < 0:
                    return
                self.subs.append((j + 1, k))
                j = k + 1
            else:
                j += 1

    def _start(self, i):
        if self.wbuf is None:
            self.wbuf = []
            self.wstart = i
            self.wquoted = False

    def _double(self, i, hi):
        """Read a double-quoted span starting at i; returns the index after it. Its $( )
        and backtick substitutions are recorded only when the quote is terminated -- an
        unterminated quote is a syntax error, so nothing inside it would run."""
        src = self.src
        ps = self.ps
        esc = "`" if ps else "\\"
        subs = []
        j = i + 1
        while j < hi:
            c = src[j]
            if c == esc and j + 1 < hi:
                nxt = src[j + 1]
                if ps or nxt in '"\\$`\n':
                    if nxt != "\n":
                        self.wbuf.append(nxt)
                else:
                    self.wbuf.append(c + nxt)
                j += 2
                continue
            if c == '"' or (ps and c in _PS_DQUOTES):
                self.subs.extend(subs)
                return j + 1
            if c == "$" and src.startswith("$(", j):
                k = _match_paren(src, j + 2, hi)
                if k < 0:
                    break
                if not src.startswith("$((", j):
                    subs.append((j + 2, k))
                self.wbuf.append(src[j:k + 1])
                j = k + 1
                continue
            if c == "`" and not ps:
                k = _end_backtick(src, j + 1, hi)
                if k < 0:
                    self.wbuf.append(c)
                    j += 1
                    continue
                subs.append((j + 1, k))
                self.wbuf.append(src[j:k + 1])
                j = k + 1
                continue
            self.wbuf.append(c)
            j += 1
        self.wbuf.append(src[j:hi])
        return hi

    def _heredoc_word(self, i, hi, op):
        """After `<<`/`<<-`: read the delimiter word and queue its body for skipping."""
        src = self.src
        while i < hi and src[i] in " \t":
            i += 1
        m = re.match(r"(['\"]?)([^\s'\";&|<>()]+)\1", src[i:hi])
        if not m:
            return i
        delim = m.group(2)
        word = Word(delim, m.group(0), bool(m.group(1)), i, i + m.end())
        self.cmd.redirects.append((op, word))
        self._touch(word)
        self.pending_hd.append((delim, op == "<<-"))
        return i + m.end()

    def _skip_heredocs(self, i, hi):
        """At the line after heredoc introducers: skip each body through its terminator.
        With the bodies already stripped (strip_heredoc_bodies) only terminator lines
        remain; an unterminated heredoc makes the rest of the source data."""
        src = self.src
        for delim, dash in self.pending_hd:
            while i < hi:
                k = src.find("\n", i, hi)
                line = src[i:hi] if k < 0 else src[i:k]
                i = hi if k < 0 else k + 1
                line = line.rstrip("\r")
                if (line.lstrip("\t") if dash else line).rstrip(" \t") == delim:
                    break
        self.pending_hd = []
        return i

    def _touch(self, word):
        cmd = self.cmd
        if cmd.start is None or word.start < cmd.start:
            cmd.start = word.start
        if cmd.end is None or word.end > cmd.end:
            cmd.end = word.end

    def _end_word(self, i):
        if self.wbuf is None:
            return
        word = Word("".join(self.wbuf), self.src[self.wstart:i], self.wquoted, self.wstart, i)
        self.wbuf = None
        cmd = self.cmd
        self._touch(word)
        if self.expect is not None:
            cmd.redirects.append((self.expect, word))
            self.expect = None
        elif not cmd.words and _ASSIGN_RE.match(word.raw):
            cmd.assigns.append(word)
        elif not cmd.words and not word.quoted and word.value in ("{", "}"):
            # brace-group markers are syntax, not a command; counted for cmd.braces
            self.braces = self.braces + 1 if word.value == "{" else max(0, self.braces - 1)
        else:
            cmd.words.append(word)

    def _finish(self, sep):
        cmd = self.cmd
        if self.expect is not None:
            cmd.redirects.append((self.expect, None))
            self.expect = None
        if cmd.words or cmd.assigns or cmd.redirects:
            cmd.sep_before = self.prev_sep
            cmd.sep_after = sep
            cmd.depth = self.depth
            cmd.nested = self.nested
            cmd.dir = self.dirs[-1]
            cmd.vars = dict(self.var_stack[-1])
            cmd.scope = self.scopes[-1]
            cmd.braces = self.braces
            self.out.append(cmd)
            subs, self.subs = self.subs, []
            for a, b in subs:
                inner = _Scanner(self.src, self.ps, self.out)
                inner.scan(a, b, cmd.dir, True, cmd.vars, cmd.scope + (("$", a),))
            persists = sep not in ("|", "&") and self.prev_sep != "|"
            is_cd, target = cd_target(cmd)
            if is_cd and persists:
                self.dirs[-1] = target
            if persists:
                self._record_assignments(cmd)
        self.subs = []
        self.prev_sep = sep
        self.cmd = SimpleCommand(self.src)

    def _record_assignments(self, cmd):
        """Variables that outlive their command: an assignment-only command (`S=path`) or
        export/declare/local/readonly/typeset. A prefix assignment (`S=x cmd`) sets the
        variable for that one command only and is not recorded. A value that cannot be
        known (a substitution, an unknown variable) is recorded as None."""
        if not cmd.words:
            items = cmd.assigns
        elif command_name(cmd) in _DECLARERS:
            k = effective_start(cmd)
            items = [w for w in cmd.words[k + 1:] if _ASSIGN_RE.match(w.raw)]
        else:
            return
        scope = self.var_stack[-1]
        for word in items:
            name, _eq, value = word.value.partition("=")
            value = expand_vars(value, scope)
            known = value is not None and "$" not in value and "`" not in value
            scope[name.rstrip("+").split("[")[0]] = value if known else None


_DECLARERS = frozenset(("export", "declare", "local", "readonly", "typeset"))
_VAR_RE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")


def _base_vars():
    return {"HOME": os.path.expanduser("~").replace("\\", "/")}


def expand_vars(value, env):
    """`value` with each $NAME / ${NAME} replaced from `env` when every one is known;
    otherwise `value` unchanged (a `$` left in a path makes join_path return None)."""
    if value is None or "$" not in value:
        return value
    missing = []

    def sub(m):
        name = m.group(1) or m.group(2)
        known = env.get(name) if env else None
        if known is None:
            missing.append(name)
            return m.group(0)
        return known
    out = _VAR_RE.sub(sub, value)
    return value if missing else out


def split_commands(command, cwd=None, tool=None):
    """Every simple command in `command`, in source order; the commands inside a $( ),
    backtick or <( ) substitution follow the command that contains them. Heredoc bodies
    are data (_heredoc_walk strips them first; Word offsets are offsets in that stripped
    text, mapped back by heredoc_segments + original_offset). PowerShell has no heredocs,
    so its text is scanned as written. `cwd` seeds each command's `dir`; `tool`
    "PowerShell" selects PowerShell quoting."""
    ps = tool == "PowerShell"
    src = (command or "") if ps else _heredoc_walk(command)[0]
    out = []
    _Scanner(src, ps, out).scan(0, len(src), cwd or None, False)
    return out


# Words skipped to find the word a simple command actually executes.
_RESERVED = frozenset(("if", "then", "else", "elif", "fi", "do", "done", "while", "until",
                       "!", "time", "[[", "]]", "coproc"))
_HEADERS = frozenset(("for", "case", "select", "function", "esac", "in"))
_WRAPPERS = frozenset(("sudo", "nohup", "command", "exec", "nice", "winpty",
                       "unbuffer", "noglob", "stdbuf"))
# bash's builtins, as git-bash 5.2's `compgen -b` lists them (tests/test-hooklib.py
# re-derives the set). `builtin NAME` runs the builtin NAME and fails when NAME is not one
# (bash(1)), so `builtin git commit` runs nothing (Codex 20261029-124247-4b2e5a).
BASH_BUILTINS = frozenset((
    ".", ":", "[", "alias", "bg", "bind", "break", "builtin", "caller", "cd", "command",
    "compgen", "complete", "compopt", "continue", "declare", "dirs", "disown", "echo", "enable",
    "eval", "exec", "exit", "export", "false", "fc", "fg", "getopts", "hash", "help", "history",
    "jobs", "kill", "let", "local", "logout", "mapfile", "popd", "printf", "pushd", "pwd",
    "read", "readarray", "readonly", "return", "set", "shift", "shopt", "source", "suspend",
    "test", "times", "trap", "true", "type", "typeset", "ulimit", "umask", "unalias", "unset",
    "wait"))
_WRAPPER_ARG_OPTS = frozenset(("-n", "-u", "-g", "-o", "-e", "-i"))
_LOOKUP_FLAGS = frozenset(("v", "V"))
_XARGS_ARG_OPTS = frozenset(("-I", "-n", "-P", "-L", "-d", "-E", "-s", "-a", "--arg-file",
                             "--delimiter", "--max-args", "--max-procs", "--max-lines"))
_TIMEOUT_ARG_OPTS = frozenset(("-s", "-k", "--signal", "--kill-after"))


def effective_start(cmd):
    """Index in cmd.words of the word that is executed, after reserved words (if, then,
    do, !, time ...) and wrappers (env, sudo, nohup, timeout N, xargs ...); None for a
    loop/case/function header or a command with no words."""
    w = cmd.words
    i = 0
    while i < len(w):
        if w[i].quoted:
            return i
        v = w[i].value.lower()
        if v in _HEADERS:
            return None
        if v in _RESERVED:
            i += 1
            if v == "time":
                while i < len(w) and w[i].value.startswith("-"):
                    i += 1
            continue
        if v == "env":
            i += 1
            while i < len(w) and (w[i].value.startswith("-") or _ASSIGN_RE.match(w[i].raw)):
                i += 2 if w[i].value in ("-u", "--unset", "-C", "--chdir", "-S") else 1
            continue
        if v == "builtin":
            i += 1
            if i < len(w) and w[i].value == "--":
                i += 1
            if i >= len(w) or w[i].value not in BASH_BUILTINS:
                return None         # not a builtin: bash runs nothing
            continue
        if v == "command":
            # `command -v git` / `-V` looks a name up; it never runs it (Codex cx3).
            j = i + 1
            while j < len(w) and w[j].value.startswith("-") and w[j].value != "-":
                if set(w[j].value[1:]) & _LOOKUP_FLAGS:
                    return None
                j += 1
        if v in _WRAPPERS:
            i += 1
            while i < len(w) and w[i].value.startswith("-"):
                i += 2 if w[i].value in _WRAPPER_ARG_OPTS else 1
            continue
        if v == "timeout":
            i += 1
            while i < len(w) and w[i].value.startswith("-"):
                i += 2 if w[i].value in _TIMEOUT_ARG_OPTS else 1
            i += 1                  # the duration
            continue
        if v == "xargs":
            i += 1
            while i < len(w) and w[i].value.startswith("-"):
                i += 2 if w[i].value in _XARGS_ARG_OPTS else 1
            continue
        return i
    return None


def prefix_assigns(cmd):
    """[(NAME, value)] for the command's prefix assignments, including `env NAME=value`."""
    out = []
    for word in cmd.assigns:
        name, _eq, value = word.raw.partition("=")
        out.append((name.rstrip("+").split("[")[0], value))
    w = cmd.words
    i = 0
    while i < len(w) and not w[i].quoted and w[i].value.lower() in _RESERVED:
        i += 1
    if i < len(w) and not w[i].quoted and w[i].value.lower() == "env":
        for word in w[i + 1:]:
            if _ASSIGN_RE.match(word.raw):
                name, _eq, value = word.raw.partition("=")
                out.append((name.rstrip("+").split("[")[0], value))
            elif not word.value.startswith("-"):
                break
    return out


def command_name(cmd):
    """The lower-cased basename of the executed word (`git`, `python3.exe` ...), or None."""
    k = effective_start(cmd)
    if k is None:
        return None
    return re.split(r"[\\/]", cmd.words[k].value)[-1].lower()


def _is_abs(p):
    return p.startswith(("/", "\\")) or bool(_DRIVE_ABS_RE.match(p))


def join_path(base, p):
    """`p` resolved against `base` (forward slashes, `..` collapsed); `p` itself when it
    is absolute; None when either side cannot be known (a variable, a substitution, `-`,
    or a relative path with no base)."""
    if p is None or p == "-" or "$" in p or "`" in p:
        return None
    if p.startswith("~"):
        return os.path.expanduser(p).replace("\\", "/")
    if _is_abs(p):
        return p
    if not base:
        return None
    b = base.replace("\\", "/").rstrip("/") or "/"
    return posixpath.normpath(b + "/" + p.replace("\\", "/"))


_CD_NAMES = frozenset(("cd", "pushd", "chdir", "set-location", "sl", "push-location"))


def cd_target(cmd):
    """(is_cd, target_dir) for a cd-like command; target None when it cannot be resolved."""
    k = effective_start(cmd)
    if k is None or cmd.words[k].quoted or cmd.words[k].value.lower() not in _CD_NAMES:
        return False, None
    for word in cmd.words[k + 1:]:
        if not word.quoted and word.value.startswith("-") and word.value != "-":
            continue                # -P, -L, -Path, -LiteralPath
        return True, join_path(cmd.dir, expand_vars(word.value, cmd.vars))
    return True, os.path.expanduser("~").replace("\\", "/")


class GitCall(object):
    """One git invocation: `repo` (the directory it operates on, or None when unknowable),
    `text` (the invocation's source text), `args` (Words after `git`), `sub` (the
    subcommand, lower-cased, or None), `sub_index` (its index in args), `cmd`, `gitdir`
    (the --git-dir / GIT_DIR it selected, resolved, or None): with --work-tree also given,
    `repo` is the work tree and only `gitdir` names the repository (Codex), and `sub_fixed`:
    False when a word before the subcommand (a wrapper's operand included) may be several
    arguments or none, or is an option git cannot name before it runs, so the text does not
    fix which word git runs as its subcommand (see word_shape)."""
    __slots__ = ("repo", "text", "args", "sub", "sub_index", "cmd", "gitdir", "sub_fixed")

    def __init__(self, repo, text, args, sub, sub_index, cmd, gitdir=None, sub_fixed=True):
        self.repo = repo
        self.text = text
        self.args = args
        self.sub = sub
        self.sub_index = sub_index
        self.cmd = cmd
        self.gitdir = gitdir
        self.sub_fixed = sub_fixed

    def sub_args(self):
        """The Words after the subcommand."""
        return [] if self.sub_index is None else self.args[self.sub_index + 1:]


_GIT_NAMES = frozenset(("git", "git.exe"))
# git's global options that take their value as the NEXT word, from git(1)'s synopsis and
# probed on git 2.53 (`git <opt> <value> version` ran; `--super-prefix` and a spaced
# `--list-cmds` are unknown to it): -C, --git-dir and --work-tree are read for the repo
# below, these are skipped (fleet pri-4: `git --attr-source HEAD commit` read as `head`).
# tests/test-hooklib.py re-derives the set from the installed git(1) page.
GIT_GLOBAL_ARG_OPTS = frozenset(("-C", "-c", "--git-dir", "--work-tree", "--namespace",
                                 "--config-env", "--attr-source"))
_GIT_PATH_OPTS = frozenset(("-C", "--git-dir", "--work-tree"))
# git's global options that select what runs, so no subcommand follows them (git(1)):
# -v / --version become `git version`, -h / --help `git help`, and the path options print and
# exit (`--exec-path=<path>` with a value does not). `--list-cmds=` lists and exits, and git
# rejects `--` and a bare `--list-cmds`, so _git_selects adds those and git's prefix match of
# --exec-path. tests/test-hooklib.py re-derives the set by running the installed git.
GIT_SELECTOR_OPTS = frozenset(("-v", "--version", "-h", "--help", "--exec-path", "--html-path",
                               "--man-path", "--info-path"))

# bash(1), EXPANSION: an unquoted parameter expansion, command substitution or arithmetic
# expansion is word-split, an unquoted * ? [ is pathname-expanded and an unquoted {a,b} or
# {a..b} brace-expanded, so the word can become several arguments or none. In double quotes
# an expansion is one argument, except "$@" and "${name[@]}" (one per element). PowerShell
# hands a native program an unquoted variable's value, and an array is several arguments (an
# empty string none, under 5.1); a splat (@x) or a parenthesised expression likewise.
_SPECIAL_PARAMS = frozenset("@*#?$!-0123456789")


def word_shape(word, tool=None):
    """(single, first) for a Word: `single` is True when the word is exactly ONE argument
    whatever it expands to; `first` is the offset in word.raw of its first expansion, or
    None when the shell knows the word's value before it runs."""
    return _ps_shape(word.raw, word.value) if tool == "PowerShell" else _bash_shape(word.raw)


def _many_params(body):
    """True for a ${...} body that may be one argument per element even in double quotes: an
    @ anywhere ("${a[@]}", "${@:2}", a default of "$@") or an indirection ("${!ref}" with
    ref='a[@]'). Over-caution only costs a missed stamp (Codex 20261029-145824-c1f4b7)."""
    return "@" in body or body.startswith("!")


def _brace_expands(raw, i):
    """True when the unquoted `{` at raw[i] opens a brace expansion ({a,b} or {a..b})."""
    k = _match_brace(raw, i + 1, len(raw))
    body = raw[i + 1:k] if k > 0 else ""
    return "," in body or ".." in body


def _bash_shape(raw):
    single, first = True, None
    n = len(raw)
    i = 0
    dq = False
    while i < n:
        c = raw[i]
        if c == "\\":
            i += 2
            continue
        if c == '"':
            dq = not dq
            i += 1
            continue
        if c == "'" and not dq:
            k = raw.find("'", i + 1)
            i = n if k < 0 else k + 1
            continue
        start = i
        many = not dq                   # an unquoted expansion is split and globbed
        if c == "$" and i + 1 < n and not (raw[i + 1] in "'\"" and not dq):
            nxt = raw[i + 1]
            if nxt == "(":                                  # $( ) and $(( ))
                k = _match_paren(raw, i + 2, n)
                i = n if k < 0 else k + 1
            elif nxt == "{":
                k = _match_brace(raw, i + 2, n)
                many = many or _many_params(raw[i + 2:n if k < 0 else k])
                i = n if k < 0 else k + 1
            elif nxt.isalpha() or nxt == "_":
                i += 2
                while i < n and (raw[i].isalnum() or raw[i] == "_"):
                    i += 1
            elif nxt in _SPECIAL_PARAMS:
                many = many or nxt == "@"                   # "$@"
                i += 2
            else:
                i += 1                                      # a literal $
                continue
        elif c == "$" and i + 1 < n and raw[i + 1] == "'":
            j = i + 2                                       # $'...': one literal argument
            while j < n and raw[j] != "'":
                j += 2 if raw[j] == "\\" else 1
            i = j + 1
            continue
        elif c == "`":
            k = _end_backtick(raw, i + 1, n)
            i = n if k < 0 else k + 1
        elif not dq and c in "<>" and raw.startswith("(", i + 1):
            k = _match_paren(raw, i + 2, n)                 # <( ): one path
            i = n if k < 0 else k + 1
            many = False
        elif not dq and (c in "*?[" or (c == "{" and _brace_expands(raw, i))):
            i += 1
        else:
            i += 1
            continue
        first = start if first is None else first
        single = single and not many
    return single, first


def _ps_quote_end(raw, i):
    """Index just past the single-quoted string opening at raw[i] ('' is a literal quote)."""
    q = "'" + _PS_SQUOTES
    j = i + 1
    while j < len(raw):
        if raw[j] in q:
            if j + 1 < len(raw) and raw[j + 1] in q:
                j += 2
                continue
            return j + 1
        j += 1
    return len(raw)


def _ps_shape(raw, value):
    if raw[:1] in ("@", "("):
        return False, 0                 # a splat or an array/expression
    first = None
    n = len(raw)
    i = 0
    dq = False
    while i < n and first is None:
        c = raw[i]
        if c == "`":
            i += 2
            continue
        if c == '"' or c in _PS_DQUOTES:
            dq = not dq
            i += 1
            continue
        if not dq and (c == "'" or c in _PS_SQUOTES):
            i = _ps_quote_end(raw, i)
            continue
        if (c == "$" and i + 1 < n and (raw[i + 1].isalnum() or raw[i + 1] in "_{(?^$:")) \
                or (c == "(" and not dq):
            first = i
        i += 1
    # PowerShell 5.1 builds the native command line itself (probed on 5.1.26100, Codex
    # 20261029-145824-c1f4b7): an empty argument is dropped, quoted or not; an embedded " splits
    # the word; a value with a space that ends in a backslash escapes the closing quote it adds
    # and swallows the next word. An expansion's value can be any of those (and an unquoted
    # array is several arguments), so no word holding one is certified.
    many = (first is not None or value == "" or any(q in value for q in '"' + _PS_DQUOTES)
            or (value.endswith("\\") and any(ch.isspace() for ch in value)))
    return not many, first


def _git_selects(a):
    """True when git reads the option `a` as a selector, or rejects it, so no subcommand
    follows: GIT_SELECTOR_OPTS, --exec-path followed by anything but `=` (git matches it by
    prefix: `--exec-pathfoo` prints the path), --list-cmds[=...], and `--`."""
    return (a in GIT_SELECTOR_OPTS or (a.startswith("--exec-path") and a[11:12] != "=")
            or a.split("=", 1)[0] == "--list-cmds" or a == "--")


def _one_arg(word, tool, option=False):
    """True when `word` is exactly one argument and, when git reads it as an option
    (`option`), its name is known before it runs: an expansion only in a --name=value's
    value. An option git cannot name could take the next word as its value, or select."""
    single, first = word_shape(word, tool)
    return single and (not option or first is None or "=" in word.raw[:first])

# A PowerShell statement can start mid-command for this lexer: after a standalone
# assignment operator (`$out = git commit ...`) or a brace (`try { git commit ... }`).
PS_ASSIGN_OPS = frozenset(("=", "+=", "-=", "*=", "/=", "%="))
PS_BRACES = frozenset(("{", "}"))
# An assignment's left side: a variable, after any [type] casts ($x, $env:X, ${x}, [int]$x).
_PS_ASSIGNABLE_RE = re.compile(r"(?:\[[^\]]+\])*\$")


def ps_statement_starts(cmd):
    """Sorted indexes in cmd.words where a PowerShell statement can start: the executed word
    (effective_start), the word after each standalone (unquoted, whole-word) brace, and the
    word after a standalone assignment operator whose left side is a variable that itself
    starts a statement (`$out = git ...`). `Write-Output = git commit` only prints its
    arguments, so an `=` after a command word starts nothing (Codex). A glued `--opt=val` is
    one word, never an operator."""
    k = effective_start(cmd)
    starts = set() if k is None else {k}
    w = cmd.words
    for i in range(len(w) - 1):
        if w[i].quoted:
            continue
        if w[i].value in PS_ASSIGN_OPS:
            if i - 1 in starts and not w[i - 1].quoted and \
                    _PS_ASSIGNABLE_RE.match(w[i - 1].value):
                starts.add(i + 1)
        if w[i].value in PS_BRACES:
            starts.add(i + 1)
    return sorted(starts)


def ps_statement_end(cmd, s):
    """Index just past the last word of the PowerShell statement starting at s: the next
    standalone brace, or the end of the command."""
    w = cmd.words
    end = s + 1
    while end < len(w) and (w[end].quoted or w[end].value not in PS_BRACES):
        end += 1
    return end


def _strip_dotgit(p):
    q = p.replace("\\", "/").rstrip("/")
    if q.endswith("/.git"):
        return q[:-5] or "/"
    return p


def git_calls(command, cwd=None, tool=None, cmds=None):
    """Every git invocation in the command's executable text, with the repository it
    runs in. Quoted text and heredoc bodies are data, so `echo "git commit"` is none.
    PowerShell adds a call at each statement start (ps_statement_starts), its arguments
    ending at the next brace. `cmds` reuses an earlier split_commands() result."""
    out = []
    for cmd in (split_commands(command, cwd, tool) if cmds is None else cmds):
        k = effective_start(cmd)
        if tool == "PowerShell":
            spans = [(s, ps_statement_end(cmd, s)) for s in ps_statement_starts(cmd)]
        else:
            spans = [] if k is None else [(k, len(cmd.words))]
        for s, end in spans:
            call = _git_call_at(cmd, s, end, s == k, tool)
            if call is not None:
                out.append(call)
    return out


def _git_call_at(cmd, k, end, primary, tool=None):
    """The GitCall for cmd.words[k:end] when cmd.words[k] is git, else None. Prefix
    assignments (GIT_DIR=...) and wrapper words belong to the command's primary call only."""
    word = cmd.words[k]
    if re.split(r"[\\/]", word.value)[-1].lower() not in _GIT_NAMES:
        return None
    args = cmd.words[k + 1:end]
    base = cmd.dir
    env = cmd.vars
    gitdir = worktree = None
    for name, value in (prefix_assigns(cmd) if primary else []):
        value = expand_vars(value.strip("\"'"), env)
        if name == "GIT_DIR":
            gitdir = join_path(base, value)
        elif name == "GIT_WORK_TREE":
            worktree = join_path(base, value)
    # A wrapper's operand of unknown width (`timeout $d git ...`) moves git's words too.
    fixed = not primary or all(_one_arg(w, tool, w.value.startswith("-")) for w in cmd.words[:k])
    i = 0
    selected = False
    while i < len(args):
        a = args[i].value
        if fixed and _git_selects(a):
            # git runs no subcommand. After a word of unknown width the selector may be the
            # previous option's value instead (`--namespace $d --version`, $d empty), so the
            # walk goes on and the call stays, unfixed, for the deny cards (Codex 145824-c1f4b7).
            selected = True
            break
        if a in GIT_GLOBAL_ARG_OPTS and i + 1 < len(args):
            fixed = fixed and _one_arg(args[i + 1], tool)   # the option's value
            if a in _GIT_PATH_OPTS:
                val = join_path(base, expand_vars(args[i + 1].value, env))
                if a == "-C":
                    base = val
                elif a == "--git-dir":
                    gitdir = val
                else:
                    worktree = val
            i += 2
            continue
        if a.startswith("-"):
            fixed = fixed and _one_arg(args[i], tool, True)  # an option git must name
            if a.startswith("--git-dir="):
                gitdir = join_path(base, expand_vars(a.split("=", 1)[1], env))
            elif a.startswith("--work-tree="):
                worktree = join_path(base, expand_vars(a.split("=", 1)[1], env))
            i += 1
            continue
        break
    sub_index = i if i < len(args) and not selected else None
    sub = args[i].value.lower() if sub_index is not None else None
    if worktree is not None:
        repo = worktree
    elif gitdir is not None:
        repo = _strip_dotgit(gitdir)
    else:
        repo = base
    if end >= len(cmd.words):
        stop = cmd.end              # the whole command, redirections included
    else:
        stop = args[-1].end if args else word.end
    return GitCall(repo, cmd.source[word.start:stop], args, sub, sub_index, cmd, gitdir, fixed)


def resolve_git_calls(command, cwd, tool=None):
    """[(repo_dir, git_text)] for each git invocation in the command's executable text.
    repo_dir is None when a `cd`/`-C` target cannot be resolved (a variable, `-`)."""
    return [(c.repo, c.text) for c in git_calls(command, cwd, tool)]


def native_path(p):
    """On Windows, a git-bash `/c/...` path as `C:/...`; any other path unchanged."""
    if p and os.name == "nt":
        return _POSIX_DRIVE_RE.sub(lambda m: m.group(1).upper() + ":", p)
    return p


def is_linked_worktree(path):
    """True when `path` is inside a LINKED worktree (`git worktree add`): its git dir
    differs from the common dir. False for a main checkout, a non-repo, a missing path,
    or any error. One `git rev-parse` with a 2 s timeout."""
    p = native_path(path)
    if not p or not os.path.isdir(p):
        return False
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        r = subprocess.run(["git", "-C", p, "rev-parse", "--path-format=absolute",
                            "--git-dir", "--git-common-dir"], capture_output=True,
                           encoding="utf-8", errors="replace", timeout=2, env=env)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    if r.returncode != 0:
        return False
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    if len(lines) != 2:
        return False
    a, b = (os.path.normcase(os.path.normpath(x)) for x in lines)
    return a != b


# ---- the rule-event log (spec 2.5: metadata only, one file per session) ----

_SID_BAD_RE = re.compile(r"[^A-Za-z0-9_.-]")


def rule_events_root():
    """~/.claude/run/rule-events, or $CLAUDE_RULE_EVENTS_DIR (tests point it elsewhere)."""
    env = os.environ.get("CLAUDE_RULE_EVENTS_DIR")
    if env:
        return env
    return os.path.join(os.path.expanduser("~"), ".claude", "run", "rule-events")


def rule_event(sid, cwd, hook, card, action, tool_use_id, root=None, reason=None,
               version=None):
    """Append one metadata-only line to <root>/<sid>.jsonl and return its path.

    Fields: t, host, project (the cwd's basename), hook, card, action, tool_use_id -- never
    the command -- plus `reason` (a fixed code, such as why a rewrite was skipped) and
    `version` (the card's version) when given. One file per session because Windows append is not atomic under fleet
    concurrency. The session id keeps only [A-Za-z0-9_.-] (anything else becomes `_`), so
    no separator survives and the file stays inside root. Any failure returns None: a
    logging problem must never turn into a blocked command."""
    try:
        root = root or rule_events_root()
        name = _SID_BAD_RE.sub("_", str(sid or "")) or "unknown"
        os.makedirs(root, exist_ok=True)
        rec = {"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "host": socket.gethostname(),
               "project": os.path.basename(str(cwd or "").replace("\\", "/").rstrip("/")),
               "hook": hook, "card": card, "action": action, "tool_use_id": tool_use_id}
        if reason is not None:
            rec["reason"] = str(reason)
        if version is not None:
            rec["version"] = version
        path = os.path.join(root, name + ".jsonl")
        with open(path, "a", encoding="utf-8", newline="") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
        return path
    except Exception:  # noqa: BLE001 -- fail open, see docstring
        return None


# ---- the central checkout's git rule (moved from central-git-guard.py, G#182) ----

# The shared central checkout: the one repo many sessions work in at once (the central tooling
# repo). Its path comes from CENTRAL_REPO_ENV, else CENTRAL_REPO_DEFAULT. The markers are its
# last two path segments, lower-cased with forward slashes (the parent folder and the repo
# folder), so every spelling of the path (C:/, C:\\, git-bash /c/) matches them.
CENTRAL_REPO_ENV = "CLAUDE_CENTRAL_REPO"
CENTRAL_REPO_DEFAULT = "~/projects/central-repo"


def central_repo_path():
    """The configured central checkout, ~ expanded."""
    return os.path.expanduser(os.environ.get(CENTRAL_REPO_ENV) or CENTRAL_REPO_DEFAULT)


def _central_markers():
    parts = [p for p in central_repo_path().replace("\\", "/").lower().split("/") if p]
    if parts and parts[0].endswith(":"):
        parts = parts[1:]
    return ("/".join(parts[-2:]),) if parts else ()


CENTRAL_MARKERS = _central_markers()


def norm(p):
    return (p or "").replace("\\", "/").lower()


def in_central_scope(command, cwd):
    cmd = norm(command)
    wd = norm(cwd)
    for m in CENTRAL_MARKERS:
        mm = m.replace("\\", "/")
        if mm in cmd or mm in wd:
            return True
    return False


def is_central_path(p):
    """True when path `p` is the central checkout or a directory inside it -- but not when a
    directory between the checkout root and `p` holds its own `.git` (file or directory): that
    is another working tree nested inside it (an Agent-tool worktree under .claude/worktrees/),
    with its own index and HEAD, so neither the index sweep nor the tree yank applies there
    (U3 Task 11 review F1, 2026-09-28)."""
    n = norm(p).rstrip("/")
    for m in CENTRAL_MARKERS:
        mm = m.replace("\\", "/")
        at = n.find(mm)
        while at >= 0:
            end = at + len(mm)
            if (at == 0 or n[at - 1] == "/") and (end == len(n) or n[end] == "/"):
                return not _nested_working_tree(n[:end], n[end:])
            at = n.find(mm, at + 1)
    return False


def _nested_working_tree(root, tail):
    """True when a directory below `root`, on the way down `tail`, holds a `.git`. A path that
    cannot be checked counts as not nested, so the central rule still applies (fail toward the
    guard, as the unresolvable-repository fallback does)."""
    cur = root
    for comp in [c for c in tail.split("/") if c]:
        cur = cur + "/" + comp
        try:
            if os.path.exists(cur + "/.git"):
                return True
        except (OSError, ValueError):
            return False
    return False


OVERRIDE_TOKEN = "CU_GUARD_ALLOW=1"
CENTRAL_OVERRIDE_REASON = ("central-git-guard: CU_GUARD_ALLOW=1 override honored -- "
                           "this bypass is sanctioned but recorded")
CENTRAL_SWITCH_REASON = (
    "central-git-guard (G#182): `git switch` in the shared central checkout yanks the "
    "working tree out from under the other live sessions (tree-yank class). Use "
    "`git worktree add ../cu-<topic> <branch>` instead (G#183).")
CENTRAL_CHECKOUT_REASON = (
    "central-git-guard (G#182): branch `git checkout` in the shared central checkout is "
    "the tree-yank class -- use `git worktree add`. For a FILE restore, use the "
    "explicit pathspec form: `git checkout -- <paths>` (or `git checkout <ref> -- "
    "<paths>`).")
CENTRAL_COMMIT_REASON = (
    "central-git-guard (G#182): `git commit` without a `-- <pathspec>` in the shared "
    "central checkout commits the WHOLE index -- including anything a concurrent "
    "session staged between your `add` and your `commit` (the G#95 sweep class). "
    "Write `git commit -m \"msg\" -- <paths>`, or file via "
    "file-inbox.py (G#181).")


def _has_pathspec(call):
    """True when the call carries an unquoted `--` followed by at least one path."""
    args = call.sub_args()
    for j, word in enumerate(args):
        if word.raw == "--" and j + 1 < len(args):
            return True
    return False


def central_git_verdict(command, cwd, tool=None, calls=None):
    """(allow, reason, override) for the shared central checkout (G#182).

    Blocked, only for a git call whose repository resolves to the central checkout:
      (a) `git switch` in any form, and a branch `git checkout` (no `-- <paths>`) -- the
          tree-yank class; use `git worktree add` (G#183);
      (b) `git commit` without `-- <pathspec>` -- the G#95 index-sweep class.
    A call whose repository cannot be resolved falls back to the old scope test (the
    central path in the command or the cwd), so an unreadable `cd $X` never opens the
    guard. CU_GUARD_ALLOW=1 anywhere in the command is the sanctioned override: allowed,
    with override=True so the caller records it. Deny reasons never name the token."""
    if calls is None:
        calls = git_calls(command, cwd, tool)
    central = [c for c in calls
               if (is_central_path(c.repo) if c.repo is not None
                   else in_central_scope(command, cwd))]
    if not central:
        return True, "", False
    if OVERRIDE_TOKEN in command:
        return True, CENTRAL_OVERRIDE_REASON, True
    for c in central:
        if c.sub == "switch":
            return False, CENTRAL_SWITCH_REASON, False
    for c in central:
        if c.sub == "checkout" and not _has_pathspec(c):
            return False, CENTRAL_CHECKOUT_REASON, False
    for c in central:
        if c.sub == "commit" and not _has_pathspec(c):
            return False, CENTRAL_COMMIT_REASON, False
    return True, "", False
