"""rewrite_oracle.py -- the independent, parse-only oracles behind guard-replay --rewrite-check.

The session-trailer card decides which bytes of a shell command are an executed `git commit`
and inserts the commit responsibility record's trailer there (design revision 4, component
1). This module checks that decision against parsers that share none of the card's code
(hooklib's lexer): mvdan/sh, the parser inside `shfmt` (`shfmt -ln bash --to-json`, one
process per command, from the shfmt-py wheel in a test-only virtual environment), for Bash
tool calls, and PowerShell's own parser (oracle-powershell.ps1, beside this module) for
PowerShell tool calls. Both certify PARSE POSITION, not execution.

Why not tree-sitter-bash, which design revision 4 named: over this estate's corpus
(a laptop, 2026-10-29) tree-sitter-bash 0.25.1 could not parse 70 of 1,746 rewritten
calls, all of them the house commit shape `git commit -F - <<'EOF' 2>&1 | tail -3; echo ...`
(a heredoc followed by another redirect or command on its line), and silently misparsed one
more: three later lines (`git status`, `git add`, `git commit ...`) read as arguments of an
earlier `cut`, with no error flag, which showed up as a false rewrite. mvdan/sh parsed every
one of them as bash does.

E, the oracle's set of commit sites: the start offset of every `commit` subcommand word of a
git call in command position. A git call is a command whose name is `git` / `git.exe` (any
directory), reached directly or through a Bash exec wrapper (command, exec, env, nohup,
time, nice, timeout, stdbuf). git's global options are skipped by an arity table derived
from the installed git(1) page and probed against the installed git (git_arg_opts), never
copied from the card. A call whose option or subcommand position holds a word the shell
decides at run time is UNCERTAIN: neither in E nor a gap.

For a rewritten call the module also checks the rewrite itself:
  edits     the card's reported replacements reproduce its rewrite exactly, each replaces
            the word `commit` and keeps it (the inserted text is a prefix and a suffix);
  re-parse  the rewritten command, parsed by the same parser, is the original tree plus
            only the inserted nodes: every other node maps back to an original node of the
            same type and range, no node straddles an insertion, each insertion's nodes hang
            off the git command of their own site, no parse error appears, and E maps back
            unchanged (the stamped call is still a git commit call).
Each replayed call is evaluated with its own placeholder session ids (placeholder_ids), and
each of its sites is attributed by its own inserted span, so a stamp that lands on the
wrong call or the wrong site cannot be credited to another.
"""
import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
PS_ORACLE = os.path.join(HERE, "oracle-powershell.ps1")
REQUIREMENTS = os.path.join(HERE, "rewrite-oracle-requirements.txt")
VENV_DIR = os.path.join(os.path.expanduser("~"), ".claude", "run", "rewrite-oracle-venv")
ORACLE_TIMEOUT = 3600
SHFMT_TIMEOUT = 60
SHFMT_WORKERS = 8
COMMIT = "commit"
GIT_NAMES = frozenset(("git", "git.exe"))
PLACEHOLDER_NS = uuid.UUID("6b1f0d4e-2a8c-4d1e-9f3b-7c5a0e2d9b41")


class OracleError(Exception):
    """The oracle could not run: the check is INVALID, never a pass."""


def default_shfmt():
    env = os.environ.get("REWRITE_ORACLE_SHFMT")
    if env:
        return env
    return os.path.join(VENV_DIR, "Scripts" if os.name == "nt" else "bin",
                        "shfmt.exe" if os.name == "nt" else "shfmt")


def setup_hint():
    py = os.path.join(VENV_DIR, "Scripts" if os.name == "nt" else "bin",
                      "python.exe" if os.name == "nt" else "python")
    return 'py -3 -m venv "%s" && "%s" -m pip install -r "%s"' % (VENV_DIR, py, REQUIREMENTS)


