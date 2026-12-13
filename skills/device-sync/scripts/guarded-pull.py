#!/usr/bin/env python
"""Preflight every named checkout before pulling any. Default to a local check."""
import argparse
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")


class Refused(Exception):
    pass


def git(root, *args, timeout=120):
    # A credential helper or Git transport can print secrets. Never echo raw errors,
    # URLs, process exceptions or the argv. Keep paths in the caller's diagnostics.
    p = subprocess.run(["git", *args], cwd=root, capture_output=True,
                       encoding="utf-8", errors="strict", stdin=subprocess.DEVNULL,
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), timeout=timeout)
    if p.returncode:
        raise Refused(f"git {args[0]} failed (exit {p.returncode})")
    return p.stdout.rstrip("\r\n")


def identity(url):
    # HTTPS and the two standard SSH forms identify the same GitHub repository.
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
                         r"([\w.-]+/[\w.-]+?)(?:\.git)?/?", url, re.ASCII)
    return ("github", match[1].lower()) if match else ("exact", url)


def merging(root):
    return Path(git(root, "rev-parse", "--path-format=absolute", "--git-path", "MERGE_HEAD")).exists()


def check(root, local, upstream, url):
    if not root.is_dir() or not (root / ".git").exists():
        raise Refused("missing repository root")
    if not Path(git(root, "rev-parse", "--show-toplevel")).samefile(root):
        raise Refused("wrong repository root")
    # Someone's open merge may hold hand-resolved files: never fetch into it or advise an abort.
    if merging(root):
        raise Refused("a merge was already in progress here; finish it by hand first")
    branch = git(root, "rev-parse", "--symbolic-full-name", "HEAD")
    if branch != "refs/heads/" + local:
        raise Refused(f"wrong or detached branch (expected {local})")
    remote, _, target = upstream.partition("/")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", remote) or not target:
        raise Refused("expected upstream in remote/branch form")
    tracked = "refs/remotes/" + upstream
    try:
        valid = (git(root, "config", "--get-all", f"branch.{local}.remote") == remote
                 and git(root, "config", "--get-all", f"branch.{local}.merge") == "refs/heads/" + target
                 and git(root, "rev-parse", "--symbolic-full-name", "@{upstream}") == tracked)
        tip = git(root, "rev-parse", "--verify", tracked + "^{commit}")
    except Refused:
        valid = False
    if not valid:
        raise Refused(f"missing or wrong upstream (expected {upstream})")
    configured = git(root, "remote", "get-url", "--all", remote)
    if any(re.match(r"https?://[^/]*@", u, re.I) for u in (url, configured)):
        raise Refused("remote URL carries a credential; use a credential-free URL")
    if identity(configured) != identity(url):
        raise Refused("remote URL differs from the declared repository")
    return remote, target, tracked, tip


def protect_untracked(root, start, tip):
    # --no-overwrite-ignore protects fast-forwards, but Git's ort strategy
    # can still replace ignored files on a true merge. Inspect new paths only.
    base = git(root, "merge-base", start, tip)
    if base == start or base == tip:
        return
    added = git(root, "diff", "--no-renames", "--name-only", "--diff-filter=A", "-z", base, tip)
    for name in filter(None, added.split("\0")):
        path = root / name
        # A file may replace a directory (or vice versa). Ask Git about
        # untracked files including ignored ones only under an existing entry.
        for parent in path.parents:
            if parent == root:
                break
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
                path = parent
        if os.path.lexists(path) and git(root, "--literal-pathspecs", "ls-files", "--others",
                                        "-z", "--", path.relative_to(root).as_posix()):
            raise Refused("incoming path would overwrite local untracked or ignored work")


def fetch(repo, timeout):
    root = repo[0]
    remote, target, tracked, old = check(*repo)
    # Keep the last accepted tip intact until we have proved ancestry, even on
    # servers allowing rewrites. A private ref avoids shared FETCH_HEAD races.
    incoming = "refs/device-sync/" + uuid.uuid4().hex
    git(root, "fetch", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules",
        "--refmap=", remote, "refs/heads/" + target + ":" + incoming, timeout=timeout)
    tip = git(root, "rev-parse", "--verify", incoming + "^{commit}")
    try:
        if old != tip:
            try:
                git(root, "merge-base", "--is-ancestor", old, tip)
            except Refused:
                raise Refused("tracking history changed direction, inspect before merging") from None
        if check(*repo)[3] != old:
            raise Refused("tracking ref changed during fetch")
        git(root, "update-ref", tracked, tip, old)
    finally:
        git(root, "update-ref", "-d", incoming, tip)
    if check(*repo)[3] != tip:
        raise Refused("tracking ref changed before merge")
    return tip


def pull(repo):
    root, local, upstream, _ = repo
    tip = fetch(repo, 120)
    start = git(root, "rev-parse", "HEAD")
    protect_untracked(root, start, tip)
    try:
        git(root, "merge", "--ff", "--no-edit", "--no-autostash", "--no-overwrite-ignore", tip)
    except Refused:
        # This run's merge (the check above refused an earlier one) stopped on a
        # conflict or a hook refusing the merge commit, and is left open.
        if merging(root):
            raise Refused("merge IN PROGRESS: resolve it per device-sync Step 1a, "
                          "or run git merge --abort") from None
        raise
    if check(*repo)[3] != tip:
        raise Refused("tracking ref changed during merge")
    head = git(root, "rev-parse", "HEAD")
    git(root, "merge-base", "--is-ancestor", tip, head)
    state = "CURRENT" if head == start else "FAST-FORWARD" if head == tip else "MERGED"
    print(f"{state} {root} ({local}, {upstream}) {start[:12]}..{head[:12]}")
    if start != head:
        changes = git(root, "diff", "--name-status", "--diff-filter=DR", "-M", start, head)
        if changes:
            print(changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync-repo", nargs=4, action="append", required=True,
                        metavar=("PATH", "BRANCH", "UPSTREAM", "URL"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-remote", type=int, metavar="SECONDS",
                      help="refresh tracking with a bounded verified fetch, without merging")
    mode.add_argument("--apply", action="store_true", help="fetch and merge after preflight")
    args = parser.parse_args()
    if args.check_remote is not None and args.check_remote < 1:
        parser.error("fetch timeout must be positive")
    repos = [(Path(root).expanduser(), *rest) for root, *rest in args.sync_repo]
    done = 0
    try:
        for repo in repos:
            if any(k in os.environ for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR",
                                            "GIT_INDEX_FILE", "GIT_NAMESPACE", "GIT_OBJECT_DIRECTORY")):
                raise Refused("Git environment overrides the checkout")
            check(*repo)
            print(f"CHECKED {repo[0]} ({repo[1]}, {repo[2]})")
        if args.apply or args.check_remote:
            for repo in repos:
                if args.apply:
                    pull(repo)
                else:
                    fetch(repo, args.check_remote)
                done += 1
    except (Refused, OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
        reason = str(exc) if isinstance(exc, Refused) else type(exc).__name__
        for pending in repos[done:]:
            detail = reason if pending == repo else "skipped after failed check"
            print(f"NOT synced {pending[0]}: {detail}")
        print(f"PARTIAL: {done}/{len(repos)} confirmed. Skip bootstrap and memory sync.")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
