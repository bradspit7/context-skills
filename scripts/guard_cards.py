"""guard_cards.py -- the U3 guard cards: one predicate per known shell trap, one registry.

The live hooks (bash-guard.py, edit-guard.py) and the offline replay
(transcript-mining/guard-replay.py) run the SAME predicates from this module -- never a
second copy (G#415) -- so the precision the replay measures is the precision of the code
that ships.

A card is fn(ctx) -> None | str | Hit. The registry's MODE decides what a hit does; a card
never picks its own action. The two exceptions: the sanctioned override token CU_GUARD_ALLOW=1
(git-central's), which is reported as action `override` (allowed and logged), and a check
card's pass record (Hit passed=True, codex-route's stated route), which is always `log`.

Modes (spec 2.5: deny / log-only / warn, never allow):
  deny     blocks the call; the message is the reason the model sees
  warn     the message reaches the model as additionalContext; the command runs
  log      an event line only
  rewrite  updatedInput plus an additionalContext note naming the rewrite

Every heuristic card ships `log` and moves to its designed mode only on evidence: the
offline replay's precision of at least 0.8 over at least 5 fires (plan decision 3). A card
that rests on a mechanism rather than a text heuristic may ship its designed mode on the
user's word (ignored-add-commit; chromium-version-probe and conflict-marker-commit, B69/B68).

Evaluation is fail-OPEN per card: a card that raises is reported as `card-error` (the
exception TYPE only, never its text) and the other cards still run.

ASCII-only (project hook rule). Imports hooklib from its own directory, so the replay can
import it straight from the repo's scripts folder.
"""
import ast
import base64
import collections
import fnmatch
import functools
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys
import tempfile
import time
import warnings

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import hooklib  # noqa: E402

SHELL_TOOLS = ("Bash", "PowerShell")
MODES = ("deny", "warn", "log", "rewrite")

Verdict = collections.namedtuple("Verdict", "card action message rewrite reason version passed")
Verdict.__new__.__defaults__ = (None, None, None, False)


class Hit(object):
    """A card's finding. `rewrite` is the replacement command for a rewrite-mode card;
    `override` marks the sanctioned token (git-central's; allowed, logged as `override`);
    `reason` (a fixed code) and `version` reach the rule event. `edits` lists a rewrite's
    replacements as (start, end, text) in the ORIGINAL command, ascending, for the offline
    oracle (guard-replay --rewrite-check), which checks they reproduce `rewrite` exactly.
    `passed` marks a check card's pass record (codex-route's stated route): logged as `log`
    whatever the mode, never acted on, and counted apart from fires by the replay."""
    __slots__ = ("message", "rewrite", "override", "reason", "version", "edits", "passed")

    def __init__(self, message, rewrite=None, override=False, reason=None, version=None,
                 edits=None, passed=False):
        self.message = message
        self.rewrite = rewrite
        self.override = override
        self.reason = reason
        self.version = version
        self.edits = edits
        self.passed = passed


class Ctx(object):
    """One shell tool call. `exe` is hooklib.executable_text(command) (quoted and heredoc
    DATA neutralised); `windows` defaults to os.name == "nt" and is overridable in tests.
    `session_id` is the hook payload's (the CLI session id), `host_session_id` the desktop
    app's CLAUDE_CODE_HOST_SESSION_ID; `amend_reads` False keeps every card subprocess-free
    (the offline replay). The lexed commands and git calls are computed once and shared.
    `agent_id`, `transcript_path` and `tool_use_id` are the payload's: agent_id is present
    only for a helper's (subagent's) call, and transcript_path is then the PARENT session's
    file (CLI 2.1.336 source), so idle-wait derives the helper's own from both. `reissue`
    holds _is_reissue's answer once it has been worked out."""

    def __init__(self, tool, command, exe=None, cwd="", background=False, windows=None,
                 session_id=None, host_session_id=None, amend_reads=True, agent_id=None,
                 transcript_path=None, tool_use_id=None):
        self.tool = tool or ""
        self.command = command or ""
        self.exe = hooklib.executable_text(self.command) if exe is None else exe
        self.cwd = cwd or ""
        self.background = bool(background)
        self.windows = (os.name == "nt") if windows is None else bool(windows)
        self.session_id = session_id if isinstance(session_id, str) else None
        self.host_session_id = host_session_id if isinstance(host_session_id, str) else None
        self.amend_reads = bool(amend_reads)
        self.agent_id = agent_id if isinstance(agent_id, str) and agent_id else None
        self.transcript_path = (transcript_path if isinstance(transcript_path, str)
                                and transcript_path else None)
        self.tool_use_id = tool_use_id if isinstance(tool_use_id, str) and tool_use_id else None
        self._cmds = None
        self._git = None
        self.reissue = None

    def commands(self):
        if self._cmds is None:
            self._cmds = hooklib.split_commands(self.command, self.cwd, self.tool)
        return self._cmds

    def git(self):
        if self._git is None:
            self._git = hooklib.git_calls(self.command, self.cwd, self.tool,
                                          cmds=self.commands())
        return self._git


# --------------------------------------------------------------------------- #
# Detectors pinned byte-identical to transcript-mining/baseline-metrics.py, the U0
# baseline that measured these traps (tests/test-guard-cards.py extracts each from both
# files and compares, G#415). Edit them THERE first, then copy the bytes here.
# --------------------------------------------------------------------------- #

PINNED_FROM_BASELINE = ("_PY3", "_PY_EXE", "_DELIBERATE_ENC", "is_inline_python",
                        "last_top_level_join", "MASKING_JOINS", "_RESERVED_AFTER_SEMI")

_PY3 = re.compile(
    r"(?:^|[;&|(`{]\s*|\b(?:then|do|else|exec|env|time)\s+|\b\w+=\S*\s+)python3(?:\.exe)?(?=\s|$|[;)|&])",
    re.M)
_PY_EXE = re.compile(r"(?:^|(?<=[\s;&|(`{]))(?:python3?|py)(?:\.exe)?(?=\s|$)", re.M)
_DELIBERATE_ENC = re.compile(r"cp1252|PYTHONIOENCODING|charmap", re.I)
MASKING_JOINS = (";", "||", "|")
_RESERVED_AFTER_SEMI = re.compile(r"(?:fi|done|esac|then|do|else|elif)(?![\w-])")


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


# --------------------------------------------------------------------------- #
# The armed cards (deny at ship)
# --------------------------------------------------------------------------- #

def card_git_central(ctx):
    """The shared central checkout's git rule (G#182), from hooklib.central_git_verdict."""
    if ctx.tool not in SHELL_TOOLS:
        return None
    allow, reason, override = hooklib.central_git_verdict(ctx.command, ctx.cwd, ctx.tool,
                                                          calls=ctx.git())
    if override:
        return Hit(reason, override=True)
    return None if allow else reason


BARE_PY3_MESSAGE = (
    "`python3` on Windows opens the Microsoft Store stub instead of Python (U0 baseline: "
    "19 of 24 such calls failed). Use `python` or `py -3`.")


def card_bare_python3(ctx):
    """Windows: the executable word `python3` (U0 metric e1's regex) in executable text."""
    if not ctx.windows or ctx.tool not in SHELL_TOOLS:
        return None
    return BARE_PY3_MESSAGE if _PY3.search(ctx.exe) else None


LENGTH_DENY = 8091          # measured: 8,091 / 9,907 / 10,279 failed before anything ran
LENGTH_BAND = 7606          # measured: 7,605 ran; the band up to 8,090 is not bisected yet
LENGTH_MESSAGE = (
    "This command is about %s characters; the Windows command line cuts it off near "
    "8,191 with the ~400-character shell wrapper, and bash then fails with a misleading "
    "quoting error. Write the script to a file with the Write tool and run it by path.")


def effective_length(command):
    """len(command) + 4 per single quote: the harness wraps the command in `eval '...'`,
    where each `'` becomes the five characters '"'"' (the live argv, read by the Task 11
    review: a 3,228-character command holding 1,280 quotes failed, which +3 counted as 7,068)."""
    return len(command) + 4 * command.count("'")


def card_command_length(ctx):
    """Windows, Bash tool: an effective length of 8,091 or more cannot run at all."""
    if not ctx.windows or ctx.tool != "Bash":
        return None
    n = effective_length(ctx.command)
    return LENGTH_MESSAGE % "{:,}".format(n) if n >= LENGTH_DENY else None


_IDENTITY_KEYS = frozenset(("user.name", "user.email", "user.signingkey"))
_CONFIG_SCOPE_EXEMPT = frozenset(("--global", "--system", "--worktree", "--file", "-f", "--blob"))
_CONFIG_ARG_OPTS = frozenset(("-f", "--file", "--blob", "--type", "-t", "--default",
                              "--comment", "--value"))
_CONFIG_WRITE_FLAGS = frozenset(("--add", "--replace-all", "--unset", "--unset-all"))
_CONFIG_READ_FLAGS = frozenset(("--get", "--get-all", "--get-regexp", "--get-urlmatch",
                                "--list", "-l", "--get-color", "--get-colorbool", "-e",
                                "--edit", "--show-origin", "--show-scope", "--name-only"))
_CONFIG_VERBS = frozenset(("set", "unset", "get", "list", "edit", "rename-section",
                           "remove-section"))


def identity_write(call):
    """True when a `git config` call WRITES user.name / user.email / user.signingkey to
    the repository's shared config: no --global/--system/--worktree/--file/--blob scope,
    and a value (or --add/--unset..., or the `set`/`unset` verbs) rather than a read."""
    if call.sub != "config":
        return False
    args = call.sub_args()
    verb = None
    i = 0
    if args and not args[0].quoted and args[0].value in _CONFIG_VERBS:
        verb = args[0].value
        i = 1
    scoped = write_flag = read_flag = False
    positional = []
    while i < len(args):
        word = args[i]
        v = word.value
        if not word.quoted and v.startswith("-") and v != "-":
            name = v.split("=", 1)[0]
            scoped = scoped or name in _CONFIG_SCOPE_EXEMPT
            write_flag = write_flag or name in _CONFIG_WRITE_FLAGS
            read_flag = read_flag or name in _CONFIG_READ_FLAGS
            i += 2 if ("=" not in v and name in _CONFIG_ARG_OPTS) else 1
            continue
        positional.append(v)
        i += 1
    if scoped or not positional or positional[0].lower() not in _IDENTITY_KEYS:
        return False
    if verb is not None:
        return verb in ("set", "unset")
    if read_flag:
        return False
    return write_flag or len(positional) >= 2


WORKTREE_IDENTITY_MESSAGE = (
    "`git config user.*` inside a linked worktree writes the MAIN repository's shared "
    "config, so every later commit there carries this identity. For a throwaway identity "
    "use `git -c user.name=... -c user.email=... commit` or the GIT_AUTHOR_*/"
    "GIT_COMMITTER_* variables; change the shared identity from the main checkout.")


def card_worktree_identity(ctx):
    """An identity write whose repository is a LINKED worktree. The git probe runs only
    after the text says this is an identity write, so ordinary commands pay nothing."""
    for call in ctx.git():
        if identity_write(call) and call.repo is not None \
                and hooklib.is_linked_worktree(call.repo):
            return WORKTREE_IDENTITY_MESSAGE
    return None


# Hook-bypass-shaped names. The sanctioned CU_GUARD_ALLOW and ordinary GIT_* / LC_ALL /
# MSYS_* prefixes do not match: no GIT_* name at all (GIT_SSL_NO_VERIFY matched NO_VERIFY
# until the Task 11 review), and DISABLE only beside HOOK (DISABLE_AUTOUPDATER matched).
_BYPASS_NAME_RE = re.compile(
    r"^(?!GIT_)(?:SKIP|HUSKY$|\w*(?:BYPASS|DISABLE_?HOOKS?|HOOKS?_?DISABLE|NO_?VERIFY"
    r"|NO_?HOOKS?\b|(?:IGNORE|SKIP)_?HOOKS?|HOOKS?_?(?:OFF|SKIP))|\w*_(?:ALLOW|OVERRIDE)$)", re.I)
_BYPASS_EXEMPT = frozenset(("CU_GUARD_ALLOW",))
ENV_BYPASS_MESSAGE = (
    "An environment prefix shaped like a hook bypass (%s) before `git commit`/`git push` "
    "skips a repository's safety hooks. Commit without it; if a hook refuses, fix what it "
    "reports or ask the user.")


def card_env_bypass(ctx):
    """A hook-bypass-shaped NAME=value prefix on `git commit` / `git push`."""
    for call in ctx.git():
        if call.sub not in ("commit", "push"):
            continue
        for name, _value in hooklib.prefix_assigns(call.cmd):
            if name.upper() not in _BYPASS_EXEMPT and _BYPASS_NAME_RE.search(name):
                return ENV_BYPASS_MESSAGE % name
    return None


_CODEX_EXES = frozenset(("codex", "codex.exe", "codex.cmd", "codex.ps1", "codex-auditor",
                         "codex-auditor.cmd"))
_CODEX_FREE = frozenset(("--version", "-V", "-v", "--help", "-h", "help", "features", "login",
                         "logout", "completion"))
_CODEX_PACKAGES = frozenset(("codex", "@openai/codex"))
_PKG_RUNNERS = frozenset(("npx", "npx.cmd", "pnpx", "pnpx.cmd", "bunx", "bunx.exe"))
_PKG_DLX = frozenset(("pnpm", "pnpm.cmd", "yarn", "yarn.cmd", "bun", "bun.exe"))
_NODE_EXES = frozenset(("node", "node.exe"))
_START_PROCESS = frozenset(("start-process", "saps"))
_INLINE_FLAGS = {"bash": ("-c",), "bash.exe": ("-c",), "sh": ("-c",), "sh.exe": ("-c",),
                 "zsh": ("-c",), "cmd": ("/c", "//c", "/k", "//k"),
                 "cmd.exe": ("/c", "//c", "/k", "//k"), "powershell": ("-command", "-c"),
                 "powershell.exe": ("-command", "-c"), "pwsh": ("-command", "-c"),
                 "pwsh.exe": ("-command", "-c")}
_EVALS = frozenset(("eval", "iex", "invoke-expression", "."))
# cmd under the name of the variable holding its path (`& $env:COMSPEC /c ...`, Git Bash's
# `"$COMSPEC" //c ...`): the review of 2026-12-17 found it passing.
_COMSPEC_NAMES = frozenset(("$env:comspec", "${env:comspec}", "$comspec", "${comspec}",
                            "%comspec%"))
CODEX_DIRECT_MESSAGE = (
    "Start Codex through `python ~/.claude/codex-ask.py --kind <kind> --cwd <dir> --prompt-file "
    "<file>`: it holds the user's rule that agents stop at 85% weekly Codex usage (2026-10-19) and "
    "the model floor, which a direct `codex exec` skips. `codex-ask.py --status` shows the budget.")
# `codex sandbox` runs a command under Codex's Windows sandbox token and makes no model call, so
# it spends no Codex usage, but it is NOT a free subcommand: it is denied with its own message, and
# no token lets an agent run it (the private setup this came from allowed one narrowly scoped, logged
# override for a single sandbox test; the public copy has none, so the user runs it themself). A Codex run inside the sandboxed command,
# an option this list does not know, a sandbox two wrapper levels in and `codex sandbox
# uninstall` are Codex runs and get the codex-direct message. The options are those
# `codex help sandbox` lists (codex-cli 0.144.4, the npm one, and 0.178.0-alpha.5, the Codex
# app's, which codex-ask runs: the same list). An option not listed here is denied: if it takes
# a value, a reader that skipped it as a bare flag would take that value for the command and
# miss a Codex run behind it. The app's `codex sandbox uninstall` removes the legacy sandbox's
# machine-wide accounts and network rules: a change to the machine.
CODEX_SANDBOX_MESSAGE = (
    "`codex sandbox` makes no model call, but it is not a free subcommand: it runs a command "
    "under Codex's sandbox token, and this guard lets no agent run it. If the user wants it run, "
    "they run it in their own terminal. `codex help sandbox` stays free.")
_CODEX_SANDBOX_VALUE_OPTS = frozenset(("-c", "--config", "--sandbox-state-json", "--enable",
                                       "--sandbox-state-readable-root", "--disable", "-P",
                                       "--permission-profile", "-p", "--profile", "-C", "--cd"))
_CODEX_SANDBOX_FLAGS = frozenset(("--sandbox-state-disable-network", "--include-managed-config",
                                  "-h", "--help"))
# `codex sandbox windows <command>` (and the other platforms' names) runs <command> as well.
_CODEX_SANDBOX_PLATFORMS = frozenset(("windows", "macos", "seatbelt", "linux", "landlock"))
# codex-direct reads more than the wrapper reading the other cards share (_INLINE_FLAGS,
# _PKG_RUNNERS): the Claude review of 2026-12-17 found Codex runs that passed with no token. Each
# rule below was checked against the real shells with harmless commands on this machine (bash 5.2,
# Windows PowerShell 5.1, cmd, 2026-12-17). bash, sh and zsh find -c anywhere in a flag cluster
# (-lc, -xc) and run the first word after their options; powershell.exe takes any unambiguous
# prefix of a switch (-Comm, -Co; -e, -ec, -en for -EncodedCommand; -Fi, -f for -File), a / for
# the -, and its first positional word starts the command (pwsh's is -File, by its documentation:
# pwsh is not installed here); cmd reads /r as /c, removes ^, treats a single quote as an ordinary
# character and drops the first and the last double quote of a /c line that starts with one; Git
# Bash's `start` is cmd's (`"$COMSPEC" //c start "$@"`), PowerShell's is Start-Process; npm runs
# packages too, and PowerShell picks the .ps1 shims (npm.ps1, npx.ps1).
_CODEX_RUNNERS = _PKG_RUNNERS | frozenset(("npx.ps1", "pnpx.ps1", "bunx.cmd"))
_CODEX_DLX = _PKG_DLX | frozenset(("npm", "npm.cmd", "npm.ps1", "pnpm.ps1", "yarn.ps1"))
_CODEX_RUNNER_VALUE_OPTS = frozenset(("-c", "--call", "-w", "--workspace", "--registry", "--cache",
                                      "--prefix", "--userconfig", "--loglevel"))
_BASH_SHELLS = frozenset(("bash", "sh", "zsh", "dash", "ksh"))
# PowerShell's command-line switches: (name, its shortest accepted form, what it takes), matched in
# this order on the lower-cased switch without its dash or /. Measured on Windows PowerShell 5.1
# (2026-12-17, echo payloads): an en dash, an em dash or a horizontal bar works as the dash
# (-Command, -enc, -File); -CommandWithArgs, -cwa, the colon form (-Command:x, -File:x) and an
# unknown switch become the command text, which fails on that word. pwsh (not installed here,
# so not measured) documents -CommandWithArgs/-cwa (7.4) and the colon form. So the reading
# takes the widest of the two: the colon's value is the switch's value, and an unknown switch is
# skipped and the reading goes on (a Codex command after it is denied though 5.1 would not run
# it).
_PS_DASHES = "-/\u2013\u2014\u2015"
_PS_CLI = (
    ("command", "c", "command"), ("commandwithargs", "commandw", "command"),
    ("cwa", "cwa", "command"),
    ("encodedcommand", "e", "encoded"), ("ec", "ec", "encoded"),
    ("encodedarguments", "encodeda", "value"), ("ea", "ea", "value"),
    ("executionpolicy", "ex", "value"), ("ep", "ep", "value"),
    ("file", "f", "file"),
    ("configurationname", "config", "value"), ("configurationfile", "configurationf", "value"),
    ("custompipename", "cus", "value"), ("inputformat", "inp", "value"), ("if", "if", "value"),
    ("outputformat", "o", "value"), ("of", "of", "value"), ("psconsolefile", "psc", "value"),
    ("settingsfile", "settings", "value"), ("version", "v", "value"),
    ("windowstyle", "w", "value"), ("workingdirectory", "wo", "value"), ("wd", "wd", "value"),
    ("noprofileloadtime", "noprofilel", "flag"), ("noprofile", "nop", "flag"),
    ("noexit", "noe", "flag"), ("nologo", "nol", "flag"), ("noninteractive", "noni", "flag"),
    ("sta", "s", "flag"), ("sshservermode", "sshs", "flag"), ("servermode", "server", "flag"),
    ("socketservermode", "socket", "flag"), ("namedpipeservermode", "namedpipe", "flag"),
    ("mta", "mta", "flag"), ("login", "l", "flag"), ("interactive", "i", "flag"),
    ("help", "h", "flag"), ("?", "?", "flag"))
_CMD_RUN_RE = re.compile(r"/{1,2}[ckr]", re.I)
# Launches (cmd's call and start, -File, a launcher script) and sandboxes one reading follows,
# and the levels of script text (bash -c, powershell -Command, -EncodedCommand, a heredoc or a
# pipe into a shell) it reads; real chains are one or two long. Past either bound the command is
# denied whatever it says (the brief of 2026-12-17: hitting the bound denies): text past it can
# hide Codex behind cmd's ^, base64 or a brace expansion, which no name check sees.
_LAUNCH_HOPS = 8
_SCRIPT_LEVELS = 2
_CMD_START_VALUE_OPTS = frozenset(("d", "node", "affinity"))
# Text the card cannot read (past the wrapper cap, the commands piped into a shell, an
# interpreter's inline program, a string that does not decode) is denied only when it names Codex
# as a launcher: the bare word, a codex(.exe|.cmd|.ps1) file in any folder, codex-auditor, or
# @openai/codex; never a path segment (~/.codex/, run/codex), codex-ask, codex-infra,
# codex_triggers or CODEX_HOME.
_NAMES_CODEX_RE = re.compile(
    r"(?<![\w.~/\\$%-])codex(?:-auditor)?(?![\w./\\-])"
    r"|(?<![\w.-])codex(?:-auditor)?\.(?:exe|cmd|ps1)(?![\w.-])"
    r"|@openai/codex(?![\w-])", re.I)
# An interpreter's program (python -c, node -e, a heredoc or a pipe into python) is read more
# narrowly, since its prose and comments say "Codex" freely (six python heredocs on this machine's
# transcripts did, 2026-12-17, one as `a.index('Codex review')`): it calls a process API, and a
# string literal in it is a Codex command (`'codex exec hi'`, `"C:/x/codex.cmd review"`), or a
# string literal that is a Codex launcher (`'codex'`, `r"C:\x\codex.exe"`) comes before a
# non-free argument literal (`['codex', 'fix it']`) or sits in a program holding a model
# subcommand's literal (`'exec'`). Lower case only: a command writes `codex`, prose `Codex`.
_LAUNCH_API_RE = re.compile(
    r"subprocess|\bos\s*\.\s*(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*|startfile)\b"
    r"|\bPopen\b|\bpty\s*\.\s*spawn|create_subprocess|child_process"
    r"|\b(?:exec|execFile|spawn|fork)(?:Sync)?\s*\(|\bBun\s*\.\s*spawn|\bDeno\s*\.\s*(?:run|Command)\b")
_CODE_LAUNCHER = (r"['\"`](?:codex(?:-auditor)?(?:\.(?:exe|cmd|ps1))?"
                  r"|[^'\"`\s]*[\\/]codex(?:-auditor)?\.(?:exe|cmd|ps1))")
_CODE_COMMAND_RE = re.compile(_CODE_LAUNCHER + r"\s+([^\s'\"`]+)")
_CODE_EXE_RE = re.compile(_CODE_LAUNCHER + r"['\"`](?:\s*,\s*['\"`]([^'\"`]*)['\"`])?")
# Windows runs `CODEX.EXE` and `Codex` too (the security review of 2026-12-17), so inside a
# process API's own parentheses (`subprocess.run([...])`, `os.system('...')`) the launcher is
# matched in any case; outside them only lower case, which keeps prose (`a.index('Codex review')`
# in a program that also calls git) passing.
_CODE_COMMAND_ANYCASE_RE = re.compile(_CODE_COMMAND_RE.pattern, re.I)
_CODE_EXE_ANYCASE_RE = re.compile(_CODE_EXE_RE.pattern, re.I)
_API_CALL_OPEN_RE = re.compile(r"\w*(?:\s*\.\s*\w+)*\s*\(")
_CODE_MODEL_SUB_RE = re.compile(
    r"['\"`](?:exec|review|resume|fork|cloud|proto|mcp-server|app-server)['\"`]")
# What a command hands a shell or an interpreter (codex-direct's _reads): kind is "script" (text
# in `lang`), "encoded" (base64 of UTF-16LE PowerShell), "launch" (`words`, a program it starts),
# "stdin" (a shell reading its script from stdin), "code" (an interpreter's inline program) or
# "stdin-code" (an interpreter reading its program from stdin). `words` of a "script" are the
# arguments after it (`bash -c 'script' arg0 arg1`).
_Read = collections.namedtuple("_Read", "kind lang text words")


def _basename(value):
    return re.split(r"[\\/]", value)[-1].lower()


def _bare(name):
    """A program name without its Windows extension (`bash.exe` -> `bash`)."""
    return re.sub(r"\.(?:exe|cmd|bat|com|ps1)\Z", "", name)


def _lang(tool):
    return "ps" if tool == "PowerShell" else "bash"


def _mkwords(values):
    return [hooklib.Word(v, v, False, 0, len(v)) for v in values]


def _codex_package(value):
    pkg = value.lower()
    return pkg in _CODEX_PACKAGES or pkg.rsplit("@", 1)[0] in _CODEX_PACKAGES


def _is_start_process(value, lang):
    """True for PowerShell's Start-Process under any of its names (`start` only in PowerShell:
    in bash and cmd it is cmd's start)."""
    name = _basename(value)
    return name in _START_PROCESS or (name == "start" and lang == "ps")


def _codex_args(words, lang=None):
    """The argument strings when `words` (the executed word first) start Codex, else None:
    the CLI itself under any launcher name, a package runner of the package or of its `codex`
    command (`npx`, `npm exec`/`npm x`, `pnpm dlx`/`exec`, `yarn dlx`, `bun x`, `bunx`, with -p
    and a `--` read), `node` of its script, or PowerShell's Start-Process of it (`start` there)."""
    if not words:
        return None
    name = _basename(words[0].value)
    rest = [w.value for w in words[1:]]
    if name in _CODEX_EXES:
        return rest
    if name in _CODEX_RUNNERS or name in _CODEX_DLX:
        i = 0
        if name in _CODEX_DLX:
            if not rest or rest[0].lower() not in ("dlx", "x", "exec"):
                return None
            i = 1
        while i < len(rest) and rest[i].startswith("-"):
            opt, eq, _val = rest[i].partition("=")
            takes = opt in _RUNNER_PACKAGE_OPTS or opt in _CODEX_RUNNER_VALUE_OPTS
            i += 2 if takes and not eq else 1
        if i < len(rest) and (_codex_package(rest[i]) or _basename(rest[i]) in _CODEX_EXES):
            tail = rest[i + 1:]
            return tail[1:] if tail[:1] == ["--"] else tail
        return None
    if name in _NODE_EXES:
        i = 0
        while i < len(rest) and rest[i].startswith("-"):
            i += 1
        if i < len(rest):
            script = rest[i].replace("\\", "/").lower()
            if script == "codex.js" or script.endswith("/codex.js") or "/@openai/codex/" in script:
                return rest[i + 1:]
        return None
    if _is_start_process(words[0].value, lang):
        target, args = _start_process_parts(words)
        if target is not None and _basename(target) in _CODEX_EXES:
            return args or []
        return None
    return None


def _start_process_parts(words):
    """(program, its argument words or None) that PowerShell's Start-Process `words` starts:
    -FilePath or the first positional, -ArgumentList or the second (split at commas and
    blanks)."""
    rest = [w.value for w in words[1:]]
    target, args, j = None, None, 0
    while j < len(rest):
        v = rest[j].lower()
        if v in ("-argumentlist", "-args"):
            if j + 1 < len(rest):
                args = [x for x in re.split(r"[,\s]+", rest[j + 1]) if x]
            j += 2
            continue
        param = v.startswith("-") and not words[j + 1].quoted   # '-x' quoted is a value
        if param and (v in _START_FILE_OPTS or v in _START_VALUE_OPTS):
            if v in _START_FILE_OPTS and j + 1 < len(rest):
                target = rest[j + 1]
            j += 2
            continue
        if not param:
            if target is None:
                target = rest[j]
            elif args is None:      # the second positional is -ArgumentList
                args = [x for x in re.split(r"[,\s]+", rest[j]) if x]
        j += 1
    return target, args


def _inline_script(words):
    """The command text a shell wrapper runs (`bash -c`, `cmd /c`, `powershell -Command`,
    `eval`, `iex`, PowerShell's `.`), else None."""
    name = _basename(words[0].value)
    rest = words[1:]
    if name in _EVALS:
        return " ".join(w.value for w in rest) or None
    flags = _INLINE_FLAGS.get(name)
    if flags:
        for j, w in enumerate(rest):
            if w.value.lower() in flags:
                return " ".join(x.value for x in rest[j + 1:]) or None
    return None


class _Words(object):
    """The `.words` shape effective_start reads, for a command `codex sandbox` runs."""
    __slots__ = ("words",)

    def __init__(self, words):
        self.words = words


def _sandbox_command(args):
    """The command words `codex sandbox` runs (args[0] is "sandbox"): [] when it names none,
    None when an option before it is not one `codex help sandbox` lists. A `--` is skipped and
    the options go on being read: PowerShell drops `--` before a .ps1 (measured 2026-12-16, and
    `codex` is codex.ps1 there), so `codex sandbox -- -C x codex exec` reaches Codex as
    `sandbox -C x codex exec`. Where `--` does reach Codex this reads more options than Codex
    does, and the command it then runs starts with a dash, which is no Codex launcher."""
    i = 1
    while i < len(args):
        a = args[i]
        if a == "--":
            i += 1
            continue
        if not a.startswith("-") or a == "-":
            return args[i:]
        if a.split("=", 1)[0] in _CODEX_SANDBOX_VALUE_OPTS:
            i += 1 if "=" in a else 2
        elif a in _CODEX_SANDBOX_FLAGS:
            i += 1
        elif len(a) > 2 and a[1] != "-" and a[:2] in _CODEX_SANDBOX_VALUE_OPTS:
            i += 1             # a short option with its value attached: -Cdir, -ckey=value
        else:
            return None
    return []


_UNEXPANDED_RE = re.compile(r"[$`%!]|^@")


def _sandbox_runs_codex(args, ctx, depth, sandboxes, hops=0):
    """True when `codex sandbox ...` (args[0] is "sandbox") is denied whatever the token: an
    option `codex help sandbox` does not list; `uninstall` or any shortening of it (in case a
    build infers subcommands); a word the card cannot expand ($X, $(..), a backtick, %X%, !X!,
    PowerShell's @splat), which could become a Codex run; a sandbox two wrapper levels in (the
    shell-wrapper reading stops there); or a command that is itself a Codex run. The command is
    read the way the top level is (wrappers such as env skipped, Codex launchers and shell
    wrappers looked through) but strictly: the sandbox adds no wrapper level, and a wrapper
    left unread at the cap is denied, and so is one whose text does not decode. Otherwise the
    sandbox is added to `sandboxes` (the card decides on the token) and False; with no
    `sandboxes` list it is True. `codex sandbox windows <command>` (or another platform's name)
    is read as `codex sandbox <command>`. What the card does not see, here or at the top level, is
    listed in card_codex_direct's docstring."""
    command = _sandbox_command(args)
    if command and command[0].lower() in _CODEX_SANDBOX_PLATFORMS:
        command = _sandbox_command(["sandbox"] + command[1:])
    if command is None:
        return True
    if command and "uninstall".startswith(command[0].lower()):
        return True
    if any(_UNEXPANDED_RE.search(a) for a in args[1:]):
        return True
    if depth >= 2:
        return True
    if command:
        words = [hooklib.Word(v, v, False, 0, len(v)) for v in command]
        k = hooklib.effective_start(_Words(words))
        if _runs_codex(words[k or 0:], ctx, depth, sandboxes, True, hops=hops + 1):
            return True
    if sandboxes is None:
        return True
    sandboxes.append(args)
    return False


def _names_codex(text):
    """True when text the card cannot read names Codex as a launcher (_NAMES_CODEX_RE)."""
    return bool(text) and _NAMES_CODEX_RE.search(text) is not None


def _api_call_args(text):
    """The parenthesised arguments of each process-API call in a program (`subprocess.run(...)`,
    `os.system(...)`, `execSync(...)`), quoted strings kept whole."""
    out = []
    for m in _LAUNCH_API_RE.finditer(text):
        if text[m.end() - 1] == "(":
            i = m.end() - 1
        else:
            o = _API_CALL_OPEN_RE.match(text, m.end())
            if o is None:
                continue
            i = o.end() - 1
        depth, j, quote = 0, i, None
        while j < len(text):
            c = text[j]
            if quote:
                if c == "\\":
                    j += 1
                elif c == quote:
                    quote = None
            elif c in "'\"`":
                quote = c
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        out.append(text[i:j + 1])
    return out


def _code_before(text, start):
    """The character before a string literal starting at `start`, past its prefix letters
    (r, b, u, f) and blanks; "" at the start."""
    j = start
    while j > 0 and text[j - 1] in "rRbBuUfF" and start - j < 2:
        j -= 1
    head = text[:j].rstrip()
    if not head:
        return ""
    if head[-1] == "=" and len(head) > 1 and head[-2] in "=!<>":
        return "=="
    return head[-1]


def _code_rules(text, command_re, exe_re, anywhere=False):
    """`anywhere` (a process API call's own arguments): a launcher literal counts wherever it
    sits. Otherwise it counts as an argument list's head only after `=`, `[`, `(` or `,`, and
    beside a model subcommand elsewhere in the program only after `=` or `[` (an assignment or a
    list's first word): a dict value (`{"c": "codex", "kind": ...}`), a path part
    (`home / "codex"`) or a lookup (`p.get("codex")`) in a program that also passes `"review"`
    to codex-ask is no Codex run (the accepts-good comparison of 2026-12-17)."""
    if any(m.group(1) not in _CODEX_FREE for m in command_re.finditer(text)):
        return True
    for m in exe_re.finditer(text):
        before = "=" if anywhere else _code_before(text, m.start())
        nxt = m.group(1)
        if (nxt is not None and nxt not in _CODEX_FREE and not nxt.startswith("-")
                and before in ("=", "[", "(", ",")):
            return True
        if before in ("=", "[") and _CODE_MODEL_SUB_RE.search(text):
            return True
    return False


def _code_runs_codex(text):
    """An interpreter's program (python -c, node -e, a heredoc or pipe into python) that runs
    Codex, read narrowly (_CODE_LAUNCHER): a process API, and a Codex command string with a
    non-free first argument, or a Codex launcher string before a non-free argument string or in
    a program holding a model subcommand's string. Lower case anywhere in the program; any case
    inside a process API call's parentheses."""
    if not text or _LAUNCH_API_RE.search(text) is None:
        return False
    if _code_rules(text, _CODE_COMMAND_RE, _CODE_EXE_RE):
        return True
    return any(_code_rules(args, _CODE_COMMAND_ANYCASE_RE, _CODE_EXE_ANYCASE_RE, True)
               for args in _api_call_args(text))


