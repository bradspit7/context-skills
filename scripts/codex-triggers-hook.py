"""Translate Claude Code events into local review submissions or prompt context."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PLAN_LIMIT = 512 * 1024
WINDOW = 15 * 60  # how recent an unreceipted own commit must be
# git commit's options that write an earlier author date: --amend keeps the amended commit's, the others the named
# commit's. Then the options whose value may be the next word (guard_cards' COMMIT_LONG_ARG and _COMMIT_SHORT_ARG),
# so a message such as `-m "-c ..."` is never read as an option. Abbreviated long options are not read.
KEEPS_DATE_LONG = {"amend", "reuse-message", "reedit-message"}
KEEPS_DATE_SHORT = "Cc"
VALUE_LONG = {"file", "author", "date", "message", "fixup", "squash", "trailer", "template", "cleanup", "unified",
              "inter-hunk-context", "pathspec-from-file"}
VALUE_SHORT = "FmtU"


def commit_top(command, cwd, tool, triggers):
    import hooklib  # sibling in both the checkout and the flat install

    tops = set()
    git_dirs = set()
    for call in hooklib.git_calls(command, cwd, tool):
        if not call.sub_fixed:
            return None
        if call.sub != "commit":
            continue
        options = {w.value.partition("=")[0] for w in call.args[:call.sub_index]}
        assignments = dict(hooklib.prefix_assigns(call.cmd))
        # An unresolved --git-dir falls back to the cwd in git_calls. A --work-tree
        # alone names the files, while Git still takes its repository from elsewhere.
        redirected = options & {"--git-dir", "--work-tree"} or assignments.keys() & {"GIT_DIR", "GIT_WORK_TREE"}
        if not call.repo or (redirected and not call.gitdir):
            return None
        tops.add(triggers.worktree_top(hooklib.native_path(call.repo)))
        if call.gitdir:
            git_dirs.add(Path(hooklib.native_path(call.gitdir)).resolve())
    if len(tops) != 1:
        return None
    top, = tops
    if git_dirs:
        actual = triggers.git(top, "rev-parse", "--absolute-git-dir", timeout=3)
        if git_dirs != {Path(os.fsdecode(actual).strip()).resolve()}:
            return None
    return top


def keeps_author_date(call):
    """True when this git commit call writes an earlier author date: --amend, -C, -c, --reuse-message or
    --reedit-message, read from its words up to `--` the way git's parse-options reads them."""
    words = iter(call.sub_args())
    for word in words:
        v = word.value
        if v == "--":
            break
        if v.startswith("--"):
            name, eq, _ = v[2:].partition("=")
            if name in KEEPS_DATE_LONG:
                return True
            if name in VALUE_LONG and not eq:
                next(words, None)
        elif v.startswith("-"):
            for i, ch in enumerate(v[1:], 2):
                if ch in KEEPS_DATE_SHORT:
                    return True
                if ch in VALUE_SHORT:  # its value: the rest of the word, else the next word
                    if i == len(v):
                        next(words, None)
                    break
                if ch in "Su":  # an optional value, attached only
                    break
    return False


def own_commits(top, session, triggers, head=None):
    """This session's recent commits in `top`, newest first, as (sha, parents, commit time): those whose
    Claude-Session trailer names it. Never HEAD alone, which a sibling session may have moved. `head` (HEAD's id
    after an amend or a reused message) is exempt from the author-date test."""
    out = triggers.git(top, "log", "-n", "10", "--since=15.minutes.ago",
                       "--format=%H%x00%P%x00%at%x00%ct%x00"
                       "%(trailers:key=Claude-Session,valueonly,separator=%x20)%x00", timeout=3)
    fields = os.fsdecode(out).split("\0")
    oldest = time.time() - WINDOW
    # --since reads the committer date, which a rebase (`git pull --rebase`) resets: a rebased copy of an
    # older commit is not new work, so the author date must be recent too. An amend keeps the author date.
    return [(sha.strip(), parents.split(), int(committed))
            for sha, parents, authored, committed, value in zip(*(fields[i::5] for i in range(5)))
            if session in value.split() and (sha.strip() == head or int(authored) >= oldest)]


