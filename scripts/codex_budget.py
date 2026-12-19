"""codex_budget.py -- the Codex agent budget and the policy data (G#852; the budget-gate section
of the delegation design, as locked by the user 2026-11-07: normal mode, burn mode, the prompt rule).

User rulings, 2026-10-19:
  R4  agents start no Codex call once the weekly meter would pass AGENT_CAP_PERCENT (85%);
      the last 15% of the week is the user's ("85% is yours and 15% is mine", correcting
      a first reading that had it backwards); the user's own Codex use is never gated
  R5  no opinion from a weak model or a low effort (ALLOWED_MODELS / ALLOWED_EFFORTS, an
      allow-list, so a new weak model is out by default)
  R2  the banked resets are the user's, manual only ("manual use only unless it's about to
      expire"): no agent or script ever spends one. The
      account read gives their count and expiry; within BANK_NOTICE_DAYS of an expiry the first
      --status on this machine says so once, as information, with no question
User, 2026-11-07: NORMAL_PROJECT_SLOTS per project, BURN_PROJECT_SLOTS during a burn, MACHINE_SLOTS
on the machine. These are maximums, not reserved capacity, so a fifth burn project can still wait
behind four full ones. A starting policy: measure waits and finished jobs, since retries inflate
refusals.

One copy, imported by codex-ask.py (G#415), and the data both the gate and `--rules` read. Pure decisions plus local file reads; it never
calls Codex (the account read and the fallback ping live in codex-ask.py). A reading is the
account-wide weekly meter: used percent of the 7-day window and its reset time. codex-ask
takes it from Codex's own account read (`account/rateLimits/read`, no model call) right
before every call; the `rate_limits.primary` records in Codex's session logs are the
fallback when that read fails.

The meter limits (AGENT_CAP_PERCENT, a burn's cap) are ADMISSION THRESHOLDS, not hard ceilings, and a
reserve is an estimate: a call can cost more than its reserve, and the user's own use and the
other machine can move the meter past them after a call was admitted (plan 2026-10-19 Execution
record, Task 9; Codex second opinion 2026-11-07).

Test knobs (env), honoured ONLY with CODEX_ASK_TEST=1 (so a session cannot point the gate at
a fake reading): CODEX_ASK_RUN_DIR (call log, lock, override), CODEX_ASK_READING_ROOTS
(os.pathsep-separated dirs scanned for readings), CODEX_ASK_ADMISSION_WAIT_S. ASCII-only.
"""
import glob
import json
import math
import os
import time
from datetime import datetime, timezone

AGENT_CAP_PERCENT = 85.0          # R4: agents stop here; the last 15% of the week is the user's
BURN_DEFAULT_CAP = 99.0           # --burn naming no --cap; 100 only when they name it
BURN_DEFAULT_END = "23:59"        # --burn naming no --until: this time today, when it is at most BURN_MAX_HOURS away,
BURN_NIGHT_END = "06:00"          # ...else this time today (a burn set in the night ends in the morning)
BURN_MAX_HOURS = 18               # a burn's end is at most this many hours after it is set
# After 2026-12-13 (a burn set at 00:02 "burn mode but dont waste tokens" covered the whole machine until 23:59, and
# builds in three other projects spent the user's reserve: "Why are my projects using my last 10 % of usage when burn
# mode is not on??"): a burn covers the project it was set from, BURN_SCOPE_PROJECT; every project only with
# --machine-wide, BURN_SCOPE_MACHINE, when their words cover more than one project. A record with no scope is an older
# version's, which covered every project, so it still does until it ends. Credits mode covers every project.
BURN_SCOPE_PROJECT = "project"
BURN_SCOPE_MACHINE = "machine"
CREDITS_MAX_HOURS = 24.0         # user 2026-12-06: credits mode, past the meter on their bought credits,
                                  # starts on their word only and lasts at most this long
