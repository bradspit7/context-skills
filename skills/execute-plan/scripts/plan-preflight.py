#!/usr/bin/env python
"""plan-preflight.py -- check a written plan's paths, commands and starting revision before run.

Reuses plan-blocks.py's byte reader, line splitter and fence parser so nested markdown/code fences
are never misread as plan metadata. Checks only what the plan expects to exist before task 1:
  - Create: paths mark files the plan will create (exempt from pre-run existence checks)
  - Modify: and Test: paths (repo-relative, absolute, or ~/ and $HOME/) must exist unless created
  - Commands in **Verify loop:**, task steps (`**Step ...** -- `<cmd>``) and top-level shell fences
    must resolve to an existing program on PATH or an existing (or plan-created) script file
  - Base / Starting revision headers must resolve to a commit that is an ancestor of HEAD

What it reads as a path or a command (Codex review 2026-12-07 and a run over the repo's own plans):
  - A Create:/Modify:/Test: token counts as a path only when it looks like one (a slash, a file
    extension, or ~ / $HOME), so prose such as "add the `point_hook` block after `main()`" on the
    same line is not reported missing; `:35,53` line lists are stripped like `:10-25`.
  - A shell fence is read as commands only when it is a list of commands: continuation lines are
    joined, a heredoc body is skipped, and a fence holding a script (a function, if/for/while/case)
    is skipped whole and counted as `script_fences_skipped` in the OK line.
  - `cd <dir>` inside one command, step or fence moves the base later script paths resolve against,
    and a missing directory is reported; `mkdir` targets and Create: parents count as existing.
  - An interpreter named by path (`/usr/bin/python3 x.py`) still has its script argument checked.
  - A semicolon inside one backticked verify command splits it into commands, never hides it.
  - A bare `/name` program (a slash command such as `/sync-skills`) is not a file and is skipped.

Fails closed (exit 2) when the plan cannot be read, has an unclosed code fence, contains NUL bytes,
or yields zero checkable paths, commands or starting revisions (then check the plan by hand: its
form is not one this tool reads).

Usage:
  python plan-preflight.py <plan> [--repo <dir>] [--base <rev>]

Exit status:
  0  every checked path, command and starting revision is present / valid
  1  one or more stale paths, missing commands or non-ancestor starting revisions found
  2  could not read the plan, nothing checkable parsed, or invalid arguments
"""
import importlib.util
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

NAME = "plan-preflight"
HERE = Path(__file__).resolve().parent
PLAN_BLOCKS_PATH = HERE / "plan-blocks.py"

GIT_SCRUB_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)

