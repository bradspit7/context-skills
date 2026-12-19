#!/usr/bin/env python
"""signoff.py -- the script half of the signoff skill: plan, wait, check, report, shut down.

    python signoff.py plan   --sessions <json> [--dry-run] [--wait <s>] [--cancel <s>] [--state-dir <dir>]
    python signoff.py wait   --run <run dir> --wave 1|2 [--interval <s>]
    python signoff.py finish --run <run dir> [--shutdown]

WHY. /device-handoff wraps and pushes ONE project from inside its own session. At the end of the
night the user wants every open session on this machine wrapped and pushed, then the PC off. Listing
and messaging sessions are app tools only the session running the skill can call; this script does
the rest.

THE SESSIONS FILE is JSON the skill writes from list_sessions (forward slashes in paths):
    {"sessions": [{"id": "local_a", "title": "...", "cwd": "C:/...", "self": true},
                  {"id": "local_b", "title": "...", "cwd": "C:/...", "parent": "local_a"}],
     "extra_repos": ["C:/..."]}
  id           required and unique. self: true marks the session running the sign-off (one at most).
  isRunning    the app's boolean. Missing or invalid means ask.
  lastActivityAt  the app's timestamp (ISO with zone, or epoch seconds/milliseconds).
  transcript   optional path to the current CLI transcript. Otherwise the stamped CLI id is looked
               up in ~/.claude/projects/*/<cli id>.jsonl. Missing or unreadable evidence means ask.
  parent       the listed session that started this one from the app (it shows in the sidebar; a
               background helper is never listed). Information only: a started session still running
               is never stopped by its parent's wrap, so it is messaged, waited for and reported like
               any other session.
  repos        optional, per session: further repos it committed into. extra_repos: repos no session
               sits in (a cross-project filing target). Every repo named anywhere is checked at the end.

THE PLAN. Idle sessions with a pushed wrap and no later work are listed as already wrapped, not
asked. Missing folders are named and never messaged. Both stay out of waves and push ownership;
their named repos are still checked. Unknown evidence means ask, not skip. This session wraps last.
A session's work tree is the top of the git work tree its cwd is in; its LEAD is this session if it
is there, else the first one being asked. Every repo with a participating session has ONE OWNER,
the only session that may push it: the lead, for a work tree; else this session, for a filing target
(extra_repos), since it wraps last; else the first participating session that lists it in repos.
A repo with only skipped sessions is checked without a pusher. A repo that is a
linked worktree on a branch with no upstream is pushed by nobody, this session included: its branch
stays here for the session that lands it. Every message, and this session's own step 4, names each
repo that session must NOT push and who pushes it.
  self     this session. It wraps itself after wave 2: /device-handoff, or, when its work tree is a
           linked worktree with no upstream, update-context and no push of that branch (commit only).
  push     a lead: asked to run /device-handoff (wave 2). A session in no git work tree is a lead.
  commit   every other session of a work tree: asked to run update-context and NOT push that work
           tree (wave 1, so its commits are there before the lead pushes); and a lead whose work tree
           is a linked worktree on a branch with no upstream (wave 2): that branch stays here.
Each messaged session is asked to write its RECORD when it is done: <run>/records/<id>.txt holding
one line, OK or FAILED: <why>. A record is what wait-started-sessions.py's disk mode waits for (the
file is there and not empty), and `wait` runs that script's own wait(), loaded from beside this
skill's install (~/.claude/ when installed, the repo's scripts/ in a checkout of the repo).

SUBCOMMANDS
  plan     reads the sessions file and every work tree's state, and prints each session, its
           project, its repo state, the message it gets and the shutdown command. --dry-run writes
           nothing and runs nothing but read-only git. Without it the plan is saved in a new run
           folder under the state dir (default ~/.claude/run/signoff, or SIGNOFF_STATE_DIR), and the
           next commands are printed. --wait is the bound of each wave's wait (default 900 s),
           --cancel the shutdown's cancel window (default 120 s, at least 30).
  wait     waits up to the plan's --wait for the records of one wave, checking every --interval
           seconds (default 15). Exit 0: every record came. Exit 1: some did not; they are named.
  finish   reads every record (answered, failed or never answered), checks every repo (clean,
           dirty, ahead N, no upstream, could not check), writes the report to <state>/<stamp>.md
           and <state>/latest.md, and with --shutdown then runs `shutdown /s /t <cancel>`: once,
           and as the last thing it does. A session that never answered and a repo left dirty or
           ahead are NAMED in the report; neither stops the shutdown (committed and on-disk work
           survives a power cycle).

THE SHUTDOWN STUB. When the environment holds SIGNOFF_SHUTDOWN_STUB, the real shutdown is never
run: the stub file is run with python instead, given the real command as its arguments, and a stub
variable naming no file stops finish before it writes anything (exit 2). Tests set it.

EXIT STATUS: 0 done; 1 wait: a record did not come, or finish: the shutdown command failed;
2 the command cannot run (a bad sessions file or run folder, a missing stub, a missing helper).
"""
import argparse
import datetime
import glob
import importlib.util
import json
import math
import os
import re
import shlex
import stat
import subprocess
import sys
import time