def placeholder_ids(n):
    """(cli id, app id) for replayed call n: valid in the card's format, unique per call."""
    return (str(uuid.uuid5(PLACEHOLDER_NS, "cli-%d" % n)),
            "local_" + str(uuid.uuid5(PLACEHOLDER_NS, "app-%d" % n)))


# --------------------------------------------------------------------------- #
# git's global options that take their value as the NEXT word
# --------------------------------------------------------------------------- #

_ARG_OPTS = None
# A value each probe can pass where git checks the value's shape.
_PROBE_VALUES = {"-c": "a.b=c", "--config-env": "core.x=HOME", "--attr-source": "HEAD"}


def git_arg_opts():
    """The set derived from the installed git(1) page (`-X <arg>` / `--x=<arg>` entries),
    each probed as `git <opt> <value> version`: it takes a separate value when that prints
    the version. Raises OracleError when the page cannot be read."""
    global _ARG_OPTS
    if _ARG_OPTS is not None:
        return _ARG_OPTS
    try:
        html_dir = subprocess.run(["git", "--html-path"], capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=30).stdout.strip()
        with open(os.path.join(html_dir, "git.html"), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except (OSError, subprocess.SubprocessError) as exc:
        raise OracleError("git(1) unreadable: %r" % (exc,))
    text = re.sub(r"<[^>]*>", "", text)
    cands = set(re.findall(r"(?m)^(-[A-Za-z]|--[a-z][a-z-]*)(?:=| )&lt;", text))
    if not cands:
        raise OracleError("git(1) read, but no option with a value found in it")
    accepted = set()
    for opt in sorted(cands):
        r = subprocess.run(["git", opt, _PROBE_VALUES.get(opt, "."), "version"],
                           capture_output=True, encoding="utf-8", errors="replace",
                           timeout=30, cwd=HERE)
        if r.returncode == 0 and r.stdout.startswith("git version"):
            accepted.add(opt)
    if "-C" not in accepted or "-c" not in accepted:
        raise OracleError("git(1) probe found no -C / -c: %s" % sorted(accepted))
    _ARG_OPTS = frozenset(accepted)
    return _ARG_OPTS


# --------------------------------------------------------------------------- #
# Running the parsers
# --------------------------------------------------------------------------- #

def utf16_to_cp(text):
    """A function mapping a .NET (UTF-16) offset of `text` to its code-point index."""
    if all(ord(c) <= 0xFFFF for c in text):
        return lambda u: u
    table = []
    for i, ch in enumerate(text):
        table.extend([i] * (2 if ord(ch) > 0xFFFF else 1))
    table.append(len(text))
    return lambda u: table[u]


def byte_to_cp(text):
    """A function mapping a UTF-8 byte offset of `text` to its code-point index."""
    if all(ord(c) < 0x80 for c in text):
        return lambda b: b
    table = []
    for i, ch in enumerate(text):
        table.extend([i] * len(ch.encode("utf-8")))
    table.append(len(text))
    return lambda b: table[b]


# --- Bash: mvdan/sh's syntax tree (shfmt --to-json) ---------------------------------------

# Inside double quotes a backslash escapes only these (bash(1), QUOTING).
_DQ_ESCAPABLE = "$`\"\\\n"
# The list a node sits in names the node when shfmt gives it no "Type" (Stmt, Word, ...).
_UNTYPED = {"Stmts": "Stmt", "Args": "Word", "Assigns": "Assign", "Redirs": "Redirect",
            "Elems": "ArrayElem", "Words": "Word", "Items": "CaseItem", "Patterns": "Word"}
_SHAPE_TYPES = frozenset(("CmdSubst", "ProcSubst", "Subshell", "Block", "IfClause",
                          "WhileClause", "ForClause", "CaseClause", "FuncDecl", "ArrayExpr",
                          "DeclClause", "TimeClause", "CoprocClause", "BinaryCmd", "ArithmExp",
                          "ParamExp"))


def _unescape(raw, quoted):
    out, i = [], 0
    while i < len(raw):
        ch = raw[i]
        if ch == "\\" and i + 1 < len(raw) and (not quoted or raw[i + 1] in _DQ_ESCAPABLE):
            if raw[i + 1] != "\n":
                out.append(raw[i + 1])
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _splits(part):
    """True when a part inside double quotes can still produce several words: "$@",
    "$*", "${a[@]}", "${a[*]}" (bash(1), Special Parameters and Arrays)."""
    if part.get("Type") != "ParamExp":
        return False
    name = (part.get("Param") or {}).get("Value")
    index = part.get("Index") or {}
    idx = "".join(p.get("Value", "") for p in index.get("Parts") or () if p.get("Type") == "Lit")
    return name in ("@", "*") or idx in ("@", "*")


def _word_value(word):
    """(literal value or None, quoted, single) of a shfmt Word. value is None when the shell
    decides it at run time (an expansion, a substitution, $'...'). single says the word is
    exactly ONE argument whatever it expands to: every expansion sits inside double quotes and
    none of them is "$@"-like. An unquoted expansion is field-split and globbed, so it can be
    zero words or several, which moves every word after it (Codex 20261029-124247-4b2e5a)."""
    vals, quoted, single = [], False, True
    for part in word.get("Parts") or ():
        t = part.get("Type")
        if t == "Lit":
            if vals is not None:
                vals.append(_unescape(part.get("Value", ""), False))
        elif t == "SglQuoted" and not part.get("Dollar"):
            quoted = True
            if vals is not None:
                vals.append(part.get("Value", ""))
        elif t == "DblQuoted" and not part.get("Dollar"):
            quoted = True
            for q in part.get("Parts") or ():
                if q.get("Type") == "Lit":
                    if vals is not None:
                        vals.append(_unescape(q.get("Value", ""), True))
                else:
                    vals = None
                    if _splits(q):
                        single = False
        else:
            vals = None
            single = False
    return (None if vals is None else "".join(vals)), quoted, single


def _is_node(obj):
    return isinstance(obj, dict) and "Pos" in obj and "End" in obj


def _attrs(obj):
    """A node's own scalar fields (Background, Negated, Op, Value, Dollar, ...): what the
    re-parse must also preserve, beyond types and ranges (Codex: `git commit &` kept every
    type and range and changed only Stmt.Background)."""
    return sorted((k, v) for k, v in obj.items()
                  if k != "Type" and isinstance(v, (str, int, float, bool)))


def shfmt_result(text, tree):
    """The generic parse result (commands, nodes) for one shfmt syntax tree. A node row is
    [type, start, end, parent index, attributes]."""
    cp = byte_to_cp(text)
    nodes, commands = [], []
    stack = [(tree, "File", -1, ())]
    while stack:
        obj, label, parent, ancestors = stack.pop()
        idx = len(nodes)
        # A Stmt is untyped and sits under several keys (Stmts, X, Y, Stmt, Cond, Do, ...).
        typ = obj.get("Type") or ("Stmt" if "Cmd" in obj or "Position" in obj else label)
        nodes.append([typ, cp(obj["Pos"]["Offset"]), cp(obj["End"]["Offset"]), parent,
                      _attrs(obj)])
        if typ == "CallExpr":
            els = []
            for w in obj.get("Args") or ():
                v, q, one = _word_value(w)
                els.append([cp(w["Pos"]["Offset"]), cp(w["End"]["Offset"]), v, q, one])
            stmt = next((a for a in reversed(ancestors) if a[0] == "Stmt"), None)
            ctx = sorted(set(a[0] for a in ancestors if a[0] in _SHAPE_TYPES))
            if stmt is not None and stmt[1].get("Background"):
                ctx.append("background")
            heredoc = stmt is not None and any(
                isinstance(r, dict) and r.get("Hdoc") for r in stmt[1].get("Redirs") or ())
            commands.append({"el": els, "ctx": ctx, "heredoc": bool(heredoc)})
        here = ancestors + ((typ, obj),)
        kids = []
        for key, val in obj.items():
            if key in ("Pos", "End"):
                continue
            if _is_node(val):
                kids.append((val, key))
            elif isinstance(val, list):
                kids.extend((v, _UNTYPED.get(key, key)) for v in val if _is_node(v))
        for child, child_label in reversed(kids):
            stack.append((child, child_label, idx, here))
    commands.sort(key=lambda c: c["el"][0][0] if c["el"] else -1)
    return {"error": False, "commands": commands, "nodes": nodes}


def _offsets_only(obj):
    """The tree with each position reduced to {"Offset": n}: Line and Col are never read,
    and dropping them keeps a recorded tree small."""
    if isinstance(obj, dict):
        if "Offset" in obj and set(obj) <= {"Offset", "Line", "Col"}:
            return {"Offset": obj["Offset"]}
        return dict((k, _offsets_only(v)) for k, v in obj.items())
    if isinstance(obj, list):
        return [_offsets_only(v) for v in obj]
    return obj


def shfmt_tree(shfmt, text):
    """shfmt's syntax tree for one command (positions reduced to byte offsets), or None when
    shfmt rejects it as bash it cannot parse. Raises subprocess.TimeoutExpired."""
    r = subprocess.run([shfmt, "-ln", "bash", "--to-json"], input=text.encode("utf-8"),
                       capture_output=True, timeout=SHFMT_TIMEOUT)
    if r.returncode != 0:
        return None
    return _offsets_only(json.loads(r.stdout.decode("utf-8")))


def bash_result(text, tree, want_nodes=True):
    """The generic parse result for a shfmt tree (None: a syntax error)."""
    if tree is None:
        return {"error": True, "why": "syntax", "commands": [], "nodes": []}
    res = shfmt_result(text, tree)
    if not want_nodes:
        res.pop("nodes")
    return res


def _shfmt_one(shfmt, text, want_nodes):
    try:
        tree = shfmt_tree(shfmt, text)
    except subprocess.TimeoutExpired:
        return {"error": True, "why": "timeout", "commands": [], "nodes": []}
    return bash_result(text, tree, want_nodes)


def run_bash(requests, shfmt=None):
    shfmt = shfmt or default_shfmt()
    if not os.path.isfile(shfmt):
        raise OracleError("no shfmt at %s; create the virtual environment with: %s"
                          % (shfmt, setup_hint()))
    try:
        probe = subprocess.run([shfmt, "--version"], capture_output=True, encoding="utf-8",
                               errors="replace", timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OracleError("shfmt did not run: %r" % (exc,))
    if probe.returncode != 0:
        raise OracleError("shfmt --version exited %s" % probe.returncode)
    with ThreadPoolExecutor(max_workers=SHFMT_WORKERS) as pool:
        futures = {rid: pool.submit(_shfmt_one, shfmt, text, nodes)
                   for rid, text, nodes in requests}
        return {rid: f.result() for rid, f in futures.items()}


def run_oracle(tool, requests, shfmt=None):
    """{id: result} for [(id, text, want_nodes)] parsed by the tool's oracle. Raises
    OracleError when the parser cannot run or answers for a different set of ids."""
    if not requests:
        return {}
    if tool == "Bash":
        results = run_bash(requests, shfmt)
        if set(results) != set(r[0] for r in requests):
            raise OracleError("Bash oracle answered %d of %d requests" % (len(results),
                                                                          len(requests)))
        return results
    if tool != "PowerShell":
        raise OracleError("no oracle for tool %r" % tool)
    work = tempfile.mkdtemp(prefix="rewrite-oracle-")
    try:
        src, out = os.path.join(work, "in.jsonl"), os.path.join(work, "out.jsonl")
        texts = {}
        with open(src, "w", encoding="utf-8", newline="\n") as fh:
            for rid, text, nodes in requests:
                texts[rid] = text
                fh.write(json.dumps({"id": rid, "text": text, "nodes": bool(nodes)},
                                    ensure_ascii=True) + "\n")
        cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
               "Bypass", "-File", PS_ORACLE, "-In", src, "-Out", out]
        try:
            r = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace",
                               timeout=ORACLE_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as exc:
            raise OracleError("%s oracle did not run: %r" % (tool, exc))
        if r.returncode != 0 or not os.path.isfile(out):
            raise OracleError("%s oracle exited %s: %s" % (tool, r.returncode,
                                                           (r.stderr or "")[-600:]))
        results = {}
        with open(out, encoding="utf-8-sig") as fh:
            for line in fh:
                if line.strip():
                    res = json.loads(line)
                    results[res["id"]] = res
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if set(results) != set(texts):
        raise OracleError("%s oracle answered %d of %d requests" % (tool, len(results),
                                                                      len(texts)))
    for rid, res in results.items():
        conv = utf16_to_cp(texts[rid])
        for c in res["commands"]:
            els = []
            for s, e, v, q in c["el"]:
                val = None if v is None else base64.b64decode(v).decode("utf-8")
                # A variable PowerShell hands a native command can be an array: several
                # arguments. A quoted string is always one.
                els.append([conv(s), conv(e), val, q, val is not None or bool(q)])
            c["el"] = els
        if "nodes" in res:
            res["nodes"] = [[r[0], conv(r[1]), conv(r[2]), r[3], r[4] if len(r) > 4 else ""]
                            for r in res["nodes"]]
    return results


# --------------------------------------------------------------------------- #
# E: the commit sites of a parse
# --------------------------------------------------------------------------- #

_ENV_ASSIGN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
# git's global options that SELECT what runs, so the word after them is not a subcommand:
# each prints or acts and exits (git(1): -v / --version, -h / --help, --exec-path with no
# value, --html-path, --man-path, --info-path, --list-cmds=). Skipping them as plain flags
# read `git --version commit` (which prints the version) as a commit (Codex 124247-4b2e5a).
GIT_SELECTORS = frozenset(("-v", "--version", "-h", "--help", "--exec-path", "--html-path",
                           "--man-path", "--info-path"))
WRAPPERS = frozenset(("command", "exec", "env", "nohup", "time", "nice", "timeout", "stdbuf"))


def _base(value):
    return re.split(r"[\\/]", value)[-1].lower() if value is not None else None


def _selector(value):
    return value in GIT_SELECTORS or value.startswith("--list-cmds")


def _skip_wrapper(els):
    """(remaining elements, status) after one Bash exec wrapper at els[0], or (None, 'ok')
    when els[0] is not one. status: 'ok', 'lookup' (command -v: not a call) or 'uncertain'
    (an option or operand the wrapper consumes may be several words, or none)."""
    name = _base(els[0][2])
    if name not in WRAPPERS:
        return None, "ok"
    vals = [e[2] for e in els]
    j = 1
    if name == "command":
        while j < len(els) and vals[j] is not None and vals[j].startswith("-") and vals[j] != "-":
            if "v" in vals[j] or "V" in vals[j]:
                return [], "lookup"
            j += 1
    elif name == "exec":
        while j < len(els) and vals[j] is not None and vals[j].startswith("-"):
            j += 2 if vals[j] == "-a" else 1
    elif name == "env":
        while j < len(els):
            v = vals[j]
            if v is None:
                return [], "uncertain"
            if v in ("-u", "--unset", "-C", "--chdir"):
                j += 2
            elif v in ("-S", "--split-string") or v.startswith("-S") or v.startswith("--split"):
                return [], "uncertain"
            elif v == "-" or (v.startswith("-") and len(v) > 1) or _ENV_ASSIGN.match(v):
                j += 1
            else:
                break
    elif name == "nohup":
        if j < len(els) and vals[j] == "--":
            j += 1
    elif name == "time":
        while j < len(els) and vals[j] in ("-p", "--"):
            j += 1
    elif name == "nice":
        while j < len(els) and vals[j] is not None and vals[j].startswith("-"):
            j += 2 if vals[j] in ("-n", "--adjustment") else 1
    elif name == "timeout":
        while j < len(els) and vals[j] is not None and vals[j].startswith("-"):
            j += 2 if vals[j] in ("-s", "-k", "--signal", "--kill-after") else 1
        j += 1                                    # the duration
    elif name == "stdbuf":
        while j < len(els) and vals[j] is not None and vals[j].startswith("-"):
            j += 2 if vals[j] in ("-i", "-o", "-e") else 1
    if not all(e[4] for e in els[1:j]):
        return [], "uncertain"
    return els[j:], "ok"


def git_subcommand(els, arg_opts, tool):
    """(index of the subcommand element, status) for one parsed command: status 'git',
    'not-git', 'lookup' or 'uncertain'. Every word before the subcommand must be exactly one
    argument with a known value, or its position is not fixed by the parse."""
    wrapped = False
    while els:
        if els[0][2] is None:
            return None, "uncertain" if wrapped else "not-git"
        if tool != "Bash":
            break
        rest, status = _skip_wrapper(els)
        if rest is None:
            break
        if status != "ok":
            return None, status
        els, wrapped = rest, True
    if not els or _base(els[0][2]) not in GIT_NAMES:
        return None, "not-git"
    j = 1
    while j < len(els):
        v = els[j][2]
        if v is None:
            return None, "uncertain"
        if v == "--":
            return None, "not-git"
        if v.startswith("-"):
            if _selector(v):
                return None, "not-git"
            if v in arg_opts:
                if j + 1 < len(els) and not els[j + 1][4]:
                    return None, "uncertain"
                j += 2
            else:
                j += 1
            continue
        return j, "git"
    return None, "not-git"


_SHAPE_SKIP = ("program", "ScriptBlockAst", "NamedBlockAst", "PipelineAst",
               "StatementBlockAst", "redirected_statement", "list")


def git_commit_calls(result, arg_opts, tool):
    """(calls, uncertain): calls = [(commit word offset, elements, subcommand index, shape)]
    for every git commit call in command position; uncertain = the offsets of literal
    `commit` words in calls whose command or subcommand position the parse cannot fix."""
    calls, uncertain = [], []
    for c in result.get("commands", ()):
        wrapped_els = c["el"]
        sub, status = git_subcommand(wrapped_els, arg_opts, tool)
        if status == "uncertain":
            uncertain.extend(e[0] for e in wrapped_els if e[2] == COMMIT)
            continue
        if status != "git":
            continue
        # git_subcommand indexes the elements after any wrapper: find the same word again.
        start = _after_wrappers(wrapped_els, tool)
        els = wrapped_els[start:]
        if els[sub][2] != COMMIT:
            continue
        parts = [x for x in c.get("ctx", ()) if x not in _SHAPE_SKIP]
        if els[sub][3]:
            parts.append("quoted-commit")
        if c.get("heredoc"):
            parts.append("heredoc")
        calls.append((els[sub][0], els, sub, "+".join(sorted(parts)) or "plain"))
    return calls, uncertain


def _after_wrappers(els, tool):
    """How many leading elements the Bash wrappers took (git_subcommand already knows the
    walk succeeded)."""
    n = len(els)
    while tool == "Bash" and els:
        rest, _status = _skip_wrapper(els)
        if rest is None:
            break
        els = rest
    return n - len(els)


def commit_sites(result, arg_opts, tool):
    """({start offset: shape} for every commit site in a parse result, [offsets of `commit`
    words in uncertain calls]). The shape names the site's context for the gap report:
    never any command text."""
    calls, uncertain = git_commit_calls(result, arg_opts, tool)
    return dict((site, shape) for site, _e, _i, shape in calls), uncertain


TRAILER_KEY = "claude-session"


def _key_hits(value):
    """design revision 4: a --trailer whose key is a case-insensitive prefix of
    Claude-Session or starts with it; a value the parse cannot read counts."""
    if value is None:
        return True
    key = re.split(r"[:=]", value, 1)[0].strip().lower()
    return TRAILER_KEY.startswith(key) or key.startswith(TRAILER_KEY)


def explicit_justified(result, arg_opts, tool):
    """True when some git commit call of the parse writes the trailer itself, as design
    revision 4 defines the session-trailer-explicit card: `-c trailer.*` or `--config-env
    trailer.*` (or an unreadable value) among its global options, or a `--trailer` (any
    abbreviation git accepts: `--tr` onward) whose key could replace Claude-Session. Judged
    per invocation, so another valid commit in the same command justifies nothing."""
    calls, _u = git_commit_calls(result, arg_opts, tool)
    for _site, els, sub, _shape in calls:
        glob = els[1:sub]
        for i, e in enumerate(glob):
            v = e[2]
            nxt = glob[i + 1][2] if i + 1 < len(glob) else ""
            if v in ("-c", "--config-env") and (nxt is None or nxt.lower().startswith("trailer.")):
                return True
            if v is not None and v.lower().startswith("--config-env=trailer."):
                return True
        args = els[sub + 1:]
        for i, e in enumerate(args):
            v = e[2]
            if v == "--":
                break
            if v is None or not v.startswith("--"):
                continue
            name, eq, val = v[2:].partition("=")
            if len(name) >= 2 and "trailer".startswith(name):
                value = val if eq else (args[i + 1][2] if i + 1 < len(args) else None)
                if _key_hits(value):
                    return True
    return False


# --------------------------------------------------------------------------- #
# The rewrite: edits, the protocol, then the re-parse
# --------------------------------------------------------------------------- #

_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
# The protocol as design revision 4 writes it ("The write protocol"), never as the card
# builds it: the three per-key settings, `commit`, then one --trailer per value, the call's
# own value last. Anything else inserted (an --amend, a --no-verify, a $(...)) is refused
# (Codex 124247-4b2e5a: the edit and re-parse checks alone accepted them).
_PROTO_PREFIX = re.compile(
    r"-c trailer\.Claude-Session\.where=end "
    r"-c trailer\.Claude-Session\.ifExists=(replace|addIfDifferent) "
    r"-c trailer\.Claude-Session\.ifMissing=add ")
_PROTO_VALUE = re.compile(r' --trailer "Claude-Session: (%s(?: local_%s)?|invalid)"'
                          % (_UUID, _UUID))


def protocol_ok(prefix, suffix, own):
    """True when an insertion is exactly the protocol, ending with the call's own value."""
    m = _PROTO_PREFIX.fullmatch(prefix)
    if not m:
        return False
    values, pos = [], 0
    while pos < len(suffix):
        v = _PROTO_VALUE.match(suffix, pos)
        if not v:
            return False
        values.append(v.group(1))
        pos = v.end()
    if not values or values[-1] != own:
        return False
    return m.group(1) == "addIfDifferent" or len(values) == 1


def check_edits(orig, new, edits, own=None):
    """(spans, None) or (None, failure code). spans: one (site offset, prefix span, suffix
    span) per edit, the spans in the rewritten command's coordinates. With `own` (the call's
    placeholder value), each insertion must also be exactly the protocol."""
    if not edits:
        return None, "no-edits"
    rebuilt, last = [], 0
    for start, end, text in edits:
        if start < last:
            return None, "edits-overlap"
        rebuilt.append(orig[last:start])
        rebuilt.append(text)
        last = end
    rebuilt.append(orig[last:])
    if "".join(rebuilt) != new:
        return None, "edits-do-not-reproduce-rewrite"
    spans, delta = [], 0
    for start, end, text in edits:
        if orig[start:end] != COMMIT or text.count(COMMIT) != 1:
            return None, "edit-not-a-commit-word"
        k = text.index(COMMIT)
        if own is not None and not protocol_ok(text[:k], text[k + len(COMMIT):], own):
            return None, "protocol-mismatch"
        p0 = start + delta
        prefix = (p0, p0 + k)
        suffix = (p0 + k + len(COMMIT), p0 + len(text))
        spans.append((start, prefix, suffix))
        delta += len(text) - (end - start)
    return spans, None


def _map_back(pos, spans):
    """A rewritten-command offset mapped to the original command, or None when it lies
    strictly inside an inserted span."""
    shift = 0
    for _site, *ins in spans:
        for a, b in ins:
            if a < pos < b:
                return None
            if b <= pos:
                shift += b - a
    return pos - shift


def _attr_key(row):
    return json.dumps(row[4] if len(row) > 4 else None, sort_keys=True)


def compare_trees(orig_res, new_res, spans, arg_opts, tool, command_type):
    """[failure codes] for a rewritten call's re-parse (empty when it is the original tree
    plus only the inserted nodes). A node is compared by type, range, its own attributes
    and its parent's type and range, so a changed field (Stmt.Background) or a re-parented
    node is a changed tree even when every type and range survives (Codex 124247-4b2e5a)."""
    fails = []
    if new_res.get("error") and not orig_res.get("error"):
        fails.append("parse-error-introduced")
    onodes, nnodes = orig_res["nodes"], new_res["nodes"]
    inserted, owner, mapped_at = set(), {}, {}
    for i, row in enumerate(nnodes):
        typ, s, e = row[0], row[1], row[2]
        site = None
        for st, *ins in spans:
            for a, b in ins:
                if a <= s and e <= b and s < e:
                    site = st
        if site is not None:
            inserted.add(i)
            owner[i] = site
            continue
        ms, me = _map_back(s, spans), _map_back(e, spans)
        if ms is None or me is None:
            fails.append("node-straddles-insertion")
            continue
        mapped_at[i] = (typ, ms, me)
    mapped = []
    for i, sig in mapped_at.items():
        p = nnodes[i][3]
        mapped.append(repr((sig, _attr_key(nnodes[i]), mapped_at.get(p) if p >= 0 else None)))
    original = [repr(((r[0], r[1], r[2]), _attr_key(r),
                      (onodes[r[3]][0], onodes[r[3]][1], onodes[r[3]][2]) if r[3] >= 0 else None))
                for r in onodes]
    if sorted(mapped) != sorted(original):
        fails.append("tree-changed")
    # each insertion hangs off the git command of its own site
    for i in inserted:
        p = nnodes[i][3]
        if p in inserted:
            continue
        want = owner[i]
        if p < 0 or nnodes[p][0] != command_type:
            fails.append("insertion-outside-command")
            continue
        ps, pe = _map_back(nnodes[p][1], spans), _map_back(nnodes[p][2], spans)
        if ps is None or pe is None or not (ps <= want < pe):
            fails.append("insertion-on-wrong-command")
    # the stamped calls are still git commit calls, at the same places
    o_sites, _u = commit_sites(orig_res, arg_opts, tool)
    n_sites, _u = commit_sites(new_res, arg_opts, tool)
    if sorted(_map_back(s, spans) for s in n_sites) != sorted(o_sites):
        fails.append("commit-sites-changed")
    return sorted(set(fails))


def node_type_at(result, offset):
    """The type of the smallest node of a parse that contains `offset` (a false rewrite's
    shape), or 'none'."""
    best = None
    for row in result.get("nodes", ()):
        typ, s, e = row[0], row[1], row[2]
        if s <= offset < e and (best is None or e - s <= best[1] - best[0]):
            best = (s, e, typ)
    return best[2] if best else "none"
