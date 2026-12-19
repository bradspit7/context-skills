#!/usr/bin/env python
"""machine_load.py -- this machine's memory headroom, and one machine-wide lock so test tiers take turns
(filed 2026-11-12 as "nothing checks the laptop's memory before another session or test tier starts").

THE INCIDENTS. A laptop, 2026-11-12: four `bash <bootstrap script> --test` tiers (a conductor's landing and
three build sessions' landings) ran at once, each about three times slower, and about 40 minutes in the laptop
blue-screened (0x10E); measured after the restart, with ONE tier and about 9 sessions, 35.2 GB was committed of a
39.7 GB limit on 15.7 GB of RAM, and a second identical blue screen came with one tier running. A desktop the same
night, several projects each running a conductor and its sessions: 80 `claude` processes held 39.7 GB and 210 `node`
processes 13.5 GB; Windows grew the pagefile, so the commit limit rose from 59.8 to 84.3 GB, and commit headroom still
fell to 1.2 GB, free physical memory to 0.9 GB of 31.8 GB. All python processes together held 0.6 GB while three
tiers ran: the memory goes to SESSIONS. So the headroom check before a session starts is what protects the machine
(agent-worktree-base-guard.py refuses a start_session call under the floor, land-build.py a landing), and the tier
lock is for speed and load flakes.

HEADROOM. read_headroom() reads two numbers, because on the desktop the commit limit moved while headroom stayed near zero:
  available physical memory  what Task Manager calls Available (WMI FreePhysicalMemory);
  commit headroom            the commit limit minus the commit charge (WMI FreeVirtualMemory).
On Windows they come from GetPerformanceInfo (system-wide figures, no subprocess, well under a millisecond, so a
PreToolUse hook can afford it); git-bash runs `python machine_load.py headroom`. Elsewhere nothing is read and the
reason says so (`unsupported`). A read that fails is UNKNOWN: it says it could not be read and never reads as room,
and no caller blocks on it.
check_headroom(what) -> (verdict, line): PASS, LOW (either number under its floor; equal to the floor is room) or
UNKNOWN. The LOW line names both numbers, both floors, and what to finish or archive first.

THE FLOORS are a per-machine setting: ~/.claude/machine-headroom.json, {"commit_floor_gb": N, "available_floor_gb": N}
(either key may be left out; 0 switches that number's check off). The file holding the defaults would read
    {"commit_floor_gb": 6, "available_floor_gb": 4}
Defaults: commit headroom 6 GB (a 16 GB laptop's measured margin: a live session holds about 1.5 to 2 GB of commit,
so 6 GB is two or three more sessions), available physical memory 4 GB (the threshold a conductor held new work at on
a 32 GB desktop, 2026-11-12). Set each machine's own numbers in that file rather than editing these defaults.
CLAUDE_TIER_JOBS likewise sets `tier-jobs` (the default suite concurrency) for a machine the RAM rule misjudges:
without it, a machine with at least TIER_JOBS_BIG_RAM_GB (24) GB of RAM gets 8 when it also has at least
TIER_JOBS_HUGE_CPUS (16) logical CPUs, else 4, and any other machine 1. A file that cannot be
used is said, and the defaults apply: a broken setting never switches the check off. A floor must be a FINITE number:
json.loads accepts NaN, and a NaN floor made every comparison false, so 1.2 GB of headroom read as room (Codex
20261113-004125-b88be0 point 2).

THE LOCK COVERS THE WRAPPER'S LIFE, NOT THE WHOLE TREE'S. tier-run waits for its own command; when that process ends,
or when tier-run itself is killed, the lock is released even if a grandchild (a suite) lives on, so a tier stopped by
killing only its runner can overlap the next one (Codex 20261113-004125-b88be0 point 1, a note: the fix is to supervise
the tree as a Windows job). Stop a tier by its whole tree (taskkill /T on the record's pid).

THE TIER LOCK. `machine_load.py tier-run [--label T] [--log P] [--cwd D] -- COMMAND...` runs COMMAND while holding an OS
lock on byte 0 of <tiers dir>/tier.lock (msvcrt on Windows, fcntl elsewhere), which the OS drops however the holder ends
(a crash, a kill, a TaskStop that took only its shell): liveness is never judged by a pid (a reused one reads as alive,
and on Windows os.kill(pid, 0) terminates the process). A run that finds the lock taken waits its turn and says so,
naming whose tier it waits for, again every 5 minutes; once it holds the lock it says how long it waited. COMMAND gets
CLAUDE_TEST_TIER_LOCK=<holder pid> in its environment, so a tier-run inside a tier (a suite driving bootstrap --test)
runs directly instead of waiting on its own ancestor. A lock that cannot be taken at all (a tiers dir that cannot be
made or opened) is reported and the tier normally runs without it. A queued wrap using --expected-sha ID
requires its own lock and matching HEAD before command dispatch. A mismatch leaves the prior result intact.

THE RECORD, keyed by pid (the shape the filed problem "a session clearing its own leftover test run kills another
session's run" asks for): <tiers dir>/<pid>.json, written while the run waits ("state": "waiting") and while it holds
the lock ("running"), removed when it ends. Fields: pid (this tier-run process), ppid, child_pid (COMMAND's process,
once started), state, session (CLAUDE_CODE_SESSION_ID), host_session (CLAUDE_CODE_HOST_SESSION_ID), cwd, log (where
the tier's output goes, as the caller saw its stdout), label, command, started, running_since. Its proof of life is an
OS lock on byte 0 of <pid>.alive, held for the run's whole life and taken before the record is written. A record whose
.alive nobody holds is a leftover: the run that next takes the lock reports it ("taking over" for a holder that ended
without releasing) and removes it; `tier-status` reports it and leaves it.
A READER CANNOT COST A RECORD ITS WRITE (filed 2026-11-26). A record is written to <pid>.json.tmp and
os.replace()d over <pid>.json, and removed with os.remove; on Windows both are refused while any other process holds
the record open (WinError 5 for the replace, 32 for the delete), and every reader opens it: whose, tier-status, a
waiting tier's poll. Measured 2026-11-26: a suite polling records every 50 ms lost the write naming child_pid in 5 of
60 tier runs, and a delete that met a reader left the record behind for the next tier to call a holder that ended
without releasing. So the record's replace and delete are retried for up to SHARE_RETRY_S (2 s), every 10 ms; one that
still fails is said by name on the tier's output (the record's path and the error), never swallowed, and never stops
the tier. The .alive, .summary and temp files are removed at once: no other process opens them for long (an .alive
is only tried for its lock), and one left behind misleads nothing, since every reader starts from a record.

WHOSE RUN IS IT. A desktop, 2026-11-11: a session clearing what it took for its own leftover run ran
`taskkill /T /F /PID` on a bootstrap-script tree it had found by command line, and the tree was another session's
hour-long landing verify. A command line does not say whose run it is; the record does.
`machine_load.py whose PID [PID...]` prints one line per pid, so a session can prove a process is its own before
stopping it:
  IN a tier     the pid is a live record's pid, its child_pid, or a descendant of the record's pid (the pid's parent
                chain reaches it): the tier as describe() names it (label, session, cwd, log);
  ABOVE tiers   the pid is an ancestor of live records' pids (a land-build.py, or the outer bash whose child is
                tier-run): EVERY tier under it, each with its session, so a pid above the tiers of different sessions
                reads as all of them, never as one session's;
  neither       no live test tier's record covers it, which does not make it the caller's;
  not running   the process table does not hold it.
Every tier named carries an ownership word, from the record's session / host_session against the caller's
CLAUDE_CODE_SESSION_ID / CLAUDE_CODE_HOST_SESSION_ID: "this session's" when an id the record holds equals the
caller's same id; "ANOTHER session's -- leave it alone" when some id is held on both sides and none is equal; "session
unknown" otherwise (a side holds no id, or each side holds only the id the other lacks, so nothing was compared).
Never "this session's" on a guess. Only a record whose .alive is held claims a pid: Windows reuses pids, so a
leftover record can name a pid that now belongs to something unrelated.
THE PROCESS TABLE is pid -> (parent pid, creation time): on Windows from a toolhelp snapshot and GetProcessTimes
(ctypes, no subprocess), elsewhere from `ps -e -o pid=,ppid=` (no creation times). A parent link is followed only when
the parent did not start after the child: a parent id can be stale (the real parent ended and its pid was reused). A
link with a creation time missing is followed, and the line ends with a note that a link was not verified. A chain
stops at CHAIN_MAX (64) links, and an answer of "neither" from a chain that was cut says it is not complete. A cut
chain is said on every answer made from it, not only on "neither": an IN or ABOVE answer says that the tiers it lists
may not be all of them, so it does not establish that the whole tree is the caller's own. A table that cannot be read
is said (exit 4) and never reads as "no tier covers it".
`machine_load.py tier-status --session ID` lists only the tiers whose session or host_session is ID, then a line
counting the tiers not listed (printed at 0 too); `--session mine` uses the caller's own ids and is a usage error
when the environment holds neither. `tier-status` alone prints every tier, as it always has.

THE LAST TIER'S RESULT (filed 2026-11-22). A tier's result used to reach only the session that started it:
2026-11-22 a wrap's quick tier came back red 50 minutes after its commit, the user was already in a new session whose
briefing had read the handoff before the old session folded the result in, and a second session learned of the same
two red suites only when its own landing's tier failed on them about 90 minutes later and land-build printed VERIFY
FAILED as if the landing had caused them. So tier-run, when its command ends, writes the project's LAST-TIER RECORD:
<tiers dir>/last/<project key>.json (the key is the project root with every character but a letter or digit made
'-', the way Claude Code keys ~/.claude/projects), written atomically (temp file and rename). Fields: project (the
root, --cwd), key, sha (`git rev-parse HEAD` there just before the command starts, null when unreadable), mode and
tier (test|verify, quick|full), ran, failed, deferred, failed_suites, deferred_suites, carried_red, invalid (why the
counts cannot be read, else null), exit (the command's exit code), verdict (green | RED | INVALID), started,
started_epoch (the same moment in epoch seconds), ended, seconds, id (new for every record), label, session,
host_session, pid. The counts come from the command's own run: tier-run hands it a summary
path in CLAUDE_TEST_TIER_SUMMARY (<tiers dir>/<pid>.summary), bootstrap's runner takes that path out of its
environment before any suite starts and writes its counts there at the end. A command that wrote no summary (it
ended first, or it is not bootstrap's runner) leaves an INVALID record, never the last one standing. A partial tier
(--test --lints, --test --reading) says nothing about the suites it did not run, so it leaves the record alone.
A RED SUITE STAYS RED UNTIL A TIER RUNS IT (Codex review of 4367879): a full tier red on a slow suite, then a quick
tier that deferred that suite and passed, used to replace the red record with a green one, and every session was told
the red was cleared though the suite never ran again. So a new record carries forward, in carried_red ({suite, sha}:
the suite and the commit it was last red on), every suite the project's previous record held red (failed_suites and
its own carried_red) that the new tier did not run: one it deferred (the summary's deferred_suite= lines), or every
one when the new tier's counts cannot be read. A suite the new tier ran is not carried: passed, it is cleared; failed,
it is in the new failed_suites. A record carrying any suite is RED, and failing_text names each one as "not rerun since
<sha7>", so the hook says green again only once nothing red is left unretested.
A run INSIDE a tier writes no record: tier-run's held branch runs its command without CLAUDE_TEST_TIER_SUMMARY and
records nothing, and bootstrap's own "already inside a tier" check never reaches tier-run, so a suite driving
`--test` on a fixture tree cannot overwrite the real project's record. Readers: last_record(cwd) is the record of
the project whose root holds cwd (the deepest one); tier_verdict(rec) is green, RED or INVALID;
`machine_load.py tier-last [--cwd DIR]` prints the session-start gate's TEST TIER lines (nothing when the project has
no record). context-nudge.py tells each session of a red record once (<tiers dir>/seen/<session>.json is what it was
told), and land-build.py names the suites a landing's project already had red.

Directories: the tiers dir is ~/.claude/run/test-tiers, or $CLAUDE_TEST_TIERS_DIR (tests). CLAUDE_HEADROOM_FAKE replaces
the reading ("avail=<gb>,commit=<gb>[,limit=<gb>,total=<gb>]", or "error=<why>"), and every line made from it says
so; CLAUDE_HEADROOM_SETTINGS names another floors file. Tests never read this machine's real memory.
CLAUDE_PROCESS_TABLE_FAKE replaces the process table ("pid:ppid:start,pid:ppid:start", a start left empty for a
creation time that could not be read, or "error=<why>"), and every line made from it says so.

NESTING IS CAPPED. A tier-run inside a tier counts its depth (CLAUDE_TEST_TIER_NEST, reset to 0 for the holder's own
command) and refuses past NEST_MAX (3) with exit 5. A command that calls tier-run for itself (bootstrap's re-run, with
its "already inside a tier" check gone) would otherwise re-run itself without end: measured 2026-11-12 on a desktop,
when a mutation battery row removed that check, one fixture tier's chain reached 935 levels, the chains together about
3,600 bash and 1,700 python processes, and commit 124.6 of 125.1 GB, and a kill of the process tree could not catch a
chain that was still spawning. The cap lives here, apart from bootstrap's check, so one deleted line cannot lose both.

CLI exit codes: headroom 0 room, 3 under the floor, 4 could not be read, 2 usage; tier-run COMMAND's own exit code
(128+N for a signal), 5 when nested past the cap; tier-status 0 (2 for `--session mine` with no session id in the
environment); tier-last 0 (a record printed, or nothing when there is none), 2 usage; whose 0 when every pid got an
answer, 4 when the process table could not be read, 2 usage (no pid, or one that is not a number).
"""
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

