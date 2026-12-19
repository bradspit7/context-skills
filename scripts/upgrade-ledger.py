#!/usr/bin/env python3
"""upgrade-ledger.py -- fires->outcome ledger for the upgrade-reflection loop (G#21).

The nudge hook logs STIMULUS (fires.log); this tool adds the RESPONSE side and the
reconciliation, so rubber-stamp dismissals become distinguishable from correct zeros.
A fire with no response row IS the dismissal signal -- absence is the metric.

Modes:
  record   deterministic response write-path (called by reflect-upgrades Step 5):
             upgrade-ledger.py record --layer nudge|wrap|manual --status <enum>
                 --candidate "G#25@central,SHOPSITE-161@project" --reason "short" [--session <id>]
           TAG EVERY REF with its SCOPE (G#296): <ref>@central|project|catalog. --status is ONE
           strongest outcome per reflection, so a mixed-scope reflection otherwise loses its
           project leg. A bare untagged ref is still accepted for legacy compatibility, but on a
           filed-* status the write path WARNS (G#302) and an untagged ref is counted only in the
           report's `untyped` bucket, never under a scope. A filed-* status with NO ref at all
           warns too. No warning ever names a scope to use -- `status` is one strongest outcome
           for the whole row and is not a verified statement about any single ref.
           A bare ref stays legal and reads as 'untyped'; an unknown @suffix is rejected (exit 2).
  event    deterministic candidate-lifecycle write-path (post-filing efficacy, G#102), narrowed
           by spec 2.5 (2026-09-22 upgrade-loop redesign) to the two outcomes a later session
           sees, plus a correction:
             upgrade-ledger.py event --candidate <project>:<id> --owner <project>
                 --event confirmed|recurrence|retracted [--incident-date YYYY-MM-DD] ...
           'confirmed' (G#512) = the upgrade was seen CATCHING something; it REQUIRES
           --mechanism-key, --commit, --evidence-ref AND --note, and binds only to a deploy
           whose mechanism_key and commit it matches. 'recurrence' = the defect class CAME
           BACK (requires --evidence-ref or a substantive --note); after a deploy it marks
           the mechanism ineffective, which WINS over any benefit. 'retracted' corrects ONE
           misfiled row append-only (--supersedes <its field-1 stamp> --note <why>); the
           classifier then ignores that row. The legacy name 'observed' is READ as a recurrence
           but REFUSED as a write: the skill text once used it for a success, so it meant both.
           BUILT is never typed: filed/implemented/deployed/rolled-back/retired are refused,
           because a deploy is DERIVED from an `Upgrade: <sentence>` commit trailer in the
           repo where the change landed (see report). --candidate is ONE repo-qualified id;
           --owner is REQUIRED, resolved against --projects-parent (a directory name there,
           case-insensitive, or its absolute path) and must agree with the prefix. The row
           stores the owner's absolute path -- NEVER the cwd -- and the bare id, so a new
           confirmation joins a legacy row's lifecycle. --incident-date (G#704) orders the
           event by when the incident HAPPENED; the recording stamp stays in field 1, the
           incident rides in a 10th field, and a legacy 9-field row is unchanged.
  built    ONLY the built-upgrades section below (trailer scan + the events it binds to; no
           fire/response join, no receipts) -- under a second live, so a briefing or a wrap
           can print it every time. Exit 1 when the projects parent could not be read.
  --sync   merge-union this machine's live logs into the repo's per-machine
           snapshots at upgrade-loop/ledger/<HOST>-{fires,responses,events}.tsv
           (append-only union, sorted, never shrinks -- history-loss guard).
  report   (default) join fires<->responses across every machine snapshot plus this
           machine's live logs (exact-line dedup), and print the reconciliation:
           per-project no-response streaks, status distribution, filed-candidate
           table (docket-row-state = doc evidence; commits = git evidence),
           built upgrades (every `Upgrade:` commit trailer on HEAD of each repo under
           --projects-parent, sentence verbatim, one 'could not read' line per failure;
           each COUNTED trailer commit joins the lifecycle as a derived deploy keyed
           <repo>:<sha7>; a test-only commit -- every changed path a test file, the
           briefing's rule -- and a merge repeating a trailer a commit it brought in already
           carries are listed with the reason and named in the footer, never counted, never a
           deploy), candidate lifecycle (post-filing events), fire-signal
           distribution. A session may log several fires; each fire is paired with the
           next response of its session in time order.

Stdlib-only apart from its sibling git_child_env.py, ASCII source, fails loud on usage
errors (exit 2), empty inputs are empty sections (exit 0).
"""
import argparse
import datetime
import fnmatch
import os
import re
import socket
import subprocess
import sys
import tempfile
import types

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# git children that name a directory with `git -C` drop the repo-binding environment first
# (GIT_DIR, GIT_WORK_TREE, GIT_INDEX_FILE ... as a hook run from a linked worktree exports), or
# the inherited values overrule -C and every project answers for one repository (Codex
# 20261206-022122-6e40a3). ONE body, shared: git_child_env.py beside this file (bootstrap installs
# both flat in ~/.claude/), as sync-skills.py imports it; the one non-stdlib import here.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
from git_child_env import git_child_env  # noqa: E402

STATUSES = [
    # built/queued/reused/noted are the U2 outcomes (reflect-upgrades Step 6): the wrap BUILDS
    # one upgrade, queues bigger ones in the project's UPGRADE-QUEUE.md, adopts an existing tool
    # (rung 0), or records a user ruling as a memory note.
    "built", "queued", "reused", "noted",
    "filed-central", "filed-project", "filed-catalog",
    "strengthened-existing", "dedup-existing", "zero", "other",
]
LAYERS = ["nudge", "wrap", "manual"]
# Per-candidate SCOPE (G#296). `--status` is one STRONGEST outcome per reflection, so a
# reflection that filed BOTH central and project-locally recorded only `filed-central` and
# the project leg vanished -- measured live: a filed-central row reading "filed central G#25;
# ... filed on SHOPSITE #161" is TWO real filings under ONE status. Scope therefore rides on
# each REF, not on the row: `--candidate "G#25@central,SHOPSITE-161@project"`.
# Backward compatibility is deliberate and load-bearing: a BARE ref (every pre-2026-07-24 row)
# parses as scope `untyped` and is counted separately -- legacy rows are NOT rewritten and NOT
# inferred from prose, because synthesising structure out of free-text reasons is precisely the
# false-precision that invalidated the audit which found this bug. Segment at the epoch instead,
# the same way the fire-epoch boundary already works.
SCOPES = ["central", "project", "catalog"]
# The instant per-ref scope typing shipped (e835d0f). Compared as a PARSED, offset-aware datetime,
# never as a string prefix. Two earlier attempts got this wrong in opposite directions and both
# rendered false statements: a date-only "before/on-or-after" split called six refs written at
# 20:14/21:26/21:32 that same day LIVE GAPS when all six predate the 21:41:54 ship; a follow-up
# three-way day bucket then called a 23:59 ref "unknowable" (it is plainly after) while still
# marking a 2026-07-25T01:00+00:00 row (= 21:00 -0400, before the ship) a live gap. `now_iso()`
# writes fully offset-qualified instants, so an aware comparison is EXACT across hosts -- the
# date-prefix compare is the one that breaks on a differing offset, which is the reverse of what
# an earlier comment in this file claimed.
SCOPE_EPOCH_INSTANT = "2026-07-24T21:41:54-04:00"
SCOPE_EPOCH = SCOPE_EPOCH_INSTANT[:10]   # date form, for display only
# status -> the scope that status NAMES. Used for the write-path consistency warn (G#302) and for
# the report's side-by-side cross-reference (G#301). Deliberately NOT used to assign a scope to a
# ref: see the rejected-derivation note in build_report -- a row-level status cannot be safely
# attributed to an individual candidate even when the row names exactly one, so deriving from it
# manufactures a number rather than recovering one.
STATUS_SCOPE = {"filed-central": "central", "filed-project": "project", "filed-catalog": "catalog"}
UNTYPED = "untyped"
# Post-filing candidate lifecycle (G#102). Ordered filed -> ... -> retired, but any
# order is accepted (append-only sightings); the report DERIVES status from the set.
EVENTS = ["filed", "implemented", "deployed", "confirmed", "observed", "recurrence",
          "rolled-back", "retired", "retracted"]
# The subset `event` may WRITE (spec 2.5). EVENTS stays whole for READING legacy rows and for
# the lifecycle tie-break; a deploy is now DERIVED from an `Upgrade:` commit trailer, so a
# hand-typed built/deployed row -- G#-only, cwd-owned, never recorded from a project, measured
# as 136 deployed -> 1 confirmed -- is refused rather than kept as a second source of truth.
WRITE_EVENTS = ["confirmed", "recurrence", "retracted"]
# ONE NAME PER MEANING. The failure signal (the defect class came back) is written `recurrence`.
# Its legacy spelling `observed` is still READ as a recurrence -- what this code always meant --
# but is no longer WRITABLE: reflect-upgrades named its success stage *Observed* and told sessions
# `--event <confirmed|observed>`, so successes were recorded as `observed` and the report showed
# working upgrades as ineffective (measured 2026-10-08: G#849's row records device-sync WORKING
# and read RECURRENCE-AFTER-DEPLOY). History is not reinterpreted wholesale; a misfiled row is
# corrected one at a time with `retracted`.
RECURRENCE_EVENTS = ("observed", "recurrence")
RETIRED_WRITE_NAMES = ("observed",)
# `retracted` is an append-only correction: it names ONE earlier sighting (candidate + exact
# field-1 recording stamp) and the classifier then ignores that row. Only sightings retract --
# a deploy is derived from git, and a retraction is not itself retractable (re-record instead).
RETRACTABLE = ("confirmed", "observed", "recurrence")
# A retraction stores its target in the evidence_ref field as `supersedes=<event>@<stamp>`: the
# row it points at IS its evidence, and the prefix keeps the field self-describing for a reader
# of the raw tsv. An ISO stamp never contains '@'.
SUPERSEDES_PREFIX = "supersedes="
# The central tooling repo that holds the ledger snapshots (upgrade-loop/ledger/). Configure it
# with UPGRADE_LEDGER_REPO (an absolute path, e.g. C:\Projects\central-tooling or
# ~/projects/central-tooling); the neutral default is ~/projects/central-tooling. --repo overrides
# either per run.
REPO_DEFAULT = os.path.expanduser(os.environ.get("UPGRADE_LEDGER_REPO")
                                  or os.path.join("~", "projects", "central-tooling"))
# The directory whose child directories are the projects. Absolute on purpose: the script is
# installed FLAT at ~/.claude/upgrade-ledger.py, so it cannot be derived from __file__. Owners
# resolve to os.path.join(<this>, <name>), which is byte-identical to the legacy rows' cwd form
# (<projects-root>\<central repo dir>), so a new confirmation joins a legacy lifecycle.
# UPGRADE_LEDGER_PROJECTS_PARENT sets it; the default is the central repo's parent directory.
PROJECTS_PARENT_DEFAULT = os.path.expanduser(os.environ.get("UPGRADE_LEDGER_PROJECTS_PARENT")
                                             or os.path.dirname(REPO_DEFAULT))
LEDGER_SUBDIR = os.path.join("upgrade-loop", "ledger")
# A deploy derived from a commit trailer carries this mechanism key; a `confirmed` for a
# trailer-built upgrade names it (plus the commit) to bind.
TRAILER_MECHANISM = "upgrade-trailer"
# A trailer is a line that STARTS with `Upgrade:` -- the same anchor as the spec's
# `git log --grep '^Upgrade:'`. Not git's %(trailers): this estate's convention puts the
# line ABOVE a blank line and the Co-Authored-By trailer, i.e. outside the final paragraph
# git's trailer parser reads. Git's --grep is only a prefilter; the line is re-read here so
# prose that merely MENTIONS "Upgrade:" mid-line is never taken for a sentence.
UPGRADE_TRAILER = re.compile(r"^Upgrade:[ \t]*(\S[^\r\n]*?)[ \t]*$", re.M)
# git revert's own body line (also on a 'Reapply' revert-of-a-revert); the full sha only.
REVERT_LINE = re.compile(r"^This reverts commit ([0-9a-f]{40})\b", re.M)
# Which trailer commits count as BUILT. A commit whose changed paths are ALL test files is a test
# or review repair, not an upgrade anyone would notice; a merge whose trailer repeats a trailer
# that a commit it brought in already carries is the same upgrade counted twice. Both are NAMED in
# the report and never counted (see classify_trailers).
SCOPE_BUILT, SCOPE_TEST_ONLY, SCOPE_DUPLICATE = "built", "test-only", "duplicate-merge"
# ONE test-file rule, two languages: this is the briefing's awk `is_test`
# (claude-infra/skills/analyze-context/scripts/upgrade-status-line.sh) -- a directory component
# `tests` or `test`, or a basename test-* test_* *_test.* *.test.* *.spec.*. The ledger is
# installed flat (~/.claude/upgrade-ledger.py) and cannot source the skill's awk, so the rule is
# restated here and tests/test-upgrade-ledger-trailer-scope.py runs the briefing's REAL awk
# function and this one over one shared path table, failing on any disagreement (G#415). Change
# both or neither.
TEST_DIRS = ("tests", "test")
TEST_BASENAME = re.compile(r"^test[-_]|_test\.|\.(?:test|spec)\.")
GIT_TIMEOUT = 30
# Where the shared docket corpus helper lives, relative to a claude-infra/ root or to an
# installed ~/.claude/. The env override is exclusive (a test points it at a missing file to
# pin the root-only fallback); it is never merged with the defaults.
DOCKET_CORPUS_ENV = "UPGRADE_LEDGER_DOCKET_CORPUS"
DOCKET_CORPUS_REL = os.path.join("skills", "analyze-context", "scripts", "docket_corpus.py")

# Docket-row markers -> honest doc-state label. roadmap.md is the canonical docket
# since the 2026-07-10 T3 rotation (G#102); both cross glyphs map to closed/retired
# (U+274C is roadmap's "Retired unbuilt" marker; U+2716 is the legacy HANDOFF glyph).
DOCKET_MARKERS = [
    ("✅", "done"),          # white heavy check mark
    ("\U0001f7e2", "open"),      # green circle
    ("\U0001f7e1", "directed"),  # yellow circle
    ("\U0001f534", "high"),      # red circle -- high priority (still open)
    ("\U0001f7e0", "high"),      # orange circle -- high priority (still open); 216 central
                                 # rows led with it and read 'present-unmarked' before U2
    ("⏸", "deferred"),      # pause bars
    ("⛔", "dropped"),       # no-entry -- dropped
    ("\U0001f4c5", "scheduled"), # calendar -- scheduled
    ("❌", "retired"),       # cross mark (roadmap "Retired unbuilt")
    ("✖", "closed"),        # heavy multiplication x (legacy)
]
# The full status-marker set the update-context "Docket goal IDs" grammar documents (G#102
# review F5: cover the CONTRACT, not just the markers present in the current roadmap.md corpus).
# Scope: the central docket (roadmap.md/HANDOFF.md) is a bullet-list T3 docket, so a TABLE-format
# docket row (`| **G#7** | 🟢 |`) is intentionally out of scope -- this tool reads only that docket.
# A docket ROW leads with its bold id span then its status glyph: `- **G#7** 🟢 ...`.
# Capture the leading bold span (group 1) and the first glyph after it (group 2) so a
# ref mentioned in ANOTHER row's prose is never read as that ref's state, and an inline
# sub-marker in a row's prose never overrides the row's LEADING status token (G#84).
DOCKET_LEAD_ROW = re.compile(r"^[\s>*\-]*\*\*([^*]+)\*\*\s*(\S)")

# Fires before this date structurally CANNOT have a response row -- the record
# write-path itself shipped mid-day 2026-07-02 (ae58b6d, 15:53 -0400), so the day
# is mixed-capability, not cleanly either side. One undifferentiated response rate
# conflated "unanswerable" with "ignored": the 2026-07-05 G#22 decision found 122
# of 152 fires (80%) were pre-epoch, turning a ~23% real rate into a 5% headline.
RESPONSE_EPOCH = "2026-07-02"

FIRE_FIELDS = 4       # time  project(cwd)  signal  session
RESPONSE_FIELDS = 8   # time  host  cwd  session  layer  status  candidate  reason
EVENT_FIELDS = 9      # time  project  candidate  event  mechanism_key  evidence_ref  commit  success_signal  note
                      # project added (G#102 review F1): ids are per-project, so a global event log
                      # MUST namespace by project or one project's G#7 merges with central's G#7. Legacy
                      # rows hold the recording cwd; since spec 2.5 it is the resolved --owner path
                      # (same absolute form), never the cwd. An OPTIONAL 10th field is the incident
                      # time (G#704): it decides ORDER, and field 1 stays the recording stamp.
                      # A `retracted` row's evidence_ref is `supersedes=<event>@<stamp>`.


