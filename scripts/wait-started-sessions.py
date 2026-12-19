#!/usr/bin/env python
"""wait-started-sessions.py -- wait, with ONE call, for the sessions this session started.

    python wait-started-sessions.py <deadline seconds> --record <path pattern>
        [--branch <branch pattern> [--repo <dir>]] [--interval <seconds>] <name> [<name>...]
    python wait-started-sessions.py --archive-ready <conductor folder>
        [--repo <dir>] [--main <ref>]

WHY (measured 2026-11-12). A session that starts other sessions has to know when each one has
finished, and four times in one week it hand-wrote a polling script to find out. Each started session
writes a RECORD when it finishes or stops on a blocker (agent-worktree-base-guard.py puts that line
in its brief); this script waits for those records and names the ones that never came.

PHASE LINES (added 2026-11-22, sweep A3). Before its record, a started session appends one
line `PHASE: <what is done; what is next>` to the same file at each phase boundary (the brief line
tells it to), so a session that stops part-way still says how far it got. A record that holds
PHASE lines and no other non-empty line is NOT done. Any other non-empty line makes it done, so a
record written the old way (OK, FAILED: <why>, any free text) reads exactly as it did. A line
counts as a PHASE line when, stripped, it starts with PHASE: (in capitals). A record is read, on
disk and in a branch's tree alike, by its byte-order mark (UTF-8, UTF-16LE or UTF-16BE: Windows
PowerShell 5.1's `>>` writes UTF-16LE), and as UTF-8 when it has none.

A RECORD IS TRUE ONLY AS OF WHEN IT WAS WRITTEN. The session may have gone on since, so read its
latest messages (or `git log <checked sha>..<branch>`) before relaying or recording its state. The
last line of a clean run says so.

THE RECORD OF A NAME is <path pattern> with the literal token {name} replaced by that name.
  disk mode    (no --branch) the record is a file. A name is done when the file exists, is not
               empty (a 0-byte file is a half-written record) and is not PHASE lines alone. A
               leading ~ is expanded here, because PowerShell hands ~ to python as written.
  branch mode  (--branch <branch pattern>, which may hold {name} too) the record path is relative to
               the root of the repository at --repo (default: the current directory), and a name is
               done when that path is in the tree of that branch's tip commit and what it holds
               there is not PHASE lines alone (an empty file there is done, as it always was). A
               file that is only in the working tree is not done; a branch that does not exist yet
               is not done either, never an error. The tip that was checked is printed with the name.

It checks every --interval seconds (default 15; a fraction is allowed) until every name is done or
<deadline seconds> have passed. A deadline of 0 checks once and never sleeps.

THE DEADLINE BOUNDS THE CHECKS TOO. One clock starts before the first git call. The first pass
checks every name once, whatever the deadline; after it no check starts once the deadline has
passed, and every git call's timeout is the time left, never under 5 seconds and never over 30.

EXIT STATUS AND OUTPUT
  0  every name is done. One line per name, in the order given:
         DONE <name> <record path>                  (disk mode)
         DONE <name> <record path> tip <sha>        (branch mode)
     then the reminder line.
  1  the deadline passed. The DONE lines of the names that finished, then
         MISSING: <name>, <name>
     then, for each missing name whose record held PHASE lines alone when it was last checked, in
     the order given, its last PHASE line, indented two spaces and after the name:
           <name> PHASE: <what is done; what is next>
  2  the command line cannot be run: one line on stderr, nothing waited for. No name; a deadline
     that is not a number or is below 0; an interval of 0 or less; two or more names with no {name}
     in the pattern (they would all wait on one record); --repo without --branch; a name given
     twice; an empty name or pattern; an unknown or repeated option; a branch that starts with '-';
     a --repo that is not a git repository.

It reads and never writes: no file is made, changed or removed, and the only program it runs is git
(branch mode), through git_child_env.py beside it, so an inherited GIT_DIR cannot point it at
another repository.
"""
import codecs
import math
import os
import re
import subprocess
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

TOOL = "wait-started-sessions"
SLOT = "{name}"
DEFAULT_INTERVAL = 15.0
GIT_TIMEOUT = 30            # seconds per git call, at most
MIN_GIT_TIMEOUT = 5         # and at least: a git that is given less cannot answer at all
EXIT_DONE, EXIT_MISSING, EXIT_USAGE = 0, 1, 2
VALUE_FLAGS = ("--record", "--branch", "--repo", "--interval")
REMINDER = ("Each record is true only as of when it was written: read a session's latest messages "
            "(or git log <checked sha>..<branch>) before you relay or record its state.")