# Python source (python -c, py -3 -c, python - <<EOF, an echo or a PowerShell here-string piped
# into python) is judged by its structure, not its words (the failed review of 2026-12-17: the
# word reading missed `exe = shutil.which('codex'); subprocess.run([exe, 'exec', 'x'])` and
# denied a codex literal that only names a grep pattern, a loop item or text written to a file).
# A process API call (subprocess.run/call/check_call/check_output/Popen/getoutput, os.system,
# os.popen, os.exec*, os.spawn*, os.posix_spawn, os.startfile, pty.spawn, asyncio's
# create_subprocess_exec/_shell) has its program and arguments resolved to values: literals,
# names assigned in the same source (a simple assignment, a list or tuple display, `+=`,
# .append/.extend, a for loop over a display), shutil.which, path joins, f-strings and `+`.
# The argument list is then read by the card's own launcher reading (_runs_codex: codex under
# any launcher name, npx, cmd /c, bash -c, python -c ...), and a string the API hands a shell
# (or that Windows reads as a command line) by its shell reading, in cmd and in bash. A part the
# resolver cannot follow is a hole: the call is a Codex run when it runs Codex with the hole
# filled with a harmless word, and unknown when it does with the hole filled with codex.
# Unknown, a launch API used other than by a call (`map(subprocess.run, x)`), exec/eval of text
# not written in the source, and source that does not parse all deny only when the source names
# Codex (_names_codex). A string never handed to a launch API is data.
_PY_HOLE = "\x00"
_PY_MORE = "\x01"
_PY_HOSTILE = ("codex", "codex exec x & codex exec x; codex exec x")
_PY_CAP = 64
_PY_API = {
    "subprocess.run": "argv", "subprocess.call": "argv", "subprocess.check_call": "argv",
    "subprocess.check_output": "argv", "subprocess.Popen": "argv", "pty.spawn": "argv",
    "subprocess.getoutput": "shell", "subprocess.getstatusoutput": "shell",
    "os.system": "shell", "os.popen": "shell", "asyncio.create_subprocess_shell": "shell",
    "asyncio.create_subprocess_exec": "args", "os.startfile": "file",
    "os.posix_spawn": "posix", "os.posix_spawnp": "posix"}
_PY_API_ATTR_RE = re.compile(
    r"(?:(Popen|check_call|check_output|getoutput|getstatusoutput)|(create_subprocess_shell)"
    r"|(create_subprocess_exec)|(exec[lv]p?e?)|(spawn[lv]p?e?)|(posix_spawnp?)|(startfile))\Z")
_PY_ATTR_KINDS = ("argv", "shell", "args", "exec", "spawn", "posix", "file")
_PY_PASS = frozenset(("str", "os.fspath", "pathlib.Path", "pathlib.PurePath", "pathlib.WindowsPath",
                      "pathlib.PureWindowsPath", "os.path.expanduser", "os.path.expandvars",
                      "os.path.abspath", "os.path.normpath", "os.path.realpath", "os.path.normcase",
                      "shlex.quote", "shutil.which", "list", "tuple"))
_PY_JOIN = frozenset(("os.path.join", "pathlib.Path", "pathlib.PurePath", "pathlib.WindowsPath"))
_PY_METHODS = frozenset(("resolve", "absolute", "expanduser", "strip", "lstrip", "rstrip",
                         "as_posix", "copy"))


def _py_combos(lists):
    """Every concatenation choosing one value from each list, or None past _PY_CAP."""
    out = [[]]
    for vs in lists:
        out = [o + [v] for o in out for v in vs]
        if len(out) > _PY_CAP:
            return None
    return out


class _PyReader(object):
    """One Python program's imports and name bindings, and the values an expression in it can
    take (_PyReader.vals): a str (a _PY_HOLE marks a part not followed) or a list of str (a
    _PY_MORE element stands for elements not counted)."""

    def __init__(self, tree):
        self.tree = tree
        self.imports, self.star, self.parent, self.fixed = {}, [], {}, {}
        self.binds = collections.defaultdict(list)
        done = set()

        def bind(target, kind, value=None):
            if isinstance(target, ast.Name):
                self.binds[target.id].append((kind, value))
                done.add(id(target))
            elif isinstance(target, (ast.Tuple, ast.List)):
                vs = value.elts if (kind == "value" and isinstance(value, (ast.Tuple, ast.List))
                                    and len(value.elts) == len(target.elts)) else None
                if vs and any(isinstance(x, ast.Starred) for x in vs + target.elts):
                    vs = None
                for i, t in enumerate(target.elts):
                    bind(t, "value" if vs else "unknown", vs[i] if vs else None)
            elif isinstance(target, ast.Starred):
                bind(target.value, "unknown")

        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                self.parent[id(child)] = node
            if isinstance(node, ast.Import):
                for a in node.names:
                    local = a.asname or a.name.split(".")[0]
                    self.imports[local] = a.name if a.asname else local
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    if a.name == "*":
                        self.star.append(node.module or "")
                    else:
                        self.imports[a.asname or a.name] = "%s.%s" % (node.module or "", a.name)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    bind(t, "value", node.value)
            elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and node.value is not None:
                bind(node.target, "value", node.value)
            elif isinstance(node, ast.AugAssign):
                bind(node.target, "extend" if isinstance(node.op, ast.Add) else "unknown",
                     node.value)
            elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
                bind(node.target, "iter" if isinstance(node.target, ast.Name) else "unknown",
                     node.iter)
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and isinstance(node.func.value, ast.Name)
                  and node.func.attr in ("append", "extend", "insert", "__setitem__")):
                kind = node.func.attr if node.func.attr in ("append", "extend") else "unknown"
                self.binds[node.func.value.id].append((kind, node.args[0] if node.args else None))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and id(node) not in done:
                self.binds[node.id].append(("unknown", None))
            elif isinstance(node, ast.arg):
                self.binds[node.arg].append(("unknown", None))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self.binds[node.name].append(("unknown", None))
            elif isinstance(node, ast.ExceptHandler) and node.name:
                self.binds[node.name].append(("unknown", None))

    def qual(self, e, depth=0):
        """The dotted name an expression refers to (`sp.run` -> subprocess.run), else None."""
        if depth > 20:
            return None
        if isinstance(e, ast.Name):
            if e.id in self.imports:
                return self.imports[e.id]
            binds = self.binds.get(e.id)
            if not binds:
                for mod in self.star:
                    if "%s.%s" % (mod, e.id) in _PY_API:
                        return "%s.%s" % (mod, e.id)
                return e.id
            for kind, v in binds:
                q = self.qual(v, depth + 1) if kind == "value" else None
                if q:
                    return q
            return None
        if isinstance(e, ast.Attribute):
            base = self.qual(e.value, depth + 1)
            return "%s.%s" % (base, e.attr) if base else None
        if isinstance(e, ast.Call) and e.args and isinstance(e.args[0], ast.Constant):
            f = self.qual(e.func, depth + 1)
            if f in ("__import__", "importlib.import_module") and isinstance(e.args[0].value, str):
                return e.args[0].value
            if (f == "getattr" and len(e.args) > 1 and isinstance(e.args[1], ast.Constant)
                    and isinstance(e.args[1].value, str)):
                base = self.qual(e.args[0], depth + 1)
                return "%s.%s" % (base, e.args[1].value) if base else None
        return None

    def api(self, func):
        """The launch API kind a call's function is (_PY_API), else None."""
        q = self.qual(func)
        if q in _PY_API:
            return _PY_API[q]
        if q and q.startswith("asyncio.subprocess.") and "asyncio." + q[19:] in _PY_API:
            return _PY_API["asyncio." + q[19:]]
        if isinstance(func, ast.Attribute):
            attr = func.attr                # `x.Popen(...)`: a name only a launch API has
        elif q and q.startswith(("os.", "subprocess.", "asyncio.", "pty.")):
            attr = q.rsplit(".", 1)[-1]     # `from os import execvp`
        else:
            return None
        m = _PY_API_ATTR_RE.match(attr)
        return _PY_ATTR_KINDS[m.lastindex - 1] if m else None

    def strs(self, e, seen=()):
        return [v if isinstance(v, str) else _PY_HOLE for v in self.vals(e, seen)]

    def vals(self, e, seen=()):
        out = self._vals(e, seen)
        return out if out and len(out) <= _PY_CAP else [_PY_HOLE]

    def _vals(self, e, seen):
        if e is None or len(seen) > 30:
            return [_PY_HOLE]
        if isinstance(e, ast.Constant):
            v = e.value
            return [v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)]
        if isinstance(e, ast.JoinedStr):
            parts = []
            for v in e.values:
                parts.append(self.strs(v.value, seen) if isinstance(v, ast.FormattedValue)
                             else self.strs(v, seen))
            got = _py_combos(parts)
            return None if got is None else ["".join(c) for c in got]
        if isinstance(e, (ast.List, ast.Tuple)):
            elems = []
            for x in e.elts:
                if isinstance(x, ast.Starred):
                    vs = self.vals(x.value, seen)
                    elems.append([tuple(v) if isinstance(v, list) else (_PY_MORE,) for v in vs])
                else:
                    elems.append([(v,) if isinstance(v, str) else (_PY_HOLE,)
                                  for v in self.vals(x, seen)])
            got = _py_combos(elems)
            return None if got is None else [[s for t in c for s in t] for c in got]
        if isinstance(e, ast.Name):
            return self._name(e.id, seen)
        if isinstance(e, ast.BinOp):
            return self._binop(e, seen)
        if isinstance(e, ast.BoolOp):
            return [v for x in e.values for v in self.vals(x, seen)]
        if isinstance(e, ast.IfExp):
            return self.vals(e.body, seen) + self.vals(e.orelse, seen)
        if isinstance(e, ast.Attribute):
            return ["python"] if self.qual(e) in ("sys.executable", "sys._base_executable") \
                else [_PY_HOLE]
        if isinstance(e, ast.Call):
            return self._call(e, seen)
        return [_PY_HOLE]

    def _name(self, name, seen):
        if name in self.fixed:
            return self.fixed[name]
        binds = self.binds.get(name)
        if not binds or name in seen:
            return [_PY_HOLE]
        seen = tuple(seen) + (name,)

        def refers(v):
            return v is not None and any(isinstance(n, ast.Name) and n.id == name
                                         for n in ast.walk(v))
        bases, adds = [], []
        for kind, v in binds:
            if kind == "value" and not refers(v):
                bases.extend(self.vals(v, seen))
            elif kind == "iter":
                for it in self.vals(v, seen):
                    bases.extend(it if isinstance(it, list) else [_PY_HOLE])
            elif kind not in ("value", "extend", "append"):
                bases.append(_PY_HOLE)
        self.fixed[name] = bases or [_PY_HOLE]
        try:
            for kind, v in binds:
                if kind == "value" and refers(v):
                    bases.extend(self.vals(v, seen))
                elif kind == "extend":
                    adds.append(self.vals(v, seen))
                elif kind == "append":
                    adds.append([[s] for s in self.strs(v, seen)])
        finally:
            del self.fixed[name]
        out = list(bases)
        for add in adds:
            out.extend(b + a for b in bases for a in add if type(a) is type(b))
        return out[:_PY_CAP + 1]

    def _binop(self, e, seen):
        left, right = self.vals(e.left, seen), self.vals(e.right, seen)
        out = []
        for a in left:
            for b in right:
                if isinstance(e.op, ast.Add):
                    if isinstance(a, list) and b == _PY_HOLE:
                        b = [_PY_MORE]
                    if isinstance(b, list) and a == _PY_HOLE:
                        a = [_PY_MORE]
                    out.append(a + b if type(a) is type(b) else _PY_HOLE)
                elif isinstance(e.op, ast.Div) and isinstance(a, str) and isinstance(b, str):
                    out.append(a + "/" + b)
                elif isinstance(e.op, ast.Mod) and isinstance(a, str):
                    out.append(re.sub(r"%[-#0 +]*\d*(?:\.\d+)?[a-zA-Z]", _PY_HOLE, a))
                else:
                    out.append(_PY_HOLE)
        return out

    def _call(self, e, seen):
        f = e.func
        q = self.qual(f)
        if q in _PY_JOIN and e.args:
            got = _py_combos([self.strs(a, seen) for a in e.args])
            return None if got is None else ["/".join(c) for c in got]
        if q in _PY_PASS and e.args:
            return self.vals(e.args[0], seen)
        if q in ("shlex.split",) and e.args:
            return [v.split() if isinstance(v, str) else v for v in self.vals(e.args[0], seen)]
        if isinstance(f, ast.Attribute):
            if f.attr in _PY_METHODS and not e.args:
                return self.vals(f.value, seen)
            if f.attr == "split" and not e.args:
                return [v.split() if isinstance(v, str) else _PY_HOLE
                        for v in self.vals(f.value, seen)]
            if f.attr == "format":
                return [re.sub(r"\{[^{}]*\}", _PY_HOLE, v) if isinstance(v, str) else _PY_HOLE
                        for v in self.vals(f.value, seen)]
            if f.attr == "join" and len(e.args) == 1:
                out = []
                for sep in self.strs(f.value, seen):
                    for v in self.vals(e.args[0], seen):
                        out.append(sep.join(v) if isinstance(v, list) else _PY_HOLE)
                return out
        return [_PY_HOLE]

    def launches(self):
        """(kind, call) for each launch API call; ("unknown", node) for a launch API used other
        than by a call, and for exec/eval/compile of text not written in the source;
        ("source", text) for exec/eval/compile of a literal."""
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call):
                kind = self.api(node.func)
                if kind:
                    yield kind, node
                    continue
                if self.qual(node.func) in ("exec", "eval", "compile") and node.args:
                    for v in self.strs(node.args[0]):
                        yield ("unknown", node) if _PY_HOLE in v else ("source", v)
            elif isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Load):
                parent = self.parent.get(id(node))
                if (isinstance(parent, ast.Call) and parent.func is node) \
                        or isinstance(parent, ast.Attribute) \
                        or (isinstance(parent, ast.Assign) and parent.value is node):
                    continue
                if self.api(node):
                    yield "unknown", node


def _py_argvs(reader, kind, call):
    """[(form, value)] a launch call runs: ("argv", [words]) or ("shell", text)."""
    args, kw = call.args, {k.arg: k.value for k in call.keywords if k.arg}
    if any(isinstance(a, ast.Starred) for a in args[:1]):
        return [("argv", [_PY_MORE])]
    out = []
    if kind in ("argv", "shell"):
        first = args[0] if args else kw.get("args", kw.get("cmd", kw.get("command")))
        for v in reader.vals(first):
            out.append(("argv", v) if isinstance(v, list) else ("shell", v))
        if "executable" in kw:
            out.extend(("argv", [v]) for v in reader.strs(kw["executable"]))
        return out
    if kind == "file":
        return [("argv", [v]) for v in reader.strs(args[0] if args else kw.get("filepath"))]
    lead = {"args": 0, "exec": 0, "posix": 0, "spawn": 1}[kind]
    if len(args) <= lead:
        return [("argv", [_PY_MORE])]
    paths = reader.strs(args[lead])
    if kind == "args":
        tails = reader.vals(ast.List(elts=list(args[1:]), ctx=ast.Load()))
    elif kind == "posix" or "v" in _py_call_attr(call):
        tails = [t[1:] if isinstance(t, list) else [_PY_MORE]
                 for t in reader.vals(args[lead + 1] if len(args) > lead + 1 else None)]
    else:
        tails = [t[1:] for t in reader.vals(ast.List(elts=list(args[lead + 1:]), ctx=ast.Load()))
                 if isinstance(t, list)] or [[_PY_MORE]]
    return [("argv", [p] + list(t)) for p in paths for t in tails][:_PY_CAP]


def _py_call_attr(call):
    """A call's function name (`os.execvp(...)` -> execvp)."""
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def _py_runs_codex(text, ctx, depth=0, hops=0, strict=False, _nest=0):
    """True when Python source runs Codex, read by its structure (see _PY_HOLE above)."""
    if not text:
        return False
    mentions = strict or _names_codex(text)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
    except Exception:  # noqa: BLE001 -- SyntaxError, a NUL byte's ValueError, RecursionError
        return mentions
    reader = _PyReader(tree)
    unknown = False

    def runs(form, value):
        if form == "shell":
            return any(_text_runs_codex(_Read("script", lang, value, None), ctx, depth, None,
                                        False) for lang in ("cmd", "bash") if value.strip())
        words = [w for w in value if w]
        if not words:
            return False
        view = _mkwords(words)
        k = hooklib.effective_start(_Words(view)) or 0
        return _runs_codex(view[k:], ctx, depth, None, False, "cmd", hops=hops + 1)

    def fill(form, value, hole):
        if form == "shell":
            return value.replace(_PY_HOLE, hole).replace(_PY_MORE, hole)
        out = []
        for w in value:
            if w == _PY_MORE:
                out.extend([hole] if hole != "x" else [])
            else:
                out.append(w.replace(_PY_HOLE, hole))
        return out

    for kind, node in reader.launches():
        if kind == "unknown":
            unknown = True
            continue
        if kind == "source":
            if _nest < 4 and _py_runs_codex(node, ctx, depth, hops, strict, _nest + 1):
                return True
            continue
        for form, value in _py_argvs(reader, kind, node):
            if runs(form, fill(form, value, "x")):
                return True
            holes = _PY_HOLE in "".join(value) or _PY_MORE in "".join(value)
            if not unknown and holes and any(runs(form, fill(form, value, h)) for h in _PY_HOSTILE):
                unknown = True
    return unknown and mentions


def _bash_cli(rest):
    """bash/sh/zsh's reading of its arguments: -c anywhere in a cluster (-lc) runs the first word
    after the options, with the words after it as $0, $1 ...; -o and -O take a value; with no
    -c, a script file runs (judged only when it is a Codex launcher), and -s or no operand reads
    the script from stdin."""
    c = s = False
    i = 0
    while i < len(rest):
        a = rest[i].value
        if a in ("-", "--"):
            i += 1
            break
        if a.startswith("--"):
            i += 2 if a in ("--rcfile", "--init-file") else 1
            continue
        if len(a) > 1 and a[0] in "-+":
            if a[0] == "-":
                c = c or "c" in a
                s = s or "s" in a
            i += 2 if a[-1] in "oO" else 1
            continue
        break
    ops = rest[i:]
    if c:
        return _Read("script", "bash", ops[0].value, ops[1:]) if ops else None
    if ops and not s:
        return _Read("launch", "bash", None, ops) if _basename(ops[0].value) in _CODEX_EXES \
            else None
    return _Read("stdin", "bash", None, None)


def _ps_param(key):
    """What PowerShell's command-line switch `key` (lower-cased, its - or / removed) takes."""
    for name, shortest, kind in _PS_CLI:
        if len(key) >= len(shortest) and name.startswith(key):
            return kind
    return None


def _ps_cli(rest, pwsh):
    """powershell/pwsh's reading of its arguments (_PS_CLI): -Command runs the rest as one
    script (`-` reads stdin), -EncodedCommand its base64 value, -File the script it names with
    the rest as its arguments. The first positional word starts the command for powershell.exe
    and is the -File for pwsh. A switch may start with any of _PS_DASHES and carry its value
    after a colon (-Command:x); an unknown one is skipped. No command at all reads stdin."""
    i = 0
    while i < len(rest):
        a = rest[i].value
        key = a[1:].lower() if len(a) > 1 and a[0] in _PS_DASHES else None
        if key is not None and pwsh and key.startswith("-"):
            key = key[1:]
        if key is None:
            if a == "-":
                return _Read("stdin", "ps", None, None)
            if pwsh:
                return _Read("launch", "ps", None, rest[i:])
            return _Read("script", "ps", " ".join(w.value for w in rest[i:]), None)
        key, _colon, inline = key.partition(":")
        kind = _ps_param(key)
        after = (_mkwords([a.split(":", 1)[1]]) if inline else []) + list(rest[i + 1:])
        if kind == "command":
            text = " ".join(w.value for w in after)
            if text.strip() == "-":
                return _Read("stdin", "ps", None, None)
            return _Read("script", "ps", text, None) if text.strip() else None
        if kind == "encoded":
            return _Read("encoded", "ps", after[0].value, None) if after else None
        if kind == "file":
            if after and after[0].value == "-":
                return _Read("stdin", "ps", None, None)
            return _Read("launch", "ps", None, after) if after else None
        i += 2 if kind == "value" and not inline else 1     # an unknown switch: read on
    return _Read("stdin", "ps", None, None)


def _cmd_arg(value):
    """One argument as it reaches cmd's command line: quoted when it holds a space or is empty
    (Git Bash and PowerShell quote such an argument for a native program)."""
    if value == "" or (re.search(r"\s", value) and '"' not in value):
        return '"%s"' % value
    return value


def _cmd_cli(rest):
    """cmd's reading of its arguments: /c, /k or /r (also // from Git Bash, and with the command
    attached: /ccodex) runs the rest as one line; with none of them cmd reads stdin."""
    for j, w in enumerate(rest):
        m = _CMD_RUN_RE.match(w.value)
        if m:
            parts = [w.value[m.end():]] + [_cmd_arg(x.value) for x in rest[j + 1:]]
            text = " ".join(p for p in parts if p)
            return _Read("script", "cmd", text, None) if text.strip() else None
    return _Read("stdin", "cmd", None, None)


def _cmd_start(rest, lang):
    """cmd's start (Git Bash's runs it): its first quoted argument is the window title, its
    /switches are skipped (/d, /node and /affinity take a value), and the program it starts is
    the rest. Git Bash quotes only an empty argument or one with a space, so only such a word is
    a title there."""
    i, titled = 0, False
    while i < len(rest):
        w = rest[i]
        v = w.value
        title = w.raw.startswith('"') if lang == "cmd" else (v == "" or bool(re.search(r"\s", v)))
        if title and not titled:
            titled = True
            i += 1
            continue
        if v.startswith("/"):
            i += 2 if v.lstrip("/").lower() in _CMD_START_VALUE_OPTS else 1
            continue
        break
    return _Read("launch", "cmd", None, rest[i:]) if i < len(rest) else None


def _runner_call(name, rest):
    """The command line a package runner's -c/--call runs (npm exec -c, npx -c; pnpm's -c is
    --shell-mode, which runs its command the same way), else None."""
    i = 0
    if name in _CODEX_DLX:
        if not rest or rest[0].lower() not in ("dlx", "x", "exec"):
            return None
        i = 1
    while i < len(rest) and rest[i].startswith("-") and rest[i] != "--":
        opt, eq, val = rest[i].partition("=")
        if opt in ("-c", "--call", "--shell-mode"):
            return val if eq else (rest[i + 1] if i + 1 < len(rest) else None)
        takes = opt in _RUNNER_PACKAGE_OPTS or opt in _CODEX_RUNNER_VALUE_OPTS
        i += 2 if takes and not eq else 1
    return None


def _node_cli(rest):
    """node's reading: -e/--eval/-p/--print runs the next word as its program; a script file
    is not read; no script, or `-`, reads the program from stdin."""
    i = 0
    while i < len(rest):
        v = rest[i].value
        if v in ("-e", "--eval", "-p", "--print", "-pe"):
            return _Read("code", None, rest[i + 1].value if i + 1 < len(rest) else "", None)
        if v.startswith(("--eval=", "--print=")):
            return _Read("code", None, v.split("=", 1)[1], None)
        if v == "-":
            return _Read("stdin-code", None, None, None)
        if not v.startswith("-"):
            return None
        i += 1
    return _Read("stdin-code", None, None, None)


def _reads(words, lang):
    """What these words (the executed word first, in shell `lang`: "bash", "ps" or "cmd") hand
    a shell or an interpreter to run, as a _Read, else None: eval/iex/., a shell's script
    (bash -c, powershell's command, -EncodedCommand or -File, cmd /c), the program cmd's start
    or call starts, a package runner's -c line, python's or node's inline program, or a shell or
    interpreter reading its script from stdin."""
    name = _basename(words[0].value)
    bare = _bare(name)
    rest = words[1:]
    if name in _EVALS:
        text = " ".join(w.value for w in rest)
        if not text:
            return None
        return _Read("script", "ps" if name in ("iex", "invoke-expression") else lang, text, None)
    if bare in _BASH_SHELLS:
        return _bash_cli(rest)
    if bare in ("powershell", "pwsh"):
        return _ps_cli(rest, bare == "pwsh")
    if bare == "cmd" or name in _COMSPEC_NAMES:
        return _cmd_cli(rest)
    if _is_start_process(words[0].value, lang):
        target, args = _start_process_parts(words)  # its program, read as a launch (cmd /c ...)
        if target is None:
            return None
        return _Read("launch", "ps", None, _mkwords([target] + (args or [])))
    if name == "start" and lang != "ps":
        return _cmd_start(rest, lang)
    if name == "call" and lang == "cmd":
        return _Read("launch", "cmd", None, rest) if rest else None
    if bare in ("npm", "npx", "pnpm", "pnpx", "yarn", "bun", "bunx"):
        call = _runner_call(name, [w.value for w in rest])
        return None if call is None else _Read("script", "cmd", call, None)
    if bare == "node":
        return _node_cli(rest)
    view = _Words(words)
    prog = _c_program(view, powershell=lang == "ps")
    if prog is not None:
        return _Read("code", "py", prog, None)
    if python_program_on_stdin(view):
        return _Read("stdin-code", "py", None, None)
    return None


_BRACE_RE = re.compile(r"\{([^{}\s'\"\\$`]*,[^{}\s'\"\\$`]*)\}")


def _brace_words(raw, budget=16, steps=4096):
    """bash's brace expansion of one plain word (`{codex,exec}`, `c{odex,}`), as the words it
    becomes in bash's order (empty ones dropped, at most `budget`), else None. Expanded with a
    stack, not recursion: 1,500 groups in one word raised RecursionError (2026-12-17)."""
    if any(c in raw for c in "'\"\\$`") or not _BRACE_RE.search(raw):
        return None
    out, todo = [], [raw]
    while todo and len(out) < budget and steps > 0:
        steps -= 1
        word = todo.pop()
        m = _BRACE_RE.search(word)
        if m is None:
            if word:
                out.append(word)
            continue
        alts = [word[:m.start()] + alt + word[m.end():] for alt in m.group(1).split(",")]
        todo.extend(reversed(alts))
    return out or None


def _head(words, lang, aliases):
    """The words as the shell runs them: an alias this text defined replaced by its value, and
    in bash the command word's brace expansion done."""
    w0 = words[0]
    if aliases and not w0.quoted and w0.value.lower() in aliases:
        words = _mkwords(aliases[w0.value.lower()]) + list(words[1:])
        w0 = words[0]
    if lang == "bash" and not w0.quoted:
        alts = _brace_words(w0.raw)
        if alts:
            words = _mkwords(alts) + list(words[1:])
    return words


class _CmdCommand(object):
    """One command of a cmd line: the shape _judge_unit reads (words, sep_before, text)."""
    __slots__ = ("words", "sep_before", "text", "redirects", "scope")

    def __init__(self, words, sep_before, text):
        self.words = words
        self.sep_before = sep_before
        self.text = text
        self.redirects = ()
        self.scope = ()


def _cmd_line(text):
    """cmd's split of one line into commands: outside double quotes, &, &&, ||, | and a newline
    end a command and ^ escapes the next character (cmd removes it); a single quote is an
    ordinary character; a redirection and its target are dropped; a leading @ and a block's
    parentheses are syntax."""
    cmds, words, buf, raw = [], [], [], []
    state = {"quoted": False, "started": False, "skip": False, "sep": "", "at": 0}

    def end_word():
        if state["started"]:
            if state["skip"]:
                state["skip"] = False
            else:
                words.append(hooklib.Word("".join(buf), "".join(raw), state["quoted"], 0, 0))
        del buf[:], raw[:]
        state["quoted"] = state["started"] = False

    def end_cmd(sep, at, nxt):
        end_word()
        if words:
            cmds.append(_CmdCommand(list(words), state["sep"], text[state["at"]:at]))
        del words[:]
        state["sep"], state["at"] = sep, nxt

    i, n, inq = 0, len(text), False
    while i < n:
        c = text[i]
        if inq:
            raw.append(c)
            if c == '"':
                inq = False
            else:
                buf.append(c)
            i += 1
            continue
        if c == '"':
            inq = state["quoted"] = state["started"] = True
            raw.append(c)
            i += 1
        elif c == "^":
            if i + 1 < n and text[i + 1] != "\n":
                buf.append(text[i + 1])
                raw.append(text[i:i + 2])
                state["started"] = True
            i += 2
        elif c in " \t":
            end_word()
            i += 1
        elif c in "&|\r\n":
            op = text[i:i + 2] if text[i:i + 2] in ("&&", "||") else c
            end_cmd("|" if op == "|" else op if len(op) == 2 else ";", i, i + len(op))
            i += len(op)
        elif c == "(" and not words and not state["started"]:
            i += 1
        elif c == ")":
            end_cmd(";", i, i + 1)
            i += 1
        elif c in "<>":
            if state["started"] and not state["quoted"] and "".join(buf).isdigit():
                del buf[:], raw[:]
                state["started"] = False
            else:
                end_word()
            i += 1
            while i < n and text[i] in ">&":
                i += 1
            if i < n and text[i].isdigit() and text[i - 1] == "&":
                i += 1              # 2>&1: no target word
            else:
                state["skip"] = True
        elif c == "@" and not words and not state["started"]:
            i += 1
        else:
            buf.append(c)
            raw.append(c)
            state["started"] = True
            i += 1
    end_cmd("", n, n)
    return cmds


_CMD_IF_KEYS = frozenset(("errorlevel", "exist", "defined", "cmdextversion"))
_CMD_IF_OPS = frozenset(("==", "equ", "neq", "lss", "leq", "gtr", "geq"))


def _cmd_word(word, cut):
    return hooklib.Word(word.value[cut:], word.raw[cut:], word.quoted, 0, 0)


def _cmd_unwrap(words, depth=0):
    """The commands one cmd command runs (the review of 2026-12-17): the command after a for's
    `do`, after `if [/i] [not] <condition>` and after `else`, with a block's `(` and a leading
    `@` dropped; and a `for /f` set in single quotes or backquotes, which cmd runs as a command.
    A `do` in a later command (the set's `)` ends this one in _cmd_line) is dropped there. An
    if condition of no known shape has each of the next words judged as the command."""
    out = []
    while words and depth < 8:
        w0 = words[0]
        if w0.raw[:1] in ("(", "@"):
            words = ([_cmd_word(w0, 1)] if len(w0.raw) > 1 else []) + list(words[1:])
            continue
        low = w0.value.lower()
        if low in ("do", "else"):
            words = words[1:]
            continue
        if low == "for":
            lows = [w.value.lower() for w in words]
            k = lows.index("in", 1) if "in" in lows[1:] else len(lows)
            d = lows.index("do", k) if "do" in lows[k:] else len(lows)
            sets = " ".join(w.value for w in words[k + 1:d]).strip()
            sets = sets[1:] if sets.startswith("(") else sets
            sets = sets[:-1] if sets.endswith(")") else sets
            sets = sets.strip()
            if "/f" in lows[1:k] and len(sets) > 1 and sets[0] in "'`" and sets[-1] == sets[0]:
                for c in _cmd_line(sets[1:-1]):
                    out.extend(_cmd_unwrap(c.words, depth + 1))
            words = words[d + 1:]
            continue
        if low == "if":
            j = 1
            if j < len(words) and words[j].value.lower() == "/i":
                j += 1
            if j < len(words) and words[j].value.lower() == "not":
                j += 1
            w1 = words[j].raw if j < len(words) else ""
            w2 = words[j + 1].raw if j + 1 < len(words) else ""
            if w1.lower() in _CMD_IF_KEYS:
                j += 2
            elif "==" in w1 and not w1.endswith("=="):
                j += 1
            elif w1.endswith("==") or w2.startswith("==") and w2 != "==":
                j += 2
            elif w2.lower() in _CMD_IF_OPS:
                j += 3
            else:
                for k in range(j, min(j + 4, len(words))):
                    out.extend(_cmd_unwrap(words[k:], depth + 1))
                return out
            words = words[j:]
            continue
        break
    if words and depth < 8:
        out.append(list(words))
    return out


def _cmd_commands(text):
    """The commands of a cmd /c line, read both ways cmd may: a line starting with a double
    quote loses that quote and the last one on the line (cmd's rule unless the quoted text names
    a program, so the line as written is read too)."""
    cmds = []
    s = text.lstrip()
    if s.startswith('"'):
        body = s[1:]
        k = body.rfind('"')
        cmds.extend(_cmd_line(body[:k] + body[k + 1:] if k >= 0 else body))
    return cmds + _cmd_line(text)


_PS_LIT = r"(?:'(?:[^']|'')*'|\"[^\"`$]*\")"
_PS_CONCAT_RE = re.compile(r"\(\s*(%s(?:\s*\+\s*%s)*)\s*\)" % (_PS_LIT, _PS_LIT))
_PS_LIT_RE = re.compile(_PS_LIT)


def _ps_concat(m):
    parts = [lit[1:-1].replace("''", "'") if lit[0] == "'" else lit[1:-1]
             for lit in _PS_LIT_RE.findall(m.group(1))]
    return "'%s'" % "".join(parts).replace("'", "''")


def _ps_quoted(text):
    """[(start, end)] of each quoted string in PowerShell text whose inside runs no code: every
    single-quoted one, and a double-quoted one holding no `$(` (_ps_unblock's quote rules)."""
    spans = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "`":
            i += 2
            continue
        if c == "'" or c in hooklib._PS_SQUOTES:
            j = i + 1
            while j < n:
                if text[j] == "'" or text[j] in hooklib._PS_SQUOTES:
                    if j + 1 < n and (text[j + 1] == "'" or text[j + 1] in hooklib._PS_SQUOTES):
                        j += 2
                        continue
                    break
                j += 1
            spans.append((i, j + 1))
            i = j + 1
            continue
        if c == '"' or c in hooklib._PS_DQUOTES:
            j = i + 1
            while j < n and not (text[j] == '"' or text[j] in hooklib._PS_DQUOTES):
                j += 2 if text[j] == "`" else 1
            if "$(" not in text[i:j]:
                spans.append((i, j + 1))
            i = j + 1
            continue
        i += 1
    return spans


def _ps_unblock(text):
    """PowerShell text with each script block's braces made statement breaks, so the commands
    inside a block (`Invoke-Command { codex exec }`, `& {...}`, `% {...}`) are read as commands.
    A hashtable's @{ } and a ${name} keep theirs; quoted text is skipped."""
    out = list(text)
    stack = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "`":
            i += 2
            continue
        if c == "'" or c in hooklib._PS_SQUOTES:
            j = i + 1
            while j < n:
                if text[j] == "'" or text[j] in hooklib._PS_SQUOTES:
                    if j + 1 < n and (text[j + 1] == "'" or text[j + 1] in hooklib._PS_SQUOTES):
                        j += 2
                        continue
                    break
                j += 1
            i = j + 1
            continue
        if c == '"' or c in hooklib._PS_DQUOTES:
            j = i + 1
            while j < n and not (text[j] == '"' or text[j] in hooklib._PS_DQUOTES):
                j += 2 if text[j] == "`" else 1
            i = j + 1
            continue
        if c == "{":
            keep = i > 0 and text[i - 1] in "@$"
            stack.append(keep)
            if not keep:
                out[i] = ";"
        elif c == "}":
            if not (stack.pop() if stack else False):
                out[i] = ";"
        i += 1
    return "".join(out)


def _ps_text(text):
    """PowerShell text as codex-direct reads it: a parenthesised sum of string literals made the
    one literal it evaluates to (`& ('co'+'dex')` -> `& 'codex'`), then script blocks opened. A
    sum inside a quoted string is text, not an expression: rewriting it there broke a python -c
    program's `t.find('...Codex')` into source that does not parse (the accepts-good comparison
    of the review fix, 2026-12-17)."""
    spans = _ps_quoted(text) if "(" in text else []

    def concat(m):
        if any(a < m.start() < b for a, b in spans):
            return m.group(0)
        return _ps_concat(m)
    return _ps_unblock(_PS_CONCAT_RE.sub(concat, text))


def _split(text, lang, ctx):
    if lang == "cmd":
        return _cmd_commands(text)
    if lang == "ps":
        return hooklib.split_commands(_ps_text(text), ctx.cwd, "PowerShell")
    return hooklib.split_commands(text, ctx.cwd, "Bash")


def _ps_decoded(text):
    """-EncodedCommand's script: base64 of UTF-16LE, read the way Windows PowerShell 5.1 reads it
    (measured 2026-12-17 with echo payloads): whitespace anywhere in the value is skipped (spaces,
    a tab, CRLF), an `=` past the padding is ignored, and an odd trailing byte decodes to a
    replacement character. Raises where PowerShell refuses the value: missing padding, a
    character outside base64 ("abc" fails both ways)."""
    s = re.sub(r"\s+", "", text)
    data = s.rstrip("=")
    pad = -len(data) % 4
    if len(s) - len(data) < pad:
        raise ValueError("-EncodedCommand without its padding")
    raw = base64.b64decode(data + "=" * pad, validate=True)
    return raw.decode("utf-16-le", errors="replace")