def run_dir():
    env = os.environ.get("UPGRADE_LEDGER_RUN_DIR")
    if env:
        return env
    return os.path.join(os.path.expanduser("~"), ".claude", "run", "upgrade-nudge")


def hostname():
    return socket.gethostname()


def now_iso():
    # Microsecond precision (G#102 review F4): lifecycle recurrence detection derives event
    # ORDER from the timestamp, and second-granularity let a same-second observed-before-deploy
    # sort after the deploy (lexical row order) and false-report RECURRENCE-AFTER-DEPLOY. Each
    # event is one process invocation, so distinct microseconds are guaranteed in practice.
    return datetime.datetime.now().astimezone().isoformat(timespec="microseconds")


def sanitize(text):
    """Free-text fields must not break TSV framing."""
    return re.sub(r"[\t\r\n]+", " ", str(text)).strip()


def read_rows(path):
    """Non-empty stripped lines of a TSV log; [] when the file is absent."""
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8", errors="replace") as fh:
        return [ln.rstrip("\n") for ln in fh if ln.strip()]


def norm_cwd(p):
    return str(p).replace("\\", "/").rstrip("/").lower()


# Explicit canonical mappings ONLY for historical external worktree folders that have been
# deleted from disk and do not sit inside a live repository's directory tree. Never strip
# `*-wt-*` or prefixes by string rule: unrelated repositories can share those shapes.
# Set UPGRADE_LEDGER_GONE_WORKTREES to a JSON file holding {"<gone worktree folder>": "<the repo
# folder it belonged to>"}, for example {"~/projects/myrepo-old-topic": "~/projects/myrepo"}.
# Unset means no mappings. A file that cannot be read is reported on stderr and ignored.
def _load_gone_worktrees():
    path = os.environ.get("UPGRADE_LEDGER_GONE_WORKTREES", "").strip()
    if not path:
        return {}
    import json
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        print("upgrade-ledger: UPGRADE_LEDGER_GONE_WORKTREES not read (%s); no mappings used" % e,
              file=sys.stderr)
        return {}
    if not isinstance(data, dict):
        print("upgrade-ledger: UPGRADE_LEDGER_GONE_WORKTREES is not a JSON object; no mappings used",
              file=sys.stderr)
        return {}
    return {norm_cwd(os.path.expanduser(k)): norm_cwd(os.path.expanduser(v)) for k, v in data.items()}


HISTORICAL_GONE_WORKTREES = _load_gone_worktrees()


def _find_git_marker_ancestor(dir_path):
    """Nearest ancestor directory (including `dir_path` when present) holding a `.git` dir or
    worktree `.git` file, stopping at the filesystem root (and never walking out of the OS temp
    root into an unrelated enclosing home directory)."""
    s = str(dir_path).strip()
    if not s or not os.path.isabs(s):
        return None
    cur = os.path.normpath(s)
    tmp_root = norm_cwd(tempfile.gettempdir())
    inside_tmp = norm_cwd(cur).startswith(tmp_root + "/")
    while True:
        if os.path.isdir(cur) and os.path.exists(os.path.join(cur, ".git")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        if inside_tmp and norm_cwd(parent) == tmp_root:
            return None
        cur = parent


def _resolve_git_common_root(dir_path, git_cache):
    """Canonical normalized repository root for `dir_path` via Git's `--git-common-dir`,
    memoized per `.git` marker directory so K fires across worktrees spawn O(unique repos) git
    calls."""
    marker_dir = _find_git_marker_ancestor(dir_path)
    if marker_dir is None:
        return None
    mk = norm_cwd(marker_dir)
    if mk in git_cache:
        return git_cache[mk]
    try:
        cp = subprocess.run(
            ["git", "-C", marker_dir, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=GIT_TIMEOUT, env=git_child_env())
        if cp.returncode != 0:
            cp = subprocess.run(
                ["git", "-C", marker_dir, "rev-parse", "--git-common-dir"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=GIT_TIMEOUT, env=git_child_env())
        if cp.returncode != 0:
            git_cache[mk] = None
            return None
        raw_cdir = cp.stdout.strip()
        if not raw_cdir:
            git_cache[mk] = None
            return None
        if not os.path.isabs(raw_cdir):
            raw_cdir = os.path.normpath(os.path.join(marker_dir, raw_cdir))
        cdir = raw_cdir.replace("\\", "/").rstrip("/")
        root = cdir[:-5] if cdir.lower().endswith("/.git") else cdir
        res = norm_cwd(root) if root else None
        git_cache[mk] = res
        return res
    except Exception:
        git_cache[mk] = None
        return None


def canonical_repo_key(p, cache=None):
    """Canonical project grouping key for a recorded `cwd`: resolves live repositories,
    subdirectories, and linked worktrees through Git's common directory, applies explicit
    mappings for known deleted external worktrees, and folds cross-machine deleted
    `<repo>/.claude/worktrees/<slug>` paths into `<repo>` without stripping `*-wt-*` names."""
    raw = norm_cwd(p)
    if not raw:
        return raw
    if cache is not None and raw in cache:
        return cache[raw]
    git_cache = cache.setdefault("_git", {}) if cache is not None else {}

    for gone_prefix, target in HISTORICAL_GONE_WORKTREES.items():
        if raw == gone_prefix or raw.startswith(gone_prefix + "/"):
            if cache is not None:
                cache[raw] = target
            return target

    got = _resolve_git_common_root(str(p), git_cache)
    if got:
        if cache is not None:
            cache[raw] = got
        return got

    if "/.claude/worktrees/" in raw:
        prefix_raw, wt_rest = raw.split("/.claude/worktrees/", 1)
        if prefix_raw and wt_rest.strip("/"):
            if cache is not None:
                cache[raw] = prefix_raw
            return prefix_raw

    if cache is not None:
        cache[raw] = raw
    return raw


# ----------------------------- record -----------------------------

def do_record(args, base_dir=None, out=print):
    if args.status not in STATUSES:
        out("ERROR: --status must be one of: " + "|".join(STATUSES))
        return 2
    if args.layer not in LAYERS:
        out("ERROR: --layer must be one of: " + "|".join(LAYERS))
        return 2
    if args.status in ("zero", "other") and not (args.reason or "").strip():
        out("ERROR: --reason is required for status '%s'" % args.status)
        return 2
    # Per-ref scope validation (G#296). A bare ref is legal (untyped, legacy-compatible); an
    # '@suffix' that is NOT a known scope is a TYPO and is rejected loudly rather than being
    # recorded as untyped -- silently downgrading a typo'd scope is how a scope column rots.
    for tok in (args.candidate or "").split(","):
        tok = tok.strip()
        if not tok or tok == "-" or "@" not in tok:
            continue
        ref, _, scope = tok.rpartition("@")
        if not ref or scope not in SCOPES:
            out("ERROR: candidate '%s' has an unknown scope suffix; use <ref>@{%s} or a bare ref"
                % (tok, "|".join(SCOPES)))
            return 2
    # G#302: reconcile the two encodings of scope. NON-BLOCKING -- the row is still written and
    # the exit code is unchanged, because a rejected record is indistinguishable from a
    # reflection that never happened and would corrupt the very metric this tool measures.
    for w in scope_status_conflicts(args.status, args.candidate or ""):
        out("WARNING (G#302): " + w)
    base = base_dir or run_dir()
    row = "\t".join([
        now_iso(), sanitize(hostname()), sanitize(os.getcwd()),
        sanitize(args.session) or "-",
        args.layer, args.status,
        sanitize(args.candidate) or "-",
        sanitize(args.reason) or "-",
    ])
    try:
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, "responses.log"), "a", encoding="utf-8", newline="") as fh:
            fh.write(row + "\n")
    except OSError as e:
        out("ERROR: could not append response row: %s" % e)
        return 2
    out("recorded: " + row)
    return 0


# ----------------------------- event -----------------------------

CANDIDATE_ID = re.compile(r"^G#[1-9][0-9]*$")  # a G#-style id: exactly one, never G#0
# `<project>:<id>`, split on the FIRST ':' (a Windows directory name cannot contain one).
QUALIFIED_ID = re.compile(r"^([^:]*):(.*)$")
# One id token: no spaces, no commas. Covers G#N, #N, N, SHOPSITE-161, docket-48, a sha.
LOCAL_ID = re.compile(r"^[A-Za-z0-9#][A-Za-z0-9#._/-]*$")
RANGE_ID = re.compile(r"#\d+\s*-\s*(?:G#|#)?\d+")      # G#60-G#66: one kernel per id
SHA_ID = re.compile(r"^[0-9a-f]{7,40}$")               # a trailer-built id: normalised to 7


def resolve_owner(owner, parent):
    """The project that OWNS an event, as (absolute path, None) or (None, error).

    Resolved ONLY against the projects parent: a directory name directly under it (case-
    insensitive; the on-disk spelling is returned) or that directory's absolute path. Never
    the cwd -- a session inside project A recording an outcome for project B was stamped A
    (spec 2.5), and a missing owner or `.` must fail loudly rather than fall back to it.
    The path is os.path.join(parent, name), the same form the legacy rows' cwd field holds.
    """
    if owner is None or not str(owner).strip():
        return None, ("--owner is required: the project that owns the id, as a directory name "
                      "under %s. It is never taken from the cwd." % parent)
    parent = os.path.normpath(str(parent))
    if not os.path.isdir(parent):
        return None, "projects parent %s is not a directory (pass --projects-parent)" % parent
    owner = str(owner).strip()
    names = sorted((n for n in os.listdir(parent) if os.path.isdir(os.path.join(parent, n))),
                   key=str.casefold)
    want = owner
    if os.path.isabs(owner):
        cand_path = os.path.normpath(owner)
        if os.path.normcase(os.path.dirname(cand_path)) != os.path.normcase(parent):
            return None, "--owner %s is not a project directory directly under %s" % (owner, parent)
        want = os.path.basename(cand_path)
    hits = [n for n in names if n.casefold() == want.casefold()]
    if len(hits) != 1:
        return None, ("--owner %r names no single project under %s (known: %s)"
                      % (owner, parent, ", ".join(names) or "none"))
    return os.path.join(parent, hits[0]), None


def parse_qualified_id(text, owner_path):
    """`<project>:<id>` -> (bare id, None) or (None, error). The prefix must name the owner.

    The bare id is what the row stores (field 3), so the same id recorded before spec 2.5 --
    a bare G#N under the owner's path -- stays ONE lifecycle. A 7-40 char hex id is a trailer
    commit and is normalised to its 7-char form, the key the report derives for that commit.
    """
    m = QUALIFIED_ID.match(text or "")
    if not m:
        return None, ("--candidate must be <project>:<id>, e.g. 'ABC-Website:63' or "
                      "'central-tooling:G#90' -- got %r" % text)
    prefix, local = m.group(1).strip(), m.group(2).strip()
    if not prefix:
        return None, "--candidate %r has an empty project prefix" % text
    if prefix.casefold() != os.path.basename(owner_path).casefold():
        return None, ("--candidate prefix %r names a different project than --owner %r"
                      % (prefix, os.path.basename(owner_path)))
    if (not local or "," in local or RANGE_ID.search(local) or not LOCAL_ID.match(local)
            or (local.upper().startswith("G#") and not CANDIDATE_ID.match(local))):
        return None, ("--candidate id must be ONE id (a lifecycle event tracks one candidate: "
                      "no comma lists, no ranges, no spaces, G#N with N >= 1) -- got %r" % local)
    if SHA_ID.match(local.lower()):
        local = local.lower()[:7]
    return local, None


def parse_incident_date(text):
    """--incident-date (G#704) -> (normalised string or None, None) or (None, error).

    The date ORDERS the event: an incident that happened before a deploy is an early
    sighting, not a recurrence, however late it is typed in. A bare date is kept as a date
    (on a deploy's own day the report reads it ORDER-UNKNOWN); a date-time is stored in LOCAL
    time whatever offset it was typed with -- a 'Z'/UTC stamp copied from a CI log kept its
    offset and then compared as a string against local stamps, so a pre-deploy sighting read
    as a recurrence (review F3). A future incident is refused.
    """
    if text is None or not str(text).strip():
        return None, None
    t = str(text).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
            d = datetime.date.fromisoformat(t)
            if d > datetime.date.today():
                return None, "--incident-date %s is in the future" % t
            return d.isoformat(), None
        dt = datetime.datetime.fromisoformat(t)
    except ValueError:
        return None, "--incident-date must be YYYY-MM-DD or an ISO date-time -- got %r" % t
    dt = dt.astimezone()        # naive -> local offset; aware -> the same instant in local time
    if dt > datetime.datetime.now().astimezone():
        return None, "--incident-date %s is in the future" % t
    return dt.isoformat(timespec="seconds"), None


def do_event(args, base_dir=None, out=print):
    """Append one candidate-lifecycle row (G#102). Separate from `record` on purpose:
    a response row joins a reflection FIRE within a session; a lifecycle event spans
    sessions/machines/weeks (filed here, deployed next session, recurrence months later),
    so one row cannot carry both histories. Enforces its own contract (review F2): a
    single-id candidate, and evidence appropriate to the event.

    Spec 2.5: only confirmed/recurrence/retracted are writable (a deploy is derived from an
    `Upgrade:` trailer), the candidate is `<project>:<id>`, and the owner is an explicit --owner
    resolved against the projects parent -- never os.getcwd(). `observed` is a READ-only legacy
    name: it meant a recurrence here and a success in the skill text, so it is refused."""
    if args.event not in WRITE_EVENTS:
        if args.event in RETIRED_WRITE_NAMES:
            out("ERROR: '%s' is no longer writable -- it was recorded with two opposite meanings. "
                "Record `--event confirmed` when the upgrade CAUGHT, removed or prevented "
                "something (it requires --mechanism-key, --commit, --evidence-ref and --note), or "
                "`--event recurrence` when the defect CAME BACK after the upgrade shipped (it "
                "requires --evidence-ref or a substantive --note). Existing '%s' rows still read "
                "as recurrences; correct a misfiled one with `--event retracted --supersedes <its "
                "field-1 stamp> --note <why>`." % (args.event, args.event))
        elif args.event in EVENTS:
            out("ERROR: '%s' is not writable. BUILT is derived, never typed: commit the change "
                "with an `Upgrade: <one plain sentence>` trailer in the repo where it landed and "
                "the report lists it (spec 2.5). `event` records only: %s"
                % (args.event, "|".join(WRITE_EVENTS)))
        else:
            out("ERROR: --event must be one of: " + "|".join(WRITE_EVENTS))
        return 2
    parent = getattr(args, "projects_parent", None) or PROJECTS_PARENT_DEFAULT
    owner_path, err = resolve_owner(getattr(args, "owner", None), parent)
    if err:
        out("ERROR: " + err)
        return 2
    cand, err = parse_qualified_id(sanitize(args.candidate), owner_path)
    if err:
        out("ERROR: " + err)
        return 2
    incident, err = parse_incident_date(getattr(args, "incident_date", None))
    if err:
        out("ERROR: " + err)
        return 2
    mech = sanitize(args.mechanism_key) or "-"
    evref = sanitize(args.evidence_ref) or "-"
    commit = sanitize(args.commit) or "-"
    sig = sanitize(getattr(args, "success_signal", "-")) or "-"
    note = sanitize(args.note) or "-"
    base = base_dir or run_dir()
    if args.event == "retracted":
        evref, err = retraction_target(args, owner_path, cand, base, mech, evref, commit, sig,
                                       note, incident)
        if err:
            out("ERROR: " + err)
            return 2
    if args.event in ("recurrence", "rolled-back"):
        if evref == "-" and note == "-":
            out("ERROR: '%s' requires --evidence-ref or a substantive --note "
                "(a recurrence/rollback claim needs evidence)" % args.event)
            return 2
    if args.event == "confirmed":
        # G#512: the POSITIVE counterpart of 'recurrence'. It binds to one deploy, so it
        # carries that deploy's identity (--mechanism-key + --commit) plus evidence that
        # the named success signal actually fired. Deployment, a green suite, or "no
        # complaints" are NOT evidence of operational benefit -- the note must say what
        # ran and what it caught, which is why --note is required rather than optional.
        missing = [n for n, v in (("--mechanism-key", mech), ("--commit", commit),
                                   ("--evidence-ref", evref), ("--note", note)) if v == "-"]
        if missing:
            out("ERROR: 'confirmed' requires " + ", ".join(missing) +
                " -- a benefit claim names the deploy it binds to (mechanism-key + commit) "
                "AND what actually happened; deployment or a green suite is not evidence (G#512)")
            return 2
    fields = [now_iso(), sanitize(owner_path), cand, args.event, mech, evref, commit, sig, note]
    if incident:
        fields.append(incident)
    row = "\t".join(fields)
    try:
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, "events.log"), "a", encoding="utf-8", newline="") as fh:
            fh.write(row + "\n")
    except OSError as e:
        out("ERROR: could not append event row: %s" % e)
        return 2
    out("recorded event: " + row)
    return 0