_SHA_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
PHASE = "PHASE:"            # a progress line: a record of these alone is not done (sweep A3)
ARCHIVE_FLAGS = ("--archive-ready", "--repo", "--main")
_FAILED_LINE_RE = re.compile(
    r"^(?:#{1,6}\s*)?(?:[-*+]\s+)?(?:\*\*)?(?:status(?::(?:\*\*)?|(?:\*\*)?\s*:)\s*)?(?:\*\*)?(?:failed|blocked|stopped\s+on\s+(?:a\s+)?blocker)\b",
    re.I,
)
_BRANCH_KV_RE = re.compile(
    r"^(?:[-*+]\s+)?(?:\*\*)?branch(?::(?:\*\*)?|(?:\*\*)?\s*:)\s*`?([A-Za-z0-9._/-]+)`?(?:\s|$|,|;|\))",
    re.I,
)
_BRANCH_PROSE_RE = re.compile(
    r"\bon\s+branch\s+(?:`([A-Za-z0-9._/-]+)`|([A-Za-z0-9._/-]+))(?=[.,;)\s]|$)",
    re.I,
)


class Usage(Exception):
    """A command line this script cannot run: one line on stderr, exit 2, nothing waited for."""


def number(text):
    """`text` as a finite float, or None."""
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def parse(argv):
    """(deadline, interval, record, branch, repo, names) from the command line, or raise Usage."""
    given, words = {}, []
    i = 0
    while i < len(argv):
        token = argv[i]
        i += 1
        flag, equals, value = token.partition("=")
        if flag in VALUE_FLAGS:
            if flag in given:
                raise Usage("%s is given twice" % flag)
            if not equals:
                if i >= len(argv):
                    raise Usage("%s needs a value" % flag)
                value = argv[i]
                i += 1
            given[flag] = value
        elif token.startswith("-") and number(token) is None:
            raise Usage("unknown option %s" % token)
        else:
            words.append(token)
    if not words:
        raise Usage("no deadline given")
    deadline = number(words[0])
    if deadline is None or deadline < 0:
        raise Usage("the deadline %r is not a number of seconds, 0 or more" % words[0])
    names = words[1:]
    if not names:
        raise Usage("no session name given")
    interval = DEFAULT_INTERVAL
    if "--interval" in given:
        interval = number(given["--interval"])
        if interval is None or interval <= 0:
            raise Usage("the interval %r is not a number of seconds above 0" % given["--interval"])
    record, branch, repo = given.get("--record"), given.get("--branch"), given.get("--repo")
    if not record:
        raise Usage("--record <path pattern> is needed")
    if branch is not None and not branch:
        raise Usage("--branch is empty")
    if repo is not None and branch is None:
        raise Usage("--repo is read only with --branch")
    if any(not name.strip() for name in names):
        raise Usage("a name is empty")
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise Usage("a name is given twice: %s" % ", ".join(twice))
    if len(names) > 1 and SLOT not in record and SLOT not in (branch or ""):
        raise Usage("%d names but no %s in the pattern, so they would all wait on one record"
                    % (len(names), SLOT))
    if branch is not None:
        dashed = [name for name in names if branch.replace(SLOT, name).startswith("-")]
        if dashed:
            raise Usage("the branch for %s starts with '-', which git would read as an option"
                        % ", ".join(dashed))
    return deadline, interval, record, branch, repo, names


def phase_only(text):
    """The last PHASE line of a record that holds PHASE lines and no other non-empty line, else
    None (the record is done). A record with no non-empty line at all is no PHASE record: it was
    done before PHASE lines existed, and it still is. A byte-order mark is not text."""
    lines = [ln.replace("\ufeff", "").strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    if not lines or any(not ln.startswith(PHASE) for ln in lines):
        return None
    return lines[-1]


# A record's encoding, by its byte-order mark. Windows PowerShell 5.1's `>>` writes UTF-16LE with
# a BOM (measured 2026-11-22: ff fe 50 00 ...), so a PHASE line appended that way read as UTF-8 was
# no PHASE line, and the record read as done after its first progress line (Codex review
# 20261122-153658-f67afd).
_BOMS = ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"),
         (codecs.BOM_UTF16_BE, "utf-16-be"))