_VAR_HEAD_RE = re.compile(r"\$\{?([A-Za-z_]\w*)\}?\Z")
_PS_ASSIGN_WORD_RE = re.compile(r"\$([A-Za-z_]\w*)=(.+)\Z", re.S)


def _aliases(cmds, lang):
    """{name: [value words]} for each alias these commands define: bash `alias c='codex exec'`,
    PowerShell Set-Alias/sal/New-Alias/nal (-Name and -Value by any prefix, or by position).
    bash expands an alias from the next line on and PowerShell from the next statement; a use on
    the defining line is read as a use too (it names Codex either way)."""
    out = {}
    for cmd in cmds:
        w = [x.value for x in cmd.words]
        if not w:
            continue
        head = w[0].lower()
        if lang == "bash" and head == "alias":
            for a in w[1:]:
                name, eq, value = a.partition("=")
                if eq and value.split():
                    out[name.lower()] = value.split()
        elif lang == "ps" and head in ("set-alias", "sal", "new-alias", "nal"):
            got = {"name": None, "value": None}
            j = 1
            while j < len(w):
                a = w[j]
                if a.startswith("-") and len(a) > 1:
                    key = a[1:].lower()
                    hit = [p for p in ("name", "value") if p.startswith(key)]
                    if hit and len(hit) == 1 and j + 1 < len(w):
                        got[hit[0]] = w[j + 1]
                        j += 2
                        continue
                    j += 1 if any(s.startswith(key) for s in ("force", "passthru", "whatif",
                                                                "confirm")) else 2
                    continue
                for p in ("name", "value"):
                    if got[p] is None:
                        got[p] = a
                        break
                j += 1
            if got["name"] and got["value"]:
                out[got["name"].lower()] = [got["value"]]
    return out


def _ps_vars(cmds):
    """{name: [value words]} for each PowerShell variable these commands assign
    (`$c = 'codex'`, `$c='codex'`)."""
    out = {}
    for cmd in cmds:
        w = cmd.words
        if len(w) >= 3 and w[1].value == "=" and _VAR_HEAD_RE.match(w[0].value):
            out[_VAR_HEAD_RE.match(w[0].value).group(1).lower()] = [x.value for x in w[2:]]
        elif len(w) == 1:
            m = _PS_ASSIGN_WORD_RE.match(w[0].value)
            if m:
                out[m.group(1).lower()] = [m.group(2)]
    return out


def _statements(cmd, lang, pvars):
    """The word lists `cmd` executes: from its executed word on (bash), each PowerShell
    statement in it (after an assignment too: `$r = codex exec`), its words (cmd). A head that is
    a variable this text gave a literal value (`X="codex exec"; $X`, `$c='codex'; & $c`) is
    replaced by that value."""
    if lang == "cmd":
        for words in _cmd_unwrap(cmd.words):
            yield words
        return
    if lang == "ps":
        spans = [(s, hooklib.ps_statement_end(cmd, s)) for s in hooklib.ps_statement_starts(cmd)]
    else:
        k = hooklib.effective_start(cmd)
        spans = [] if k is None else [(k, len(cmd.words))]
    for s, e in spans:
        words = cmd.words[s:e]
        if not words:
            continue
        if (lang == "ps" and words[0].quoted and s > 0
                and cmd.words[s - 1].value in hooklib.PS_ASSIGN_OPS):
            continue            # an assigned string is a value (`$r = "C:\x\codex"`), never run
        if (lang == "ps" and len(words) > 1 and words[1].value in hooklib.PS_ASSIGN_OPS
                and words[0].value.startswith("$")):
            continue            # `$r = ...` runs only its right side; `codex = 1` runs codex
        m = _VAR_HEAD_RE.match(words[0].value)
        if m:
            if lang == "ps":
                vals = (pvars or {}).get(m.group(1).lower())
            else:
                v = (cmd.vars or {}).get(m.group(1))
                vals = None if v is None else ([v] if words[0].quoted else v.split())
            if vals:
                words = _mkwords(vals) + list(words[1:])
        yield words


def _pipe_upstream(cmds, i):
    """The source text of the commands piped into cmds[i] (its pipeline before it), or ""."""
    cur, j, parts = cmds[i], i, []
    while cur.sep_before == "|":
        j -= 1
        while j >= 0 and len(cmds[j].scope) > len(cur.scope):
            j -= 1              # a substitution's commands follow the command they sit in
        if j < 0:
            break
        parts.append(cmds[j].text)
        cur = cmds[j]
    return " ".join(reversed(parts))


_ECHOES = frozenset(("echo", "printf", "write-output", "write"))


def _echoed(cmds, i):
    """The text the command piped straight into cmds[i] prints when it is echo, printf or
    Write-Output (its words after the command and echo's -n/-e/-E), else "". A pipe's commands
    are otherwise unread, and a name check misses a disguise in them (`echo co^dex exec | cmd`,
    `echo powershell -enc ... | bash`)."""
    cur = cmds[i]
    if cur.sep_before != "|":
        return ""
    j = i - 1
    while j >= 0 and len(cmds[j].scope) > len(cur.scope):
        j -= 1
    if j < 0 or not cmds[j].words:
        return ""
    w = [x.value for x in cmds[j].words]
    if _bare(_basename(w[0])) not in _ECHOES:
        return ""
    k = 1
    while _bare(_basename(w[0])) == "echo" and k < len(w) and w[k] in ("-n", "-e", "-E", "-ne", "-en"):
        k += 1
    return " ".join(w[k:])


def _feeds(cmds, i, text, lang, owners):
    """[(how, text)] that reaches cmds[i]'s stdin: ("unread", the commands piped into it), with
    ("text", what an echo among them prints), and ("text", each heredoc and here-string).
    `owners` caches heredoc_owners for the text."""
    cmd = cmds[i]
    out = []
    up = _pipe_upstream(cmds, i)
    if up:
        out.append(("unread", up))
        said = _echoed(cmds, i)
        if said:
            out.append(("echo", said))
    for op, word in cmd.redirects:
        if word is None:
            continue
        if op == "<<<":
            out.append(("text", word.value))
        elif op in ("<<", "<<-") and lang == "bash":
            if not owners:
                owners.append(heredoc_owners(text, cmds))
            out.extend(("text", body) for c, w, body in owners[0] if c is cmd and w is word)
    return out


def _text_runs_codex(read, ctx, depth, sandboxes, strict):
    """A script a wrapper runs (a "script" or "encoded" _Read), judged a wrapper level deeper.
    Text past the cap (_SCRIPT_LEVELS) is denied whatever it says. Text that does not split is
    unread: denied when it names Codex, and always inside a sandbox (`strict`). An
    -EncodedCommand that does not decode is denied whatever it says (the main session,
    2026-12-17: such a value is never ordinary work, and its base64 never shows the word codex)."""
    if depth >= _SCRIPT_LEVELS:
        return True             # past the cap: a disguise (^, base64, braces) hides from a name check
    if read.kind == "encoded":
        try:
            text = _ps_decoded(read.text)
        except (ValueError, TypeError):     # binascii.Error is a ValueError
            return True
    else:
        text = read.text
    try:
        cmds = _split(text, read.lang, ctx)
    except Exception:  # noqa: BLE001 -- the lexer's RecursionError on deep nesting (`$(` x600)
        return strict or _names_codex(text)
    if read.words and "$" in text and _names_codex(" ".join(w.value for w in read.words)):
        return True             # `bash -c '"$0" exec hi' codex`: the script runs its arguments
    return _judge_unit(cmds, text, read.lang, ctx, depth + 1, sandboxes, strict)


def _runs_codex(words, ctx, depth=0, sandboxes=None, strict=False, lang=None, aliases=None,
                stdin=None, hops=0):
    """True when these words start a Codex run that is not a free subcommand, looking through
    shell wrappers up to two levels deep (cmd's start and call, PowerShell's -File and bash's
    script file add no level). A `codex sandbox` whose command is not one is added to
    `sandboxes` instead (the card denies it with CODEX_SANDBOX_MESSAGE). `lang` is
    the shell the words are in ("bash", "ps" or "cmd"; the tool's when None), `aliases` the
    aliases its text defined, `stdin` a callable giving what reaches its stdin (_feeds).
    `strict` (inside a sandbox): a wrapper left unread at the cap, or one that does not decode,
    counts as a Codex run. `hops` counts the launches and sandboxes followed to get here: past
    _LAUNCH_HOPS the words are unread, as past the wrapper cap (`call call ... codex` raised
    RecursionError, which the dispatcher lets through as a card error: the security review of
    2026-12-17)."""
    if not words:
        return False
    if hops > _LAUNCH_HOPS:
        return True             # past the bound: denied whatever the words say (fail closed)
    lang = lang or _lang(ctx.tool)
    words = _head(words, lang, aliases)
    args = _codex_args(words, lang)
    if args is not None:
        first = args[0] if args else ""
        if first == "sandbox":
            if _is_start_process(words[0].value, lang):
                return True    # its argument list is read lossily, so the command is unknown
            return _sandbox_runs_codex(args, ctx, depth, sandboxes, hops)
        if first not in _CODEX_FREE:
            return True
        return False
    read = _reads(words, lang)
    if read is None:
        return False
    if read.kind == "launch":
        return _runs_codex(read.words, ctx, depth, sandboxes, strict, read.lang, None, stdin,
                           hops + 1)
    if read.kind == "code":
        if read.lang == "py":
            return _py_runs_codex(read.text, ctx, depth, hops, strict)
        return _code_runs_codex(read.text)
    if read.kind in ("stdin", "stdin-code"):
        feeds = list(stdin()) if stdin else []
        echoed = any(how == "echo" for how, _fed in feeds)
        for how, fed in feeds:
            if read.kind == "stdin-code" and read.lang == "py":
                here = _PS_HERE_STRING_RE.match(fed.strip()) if how == "unread" else None
                if here:
                    fed = here.group(2)     # a PowerShell here-string piped in: its body
                elif how == "unread":
                    if not echoed and _code_runs_codex(fed):    # shell text, not the program
                        return True
                    continue
                if _py_runs_codex(fed, ctx, depth, hops, strict):
                    return True
            elif read.kind == "stdin-code":
                if _code_runs_codex(fed):
                    return True
            elif how == "unread":
                if _names_codex(fed):
                    return True
            elif _text_runs_codex(_Read("script", read.lang, fed, None), ctx, depth, sandboxes,
                                  strict):
                return True
        return False
    return _text_runs_codex(read, ctx, depth, sandboxes, strict)


def _judge_unit(cmds, text, lang, ctx, depth, sandboxes, strict):
    """True when a command of one shell text (`cmds`, split from `text` in `lang`) is a Codex
    run; each command's statements are read with the aliases and variables the text defines."""
    aliases = _aliases(cmds, lang)
    pvars = _ps_vars(cmds) if lang == "ps" else None
    owners = []
    for i, cmd in enumerate(cmds):
        stdin = functools.partial(_feeds, cmds, i, text, lang, owners)
        for words in _statements(cmd, lang, pvars):
            if _runs_codex(words, ctx, depth, sandboxes, strict, lang, aliases, stdin):
                return True
    return False


def card_codex_direct(ctx):
    """G#852: a direct Codex run from Claude's shell tools. codex-ask.py (run by python, so
    not matched here) is the one path; free subcommands (version, help, features, login) pass.
    Covers the launchers measured on this machine (codex.ps1 is what `Get-Command codex`
    picks) and the wrappers a habit could reach for (Codex review 2026-10-19, finding 3; the
    Claude review of 2026-12-17: flag clusters, PowerShell's positional command, switch prefixes,
    -File and -EncodedCommand, cmd /r, call and start, npm exec, script blocks, aliases, a shell
    fed by a pipe, a heredoc or a here-string, cmd's ^ and single quotes, bash brace expansion, a
    PowerShell sum of string literals, a variable holding a literal, python's and node's inline
    programs; then the security review of 2026-12-17: launch and sandbox chains bounded at
    _LAUNCH_HOPS, -EncodedCommand decoded as PowerShell 5.1 decodes it, a launcher literal in
    any case inside a process API call, PowerShell's dash variants, colon form, -CommandWithArgs
    and unknown switches). Text it cannot read is denied only when it names Codex
    (_NAMES_CODEX_RE), and so is a command the card raised on (deep nesting: hooklib's lexer
    raises RecursionError at about 600 nested `$(`), which the dispatcher would let through; an
    -EncodedCommand that does not decode is denied whatever it says.
    `codex sandbox` gets CODEX_SANDBOX_MESSAGE, and only once no command in the call is a
    Codex run: every command is judged first.

    Known gaps, at the top level and inside a sandbox alike: a script file the call does not show
    (`bash x.sh`, `powershell -File x.ps1`, a .cmd), unless the file is a Codex launcher; a
    command word built at run time from anything but a same-call literal (`$(which codex)`, a
    variable set by a substitution or by the environment, cmd's %X% or !X! -- inside a sandbox's
    own words these are denied -- `[scriptblock]::Create`, `-join`, `iex $s`); a PowerShell
    expression other than a parenthesised sum of string literals; python code (read by its
    structure, _py_runs_codex) that launches through no API _PY_API lists (ctypes, a module of
    its own), or reaches codex through a value it cannot follow while never naming Codex (a
    file, the environment, a function's argument), or that a python script file or `cat <<EOF |
    python` holds; node code that runs Codex without naming it, or through no process API
    _LAUNCH_API_RE knows, or names it in capitals outside the call's parentheses, and every
    other interpreter (perl -e, ruby -e, deno eval); a pipe into a shell whose upstream builds
    the text (`printf 'co%sdex' ''`) or reads it from a file (`cat x.sh | bash`); a name past the
    cap or in a pipe that is a path segment without a launcher extension (`.../npm/codex`); and
    wrappers not modelled: env -S, find -exec, watch, script -c, wsl, ssh, Start-Job -FilePath,
    doskey. cmd's for, if and else are read (_cmd_unwrap), but not a for variable that becomes
    the command (`for %i in (codex) do %i exec`). The review of 2026-12-17 found these passing
    and they are left listed, not read: a bash function under another name defined with the
    `function` keyword (`function cx { codex exec hi; }; cx`), `"$(which codex)" exec`,
    `& (Get-Command codex).Source exec`, a script written by the call and then run (`cat > x.sh
    <<EOF ... bash x.sh`), `cat <<EOF | bash`, `[Diagnostics.Process]::Start`, `iex $s`, cmd's
    delayed expansion (`!c!`), find -exec, wsl, perl and ruby. Start-Process of another program
    (`Start-Process cmd '/c codex exec hi'`) and cmd under $env:COMSPEC / $COMSPEC are read.
    pwsh's reading is taken from its documentation, not measured (pwsh is not installed on this
    machine)."""
    if ctx.tool not in SHELL_TOOLS:
        return None
    sandboxes = []
    lang = _lang(ctx.tool)
    try:
        cmds = ctx.commands()
        if lang == "ps":
            text = _ps_text(ctx.command)
            if text != ctx.command:
                cmds = hooklib.split_commands(text, ctx.cwd, "PowerShell")
        runs = _judge_unit(cmds, ctx.command, lang, ctx, 0, sandboxes, False)
    except Exception:  # noqa: BLE001 -- the dispatcher lets a card error through
        if _names_codex(ctx.command):
            return CODEX_DIRECT_MESSAGE     # unread, and it names Codex (a sandbox always does)
        raise
    if runs:
        return CODEX_DIRECT_MESSAGE
    if sandboxes:
        return CODEX_SANDBOX_MESSAGE
    return None


# netlify-prod-config (queue item 2026-10-30): a production deploy that cannot see the
# repo's netlify.toml went out with Netlify's defaults, and its pretty-URL post-processing
# rewrote every page's internal links into redirects; every smoke check passed.
#
# Keyed on the SOURCE of netlify-cli 27.12.0 (`netlify --version`, on a laptop 2026-11-09)
# and its bundled @netlify/config 25.4.0, read, never run against a site:
# - dist/commands/base-command.js, BaseCommand.init(): the working folder is process.cwd()
#   unless the hidden `--cwd <dir>`; <working folder>/netlify.toml is passed as the config when
#   it exists; getRepositoryRoot() is findUp('.git', type DIRECTORY) from process.cwd(). It
#   reads `flags.config`, but no command registers a `--config` option, so commander 12 rejects
#   one as an unknown option (a usage error, utils/command-error-handler.js) before any deploy.
#   No NETLIFY_* variable names the config file.
# - @netlify/config lib/path.js, getConfigPath(): the --config value, then
#   <repositoryRoot>/{base}/{packagePath}/netlify.toml, then <repositoryRoot>/netlify.toml, then
#   findUp('netlify.toml') from the working folder: that folder and EVERY folder above it.
# - dist/utils/deploy/hash-config.js, hashConfig(): the deploy uploads the RESOLVED config as its
#   netlify.toml, so a deploy that found none carries no [build.processing] settings at all.
# So `cd site && netlify deploy --prod --dir .` inside the repo DOES read the root's
# netlify.toml (getConfigPath called from <repo>/site returned <repo>/netlify.toml); the case
# that loses it is a folder with no netlify.toml in itself or above it: a build folder copied
# out of the repo, a temp folder. Not modelled: the package a JS workspace's --filter picks
# (build-info's detection), so a workspace root with no netlify.toml of its own is denied and
# the named fix (run it from the package's folder) works there; a cd target that cannot be
# resolved (a variable) is not judged.
_NETLIFY_EXES = frozenset(("netlify", "netlify.cmd", "netlify.ps1", "netlify.exe", "ntl",
                           "ntl.cmd", "ntl.ps1", "ntl.exe"))
_NETLIFY_PACKAGES = frozenset(("netlify-cli", "netlify"))
_NETLIFY_PROD_FLAGS = frozenset(("--prod", "--prod-if-unlocked"))
# `netlify deploy --help` (27.12.0) plus the base command's --auth, --cwd and --filter; --config
# is not an option there, but its value is read so an existing file it names is not denied.
_NETLIFY_VALUE_OPTS = frozenset(("--alias", "--branch", "--context", "--created-via", "--dir",
                                 "--env", "--filter", "--functions", "--message", "--secret-env",
                                 "--site", "--site-name", "--team", "--timeout", "--auth", "--cwd",
                                 "--config"))
_NETLIFY_OPTIONAL_VALUE_OPTS = frozenset(("--http-proxy", "--http-proxy-certificate-filename"))
# -b is the hidden, deprecated --branch <name> (27.12.0 deploy/index.js), so `-bpreview` is a
# value, not -p (Codex 20261109-182414-01f8d2 point 5).
_NETLIFY_SHORT_VALUE = {"b": "--branch", "d": "--dir", "f": "--functions", "m": "--message",
                        "s": "--site"}
# The program-level flags main.js registers (27.12.0); they may stand before the subcommand,
# `netlify --verbose deploy --prod` (Codex 20261109-182414-01f8d2 point 1).
_NETLIFY_ROOT_FLAGS = frozenset(("--verbose", "--telemetry-disable", "--telemetry-enable"))
# npx/bunx/pnpm dlx options that take the package as their value, after which the next word is
# the bin to run: `npx --package netlify-cli netlify deploy` (Codex point 2).
_RUNNER_PACKAGE_OPTS = frozenset(("--package", "-p"))
NETLIFY_TOML = "netlify.toml"
NETLIFY_PROD_MESSAGE = (
    "This production deploy runs in %s, and netlify-cli finds no netlify.toml there or in any "
    "folder above it%s. The site would go out without the repo's settings: Netlify's default "
    "post-processing applies, and its pretty URLs can rewrite the internal links on every page "
    "into redirects. Run it from the folder that holds netlify.toml (or one below it) and pass "
    "the build folder as --dir <path>; this CLI has no --config flag. Deploy a draft first (no "
    "--prod), compare the draft's served bytes with the repo (deploy-parity.py where the "
    "project has one), then promote it.")


def _netlify_deploy_args(words):
    """The arguments after `deploy` when `words` (the executed word first) run `netlify
    deploy`: the CLI under either bin name, npx/pnpm dlx/bunx of netlify-cli, or node of its
    bin script. None otherwise."""
    if not words:
        return None
    name = _basename(words[0].value)
    rest = [w.value for w in words[1:]]
    if name in _NETLIFY_EXES:
        args = rest
    elif name in _PKG_RUNNERS or name in _PKG_DLX:
        i = 0
        if name in _PKG_DLX:
            if not rest or rest[0].lower() not in ("dlx", "x", "exec"):
                return None
            i = 1
        package = None
        while i < len(rest) and rest[i].startswith("-"):
            opt, eq, value = rest[i].partition("=")
            if opt in _RUNNER_PACKAGE_OPTS:
                if not eq:
                    value = rest[i + 1] if i + 1 < len(rest) else ""
                    i += 1
                package = value.lower().rsplit("@", 1)[0]
            i += 1
        if i >= len(rest):
            return None
        word = rest[i].lower().rsplit("@", 1)[0]
        if word not in _NETLIFY_PACKAGES and not (package in _NETLIFY_PACKAGES
                                                  and _basename(rest[i]) in _NETLIFY_EXES):
            return None
        args = rest[i + 1:]
    elif name in _NODE_EXES:
        i = 0
        while i < len(rest) and rest[i].startswith("-"):
            i += 1
        if i >= len(rest) or "/netlify-cli/bin/" not in rest[i].replace("\\", "/").lower():
            return None
        args = rest[i + 1:]
    else:
        return None
    while args and args[0] in _NETLIFY_ROOT_FLAGS:
        args = args[1:]
    if not args or args[0].lower() != "deploy":
        return None
    return args[1:]


def netlify_deploy_options(args):
    """{"prod", "help", "trigger", and each value option's long name: its value} from
    `netlify deploy`'s arguments, read the way commander 12 reads them: a value option takes its
    =value or the next word, a short cluster (-pO) reads letters until one that takes a value,
    and `--` ends the options."""
    out = {"prod": False, "help": False, "trigger": False}
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            break
        if a.startswith("--"):
            name, eq, value = a.partition("=")
            if name in _NETLIFY_PROD_FLAGS:
                out["prod"] = True
            elif name == "--help":
                out["help"] = True
            elif name == "--trigger":
                out["trigger"] = True
            elif name in _NETLIFY_VALUE_OPTS:
                if not eq:
                    value = args[i + 1] if i + 1 < len(args) else None
                    i += 1
                out[name] = value
            elif name in _NETLIFY_OPTIONAL_VALUE_OPTS and not eq and i + 1 < len(args) \
                    and not args[i + 1].startswith("-"):
                i += 1
        elif a.startswith("-") and len(a) > 1:
            for j, ch in enumerate(a[1:], 2):
                if ch == "p":
                    out["prod"] = True
                elif ch == "h":
                    out["help"] = True
                elif ch in _NETLIFY_SHORT_VALUE:
                    if j < len(a):
                        out[_NETLIFY_SHORT_VALUE[ch]] = a[j:]
                    else:
                        out[_NETLIFY_SHORT_VALUE[ch]] = args[i + 1] if i + 1 < len(args) else None
                        i += 1
                    break
        i += 1
    return out


def _folders_up(path):
    """`path` (a git-bash /c/... spelling made native) and every folder above it, nearest
    first."""
    d = os.path.normpath(hooklib.native_path(path))
    while True:
        yield d
        parent = os.path.dirname(d)
        if parent == d:
            return
        d = parent


def netlify_config_reach(run_dir, cwd_opt=None):
    """The netlify.toml netlify-cli 27.12.0 reads for a deploy started in `run_dir` (with the
    hidden --cwd `cwd_opt`), or None: one in the working folder or any folder above it
    (getConfigPath's findUp), else the git root's (a `.git` DIRECTORY above the process folder,
    BaseCommand.init's getRepositoryRoot), which lies above the working folder unless --cwd
    moved it."""
    look = run_dir if cwd_opt is None else hooklib.join_path(run_dir, cwd_opt)
    if look is None:
        return None
    for d in _folders_up(look):
        p = os.path.join(d, NETLIFY_TOML)
        if os.path.isfile(p):
            return p
    if cwd_opt is not None:
        for d in _folders_up(run_dir):
            if os.path.isdir(os.path.join(d, ".git")):
                p = os.path.join(d, NETLIFY_TOML)
                return p if os.path.isfile(p) else None
    return None


def _netlify_prod_hit(cmd, ctx, depth=0):
    """The deny message when this simple command (or the script a shell wrapper runs, two
    levels deep) is a production `netlify deploy` whose folder reaches no netlify.toml."""
    k = hooklib.effective_start(cmd)
    if k is None:
        return None
    words = cmd.words[k:]
    args = _netlify_deploy_args(words)
    if args is None:
        inner = _inline_script(words) if depth < 2 else None
        if not inner:
            return None
        name = _basename(words[0].value)
        tool = "PowerShell" if name.startswith(("powershell", "pwsh", "iex", "invoke-expression")) \
            else ctx.tool
        try:
            subs = hooklib.split_commands(inner, cmd.dir, tool)
        except Exception:  # noqa: BLE001 -- an unparseable inner string is not a deploy we can see
            return None
        for sub in subs:
            hit = _netlify_prod_hit(sub, ctx, depth + 1)
            if hit:
                return hit
        return None
    opts = netlify_deploy_options(args)
    # --trigger starts a build on Netlify and uploads nothing: deploy.js returns through
    # triggerDeploy() before the local upload (Codex 20261109-182414-01f8d2 point 4).
    if not opts["prod"] or opts["help"] or opts["trigger"] or cmd.dir is None:
        return None
    config = opts.get("--config")
    if config is not None:
        named = hooklib.join_path(cmd.dir, config)
        if named is None or os.path.isfile(hooklib.native_path(named)):
            return None
    cwd_opt = opts.get("--cwd")
    look = cmd.dir if cwd_opt is None else hooklib.join_path(cmd.dir, cwd_opt)
    if look is None or netlify_config_reach(cmd.dir, cwd_opt):
        return None
    skipped = None
    for other in (ctx.cwd or None, hooklib.join_path(look, opts.get("--dir") or ".")):
        if other:
            skipped = netlify_config_reach(other)
            if skipped:
                break
    where = os.path.normpath(hooklib.native_path(look)).replace("\\", "/")
    return NETLIFY_PROD_MESSAGE % (
        where, " (it would skip %s)" % skipped.replace("\\", "/") if skipped else "")


def card_netlify_prod_config(ctx):
    """queue item 2026-10-30: `netlify deploy --prod` (or --prod-if-unlocked) run where
    netlify-cli finds no netlify.toml: the folder the command runs in (a cd / Set-Location /
    pushd earlier in it, else the hook's cwd; the hidden --cwd moves it) and every folder above
    it, plus the git root. --config naming an existing file is not denied (27.12.0 rejects the
    flag, so nothing deploys). Quoted text and heredoc bodies are data."""
    if ctx.tool not in SHELL_TOOLS:
        return None
    low = ctx.command.lower()
    if "netlify" not in low and "ntl" not in low:
        return None
    for cmd in ctx.commands():
        hit = _netlify_prod_hit(cmd, ctx)
        if hit:
            return hit
    return None


# --------------------------------------------------------------------------- #
# The log cards: each ships `log` and carries the hint it would give once armed.
# --------------------------------------------------------------------------- #

HINTS = {
    "c-drive-redirect": (
        "git-bash strips the backslashes from an unquoted `C:\\...` redirect target, so "
        "the output lands in a colon-named file in the current directory. Doubling the "
        "backslashes does not help: the Bash tool halves them before bash sees them. Quote "
        "the path or use forward slashes (`C:/...`); `MSYS_NO_PATHCONV=1` does not help a "
        "redirect."),
    "grep-i-multi": (
        "git-bash's grep 3.0 aborts (exit 134) on `-i` together with `-F` or with two or more "
        "patterns. Prefix `LC_ALL=C.UTF-8`."),
    "masked-background-exit": (
        "A background launch reports the exit status of its LAST command, so piping into "
        "`tail`, `head` or `grep` hides a failure behind the filter's exit code (often 0). "
        "A background launch's whole output is saved to its output file already, so the pipe "
        "buys nothing -- end the launch with the command under test and read the output file, "
        "or capture and re-exit (`rc=${PIPESTATUS[0]}; ...; exit $rc`)."),
    "commit-after-check": (
        "This `git commit` is joined to a check by `;` or `|`, so it runs whether or not the "
        "check passed. Join them with `&&`, or run the check first and read its result."),
    "heredoc-py-escape": (
        "The Bash tool halves every run of backslashes that is not followed by a double quote "
        "(`\\\\` reaches bash as `\\`) after this check has read the command, so python gets a "
        "different program from this heredoc than the one written here: %s (first at line %d "
        "of the body). This call was not run. Write the script to a file with the Write tool "
        "and run it by path (`python <path>`). Doubling the backslashes is refused too: this "
        "check judges the text as sent."),
    "heredoc-backtick": (
        "An unquoted heredoc (`<<EOF`) runs backticks in its body as commands, and an "
        "unmatched one ends in `unexpected EOF`. Quote the delimiter (`<<'EOF'`) or write the "
        "file with the Write tool."),
    "check-ignore-slash": (
        "`git check-ignore -v <dir>/` with a trailing slash can report a bogus match on a "
        "blank .gitignore line and exit 0. Drop the slash, and confirm with "
        "`git status --porcelain -uall`."),
    "gui-launch": (
        "This opens a window on the user's desktop (a GUI app, a document or a shortcut), "
        "which can take the foreground. Do the work headless, or ask the user before "
        "opening anything."),
    "sed-i-crlf": (
        "%s has CRLF line endings. In git-bash, `sed -i` would turn every one into LF, "
        "so this call was not run. Use the Edit tool, which keeps the line endings. "
        r"(`sed -b -i` keeps them only when the script matches inside a line: there each line "
        r"still ends in `\r`, so `text$` matches nothing, `.*` takes the `\r` too, and an added "
        "line gets a bare LF.) "
        r"To strip the CRs on purpose, put `\r` in the script, as in `sed -i 's/\r$//'`."),
    "msys-drive-path": (
        "`%s` reaches the native program `%s` as `%s`: `MSYS_NO_PATHCONV` / "
        "`MSYS2_ARG_CONV_EXCL` stops git-bash translating a `/c/...` path (bash expands `~` and "
        "`$HOME` to that form first), so it resolves as `C:\\c\\...` (\"can't open file\", "
        "\"cannot change to\"). Write it as `%s`, or drop the prefix."),
    "msys-drive-path-hint": (
        "`%s` reaches the native program `%s` as `%s`: `MSYS_NO_PATHCONV` / "
        "`MSYS2_ARG_CONV_EXCL` stops git-bash translating `/c/...`, so if this argument is a "
        "path the program resolves it as `C:\\c\\...`. If it is a path, write it as `%s`; if it "
        "is a pattern or a value meant literally, the prefix is right."),
    "command-length-band": (
        "This command is about %s characters, close to the Windows command-line limit "
        "(8,091 or more fail with a misleading quoting error). Write the script to a file "
        "with the Write tool and run it by path."),
    "no-verify": (
        "`--no-verify` skips the repository's commit/push hooks. Commit without it; if a hook "
        "refuses, fix what it reports or ask the user."),
    "inline-py-encoding": (
        "An inline `python -c` / `python -` prints through the cp1252 console and crashes on "
        "non-ASCII (`UnicodeEncodeError: 'charmap'`). Prefix `PYTHONIOENCODING=utf-8`."),
    "ps-tilde": (
        "PowerShell 5.1 passes a leading `~` to a native program (python, git, node, any .exe) "
        "as written, so `python ~/x.py` fails with \"can't open file\" (exit 2); only cmdlets "
        "and their aliases resolve it. Write the path as `$HOME/...` or run the command with "
        "the Bash tool."),
    "open-write-inline": (
        "`open(..., \"w\")` empties the file before the argument of its `.write(...)` is "
        "computed, so an error in that expression leaves the file at 0 bytes. Compute the data "
        "into a name first (`data = ...`, then `open(p, \"w\").write(data)`), or write to a "
        "temporary file and rename it over the target."),
    "conflict-marker-commit": (
        "Staged changes contain git conflict markers (%s). Resolve the conflict markers, "
        "re-stage the file(s) in a call of its own, and re-check the staged diff before "
        "committing. The check reads everything staged when the command starts, not only "
        "this commit's paths, so a `git add` in the same command as the commit is not seen."),
    "chromium-version-probe": (
        "Chromium-family browsers on Windows (msedge, chrome, chromium, brave) have no console "
        "`--version` flag: running it launches the browser and prints nothing, hanging the "
        "shell call until timeout. Read the file version instead without launching the browser: "
        "PowerShell `(Get-Item '<path>').VersionInfo.ProductVersion`."),
}

_MSYS_OFF_RE = re.compile(r"\b(?:MSYS_NO_PATHCONV|MSYS2_ARG_CONV_EXCL)=")


def _bash_windows(ctx):
    return ctx.windows and ctx.tool == "Bash"


# Matched against the target's VALUE (quotes removed, escapes resolved) in the command as
# bash RECEIVES it, which is the name bash opens: `C:\x\f` unquoted becomes `C:xf`, a
# relative name holding a colon, and that is the only shape that litters (G#14, measured).
# `C:/x`, `"C:\x"` and a bash-received `C:\\x` keep their separator and write the real
# target. Through the Bash tool a bash-received `C:\\x` must be WRITTEN `C:\\\\x`: the tool
# halves every backslash run not followed by `"` after this hook has read the command
# (bash_tool_halved), so `C:\\x\\f` as written reaches bash as `C:\x\f` and litters `C:xf`
# (measured on a laptop 2026-11-03: rc 0, a `C:zztf.log` in the cwd, no event from this
# card while it judged the text as written). A `$` or backtick after the colon is unknowable.
_DRIVE_RELATIVE_RE = re.compile(r"[A-Za-z]:(?![\\/$`])")


def card_c_drive_redirect(ctx):
    """Bash on Windows: a write redirection that bash opens as `X:` with no separator after
    it (an unquoted `C:\\...` target), judged on the command the Bash tool hands bash, so a
    target written with doubled backslashes fires too. MSYS_NO_PATHCONV does not change a
    redirect."""
    if not _bash_windows(ctx):
        return None
    sent = bash_tool_halved(ctx.command)
    cmds = ctx.commands() if sent == ctx.command else hooklib.split_commands(sent, ctx.cwd,
                                                                              ctx.tool)
    for cmd in cmds:
        for op, target in cmd.redirects:
            if target is not None and op not in ("<<", "<<-", "<<<", "<") \
                    and _DRIVE_RELATIVE_RE.match(target.value):
                return HINTS["c-drive-redirect"]
    return None


_UTF8_LOCALE_RE = re.compile(r"\b(?:LC_ALL|LC_CTYPE|LANG)=['\"]?[\w.@-]*utf-?8", re.I)
_GREP_NAMES = frozenset(("grep", "egrep", "fgrep", "grep.exe", "egrep.exe", "fgrep.exe"))
_GREP_ARG_SHORT = "ABCmdD"