def row_stamp(e):
    """An event row's field-1 RECORDING stamp -- the key a retraction names. A 10-field row's
    `time` is its incident (G#704), so its stamp is `recorded`; a 9-field row's is `time`."""
    return e.get("recorded") or e["time"]


def retraction_ref(e):
    """(event, stamp) a `retracted` row supersedes, or None (not a retraction / malformed ref)."""
    if e.get("event") != "retracted":
        return None
    ref = e.get("evidence_ref") or ""
    if not ref.startswith(SUPERSEDES_PREFIX):
        return None
    kind, _, stamp = ref[len(SUPERSEDES_PREFIX):].rpartition("@")
    return (kind, stamp) if kind in RETRACTABLE and stamp else None


def effective_events(evs):
    """`evs` minus every `retracted` row and every sighting one of them supersedes.

    The match is exact -- same project, candidate, event kind and field-1 stamp -- so a
    retraction hides the ONE row it names and never a different recurrence of the same
    candidate. Order is preserved. Every classifier and evidence line reads through this; the
    lifecycle trail alone prints the raw list (with the superseded rows marked) so a correction
    is never silent."""
    gone = set()
    for e in evs:
        r = retraction_ref(e)
        if r:
            gone.add((norm_cwd(e.get("project", "")), e.get("candidate"), r[0], r[1]))
    return [e for e in evs if e["event"] != "retracted" and not (
        e["event"] in RETRACTABLE and e.get("source") != "trailer"
        and (norm_cwd(e.get("project", "")), e.get("candidate"), e["event"], row_stamp(e)) in gone)]


def retraction_target(args, owner_path, cand, base, mech, evref, commit, sig, note, incident):
    """`retracted`: -> (the evidence_ref to store, None) or (None, error).

    The target is looked up in EVERY machine's `<repo>/upgrade-loop/ledger/*-events.tsv` plus
    this machine's live events.log (the same set the report reads), so a row recorded on the
    other machine can be corrected from this one -- by appending here, never by editing there.
    `--supersedes` is the target's exact field-1 stamp, or `<event>@<stamp>` when two sightings
    of the candidate share a stamp (a same-microsecond pair on Windows clock granularity)."""
    if note == "-":
        return None, ("'retracted' requires --note saying why the row was wrong (and what, if "
                      "anything, was recorded in its place)")
    extra = [n for n, v in (("--mechanism-key", mech), ("--evidence-ref", evref),
                            ("--commit", commit), ("--success-signal", sig)) if v != "-"]
    if incident:
        extra.append("--incident-date")
    if extra:
        return None, ("'retracted' takes only --supersedes and --note -- drop %s (the row it names "
                      "carries the evidence)" % ", ".join(extra))
    sup = sanitize(getattr(args, "supersedes", None) or "")
    if not sup:
        return None, ("'retracted' requires --supersedes <the exact field-1 stamp of the row it "
                      "corrects> (or <event>@<stamp>)")
    want_kind, _, want_stamp = sup.rpartition("@")
    repo = getattr(args, "repo", None) or REPO_DEFAULT
    events, _ = gather_events(repo, base, hostname())
    mine = [e for e in events if e.get("source") != "trailer" and e["candidate"] == cand
            and norm_cwd(e["project"]) == norm_cwd(owner_path)]
    hits = [e for e in mine if row_stamp(e) == want_stamp and (not want_kind or e["event"] == want_kind)]
    label = "%s:%s" % (os.path.basename(owner_path), cand)
    if not hits:
        rows = ["%s@%s" % (e["event"], row_stamp(e)) for e in mine if e["event"] in RETRACTABLE]
        return None, ("no row of %s has the stamp %r in %s or %s -- its retractable rows: %s"
                      % (label, sup, os.path.join(repo, LEDGER_SUBDIR, "*-events.tsv"),
                         os.path.join(base, "events.log"), ", ".join(rows) or "none"))
    sightings = [e for e in hits if e["event"] in RETRACTABLE]
    if not sightings:
        return None, ("the row of %s at %s is a %r -- only %s rows retract (a deploy is derived "
                      "from git; a retraction is not itself retracted)"
                      % (label, want_stamp, hits[0]["event"], "/".join(RETRACTABLE)))
    if len(sightings) > 1:
        kinds = sorted({e["event"] for e in sightings})
        if len(kinds) == 1:
            return None, ("%d %s rows of %s share the stamp %s and cannot be told apart by this "
                          "ledger's key -- record the correction in the handoff instead"
                          % (len(sightings), kinds[0], label, want_stamp))
        return None, ("%d rows of %s share the stamp %s (%s) -- pass --supersedes <event>@<stamp> "
                      "to name one" % (len(sightings), label, want_stamp, ", ".join(kinds)))
    key = (sightings[0]["event"], want_stamp)
    if any(retraction_ref(e) == key for e in mine):
        return None, "%s %s@%s is already retracted" % (label, key[0], key[1])
    return "%s%s@%s" % (SUPERSEDES_PREFIX, key[0], key[1]), None


# ----------------------------- sync -----------------------------

def merge_union(snapshot_rows, live_rows):
    """Append-only union, sorted by leading ISO timestamp. Union is a superset of
    the snapshot by construction; the caller still asserts never-shrinks."""
    # Full-line lexical sort: the ISO timestamp prefix dominates, and same-second
    # rows tie-break deterministically on content (set order is hash-randomized;
    # a timestamp-only key wrote non-deterministic bytes -> spurious git diffs).
    merged = sorted(set(snapshot_rows) | set(live_rows))
    return merged


def do_sync(repo, base_dir=None, out=print):
    base = base_dir or run_dir()
    ledger = os.path.join(repo, LEDGER_SUBDIR)
    if not os.path.isdir(repo):
        out("ERROR: repo not found: %s (pass --repo)" % repo)
        return 2
    os.makedirs(ledger, exist_ok=True)
    host = hostname()
    rc = 0
    for kind, live_name in (("fires", "fires.log"), ("responses", "responses.log"),
                            ("events", "events.log")):
        snap_path = os.path.join(ledger, "%s-%s.tsv" % (host, kind))
        snap = read_rows(snap_path)
        live = read_rows(os.path.join(base, live_name))
        merged = merge_union(snap, live)
        if len(merged) < len(set(snap)):  # structurally impossible; cheap invariant
            out("ERROR: merge would SHRINK %s (%d -> %d) -- refusing to write (history-loss guard)"
                % (snap_path, len(set(snap)), len(merged)))
            rc = 2
            continue
        with open(snap_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(merged) + ("\n" if merged else ""))
        out("synced %s: %d row(s) (%d new from live)"
            % (os.path.basename(snap_path), len(merged), len(merged) - len(set(snap))))
    return rc


# ----------------------------- report -----------------------------

def parse_fire(line, host):
    f = line.split("\t")
    if len(f) != FIRE_FIELDS:
        return None
    return {"time": f[0], "host": host, "cwd": f[1], "signal": f[2], "session": f[3]}


def parse_response(line):
    f = line.split("\t")
    if len(f) != RESPONSE_FIELDS:
        return None
    return {"time": f[0], "host": f[1], "cwd": f[2], "session": f[3],
            "layer": f[4], "status": f[5], "candidate": f[6], "reason": f[7]}


def parse_event(line):
    f = line.split("\t")
    if len(f) not in (EVENT_FIELDS, EVENT_FIELDS + 1):
        return None
    e = {"time": f[0], "project": f[1], "candidate": f[2], "event": f[3], "mechanism_key": f[4],
         "evidence_ref": f[5], "commit": f[6], "success_signal": f[7], "note": f[8]}
    if len(f) == EVENT_FIELDS + 1:
        # G#704: the 10th field is WHEN THE INCIDENT HAPPENED, and lifecycle order derives from
        # `time` -- so the incident becomes `time` and the recording stamp is kept beside it.
        if not f[9].strip():
            return None
        e["recorded"], e["time"] = f[0], f[9]
    if e["event"] == "retracted" and (len(f) != EVENT_FIELDS or retraction_ref(e) is None):
        # A retraction that names no well-formed target would silently do nothing: count it
        # malformed (loud) rather than parse it into a row that hides nothing.
        return None
    return e


def gather(repo, base_dir, host):
    """Per-host exact-line-deduped fires + responses (repo snapshots + this host's
    live logs). Returns (fires, responses, malformed_count)."""
    ledger = os.path.join(repo, LEDGER_SUBDIR)
    per_host_lines = {"fires": {}, "responses": {}}
    if os.path.isdir(ledger):
        for name in sorted(os.listdir(ledger)):
            m = re.match(r"^(.+)-(fires|responses)\.tsv$", name)
            if not m:
                continue
            h, kind = m.group(1), m.group(2)
            per_host_lines[kind].setdefault(h, set()).update(read_rows(os.path.join(ledger, name)))
    # live logs for the current host (union kills the post-sync double count)
    per_host_lines["fires"].setdefault(host, set()).update(read_rows(os.path.join(base_dir, "fires.log")))
    per_host_lines["responses"].setdefault(host, set()).update(read_rows(os.path.join(base_dir, "responses.log")))

    fires, responses, malformed = [], [], 0
    for h, lines in per_host_lines["fires"].items():
        for ln in sorted(lines):
            p = parse_fire(ln, h)
            if p:
                fires.append(p)
            else:
                malformed += 1
    for h, lines in per_host_lines["responses"].items():
        for ln in sorted(lines):
            p = parse_response(ln)
            if p:
                responses.append(p)
            else:
                malformed += 1
    fires.sort(key=lambda r: r["time"])
    responses.sort(key=lambda r: r["time"])
    return fires, responses, malformed


def join(fires, responses):
    """Attach each fire to a response, TWO passes (a fallback must never steal a
    response that an exact session-id match owns -- live-smoke bug, 2026-07-02):
      pass 1: exact (host, session) matches for ALL fires;
      pass 2: fallback by (host, norm_cwd(cwd), date) group -- matched ONLY when
              the group holds exactly one unmatched fire and one unmatched response
              at-or-after it; any competition (either direction) = ambiguous,
              never force-matched. The key is the fire's OWN directory, never
              canonical_repo_key: worktrees of one repository are separate sessions,
              so a response recorded in one must not answer a fire in another (Codex
              20261206-022122-6e40a3). The canonical key groups only the per-project
              totals (per_project_table, first_response_epochs).
    Returns (annotated fires, matched_response_ids, ambiguous_response_ids).

    SEVERAL FIRES PER SESSION (the nudge logs a fire per NEW trouble key and one per piece of
    work): pass 1
    walks fires in time order and gives each the EARLIEST unmatched response of its session
    written at or after it, so 2 fires + 1 record leave exactly one unanswered, and a record
    written before a fire never answers it (measured 2026-09-23: 0 of 420 legacy exact matches
    had the response before the fire, so legacy numbers do not move). A fire whose session
    DOES record session ids never enters the cwd+date fallback: its session demonstrably
    answers by id, so a missing answer is a real no-response, not a license to borrow another
    session's row."""
    matched = set()
    ambiguous_resp = set()
    by_session = {}
    for i, r in enumerate(responses):
        if r["session"] != "-":
            by_session.setdefault((r["host"], r["session"]), []).append(i)
    # pass 1 -- exact, in time order, never before the fire
    for f in fires:
        f["match"] = "no-response"
    for f in sorted(fires, key=lambda x: x["time"]):
        key = (f["host"], f["session"])
        if f["session"] and f["session"] != "-" and key in by_session:
            idx = [i for i in by_session[key]
                   if i not in matched and responses[i]["time"] >= f["time"]]
            if idx:
                f["match"] = "exact"
                f["response"] = responses[idx[0]]
                matched.add(idx[0])
    # pass 2 -- fallback groups over the leftovers whose session never answers by id
    groups = {}
    for f in fires:
        if f["match"] == "no-response" and (f["host"], f["session"]) not in by_session:
            groups.setdefault((f["host"], norm_cwd(f["cwd"]), f["time"][:10]), []).append(f)
    for gkey, gfires in groups.items():
        host, cwd, date = gkey
        cands = [i for i, r in enumerate(responses)
                 if i not in matched and r["host"] == host
                 and norm_cwd(r["cwd"]) == cwd and r["time"][:10] == date]
        # A response that carries a session id belongs to that session, and no fire in this group
        # is from it (its fires answer by id in pass 1). So when every fire here carries its own id,
        # only an id-less response may stand in: one session's wrap never answers another's fire
        # (Codex review 20261215-015407-247de5: a Dec 14 fire in one project was counted as answered by
        # another session's wrap). A group with an id-less fire keeps the old matching.
        if all(f["session"] and f["session"] != "-" for f in gfires):
            cands = [i for i in cands if responses[i]["session"] == "-"]
        if not cands:
            continue  # whole group stays no-response
        eligible = [f for f in gfires if any(responses[i]["time"] >= f["time"] for i in cands)]
        if len(eligible) == 1 and len(cands) == 1:
            eligible[0]["match"] = "fallback"
            eligible[0]["response"] = responses[cands[0]]
            matched.add(cands[0])
        else:
            for f in eligible:
                f["match"] = "ambiguous"
            ambiguous_resp.update(cands)
    return fires, matched, ambiguous_resp


def _time_key(t):
    """An event time as a sortable INSTANT: (0, aware UTC datetime), or (1, raw text) when it
    cannot be parsed (after every parseable time, never compared with one). A naive time --
    including a date-only incident, which is local midnight -- is read as local time.

    Lifecycle order used to be the lexical order of the time STRINGS, which is chronological
    only while every stamp carries the same offset: '2026-09-20T17:30:00+00:00' (13:30 local)
    sorted AFTER a 14:00 -04:00 deploy and a pre-deploy sighting read as a recurrence (review
    F3). DST, a second host's offset, or any hand-typed stamp breaks the same assumption."""
    try:
        dt = datetime.datetime.fromisoformat(str(t))
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return (0, dt.astimezone(datetime.timezone.utc))
    except (ValueError, TypeError, OverflowError, OSError):
        return (1, str(t))


def gather_events(repo, base_dir, host):
    """Exact-line-deduped candidate lifecycle events (every machine's *-events.tsv
    snapshot plus this host's live events.log). Events are candidate-scoped, not
    host-scoped, so a single deduped set is joined by candidate. Returns (events,
    malformed_count)."""
    ledger = os.path.join(repo, LEDGER_SUBDIR)
    lines = set()
    if os.path.isdir(ledger):
        for name in sorted(os.listdir(ledger)):
            if re.match(r"^(.+)-events\.tsv$", name):
                lines.update(read_rows(os.path.join(ledger, name)))
    lines.update(read_rows(os.path.join(base_dir, "events.log")))
    events, malformed = [], 0
    for ln in sorted(lines):
        p = parse_event(ln)
        if p:
            events.append(p)
        else:
            malformed += 1
    # Tie-break by LIFECYCLE order, never by the alphabet. Windows clock granularity puts
    # two back-to-back do_event calls in the SAME microsecond, and the pre-G#512 code then
    # fell through to `sorted(lines)`'s lexical order on the whole row -- which happens to
    # put "deployed" before "observed" (correct by luck) but "confirmed" BEFORE "deployed"
    # (wrong: the benefit then sits before its deploy, `after` is empty, and a bound
    # confirmation reads deployed-awaiting-evidence). Measured as a FLAKY suite the moment
    # `confirmed` was added -- the first event name that sorts below "deployed". An unknown
    # event kind (a newer writer) sorts last rather than raising.
    events.sort(key=lambda e: (_time_key(e["time"]),
                               EVENTS.index(e["event"]) if e["event"] in EVENTS else len(EVENTS)))
    return events, malformed


def commits_match(a, b):
    """True when two commit refs plausibly name the same commit.

    Prefix-tolerant in BOTH directions: every `deployed` row in the corpus carries a
    SHORT sha (7-10 chars) while a later confirmation may quote a full 40-char one.
    A "-" never matches and neither does a stub shorter than 7 chars -- an absent or
    unusably short commit is not evidence, and treating "-" == "-" as a match would let
    the placeholder rows satisfy a benefit claim by accident (G#512).
    """
    if a == "-" or b == "-" or len(a) < 7 or len(b) < 7:
        return False
    return a == b or a.startswith(b) or b.startswith(a)


def deploy_matches(deploy, ev):
    """True when `ev` names the SAME mechanism and commit as `deploy`.

    Both sides must carry real values: a "-" mechanism_key never matches, so a benefit
    claim cannot bind to a deploy that never named its mechanism.
    """
    if deploy["mechanism_key"] == "-" or ev["mechanism_key"] == "-":
        return False
    return (deploy["mechanism_key"] == ev["mechanism_key"]
            and commits_match(deploy["commit"], ev["commit"]))


