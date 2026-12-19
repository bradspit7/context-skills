#!/usr/bin/env python3
"""file-inbox.py -- atomically append ONE new file as a commit on a target branch of a
shared git repo, safe for 2-4 concurrent Claude sessions in the same checkout.

Why this exists: the central tooling repo is a single working tree that 2-4 sessions
commit to at once (reflect-upgrades inbox filings). A bare `git add`/`git commit` there
(a) sweeps another session's staged index into your commit, and (b) lands on whatever
branch happens to be checked out. This helper removes both hazards STRUCTURALLY -- it
never uses the shared index and it targets the branch by name:

  hash blob -> loop { read tip -> refuse if dest already exists -> build the new tree in a
  THROWAWAY index (GIT_INDEX_FILE=<temp>) -> commit-tree onto the tip -> compare-and-swap
  `update-ref refs/heads/<branch> <new> <old>` -> on CAS failure (a concurrent tip move)
  re-read the tip and retry } -> if the branch is checked out, materialize the one new file
  into that worktree's index+worktree additively (skew-free) so `git status` stays clean.

Properties (pinned by the central tooling repo's tests/test-file-inbox.py, not published
here): sweep-immune (temp index), branch-correct (CAS
on the named ref), race-safe (CAS retry), fail-closed on a name collision. The collision
guard checks THREE surfaces before filing -- the committed tree at the tip, the index of
the worktree holding <branch>, and that worktree's on-disk path (G#181 harden 2026-08-08;
the original checked the committed tree only, while claiming more). Honest limits: the
guard is check-then-act, so a same-path file created by a concurrent session BETWEEN the
check and the CAS remains a narrow race the CAS itself does not close (the CAS detects tip
moves, not worktree writes); and the FILING never touches the shared index (it cannot
SWEEP another session's staged work), which is a different, stronger property than "cannot
conflict" -- the old docstring conflated the two. Worktree materialization after a landed
CAS is best-effort BY DESIGN and never fails the filing (deliberate, documented tradeoff).

NAME ALLOCATION (--auto-name, G#254). A caller that builds DOCKET-INBOX-<date>-<project>.md
from its own clone's view cannot see a sibling MACHINE's unpushed filing, so two unsynced
machines pick the same name and collide add/add at the next pull (measured five times).
--auto-name allocates DOCKET-INBOX-<date>-<project>-<host>.md, where <host> is this machine's
name lower-cased with every run of other characters turned into one hyphen (My_Desktop ->
my-desktop; a name with no safe character becomes h<8 hex of its sha1>). Two machines can
therefore never derive the same name; a repeat on the SAME clone takes the next free -2, -3,
... suffix, checked against the same three surfaces as the collision guard, inside the CAS
loop. --dest keeps working exactly as before (a collision there still fails closed).

LESSONS (--lesson, U2). The content must open with a front-matter block naming
origin_project, route (a|b|c|d), mechanism and target -- and, for route b, second_bite:
<project>:<row id>, a row in ANOTHER project's real docket files. The check lives in
upgrade_bar.py next to this file (the same module central ingest uses for the G#846 bar)
and runs BEFORE any git object is written: a refused lesson leaves no blob and no ref move.
With --lesson and --auto-name, --project defaults to origin_project and must agree with it.
Without --lesson the content is opaque bytes, as before (guard cards, handbacks).

Usage:
  python file-inbox.py --repo <path> --branch <name> --dest <repo-relative-path>
                       --message <commit-message> --content <path-to-content-file>
  python file-inbox.py --repo <path> --branch <name> --auto-name --project <name>
                       [--date YYYY-MM-DD] --message <msg> --content <file> [--lesson]
The FILED line on stdout names the path that was used -- that line is the receipt.
Test seams (never set in production): FILE_INBOX_TEST_RACE_ONCE, FILE_INBOX_TEST_HOSTNAME.
"""
import argparse
import datetime
import hashlib
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

MAX_CAS_RETRIES = 25
MATERIALIZE_RETRIES = 5
MATERIALIZE_BACKOFF = 0.05  # seconds, linear backoff on index.lock contention
MAX_NAME_SUFFIX = 99       # --auto-name tries <name>.md, <name>-2.md ... <name>-99.md