def _pattern_lines(path):
    """Non-empty lines in a grep -f pattern file (1 when it cannot be read)."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(65536)
    except (OSError, ValueError, TypeError):
        return 1
    return sum(1 for ln in data.splitlines() if ln.strip())


def grep_case_multi(words, base):
    """(ignore_case, fixed, pattern_count) from grep's flags; -f files are counted by
    their lines, resolved against `base`."""
    icase = fixed = False
    patterns = 0
    j = 0
    while j < len(words):
        w = words[j]
        v = w.value
        if w.quoted or not v.startswith("-") or v == "-":
            j += 1
            continue
        if v == "--":
            break
        if v.startswith("--"):
            name, eq, val = v.partition("=")
            if name == "--ignore-case":
                icase = True
            elif name == "--no-ignore-case":
                icase = False
            elif name == "--fixed-strings":
                fixed = True
            elif name in ("--regexp", "--file"):
                if not eq:
                    val = words[j + 1].value if j + 1 < len(words) else ""
                    j += 1
                patterns += 1 if name == "--regexp" else _pattern_lines(
                    hooklib.native_path(hooklib.join_path(base, val)))
            j += 1
            continue
        k = 1
        while k < len(v):
            ch = v[k]
            if ch in "iy":
                icase = True
            elif ch == "F":
                fixed = True
            elif ch in "ef":
                arg = v[k + 1:]
                if not arg:
                    arg = words[j + 1].value if j + 1 < len(words) else ""
                    j += 1
                patterns += 1 if ch == "e" else _pattern_lines(
                    hooklib.native_path(hooklib.join_path(base, arg)))
                break
            elif ch in _GREP_ARG_SHORT:
                if not v[k + 1:]:
                    j += 1
                break
            k += 1
        j += 1
    return icase, fixed, patterns


def card_grep_i_multi(ctx):
    """Windows: grep with -i and (-F, or two or more patterns), no UTF-8 locale prefix."""
    if not ctx.windows or _UTF8_LOCALE_RE.search(ctx.command):
        return None
    for cmd in ctx.commands():
        name = hooklib.command_name(cmd)
        if name not in _GREP_NAMES:
            continue
        k = hooklib.effective_start(cmd)
        icase, fixed, patterns = grep_case_multi(cmd.words[k + 1:], cmd.dir or ctx.cwd)
        if icase and (fixed or name.startswith("fgrep") or patterns >= 2):
            return HINTS["grep-i-multi"]
    return None


_MASKED_BG_SINKS = frozenset((
    "tail", "tail.exe", "head", "head.exe",
    "grep", "grep.exe", "egrep", "egrep.exe", "fgrep", "fgrep.exe",
))


def card_masked_background_exit(ctx):
    """A background Bash launch whose last top-level command is a pipe into tail, head or
    grep: a background launch's whole output is saved to its output file already, so the pipe
    buys nothing and hides the command's exit status."""
    if ctx.tool != "Bash" or not ctx.background:
        return None
    if last_top_level_join(ctx.command) != "|":
        return None
    top = [c for c in ctx.commands() if not c.nested and c.depth == 0]
    if not top or top[-1].sep_before != "|":
        return None
    return HINTS["masked-background-exit"] \
        if hooklib.command_name(top[-1]) in _MASKED_BG_SINKS else None


_CHECK_RUNNERS = frozenset((
    "python", "python3", "py", "python.exe", "py.exe", "pytest", "bash", "sh", "node",
    "npm", "npx", "pnpm", "yarn", "make", "cargo", "go", "dotnet", "pwsh", "powershell",
    "ruby", "perl", "deno", "bun", "tox", "nox", "uv", "poetry", "mvn", "gradle", "ctest",
    "jest", "vitest", "mocha"))


def _is_check(cmd):
    name = hooklib.command_name(cmd)
    if not name:
        return False
    return name in _CHECK_RUNNERS or name.endswith((".py", ".sh", ".ps1", ".bat", ".cmd"))


def card_commit_after_check(ctx):
    """A top-level `git commit` after `;`, a newline or `|`, with a check runner (python,
    pytest, npm, a script ...) earlier in the same command: it commits whatever the check
    said."""
    top = [c for c in ctx.commands() if not c.nested and c.depth == 0]
    commits = set(id(g.cmd) for g in ctx.git() if g.sub == "commit")
    for idx, cmd in enumerate(top):
        if id(cmd) in commits and cmd.sep_before in (";", "\n", "|") \
                and any(_is_check(prev) for prev in top[:idx]):
            return HINTS["commit-after-check"]
    return None


def card_heredoc_backtick(ctx):
    """Bash: an UNQUOTED heredoc (<<EOF) whose body holds a backtick."""
    if ctx.tool != "Bash":
        return None
    for quoted, body in hooklib.heredoc_bodies(ctx.command):
        if not quoted and "`" in body:
            return HINTS["heredoc-backtick"]
    return None


# --------------------------------------------------------------------------- #
# heredoc-py-escape: the backslash level the Bash tool loses AFTER this hook has read the
# command (UPGRADE-QUEUE heredoc-backslash entry; a website project's 2026-11-02 filing).
#
# Measured on a laptop 2026-11-03 through the Bash tool (git-bash; the PowerShell tool
# keeps `p\\q`). The hook payload carries the command as the model wrote it: `false && true >
# C:\\zz` did not fire c-drive-redirect while `false && true > C:\zz` did. Bash then receives
# every run of n backslashes that is NOT followed by a double quote as ceil(n/2) of them, in
# any quoting (`'A\\B'` -> `A\B`, `'X\\\Y'` -> `X\\Y`, `'A\\"B'` and `'C\\\"D'` intact):
# the shape of a command line quoted for the Microsoft C runtime (backslashes doubled only
# before a `"`) and read back by the MSYS runtime (which halves `\\` inside quotes).
#
# So a python heredoc that compiles clean as written can compile to another program, and
# compiling the body the hook sees (the queued design) cannot notice: the 2026-10-20
# codex-auditor.cmd body (tests/fixtures/heredoc-py-escape/) compiles with no warning as
# written, and its HALVED body yields exactly the four invalid-escape warnings python printed
# there (\. \O \% \c) and the 0x08 it wrote. The card compiles both (to an AST; nothing runs)
# and denies only when the halving changes the program python runs (an invalid-escape
# warning alone leaves the AST the same, so it does not count).
# --------------------------------------------------------------------------- #

_BS_RUN_RE = re.compile(r'\\+(?!["\\])')