ORDER_UNKNOWN_RECURRENCE = "ORDER-UNKNOWN (a same-day sighting may be a recurrence)"
ORDER_UNKNOWN_CONFIRMED = "ORDER-UNKNOWN (a same-day confirmation may predate the deploy)"
DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def local_day(t):
    """The local calendar day (YYYY-MM-DD) of an event time, or None when it cannot be parsed."""
    k = _time_key(t)
    return None if k[0] else k[1].astimezone().date().isoformat()


def same_day_unordered(evs, deploy):
    """Events other than `deploy` whose time is a bare DATE equal to the deploy's own local
    day: whether each happened before or after the deploy cannot be derived (review F2)."""
    day = local_day(deploy["time"])
    return [e for e in evs if e is not deploy and DATE_ONLY.match(str(e["time"]))
            and e["time"] == day]


def event_status(evs):
    """Derived lifecycle status from one candidate's time-sorted events -- the G#102
    efficacy contract, extended with the G#512 positive path.

    A deployed candidate with no LATER recurrence and no bound confirmation reads
    'deployed-awaiting-evidence' (a named success signal, not yet confirmed); a
    'recurrence' (or its legacy spelling 'observed') or a 'rolled-back' AFTER the deploy
    reopens it and marks the prior mechanism ineffective. A recurrence BEFORE a deploy is
    just an early sighting. A row a 'retracted' event supersedes is ignored, and so is the
    retraction itself (effective_events); a candidate with nothing left reads 'retracted'.

    G#512: a 'confirmed' AFTER the last deploy whose mechanism_key AND commit match that
    deploy reads 'confirmed (benefit observed)'. Ineffectiveness WINS over it -- a
    recurrence or rollback after the deploy stays ineffective even when a benefit was
    also recorded, because the mechanism demonstrably failed at least once. A confirmed
    naming a DIFFERENT mechanism or commit does not bind and leaves the row awaiting
    evidence (the renderer says so rather than swallowing it), and a confirmed with no
    preceding deploy at all reads 'UNBOUND-CONFIRMED'. Re-deploying after a failure
    starts a fresh window: an earlier benefit sits before the last deploy and so is not
    in the `after` slice, which is what makes "benefit does not carry forward" hold by
    construction rather than by a special case.

    Review F2: an event whose time is a bare DATE on the last deploy's own local day has
    no knowable order against it (a date sorts as that day's midnight, i.e. before the
    deploy, which silently turned a same-day recurrence into awaiting-evidence and kept a
    same-day benefit from binding). It is taken out of `after` and read ORDER-UNKNOWN: a
    possible recurrence ranks just below a proven one and ABOVE any benefit (never masked),
    a possible confirmation just below a proven one."""
    if not evs:
        return "-"
    evs = effective_events(evs)
    if not evs:
        return "retracted"
    names = [e["event"] for e in evs]
    if "retired" in names:
        return "retired"  # explicit terminal close wins, off the board
    deployed_at = None
    for i, e in enumerate(evs):
        if e["event"] == "deployed":
            deployed_at = i  # last deploy wins (re-deploy after a rollback)
    if deployed_at is not None:
        unordered = same_day_unordered(evs, evs[deployed_at])
        skip = {id(e) for e in unordered}
        after = [e for e in evs[deployed_at + 1:] if id(e) not in skip]
        if any(e["event"] == "rolled-back" for e in after):
            return "rolled-back (mechanism ineffective)"
        if any(e["event"] in RECURRENCE_EVENTS for e in after):
            return "RECURRENCE-AFTER-DEPLOY (mechanism ineffective)"
        if any(e["event"] in RECURRENCE_EVENTS + ("rolled-back",) for e in unordered):
            return ORDER_UNKNOWN_RECURRENCE
        if any(e["event"] == "confirmed" and deploy_matches(evs[deployed_at], e)
               for e in after):
            return "confirmed (benefit observed)"
        if any(e["event"] == "confirmed" and deploy_matches(evs[deployed_at], e)
               for e in unordered):
            return ORDER_UNKNOWN_CONFIRMED
        return "deployed-awaiting-evidence"
    if "rolled-back" in names:
        return "rolled-back"
    if "confirmed" in names:
        return "UNBOUND-CONFIRMED (no matching deploy)"
    return names[-1]


def split_ref(token):
    """'G#25@central' -> ('G#25', 'central'); 'G#25' -> ('G#25', 'untyped').

    rsplit on the LAST '@' so a ref that itself contains '@' keeps it. An unknown scope
    suffix is NOT silently swallowed -- the token is returned whole with scope 'untyped',
    so a typo reads as untyped (visible) rather than as a wrong-but-plausible scope.
    """
    tok = token.strip()
    if "@" in tok:
        ref, _, scope = tok.rpartition("@")
        if ref and scope in SCOPES:
            return ref, scope
    return tok, UNTYPED


def parse_candidate_field(field, row_cwd):
    """['G#25@central', 'SHOPSITE-161@project'] -> [{ref, scope, cwd}, ...].

    `cwd` is the ROW's cwd (G#295): every ref's receipt must resolve against the repo it was
    filed FROM, not against one report-wide repo. A '-' or empty field yields no refs.
    """
    out = []
    for tok in (field or "").split(","):
        tok = tok.strip()
        if not tok or tok == "-":
            continue
        ref, scope = split_ref(tok)
        if ref:
            out.append({"ref": ref, "scope": scope, "cwd": row_cwd})
    return out


def written_after_scope_epoch(row_time):
    """Was this row written AFTER per-ref scope typing shipped? Returns True / False / None.

    None means the timestamp could not be parsed -- reported separately and never silently folded
    into either side, because a lexical compare buckets garbage as "after" (a false live gap) and
    an empty string as "before" (a false clean bill).
    """
    try:
        return datetime.datetime.fromisoformat(row_time) > datetime.datetime.fromisoformat(
            SCOPE_EPOCH_INSTANT)
    except (ValueError, TypeError):
        return None


def scope_status_conflicts(status, candidate_field):
    """G#302: `--status` and the per-ref `@scope` tags are two independent encodings of the same
    fact, and nothing reconciled them in either direction -- all four contradictory combinations
    were accepted silently. Returns a list of human-readable warnings (possibly empty).

    NON-BLOCKING by contract: the caller must not change its exit code on these. A hard reject
    writes NOTHING, and for this instrument ABSENCE IS THE METRIC -- a rejected record is
    indistinguishable from a reflection that never happened, so a formatting slip would
    masquerade as a rubber-stamp dismissal. Warn, record, move on.
    """
    warns = []
    refs = [c for c in parse_candidate_field(candidate_field, None)]
    scopes = [c["scope"] for c in refs]
    if status == "zero":
        if refs:
            warns.append("status 'zero' records that nothing was filed, but %d candidate ref(s) "
                         "were supplied (%s)" % (len(refs), ", ".join(c["ref"] for c in refs)))
        return warns
    expected = STATUS_SCOPE.get(status)
    if not expected:
        return warns          # strengthened/dedup/other imply no scope -- nothing to reconcile
    tagged = [s for s in scopes if s != UNTYPED]
    if tagged and expected not in tagged:
        warns.append("status '%s' implies scope '%s', but no candidate ref carries it (tags present: %s)"
                     % (status, expected, ", ".join(sorted(set(tagged)))))
    if not refs:
        # A scope-naming status with NO candidate ref. The row still reaches the report's status
        # cross-reference line, but contributes nothing to the PER-REF scope distribution, and the
        # untagged branch below never fires because there is nothing to iterate -- so without this
        # arm such a row records silently (measured: a filed-central row whose 9 kernels went in as
        # a committed inbox file, candidate '-'). Not an error: some reflections legitimately name
        # no ref. Like every other arm, it must NOT prescribe a scope copied from `status`.
        warns.append("status '%s' names scope '%s' but no candidate ref was supplied, so nothing "
                     "appears in the per-ref scope distribution for this row -- pass --candidate "
                     "'<ref>@<scope it actually landed in>' (or record why there is no ref). Do "
                     "not copy the scope from the status." % (status, expected))
        return warns
    untagged = [c["ref"] for c in refs if c["scope"] == UNTYPED]
    if untagged:
        # NEVER name a scope here -- not even when the row has exactly one ref. Cardinality
        # identifies WHICH candidate the status is about; it does NOT establish that the status
        # correctly DESCRIBES that candidate's landing scope. Measured counterexample in this
        # corpus: a `filed-project` row whose single ref is `G#111` and whose own reason says the
        # kernel was "filed to central docket" -- prescribing '@project' there would persist a
        # wrong tag, and unlike a report-time label a STORED tag reaches resolve_ref_repo and
        # re-points that ref's receipt at the wrong repository.
        warns.append("status '%s' but %d ref(s) carry no @scope tag (%s) -- tag each with the scope"
                     " it ACTUALLY landed in (do not copy it from the status: '%s' is one strongest"
                     " outcome for the whole row and is not a verified statement about any single"
                     " ref); recorded as untyped"
                     % (status, len(untagged), ", ".join(untagged), status))
    return warns


def qualified_ref(ref):
    """'ABC-Website:#63' -> ('ABC-Website', '#63'), or None unless `ref` is a WELL-FORMED spec
    2.5 id: a non-empty prefix with no surrounding space and ONE id token after the colon.
    Prose that merely contains a colon ('receiving-code-review: valid-finding ...') is not one."""
    m = QUALIFIED_ID.match(ref or "")
    if not m:
        return None
    prefix, local = m.group(1), m.group(2)
    if not prefix or prefix != prefix.strip() or not LOCAL_ID.match(local):
        return None
    return prefix, local


def resolve_ref_repo(cand, report_repo, parent=None):
    """Which repo does this ref's receipt live in? Returns (repo_path, note).

    A repo-qualified ref (`<project>:<id>`, spec 2.5) names its repo explicitly, and that
    qualifier decides -- whatever cwd the row was filed from and whatever its scope says,
    except `catalog` (the catalog vault is not a project). It is resolved against `parent`
    (the projects parent; default the report repo's parent) the way `event --owner` is; a
    project not on this machine resolves to None with a note, never to the filing cwd's repo
    (review F6/F12: the cwd's repo gave a confident 'absent' about a ref that lives elsewhere).

    G#295, and the reason it is COUPLED to G#296's scope typing: the row's `cwd` is where the
    REFLECTION happened, not where the candidate LANDED. The dominant flow is a session inside a
    project filing a CENTRAL candidate -- cwd=<project>, ref lives in central -- so resolving by
    cwd alone would look up central ids in project repos and silently change every such receipt.
    Resolution therefore keys on SCOPE:
      project  -> the row's own cwd (this is the case the old central-only code got wrong)
      central  -> the central/report repo
      catalog  -> the catalog vault when resolvable, else the report repo (labelled)
      untyped  -> the report repo, i.e. the historical default, so legacy receipts are UNCHANGED;
                  the 'untyped' label is the honest signal that the resolution is an assumption.
    An unreachable repo (cross-machine ledger: the filing host's checkout may not exist here)
    resolves to None WITH a note, and the caller renders the receipt 'unknown' (G#295 d). It
    used to fall back to the report repo, which printed the CENTRAL repo's docket state and
    commit count for a ref that lives elsewhere -- a note beside a wrong answer does not make
    the answer right, and 'could not check' must never read as a verdict about the ref.
    """
    scope = cand.get("scope", UNTYPED)
    q = qualified_ref(cand.get("ref")) if scope != "catalog" else None
    if q:
        home, _ = resolve_owner(q[0], parent or os.path.dirname(os.path.normpath(report_repo)))
        if home:
            return home, ""
        return None, "  [no project named %r on this machine; state unknown]" % q[0]
    if scope == "project":
        home = cand.get("cwd")
        if home and os.path.isdir(home):
            return home, ""
        return None, "  [filing repo unavailable here; state unknown]"
    if scope == "catalog":
        cat = os.path.join(os.path.expanduser("~"), ".claude", "catalog")
        if os.path.isdir(cat):
            return cat, ""
        return None, "  [catalog unavailable here; state unknown]"
    return report_repo, ""


def lookup_id(ref, home):
    """The id to look up in `home` for a recorded ref. A repo-qualified `<project>:<id>` whose
    prefix names `home` is looked up by its bare id (spec 2.5 ids); anything else unchanged."""
    m = QUALIFIED_ID.match(ref or "")
    if m and home and m.group(1).strip().casefold() == os.path.basename(
            os.path.normpath(home)).casefold() and m.group(2).strip():
        return m.group(2).strip()
    return ref


def ref_pattern(ref):
    """Token-boundary match: G#2 must not hit G#21, G#1 must not hit G#17 (fleet block-finding)."""
    return re.compile(r"(?<![A-Za-z0-9#])" + re.escape(ref) + r"(?![0-9])")


# The shared corpus is TOLERANT by design: it strips a `WORD-` prefix and widens a bare N or #N
# to G#N ('SHOPSITE-161' -> #161 / G#161). These mirror its query grammar so the ledger can
# tell, before asking, whose number the corpus is about to look up.
CORPUS_WORD_ID = re.compile(r"^([A-Za-z][A-Za-z0-9_ .]*)-(?:G#|#)?\d+$", re.I)
LITERAL_G_ID = re.compile(r"^G#[1-9][0-9]*$", re.I)


def corpus_may_answer(cand, home, rid, parent):
    """May the shared docket corpus answer for `rid` in `home`? (G#295 identity; review F1.)

    Its tolerance is right only when the id is KNOWN to number a row of `home`:
      untyped -- home is the report repo by ASSUMPTION (the historical default), so the corpus
                 may widen only the FILE set, for an id spelled in that repo's own grammar (a
                 literal G#N). Any other form keeps the root lookup's answer: an untyped
                 'SHOPSITE-161' filed from SHOP, or another project's '63', must never read the state of
                 an unrelated central G#161 / G#63 row -- a confident verdict about the wrong
                 row, and one that points the quiet way (the item looks done).
      typed   -- home was declared, but the id's own WORD- prefix is its statement of which
                 docket it numbers: when that word names a DIFFERENT project under `parent`
                 than home, the corpus is not asked either.
    Refusing leaves the root lookup's answer, which is what the report printed before the
    corpus existed -- the conservative side, never a new verdict. An untyped ref that carries a
    `<project>:` qualifier is not an assumption (resolve_ref_repo homed it by that qualifier),
    so it is judged like a typed one.
    """
    if cand.get("scope", UNTYPED) == UNTYPED and not qualified_ref(cand.get("ref")):
        return bool(LITERAL_G_ID.match(rid or ""))
    m = CORPUS_WORD_ID.match(rid or "")
    if not m:
        return True
    word = m.group(1).strip().casefold()
    if os.path.basename(os.path.normpath(home)).casefold().startswith(word):
        return True
    try:
        names = [n for n in os.listdir(parent) if os.path.isdir(os.path.join(parent, n))]
    except (OSError, TypeError):
        return False            # cannot tell whose word it is: keep the root answer
    return not any(n.casefold().startswith(word) for n in names)


_CORPUS_CACHE = {}


def docket_corpus_candidates(report_repo=None):
    """Where the shared docket corpus helper may live, in order: the env override (exclusive),
    the report repo's committed copy, this script's own tree (repo layout claude-infra/scripts
    beside claude-infra/skills, or the flat install ~/.claude/<this> beside ~/.claude/skills),
    and the installed ~/.claude copy."""
    env = os.environ.get(DOCKET_CORPUS_ENV)
    if env:
        return [env]
    here = os.path.dirname(os.path.abspath(globals().get("__file__") or os.getcwd()))
    cands = []
    if report_repo:
        cands.append(os.path.join(report_repo, "claude-infra", DOCKET_CORPUS_REL))
    cands += [os.path.join(os.path.dirname(here), DOCKET_CORPUS_REL),
              os.path.join(here, DOCKET_CORPUS_REL),
              os.path.join(os.path.expanduser("~"), ".claude", DOCKET_CORPUS_REL)]
    return cands


def load_docket_corpus(report_repo=None):
    """(module, path) for the shared docket corpus helper, or (None, why). Loaded from SOURCE
    (compile + exec, no import machinery), so no __pycache__ is written beside the skill."""
    tried = []
    for p in docket_corpus_candidates(report_repo):
        p = os.path.normpath(p)
        if p in tried:
            continue
        tried.append(p)
        if not os.path.isfile(p):
            continue
        if p not in _CORPUS_CACHE:
            try:
                with open(p, encoding="utf-8") as fh:
                    src = fh.read()
                mod = types.ModuleType("docket_corpus_for_ledger")
                mod.__file__ = p
                exec(compile(src, p, "exec"), mod.__dict__)
            except Exception as e:  # a broken helper is reported, never a silent root-only run
                return None, "%s failed to load: %s" % (p, e)
            _CORPUS_CACHE[p] = mod
        return _CORPUS_CACHE[p], p
    return None, "NOT FOUND (tried %s)" % ", ".join(tried)