# The commit responsibility record's stamp: this helper's own commits carry the Claude-Session trailer
# of the session running it, by the protocol of bash-guard's session-trailer card. Kept byte-identical
# in land-build.py, park-worktree.py and file-inbox.py (the central tooling repo's tests/test-session-stamp.py).
SESSION_TRAILER_KEY = "Claude-Session"
SESSION_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def session_stamp(env=None):
    """(config, trailer): git's `-c` arguments and the `--trailer` arguments that stamp a NEW
    commit with this session's Claude-Session trailer, or ([], []) when there is no valid id.
    The ids are CLAUDE_CODE_SESSION_ID (a UUID, required) and CLAUDE_CODE_HOST_SESSION_ID
    (local_<UUID>, optional; a malformed one stamps nothing). With neither set, as when someone
    runs the helper by hand, nothing is added. The per-key settings override any general
    trailer.* config: the trailer lands at the end and replaces one the message already holds."""
    env = os.environ if env is None else env
    cli = env.get("CLAUDE_CODE_SESSION_ID") or ""
    app = env.get("CLAUDE_CODE_HOST_SESSION_ID") or ""
    if not re.fullmatch(SESSION_UUID, cli) or (
            app and not re.fullmatch("local_" + SESSION_UUID, app)):
        return [], []
    k = SESSION_TRAILER_KEY
    config = ["-c", "trailer.%s.where=end" % k, "-c", "trailer.%s.ifExists=replace" % k,
              "-c", "trailer.%s.ifMissing=add" % k]
    return config, ["--trailer", "%s: %s" % (k, cli + (" " + app if app else ""))]


def _die(msg: str) -> "None":
    print(f"file-inbox: {msg}", file=sys.stderr)
    raise SystemExit(1)


def _git(repo: Path, *args: str, index: Path | None = None, check: bool = True,
         input_bytes: bytes | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    cp = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, env=env, input=input_bytes,
    )
    if check and cp.returncode != 0:
        _die(f"git {' '.join(args)} failed (rc={cp.returncode}): {cp.stderr.decode(errors='replace').strip()}")
    return cp


def _worktree_on_branch(repo: Path, branch: str) -> Path | None:
    """Return the path of the worktree whose HEAD is refs/heads/<branch>, or None."""
    out = _git(repo, "worktree", "list", "--porcelain").stdout.decode(errors="replace")
    cur_path: str | None = None
    for line in out.splitlines():
        if line.startswith("worktree "):
            cur_path = line[len("worktree "):]
        elif line.startswith("branch ") and cur_path is not None:
            if line[len("branch "):].strip() == f"refs/heads/{branch}":
                return Path(cur_path)
        elif not line.strip():
            cur_path = None
    return None


def _materialize_if_checked_out(repo: Path, branch: str, dest: str, blob: str,
                                commit: str | None = None) -> None:
    """If <branch> is checked out, add the one new file to THAT worktree's index+worktree so
    HEAD==index==worktree for it (no spurious staged-deletion) and on-disk bytes match what
    `git checkout` writes in that worktree (`core.autocrlf`, `.gitattributes` `eol=...`, binary).

    BEST-EFFORT by contract: the CAS has ALREADY landed the commit before this runs, so a
    failure here must NEVER fail the filing. git's index.lock is fail-fast (die-on-exist), NOT
    a queue -- it does not serialize concurrent index writers; a session holding it just makes
    `update-index` fail. Using a throwaway index with `checkout-index` writes the working copy
    through git's own checkout conversion without touching `index.lock`, and the retry loop
    below makes the shared index converge. On ultimate contention we WARN and return non-fatally:
    the commit is safely on the branch, and the only residue is a transient status skew any later
    `git add`/status clears. The op is purely additive (one uniquely-named path), so it never
    disturbs another session's entries. `checkout-index` runs WITHOUT -f: the collision guard
    already refused an existing dest, so a file there now appeared in the check-then-act window,
    and git's "already exists, no checkout" refusal keeps its bytes and takes the WARNING path."""
    wt = _worktree_on_branch(repo, branch)
    if wt is None:
        return
    attr_src = commit or f"refs/heads/{branch}"
    with tempfile.TemporaryDirectory(prefix="file-inbox-wt-") as td:
        wt_index = Path(td) / "index"
        up = _git(wt, "update-index", "--add", "--cacheinfo", f"100644,{blob},{dest}",
                  index=wt_index, check=False)
        co = (_git(wt, f"--attr-source={attr_src}", "checkout-index", "--", dest,
                   index=wt_index, check=False)
              if up.returncode == 0 else up)
    if co.returncode != 0:
        print(f"file-inbox: WARNING -- commit landed on {branch} but worktree checkout failed "
              f"for {dest}: {co.stderr.decode(errors='replace').strip()}", file=sys.stderr)
        return
    for attempt in range(MATERIALIZE_RETRIES):
        cp = _git(wt, "update-index", "--add", "--cacheinfo", f"100644,{blob},{dest}", check=False)
        if cp.returncode == 0:
            _git(wt, "update-index", "-q", "--refresh", "--", dest, check=False)
            return
        time.sleep(MATERIALIZE_BACKOFF * (attempt + 1))
    print(f"file-inbox: WARNING -- commit landed on {branch} but the worktree index update lost "
          f"the index.lock race for {dest}; run `git add {dest}` to clear the transient skew.",
          file=sys.stderr)