def bash_tool_halved(text):
    """`text` as bash receives it from the Bash tool on Windows: each run of n backslashes that
    is not followed by a double quote becomes ceil(n/2) of them; a run before `"` is intact."""
    return _BS_RUN_RE.sub(lambda m: "\\" * ((len(m.group(0)) + 1) // 2), text)


_PY_PROGRAM_NAME_RE = re.compile(r"(?:python(?:3(?:\.\d+)?)?|py)(?:\.exe)?\Z")
_PY_VALUE_OPTS = frozenset(("-X", "-W", "--check-hash-based-pycs"))
_PY_LAUNCHER_OPT_RE = re.compile(r"-(?:\d|V:)")


def _python_options(args):
    """Walk python's interpreter options over `args` (the words after its name) by python's own
    grammar, to where they end: (stop, j, warns). stop is "-" (the program on stdin), "--",
    "c" or "m" (-c or -m, in a flag cluster too), "operand" (a script), or None when the words
    run out; j indexes the word it stopped on; warns is True when a -W is in the region
    (`-Werror`, `-W error`, `-bW error`). A separate -X, -W or --check-hash-based-pycs takes
    the next word as its value; a -X or -W in a cluster takes the rest of it. Whatever follows
    the stop is the program's own argv (`python - -Werror`: sys.argv[1]), never an option."""
    warns = False
    j = 0
    while j < len(args):
        v = args[j].value
        if v in ("-", "--"):
            return v, j, warns
        if v in _PY_VALUE_OPTS:
            warns = warns or v == "-W"
            j += 2
            continue
        if v.startswith("--") or _PY_LAUNCHER_OPT_RE.match(v):
            j += 1
            continue
        if v.startswith("-") and len(v) > 1:
            flags = v[1:]
            for i, ch in enumerate(flags):
                if ch in "cm":
                    return ch, j, warns
                if ch in "XW":
                    warns = warns or ch == "W"
                    if i == len(flags) - 1:
                        j += 1          # its value is the next word
                    break
            j += 1
            continue
        return "operand", j, warns      # a script operand: stdin is its data
    return None, j, warns


def python_args(cmd):
    """The words after the interpreter's name when simple command `cmd` runs python, else None.
    Quoting the name changes nothing, and an expansion (`"$PY"`) never matches the name
    pattern."""
    k = hooklib.effective_start(cmd)
    name = hooklib.command_name(cmd) if k is not None else None
    if not name or not _PY_PROGRAM_NAME_RE.match(name):
        return None
    return cmd.words[k + 1:]


def python_program_on_stdin(cmd):
    """True when simple command `cmd` runs python (python_args) with its PROGRAM on stdin:
    `python -`, or no script operand at all. Never -c (the program is an argument) or -m (a
    module runs)."""
    args = python_args(cmd)
    if args is None:
        return False
    stop, j, _warns = _python_options(args)
    if stop == "--":
        return j + 1 >= len(args) or args[j + 1].value == "-"
    return stop in ("-", None)


_INPUT_REDIRECT_OPS = frozenset(("<", "<<", "<<-", "<<<", "<>", "<&"))
_FD_NAMED = "{name}"                    # `{name}<<`: an fd bash allocates above 9, never 0
_FD_UNREAD = "unread"                   # the operator is not where the redirect's word says
_FD_VAR_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")
STDIN_UNKNOWN = "stdin-unknown"         # stdin_heredoc: bash's stdin cannot be resolved


def _redirect_fd(cmd, op, word):
    """The fd number written before redirect `op` (`3<<EOF` -> 3); None when none is (an input
    redirect then means fd 0, an output one fd 1); _FD_NAMED for a `{name}` written right
    before it (bash allocates an fd above 9 and stores its number in `name`: never fd 0);
    _FD_UNREAD when the operator is not in the text where the word puts it. It exists because
    hooklib's scanner folds the digits into the operator and records `3<<` as plain `<<` (and
    `{name}` as an ordinary word): the fd is read back from the command text, from the
    redirect's word over spaces and tabs to the operator, then the digits or the `{name}` right
    before it, which must start a word (`a3<<` is the word `a3` and a `<<` on fd 0, and
    `${x}<<` an expansion and a `<<` on fd 0)."""
    src = cmd.source
    i = word.start
    while i > 0 and src[i - 1] in " \t":
        i -= 1
    if src[i - len(op):i] != op:
        return _FD_UNREAD
    i -= len(op)
    k = i
    while k > 0 and "0" <= src[k - 1] <= "9":   # ASCII only: isdigit() takes a superscript
        k -= 1                                  # that int() refuses, and a raise fails open
    named = k == i and src[i - 1:i] == "}"
    if named:
        k = src.rfind("{", 0, i)
        if k < 0 or not _FD_VAR_RE.fullmatch(src, k, i):
            return None
    if k == i or (k > 0 and src[k - 1] not in " \t\n;&|()"):
        return None
    return _FD_NAMED if named else int(src[k:i])


def stdin_heredoc(cmd):
    """What bash hands simple command `cmd` as its stdin: a heredoc Word; None when that is
    provably none of its heredocs; or STDIN_UNKNOWN. Redirects apply left to right, so the
    LAST redirect that lands on fd 0 (an input operator with no fd written, or a written `0`)
    decides: a heredoc gives that heredoc (`<<'A' <<'B'` gives B); a plain `<` file, `<<<` or
    `<>` gives None (`<<'EOF' < f.py`), as does no redirect on fd 0 at all. A heredoc on an
    explicit fd (`3<<'DATA'`) or on `{name}` (`{data}<<'DATA'`: bash allocates that fd above
    9) is never stdin. Anything else is STDIN_UNKNOWN: a copy or close landing on fd 0
    (`0<&0` keeps the heredoc, `0<&3` copies fd 3's, `<&-` closes fd 0; fds are not
    followed), or a redirect whose fd the text does not show. When unsure, it judges: on
    STDIN_UNKNOWN the card judges every heredoc of `cmd`, so an unresolved case costs an extra
    refusal, never a miss."""
    last = None
    for op, word in cmd.redirects:
        if word is None:
            continue
        fd = _redirect_fd(cmd, op, word)
        if fd == _FD_UNREAD:
            return STDIN_UNKNOWN
        if fd == 0 or (fd is None and op in _INPUT_REDIRECT_OPS):
            last = (op, word)
    if last is None or last[0] in ("<", "<<<", "<>"):
        return None
    if last[0] in ("<<", "<<-"):
        return last[1]
    return STDIN_UNKNOWN                # a copy or close lands on fd 0 (`<&`, `0>&`), or `0>`


def heredoc_owners(command, cmds):
    """[(SimpleCommand, delimiter Word, body)] for every heredoc of a Bash command, in source
    order, each with the simple command whose `<<` introduced it (`cmds`: split_commands of
    `command`). A body starts where hooklib's heredoc walk ends its introducer's line and runs
    to its terminator line by the scanner's own rule; several on one line follow each other;
    an unterminated one runs to the end of the command; a `<<-` body loses each line's leading
    tabs, as bash strips them."""
    segs = hooklib.heredoc_segments(command, "Bash")
    intro = []
    for cmd in cmds:
        for op, word in cmd.redirects:
            if op not in ("<<", "<<-") or word is None:
                continue
            for s, o, n in segs:
                if s <= word.start < s + n:
                    intro.append((word.start, o + n, cmd, word, op == "<<-"))
                    break
    intro.sort(key=lambda t: t[0])
    out = []
    after = {}                          # introducer line end -> where its next body starts
    for _at, line_end, cmd, word, dash in intro:
        j = after.get(line_end, line_end)
        t = hooklib._hd_terminator(command, j, word.value, dash)
        body = command[j:] if t is None else command[j:t]
        if dash:                        # `<<-`: bash strips each body line's leading tabs
            body = "\n".join(ln.lstrip("\t") for ln in body.split("\n"))
        out.append((cmd, word, body))
        if t is None:
            break
        k = command.find("\n", t)
        after[line_end] = len(command) if k < 0 else k + 1
    return out


def python_heredocs(command, cmds):
    """(SimpleCommand, delimiter Word, body) for every heredoc of a Bash command that a python
    command reads as its PROGRAM, in source order: the heredoc bash gives a `python -` command
    as its stdin, or every heredoc of that command when its stdin cannot be resolved
    (stdin_heredoc). One selection for every card that reads a python heredoc."""
    for cmd, word, body in heredoc_owners(command, cmds):
        if not python_program_on_stdin(cmd):
            continue                    # only a python command's redirects are walked
        stdin = stdin_heredoc(cmd)
        if stdin is STDIN_UNKNOWN or word is stdin:
            yield cmd, word, body


_HD_UNQUOTED_ESC_RE = re.compile(r"\\([\\$`\n])")


def _unquoted_heredoc(text):
    """An unquoted heredoc body as bash hands it on: `\\` `\\$` and a backslash-backtick lose
    their backslash, a backslash-newline joins two lines (bash(1), Here Documents). Expansions
    are left as written: the same text either way, so they cannot make a difference here."""
    return _HD_UNQUOTED_ESC_RE.sub(lambda m: "" if m.group(1) == "\n" else m.group(1), text)


# An invalid-escape warning in python 3.12's form (`invalid escape sequence '\.'`) and 3.13's
# (`"\." is an invalid escape sequence`), octal ones included. The replay's signal reads the
# escapes a result names with this same pattern (escapes_named), never a copy of it.
ESCAPE_WARNING_RE = re.compile(
    r"""["']\\([^"'\s]+)["'] is an invalid (?:octal )?escape sequence"""
    r"""|invalid (?:octal )?escape sequence ['"]\\([^'"\s]+)['"]""")


def escapes_named(text):
    """The escapes (the text after the backslash) that the invalid-escape warnings in `text`
    name, in order."""
    return [a or b for a, b in ESCAPE_WARNING_RE.findall(text or "")]


def _py_ast(src):
    """(tree, [warning text]) for python source `src` compiled to an AST only (nothing runs),
    or (None, []) when it does not compile."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            tree = compile(src, "<stdin>", "exec", ast.PyCF_ONLY_AST, dont_inherit=True)
        except (SyntaxError, ValueError, MemoryError, RecursionError, OverflowError):
            return None, []
    return tree, [str(w.message) for w in caught]


# Control characters a string almost never means to hold; tab, newline and CR are ordinary.
_CONTROL_CHARS = frozenset(chr(c) for c in range(32) if c not in (9, 10, 13)) | frozenset("\x7f")


def _control_chars(tree):
    found = collections.Counter()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
            v = node.value.decode("latin-1") if isinstance(node.value, bytes) else node.value
            found.update(ch for ch in v if ch in _CONTROL_CHARS)
    return found


def heredoc_py_escape_outcome(body, quoted):
    """What the halving does to a heredoc that is a python program: None when python compiles
    the same program from the halved text bash will hand it as from `body` (the body as the
    hook sees it) -- or when `body` does not compile as written, so there is nothing to
    compare. Otherwise (reasons, escapes, line): reasons in order from syntax-error,
    invalid-escape (python newly warns), control-byte (a string gains one; the author's own
    \\x00 or \\x1f separators are not counted) and changed-string (any other changed literal,
    `\\\\n` becoming a real newline); escapes, the ones python newly warns about; line, the
    first line of the body the halving changes."""
    halved = bash_tool_halved(body)
    if halved == body:
        return None
    if quoted:
        want, got = body, halved
    else:
        want, got = _unquoted_heredoc(body), _unquoted_heredoc(halved)
    if want == got:
        return None
    line = next((i + 1 for i, (a, b) in enumerate(zip(want.split("\n"), got.split("\n")))
                 if a != b), 1)
    t0, w0 = _py_ast(want)
    if t0 is None:
        return None
    t1, w1 = _py_ast(got)
    if t1 is None:
        return ("syntax-error",), (), line
    before = collections.Counter(e for w in w0 for e in escapes_named(w))
    new = []
    for w in w1:
        for e in escapes_named(w):
            if before[e] > 0:
                before[e] -= 1
            else:
                new.append(e)
    reasons = []
    if new:
        reasons.append("invalid-escape")
    if _control_chars(t1) - _control_chars(t0):
        reasons.append("control-byte")
    if "control-byte" not in reasons and ast.dump(t0) != ast.dump(t1):
        reasons.append("changed-string")
    if not reasons:
        return None
    return tuple(reasons), tuple(sorted(set(new))), line


def heredoc_py_escape_outcomes(ctx):
    """(SimpleCommand, heredoc_py_escape_outcome) for every heredoc of this Bash call that is
    a python program -- the heredoc bash gives a `python -` command as its stdin, or every
    heredoc of that command when its stdin cannot be resolved (stdin_heredoc) -- and that the
    halving changes, in source order."""
    if not _bash_windows(ctx) or "\\\\" not in ctx.command:
        return                          # no run of two: the halving changes nothing
    for cmd, word, body in python_heredocs(ctx.command, ctx.commands()):
        got = heredoc_py_escape_outcome(body, word.quoted)
        if got is not None:
            yield cmd, got


def heredoc_py_escape_detail(ctx):
    """heredoc_py_escape_outcome for the first heredoc of this Bash call that is a python
    program and that the halving changes, or None. The replay hands it to the card's signal."""
    for _cmd, got in heredoc_py_escape_outcomes(ctx):
        return got
    return None


def _warnings_may_raise(ctx, cmd):
    """True when the call may make python's warnings errors, so an invalid-escape SyntaxWarning
    becomes a SyntaxError at compile time: any -W option among python command `cmd`'s
    interpreter options (`-Werror`, `-W error`, `-bW error`; whatever its filter,
    conservatively), read by _python_options up to the program operand (`python - -Werror`
    hands -Werror to the program as sys.argv[1], so it is no option), or PYTHONWARNINGS
    anywhere in the command text, in any case, as a Windows environment ignores it
    (`PYTHONWARNINGS=error python -`, an earlier `export`). A PYTHONWARNINGS the shell already
    holds is not in the text and cannot be seen; the hook's own environment is not the
    shell's, so it is not read."""
    if "PYTHONWARNINGS" in ctx.command.upper():
        return True
    k = hooklib.effective_start(cmd) or 0
    return _python_options(cmd.words[k + 1:])[2]


_ESCAPE_LOSS_CLAUSES = (
    ("syntax-error", "python cannot compile it (a SyntaxError)"),
    ("invalid-escape", "python warns about invalid escapes the text as written does not have "
                       "(`\\\\.` reaches it as `\\.`)"),
    ("control-byte", "a string gains a control byte (`\\\\b` reaches python as `\\b`, the "
                     "backspace 0x08)"),
    ("changed-string", "a string literal changes (`\\\\n` reaches python as `\\n`, a real "
                       "newline)"),
)


def card_heredoc_py_escape(ctx):
    """Bash on Windows: a heredoc that is a python program (`python - <<`, `python <<`; never
    -c) and that compiles to a different program once the Bash tool halves its backslashes:
    a SyntaxError, a control byte or another changed literal. It does NOT fire when the only
    reason is invalid-escape: then the halved text compiles to the same AST (a non-raw '\\\\s'
    reaches python as '\\s', the same string) and python only prints a SyntaxWarning, so the
    call does what was written and a deny would block it for nothing -- unless the command
    may make warnings errors (_warnings_may_raise), when the warning is a SyntaxError. Every
    python heredoc of the call is judged: one that only warns exempts only itself. The detail
    still reports those (the replay reads it)."""
    for cmd, (reasons, _escapes, line) in heredoc_py_escape_outcomes(ctx):
        if tuple(reasons) == ("invalid-escape",) and not _warnings_may_raise(ctx, cmd):
            continue                    # the same program: python only warns
        what = "; ".join(text for code, text in _ESCAPE_LOSS_CLAUSES if code in reasons)
        return Hit(HINTS["heredoc-py-escape"] % (what, line), reason=",".join(reasons))
    return None


def card_check_ignore_slash(ctx):
    """`git check-ignore` with a path argument that ends in `/`."""
    for call in ctx.git():
        if call.sub == "check-ignore":
            for word in call.sub_args():
                if not word.value.startswith("-") and len(word.value) > 1 \
                        and word.value.endswith("/"):
                    return HINTS["check-ignore-slash"]
    return None


_GUI_APPS = frozenset(("explorer", "explorer.exe", "notepad", "notepad.exe", "mspaint",
                       "mspaint.exe", "msedge", "msedge.exe", "chrome", "chrome.exe",
                       "firefox", "firefox.exe", "iexplore", "iexplore.exe", "wordpad",
                       "wordpad.exe", "write", "write.exe", "xdg-open"))
_GUI_DOC_EXT = (".lnk", ".url", ".pdf", ".htm", ".html", ".png", ".jpg", ".jpeg", ".gif",
                ".bmp", ".svg", ".txt", ".md", ".docx", ".doc", ".xlsx", ".xls", ".pptx",
                ".csv", ".mp4", ".mp3", ".wav", ".log")
_START_VALUE_OPTS = frozenset(("-argumentlist", "-args", "-workingdirectory", "-verb",
                               "-windowstyle", "-redirectstandardoutput", "-redirectstandarderror",
                               "-redirectstandardinput", "-credential", "-environment"))
_START_FILE_OPTS = frozenset(("-filepath", "-file", "-path", "-fi"))


def _user_facing(value):
    v = value.strip().strip("\"'").lower()
    base = re.split(r"[\\/]", v)[-1]
    return base in _GUI_APPS or base.endswith(_GUI_DOC_EXT) \
        or v.startswith(("http://", "https://", "shell:", "ms-settings:"))


def _start_target(args):
    j = 0
    while j < len(args):
        v = args[j].value
        if not args[j].quoted and v.startswith("-"):
            low = v.lower()
            if low in _START_FILE_OPTS:
                return args[j + 1].value if j + 1 < len(args) else None
            j += 2 if low in _START_VALUE_OPTS else 1
            continue
        return v
    return None


def card_gui_launch(ctx):
    """A command that opens a window on the user's desktop: Invoke-Item, Start-Process /
    start of a GUI app, a document, a shortcut or a URL, `cmd /c start`, or explorer."""
    for cmd in ctx.commands():
        k = hooklib.effective_start(cmd)
        if k is None:
            continue
        name = hooklib.command_name(cmd)
        args = cmd.words[k + 1:]
        if name in ("invoke-item", "ii") or name in _GUI_APPS:
            return HINTS["gui-launch"]
        if name == "start" and ctx.tool == "Bash":
            return HINTS["gui-launch"]
        if name in ("start-process", "saps", "start"):
            target = _start_target(args)
            if target and _user_facing(target):
                return HINTS["gui-launch"]
        if name in ("cmd", "cmd.exe"):
            vals = [a.value.lower() for a in args]
            if "start" in vals and any(v in ("/c", "//c", "/k", "//k") for v in vals):
                return HINTS["gui-launch"]
    return None


# UPGRADE-NEXT 2026-11-03: Chromium-family browsers on Windows have no console `--version`:
# running `"<path>/msedge.exe" --version` starts the browser, prints nothing, and hangs the
# shell call until timeout. Headless modes (`--headless=new --print-to-pdf=...`) still work,
# so this narrower card targets only version flags on Chromium-family executables. Firefox is
# excluded because its console behaviour on Windows is unmeasured.
_CHROMIUM_VERSION_EXES = frozenset((
    "msedge", "msedge.exe",
    "chrome", "chrome.exe",
    "chromium", "chromium.exe",
    "brave", "brave.exe",
))
_CHROMIUM_VERSION_FLAGS = frozenset(("--version", "-v", "--product-version"))


def card_chromium_version_probe(ctx):
    """Windows, Bash or PowerShell: a Chromium-family executable invoked with `--version`,
    `-v`, or `--product-version` launches the browser and hangs instead of printing a version."""
    if not ctx.windows or ctx.tool not in SHELL_TOOLS:
        return None
    for cmd in ctx.commands():
        if ctx.tool == "PowerShell":
            spans = [(s, hooklib.ps_statement_end(cmd, s))
                     for s in hooklib.ps_statement_starts(cmd)]
        else:
            k = hooklib.effective_start(cmd)
            spans = [] if k is None else [(k, len(cmd.words))]
        for s, end in spans:
            if _basename(cmd.words[s].value) not in _CHROMIUM_VERSION_EXES:
                continue
            for w in cmd.words[s + 1:end]:
                if w.value == "--":
                    break
                if w.value in _CHROMIUM_VERSION_FLAGS:
                    return HINTS["chromium-version-probe"]
    return None


# --------------------------------------------------------------------------- #
# open-write-inline: `open(p, "wb").write(nl.join(lines).encode("utf-8"))`. open() in a "w"
# mode truncates the file to 0 bytes as it runs, BEFORE python evaluates the argument of
# .write(), so an error in that argument leaves the file empty (a 426 KB and a 248 KB docket
# at 0 bytes, both saved only by git). The card reads the inline python itself (an AST,
# nothing runs): each -c program, each heredoc a python command reads as its program, and a
# PowerShell here-string piped into `python -`. A git message or a cat heredoc holding the
# same text is no python program, so it is never read. Retired from CARDS 2026-12-18
# (RETIRED_CARDS): open-write-crash-hint.py reads open_write_matches() after a traceback.
# --------------------------------------------------------------------------- #

_PS_HERE_STRING_RE = re.compile(r"@(['\"])[ \t]*\r?\n(.*?)\r?\n\1@\Z", re.S)


def _c_program(cmd, powershell=False):
    """The program text of simple command `cmd` when it runs python with -c (`-c CODE`,
    `-Sc CODE`, `-cCODE`), else None."""
    args = python_args(cmd)
    if args is None:
        return None
    stop, j, _warns = _python_options(args)
    if stop != "c":
        return None
    v = args[j].value
    rest = v[v.index("c", 1) + 1:]      # _python_options stopped on the cluster's first c
    if rest:
        return rest
    if j + 1 == len(args):
        return None
    word = args[j + 1]
    if powershell and re.fullmatch(r"'(?:[^']|'')*'", word.raw):
        return word.raw[1:-1].replace("''", "'")
    return word.value


def inline_python_programs(ctx):
    """The text of every inline python program in this shell call: each -c program (Bash or
    PowerShell); on Bash each heredoc a python command reads as its program (python_heredocs),
    an unquoted one as bash hands it on; on PowerShell a here-string (`@'...'@`) that is the
    whole command piped into a python command reading its program from stdin."""
    cmds = ctx.commands()
    for i, cmd in enumerate(cmds):
        if ctx.tool != "PowerShell":
            prog = _c_program(cmd)
            if prog is not None:
                yield prog
            continue

        for start in hooklib.ps_statement_starts(cmd):
            view = hooklib.SimpleCommand(cmd.source)
            view.words = cmd.words[start:hooklib.ps_statement_end(cmd, start)]
            prog = _c_program(view, powershell=True)
            if prog is not None:
                yield prog
        if i and cmd.sep_before == "|" \
                and len(cmds[i - 1].words) == 1 and python_program_on_stdin(cmd):
            m = _PS_HERE_STRING_RE.match(cmds[i - 1].words[0].value)
            if m:
                yield m.group(2)
    if ctx.tool == "Bash":
        for _cmd, word, body in python_heredocs(ctx.command, cmds):
            yield body if word.quoted else _unquoted_heredoc(body)


def _opens_for_write(node):
    """True for a call of open() or io.open() whose mode (its second argument, or mode=) is a
    string literal holding `w`: the call that empties the file as it runs. A mode python only
    knows at run time is not judged."""
    if not isinstance(node, ast.Call):
        return False
    f = node.func
    if not (isinstance(f, ast.Name) and f.id == "open"
            or isinstance(f, ast.Attribute) and f.attr == "open"
            and isinstance(f.value, ast.Name) and f.value.id == "io"):
        return False
    mode = node.args[1] if len(node.args) > 1 else next(
        (kw.value for kw in node.keywords if kw.arg == "mode"), None)
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and "w" in mode.value


def _computed_write(node):
    """The object `node` calls .write() on when `node` is such a call and its argument is
    computed in that statement (a call, a join, an f-string, an operator, an attribute, a
    subscript: anything but a bare name or a literal), else None."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
            and node.func.attr == "write" and node.args \
            and not isinstance(node.args[0], (ast.Name, ast.Constant)):
        return node.func.value
    return None


def _open_write_calls(src):
    """Yield the form and open() call for each match in this program.
    "chained": `open(p, "w").write(<computed>)`, the open and the write in one expression.
    "with": `with open(p, "w") as f:` whose body has `f.write(<computed>)` as one of its own
    statements (one inside a loop or a branch of that body is not judged). A bare name or a
    literal argument is computed before the open (`open(p, "w").write(data)` is silent), and
    a program that does not compile is not judged."""
    tree, _warns = _py_ast(src)
    if tree is None:
        return
    for node in ast.walk(tree):
        target = _computed_write(node)
        if target is not None and _opens_for_write(target):
            yield "chained", target
    for node in ast.walk(tree):
        if not isinstance(node, (ast.With, ast.AsyncWith)):
            continue
        names = {item.optional_vars.id: item.context_expr for item in node.items
                 if isinstance(item.optional_vars, ast.Name) and _opens_for_write(item.context_expr)}
        for stmt in node.body:
            target = _computed_write(stmt.value) if isinstance(stmt, ast.Expr) else None
            if isinstance(target, ast.Name) and target.id in names:
                yield "with", names[target.id]


def open_write_matches(ctx):
    """Yield (form, file expression) for each open-write-inline match in the command."""
    if "open" not in ctx.command or "write" not in ctx.command:
        return
    for prog in inline_python_programs(ctx):
        for form, call in _open_write_calls(prog):
            arg = call.args[0] if call.args else next(
                (kw.value for kw in call.keywords if kw.arg == "file"), None)
            yield form, ast.get_source_segment(prog, arg) if arg is not None else None


def card_open_write_inline(ctx):
    """Bash or PowerShell: inline python (inline_python_programs) that opens a file in a "w"
    mode and computes what it writes in the same statement. Keep the form for replay."""
    for form, _expr in open_write_matches(ctx):
        return Hit(HINTS["open-write-inline"], reason=form)
    return None


def sed_in_place(words, *, bash_argv=False):
    """Return in-place, binary, path Words and inline script values.

    owner-grants keeps its existing unquoted-option scan. For Bash CRLF checks,
    sed sees options after quote removal, including -e'...' and --expression='...'.
    """
    in_place = binary = explicit_script = False
    paths = []
    scripts = []
    args = iter(words)
    for w in args:
        v = w.value
        if bash_argv and v == "--":
            paths.extend(args)
            break
        if (w.quoted and not bash_argv) or not v.startswith("-") or v == "-":
            paths.append(w)
            continue
        if v.startswith("--"):
            name, equals, value = v.partition("=")
            if name == "--in-place":
                in_place = True
            elif name == "--binary":
                binary = True
            elif name in ("--expression", "--file"):
                explicit_script = True
                if not equals:
                    arg = next(args, None)
                    value = arg.value if arg else ""
                if name == "--expression":
                    scripts.append(value)
            elif bash_argv and name == "--line-length" and not equals:
                next(args, None)
        else:
            for k, ch in enumerate(v[1:], 1):
                if ch == "i":
                    in_place = True
                    break           # the rest of the cluster is the backup suffix
                if ch == "b":
                    binary = True
                elif ch in "efl":
                    value = v[k + 1:]
                    if not value:
                        arg = next(args, None)
                        value = arg.value if arg else ""
                    if ch in "ef":
                        explicit_script = True
                    if ch == "e":
                        scripts.append(value)
                    break
    if not explicit_script and paths:
        scripts.append(paths.pop(0).value)
    return in_place, binary, paths, scripts


def _has_crlf(path):
    try:
        with open(path, "rb") as fh:
            return b"\r\n" in fh.read(1 << 20)
    except (OSError, ValueError, TypeError):
        return False


def card_sed_i_crlf(ctx):
    """Bash on Windows: an in-place sed without -b/--binary on a file holding CRLF."""
    if not _bash_windows(ctx):
        return None
    for cmd in ctx.commands():
        if hooklib.command_name(cmd) not in ("sed", "sed.exe"):
            continue
        k = hooklib.effective_start(cmd)
        in_place, binary, paths, scripts = sed_in_place(cmd.words[k + 1:], bash_argv=True)
        if not in_place or binary:
            continue
        cr = r"\r|\\(?:r|[xX]0[dD]|o015|d013|[cC][mM])"
        if any(re.search(cr, script) for script in scripts):
            continue
        for w in paths:
            p = hooklib.native_path(hooklib.join_path(cmd.dir, w.value))
            if p and _has_crlf(p):
                return HINTS["sed-i-crlf"] % w.value
    return None


# git-bash, measured on a desktop 2026-11-01 (bash 5.2.37; the MSYS runtime in
# C:/Program Files/Git/usr/bin): with MSYS_NO_PATHCONV set (any value, even empty or 0) or
# MSYS2_ARG_CONV_EXCL covering the argument (`*`, or a `;` list of argument prefixes), the MSYS
# runtime starts a NATIVE program with a `/c/...` argument as written, and the program resolves
# it as `C:\c\...`: `python /c/x/y.py` -> "can't open file 'C:\\c\\x\\y.py'" (exit 2), `git -C
# /c/x` -> "cannot change to '/c/x'", `npm --prefix /c/Windows prefix` -> C:\c\Windows (exit 0).
# Bash builds that form itself from an unquoted `~`, `~/x` and `NAME=~/x`, and from an unquoted
# or double-quoted `$HOME` / `${HOME}` (after an `=` too), `$PWD`, and a variable the command set
# to one (`R="/c/r"; ... git -C "$R"`: 16 of the replay's 40 fires came that way); `"~/x"`,
# `'$HOME/x'` and `--opt=~/x` reach the program literally (another failure, not this card's).
# A program built on the MSYS runtime (ls, cat, diff, grep, sed, find) resolves `/c/` itself: it
# is one whose own directory
# holds msys-2.0.dll (Windows loads a program's DLLs from its directory first; 240 of git-bash's
# 245 usr/bin .exe files reference it -- the other five are helpers -- and none of its 51
# mingw64/bin ones do). The variable reaches only the command it prefixes (or an `env` wrapper),
# or every later command after an `export`: `MSYS_NO_PATHCONV=1 true && python /c/x` and
# `MSYS_NO_PATHCONV=1; python /c/x` both still convert. A builtin, a script, an unknown program
# and a `/X/` whose drive does not exist (an argument the prefix keeps literal on purpose) stay
# silent.
#
# The fix-forward after Codex 20261101-121821-bd87e3 (each bash rule measured on a desktop
# 2026-11-01, git-bash 5.2.37, python printing its argv):
# - P1: the prefix is HOW an argument that only looks like a path is kept literal (`MSYS_NO_
#   PATHCONV=1 git grep -F /c/ HEAD` finds `/c/`; without the prefix the pattern becomes `C:/`),
#   so a deny needs an argument whose role is a FILESYSTEM operand: an interpreter's script, git's
#   -C / --git-dir / --work-tree, a commit / tag / merge message file (-F, --file), git config's
#   --file, npm's --prefix -- or one bash built from ~, $HOME or $PWD, which is a path whatever its
#   role. Any other /c/ argument is msys-drive-path-hint's (log).
# - P2: the program's environment is tracked by NAME: `unset` and `export -n` remove a variable,
#   `NAME=1; export NAME` and `export NAME; NAME=1` both export it, a later assignment replaces an
#   exported value, a command's own NAME=value (or `env NAME=value`, `env -u NAME`, `env -i`)
#   replaces it for that command.
# - P3: an export persists only into later commands of its own shell and the shells they start:
#   never out of a pipeline member, a background job, a ( ) subshell or a $( ), and sibling
#   subshells share nothing (hooklib's cmd.scope). A change inside a { } group or a compound
#   command (if, while, until, for, case, select) leaves the name UNKNOWN -- such a body may be
#   a pipeline member, or not run -- and an unknown name never makes a deny (fail quiet).
#   `source`, `.`, `eval` and `set -a` make every name unknown.
# - P4: ~ and $HOME expand from the HOME the shell has: the hook's (spelled /c/...) until the
#   command assigns one. A prefix `HOME=x cmd` reaches cmd's environment, not its own ~.
_MSYS_VARS = ("MSYS_NO_PATHCONV", "MSYS2_ARG_CONV_EXCL")
_MSYS_DLL = "msys-2.0.dll"
_POSIX_DRIVE_ARG_RE = re.compile(r"(?:^|=)/([A-Za-z])/")
_DRIVE_AT_RE = re.compile(r"/([A-Za-z])/")
_NAME_TILDE_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=~(?=/|$)")
_LEAD_VAR_RE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")
_NATIVE_EXT = (".exe", ".com", ".cmd", ".bat")
# How bash built an argument's drive path: from these it is a path in any role.
_PATH_ORIGINS = ("tilde", "HOME", "PWD")


def _untranslated(name, raw):
    """The argument prefixes one MSYS variable assignment leaves untranslated ("" is every
    argument), or [] when its value cannot be read before bash runs (raw None: set, value
    unknown)."""
    if name == "MSYS_NO_PATHCONV":
        return [""]                 # set at all, it stops the translation
    if raw is None:
        return []
    v = raw
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        v = v[1:-1]
    if "$" in v or "`" in v:
        return []
    parts = [p for p in v.split(";") if p]
    return [""] if "*" in parts else parts


def _command_dirs():
    """The directories bash searches for a command name, in its order (see _command_dirs_for)."""
    return _command_dirs_for(os.environ.get("PATH", ""))


@functools.lru_cache(maxsize=8)
def _command_dirs_for(path):
    """A git-bash PATH (one holding msys-2.0.dll) as it is. A Windows PATH, which a hook may
    have, gets git-bash's mingw64/bin and usr/bin first, as bash puts them: found from a
    git.exe on it (Git/cmd or Git/mingw64/bin), else none (System32's find.exe and sort.exe are
    not the ones bash runs)."""
    dirs = tuple(os.path.normpath(d) for d in path.split(os.pathsep) if d.strip())
    if any(os.path.isfile(os.path.join(d, _MSYS_DLL)) for d in dirs):
        return dirs
    for d in dirs:
        if os.path.isfile(os.path.join(d, "git.exe")):
            for root in (os.path.dirname(d), os.path.dirname(os.path.dirname(d))):
                usr = os.path.join(root, "usr", "bin")
                if os.path.isfile(os.path.join(usr, _MSYS_DLL)):
                    return (os.path.join(root, "mingw64", "bin"), usr) + dirs
    return dirs


@functools.lru_cache(maxsize=256)
def _lookup(name, dirs):
    for d in dirs:
        for cand in (name, name + ".exe"):      # the name as written, then .exe, as MSYS does
            p = os.path.join(d, cand)
            if os.path.isfile(p):
                return p
    return None


def _resolve_program(value, base):
    """The file bash runs for a command word, or None: a name is looked up in _command_dirs();
    a path (a drive path or one relative to `base`) is taken as written, then with .exe."""
    if not value or "$" in value or "`" in value:
        return None
    if "/" not in value and "\\" not in value:
        return _lookup(value, _command_dirs())
    p = hooklib.native_path(hooklib.join_path(base, value))
    if not p:
        return None
    for cand in (p, p + ".exe"):
        if os.path.isfile(cand):
            return cand
    return None


def _program_kind(value, base):
    """"msys" when the command word runs a program built on the MSYS runtime (msys-2.0.dll
    beside it), "native" for any other .exe/.com/.cmd/.bat or an npm-style shim (a script
    beside its .cmd twin, which execs node), "builtin" for a bash builtin, else None."""
    if value in hooklib.BASH_BUILTINS:
        return "builtin"
    path = _resolve_program(value, base)
    if path is None:
        return None
    if os.path.isfile(os.path.join(os.path.dirname(path), _MSYS_DLL)):
        return "msys"
    if path.lower().endswith(_NATIVE_EXT) or os.path.isfile(path + ".cmd"):
        return "native"
    return None


def _posix_drive(p):
    """A `C:\\x` / `C:/x` path as git-bash spells it (`/c/x`); any other path unchanged."""
    p = p.replace("\\", "/")
    return "/" + p[0].lower() + p[2:] if re.match(r"[A-Za-z]:(?:/|$)", p) else p


class _Mark(object):
    """A named sentinel for the shell-state model below."""
    __slots__ = ("name",)

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


# A shell state is {NAME: (value, exported)}: value a str, None (set, its value unknown), _UNSET
# or _UNKNOWN (set or not, the card cannot tell); exported True, False or None (unknown). The key
# "*" marks every name unknown. _KEEP in a change keeps what the name had.
_UNSET = _Mark("UNSET")
_UNKNOWN = _Mark("UNKNOWN")
_KEEP = _Mark("KEEP")
_OPENERS = frozenset(("if", "while", "until", "for", "case", "select"))
_CLOSERS = frozenset(("fi", "done", "esac"))
_CONTINUERS = frozenset(("then", "do", "else", "elif", "!", "time"))


def _entry(st, name):
    """A name's (value, exported) in a shell state."""
    if st.get("*"):
        return (_UNKNOWN, None)
    return st.get(name, (_UNSET, False))


def _bash_var(name, cmd, st):
    """A variable's value as bash has it, when the card can know it (None otherwise): $PWD is
    the command's directory, which bash spells /c/... (unknown once the command assigns PWD);
    any other name, HOME included, is what the shell state holds -- HOME is the hook's own,
    spelled /c/..., until the command assigns one (Codex 20261101-121821-bd87e3 P4)."""
    if name == "PWD":
        return _posix_drive(cmd.dir) if cmd.dir and "PWD" not in st and not st.get("*") \
            else None
    value = _entry(st, name)[0]
    return value if isinstance(value, str) else None


def _received(word, cmd, st):
    """(the argument bash hands the program, how bash built it): "tilde" for a leading `~` where
    bash expands it (`~`, `~/x`, `NAME=~/x`, unquoted), the variable's NAME for a leading
    variable (unquoted or in double quotes) whose value the card knows, else "literal". None
    when bash builds it from a `~` or variable the card cannot know."""
    v, raw = word.value, word.raw
    if raw == "~" or raw.startswith("~/"):
        home = _bash_var("HOME", cmd, st)
        return None if home is None else (home + v[1:], "tilde")
    if _NAME_TILDE_RE.match(raw):
        home = _bash_var("HOME", cmd, st)
        i = raw.index("=") + 1
        return None if home is None else (v[:i] + home + v[i + 1:], "tilde")
    first = hooklib.word_shape(word)[1]
    m = _LEAD_VAR_RE.match(raw, first) if first is not None else None
    pre = raw[:first].replace('"', "").replace("'", "") if m else None
    if m and (pre == "" or pre.endswith("=")):
        name = m.group(1) or m.group(2)
        val = _bash_var(name, cmd, st)
        return None if val is None else (v.replace(m.group(0), val, 1), name)
    return v, "literal"


# --- the roles that make an argument a FILESYSTEM operand (P1) ------------------------------
_PY_NAME_RE = re.compile(r"(?:python[0-9.]*|pythonw|py)$")
# python's one-letter flags (and the py launcher's -3, -3.11-64, -V:3.11); -c and -m end the
# options with no script, -W and -X take a value; anything else is unknown (no operand).
_PY_FLAGS = frozenset("bBdEhiIOPqsSuvVxR0123456789.-:")
_PY_LONG_FLAGS = frozenset(("--help", "--version", "--help-env", "--help-xoptions", "--help-all"))
_NODE_CODE_OPTS = frozenset(("-e", "--eval", "-p", "--print"))
_NODE_VALUE_OPTS = frozenset((
    "-r", "--require", "--import", "--loader", "--experimental-loader", "-C", "--conditions",
    "--input-type", "--title", "--disable-warning", "--watch-path", "--test-reporter",
    "--test-reporter-destination", "--test-name-pattern", "--redirect-warnings",
    "--env-file", "--env-file-if-exists"))
_NODE_FILE_OPTS = frozenset(("--env-file", "--env-file-if-exists"))
_NODE_FLAGS = frozenset((
    "-i", "--interactive", "-c", "--check", "--test", "--watch", "--inspect", "--inspect-brk",
    "--inspect-wait", "--enable-source-maps", "--expose-gc", "--preserve-symlinks",
    "--preserve-symlinks-main", "--trace-warnings", "--trace-deprecation", "--trace-uncaught",
    "--throw-deprecation", "--pending-deprecation", "--abort-on-uncaught-exception"))
_GIT_MESSAGE_FILE_SUBS = frozenset(("commit", "tag", "merge"))


def _python_operands(args):
    """{index: offset} of python's script operand: the first non-option argument (none after
    -c, -m or `-`, or after an option the card does not know)."""
    i = 0
    while i < len(args):
        v = args[i].value
        if v == "--":
            return {i + 1: 0} if i + 1 < len(args) else {}
        if v.startswith("--"):
            if v == "--check-hash-based-pycs":
                i += 2
                continue
            return {}               # --help/--version run no script; anything else is unknown
        if v.startswith("-") and len(v) > 1:
            for j, ch in enumerate(v[1:], 1):
                if ch in "cm":
                    return {}
                if ch in "WX":
                    i += 1 if j == len(v) - 1 else 0     # its value is the next word
                    break
                if ch not in _PY_FLAGS:
                    return {}
            i += 1
            continue
        return {} if v == "-" else {i: 0}
    return {}


def _node_operands(args):
    """{index: offset} of node's script operand and --env-file's value."""
    out = {}
    i = 0
    while i < len(args):
        v = args[i].value
        opt, eq, _val = v.partition("=")
        if v == "--":
            if i + 1 < len(args):
                out[i + 1] = 0
            return out
        if opt in _NODE_CODE_OPTS:
            return out
        if eq and opt.startswith("--"):
            if opt in _NODE_FILE_OPTS:
                out[i] = len(opt) + 1
            i += 1
            continue
        if v in _NODE_VALUE_OPTS:
            if v in _NODE_FILE_OPTS and i + 1 < len(args):
                out[i + 1] = 0
            i += 2
            continue
        if v in _NODE_FLAGS or v.startswith("--no-") or (
                v.startswith("--experimental-") and v not in _NODE_VALUE_OPTS):
            i += 1
            continue
        if v.startswith("-") and v != "-":
            return out              # an option the card does not know: no script operand
        if v != "-":
            out[i] = 0
        return out
    return out


def _git_operands(args):
    """{index: offset} of git's path operands: -C, --git-dir and --work-tree before the
    subcommand; -F / --file of commit, tag and merge (a message file); --file / -f of config."""
    out = {}
    i = 0
    while i < len(args):
        v = args[i].value
        if v in ("-C", "--git-dir", "--work-tree"):
            if i + 1 < len(args):
                out[i + 1] = 0
            i += 2
            continue
        if v.startswith("--git-dir=") or v.startswith("--work-tree="):
            out[i] = v.index("=") + 1
            i += 1
            continue
        if v in hooklib.GIT_GLOBAL_ARG_OPTS:
            i += 2
            continue
        if v.startswith("-"):
            i += 1
            continue
        sub = v.lower()
        short = "-F" if sub in _GIT_MESSAGE_FILE_SUBS else "-f" if sub == "config" else None
        if short is None:
            return out
        j = i + 1
        while j < len(args):
            w = args[j].value
            if w == "--":
                break
            if w in (short, "--file"):
                if j + 1 < len(args):
                    out[j + 1] = 0
                j += 2
                continue
            if w.startswith("--file="):
                out[j] = len("--file=")
            elif short == "-F" and w.startswith("-F") and len(w) > 2:
                out[j] = 2
            j += 1
        return out
    return out


def _npm_operands(args):
    """{index: offset} of npm's --prefix value (before a `--`)."""
    out = {}
    for i, w in enumerate(args):
        v = w.value
        if v == "--":
            break
        if v == "--prefix" and i + 1 < len(args):
            out[i + 1] = 0
        elif v.startswith("--prefix="):
            out[i] = len("--prefix=")
    return out


def _path_operands(prog, args):
    """{index in args: offset of the path in that argument} for the arguments whose role is a
    filesystem operand of this program; {} for a program whose roles the card does not know."""
    name = _basename(prog)
    for ext in _NATIVE_EXT:
        if name.endswith(ext):
            name = name[:-len(ext)]
            break
    if name == "git":
        return _git_operands(args)
    if name in ("npm", "npx"):
        return _npm_operands(args)
    if name == "node":
        return _node_operands(args)
    if _PY_NAME_RE.match(name):
        return _python_operands(args)
    return {}


# --- the shell state, by name and by shell instance (P2, P3, P4) ----------------------------
def _set(st, name, value, exported, certain):
    """One change to a name. A change the card cannot be sure lands in this shell (inside a { }
    group or a compound command) leaves the name unknown."""
    if not certain:
        st[name] = (_UNKNOWN, None)
        return
    old_value, old_exported = _entry(st, name)
    st[name] = (old_value if value is _KEEP else value,
                old_exported if exported is _KEEP else exported)


def _known(value):
    if value is None:
        raise LookupError
    return value


def _assign_value(raw, value, cmd, st):
    """The value `NAME=<raw>` gives (as bash has it), or None when the card cannot know it."""
    if raw.startswith("("):
        return None                 # an array
    if raw.startswith("~/") or raw == "~":          # bash expands a leading ~ here too
        home = _bash_var("HOME", cmd, st)
        return None if home is None else home + value[1:]
    if "$" not in raw and "`" not in raw:
        return value
    if "`" in raw or "$(" in raw or "'" in raw:
        return None
    try:
        out = _LEAD_VAR_RE.sub(lambda m: _known(_bash_var(m.group(1) or m.group(2), cmd, st)),
                               value)
    except LookupError:
        return None
    return None if "$" in out else out


def _assign(st, word, cmd, exported, certain):
    raw_name, _eq, raw_value = word.raw.partition("=")
    name = raw_name.rstrip("+").split("[")[0]
    if "[" in raw_name:
        _set(st, name, None, exported, certain)       # an array element
        return
    value = _assign_value(raw_value, word.value.partition("=")[2], cmd, st)
    if raw_name.endswith("+"):
        old = _entry(st, name)[0]
        value = value if old is _UNSET else (
            old + value if isinstance(old, str) and isinstance(value, str) else None)
    _set(st, name, value, exported, certain)


def _declare(st, builtin, args, cmd, certain):
    """export / declare / typeset / local / readonly."""
    exported = True if builtin == "export" else _KEEP
    for w in args:
        v = w.value
        if len(v) > 1 and v[0] in "-+" and not w.quoted and v != "--":
            flags = set(v[1:])
            if flags & set("fFp"):
                return              # functions, or a listing: no variable changes
            if builtin == "export":
                exported = False if "n" in flags else exported
            else:
                if "x" in flags:
                    exported = v[0] == "-"
                if flags - set("xrg"):
                    certain = False             # an attribute the card does not follow
            continue
        if v == "--":
            continue
        name = v.partition("=")[0].rstrip("+").split("[")[0]
        raw_name = w.raw.partition("=")[0]
        if not _NAME_RE.match(name) or "$" in raw_name or "`" in raw_name:
            st["*"] = True          # a name the card cannot read: every name unknown
            return
        if "=" in v:
            _assign(st, w, cmd, exported, certain)
        else:
            _set(st, name, _KEEP, exported, certain)   # `export NAME`: exported with its value


def _apply(cmd, st, certain):
    """The changes a command that persists in its shell makes to that shell's state."""
    if not cmd.words:
        for w in cmd.assigns:       # NAME=value: a shell variable (exported if it already is)
            _assign(st, w, cmd, _KEEP, certain)
        return
    k = hooklib.effective_start(cmd)
    w0 = cmd.words[0]
    if k is None:
        if len(cmd.words) > 1 and not w0.quoted and w0.value in ("for", "select"):
            st[cmd.words[1].value] = (_UNKNOWN, None)          # the loop variable
        return
    builtin = hooklib.command_name(cmd)
    args = cmd.words[k + 1:]
    vals = [a.value for a in args]
    if builtin in ("source", ".", "eval") or (builtin == "set" and any(
            (v.startswith("-") and not v.startswith("--") and "a" in v) or v == "allexport"
            for v in vals)):
        st["*"] = True
    elif builtin in ("export", "declare", "typeset", "local", "readonly"):
        _declare(st, builtin, args, cmd, certain)
    elif builtin == "unset":
        for a in args:
            if a.value.startswith("-"):
                if "f" in a.value:
                    return          # functions
                certain = certain and "n" not in a.value
            elif "$" in a.raw or "`" in a.raw or not _NAME_RE.match(a.value):
                st["*"] = True
                return
            else:
                _set(st, a.value, _UNSET, False, certain)   # unset: gone, and not exported
    elif builtin in ("read", "mapfile", "readarray", "getopts", "printf"):
        for i, a in enumerate(args):
            if _NAME_RE.match(a.value) and (builtin != "printf" or (i and vals[i - 1] == "-v")):
                st[a.value] = (_UNKNOWN, None)


def _scope_state(states, before, sc):
    """The state of shell instance `sc`, made on first sight from its parent's: a ( ) subshell
    from the parent as it is now, a $( ) from the parent BEFORE the command that holds it (its
    commands follow that command in the list, but run first)."""
    if sc in states:
        return states[sc]
    n = len(sc) - 1
    while n > 0 and sc[:n] not in states:
        n -= 1
    p = sc[:n]
    base = before.get(p, states[p]) if sc[n][0] == "$" else states[p]
    st = dict(base)
    states[sc] = st
    return st


def _compound_words(cmd):
    """(opened, closed): the compound commands (if, while, until, for, case, select) a command's
    leading reserved words open and close (fi, done, esac)."""
    opened = closed = 0
    for w in cmd.words:
        v = w.value
        if w.quoted:
            break
        if v in _OPENERS:
            opened += 1
            if v in ("for", "case", "select"):
                break               # the rest is the header
        elif v in _CLOSERS:
            closed += 1
        elif v not in _CONTINUERS:
            break
    return opened, closed


def _conv_prefixes(cmd, k, st):
    """The argument prefixes MSYS leaves untranslated for this command's program ("" is every
    argument): the exported state, replaced by the command's own NAME=value and by an `env`
    wrapper's NAME=value, -u NAME and -i. A name whose state is unknown adds nothing."""
    env = {}
    for name in _MSYS_VARS:
        value, exported = _entry(st, name)
        env[name] = [] if exported is False or value is _UNSET else (
            None if exported is None or value is _UNKNOWN else [value])
    for w in cmd.assigns:
        name, _eq, raw = w.raw.partition("=")
        if name in env:
            env[name] = [raw]       # a command-local value replaces the exported one
    i = 0
    while i < k:
        w = cmd.words[i]
        i += 1
        if w.quoted or w.value != "env":
            continue
        while i < k:
            word = cmd.words[i]
            v = word.value
            if v in ("-i", "--ignore-environment", "-"):
                env = dict((n, []) for n in env)
            elif v in ("-u", "--unset"):
                i += 1
                if i < k and cmd.words[i].value in env:
                    env[cmd.words[i].value] = []
            elif v.startswith("--unset=") or (v.startswith("-u") and not v.startswith("--")):
                n = v.partition("=")[2] if v.startswith("--") else v[2:]
                if n in env:
                    env[n] = []
            elif hooklib._ASSIGN_RE.match(word.raw):
                n, _eq, raw = word.raw.partition("=")
                if n in env:
                    env[n] = [raw]
            elif v in ("-C", "--chdir", "-S", "--split-string"):
                i += 1
            elif not v.startswith("-"):
                break
            i += 1
    out = []
    for name in _MSYS_VARS:
        for raw in env[name] or ():
            out.extend(_untranslated(name, raw))
    return out


_MsysHit = collections.namedtuple("_MsysHit", "known raw prog received path fixed")


def _judge(ctx, cmd, st):
    """The _MsysHit for each /X/ argument of a native program run with the translation off."""
    k = hooklib.effective_start(cmd)
    if k is None:
        return
    prefixes = _conv_prefixes(cmd, k, st)
    if not prefixes:
        return
    prog = cmd.words[k]
    if _program_kind(prog.value, cmd.dir or ctx.cwd) != "native":
        return
    args = cmd.words[k + 1:]
    roles = _path_operands(prog.value, args)
    for i, w in enumerate(args):
        got = _received(w, cmd, st)
        if got is None:
            continue
        received, origin = got
        off = roles.get(i)
        m = _DRIVE_AT_RE.match(received, off) if off is not None else None
        known = m is not None or origin in _PATH_ORIGINS    # P1: a known filesystem operand
        if m is None:
            m = _POSIX_DRIVE_ARG_RE.search(received)
        if m is None or not os.path.isdir(m.group(1) + ":/"):   # no such drive: kept literal
            continue
        if not any(received.startswith(p) for p in prefixes):
            continue
        s = m.start(1) - 1
        yield _MsysHit(known, w.raw, _basename(prog.value), received, received[s:],
                       received[:s] + m.group(1).upper() + ":/" + received[m.end():])


def _msys_walk(ctx):
    root = {"HOME": (_posix_drive(os.path.expanduser("~")), True)}
    states, before, compound = {(): root}, {}, {}
    for cmd in ctx.commands():
        sc = cmd.scope
        st = _scope_state(states, before, sc)
        key = next((sc[:n] for n in range(len(sc), 0, -1) if sc[n - 1][0] == "$"), ())
        opened, closed = _compound_words(cmd)
        level = compound.get(key, 0)
        inside = level + opened > 0 or cmd.braces > 0
        compound[key] = max(0, level + opened - closed)
        for hit in _judge(ctx, cmd, st):
            yield hit
        before[sc] = dict(st)
        persists = cmd.sep_after not in ("|", "&") and cmd.sep_before != "|"
        if persists and not any(not w.quoted and w.value == "coproc" for w in cmd.words[:1]):
            _apply(cmd, st, not inside)


def _msys_hits(ctx):
    """Every _MsysHit in the call, computed once per Ctx (both msys cards and the replay read
    it)."""
    hits = getattr(ctx, "_msys_drive_hits", None)
    if hits is None:
        hits = list(_msys_walk(ctx)) if _bash_windows(ctx) and _MSYS_OFF_RE.search(
            ctx.command) else []
        ctx._msys_drive_hits = hits
    return hits


def card_msys_drive_path(ctx):
    """Bash on Windows: a native program (see _program_kind) started with MSYS_NO_PATHCONV or
    MSYS2_ARG_CONV_EXCL in force for it, given a FILESYSTEM operand that reaches it as a
    `/c/...` path: written so, held by a variable, or built by bash from `~`, `$HOME` or `$PWD`
    (those three in any role). The message names the argument and its `C:/...` form."""
    for h in _msys_hits(ctx):
        if h.known:
            return HINTS["msys-drive-path"] % (h.raw, h.prog, h.received, h.fixed)
    return None


def card_msys_drive_path_hint(ctx):
    """msys-drive-path's case for an argument whose role the card does not know (a pattern, a
    script's own argument, an unknown program's option), when msys-drive-path has no deny in
    the call: it may be a path, or a value the prefix keeps literal on purpose."""
    hits = _msys_hits(ctx)
    if not hits or any(h.known for h in hits):
        return None
    h = hits[0]
    return HINTS["msys-drive-path-hint"] % (h.raw, h.prog, h.received, h.fixed)


def msys_drive_path_detail(ctx, card="msys-drive-path"):
    """The drive-form path (`/c/...`) the card's hit says the program received, or None: the
    replay's signal requires the error to name THAT path (Codex 20261101-121821-bd87e3 P5)."""
    hits = _msys_hits(ctx)
    if card == "msys-drive-path":
        h = next((h for h in hits if h.known), None)
    else:
        h = None if any(x.known for x in hits) else next(iter(hits), None)
    return h.path if h is not None else None


def card_command_length_band(ctx):
    """Windows, Bash tool: an effective length of 7,606-8,090 (not bisected yet)."""
    if not _bash_windows(ctx):
        return None
    n = effective_length(ctx.command)
    return HINTS["command-length-band"] % "{:,}".format(n) \
        if LENGTH_BAND <= n < LENGTH_DENY else None


def card_no_verify(ctx):
    """`git commit`/`git push` with --no-verify (or commit's -n)."""
    for call in ctx.git():
        if call.sub in ("commit", "push"):
            for w in call.sub_args():
                if not w.quoted and (w.value == "--no-verify"
                                     or (call.sub == "commit" and w.value == "-n")):
                    return HINTS["no-verify"]
    return None


# UPGRADE-NEXT 2026-10-21: a merge commit landed with a leftover conflict marker still staged
# because merge-check.py runs only when remembered. Scan `git diff --cached -U0` for added
# conflict-marker lines on any `git commit` (ordinary or MERGE_HEAD merge). Built split so no
# literal 7-char marker appears in source.
_CM_OPEN = "<" * 7
_CM_MID = "=" * 7
_CM_BASE = "|" * 7
_CM_CLOSE = ">" * 7
_CM_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_COMMIT_PROBE_FLAGS = frozenset(("-h", "--help", "--dry-run"))


def _cm_is_open(line):
    return line.startswith(_CM_OPEN + " ") or line == _CM_OPEN


def _cm_is_close(line):
    return line.startswith(_CM_CLOSE + " ") or line == _CM_CLOSE


def _cm_is_mid(line):
    return line == _CM_MID or line.startswith(_CM_BASE + " ") or line == _CM_BASE


def _conflict_marker_lines(added):
    """Sorted line numbers of conflict-marker lines in one file's added [(lineno, text)].
    Opening and closing markers always count; an exact middle marker counts only inside an
    open..close marker pair, so a markdown setext underline never counts."""
    opens = [ln for ln, t in added if _cm_is_open(t)]
    closes = [ln for ln, t in added if _cm_is_close(t)]
    if not opens and not closes:
        return []
    hits = set(opens) | set(closes)
    if opens and closes:
        last_close = max(closes)
        depth = 0
        for ln, t in added:
            if _cm_is_open(t):
                depth += 1
            elif _cm_is_close(t):
                depth = max(0, depth - 1)
            elif depth > 0 and ln < last_close and _cm_is_mid(t):
                hits.add(ln)
    return sorted(hits)


def conflict_markers_in_diff(diff_text):
    """[(path, [line numbers])] from `git diff --cached -U0` unified diff text."""
    findings = []
    cur_file = None
    cur_line = 0
    new_rem = 0
    added = []

    def flush():
        if cur_file is not None and added:
            lines = _conflict_marker_lines(added)
            if lines:
                findings.append((cur_file, lines))

    for raw in (diff_text or "").split("\n"):
        line = raw.rstrip("\r")
        if cur_file is not None and new_rem > 0:
            if line.startswith("+"):
                added.append((cur_line, line[1:]))
                cur_line += 1
                new_rem -= 1
                continue
            if line.startswith(" "):
                cur_line += 1
                new_rem -= 1
                continue
            if line.startswith("-") or line.startswith("\\"):
                continue
            new_rem = 0
        if line.startswith("diff --git "):
            flush()
            cur_file = None
            added = []
            new_rem = 0
        elif line.startswith("+++ b/"):
            cur_file = line[6:]
        elif line == "+++ /dev/null":
            cur_file = None
        else:
            m = _CM_HUNK_RE.match(line)
            if m:
                cur_line = int(m.group(1))
                new_rem = 1 if m.group(2) is None else int(m.group(2))
    flush()
    return findings


def staged_conflict_markers(repo, gitdir=None):
    """[(path, [line numbers])] for staged added conflict-marker lines in `repo` (or `gitdir`),
    read from `git diff --cached -U0`. Fails open ([] on missing dir, git error or timeout)."""
    p = hooklib.native_path(gitdir or repo)
    if not p or not os.path.isdir(p):
        return []
    where = ["--git-dir", p] if gitdir else ["-C", p]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        r = subprocess.run(
            ["git"] + where + [
                "-c", "core.quotepath=false",
                "-c", "diff.noprefix=false",
                "-c", "diff.mnemonicPrefix=false",
                "diff", "--cached", "-U0", "--no-color", "--no-ext-diff", "--no-textconv",
            ],
            capture_output=True, stdin=subprocess.DEVNULL, encoding="utf-8",
            errors="replace", timeout=AMEND_READ_TIMEOUT, env=env)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    if r.returncode != 0 or not r.stdout:
        return []
    return conflict_markers_in_diff(r.stdout)


def _commit_is_probe(call):
    for w in call.sub_args():
        if w.value == "--":
            break
        if not w.quoted and w.value in _COMMIT_PROBE_FLAGS:
            return True
    return False


def card_conflict_marker_commit(ctx):
    """Bash or PowerShell: any `git commit` (ordinary or MERGE_HEAD merge) whose staged diff
    contains added conflict-marker lines. Ships `deny` since 2026-12-18 (user-approved B68).
    It reads the whole staging area before the command runs (`git diff --cached`, no
    pathspec), so a marker another session staged, or one a same-command `git add` would
    replace, still denies; the message says so (Claude review of 034cd885)."""
    if ctx.tool not in SHELL_TOOLS or not ctx.amend_reads:
        return None
    for c in ctx.git():
        if c.sub != "commit" or _commit_is_probe(c):
            continue
        findings = staged_conflict_markers(c.repo, c.gitdir)
        if findings:
            where = "; ".join("%s:%s" % (path, ",".join(str(n) for n in lns))
                              for path, lns in findings)
            return HINTS["conflict-marker-commit"] % where
    return None


# A newly tracked file can replace an ignored copy in another clone without a warning.
IGNORED_ADD_MESSAGE = (
    "These added paths were ignored by the last fetched default branch: %s. "
    "A pull can silently replace another clone's local copy. Use a NEW path that was "
    "never ignored on any clone, and move each machine's old copy with a script that "
    "adds only missing content. Or commit the un-ignore alone, then add the file only "
    "after every clone has pulled that change and committed its own copy.")
IGNORED_ADD_BUDGET = 5


def _ignored_add_pathspecs(call, tool):
    """The literal paths this commit selects, [] for the whole index, or None if unknown."""
    args = call.sub_args()
    paths = []
    include = only = False
    i = 0
    while i < len(args):
        w = args[i]
        v = w.value
        i += 1
        if not _literal(w, tool) or not _one_arg(w, tool):
            return None
        if v == "--":
            rest = args[i:]
            if any(not _literal(p, tool) or not _one_arg(p, tool) for p in rest):
                return None
            paths.extend(p.value for p in rest)
            break
        if v.startswith("--"):
            name, eq, _value = v[2:].partition("=")
            name = _commit_long(name)
            if name is None or name in (
                    "dry-run", "short", "porcelain", "long", "null", "interactive", "patch",
                    "pathspec-from-file", "pathspec-file-nul"):
                return None
            if name in ("include", "no-include"):
                include = name == "include"
            if name in ("only", "no-only"):
                only = name == "only"
            if name in COMMIT_LONG_ARG and not eq:
                if i == len(args) or not _one_arg(args[i], tool):
                    return None
                i += 1
        elif v.startswith("-") and v != "-":
            for j, ch in enumerate(v[1:], 1):
                if ch in "hpz":
                    return None
                if ch == "i":
                    include = True
                if ch == "o":
                    only = True
                if ch in _COMMIT_SHORT_ARG:
                    if j == len(v) - 1:
                        if i == len(args) or not _one_arg(args[i], tool):
                            return None
                        i += 1
                    break
                if ch in _COMMIT_SHORT_OPTARG:
                    break
        else:
            paths.append(v)
    if only and not paths:
        return None
    return [] if include else paths


def ignored_added_paths(repo, gitdir=None, pathspecs=()):
    """Staged additions ignored by origin/HEAD, or the upstream remote's default.
    Only local refs and blobs are read. Git matches the old ignore files in a private
    temporary repository. Any failed read or timeout allows the commit silently."""
    p = hooklib.native_path(gitdir or repo)
    if not p or not os.path.isdir(p):
        return []
    where = ["--git-dir", p] if gitdir else ["-C", p]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    deadline = time.monotonic() + IGNORED_ADD_BUDGET

    def run(location, *args, data=b"", ok=(0,)):
        left = deadline - time.monotonic()
        if left <= 0:
            raise subprocess.TimeoutExpired("git", IGNORED_ADD_BUDGET)
        # Bytes preserve ignore-file contents and NUL-separated path names.
        r = subprocess.run(["git"] + location + list(args), input=data, capture_output=True,
                           timeout=min(AMEND_READ_TIMEOUT, left), env=env)
        if r.returncode not in ok:
            raise subprocess.CalledProcessError(r.returncode, r.args)
        return r.stdout

    try:
        raw = run(where, "diff", "--cached", "--name-only", "--diff-filter=A",
                  "--no-renames", "--no-relative", "--no-ext-diff", "--no-textconv",
                  "-z", "--", *pathspecs)
        paths = [p.decode("utf-8") for p in raw.split(b"\0") if p]
        if not paths:
            return []
        needed = set()
        for path in paths:
            parts = path.split("/")
            if any(part in ("", ".", "..") or part.lower() == ".git"
                   or "\\" in part or ":" in part for part in parts):
                return []
            for n in range(len(parts)):
                needed.add("/".join(parts[:n] + [".gitignore"]))
        try:
            tree = run(where, "rev-parse", "--verify",
                       "refs/remotes/origin/HEAD^{tree}").decode("ascii").strip()
        except subprocess.CalledProcessError:
            branch = run(where, "symbolic-ref", "--quiet", "HEAD").decode("utf-8").strip()
            remote = run(where, "for-each-ref", "--format=%(upstream:remotename)",
                         branch).decode("utf-8").strip()
            if not remote or remote == "." or "\n" in remote:
                return []
            tree = run(where, "rev-parse", "--verify",
                       "refs/remotes/%s/HEAD^{tree}" % remote).decode("ascii").strip()
        if not re.fullmatch(r"[0-9a-f]{40,64}", tree):
            return []
        ignores = []
        for entry in run(where, "ls-tree", "-r", "-z", "--full-tree", tree).split(b"\0"):
            if not entry:
                continue
            meta, name = entry.split(b"\t", 1)
            path = name.decode("utf-8")
            if path not in needed:
                continue
            mode, kind, oid = meta.split()
            # Git does not follow a symbolic link used as an ignore file.
            if mode in (b"100644", b"100755") and kind == b"blob":
                ignores.append((path, run(where, "cat-file", "blob", oid.decode("ascii"))))
        if not ignores:
            return []
        with tempfile.TemporaryDirectory(prefix="guard-ignored-add-") as scratch:
            run([], "init", "-q", "--template=", scratch)
            for path in paths:
                os.makedirs(os.path.dirname(os.path.join(scratch, *path.split("/"))),
                            exist_ok=True)
            for path, body in ignores:
                target = os.path.join(scratch, *path.split("/"))
                with open(target, "wb") as fh:
                    fh.write(body)
            result = run(["-C", scratch], "-c", "core.excludesFile=" + os.devnull,
                         "check-ignore", "--no-index", "--verbose", "-z", "--stdin",
                         data=b"\0".join(p.encode("utf-8") for p in paths) + b"\0", ok=(0, 1))
        fields = result.split(b"\0")
        if fields[-1] != b"" or (len(fields) - 1) % 4:
            return []
        return [fields[i + 3].decode("utf-8") for i in range(0, len(fields) - 1, 4)
                if fields[i + 2] and not fields[i + 2].startswith(b"!")]
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        return []


def card_ignored_add_commit(ctx):
    """Refuse staged additions that the fetched default branch still ignores."""
    if not ctx.amend_reads or ctx.tool not in SHELL_TOOLS:
        return None
    for call in ctx.git():
        if call.sub != "commit" or not call.sub_fixed:
            continue
        pathspecs = _ignored_add_pathspecs(call, ctx.tool)
        if pathspecs is None:
            continue
        paths = ignored_added_paths(call.repo, call.gitdir, pathspecs)
        if paths:
            return IGNORED_ADD_MESSAGE % ", ".join(repr(p) for p in paths)
    return None


# PowerShell 5.1 resolves `~` only in a provider path (a cmdlet's or an alias's parameter); a
# native program receives it as written. Measured on a desktop (PS 5.1.26100, 2026-10-15 and
# 2026-10-27): `python -c "import sys; print(sys.argv[1:])"` given `~/x.py ~\y.py ~ $HOME/x.py`
# printed the first three as written and the last as 'C:\\Users\\<user>/x.py', `Get-Item ~/.claude`
# and `Set-Location ~/.claude` resolved to the home directory, and `python ~/missing.py` exited 2
# ("can't open file"). Native is judged from the executed word alone, conservatively: a known
# native name, or an .exe/.cmd/.bat/.com basename (a `& "<path>"` call-operator target too).
# Cmdlets, aliases, functions, .ps1 scripts and every unknown name stay silent: a missed hint
# costs less than noise. `python3` is left to bare-python3, which denies it. A `git config`
# OPERAND is exempt: git itself expands `~/` in a pathname value (core.excludesFile,
# include.path ...); git's own options before `config` are not (`git -C ~ config ...` exits 128,
# "cannot change to '~'"; Codex review of 7298e31, reproduced on PS 5.1.26100.9711).
#
# A PowerShell statement can begin mid-command for this lexer, so a native call is looked for at
# every statement start (Codex review of 7298e31: `$out = python ~/x.py` and
# `try { python ~/x.py } catch {...}` were missed): the executed word, and the word after each
# standalone assignment operator or brace. The lexer already ends a command at `&`, so a
# `& "<path>"` call is a command of its own, and a `{` that opens a command is dropped as syntax.
# A native's arguments run to the next standalone brace.
_PS_NATIVE_NAMES = frozenset(("python", "py", "pythonw", "pip", "pip3", "git", "node", "npx",
                              "npm", "pnpm", "yarn", "bun", "deno", "bash", "sh", "cmd", "uv",
                              "uvx", "pytest", "gh", "rg", "jq"))
_PS_NATIVE_EXT = (".exe", ".cmd", ".bat", ".com")
_PS_TILDE_RE = re.compile(r"~(?:[\\/]|$)")


def _ps_windows(ctx):
    return ctx.windows and ctx.tool == "PowerShell"


def _ps_native(word):
    name = _basename(word.value)
    return name in _PS_NATIVE_NAMES or name.endswith(_PS_NATIVE_EXT)


def _ps_starts(cmd):
    """Where a PowerShell statement can start: hooklib.ps_statement_starts, the one copy
    git_calls reads too (G#415)."""
    return hooklib.ps_statement_starts(cmd)


def _ps_git_config_at(cmd, s, end):
    """Index in cmd.words of the `config` subcommand word when cmd.words[s:end] is a
    `git ... config ...` call, else None. hooklib.git_calls' own option walk runs on a view of
    those words, so git's global options (`-C ~`, `-c k=v`, `--git-dir x`) are skipped exactly
    as the git cards skip them -- never a second copy of that walk (G#415)."""
    view = hooklib.SimpleCommand(cmd.source)
    view.words = cmd.words[s:end]
    view.dir, view.vars, view.start, view.end = cmd.dir, cmd.vars, cmd.start, cmd.end
    calls = hooklib.git_calls("", cmds=[view])
    if not calls or calls[0].sub != "config":
        return None
    return s + hooklib.effective_start(view) + 1 + calls[0].sub_index


def card_ps_tilde(ctx):
    """PowerShell on Windows: a native program given an UNQUOTED argument that starts `~/` or
    `~\\` or is a bare `~` (a quoted one is a literal on purpose, in bash as well), at any
    statement start in the command; `git config`'s operands are exempt."""
    if not _ps_windows(ctx):
        return None
    for cmd in ctx.commands():
        w = cmd.words
        for s in _ps_starts(cmd):
            if not _ps_native(w[s]):
                continue
            end = hooklib.ps_statement_end(cmd, s)
            config = _ps_git_config_at(cmd, s, end)
            if config is not None:
                end = config
            for word in w[s + 1:end]:
                if not word.quoted and _PS_TILDE_RE.match(word.value):
                    return HINTS["ps-tilde"]
    return None


REWRITE_PREFIX = "PYTHONIOENCODING=utf-8 "
REWRITE_NOTE = (
    "bash-guard rewrote this command: it prefixed `PYTHONIOENCODING=utf-8` to the inline "
    "python call, so python wrote UTF-8 instead of cp1252 (an inline python printing "
    "non-ASCII otherwise crashes with `UnicodeEncodeError: 'charmap'`). Nothing else was "
    "changed.")
_PY_REWRITE_NAMES = frozenset(("python", "py", "python.exe", "py.exe"))
# Words after which a NAME=value prefix is still valid syntax.
_PREFIX_OK = frozenset(("if", "then", "else", "elif", "do", "while", "until", "!", "time"))


def _inline_python_word(cmd):
    """The python Word this simple command runs as INLINE python (-c, a bare -, or a heredoc
    as its script) where a NAME=value prefix is valid syntax, else None."""
    k = hooklib.effective_start(cmd)
    if k is None:
        return None
    word = cmd.words[k]
    if word.quoted or word.value.lower() not in _PY_REWRITE_NAMES:
        return None
    for prev in cmd.words[:k]:
        if prev.quoted or prev.value.lower() not in _PREFIX_OK:
            return None             # xargs / nohup / sudo ... would run the prefix itself
    args = cmd.words[k + 1:]
    j = 0
    while j < len(args):
        v = args[j].value
        if args[j].quoted:
            return None
        if v == "-c" or (v.startswith("-") and not v.startswith("--") and len(v) > 2
                         and v.endswith("c") and v[1:].isalpha()):
            return word
        if v == "-":
            return word
        if v in ("-X", "-W"):
            j += 2
            continue
        if v.startswith("-") and not v.startswith("--"):
            j += 1
            continue
        return None                 # a script path: not inline
    return word if any(op in ("<<", "<<-") for op, _t in cmd.redirects) else None


def inline_py_rewrite(command, cmds):
    """`command` with REWRITE_PREFIX before each inline python word, or None when there is
    no safe place for it. Word offsets come from the heredoc-stripped source, which equals
    the command only up to the end of the first heredoc introducer's line, so a python word
    after a heredoc body is left alone."""
    m = hooklib.HEREDOC_RE.search(command)
    bound = len(command)
    if m is not None:
        nl = command.find("\n", m.end())
        bound = len(command) if nl < 0 else nl + 1
    starts = set()
    for cmd in cmds:
        word = _inline_python_word(cmd)
        if word is not None and word.end <= bound and command[word.start:word.end] == word.raw:
            starts.add(word.start)
    if not starts:
        return None
    out = command
    for s in sorted(starts, reverse=True):
        out = out[:s] + REWRITE_PREFIX + out[s:]
    return out


def card_inline_py_encoding(ctx):
    """Bash on Windows: inline python (-c, a bare -, a heredoc) with no deliberate
    encoding in the command (U0 metric e2's split). In `rewrite` mode the hit carries the
    command with PYTHONIOENCODING=utf-8 prefixed to the python word; with no safe place
    for the prefix it carries no rewrite and is logged only."""
    if not _bash_windows(ctx):
        return None
    c = ctx.command
    if not is_inline_python(c) or _DELIBERATE_ENC.search(c):
        return None
    new = inline_py_rewrite(c, ctx.commands())
    if new is None:
        return Hit(HINTS["inline-py-encoding"])
    return Hit(REWRITE_NOTE, rewrite=new)


# --------------------------------------------------------------------------- #
# The commit responsibility record (docs/superpowers/specs/2026-10-28-commit-
# responsibility-record-design.md, revision 4, component 1): every commit a session makes
# carries exactly one `Claude-Session: <cli id> [<app id>]` trailer, written by a protocol
# under which the committing session wins (P1, probed on git 2.53 in bash and PowerShell).
# --------------------------------------------------------------------------- #

SESSION_TRAILER_VERSION = 1
SESSION_TRAILER_KEY = "Claude-Session"
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_CLI_ID_RE = re.compile(_UUID)
_APP_ID_RE = re.compile("local_" + _UUID)
# A valid trailer value: `<uuid>` or `<uuid> local_<uuid>`. Anything else is invalid.
SESSION_VALUE_RE = re.compile("%s(?: local_%s)?" % (_UUID, _UUID))
AMEND_READ_TIMEOUT = 2
# The value written in place of an inherited value that is not valid: it still counts as a
# value (so the amend stays a CONFLICT) and never carries text into the shell.
INVALID_VALUE = "invalid"

# git commit's long options, from `git commit --git-completion-helper-all` on git 2.53;
# those listed there with `=` take a value. tests/test-session-trailer.py re-derives both.
COMMIT_LONG_ARG = frozenset((
    "file", "author", "date", "message", "reedit-message", "reuse-message", "fixup", "squash",
    "trailer", "template", "cleanup", "unified", "inter-hunk-context", "pathspec-from-file"))
COMMIT_LONG = COMMIT_LONG_ARG | frozenset((
    "quiet", "verbose", "reset-author", "signoff", "edit", "status", "gpg-sign", "all",
    "include", "interactive", "patch", "only", "no-verify", "dry-run", "short", "branch",
    "ahead-behind", "porcelain", "long", "null", "amend", "no-post-rewrite", "untracked-files",
    "pathspec-file-nul", "allow-empty", "allow-empty-message", "verify", "post-rewrite",
    "no-quiet", "no-verbose", "no-file", "no-author", "no-date", "no-message",
    "no-reedit-message", "no-reuse-message", "no-fixup", "no-squash", "no-reset-author",
    "no-signoff", "no-template", "no-edit", "no-cleanup", "no-status", "no-gpg-sign", "no-all",
    "no-include", "no-interactive", "no-patch", "no-only", "no-dry-run", "no-short",
    "no-branch", "no-ahead-behind", "no-porcelain", "no-long", "no-null", "no-amend",
    "no-untracked-files", "no-pathspec-from-file", "no-pathspec-file-nul", "no-allow-empty",
    "no-allow-empty-message"))
# Short options taking a value (`git commit -h`): the rest of the cluster, else the next word.
_COMMIT_SHORT_ARG = frozenset("FmcCtU")
_COMMIT_SHORT_OPTARG = frozenset("Su")      # an optional value, attached only
_COMMIT_MESSAGE_LONG = frozenset(("message", "file", "reuse-message", "reedit-message",
                                  "fixup", "squash"))
_COMMIT_MESSAGE_SHORT = frozenset("mFCc")
# A word whose value the shell decides at run time: a variable, a substitution, a backtick,
# or a PowerShell splat (`@args`). In option position it can become any option (Codex).
_EXPANSION_RE = re.compile(r"[$`]|^@")


def _expands(value):
    return value is not None and bool(_EXPANSION_RE.search(value))

SESSION_TRAILER_NOTE = (
    "bash-guard added a `Claude-Session` trailer to this git commit (the commit "
    "responsibility record): at the `commit` word it inserted `-c trailer.Claude-Session.*` "
    "settings and `--trailer \"Claude-Session: <this session's ids>\"`. Nothing else was "
    "changed.")
SESSION_TRAILER_SKIP = "session-trailer: this commit was not stamped (see the event's reason)"
SESSION_TRAILER_REISSUE = (
    "session-trailer: this commit is already stamped exactly as bash-guard stamps it for this "
    "session, so it runs unchanged")
SESSION_TRAILER_EXPLICIT_MESSAGE = (
    "This git commit sets the `Claude-Session` trailer (or `trailer.*` config) itself, or "
    "passes a --trailer / -c value the guard cannot read before it runs (a variable or a "
    "substitution). "
    "bash-guard writes that trailer on every commit a session makes, so a hand-written one "
    "would replace or contradict the real one. Drop the `--trailer` / `-c trailer.*` "
    "arguments and run the commit again.")


def _commit_long(name):
    """The git commit long option `name` abbreviates (git accepts any unique prefix), or
    None when it is unknown or ambiguous."""
    if name in COMMIT_LONG:
        return name
    cands = [o for o in COMMIT_LONG if o.startswith(name)] if name else []
    return cands[0] if len(cands) == 1 else None


def _literal(word, tool):
    """True when the shell knows the Word's value before it runs: no expansion anywhere (a
    single-quoted `$` is literal; Codex 20261029-192335-6a1485)."""
    return hooklib.word_shape(word, tool)[1] is None


def _one_arg(word, tool):
    """True when the Word is exactly one argument whatever it expands to (hooklib.word_shape)."""
    return hooklib.word_shape(word, tool)[0]


def commit_options(args, tool=None):
    """(amend, replaces_message, trailers, unknown) for git commit's argument Words, read the
    way git's parse-options reads them: abbreviated long options, `--opt=value` and
    `--opt value`, short clusters (`-am msg`, `-mmsg`), the last of --amend / --no-amend,
    options after pathspecs, and nothing after `--`. trailers holds each --trailer value,
    None when the value is missing or expands at run time (it cannot be read). unknown is
    True when a word in option position expands at run time (`$mode`, `@args`), or a word
    read as an option or its value may be several arguments or none (`-m $msg` with
    msg='s --amend' reaches git as `-m s --amend`; Codex 20261029-192335-6a1485): it could
    be --amend or --trailer, so nothing above can be relied on. An expansion in an option's
    value that stays one argument (`-m "$(cat ...)"`) or after `--` is fine."""
    amend = replaces = unknown = False
    trailers = []
    i = 0
    while i < len(args):
        w = args[i]
        v = w.value
        if v == "--":
            break
        if not _one_arg(w, tool):
            unknown = True              # it may split into options (`-m$msg`, `--message=$m`)
        if v.startswith("--"):
            name, eq, val = v[2:].partition("=")
            if _expands(name):
                unknown = True
            full = _commit_long(name)
            i += 1
            known = _literal(w, tool)
            if full in COMMIT_LONG_ARG and not eq:
                vw = args[i] if i < len(args) else None
                val = vw.value if vw is not None else None
                known = vw is not None and _literal(vw, tool)
                if vw is not None and not _one_arg(vw, tool):
                    unknown = True
                i += 1
            if full == "amend":
                amend = True
            elif full == "no-amend":
                amend = False
            elif full in _COMMIT_MESSAGE_LONG:
                replaces = True
            elif full == "trailer":
                trailers.append(val if known else None)
            continue
        if v.startswith("-") and len(v) > 1:
            i += 1
            for j in range(1, len(v)):
                ch = v[j]
                if ch in "$`":
                    unknown = True
                    break
                if ch in _COMMIT_SHORT_ARG:
                    if ch in _COMMIT_MESSAGE_SHORT:
                        replaces = True
                    if j == len(v) - 1:
                        if i < len(args) and not _one_arg(args[i], tool):
                            unknown = True
                        i += 1          # the value is the next word
                    break
                if ch in _COMMIT_SHORT_OPTARG:
                    break               # the rest of the cluster is its value
            continue
        if not _literal(w, tool):
            unknown = True              # it may expand to an option ("$f" with f='--amend')
        i += 1                          # a pathspec
    return amend, replaces, trailers, unknown


def session_value(ctx):
    """(value, None) for this session's trailer value, or (None, reason). The CLI id must be
    a UUID; the app id is optional (absent outside the desktop app) but must be valid."""
    cli, app = ctx.session_id, ctx.host_session_id
    if not cli:
        return None, "no-session-id"
    if not _CLI_ID_RE.fullmatch(cli):
        return None, "bad-session-id"
    if not app:
        return cli, None
    if not _APP_ID_RE.fullmatch(app):
        return None, "bad-host-id"
    return cli + " " + app, None


def read_session_values(repo, gitdir=None):
    """The Claude-Session values on HEAD of the repository the call selected, through git's
    own trailer parser, or None when they cannot be read (no repo, git failed, the 2 s
    timeout). `gitdir` (the call's --git-dir / GIT_DIR) wins over `repo`, which is then only
    the work tree (Codex)."""
    p = hooklib.native_path(gitdir or repo)
    if not p or not os.path.isdir(p):
        return None
    where = ["--git-dir", p] if gitdir else ["-C", p]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        r = subprocess.run(["git"] + where + ["log", "-1",
                            "--format=%(trailers:key=" + SESSION_TRAILER_KEY
                            + ",valueonly,unfold)", "HEAD"],
                           capture_output=True, encoding="utf-8", errors="replace",
                           timeout=AMEND_READ_TIMEOUT, env=env)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]


def session_protocol(mode, values):
    """The text that replaces a `commit` word: the per-key trailer settings (they override
    the user's and the repo's general trailer.* config) and one --trailer per value."""
    k = SESSION_TRAILER_KEY
    return ("-c trailer.%s.where=end -c trailer.%s.ifExists=%s -c trailer.%s.ifMissing=add "
            "commit %s" % (k, k, mode, k,
                           " ".join('--trailer "%s: %s"' % (k, v) for v in values)))


def _stamp_span(c, segs):
    """(start, end) in the command of the stamp-shaped text around a commit call's `commit`
    word, or None. Loose on purpose, by word count and key: it only proposes what to take
    out, and _is_reissue's byte comparison is what judges it."""
    head = len(session_protocol("replace", ()).split()) - 1     # its words before `commit`
    args = c.sub_args()
    n = 0
    while (n + 1 < len(args) and args[n].value == "--trailer"
           and args[n + 1].value.startswith(SESSION_TRAILER_KEY)):
        n += 2
    if not n or c.sub_index < head:
        return None
    start = hooklib.original_offset(segs, c.args[c.sub_index - head].start)
    last = hooklib.original_offset(segs, args[n - 1].end - 1)
    return None if start is None or last is None else (start, last + 1)


def _is_reissue(ctx):
    """True when the command is, byte for byte, what card_session_trailer emits for this
    session, with every commit call in it stamped. Auto mode can answer a rewrite by telling
    the session to send the rewritten command again; refusing that as a hand-written trailer
    left no way to commit. Judged by taking the stamps out and stamping the rest again, never
    against a second copy of the format. Worked out once per Ctx, so both cards agree."""
    if ctx.reissue is None:
        ctx.reissue = False
        segs = hooklib.heredoc_segments(ctx.command, ctx.tool)
        spans = [_stamp_span(c, segs) for c in ctx.git() if c.sub == "commit"]
        if not spans or None in spans:
            return False
        text = ctx.command
        for start, end in sorted(spans, reverse=True):
            text = text[:start] + "commit" + text[end:]
        plain = Ctx(ctx.tool, text, cwd=ctx.cwd, background=ctx.background,
                    windows=ctx.windows, session_id=ctx.session_id,
                    host_session_id=ctx.host_session_id, amend_reads=ctx.amend_reads)
        # The stamp card also stamps a call with its own `-c trailer.*`; its sibling denies it.
        hit = None if card_session_trailer_explicit(plain) else card_session_trailer(plain)
        ctx.reissue = hit is not None and hit.rewrite == ctx.command
    return ctx.reissue


def card_session_trailer(ctx):
    """Every git commit call this command runs gets the session's trailer: `replace` for a
    new commit, `addIfDifferent` for an amend, and for a message-replacing amend the
    amended commit's own values first, so a cross-session amend ends as a CONFLICT.
    A call that cannot be stamped safely is skipped with a reason code, and a command this
    card already stamped (_is_reissue) is left alone."""
    calls = [c for c in ctx.git() if c.sub == "commit"]
    if not calls:
        return None
    if _is_reissue(ctx):
        return Hit(SESSION_TRAILER_REISSUE, reason="reissue", version=SESSION_TRAILER_VERSION)
    value, why = session_value(ctx)
    if value is None:
        return Hit(SESSION_TRAILER_SKIP, reason=why, version=SESSION_TRAILER_VERSION)
    segs = hooklib.heredoc_segments(ctx.command, ctx.tool)
    edits = []
    # `cli-only`: stamped without the app id. It is how the live events answer probe P2's
    # open question, whether the hook process sees CLAUDE_CODE_HOST_SESSION_ID.
    reasons = [] if ctx.host_session_id else ["cli-only"]
    for c in calls:
        if not c.sub_fixed:
            # A word before `commit` may be several arguments or none (`-C $dir`, "$@"), so
            # this `commit` may not be the subcommand git runs (Codex 124247-4b2e5a).
            reasons.append("unknown-width")
            continue
        word = c.args[c.sub_index]
        if word.quoted or word.raw != "commit":
            reasons.append("commit-word")
            continue
        o = hooklib.original_offset(segs, word.start)
        if o is None or ctx.command[o:o + len(word.raw)] != word.raw:
            reasons.append("offset")
            continue
        amend, replaces, trailers, unknown = commit_options(c.sub_args(), ctx.tool)
        if any(_sets_session_trailer(tr) for tr in trailers):
            # A trailer of its own that could carry the key: git would let it replace ours
            # (or ours replace it). session-trailer-explicit refuses it; never stamp it.
            # Checked first, so an unreadable `--trailer=$T` logs the reason the deny names.
            reasons.append("explicit-trailer")
            continue
        if unknown:
            reasons.append("expansion")
            continue
        values = [value]
        if amend and replaces:
            old = read_session_values(c.repo, c.gitdir) if ctx.amend_reads else None
            if old is None:
                reasons.append("amend-read-failed")
                continue
            values = [v if SESSION_VALUE_RE.fullmatch(v) else INVALID_VALUE for v in old] \
                + [value]
        edits.append((o, o + len(word.raw),
                      session_protocol("addIfDifferent" if amend else "replace", values)))
        reasons.append("stampable")
    reason = ",".join(sorted(set(reasons)))
    if not edits:
        return Hit(SESSION_TRAILER_SKIP, reason=reason, version=SESSION_TRAILER_VERSION)
    new = ctx.command
    for start, end, text in sorted(edits, reverse=True):
        new = new[:start] + text + new[end:]
    if ctx.windows and ctx.tool == "Bash" and effective_length(new) >= LENGTH_DENY:
        return Hit(SESSION_TRAILER_SKIP, reason="too-long", version=SESSION_TRAILER_VERSION)
    return Hit(SESSION_TRAILER_NOTE, rewrite=new, reason=reason,
               version=SESSION_TRAILER_VERSION, edits=sorted(edits))


def _sets_session_trailer(value):
    """True when a --trailer value's key is a case-insensitive prefix of Claude-Session or
    starts with it: git would replace (or add beside) the real one (fleet pri-6). None is a
    value commit_options could not read (missing, or it expands at run time: `"$T"`), so it
    counts (Codex). A literal `$` (`'Reviewed-by: $bot'`) is read like any other text."""
    if value is None:
        return True
    key = re.split(r"[:=]", value, 1)[0].strip().lower()
    want = SESSION_TRAILER_KEY.lower()
    return want.startswith(key) or key.startswith(want)


def card_session_trailer_explicit(ctx):
    """A git commit call that writes the Claude-Session trailer itself: a --trailer (any
    abbreviation) whose key could replace it, or `-c trailer.*` / `--config-env trailer.*`
    among its own global options. Judged per call, never over the whole command text. The
    stamp card's own output for this session, sent again, is not hand-written (_is_reissue)."""
    if _is_reissue(ctx):
        return None
    for c in ctx.git():
        if c.sub != "commit":
            continue
        g = c.args[:c.sub_index]
        for i, w in enumerate(g):
            v = w.value
            nw = g[i + 1] if i + 1 < len(g) else None
            # A value the shell knows before it runs is read; one that expands at run time
            # cannot be, so it counts. A single-quoted `$` is literal (Codex
            # 20261029-192335-6a1485: `-c 'user.name=Dollar$Bill'` was denied).
            if v in ("-c", "--config-env") and nw is not None and (
                    nw.value.lower().startswith("trailer.") or not _literal(nw, ctx.tool)):
                return SESSION_TRAILER_EXPLICIT_MESSAGE
            if v.lower().startswith("--config-env=") and (
                    v.lower().startswith("--config-env=trailer.") or not _literal(w, ctx.tool)):
                return SESSION_TRAILER_EXPLICIT_MESSAGE
        _amend, _replaces, trailers, _unknown = commit_options(c.sub_args(), ctx.tool)
        if any(_sets_session_trailer(t) for t in trailers):
            return SESSION_TRAILER_EXPLICIT_MESSAGE
    return None


# --------------------------------------------------------------------------- #
# owner-grants (shell) and owner-grants-file (Edit / MultiEdit / Write): the user's own list of
# allowed MCP tools is theirs to change, never an agent's
# --------------------------------------------------------------------------- #
# mcp-read-allowlist-guard.py allows a tool named in either of two live files: the read list
# ~/.claude/mcp-read-allowlist.json and the user's ~/.claude/mcp-owner-grants.json. A name in
# the second one works until THE USER removes it, so a name an agent wrote there would last
# (bootstrap used to undo one written into the read list). These cards refuse an agent's call that changes
# either file; the user types in their own terminal, which no hook sees.
#
# Judged: a path whose last part is mcp-owner-grants.json, anywhere; and mcp-read-allowlist.json
# in a folder named .claude (the committed copy in the tooling repo stays editable). The
# shell card reads the parsed command (hooklib.split_commands), and refuses:
#   - a redirect that writes such a path (>, >>, >|, &>, <>);
#   - a program given such a path that is not a known READER (cat, grep, diff, stat, Get-Content
#     and so on): cp, mv, rm, tee, touch, sed -i, Set-Content, Remove-Item, an unknown program. A
#     copy out of a live file is refused too: the user's names do not belong in another file;
#   - cp / mv / Copy-Item of a file with one of the two names into a folder named .claude, and a
#     wildcard that reaches a live file there;
#   - inline code (python -c, a heredoc or pipe into python, node -e) that names a live file and
#     has a write in it;
#   - mcp-owner-grants.py run with add, remove or --migrate, by any program;
#   - the same inside bash -c, cmd /c, powershell -Command, eval and xargs, through a variable the
#     same command set, and down a pipe into Remove-Item and its like.
# `bash <the bootstrap script>` names neither file, so it runs: its own migrate call is not a
# tool call.
#
# KNOWN GAPS. This is not a sandbox: a shell can be written in many ways, and it catches the
# common ones. Not seen: a script file that writes the live file (written first, then run by
# name) or any program that computes the path; a path built from a variable set in another call,
# from $( ) or from a { } list; a whole folder moved, synced, unpacked or deleted (tar -C, cp -r
# dir/. , rm -rf ~/.claude); a link under another name that already exists; python given a script
# and the file's path (it may only read); sed's `w`, awk's `print >`; a file edited by a tool that
# is neither a shell nor Edit / MultiEdit / Write; and the guard's own files (its script, its
# settings.json wiring), which no card protects. Fail open: a command this cannot parse runs.

OWNER_GRANTS_FILE = "mcp-owner-grants.json"
READ_ALLOWLIST_FILE = "mcp-read-allowlist.json"
OWNER_GRANTS_SCRIPT = "mcp-owner-grants.py"
OWNER_LIVE_DIR = ".claude"
OWNER_GRANTS_MESSAGE = (
    "This would change (or copy) the user's own list of allowed ad tools, "
    "~/.claude/mcp-owner-grants.json, or the live read list ~/.claude/mcp-read-allowlist.json. An "
    "agent may not: a name in them lets a tool that can spend money run. The user runs this "
    "themselves, in their own terminal: python $HOME/.claude/mcp-owner-grants.py add <tool> (or "
    "remove <tool>; --list shows their list). Give them the exact command and go on without it. "
    "Reading either file is fine (cat, grep, diff), and a tool checked to be a read is added to "
    "the committed copy of mcp-read-allowlist.json in the tooling repo instead.")
_OWNER_ACTIONS = frozenset(("add", "remove", "--migrate"))
_WRITE_REDIRECTS = frozenset((">", ">>", ">|", "&>", "&>>", "<>", ">&"))
_OWNER_READERS = frozenset((
    # POSIX
    "cat", "tac", "bat", "head", "tail", "less", "more", "nl", "od", "hexdump", "strings", "file",
    "stat", "ls", "dir", "wc", "cksum", "md5sum", "sha1sum", "sha256sum", "sha512sum", "grep",
    "egrep", "fgrep", "rg", "diff", "cmp", "comm", "jq", "cut", "sort", "readlink", "realpath",
    "basename", "dirname", "test", "[", "echo", "printf", "true", "false", ":", "which", "type",
    "du", "cd", "pushd", "export", "declare", "local", "readonly", "cygpath", "awk", "gawk", "sed",
    "find", "git",
    # PowerShell (cat, dir, echo, ls, sort and type above are its aliases too)
    "get-content", "gc", "select-string", "sls", "get-item", "gi", "get-childitem", "gci",
    "test-path", "get-filehash", "compare-object", "compare", "resolve-path", "rvpa",
    "convert-path", "measure-object", "get-itemproperty", "gp", "get-acl", "format-hex",
    "convertfrom-json", "write-output", "write-host", "write", "join-path", "split-path",
    "set-location", "sl", "push-location", "if", "return"))
_FIND_ACTIONS = frozenset(("-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf",
                           "-fprint0", "-fls"))
_GIT_FILE_SUBS = frozenset(("mv", "rm", "checkout", "restore", "apply", "config"))
_OWNER_MOVERS = frozenset((
    "cp", "mv", "install", "rsync", "ln", "rm", "find", "copy", "move", "del", "erase", "ren",
    "xcopy", "robocopy", "copy-item", "cpi", "move-item", "mi", "remove-item", "ri", "rename-item",
    "rni"))
_PS_ITEM_CHANGERS = frozenset((
    "remove-item", "ri", "rm", "rmdir", "rd", "del", "erase", "move-item", "mi", "mv", "move",
    "copy-item", "cpi", "cp", "copy", "rename-item", "rni", "ren", "clear-content", "clc"))
_CODE_PROGRAMS = frozenset(("node", "deno", "bun", "perl", "ruby", "php"))
_STDIN_SHELLS = frozenset(("bash", "sh", "zsh"))
_PS_NET_WRITE_RE = re.compile(
    r"\]\s*::\s*(?:Write|Append|Delete|Move|Copy|Create|Replace|Open)\w*\s*\(|"
    r"\.(?:Delete|MoveTo|CopyTo)\s*\(", re.I)
_CODE_WRITE_RE = re.compile(
    r"\bopen\s*\(.{0,300}?,\s*(?:mode\s*=\s*)?['\"][rbt]{0,2}[wax+][bt+]{0,2}['\"]|"
    r"\.open\s*\(\s*(?:mode\s*=\s*)?['\"][rbt]{0,2}[wax+]|"
    r"(?<!stdout)(?<!stderr)\.write(?:_text|_bytes|lines)?\s*\(|"
    r"\bjson\.dump\s*\(|\bos\.(?:replace|renames?|remove|unlink|truncate|link|symlink|open)\b|"
    r"\.(?:unlink|rename|touch|symlink_to|hardlink_to)\s*\(|"
    r"\bshutil\.(?:copy\w*|move|rmtree)\b|"
    r"\b(?:writeFile|appendFile|unlink|rename|copyFile|truncate|createWriteStream)(?:Sync)?\s*\(",
    re.S)
_CODE_PATH_RE = re.compile(
    r"([^'\"`\n]*(?:mcp-owner-grants|mcp-read-allowlist)\.json)['\"`]", re.I)
_CODE_RUNS_SCRIPT_RE = re.compile(
    r"mcp-owner-grants(?:\.py)?\b.*?(?:['\"\s](?:add|remove|--migrate)['\"\s]|"
    r"\b(?:cmd_add|cmd_remove|cmd_migrate|main)\s*\()", re.S)
_PATH_ROOT_RE = re.compile(r"[/\\~$.%]|[A-Za-z]:")


def _owner_split(value):
    """(folder, last part) of a path word, lower case and with forward slashes; the last part
    without what Windows ignores there (a trailing dot or space, a `:stream`). ("", "") for a
    sentence: a value with a space counts as a path only when it starts like one."""
    v = value.strip().strip("'\"")
    if "\n" in v or (" " in v and not _PATH_ROOT_RE.match(v)):
        return "", ""
    folder, _sep, base = posixpath.normpath(v.replace("\\", "/").lower()).rpartition("/")
    base = re.sub(r"^[a-z]:", "", base).split(":", 1)[0].rstrip(". ")
    return folder, base


def _in_live_dir(folder):
    return folder.rpartition("/")[2] == OWNER_LIVE_DIR


def owner_file(value, base=None):
    """True when `value` names one of the two live files: mcp-owner-grants.json in any folder, or
    mcp-read-allowlist.json in a folder named .claude. A relative path is resolved against `base`;
    a wildcard counts when it spells the name's start, or when the live file it would reach is in
    the .claude folder it names."""
    folder, name = _owner_split(value)
    if not name:
        return False
    if name == OWNER_GRANTS_FILE:
        return True
    wild = any(c in name for c in "*?[")
    if name != READ_ALLOWLIST_FILE and not wild:
        return False
    if not _in_live_dir(folder):
        whole = hooklib.join_path(base, value.strip().strip("'\""))
        folder = _owner_split(whole)[0] if whole else folder
    if not wild:
        return _in_live_dir(folder)
    for target in (OWNER_GRANTS_FILE, READ_ALLOWLIST_FILE):
        if not fnmatch.fnmatchcase(target, name):
            continue
        if name.startswith(("mcp-o", "mcp-r")):
            if target == OWNER_GRANTS_FILE or _in_live_dir(folder):
                return True
        elif _in_live_dir(folder) and _holds(folder, target):
            return True
    return False


def _holds(folder, name):
    """True when the folder (a shell spelling) holds `name` on disk."""
    folder = hooklib.native_path(os.path.expanduser(folder.replace("$home", "~")))
    return os.path.lexists(os.path.join(folder, name))


def _word_values(word, cmd):
    """The path spellings one shell word can hold: itself with the command's known variables
    put in, the value after `=` (of=x, --out=x) or a PowerShell `-Name:`, and a comma list's parts."""
    v = hooklib.expand_vars(word.value, cmd.vars) or ""
    out = [v]
    if "=" in v:
        out.append(v.partition("=")[2])
    if v.startswith("-") and ":" in v:
        out.append(v.partition(":")[2])
    if "," in v:
        out.extend(v.split(","))
    return out


def _names_owner_file(words, cmd, tainted=()):
    for w in words:
        if w.value.strip("\"'").replace("{", "").replace("}", "").lower() in tainted:
            return True
        if any(owner_file(v, cmd.dir) for v in _word_values(w, cmd)):
            return True
    return False


def _program(word):
    name = _basename(word.value)
    return name[:-4] if name.endswith(".exe") else name


def _is_live_dir(word, cmd):
    """True when the word names a folder called .claude (resolved against the command's folder)."""
    for v in _word_values(word, cmd):
        folder, name = _owner_split(v)
        if name == OWNER_LIVE_DIR:
            return True
        whole = hooklib.join_path(cmd.dir, v) if v in (".", "./", "") and v else None
        if whole and _owner_split(whole)[1] == OWNER_LIVE_DIR:
            return True
    return False


def _reaches_live_dir(words, cmd):
    """A mover's words put (or find) one of the two names in a folder called .claude."""
    live = [w for w in words if _is_live_dir(w, cmd)]
    if not live:
        return False
    for w in words:
        for v in _word_values(w, cmd):
            folder, name = _owner_split(v)
            if name in (OWNER_GRANTS_FILE, READ_ALLOWLIST_FILE):
                return True
            if any(c in name for c in "*?["):
                src = hooklib.join_path(cmd.dir, folder or ".")
                for target in (OWNER_GRANTS_FILE, READ_ALLOWLIST_FILE):
                    if fnmatch.fnmatchcase(target, name) and src and _holds(src, target):
                        return True
    return False


def _reader(name, args):
    """True when this program, with these argument words, only reads its operands."""
    if name not in _OWNER_READERS:
        return False
    values = [a.value for a in args]
    if name == "sed":
        return not sed_in_place(args)[0]
    if name in ("awk", "gawk"):
        return "inplace" not in values
    if name == "sort":
        return not any(v.startswith(("-o", "--output")) for v in values)
    if name == "find":
        return not any(v in _FIND_ACTIONS for v in values)
    if name == "git":
        return not any(v in _GIT_FILE_SUBS or v.startswith("--output") for v in values)
    return True


def _runs_owner_script(words):
    """mcp-owner-grants.py followed by add, remove or --migrate, in one command's words."""
    flat = []
    for w in words:
        flat.extend(x.strip("'\"") for x in w.value.split(",") if x)
    for i, v in enumerate(flat):
        _folder, name = _owner_split(v)
        if name == OWNER_GRANTS_SCRIPT or (
                "*" in name and name.startswith("mcp-o")
                and fnmatch.fnmatchcase(OWNER_GRANTS_SCRIPT, name)):
            if any(a in _OWNER_ACTIONS or a.startswith("--migrate=") for a in flat[i + 1:]):
                return True
    return False


def _code_changes_owner_file(code):
    """Inline code that names a live file and has a write in it, or that runs the script's add /
    remove / migrate."""
    if _code_names_live(code) and _CODE_WRITE_RE.search(code):
        return True
    return "mcp-owner-grants" in code.lower() and _CODE_RUNS_SCRIPT_RE.search(code) is not None


def _inline_code(name, args):
    """The program text an interpreter is given on its command line, or None."""
    if _PY_PROGRAM_NAME_RE.match(name):
        stop, j, _warns = _python_options(args)
        return " ".join(a.value for a in args[j:]) if stop == "c" else None
    if name in _CODE_PROGRAMS and any(a.value.startswith("-") and a.value.lstrip("-")[:1] in "epr"
                                      for a in args):
        return " ".join(a.value for a in args)
    return None


def _statement_changes(cmd, start, end, prefix, tool, tainted, piped, depth):
    """One statement (cmd.words[start:end]) changes a live file. `prefix`: the words before it
    (xargs and other wrappers); `piped`: an earlier member of its pipeline names a live file."""
    words = cmd.words[start:end]
    name, args = _program(words[0]), words[1:]
    reads = _reader(name, args)
    if not reads and name != "git" and _runs_owner_script(words):
        return True
    code = _inline_code(name, args)
    if code is not None and _code_changes_owner_file(code):
        return True
    inner = _inline_script(words) if depth < 2 else None
    if inner:
        shell = "PowerShell" if name.startswith(("powershell", "pwsh", "iex", "invoke-expression")) \
            else tool
        if owner_change(inner, cmd.dir, shell, depth + 1):
            return True
    if piped:
        if any(w.value.lower() == "xargs" for w in prefix) and not reads:
            return True
        if tool == "PowerShell" and name in _PS_ITEM_CHANGERS:
            return True
    if reads or name == "[[" or any(w.value == "[[" for w in prefix):
        return False
    if name in _OWNER_MOVERS and _reaches_live_dir(args, cmd):
        return True
    if not _names_owner_file(args, cmd, tainted):
        return False
    # bash -c and its like were judged by what they run; python given a script and the file's path
    # may only read.
    return inner is None and not _PY_PROGRAM_NAME_RE.match(name)


def owner_change(command, cwd=None, tool=None, depth=0):
    """True when this shell command changes one of the two live files or runs the script that
    does (the card's predicate; what it cannot see is listed above)."""
    cmds = hooklib.split_commands(command, cwd, tool)
    ps = tool == "PowerShell"
    if ps and _PS_NET_WRITE_RE.search(command) and _code_names_live(command):
        return True
    tainted, piped, outer = set(), False, None
    for cmd in cmds:
        if cmd.sep_before != "|":
            piped = False
        for op, word in cmd.redirects:
            if op in _WRITE_REDIRECTS and word is not None \
                    and _names_owner_file([word], cmd, tainted):
                return True
        w = cmd.words
        if w and w[0].value.lower() == "for" and len(w) > 2 and _names_owner_file(w[3:], cmd):
            tainted.add("$" + w[1].value.lower())
        if ps and len(w) == 3 and w[0].value.startswith("$") and w[1].value == "=" \
                and _names_owner_file(w[2:], cmd):
            tainted.add(w[0].value.lower())
        first = hooklib.effective_start(cmd)
        starts = hooklib.ps_statement_starts(cmd) if ps else ([] if first is None else [first])
        for s in starts:
            if ps and s + 1 < len(w) and w[s + 1].value in hooklib.PS_ASSIGN_OPS:
                continue                # `$x = ...`: what it runs starts after the operator
            end = hooklib.ps_statement_end(cmd, s) if ps else len(w)
            if _statement_changes(cmd, s, end, w[:s], tool, tainted, piped, depth):
                return True
        # PowerShell: Set-Content (Join-Path $HOME '.claude/...') -- the path is in the parentheses.
        named = _names_owner_file(w, cmd, tainted)
        if ps and named and outer is not None and cmd.sep_before == "(":
            return True
        outer = None
        if ps and first is not None and cmd.sep_after == "(":
            prog = _program(w[first])
            if re.fullmatch(r"[a-z]+-?[a-z]+", prog) and not _reader(prog, w[first + 1:]):
                outer = prog
        if cmd.sep_before == "|" and python_program_on_stdin(cmd) \
                and _code_changes_owner_file(command):
            return True
        piped = piped or named
    if not ps and "<<" in command:
        for cmd, _word, body in heredoc_owners(command, cmds):
            name = hooklib.command_name(cmd) or ""
            if python_program_on_stdin(cmd) or name in _CODE_PROGRAMS:
                if _code_changes_owner_file(body):
                    return True
            elif name in _STDIN_SHELLS and depth < 2 and owner_change(body, cmd.dir, tool, depth + 1):
                return True
    return False


def _code_names_live(text):
    """Code holds a quoted path to a live file. A sentence that mentions one is not a path, and
    neither is the read list in a folder that is not .claude; the read list's bare name counts
    when the code names .claude too (os.path.join(home, '.claude', name))."""
    for m in _CODE_PATH_RE.finditer(text):
        folder, name = _owner_split(m.group(1))
        if name == OWNER_GRANTS_FILE or (name == READ_ALLOWLIST_FILE and (
                _in_live_dir(folder) or (not folder and OWNER_LIVE_DIR in text.lower()))):
            return True
    return False


def card_owner_grants(ctx):
    """An agent's shell command that changes the user's grants file or the live read list, or
    runs mcp-owner-grants.py add / remove / --migrate. Not a sandbox: see the known gaps above."""
    low = ctx.command.lower()
    here = ctx.cwd.replace("\\", "/").rstrip("/").lower()
    if "mcp" not in low and OWNER_LIVE_DIR not in low and not _in_live_dir(here):
        return None
    return OWNER_GRANTS_MESSAGE if owner_change(ctx.command, ctx.cwd, ctx.tool) else None


# The app's terminal tool types into a shell tab. Its input's field names are not recorded
# anywhere this repo can check, so every text in it is judged as a command, in both shells.
TERMINAL_TOOLS = ("mcp__terminal__run_in_terminal",)


def terminal_texts(tool_input):
    """Every text in a terminal tool's input: a string, or a list of strings joined by spaces."""
    out = []
    if isinstance(tool_input, dict):
        for v in tool_input.values():
            if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
                v = " ".join(v)
            if isinstance(v, str) and v.strip():
                out.append(v)
    return out


def evaluate_terminal(tool_input, cwd="", modes=None, raise_card=None):
    """[Verdict] for a terminal tool call: the first text and shell that hits a TERMINAL_CARDS
    card decides (one call is one verdict)."""
    for text in terminal_texts(tool_input):
        for shell in SHELL_TOOLS:
            got = evaluate(Ctx(shell, text, cwd=cwd), modes=modes, raise_card=raise_card,
                           cards=TERMINAL_CARDS)
            if got:
                return got
    return []


TERMINAL_CARDS = [
    ("owner-grants", card_owner_grants, "deny"),
]


# --------------------------------------------------------------------------- #
# idle-wait (deny): a helper looping on placeholder calls while its own background command
# runs. One project 2026-12-05: one lean-builder made 1,101 `echo waiting` calls during
# a 31-minute background test run, each re-reading about 400K of context (13.1% of that day's
# usage). Measured on CLI 2.1.336 (a desktop, 2026-12-06):
#   - the payload of a helper's call carries `agent_id` (absent on the main thread) and the
#     PARENT's transcript_path; the helper's own file is <session>/subagents/agent-<id>.jsonl,
#     or one folder deeper for a workflow agent (the CLI's own path function).
#   - a background launch's result names the task and says what happens to the notice:
#     "You will be notified when it completes" when it survives the helper's final response,
#     "...it is terminated when you give your final response..." when it does not (a
#     synchronous helper's command). Only the first kind may be told to end its turn.
#   - the notice is a <task-notification> naming the launch's tool-use-id, delivered as a
#     queued_command attachment, a queue-operation, or a user message that may start with a
#     "[SYSTEM NOTIFICATION" banner (so hooklib.task_notifications, which needs the text to
#     start with the tag, misses that carrier; the card reads the blocks itself).
#   - of 42 helpers (2.1.326-2.1.336) that ended their turn before their notice, the 41 not
#     stopped by their parent were woken by it; in one pair the notice was held 5 minutes,
#     until the parent's own turn ended, so the message says it can arrive late.
# --------------------------------------------------------------------------- #

IDLE_WAIT_MESSAGE = (
    "idle-wait: this is a second placeholder call in a row (an echo, a sleep or the like) "
    "while your background command is still running, and each one re-reads your whole "
    "context. End your turn now: the command's completion notice will wake you and you carry "
    "on from there (it can arrive a while after the command ends, once the session that "
    "started you ends its own turn). If you have other work that does not need that result, "
    "do it instead.")
IDLE_WAIT_READ_LIMIT = 256 * 1024 * 1024    # a bigger helper transcript is not read (fail open)

# The CLI's own launch sentence starts a line of a shell call's result: "Command running in
# background with ID: X", "Command did not complete within its 120s timeout and was moved to the
# background (ID: X)" (after any output the command printed first), "Command was moved to the
# background (ID: X)", "Command was manually backgrounded by user with ID: X". The moved forms
# come from calls made WITHOUT run_in_background (about 500 in the corpus), so the flag is not
# the test; the producer and the line start are. Over every transcript to 2026-12-06 this keeps
# all 5,526 real launches and drops the 9 quotes (a Read of saved output, printed transcripts).
_IW_LAUNCH_RE = re.compile(r"^(?:Command running in background with ID: |Command [^\n]*?was moved "
                           r"to the background \(ID: |Command was manually backgrounded by user "
                           r"with ID: )([A-Za-z0-9_-]+)", re.M)
_IW_WAKES = "You will be notified when it completes"
_IW_REAPED = "terminated when you give your final response"
_IW_TASK_RE = re.compile(r"<task-id>\s*([^<\s]+)\s*</task-id>")
_IW_STOP_TOOLS = frozenset(("TaskStop", "KillShell", "KillBash"))
# A stop's own result when it worked: {"message":"Successfully stopped task: X (...)"} (TaskStop,
# 2.1.336) or "Successfully killed shell: X" (the older KillShell). A failed stop is an is_error
# result ("<tool_use_error>Task X is not running ...", a permission denial).
_IW_STOPPED_RE = re.compile(r"\bsuccessfully (?:stopped|killed)\b", re.I)
_IW_AGENT_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_IW_ECHO = frozenset(("echo", "printf", "write-host", "write-output"))
_IW_NOOP = frozenset((":", "true"))
_IW_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?\Z")
_IW_SLEEP_ARG_RE = re.compile(r"\d+(?:\.\d+)?[smhd]?\Z")
_IW_PS_SLEEP_OPTS = frozenset(("-seconds", "-s", "-milliseconds", "-m", "-duration"))
_IW_NULL_SINKS = frozenset(("/dev/null", "nul", "$null"))
_IW_EXPANDS = frozenset("*?[]{}~")


def _iw_plain(word):
    """A literal word: nothing the shell expands, substitutes or reads."""
    if "$" in word.raw or "`" in word.raw:
        return False
    return word.quoted or not (_IW_EXPANDS & set(word.raw))


def _iw_redirect_ok(op, target):
    """Output thrown away (`>nul`, `2>/dev/null`, `*> $null`) or an fd duplicated (`2>&1`)."""
    if target is None:
        return False
    value = target.value.strip().lower()
    if op in (">&", "<&"):
        return value.isdigit() or value == "-"
    return op in (">", ">>", "&>", "&>>", ">|") and value in _IW_NULL_SINKS


def _iw_simple(cmd):
    """One simple command that only waits or prints fixed words."""
    if cmd.nested or cmd.assigns or not cmd.words or cmd.sep_after == "&":
        return False
    if not all(_iw_redirect_ok(op, target) for op, target in cmd.redirects):
        return False
    first = cmd.words[0]
    if first.quoted:
        return False
    name = first.value.lower()
    args = cmd.words[1:]
    if name in _IW_ECHO or name in _IW_NOOP:
        return all(_iw_plain(w) for w in args)
    if name == "out-null":
        return not args
    if name == "sleep" and all(_IW_SLEEP_ARG_RE.match(w.value) for w in args) and args:
        return True                                  # bash sleep 30, sleep 1.5m
    if name in ("start-sleep", "sleep"):             # PowerShell: Start-Sleep -Seconds 30
        nums = [w for w in args if _IW_NUMBER_RE.match(w.value)]
        return bool(nums) and all(_IW_NUMBER_RE.match(w.value)
                                  or w.value.lower() in _IW_PS_SLEEP_OPTS for w in args)
    if name == "timeout":                            # Windows: timeout /t 30 /nobreak
        vals = [w.value.lower() for w in args]
        return (len(vals) >= 2 and vals[0] in ("/t", "-t") and bool(_IW_NUMBER_RE.match(vals[1]))
                and all(v in ("/nobreak", "-nobreak") for v in vals[2:]))
    return False


def is_placeholder(command, tool):
    """True when the WHOLE command only waits or prints fixed words: echo / printf /
    Write-Host / Write-Output of literal words, sleep / Start-Sleep N, true, `:`,
    `timeout /t N`, joined by ; && || or newlines, output at most thrown away. Anything
    that expands a variable, reads or writes a file, or runs another program is real work."""
    if not isinstance(command, str) or not command.strip():
        return False
    cmds = hooklib.split_commands(command, None, tool)
    return bool(cmds) and all(_iw_simple(c) for c in cmds)


def _iw_carrier_texts(event):
    """The texts that DELIVER a notice: a queue-operation, a queued_command attachment, a user
    message's own text. Never a tool_result or a tool_use input (that text is data)."""
    typ = event.get("type")
    if typ == "queue-operation":
        text = event.get("content")
        return [text] if isinstance(text, str) else []
    if typ == "attachment":
        att = event.get("attachment")
        if isinstance(att, dict) and att.get("type") == "queued_command":
            text = att.get("prompt")
            return [text] if isinstance(text, str) else []
        return []
    if typ == "user":
        msg = event.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, str):
            return [content]
        if isinstance(content, list):
            return [b.get("text") for b in content if isinstance(b, dict)
                    and b.get("type") == "text" and isinstance(b.get("text"), str)]
    return []