def decode_record(data):
    """A record's bytes as text, in both modes: by a UTF-8, UTF-16LE or UTF-16BE byte-order mark
    (the mark dropped), else UTF-8. A byte that does not decode becomes U+FFFD, never an error."""
    for bom, codec in _BOMS:
        if data.startswith(bom):
            return data[len(bom):].decode(codec, "replace")
    return data.decode("utf-8", "replace")


def record_text(path):
    """Disk mode: what the file at `path` holds, as text, when it is a file that holds something;
    None when it is not there, cannot be read, or is empty (a half-written record). The bytes read
    decide, never a size read before them."""
    try:
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return decode_record(data) if len(data) > 0 else None


def has_record(path):
    """Disk mode: `path` is a file that holds something, and not PHASE lines alone."""
    text = record_text(path)
    return text is not None and phase_only(text) is None


def git_timeout(left):
    """Seconds one git call may take with `left` seconds to the deadline: the time left, never
    under MIN_GIT_TIMEOUT and never over GIT_TIMEOUT."""
    return min(GIT_TIMEOUT, max(MIN_GIT_TIMEOUT, left))


class Repo(object):
    """Read-only git in one repository, with the repository-binding environment taken out."""

    def __init__(self, directory, left):
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            from git_child_env import git_child_env
        except Exception as e:  # noqa: BLE001 -- a half-run install: said, never waited on
            raise Usage("git_child_env.py could not be loaded from beside this script (%s)" % e)
        self.directory = directory
        self.left = left            # () -> the seconds left until the deadline
        self.env = git_child_env(GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")

    def run(self, *args):
        """The stdout of one git call as bytes, or None on a non-zero exit, a timeout or a git
        that cannot be run. Bytes, so a record's blob is decoded by decode_record."""
        try:
            r = subprocess.run(["git", "-C", self.directory] + list(args), env=self.env,
                               stdin=subprocess.DEVNULL, capture_output=True,
                               timeout=git_timeout(self.left()))
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        return r.stdout if r.returncode == 0 else None

    def git(self, *args):
        """stdout as UTF-8 text, stripped, or None on a non-zero exit, a timeout or a git that
        cannot be run."""
        out = self.run(*args)
        return None if out is None else out.decode("utf-8", "replace").strip()

    def tip_holding(self, branch, path):
        """(the tip sha of `branch`, what `path` holds in that commit's tree) when the path is in
        that tree, else None: no such branch yet, no such path in it yet, or git could not answer.
        An empty file there holds "". The blob is read as bytes and decoded by decode_record, as
        a record on disk is. The path is read in the sha that was read, so the tip printed is the
        commit that was checked."""
        tip = self.git("rev-parse", "--verify", "--quiet", branch + "^{commit}")
        if not tip or not _SHA_RE.match(tip):
            return None
        data = self.run("cat-file", "-p", "%s:%s" % (tip, path))
        if data is None:
            return None
        return tip, decode_record(data)


def checker(record, branch, repo, left, phases=None):
    """The check for one name: its DONE line, or None while its record is not there or holds
    PHASE lines alone. Raises Usage for a --repo that git cannot read. `left` gives the seconds
    left until the deadline: it bounds every git call, the one made here included. `phases`, when
    given, is a dict each check keeps: name -> the last PHASE line of a record of PHASE lines
    alone, as last read (no entry for any other name)."""
    def note(name, phase):
        if phases is not None:
            if phase is None:
                phases.pop(name, None)
            else:
                phases[name] = phase

    if branch is None:
        pattern = os.path.expanduser(record)

        def on_disk(name):
            path = pattern.replace(SLOT, name)
            text = record_text(path)
            phase = phase_only(text) if text is not None else None
            note(name, phase)
            if text is None or phase is not None:
                return None
            return "DONE %s %s" % (name, path)
        return on_disk
    directory = os.path.expanduser(repo) if repo else os.getcwd()
    git = Repo(directory, left)
    if git.git("rev-parse", "--git-dir") is None:
        raise Usage("%s is not a git repository, or git could not be run there" % directory)

    def on_branch(name):
        path = record.replace(SLOT, name).replace("\\", "/")
        found = git.tip_holding(branch.replace(SLOT, name), path)
        phase = phase_only(found[1]) if found is not None else None
        note(name, phase)
        if found is None or phase is not None:
            return None
        return "DONE %s %s tip %s" % (name, path, found[0])
    return on_branch


def wait(names, check, deadline, interval, clock=time.monotonic, sleep=time.sleep, start=None):
    """{name: its DONE line} for every name whose record was seen before the deadline. A name seen
    done is not looked at again. The deadline is `deadline` seconds after `start` on `clock`
    (default: now). The first pass checks every name once, whatever the deadline (a deadline of 0
    means check once); after it the clock is read before EACH name, and once the deadline has
    passed no further check starts."""
    done = {}
    start = clock() if start is None else start
    first = True
    while True:
        for name in names:
            if name in done:
                continue
            if not first and deadline - (clock() - start) <= 0:
                return done
            line = check(name)
            if line:
                done[name] = line
        first = False
        left = deadline - (clock() - start)
        if len(done) == len(names) or left <= 0:
            return done
        sleep(min(interval, left))


def _valid_branch_token(tok):
    if not tok or tok.startswith("-") or tok.endswith("/") or tok.endswith(".lock"):
        return False
    if ".." in tok or "//" in tok or "@{" in tok:
        return False
    return tok.lower() not in ("none", "n/a", "null", "unknown")


def extract_record_branch(body_lines):
    """Extract a unique branch name from non-PHASE record lines.

    Returns ("ok", branch), ("ambiguous", sorted_names), or ("missing", None).
    """
    found = set()
    for ln in body_lines:
        m = _BRANCH_KV_RE.match(ln)
        if m and _valid_branch_token(m.group(1)):
            found.add(m.group(1))
            continue
        for m2 in _BRANCH_PROSE_RE.finditer(ln):
            cand = m2.group(1) or m2.group(2)
            if _valid_branch_token(cand):
                found.add(cand)
    if not found:
        return "missing", None
    if len(found) > 1:
        return "ambiguous", sorted(found)
    return "ok", next(iter(found))


def parse_archive_ready(argv):
    """(folder, repo, main_ref) for --archive-ready mode, or raise Usage."""
    given = {}
    i = 0
    while i < len(argv):
        token = argv[i]
        i += 1
        flag, equals, value = token.partition("=")
        if flag in ARCHIVE_FLAGS:
            if flag in given:
                raise Usage("%s is given twice" % flag)
            if not equals:
                if i >= len(argv):
                    raise Usage("%s needs a value" % flag)
                value = argv[i]
                i += 1
            given[flag] = value
        else:
            raise Usage("unexpected argument %s with --archive-ready" % token)
    folder = given.get("--archive-ready")
    if not folder or not folder.strip():
        raise Usage("--archive-ready <conductor folder> is needed")
    main_ref = given.get("--main", "main")
    if not main_ref or not main_ref.strip() or main_ref.startswith("-"):
        raise Usage("--main %r is not a valid branch ref" % main_ref)
    repo = given.get("--repo")
    if repo is not None and not repo.strip():
        raise Usage("--repo is empty")
    return folder, repo, main_ref


def run_archive_ready(folder_arg, repo_arg, main_ref):
    """Select records in `folder_arg` ready to archive vs needing manual check. Never writes."""
    folder = os.path.expanduser(folder_arg)
    if os.path.islink(folder):
        raise Usage("conductor folder %s is a link" % folder)
    if os.path.exists(folder) and not os.path.isdir(folder):
        raise Usage("%s is not a directory" % folder)
    directory = os.path.expanduser(repo_arg) if repo_arg else os.getcwd()
    git = Repo(directory, lambda: GIT_TIMEOUT)
    if git.git("rev-parse", "--git-dir") is None:
        raise Usage("%s is not a git repository, or git could not be run there" % directory)
    main_tip = git.git("rev-parse", "--verify", "--quiet", main_ref + "^{commit}")
    if not main_tip or not _SHA_RE.match(main_tip):
        raise Usage("target branch %r could not be resolved in %s" % (main_ref, directory))
    if not os.path.exists(folder):
        return EXIT_DONE

    folder_real = os.path.normcase(os.path.realpath(folder))
    ready, by_hand = [], []
    try:
        entries = sorted(os.listdir(folder))
    except OSError as exc:
        raise Usage("could not list %s (%s)" % (folder, exc))

    for entry in entries:
        name = entry[:-3] if entry.lower().endswith(".md") else entry
        path = os.path.join(folder, entry)
        if os.path.islink(path):
            by_hand.append("CHECK-BY-HAND %s unreadable record (link)" % name)
            continue
        real = os.path.normcase(os.path.realpath(path))
        if not real.startswith(folder_real + os.sep):
            by_hand.append("CHECK-BY-HAND %s record resolves outside conductor folder" % name)
            continue
        if os.path.isdir(path):
            by_hand.append("CHECK-BY-HAND %s unreadable record (directory)" % name)
            continue

        # Reuse record_text() and phase_only() -- never a second copy of the record reader.
        text = record_text(path)
        if text is None:
            try:
                with open(path, "rb") as fh:
                    raw = fh.read(1)
            except OSError:
                by_hand.append("CHECK-BY-HAND %s unreadable record" % name)
                continue
            if len(raw) == 0:
                continue  # 0-byte half-written record: still running
            by_hand.append("CHECK-BY-HAND %s unreadable record" % name)
            continue

        if "\ufffd" in text or "\x00" in text:
            by_hand.append("CHECK-BY-HAND %s unreadable record (invalid encoding)" % name)
            continue
        if phase_only(text) is not None:
            continue  # PHASE lines alone: still running
        last_line = next((x for x in reversed([y.replace("\ufeff", "").strip()
                                               for y in text.splitlines()]) if x), "")
        if last_line.startswith(PHASE):
            continue  # its latest line is a PHASE line: still running (Codex review 2026-12-07)

        body = [
            ln for ln in (l.replace("\ufeff", "").strip() for l in text.splitlines())
            if ln and not ln.startswith(PHASE)
        ]
        if not body:
            by_hand.append("CHECK-BY-HAND %s unparseable record (blank)" % name)
            continue
        if any(_FAILED_LINE_RE.match(ln) for ln in body):
            continue  # failed or blocked: never archived

        b_state, b_val = extract_record_branch(body)
        if b_state == "missing":
            by_hand.append("CHECK-BY-HAND %s no branch in record" % name)
            continue
        if b_state == "ambiguous":
            by_hand.append("CHECK-BY-HAND %s multiple branches in record (%s)" % (name, ", ".join(b_val)))
            continue

        tip = git.git("rev-parse", "--verify", "--quiet", "refs/heads/%s^{commit}" % b_val)
        if not tip or not _SHA_RE.match(tip):
            by_hand.append("CHECK-BY-HAND %s branch %s not found in repo" % (name, b_val))
            continue
        if git.run("merge-base", "--is-ancestor", tip, main_tip) is None:
            continue  # branch has commits not yet in main
        ready.append("ARCHIVE-READY %s branch %s tip %s" % (name, b_val, tip))

    for ln in ready:
        print(ln)
    for ln in by_hand:
        print(ln)
    return EXIT_DONE


def main(argv=None, clock=time.monotonic, sleep=time.sleep):
    argv = sys.argv[1:] if argv is None else list(argv)
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__.strip())
        return EXIT_DONE
    if any(a == "--archive-ready" or a.startswith("--archive-ready=") for a in argv):
        try:
            folder, repo, main_ref = parse_archive_ready(argv)
            return run_archive_ready(folder, repo, main_ref)
        except Usage as e:
            sys.stderr.write("%s: %s (--help prints the usage)\n" % (TOOL, e))
            return EXIT_USAGE
    start = clock()             # the ONE clock: it starts before checker() makes its git call
    phases = {}
    try:
        deadline, interval, record, branch, repo, names = parse(argv)
        check = checker(record, branch, repo, lambda: deadline - (clock() - start), phases)
    except Usage as e:
        sys.stderr.write("%s: %s (--help prints the usage)\n" % (TOOL, e))
        return EXIT_USAGE
    done = wait(names, check, deadline, interval, clock, sleep, start)
    for name in names:
        if name in done:
            print(done[name])
    missing = [name for name in names if name not in done]
    if missing:
        print("MISSING: " + ", ".join(missing))
        for name in missing:
            if name in phases:
                print("  %s %s" % (name, phases[name]))
        return EXIT_MISSING
    print(REMINDER)
    return EXIT_DONE


if __name__ == "__main__":
    sys.exit(main())