if os.name == "nt":
    import msvcrt
    fcntl = None
else:                               # not Windows
    msvcrt = None
    import fcntl

GB = 1024 ** 3
DEFAULT_FLOORS = {"commit_floor_gb": 6.0, "available_floor_gb": 4.0}
TIER_JOBS_ENV = "CLAUDE_TIER_JOBS"          # a whole number >= 1: this machine's suite concurrency, set explicitly
TIER_JOBS_BIG_RAM_GB = 24                   # without it: at least this much RAM runs TIER_JOBS_BIG suites at once
TIER_JOBS_BIG, TIER_JOBS_SMALL = 4, 1
TIER_JOBS_HUGE, TIER_JOBS_HUGE_CPUS = 8, 16  # at least that RAM AND this many logical CPUs: 8
CPU_FAKE_ENV = "CLAUDE_CPU_COUNT_FAKE"      # tests: a logical CPU count to use instead of os.cpu_count()
FAKE_ENV = "CLAUDE_HEADROOM_FAKE"
SETTINGS_ENV = "CLAUDE_HEADROOM_SETTINGS"
TIERS_ENV = "CLAUDE_TEST_TIERS_DIR"
HELD_ENV = "CLAUDE_TEST_TIER_LOCK"
NEST_ENV = "CLAUDE_TEST_TIER_NEST"          # how many tier-runs deep inside the holder's command this run is
NEST_MAX = 3                                # deeper than this is a run re-running itself: refused (EXIT_NESTED)
EXIT_NESTED = 5
POLL_ENV = "CLAUDE_TEST_TIER_POLL"          # seconds between tries for the lock (tests shorten it)
REPEAT_ENV = "CLAUDE_TEST_TIER_REPEAT"      # seconds between repeated waiting lines (tests shorten it)
LOCK_NAME = "tier.lock"
POLL_S = 2.0
REPEAT_S = 300.0
SHARE_RETRY_S = 2.0         # how long a tier record's write or delete is retried while Windows refuses it for a reader
                            # holding the record open (a read holds it a few ms; past this it is said, never swallowed)
SHARE_RETRY_STEP_S = 0.01   # the pause between those tries
SHARING_ERRORS = (5, 32)    # winerror: ERROR_ACCESS_DENIED (os.replace onto a file a process has open),
                            # ERROR_SHARING_VIOLATION (os.remove of one opened without share-delete)