def _iw_stop_target(inp):
    """The one task id a stop call names (TaskStop's task_id, the older KillShell's shell_id)."""
    for key in ("task_id", "shell_id"):
        value = inp.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _iw_stop_succeeded(result, text):
    """The stop's own result says the task ended: not an error, and the CLI's success words."""
    return result.get("is_error") is not True and bool(_IW_STOPPED_RE.search(text))


class IdleWaitState(object):
    """A helper's own transcript at one moment: its tool calls in order, and the background
    commands it launched whose result promised a wake-up notice that has not come yet.
    Fed one parsed event at a time, by the live card and by the incident replay alike."""

    def __init__(self):
        self.calls = []             # [(tool_use_id, tool name, command or None, background)]
        self.index = {}             # tool_use_id -> position in calls
        self.waiting = {}           # launch tool_use_id -> task id
        self.ended = set()          # tool_use_ids a notice closed
        self.ended_tasks = set()    # task ids a notice or a successful stop closed
        self.stops = {}             # stop call's tool_use_id -> the task id it asked to stop

    def _stopped(self, task):
        """A stop's result confirmed it: end the wait on exactly that task id."""
        self.ended_tasks.add(task)
        for launch, waiting_task in list(self.waiting.items()):
            if waiting_task == task:
                del self.waiting[launch]

    def feed(self, event):
        if not isinstance(event, dict):
            return
        if event.get("type") == "assistant":
            for tu in hooklib.tool_uses(event):
                tid, name = tu.get("id"), tu.get("name")
                inp = tu.get("input") if isinstance(tu.get("input"), dict) else {}
                if not isinstance(tid, str) or tid in self.index:
                    continue
                command = inp.get("command") if name in SHELL_TOOLS else None
                self.index[tid] = len(self.calls)
                self.calls.append((tid, name, command if isinstance(command, str) else None,
                                   inp.get("run_in_background") is True))
                if name in _IW_STOP_TOOLS:
                    task = _iw_stop_target(inp)
                    if task:
                        self.stops[tid] = task
            return
        if event.get("type") == "user":
            for tr in hooklib.tool_results(event):
                tuid = tr.get("tool_use_id")
                text = hooklib.result_text(tr)
                if isinstance(tuid, str) and tuid in self.stops:
                    task = self.stops.pop(tuid)
                    if _iw_stop_succeeded(tr, text):
                        self._stopped(task)
                    continue
                pos = self.index.get(tuid) if isinstance(tuid, str) else None
                if pos is None or self.calls[pos][1] not in SHELL_TOOLS:
                    continue
                m = _IW_LAUNCH_RE.search(text)
                if (m and isinstance(tuid, str) and _IW_WAKES in text and _IW_REAPED not in text
                        and tuid not in self.ended and m.group(1) not in self.ended_tasks):
                    self.waiting[tuid] = m.group(1)
        for text in _iw_carrier_texts(event):
            if "<task-notification>" not in text:
                continue
            for block in hooklib._NOTE_BLOCK_RE.findall(text):
                t = hooklib._NOTE_TID_RE.search(block)
                k = _IW_TASK_RE.search(block)
                if t:
                    self.ended.add(t.group(1))
                    self.waiting.pop(t.group(1), None)
                if k:
                    self.ended_tasks.add(k.group(1))
                    for launch, task in list(self.waiting.items()):
                        if task == k.group(1):
                            del self.waiting[launch]

    def previous_call(self, tool_use_id):
        """The call before this one: the one before it in the transcript when it is already
        written there, else the last call written."""
        pos = self.index.get(tool_use_id) if tool_use_id else None
        if pos is None:
            pos = len(self.calls)
        return self.calls[pos - 1] if pos > 0 else None

    def verdict(self, command, tool, tool_use_id, background=False):
        """A Hit when this call is a placeholder, the call before it was one too, and a
        background command that will wake this helper is still running; else None."""
        if background or not self.waiting or not is_placeholder(command, tool):
            return None
        prev = self.previous_call(tool_use_id)
        if prev is None:
            return None
        _tid, name, pcmd, pbg = prev
        if name not in SHELL_TOOLS or pbg or not is_placeholder(pcmd, name):
            return None
        return Hit(IDLE_WAIT_MESSAGE, reason="placeholder-repeat")