FILE_MARK_RE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?\*{0,2}(Create|Modify|Test):\*{0,2}[ \t]*(.+)$", re.I)
VERIFY_HEADER_RE = re.compile(r"^[ \t]*\*\*Verify loop[^*]*:\*\*[ \t]*(.*)$", re.I)
STEP_CMD_RE = re.compile(r"^[ \t]*-[ \t]*\[[ xX]\][ \t]*\*\*Step[^*]*\*\*[ \t]*(?:\u2014|--|-(?=[ \t]))[ \t]*`([^`]+)`")
CMD_BULLET_RE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?\*{0,2}Commands?:\*{0,2}[ \t]*`([^`]+)`", re.I)
BASE_HEADER_RE = re.compile(
    r"^[ \t]*(?:[-*>][ \t]+)?\*{0,2}(?:Base(?:[ \t]+(?:revision|commit))?|Starting[ \t]+(?:revision|commit)):\*{0,2}[ \t]*`?([^\s`(),;]+)`?",
    re.I,
)
INLINE_BASE_RE = re.compile(r"\([ \t]*base[ \t]+`([0-9a-fA-F]{7,40})`[ \t]*\)")
BRACE_RE = re.compile(r"^(.*)\{([^{}\s]+)\}(.*)$")
MSYS_DRIVE_RE = re.compile(r"^/([a-zA-Z])/(.*)$")
LINE_SUFFIX_RE = re.compile(r"^(..+?):\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*$")
PATHLIKE_EXT_RE = re.compile(r"\.[A-Za-z0-9]{1,8}$")
SLASH_COMMAND_RE = re.compile(r"^/[A-Za-z][A-Za-z0-9_-]*$")
REDIRECT_RE = re.compile(r"^\d*[<>]")
HEREDOC_RE = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
SHELL_SCRIPT_LINE_RE = re.compile(
    r"^(?:if|then|elif|else|fi|for|while|until|do|done|case|esac|function|select)\b"
    r"|^[{}]$|^;;|^[A-Za-z_][A-Za-z0-9_-]*[ \t]*\([ \t]*\)"
)

SHELL_Tags = {"bash", "sh", "shell", "zsh"}
SHELL_BUILTINS = {
    ":", ".", "[", "[[", "alias", "bg", "break", "builtin", "case", "cd", "command",
    "continue", "declare", "dirs", "do", "done", "echo", "elif", "else", "enable",
    "eval", "exec", "exit", "export", "false", "fg", "fi", "for", "function", "getopts",
    "hash", "help", "history", "if", "in", "jobs", "kill", "let", "local", "logout",
    "popd", "printf", "pushd", "pwd", "read", "readonly", "return", "select", "set",
    "shift", "shopt", "source", "suspend", "test", "then", "time", "times", "trap",
    "true", "type", "typeset", "ulimit", "umask", "unalias", "unset", "until", "wait",
    "while", "mkdir", "cp", "mv", "rm", "cat", "chmod", "touch", "head", "tail", "wc",
    "tr", "sort", "uniq", "cut", "sed", "awk", "grep", "find", "diff", "cmp", "cksum",
}
INTERPRETERS = {"python", "python3", "py", "bash", "sh", "node"}
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


class FailClosed(Exception):
    pass


def load_plan_blocks():
    if not PLAN_BLOCKS_PATH.is_file():
        raise FailClosed("missing sibling parser %s" % PLAN_BLOCKS_PATH)
    spec = importlib.util.spec_from_file_location("_plan_blocks_shared", PLAN_BLOCKS_PATH)
    if spec is None or spec.loader is None:
        raise FailClosed("cannot load sibling parser %s" % PLAN_BLOCKS_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def clean_git_env():
    return {k: v for k, v in os.environ.items() if k not in GIT_SCRUB_VARS}


def home_dir():
    return os.environ.get("HOME") or os.environ.get("USERPROFILE") or os.path.expanduser("~")


def expand_braces(token):
    m = BRACE_RE.match(token)
    if not m or "," not in m.group(2):
        return [token]
    pre, inner, post = m.group(1), m.group(2), m.group(3)
    out = []
    for part in inner.split(","):
        part = part.strip()
        if part:
            out.extend(expand_braces(pre + part + post))
    return out or [token]


def extract_marked_paths(rest):
    """Extract file paths from a Create:/Modify:/Test: value, ignoring parenthetical notes."""
    spans = []
    outside_chars = []
    paren_depth = 0
    i = 0
    n = len(rest)
    while i < n:
        ch = rest[i]
        if ch == "`":
            end = rest.find("`", i + 1)
            if end < 0:
                break
            if paren_depth == 0:
                spans.append(rest[i + 1:end].strip())
            i = end + 1
            continue
        if ch == "(":
            paren_depth += 1
        elif ch == ")" and paren_depth > 0:
            paren_depth -= 1
        elif paren_depth == 0:
            outside_chars.append(ch)
        i += 1

    raw_tokens = []
    if spans:
        raw_tokens = [s for s in spans if s]
    else:
        bare = "".join(outside_chars).strip()
        if bare.lower() in ("", "none", "n/a", "none."):
            return []
        for part in re.split(r"[,;]", bare):
            part = part.strip()
            if part and part.lower() not in ("none", "n/a"):
                raw_tokens.append(part)

    expanded = []
    for tok in raw_tokens:
        if "\u2026" in tok or "..." in tok or ("<" in tok and ">" in tok):
            continue
        for item in expand_braces(tok):
            m = LINE_SUFFIX_RE.match(item)
            if m:
                item = m.group(1)
            if item and looks_like_path(item):
                expanded.append(item)
    return expanded


def looks_like_path(tok):
    """True for a token that names a file: a slash, a file extension, or ~ / $HOME. A symbol or
    prose word on a Modify: line (`point_hook`, `main()`, `G#`) is not a path."""
    t = tok.strip().strip("\"'")
    if not t or "(" in t or ")" in t or "=" in t:
        return False
    if t.startswith(("~", "$HOME", "${HOME}")) or "/" in t or "\\" in t:
        return True
    if any(c.isspace() for c in t):
        return False
    return PATHLIKE_EXT_RE.search(t) is not None


def split_outside_backticks(text, seps):
    """Split `text` on any char in `seps` that is not inside a backtick span."""
    parts, cur, in_bt = [], [], False
    for ch in text:
        if ch == "`":
            in_bt = not in_bt
        elif ch in seps and not in_bt:
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur))
    return parts