# A dry run writes nothing anywhere: the two helpers below are loaded from source, and the loader would
# otherwise leave a bytecode cache beside them in the install (~/.claude/__pycache__).
sys.dont_write_bytecode = True

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

TOOL = "signoff"
STUB_ENV = "SIGNOFF_SHUTDOWN_STUB"
STATE_ENV = "SIGNOFF_STATE_DIR"
DEFAULT_WAIT = 900
DEFAULT_CANCEL = 120
MIN_CANCEL = 30
DEFAULT_INTERVAL = 15.0
GIT_TIMEOUT = 30
HISTORY_LIMIT = 512
TRANSCRIPT_LIMIT = 64 * 1024 * 1024
PLAN_FILE = "plan.json"
EXIT_OK, EXIT_FAILED, EXIT_USAGE = 0, 1, 2

SELF, PUSH, COMMIT = "self", "push", "commit"
WRAPPED, GONE = "wrapped", "gone"
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
STAMP = re.compile("(" + _UUID + r")(?: (local_" + _UUID + "))?")
ANSWERED, FAILED, NEVER = "answered", "failed", "never"

HERE = os.path.dirname(os.path.abspath(__file__))
# The install root: ~/.claude when installed (skills/signoff/scripts is three folders down), the repo
# root in a checkout. The installer copies the repo's scripts/*.py flat into ~/.claude/.
INSTALL_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))


class Usage(Exception):
    """A command that cannot run: one line on stderr, exit 2, nothing written."""


# ---------------------------------------------------------------- helpers beside the install

_helpers = {}


def helper(filename, modname):
    """A helper module installed beside this skill, loaded by path once per process."""
    if modname in _helpers:
        return _helpers[modname]
    tried = [os.path.join(INSTALL_ROOT, filename), os.path.join(INSTALL_ROOT, "scripts", filename)]
    path = next((p for p in tried if os.path.isfile(p)), None)
    if path is None:
        raise Usage("%s is not installed (looked for %s): install it from the repo's scripts/"
                    % (filename, " and ".join(tried)))
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _helpers[modname] = mod
    return mod


