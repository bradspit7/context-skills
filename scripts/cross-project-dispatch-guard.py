#!/usr/bin/env python
"""cross-project-dispatch-guard.py -- PreToolUse guard: deny an Agent or Workflow dispatch whose
prompt or script names a project dir under the projects root that is a different git repo from
the session's own, until the user confirms it (UPGRADE-QUEUE 2026-10-09).

THE TRAP. Asked to act on "the new revised Codex audit", a session in the central tooling repo
found the audit in a website project, said so in one line, then ran a 44-agent page-build
Workflow (~8.8M subagent tokens) and a second Workflow writing into that project's worktree until
the user stopped it ("we are working in the wrong project..... why didnt you stop me"). The
session ran on the wrong project's rules, memory and docket while a session of that project
already existed. Noticing was
narrated, never acted on: no step compared the repo a dispatch writes into with the session's.

WHAT IT READS. Agent / Task: tool_input `prompt`, `description` and `cwd` (the full Agent schema
carries a `cwd` that sets where the agent runs; the model-facing schema omits it, an SDK caller
may not). Workflow: `script`, the file at `scriptPath` (relative paths resolve against the
session cwd; at most SCRIPT_READ_LIMIT bytes; a missing file reads as empty) and `args`
serialized as JSON. Matcher MATCHER; the harness maps the legacy `Task` to `Agent`.

HOW A PROJECT IS FOUND. The projects root ($CROSS_PROJECT_GUARD_ROOT, else DEFAULT_ROOT,
~/projects; tests point the variable at fixtures) in every spelling a prompt or script uses --
`C:/`, `C:\\`, the JSON/JS-escaped `C:\\\\` and git-bash `/c/`, separators mixable, case-insensitive -- followed by the LONGEST real
dir entry of the root (os.listdir) that the text continues with, case-insensitively, ending at
a name boundary (not followed by [A-Za-z0-9_-]). Dir names hold spaces ("CLIENT SITE -
Final version type v2"), so nothing splits on whitespace, and `<root>/Bx` is not the entry `B`.
Each found entry gets one bounded `git rev-parse --show-toplevel --git-common-dir`; its common
dir is compared with the session cwd's.

SILENT (no output) when: no text names the root; the target's common dir equals the session's
(a build worktree such as `../cu-<topic>` of the session's own repo passes); the target is not
a git repo of its own (git there resolves to no repo, a bare repo, or an enclosing repo); the
only mention is the `--repo` argument of a `file-inbox.py` call (central filing, G#181); the
Agent's subagent_type is `lean-reader` (it has no write tools); the target, or the repo it is a
worktree of, is listed in the session repo's `<toplevel>/.claude/dispatch-siblings.json`
(`{"siblings": ["<dir name under the root>", ...]}`; the central tooling repo lists its public
mirror); or the dispatch carries CU_CROSS_PROJECT_OK=<that entry, or its repo's dir name>.

THE RESPONSE IS A DENY, NOT AN ADVISORY, because an advisory arrives too late. Read from the
Claude Code 2.1.295 bundle: the tool-call routine is a plain `async function` (not a
generator); for each PreToolUse hook result it does
`case"additionalContext":if(!ms(s.agentContext))ct.push(Eo.message)`, where `ct` is the same
array the tool's own result is pushed onto, and returns `ct` only after the tool has run. A
Workflow returns at launch (`status: "async_launched"`), so an additionalContext would reach the
model together with the launch result, after the fan-out had started; `ms()` also drops it
outright for a delegated-observation subagent. `permissionDecision: "deny"` is decided before
the call runs and its reason becomes the tool result. The reason names the session's project
dir and each target, quotes the matched path, and splits the two cases: a dispatch that only
READS that project may be re-issued by the session itself with the marker, no user needed; one
that WRITES there (edits, commits, builds, generated files, a worktree of that repo; a page-build
or any write fan-out) needs the user's confirmation first, or goes to that project's session
(list_sessions). The marker overrides only for the project it names: a different target in the
same dispatch still fires.

THE WORKFLOW-SNAPSHOT CARD (UPGRADE-QUEUE 2026-10-15) rides on this hook because it already sees
every Workflow call (no second Python spawn per call). After the dispatch check, when it did
not deny, a Workflow call is handed to guard_cards.WORKFLOW_CARDS (guard_cards.py is the
authority for that predicate): a by-name call (`name`, no script, no scriptPath) whose
.claude/workflows/<name>.js or <name>.workflow.js shows in git status gets a NON-BLOCKING hint as
additionalContext -- a by-name run executes a snapshot (git HEAD or the session-start bytes;
which is not measured), not the uncommitted edit -- once per uncommitted version per session.
Its git calls share this hook's DEADLINE. It never denies, and any failure in it (a missing
guard_cards.py / hooklib.py included) is silent and leaves the dispatch check's verdict alone.

THE CODEX-ROUTE CARD (guard_cards.card_codex_route, mode deny) runs after the same dispatch
check, when it did not deny, for Agent and the legacy Task. A Claude reading helper
(subagent_type lean-reader, Explore or Plan) is DENIED unless one line of its brief opens with
`Route: Claude -- <reason>` naming a reason from guard_cards.ROUTE_REASONS, or `Codex refused
<call id>` that the Codex call log holds with a non-zero exit (calls.jsonl, then the records
still waiting in calls.pending/; read only for a cited refusal, never written). The deny names
the Codex helper command for a reading job Codex can do. Every other subagent type gets no
verdict; a checkout of a sensitive project is judged like any other. A pass logs action `log`
with reason route:<category>, a fail `deny` with its failure code. An unavailable card module or an error
evaluating the brief leaves the dispatch alone.

OUT OF REACH, by construction:
  - a Workflow given only a saved-workflow `name` (no script, no scriptPath): not resolved for
    the cross-project check (the snapshot card reads that name's project file, for its own
    question only).
  - a session cwd outside any git repo: there is no session repo to compare with, so silent.
  - a path the text never spells under the root: relative (`../B-growth`), assembled at run time
    (`ROOT + '/B'`, path.join), URL-encoded (`%20`), or read from a file the script opens.
  - nested `workflow('<name>')` calls inside a script, and Bash/PowerShell/Edit writes (other
    tools; this hook's matcher is dispatch tools only).
  - a git call that times out or exceeds the shared DEADLINE: that target reads as no repo.

Wiring: settings.example.json, PreToolUse, matcher MATCHER (an exact-name list: Claude Code reads
a matcher made only of [A-Za-z0-9_|, -] as names). Contract, as the sibling guards: a deny is
JSON on stdout, exit 0; the snapshot hint is JSON hookSpecificOutput.additionalContext (no
permissionDecision), exit 0, and never accompanies a deny; otherwise nothing on stdout, exit 0.
Each deny or marker override is one metadata-only line per target in
~/.claude/run/rule-events/<session>.jsonl via hooklib, with card "<session project> -> <target
dir>" and action "deny" or "override" (never the prompt); the snapshot card logs card
"workflow-snapshot", action "warn" (a repeat for the same bytes: "log"; never a name or path);
the route card logs card "codex-route", action "log" or "deny" with its reason code (never the
brief), and its deny is the same JSON deny on stdout.
Fail OPEN: bad JSON, missing fields, no git, a git error or timeout, or any exception -> exit 0,
nothing on stdout; a missing hooklib or an unwritable log skips only the log line. ASCII-only.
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

HOOK = "cross-project-dispatch-guard"
TOOLS = ("Workflow", "Agent", "Task")
AGENT_TOOLS = ("Agent", "Task")
MATCHER = "Workflow|Agent|Task"
DEFAULT_ROOT = os.path.join(os.path.expanduser("~"), "projects")
ROOT_ENV = "CROSS_PROJECT_GUARD_ROOT"
MARKER = "CU_CROSS_PROJECT_OK="
SIBLINGS_FILE = os.path.join(".claude", "dispatch-siblings.json")
READ_ONLY_AGENT_TYPES = ("lean-reader",)
AGENT_FIELDS = ("prompt", "description", "cwd")
SCRIPT_READ_LIMIT = 4 * 1024 * 1024
SIBLINGS_READ_LIMIT = 64 * 1024
INBOX_LOOKBACK = 2000
QUOTE_LIMIT = 160
GIT_TIMEOUT = 2.0     # seconds per git call
DEADLINE = 3.5        # seconds for all git calls together; bootstrap wires a 5 s hook timeout
MARK = "[" + HOOK + "]"
# The deny reason's two cases, one line each. A dispatch that only READS another project may be
# re-issued by the session itself; one that WRITES there needs the user (or that project's own
# session) first. Explore and Plan stay under the guard: they can write through Bash.
READ_CLAUSE = ("- If it only READS that project (no edits, no commits, no file writes there): "
               "re-issue it yourself with the marker %s. No user confirmation is needed.")
WRITE_CLAUSE = ("- If it WRITES there (edits, commits, builds, generated files, or a worktree of "
                "that repo; a page-build or any other write fan-out is this case): confirm with "
                "the user first, or hand the work to that project's session (list_sessions shows "
                "whether one is live; file a durable handoff packet -- target, scope, checks, zero "
                "personal data/secrets since commit-tree skips staged pre-commit hooks -- with "
                "file-inbox.py --repo <target-repo> --branch <default-branch> --auto-name "
                "--project <this-project> --message \"handoff: <topic>\" --content <tmpfile> and "
                "quote its FILED <sha> <branch>:<dest> receipt, rather than a message alone that "
                "can expire undelivered). Re-issue with %s only after the user confirms.")

_SEP = r"(?:/|\\{1,2})"
_DRIVE_ROOT_RE = re.compile(r"^([A-Za-z]):/(.*)$")
_POSIX_DRIVE_RE = re.compile(r"^/([a-zA-Z])(?=/|$)")
_NAME_CONTINUES = re.compile(r"[A-Za-z0-9_-]")
_PATH_TAIL = re.compile(r"[^\s'\"`<>|,;)\]}]*")
_JS_SUFFIXES = (".js", ".mjs", ".cjs")
_JS_REGEX_PREV = set("(,=:[!&|?{};+-*/%<>~^")
_JS_REGEX_KEYWORDS = frozenset((
    "return", "typeof", "case", "do", "else", "in", "of",
    "new", "delete", "void", "throw", "yield", "await", "default",
))
_JS_CONTROL_KEYWORDS = frozenset(("if", "while", "with"))
# `file-inbox.py ... --repo <path>`: the path is the --repo value when the text right before it
# is `--repo` plus a separator (space, `=`, or a quoted-argv `', '`), on the same logical line.
_INBOX_REPO_RE = re.compile(
    r"file-inbox\.py(?:[^\n]|\\\r?\n|`\r?\n)*?--repo\\?[\"']?(?:\s*,\s*|=|\s+)\\?[\"']?\Z")


def native_path(p):
    """On Windows, a git-bash `/c/...` path as `C:/...`; any other path unchanged."""
    if p and os.name == "nt":
        return _POSIX_DRIVE_RE.sub(lambda m: m.group(1).upper() + ":", p)
    return p


class Git(object):
    """`git -C <dir>` with GIT_* stripped, no prompts, and one deadline shared by every call."""

    def __init__(self):
        self.start = time.monotonic()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env["GIT_TERMINAL_PROMPT"] = "0"
        self.env["GIT_OPTIONAL_LOCKS"] = "0"

    def run(self, cwd, *args):
        """stdout stripped, or None on a non-zero exit, a timeout, a missing git or any error."""
        remaining = DEADLINE - (time.monotonic() - self.start)
        if remaining <= 0:
            return None
        try:
            r = subprocess.run(["git", "-C", cwd] + list(args), capture_output=True,
                               stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                               timeout=min(GIT_TIMEOUT, remaining), env=self.env)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        if r.returncode != 0:
            return None
        return r.stdout.strip()


def repo_info(git, path):
    """(toplevel, common dir), both absolute, or None outside a work tree."""
    out = git.run(path, "rev-parse", "--path-format=absolute", "--show-toplevel",
                  "--git-common-dir")
    lines = out.splitlines() if out else []
    if len(lines) != 2:
        return None
    return lines[0], lines[1]


def project_dir(common):
    """The main checkout of a repo from its common dir (the dir holding `.git`)."""
    c = common.replace("\\", "/").rstrip("/")
    if os.path.basename(c).lower() == ".git":
        return os.path.dirname(c)
    return c


def same_path(a, b):
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def root_regex(root):
    """The projects root with a trailing separator, in every spelling: drive form with `/`, `\\`
    or `\\\\` separators (mixable) and the git-bash `/<drive>/` form, case-insensitive."""
    norm = root.replace("\\", "/").rstrip("/")
    m = _DRIVE_ROOT_RE.match(norm)
    if m:
        parts = [re.escape(p) for p in m.group(2).split("/") if p]
        win = re.escape(m.group(1)) + ":" + _SEP + "".join(p + _SEP for p in parts)
        posix = "/" + re.escape(m.group(1)) + "/" + "".join(p + "/" for p in parts)
        return re.compile("(?:%s|%s)" % (win, posix), re.IGNORECASE)
    parts = [re.escape(p) for p in norm.split("/") if p]
    return re.compile("/" + "".join(p + "/" for p in parts), re.IGNORECASE)


def root_entries(root):
    """Dir names directly under root, longest first; [] when root cannot be listed."""
    try:
        names = os.listdir(root)
    except OSError:
        return []
    dirs = [n for n in names if os.path.isdir(os.path.join(root, n))]
    return sorted(dirs, key=len, reverse=True)


def entry_at(text, pos, entries):
    """The longest entry the text continues with at pos (case-insensitive) that ends at a name
    boundary, or None."""
    for name in entries:
        end = pos + len(name)
        if text[pos:end].lower() != name.lower():
            continue
        if end < len(text) and _NAME_CONTINUES.match(text[end]):
            continue                     # '<root>/Bx' is not the entry 'B'
        return name
    return None


def is_js_path(path):
    """True when `path` names a JavaScript source file whose comments are JS syntax."""
    return isinstance(path, str) and path.lower().endswith(_JS_SUFFIXES)


def strip_js_comments(src):
    """Return `src` with JS `//` and `/* ... */` comments replaced by spaces (preserving
    newlines), respecting single-quoted, double-quoted, template-literal (including nested
    `${...}` expressions) and regex literals (including after control-flow conditions like
    `if (...)`, `while (...)`, `for (...)`, `for await (...)`, `with (...)`) so `//` or `/*`
    inside a literal is never treated as a comment (UPGRADE-NEXT 2026-10-28). On uncertain or
    unterminated syntax (unclosed block comment, regex, string or unbalanced paren), retains
    remaining source rather than erasing potentially executable text."""
    if "//" not in src and "/*" not in src:
        return src
    n = len(src)
    out = []
    tpl_stack = []
    paren_stack = []
    in_tpl = False
    prev = ""
    i = 0
    while i < n:
        if in_tpl:
            c = src[i]
            if c == "\\":
                out.append(src[i:i + 2])
                i += 2
                continue
            if c == "`":
                out.append(c)
                i += 1
                in_tpl = False
                prev = "v"
                continue
            if c == "$" and i + 1 < n and src[i + 1] == "{":
                out.append("${")
                i += 2
                tpl_stack.append((0, paren_stack))
                paren_stack = []
                in_tpl = False
                prev = "{"
                continue
            out.append(c)
            i += 1
            continue
        c = src[i]
        if c in " \t\r\n":
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            j = src.find("\n", i + 2)
            j = n if j < 0 else j
            out.append(" ")
            i = j
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            if j < 0:
                out.append(src[i:])
                break
            j += 2
            nl = src.count("\n", i, j)
            out.append("\n" * nl if nl else " ")
            i = j
            continue
        if c in "'\"":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                if src[j] == "\\":
                    j += 3 if src[j + 1:j + 3] == "\r\n" else 2
                else:
                    j += 1
            if j >= n or src[j] != c:
                out.append(src[i:])
                break
            end = j + 1
            out.append(src[i:end])
            i = end
            prev = "v"
            continue
        if c == "`":
            out.append(c)
            i += 1
            in_tpl = True
            continue
        if c == "/" and (prev == "" or prev == "k" or prev in _JS_REGEX_PREV):
            j = i + 1
            in_class = False
            ok = False
            while j < n:
                ch = src[j]
                if ch in "\r\n\u2028\u2029":
                    break
                if ch == "\\":
                    if j + 1 >= n or src[j + 1] in "\r\n\u2028\u2029":
                        break
                    j += 2
                    continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    ok = True
                    break
                j += 1
            if ok:
                j += 1
                while j < n and (src[j].isalnum() or src[j] == "_"):
                    j += 1
                out.append(src[i:j])
                i = j
                prev = "v"
                continue
            out.append(src[i:])
            break
        if c == "(":
            paren_stack.append(prev in ("cf", "for"))
            out.append(c)
            i += 1
            prev = c
            continue
        if c == ")":
            if not paren_stack:
                out.append(src[i:])
                break
            is_cf = paren_stack.pop()
            out.append(c)
            i += 1
            prev = "k" if is_cf else ")"
            continue
        if c in "+-" and i + 1 < n and src[i + 1] == c:
            out.append(src[i:i + 2])
            i += 2
            prev = "v"
            continue
        if c == "{" and tpl_stack:
            depth, saved = tpl_stack[-1]
            tpl_stack[-1] = (depth + 1, saved)
            out.append(c)
            i += 1
            prev = c
            continue
        if c == "}" and tpl_stack:
            depth, saved = tpl_stack[-1]
            if depth == 0:
                if paren_stack:
                    out.append(src[i:])
                    break
                tpl_stack.pop()
                paren_stack = saved
                out.append(c)
                i += 1
                in_tpl = True
                continue
            tpl_stack[-1] = (depth - 1, saved)
            out.append(c)
            i += 1
            prev = c
            continue
        if c.isalnum() or c in "_$":
            j = i + 1
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            word = src[i:j]
            out.append(word)
            if prev == ".":
                prev = "v"
            elif word == "for":
                prev = "for"
            elif word in _JS_CONTROL_KEYWORDS or (word == "await" and prev == "for"):
                prev = "cf"
            elif word in _JS_REGEX_KEYWORDS:
                prev = "k"
            else:
                prev = "v"
            i = j
            continue
        out.append(c)
        prev = c
        i += 1
    return "".join(out)


def dispatch_texts(tool_name, tool_input, cwd):
    """The texts this dispatch carries: Agent fields, or a Workflow's script, scriptPath file
    and args. Returns (scan_texts, marker_texts): for a Workflow's inline script and .js
    scriptPath, scan_texts has JS comments stripped so example paths in comments never deny,
    while marker_texts keeps raw script text so a CU_CROSS_PROJECT_OK=<dir> comment still
    overrides."""
    if tool_name in AGENT_TOOLS:
        texts = [tool_input[k] for k in AGENT_FIELDS if isinstance(tool_input.get(k), str)]
        return texts, texts
    texts = []
    raw_js = []
    script = tool_input.get("script")
    if isinstance(script, str):
        raw_js.append(script)
        texts.append(strip_js_comments(script))
    script_path = tool_input.get("scriptPath")
    if isinstance(script_path, str) and script_path:
        body = read_script(script_path, cwd)
        if body:
            if is_js_path(script_path):
                raw_js.append(body)
                texts.append(strip_js_comments(body))
            else:
                texts.append(body)
    args = tool_input.get("args")
    if args is not None:
        texts.append(args if isinstance(args, str) else json.dumps(args, ensure_ascii=False))
    return texts, raw_js + texts


def read_script(path, cwd):
    """A bounded read of the scriptPath file; "" when it cannot be read."""
    path = native_path(path)
    if not os.path.isabs(path):
        path = os.path.join(cwd, path)
    try:
        with open(path, "rb") as fh:
            return fh.read(SCRIPT_READ_LIMIT).decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return ""


def mentions(texts, rx, entries):
    """[(entry, quoted path)] for each mention of a root entry, in order, skipping a mention that
    is the --repo argument of a file-inbox.py call."""
    found = []
    for text in texts:
        for m in rx.finditer(text):
            if _INBOX_REPO_RE.search(text, max(0, m.start() - INBOX_LOOKBACK), m.start()):
                continue                 # central filing: file-inbox.py --repo <path>
            name = entry_at(text, m.end(), entries)
            if name is None:
                continue
            tail = _PATH_TAIL.match(text, m.end() + len(name))
            found.append((name, text[m.start():tail.end()][:QUOTE_LIMIT]))
    return found


def confirmed_names(texts, entries):
    """Lower-cased entry names a CU_CROSS_PROJECT_OK=<name> marker in the texts names."""
    out = set()
    for text in texts:
        i = text.find(MARKER)
        while i >= 0:
            j = i + len(MARKER)
            if j < len(text) and text[j] in "\"'":
                j += 1
            name = entry_at(text, j, entries)
            if name is not None:
                out.add(name.lower())
            i = text.find(MARKER, j)
    return out


def declared_siblings(toplevel):
    """Lower-cased dir names in <toplevel>/.claude/dispatch-siblings.json; empty when absent or
    malformed."""
    try:
        with open(os.path.join(toplevel, SIBLINGS_FILE), "rb") as fh:
            data = json.loads(fh.read(SIBLINGS_READ_LIMIT).decode("utf-8-sig"))
    except (OSError, ValueError):
        return set()
    names = data.get("siblings") if isinstance(data, dict) else None
    if not isinstance(names, list):
        return set()
    return {n.strip().lower() for n in names if isinstance(n, str) and n.strip()}


def deny_reason(tool_name, cwd, session_dir, denied):
    lines = [MARK + " This %s dispatch names a path in a different git repo from this "
                    "session's." % tool_name,
             "Session project: %s (cwd %s)." % (session_dir, cwd.replace("\\", "/"))]
    for entry, path, proj_dir, quoted in denied:
        of = "" if os.path.basename(proj_dir).lower() == entry.lower() else (
            " (a worktree of %s)" % proj_dir)
        lines.append('Target: %s%s, matched "%s".' % (path, of, quoted))
    markers = " and ".join(MARKER + d[0] for d in denied)
    lines.append("A dispatch into another project runs on this session's rules, memory and "
                 "docket, not that project's. What to do depends on what it does there:")
    lines.append(READ_CLAUSE % markers)
    lines.append(WRITE_CLAUSE % markers)
    lines.append("The marker goes literally in the prompt or script and overrides only for the "
                 "project it names.")
    return "\n".join(lines)


def decide(payload, git=None):
    """(deny reason or None, [(action, card)] to log), or None when there is nothing to say.
    `git`: a Git whose deadline this check shares (main passes one to the snapshot card too)."""
    if not isinstance(payload, dict) or payload.get("tool_name") not in TOOLS:
        return None
    tool_name = payload["tool_name"]
    tool_input = payload.get("tool_input")
    cwd = payload.get("cwd")
    if not isinstance(tool_input, dict) or not isinstance(cwd, str) or not cwd:
        return None
    cwd = native_path(cwd)
    if not os.path.isdir(cwd):
        return None
    if tool_name in AGENT_TOOLS and tool_input.get("subagent_type") in READ_ONLY_AGENT_TYPES:
        return None                      # no write tools: it cannot write anywhere
    texts, marker_texts = dispatch_texts(tool_name, tool_input, cwd)
    root = native_path(os.environ.get(ROOT_ENV) or DEFAULT_ROOT)
    rx = root_regex(root)
    if not any(rx.search(t) for t in texts):
        return None
    entries = root_entries(root)
    found = mentions(texts, rx, entries)
    if not found:
        return None
    if git is None:
        git = Git()
    session = repo_info(git, cwd)
    if session is None:
        return None                      # cwd outside any repo: nothing to compare with
    s_top, s_common = session
    session_dir = project_dir(s_common)
    session_name = os.path.basename(session_dir)
    siblings = declared_siblings(s_top)
    confirmed = confirmed_names(marker_texts, entries)
    denied, events, seen = [], [], set()
    for entry, quoted in found:
        if entry.lower() in seen:
            continue
        seen.add(entry.lower())
        path = os.path.join(root, entry).replace("\\", "/")
        info = repo_info(git, path)
        if info is None or not same_path(info[0], path):
            continue                     # not a git repo of its own
        t_top, t_common = info
        if same_path(t_common, s_common):
            continue                     # the session's own repo, or a worktree of it
        proj_dir = project_dir(t_common)
        names = {entry.lower(), os.path.basename(proj_dir).lower()}
        if names & siblings:
            continue                     # a declared sibling of the session's repo
        card = "%s -> %s" % (session_name, entry)
        if names & confirmed:
            events.append(("override", card))
            continue
        denied.append((entry, path, proj_dir, quoted))
        events.append(("deny", card))
    if not events:
        return None
    if not denied:
        return None, events
    return deny_reason(tool_name, cwd, session_dir, denied), events


def log_events(payload, events):
    """One metadata-only rule event per match; any failure (no hooklib) is swallowed."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
    except Exception:  # noqa: BLE001 -- a half-run bootstrap must not cost the deny
        return
    def text(key):
        v = payload.get(key)
        return v if isinstance(v, str) else ""
    for action, card in events:
        hooklib.rule_event(text("session_id"), text("cwd"), HOOK, card, action,
                           text("tool_use_id") or None)


