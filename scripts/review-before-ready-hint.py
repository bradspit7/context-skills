#!/usr/bin/env python
"""review-before-ready-hint.py -- PostToolUse hint: a session that publishes an Artifact or
writes a Claude Doc is told, once per artifact, to run one independent review of the version
it is about to call ready (UPGRADE-QUEUE 2026-10-24).

Why: a session in a project that handles sensitive personal data (2026-10-23) wrote merged
consent forms and a privacy notice for a regulated business into a Claude Doc, called them ready
seven minutes after the first docs write and paste-ready later, with no independent review at 0%
weekly Codex usage. The review run after the user asked twice returned about 30 findings,
several High, one a state-statute conflict. Every automatic review trigger in this estate sits
on a code-workflow step (plan, landing, failed step); a session whose output is a document
passes none of them. A hook reaches every project, every subagent and every Workflow lens,
none of which read this repo's memory.

Scope (this file is the authority). A call is IN SCOPE when it writes an artifact:
  - `Artifact` PUBLISH only: `action` absent or "publish", `asset` not true, and a non-empty
    `file_path` or `type_url`. quickstart / list / read / open / delete / pin / unpin and
    asset uploads stay silent (`list` and `read` can carry a `type_url`, which is why the
    action filter is separate from the file_path/type_url test).
  - a Claude Docs connector WRITE: tool_name matches `^mcp__.+__(batch|update)$` (the server
    segment is a UUID that differs per machine, so it is never hardcoded) AND the input has the
    docs shape: `batch` carries a `container` dict with a string `kind` and either an `id`
    (an existing doc) or a `create` dict (a new doc); `update` carries a `ref` dict whose
    `object` is one of the docs objects (project, file, node, utterance, enum) with a string
    `id`, plus a `payload`. Another server's `__update_label` / `__batch_get` never matches the
    name, and its `__update` never matches the shape.

When it fires. Stateless: the history is re-read from the session transcript at
payload["transcript_path"], scanning tool_use blocks that come BEFORE the first occurrence of
the current tool_use_id (the current call is usually already written there and must not
de-duplicate against itself; a tool_use repeated on an `api-request-blob` line counts once).
An earlier call is history only once it is CONFIRMED: its tool_result is in the transcript
(anywhere, also after the current call's tool_use: a parallel call can finish first) and is
not an error. An unconfirmed write (still running, or failed) is left out ENTIRELY: it neither
dedupes (1), nor leaves a pending create, nor makes a later keyless write "not the first",
nor anchors "the session's first artifact write" (2). Every one of those exclusions resolves
toward hinting, and it must: a parallel write still running may yet fail, and PostToolUse
never fires for a failed call, so letting it dedupe could leave the doc with no hint at all
(Codex review 2026-10-27).
  1. Once per ARTIFACT per session. Each write has a set of KEYS, and a write whose keys meet a
     key of an earlier write is the same artifact (silent). Artifact keys: the normalized
     `file_path` (case-folded, slashes unified; not for a `type_url` create, whose file is a
     data file of a NEW artifact), the id in an input `url`, and the ids its result names
     (`artifact_id`, `url`, else the first claude.ai artifact link in the result text).
     Docs keys: `container.id`, else `ref.id` when `ref` is the doc (`object` "project"); a
     docs create is keyed by its `create.artifact` link and the LAST claude.ai artifact link in
     its result (the birth ack's trailer). Ids out of a link drop a `<title>-` prefix.
     A docs CREATE always fires; when no id can be found for it, it leaves a PENDING create, and
     the first later docs write carrying an id not seen before ABSORBS it silently (it is
     almost surely the doc just created). A docs id with no pending create is a new artifact
     and fires. A docs write with no key at all fires only when it is the session's first
     docs write.
  2. Silent when the transcript holds a CONFIRMED Codex review made AFTER the session's
     earliest confirmed in-scope write (of any artifact). A review is a Bash or PowerShell
     command with a shell SEGMENT that EXECUTES codex-ask: the command is split on unquoted
     `;` `&` `|` and newlines after line continuations are joined and heredoc bodies,
     PowerShell here-strings, `<# #>` blocks and `#` comments are removed; a segment is
     tokenised with shlex (posix; PowerShell's escape is the backtick) and one it cannot parse
     is not a review. It counts when, after optional `NAME=value` assignments, its program is
     a python launcher (python, python3.x, py, any of them as .exe or by absolute path; `py`
     may take a `-3`-style version; -u -B -I -E -s -S -O -q, -X v and -W v are skipped),
     the first script argument's file name is exactly `codex-ask.py`, it carries `--kind
     review` or `--kind review-deep` (also `--kind=...`) AND `--cwd` AND `--prompt-file` (a
     review without both exits 64), and carries none of --help -h --status --report --outcome
     --burn --burn-clear. So text that only MENTIONS a review (an echo, a grep, a comment, a
     heredoc, a commit message, `python -c`) never silences. A codex-ask review made BEFORE
     the first artifact write does NOT silence: that was a review of something else (a code
     diff), not of this document. Other kinds (`second-opinion`, `root-cause`) do not
     silence. Known residual: a review launched in the BACKGROUND confirms at launch (its
     tool_result is the "running in background" notice), so a background review that
     codex-ask then refuses still silences; its exit arrives later as a notification this
     hook does not correlate.

Decision rationale: an extra hint costs one line of context; a missing one cost an unreviewed
legal packet clients sign. So every ambiguity resolves toward hinting: an unreadable or
missing transcript, a missing tool_use_id, an unconfirmed earlier call, a shell segment that
does not parse, or a create whose result id is in another namespace than the later container
id all hint (at worst twice for one doc). The only deliberately silencing guess is the
pending-create absorption, which the alternative (a hint on every fill after every create)
would make useless.

Speed: bootstrap installs the hook with `timeout: 5`, and a killed hook loses the hint. A line
is JSON-parsed only when it holds a tool_use marker (_MARKERS) or is a tool_result whose
`tool_use_id` (read off the raw bytes) is one this run wants, found by a set lookup; no line is
ever searched once per earlier id (that cost 4.5-8 s on a 50+ MiB transcript with 600 writes).

Wiring: settings.example.json, PostToolUse, matcher MATCHER below, in an entry of its own.
Claude Code 2.1.295 reads a tool-event matcher made only of [A-Za-z0-9_|, -] as a list of
exact names and anything else as an UNANCHORED RegExp, so MATCHER is an anchored RegExp:
exactly `Artifact`, or an MCP tool whose name ends in exactly `__batch` or `__update`.
The CLI runs PostToolUse hooks for MCP tools too and turns additionalContext into a
`PostToolUse:<tool> hook additional context: ...` meta message for the model.

Contract: a hint is JSON {"hookSpecificOutput": {"hookEventName": "PostToolUse",
"additionalContext": <hint>}} on stdout, exit 0; otherwise nothing on stdout. Each hint is one
metadata-only line in ~/.claude/run/rule-events/<session>.jsonl via hooklib (card = the family,
`artifact` or `docs`; never a path, id or content). Fail OPEN: bad stdin JSON, an out-of-scope
tool or a malformed input prints nothing and exits 0; an in-scope call whose history cannot be
read HINTS; a missing hooklib or an unwritable log skips only the log line, never the hint.
ASCII-only (project hook rule).
"""
import json
import os
import re
import shlex
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "review-before-ready-hint"
MATCHER = "^(Artifact|mcp__.+__(batch|update))$"
ARTIFACT_TOOL = "Artifact"
DOCS_TOOL = re.compile(r"^mcp__.+__(batch|update)$")
DOCS_REF_OBJECTS = ("project", "file", "node", "utterance", "enum")
SHELL_TOOLS = ("Bash", "PowerShell")