EXIT_ROOM, EXIT_LOW, EXIT_UNKNOWN, EXIT_USAGE = 0, 3, 4, 2
PASS, LOW, UNKNOWN = "PASS", "LOW", "UNKNOWN"
SAY = "test-tier lock: "
PROC_FAKE_ENV = "CLAUDE_PROCESS_TABLE_FAKE"
SESSION_IDS = (("session", "CLAUDE_CODE_SESSION_ID"), ("host_session", "CLAUDE_CODE_HOST_SESSION_ID"))
MINE, OTHER, NOT_KNOWN = "this session's", "ANOTHER session's -- leave it alone", "session unknown"
MINE_ARG = "mine"                           # tier-status --session mine: the caller's own ids
CHAIN_MAX = 64                              # parent links followed from one pid; a chain cut there is said
SUMMARY_ENV = "CLAUDE_TEST_TIER_SUMMARY"    # where the tier's own run writes its counts (handed to it alone)
LAST_DIR = "last"                           # <tiers dir>/last/<project key>.json: each project's last tier
SEEN_DIR = "seen"                           # <tiers dir>/seen/<session>.json: what context-nudge.py told a session
PARTIAL_TIERS = ("lints", "reading")        # tiers that run part of the roster: they leave the record alone
GREEN, RED, INVALID = "green", "RED", "INVALID"
# The variables that bind a git call to one repository: a process started from a git hook inherits them, and they
# override `git -C <dir>`.
GIT_REPO_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX", "GIT_NAMESPACE",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")


# ---------------------------------------------------------------- headroom

def _windows_reading():
    """System-wide figures from GetPerformanceInfo (psapi, exported by kernel32 as K32GetPerformanceInfo)."""
    import ctypes
    from ctypes import wintypes

    class PerformanceInformation(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("CommitTotal", ctypes.c_size_t), ("CommitLimit", ctypes.c_size_t),
                    ("CommitPeak", ctypes.c_size_t), ("PhysicalTotal", ctypes.c_size_t),
                    ("PhysicalAvailable", ctypes.c_size_t), ("SystemCache", ctypes.c_size_t),
                    ("KernelTotal", ctypes.c_size_t), ("KernelPaged", ctypes.c_size_t),
                    ("KernelNonpaged", ctypes.c_size_t), ("PageSize", ctypes.c_size_t),
                    ("HandleCount", wintypes.DWORD), ("ProcessCount", wintypes.DWORD),
                    ("ThreadCount", wintypes.DWORD)]

    info = PerformanceInformation()
    info.cb = ctypes.sizeof(info)
    if not ctypes.windll.kernel32.K32GetPerformanceInfo(ctypes.byref(info), info.cb):
        raise OSError("GetPerformanceInfo failed (Windows error %d)" % ctypes.GetLastError())
    page = info.PageSize
    if not page or not info.CommitLimit or not info.PhysicalTotal:
        raise OSError("GetPerformanceInfo returned zero figures")
    return {"available_gb": info.PhysicalAvailable * page / GB, "total_gb": info.PhysicalTotal * page / GB,
            "commit_free_gb": (info.CommitLimit - info.CommitTotal) * page / GB,
            "commit_limit_gb": info.CommitLimit * page / GB}


def _fake_reading(text):
    """CLAUDE_HEADROOM_FAKE: 'avail=<gb>,commit=<gb>[,limit=<gb>,total=<gb>]' or 'error=<why>'."""
    text = text.strip()
    if text.startswith("error="):
        return {"ok": False, "why": "%s (injected by %s)" % (text[len("error="):] or "error", FAKE_ENV),
                "source": FAKE_ENV}
    vals = {}
    for part in text.split(","):
        key, sep, val = part.partition("=")
        try:
            if not sep:
                raise ValueError
            vals[key.strip()] = float(val)
            if not math.isfinite(vals[key.strip()]):
                raise ValueError
        except ValueError:
            return {"ok": False, "why": "%s is malformed (%r)" % (FAKE_ENV, text), "source": FAKE_ENV}
    if "avail" not in vals or "commit" not in vals:
        return {"ok": False, "why": "%s needs avail= and commit= (%r)" % (FAKE_ENV, text), "source": FAKE_ENV}
    return {"ok": True, "available_gb": vals["avail"], "commit_free_gb": vals["commit"],
            "commit_limit_gb": vals.get("limit", vals["commit"] * 4), "total_gb": vals.get("total", 32.0),
            "source": FAKE_ENV}


def read_headroom(env=None):
    """{"ok": True, available_gb, total_gb, commit_free_gb, commit_limit_gb, source} or {"ok": False, why, source}.
    Never raises."""
    env = os.environ if env is None else env
    fake = env.get(FAKE_ENV)
    if fake:
        return _fake_reading(fake)
    if os.name != "nt":
        return {"ok": False, "why": "no headroom reader on platform %r (Windows only)" % sys.platform,
                "source": "unsupported", "unsupported": True}
    try:
        reading = _windows_reading()
    except Exception as e:  # noqa: BLE001 -- a failed read is UNKNOWN, never room and never a crash
        return {"ok": False, "why": "%s: %s" % (type(e).__name__, e), "source": "GetPerformanceInfo"}
    reading.update(ok=True, source="GetPerformanceInfo")
    return reading


def tier_jobs(env=None):
    """This machine's default suite concurrency: CLAUDE_TIER_JOBS when it is a whole number >= 1, else
    TIER_JOBS_HUGE on a machine with at least TIER_JOBS_BIG_RAM_GB of RAM and TIER_JOBS_HUGE_CPUS logical CPUs,
    TIER_JOBS_BIG with that RAM and fewer or unknown CPUs, and TIER_JOBS_SMALL otherwise (an unreadable memory
    reading counts as small)."""
    env = os.environ if env is None else env
    raw = (env.get(TIER_JOBS_ENV) or "").strip()
    if raw.isascii() and raw.isdigit() and int(raw) >= 1:
        return int(raw)
    reading = read_headroom(env)
    if not (reading["ok"] and reading["total_gb"] >= TIER_JOBS_BIG_RAM_GB):
        return TIER_JOBS_SMALL
    fake = env.get(CPU_FAKE_ENV)
    if fake is not None:
        f = fake.strip()
        # Six digits at most: int() refuses a digit string past 4,300 digits, and the CLI read that as a usage error.
        cpus = int(f) if (f.isascii() and f.isdigit() and len(f) <= 6 and int(f) >= 1) else None
    else:
        c = os.cpu_count()
        cpus = c if (isinstance(c, int) and c >= 1) else None
    return TIER_JOBS_HUGE if (cpus is not None and cpus >= TIER_JOBS_HUGE_CPUS) else TIER_JOBS_BIG


def settings_path(env=None):
    env = os.environ if env is None else env
    return Path(env.get(SETTINGS_ENV) or (Path.home() / ".claude" / "machine-headroom.json"))


def floors(env=None):
    """(floors dict, note): the per-machine floors, or the defaults. note is '' unless the file could not be used."""
    path = settings_path(env)
    out = dict(DEFAULT_FLOORS)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return out, ""
    except OSError as e:
        return out, "%s could not be read (%s), so the default floors apply" % (path, e)
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
        for key in DEFAULT_FLOORS:
            if key in data:
                val = data[key]
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val < 0:
                    raise ValueError("%s must be a finite number of GB, 0 or more (got %r)" % (key, val))
                out[key] = float(val)
    except (ValueError, UnicodeDecodeError) as e:
        return dict(DEFAULT_FLOORS), "%s could not be used (%s), so the default floors apply" % (path, e)
    return out, ""