def git_env():
    """This process's environment without the variables that bind git to one repository."""
    env = helper("git_child_env.py", "signoff_git_child_env").git_child_env(
        GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    return env


def git(directory, *args):
    """(returncode, stdout stripped, first stderr line). Read-only calls only: GIT_OPTIONAL_LOCKS=0
    keeps `git status` from refreshing the index, so a dry run writes nothing."""
    try:
        r = subprocess.run(["git", "-C", directory] + list(args), env=git_env(), stdin=subprocess.DEVNULL,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return 1, "", "git could not run: %s" % e
    err = (r.stderr or "").strip().splitlines()
    return r.returncode, (r.stdout or "").strip(), (err[0] if err else "")


# ---------------------------------------------------------------- paths and text

def disp(path):
    """A path as shown to the user and to other sessions: forward slashes."""
    return path.replace("\\", "/") if path else path


def key(path):
    """A path compared without regard to case or slash direction."""
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def minutes(seconds):
    seconds = int(round(seconds))
    if seconds % 60 == 0 and seconds >= 60:
        n = seconds // 60
        return "%d minute%s" % (n, "" if n == 1 else "s")
    return "%d seconds" % seconds


def write_text(path, text):
    """UTF-8, LF line endings, replaced in one step."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def safe_name(session_id):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", session_id)


# ---------------------------------------------------------------- git state

def work_tree(cwd):
    """The top of the git work tree `cwd` is in, or None."""
    if not cwd:
        return None
    rc, out, _ = git(cwd, "rev-parse", "--show-toplevel")
    return os.path.normpath(out) if rc == 0 and out else None


def repo_state(path):
    """What finish and plan say about one repo. Keys: path, branch, linked, dirty (count), upstream,
    ahead (count), error. A value git could not give stays None."""
    st = {"path": disp(path), "branch": None, "linked": False, "dirty": None, "upstream": None,
          "ahead": None, "error": None}
    rc, top, err = git(path, "rev-parse", "--show-toplevel")
    if rc != 0 or not top:
        st["error"] = err or "not a git repository"
        return st
    rc, branch, _ = git(path, "symbolic-ref", "--quiet", "--short", "HEAD")
    st["branch"] = branch if rc == 0 and branch else "(detached HEAD)"
    rc1, own, _ = git(path, "rev-parse", "--absolute-git-dir")
    rc2, common, _ = git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    st["linked"] = rc1 == 0 and rc2 == 0 and key(own) != key(common)
    rc, out, err = git(path, "status", "--porcelain")
    if rc != 0:
        st["error"] = "git status failed: %s" % (err or "rc=%d" % rc)
        return st
    st["dirty"] = len([ln for ln in out.splitlines() if ln.strip()])
    rc, upstream, _ = git(path, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if rc != 0 or not upstream:
        return st
    st["upstream"] = upstream
    rc, out, err = git(path, "rev-list", "--count", "@{u}..HEAD")
    if rc != 0 or not out.isdigit():
        st["error"] = "could not count commits ahead of %s: %s" % (upstream, err or "rc=%d" % rc)
        return st
    st["ahead"] = int(out)
    return st


def state_words(st):
    """One line of repo state for the plan."""
    if st is None:
        return "not in a git work tree"
    if st["error"]:
        return "could not check: %s" % st["error"]
    words = ["on %s" % st["branch"]]
    if st["linked"]:
        words.append("linked worktree")
    words.append("dirty %d" % st["dirty"] if st["dirty"] else "clean")
    if st["upstream"] is None:
        words.append("no upstream")
    else:
        words.append("ahead %d of %s" % (st["ahead"], st["upstream"]))
    return ", ".join(words)


def repo_problems(st):
    """The report's Needs-attention lines for one repo state; empty when it is clean and pushed."""
    where = "%s on %s" % (st["path"], st["branch"]) if st["branch"] else st["path"]
    if st["error"]:
        return ["repo could not be checked: %s: %s" % (st["path"], st["error"])]
    lines = []
    if st["dirty"]:
        lines.append("repo dirty: %s: %d uncommitted path%s left on this machine"
                     % (where, st["dirty"], "" if st["dirty"] == 1 else "s"))
    if st["upstream"] is None:
        lines.append("repo has no upstream: %s: its commits are only on this machine" % where)
    elif st["ahead"]:
        lines.append("repo ahead %d: %s: %d commit%s only on this machine, not pushed to %s"
                     % (st["ahead"], where, st["ahead"], "" if st["ahead"] == 1 else "s", st["upstream"]))
    return lines


# ---------------------------------------------------------------- already wrapped sessions

def folder_gone(cwd):
    """Only a known missing folder is skipped. An unreadable one still gets asked."""
    if not cwd:
        return False
    try:
        return not stat.S_ISDIR(os.stat(cwd).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except (OSError, ValueError):
        return False


def event_time(value):
    """An ISO time with a zone, or epoch seconds/milliseconds. Unknown stays None."""
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            seconds = value / 1000 if value > 100000000000 else value
        elif isinstance(value, str):
            dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return None
            seconds = dt.timestamp()
        else:
            return None
        return seconds if math.isfinite(seconds) and seconds >= 0 else None
    except (ValueError, OverflowError, OSError):
        return None


def recent_commits(repo):
    """One bounded log per work tree. Git, not a body search, parses the stamp."""
    fmt = "%H%x00%P%x00%ct%x00%s%x00%(trailers:key=Claude-Session,valueonly,unfold)%x00"
    rc, out, _ = git(repo, "log", "--no-show-signature", "--no-color", "--topo-order",
                     "--max-count=%d" % HISTORY_LIMIT, "--format=" + fmt, "HEAD", "--")
    if rc != 0 or not out:
        return None
    fields = out.split("\x00")
    if fields[-1].strip() or (len(fields) - 1) % 5:
        return None
    commits = []
    for i in range(0, len(fields) - 1, 5):
        sha, parents, when, subject, values = fields[i:i + 5]
        if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", sha.strip()) or not when.isdigit():
            return None
        stamps = set(values.strip().splitlines())
        match = STAMP.fullmatch(next(iter(stamps))) if len(stamps) == 1 else None
        ident = (match.group(1).lower(), (match.group(2) or "").lower()) if match else None
        commits.append((sha.strip(), int(when), subject, len(parents.split()) > 1, ident))
    return commits


def harmless_tool(block):
    """Known reads and a plain git push need no new wrap. Unknown commands do."""
    name = block.get("name")
    if name in ("Read", "Glob", "Grep", "WebSearch", "WebFetch", "ToolSearch",
                "TaskList", "TaskGet", "TaskOutput", "mcp__ccd_turn__wrap_up",
                "mcp__ccd_turn__update_plan"):
        return True
    if name not in ("Bash", "PowerShell"):
        return False
    args = block.get("input")
    command = args.get("command") if isinstance(args, dict) else None
    if not isinstance(command, str) or any(c in command for c in "$><;&|()\n\r" + chr(96)):
        return False
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    if words[:1] != ["git"]:
        return False
    words = words[1:]
    if len(words) >= 3 and words[0] == "-C":
        words = words[2:]
    return words == ["push"] or (words[:1] == ["status"] and all(
        w in ("--short", "--porcelain", "--porcelain=v1", "-sb") for w in words[1:]))


def transcript_wrapped(path, cli, wrapped_at, activity):
    """Read the whole transcript. A missing, stale or partial record means ask."""
    seen, edits = None, set()
    try:
        with open(path, "r", encoding="utf-8") as f:
            before = os.fstat(f.fileno())
            if before.st_size > TRANSCRIPT_LIMIT:
                return False
            for line in f:
                if not line.strip():
                    continue
                event = json.loads(line)
                if not isinstance(event, dict):
                    return False
                if event.get("type") not in ("assistant", "user"):
                    if "message" in event:
                        return False
                    continue
                when = event_time(event.get("timestamp"))
                if when is None or event.get("sessionId", "").lower() != cli:
                    return False
                seen = max(seen, when) if seen is not None else when
                result = event.get("toolUseResult")
                if when >= wrapped_at and isinstance(result, dict) and result.get("bashEditDiff"):
                    return False
                message = event.get("message")
                if not isinstance(message, dict):
                    return False
                content = message.get("content")
                if isinstance(content, str):
                    continue
                if not isinstance(content, list) or not all(isinstance(b, dict) for b in content):
                    return False
                for block in content:
                    kind = block.get("type")
                    if kind == "tool_use" and block.get("name") in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                        edits.add(block.get("id"))
                    if kind == "tool_result" and block.get("tool_use_id") in edits and when >= wrapped_at:
                        return False
                    if kind == "tool_use" and not harmless_tool(block):
                        # Git dates have whole seconds. A write in that second is uncertain too.
                        if when >= wrapped_at:
                            return False
            after = os.fstat(f.fileno())
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                return False
    except (OSError, ValueError, TypeError, AttributeError):
        return False
    return seen is not None and int(seen) >= int(activity)


def session_wrapped(path, cli, wrapped_at, activity):
    """Include background helpers. An unreadable folder is not evidence of no work."""
    if not transcript_wrapped(path, cli, wrapped_at, max(wrapped_at, activity)):
        return False

    def unreadable(error):
        raise error

    try:
        sub = os.path.splitext(path)[0] + "/subagents"
        if folder_gone(sub):
            return True
        for root, _dirs, files in os.walk(sub, onerror=unreadable):
            for name in files:
                if name.endswith(".jsonl") and name != "journal.jsonl":
                    if not transcript_wrapped(os.path.join(root, name), cli, wrapped_at, 0):
                        return False
    except OSError:
        return False
    return True


def already_wrapped(s, histories, upstreams):
    """Skip only with positive evidence. Running and unknown sessions are asked."""
    activity = event_time(s.get("lastActivityAt"))
    st = s["state"]
    if s.get("isRunning") is not False or activity is None or not st or st["error"] or not st["upstream"]:
        return False
    repo = s["repo"]
    k = key(repo)
    if k not in histories:
        histories[k] = recent_commits(repo)
    commits = histories[k]
    if commits is None:
        return False
    sid = s["id"].lower()
    for i, (sha, when, subject, merge, ident) in enumerate(commits):
        if ident is None or sid not in ident:
            continue
        # A newer commit by this session, even one already pushed, needs another wrap.
        if merge or not subject.startswith("Session update"):
            return False
        cli = ident[0]
        for newer in commits[:i]:
            other = newer[4]
            if other is None or sid in other or (not other[1] and other[0] == cli):
                return False
        cache_key = (k, sha)
        if cache_key not in upstreams:
            upstreams[cache_key] = git(repo, "merge-base", "--is-ancestor", sha, "@{u}")[0] == 0
        if not upstreams[cache_key]:
            return False
        path = s.get("transcript")
        if not path:
            matches = glob.glob(os.path.expanduser("~/.claude/projects/*/%s.jsonl" % cli))
            if len(matches) != 1:
                return False
            path = matches[0]
        return session_wrapped(path, cli, when, activity)
    return False


# ---------------------------------------------------------------- the plan

def read_sessions(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise Usage("the sessions file %s cannot be read as JSON (%s)" % (path, e))
    if isinstance(data, list):
        data = {"sessions": data}
    if not isinstance(data, dict) or not isinstance(data.get("sessions"), list):
        raise Usage("the sessions file holds no \"sessions\" list")
    sessions, seen, names = [], set(), set()
    for i, s in enumerate(data["sessions"]):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"].strip():
            raise Usage("session %d in the sessions file has no id" % (i + 1))
        sid = s["id"].strip()
        if sid in seen or safe_name(sid) in names:
            raise Usage("the session id %s is given twice" % sid)
        seen.add(sid)
        names.add(safe_name(sid))
        repos = s.get("repos") or []
        if not isinstance(repos, list) or not all(isinstance(r, str) for r in repos):
            raise Usage("the repos of session %s are not a list of paths" % sid)
        sessions.append({"id": sid, "title": str(s.get("title") or "(untitled)"),
                         "cwd": s.get("cwd") if isinstance(s.get("cwd"), str) else None,
                         "self": s.get("self") is True,
                         "isRunning": s.get("isRunning"),
                         "lastActivityAt": s.get("lastActivityAt"),
                         "transcript": s.get("transcript") if isinstance(s.get("transcript"), str) else None,
                         "parent": s.get("parent") if isinstance(s.get("parent"), str) else None,
                         "repos": repos})
    if sum(1 for s in sessions if s["self"]) > 1:
        raise Usage("more than one session is marked self")
    extra = data.get("extra_repos") or []
    if not isinstance(extra, list) or not all(isinstance(r, str) for r in extra):
        raise Usage("extra_repos is not a list of paths")
    return sessions, extra


def local_only(st):
    """A linked worktree on a branch with no upstream: the branch stays on this machine for the
    session that lands it, so nobody pushes it."""
    return bool(st) and st["linked"] and st["upstream"] is None and not st["error"]


def who_pushes(o, by_id):
    """One entry of a do-NOT-push list: the repo and its one pusher, or why nobody pushes it."""
    if o["push"]:
        owner = by_id[o["owner"]]
        return "%s (pushed by session \"%s\" (%s))" % (o["repo"], owner["title"], owner["id"])
    if o["owner"] is None:
        return "%s (pushed by no session in this sign-off)" % o["repo"]
    return ("%s (pushed by nobody: branch %s has no upstream and stays on this machine)"
            % (o["repo"], o["branch"]))


def push_rules(s, plan):
    """The sentences naming the repos `s` pushes, and every other repo with the session that pushes it."""
    by_id = {x["id"]: x for x in plan["sessions"]}
    out = ""
    if s["pushes"]:
        out += (" Push %s: you are the only session that pushes %s."
                % (", ".join(s["pushes"]), "it" if len(s["pushes"]) == 1 else "them"))
    others = [o for o in plan["owners"] if o["repo"] not in s["pushes"]]
    if others:
        out += " Do NOT push any of these repos: %s." % "; ".join(who_pushes(o, by_id) for o in others)
    return out


def message_for(s, plan):
    """The text the skill sends one session, or None for one that is not messaged."""
    me = next((x for x in plan["sessions"] if x["kind"] == SELF), None)
    sender = "session \"%s\"" % me["title"] if me else "the sign-off session"
    tail = (" Do not start new work, and do not shut the PC down: the sign-off does that after the"
            " sessions have answered. When you are done, write the file %s with the Write tool,"
            " holding one line: OK, or FAILED: <why> if anything could not be wrapped or pushed."
            " The sign-off waits up to %s for it." % (s["record"], minutes(plan["wait_seconds"])))
    head = "Sign-off for the night, from %s: " % sender
    if s["kind"] == PUSH:
        return head + "run /device-handoff now, to wrap, commit and push your work." + push_rules(s, plan) + tail
    if s["kind"] == COMMIT and s.get("pusher"):
        lead = next(x for x in plan["sessions"] if x["id"] == s["pusher"])
        return (head + "run update-context now to wrap and commit your work, but do NOT push %s:"
                " session \"%s\" (%s) pushes it after you." % (s["repo"], lead["title"], lead["id"])
                + push_rules(s, plan) + tail)
    if s["kind"] == COMMIT:
        return (head + "commit your work on branch %s in %s (with update-context if this session keeps"
                " a handoff), but do NOT push or merge that branch: it has no upstream, so it stays on"
                " this machine for the session that lands it." % (s["branch"], s["repo"])
                + push_rules(s, plan) + tail)
    return None


def step4_for(s, plan):
    """What Step 4 tells THIS session to do: the same push rules as every message."""
    if s["commit_only"]:
        how = ("COMMIT ONLY: run update-context (wrap and commit, no push), telling it this is the sign-off"
               " and it must not shut down; do NOT push or merge branch %s in %s: it has no upstream, so"
               " it stays on this machine for the session that lands it." % (s["branch"], s["repo"]))
    else:
        how = ("run /device-handoff for this project, telling it this is the sign-off and it must not shut"
               " down: finish does that.")
    return (how + push_rules(s, plan) + " Then write %s with the Write tool: OK, or FAILED: <why>."
            % s["record"])


def build_plan(sessions, extra, wait_seconds, cancel_seconds, state_dir, run_dir):
    """The plan, from the sessions and the git state of every repo they name. Runs read-only git only."""
    states, histories, upstreams = {}, {}, {}

    def state_of(top):
        if key(top) not in states:
            states[key(top)] = repo_state(top)
        return states[key(top)]

    for s in sessions:
        top = work_tree(s["cwd"])
        s["repo"] = disp(top) if top else None
        s["project"] = os.path.basename(top) if top else (
            os.path.basename(os.path.normpath(s["cwd"])) if s["cwd"] else "(no folder)")
        s["state"] = state_of(top) if top else None
        s["branch"] = s["state"]["branch"] if s["state"] else None
        s["record"] = disp(os.path.join(run_dir, "records", safe_name(s["id"]) + ".txt"))
        s["pusher"], s["wave"], s["kind"], s["commit_only"] = None, None, None, False
        if folder_gone(s["cwd"]):
            s["kind"] = GONE
        elif s["self"]:
            s["kind"] = SELF
        elif already_wrapped(s, histories, upstreams):
            s["kind"] = WRAPPED
        elif s["repo"] is None:
            s["kind"], s["wave"] = PUSH, 2      # in no work tree: its own lead
    me = next((s for s in sessions if s["kind"] == SELF), None)
    trees, leads = {}, {}
    for s in sessions:
        if s["repo"] and s["kind"] not in (WRAPPED, GONE):
            trees.setdefault(key(s["repo"]), []).append(s)
    for k, members in trees.items():
        leads[k] = next((m for m in members if m["self"]), members[0])
    # Every repo named anywhere, in order, each with its one owner.
    repos, paths, listers, filing = [], {}, {}, set()

    def name(path, top=None):
        top = top or work_tree(path) or path
        if key(top) not in paths:
            paths[key(top)] = top
            repos.append(key(top))
        return key(top)

    for s in sessions:
        if s["repo"]:
            name(s["repo"], s["repo"])
    for s in sessions:
        for r in s["repos"]:
            k = name(r)
            if s["kind"] not in (WRAPPED, GONE):
                listers.setdefault(k, s)
    for r in extra:
        filing.add(name(r))
    owners = []
    for k in repos:
        st = state_of(paths[k])
        owner = leads.get(k) or (me if k in filing else None) or listers.get(k)
        push = owner is not None and not local_only(st)
        owners.append({"repo": disp(paths[k]), "owner": owner["id"] if owner else None, "push": push,
                       "branch": st["branch"]})
    pushes = {k: o["push"] for k, o in zip(repos, owners)}
    for k, members in trees.items():
        lead = leads[k]
        if lead["self"]:
            lead["commit_only"] = not pushes[k]
        else:
            lead["kind"], lead["wave"] = (PUSH, 2) if pushes[k] else (COMMIT, 2)
        for m in members:
            if m is lead:
                continue
            m["kind"], m["wave"] = COMMIT, 1
            m["pusher"] = lead["id"] if pushes[k] else None
    for s in sessions:
        s["pushes"] = [o["repo"] for o in owners if o["push"] and o["owner"] == s["id"]]
    plan = {"version": 1, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
            "machine": os.environ.get("COMPUTERNAME") or "this PC",
            "state_dir": disp(state_dir), "run_dir": disp(run_dir),
            "wait_seconds": wait_seconds, "cancel_seconds": cancel_seconds,
            "sessions": sessions, "repos": [o["repo"] for o in owners], "owners": owners}
    for s in sessions:
        s["message"] = message_for(s, plan)
        s["step4"] = step4_for(s, plan) if s["kind"] == SELF else None
    return plan


def shutdown_exe():
    root = os.environ.get("SystemRoot") or os.environ.get("windir") or "C:/Windows"
    exe = os.path.join(root, "System32", "shutdown.exe")
    return exe if os.path.isfile(exe) else "shutdown"


def shutdown_argv(seconds):
    """The real command. Built here; run only by run_shutdown, only when shutdown_route says real."""
    return [shutdown_exe(), "/s", "/t", str(int(seconds))]


def shutdown_route(seconds, env):
    """(how, argv or reason). Nothing runs here. While STUB_ENV is in `env` the real command is never
    the answer: the stub runs in its place, or, when the stub file is missing, nothing does."""
    if STUB_ENV in env:
        stub = env.get(STUB_ENV) or ""
        if not stub or not os.path.isfile(stub):
            return "refuse", ("%s is set to %r, which is not a file: the shutdown stub is missing, so "
                              "finish stops here (the real shutdown never runs while %s is set)"
                              % (STUB_ENV, stub, STUB_ENV))
        return "stub", [sys.executable, stub] + shutdown_argv(seconds)
    return "real", shutdown_argv(seconds)


def started_by(s):
    """The plan's and the report's note of the session that started this one: information only."""
    return ", started by %s" % s["parent"] if s.get("parent") else ""


def format_plan(plan, dry):
    out = []
    say = out.append
    sessions = plan["sessions"]
    say("SIGN-OFF PLAN%s, %s on %s" % (" (DRY RUN: nothing is sent, written or shut down)" if dry else "",
                                       plan["created"], plan["machine"]))
    say("This machine's open sessions only: %d listed, %d repo%s to check. Each wave waits up to %s (%d s)."
        % (len(sessions), len(plan["repos"]), "" if len(plan["repos"]) == 1 else "s",
           minutes(plan["wait_seconds"]), plan["wait_seconds"]))
    say("Asked: %d. Already wrapped, not asked: %d. Folder gone, not asked: %d."
        % (sum(s["wave"] is not None for s in sessions),
           sum(s["kind"] == WRAPPED for s in sessions), sum(s["kind"] == GONE for s in sessions)))
    for kind, label in ((WRAPPED, "already wrapped, not asked"), (GONE, "folder gone, not asked")):
        for s in sessions:
            if s["kind"] != kind:
                continue
            say('  - "%s" (%s) in %s [%s]: %s' % (
                s["title"], s["id"], s["project"], s["repo"] or s["cwd"] or "no folder", label))
    for wave, label in ((1, "commit first, no push"), (2, "wrap and push")):
        members = [s for s in sessions if s["wave"] == wave]
        say("")
        say("WAVE %d (%s): %d session%s" % (wave, label, len(members), "" if len(members) == 1 else "s"))
        for s in members:
            say("  - \"%s\" (%s) in %s [%s]%s: %s" % (s["title"], s["id"], s["project"], s["repo"] or "no repo",
                                                      started_by(s), state_words(s["state"])))
            say("    message: %s" % s["message"])
    say("")
    me = [s for s in sessions if s["kind"] == SELF]
    for s in me:
        say("THIS SESSION \"%s\" (%s) in %s [%s]: %s" % (s["title"], s["id"], s["project"], s["repo"] or "no repo",
                                                        state_words(s["state"])))
        say("    step 4, after wave 2: %s" % s["step4"])
    if not me:
        say("THIS SESSION: no wrap step (not listed or folder gone)")
    say("")
    say("REPOS checked at the end, with their pusher or no pusher:")
    by_id = {s["id"]: s for s in sessions}
    for o in plan["owners"]:
        say("  - %s" % who_pushes(o, by_id))
    say("")
    say("SHUTDOWN after the report: shutdown /s /t %d (%s); cancel with: shutdown /a"
        % (plan["cancel_seconds"], disp(shutdown_exe())))
    return "\n".join(out)


# ---------------------------------------------------------------- records and the report

def session_outcome(record):
    """(ANSWERED | FAILED | NEVER, detail) from one record file."""
    try:
        with open(record, "rb") as f:
            data = f.read()
    except OSError:
        return NEVER, ""
    if not data:
        return NEVER, ""
    text = data.decode("utf-8", "replace").lstrip("\ufeff").strip()
    if not text:
        return FAILED, "the record holds no OK or FAILED line"
    first = text.splitlines()[0].strip()
    if re.match(r"(?i)ok\b", first):
        return ANSWERED, first[2:].strip(" :-")
    return FAILED, re.sub(r"(?i)^failed\b[\s:-]*", "", first) or first


def render_report(plan, outcomes, repo_states, now, shutdown_note):
    """The report's text. `outcomes` maps a session id to (ANSWERED | FAILED | NEVER, detail)."""
    attention, fine = [], []
    when = time.strftime("%H:%M", now)
    for s in plan["sessions"]:
        who = "\"%s\" (%s) in %s%s" % (s["title"], s["id"], s["project"], started_by(s))
        if s["kind"] == WRAPPED:
            fine.append("already wrapped, not asked: %s" % who)
            continue
        if s["kind"] == GONE:
            attention.append("folder gone, not asked: %s: %s" % (who, s["cwd"]))
            continue
        how, detail = outcomes.get(s["id"], (NEVER, ""))
        if how == ANSWERED:
            fine.append("session answered: %s" % who)
        elif how == FAILED:
            attention.append("session failed: %s: %s" % (who, detail))
        else:
            attention.append("session never answered: %s: no record by %s (each wave waited up to %s)"
                             % (who, when, minutes(plan["wait_seconds"])))
    for st in repo_states:
        problems = repo_problems(st)
        attention.extend(problems)
        if not problems:
            fine.append("repo clean and pushed: %s on %s" % (st["path"], st["branch"]))
    lines = ["# Sign-off %s on %s" % (time.strftime("%Y-%m-%d %H:%M", now), plan["machine"]), "",
             "Needs attention: %d. A session that never answered and a repo left dirty or ahead are named "
             "here and did not stop the shutdown." % len(attention), "", "## Needs attention", ""]
    lines += ["- " + a for a in attention] or ["- nothing"]
    lines += ["", "## Fine", ""] + (["- " + f for f in fine] or ["- nothing"])
    lines +=["", "## Shutdown", "", shutdown_note, "", "Run folder: %s" % plan["run_dir"], ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- subcommands

def state_dir_from(arg):
    return os.path.abspath(os.path.expanduser(arg or os.environ.get(STATE_ENV) or "~/.claude/run/signoff"))


def fresh_path(base, suffix=""):
    """`base + suffix`, or the first of base-2, base-3 ... that does not exist yet."""
    path, n = base + suffix, 2
    while os.path.exists(path):
        path, n = "%s-%d%s" % (base, n, suffix), n + 1
    return path


def cmd_plan(args):
    if args.wait <= 0:
        raise Usage("--wait must be above 0 seconds")
    if args.cancel < MIN_CANCEL:
        raise Usage("--cancel must be at least %d seconds, so there is a window to cancel in" % MIN_CANCEL)
    helper("git_child_env.py", "signoff_git_child_env")
    helper("wait-started-sessions.py", "signoff_wait_started_sessions")
    sessions, extra = read_sessions(args.sessions)
    state_dir = state_dir_from(args.state_dir)
    run_dir = fresh_path(os.path.join(state_dir, "runs", time.strftime("%Y-%m-%d-%H%M%S")))
    plan = build_plan(sessions, extra, args.wait, args.cancel, state_dir, run_dir)
    print(format_plan(plan, args.dry_run))
    if args.dry_run:
        return EXIT_OK
    os.makedirs(os.path.join(run_dir, "records"))
    write_text(os.path.join(run_dir, PLAN_FILE), json.dumps(plan, indent=1, ensure_ascii=False) + "\n")
    me = disp(os.path.abspath(__file__))
    print("")
    print("RUN %s" % disp(run_dir))
    print("NEXT, in order (send each wave's messages before its wait):")
    for wave in (1, 2):
        if any(s["wave"] == wave for s in plan["sessions"]):
            print("  python \"%s\" wait --run \"%s\" --wave %d" % (me, disp(run_dir), wave))
    print("  python \"%s\" finish --run \"%s\" --shutdown" % (me, disp(run_dir)))
    return EXIT_OK


def load_plan(run_dir):
    path = os.path.join(run_dir, PLAN_FILE)
    try:
        with open(path, "r", encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, ValueError) as e:
        raise Usage("no readable plan in %s (%s): run plan first" % (run_dir, e))
    if not isinstance(plan, dict) or plan.get("version") != 1 or not isinstance(plan.get("sessions"), list):
        raise Usage("%s is not a sign-off plan" % path)
    return plan


def cmd_wait(args):
    plan = load_plan(args.run)
    if args.interval <= 0:
        raise Usage("--interval must be above 0 seconds")
    wss = helper("wait-started-sessions.py", "signoff_wait_started_sessions")
    members = [s for s in plan["sessions"] if s["wave"] == args.wave]
    if not members:
        print("WAVE %d: no sessions, nothing to wait for" % args.wave)
        return EXIT_OK
    deadline = plan["wait_seconds"]
    print("WAVE %d: waiting up to %s (%d s) for %d session%s, checking every %g s"
          % (args.wave, minutes(deadline), deadline, len(members), "" if len(members) == 1 else "s",
             args.interval))
    sys.stdout.flush()
    by_id = {s["id"]: s for s in members}

    def check(sid):
        return "DONE %s" % sid if wss.has_record(by_id[sid]["record"]) else None

    done = wss.wait([s["id"] for s in members], check, deadline, args.interval)
    for s in members:
        if s["id"] in done:
            how, detail = session_outcome(s["record"])
            print("DONE %s \"%s\": %s%s" % (s["id"], s["title"], how, (": " + detail) if detail else ""))
    missing = [s for s in members if s["id"] not in done]
    for s in missing:
        print("MISSING %s \"%s\": no record within %d s" % (s["id"], s["title"], deadline))
    return EXIT_FAILED if missing else EXIT_OK


def cmd_finish(args):
    plan = load_plan(args.run)
    route = None
    if args.shutdown:
        how, value = shutdown_route(plan["cancel_seconds"], os.environ)
        if how == "refuse":
            raise Usage(value)
        route = (how, value)
    outcomes = {s["id"]: session_outcome(s["record"]) for s in plan["sessions"]
                if s["kind"] not in (WRAPPED, GONE)}
    states = [repo_state(p) for p in plan["repos"]]
    now = time.localtime()
    if route is None:
        note = "Not requested: finish ran without --shutdown, so the PC stays on."
    else:
        off = time.strftime("%H:%M", time.localtime(time.mktime(now) + plan["cancel_seconds"]))
        note = ("`shutdown /s /t %d` runs right after this report is written: the PC turns off about %s. "
                "Cancel with `shutdown /a` before then. A timed shutdown closes open apps without asking "
                "to save.%s" % (plan["cancel_seconds"], off,
                                " (A test stub stands in for shutdown.exe.)" if route[0] == "stub" else ""))
    text = render_report(plan, outcomes, states, now, note)
    state_dir = plan["state_dir"]
    try:
        os.makedirs(state_dir, exist_ok=True)
        report = fresh_path(os.path.join(state_dir, time.strftime("%Y-%m-%d-%H%M", now)), ".md")
        write_text(report, text)
        write_text(os.path.join(state_dir, "latest.md"), text)
    except OSError as e:
        raise Usage("the report could not be written in %s (%s)" % (state_dir, e))
    attention = text.split("## Needs attention", 1)[1].split("## Fine", 1)[0]
    print("REPORT %s" % disp(report))
    print("LATEST %s" % disp(os.path.join(state_dir, "latest.md")))
    print("NEEDS ATTENTION:%s" % attention.rstrip())
    if route is None:
        print("SHUTDOWN not requested (no --shutdown)")
        return EXIT_OK
    print("SHUTDOWN in %d s: shutdown /s /t %d. Cancel with: shutdown /a"
          % (plan["cancel_seconds"], plan["cancel_seconds"]))
    sys.stdout.flush()
    rc, detail = run_shutdown(route[1])         # the last thing finish does
    if rc != 0:
        print("SHUTDOWN FAILED (rc=%d): %s" % (rc, detail))
        return EXIT_FAILED
    return EXIT_OK


def run_shutdown(argv):
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return 1, str(e)
    return r.returncode, ((r.stderr or "") + (r.stdout or "")).strip()


def parser():
    p = argparse.ArgumentParser(prog="signoff.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command")
    a = sub.add_parser("plan", help="build and print the plan")
    a.add_argument("--sessions", required=True)
    a.add_argument("--dry-run", action="store_true")
    a.add_argument("--wait", type=int, default=DEFAULT_WAIT)
    a.add_argument("--cancel", type=int, default=DEFAULT_CANCEL)
    a.add_argument("--state-dir")
    b = sub.add_parser("wait", help="wait for one wave's records")
    b.add_argument("--run", required=True)
    b.add_argument("--wave", type=int, choices=(1, 2), required=True)
    b.add_argument("--interval", type=float, default=DEFAULT_INTERVAL)
    c = sub.add_parser("finish", help="check, report, and with --shutdown shut down")
    c.add_argument("--run", required=True)
    c.add_argument("--shutdown", action="store_true")
    return p


def main(argv=None):
    args = parser().parse_args(sys.argv[1:] if argv is None else list(argv))
    if not args.command:
        parser().print_help()
        return EXIT_USAGE
    try:
        return {"plan": cmd_plan, "wait": cmd_wait, "finish": cmd_finish}[args.command](args)
    except Usage as e:
        sys.stderr.write("%s: %s\n" % (TOOL, e))
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