HINT = ("If a principal will sign, post, file or be audited on this (legal, "
        "regulatory, compliance or client-facing), run one independent review of the version "
        "you are about to call ready: `python ~/.claude/codex-ask.py --kind review --cwd "
        "\"<project dir>\" --prompt-file \"<a file naming the document, the version and the "
        "sources to check it against>\"` (the Claude light tier, a single skeptical subagent "
        "pass, if codex-ask refuses), and have it report dropped content, invented facts about "
        "the principal's own practice, and rule gaps against the cited sources. "
        "A review put off to \"the final version\" does not count. "
        "If this artifact is not principal-facing, ignore this.")

_LINK = re.compile(r"claude\.ai/(?:code/)?artifact/([A-Za-z0-9_%-]+)")
_UUID_TAIL = re.compile(r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}"
                        r"-[0-9A-Fa-f]{12}$")
# A transcript line is parsed only when it can matter (a 60 MB transcript must stay fast):
# a tool_use line naming an in-scope tool or codex-ask, or a tool_result line whose
# tool_use_id is wanted (looked up in a set, never searched for id by id).
_MARKERS = (b'"' + ARTIFACT_TOOL.encode("ascii") + b'"', b'__batch"', b'__update"', b"codex-ask")
_RESULT_MARK = b'"tool_result"'
_RESULT_ID = re.compile(rb'"tool_use_id"\s*:\s*"([^"\\]+)"')