def check_headroom(what="another session", env=None):
    """(PASS | LOW | UNKNOWN, one line). LOW when either number is under its floor (equal is room)."""
    r = read_headroom(env)
    fl, note = floors(env)
    tail = "" if not note else " (%s)" % note
    if not r["ok"]:
        return UNKNOWN, ("memory headroom could not be read (%s), so nothing says there is room for %s; "
                         "not blocking on it%s" % (r["why"], what, tail))
    injected = " [reading injected by %s]" % FAKE_ENV if r["source"] == FAKE_ENV else ""
    commit, avail = r["commit_free_gb"], r["available_gb"]
    c_floor, a_floor = fl["commit_floor_gb"], fl["available_floor_gb"]
    c_low, a_low = commit < c_floor, avail < a_floor
    c_txt = "commit headroom %.1f GB (commit limit %.1f GB)" % (commit, r["commit_limit_gb"])
    a_txt = "available physical memory %.1f GB (of %.1f GB)" % (avail, r["total_gb"])
    if not (c_low or a_low):
        return PASS, ("memory headroom: %s, floor %.1f GB; %s, floor %.1f GB%s%s"
                      % (c_txt, c_floor, a_txt, a_floor, injected, tail))
    parts = []
    for low, txt, floor in ((c_low, c_txt, c_floor), (a_low, a_txt, a_floor)):
        parts.append("%s is %s %.1f GB floor" % (txt, "UNDER this machine's" if low else "over its", floor))
    return LOW, ("memory is short: %s. Before starting %s, finish or archive an idle session (each live session "
                 "holds about 1.5 to 2 GB of commit; list_sessions names the ones you started) or wait for a running "
                 "test tier to end. The floors are this machine's setting: %s (commit_floor_gb, available_floor_gb)"
                 "%s%s" % ("; ".join(parts), what, settings_path(env), injected, tail))


# ---------------------------------------------------------------- the tier lock

def tiers_dir(env=None):
    env = os.environ if env is None else env
    return Path(env.get(TIERS_ENV) or (Path.home() / ".claude" / "run" / "test-tiers"))


def _lock(fh):
    fh.seek(0)
    if msvcrt is not None:
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(fh):
    if fh is None:
        return
    try:
        fh.seek(0)
        if msvcrt is not None:
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        fh.close()
    except OSError:
        pass


def _try_lock(path):
    """The open file holding the lock on byte 0 of path, or None when another process holds it."""
    fh = open(str(path), "a+b")
    try:
        _lock(fh)
    except OSError:
        fh.close()
        return None
    return fh


def is_alive(alive_path):
    """True while some process holds <pid>.alive, False once none does, None when there is no such file."""
    if not os.path.isfile(str(alive_path)):
        return None
    try:
        fh = _try_lock(alive_path)
    except OSError:
        return None
    if fh is None:
        return True
    _unlock(fh)
    return False


def _remove(path):
    """Remove a file nobody else opens (a .alive, .summary or temp file), at once: an error is let be."""
    try:
        os.remove(str(path))
    except OSError:
        pass


def _past_readers(op):
    """op(), tried again while Windows refuses it because another process holds the file open, for at most
    SHARE_RETRY_S; the last OSError is raised. For a tier record only (<pid>.json): whose, tier-status and a waiting
    tier's poll read it, and on Windows an os.replace onto a file any process has open fails (WinError 5), a delete of
    one opened without share-delete too (WinError 32). Measured 2026-11-26: a reader polling every 50 ms lost a
    record's child_pid write in 5 of 60 tier runs, and a delete that meets a reader leaves the record behind. Any other
    error, and every error off Windows (no winerror), is raised at once: waiting cannot mend it."""
    deadline = time.monotonic() + SHARE_RETRY_S
    while True:
        try:
            return op()
        except OSError as e:
            if getattr(e, "winerror", None) not in SHARING_ERRORS or time.monotonic() >= deadline:
                raise
        time.sleep(SHARE_RETRY_STEP_S)


def _why(e):
    """'<type>: <error>', and, for the error a reader holding the file gives, that it was retried."""
    why = "%s: %s" % (type(e).__name__, e)
    if getattr(e, "winerror", None) in SHARING_ERRORS:
        why += "; still refused after retrying for %gs" % SHARE_RETRY_S
    return why


def _tell(out, text):
    """_say(out, text) when out is given; an output that cannot be written to is let be, so a record's write or
    delete never raises."""
    if out is None:
        return
    try:
        _say(out, text)
    except (OSError, ValueError):
        pass


def _remove_record(path, out=None):
    """Remove a tier record (<pid>.json), retried past a reader (_past_readers). One already gone is no error; one that
    still cannot be removed is said by name when out is given, never swallowed: it stays behind, and the next tier
    reports it as a leftover. Never raises, never stops a tier."""
    try:
        _past_readers(lambda: os.remove(str(path)))
    except (FileNotFoundError, NotADirectoryError):
        pass
    except OSError as e:
        _tell(out, "could not remove the record %s (%s); it stays behind, and the next tier will report it as a "
                   "leftover" % (path, _why(e)))