def submit_unreceipted(payload, triggers):
    """A commit git printed no `[branch sha]` line for (`-q`, many `-C` forms): the harness gives no receipt,
    so submit this session's own trailer-stamped commits in that repo that no claim has seen yet."""
    import hooklib

    command, cwd, tool = payload["tool_input"]["command"], payload["cwd"], payload["tool_name"]
    calls = [call for call in hooklib.git_calls(command, cwd, tool) if call.sub == "commit"]
    if not calls:
        return
    submitted = 0
    top = commit_top(command, cwd, tool, triggers)
    if top is not None:
        try:
            branch = os.fsdecode(triggers.git(top, "symbolic-ref", "--short", "-q", "HEAD", timeout=3)).strip()
        except subprocess.CalledProcessError:
            branch = ""  # detached HEAD
        session = payload["session_id"]
        repo = triggers.target("commit", top, session, None)["repo"]
        head = None
        if any(keeps_author_date(call) for call in calls):  # a quiet amend of an older own commit is still new work
            head = os.fsdecode(triggers.git(top, "rev-parse", "HEAD", timeout=3)).strip()
        for sha, parents, committed in own_commits(top, session, triggers, head):
            # Any claim, a refusal or a skip included, means an earlier event already submitted it. The key comes
            # from the log line: commit_target costs two git processes, too many per seen commit in a 5 s hook.
            key = triggers.key_of(dict(kind="commit", repo=repo, range=triggers.commit_range(sha, parents)))
            if not triggers.claim(key):
                # The commit time, not now: a manual review run between the commit and this hook covers it.
                triggers.submit(triggers.commit_target(top, sha, branch, session, created=committed))
                submitted += 1
    if not submitted:
        triggers.log("skipped", reason="no-receipt")


def submit_commit(payload, response, triggers):
    receipt = (response.get("gitOperation") or {}).get("commit") or {}
    if not receipt:
        submit_unreceipted(payload, triggers)
        return
    if receipt.get("kind") != "committed" or not receipt.get("sha"):
        return
    top = commit_top(payload["tool_input"]["command"], payload["cwd"], payload["tool_name"], triggers)
    if top is None:
        triggers.log("skipped", reason="ambiguous")
        return
    sha = receipt["sha"]
    target = triggers.commit_target(top, sha, receipt.get("branch") or "", payload["session_id"])
    triggers.submit(target)


def in_plan_folder(path):
    return path.suffix == ".md" and any(
        parent.parts[-3:] == ("docs", "superpowers", "plans") for parent in path.parents)


def submit_saved(payload, triggers):
    path = Path(payload["cwd"]) / payload["tool_input"]["file_path"]
    if not in_plan_folder(path):
        return
    path = path.resolve(strict=True)
    top = triggers.worktree_top(path.parent)
    relative = path.relative_to(top)
    if not in_plan_folder(relative) or not path.is_file():
        return
    with path.open("rb") as src:
        if os.fstat(src.fileno()).st_size > PLAN_LIMIT:
            return
        data = src.read(PLAN_LIMIT)
        if os.fstat(src.fileno()).st_size != len(data):
            return
    text = data.decode("utf-8")
    target = triggers.plan_target(top, relative.as_posix(), text, payload["session_id"])
    triggers.submit(target, text)


def dispatch(payload, triggers):
    event = payload["hook_event_name"]
    tool = payload.get("tool_name")
    cwd, session = payload["cwd"], payload["session_id"]
    if not Path(cwd).is_absolute() or not isinstance(session, str) or not session:
        return
    if event == "UserPromptSubmit":
        context = triggers.deliver(session, cwd)
        if context:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}))
    elif event == "PreToolUse" and tool == "ExitPlanMode":
        text = payload["tool_input"]["plan"]
        target = triggers.plan_target(cwd, "exitplan:" + session, text, session, advisory=True)
        triggers.submit(target, text)
    elif event == "PostToolUse":
        response = payload["tool_response"]
        if not isinstance(response, dict) or any(
                response.get(k) for k in ("error", "is_error", "isError", "interrupted")):
            return
        if tool in ("Bash", "PowerShell"):
            submit_commit(payload, response, triggers)
        elif tool in ("Write", "Edit", "MultiEdit"):
            submit_saved(payload, triggers)


def cannot_matter(payload):
    """A tool call no adapter acts on: not ExitPlanMode, no `commit` in its command, no plan-folder write.
    Decided before the trigger library is imported, since this hook fires on every shell and edit call."""
    if not isinstance(payload, dict) or payload.get("hook_event_name") not in ("PreToolUse", "PostToolUse"):
        return False
    tool_input = payload.get("tool_input")
    if payload.get("tool_name") == "ExitPlanMode" or not isinstance(tool_input, dict):
        return False
    command, path = tool_input.get("command"), tool_input.get("file_path")
    if isinstance(command, str) and "commit" in command.casefold():
        return False
    return not (isinstance(path, str) and in_plan_folder(Path(str(payload.get("cwd"))) / path))


def main():
    # Cover blocked stdin, filesystem I/O and lock contention on Windows as well as POSIX.
    # A killed queue transaction is replayed under the state lock by the next participant.
    timer = threading.Timer(5, os._exit, args=(0,))
    timer.daemon = True
    timer.start()
    try:
        try:
            payload, failure = json.load(sys.stdin.buffer), None
        except Exception as exc:
            payload, failure = None, exc
        if failure is None and cannot_matter(payload):
            return
        import codex_triggers as triggers
        try:
            if failure is not None:
                raise failure
            dispatch(payload, triggers)
        except Exception as exc:
            triggers.log("skipped", reason=type(exc).__name__)
    except Exception:
        pass  # Incomplete install or unwritable log. Never interfere with the tool call.
    finally:
        timer.cancel()


if __name__ == "__main__":
    main()