# Shell parsing for rule 2 (what counts as an EXECUTED codex-ask review).
_HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
_PS_HERESTRING = re.compile(r"@(['\"])[ \t]*\n.*?\n\1@", re.S)
_PS_BLOCK_COMMENT = re.compile(r"<#.*?#>", re.S)
_ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_PYTHON = re.compile(r"^(?:python(?:\d+(?:\.\d+)*)?|py)(?:\.exe)?$", re.I)
_PY_VERSION = re.compile(r"^-\d+(?:\.\d+)?(?:-(?:32|64))?$")
_PY_FLAGS = ("-u", "-B", "-I", "-E", "-s", "-S", "-O", "-OO", "-q")
_PY_FLAGS_ARG = ("-X", "-W")
_REVIEW_KINDS = ("review", "review-deep")
_INFO_FLAGS = ("--help", "-h", "--status", "--report", "--outcome", "--burn", "--burn-clear")


def _text(v):
    return v.strip() if isinstance(v, str) else ""


def norm_id(value):
    """The artifact or doc id a string names (a bare id or a whole claude.ai link), or None.
    A `<title>-` prefix is dropped; a UUID is case-folded."""
    s = _text(value)
    if not s:
        return None
    m = _LINK.search(s)
    seg = (m.group(1) if m else s).rstrip("/")
    if not seg:
        return None
    u = _UUID_TAIL.search(seg)
    if u:
        return u.group(0).lower()
    if len(seg) > 22 and seg[-23] == "-":
        return seg[-22:]
    return seg


def norm_path(value):
    """A file_path compared case-insensitively with its slashes unified."""
    s = _text(value).replace("\\", "/")
    while "//" in s:
        s = s.replace("//", "/")
    return s.rstrip("/").lower()