def records(d):
    """[(record, alive)] for every <pid>.json in d, oldest first; alive is True, False or None (no .alive file)."""
    out = []
    try:
        names = sorted(os.listdir(str(d)))
    except OSError:
        return out
    for name in names:
        stem, ext = os.path.splitext(name)
        if ext != ".json" or not stem.isdigit():
            continue
        try:
            rec = json.loads((Path(d) / name).read_bytes().decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            continue                     # being written or removed this instant
        if isinstance(rec, dict):
            out.append((rec, is_alive(Path(d) / (stem + ".alive"))))
    out.sort(key=lambda ra: str(ra[0].get("started", "")))
    return out


def describe(rec):
    """pid N (label, session S, started T, cwd C, output to L)."""
    bits = [str(rec.get("label") or "a test tier")]
    session = rec.get("host_session") or rec.get("session")
    bits.append("session %s" % session if session else "no session id")
    for key, word in (("started", "started"), ("cwd", "in"), ("log", "output to")):
        if rec.get(key):
            bits.append("%s %s" % (word, rec[key]))
    return "pid %s (%s)" % (rec.get("pid"), ", ".join(bits))


def holder(d, me=None):
    """The record of the tier holding the lock: state running and alive (or no .alive to ask), newest first."""
    live = [rec for rec, alive in records(d)
            if rec.get("state") == "running" and alive is not False and rec.get("pid") != me]
    return live[-1] if live else None


def holder_line(env=None):
    """'a test tier is running: pid N (...)' when one holds the lock, else None. Never raises."""
    try:
        d = tiers_dir(env)
        path = d / LOCK_NAME
        if not path.is_file():
            return None
        fh = _try_lock(path)
        if fh is not None:
            _unlock(fh)
            return None
        rec = holder(d)
        return "a test tier is running: %s" % (describe(rec) if rec else "(no live record names it yet)")
    except Exception:  # noqa: BLE001 -- an informational line only
        return None


def _stamp(t=None):
    return time.strftime("%Y-%m-%d %H:%M:%S%z", time.localtime(t))


def _write_record(d, rec, out=None):
    """Write the record (a temp file, then os.replace over <pid>.json, retried past a reader: _past_readers); a failure
    is said by name (when out is given) and never stops the tier: the record only says whose run this is."""
    path = Path(d) / ("%d.json" % rec["pid"])
    tmp = Path(d) / ("%d.json.tmp" % rec["pid"])
    try:
        tmp.write_bytes(json.dumps(rec, indent=1, sort_keys=True).encode("utf-8"))
        _past_readers(lambda: os.replace(str(tmp), str(path)))
    except OSError as e:
        _tell(out, "could not write this run's record %s (%s); the lock still holds" % (path, _why(e)))


def _say(out, text):
    out.write(SAY + text + "\n")
    out.flush()


def _minutes(seconds):
    m, s = divmod(int(seconds), 60)
    return "%dm%02ds" % (m, s)


def _number(env, name, default):
    try:
        val = float(env.get(name) or default)
    except ValueError:
        return default
    return val if val > 0 else default


def _wait_child(proc):
    while True:
        try:
            rc = proc.wait()
            break
        except KeyboardInterrupt:    # Ctrl-C reaches the child too; wait for it to end
            continue
    return 128 - rc if rc < 0 else rc


def _clear_leftovers(d, me, out):
    """Report and remove every record (and its .alive) whose process has ended; a running one was the lock's last
    holder, which ended without releasing it."""
    for rec, alive in records(d):
        pid = rec.get("pid")
        if pid == me or alive is True:
            continue
        if rec.get("state") == "running":
            _say(out, "taking over: the lock's last holder, %s, ended without releasing it (its process is gone, "
                      "so its lock was dropped); its record is removed" % describe(rec))
        else:
            _say(out, "removed the record of %s, a waiting tier whose process ended" % describe(rec))
        if isinstance(pid, int):
            _remove_record(Path(d) / ("%d.json" % pid), out)
            _remove(Path(d) / ("%d.alive" % pid))
            _remove(Path(d) / ("%d.summary" % pid))


def tier_run(cmd, label=None, log=None, cwd=None, env=None, out=None, expected_sha=None):
    """Run cmd under the machine-wide tier lock; its exit code. See THE TIER LOCK in the module docstring."""
    env = dict(os.environ if env is None else env)
    out = sys.stdout if out is None else out
    held = env.get(HELD_ENV)
    if expected_sha is not None and held:
        raise ValueError("a commit-bound tier must acquire its own lock")
    if held:
        # A run inside a tier runs its command directly. If that command calls tier-run again (a bootstrap whose
        # own "already inside a tier" check is gone), it re-runs itself without end: 2026-11-12 one such chain
        # reached 935 levels and, with its siblings, about 5,000 processes and 124.6 of 125.1 GB committed. The
        # depth is counted here, in a different file from bootstrap's check, so neither alone can lose the bound.
        try:
            depth = int(env.get(NEST_ENV) or 0) + 1
        except ValueError:
            depth = NEST_MAX + 1
        if depth > NEST_MAX:
            _say(out, "refusing: this is tier-run %d deep inside the tier of pid %s, so something re-runs itself (a "
                      "run inside a tier must not call tier-run again); exit %d" % (depth, held, EXIT_NESTED))
            return EXIT_NESTED
        _say(out, "inside the tier of pid %s, which holds the lock; this run does not take it again (nested %d of "
                  "at most %d)" % (held, depth, NEST_MAX))
        nested_env = dict(env)
        nested_env[NEST_ENV] = str(depth)
        # Not this tier's run: it writes no record and is handed no summary path (THE LAST TIER'S RESULT).
        nested_env.pop(SUMMARY_ENV, None)
        return _wait_child(subprocess.Popen(cmd, env=nested_env))
    d = tiers_dir(env)
    me = os.getpid()
    poll, repeat = _number(env, POLL_ENV, POLL_S), _number(env, REPEAT_ENV, REPEAT_S)
    rec = {"pid": me, "ppid": os.getppid(), "child_pid": None, "state": "waiting",
           "session": env.get("CLAUDE_CODE_SESSION_ID") or None,
           "host_session": env.get("CLAUDE_CODE_HOST_SESSION_ID") or None,
           "cwd": cwd or os.getcwd(), "log": log or None, "label": label or " ".join(cmd),
           "command": list(cmd), "started": _stamp(), "running_since": None}
    alive_path, rec_path = d / ("%d.alive" % me), d / ("%d.json" % me)
    child_env = dict(env)
    child_env[HELD_ENV] = str(me)    # a run below this one never takes the lock again, locked or not
    child_env[NEST_ENV] = "0"
    child_env.pop(SUMMARY_ENV, None)  # set below to this tier's own summary path, once it holds the lock
    alive_fh = lock_fh = None
    start = None
    try:
        try:
            d.mkdir(parents=True, exist_ok=True)
            alive_fh = _try_lock(alive_path)  # before the record, so a record never exists without its proof of life
            lock_fh = open(str(d / LOCK_NAME), "a+b")
        except OSError as e:
            if expected_sha is not None:
                raise ValueError("commit-bound tier needs the lock and result channel") from e
            # The lock is for speed and load flakes: one that cannot be taken never stops a tier.
            _say(out, "could not take the machine-wide lock in %s (%s: %s); this tier runs WITHOUT it"
                 % (d, type(e).__name__, e))
            out.flush()
            return _wait_child(subprocess.Popen(cmd, env=child_env))
        _write_record(d, rec, out)
        t0 = time.time()
        shown, last = "", 0.0
        while True:
            try:
                _lock(lock_fh)
                break
            except OSError:
                pass
            other = holder(d, me)
            key = other.get("pid") if other else None
            now = time.time()
            if key != shown or now - last >= repeat:
                _say(out, "another test tier holds the lock, so this one waits its turn (waited %s): %s. This line "
                          "repeats every %s while it waits."
                     % (_minutes(now - t0), describe(other) if other else "no live record names it yet",
                        "%g minutes" % (repeat / 60) if repeat >= 60 else "%g seconds" % repeat))
                shown, last = key, now
            time.sleep(poll)
        waited = time.time() - t0
        _clear_leftovers(d, me, out)
        if waited >= poll:
            _say(out, "acquired after waiting %s" % _minutes(waited))
        rec.update(state="running", running_since=_stamp())
        _write_record(d, rec, out)
        start = _result_start(d, rec)
        # A queued wrap must never write an unrelated result for a later checkout.
        if expected_sha is not None and start["sha"] != expected_sha:
            _say(out, "refused: HEAD changed while waiting for the tier lock; verification remains owed")
            return 2
        child_env[SUMMARY_ENV] = start["summary"]
        out.flush()
        proc = subprocess.Popen(cmd, env=child_env)
        rec["child_pid"] = proc.pid
        _write_record(d, rec, out)
        rc = _wait_child(proc)
        _record_result(d, start, rc, out)
        return rc
    finally:
        if start is not None:
            _remove(start["summary"])
        _remove_record(rec_path, out)
        _remove(d / ("%d.json.tmp" % me))
        _unlock(alive_fh)
        _remove(alive_path)
        _unlock(lock_fh)


# ---------------------------------------------------------------- the last tier's result

_MSYS_DRIVE = re.compile(r"^/([A-Za-z])(?=/|$)")


def norm_path(path):
    """One spelling for a project root or a cwd: forward slashes, an upper-case drive letter, no trailing slash, and
    git-bash's /c/... read as C:/... on Windows."""
    s = str(path).strip().replace("\\", "/")
    if os.name == "nt":
        m = _MSYS_DRIVE.match(s)
        if m:
            s = m.group(1) + ":" + s[2:]
    if len(s) >= 2 and s[1] == ":" and s[0].isalpha():
        s = s[0].upper() + s[1:]
        if len(s) == 2:
            s += "/"
    while len(s) > 1 and s.endswith("/") and not (len(s) == 3 and s[1] == ":"):
        s = s[:-1]
    return s


def _fold(path):
    return path.casefold() if os.name == "nt" else path


def _within(path, root):
    """True when the normalized path is root or lies under it (case-blind on Windows)."""
    p, r = _fold(path), _fold(root)
    return p == r or p.startswith(r if r.endswith("/") else r + "/")


def project_key(root):
    """The record's file name for a project root: every character but a letter or digit made '-' (C:/Projects/my
    tools -> C--Projects-my-tools, as Claude Code keys ~/.claude/projects)."""
    return re.sub(r"[^A-Za-z0-9]", "-", norm_path(root))


def _key_chain(path):
    """project_key() of path and of every folder above it, deepest first."""
    keys, cur = [], norm_path(path)
    while True:
        keys.append(project_key(cur))
        i = cur.rfind("/")
        if i <= 0 or (i == 2 and cur[1] == ":" and len(cur) == 3):
            return keys
        nxt = cur[:i] + ("/" if cur[:i].endswith(":") else "")
        if nxt == cur:
            return keys
        cur = nxt


def last_dir(env=None):
    return tiers_dir(env) / LAST_DIR


def _git_env():
    return {k: v for k, v in os.environ.items() if k.upper() not in GIT_REPO_ENV}


def _git(cwd, *args):
    """git's stripped stdout in cwd, or None when it could not run or exited non-zero."""
    try:
        r = subprocess.run(["git", "-C", str(cwd)] + list(args), capture_output=True, encoding="utf-8",
                           errors="replace", timeout=30, env=_git_env())
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def git_head(root):
    sha = _git(root, "rev-parse", "HEAD")
    return sha if sha and re.fullmatch(r"[0-9a-f]{40,64}", sha) else None


def _write_json(path, obj):
    """Write obj to path atomically (a temp file beside it, then a rename). Raises OSError."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("%s.%d.tmp" % (path.name, os.getpid()))
    try:
        tmp.write_bytes(json.dumps(obj, indent=1, sort_keys=True).encode("utf-8"))
        os.replace(str(tmp), str(path))
    finally:
        _remove(tmp)


def _read_json(path):
    """The JSON object in path, or None (absent, unreadable, not an object)."""
    try:
        obj = json.loads(Path(path).read_bytes().decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return obj if isinstance(obj, dict) else None


def read_summary(path):
    """The counts the tier's own run wrote (bootstrap's write_tier_summary: key=value lines, one failed_suite= line
    per red suite and one deferred_suite= line per suite it deferred), or None when it wrote none."""
    try:
        raw = Path(path).read_bytes().decode("utf-8", "replace")
    except OSError:
        return None
    out = {"failed_suites": [], "deferred_suites": []}
    for line in raw.splitlines():
        key, sep, val = line.rstrip("\r").partition("=")
        if not sep:
            continue
        if key == "failed_suite":
            out["failed_suites"].append(val)
        elif key == "deferred_suite":
            out["deferred_suites"].append(val)
        elif key in ("ran", "failed", "deferred"):
            out[key] = int(val) if val.isdigit() else None
        elif key in ("mode", "tier", "invalid"):
            out[key] = val
    return out


def _result_start(d, rec):
    """What this tier's record needs before its command starts: the commit it runs on, when it starts, and the summary
    path the command's own run writes its counts to (a leftover of a reused pid there is removed first)."""
    summary = Path(d) / ("%d.summary" % rec["pid"])
    _remove(summary)
    root = rec.get("cwd") or os.getcwd()
    return {"summary": str(summary).replace("\\", "/"), "project": norm_path(root), "sha": git_head(root),
            "started": _stamp(), "t0": time.time(), "label": rec.get("label"), "session": rec.get("session"),
            "host_session": rec.get("host_session"), "pid": rec["pid"]}