# User, 2026-12-07 (build spec A1): a build (a BUILD_KINDS call) in normal mode
# starts only while used + reserve + running calls' reservations <= min(BUILD_CAP_PERCENT, the pace line), the pace
# line being PACE_BASE_PERCENT + PACE_SPAN_PERCENT x the share of the 7-day week gone. A burn's cap replaces both;
# credits mode is as for every kind; every other kind keeps AGENT_CAP_PERCENT. Start rules, not reserved room.
BUILD_CAP_PERCENT = 60.0
PACE_BASE_PERCENT = 10.0
PACE_SPAN_PERCENT = 50.0
WEEK_S = 7 * 86400.0
BUILD_KINDS = ("implement",)
# User, 2026-12-07 ("Yes, build it", the helper-routing revision, section 2): a helper job is work,
# not a check, so it starts under the builds' lines too (BUILD_CAP_PERCENT and the pace line). It takes no build slot:
# BUILD_KINDS alone hold those. Reviews keep AGENT_CAP_PERCENT.
WORK_KINDS = BUILD_KINDS + ("helper",)
NORMAL_PROJECT_SLOTS = 2          # user, 2026-11-07: calls at once per project, normal mode
BURN_PROJECT_SLOTS = 4            # ...during a burn
MACHINE_SLOTS = 16                # ...on the whole machine, in either mode
LEGACY_SLOTS = 4                  # the old lock, lock.2 to lock.4: their holders count, nothing else
BUILD_MACHINE_SLOTS = 2           # user, 2026-12-07: builds (BUILD_KINDS) at once on the machine, all projects
DEFAULT_RESERVE = 3.0             # per-call reserve until a key or model has MIN_SAMPLES measured calls
RESERVE_FLOOR = 1.0
MIN_SAMPLES = 5
FRESH_MINUTES = 30.0
RESET_TOLERANCE_S = 300.0         # computed reset times drift by seconds; same week within this
BANK_NOTICE_DAYS = 2              # R2: this close to a bank reset's expiry, --status says so once
ADMISSION_WAIT_S = 30.0           # the admission lock is held for file reads only
# R5; the two 6.2 models on the user's 2026-12-07 yes, gpt-6.3-astra on their 2026-12-11 one. Being allowed here is
# the second fence only: a model runs for a kind only where codex-ask.py's KINDS table lists it for that kind.
ALLOWED_MODELS = ("gpt-6-astra", "gpt-6.1-sol", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.3-astra")
ALLOWED_EFFORTS = ("xhigh", "max", "ultra")
OWNER_ONLY_EFFORTS = ("max", "ultra")
# User, 2026-12-07 (build spec A4), from OpenAI's rate card read that day: credits per million tokens at Standard
# speed, (input, cached input, output). A model not listed here has no price: credits() says None, never 0.
CREDIT_RATES = {
    "gpt-6-astra": (250.0, 25.0, 1250.0),
    "gpt-6.2-astra": (200.0, 10.0, 1000.0),
    "gpt-6.3-astra": (200.0, 10.0, 1000.0),  # rate card read 2026-12-11, learn.chatgpt.com/docs/pricing
    "gpt-6.1-sol": (50.0, 2.5, 250.0),
    "gpt-6.2-sol": (50.0, 2.5, 250.0),
}
NEWEST_FILES = 20                 # session files scanned per root, newest first
HOOK_NEWEST_FILES = 5             # the MCP hook must stay fast
OVER_MESSAGE = ("Codex agent budget: %.1f%% used, cap %.0f%%, this call reserves %.1f%%; "
                "resets %s. Carrying on without Codex.")
HELD_MESSAGE = ("Codex agent budget: %.1f%% used, cap %.0f%%, this call reserves %.1f%%, running calls "
                "hold %.1f%%; the meter alone would allow it. Retry when one ends.")
BUILD_CAP_MESSAGE = ("Codex agent budget: %.1f%% used; builds and helper jobs start only under %.0f%% of the week, and this call "
                     "reserves %.1f%%; resets %s. Carrying on without Codex.")
BUILD_PACE_MESSAGE = ("Codex agent budget: %.1f%% used, this call reserves %.1f%%; builds and helper jobs wait for the "
                      "pace line, "
                      "%.1f%% now (%.0f%% + %.0f%% x the share of the week gone). Retry later: the line rises "
                      "through the week.")
# The token a refusal's CODEX-ASK line carries first (refused=<token>:<text>), so a caller never
# parses English. Exit 6 means waiting can help; exit 2 means the meter itself stopped the call.
REASON_OVER_CAP = "over-cap"                # exit 2
REASON_POLICY = "policy"                    # exit 3: scope, model, the floor, a ui cwd in a repo
REASON_EFFORT = "effort-refused"            # exit 3: max or ultra with no word and no burn
REASON_NO_READING = "no-reading"            # exit 4
REASON_NO_CODEX = "no-codex"                # exit 5
REASON_PROJECT_SLOTS = "project-slots"      # exit 6: this project is at its limit
REASON_MACHINE_SLOTS = "machine-slots"      # exit 6: the machine is at its limit
REASON_BUILD_SLOTS = "build-slots"          # exit 6: the machine's BUILD_MACHINE_SLOTS builds are running
REASON_RUNNING_RESERVE = "running-reserve"  # exit 6: running calls hold the meter's headroom
REASON_BUILD_CAP = "build-cap"              # exit 2: a build at or over BUILD_CAP_PERCENT, or one that would cross it
REASON_BUILD_PACE = "build-pace"            # exit 6: a build under BUILD_CAP_PERCENT but over the pace line
REASON_ADMISSION = "admission-busy"         # exit 6: the admission lock stayed busy
REASON_CANCELLED = "cancelled"              # exit 6: its caller's --cancel-file appeared before it was admitted
REASON_BRIEF_TODO = "brief-todo"            # exit 7: an unfinished ui brief
REASON_USAGE = "usage"                      # exit 64
# The token each decide verdict carries that its exit code alone does not name (OVER is the plain cap's exit 2).
VERDICT_TOKENS = {"HELD": REASON_RUNNING_RESERVE, "BUILD-CAP": REASON_BUILD_CAP, "BUILD-PACE": REASON_BUILD_PACE}
EXIT_BRIEF_TODO = 7
BRIEF_TODO_MARKER = "TODO(Claude)"          # shared with run_codex_briefs.py
SANDBOX_MARKER = ".codex-sandbox.json"      # written by codex-page.py sandbox: its source repo


def test_knob(name):
    """An env override, honoured only while CODEX_ASK_TEST=1 (tests set it; sessions do not)."""
    if os.environ.get("CODEX_ASK_TEST") != "1":
        return None
    return os.environ.get(name) or None


def run_dir():
    return test_knob("CODEX_ASK_RUN_DIR") or os.path.join(
        os.path.expanduser("~"), ".claude", "run", "codex")


def project_limit(burn):
    """How many calls one project may have running. Every held slot of the project counts against
    it, so calls left over from a burn hold a new call back until they end."""
    return BURN_PROJECT_SLOTS if burn else NORMAL_PROJECT_SLOTS


def canonical_path(path):
    """One spelling per folder: junctions, symlinks, separators and case do not split a project."""
    try:
        real = os.path.realpath(path)
    except (OSError, ValueError):
        real = os.path.abspath(path)
    return os.path.normcase(os.path.normpath(real))


def _git_dir_at(folder):
    """The common git directory of a checkout rooted at this folder, else None. Read from the files
    git itself writes, so it needs no git process: a worktree's .git file names its private git
    directory, and that directory's commondir file names the main one."""
    dotgit = os.path.join(folder, ".git")
    if os.path.isdir(dotgit):
        return dotgit
    if not os.path.isfile(dotgit):
        return None
    try:
        with open(dotgit, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read().strip()
    except OSError:
        return dotgit
    if not text.startswith("gitdir:"):
        return dotgit
    private = os.path.normpath(os.path.join(folder, text[len("gitdir:"):].strip()))
    try:
        with open(os.path.join(private, "commondir"), "r", encoding="utf-8", errors="replace") as fh:
            return os.path.normpath(os.path.join(private, fh.read().strip()))
    except OSError:
        return private


def _sandbox_source(folder):
    """The project_id codex-page.py sandbox recorded in this folder, else None."""
    try:
        with open(os.path.join(folder, SANDBOX_MARKER), "r", encoding="utf-8") as fh:
            found = json.load(fh).get("project_id")
    except (OSError, ValueError, AttributeError):
        return None
    return found if isinstance(found, str) and found.strip() else None


def project_id(cwd):
    """Who a call counts as for slots, and for nothing else: the `project` field keeps the folder's
    name, which codex-page.py calls_for reads. In a git repo the canonical common git directory, so
    a worktree or a subfolder counts as its main checkout. For a page sandbox the source repo its
    marker records, else the <Project> of a <Project>--<page> folder under the run dir's pages/,
    which groups a project's older sandboxes with each other but not with its repo. Otherwise the
    canonical folder."""
    start = os.path.realpath(cwd)
    pages = canonical_path(os.path.join(run_dir(), "pages"))
    p = start
    while True:
        common = _git_dir_at(p)
        if common:
            return canonical_path(common)
        source = _sandbox_source(p)
        if source:
            return source
        parent = os.path.dirname(p)
        if canonical_path(parent) == pages and "--" in os.path.basename(p):
            return "name:" + os.path.normcase(os.path.basename(p).split("--", 1)[0])
        if parent == p:
            return canonical_path(start)
        p = parent


def reading_roots():
    env = test_knob("CODEX_ASK_READING_ROOTS")
    if env:
        return [p for p in env.split(os.pathsep) if p]
    home = os.path.expanduser("~")
    return [os.path.join(home, ".codex", "sessions"),
            os.path.join(home, ".codex-openai", "sessions"),
            os.path.join(run_dir(), "calls")]


def _epoch(ts):
    try:
        return datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S").replace(
            tzinfo=timezone.utc).timestamp()
    except (ValueError, TypeError):
        return None


def _rate_limit_dicts(obj):
    """Every dict stored under a `rate_limits` key anywhere inside obj."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "rate_limits" and isinstance(v, dict):
                yield v
            else:
                for d in _rate_limit_dicts(v):
                    yield d
    elif isinstance(obj, list):
        for v in obj:
            for d in _rate_limit_dicts(v):
                yield d


def parse_lines(lines, default_ts=""):
    """Readings in these JSONL lines: {ts, used, window_min, resets_at, plan}. A line with
    no `timestamp` takes default_ts (codex-ask passes the run's end time); a relative
    `resets_in_seconds` becomes an absolute resets_at."""
    out = []
    for line in lines:
        if '"rate_limits"' not in line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        ts = obj.get("timestamp") if isinstance(obj, dict) else None
        ts = ts if isinstance(ts, str) and ts else default_ts
        for rl in _rate_limit_dicts(obj):
            pri = rl.get("primary")
            if not isinstance(pri, dict) or pri.get("used_percent") is None:
                continue
            try:
                used = float(pri["used_percent"])
            except (TypeError, ValueError):
                continue
            resets = pri.get("resets_at")
            if resets is None and pri.get("resets_in_seconds") is not None:
                base = _epoch(ts)
                if base is not None:
                    resets = base + float(pri["resets_in_seconds"])
            out.append({"ts": ts, "used": used, "window_min": pri.get("window_minutes"),
                        "resets_at": resets, "plan": rl.get("plan_type")})
    return out


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def newest_in_root(root, max_files=NEWEST_FILES):
    files = glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True)
    files.sort(key=_mtime, reverse=True)
    best = None
    for f in files[:max_files]:
        try:
            with open(f, "r", encoding="utf-8", errors="replace") as fh:
                for s in parse_lines(fh):
                    if best is None or s["ts"] > best["ts"]:   # ISO-8601 sorts lexically
                        best = s
        except OSError:
            continue
    return best


def newest_reading(roots=None, max_files=NEWEST_FILES):
    """(newest reading or None, {root: its newest reading or None})."""
    roots = reading_roots() if roots is None else roots
    per_root = {r: newest_in_root(r, max_files) for r in roots}
    present = [s for s in per_root.values() if s]
    best = max(present, key=lambda s: s["ts"]) if present else None
    return best, per_root


def homes_conflict(per_root, now_epoch):
    """True when two roots claim different LIVE weeks (reset times apart by more than
    RESET_TOLERANCE_S): the evidence is unreliable and must not authorize spend. Only FRESH
    readings count: an old reading from a previous window (its reset still in the future,
    say after an early reset) is history that a fresh reading supersedes, or a ping could
    never clear the conflict (Codex review 2026-10-19, finding 8)."""
    live = sorted(float(s["resets_at"]) for s in per_root.values()
                  if s and s.get("resets_at") and float(s["resets_at"]) > now_epoch
                  and _is_recent(s, now_epoch))
    return bool(live) and (live[-1] - live[0]) > RESET_TOLERANCE_S


def _is_recent(reading, now_epoch):
    age = age_minutes(reading, now_epoch)
    return age is not None and age <= FRESH_MINUTES


def age_minutes(reading, now_epoch):
    base = _epoch(reading.get("ts")) if isinstance(reading, dict) else None
    if base is None:
        return None
    return max(0.0, (now_epoch - base) / 60.0)


def freshness(reading, now_epoch, conflict=False, unmeasured_since=None):
    """(fresh, why). Fresh = under FRESH_MINUTES old, its week still live, the roots agree,
    and taken after any call whose cost was never measured (unmeasured_since, an ISO time)."""
    if reading is None:
        return False, "no Codex usage reading on this machine"
    if conflict:
        return False, "the Codex homes disagree on the current week"
    if unmeasured_since and str(reading.get("ts") or "") < unmeasured_since:
        return False, "a Codex call since this reading left its usage unmeasured"
    resets = reading.get("resets_at")
    if not resets:
        return False, "the reading has no reset time"
    if now_epoch >= float(resets):
        return False, "the reading's week has already reset"
    age = age_minutes(reading, now_epoch)
    if age is None:
        return False, "the reading's time is unreadable"
    if age > FRESH_MINUTES:
        return False, "the reading is %d min old" % int(age)
    return True, "reading %d min old" % int(age)


def fmt_local(epoch):
    try:
        return datetime.fromtimestamp(float(epoch)).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        return "?"


def held_reserve(record):
    """What one running holder holds back: its own recorded reservation. A holder still before its
    admission holds nothing, because it has to pass this same gate before it starts; a holder with
    no record (an old lock file, an unreadable one) holds the default."""
    if isinstance(record, dict):
        if record.get("phase") in ("pending", "status"):
            return 0.0
        held = record.get("reserve")
        if isinstance(held, (int, float)) and not isinstance(held, bool) and held >= 0:
            return float(held)
    return DEFAULT_RESERVE


def reconcile_ended(used, resets_at, held_back, records, since):
    """(meter, held_back) once every call that ENDED at or after `since` (an epoch) is counted. Pure.
    A call still pending when this one took its slots holds nothing in that snapshot, and it can
    reserve, run and end while this one waits for its reading, so its spend can be in neither the
    snapshot, nor the reservations still held, nor a reading taken before it ended (Codex review
    2026-11-07, finding 1). Its record settles it. Within one week the meter only rises, so a
    used_after from the reading's week is a floor on the meter now, and that call's reservation is
    spent, not held; a record from another week says nothing about this one. With no used_after its
    spend is unknown, so its own reservation still counts. held_back is keyed by call id where a
    holder's record names its call (running_reservations), as a record is."""
    meter, held = float(used), dict(held_back)
    for rec in records:
        ended = rec.get("ended")
        if (rec.get("type") != "call" or isinstance(ended, bool) or not isinstance(ended, (int, float))
                or ended < since):
            continue
        after = rec.get("used_after")
        if isinstance(after, (int, float)) and not isinstance(after, bool):
            week = rec.get("resets_after")
            if (isinstance(week, (int, float)) and isinstance(resets_at, (int, float))
                    and abs(float(week) - float(resets_at)) > RESET_TOLERANCE_S):
                continue
            meter = max(meter, float(after))
            held.pop(rec.get("id"), None)
        else:
            held[rec.get("id")] = max(held.get(rec.get("id"), 0.0), held_reserve(rec))
    return meter, held


def pace_limit(resets_at_epoch, now_epoch):
    """The build pace line, in percent of the week: PACE_BASE_PERCENT + PACE_SPAN_PERCENT x the share of the 7-day
    window gone, that share clamped to 0..1. The window is the WEEK_S before the reading's reset. Pure."""
    gone = (now_epoch - (float(resets_at_epoch) - WEEK_S)) / WEEK_S
    f = min(1.0, max(0.0, gone))
    return PACE_BASE_PERCENT + PACE_SPAN_PERCENT * f


def decide(reading, now_epoch, reserve, cap, conflict=False, burn=False, unmeasured_since=None,
           running_reserve=0.0, credits=False, build=False):
    """("GO", 0, note) | ("STALE", 4, why) | ("OVER", 2, message) | ("HELD", 6, message), and for a build
    ("BUILD-CAP", 2, message) | ("BUILD-PACE", 6, message). Pure. During
    a user's burn (spec 3.5: "until the meter hits the limit") no reserve is held back for this
    call, so the burn can run the meter to the cap instead of stopping a reserve short of it. A call
    already running does not show on the meter yet, so running_reserve, the sum of those calls'
    own reservations, counts burn or not. OVER is the meter itself stopping the call, which waiting
    will not change. HELD is the meter alone allowing it and only those reservations stopping it,
    which ends when they do, so a sweep waits rather than ending. In the user's credits mode (user,
    2026-12-06) the meter stops nothing: their bought credits pay once it reads 100%. The reading must
    still be fresh, and the slots still apply.
    A build (user 2026-12-07) in normal mode has two lines of its own, BUILD_CAP_PERCENT and the pace line:
    BUILD-CAP when the meter is at or over the cap or this call's reserve would carry it over (waiting will not
    help this week), BUILD-PACE when it is under the cap but the meter and this call's reserve are over the pace
    line (the line rises, so waiting helps), HELD when only running calls' reservations carry it over the lower
    line. A burn's cap replaces both lines, and credits mode stops nothing, as for every kind."""
    fresh, why = freshness(reading, now_epoch, conflict, unmeasured_since)
    if not fresh:
        return "STALE", 4, why
    used = reading["used"]
    if credits:
        return "GO", 0, "%.1f%% used, credits mode: past the meter on the user's credits" % used
    own = 0.0 if burn else reserve
    if build and not burn:
        top = min(cap, BUILD_CAP_PERCENT)
        pace = pace_limit(reading["resets_at"], now_epoch)
        line = min(top, pace)
        if used >= top - 1e-9 or used + own > top + 1e-9:
            return "BUILD-CAP", 2, BUILD_CAP_MESSAGE % (used, top, own, fmt_local(reading.get("resets_at")))
        if used + own > pace + 1e-9:
            return "BUILD-PACE", 6, BUILD_PACE_MESSAGE % (used, own, pace, PACE_BASE_PERCENT, PACE_SPAN_PERCENT)
        if used + own + running_reserve > line + 1e-9:
            return "HELD", 6, HELD_MESSAGE % (used, line, own, running_reserve)
        return "GO", 0, ("%.1f%% used + %.1f%% reserve within the build line %.1f%% (under %.0f%% and the pace "
                         "line)" % (used, own, line, top))

    def fits(extra):
        if burn:
            return used + extra < cap - 1e-9
        return used + own + extra <= cap + 1e-9

    if fits(running_reserve):
        if burn:
            return "GO", 0, "%.1f%% used, burning to cap %.0f%%" % (used, cap)
        return "GO", 0, "%.1f%% used + %.1f%% reserve within cap %.0f%%" % (used, own, cap)
    if fits(0.0):
        return "HELD", 6, HELD_MESSAGE % (used, cap, own, running_reserve)
    return "OVER", 2, OVER_MESSAGE % (used, cap, own, fmt_local(reading.get("resets_at")))


def pending_log_snapshot():
    """Read published pending files. A disappearing file means a merge raced this read."""
    directory = os.path.join(run_dir(), "calls.pending")
    try:
        names = sorted(os.listdir(directory))
    except FileNotFoundError:
        return {}
    out = {}
    for name in names:
        if name.endswith(".json"):
            with open(os.path.join(directory, name), "rb") as fh:
                out[name] = fh.read()
    return out


def pending_log_entries(snapshot):
    """An interrupted merge comes first; all other records keep file order."""
    entries = []
    for name, raw in snapshot.items():
        try:
            entry = json.loads(raw)
            offset, line = entry["offset"], entry["line"]
            if (offset is not None and (type(offset) is not int or offset < 0)
                    or not isinstance(line, str) or not line.endswith("\n")
                    or len(line.splitlines()) != 1 or not isinstance(json.loads(line), dict)):
                raise ValueError("invalid pending record")
        except (ValueError, TypeError, KeyError) as exc:
            raise OSError("cannot read pending call record %s: %s" % (name, exc)) from exc
        entries.append((name, entry))
    if sum(entry["offset"] is not None for _name, entry in entries) > 1:
        raise OSError("more than one pending call has a saved log offset")
    return sorted(entries, key=lambda item: (item[1]["offset"] is None, item[0]))


def call_log_lines(opener=None):
    """Read the log and pending records once each, without taking a lock or writing.
    Compare pending files on both sides of the log read. If a merge moved a record meanwhile,
    retry. A saved offset replaces the unfinished log tail, including an already complete tail.
    Distinct pending files remain distinct even when their records are identical."""
    opener = opener or open
    path = os.path.join(run_dir(), "calls.jsonl")
    for _attempt in range(100):
        try:
            before = pending_log_snapshot()
            try:
                with opener(path, "rb") as fh:
                    raw = fh.read()
            except FileNotFoundError:
                raw = b""
            after = pending_log_snapshot()
        except FileNotFoundError:
            continue
        if before != after:
            continue
        for _name, entry in pending_log_entries(before):
            line = entry["line"].encode("utf-8")
            offset = entry["offset"]
            if offset is not None:
                if len(raw) < offset or not line.startswith(raw[offset:]):
                    raise OSError("call log does not match the saved pending offset")
                raw = raw[:offset]
            raw += line
        return raw.decode("utf-8", "replace").splitlines()
    raise OSError("call log kept changing while it was read")


def load_records():
    out = []
    try:
        lines = call_log_lines()
    except OSError:
        # A pending record that cannot be read must never hide the log itself: the gate sums
        # running calls' reservations from these records, so an empty list would let calls in.
        try:
            with open(os.path.join(run_dir(), "calls.jsonl"), "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError:
            return out
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


MEASURED_EXITS = (0, 5)            # a call that ran: done, or Codex failed / timed out


def _p90(deltas):
    """The 90th percentile of sorted deltas, never below RESERVE_FLOOR."""
    p90 = deltas[int(math.ceil(0.9 * len(deltas))) - 1]
    return max(RESERVE_FLOOR, p90)


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def credits(tokens, model):
    """What a call's tokens cost in credits at CREDIT_RATES (Standard speed), or None when that cannot be told: a model
    the rate card does not list (never 0), or token counts that are missing, not numbers, negative, or with more
    cached input than input. tokens is a session file's total_token_usage:
    ((input_tokens - cached_input_tokens) x input rate + cached_input_tokens x cached rate + output_tokens x output
    rate) / 1e6. output_tokens already includes reasoning_output_tokens, so reasoning is never added again."""
    rates = CREDIT_RATES.get(model)
    if rates is None or not isinstance(tokens, dict):
        return None
    counts = [tokens.get(k) for k in ("input_tokens", "cached_input_tokens", "output_tokens")]
    if not all(_number(c) and c >= 0 for c in counts):
        return None
    inp, cached, out = (float(c) for c in counts)
    if cached > inp:
        return None
    rate_in, rate_cached, rate_out = rates
    return ((inp - cached) * rate_in + cached * rate_cached + out * rate_out) / 1e6


def credits_mode_record(r):
    """Whether a call record says it ran in the user's credits mode: credits_mode true, or, in records written
    before build spec A4 gave `credits` the call's cost (a number), credits true."""
    return r.get("credits_mode") is True or r.get("credits") is True


def attributable(r, plan):
    """Whether a call record's measured delta is that call's own cost under this plan (build spec A3, user
    2026-12-07). All must hold: the record names the plan of the current reading (a reading with no plan counts no
    record); it was not a credits-mode call; its meter readings before and after are both numbers under 100 (a full
    meter hides what a call spent); it crossed no weekly reset (both reset times present and within
    RESET_TOLERANCE_S, since computed reset times drift by seconds); and it is recorded as not overlapped. A record
    missing any of those does not count, so every record from before 2026-12-07 drops out."""
    if not (isinstance(plan, str) and plan):
        return False
    if r.get("plan") != plan:
        return False
    if credits_mode_record(r):
        return False
    before, after = r.get("used_before"), r.get("used_after")
    if not (_number(before) and _number(after) and before < 100.0 and after < 100.0):
        return False
    rb, ra = r.get("resets_before"), r.get("resets_after")
    if not (_number(rb) and _number(ra) and abs(float(rb) - float(ra)) <= RESET_TOLERANCE_S):
        return False
    return r.get("overlapped") is False


def reserve_for(model, kind, effort, records, *, tier, plan):
    """The reserve for one call, from measured per-call deltas (90th percentile, floor 1.0), over attributable
    records only (see attributable; plan is the current reading's plan type).

    1. The call's own key, (model, kind, effort, tier), once it has MIN_SAMPLES measured calls: a
       short review and a broad ui or max-effort call no longer share one figure (Codex
       second opinion 2026-10-20), nor a Fast call and a Standard one (build spec A3).
    2. Else the model's figure over all its kinds and tiers, but never below DEFAULT_RESERVE: that
       figure can be built from the model's cheap kinds, and an unmeasured broad call needs a
       conservative estimate.
    3. Else (under MIN_SAMPLES on the model too) DEFAULT_RESERVE.

    A failed or timed-out call that was measured counts too: dropping it would bias the
    reserve low, since a timeout can be the costliest call (Codex second opinion
    2026-10-19, finding 6)."""
    measured = [r for r in records
                if r.get("type") == "call" and r.get("kind") != "ping"
                and r.get("model") == model and r.get("exit") in MEASURED_EXITS
                and isinstance(r.get("delta"), (int, float)) and r["delta"] >= 0
                and attributable(r, plan)]
    keyed = sorted(float(r["delta"]) for r in measured
                   if r.get("tier") == tier
                   if r.get("kind") == kind and r.get("effort") == effort)
    if len(keyed) >= MIN_SAMPLES:
        return _p90(keyed)
    deltas = sorted(float(r["delta"]) for r in measured)
    if len(deltas) < MIN_SAMPLES:
        return DEFAULT_RESERVE
    return max(DEFAULT_RESERVE, _p90(deltas))


def calibration(records, now_epoch):
    """{(model, kind, effort): {measured, unmeasured, overlapped, newest_days}} over the calls that
    ran, so weak calibration shows: a busy machine's overlapping calls have no cost of their own,
    and they stay unattributed, never divided up. newest_days is the age of the newest measured
    sample, or None when the key has none."""
    out = {}
    for r in records:
        if (r.get("type") != "call" or r.get("kind") == "ping" or not r.get("model")
                or r.get("exit") not in MEASURED_EXITS):
            continue
        row = out.setdefault((r.get("model"), r.get("kind"), r.get("effort")), {
            "measured": 0, "unmeasured": 0, "overlapped": 0, "newest_days": None})
        delta = r.get("delta")
        if isinstance(delta, (int, float)) and delta >= 0:
            row["measured"] += 1
            when = _epoch(r.get("t"))
            if when is not None:
                age = max(0.0, (now_epoch - when) / 86400.0)
                if row["newest_days"] is None or age < row["newest_days"]:
                    row["newest_days"] = age
        else:
            row["unmeasured"] += 1
            if r.get("overlapped"):
                row["overlapped"] += 1
    return out


def override_path():
    return os.path.join(run_dir(), "cap-override.json")


def credits_on(override):
    """Whether an active override is the user's credits mode. active_cap has already checked its
    window, so only a valid one reaches here."""
    return bool(override) and override.get("credits") is True


def burn_effort(override):
    """Whether max or ultra may run with no per-call word: a burn yes, credits mode no (user
    2026-12-06: credits mode changes the meter, nothing else; they cost the user money)."""
    return bool(override) and not credits_on(override)


def credits_window_ok(o, now_epoch):
    """A credits override counts only with their words, a recorded start, and an end no more than
    CREDITS_MAX_HOURS after that start and after now."""
    try:
        until = float(o["until"])
        start = float(o["set_epoch"])
    except (KeyError, TypeError, ValueError):
        return False
    said = o.get("owner_said")
    span = CREDITS_MAX_HOURS * 3600.0
    return (isinstance(said, str) and bool(said.strip()) and 0.0 < until - start <= span
            and until - now_epoch <= span)


def burn_default_end(now_epoch):
    """The end of a --burn naming no --until, as "YYYY-MM-DD HH:MM" local time: BURN_DEFAULT_END today when that is
    at most BURN_MAX_HOURS away, else BURN_NIGHT_END today (a burn set in the night ends in the morning)."""
    day = datetime.fromtimestamp(now_epoch).strftime("%Y-%m-%d ")
    text = day + BURN_DEFAULT_END
    if datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp() - now_epoch > BURN_MAX_HOURS * 3600.0:
        return day + BURN_NIGHT_END
    return text


def burn_scope(override):
    """BURN_SCOPE_MACHINE or BURN_SCOPE_PROJECT. Credits mode, and a record with no scope (an older version's, which
    covered every project), are machine-wide; any other value covers at most the project it names."""
    scope = override.get("scope")
    if credits_on(override) or scope is None or scope == BURN_SCOPE_MACHINE:
        return BURN_SCOPE_MACHINE
    return BURN_SCOPE_PROJECT


def burn_covers(override, project_id):
    """Whether an active override applies to a call from project_id (project_id(cwd), the identity a call counts as
    for slots): a machine-wide one to every project, a project's only to that project."""
    if not override:
        return False
    if burn_scope(override) == BURN_SCOPE_MACHINE:
        return True
    return project_id is not None and override.get("project_id") == project_id


def cap_for(now_epoch, project_id):
    """(cap, override or None, elsewhere or None) for a call from project_id: the burn that covers it, else normal
    mode, with a burn on for another project only as elsewhere, for the lines that name it. Every decision about a
    call (the meter cap, the effort, the project's limit, admission, the refusal) reads this, never active_cap alone."""
    cap, o = active_cap(now_epoch)
    if o is not None and not burn_covers(o, project_id):
        return AGENT_CAP_PERCENT, None, o
    return (cap, o, None)


def time_left(until, now_epoch):
    try:
        s = max(0, int(float(until) - now_epoch))
    except (TypeError, ValueError, OverflowError):
        return "? left"
    return "%dh %02dm left" % (s // 3600, (s % 3600) // 60)


def burn_where(override):
    """Who a burn covers, for a line: machine-wide, or the folder of the project that set it (ASCII, for --rules)."""
    if burn_scope(override) == BURN_SCOPE_MACHINE:
        return "machine-wide"
    name = str(override.get("project") or "?").encode("ascii", "replace").decode("ascii")
    return "for project %s only" % name


def burn_reach(override, now_epoch, applies):
    """The clause every line naming a burn carries: its time left, who it covers, and whether it applies to the
    calling project."""
    return "%s, %s, so it %s to this project" % (time_left(override.get("until"), now_epoch), burn_where(override),
                                                  "applies" if applies else "does not apply")


def mode_line(cap, override, now_epoch=None, elsewhere=None):
    """The current mode's short form for the calling project, from the policy data: override is the burn that covers
    it, elsewhere a burn on for another project only (cap_for), named on a line of its own."""
    now_epoch = time.time() if now_epoch is None else now_epoch
    if credits_on(override):
        return ("Mode: credits until %s, machine-wide. The meter stops no call: bought credits pay "
                "past it. %d calls at once per project, %d on the machine, max or ultra only on the "
                "user's word. Rules: codex-ask.py --rules" % (
                    fmt_local(override.get("until")), BURN_PROJECT_SLOTS, MACHINE_SLOTS))
    if override:
        return ("Mode: burn until %s (%s). Meter limit %.0f%%, %d calls at once per project, %d "
                "on the machine, max or ultra if the call asks. Rules: codex-ask.py --rules" % (
                    fmt_local(override.get("until")), burn_reach(override, now_epoch, True), cap,
                    BURN_PROJECT_SLOTS, MACHINE_SLOTS))
    line = ("Mode: normal%s. Meter limit %.0f%%, %d calls at once per project, %d on the machine, max or "
            "ultra only on the user's word. Rules: codex-ask.py --rules" % (
                " for this project" if elsewhere else "", cap, NORMAL_PROJECT_SLOTS, MACHINE_SLOTS))
    if elsewhere:
        line += "\nAnother project's burn: until %s (%s)." % (
            fmt_local(elsewhere.get("until")), burn_reach(elsewhere, now_epoch, False))
    return line


def active_cap(now_epoch):
    """(cap, override dict or None): the override as stored, whichever projects it covers. An override only RAISES
    the cap, and only until its `until` time; anything unreadable is ignored. A decision about a call reads
    cap_for, which applies a burn only to the projects it covers."""
    try:
        with open(override_path(), "r", encoding="utf-8") as fh:
            o = json.load(fh)
        cap = float(o["cap"])
        until = float(o["until"])
    except (OSError, ValueError, KeyError, TypeError):
        return AGENT_CAP_PERCENT, None
    if o.get("credits") is not None and not (o.get("credits") is True and credits_window_ok(o, now_epoch)):
        return AGENT_CAP_PERCENT, None
    if now_epoch < until and AGENT_CAP_PERCENT < cap <= 100.0:
        return cap, o
    return AGENT_CAP_PERCENT, None


def path_forms(p):
    """The path as given (made absolute) and its canonical target, junctions and symlinks
    resolved: a clean-looking name can point at the home folder (Codex review 2026-10-19,
    finding 4)."""
    a = os.path.abspath(p)
    try:
        r = os.path.realpath(p)
    except (OSError, ValueError):
        r = a
    return (a, r) if os.path.normcase(r) != os.path.normcase(a) else (a,)


def scope_refusal(cwd):
    """A refusal reason when the cwd is not one project folder, else None: the home folder or a
    drive root, as given or once resolved (Codex's read-only sandbox limits writes, not reads).
    No project is blocked by name: a project that handles sensitive personal data uses Codex like
    any project, and its own project rules (and codex-triggers.json's isolate_cwd seal) decide what
    a prompt may carry (user, 2026-10-19)."""
    home = os.path.abspath(os.path.expanduser("~"))
    for a in path_forms(cwd):
        if os.path.normcase(a.rstrip("\\/")) == os.path.normcase(home.rstrip("\\/")) or os.path.dirname(a) == a:
            return "point Codex at one project folder, not %s" % a
    a = path_forms(cwd)[-1]
    if not os.path.isdir(a):
        return "the cwd is not a folder: %s" % a
    return None


def reading_from_account(result, ts):
    """A reading from the result of Codex's `account/rateLimits/read` (app-server protocol,
    measured on codex-cli 0.163.0-alpha.10.2: rateLimits.primary.{usedPercent, resetsAt,
    windowDurationMins}, rateLimitResetCredits.{availableCount, credits[].expiresAt}), or
    None. `bank` carries the reset credits, so the status line reports them as the account
    does instead of assuming."""
    if not isinstance(result, dict):
        return None
    rl = result.get("rateLimits")
    if not isinstance(rl, dict):
        by = result.get("rateLimitsByLimitId")
        rl = by.get("codex") if isinstance(by, dict) else None
    pri = rl.get("primary") if isinstance(rl, dict) else None
    if not isinstance(pri, dict) or pri.get("usedPercent") is None:
        return None
    try:
        used = float(pri["usedPercent"])
    except (TypeError, ValueError):
        return None
    bank = None
    rc = result.get("rateLimitResetCredits")
    if isinstance(rc, dict) and isinstance(rc.get("availableCount"), int):
        exp = [c.get("expiresAt") for c in (rc.get("credits") or [])
               if isinstance(c, dict) and c.get("status") == "available" and c.get("expiresAt")]
        bank = {"available": rc["availableCount"], "expires_at": min(exp) if exp else None}
    return {"ts": ts, "used": used, "window_min": pri.get("windowDurationMins"),
            "resets_at": pri.get("resetsAt"), "plan": rl.get("planType"), "source": "account",
            "bank": bank}


def bank_reset_clause(bank=None):
    """The account's own word on the bank resets when the reading carries it, count included; nothing
    otherwise, so no date is ever assumed. Information only: the status line asks them nothing."""
    if bank is None:
        return ""
    count = bank.get("available", 0)
    if count >= 1:
        exp = bank.get("expires_at")
        return "; %d bank reset%s available (the user's, manual use only)%s" % (
            count, "" if count == 1 else "s", ", next expires %s" % fmt_local(exp) if exp else "")
    return "; no bank reset available"


def bank_notice(bank, now_epoch):
    """(expiry key, one line) when a bank reset expires within BANK_NOTICE_DAYS, else (None, None).
    Information for the user, with no question."""
    exp = bank.get("expires_at") if isinstance(bank, dict) else None
    if not exp or bank.get("available", 0) < 1:
        return None, None
    try:
        exp = float(exp)
    except (TypeError, ValueError):
        return None, None
    if not now_epoch < exp <= now_epoch + BANK_NOTICE_DAYS * 86400:
        return None, None
    return int(exp), ("Bank resets: %d available, the next expires %s. For the user's information only: "
                      "they are the user's, by hand, and no agent or script uses one." % (bank["available"], fmt_local(exp)))


def bank_notice_once(bank, now_epoch):
    """That line the first time it applies on this machine, keyed to that expiry, then None. Once per
    machine, not once across both: the other machine keeps its own marker."""
    key, line = bank_notice(bank, now_epoch)
    if key is None:
        return None
    os.makedirs(run_dir(), exist_ok=True)
    try:
        with open(os.path.join(run_dir(), "bank-notice-%d.marker" % key), "x", encoding="utf-8",
                  newline="") as fh:
            fh.write(line)
    except FileExistsError:
        return None
    except OSError:
        pass
    return line


def status_line(reading, now_epoch, conflict=False, cap=None, override=None):
    cap = AGENT_CAP_PERCENT if cap is None else cap
    capnote = "agent cap %.0f%%" % cap
    if credits_on(override):
        capnote += ' -- credits mode until %s, user: "%s"; the meter stops no call' % (
            fmt_local(override.get("until")), override.get("owner_said", "?"))
    elif override:
        capnote += ' -- burn override until %s, user: "%s"' % (
            fmt_local(override.get("until")), override.get("owner_said", "?"))
    if reading is None:
        return ("Codex: no usage reading on this machine (%s); agents start no Codex call "
                "until one is taken." % capnote)
    _fresh, why = freshness(reading, now_epoch, conflict)
    if reading.get("source") == "account" and (age_minutes(reading, now_epoch) or 0.0) < 1.0:
        why = "read from the account just now"
    return "Codex: %.1f%% used this week (%s; %s), resets %s%s." % (
        reading["used"], capnote, why, fmt_local(reading.get("resets_at")),
        bank_reset_clause(reading.get("bank")))