def _flatten(result):
    """The result as one string, whatever shape it came in."""
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    if isinstance(result, list):
        return "\n".join(b["text"] if isinstance(b, dict) and isinstance(b.get("text"), str)
                         else _flatten(b) for b in result)
    try:
        return json.dumps(result, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(result)


def result_keys(results, which):
    """Ids the results of one call name: structured fields first, then the FIRST (`which` =
    "first") or LAST ("last") claude.ai artifact link in the text."""
    keys = set()
    links = []
    for res in results:
        if isinstance(res, dict):
            for field in ("artifact_id", "url"):
                rid = norm_id(res.get(field))
                if rid:
                    keys.add(("id", rid))
        links.extend(_LINK.findall(_flatten(res)))
    if links:
        rid = norm_id(links[0] if which == "first" else links[-1])
        if rid:
            keys.add(("id", rid))
    return keys


def write_of(name, inp, results):
    """(family, keys, is_create) when this call writes an artifact, else None."""
    if not isinstance(name, str) or not isinstance(inp, dict):
        return None
    if name == ARTIFACT_TOOL:
        if inp.get("action") not in (None, "publish"):
            return None
        if inp.get("asset") is True:
            return None
        file_path, type_url = _text(inp.get("file_path")), _text(inp.get("type_url"))
        if not (file_path or type_url):
            return None
        keys = set()
        if file_path and not type_url:
            keys.add(("path", norm_path(file_path)))
        url_id = norm_id(inp.get("url"))
        if url_id:
            keys.add(("id", url_id))
        keys |= result_keys(results, "first")
        return "artifact", keys, False
    m = DOCS_TOOL.match(name)
    if m is None:
        return None
    container = inp.get("container")
    if m.group(1) == "batch":
        if not (isinstance(container, dict) and isinstance(container.get("kind"), str)):
            return None
        doc_id = norm_id(container.get("id"))
        if doc_id:
            return "docs", {("id", doc_id)}, False
        create = container.get("create")
        if not isinstance(create, dict):
            return None
        keys = set()
        linked = norm_id(create.get("artifact"))
        if linked:
            keys.add(("id", linked))
        keys |= result_keys(results, "last")
        return "docs", keys, True
    ref = inp.get("ref")
    if not (isinstance(ref, dict) and ref.get("object") in DOCS_REF_OBJECTS
            and isinstance(ref.get("id"), str) and "payload" in inp):
        return None
    keys = set()
    doc_id = norm_id(container.get("id")) if isinstance(container, dict) else None
    if doc_id is None and ref.get("object") == "project":
        doc_id = norm_id(ref.get("id"))
    if doc_id:
        keys.add(("id", doc_id))
    return "docs", keys, False


def _strip_heredocs(cmd):
    """The command without its bash heredoc BODIES (the line that opens one is kept)."""
    out, pending = [], []
    for line in cmd.split("\n"):
        if pending:
            dash, word = pending[0]
            if (line.lstrip("\t") if dash else line) == word:
                pending.pop(0)
            continue
        out.append(line)
        pending = [(m.group(1), m.group(3)) for m in _HEREDOC.finditer(line)]
    return "\n".join(out)


def _segments(cmd, powershell):
    """The command's shell segments as raw text: split on unquoted ; & | and newlines, with
    line continuations joined and heredoc bodies, here-strings and comments removed."""
    cmd = cmd.replace("\r\n", "\n").replace("\r", "\n")
    if powershell:
        cmd = _PS_BLOCK_COMMENT.sub(" ", _PS_HERESTRING.sub("''", cmd))
    else:
        cmd = _strip_heredocs(cmd)
    esc = "`" if powershell else "\\"
    segs, cur, quote = [], [], None
    i, n = 0, len(cmd)
    while i < n:
        c = cmd[i]
        if quote:
            if c == esc and quote == '"' and i + 1 < n:
                cur.append(c + cmd[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            cur.append(c)
        elif c == esc and i + 1 < n:
            cur.append(" " if cmd[i + 1] == "\n" else c + cmd[i + 1])
            i += 2
            continue
        elif c in "'\"":
            quote = c
            cur.append(c)
        elif c == "#" and (not cur or cur[-1] in (" ", "\t")):
            j = cmd.find("\n", i)
            i = n if j < 0 else j
            continue
        elif c in ";&|\n":
            segs.append("".join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    segs.append("".join(cur))
    return segs


def _tokens(seg, powershell):
    """shlex (posix) tokens of one segment, or None when it cannot be parsed."""
    try:
        lex = shlex.shlex(seg, posix=True)
        lex.whitespace_split = True
        lex.commenters = ""
        if powershell:
            lex.escape = "`"
        return list(lex)
    except ValueError:
        return None


def _base(tok):
    return re.split(r"[\\/]", tok)[-1]


def _is_review_argv(toks):
    """True when these tokens EXECUTE a codex-ask review (see rule 2 in the docstring)."""
    if not toks:
        return False
    i = 0
    while i < len(toks) and _ENV_ASSIGN.match(toks[i]):
        i += 1
    if i >= len(toks) or not _PYTHON.match(_base(toks[i])):
        return False
    launcher = _base(toks[i]).lower()
    i += 1
    if launcher in ("py", "py.exe") and i < len(toks) and _PY_VERSION.match(toks[i]):
        i += 1
    while i < len(toks) and toks[i] in _PY_FLAGS + _PY_FLAGS_ARG:
        i += 2 if toks[i] in _PY_FLAGS_ARG else 1
    if i >= len(toks) or _base(toks[i]).lower() != "codex-ask.py":
        return False
    args = toks[i + 1:]
    if any(a.partition("=")[0] in _INFO_FLAGS for a in args):
        return False
    vals = {}
    for j, a in enumerate(args):
        name, eq, val = a.partition("=")
        if name in ("--kind", "--cwd", "--prompt-file"):
            vals[name] = val if eq else (args[j + 1] if j + 1 < len(args) else "")
    def given(flag):
        v = vals.get(flag)
        return bool(v) and not v.startswith("-")
    return vals.get("--kind") in _REVIEW_KINDS and given("--cwd") and given("--prompt-file")


def is_codex_review(name, inp):
    """A Bash/PowerShell call with a segment that EXECUTES a codex-ask review (rule 2)."""
    if name not in SHELL_TOOLS or not isinstance(inp, dict):
        return False
    cmd = inp.get("command")
    if not isinstance(cmd, str):
        return False
    ps = name == "PowerShell"
    return any(_is_review_argv(_tokens(seg, ps)) for seg in _segments(cmd, ps))


class Ledger:
    """The artifacts this session has written, replayed in transcript order."""

    def __init__(self):
        self.seen = set()
        self.pending = 0
        self.docs_any = False

    def add(self, family, keys, is_create):
        """True when this write starts an artifact not written before in this session."""
        first_docs = family == "docs" and not self.docs_any
        if family == "docs":
            self.docs_any = True
        if keys & self.seen:
            self.seen |= keys
            return False
        self.seen |= keys
        if family != "docs":
            return True
        if is_create:
            if not keys:
                self.pending += 1
            return True
        if not keys:
            return first_docs
        if self.pending:
            self.pending -= 1
            return False
        return True


def _wanted_result(raw, want):
    """True when this raw line may carry the tool_result of a wanted call: one regex pass for
    its tool_use_id fields, each looked up in the `want` set."""
    return _RESULT_MARK in raw and any(
        rid.decode("utf-8", "replace") in want for rid in _RESULT_ID.findall(raw))


def read_history(path, current_id):
    """(writes, codex_positions) from the transcript: every CONFIRMED in-scope write and every
    CONFIRMED codex-ask review before the first occurrence of current_id, in line order
    (confirmed = its tool_result is in the transcript and is not an error). Raises when the
    transcript is unreadable."""
    with open(path, "rb") as fh:
        lines = fh.read().split(b"\n")
    uses = []                    # (pos, name, input, id, is_review), first occurrence of each id
    seen_ids = set()
    want = set()                 # ids of the uses whose results matter
    results = {}                 # id -> [result payloads]
    errored = set()
    before_current = True
    for pos, raw in enumerate(lines):
        if not (any(mk in raw for mk in _MARKERS) or _wanted_result(raw, want)):
            continue
        try:
            obj = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            continue
        msg = obj.get("message") if isinstance(obj, dict) else None
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "tool_use" and before_current:
                bid = block.get("id")
                if bid == current_id:
                    before_current = False
                    continue
                if not isinstance(bid, str) or bid in seen_ids:
                    continue
                seen_ids.add(bid)
                name, inp = block.get("name"), block.get("input")
                review = is_codex_review(name, inp)
                uses.append((pos, name, inp, bid, review))
                if review or name == ARTIFACT_TOOL or DOCS_TOOL.match(str(name)):
                    want.add(bid)
            elif kind == "tool_result":
                tid = block.get("tool_use_id")
                if isinstance(tid, str) and tid in want:
                    bucket = results.setdefault(tid, [])
                    bucket.append(block.get("content"))
                    if isinstance(obj.get("toolUseResult"), dict):
                        bucket.append(obj["toolUseResult"])
                    if block.get("is_error") is True:
                        errored.add(tid)
    writes, codex = [], []
    for pos, name, inp, bid, review in uses:
        confirmed = bid in results and bid not in errored
        if review:
            if confirmed:
                codex.append(pos)
            continue
        if not confirmed:
            continue
        w = write_of(name, inp, results.get(bid, []))
        if w is not None:
            writes.append((pos,) + w)
    return writes, codex


def decide(payload):
    """The card ("artifact" | "docs") when this call should get the hint, else None."""
    if not isinstance(payload, dict):
        return None
    current = write_of(payload.get("tool_name"), payload.get("tool_input"),
                       [payload.get("tool_response")])
    if current is None:
        return None
    family, keys, is_create = current
    card = family
    tool_use_id = payload.get("tool_use_id")
    transcript = payload.get("transcript_path")
    if not (isinstance(tool_use_id, str) and tool_use_id
            and isinstance(transcript, str) and transcript):
        return card              # no history to read: hint (the cheap direction)
    try:
        writes, codex = read_history(transcript, tool_use_id)
    except Exception:  # noqa: BLE001 -- an unreadable history must not cost the hint
        return card
    ledger = Ledger()
    for _pos, fam, ks, create in writes:
        ledger.add(fam, ks, create)
    if not ledger.add(family, keys, is_create):
        return None
    if writes:
        first_write = writes[0][0]
        if any(p > first_write for p in codex):
            return None
    return card


def log_hint(payload, card):
    """One metadata-only rule event per hint; any failure (no hooklib) is swallowed."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
    except Exception:  # noqa: BLE001 -- a half-run bootstrap must not cost the hint
        return
    def text(key):
        v = payload.get(key)
        return v if isinstance(v, str) else ""
    hooklib.rule_event(text("session_id"), text("cwd"), HOOK, card, "hint",
                       text("tool_use_id") or None)


def main():
    try:
        raw = sys.stdin.buffer.read()
        payload = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
        card = decide(payload)
        if card is None:
            return 0
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": HINT,
        }}) + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001 -- fail OPEN, see docstring
        return 0
    try:
        log_hint(payload, card)
    except Exception:  # noqa: BLE001 -- the hint is already written
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