def fence_commands(body_lines):
    """Logical command lines of a shell fence as [(offset, text)], or None for a script fence.

    Joins backslash continuations and skips heredoc bodies; a fence holding shell structure
    (a function, if/for/while/case, a brace line) is a script, not a list of commands."""
    out = []
    pending, pending_off = None, 0
    heredoc_end = None
    for off, text in enumerate(body_lines):
        if heredoc_end is not None:
            if text.strip() == heredoc_end:
                heredoc_end = None
            continue
        stripped = text.strip()
        if pending is None:
            if not stripped or stripped.startswith("#"):
                continue
            pending, pending_off = stripped, off
        else:
            pending = pending + " " + stripped
        if pending.endswith("\\"):
            pending = pending[:-1].rstrip()
            continue
        if SHELL_SCRIPT_LINE_RE.match(pending):
            return None
        hm = HEREDOC_RE.search(pending)
        if hm:
            heredoc_end = hm.group(2)
        out.append((pending_off, pending))
        pending = None
    if pending is not None:
        out.append((pending_off, pending))
    return out


def resolve_plan_path(raw_path, repo_root, hdir):
    p = raw_path.strip().strip("\"'")
    if p.startswith("~/") or p.startswith("~\\"):
        p = os.path.join(hdir, p[2:])
    elif p == "~":
        p = hdir
    elif p.startswith("$HOME/"):
        p = os.path.join(hdir, p[len("$HOME/"):])
    elif p.startswith("${HOME}/"):
        p = os.path.join(hdir, p[len("${HOME}/"):])
    elif os.name == "nt":
        m = MSYS_DRIVE_RE.match(p)
        if m and not os.path.exists(p):
            p = "%s:/%s" % (m.group(1).upper(), m.group(2))

    if os.path.isabs(p):
        resolved = os.path.abspath(p)
    else:
        resolved = os.path.abspath(os.path.join(repo_root, p))
    key = os.path.normcase(resolved)
    return resolved, key


def resolve_program(prog, path_env):
    found = shutil.which(prog, path=path_env)
    if found:
        return found
    if os.name == "nt":
        git_exe = shutil.which("git", path=path_env)
        if git_exe:
            git_root = Path(git_exe).resolve().parent.parent
            extra_dirs = [str(git_root / "bin"), str(git_root / "usr" / "bin")]
            existing = [d for d in extra_dirs if os.path.isdir(d)]
            if existing:
                found = shutil.which(prog, path=os.pathsep.join(existing))
                if found:
                    return found
    return None