def docket_row_state(repo, ref, corpus=None, doc_cache=None):
    """Doc-state of a candidate ref in the project docket -- honestly labeled, NOT git
    evidence. First the fine-grained lookup over the root roadmap.md then HANDOFF.md (its
    labels -- done/retired/deferred/directed/high... -- are this report's vocabulary). A ref
    that lookup cannot find is then asked of the shared docket corpus (G#295 a): every docket
    path and grammar of the project (a nested continuation/memory/roadmap.md, a split-out
    candidates file, a table docket), answering open/closed/unknown/absent. `corpus`: None
    loads the helper, False disables it (the root-only answer), or a loaded module."""
    state = _root_docket_state(repo, ref, doc_cache=doc_cache)
    if state not in ("absent", "no-docket") or corpus is False:
        return state
    mod = corpus if corpus is not None else load_docket_corpus()[0]
    if mod is None:
        return state
    try:
        got = mod.state(repo, ref)
    except Exception:
        return "unknown"   # the fuller lookup failed: never report the partial one as a verdict
    return got if got in ("open", "closed", "unknown", "absent") else "unknown"


def _parsed_root_docket(repo):
    found_doc = False
    rows = []
    for docname in ("roadmap.md", "HANDOFF.md"):
        path = os.path.join(repo, docname)
        if not os.path.isfile(path):
            continue
        found_doc = True
        with open(path, encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                m = DOCKET_LEAD_ROW.match(ln)
                if m:
                    row_state = "present-unmarked"
                    for marker, state in DOCKET_MARKERS:
                        if m.group(2) == marker:   # the LEADING status glyph, not any in the line
                            row_state = state
                            break
                    rows.append((m.group(1), row_state))
    return found_doc, rows


def _root_docket_state(repo, ref, doc_cache=None):
    """roadmap.md is the canonical docket since the 2026-07-10 T3 rotation (G#102):
    resolved/retired/rotated rows live THERE, so reading only HANDOFF.md (which now carries
    just top-3 pointer rows) reported every rotated ref as 'absent'. Search roadmap.md
    first, HANDOFF.md as the fallback; the first doc mentioning the ref wins."""
    pat = ref_pattern(ref)
    if doc_cache is not None:
        ck = norm_cwd(repo)
        if ck not in doc_cache:
            doc_cache[ck] = _parsed_root_docket(repo)
        found_doc, rows = doc_cache[ck]
    else:
        found_doc, rows = _parsed_root_docket(repo)
    for lead_span, state in rows:
        if pat.search(lead_span):  # ref LEADS this row (its own docket row)
            return state
    return "absent" if found_doc else "no-docket"


def commit_count(repo, ref):
    """Git evidence: commits whose message mentions the ref. Boundary-checks the FULL message
    (subject AND body) -- the prior `--oneline` form emitted only the subject, so a ref that
    appeared only in a commit's BODY was matched by `git --grep` yet dropped by the boundary
    post-filter (false negative; G#102 review F6, live on G#103 under a `G#101/102/103` subject)."""
    try:
        # -z NUL-terminates each commit; %x1f (unit sep) splits hash from the raw body (%B).
        # G#332: `text=True` WITHOUT `encoding=` makes the PARENT decode the child with the
        # platform default -- cp1252 on Windows -- so one non-cp1252 byte in any matched commit
        # message kills the reader thread with UnicodeDecodeError and this evidence is lost.
        # Measured live 2026-08-04: byte 0x90 (a UTF-8 continuation byte from an emoji status
        # marker) raised inside subprocess's _readerthread during a wrap. This estate's commit
        # messages and docket rows carry emoji routinely, so the crash is the expected case,
        # not the exotic one. `errors="replace"` keeps a stray byte from ever being fatal.
        out = subprocess.run(
            ["git", "-C", repo, "log", "-z", "--fixed-strings", "--grep", ref, "--format=%H%x1f%B"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        if out.returncode != 0:
            return -1  # G#295 e: git ran and FAILED (not a repo, rc 128) -- could not check, not 0
        pat = ref_pattern(ref)  # git's substring grep over-matches (G#2 hits G#21); boundary-filter.
        n = 0
        for rec in out.stdout.split("\x00"):
            if not rec.strip():
                continue
            msg = rec.split("\x1f", 1)[1] if "\x1f" in rec else rec
            if pat.search(msg):
                n += 1
        return n
    except Exception:
        return -1  # git unavailable; -1 prints as '?'


def commit_counts_batch(repo, refs):
    """Batched git evidence for `refs` in `repo`: {ref: count_or_minus_1} using ONE `git log`
    subprocess per repository instead of O(len(refs)) subprocesses."""
    unique_refs = list(dict.fromkeys(refs))
    if not unique_refs:
        return {}
    try:
        out = subprocess.run(
            ["git", "-C", repo, "log", "-z", "--format=%H%x1f%B"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=GIT_TIMEOUT, env=git_child_env())
        if out.returncode != 0:
            return {r: -1 for r in unique_refs}
        bodies = []
        for rec in out.stdout.split("\x00"):
            if not rec.strip():
                continue
            bodies.append(rec.split("\x1f", 1)[1] if "\x1f" in rec else rec)
        counts = {}
        for ref in unique_refs:
            pat = ref_pattern(ref)
            n = 0
            for msg in bodies:
                if ref in msg and pat.search(msg):
                    n += 1
            counts[ref] = n
        return counts
    except Exception:
        return {r: -1 for r in unique_refs}


def project_repos(parent):
    """Every child directory of the projects parent, classified: (repos, skipped).

    repos   = [(name, path)] whose `.git` is a DIRECTORY -- one entry per history.
    skipped = [(name, why)]: a linked worktree (`.git` is a FILE) or a '*-wt-*' sibling
              checkout shares its main checkout's history and would list every trailer
              twice; a directory with no `.git` is not a repository. Each is NAMED in the
              report, never silently dropped. Sorted case-insensitively.
    """
    repos, skipped = [], []
    for name in sorted(os.listdir(parent), key=str.casefold):
        path = os.path.join(parent, name)
        if not os.path.isdir(path):
            continue
        gitp = os.path.join(path, ".git")
        if fnmatch.fnmatch(name.casefold(), "*-wt-*"):
            skipped.append((name, "sibling checkout (*-wt-*) of another repo"))
        elif os.path.isdir(gitp):
            repos.append((name, path))
        elif os.path.exists(gitp):
            skipped.append((name, "linked worktree (its history is its main checkout's)"))
        else:
            skipped.append((name, "not a git repository"))
    return repos, skipped


def upgrade_trailers(path):
    """Every `Upgrade:` trailer on HEAD of the repo at `path`: (items, None) or (None, why).

    items = [{sha, short, date, sentences[, reverted_by]}], newest first. `--git-dir` pins git
    to THIS repository: with `-C` an unreadable `.git` makes git walk UP and read an enclosing
    repo's history instead. Git's `--grep` is only a prefilter; each line is re-read with
    UPGRADE_TRAILER. A failed git is an error returned to the caller, never an empty list --
    an empty list means 'readable, and no trailer yet', which is a different fact.

    The same log also lists git's revert commits ('This reverts commit <full sha>.', review
    F5): a trailer commit reverted on HEAD is no longer built (the artifact is gone), so it
    carries reverted_by = {sha, short, date} of the revert that undid it. A revert counts only
    while it is itself in effect -- reverting the revert ('Reapply') puts the upgrade back.
    """
    try:
        r = subprocess.run(
            ["git", "--git-dir", os.path.join(path, ".git"), "log", "-z", "--grep=^Upgrade:",
             "--grep=^This reverts commit ", "--format=%H%x1f%cI%x1f%B"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        return None, "git could not run (%s)" % e
    if r.returncode != 0:
        why = [ln.strip() for ln in (r.stderr or "").splitlines() if ln.strip()]
        return None, (why[0] if why else "git log exited %d" % r.returncode)
    items, reverts_of, when = [], {}, {}
    for rec in r.stdout.split("\x00"):
        rec = rec.lstrip("\n")
        if not rec.strip():
            continue
        parts = rec.split("\x1f", 2)
        if len(parts) != 3:
            continue
        sha, date, body = parts
        sha = sha.strip()
        when[sha] = date.strip()
        for m in REVERT_LINE.finditer(body):
            reverts_of.setdefault(m.group(1), []).append(sha)      # newest revert first
        sentences = [m.group(1) for m in UPGRADE_TRAILER.finditer(body)]
        if sentences:
            items.append({"sha": sha, "short": sha[:7], "date": date.strip(),
                          "sentences": sentences})
    in_effect = {}

    def effective(s, depth=0):
        """A commit is in effect unless a revert that is itself in effect targets it."""
        if s not in in_effect:
            in_effect[s] = True        # provisional: git history is acyclic, never loop anyway
            in_effect[s] = depth > 64 or not any(effective(x, depth + 1)
                                                 for x in reverts_of.get(s, []))
        return in_effect[s]

    for it in items:
        undone = [x for x in reverts_of.get(it["sha"], []) if effective(x)]
        if undone:
            it["reverted_by"] = {"sha": undone[0], "short": undone[0][:7],
                                 "date": when.get(undone[0], "")}
    return items, None


def is_test_path(path):
    """True when a repo-relative, '/'-separated path is a test file -- the briefing's awk
    `is_test`, clause for clause (see TEST_DIRS). Only the components BEFORE the last are
    directories; the basename rules read the last component only. Case-sensitive."""
    parts = path.split("/")
    if any(p in TEST_DIRS for p in parts[:-1]):
        return True
    return TEST_BASENAME.search(parts[-1]) is not None


def _git_why(stderr, returncode):
    """git's first stderr line, or its exit status when it printed nothing."""
    why = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip()]
    return why[0] if why else "git exited %d" % returncode


def commit_shapes(git_dir, shas):
    """{full sha: (parents, changed paths)} for `shas`, or (None, why) when git could not say.

    Paths come from a log whose format prints NO message text (reading `git show --name-only`
    would read the message too, G#425), with --no-renames so a file moved INTO tests/ keeps the
    path it left. A merge lists no paths here; callers tell a merge by its parents. Bytes on the
    pipe both ways: the sha list goes in on stdin (an argv of every sha overflows Windows' command
    line on a long history), and nothing is newline-translated."""
    try:
        r = subprocess.run(
            ["git", "--git-dir", git_dir, "-c", "core.quotePath=false", "log", "--no-walk",
             "--stdin", "--no-renames", "--name-only", "--format=%x1e%H%x1f%P"],
            input=("\n".join(shas) + "\n").encode("ascii"), capture_output=True,
            timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        return None, "git could not run (%s)" % e
    if r.returncode != 0:
        return None, _git_why(r.stderr.decode("utf-8", "replace"), r.returncode)
    shapes = {}
    for rec in r.stdout.decode("utf-8", "replace").split("\x1e"):
        lines = rec.split("\n")
        head = lines[0].rstrip("\r")
        if "\x1f" not in head:
            continue
        sha, parents = head.split("\x1f", 1)
        paths = [ln.rstrip("\r") for ln in lines[1:] if ln.rstrip("\r")]
        shapes[sha.strip()] = (parents.split(), paths)
    return shapes, None


def brought_in(git_dir, first_parent, merge_sha):
    """The commits a merge brought in -- reachable from it, not from its first parent, the merge
    itself excluded -- as a set of full shas, or (None, why)."""
    try:
        r = subprocess.run(
            ["git", "--git-dir", git_dir, "rev-list", merge_sha, "--not", first_parent],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        return None, "git could not run (%s)" % e
    if r.returncode != 0:
        return None, _git_why(r.stderr, r.returncode)
    return {s for s in r.stdout.split() if s and s != merge_sha}, None


def classify_trailers(path, items):
    """Set each trailer item's `scope` (in place): SCOPE_BUILT, SCOPE_TEST_ONLY or
    SCOPE_DUPLICATE. Only SCOPE_BUILT is counted and becomes a deploy; the other two are NAMED.

    test-only  >= 1 changed path and EVERY path a test file (is_test_path). A merge, a commit
               with no paths, or one git gave no path list for is NOT test-only.
    duplicate  a MERGE that brought in (reachable from it, not from its first parent) at least
               one commit carrying a trailer that is NOT test-only -- the merge's trailer
               repeats an upgrade already accounted for there (counted, or listed as reverted
               when that commit was reverted on HEAD). A brought-in TEST-ONLY trailer does not
               count for this: that trailer is not counted, so the merge is the only carrier of
               the upgrade it delivers (measured: 6399231 brought in only the test-only
               31be981, and the literal any-trailer rule counted the rulings rebuild zero
               times). A merge whose brought-in commits carry no trailer, or only test-only
               ones, IS the delivering commit.

    Never a silent drop: when git cannot say (paths, parents, or a merge's brought-in set), the
    item stays SCOPE_BUILT and carries `unchecked` = the reason, which the report prints."""
    for it in items:
        it["scope"] = SCOPE_BUILT
    if not items:
        return items
    git_dir = os.path.join(path, ".git")
    shapes, why = commit_shapes(git_dir, [it["sha"] for it in items])
    if shapes is None:
        for it in items:
            it["unchecked"] = why
        return items
    by_sha = {it["sha"]: it for it in items}
    merges = []
    for it in items:
        shape = shapes.get(it["sha"])
        if shape is None:
            it["unchecked"] = "git listed no record for this commit"
            continue
        parents, paths = shape
        if len(parents) >= 2:
            merges.append((it, parents[0]))
        elif paths and all(is_test_path(p) for p in paths):
            it["scope"] = SCOPE_TEST_ONLY
    for it, first in merges:
        got, why = brought_in(git_dir, first, it["sha"])
        if got is None:
            it["unchecked"] = "the commits this merge brought in: %s" % why
            continue
        carriers = [by_sha[s] for s in sorted(got) if s in by_sha
                    and by_sha[s]["scope"] != SCOPE_TEST_ONLY]
        if carriers:
            it["scope"] = SCOPE_DUPLICATE
            it["duplicates"] = [c["short"] for c in carriers]
            theirs = {s for c in carriers for s in c["sentences"]}
            it["sentence_differs"] = not any(s in theirs for s in it["sentences"])
    return items


def scan_trailers(parent):
    """{parent, repos: [(name, path, items|None, error|None)], skipped} for the report. Each
    readable repo's items are classified (classify_trailers) before anyone reads them."""
    parent = os.path.normpath(str(parent))
    if not os.path.isdir(parent):
        return {"parent": parent, "repos": [], "skipped": [],
                "error": "projects parent %s is not a directory here" % parent}
    repos, skipped = project_repos(parent)
    rows = []
    for name, path in repos:
        items, err = upgrade_trailers(path)
        if items:
            classify_trailers(path, items)
        rows.append((name, path, items, err))
    return {"parent": parent, "repos": rows, "skipped": skipped, "error": None}


def trailer_deploy(path, item):
    """A trailer commit as a synthetic `deployed` event (never written to any log).

    Keyed (repo path, sha7) -- the same path form an --owner resolves to and the id a
    `<repo>:<sha>` candidate normalises to -- with the trailer mechanism and the full sha,
    so a later `confirmed` binds through the existing deploy_matches/commits_match."""
    t = item["date"]
    try:
        t = datetime.datetime.fromisoformat(t).astimezone().isoformat(timespec="seconds")
    except (ValueError, TypeError):
        pass
    return {"time": t, "project": path, "candidate": item["short"], "event": "deployed",
            "mechanism_key": TRAILER_MECHANISM, "evidence_ref": "-", "commit": item["sha"],
            "success_signal": " / ".join(item["sentences"]), "note": "-", "source": "trailer"}


def trailer_revert(path, item):
    """A revert of a trailer commit as a synthetic `rolled-back` event (review F5), dated at the
    revert commit and keyed like trailer_deploy. Derived from git, never written, so BUILT stays
    derived in both directions: rolled-back remains unwritable by hand."""
    rb = item["reverted_by"]
    t = rb["date"]
    try:
        t = datetime.datetime.fromisoformat(t).astimezone().isoformat(timespec="seconds")
    except (ValueError, TypeError):
        pass
    return {"time": t, "project": path, "candidate": item["short"], "event": "rolled-back",
            "mechanism_key": TRAILER_MECHANISM, "evidence_ref": "reverted by %s" % rb["short"],
            "commit": rb["sha"], "success_signal": "-", "note": "-", "source": "trailer"}


def _event_order(e):
    return (_time_key(e["time"]), EVENTS.index(e["event"]) if e["event"] in EVENTS else len(EVENTS))


def event_trail(evs):
    """'recurrence@2026-09-20 [incident; recorded 2026-09-23] -> deployed@...' for a list of
    events. The RAW list, so a correction stays visible: a superseded row is marked
    '[retracted]' and the retraction prints as its own step."""
    live = {id(e) for e in effective_events(evs)}
    return " -> ".join(
        "%s@%s%s%s" % (e["event"], e["time"][:10],
                       " [incident; recorded %s]" % e["recorded"][:10] if e.get("recorded") else "",
                       "" if id(e) in live or e["event"] == "retracted" else " [retracted]")
        for e in evs)


def order_unknown_lines(evs):
    """One detail line per event whose order against the last deploy is unknown (review F2)."""
    evs = effective_events(evs)
    deploys = [e for e in evs if e["event"] == "deployed"]
    if not deploys:
        return []
    dep = deploys[-1]
    return ["      order unknown: %s@%s carries only a date, the deploy's own day (deploy %s);"
            " pass --incident-date with a time when an incident falls on a deploy's day"
            % (e["event"], e["time"], dep["time"][:16]) for e in same_day_unordered(evs, dep)]


def project_labels(keys):
    """Display labels for normalized-cwd keys: basename, disambiguated with the
    parent segment when two distinct roots share a basename (fleet finding --
    merging them corrupted the per-project streak)."""
    base = {}
    for k in keys:
        base.setdefault(k.rsplit("/", 1)[-1], []).append(k)
    labels = {}
    for b, ks in base.items():
        for k in ks:
            labels[k] = b if len(ks) == 1 else "/".join(k.rsplit("/", 2)[-2:])
    return labels


def first_response_epochs(responses, repo_cache=None):
    """Earliest recorded response per (host, normalized project) -- that pair's own
    instrumentation boundary (G#112).

    The global RESPONSE_EPOCH (the write-path ship date) is necessary but NOT sufficient.
    A project can be wired later than the write-path itself, and a no-response streak that
    begins before that pair's first-ever recorded response is an artifact by construction:
    those fires could not have been answered on that host, for that project. Measured on
    one project -- a reported "10-fire no-response streak" was ~31 pre-instrumentation fires
    (2026-06-14 -> 07-05); in the true capable window since 07-05 the project recorded 8/9,
    so propagation was not broken at all and the streak was a windowing artifact.

    Keyed on host AND project because propagation is per-machine: one host wired and one
    not would otherwise contaminate the same project's sequence.

    DATE granularity, deliberately, and the instant form is WRONG here: a response is
    written AFTER the fire it answers, so windowing at the exact first-response instant
    excludes that very fire -- a 09:00 fire answered at 09:30 would be dropped as
    "pre-instrumentation" when it is the first PROOF of instrumentation. Caught by the
    guard below (the wired project read 2 fires where 3 were answerable). Date granularity
    also errs toward INCLUDING a borderline fire, which is the safe direction: over-
    inclusion overstates a streak (a visible false alarm), while over-exclusion hides a
    real rubber-stamper (silent) -- and hiding is the failure this windowing must not
    introduce while removing the artifact.
    """
    ep = {}
    for r in responses:
        k = (r["host"], canonical_repo_key(r["cwd"], repo_cache))
        d = r["time"][:10]
        if k not in ep or d < ep[k]:
            ep[k] = d
    return ep


def per_project_table(fires, header, out, epochs=None, repo_cache=None):
    """Per-project rubber-stamp counts + trailing no-response streak over the given
    fire subset. Called twice: once over ALL fires (context), once over only the
    response-capable window (the honest judge-HERE view) -- same epoch discipline the
    global summary line already applies, extended to the per-project rows.

    When `epochs` is supplied (G#112), each fire is additionally windowed at its own
    (host, project) first-response boundary and the boundary is printed beside the streak,
    so a streak is never quoted without the window it was computed over.
    """
    projects = {}
    fellback = {}    # project -> a contributing (host, project) pair has NEVER responded
    bound = {}       # project -> earliest effective window start actually applied
    for f in fires:
        proj = canonical_repo_key(f["cwd"], repo_cache)
        if epochs is not None:
            e = epochs.get((f["host"], proj))
            if e is None:
                # A pair that has NEVER responded has no boundary to window at. Falling back
                # to the global epoch is the whole design here: windowing at a nonexistent
                # first response would empty that project's window and render the WORST
                # rubber-stamper as clean -- the exact inversion this metric exists to catch.
                # So fall back, keep every fire, and MARK the row; never hide it.
                e = RESPONSE_EPOCH
                fellback[proj] = True
            # A bare-date epoch compares against the date prefix; a full instant compares whole.
            if (f["time"][:10] < e) if len(e) == 10 else (f["time"] < e):
                continue
            if proj not in bound or e < bound[proj]:
                bound[proj] = e
        p = projects.setdefault(proj, {
            "fires": 0, "exact": 0, "fallback": 0, "ambiguous": 0, "no-response": 0, "seq": []})
        p["fires"] += 1
        p[f["match"] if f["match"] in ("exact", "fallback", "ambiguous") else "no-response"] += 1
        p["seq"].append(f["match"])
    labels = project_labels(projects.keys())
    out(header)
    out("  project                        fires exact fb  ambig none  streak%s"
        % ("  since (window)" if epochs is not None else ""))
    for key in sorted(projects, key=lambda k: labels[k]):
        p = projects[key]
        streak = 0
        for m in reversed(p["seq"]):
            if m == "no-response":
                streak += 1
            else:
                break
        since = ""
        if epochs is not None:
            since = "  %s%s" % (bound.get(key, RESPONSE_EPOCH)[:10],
                                "*" if fellback.get(key) else "")
        out("  %-30s %5d %5d %3d %5d %4d  %6d%s" % (
            labels[key][:30], p["fires"], p["exact"], p["fallback"], p["ambiguous"],
            p["no-response"], streak, since))
    if not projects:
        out("  (none)")
    if epochs is not None and any(fellback.values()):
        out("  * NO response has EVER been recorded for this project on some contributing host --"
            " window falls back to the global epoch %s. The streak is NOT suppressed and NOT"
            " narrowed: a never-answered project is the worst case, not a clean one." % RESPONSE_EPOCH)


def lifecycle(repo, base, host, projects_parent):
    """(built scan or None, events grouped by (project, candidate), malformed event count).

    Shared by the full report and `built`, so the two can never disagree about a status."""
    events, ev_malformed = gather_events(repo, base, host)
    built = scan_trailers(projects_parent) if projects_parent is not None else None
    if built:
        # Each COUNTED trailer commit joins the lifecycle as a DERIVED deploy (never written to a
        # log, so --sync can never persist one), then the whole list is re-sorted into lifecycle
        # order. A test-only commit or a duplicate merge is not a build, so it is never a deploy:
        # an event recorded against one stays a hand event -- report_built prints it beside the
        # excluded line and candidate lifecycle reads it UNBOUND, so it is never orphaned silently.
        for name, path, items, err in built["repos"]:
            for it in items or []:
                if it.get("scope", SCOPE_BUILT) != SCOPE_BUILT:
                    continue
                events.append(trailer_deploy(path, it))
                if it.get("reverted_by"):
                    events.append(trailer_revert(path, it))
        events.sort(key=_event_order)
    by_key = {}
    for e in events:
        by_key.setdefault((norm_cwd(e["project"]), e["candidate"]), []).append(e)
    return built, by_key, ev_malformed


def do_built(repo, base_dir=None, host=None, out=print, projects_parent=None):
    """`built`: ONLY the built-upgrades section -- the trailer scan plus the event logs it binds
    to; no fire/response join and no receipts (under a second live, where the full report takes
    ~50 s), so a briefing or a wrap can print it every time (review F7). Exit 0 when it read a
    result, 1 when it could not (a missing parent, or no repository under it -- the same
    'could not read' / INVALID lines the full report prints)."""
    base = base_dir or run_dir()
    host = host or hostname()
    built, by_key, _ = lifecycle(repo, base, host,
                                 projects_parent if projects_parent is not None
                                 else PROJECTS_PARENT_DEFAULT)
    return 0 if report_built(built, by_key, out) else 1


def build_report(repo, base_dir=None, host=None, out=print, projects_parent=None, legacy=False):
    """The reconciliation report. `projects_parent` switches on the built-upgrades scan; it
    is None by default so a library caller (every test passes a throwaway repo) never walks
    a directory it did not name -- only the CLI passes the real projects parent. `legacy`
    includes per-receipt filed-candidate docket and git detail (omitted by default)."""
    base = base_dir or run_dir()
    host = host or hostname()
    repo_cache = {}
    fires, responses, malformed = gather(repo, base, host)
    fires, matched, ambiguous_resp = join(fires, responses)

    out("upgrade-ledger report -- %d fire(s), %d response(s), %d machine(s)%s" % (
        len(fires), len(responses),
        len(set([f["host"] for f in fires] + [r["host"] for r in responses])) or 1,
        ("  [%d malformed line(s) SKIPPED -- counted, never silent]" % malformed) if malformed else ""))
    pre = sum(1 for f in fires if f["time"][:10] < RESPONSE_EPOCH)
    trans = sum(1 for f in fires if f["time"][:10] == RESPONSE_EPOCH)
    out("fire epochs (record write-path shipped %s, ae58b6d): pre=%d (unanswerable -- no write-path existed) "
        "transition-day=%d (mixed) response-capable=%d <- judge response rates HERE"
        % (RESPONSE_EPOCH, pre, trans, len(fires) - pre - trans))

    # --- per-project tables: ALL fires (context) + response-capable (judge HERE) ---
    # The global epoch line already says "judge response rates HERE" (response-capable
    # only); the per-project rows must obey the same rule or a project's pre-epoch
    # unanswerable fires inflate its no-response streak (ref: measurement-epoch-boundary).
    per_project_table(
        fires,
        "\nper-project ALL fires (includes pre-epoch unanswerable fires -- CONTEXT only, not the metric):",
        out, repo_cache=repo_cache)
    rc_fires = [f for f in fires if f["time"][:10] > RESPONSE_EPOCH]
    # G#112: the global epoch is the floor, not the boundary. Each (host, project) pair is
    # additionally windowed at its OWN first recorded response, and that boundary is printed
    # beside the streak -- a streak quoted without its window is the artifact this prevents.
    per_project_table(
        rc_fires,
        "\nper-project RESPONSE-CAPABLE only (fires after %s, then windowed per host x project at its"
        " own first recorded response -- judge rubber-stamping HERE):" % RESPONSE_EPOCH,
        out, epochs=first_response_epochs(responses, repo_cache=repo_cache), repo_cache=repo_cache)

    # --- response status distribution + responses-without-fires ---
    dist = {}
    for r in responses:
        dist[r["status"]] = dist.get(r["status"], 0) + 1
    out("\nresponse status distribution: " +
        (", ".join("%s=%d" % (k, dist[k]) for k in sorted(dist)) if dist else "(none)"))
    orphan_ids = [i for i in range(len(responses)) if i not in matched]
    amb_orphans = len([i for i in orphan_ids if i in ambiguous_resp])
    out("responses not joined to a fire: %d fire-less (wrap/manual reflections -- normal) + %d unconsumed by ambiguous fires"
        % (len(orphan_ids) - amb_orphans, amb_orphans))

    # --- candidate SCOPE distribution (G#296/G#301): counts REFS, not rows ---
    # NEITHER this block nor the status line above is a complete count of project filings, and
    # this block is NOT the better of the two (G#301, rewritten IN PLACE per G#247 -- the prior
    # comment claimed "This block can, for typed rows", which was FALSE in the direction that
    # mattered: on the live corpus the disparaged status line read filed-project=30 while this
    # block printed no `project` key at all, because every one of those rows is untagged).
    # Two encodings of scope exist and both are partial: the row-level `status` enum, and the
    # per-ref `@scope` tag. Stored tags are exact but only exist post-epoch; `status` covers the
    # whole corpus but resolves to ONE strongest outcome per row, so it can be attributed to a
    # specific ref only when the row carries exactly one.
    cand_refs = []
    untyped_pre = untyped_post = untyped_unparsed = 0
    status_scoped = {}      # rows whose STATUS names a scope -- reported as a cross-reference
                            # only, never merged into the counts below (see the caveat printed).
    for r in responses:
        if r["status"].startswith("filed") or r["status"] in ("strengthened-existing", "dedup-existing", "built", "queued", "reused", "noted"):
            refs = parse_candidate_field(r["candidate"], r["cwd"])
            cand_refs.extend(refs)
            sc = STATUS_SCOPE.get(r["status"])
            if sc:
                status_scoped[sc] = status_scoped.get(sc, 0) + 1
            for c in refs:
                if c["scope"] != UNTYPED:
                    continue
                after = written_after_scope_epoch(r["time"])
                if after is None:
                    untyped_unparsed += 1
                elif after:
                    untyped_post += 1
                else:
                    untyped_pre += 1
    if cand_refs:
        sdist = {}
        for c in cand_refs:
            sdist[c["scope"]] = sdist.get(c["scope"], 0) + 1
        typed = sum(v for k, v in sdist.items() if k != UNTYPED)
        out("\ncandidate scope distribution (counts REFS, not rows; STORED @scope tags only):")
        out("  " + ", ".join("%s=%d" % (k, sdist[k]) for k in sorted(sdist)))
        if sdist.get(UNTYPED):
            out("  NOTE: %d of %d refs carry no @scope tag and are counted under `untyped` only,"
                " never under a scope. Split by write time against the %s ship instant of per-ref"
                " scope typing: %d written before it, %d after it%s. Untagged refs are never"
                " inferred from prose and never rewritten."
                % (sdist[UNTYPED], len(cand_refs), SCOPE_EPOCH_INSTANT, untyped_pre, untyped_post,
                   (", %d with an unparseable timestamp" % untyped_unparsed) if untyped_unparsed else ""))
        if typed:
            out("  stored-tag ratios are valid over the %d tagged refs only; any ratio spanning the"
                " untagged remainder is not supported by this data." % typed)
        # G#301: NEITHER this block nor the status line above is a filing count, and this block is
        # NOT the better of the two -- the prior comment here claimed it could answer "how many
        # project filings happened", which was false in the direction that mattered (the block
        # printed no `project` key at all while the status line read filed-project=30).
        #
        # Deriving a per-ref scope from `status` was TRIED and REJECTED (2026-07-24). The
        # established reason is narrow and sufficient: A ROW-LEVEL STATUS CANNOT BE SAFELY
        # ATTRIBUTED TO AN INDIVIDUAL CANDIDATE, even when the row names exactly one. Proof by
        # counterexample from this corpus -- a `filed-project` row whose single ref is `G#111` and
        # whose own reason says the kernel was "filed to central docket". Cardinality identifies
        # WHICH candidate the status is about; it does not establish that the status DESCRIBES it.
        # Deriving would therefore print a number built on unverified attribution -- replacing a
        # wrong number with a differently-wrong one, the same denominator failure (G#54) this block
        # exists to stop. (An earlier draft of this note asserted ~60% of statuses were mislabeled,
        # inferred from cwd + id shape rather than read per row; that population claim was NOT
        # established and has been withdrawn. One counterexample is enough to forbid derivation.)
        # The two encodings are therefore reported SIDE BY SIDE and left unreconciled, which is the
        # honest state until G#296's per-ref OUTCOME half ships. Do not "improve" this by merging.
        if status_scoped:
            out("  cross-reference -- rows whose STATUS names a scope: "
                + ", ".join("%s=%d" % (k, status_scoped[k]) for k in sorted(status_scoped)))
            out("    NOT merged above and NOT a filing count: `status` is one strongest outcome per"
                " ROW, so it names neither which ref earned it nor, on its own, where that ref"
                " landed. Reconciling the two needs per-ref OUTCOMES (G#296, unshipped).")

    # --- filed candidates: doc state vs git evidence ---
    # G#295: each ref resolves against the repo of the ROW that recorded it, not one
    # report-wide repo. Resolving a project ref against central reported every one 'absent'
    # and gave bare ids (e.g. '63') false-positive commit counts from unrelated central history.
    # A receipt's identity is (resolved repo, id), never the bare ref (G#295 c): two projects'
    # G#7@project are two receipts, and a typed ref after a legacy untyped one for the SAME repo
    # replaces it rather than being discarded as a duplicate.
    # The directory whose children are the projects, for naming whose id a ref is. A library
    # caller that names no projects parent gets the report repo's parent -- a listing, never a walk.
    ref_parent = (projects_parent if projects_parent is not None
                  else os.path.dirname(os.path.normpath(repo)))
    receipts, order = {}, []
    for c in cand_refs:
        home, note = resolve_ref_repo(c, repo, ref_parent)
        rid = lookup_id(c["ref"], home)
        key = ((norm_cwd(home) if home else "?%s|%s" % (c["scope"], norm_cwd(c["cwd"] or ""))), rid)
        if key not in receipts:
            receipts[key] = (c, home, note, rid)
            order.append(key)
        elif receipts[key][0]["scope"] == UNTYPED and c["scope"] != UNTYPED:
            receipts[key] = (c, home, note, rid)
    if order and not legacy:
        out("\nfiled candidates: %d legacy receipt(s) omitted by default"
            " (pass --legacy for per-receipt docket and git detail)" % len(order))
    elif order:
        out("\nfiled candidates (docket-row-state is DOC state; commits is git evidence;"
            " each ref resolved against ITS OWN row's repo -- G#295):")
        corpus, corpus_where = load_docket_corpus(repo)
        if corpus is None:
            out("  docket lookup: root roadmap.md/HANDOFF.md ONLY -- the docket corpus helper is %s;"
                " a row in any other docket file reads absent/no-docket" % corpus_where)
        else:
            out("  docket lookup: root roadmap.md/HANDOFF.md first, then every docket path and"
                " grammar via %s" % corpus_where)
        refs_by_home, home_paths = {}, {}
        for key in order:
            _c, home, _note, rid = receipts[key]
            if home is not None:
                hk = norm_cwd(home)
                home_paths.setdefault(hk, home)
                refs_by_home.setdefault(hk, []).append(rid)
        batch_counts = {hk: commit_counts_batch(home_paths[hk], rids)
                        for hk, rids in refs_by_home.items()}
        doc_cache = {}
        for key in order:
            c, home, note, rid = receipts[key]
            if home is None:
                # G#295 d: the repo that holds this ref is not here -- say so, never borrow
                # the report repo's docket state and commit count.
                state, n = "unknown", -1
            else:
                use = corpus if corpus is not None else False
                if use is not False and not corpus_may_answer(c, home, rid, ref_parent):
                    use = False
                state = docket_row_state(home, rid, corpus=use, doc_cache=doc_cache)
                n = batch_counts[norm_cwd(home)].get(rid, -1)
            out("  %-24s scope=%-8s docket-row-state=%-16s commits=%s repo=%s%s" % (
                c["ref"], c["scope"], state, "?" if n < 0 else n,
                os.path.basename(os.path.normpath(home)) if home else "?", note))

    # --- candidate lifecycle: post-filing events (G#102 efficacy contract) ---
    # Group by (project, candidate): G# ids are per-project, so a bare-candidate grouping would
    # merge two projects' G#7 into one lifecycle (review F1).
    built, by_key, ev_malformed = lifecycle(repo, base, host, projects_parent)
    if built is not None:
        report_built(built, by_key, out)
    # Trailer-built items are reported above, beside their sentence; the lifecycle section keeps
    # the hand-recorded ones, including a confirmation whose id matched no trailer commit
    # (UNBOUND-CONFIRMED -- loud, never swallowed).
    by_key = {k: v for k, v in by_key.items() if not any(e.get("source") == "trailer" for e in v)}
    if by_key or ev_malformed:
        note = ("  [%d malformed event line(s) SKIPPED -- counted, never silent]" % ev_malformed) if ev_malformed else ""
        out("\ncandidate lifecycle (post-filing events -- deployed-awaiting-evidence & recurrence flagged):" + note)
        plabels = project_labels({k[0] for k in by_key})
        for key in sorted(by_key, key=lambda k: (plabels.get(k[0], k[0]), k[1])):
            proj, cand = key
            evs = by_key[key]
            status = event_status(evs)
            trail = event_trail(evs)
            out("  %-30s %-38s %s" % (("%s:%s" % (plabels.get(proj, proj), cand))[:30], status, trail))
            # surface the latest deploy's mechanism + success signal (review F2)
            deploys = [e for e in evs if e["event"] == "deployed"]
            if deploys:
                d = deploys[-1]
                out("      deploy: mechanism=%s | success-signal=%s" % (d["mechanism_key"], d["success_signal"]))
            for ln in order_unknown_lines(evs):
                out(ln)
            # surface recurrence evidence when a mechanism is flagged ineffective
            live = effective_events(evs)
            if "ineffective" in status:
                recs = [e for e in live if e["event"] in RECURRENCE_EVENTS + ("rolled-back",)]
                if recs:
                    r = recs[-1]
                    out("      recurrence: %s -- %s" % (r["event"], r["evidence_ref"] if r["evidence_ref"] != "-" else r["note"]))
            # G#512: surface the benefit evidence, and NEVER swallow a confirmation that
            # failed to bind -- an unreported non-binding claim is indistinguishable from
            # never having claimed anything, which is the silent direction.
            confs = [e for e in live if e["event"] == "confirmed"]
            if confs:
                c = confs[-1]
                out("      confirmed: %s -- %s"
                    % (c["evidence_ref"] if c["evidence_ref"] != "-" else "(no ref)", c["note"]))
                if status == "deployed-awaiting-evidence":
                    out("      NOTE: that confirmation does NOT bind to the last deploy "
                        "(mechanism-key/commit differ) -- it does not establish benefit here")
        if not by_key:
            out("  (none parsed)")
        else:
            tally = {}
            for k, evs2 in by_key.items():
                tally[event_status(evs2)] = tally.get(event_status(evs2), 0) + 1
            out("  -- %d candidate(s): %s" % (len(by_key), ", ".join(
                "%s=%d" % (s, tally[s]) for s in sorted(tally))))

    # --- fire-signal distribution (threshold-tuning data) ---
    # Two signal formats: the legacy phrase list ('6 file edits, a commit, a memory write') and
    # the per-signal nudge's key list ('commit,fail:Bash'). A key never contains a space, a
    # legacy phrase always does -- that is the discriminator, per token.
    edits_hist, commit_fires, memory_fires, sig_keys = {}, 0, 0, {}
    for f in fires:
        m = re.match(r"^(\d+) file edit", f["signal"])
        if m:
            e = int(m.group(1))
            bucket = "%d" % e if e < 10 else ("10-19" if e < 20 else "20+")
            edits_hist[bucket] = edits_hist.get(bucket, 0) + 1
        keys = [t.strip() for t in f["signal"].split(",") if t.strip() and " " not in t.strip()]
        for k in keys:
            sig_keys[k] = sig_keys.get(k, 0) + 1
        if "a commit" in f["signal"] or "commit" in keys:
            commit_fires += 1
        if "a memory write" in f["signal"] or "memory-write" in keys:
            memory_fires += 1
    out("\nfire-signal distribution (edits at fire -- the threshold-tuning data):")
    out("  " + (", ".join("%s:%d" % (k, edits_hist[k]) for k in
                sorted(edits_hist, key=lambda x: int(x.split("-")[0].rstrip("+"))))
                if edits_hist else "(none)"))
    if sig_keys:
        out("  per-signal fires (signal keys; a trouble key fires once per session, the work "
            "keys once per piece of work): "
            + ", ".join("%s=%d" % (k, sig_keys[k]) for k in sorted(sig_keys)))
    out("  fires carrying a commit: %d; carrying a memory write: %d" % (commit_fires, memory_fires))
    return 0


def report_built(built, by_key, out):
    """The built-upgrades section (spec 2.5): every `Upgrade:` trailer sentence, verbatim, per
    repo, with its derived lifecycle status. Never silent: a repo git could not read gets its
    own 'could not read' line, a repo with no trailer is NAMED, and a skipped directory is named
    with the reason it was skipped. A test-only commit or a duplicate merge (classify_trailers) is
    listed with the reason it is not counted and named again in the footer; a trailer git could
    not classify is counted and carries its could-not-check reason."""
    out("\nbuilt upgrades (derived from Upgrade: commit trailers on HEAD of each repo under %s;"
        " sentence verbatim; each date is the COMMIT date -- when a commit landed on HEAD is not"
        " recorded; [status] -- a later catch is `event --event confirmed`"
        " with --mechanism-key %s --commit <sha>, a defect that came back is"
        " `event --event recurrence`; a test-only commit or a merge repeating a"
        " trailer it brought in is listed but not counted):" % (built["parent"], TRAILER_MECHANISM))
    if built.get("error"):
        out("  could not read %s" % built["error"])
        return False
    tally, n_items, n_reverted, no_trailer, unreadable = {}, 0, 0, [], []
    excluded = {SCOPE_TEST_ONLY: [], SCOPE_DUPLICATE: []}
    n_unchecked = 0
    for name, path, items, err in built["repos"]:
        if err is not None:
            unreadable.append((name, err))
            continue
        if not items:
            no_trailer.append(name)
            continue
        for it in items:
            evs = by_key.get((norm_cwd(path), it["short"]), [])
            status = event_status(evs) if evs else "-"
            scope = it.get("scope", SCOPE_BUILT)
            rb = it.get("reverted_by")
            if rb:
                # Review F5: reverted on HEAD, so the artifact no longer exists -- listed with
                # the revert that undid it, never counted as built.
                status = "reverted by %s" % rb["short"]
                n_reverted += 1
            elif scope != SCOPE_BUILT:
                # Not a build, so never a deploy and never counted -- but NAMED, here and in the
                # footer, so no trailer leaves the report silently.
                excluded[scope].append("%s:%s" % (name, it["short"]))
                status = excluded_status(it)
            else:
                tally[status] = tally.get(status, 0) + 1
                n_items += 1
            out("  %s:%s  %s  %s  [%s]" % (name, it["short"], it["date"][:10],
                                           it["sentences"][0], status))
            for extra in it["sentences"][1:]:
                out("      also: %s" % extra)
            # Every hand-recorded event is printed (review F2): an observed that sorted before
            # the deploy, or a confirmation that did not bind, must never vanish from the report.
            hand = [e for e in evs if e.get("source") != "trailer"]
            if hand:
                out("      events: " + event_trail(hand))
                if scope != SCOPE_BUILT:
                    out("      NOTE: these do not bind -- %s:%s is not counted as built, so it is no"
                        " deploy; they read UNBOUND under candidate lifecycle%s"
                        % (name, it["short"],
                           ("; record against %s instead" % ", ".join(it.get("duplicates", [])))
                           if scope == SCOPE_DUPLICATE else ""))
            if scope == SCOPE_DUPLICATE and it.get("sentence_differs"):
                out("      note: its sentence differs from theirs -- check it is the same upgrade"
                    " (a merge carrying a NEW upgrade beside a brought-in one is counted once here)")
            if it.get("unchecked"):
                n_unchecked += 1
                out("      could not check whether this is test-only or a repeating merge: %s"
                    " -- counted as built" % it["unchecked"])
            for ln in order_unknown_lines(evs):
                out(ln)
            if "ineffective" in status or status.startswith("ORDER-UNKNOWN"):
                # Review F4: a trailer deploy is timed at its commit date; a fast-forward keeps
                # that date and records no land time, so the window between is unknowable here.
                out("      caution: deploy time = commit date %s; when it landed on HEAD is not"
                    " recorded, so a sighting after the commit but before it landed reads the same"
                    % it["date"][:10])
            live = effective_events(evs)
            confs = [e for e in live if e["event"] == "confirmed"]
            if confs:
                c = confs[-1]
                out("      confirmed: %s -- %s"
                    % (c["evidence_ref"] if c["evidence_ref"] != "-" else "(no ref)", c["note"]))
            recs = [e for e in live if e["event"] in RECURRENCE_EVENTS + ("rolled-back",)]
            if recs and "ineffective" in status:
                r = recs[-1]
                out("      recurrence: %s -- %s"
                    % (r["event"], r["evidence_ref"] if r["evidence_ref"] != "-" else r["note"]))
    if no_trailer:
        out("  no Upgrade: trailer yet: %s" % ", ".join(no_trailer))
    for name, err in unreadable:
        out("  could not read %s: %s" % (name, err))
    if built["skipped"]:
        out("  skipped: %s" % "; ".join("%s (%s)" % s for s in built["skipped"]))
    if not built["repos"]:
        # A degenerate denominator: '0 built from 0 read' is byte-identical to a healthy estate
        # that has built nothing, so it is never printed as a result.
        out("  -- INVALID: no git repository found under %s, so nothing was scanned -- 0 built"
            " upgrades here is not a result" % built["parent"])
        return False
    named = ["%s=%d (%s)" % (scope, len(excluded[scope]), capped(excluded[scope]))
             for scope in (SCOPE_TEST_ONLY, SCOPE_DUPLICATE) if excluded[scope]]
    out("  -- %d built upgrade(s) from %d repo(s) read, %d could not be read%s%s%s%s"
        % (n_items, len(built["repos"]) - len(unreadable), len(unreadable),
           (": " + ", ".join("%s=%d" % (s, tally[s]) for s in sorted(tally))) if tally else "",
           ("; %d reverted (listed above, not counted as built)" % n_reverted) if n_reverted
           else "",
           ("; not counted (listed above): " + ", ".join(named)) if named else "",
           ("; %d could not be checked for test-only/duplicate (counted as built, reason beside"
            " each)" % n_unchecked) if n_unchecked else ""))
    return True


def excluded_status(it):
    """The bracketed status of a trailer that is listed but not counted -- the reason, named."""
    if it.get("scope") == SCOPE_TEST_ONLY:
        return "not counted: test-only -- every changed path is a test file"
    return ("not counted: duplicate merge -- the upgrade is counted at %s, which it brought in"
            " with its own Upgrade: trailer" % ", ".join(it.get("duplicates") or ["?"]))


def capped(names, cap=10):
    """'a, b, c' -- the first `cap` names, then 'and N more' (the count is never dropped)."""
    head = ", ".join(names[:cap])
    return head + (" and %d more" % (len(names) - cap) if len(names) > cap else "")


# ----------------------------- import-self-audit -----------------------------

SELF_AUDIT_BULLET_RE = re.compile(r"^- (?:\*\*)?(\d{4}-\d{2}-\d{2})[a-z]?\b")
SELF_AUDIT_INCIDENT_RE = re.compile(r"(?:^|[^A-Za-z0-9_])(?:\*\*|`)?incident:(?:\*\*|`)?", re.IGNORECASE)
SELF_AUDIT_SYS_RECURRENCE_RE = re.compile(
    r"(?:\*\*|`)?system:(?:\*\*|`)?\s*recurrence-seen\s*\(", re.IGNORECASE
)
SELF_AUDIT_DISQUALIFY_RE = re.compile(
    r"\bunmitigated\b"
    r"|\blog[- ]only\b"
    r"|\bno guard\b"
    r"|\bprose[- ]only\b"
    r"|\bprose only\b"
    r"|\bas warn\b"
    r"|\bcovers\b[^,;\n]*\bonly\b"
    r"|\bcovers committed\b"
    r"|\bnot ad[- ]hoc\b"
    r"|\bad[- ]hoc probe\b"
    r"|\bcaught (?:this|by)\b"
    r"|\bnever passes through\b"
    r"|\bcandidate[- ]filed\b"
    r"|\bUPGRADE-(?:NEXT|QUEUE)\b"
    r"|\bqueued\b"
    r"|\bcandidate\b"
    r"|\bsingle[- ]thread\b"
    r"|\bnot a gate\b"
    r"|\bnot a foreground\b"
    r"|\bnot yet\b",
    re.IGNORECASE,
)
SELF_AUDIT_YELLOW = "\U0001f7e1"
SELF_AUDIT_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}[a-z]?\b")
SELF_AUDIT_FILELINE_RE = re.compile(r"\b[A-Za-z0-9_.-]+\.[A-Za-z0-9]+:\d+\b")
SELF_AUDIT_REF_RE = re.compile(r"\b(G#[1-9][0-9]*)\b|\b([0-9a-f]{7,40})\b", re.IGNORECASE)


def _extract_balanced_parens(text, open_idx):
    """Return (inner, tail) starting from '(' at open_idx, or (None, None) if unbalanced."""
    depth = 0
    for i in range(open_idx, len(text)):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[open_idx + 1:i], text[i + 1:]
    return None, None


def _parse_self_audit_bullets(text):
    """Yield (1-based line_no, full_bullet_text) for top-level bullets after the header '---'."""
    lines = text.splitlines()
    past_hr = False
    cur_line = None
    cur_parts = []
    for idx, raw in enumerate(lines, 1):
        if not past_hr:
            if re.match(r"^-{3,}\s*$", raw):
                past_hr = True
            continue
        if raw.startswith("- "):
            if cur_line is not None:
                yield cur_line, " ".join(cur_parts)
            cur_line = idx
            cur_parts = [raw]
        elif cur_line is not None:
            if raw.strip() and (raw.startswith("  ") or raw.startswith("\t")):
                cur_parts.append(raw.strip())
            elif not raw.strip():
                yield cur_line, " ".join(cur_parts)
                cur_line = None
                cur_parts = []
    if cur_line is not None:
        yield cur_line, " ".join(cur_parts)


def _extract_self_audit_refs(inner):
    """Extract ordered unique upgrade refs (G#N or digit-bearing 7-40 hex sha) from inner text."""
    cleaned = SELF_AUDIT_FILELINE_RE.sub(" ", inner)
    cleaned = SELF_AUDIT_DATE_RE.sub(" ", cleaned)
    refs = []
    for m in SELF_AUDIT_REF_RE.finditer(cleaned):
        gref, sha = m.group(1), m.group(2)
        if gref:
            refs.append(gref.upper())
        elif sha and any(c.isdigit() for c in sha):
            refs.append(sha.lower())
    return list(dict.fromkeys(refs))


def _self_audit_already_recorded(eff, evref, incident_date):
    """Whether an active recurrence already covers this self-audit line or incident date."""
    for e in eff:
        if e["event"] in RECURRENCE_EVENTS:
            if e.get("evidence_ref") == evref or e["time"][:10] == incident_date:
                return True
    return False


def _self_audit_headline(body):
    m = re.search(r"\*\*(.+?)\*\*", body)
    text = m.group(1) if m else body
    return sanitize(text)[:140]


def plan_self_audit_imports(self_audit_path, repo, owner_path, base_dir, host, projects_parent):
    """Classify SELF-AUDIT.md recurrence-seen bullets against active deploys (read-only).

    Fails safe toward unlinked (Rule 15): a working or out-of-scope upgrade is never marked
    as failed unless all five gates hold (dated incident bullet, balanced system tag, no
    disqualifying qualifier, single unambiguous active deployed upgrade, incident_date > deploy_day).
    """
    with open(self_audit_path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    _built, by_key, _mal = lifecycle(repo, base_dir, host, projects_parent)
    owner_norm = norm_cwd(owner_path)
    active = {}
    for (proj_norm, cand_id), evs in by_key.items():
        if proj_norm != owner_norm:
            continue
        eff = effective_events(evs)
        chain = [e for e in eff if e["event"] in ("deployed", "rolled-back")]
        if not chain or chain[-1]["event"] != "deployed":
            continue
        active[cand_id] = (chain[-1], eff)

    def resolve_ref(ref):
        hits = []
        if ref.startswith("G#"):
            for cid in active:
                if cid.upper() == ref:
                    hits.append(cid)
        else:
            for cid, (dep, _eff) in active.items():
                cid_lc = cid.lower()
                dep_commit = (dep.get("commit") or "").lower()
                cid_match = bool(SHA_ID.match(cid_lc)) and (
                    cid_lc.startswith(ref[:7]) or ref.startswith(cid_lc)
                )
                commit_match = bool(SHA_ID.match(dep_commit)) and (
                    dep_commit.startswith(ref) or ref.startswith(dep_commit)
                )
                if cid_match or commit_match:
                    hits.append(cid)
        return sorted(set(hits))

    scanned = 0
    linked = []
    already = []
    unlinked = []
    batch_seen = set()
    audit_base = os.path.basename(self_audit_path)

    for line_no, body in _parse_self_audit_bullets(text):
        dm = SELF_AUDIT_BULLET_RE.match(body)
        if not dm:
            continue
        scanned += 1
        if "recurrence-seen" not in body.lower():
            continue
        incident_date = dm.group(1)
        # The leading glyph sits right after the date, whether or not the date is bold.
        lead = body[:dm.end() + 80]
        if SELF_AUDIT_YELLOW in lead:
            unlinked.append({"line": line_no, "date": incident_date, "reason": "near-miss", "detail": "yellow-circle"})
            continue
        if not SELF_AUDIT_INCIDENT_RE.search(body):
            unlinked.append({"line": line_no, "date": incident_date, "reason": "no-incident-marker", "detail": "-"})
            continue
        sys_tags = list(SELF_AUDIT_SYS_RECURRENCE_RE.finditer(body))
        if not sys_tags:
            unlinked.append({"line": line_no, "date": incident_date, "reason": "no-system-recurrence-tag", "detail": "-"})
            continue
        if len(sys_tags) > 1:
            unlinked.append({"line": line_no, "date": incident_date, "reason": "multiple-system-tags",
                             "detail": str(len(sys_tags))})
            continue
        sm = sys_tags[0]
        inner, tail = _extract_balanced_parens(body, sm.end() - 1)
        if inner is None:
            unlinked.append({"line": line_no, "date": incident_date, "reason": "unbalanced-parens", "detail": "-"})
            continue
        qual_text = inner + " " + tail
        if SELF_AUDIT_DISQUALIFY_RE.search(qual_text):
            dm_q = SELF_AUDIT_DISQUALIFY_RE.search(qual_text)
            unlinked.append({"line": line_no, "date": incident_date, "reason": "disqualified-qualifier",
                             "detail": sanitize(dm_q.group(0)) if dm_q else "-"})
            continue
        refs = _extract_self_audit_refs(inner)
        if not refs:
            unlinked.append({"line": line_no, "date": incident_date, "reason": "no-upgrade-ref",
                             "detail": sanitize(inner)[:60]})
            continue
        resolved_ids = set()
        bad_ref = None
        for ref in refs:
            hits = resolve_ref(ref)
            if len(hits) == 0:
                bad_ref = ("ref-not-active-deploy", ref)
                break
            if len(hits) > 1:
                bad_ref = ("ambiguous-ref", "%s->%s" % (ref, ",".join(hits)))
                break
            resolved_ids.add(hits[0])
        if bad_ref is not None:
            unlinked.append({"line": line_no, "date": incident_date, "reason": bad_ref[0], "detail": bad_ref[1]})
            continue
        if len(resolved_ids) != 1:
            unlinked.append({"line": line_no, "date": incident_date, "reason": "multiple-upgrades",
                             "detail": ",".join(sorted(resolved_ids))})
            continue
        cand_id = sorted(resolved_ids)[0]
        latest_dep, eff = active[cand_id]
        deploy_day = latest_dep["time"][:10]
        if not (incident_date > deploy_day):
            unlinked.append({"line": line_no, "date": incident_date, "reason": "not-after-deploy",
                             "detail": "%s<=%s" % (incident_date, deploy_day)})
            continue
        evref = "%s:%d" % (audit_base, line_no)
        if _self_audit_already_recorded(eff, evref, incident_date):
            already.append({"line": line_no, "date": incident_date, "candidate": cand_id, "evidence_ref": evref})
            continue
        if (cand_id, incident_date) in batch_seen:
            already.append({"line": line_no, "date": incident_date, "candidate": cand_id, "evidence_ref": evref})
            continue
        batch_seen.add((cand_id, incident_date))
        dep_commit = latest_dep.get("commit") or "-"
        linked.append({
            "line": line_no,
            "date": incident_date,
            "candidate": cand_id,
            "mechanism_key": latest_dep.get("mechanism_key") or "-",
            "commit": dep_commit[:7] if dep_commit != "-" else "-",
            "deploy_day": deploy_day,
            "evidence_ref": evref,
            "note": sanitize("self-audit import (%s): %s" % (evref, _self_audit_headline(body)))[:220],
        })

    return {"scanned": scanned, "linked": linked, "already": already, "unlinked": unlinked}


def do_import_self_audit(args, base_dir=None, host=None, out=print):
    """CLI handler for `upgrade-ledger.py import-self-audit`."""
    audit_path = args.self_audit or os.path.join(args.repo, "SELF-AUDIT.md")
    if not os.path.isfile(audit_path):
        out("ERROR: could not read self-audit file: %s" % audit_path)
        return 2
    parent = getattr(args, "projects_parent", None) or PROJECTS_PARENT_DEFAULT
    owner_path, err = resolve_owner(args.owner, parent)
    if err:
        out("ERROR: " + err)
        return 2
    owner_name = os.path.basename(owner_path)
    base = base_dir or getattr(args, "run_dir", None) or run_dir()
    h = host or hostname()
    try:
        plan = plan_self_audit_imports(audit_path, args.repo, owner_path, base, h, parent)
    except OSError as exc:
        out("ERROR: could not read self-audit file %s: %s" % (audit_path, exc))
        return 2

    for item in plan["linked"]:
        if not args.dry_run:
            ev_args = argparse.Namespace(
                candidate="%s:%s" % (owner_name, item["candidate"]),
                owner=owner_name,
                projects_parent=parent,
                event="recurrence",
                supersedes=None,
                repo=args.repo,
                mechanism_key=item["mechanism_key"],
                evidence_ref=item["evidence_ref"],
                commit=item["commit"],
                success_signal="-",
                note=item["note"],
                incident_date=item["date"],
            )
            rc = do_event(ev_args, base_dir=base, out=lambda _msg: None)
            if rc != 0:
                out("ERROR: failed to record recurrence for %s:%s from line %d"
                    % (owner_name, item["candidate"], item["line"]))
                return 2
        out("  LINKED line=%d date=%s target=%s:%s mech=%s deploy=%s ref=%s"
            % (item["line"], item["date"], owner_name, item["candidate"],
               item["mechanism_key"], item["deploy_day"], item["evidence_ref"]))
    for item in plan["already"]:
        out("  ALREADY line=%d date=%s target=%s:%s ref=%s"
            % (item["line"], item["date"], owner_name, item["candidate"], item["evidence_ref"]))
    for item in plan["unlinked"]:
        out("  UNLINKED line=%d date=%s reason=%s detail=%s"
            % (item["line"], item["date"], item["reason"], item["detail"]))
    out("import-self-audit summary: scanned=%d linked=%d already=%d unlinked=%d dry_run=%s"
        % (plan["scanned"], len(plan["linked"]), len(plan["already"]),
           len(plan["unlinked"]), "yes" if args.dry_run else "no"))
    return 0


# ----------------------------- CLI -----------------------------

def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if argv and argv[0] == "record":
        ap = argparse.ArgumentParser(prog="upgrade-ledger.py record")
        ap.add_argument("--layer", required=True)
        ap.add_argument("--status", required=True)
        ap.add_argument("--candidate", default="-",
                        help="comma-separated refs, each TAGGED with its scope: "
                             "'G#25@central,SHOPSITE-161@project'. A bare ref still records "
                             "(legacy-compatible) but on a filed-* status it warns, and it is "
                             "counted only as `untyped`, never under a scope. Omitting refs "
                             "entirely on a filed-* status also warns. Tag each ref with where it "
                             "ACTUALLY landed -- never copy the scope from --status.")
        ap.add_argument("--reason", default="")
        ap.add_argument("--session", default="-")
        return do_record(ap.parse_args(argv[1:]))
    if argv and argv[0] == "event":
        ap = argparse.ArgumentParser(prog="upgrade-ledger.py event")
        ap.add_argument("--candidate", required=True,
                        help="ONE repo-qualified id: <project>:<id>, e.g. 'ABC-Website:63' or "
                             "'ABC-Website:a328903' (a trailer commit, as the report prints it)")
        ap.add_argument("--owner", required=True,
                        help="the project that owns the id: a directory name under "
                             "--projects-parent (case-insensitive) or its absolute path. "
                             "Never taken from the cwd; must match the id's prefix.")
        ap.add_argument("--projects-parent", dest="projects_parent",
                        default=PROJECTS_PARENT_DEFAULT)
        ap.add_argument("--event", required=True,
                        help="|".join(WRITE_EVENTS) + ": confirmed = the upgrade CAUGHT, removed "
                             "or prevented something; recurrence = the defect came back after "
                             "it shipped; retracted = correct ONE misfiled row (--supersedes). "
                             "The legacy name 'observed' is refused (it was used both ways).")
        ap.add_argument("--supersedes", default=None,
                        help="retracted only: the exact field-1 stamp of the row it corrects "
                             "(or <event>@<stamp>), as the *-events.tsv row holds it")
        ap.add_argument("--repo", default=REPO_DEFAULT,
                        help="the ledger repo whose upgrade-loop/ledger/*-events.tsv a "
                             "retraction's target is looked up in")
        ap.add_argument("--mechanism-key", dest="mechanism_key", default="-")
        ap.add_argument("--evidence-ref", dest="evidence_ref", default="-")
        ap.add_argument("--commit", default="-")
        ap.add_argument("--success-signal", dest="success_signal", default="-")
        ap.add_argument("--note", default="")
        ap.add_argument("--incident-date", dest="incident_date", default=None,
                        help="when the incident HAPPENED (YYYY-MM-DD or ISO date-time); orders "
                             "the event, so a sighting older than the deploy is not a recurrence. "
                             "Give a time (YYYY-MM-DDTHH:MM) when it falls on a deploy's own "
                             "day: a bare date that day reads ORDER-UNKNOWN in the report")
        return do_event(ap.parse_args(argv[1:]))
    if argv and argv[0] == "built":
        ap = argparse.ArgumentParser(
            prog="upgrade-ledger.py built",
            description="print ONLY the built-upgrades section (fast: no fire/response join, no "
                        "receipts). Exit 1 when the projects parent could not be read.")
        ap.add_argument("--repo", default=REPO_DEFAULT)
        ap.add_argument("--projects-parent", dest="projects_parent",
                        default=PROJECTS_PARENT_DEFAULT)
        args = ap.parse_args(argv[1:])
        return do_built(args.repo, projects_parent=args.projects_parent)
    if argv and argv[0] == "import-self-audit":
        ap = argparse.ArgumentParser(
            prog="upgrade-ledger.py import-self-audit",
            description="fail-safe import of verified recurrence-seen incidents from SELF-AUDIT.md "
                        "into the live events log.")
        ap.add_argument("--self-audit", dest="self_audit", default=None,
                        help="path to SELF-AUDIT.md (default: <repo>/SELF-AUDIT.md)")
        ap.add_argument("--repo", default=REPO_DEFAULT)
        # default: the central repo's own directory name (the project that keeps SELF-AUDIT.md)
        ap.add_argument("--owner", default=os.path.basename(REPO_DEFAULT.rstrip("\\/")))
        ap.add_argument("--projects-parent", dest="projects_parent",
                        default=PROJECTS_PARENT_DEFAULT)
        ap.add_argument("--run-dir", dest="run_dir", default=None,
                        help="override live run directory (defaults to UPGRADE_LEDGER_RUN_DIR or ~/.claude/run/upgrade-nudge)")
        ap.add_argument("--dry-run", dest="dry_run", action="store_true",
                        help="classify and report without writing events.log")
        return do_import_self_audit(ap.parse_args(argv[1:]))
    ap = argparse.ArgumentParser(
        prog="upgrade-ledger.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="fires->outcome ledger for the upgrade-reflection loop (G#21).",
        epilog=(
            "commands:\n"
            "  (default)     print the reconciliation report\n"
            "  built         print ONLY the built-upgrades section (fast; for briefings/wraps)\n"
            "  --sync        merge this machine's live logs into the repo snapshots\n"
            "  record ...    append a RESPONSE row (reflect-upgrades write-path):\n"
            "                  upgrade-ledger.py record --layer nudge|wrap|manual\n"
            "                    --status <" + "|".join(STATUSES) + ">\n"
            "                    --candidate \"G#N[,...]\" --reason \"short\" [--session <id>]\n"
            "  event ...     append a candidate-LIFECYCLE row (post-filing efficacy, G#102):\n"
            "                  upgrade-ledger.py event --candidate <project>:<id> --owner <project>\n"
            "                    --event <" + "|".join(WRITE_EVENTS) + "> [--incident-date YYYY-MM-DD]\n"
            "                    confirmed = the upgrade was seen CATCHING something; REQUIRES\n"
            "                      --mechanism-key K --commit H --evidence-ref R --note N\n"
            "                      (G#512: binds to the deploy it names; a green suite is not evidence;\n"
            "                      for a trailer-built upgrade K is '" + TRAILER_MECHANISM + "')\n"
            "                    recurrence = the defect CAME BACK after the upgrade shipped; REQUIRES\n"
            "                      --evidence-ref R or a substantive --note\n"
            "                    retracted = correct ONE misfiled row, append-only: REQUIRES\n"
            "                      --supersedes <its exact field-1 stamp> --note N (looked up in\n"
            "                      every machine's --repo ledger and this machine's live log)\n"
            "                    the legacy name 'observed' is refused: it was written for both a\n"
            "                      catch and a recurrence (existing rows still read as recurrences)\n"
            "                    built/deployed is never typed: commit with an 'Upgrade: <sentence>'\n"
            "                      trailer and the report derives it\n"
            "report options: --legacy (include per-receipt legacy filed-candidate detail)\n"
            "                --repo PATH (the ledger repo) --projects-parent PATH (repos scanned\n"
            "                for Upgrade: trailers; default " + PROJECTS_PARENT_DEFAULT + ")\n"))
    ap.add_argument("--sync", action="store_true")
    ap.add_argument("--legacy", action="store_true",
                    help="include per-receipt legacy filed-candidate docket and git detail")
    ap.add_argument("--repo", default=REPO_DEFAULT)
    ap.add_argument("--projects-parent", dest="projects_parent", default=PROJECTS_PARENT_DEFAULT)
    args = ap.parse_args(argv)
    if args.sync:
        return do_sync(args.repo)
    return build_report(args.repo, projects_parent=args.projects_parent, legacy=args.legacy)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