def helper_transcript(transcript_path, agent_id):
    """The helper's own transcript: <parent minus .jsonl>/subagents/agent-<id>.jsonl, or the
    same name one or more folders deeper (a workflow agent); the path itself when a CLI hands
    the helper's own file; None when it is not there."""
    if not transcript_path or not agent_id or not _IW_AGENT_ID_RE.match(agent_id):
        return None
    name = "agent-%s.jsonl" % agent_id
    if os.path.basename(transcript_path) == name and os.path.isfile(transcript_path):
        return transcript_path
    sub = os.path.join(os.path.splitext(transcript_path)[0], "subagents")
    direct = os.path.join(sub, name)
    if os.path.isfile(direct):
        return direct
    for root, _dirs, files in os.walk(sub):
        if name in files:
            return os.path.join(root, name)
    return None


def read_idle_wait_state(path):
    """IdleWaitState over every complete line of the helper's transcript. API request copies
    (`api-request*` lines, most of the file's bytes) are skipped unparsed: they deliver
    nothing and add no call."""
    state = IdleWaitState()
    for line, _end in hooklib.iter_complete_lines(path):
        if line.startswith(b'{"type":"api-request'):
            continue
        if (b'"tool_use"' not in line and b'"tool_result"' not in line
                and b"<task-notification>" not in line):
            continue
        state.feed(hooklib.parse_event(line))
    return state


def idle_wait_replay(events):
    """[(tool_use_id, command, fired)] for every shell call in a helper transcript's events,
    each judged by the live card's own state and verdict as the call is written."""
    state = IdleWaitState()
    out = []
    for event in events:
        state.feed(event)
        if not isinstance(event, dict) or event.get("type") != "assistant":
            continue
        for tu in hooklib.tool_uses(event):
            if tu.get("name") not in SHELL_TOOLS:
                continue
            inp = tu.get("input") if isinstance(tu.get("input"), dict) else {}
            hit = state.verdict(inp.get("command"), tu.get("name"), tu.get("id"),
                                inp.get("run_in_background") is True)
            out.append((tu.get("id"), inp.get("command"), hit is not None))
    return out


def card_idle_wait(ctx):
    """A helper's placeholder call right after another one while its own background command
    that will wake it is still running. The main thread and a lone echo or sleep pass."""
    if not ctx.agent_id or ctx.tool not in SHELL_TOOLS or ctx.background:
        return None
    if not is_placeholder(ctx.command, ctx.tool):
        return None
    path = helper_transcript(ctx.transcript_path, ctx.agent_id)
    if path is None or os.path.getsize(path) > IDLE_WAIT_READ_LIMIT:
        return None
    return read_idle_wait_state(path).verdict(ctx.command, ctx.tool, ctx.tool_use_id,
                                              ctx.background)


# --------------------------------------------------------------------------- #
# The registry: (card_id, fn, mode) in evaluation order. The first deny wins.
# --------------------------------------------------------------------------- #

CARDS = [
    ("git-central", card_git_central, "deny"),
    ("bare-python3", card_bare_python3, "deny"),
    ("command-length", card_command_length, "deny"),
    ("worktree-identity", card_worktree_identity, "deny"),
    ("env-bypass", card_env_bypass, "deny"),
    ("codex-direct", card_codex_direct, "deny"),
    # deny at ship (queue item 2026-10-30): its predicate is netlify-cli's own config lookup,
    # read from the source, not a heuristic awaiting replay evidence, and no transcript result
    # can show the harm (only a served-bytes comparison saw it). A deny costs nothing a warn
    # would save: a draft deploy is untouched, and the same deploy from the config's folder runs.
    ("netlify-prod-config", card_netlify_prod_config, "deny"),
    # deny at ship (2026-12-06, the user's approval of the usage review's fixes): it blocks
    # only a placeholder (no work is lost) and needs three measured facts at once, so it is not
    # a text heuristic awaiting replay evidence. Its replay is tests/test-idle-wait-card.py's
    # acceptance run over the incident transcript and the corpus of helper transcripts.
    ("idle-wait", card_idle_wait, "deny"),
    # deny at ship: the user's rule on two named files (the user's grants and the live read list
    # are theirs to change), not a heuristic awaiting replay evidence. Reading them is untouched.
    ("owner-grants", card_owner_grants, "deny"),
    ("c-drive-redirect", card_c_drive_redirect, "log"),
    ("grep-i-multi", card_grep_i_multi, "log"),
    ("masked-background-exit", card_masked_background_exit, "log"),
    ("commit-after-check", card_commit_after_check, "log"),
    # warn since 2026-11-03 (a laptop: guard-replay showed the predicted failure in 115 of
    # the 118 fires whose result can show one). deny since 2026-11-11, because a PreToolUse warn
    # reaches the session only with the call's result, after the call ran (a website
    # project 2026-11-10: a warned patch heredoc matched nothing, and the unjoined next line rewrote
    # five live pages). guard-replay that day over that laptop's corpus (67,548 shell calls):
    # 292 fires = 156 changed-string, 58 invalid-escape only, 33 syntax-error, 20 invalid-escape
    # + control-byte, 13 control-byte, 12 invalid-escape + changed-string. The 58 invalid-escape
    # only ran the same program (python just warned), so the card no longer fires on them: the
    # deny covers the other 234. Bash only: the card returns None off Bash (_bash_windows).
    ("heredoc-py-escape", card_heredoc_py_escape, "deny"),
    ("heredoc-backtick", card_heredoc_backtick, "log"),
    ("check-ignore-slash", card_check_ignore_slash, "log"),
    ("gui-launch", card_gui_launch, "log"),
    # deny since 2026-12-18 (user-approved B69, docs/antigravity/2026-12-02-audit-harvest/):
    # it rests on the Windows Chromium launch mechanism, not a replay count (the 2026-12-01
    # replay over 150,221 shell calls fired 0 times, so it has no false positive to weigh).
    ("chromium-version-probe", card_chromium_version_probe, "deny"),
    # A desktop through 2026-12-09: 34 of 79 fires readable, 32 unintended strips
    # (0.94, above the 0.8 bar). Two used sed -i 's/\r$//' to strip CRs on purpose.
    ("sed-i-crlf", card_sed_i_crlf, "deny"),
    # deny since 2026-11-01 (UPGRADE-QUEUE 2026-10-17: no form of such a command can work, so a
    # deny carrying the `C:/...` form costs nothing a warn would save): the replay over
    # a desktop's corpus fired 40 times in 106,307 shell calls, every one a native program
    # handed a /c/ path (27 with the not-found error in the result; the rest hid it behind
    # 2>/dev/null, a background launch or an earlier crash, or were this build's own probes).
    # Since the fix-forward of Codex 20261101-121821-bd87e3 it denies only a known filesystem
    # operand (or a ~ / $HOME / $PWD argument); the rest is msys-drive-path-hint's.
    ("msys-drive-path", card_msys_drive_path, "deny"),
    # log; designed mode warn (a hint never blocks a /c/ the prefix may keep literal on purpose).
    ("msys-drive-path-hint", card_msys_drive_path_hint, "log"),
    ("command-length-band", card_command_length_band, "log"),
    ("no-verify", card_no_verify, "log"),
    # deny since 2026-12-18 (user-approved B68, docs/antigravity/2026-12-02-audit-harvest/):
    # git's own staged diff decides it, not a text heuristic; backticked mentions and setext
    # headings stay silent.
    ("conflict-marker-commit", card_conflict_marker_commit, "deny"),
    # Git itself matches the old rules. This is a measured overwrite, not a text heuristic.
    ("ignored-add-commit", card_ignored_add_commit, "deny"),
    ("ps-tilde", card_ps_tilde, "log"),
    # The commit responsibility record (design revision 4), at its designed modes for Bash
    # since 2026-10-29: guard-replay --rewrite-check found zero false rewrites over both
    # machines' corpora. PowerShell stays `log` through TOOL_MODES below.
    ("session-trailer-explicit", card_session_trailer_explicit, "deny"),
    ("session-trailer", card_session_trailer, "rewrite"),
]

# {card_id: {tool: mode}}: a card's mode for one shell tool, over its registry mode. Neither
# machine's corpus holds a PowerShell commit for the oracle to certify, so the user armed
# the trailer cards for Bash only (2026-10-29, on a desktop); on PowerShell they still run and
# log their event, so its evidence keeps accruing.
TOOL_MODES = {
    "session-trailer-explicit": {"PowerShell": "log"},
    "session-trailer": {"PowerShell": "log"},
}

# Retired log cards (user's yes, 2026-12-18, antigravity/research-2026-12-17/LANDING.md picks 1
# and 2). No hook runs them and they write no rule event; only a caller passing
# cards=RETIRED_CARDS to evaluate() does (the tests, to keep the machinery proven).
#   inline-py-encoding: log since the Task 11 review (2026-09-28: the rewrite broke a bash array
#     assignment, B1; made stdin decode as strict UTF-8, B2; was never length-checked, B3), and
#     47% of a desktop's rule-event lines by 2026-12-17. Its rewrite stays for a redesign.
#   open-write-inline: 1,578 replay fires, about 96% harmless; open-write-crash-hint.py catches
#     the real ones after the traceback through open_write_matches(), which stays.
# str-replace-inline (B73, 2026-12-02) was removed whole: 512 log lines, never a block.
RETIRED_CARDS = [
    ("inline-py-encoding", card_inline_py_encoding, "log"),
    ("open-write-inline", card_open_write_inline, "log"),
]


# --------------------------------------------------------------------------- #
# The Edit card (edit-guard.py): the trailing-whitespace join
# --------------------------------------------------------------------------- #

EDIT_TOOLS = ("Edit", "MultiEdit")
WRITE_TOOLS = ("Write",)
# Every tool edit-guard.py judges; its MATCHER names exactly these (tests/test-edit-guard.py).
EDIT_GUARD_TOOLS = EDIT_TOOLS + WRITE_TOOLS
EDIT_JOIN_MESSAGE = (
    "The Edit tool strips trailing whitespace from new_string in non-markdown files; this "
    "edit would join the next word -- end both strings on the next word.")
_TRAILING_RUN_RE = re.compile(r"[ \t]+$")


class EditCtx(object):
    """One Edit / MultiEdit / Write call. edits: [(old_string, new_string, replace_all)] in
    order (empty for a Write). content: a Write's whole new file text (None otherwise).
    file_text: the file before the call (the replay passes the result's originalFile); when
    None it is read from file_path, and a file that cannot be read is None."""

    def __init__(self, tool, file_path, edits, file_text=None, cwd="", content=None):
        self.tool = tool or ""
        self.file_path = file_path or ""
        self.edits = list(edits or [])
        self.cwd = cwd or ""
        self.content = content
        self._text = file_text
        self._read = file_text is not None

    def text(self):
        if not self._read:
            self._read = True
            try:
                with open(self.file_path, encoding="utf-8", errors="replace", newline="") as fh:
                    self._text = fh.read()
            except (OSError, ValueError, TypeError):
                self._text = None
        return self._text

    @classmethod
    def from_tool_input(cls, tool, tool_input, cwd="", file_text=None):
        """EditCtx from an Edit / MultiEdit / Write tool_input, or None when it is not one
        (a Write without string content is not one)."""
        if tool not in EDIT_GUARD_TOOLS or not isinstance(tool_input, dict):
            return None
        path = tool_input.get("file_path")
        if not isinstance(path, str) or not path:
            return None
        if tool in WRITE_TOOLS:
            content = tool_input.get("content")
            if not isinstance(content, str):
                return None
            return cls(tool, path, [], file_text=file_text, cwd=cwd, content=content)
        if tool == "MultiEdit":
            raw = tool_input.get("edits")
            items = raw if isinstance(raw, list) else []
        else:
            items = [tool_input]
        edits = []
        for e in items:
            if isinstance(e, dict):
                edits.append((e.get("old_string"), e.get("new_string"), e.get("replace_all") is True))
        return cls(tool, path, edits, file_text=file_text, cwd=cwd)


def edit_join_detail(path, text, edits):
    """(index, text_at_that_edit, match_end) for the first edit that would join the next
    word, or None.

    The text is read as the tool reads it, CRLF as LF (measured 2026-11-19). For a path not
    ending .md/.mdx: old_string ends in a run of spaces/tabs, new_string does not end in
    that same run, and the character right after the match is neither a line end nor
    end-of-file. With an empty new_string the character before the match must also be
    neither whitespace nor the start of a line or file, and the one after it not whitespace
    (a plain deletion joins only when it took the space before the word). Edits are judged
    in order against the text as the previous ones leave it; a missing or ambiguous match
    (the tool itself would fail) stops there. text_at_that_edit is that LF text."""
    if text is None or str(path).lower().endswith((".md", ".mdx")):
        return None
    cur = text.replace("\r\n", "\n")
    for i, (old, new, replace_all) in enumerate(edits):
        if not isinstance(old, str) or not isinstance(new, str) or not old:
            return None
        count = cur.count(old)
        if count == 0 or (count > 1 and not replace_all):
            return None
        m = _TRAILING_RUN_RE.search(old)
        # An empty new_string is a plain deletion: there is no trailing run for the tool to
        # strip, and a mid-line deletion keeps its line (measured 2026-11-12, edit-tail-join),
        # so "public static void" with old 'static ' -> '' is "public void", not a join. It
        # joins only when the match also took the whitespace BEFORE it: old ' static ' -> ''
        # gives "publicvoid". So with an empty new_string the match must sit between a
        # character that is not whitespace (nor the start of a line or file) and one that
        # is not whitespace (nor a line end or the end of the file).
        # Known gap: the hook gets new_string already trimmed, so a whitespace-only one
        # arrives as '' too: 'x ' -> ' ' reads as a plain deletion, and ' x ' -> ' ' between
        # two words is refused although it joins nothing (rare, and a refusal is visible).
        if m and not new.endswith(m.group(0)):
            at = cur.find(old)
            while at >= 0:
                end = at + len(old)
                if end < len(cur) and cur[end] not in "\r\n" and (new or (
                        at > 0 and cur[at - 1] not in " \t\r\n" and cur[end] not in " \t")):
                    return i, cur, end
                if not replace_all:
                    break
                at = cur.find(old, end)
        cur = cur.replace(old, new) if replace_all else cur.replace(old, new, 1)
    return None


def edit_join_index(path, text, edits):
    """Index of the first edit that would join the next word, or None."""
    detail = edit_join_detail(path, text, edits)
    return None if detail is None else detail[0]


def card_edit_trailing_join(ctx):
    """An Edit/MultiEdit whose trimmed new_string would join the next word. Edit-only by
    decision: a Write has no old_string, so nothing can join, and its file is never read."""
    if ctx.tool not in EDIT_TOOLS:
        return None
    if edit_join_index(ctx.file_path, ctx.text(), ctx.edits) is None:
        return None
    return EDIT_JOIN_MESSAGE


# --------------------------------------------------------------------------- #
# The Edit card (edit-guard.py): an empty new_string that removes a line's tail
# --------------------------------------------------------------------------- #
# A website project 2026-11-12: closing a docket row, an Edit with new_string "" removed a trailing
# sentence. Given an empty new_string and an old_string that does not end in a line break,
# the Edit tool also deletes the line break after the match -- which is what makes a
# whole-line removal clean -- so a match that starts MID-line joined the next row onto it
# (#464 and #465 became one physical line, #465 lost its row head) while every
# string-presence check still passed. File-proven: in a three-line LF file, old_string
# " REMOVE-ME-TAIL" at the end of line 1 left b'- row one keeps this.- row two starts
# here\n...'; the same removal in the middle of a line kept its line. Any file type: the
# deletion is not the markdown-exempt whitespace strip, and the incident was a .md docket.
#
# The tool's rule, measured 2026-11-19 with the real Edit tool (fix-forward of Codex
# 20261119-191828-e5da8b's two P2s; bytes in tests/test-edit-guard.py's docstring): it
# matches old_string against the file read with CRLF as LF (an LF old_string spanning a line
# break matches a CRLF file; the CRLF endings are written back), and with new_string "" it
# replaces old_string + "\n" -- the first, or under replace_all EVERY occurrence of it, and
# then only those: a mid-line occurrence stays -- whenever old_string does not end in "\n"
# and old_string + "\n" occurs; otherwise old_string itself.