def split_shell_segments(cmd_str):
    """Split a shell command line on &&, ||, ;, | outside quotes."""
    segs = []
    cur = []
    quote = None
    i = 0
    n = len(cmd_str)
    while i < n:
        ch = cmd_str[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < n:
                cur.append(ch)
                cur.append(cmd_str[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            cur.append(ch)
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            cur.append(ch)
            i += 1
            continue
        if ch in (";", "\n"):
            segs.append("".join(cur).strip())
            cur = []
            i += 1
            continue
        if ch in ("&", "|"):
            if i + 1 < n and cmd_str[i + 1] == ch:
                segs.append("".join(cur).strip())
                cur = []
                i += 2
                continue
            if ch == "|":
                segs.append("".join(cur).strip())
                cur = []
                i += 1
                continue
        cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        segs.append(tail)
    return [s for s in segs if s]


def tokenize_segment(seg):
    seg = seg.strip()
    while seg.startswith("("):
        seg = seg[1:].strip()
    while seg.endswith(")"):
        seg = seg[:-1].strip()
    if not seg or seg.startswith("#"):
        return []
    try:
        return shlex.split(seg, posix=True)
    except ValueError:
        return seg.split()


def extract_verify_commands(text):
    """Extract leading backticked commands from semicolon / middle-dot separated verify clauses."""
    cmds = []
    # Split between clauses only: a `;` inside one backticked command stays in it, and the
    # segment splitter checks both halves (Codex review 2026-12-07, P2).
    for clause in split_outside_backticks(text, (";", "\u00b7")):
        clause = clause.strip()
        if clause.startswith("-"):
            clause = clause[1:].strip()
        m = re.match(r"^`([^`]+)`", clause)
        if m:
            cmds.append(m.group(1).strip())
            continue
        # Handle `- Label: `<cmd>`` bullets under Verify loop
        m2 = re.match(r"^[^:`]{1,60}:[ \t]*`([^`]+)`", clause)
        if m2:
            cmds.append(m2.group(1).strip())
    return [c for c in cmds if c]


def find_script_arg(prog_base, args):
    """Return the script file argument passed to an interpreter, or None when inline/module/placeholder."""
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "-" or REDIRECT_RE.match(tok):
            return None             # stdin (`python - <<'PY'`) or a redirection: no script file
        if prog_base in ("python", "python3", "py"):
            if tok in ("-c", "-m"):
                return None
            if tok in ("-3", "-u", "-B", "-E", "-s", "-S", "-O", "-OO", "-I"):
                i += 1
                continue
            if tok.startswith("-"):
                i += 1
                continue
            return tok
        if prog_base in ("bash", "sh"):
            if tok == "-c":
                return None
            if tok in ("-n", "-x", "-e", "-u"):
                i += 1
                continue
            if tok.startswith("-"):
                i += 1
                continue
            return tok
        if prog_base == "node":
            if tok in ("-e", "--eval", "-p", "--print"):
                return None
            if tok in ("--check", "-c"):
                i += 1
                continue
            if tok.startswith("-"):
                i += 1
                continue
            return tok
        break
    return None


def is_dynamic_token(tok):
    return (
        not tok
        or tok == "-"
        or "..." in tok
        or "\u2026" in tok
        or ("<" in tok and ">" in tok)
        or "$(" in tok
        or "`" in tok
        or (tok.startswith("$") and not tok.startswith("$HOME/") and not tok.startswith("${HOME}/"))
    )


def parse_args(argv):
    plan = None
    repo = None
    cli_bases = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-h", "--help"):
            print(__doc__.strip())
            return "help", None, None, []
        if a == "--repo":
            if i + 1 >= len(argv):
                raise FailClosed("--repo requires a directory argument")
            repo = argv[i + 1]
            i += 2
            continue
        if a == "--base":
            if i + 1 >= len(argv):
                raise FailClosed("--base requires a revision argument")
            cli_bases.append((0, argv[i + 1]))
            i += 2
            continue
        if a.startswith("-"):
            raise FailClosed("unknown flag %r" % a)
        if plan is not None:
            raise FailClosed("unexpected extra positional argument %r" % a)
        plan = a
        i += 1
    if plan is None:
        raise FailClosed("no plan file given")
    return "run", plan, repo, cli_bases


def detect_repo_root(repo_arg):
    start = os.path.abspath(repo_arg or os.getcwd())
    if not os.path.isdir(start):
        raise FailClosed("repository directory does not exist: %s" % start)
    r = subprocess.run(
        ["git", "-C", start, "rev-parse", "--show-toplevel"],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        env=clean_git_env(),
        timeout=15,
    )
    if r.returncode == 0 and r.stdout.strip():
        return os.path.abspath(r.stdout.strip())
    return start


def run_preflight(plan_path, repo_arg, cli_bases):
    pb = load_plan_blocks()
    if os.path.isdir(plan_path):
        raise FailClosed("%s is a directory, not a plan file" % plan_path)
    try:
        data = pb.read_file(plan_path, "the plan")
    except pb.Refusal as exc:
        raise FailClosed(str(exc))

    if b"\x00" in data:
        raise FailClosed("%s contains NUL bytes" % plan_path)
    if not data.strip():
        raise FailClosed("%s is empty" % plan_path)
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FailClosed("%s is not valid UTF-8 (%s)" % (plan_path, exc))

    blocks = pb.parse_blocks(data)
    for b in blocks:
        if not b["closed"]:
            raise FailClosed("the fence at line %d of %s is never closed" % (b["line"], plan_path))

    fenced_lines = set()
    for b in blocks:
        for ln in range(b["line"], b["line"] + len(b["body"]) + 2):
            fenced_lines.add(ln)

    rows = pb.split_lines(data)
    repo_root = detect_repo_root(repo_arg)
    hdir = home_dir()
    path_env = os.environ.get("PATH", "")

    created_items = []
    check_path_items = []
    raw_commands = []
    base_revs = list(cli_bases)

    in_verify_bullets = False
    for idx, (raw_line, _ending) in enumerate(rows, 1):
        if idx in fenced_lines:
            in_verify_bullets = False
            continue
        line = pb.show(raw_line)
        stripped = line.strip()

        fm = FILE_MARK_RE.match(line)
        if fm:
            kind = fm.group(1).capitalize()
            for raw_p in extract_marked_paths(fm.group(2)):
                resolved, key = resolve_plan_path(raw_p, repo_root, hdir)
                entry = {"line": idx, "kind": kind, "raw": raw_p, "resolved": resolved, "key": key}
                if kind == "Create":
                    created_items.append(entry)
                else:
                    check_path_items.append(entry)

        vh = VERIFY_HEADER_RE.match(line)
        if vh:
            for c in extract_verify_commands(vh.group(1)):
                raw_commands.append((idx, c, ("line", idx, c)))
            in_verify_bullets = True
            continue
        if in_verify_bullets:
            if stripped.startswith("- ") or stripped.startswith("* "):
                for c in extract_verify_commands(stripped):
                    raw_commands.append((idx, c, ("line", idx, c)))
                continue
            if stripped:
                in_verify_bullets = False

        sc = STEP_CMD_RE.match(line)
        if sc:
            raw_commands.append((idx, sc.group(1).strip(), ("line", idx, "step")))

        cb = CMD_BULLET_RE.match(line)
        if cb:
            raw_commands.append((idx, cb.group(1).strip(), ("line", idx, "cmd")))

        bh = BASE_HEADER_RE.match(line)
        if bh:
            rev = bh.group(1).strip()
            if rev.lower() not in ("none", "n/a"):
                base_revs.append((idx, rev))
        else:
            for ibm in INLINE_BASE_RE.finditer(line):
                base_revs.append((idx, ibm.group(1)))

    script_fences_skipped = 0
    for b in blocks:
        if pb.tag_of(b).lower() in SHELL_Tags:
            logical = fence_commands([pb.show(bline) for bline, _end in b["body"]])
            if logical is None:
                script_fences_skipped += 1
                continue
            for offset, text_ln in logical:
                # One group per fence: a `cd` on one line moves the base for the lines after it.
                raw_commands.append((b["line"] + 1 + offset, text_ln, ("fence", b["line"])))

    created_keys = {item["key"] for item in created_items}
    problems = []
    checked_paths = 0
    for item in check_path_items:
        if item["key"] in created_keys:
            continue
        checked_paths += 1
        if not os.path.exists(item["resolved"]):
            problems.append(
                "MISSING PATH (%s line %d): %s (resolved: %s)"
                % (item["kind"], item["line"], item["raw"], item["resolved"])
            )

    # Directories a plan step can cd into without them existing yet: every Create: parent.
    created_dir_keys = set()
    for item in created_items:
        d = os.path.dirname(item["resolved"])
        while d and os.path.normcase(d) not in created_dir_keys and not os.path.isdir(d):
            created_dir_keys.add(os.path.normcase(d))
            d = os.path.dirname(d)

    checked_commands = 0
    group = object()
    cwd = repo_root
    made_dirs = set()
    for cmd_line, cmd_text, cmd_group in raw_commands:
        if cmd_group != group:      # a new verify command, step or fence starts at the repo root
            group, cwd, made_dirs = cmd_group, repo_root, set()
        for seg in split_shell_segments(cmd_text):
            tokens = tokenize_segment(seg)
            while tokens and ENV_ASSIGN_RE.match(tokens[0]):
                tokens = tokens[1:]
            if not tokens:
                continue
            prog = tokens[0]
            if prog == "mkdir":
                for t in tokens[1:]:
                    if t.startswith("-") or is_dynamic_token(t) or cwd is None:
                        continue
                    made_dirs.add(resolve_plan_path(t, cwd, hdir)[1])
                continue
            if prog == "cd":
                target = tokens[1] if len(tokens) > 1 else "~"
                if target == "-" or is_dynamic_token(target):
                    cwd = None          # unknown from here on: later relative paths are not judged
                    continue
                if cwd is None and not os.path.isabs(target) and not target.startswith("~"):
                    continue
                cd_resolved, cd_key = resolve_plan_path(target, cwd or repo_root, hdir)
                checked_commands += 1
                if (cd_key not in created_dir_keys and cd_key not in made_dirs
                        and not os.path.isdir(cd_resolved)):
                    problems.append(
                        "MISSING CD DIRECTORY (line %d): %s (resolved: %s)"
                        % (cmd_line, target, cd_resolved)
                    )
                cwd = cd_resolved
                continue
            if is_dynamic_token(prog) or prog in SHELL_BUILTINS or SLASH_COMMAND_RE.match(prog):
                continue
            checked_commands += 1
            if "/" in prog or "\\" in prog or prog.startswith("~"):
                if cwd is None and not os.path.isabs(prog) and not prog.startswith("~"):
                    continue
                prog_resolved, prog_key = resolve_plan_path(prog, cwd or repo_root, hdir)
                if (prog_key not in created_keys and not os.path.isfile(prog_resolved)
                        and not (os.name == "nt" and os.path.isfile(prog_resolved + ".exe"))):
                    problems.append(
                        "MISSING SCRIPT COMMAND (line %d): %s (resolved: %s)"
                        % (cmd_line, prog, prog_resolved)
                    )
                    continue
                # An interpreter named by its path still has its script argument checked below.
            elif resolve_program(prog, path_env) is None:
                problems.append("MISSING COMMAND ON PATH (line %d): %s" % (cmd_line, prog))
                continue

            prog_base = os.path.splitext(os.path.basename(prog.replace("\\", "/")))[0].lower()
            if prog_base in INTERPRETERS:
                script_tok = find_script_arg(prog_base, tokens[1:])
                if script_tok and not is_dynamic_token(script_tok):
                    if cwd is None and not os.path.isabs(script_tok) and not script_tok.startswith("~"):
                        continue
                    script_resolved, script_key = resolve_plan_path(script_tok, cwd or repo_root, hdir)
                    if script_key not in created_keys and not os.path.isfile(script_resolved):
                        problems.append(
                            "MISSING REPO SCRIPT (line %d): %s (resolved: %s)"
                            % (cmd_line, script_tok, script_resolved)
                        )

    checked_revs = 0
    for rev_line, rev in base_revs:
        checked_revs += 1
        loc = "line %d" % rev_line if rev_line else "--base"
        rp = subprocess.run(
            ["git", "-C", repo_root, "rev-parse", "--verify", "%s^{commit}" % rev],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env=clean_git_env(),
            timeout=15,
        )
        if rp.returncode != 0:
            problems.append("UNKNOWN STARTING REVISION (%s): %s does not resolve to a commit" % (loc, rev))
            continue
        commit_sha = rp.stdout.strip()
        anc = subprocess.run(
            ["git", "-C", repo_root, "merge-base", "--is-ancestor", commit_sha, "HEAD"],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env=clean_git_env(),
            timeout=15,
        )
        if anc.returncode == 1:
            problems.append(
                "NON-ANCESTOR STARTING REVISION (%s): %s (%s) is not an ancestor of HEAD"
                % (loc, rev, commit_sha[:8])
            )
        elif anc.returncode != 0:
            raise FailClosed("git merge-base failed for %s: %s" % (rev, anc.stderr.strip()))

    total_checked = checked_paths + len(created_items) + checked_commands + checked_revs
    if total_checked == 0:
        raise FailClosed(
            "could not read any plan paths, commands or starting revision from %s" % plan_path
        )

    if problems:
        for p in problems:
            print(p)
        print("PREFLIGHT FAILED: %d problem(s) in %s" % (len(problems), plan_path))
        return 1

    print(
        "PREFLIGHT OK: paths=%d (create=%d), commands=%d, base_revisions=%d, script_fences_skipped=%d (%s)"
        % (checked_paths, len(created_items), checked_commands, checked_revs, script_fences_skipped, plan_path)
    )
    return 0


def main(argv):
    try:
        mode, plan, repo, cli_bases = parse_args(argv)
        if mode == "help":
            return 0
        return run_preflight(plan, repo, cli_bases)
    except FailClosed as exc:
        sys.stderr.write("%s: could not read: %s\n" % (NAME, exc))
        return 2
    except OSError as exc:
        sys.stderr.write("%s: could not read: %s\n" % (NAME, exc))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