def _record_result(d, start, rc, out):
    """Write the project's last-tier record from the summary and the exit code; a partial tier writes none. A failure
    to write is said and never changes the tier's exit code."""
    summary = read_summary(start["summary"])
    _remove(start["summary"])
    s = summary or {}
    if s.get("tier") in PARTIAL_TIERS:
        return None
    now = time.time()
    invalid = s.get("invalid") or None
    if summary is None:
        invalid = "the tier's own run wrote no counts (it ended before its summary, or it is not bootstrap's runner)"
    elif any(not isinstance(s.get(k), int) for k in ("ran", "failed", "deferred")):
        invalid = invalid or "the tier's summary holds no readable counts"
    rec = {"project": start["project"], "key": project_key(start["project"]), "sha": start["sha"],
           "mode": s.get("mode"), "tier": s.get("tier"), "ran": s.get("ran"), "failed": s.get("failed"),
           "deferred": s.get("deferred"), "failed_suites": s.get("failed_suites", []),
           "deferred_suites": s.get("deferred_suites", []), "invalid": invalid,
           "exit": rc, "started": start["started"], "started_epoch": start["t0"], "ended": _stamp(now),
           "seconds": int(now - start["t0"]),
           "id": "%d-%d" % (start["pid"], int(now * 1000)), "label": start["label"], "session": start["session"],
           "host_session": start["host_session"], "pid": start["pid"]}
    path = Path(d) / LAST_DIR / (rec["key"] + ".json")
    rec["carried_red"] = carried_red(_read_json(path), rec)
    rec["verdict"] = tier_verdict(rec)
    try:
        _write_json(path, rec)
    except OSError as e:
        _say(out, "could not write this project's last-tier record %s (%s: %s); sessions in %s will not hear of this "
                  "%s result" % (path, type(e).__name__, e, rec["project"], rec["verdict"]))
        return None
    return rec


def last_record(cwd, env=None):
    """The last-tier record of the project whose root is cwd or the deepest folder above it that has one, or None.
    Never raises on a missing or unreadable record."""
    d = last_dir(env)
    try:
        names = os.listdir(str(d))
    except OSError:
        return None
    by_key = {}
    for name in names:
        stem, ext = os.path.splitext(name)
        if ext == ".json":
            by_key.setdefault(stem.casefold(), name)
    want = norm_path(cwd)
    for key in _key_chain(want):
        name = by_key.get(key.casefold())
        if name is None:
            continue
        rec = _read_json(d / name)
        if rec is not None and isinstance(rec.get("project"), str) and _within(want, norm_path(rec["project"])):
            return rec
    return None


def _count(val):
    return isinstance(val, int) and not isinstance(val, bool)


def suite_name(name):
    """The suite a failed_suite= entry names: "tests/x.py (TIMED OUT)" is tests/x.py."""
    return str(name).split(" (")[0]


def red_suites(rec):
    """[(suite, sha)]: the suites rec holds red, its failing ones on its own commit, then the ones it carried on the
    commit each was last red on."""
    out = [(suite_name(n), rec.get("sha")) for n in (rec.get("failed_suites") or [])]
    for c in rec.get("carried_red") or []:
        if isinstance(c, dict) and c.get("suite"):
            out.append((str(c["suite"]), c.get("sha")))
    return out


def carried_red(prev, rec):
    """The carried_red list of a new record rec: each suite the previous record prev held red that rec's tier did not
    run (it deferred it, or every one when its counts cannot be read) and did not fail itself (A RED SUITE STAYS RED
    UNTIL A TIER RUNS IT). A suite rec's tier ran is not carried."""
    if not isinstance(prev, dict):
        return []
    failed_now = set(suite_name(n) for n in (rec.get("failed_suites") or []))
    deferred_now = set(suite_name(n) for n in (rec.get("deferred_suites") or []))
    unread = tier_verdict(rec) == INVALID
    out, seen = [], set()
    for name, sha in red_suites(prev):
        if name in seen or name in failed_now:
            continue
        if unread or name in deferred_now:
            seen.add(name)
            out.append({"suite": name, "sha": sha})
    return out


def tier_verdict(rec):
    """INVALID when the tier's own run gave no readable counts or ran no suite, RED when a suite failed, the tier
    exited non-zero, or it carried a suite red before that it did not rerun, else green."""
    ran, failed, rc = rec.get("ran"), rec.get("failed"), rec.get("exit")
    if rec.get("invalid") or not (_count(ran) and _count(failed) and _count(rc)) or ran <= 0:
        return INVALID
    return RED if failed > 0 or rc != 0 or rec.get("carried_red") else GREEN


def short_sha(rec):
    sha = rec.get("sha")
    return sha[:7] if isinstance(sha, str) and sha else "an unknown commit"


def tier_name(rec):
    """--test quick, --verify full, ... (the label when the record holds no mode)."""
    mode, tier = rec.get("mode"), rec.get("tier")
    if mode and tier:
        return "--%s %s" % (mode, tier)
    return str(rec.get("label") or "a test tier")


def ended_text(rec):
    return str(rec.get("ended") or "at an unknown time")[:16]


def failing_text(rec, most=8):
    """What was red: the failing suites (the first `most`), the reason a record is INVALID, or a non-zero exit with
    no suite red; then each suite carried red from before as "not rerun since <sha7>". '' for a green record."""
    def listed(names):
        more = len(names) - most
        return ", ".join(names[:most]) + (" and %d more" % more if more > 0 else "")

    verdict = tier_verdict(rec)
    parts = []
    names = [str(n) for n in (rec.get("failed_suites") or [])]
    if verdict == INVALID:
        parts.append("INVALID run: %s (exit %s)" % (rec.get("invalid") or "no counts that can be read", rec.get("exit")))
    elif names:
        parts.append(listed(names))
    elif verdict == RED and (rec.get("exit") != 0 or rec.get("failed")):     # red for its own run, not a carry
        parts.append("no suite failed, but the tier exited %s (a check outside the suites failed)" % rec.get("exit"))
    carried = ["%s (not rerun since %s)" % (c["suite"], short_sha(c)) for c in (rec.get("carried_red") or [])
               if isinstance(c, dict) and c.get("suite")]
    if carried:
        parts.append(listed(carried))
    return "; ".join(parts)