def _collision(repo: Path, branch: str, old: str, dest: str) -> "str | None":
    """Why `dest` is taken on <branch>, or None if it is free on all three surfaces."""
    if _git(repo, "cat-file", "-e", f"{old}:{dest}", check=False).returncode == 0:
        return f"dest '{dest}' already exists on {branch} ({old[:10]}); refusing to clobber"
    # G#181 harden: the committed tree is only one of three surfaces a
    # same-named file can occupy. A file STAGED at dest (another session's
    # in-flight work) or sitting UNTRACKED at dest in the worktree holding
    # <branch> would be silently shadowed or clobbered by materialization.
    # Fail closed on both. Check-then-act: a file created between this
    # check and the CAS remains a narrow race (stated in the docstring).
    wt = _worktree_on_branch(repo, branch)
    if wt is not None:
        staged = _git(wt, "ls-files", "--", dest, check=False).stdout.decode(errors="replace").strip()
        if staged:
            return (f"dest '{dest}' is already in the index of the worktree on {branch} ({wt}); "
                    f"refusing to clobber another session's in-flight file")
        if (wt / dest).exists():
            return (f"dest '{dest}' already exists on disk in the worktree on {branch} ({wt}); "
                    f"refusing to clobber an untracked file")
    return None


def _slug(text: str) -> str:
    """Lower-case, with every run of characters outside [a-z0-9] turned into one hyphen."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def host_token(name: "str | None" = None) -> str:
    """This machine's name as a filename-safe token (My_Desktop -> my-desktop)."""
    raw = name if name is not None else (os.environ.get("FILE_INBOX_TEST_HOSTNAME")
                                         or socket.gethostname()
                                         or os.environ.get("COMPUTERNAME", ""))
    tok = _slug(raw)
    if tok:
        return tok
    # No safe character at all: still one token per machine, never a shared empty one.
    return "h" + hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:8]


def auto_names(day: str, project: str, host: str):
    """DOCKET-INBOX-<date>-<project>-<host>.md, then -2 ... -MAX_NAME_SUFFIX."""
    stem = f"DOCKET-INBOX-{day}-{project}-{host}"
    yield f"{stem}.md"
    for n in range(2, MAX_NAME_SUFFIX + 1):
        yield f"{stem}-{n}.md"


def _load_bar():
    """upgrade_bar.py from THIS script's directory (repo and ~/.claude alike), by path.

    compile+exec rather than a bytecode-cached import, so a same-size edit of the module is
    always the code that runs (G#130). Missing -> refuse: a lesson that cannot be checked is
    not filed unchecked.
    """
    path = Path(__file__).resolve().parent / "upgrade_bar.py"
    if not path.is_file():
        _die(f"--lesson needs upgrade_bar.py next to this script ({path}); it is missing, so "
             f"the lesson cannot be checked -- refusing rather than filing it unchecked")
    mod = types.ModuleType("upgrade_bar")
    mod.__file__ = str(path)
    try:
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), mod.__dict__)
    except Exception as e:
        _die(f"--lesson could not load upgrade_bar.py ({path}): {type(e).__name__}: {e}")
    return mod