def snapshot_hint(payload, git):
    """guard_cards.WORKFLOW_CARDS for a Workflow call this hook did not deny: the
    workflow-snapshot hint as additionalContext (never a deny) plus its rule event, with its git
    calls on this hook's deadline. Silent on any failure, a missing guard_cards.py included."""
    try:
        if not isinstance(payload, dict) or payload.get("tool_name") != "Workflow":
            return
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import guard_cards
        ctx = guard_cards.WorkflowCtx.from_tool_input(
            payload.get("tool_name"), payload.get("tool_input"), payload.get("cwd"), git=git.run)
        if ctx is None:
            return
        verdicts = guard_cards.evaluate(ctx, cards=guard_cards.WORKFLOW_CARDS)
        verdicts = guard_cards.workflow_once(payload, verdicts, ctx)
        out = guard_cards.reply(verdicts)
        if out is not None:
            sys.stdout.write(json.dumps(out) + "\n")
            sys.stdout.flush()
        guard_cards.log_verdicts(payload, HOOK, verdicts)
    except Exception:  # noqa: BLE001 -- a hint never costs the call
        return


def agent_route(payload):
    """guard_cards.AGENT_CARDS for an Agent/Task dispatch this hook did not deny (the legacy
    Task name included): the codex-route card's deny on stdout, and one rule event per verdict.
    Silent on any failure, a missing guard_cards.py included."""
    try:
        if not isinstance(payload, dict) or payload.get("tool_name") not in AGENT_TOOLS:
            return
        here = os.path.dirname(os.path.abspath(__file__))
        if not os.path.isfile(os.path.join(here, "guard_cards.py")):
            return
        sys.path.insert(0, here)
        import guard_cards
        ctx = guard_cards.AgentCtx.from_tool_input(payload["tool_name"], payload.get("tool_input"),
                                                   payload.get("cwd"))
        if ctx is None:
            return
        raise_card, _ = guard_cards.test_knobs("CODEX_ROUTE")
        verdicts = guard_cards.evaluate(ctx, raise_card=raise_card, cards=guard_cards.AGENT_CARDS)
        guard_cards.log_verdicts(payload, HOOK, verdicts)
        out = guard_cards.reply(verdicts)
        if out is not None:
            sys.stdout.write(json.dumps(out) + "\n")
    except Exception:  # the dispatch decision is already final
        return


def main():
    try:
        raw = sys.stdin.buffer.read()
        payload = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
        git = Git()
        result = decide(payload, git)
        reason, events = (None, []) if result is None else result
        if reason is not None:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }}) + "\n")
            sys.stdout.flush()
    except Exception:  # noqa: BLE001 -- fail OPEN, see docstring
        return 0
    if events:
        try:
            log_events(payload, events)
        except Exception:  # noqa: BLE001 -- the deny is already written
            pass
    if reason is None:
        snapshot_hint(payload, git)
        agent_route(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