EDIT_TAIL_JOIN_MESSAGE = (
    "An Edit with an empty new_string also deletes the line break after old_string, so "
    "removing the end of a line (old_string starts mid-line) joins the next line onto it -- "
    "keep a word in both strings: start old_string on the word before the removed text and "
    "keep that word as new_string.")


def _edit_removes(now, old, new):
    """The string the Edit tool replaces for one item, in LF text: old_string plus the
    line break after it when new_string is empty, old_string does not end in a \\n and
    old_string + \\n occurs; otherwise old_string. One string for the whole item: under
    replace_all the tool replaces every occurrence of THAT string and leaves the others."""
    if new == "" and not old.endswith("\n") and (old + "\n") in now:
        return old + "\n"
    return old


def edit_tail_join_detail(text, edits):
    """(index, text_at_that_edit, match_start) for the first edit whose empty new_string
    removes the tail of a line and so joins the next line onto it, or None.

    The text is read as the tool reads it, CRLF as LF. A hit is an item the tool applies as
    old_string + its line break (_edit_removes) at a match that does not start its line
    (not at position 0, not right after a \\n): a match that starts its line is a
    whole-line removal, which the tool's line-break deletion exists for. Items are judged
    in order against the text as the tool leaves it after the previous ones -- the line
    break an empty replacement takes included -- by edit_join_detail's rules (a missing
    or ambiguous old_string -- the tool itself would fail -- stops there).
    text_at_that_edit is that LF text."""
    if text is None:
        return None
    now = text.replace("\r\n", "\n")
    for i, (old, new, replace_all) in enumerate(edits):
        if not isinstance(old, str) or not isinstance(new, str) or not old:
            return None
        count = now.count(old)
        if count == 0 or (count > 1 and not replace_all):
            return None
        gone = _edit_removes(now, old, new)
        if gone != old:
            at = now.find(gone)
            while at >= 0:
                if at > 0 and now[at - 1] != "\n":
                    return i, now, at
                if not replace_all:
                    break
                at = now.find(gone, at + len(gone))
        now = now.replace(gone, new) if replace_all else now.replace(gone, new, 1)
    return None


def card_edit_tail_join(ctx):
    """An Edit/MultiEdit item whose empty new_string removes the tail of a line, so the
    line break the tool deletes with it joins the next line on. Edit-only: a Write has no
    old_string, so nothing can join, and its file is never read."""
    if ctx.tool not in EDIT_TOOLS:
        return None
    if edit_tail_join_detail(ctx.text(), ctx.edits) is None:
        return None
    return EDIT_TAIL_JOIN_MESSAGE


# --------------------------------------------------------------------------- #
# The Write/Edit card (edit-guard.py): a Playwright route handler that cannot take
# (route, request)
# --------------------------------------------------------------------------- #
# Python Playwright (playwright/_impl/_impl_to_api_mapping.py, wrap_handler; read in 1.58.0,
# the queue item's 1.63.0 the same) calls a route handler as
#     handler(*[route, request][:len(inspect.signature(handler).parameters)])
# so EVERY parameter counts -- defaults, keyword-only ones, *args and **kwargs included.
# Measured with real Chromium 2026-10-18 (each shape behind page.route, then page.goto):
#   (route, root=root), lambda r, body=b:   the Request lands in the default -> Timeout
#   (route, *, root=root)                   TypeError: takes 1 positional argument but 2
#                                           were given -> Timeout
#   (route), (route, request), (route, request, *, root=root), (route, request, root=root),
#   (route, request=None), (route, *args)  all fulfilled
# The queue item listed `(route, *, root=root)` as a SAFE shape; the run above says otherwise,
# so the card fires on it and never recommends it.

PW_ROUTE_SUFFIXES = (".py",)       # edit-guard.WRITE_SUFFIXES is pinned equal (its fast path)
PW_ROUTE_GATE_RE = re.compile(r"\.route\(|route_from_har")
_PW_REQUEST_NAME_RE = re.compile(r"_*req(?:uest)?_*\Z", re.I)
PW_ROUTE_MESSAGE = (
    "[playwright-route-default] %s line %d, handler `%s`: Python Playwright counts EVERY "
    "parameter of a route handler (defaults and keyword-only ones too) and passes that many of "
    "(route, request), so `def h(route, root=root)` / `lambda r, body=b: ...` get the Request "
    "in the default's slot and `def h(route, *, root=root)` raises TypeError -- either way "
    "the navigation times out. Bind the value in a closure (`def make(root): def h(route): "
    "...; return h`, then `page.route(url, make(root))`) or take the request first: "
    "`def h(route, request, root=root)`.")
# The regex fallback, used only when the text does not parse (an Edit mid-refactor).
_PW_FALLBACK_LAMBDA_RE = re.compile(
    r"\.route\([^\n]*?\blambda\s+\w+\s*,\s*(\*\s*,\s*)?(\w+)\s*=")
_PW_FALLBACK_CALL_RE = re.compile(
    r"\.route\(\s*(?:\"[^\"\n]*\"|'[^'\n]*'|[^,()\n]+)\s*,\s*(?:handler\s*=\s*)?"
    r"(?:self\.)?([A-Za-z_]\w*)\s*[,)]")


def _handler_defect(args, drop_first):
    """'default', 'arity' or None for a handler with these ast.arguments, called as
    wrap_handler calls it. drop_first: a bound method (inspect.signature drops self)."""
    pos = list(getattr(args, "posonlyargs", [])) + list(args.args)
    first_default = len(pos) - len(args.defaults)
    slots = [(p.arg, i >= first_default) for i, p in enumerate(pos)]
    if drop_first:
        if not slots:
            return None
        slots = slots[1:]
    total = (len(slots) + len(args.kwonlyargs) + (1 if args.vararg else 0)
             + (1 if args.kwarg else 0))
    given = min(total, 2)
    if given > len(slots) and args.vararg is None:
        return "arity"
    if given == 2 and len(slots) >= 2 and slots[1][1] \
            and not _PW_REQUEST_NAME_RE.match(slots[1][0]):
        return "default"
    return None


def _route_findings_ast(tree):
    import ast
    funcs = collections.defaultdict(list)      # name -> [(node, is_method, is_static)]
    lambdas = collections.defaultdict(list)    # name -> [Lambda] assigned to that name
    in_class = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    in_class.add(id(sub))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            static = any((isinstance(d, ast.Name) and d.id == "staticmethod")
                         or (isinstance(d, ast.Attribute) and d.attr == "staticmethod")
                         for d in node.decorator_list)
            funcs[node.name].append((node, id(node) in in_class, static))
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Lambda):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    lambdas[t.id].append(node.value)
    out, seen = [], set()

    def judge(node, label, drop_first):
        if id(node) in seen:
            return
        seen.add(id(node))
        defect = _handler_defect(node.args, drop_first)
        if defect:
            names = tuple(a.arg for a in list(getattr(node.args, "posonlyargs", []))
                          + list(node.args.args) + list(node.args.kwonlyargs))
            out.append((node.lineno, label, defect, names))

    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "route"):
            continue
        handler = node.args[1] if len(node.args) >= 2 else next(
            (k.value for k in node.keywords if k.arg == "handler"), None)
        if isinstance(handler, ast.Lambda):
            judge(handler, "lambda", False)
        elif isinstance(handler, ast.Name):
            for fn, is_method, _static in funcs.get(handler.id, []):
                if not is_method:
                    judge(fn, fn.name, False)
            for lam in lambdas.get(handler.id, []):
                judge(lam, handler.id, False)
        elif isinstance(handler, ast.Attribute):
            for fn, is_method, static in funcs.get(handler.attr, []):
                if is_method:
                    judge(fn, fn.name, not static)
    return sorted(out)


def _route_findings_regex(text):
    out = []
    for m in _PW_FALLBACK_LAMBDA_RE.finditer(text):
        if m.group(1):
            defect = "arity"
        elif not _PW_REQUEST_NAME_RE.match(m.group(2)):
            defect = "default"
        else:
            continue
        out.append((text.count("\n", 0, m.start()) + 1, "lambda", defect, (m.group(2),)))
    for name in sorted(set(_PW_FALLBACK_CALL_RE.findall(text))):
        def_re = re.compile(
            r"^[ \t]*(?:async[ \t]+)?def[ \t]+%s[ \t]*\([ \t]*(?:self[ \t]*,[ \t]*)?"
            r"\w+[ \t]*(?::[^,=)\n]*)?,[ \t]*(\*[ \t]*,[ \t]*)?(\w+)[ \t]*(?::[^,=)\n]*)?="
            % re.escape(name), re.M)
        for m in def_re.finditer(text):
            if m.group(1):
                defect = "arity"
            elif not _PW_REQUEST_NAME_RE.match(m.group(2)):
                defect = "default"
            else:
                continue
            out.append((text.count("\n", 0, m.start()) + 1, name, defect, (m.group(2),)))
    return sorted(out)


def route_handler_findings(text):
    """[(line, handler label, defect, parameter names)] for every handler given to a
    `.route(` call in Python source `text` that Playwright's wrap_handler cannot call as
    (route, request): defect 'default' (the second positional parameter has a default and
    is not the request, so the Request replaces the default) or 'arity' (fewer than two
    positional slots and no *args, e.g. a keyword-only default: TypeError).

    Only text holding `.route(` or `route_from_har` is scanned. A handler is resolved when
    it is a lambda, a name bound to a def or a lambda in the same text, or `x.name` for a
    method (self dropped); anything else (a factory call, functools.partial) is not judged.
    Text that does not parse falls back to two line regexes."""
    if not isinstance(text, str) or not PW_ROUTE_GATE_RE.search(text):
        return []
    import ast
    import warnings
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")      # SyntaxWarning text must never reach stderr
            tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return _route_findings_regex(text)
    return _route_findings_ast(tree)


def apply_edits(text, edits):
    """The file as Edit / MultiEdit would leave it, or None where the tool itself would
    fail (no text, an empty or missing old_string, an ambiguous match without replace_all)
    -- the same rules edit_join_detail judges by."""
    if text is None:
        return None
    cur = text
    for old, new, replace_all in edits:
        if not isinstance(old, str) or not isinstance(new, str) or not old:
            return None
        count = cur.count(old)
        if count == 0 or (count > 1 and not replace_all):
            return None
        cur = cur.replace(old, new) if replace_all else cur.replace(old, new, 1)
    return cur


def card_playwright_route_default(ctx):
    """A Write of a .py, or an Edit/MultiEdit of one, that ADDS a Playwright route handler
    wrap_handler cannot call as (route, request). An Edit fires only on a finding the
    file did not already carry, so a file with an old bad handler is not re-reported on
    every unrelated edit."""
    if not ctx.file_path.lower().endswith(PW_ROUTE_SUFFIXES):
        return None
    if ctx.tool in WRITE_TOOLS:
        before, after = None, ctx.content
    elif ctx.tool in EDIT_TOOLS:
        before = ctx.text()
        after = apply_edits(before, ctx.edits)
    else:
        return None
    if not isinstance(after, str) or not PW_ROUTE_GATE_RE.search(after):
        return None
    found = route_handler_findings(after)
    if found and before is not None:
        old = collections.Counter(f[1:] for f in route_handler_findings(before))
        fresh = []
        for f in found:
            if old[f[1:]] > 0:
                old[f[1:]] -= 1
            else:
                fresh.append(f)
        found = fresh
    if not found:
        return None
    line, label = found[0][0], found[0][1]
    return PW_ROUTE_MESSAGE % (os.path.basename(ctx.file_path.replace("\\", "/")), line, label)


def card_owner_grants_file(ctx):
    """An Edit, MultiEdit or Write of the user's grants file or the live read list, by its own
    path or through a link that resolves to it."""
    if owner_file(ctx.file_path, ctx.cwd):
        return OWNER_GRANTS_MESSAGE
    real = os.path.realpath(hooklib.native_path(ctx.file_path))
    return OWNER_GRANTS_MESSAGE if owner_file(real) else None


EDIT_CARDS = [
    # deny at ship, first, for the same reason as the shell card owner-grants.
    ("owner-grants-file", card_owner_grants_file, "deny"),
    # armed to deny (UPGRADE-NEXT 2026-11-19): replay 5 of 5 real (precision 1.00), CRLF gap fixed.
    ("edit-trailing-join", card_edit_trailing_join, "deny"),
    # log first (a website project 2026-11-12); its designed mode is deny. The replay judges no
    # result signal for it, so it reports fires only and cannot arm it.
    ("edit-tail-join", card_edit_tail_join, "log"),
    # log first (UPGRADE-QUEUE 2026-10-14); its designed mode is warn, a hint. It leaves no
    # signal in a tool result, so the replay reports it as fires only.
    ("playwright-route-default", card_playwright_route_default, "log"),
]


# --------------------------------------------------------------------------- #
# The Workflow card (cross-project-dispatch-guard.py): a by-name run of a project workflow
# whose file has uncommitted changes
# --------------------------------------------------------------------------- #
# UPGRADE-QUEUE 2026-10-15: `Workflow({name: "x", args})` runs a SNAPSHOT of the project's
# .claude/workflows/x.js, not the working copy, so an uncommitted edit made in the same session
# silently does not run (a website project: the persisted run script held 0 of the new rules and
# equalled `git show HEAD:<file>`; relaunched with scriptPath, the working copy ran. Another
# website project saw the same). Whether a by-name run reads git HEAD or the bytes at session
# start is NOT established -- both measurements fit both -- so the hint names both and claims neither.
# Nothing warned, and a verifier reading the working copy certified code that never ran.
#
# Predicate (this block is the authority): tool Workflow; tool_input carries a string `name`
# and neither a `scriptPath` nor a `script` (those run the code they give, not the project
# file); the name is a plain file stem (not empty, not `.` / `..`, no `/`, `\`, `:` or NUL);
# the cwd's git toplevel holds .claude/workflows/<name>.js or <name>.workflow.js as a file;
# and `git status --porcelain=v2 -z --untracked-files=all` over `:(icase).claude/workflows`
# lists that same file. An entry is matched to the file by os.path.samefile, never by its
# spelling: git pathspecs are case-sensitive (G#791), so on a case-insensitive filesystem the
# name can differ in case from the path git tracks. Porcelain v2, not v1: every v2 record opens
# with a non-space character, so the stripped output of a shared git runner parses intact
# (a v1 record's leading status space does not survive a strip). Any entry counts -- modified,
# staged, added, untracked; an ignored file has none and stays silent. Every doubt (no git,
# not a repo, a git error or timeout, an odd input) is silent: a hint, never a block.
#
# Mode `warn`, not `log`: the card's whole value is the model seeing it, and its predicate reads
# repository state, not command text, so the replay (transcript-mining/guard-replay.py) cannot
# re-derive a past call's precision -- the dirty state at that moment is gone. The rule events
# are its adoption measure. Delivery: Claude Code returns a PreToolUse additionalContext with the
# tool's own result (cross-project-dispatch-guard.py's docstring, read from the 2.1.295 bundle),
# and a Workflow returns at launch, so the hint reads as "this run" and says to RELAUNCH.
#
# Once per uncommitted VERSION per session (workflow_once): a repeat call for the same bytes is
# logged as `log` and not re-hinted; a new edit to the file hints again. A file longer than
# WORKFLOW_READ_LIMIT has no key, so it hints on every call (Codex review 20261027-204424-6276d8).

WORKFLOW_TOOLS = ("Workflow",)
WORKFLOW_DIR = ".claude/workflows"
WORKFLOW_SUFFIXES = (".js", ".workflow.js")
WORKFLOW_STATE_ENV = "CLAUDE_WORKFLOW_SNAPSHOT_DIR"
WORKFLOW_STATE_LIMIT = 256          # keys kept per session file
WORKFLOW_READ_LIMIT = 4 * 1024 * 1024
_WORKFLOW_BAD_NAME_RE = re.compile(r"[\\/:\x00]")
_PORCELAIN_V2_FIELDS = {"1": 9, "2": 10, "u": 11, "?": 2}
WORKFLOW_SNAPSHOT_MESSAGE = (
    "[workflow-snapshot] This Workflow call runs `%s` by name. A by-name run executes a "
    "snapshot of the project's workflow file -- git HEAD or the bytes at session start; which "
    "one is not measured -- not the working copy, and this file has uncommitted changes: %s. "
    "An edit made since that snapshot does not run (measured twice: the persisted run script "
    "equalled `git show HEAD:<file>`). If this run should execute the edit, relaunch it with "
    "scriptPath set to the working copy's absolute path (%s). Committing is not shown to "
    "refresh THIS session's snapshot, so after a commit relaunch by name only from a fresh "
    "session. Either way, grep the run's persisted script for a token from the edit before "
    "trusting its results. If the committed version is the one you meant to run, ignore this.")


def _git_run(cwd, *args):
    """`git -C cwd args` -> stdout stripped, or None (a non-zero exit, a timeout, no git, any
    error). GIT_* stripped from the environment, no prompts, no optional locks. The fallback
    for a WorkflowCtx built without the live hook's deadline-bounded runner."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        r = subprocess.run(["git", "-C", cwd] + list(args), capture_output=True,
                           stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                           timeout=2, env=env)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


class WorkflowCtx(object):
    """One Workflow call that names a saved workflow. `git` is a runner fn(cwd, *args) ->
    stripped stdout or None; the live hook passes cross-project-dispatch-guard.Git.run, so the
    card and the dispatch check share one git deadline. The card fills `dirty` with
    [(absolute path, "untracked" | "modified")] for workflow_once."""

    def __init__(self, tool, name, cwd, git=None):
        self.tool = tool or ""
        self.name = name
        self.cwd = hooklib.native_path(cwd or "")
        self.git = git or _git_run
        self.dirty = []

    @classmethod
    def from_tool_input(cls, tool, tool_input, cwd, git=None):
        """WorkflowCtx for a by-name Workflow call, or None when it is not one: no string
        name, a scriptPath or script given (any value but None or ""), or no string cwd."""
        if tool not in WORKFLOW_TOOLS or not isinstance(tool_input, dict):
            return None
        name = tool_input.get("name")
        if not isinstance(name, str) or not name.strip():
            return None
        for key in ("scriptPath", "script"):
            if tool_input.get(key) not in (None, ""):
                return None
        if not isinstance(cwd, str) or not cwd:
            return None
        return cls(tool, name, cwd, git)


def porcelain_v2_paths(out):
    """[(repo-relative path, untracked)] from `git status --porcelain=v2 -z` output. A rename
    or copy record (`2`) is followed by its original path as a field of its own, skipped."""
    found = []
    fields = out.split("\0")
    i = 0
    while i < len(fields):
        rec = fields[i]
        i += 1
        n = _PORCELAIN_V2_FIELDS.get(rec[:1])
        if not rec or n is None:
            continue
        parts = rec.split(" ", n - 1)
        if len(parts) == n:
            found.append((parts[-1], rec[:1] == "?"))
        if rec[:1] == "2":
            i += 1
    return found


def _same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def card_workflow_snapshot(ctx):
    """A by-name Workflow call whose project workflow file shows in git status (see above)."""
    if ctx.tool not in WORKFLOW_TOOLS:
        return None
    name = ctx.name
    if name in (".", "..") or _WORKFLOW_BAD_NAME_RE.search(name):
        return None
    top = ctx.git(ctx.cwd, "rev-parse", "--show-toplevel")
    if not top:
        return None
    top = hooklib.native_path(top)
    files = [os.path.join(top, *WORKFLOW_DIR.split("/")) + os.sep + name + s
             for s in WORKFLOW_SUFFIXES]
    files = [f for f in files if os.path.isfile(f)]
    if not files:
        return None
    out = ctx.git(top, "status", "--porcelain=v2", "-z", "--untracked-files=all", "--",
                  ":(icase)" + WORKFLOW_DIR)
    if out is None:
        return None
    dirty = []
    for path, untracked in porcelain_v2_paths(out):
        full = os.path.join(top, *path.split("/"))
        for f in files:
            if f not in [d[0] for d in dirty] and _same_file(full, f):
                dirty.append((f, "untracked" if untracked else "modified"))
    if not dirty:
        return None
    ctx.dirty = dirty
    shown = "; ".join("%s (%s)" % (f.replace("\\", "/"), state) for f, state in dirty)
    return WORKFLOW_SNAPSHOT_MESSAGE % (name, shown, dirty[0][0].replace("\\", "/"))


WORKFLOW_CARDS = [
    ("workflow-snapshot", card_workflow_snapshot, "warn"),
]


AGENT_TOOLS = ("Agent", "Task")
# The Claude reading helpers. A reading job is one the Codex helper can take, so a brief for one
# of these states why it stays with Claude. Every other type (general-purpose, lean-builder,
# lean-browser, a custom reviewer, none) gets no verdict from this card.
ROUTE_SCOPE = ("lean-reader", "Explore", "Plan")
# A line of the brief that opens with `Route:`, after leading whitespace and markdown emphasis.
_ROUTE_LINE = re.compile(r"^[ \t]*[*_\x60]*[ \t]*route[ \t]*[*_\x60]*[ \t]*:(.*)$", re.I | re.M)
_EMPHASIS = re.compile(r"[*_\x60]+")
_CLAUDE_FIRST = re.compile(r"\s*claude\b", re.I)
_CODEX_WORD = re.compile(r"\bcodex\b", re.I)
_APOS = "['" + chr(0x2019) + "]"  # a straight or a curly apostrophe
# The fixed reasons a reading job stays with Claude: (category, pattern), matched loosely and in
# this order against the rest of a `Route: Claude` line. The category is the rule event's reason
# code, route:<category>. personal-data covers "personal data", "sensitive personal data" and the
# older health wordings ("patient data", "health data", "PHI"); the
# user reason also takes the older wording with "owner" in place of "user".
ROUTE_REASONS = tuple((category, re.compile(pattern, re.I)) for category, pattern in (
    ("browser", r"\bbrowsers?\b|\bsign(?:ed)?[ -]?ins?\b|\blog(?:ged)?[ -]?ins?\b"),
    ("connector", r"\bconnectors?\b|\bmcp\b"),
    ("personal-data", r"\b(?:personal|patients?(?:" + _APOS + r"s?)?|health)[ -]+data\b|\bphi\b"),
    ("money", r"\bmoney\b"),
    ("secrets", r"\bkeys?\b|\bsecrets?\b|\bcredentials?\b"),
    ("checks-codex", r"\bcheck(?:s|ing)?\s+codex(?:" + _APOS + r"?s)?\s+(?:own\s+)?work\b|"
                     r"\bcodex" + _APOS + r"?s\s+own\s+work\b|\bcodex[ -]buil(?:ds?|t)\b"),
    ("user", r"\b(?:user|owner)[ -]+mid[ -]?job\b|"
             r"\b(?:user|owner)" + _APOS + r"?s\s+decision\b|"
             r"\bwaits?\s+(?:on|for)\s+the\s+(?:user|owner)\b"),
    ("briefing", r"\bbriefing\b"),
    ("guard-or-rulebook", r"\bguards?\b|\bhooks?\b|\brulebooks?\b|\bskill[ -]text\b"),
    ("review-fleet", r"\breview[ -]fleet\b|\bfleet[ -]lens\b|\brung[ -]?3\b"),
    ("review-owed", r"\breview[ -]owed\b|\bno\s+codex\s+answer\b"),
))
# `Codex refused <call id>`: codex-ask.py's new_call_id() shape, YYYYMMDD-HHMMSS-xxxxxx.
_REFUSED = re.compile(r"\bcodex\s+refused\b", re.I)
_CALL_ID = re.compile(r"(?<![0-9a-z])(\d{8}-\d{6}-[0-9a-z]{6})(?![0-9a-z])", re.I)
ROUTE_FAILURES = {
    "route:missing": "This reading helper has no route line.",
    "route:codex-named": ("This reading helper's route line names Codex: a job Codex takes goes to "
                          "codex-ask, not to a Claude helper."),
    "route:unknown-reason": "This reading helper's route line names no reason from the list below.",
    "route:refusal-unverified": ("This reading helper's route line cites a Codex refusal the Codex call "
                                 "log does not hold (that call id with a non-zero exit)."),
}
ROUTE_DENY_MESSAGE = (
    " A reading job Codex can do goes to python $HOME/.claude/codex-ask.py --kind helper --task "
    "<trace|analyze|research|challenge|tests|propose> --cwd <repo> --prompt-file <brief>, started in "
    "the background. If Codex cannot do it, add a first line Route: Claude -- <reason> naming one "
    "reason: browser or sign-in, connector, personal data, money, keys, secrets or credentials, "
    "checks Codex's work, user mid-job, briefing, guard, hook, rulebook or skill text, review "
    "fleet, review owed, or Codex refused <call id>; then send it again.")


class AgentCtx(collections.namedtuple("AgentCtx", "tool subagent_type prompt cwd")):
    """One Agent/Task call: its subagent type, its brief and the payload's cwd (None when
    the caller has none, as in guard-replay)."""

    @classmethod
    def from_tool_input(cls, tool, tool_input, cwd=None):
        if tool in AGENT_TOOLS and isinstance(tool_input, dict):
            return cls(tool, tool_input.get("subagent_type", ""), tool_input.get("prompt"),
                       cwd if isinstance(cwd, str) else None)
        return None


def refusal_on_record(call_id):
    """True when the Codex call log holds a `call` record with this id and a non-zero exit.
    Read only for a cited refusal: calls.jsonl line by line, then the records still waiting in
    calls.pending/ (a refusal is cited seconds after it happens, often before it is merged);
    the first call record with the id decides. A missing log or folder holds no record. Both
    live in codex_budget.run_dir(), whose test knob (CODEX_ASK_RUN_DIR) is honoured only with
    CODEX_ASK_TEST=1. Reads only: no lock, no write."""
    import codex_budget
    run = codex_budget.run_dir()
    try:
        with open(os.path.join(run, "calls.jsonl"), "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                found = _call_exit_nonzero(line, call_id)
                if found is not None:
                    return found
    except FileNotFoundError:
        pass
    return _pending_refusal(run, call_id)


def _call_exit_nonzero(line, call_id):
    """For one call-log line: True or False when it is the `call` record with this id (its exit
    is non-zero, or not), None for any other line."""
    if call_id not in line:
        return None
    try:
        rec = json.loads(line)
    except ValueError:
        return None
    if isinstance(rec, dict) and rec.get("type") == "call" and rec.get("id") == call_id:
        code = rec.get("exit")
        return isinstance(code, int) and not isinstance(code, bool) and code != 0
    return None


def _pending_refusal(run, call_id):
    """The same answer from <run>/calls.pending/*.json, in name order: codex-ask.py's
    append_record publishes each record there, as JSON whose "line" is the call-log line,
    before it reaches calls.jsonl. A file merged away meanwhile, or one that does not parse, is
    passed over (codex_budget.pending_log_entries is strict for the budget gate; a route check
    is not)."""
    folder = os.path.join(run, "calls.pending")
    try:
        names = sorted(os.listdir(folder))
    except FileNotFoundError:
        return False
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(folder, name), "rb") as fh:
                entry = json.loads(fh.read().decode("utf-8", "replace"))
        except (FileNotFoundError, ValueError):
            continue
        line = entry.get("line") if isinstance(entry, dict) else None
        found = _call_exit_nonzero(line, call_id) if isinstance(line, str) else None
        if found is not None:
            return found
    return False


def _route_line(rest):
    """(category, None) when the rest of one `Route:` line passes, else (None, failure code)."""
    rest = _EMPHASIS.sub(" ", rest)
    if not _CLAUDE_FIRST.match(rest):
        return None, "route:codex-named" if _CODEX_WORD.search(rest) else "route:unknown-reason"
    for category, pattern in ROUTE_REASONS:
        if pattern.search(rest):
            return category, None
    refused = _REFUSED.search(rest)
    if refused is None:
        return None, "route:unknown-reason"
    cited = _CALL_ID.search(rest, refused.end())
    if cited is not None and refusal_on_record(cited.group(1).lower()):
        return "codex-refused", None
    return None, "route:refusal-unverified"


def route_verdict(prompt):
    """(category, None) for a brief with a passing route line, else (None, failure code): the
    first route line's failure, or route:missing when no line opens with `Route:`."""
    failure = None
    for m in _ROUTE_LINE.finditer(prompt):
        category, fail = _route_line(m.group(1))
        if category is not None:
            return category, None
        failure = failure or fail
    return None, failure or "route:missing"


def card_codex_route(ctx):
    """A Claude reading helper's brief must state why the job stays with Claude (see
    ROUTE_SCOPE). A pass is a logged record (Hit passed=True), never a deny."""
    if ctx.subagent_type not in ROUTE_SCOPE or not isinstance(ctx.prompt, str):
        return None
    category, failure = route_verdict(ctx.prompt)
    if category is not None:
        return Hit("route stated: Claude -- " + category, reason="route:" + category, passed=True)
    return Hit("[codex-route] " + ROUTE_FAILURES[failure] + ROUTE_DENY_MESSAGE, reason=failure)


AGENT_CARDS = [
    ("codex-route", card_codex_route, "deny"),
]


def workflow_state_root():
    """~/.claude/run/workflow-snapshot, or $CLAUDE_WORKFLOW_SNAPSHOT_DIR (tests)."""
    return os.environ.get(WORKFLOW_STATE_ENV) or os.path.join(
        os.path.expanduser("~"), ".claude", "run", "workflow-snapshot")


def workflow_version_key(ctx):
    """sha256 over each dirty file's normcased absolute path and its current bytes, or None
    when a file cannot be read or is longer than WORKFLOW_READ_LIMIT (a prefix hash would give
    two versions that differ past the limit one key, so the second edit would read as already
    warned): the key of one uncommitted VERSION of the workflow."""
    h = hashlib.sha256()
    for path, _state in sorted(ctx.dirty):
        try:
            with open(path, "rb") as fh:
                data = fh.read(WORKFLOW_READ_LIMIT + 1)
        except (OSError, ValueError):
            return None
        if len(data) > WORKFLOW_READ_LIMIT:
            return None
        h.update(os.path.normcase(os.path.abspath(path)).encode("utf-8", "replace") + b"\0")
        h.update(hashlib.sha256(data).digest())
    return h.hexdigest()


def workflow_once(payload, verdicts, ctx, root=None):
    """verdicts with a REPEAT workflow-snapshot warn turned into `log`: the session was
    already given this hint for these same bytes. Every doubt keeps the hint (no session id,
    an unreadable file, an unreadable or malformed state file); a state write that fails is
    ignored. One small JSON file per session, replaced atomically."""
    idx = [i for i, v in enumerate(verdicts)
           if v.card == "workflow-snapshot" and v.action == "warn"]
    sid = payload.get("session_id") if isinstance(payload, dict) else None
    if not idx or not isinstance(sid, str) or not sid:
        return verdicts
    key = workflow_version_key(ctx)
    if key is None:
        return verdicts
    root = root or workflow_state_root()
    path = os.path.join(root, hooklib._SID_BAD_RE.sub("_", sid) + ".json")
    keys = []
    try:
        with open(path, "rb") as fh:
            data = json.loads(fh.read(1 << 20).decode("utf-8", errors="replace"))
        if isinstance(data, dict) and isinstance(data.get("keys"), list):
            keys = [k for k in data["keys"] if isinstance(k, str)]
    except (OSError, ValueError):
        keys = []
    if key in keys:
        out = list(verdicts)
        for i in idx:
            out[i] = verdicts[i]._replace(action="log")
        return out
    keys = (keys + [key])[-WORKFLOW_STATE_LIMIT:]
    try:
        os.makedirs(root, exist_ok=True)
        tmp = "%s.%d.tmp" % (path, os.getpid())
        with open(tmp, "wb") as fh:
            fh.write(json.dumps({"v": 1, "keys": keys}).encode("utf-8"))
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001 -- a state that cannot be written never costs the hint
        pass
    return verdicts


def evaluate(ctx, force=None, modes=None, raise_card=None, cards=None):
    """[Verdict] for every card that hit, in registry order.

    force:      one mode for every card (the replay runs all of them as `log`).
    modes:      {card_id: mode} overrides (tests; the dispatcher's test hook). They win over
                TOOL_MODES, which wins over the registry.
    raise_card: a card id made to raise before it runs (the dispatcher's fail-open test).
    cards:      another registry (edit-guard's EDIT_CARDS).
    """
    out = []
    for card_id, fn, mode in (CARDS if cards is None else cards):
        mode = TOOL_MODES.get(card_id, {}).get(getattr(ctx, "tool", None), mode)
        mode = force or (modes or {}).get(card_id, mode)
        try:
            if raise_card == card_id:
                raise RuntimeError("injected")
            hit = fn(ctx)
        except Exception as exc:  # noqa: BLE001 -- fail open, per card
            out.append(Verdict(card_id, "card-error", type(exc).__name__))
            continue
        if hit is None:
            continue
        if not isinstance(hit, Hit):
            hit = Hit(str(hit))
        if hit.override:
            action = "override"
        elif hit.passed:
            action = "log"
        elif mode == "rewrite":
            action = "rewrite" if hit.rewrite is not None else "log"
        else:
            action = mode
        out.append(Verdict(card_id, action, hit.message,
                           hit.rewrite if action == "rewrite" else None,
                           hit.reason, hit.version, bool(hit.passed)))
    return out


def reply(verdicts, tool_input=None):
    """The hook's stdout object for these verdicts, or None to print nothing.

    The first deny in registry order wins: permissionDecision "deny" with that card's
    message (a JSON deny, so the model sees only the reason). Otherwise the first
    rewrite's updatedInput (the whole tool_input with the new command) and an
    additionalContext joining the rewrite's note and every warn message with a newline.
    No permissionDecision is sent with a rewrite: a rewrite must never auto-approve."""
    for v in verdicts:
        if v.action == "deny":
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                           "permissionDecision": "deny",
                                           "permissionDecisionReason": v.message}}
    out = {"hookEventName": "PreToolUse"}
    notes = []
    for v in verdicts:
        if v.action == "rewrite" and "updatedInput" not in out:
            new_input = dict(tool_input or {})
            new_input["command"] = v.rewrite
            out["updatedInput"] = new_input
            notes.append(v.message)
        elif v.action == "warn":
            notes.append(v.message)
    if notes:
        out["additionalContext"] = "\n".join(notes)
    return {"hookSpecificOutput": out} if len(out) > 1 else None


def log_verdicts(payload, hook, verdicts, root=None):
    """One metadata-only rule event per verdict (hooklib.rule_event: never the command),
    with the card's reason code and version when it gave them."""
    sid = payload.get("session_id") if isinstance(payload.get("session_id"), str) else ""
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""
    tuid = payload.get("tool_use_id") if isinstance(payload.get("tool_use_id"), str) else None
    for v in verdicts:
        hooklib.rule_event(sid, cwd, hook, v.card, v.action, tuid, root=root,
                           reason=v.reason, version=v.version)


def test_knobs(prefix):
    """(raise_card, modes) from <prefix>_TEST_RAISE / <prefix>_TEST_MODES ("card:mode,..."),
    honoured only when <prefix>_TEST=1 -- the dispatchers' fail-open and warn tests."""
    if os.environ.get(prefix + "_TEST") != "1":
        return None, None
    modes = {}
    for part in (os.environ.get(prefix + "_TEST_MODES") or "").split(","):
        card, _sep, mode = part.partition(":")
        if card.strip() and mode.strip() in MODES:
            modes[card.strip()] = mode.strip()
    return os.environ.get(prefix + "_TEST_RAISE") or None, modes or None


def read_payload(stream):
    """The hook payload from stdin bytes, decoded as UTF-8 whatever the console code page
    (a cp1252 read would turn some commands into a decode error and skip every card)."""
    raw = stream.read()
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    payload = json.loads(raw.lstrip("\ufeff"))
    return payload if isinstance(payload, dict) else None