def main() -> int:
    ap = argparse.ArgumentParser(description="atomic concurrent-safe inbox filer "
                                             "(see the module docstring for --auto-name and --lesson)")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--branch", required=True)
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--dest", help="repo-relative path for the new file")
    where.add_argument("--auto-name", action="store_true",
                       help="allocate DOCKET-INBOX-<date>-<project>-<host>.md (next free -N on a repeat)")
    ap.add_argument("--project", help="project label for --auto-name (default with --lesson: origin_project)")
    ap.add_argument("--date", help="YYYY-MM-DD for --auto-name (default: today, local time)")
    ap.add_argument("--message", required=True)
    ap.add_argument("--content", required=True, help="path to the file holding the new content")
    ap.add_argument("--lesson", action="store_true",
                    help="require lesson front matter (origin_project, route, mechanism, target; "
                         "route b: second_bite <project>:<row id>) and refuse before writing anything")
    args = ap.parse_args()

    repo = Path(args.repo).resolve()
    if not (repo / ".git").exists() and not repo.joinpath(".git").is_file():
        # a linked worktree has a .git FILE; a normal repo has a .git DIR -- allow either,
        # and otherwise let git itself report a clean error.
        pass
    branch = args.branch
    ref = f"refs/heads/{branch}"
    content_bytes = Path(args.content).read_bytes()

    # --lesson: validate BEFORE hash-object, so a refused lesson writes no object and moves
    # no ref -- and outside the CAS loop, so it runs once, not once per retry.
    origin = None
    if args.lesson:
        try:
            text = content_bytes.decode("utf-8")
        except UnicodeDecodeError:
            _die("--lesson content is not UTF-8 text")
        meta, why = _load_bar().lesson_text_violation(text)
        if why:
            _die("REFUSED lesson -- " + why.replace("\n", "\n    "))
        origin = str(meta.get("origin_project") or "").strip()

    if args.auto_name:
        if args.project:
            project = _slug(args.project)
            if origin is not None and project != _slug(origin):
                _die(f"--project {args.project!r} disagrees with the lesson's origin_project "
                     f"{origin!r}; the inbox name must say which project filed it")
        elif origin:
            project = _slug(origin)
        else:
            _die("--auto-name needs --project (or --lesson front matter naming origin_project)")
        if not project:
            _die(f"--project {args.project!r} has no filename-safe character")
        day = args.date or datetime.date.today().isoformat()
        # The string itself becomes part of the committed name, so its SHAPE is checked, not
        # only that it parses: fromisoformat also reads '20260923' and ISO week dates
        # ('2026-W39-3'), which no reader of inbox names understands.
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                raise ValueError(day)
            datetime.date.fromisoformat(day)
        except ValueError:
            _die(f"--date must be YYYY-MM-DD, got {day!r}")
        host = host_token()
        dest = None
    else:
        if args.project or args.date:
            _die("--project and --date only apply with --auto-name")
        dest = args.dest.replace("\\", "/").strip("/")
        if not dest:
            _die("--dest must be a non-empty repo-relative path")

    # commit-tree takes no --trailer, so a stamped message goes through interpret-trailers first, with
    # --no-divider: otherwise a `---` line in the message ends it, and the trailer parses as none. Its
    # output goes to commit-tree intact: -m only adds a missing final LF, so terminal blank lines the
    # message had are kept (Codex 20261029-205750-8787e3).
    message = args.message
    config, trailer = session_stamp()
    if trailer:
        message = _git(repo, *config, "interpret-trailers", "--no-divider", *trailer,
                       input_bytes=message.encode("utf-8")).stdout.decode("utf-8")

    for _attempt in range(MAX_CAS_RETRIES):
        rev = _git(repo, "rev-parse", "--verify", "--quiet", ref, check=False)
        if rev.returncode != 0:
            _die(f"branch '{branch}' does not exist in {repo}")
        old = rev.stdout.decode().strip()

        if args.auto_name:
            # Re-allocated on every attempt: a concurrent session may have taken the name
            # between our last look and a lost CAS.
            dest = None
            for cand in auto_names(day, project, host):
                if _collision(repo, branch, old, cand) is None:
                    dest = cand
                    break
            if dest is None:
                _die(f"no free inbox name for {day}/{project}/{host} up to -{MAX_NAME_SUFFIX}")
        else:
            taken = _collision(repo, branch, old, dest)
            if taken:
                _die(taken)

        # Write the blob the way git would for `dest` on `<branch>` (`--path` applies
        # the target branch's `.gitattributes`, e.g. `* text eol=lf`, so a CRLF content
        # file commits as LF and leaves `git status` clean).
        blob = _git(
            repo, f"--attr-source={old}", "hash-object", "-w", "--path", dest, "--stdin",
            input_bytes=content_bytes,
        ).stdout.decode().strip()

        with tempfile.TemporaryDirectory(prefix="file-inbox-idx-") as td:
            tmp_index = Path(td) / "index"
            _git(repo, "read-tree", old, index=tmp_index)
            _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{dest}", index=tmp_index)
            tree = _git(repo, "write-tree", index=tmp_index).stdout.decode().strip()

        commit = _git(repo, "commit-tree", tree, "-p", old, "-m", message).stdout.decode().strip()

        # Test seam: deterministically inject a concurrent tip move before the CAS. The value
        # is a PATH to a Python script, run WITHOUT a shell (no shell=True -> no injection
        # surface). Set by tests/test-file-inbox.py only; no production path sets it.
        race = os.environ.get("FILE_INBOX_TEST_RACE_ONCE")
        if race:
            subprocess.run([sys.executable, race], check=False)

        cas = _git(repo, "update-ref", ref, commit, old, check=False)
        if cas.returncode == 0:
            _materialize_if_checked_out(repo, branch, dest, blob, commit)
            print(f"FILED {commit[:10]} {branch}:{dest}")
            return 0
        # CAS lost the race -- a concurrent session advanced the tip. Re-read and retry.

    _die(f"gave up after {MAX_CAS_RETRIES} CAS retries ({branch} is moving too fast)")
    return 1  # unreachable


if __name__ == "__main__":
    raise SystemExit(main())