def gate_lines(rec, cwd):
    """The session-start gate's TEST TIER lines for a record, its commits behind cwd's HEAD counted by git."""
    verdict = tier_verdict(rec)
    behind = None
    if isinstance(rec.get("sha"), str) and rec["sha"]:
        n = _git(cwd, "rev-list", "--count", "%s..HEAD" % rec["sha"])
        behind = int(n) if n and n.isdigit() else None
    behind_text = ("commits behind HEAD unknown" if behind is None else
                   "%d commit%s behind HEAD" % (behind, "" if behind == 1 else "s"))
    lines = ["last tier: %s on %s (%s, ended %s, %s)" % ("green" if verdict == GREEN else "RED", short_sha(rec),
                                                         tier_name(rec), ended_text(rec), behind_text)]
    if verdict != GREEN:
        lines.append("failing: " + failing_text(rec))
    return lines


def tier_last(cwd, env=None, out=None):
    """Print the TEST TIER lines for the project holding cwd; nothing when it has no record."""
    out = sys.stdout if out is None else out
    rec = last_record(cwd, env)
    if rec is not None:
        out.write("\n".join(gate_lines(rec, cwd)) + "\n")
    return 0


def ownership(rec, env=None):
    """MINE when an id the record holds equals the caller's same id, OTHER when some id is held on both sides and
    none is equal, NOT_KNOWN otherwise: a side that holds no id, or sides that each hold only the id the other lacks,
    compared nothing. Never MINE on a guess."""
    env = os.environ if env is None else env
    both = [(rec.get(key), env.get(name)) for key, name in SESSION_IDS if rec.get(key) and env.get(name)]
    if any(theirs == mine for theirs, mine in both):
        return MINE
    return OTHER if both else NOT_KNOWN


def _of_session(rec, session, env):
    """True when rec is a tier of that session: MINE_ARG is the caller's own ids, anything else an id to match."""
    if session == MINE_ARG:
        return ownership(rec, env) == MINE
    return session in (rec.get("session"), rec.get("host_session"))


def tier_status(env=None, out=None, session=None):
    """Every record; or, with session (an id, or MINE_ARG), only that session's tiers and then a count of the tiers
    not listed. Raises ValueError for MINE_ARG when the environment holds no session id."""
    env = os.environ if env is None else env
    out = sys.stdout if out is None else out
    d = tiers_dir(env)
    recs = records(d)
    shown, who = recs, None
    if session is not None:
        who = "session %s" % session
        if session == MINE_ARG:
            ids = [env.get(name) for _, name in SESSION_IDS if env.get(name)]
            if not ids:
                raise ValueError("--session %s needs this session's id, and the environment holds neither %s; give "
                                 "the id itself (--session ID)" % (MINE_ARG, " nor ".join(n for _, n in SESSION_IDS)))
            who = "this session (%s)" % ", ".join(ids)
        shown = [(rec, alive) for rec, alive in recs if _of_session(rec, session, env)]
    if not shown:
        out.write("no test tier is running or waiting (%s holds no record)\n" % d if who is None else
                  "no test tier of %s is running, waiting or left over (%s)\n" % (who, d))
    for rec, alive in shown:
        state = rec.get("state") if alive is not False else "LEFTOVER (its process ended)"
        out.write("%s: %s\n" % (state, describe(rec)))
    if who is not None:
        rest = len(recs) - len(shown)
        out.write("not listed: %d tier%s of other sessions (tier-status alone lists every tier)\n"
                  % (rest, "" if rest == 1 else "s"))
    return 0


# ---------------------------------------------------------------- whose run is it

def _windows_process_table():
    """{pid: (parent pid, creation time in 100 ns ticks, or None when it could not be read)} from a toolhelp
    snapshot; the creation time from GetProcessTimes on a handle that only queries. No subprocess."""
    import ctypes
    from ctypes import wintypes

    class ProcessEntry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", wintypes.WCHAR * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)    # its own instance: the argtypes below stay private to it
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    for step in (k32.Process32FirstW, k32.Process32NextW):
        step.restype = wintypes.BOOL
        step.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k32.GetProcessTimes.restype = wintypes.BOOL
    k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    k32.CloseHandle.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)

    snap = k32.CreateToolhelp32Snapshot(0x2, 0)             # TH32CS_SNAPPROCESS
    if not snap or snap == ctypes.c_void_p(-1).value:       # NULL or INVALID_HANDLE_VALUE
        raise OSError("CreateToolhelp32Snapshot failed (Windows error %d)" % ctypes.get_last_error())
    parents = {}
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        more = k32.Process32FirstW(snap, ctypes.byref(entry))
        if not more:
            raise OSError("Process32FirstW failed (Windows error %d)" % ctypes.get_last_error())
        while more:
            parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            more = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    procs = {}
    times = [wintypes.FILETIME() for _ in range(4)]         # creation, exit, kernel, user
    for pid, ppid in parents.items():
        start = None
        handle = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if handle:
            try:
                if k32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                    start = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime
            finally:
                k32.CloseHandle(handle)
        procs[pid] = (ppid, start)
    return procs


def _posix_process_table():
    """{pid: (parent pid, None)} from ps: no creation times, so every link is followed unverified."""
    r = subprocess.run(["ps", "-e", "-o", "pid=,ppid="], capture_output=True, encoding="utf-8", errors="replace",
                       timeout=30)
    if r.returncode != 0:
        raise OSError("ps exited %d: %s" % (r.returncode, r.stderr.strip()[:200]))
    procs = {}
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            procs[int(parts[0])] = (int(parts[1]), None)
    if not procs:
        raise OSError("ps printed no process")
    return procs


def _fake_process_table(text):
    """CLAUDE_PROCESS_TABLE_FAKE: 'pid:ppid:start,pid:ppid:start' (a start left empty, or left out, is a creation
    time that could not be read) or 'error=<why>'."""
    text = text.strip()
    if text.startswith("error="):
        return {"ok": False, "why": "%s (injected by %s)" % (text[len("error="):] or "error", PROC_FAKE_ENV),
                "source": PROC_FAKE_ENV}
    procs = {}
    for part in text.split(","):
        bits = [b.strip() for b in part.split(":")]
        try:
            if len(bits) not in (2, 3):
                raise ValueError
            pid, ppid = int(bits[0]), int(bits[1])
            start = float(bits[2]) if len(bits) == 3 and bits[2] else None
            if pid < 0 or ppid < 0 or (start is not None and not math.isfinite(start)):
                raise ValueError
        except ValueError:
            return {"ok": False, "why": "%s is malformed (%r)" % (PROC_FAKE_ENV, text), "source": PROC_FAKE_ENV}
        procs[pid] = (ppid, start)
    return {"ok": True, "procs": procs, "source": PROC_FAKE_ENV}


def read_process_table(env=None):
    """{"ok": True, "procs": {pid: (parent pid, creation time or None)}, "source"} or {"ok": False, "why", "source"}.
    Never raises."""
    env = os.environ if env is None else env
    fake = env.get(PROC_FAKE_ENV)
    if fake:
        return _fake_process_table(fake)
    source = "CreateToolhelp32Snapshot" if os.name == "nt" else "ps"
    try:
        procs = _windows_process_table() if os.name == "nt" else _posix_process_table()
    except Exception as e:  # noqa: BLE001 -- a table that cannot be read is said: never an empty table, never a crash
        return {"ok": False, "why": "%s: %s" % (type(e).__name__, e), "source": source}
    return {"ok": True, "procs": procs, "source": source}


def _ancestors(procs, pid):
    """({ancestor pid: True when every link up to it was checked}, cut): pid's parent chain. A link is followed only
    to a parent that is in the table and did not start after its child: a parent id can be stale (the real parent
    ended and its pid went to a later process). A link with a creation time missing on either side is followed and
    marked unchecked. cut is True when CHAIN_MAX links were followed and another was there to follow."""
    up, checked, cur = {}, True, pid
    while True:
        entry = procs.get(cur)
        parent = procs.get(entry[0]) if entry else None
        if parent is None or entry[0] == pid or entry[0] in up:
            return up, False             # no parent left in the table (or the ids run in a circle)
        if entry[1] is None or parent[1] is None:
            checked = False
        elif parent[1] > entry[1]:
            return up, False             # a stale parent id: that process started after this one
        if len(up) >= CHAIN_MAX:
            return up, True
        cur = entry[0]
        up[cur] = checked


def _whose_line(pid, procs, live, left, above_of, env):
    """(the line for pid, the bracketed notes that end it or ''). live: the records whose .alive is held; left: the
    others; above_of: {a live record's pid: _ancestors() of it}."""
    if pid not in procs:
        return "pid %d is not running (the process table does not hold it)" % pid, ""
    up, cut = _ancestors(procs, pid)
    inside, above, unchecked = [], [], False
    for rec in live:
        own = ownership(rec, env)
        tier = "%s: %s" % (own, describe(rec))
        over, over_cut = above_of[rec["pid"]]
        cut = cut or over_cut
        if pid == rec["pid"]:
            inside.append(tier + ", as its tier-run process")
        elif pid == rec.get("child_pid"):
            inside.append(tier + ", as the command it runs")
        elif rec["pid"] in up:
            inside.append(tier + ", as a descendant of its tier-run process")
            unchecked = unchecked or not up[rec["pid"]]
        elif pid in over:
            above.append((own, tier))
            unchecked = unchecked or not over[pid]
    parts = []
    if inside:
        parts.append("IN %s -- %s" % ("a test tier" if len(inside) == 1 else "%d test tiers" % len(inside),
                                      "; ".join(inside)))
    if len(above) == 1:
        parts.append("ABOVE a test tier (an ancestor of its tier-run process, so stopping its tree stops the tier) "
                     "-- %s" % above[0][1])
    elif above:
        text = ("ABOVE %d test tiers (an ancestor of each one's tier-run process, so stopping its tree stops them "
                "all) -- %s" % (len(above), "; ".join(tier for _, tier in above)))
        if any(own != MINE for own, _ in above):
            text += ". Stopping it would stop a tier that is not proven to be the caller's own"
        parts.append(text)
    if parts:
        note = ""
        if cut:
            note += (" [a parent chain was cut at %d links, so the tiers listed may not be all of them, and nothing "
                     "here establishes that the whole tree is the caller's own]" % CHAIN_MAX)
        if unchecked:
            note += (" [a parent link was not verified: a creation time could not be read, so the link was followed "
                     "without checking that the parent started first]")
        return "pid %d is %s" % (pid, ". It is also ".join(parts)), note
    line = ("pid %d: no live test tier's record covers it (it is in no tier and above none). That does not make it "
            "the caller's own: nothing here says whose it is" % pid)
    named = [rec for rec in left if pid in (rec.get("pid"), rec.get("child_pid"))]
    if named:
        line += (". A leftover record (%s.json) names this pid, but nothing holds its proof of life and a pid is "
                 "reused, so it says nothing about this process" % named[0].get("pid"))
    note = " [a parent chain was cut at %d links, so this answer is not complete]" % CHAIN_MAX
    return line, note if cut else ""


def whose(pids, env=None, out=None):
    """One line per pid: the live test tier it is in, the tiers it is above, that no live record covers it, or that
    it is not running. 0 when every pid got an answer, EXIT_UNKNOWN when the process table could not be read."""
    env = os.environ if env is None else env
    out = sys.stdout if out is None else out
    recs = records(tiers_dir(env))       # before the table: a tier that ends in between then reads as not running
    table = read_process_table(env)
    injected = " [process table injected by %s]" % PROC_FAKE_ENV if table["source"] == PROC_FAKE_ENV else ""
    if not table["ok"]:
        for pid in pids:
            out.write("pid %d: the process table could not be read (%s), so nothing says whether a test tier covers "
                      "it. That is no answer: it is not proven to be outside every tier, and not proven to be the "
                      "caller's own%s\n" % (pid, table["why"], injected))
        return EXIT_UNKNOWN
    procs = table["procs"]
    live = [rec for rec, alive in recs if alive is True and isinstance(rec.get("pid"), int)]
    left = [rec for rec, alive in recs if alive is not True]
    above_of = {rec["pid"]: _ancestors(procs, rec["pid"]) for rec in live}
    for pid in pids:
        line, note = _whose_line(pid, procs, live, left, above_of, env)
        out.write(line + injected + note + "\n")
    return 0


# ---------------------------------------------------------------- CLI

USAGE = """usage:
  machine_load.py tier-jobs                  default suite concurrency for this machine ($CLAUDE_TIER_JOBS, else by RAM)
  machine_load.py headroom [--for TEXT]      the memory headroom against this machine's floors
  machine_load.py tier-run [--label TEXT] [--log PATH] [--cwd DIR] [--expected-sha ID] -- COMMAND [ARG...]
  machine_load.py tier-status                the tiers running, waiting or left over
  machine_load.py tier-status --session ID   only that session's tiers, then a count of the rest ("mine": the caller's)
  machine_load.py tier-last [--cwd DIR]      the last test tier of the project holding DIR (nothing when none ran)
  machine_load.py whose PID [PID...]         the live test tier each pid is in or above, and whose session's it is"""


def _opts(args, names):
    """({name: value}, rest) for --name VALUE pairs in names; raises ValueError on anything else."""
    got = {}
    i = 0
    while i < len(args):
        if args[i] == "--":
            return got, args[i + 1:]
        if args[i] in names and i + 1 < len(args):
            got[args[i]] = args[i + 1]
            i += 2
            continue
        raise ValueError("unknown or incomplete argument %r" % args[i])
    return got, None


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE)
        return 0 if argv else EXIT_USAGE
    cmd, args = argv[0], argv[1:]
    try:
        if cmd == "tier-jobs" and not args:
            print(tier_jobs())
            return 0
        if cmd == "headroom":
            got, rest = _opts(args, ("--for",))
            if rest is not None:
                raise ValueError("headroom takes no command")
            verdict, line = check_headroom(got.get("--for", "another session or test tier"))
            print(line)
            return {PASS: EXIT_ROOM, LOW: EXIT_LOW}.get(verdict, EXIT_UNKNOWN)
        if cmd == "tier-run":
            got, rest = _opts(args, ("--label", "--log", "--cwd", "--expected-sha"))
            if not rest:
                raise ValueError("tier-run needs -- COMMAND")
            return tier_run(rest, got.get("--label"), got.get("--log"), got.get("--cwd"),
                            expected_sha=got.get("--expected-sha"))
        if cmd == "tier-status":
            got, rest = _opts(args, ("--session",))
            if rest is not None:
                raise ValueError("tier-status takes no command")
            if got.get("--session") == "":
                raise ValueError("--session needs a session id, or %s" % MINE_ARG)
            return tier_status(session=got.get("--session"))
        if cmd == "tier-last":
            got, rest = _opts(args, ("--cwd",))
            if rest is not None:
                raise ValueError("tier-last takes no command")
            return tier_last(got.get("--cwd") or os.getcwd())
        if cmd == "whose":
            if not args:
                raise ValueError("whose needs at least one PID")
            for arg in args:
                if not (arg.isascii() and arg.isdigit()):
                    raise ValueError("whose takes process ids (numbers), got %r" % arg)
            return whose([int(arg) for arg in args])
        raise ValueError("unknown command %r" % cmd)
    except ValueError as e:
        sys.stderr.write("machine_load.py: %s\n%s\n" % (e, USAGE))
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
