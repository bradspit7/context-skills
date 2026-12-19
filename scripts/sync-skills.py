#!/usr/bin/env python
"""sync-skills.py -- 3-way lifecycle/process-skill sync engine (G#33, 2026-07-05).

Mechanizes the ritual 8+ sessions hand-derived: propagate a skill across
  live   ~/.claude/skills/<name>
  mirror <central repo>/claude-infra/skills/<name>
  public <context-skills repo>/skills/<name>
with a personal-codename denylist gate on anything bound for the public repo,
parity verification after every apply, and concurrent-writer guards (the
2026-07-05 incident: a sibling session batch-wrote live+public working tree
mid-session while this tool was being designed -- a naive content-differ
would have raced it).

Modes:
  sync-skills.py                          report (default): per-skill 3-way state + pairs + warnings
  sync-skills.py --skill orchestrate      report one skill (per-file detail with --verbose)
  sync-skills.py --apply --skill S --direction live-to-all     propagate + verify
  sync-skills.py --apply-pair review-fleet --direction catalog-to-dev
  sync-skills.py --dry-run --apply ...    show what would be copied, write nothing
  sync-skills.py --sanction S --reason "..."   record the CURRENT mirror<->public divergence
                                          of S as adjudicated (G#36); the report shows
                                          SANCTIONED-DIVERGENT (not drift) until either
                                          side changes, then re-flags with a STALE note.
                                          REFUSED (exit 2, nothing recorded) while S's
                                          PUBLIC copy carries a denylist hit
  sync-skills.py --unsanction S           drop the record
  sync-skills.py --pairs-json F           override the 2-way pair table (see --help)
  sync-skills.py --watched-json F         override the single-copy watched-dir table (G#67);
                                          watched dirs have NO twin -- commit status is the
                                          only propagation signal, members enumerated live
                                          from disk (--no-watched skips the section)

Directions: live-to-all | mirror-to-all | public-to-all (skills);
            catalog-to-dev | dev-to-catalog (pairs).

Guards (apply mode):
  - DENYLIST: when the target set includes the public copy, every text file of
    the source is scanned against sync-skills-denylist.txt; ANY hit aborts the
    apply before a byte is written (the two real leak incidents this prevents
    were codenames reaching the public repo).
  - RECENT-WRITE: any copy of the skill modified within --recent-minutes
    (default 30) aborts without --force -- a fresh mtime means a concurrent
    session may be mid-edit; coordinate, don't race. EXEMPT: a recent mirror or
    public copy (or pair destination) whose `git status` is clean -- nothing
    modified, staged, untracked or git-ignored-but-propagatable -- is a committed
    rewrite (an ff-merge of a build, a pull), not a mid-edit; it proceeds and
    prints a note saying so. live is never exempt (no git record), and any git
    doubt (no repo, git failing) keeps the block. The report's RECENT-WRITE
    warning uses the same predicate.
  - STALE MIRROR (live-to-mirror): --direction live-to-mirror copies live over the
    mirror, so before writing anything it reads the copies against the sanction
    record exactly as the report does (stale_direction) and REFUSES, exit 2, when
    the answer is mirror-newer (the mirror moved past the adjudicated copy while
    live did not: the copy would revert it) or unknown (content cannot rule out a
    newer mirror), printing that answer's remedy. No flag bypasses it -- not
    --override-sanction, not --force -- and --dry-run refuses too.

Guards (report mode):
  - PROPAGATION (G#48): content parity is not propagation. A skill or pair copy
    that matches its siblings byte-for-byte but carries UNCOMMITTED working-tree
    changes in its repo is one `git pull` / bootstrap away from being silently
    absent on the other machine. Such an item reports NOT PROPAGATED and the run
    exits 1: "IN-SYNC" means propagated, not merely content-equal-at-this-instant.
    Committing the copy clears it. Bit live 2026-07-09 -- the catalog review-fleet
    impl matched its dev copy for 3 days, uncommitted, under an ALL IN SYNC verdict.
    A copy that is ALREADY drifted keeps the plain uncommitted advisory instead:
    drift fails the report on its own, and the dirt is usually the sibling session's
    in-flight work rather than a strand. Per the G#29 rule, a git path query's OUTPUT
    decides clean vs dirty (exit 0 with empty output is the normal clean answer).
  - PROPAGATION UNKNOWN: ...but `git status`'s EXIT CODE decides whether that output can
    be read at all. A failing status (corrupt index, broken repo) prints NOTHING to stdout,
    byte-identical to "clean", so the report once printed ALL IN SYNC over an uncommitted
    copy in a broken repo. A failed status now reports [PROPAGATION UNKNOWN: git status
    failed ...] on its own (never as clean, never as NOT PROPAGATED), on every leg and on
    a drifted skill too, and the run exits 1. The same holds one step EARLIER, where the
    copy's repo is resolved (repo_top): a `.git` on the copy's path that git does not
    recognise (corrupt HEAD), a resolution to some OTHER repo (a broken nested repo falling
    through to its enclosing repo), or git missing from PATH is UNKNOWN too -- "outside any
    repo" only ever means no `.git` on the path at all.
  - REPO-REQUIRED ROLES: "outside any repo" is a legitimate answer for live (never a repo), a
    watched dir (NO-GIT) and a pair copy (a [NO-GIT: role] tag plus a warning, exit code
    unchanged: --pairs-json may retarget the table at a non-repo copy on purpose) -- but NOT for
    the mirror and public roles, which are repo-backed by design. A mirror whose .git was
    deleted, or a --mirror-root / --public-root pointed at a plain copy, once read IN-SYNC at exit
    0 while nothing about its propagation was known; it now reports [PROPAGATION UNKNOWN: no git
    repo for <role>] and the run exits 1. --allow-unversioned-roots is the explicit opt-out for a
    deliberate non-repo sandbox (the test suite's); the verdict then counts the copies it skipped.
  - REPO-BINDING ENVIRONMENT: every git call drops GIT_DIR, GIT_WORK_TREE, GIT_INDEX_FILE and the
    rest of `git rev-parse --local-env-vars` from its environment, so a value leaked by a git hook
    can never make a copy's status or log answer for another repo or index.
  - PUBLIC DENYLIST HIT: a denylist hit already in a skill's PUBLIC copy is a leak candidate in the
    public repo, sanctioned skills included. It keeps the verdict off ALL IN SYNC (the verdict names
    the hit count and the skill; file:line stays in the warnings) and the run exits 1. Until
    2026-10-29 it was a warning only, under ALL IN SYNC at exit 0 -- measured 2026-10-16, when a
    hand-copied comment naming private projects reached a public script that way.

Guards (sanction mode):
  - PUBLIC DENYLIST: --sanction S adopts S's public bytes as the adjudicated generalization, which
    is a publish decision with no --apply in between, so it runs the same denylist predicate as the
    --apply gate over the PUBLIC copy (live and mirror may legitimately carry codenames) and REFUSES,
    exit 2, while any hit stands: each hit named as file:line [pattern], nothing recorded. No flag
    bypasses it.

Exit codes: 0 = in sync AND propagated / apply verified;
            1 = drift, an unpropagated item, an item whose propagation is UNKNOWN, or a public
                denylist hit reported;
            2 = apply blocked or failed (a live-to-mirror refused by STALE MIRROR included:
                a BLOCKED line naming the answer, nothing written), or a --sanction refused (a
                public denylist hit included: nothing recorded).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOME = Path.home()
# ---- configuration: where the three copies live ------------------------------------ #
# The repo paths come from the environment, each with a neutral default under ~/projects
# (every one can also be overridden per run with the matching --*-root flag):
#   SYNC_SKILLS_CENTRAL_ROOT  the central tooling repo (private): default ~/projects/central-tooling
#   SYNC_SKILLS_MIRROR_ROOT   the private mirror's skills dir: default <central>/claude-infra/skills
#   SYNC_SKILLS_PUBLIC_ROOT   the public repo's ROOT: default ~/projects/context-skills (skills
#                             are read from <public>/skills, published commands from
#                             <public>/project-scans/commands)
#   SYNC_SKILLS_CATALOG_ROOT  the catalog (pair leg only; the watched leg is always
#                             ~/.claude/catalog/Workflow-recipes unless --watched-json): default ~/.claude/catalog
# Example (bash):
#   export SYNC_SKILLS_CENTRAL_ROOT="$HOME/projects/central-tooling"
#   export SYNC_SKILLS_PUBLIC_ROOT="$HOME/projects/context-skills"
# The publish denylist and the sanction record live in <mirror>/../scripts/ (see below); start the
# denylist from sync-skills-denylist.example.txt, which ships beside this script.
DEFAULT_CENTRAL = Path(os.path.expanduser(os.environ.get("SYNC_SKILLS_CENTRAL_ROOT")
                                          or str(HOME / "projects" / "central-tooling")))
DEFAULT_LIVE = HOME / ".claude" / "skills"
DEFAULT_MIRROR = Path(os.path.expanduser(os.environ.get("SYNC_SKILLS_MIRROR_ROOT")
                                         or str(DEFAULT_CENTRAL / "claude-infra" / "skills")))
DEFAULT_PUBLIC_REPO = Path(os.path.expanduser(os.environ.get("SYNC_SKILLS_PUBLIC_ROOT")
                                              or str(HOME / "projects" / "context-skills")))
DEFAULT_PUBLIC = DEFAULT_PUBLIC_REPO / "skills"
# Data files anchor to the REPO scripts dir (same absolute path both machines), never
# __file__: the engine runs from two copies (repo + live ~/.claude), and a sibling-of-
# __file__ default gives each copy its own data file -- the live denylist was hand-seeded
# on one machine and silently ABSENT from bootstrap's *.py-only install, i.e. an inert gate on
# any other machine (found during G#36). One committed source of truth instead.
DEFAULT_DATA_DIR = DEFAULT_MIRROR.parent / "scripts"
DEFAULT_DENYLIST = DEFAULT_DATA_DIR / "sync-skills-denylist.txt"
DEFAULT_SANCTIONS = DEFAULT_DATA_DIR / "sync-skills-sanctions.json"
DEFAULT_BACKUP_KEEP = 5

# 2-way pairs outside the skills 3-way (G#33 corroboration 2026-07-05: the review-fleet
# catalog<->dev copy drifted 84 lines the same session the 3-way did).
DEFAULT_CATALOG = Path(os.environ.get("SYNC_SKILLS_CATALOG_ROOT") or (HOME / ".claude" / "catalog"))


def build_pairs(catalog_root=None, central_root=None,
                mirror_root=DEFAULT_MIRROR, public_root=DEFAULT_PUBLIC):
    cat_r = Path(catalog_root) if catalog_root is not None else Path(os.environ.get("SYNC_SKILLS_CATALOG_ROOT") or DEFAULT_CATALOG)
    cen_r = Path(central_root) if central_root is not None else Path(os.environ.get("SYNC_SKILLS_CENTRAL_ROOT") or DEFAULT_CENTRAL)
    return {
        "review-fleet": (
            cat_r / "Workflow-recipes" / "review-fleet.workflow.js",
            cen_r / "fable5-audit" / "review-fleet.workflow.js",
        ),
        "recall-index": (
            Path(public_root).parent / "recall-layer" / "tools" / "build-search-index.py",
            Path(mirror_root).parent / "recall-layer" / "tools" / "build-search-index.py",
        ),
    }


PAIRS = build_pairs()
PAIR_DIRECTIONS = {
    "catalog-to-dev": 0,
    "dev-to-catalog": 1,
    "public-to-mirror": 0,
    "mirror-to-public": 1,
}
PAIR_ROLE_NAMES = ("catalog", "dev")  # default pair roles; per-pair override in PAIR_ROLES_BY_NAME
PAIR_ROLES_BY_NAME = {
    "review-fleet": ("catalog", "dev"),
    "recall-index": ("public", "mirror"),
}


def pair_roles(pname):
    return PAIR_ROLES_BY_NAME.get(pname, PAIR_ROLE_NAMES)

# Single-copy artifacts (G#67): catalog paths the estate depends on that have NO twin --
# outside both the skills roster and PAIRS, so content parity is undefined and the ONLY
# propagation signal is git commit status. WATCHED holds directories, not files: the
# member set is enumerated live from disk on every report (a new recipe is watched the
# moment it exists -- never a hand-list that goes stale). grade-llm-judge.js stranded
# uncommitted for 3 days inside the 2026-07-09 incident precisely because it lives here;
# the G#48 gate caught that incident only via its pair-tracked sibling's dirt.
WATCHED = {
    "catalog-recipes": HOME / ".claude" / "catalog" / "Workflow-recipes",
}

# Harness roots OUTSIDE the 3-way roster (G#336). The estate has FOUR copies of a skill
# that Codex also loads -- live ~/.claude, the claude-infra mirror, the public
# context-skills copy, and ~/.agents/skills for the Codex harness -- but the roster
# defines only the first three, so the engine could never report the fourth. Measured
# 2026-07-26: sanction-packet.py sat 166 bytes behind under a clean CONTENT IN SYNC.
#
# These roots are ENUMERATED AND REPORTED, never policed: Codex copies are separately
# authored for some skills (codex-infra/global-AGENTS.md is explicitly never a blind
# Claude->Codex copy), so a blanket 4-way byte-identity rule is wrong for the general
# case. Measured on a laptop 2026-08-03 by this leg itself: 29 out-of-roster copies,
# of which 15 of the 23 name-shared ones DIFFER and 6 are ALT-ONLY (Codex represents slash
# commands as source-command-* skill dirs). Failing the exit code on divergence would
# therefore ship a gate that is red on arrival and gets disabled.
# What this leg fixes is the SILENT SCOPE -- the verdict may no longer read a bare
# "ALL IN SYNC" while a copy this roster does not cover exists. Fix shape (b) of G#336.
ALT_HARNESS_ROOTS = {
    "codex": HOME / ".agents" / "skills",
}

# Slash commands (G#299). The roster covered skills/ but not commands/, so the two
# PUBLISHED project-scan commands had no propagation check -- a green ALL IN SYNC was
# a scoped claim reading as an estate-wide one. Unlike skills, commands are NOT a
# uniform 3-way: measured on a laptop 2026-08-03, 9 live commands split into 2
# published (opportunity-scan, ultracode-scan) and 7 live+mirror-only, and the mirror
# is TWO dirs because the recall-layer ships its own commands. Each command's expected
# role set is therefore derived from where it actually exists, and the unpublished ones
# print NOT-PUBLISHED so the verdict's scope stays legible.
COMMAND_LIVE = HOME / ".claude" / "commands"
COMMAND_MIRRORS = (
    DEFAULT_MIRROR.parent / "commands",
    DEFAULT_MIRROR.parent / "recall-layer" / "commands",
)
COMMAND_PUBLIC = DEFAULT_PUBLIC_REPO / "project-scans" / "commands"

IGNORE_DIRS = {"__pycache__"}
IGNORE_SUFFIXES = (".pyc", ".bak")
ROLE_ORDER = ("live", "mirror", "public")


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def skill_manifest(root):
    """{relpath: sha256} for one skill dir copy; None if the dir is absent."""
    if not root.is_dir():
        return None
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for fn in filenames:
            if fn.endswith(IGNORE_SUFFIXES):
                continue
            p = Path(dirpath) / fn
            out[str(p.relative_to(root)).replace("\\", "/")] = sha256_file(p)
    return out


def newest_mtime(root):
    newest = 0.0
    if not root.is_dir():
        return newest
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for fn in filenames:
            if fn.endswith(IGNORE_SUFFIXES):
                continue
            try:
                m = (Path(dirpath) / fn).stat().st_mtime
            except OSError:
                continue
            if m > newest:
                newest = m
    return newest


# ---- repo-binding environment ---------------------------------------------------- #
# Every git call below runs `git -C <copy>` and trusts git to find the copy's OWN repo. The
# inherited environment can overrule that: a git hook -- or anything run from one -- exports
# GIT_DIR and GIT_INDEX_FILE (and, for a worktree, GIT_WORK_TREE), and each makes the call speak
# for ANOTHER repo or index whatever the copy's own `.git` says. repo_top's toplevel backstop
# caught some of it as UNKNOWN, but not a copy with no `.git` on its path, not a copy at its
# repo's ROOT (cwd == the leaked toplevel, so the backstop agrees), and not a leaked index (same
# toplevel, wrong index). So every git child runs with those variables DROPPED.
# The set is git's own -- `git rev-parse --local-env-vars`, what `git submodule` unsets before it
# enters another repo -- never only a hand-list, floored so a failed probe still drops the three a
# hook exports. ONE body, shared: git_child_env.py beside this file (installed flat beside it in
# ~/.claude/ too). No inline fallback: a missing sibling is an ImportError, never a silent second copy.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
from git_child_env import GIT_REPO_ENV_FLOOR, git_child_env, repo_env_vars  # noqa: E402,F401


def _git_run(repo_dir, *args, env=None):
    """(returncode, stdout) of a git command; None when git could not be run at all.
    The single subprocess site for the git helpers -- every one below post-processes this -- and
    so the single place a git HELPER drops the repo-binding environment (git_child_env): a GIT_DIR
    leaked by a hook can never make a status or log call answer for another repo. The other child
    that reaches git, destination_gate's validate.sh, runs under the same helper."""
    try:
        r = subprocess.run(["git", "-C", str(repo_dir)] + list(args), env=git_child_env(env),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        return r.returncode, r.stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return None


def _git_stdout(repo_dir, *args):
    """Raw stdout of a git command; None on any failure. git_out and git_lines differ
    ONLY in how they post-process this."""
    res = _git_run(repo_dir, *args)
    return None if res is None else res[1]


def git_out(repo_dir, *args):
    """Run a git command; return stdout text ('' on any failure). Callers test the
    OUTPUT, never the exit code (G#29: git path queries exit 0 with empty output)."""
    return (_git_stdout(repo_dir, *args) or "").strip()


def git_lines(repo_dir, *args):
    """stdout lines with leading whitespace INTACT. git_out .strip()s, which eats the
    leading status space of porcelain's FIRST line (' M path' -> 'M path') and silently
    misaligns any fixed-offset parse -- probe-confirmed on this machine 2026-07-09.
    NEVER for `git status`: it reads stdout alone, and a FAILING status prints nothing,
    which reads as "clean". Status goes through status_pending(), which checks rc."""
    return (_git_stdout(repo_dir, *args) or "").splitlines()


def manifest_ignores(rel):
    """True when the manifest would skip this path. git has no idea about the engine's
    ignore rules, so an untracked __pycache__/ or *.bak beside a skill would otherwise
    read as an 'uncommitted change' to a byte-identical copy."""
    parts = rel.replace("\\", "/").split("/")
    return any(p in IGNORE_DIRS for p in parts) or rel.endswith(IGNORE_SUFFIXES)


def porcelain_paths(lines):
    """Paths out of `git status --porcelain` entries ('XY <path>'; renames 'XY a -> b').
    An unparseable entry yields the raw line, which manifest_ignores() will not match --
    i.e. it counts as a real change. This gate fails toward FLAGGING, never toward silence."""
    for line in lines:
        if len(line) < 4 or line[2] != " ":
            yield line
            continue
        p = line[3:]
        if " -> " in p:            # rename/copy: the destination is the live path
            p = p.split(" -> ", 1)[1]
        yield p.strip('"')


class GitStatusFailed:
    """Propagation UNKNOWN: what a status reader returns when `git status` itself FAILED
    (corrupt index, bad repo, git crashing or missing). A failing status prints NOTHING to
    stdout, byte-identical to "nothing uncommitted" if stdout alone is read -- which is how
    the report once printed ALL IN SYNC over an uncommitted copy in a broken repo.

    Its own type on purpose: never [] (that IS "clean", the fail-open this replaces) and
    never a borrowed "dirty" (a broken repo is not an uncommitted edit, and committing would
    not clear it). Truthy on purpose: a consumer that forgets to test isinstance() BEFORE
    truthiness lands in its dirty branch and flags, rather than its clean branch and passes.

    repo_top() returns one too, one step EARLIER, when git cannot resolve the copy's OWN repo
    (see there); `why` then says what failed, since the status call never ran."""
    __slots__ = ("rc", "why")

    def __init__(self, rc, why=None):
        self.rc = rc    # None = git could not be run at all
        self.why = why  # None = the status call itself failed

    def rc_label(self):
        return "unavailable" if self.rc is None else str(self.rc)

    def label(self):
        lab = "rc=%s" % self.rc_label()
        return lab if self.why is None else "%s; %s" % (lab, self.why)

    def describe(self):
        return "git status failed (%s)" % self.label()

    def __repr__(self):
        return "GitStatusFailed(rc=%r, why=%r)" % (self.rc, self.why)


# The report's warning for a GitStatusFailed copy (all three report sites share it).
UNKNOWN_ADVICE = ("PROPAGATION UNKNOWN -- `git status` FAILED in: %s, so whether the copy is "
                  "committed cannot be assessed. It is NOT counted clean: repair the repo (run "
                  "`git status` there: corrupt index? corrupt HEAD? git not on PATH?), then re-report.")

# The report's warning for a mirror/public copy with NO git repo on its path (REPO-REQUIRED ROLES).
# It names the remedy, never the opt-out: the cheapest way to clear the red must not be the bypass.
UNVERSIONED_ADVICE = ("PROPAGATION UNKNOWN -- no git repo on the path of: %s. The mirror and public roles "
                      "are repo-backed by design, so this is a deleted .git or a root pointed at a plain "
                      "copy, not 'nothing to commit': whether the copy is committed cannot be assessed and "
                      "it is NOT counted clean. Point the root at the real checkout (or restore its .git), "
                      "then re-report.")


def status_pending(top, *args):
    """THE status reader: run `git <args>` (a `status --porcelain` call) in repo `top` and
    return the non-ignored paths it lists, or GitStatusFailed when the call did not succeed.
    dirty_paths (the report) and committed_clean (the RECENT-WRITE exemption) both funnel
    through here, so the rc check exists ONCE: the report's reader once read stdout alone
    while committed_clean beside it already checked rc. Each caller keeps its own flags --
    both pass --no-optional-locks (a read-only probe must never take the index lock in a
    checkout other sessions commit to); committed_clean adds --ignored.
    stdout is split RAW, never stripped (see git_lines for why)."""
    res = _git_run(top, *args)
    if res is None or res[0] != 0:
        return GitStatusFailed(None if res is None else res[0])
    return [p for p in porcelain_paths(res[1].splitlines()) if not manifest_ignores(p)]


def own_repo_root(start):
    """The nearest directory at or above `start` holding a `.git` entry (a directory, or a
    worktree's / submodule's gitfile): where the FILESYSTEM says the copy's own repo is,
    whether or not git can still read it. None when no ancestor holds one."""
    p = Path(os.path.abspath(start))
    for d in (p, *p.parents):
        if os.path.lexists(d / ".git"):
            return d
    return None


def _same_dir(a, b):
    return os.path.normcase(os.path.realpath(str(a))) == os.path.normcase(os.path.realpath(str(b)))


def repo_top(path):
    """THE repo resolver: the report's reader (dirty_paths, git_advice) and the RECENT-WRITE
    exemption (committed_clean) all funnel through here. Returns the toplevel of the copy's
    OWN repo; None ONLY when the copy is genuinely outside any repo (no `.git` on its path) --
    whether that is acceptable is the CALLER's question: the report treats None for the mirror
    and public roles, which are repo-backed by design, as PROPAGATION UNKNOWN (see
    --allow-unversioned-roots); else GitStatusFailed -- propagation UNKNOWN, never "outside any repo":
      - git could not be run (missing from PATH): rc unavailable.
      - git does not recognise the copy's own repo (corrupt HEAD, unreadable `.git`): an empty
        `rev-parse` once read as "no repo", so the copy was skipped at exit 0.
      - git resolved a DIFFERENT repo: discovery walks past a `.git` it cannot read, so a
        broken NESTED repo once resolved to the ENCLOSING repo, whose status then answered
        for the copy (clean, when it ignores the nested dir). GIT_CEILING_DIRECTORIES at the
        own repo's parent stops that walk, so git itself fails and its own rc is reported;
        the toplevel comparison is the backstop for anything the ceiling does not cover: the
        copy's own repo configured (core.worktree) to treat another directory as its worktree.
        (A GIT_DIR leaked into the environment by a hook ignores ceilings altogether; _git_run
        drops it, and the other repo-binding variables, before git ever sees them.)"""
    base = path if path.is_dir() else path.parent
    while not base.is_dir() and base.parent != base:
        base = base.parent
    marker = own_repo_root(base)
    env = None
    if marker is not None:
        ceiling = os.path.dirname(os.path.realpath(str(marker)))
        if ceiling != os.path.realpath(str(marker)):
            env = dict(os.environ, GIT_CEILING_DIRECTORIES=ceiling)
    res = _git_run(base, "rev-parse", "--show-toplevel", env=env)
    if res is None:
        return GitStatusFailed(None)   # git could not be run at all: never "outside any repo"
    top = res[1].strip() if res[0] == 0 else ""
    if marker is None:
        return top or None
    if not top:
        return GitStatusFailed(res[0], "git does not recognise the repo at %s" % marker.as_posix())
    if not _same_dir(top, marker):
        return GitStatusFailed(res[0], "git resolved %s, not the copy's own repo at %s"
                               % (top, marker.as_posix()))
    return top


def _repo_dirty(copy_dir):
    """(top, dirty) -- dirty as dirty_paths returns it; top threaded to git_advice so the
    repo is resolved ONCE per copy, never re-derived."""
    top = repo_top(copy_dir)
    if top is None or isinstance(top, GitStatusFailed):
        return None, top
    rel = str(copy_dir.resolve()).replace("\\", "/")
    return top, status_pending(top, "--no-optional-locks", "status", "--porcelain", "--untracked-files=all", "--", rel)


def dirty_paths(copy_dir):
    """Non-ignored dirty paths (tracked changes, staged, untracked files) under copy_dir;
    None when copy_dir is outside any git repo; GitStatusFailed when git cannot answer for
    the copy's own repo (see repo_top) or `git status` over it failed -- propagation
    UNKNOWN, which every consumer reports as such, never as clean. `-uall` expands untracked
    DIRECTORIES to files so manifest_ignores() can see them (default -u collapses them to
    'dir/', which no ignore rule matches)."""
    return _repo_dirty(copy_dir)[1]


def git_advice(copy_dir):
    """(dirty, last_commit) for the repo containing copy_dir; (None, None) outside git.
    dirty = the copy has working-tree changes git would carry, restricted to files the
    manifest itself tracks (see dirty_paths) -- or a GitStatusFailed when `git status`
    failed, which is truthy: test isinstance() BEFORE truthiness.
    last_commit is computed lazily -- only a dirty copy spawns the git-log subprocess."""
    top, paths = _repo_dirty(copy_dir)
    if paths is None:
        return None, None
    if isinstance(paths, GitStatusFailed):
        return paths, None
    if not paths:
        return False, None
    rel = str(copy_dir.resolve()).replace("\\", "/")
    return True, git_out(top, "log", "-1", "--format=%h %ad", "--date=short", "--", rel) or "never committed"


# ---- RECENT-WRITE exemption ---------------------------------------------------- #
# A fresh mtime is the guard's proxy for "a concurrent session may be mid-edit". But a
# COMMITTED rewrite -- the session's own `git merge --ff-only` of a build, or a pull --
# also freshens every file, so the standard build-then-propagate apply was refused every
# time and had to be forced (measured 2026-09-30 on a laptop, 2026-10-06 on a desktop).
# A guard that must be forced on every normal run trains the operator to force it, which
# removes its protection for the real concurrent case. The sharper signal: a mid-edit
# leaves an UNCOMMITTED change behind; a committed rewrite leaves none.

def committed_clean(copy_path):
    """(clean, why). clean is True ONLY when copy_path sits in a git repo, `git status`
    over it SUCCEEDS, and it reports nothing: no modified, staged, untracked, or
    git-ignored file. Every doubt -- no repo, git missing, git failing -- is False, so
    the guard fails CLOSED.

    Ignored files: engine-ignored noise (__pycache__/, *.pyc, *.bak) never counts -- the
    manifest neither propagates it nor counts it toward the mtime. A GIT-ignored file the
    manifest WOULD propagate counts as uncommitted (hence --ignored): HEAD cannot vouch
    for it, and plain `git status` would not list it at all."""
    top = repo_top(copy_path)   # the same resolver as the report: its own repo, or doubt
    if isinstance(top, GitStatusFailed):
        return False, "%s, so the copy cannot be shown committed" % top.describe()
    if not top:
        return False, "not inside a git repo, so a recent write cannot be shown committed"
    rel = str(copy_path.resolve()).replace("\\", "/")
    # --no-optional-locks: a read-only probe must never take the index lock in a checkout
    # that other sessions may be committing to.
    pending = status_pending(top, "--no-optional-locks", "status", "--porcelain",
                             "--untracked-files=all", "--ignored", "--", rel)
    if isinstance(pending, GitStatusFailed):
        # status_pending checks rc, not just the output: a failing status (corrupt index,
        # bad repo) prints NOTHING to stdout -- byte-identical to "clean" if stdout alone is read.
        return False, "%s, so the copy cannot be shown committed" % pending.describe()
    if pending:
        shown = ", ".join(pending[:3]) + (" (+%d more)" % (len(pending) - 3) if len(pending) > 3 else "")
        return False, "uncommitted: %s" % shown
    return True, "matches HEAD"


def copy_mtime(p):
    """Newest mtime of a copy: a skill DIR (newest_mtime) or a single FILE (pair copy)."""
    if p.is_dir():
        return newest_mtime(p)
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def recent_write_verdict(role, path, recent_minutes, mtime=None):
    """THE shared RECENT-WRITE predicate -- every site that applies the guard calls this
    (skill --apply, pair --apply-pair, and the report's RECENT-WRITE warning), so the
    exemption can never hold at one site and not another.

    Returns (state, age_min, why): state is "old" (outside the window), "exempt" (recent
    but committed-clean -- nothing mid-edit), or "block". live is never exempt: it is not
    a repo, has no commit record, and keeps today's behaviour exactly."""
    age = age_minutes(copy_mtime(path) if mtime is None else mtime)
    if age >= recent_minutes:
        return "old", age, None
    if role == "live":
        return "block", age, "live copy has no git record"
    clean, why = committed_clean(path)
    return ("exempt" if clean else "block"), age, why


def recent_write_note(label, age):
    return ("note: %s written %dmin ago but matches HEAD (committed, nothing mid-edit) -- "
            "RECENT-WRITE not applied" % (label, int(age)))


def load_denylist(path):
    pats = []
    if not Path(path).is_file():
        return pats
    for i, line in enumerate(open(path, encoding="utf-8"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            pats.append((line, re.compile(line, re.IGNORECASE)))
        except re.error as e:
            print("denylist line %d unusable (%s): %s" % (i, e, line), file=sys.stderr)
    return pats


def text_views(p):
    """Decoded views of a file for denylist matching. Scan-by-EXCLUSION (fleet finding
    2026-07-05): every non-ignored file gets scanned -- an allowlist of 'text' suffixes
    let codenames ship in .csv/.toml/extensionless files. When in doubt, scan MORE
    views, never pick one: the gate only needs a codename visible in at least one
    decoding (skeptical re-check 2026-07-05: a single-heuristic branch left truncated
    UTF-16, low-NUL CJK UTF-16, and BE-no-BOM bodies unscanned). Any NUL-bearing or
    BOM'd file gets BOTH utf-16-le and utf-16-be permissive views -- an ASCII codename
    encoded as UTF-16 always carries NUL high bytes, so it is always routed here and
    always visible in one of the two orders; NUL-free files get the utf-8 view.
    Binary garbage decodes to mojibake that cannot spell an interleaved codename by
    chance, so scanning it costs nothing but false-negative-proofs the branch."""
    try:
        raw = open(p, "rb").read()
    except OSError:
        return []
    if b"\x00" in raw or raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        body = raw[2:] if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw
        if len(body) % 2:
            body = body[:-1]  # truncated tail: still scan the decodable prefix
        return [body.decode("utf-16-le", errors="replace"),
                body.decode("utf-16-be", errors="replace")]
    return [raw.decode("utf-8", errors="replace")]


def file_denylist_hits(path, patterns):
    """[(relpath, lineno, pattern, evidence)] over one standalone pair file."""
    hits = []
    p = Path(path)
    if not p.is_file() or not patterns:
        return hits
    for raw_pat, rx in patterns:
        if rx.search(p.name):
            hits.append((p.name, 0, raw_pat, "(file name)"))
    for view in text_views(p):
        for n, line in enumerate(view.splitlines(), 1):
            for raw_pat, rx in patterns:
                if rx.search(line):
                    hits.append((p.name, n, raw_pat, line.strip()[:100]))
    return hits


def denylist_hits(root, patterns):
    """[(relpath, lineno, pattern, evidence)] over one skill copy. Scans BOTH file
    contents (every decodable file, see text_views) AND path components -- a codename
    that appears only in a file/dir NAME is a leak too (gate finding 2026-07-05).
    lineno 0 = the hit is in the name, not a content line."""
    hits = []
    if not root.is_dir() or not patterns:
        return hits
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for d in dirnames:
            rel = str((Path(dirpath) / d).relative_to(root)).replace("\\", "/")
            for raw_pat, rx in patterns:
                if rx.search(rel):
                    hits.append((rel + "/", 0, raw_pat, "(directory name)"))
        for fn in filenames:
            if fn.endswith(IGNORE_SUFFIXES):
                continue
            p = Path(dirpath) / fn
            rel = str(p.relative_to(root)).replace("\\", "/")
            for raw_pat, rx in patterns:
                if rx.search(rel):
                    hits.append((rel, 0, raw_pat, "(file name)"))
            for view in text_views(p):
                for n, line in enumerate(view.splitlines(), 1):
                    for raw_pat, rx in patterns:
                        if rx.search(line):
                            hits.append((rel, n, raw_pat, line.strip()[:100]))
    return hits


def classify(mans):
    """Neutral pairwise state; content alone cannot prove direction."""
    live, mirror, public = (mans.get(r) for r in ROLE_ORDER)
    missing = [r for r in ROLE_ORDER if mans.get(r) is None]
    if missing:
        return "MISSING(%s)" % ",".join(missing), False
    lm, lp, mp = live == mirror, live == public, mirror == public
    if lm and lp:
        return "IN-SYNC", True
    if lp and not lm:
        return "live=public, mirror differs", False
    if lm and not lp:
        return "live=mirror, public differs", False
    if mp and not lm:
        return "mirror=public, live differs", False
    return "THREE-WAY DIVERGED", False


def alt_harness_survey(alt_roots, live_root, only=None):
    """G#336: enumerate every skill copy living under a harness root outside the roster.

    Returns [(harness, name, state)] where state is MATCHES-ROSTER / DIFFERS / ALT-ONLY.
    Members are enumerated live from disk on every run -- never a hand-list, which is the
    same denominator bug this leg exists to close (G#42: enumerate ground truth).
    """
    rows = []
    for harness, root in sorted(alt_roots.items()):
        if not root.is_dir():
            continue
        for d in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
            name = d.name
            if only and name != only:
                continue
            alt_man = skill_manifest(d)
            live_man = skill_manifest(live_root / name)
            if live_man is None:
                state = "ALT-ONLY"
            elif manifest_digest(alt_man) == manifest_digest(live_man):
                state = "MATCHES-ROSTER"
            else:
                state = "DIFFERS"
            rows.append((harness, name, state))
    return rows


def command_key(fname):
    """Sanctions-file key for a command, namespaced so it can never collide with a skill."""
    return "command:%s" % fname


def command_survey(live_root, mirror_roots, public_root, only=None, sanctions=None):
    """G#299: 3-way state per slash command, with a per-command role set.

    A command's expected roles are derived from where it exists, because the set is
    genuinely non-uniform: only published commands have a public copy. Absence from the
    MIRROR is always drift (an unmirrored live command never reaches the other machine);
    absence from PUBLIC is reported as NOT-PUBLISHED, not as drift.
    """
    def find_mirror(fname):
        for m in mirror_roots:
            if (m / fname).is_file():
                return m / fname
        return None

    names = set()
    if live_root.is_dir():
        names |= {p.name for p in live_root.iterdir() if p.is_file() and p.suffix == ".md"}
    for m in mirror_roots:
        if m.is_dir():
            names |= {p.name for p in m.iterdir() if p.is_file() and p.suffix == ".md"}
    if public_root.is_dir():
        names |= {p.name for p in public_root.iterdir() if p.is_file() and p.suffix == ".md"}

    rows = []
    for fname in sorted(names):
        if only and fname != only and Path(fname).stem != only:
            continue
        lp = live_root / fname
        mp = find_mirror(fname)
        pp = public_root / fname
        live_h = sha256_file(lp) if lp.is_file() else None
        mir_h = sha256_file(mp) if mp else None
        pub_h = sha256_file(pp) if pp.is_file() else None
        published = pub_h is not None
        if live_h is None or mir_h is None:
            missing = [r for r, h in (("live", live_h), ("mirror", mir_h)) if h is None]
            rows.append((fname, "MISSING(%s)" % ",".join(missing), False, published))
            continue
        rec = (sanctions or {}).get(command_key(fname))
        rec_current = isinstance(rec, dict) and rec.get("mirror") == mir_h and rec.get("public") == pub_h
        if live_h != mir_h:
            # A record is taken only when live == mirror, so a sanctioned command whose MIRROR
            # moved while live kept the adjudicated copy lands HERE, never in the STALE row
            # below -- the very state a "copy live over the mirror" reflex reverts. A STALE
            # record therefore annotates this row too, with the remedy for the copy that moved.
            state = "live/mirror DIVERGED"
            if published and isinstance(rec, dict) and not rec_current:
                state += stale_note(rec, stale_remedy(stale_direction(rec, live_h, mir_h, pub_h),
                                                      fname, lp, mp, "command"))
            rows.append((fname, state, False, published))
            continue
        if not published:
            rows.append((fname, "IN-SYNC (NOT-PUBLISHED: live=mirror only)", True, False))
            continue
        if live_h == pub_h:
            rows.append((fname, "IN-SYNC", True, True))
            continue
        # A published command's public copy differs from live+mirror. For the project-scan
        # commands that is the NORMAL steady state, not drift: the public copies are
        # deliberately generalized (personal paths, model names, and the G# docket scheme
        # are stripped before publish). Without this branch the leg would flag them on every
        # run forever -- a permanently-red gate gets disabled, which is the same failure the
        # G#336 leg was designed around. Same adjudicate-once-on-the-record mechanism the
        # skills roster already uses, keyed under a "command:" namespace.
        if rec_current:
            rows.append((fname, "SANCTIONED-DIVERGENT (adjudicated %s: %s)"
                         % (rec.get("date", "?"), rec.get("reason", "")), True, True))
        elif isinstance(rec, dict):
            rows.append((fname, "live=mirror, public differs" + stale_note(
                rec, stale_remedy(stale_direction(rec, live_h, mir_h, pub_h), fname, lp, mp, "command")),
                False, True))
        else:
            rows.append((fname, "live=mirror, public differs", False, True))
    return rows


def manifest_digest(man):
    """Stable digest of one copy's whole manifest; None for an absent copy."""
    if man is None:
        return None
    h = hashlib.sha256()
    for rel in sorted(man):
        h.update(("%s:%s\n" % (rel, man[rel])).encode("utf-8"))
    return h.hexdigest()


def load_sanctions(path):
    """Sanctioned-divergence records (G#36): {skill: {mirror,public,reason,date}}.
    A missing file is normal (no sanctions yet); a corrupt file degrades to empty
    with a loud warning -- the record only SUPPRESSES flags, so losing it fails
    safe (drift re-flags, adjudication is re-paid, nothing leaks)."""
    p = Path(path)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level is not an object")
        # Valid JSON can still carry non-object record values ({"skill": "x"}) -- passing
        # one through would AttributeError later and abort the report BEFORE the standing
        # public leak-scan runs (fleet HIGH finding 2026-07-05). Drop, warn, fail safe.
        bad = sorted(k for k, v in data.items() if not isinstance(v, dict))
        if bad:
            print("WARNING: sanctions file %s has non-object record(s) -- dropped (drift re-flags): %s" % (path, ", ".join(bad)))
        return {k: v for k, v in data.items() if isinstance(v, dict)}
    except (ValueError, OSError) as e:
        print("WARNING: sanctions file unreadable (%s) -- treating as empty: %s" % (e, path))
        return {}


def save_sanctions(path, data):
    # newline="" is load-bearing (G#87): Path.write_text is a TEXT-mode write, so on
    # Windows every \n becomes \r\n. This file is committed AND this script is the
    # estate's propagation gate, so a CRLF'd record rides out to every mirror.
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="")


def load_pairs(path):
    """Override the PAIRS table from JSON {name: [pathA, pathB]} (A=catalog, B=dev).
    PAIRS' real entries are absolute machine constants, so without this seam the pair
    leg -- the exact site of the 2026-07-09 parity-but-uncommitted strand -- could not
    be exercised by the test suite at all. Also lets a machine with a different
    catalog/dev layout retarget the table without editing the engine."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        sys.exit("--pairs-json unreadable (%s): %s" % (e, path))
    if not isinstance(data, dict):
        sys.exit("--pairs-json must be an object {name: [pathA, pathB]}: %s" % path)
    out = {}
    for name, pair in data.items():
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2
                and all(isinstance(x, str) for x in pair)):
            sys.exit("--pairs-json: %r must map to a 2-element [pathA, pathB] list of strings" % name)
        out[name] = (Path(pair[0]), Path(pair[1]))
    return out


def load_watched(path):
    """Override the WATCHED table from JSON {name: dirPath}. Same test-seam rationale as
    load_pairs -- the real entries are absolute machine constants."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        sys.exit("--watched-json unreadable (%s): %s" % (e, path))
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        sys.exit("--watched-json must be an object {name: dirPath}: %s" % path)
    return {k: Path(v) for k, v in data.items()}


def sanction_state(rec, mans):
    """'current' if the recorded mirror+public digest pair matches the copies NOW,
    'stale' if either side changed since adjudication, None without a record."""
    if not rec or not isinstance(rec, dict):  # belt-and-braces beside load_sanctions' filter
        return None
    return "current" if (rec.get("mirror") == manifest_digest(mans.get("mirror"))
                         and rec.get("public") == manifest_digest(mans.get("public"))) else "stale"


# ---- a STALE record: WHICH copy moved? ---------------------------------------- #
# A STALE record used to get ONE remedy whatever moved -- "--direction live-to-mirror, then
# --sanction". The common real case is the opposite one: a build or a pull lands a change in
# the MIRROR while live still holds the old copy, so following that remedy copied the stale
# live bytes over the new mirror and the --sanction after it recorded the revert (bit 3 times
# on 2026-10-08, five skills).
#
# The discriminator: both sanction kinds are recorded ONLY in the shape live == mirror
# (--sanction and --sanction-command refuse any other), so the recorded MIRROR digest is also
# the digest LIVE had at adjudication. Against it:
#   mirror-newer      : mirror != recorded AND live == recorded -- live is the old copy.
#   public-pending    : live == mirror != recorded AND public == the recorded PUBLIC digest -- live
#                       and the mirror moved TOGETHER while public still holds the adjudicated copy.
#                       That is the state right after the mirror-newer remedy's own first step
#                       (--install-skills) and right after a live-to-mirror apply. Re-syncing the
#                       mirror from live is a no-op here, and a re-sanction straight after it records
#                       a public copy that LACKS the change: a silent propagation loss stamped as
#                       adjudicated. The remedy is the public step, never live-to-mirror.
#   public-also-moved : live == mirror != recorded AND public != the recorded PUBLIC digest -- live
#                       and the mirror moved TOGETHER and public has ALSO moved off its adjudicated
#                       copy (public was already edited by hand; seen 2026-10-12). Re-syncing the
#                       mirror from live is a no-op here too, so naming it first is a step that
#                       changes nothing. What is open is whether public now CARRIES the change, which
#                       content alone cannot say (public is deliberately not byte-identical). The
#                       remedy is check public, run its gate, then re-sanction -- never live-to-mirror
#                       and never a cp of live over the mirror. If public moved all the way to live
#                       (all three equal), the record is obsolete and --sanction refuses that shape,
#                       so the same remedy names --unsanction for it. (Until 2026-10-15 this state
#                       read live-newer and printed exactly that no-op step first.)
#   public-only-moved : live == mirror == recorded AND public != the recorded PUBLIC digest -- ONLY public
#                       moved (it was edited by hand after the sanction; measured 2026-10-16). Nothing came
#                       from live, so re-syncing the mirror from live copies nothing (live already equals
#                       the mirror) and naming it first is the same no-op step as above. What is open is
#                       whether public's OWN edit is intended and keeps its generalization, which content
#                       alone cannot say. The remedy is check that edit, run its gate, then re-sanction --
#                       never live-to-mirror and never a cp of live over the mirror; --unsanction instead if
#                       public moved back to live (all three equal: --sanction refuses that shape). (Until
#                       2026-10-22 this state read live-newer and printed that no-op step first.)
#   live-newer        : mirror == recorded AND live moved (live != mirror; public may have moved too), so
#                       copying live over the mirror can overwrite nothing newer and does carry live's
#                       change -- the live-to-mirror remedy stays right. A CURRENT record (live == mirror
#                       == recorded AND public == the recorded public digest) answers live-newer too, which
#                       live_to_mirror_next() relies on; it is never STALE, so no report row shows it.
#   unknown           : live, mirror and the recorded copy all differ, a copy is absent, or the
#                       record has no mirror digest -- content alone cannot say which side is newer.
# A record holds ONE combined digest per side (manifest_digest of a skill dir; sha256 of a
# command file), so this is decided per copy, never per file. The digests are compared as
# opaque strings, which is what lets skills and commands share this one function.
# Every answer has its own branch in stale_remedy(); an answer without one raises there.
# --apply --direction live-to-mirror reads the same answer BEFORE it copies, and refuses the ones in
# LIVE_TO_MIRROR_REFUSED below (the STALE-MIRROR guard in the apply path).
STALE_MIRROR_NEWER = "mirror-newer"
STALE_PUBLIC_PENDING = "public-pending"
STALE_PUBLIC_ALSO_MOVED = "public-also-moved"
STALE_PUBLIC_ONLY_MOVED = "public-only-moved"
STALE_LIVE_NEWER = "live-newer"
STALE_UNKNOWN = "unknown"

# The answers in which a live-to-mirror apply REFUSES: the mirror moved off the adjudicated copy while
# live does not equal it, so copying live over the mirror can destroy newer mirror bytes --
# mirror-newer (it would: live is the adjudicated copy) and unknown (content cannot rule it out; a
# MISSING mirror is a mirror that moved by going away, and copying live would undo that). Every other
# answer is safe to copy in: live-newer has the mirror AT the adjudicated copy (a CURRENT record answers
# it too), and public-pending / public-also-moved / public-only-moved have live == mirror already, so the
# copy changes no content and the success screen names the step that state needs.
LIVE_TO_MIRROR_REFUSED = (STALE_MIRROR_NEWER, STALE_UNKNOWN)


def stale_direction(rec, live_d, mirror_d, public_d):
    """Which copy moved since a STALE record was adjudicated (rule in the comment above).
    Arguments are the CURRENT digests of each copy in the record's own digest kind (None for
    an absent copy). Meant for a STALE record: on a current one it answers live-newer, which
    live_to_mirror_next() relies on (a current record there names no public step) --
    public-only-moved needs public OFF its recorded digest, so a current record never reaches it."""
    recorded = rec.get("mirror") if isinstance(rec, dict) else None
    if not recorded or live_d is None or mirror_d is None or public_d is None:
        return STALE_UNKNOWN
    if mirror_d != recorded and live_d == recorded:
        return STALE_MIRROR_NEWER
    if live_d == mirror_d and mirror_d != recorded:
        # Live and the mirror moved TOGETHER. Whether public moved too decides between the two
        # answers; neither one names live-to-mirror, which changes nothing in this shape.
        if public_d != rec.get("public"):
            return STALE_PUBLIC_ALSO_MOVED
        return STALE_PUBLIC_PENDING
    if mirror_d == recorded:
        if live_d == mirror_d and public_d != rec.get("public"):
            # ONLY public moved (live == mirror == recorded): live-to-mirror copies nothing here.
            return STALE_PUBLIC_ONLY_MOVED
        return STALE_LIVE_NEWER
    return STALE_UNKNOWN


def _posix(p):
    """A path rendered for a command line any shell here can run (git-bash eats backslashes)."""
    return Path(p).as_posix()


def stale_remedy(direction, name, live_copy, mirror_copy, context):
    """The remedy for a STALE record, picked by stale_direction(). One wording per context, so
    no site names a step it does not have:
      "apply"   -- the --apply refusal (the operator already typed --apply --skill NAME);
      "report"  -- the report's skill row;
      "command" -- the commands leg, which has NO --apply path: every step is by hand
                   (and bootstrap --install-skills touches skills only).
    The live-newer text at the "apply" site is that refusal's pre-existing text, byte for byte."""
    gate = "run the destination gate (bash %s in the public repo)" % DESTINATION_GATE_NAME
    behind = "The MIRROR moved since adjudication and live still holds the adjudicated copy, so live is BEHIND"
    # ONE wording for the step that carries a change into public, shared by the mirror-newer and
    # public-pending remedies (and the live-to-mirror success message), so they can never drift apart.
    together = "Live and the mirror moved TOGETHER since adjudication (live == mirror)"
    pending = ("%s while public still holds the adjudicated copy, so the change has NOT reached public -- "
               "re-syncing the mirror from live changes nothing here, and a re-sanction straight away would "
               "record a public copy that lacks the change. Re-adjudicate: " % together)
    also_moved = ("%s and the public copy has ALSO moved off its adjudicated copy -- re-syncing the mirror "
                  "from live changes nothing here, and whether public now carries the change is what is "
                  "left to settle. Re-adjudicate: " % together)
    personal_only = " (If the change must NOT reach public, say so in that --reason.)"
    # public-also-moved: public was edited after adjudication, so the step is to READ it, not to
    # edit it again; it ends in the same gate and re-sanction as the public step.
    check_lead = ("check the public copy carries the change (and still carries its intended "
                  "generalization) -- edit it by hand if it does not, ")
    # public-only-moved: live == mirror == the adjudicated copy, so there is no change from live to
    # carry -- the one edit since adjudication is public's OWN. Read THAT edit; same gate and
    # re-sanction after it.
    public_only = ("Only the PUBLIC copy moved since adjudication (live == mirror == the adjudicated copy) -- "
                   "there is nothing to re-sync from live, and whether public's own edit is intended is what "
                   "is left to settle. Re-adjudicate: ")
    edit_lead = ("check the public copy's own edit is intended (and that public still carries its intended "
                 "generalization) -- fix it by hand if not, ")
    if context == "command":
        resanction = '--sanction-command %s --reason "..."' % Path(name).stem
        finish = "%s, then %s (commands have no --apply path)." % (gate, resanction)
        public_step = "apply the same change to the public copy by hand, " + finish
        check_public = check_lead + finish
        unsanction = "--unsanction-command %s" % Path(name).name
        mirror_steps = ('reseed live from the mirror (cp "%s" "%s"), %s'
                        % (_posix(mirror_copy), _posix(live_copy), public_step))
        mirror_newer = "%s: %s" % (behind, mirror_steps)
        live_newer = ('The mirror has not moved past live: if live differs from the mirror, copy live over it '
                      '(cp "%s" "%s"); make the public copy carry the intended generalization by hand, %s, '
                      "then %s (commands have no --apply path)."
                      % (_posix(live_copy), _posix(mirror_copy), gate, resanction))
        unknown_live_newer = live_newer   # already a hand copy: commands have no --apply path to refuse
        check = 'git -C "%s" show HEAD~1:./%s' % (_posix(Path(mirror_copy).parent), Path(mirror_copy).name)
    else:
        resanction = '--sanction %s --reason "..."' % name
        finish = "%s, then %s." % (gate, resanction)
        public_step = "apply the same change to the public copy by hand, " + finish
        check_public = check_lead + finish
        unsanction = "--unsanction %s" % name
        mirror_steps = ("run the central checkout's bootstrap script with --install-skills (reseeds live from "
                        "the mirror, backs live up first, never touches public), %s" % public_step)
        mirror_newer = ("%s -- do not re-sync the mirror from live (that copies the old bytes over the new "
                        "mirror, and a --sanction after it records the revert). Re-adjudicate: %s"
                        % (behind, mirror_steps))
        l2m = ("--direction live-to-mirror" if context == "apply"
               else "--apply --skill %s --direction live-to-mirror" % name)
        live_newer = ("Re-adjudicate first: %s to re-sync the mirror while HOLDING public, then --sanction %s "
                      "(or --unsanction to re-unify)." % (l2m, name))
        # The unknown answer's live-is-newer step cannot be live_newer's --direction live-to-mirror: that
        # apply REFUSES in the unknown state (content cannot rule out a newer mirror), so naming it there
        # was a step that cannot run. Once the check by hand says live is newer, the copy is by hand too;
        # with the mirror committed first, its git diff afterwards shows exactly what live replaced.
        unknown_live_newer = ('with the mirror committed, replace it with live by hand (rm -r "%s" && cp -r "%s" '
                              '"%s"; the mirror\'s git diff then shows what live replaced), then %s'
                              % (_posix(mirror_copy), _posix(live_copy), _posix(mirror_copy), public_step))
        check = 'git -C "%s" show HEAD~1:./%s/SKILL.md' % (_posix(Path(mirror_copy).parent), name)
    check_edit = edit_lead + finish
    # Public may have moved all the way to live: then the record is obsolete, not stale, and
    # --sanction refuses that shape -- both public-moved remedies name the step that answers there.
    reunified = " If public now EQUALS live, the copies are re-unified: %s instead." % unsanction
    if direction == STALE_MIRROR_NEWER:
        return mirror_newer
    if direction == STALE_PUBLIC_PENDING:
        return pending + public_step + personal_only
    if direction == STALE_PUBLIC_ALSO_MOVED:
        # No live-to-mirror step and no cp of live over the mirror: live == mirror already.
        return (also_moved + check_public + personal_only + reunified)
    if direction == STALE_PUBLIC_ONLY_MOVED:
        # No live-to-mirror step and no cp of live over the mirror: live == mirror == the record,
        # so either would copy nothing; and no "change" to carry, so no --reason caveat about one.
        return public_only + check_edit + reunified
    if direction == STALE_LIVE_NEWER:
        return live_newer
    if direction != STALE_UNKNOWN:
        # A new stale_direction answer gets its own remedy above, never another answer's text
        # (public-pending fell through to the live-newer text until 2026-10-12,
        # public-also-moved was folded into live-newer until 2026-10-15, and public-only-moved
        # until 2026-10-22).
        raise ValueError("stale_remedy: unhandled stale direction %r" % (direction,))
    # Both remedies, and the one check that tells them apart. Neither is safe blind here: the
    # mirror DID move, so copying live over it is right only if that move came from live itself --
    # which is why the live-to-mirror apply refuses this answer and the live-is-newer step is by hand.
    return ("Which copy is newer cannot be told from content (live, mirror and the adjudicated copy all "
            "differ, or a copy is missing). Check: does live equal the mirror's PREVIOUS committed copy -- "
            "`%s` (or whichever file / commit changed)? If YES, the mirror is newer and live is behind -- do "
            "not re-sync the mirror from live; instead: %s If NO and the mirror's latest change came from "
            "live, live is newer: %s Otherwise both sides changed: merge by hand first, then %s."
            % (check, mirror_steps, unknown_live_newer, resanction))


def live_to_mirror_next(rec, mans, name, live_copy, mirror_copy):
    """The next step the --apply ... live-to-mirror SUCCESS screen names. After that apply live ==
    mirror, so the post-apply copies are read exactly as the report reads them (stale_direction),
    and the text IS stale_remedy's -- the success screen and the report row after it cannot drift:
      public-pending    : public still holds the adjudicated copy -- the public step;
      public-also-moved : public was already edited -- check that it carries the change;
      public-only-moved : the apply carried nothing past the record, but public was edited after
                          it -- check public's own edit.
    Either way the gate and the --sanction follow. Any other answer is live-newer (a CURRENT
    record: the mirror is back AT the recorded copy and so is public, so the apply carried no
    change past it and public has nothing to take) or unknown (no usable record digest, or a copy
    is absent): re-record or re-unify. (The apply refuses an unknown or mirror-newer PRE-apply state,
    so the unknown case here is defensive.)"""
    sdir = stale_direction(rec, *(manifest_digest(mans.get(r)) for r in ROLE_ORDER))
    if sdir == STALE_PUBLIC_PENDING:
        return ("%s  (Or --unsanction to re-unify with public.)"
                % stale_remedy(sdir, name, live_copy, mirror_copy, "apply"))
    if sdir in (STALE_PUBLIC_ALSO_MOVED, STALE_PUBLIC_ONLY_MOVED):   # each remedy names its own --unsanction case
        return stale_remedy(sdir, name, live_copy, mirror_copy, "apply")
    return '--sanction %s --reason "..."   (or --unsanction to re-unify with public)' % name


def stale_note(rec, remedy):
    """The bracketed STALE tag both report legs append (skills and commands)."""
    return ("   [sanction STALE -- recorded %s; content changed since adjudication. %s]"
            % (rec.get("date", "?"), remedy))


# ---- writing a copy: rename-or-leave, never in place ----
# WHY: bash does not load a script whole; it reads it by byte offset as it runs. Rewriting a
# skill script in place (the old rmtree + copytree, or a copy2 straight onto the target) while
# another session's bash runs it makes that bash read on from its old offset in the NEW bytes:
# measured, a "syntax error" at a line starting mid-word (2026-11-12, a website
# project's inbox filing), and in a probe the running script went on to EXECUTE the new file's commands. So a
# changed file is copied to a temp BESIDE its target and renamed over it: the running bash keeps
# the old file open and finishes on its old bytes; the next run reads the new one.
# On Windows the rename must be the POSIX-semantics one: os.replace (MoveFileEx) is REFUSED,
# PermissionError WinError 5, while a bash holds the target open; SetFileInformationByHandle(
# FileRenameInfoEx, REPLACE_IF_EXISTS | POSIX_SEMANTICS) succeeds (measured, MSYS 3.6.6, Windows
# 10.0.26300). A Windows that does not support that call (ERROR_INVALID_PARAMETER 87 /
# ERROR_NOT_SUPPORTED 50) gets os.replace. Any refusal leaves the target as it is (LEFT) and
# removes the temp: it is NEVER retried as an in-place write.

COPY_IGNORE = shutil.ignore_patterns(*(list(IGNORE_DIRS) + ["*" + s for s in IGNORE_SUFFIXES]))
_RENAME_UNSUPPORTED = (50, 87)   # ERROR_NOT_SUPPORTED, ERROR_INVALID_PARAMETER


def _posix_rename_win(src, dst):
    """Rename src over dst with FILE_RENAME_FLAG_POSIX_SEMANTICS. Raises OSError (winerror set)."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    k32.SetFileInformationByHandle.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    DELETE, SYNCHRONIZE = 0x00010000, 0x00100000
    SHARE_ALL = 0x1 | 0x2 | 0x4          # FILE_SHARE_READ | WRITE | DELETE
    OPEN_EXISTING = 3
    FILE_RENAME_INFO_EX = 22             # FILE_INFO_BY_HANDLE_CLASS FileRenameInfoEx
    REPLACE_IF_EXISTS, POSIX_SEMANTICS = 0x1, 0x2
    name = os.path.abspath(str(dst))
    h = k32.CreateFileW(os.path.abspath(str(src)), DELETE | SYNCHRONIZE, SHARE_ALL, None, OPEN_EXISTING, 0, None)
    if h is None or h == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        class FileRenameInfo(ctypes.Structure):
            _fields_ = [("Flags", wintypes.DWORD), ("RootDirectory", wintypes.HANDLE),
                        ("FileNameLength", wintypes.DWORD), ("FileName", ctypes.c_wchar * (len(name) + 1))]
        info = FileRenameInfo(REPLACE_IF_EXISTS | POSIX_SEMANTICS, None, len(name) * 2, name)
        if not k32.SetFileInformationByHandle(h, FILE_RENAME_INFO_EX, ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        k32.CloseHandle(h)


def replace_file(tmp, dst):
    """Rename tmp over dst, never writing dst's bytes in place. Raises OSError when refused."""
    if os.name == "nt":
        try:
            _posix_rename_win(tmp, dst)
            return
        except OSError as e:
            if getattr(e, "winerror", None) not in _RENAME_UNSUPPORTED:
                raise
    os.replace(str(tmp), str(dst))


def _same_bytes(a, b):
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                ca, cb = fa.read(65536), fb.read(65536)
                if ca != cb:
                    return False
                if not ca:
                    return True
    except OSError:
        return False


def _left(path, what, err, left):
    left.append(path)
    print("  LEFT: %s -- %s refused (%s); in use by another process? It keeps its old state. "
          "Re-run once the process holding it is done." % (path, what, err))


def install_file(src, dst, left=None):
    """Put src's bytes at dst: 'identical' (dst untouched, mtime kept), 'written' (a temp beside
    dst renamed over it), or 'left' (the rename was refused: temp removed, dst untouched, a LEFT
    line printed, dst appended to `left`). dst's directory must exist. A failure to make the temp
    copy itself (a missing source) raises, as the old direct copy did."""
    if dst.is_file() and _same_bytes(src, dst):
        return "identical"
    tmp = dst.parent / (".%s.sync-skills-new.%d" % (dst.name, os.getpid()))
    try:
        shutil.copy2(src, tmp)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    try:
        replace_file(tmp, dst)
    except OSError as e:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        _left(dst, "rename", e, left if left is not None else [])
        return "left"
    return "written"


def _is_link(p):
    """True for a symlink or a Windows junction: an ENTRY naming another place, never part of the
    skill. Path.is_symlink() is False for a junction before Python 3.12 while is_dir() follows it,
    so the reparse tag is read directly. Other reparse points (a OneDrive placeholder) are real
    files and stay False."""
    try:
        st = os.lstat(p)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    return (bool(getattr(st, "st_file_attributes", 0) & 0x400)   # FILE_ATTRIBUTE_REPARSE_POINT
            and getattr(st, "st_reparse_tag", 0) == 0xA0000003)  # IO_REPARSE_TAG_MOUNT_POINT


def _prune(p, left):
    try:
        if _is_link(p):
            os.unlink(p)   # the link entry only (a junction too); the place it names is never touched
            print("  removed link %s (the place it named was not touched)" % p)
        elif p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
        return True
    except OSError as e:
        _left(p, "removal", e, left)
        return False


def sync_tree(src, dst, left):
    """Make dst hold exactly what copytree(src, dst, ignore=COPY_IGNORE) would, per file:
    identical files untouched, changed/new ones installed by install_file, anything else in dst
    removed. Refusals are appended to `left`, never fallen back from.
    A link (symlink or junction) in dst is an entry, NEVER a dir to walk: walking it would prune
    and write in whatever it names, outside the skill (Codex 20261112-150034-67fa34 P1, measured:
    a junction's target lost a file and the apply still said VERIFIED IN-SYNC). It is removed as an
    entry and replaced by a real copy, as the old rmtree + copytree did."""
    names = os.listdir(src)
    want = set(names) - set(COPY_IGNORE(str(src), names))
    if _is_link(dst) or ((dst.exists() or dst.is_symlink()) and not dst.is_dir()):
        if not _prune(dst, left):
            return
    dst.mkdir(parents=True, exist_ok=True)
    for n in sorted(os.listdir(dst)):
        if n not in want:
            _prune(dst / n, left)
    for n in sorted(want):
        s, d = src / n, dst / n
        if s.is_dir():
            sync_tree(s, d, left)
            continue
        if d.is_dir() and not d.is_symlink() and not _prune(d, left):   # a junction: _prune removes the entry
            continue
        install_file(s, d, left)


def _inside_or_equal(child, parent):
    c = os.path.normcase(os.path.realpath(str(child))).rstrip("\\/")
    p = os.path.normcase(os.path.realpath(str(parent))).rstrip("\\/")
    return c == p or c.startswith(p + os.sep)


def prune_skill_backups(backup_root, skill_name, keep):
    """Keep the newest `keep` recovery snapshots for `skill_name` under `backup_root`.
    Ordered by the snapshot's own creation timestamp in its name (never directory mtime, which
    shutil.copytree copies from the overwritten live dir), normalizing legacy YYYYMMDD-HHMMSS
    stamps alongside microsecond YYYYMMDD-HHMMSS-ffffff stamps. Never follows or deletes links."""
    if not backup_root.is_dir():
        return []
    rx = re.compile(r"^%s-(\d{8}-\d{6})(?:-(\d{6}))?-[0-9a-f]{6,}$" % re.escape(skill_name))
    snaps = []
    for entry in backup_root.iterdir():
        if _is_link(entry) or not entry.is_dir():
            continue
        m = rx.match(entry.name)
        if not m:
            continue
        stamp_key = "%s-%s" % (m.group(1), m.group(2) or "000000")
        snaps.append((stamp_key, entry.name, entry))
    snaps.sort(key=lambda item: (item[0], item[1]))
    removed = []
    if len(snaps) > keep:
        for _sk, _nm, old_bdir in snaps[:len(snaps) - keep]:
            shutil.rmtree(old_bdir)
            removed.append(old_bdir)
    return removed


def copy_skill(src, dst, dry_run, backup_root=None, backup_keep=DEFAULT_BACKUP_KEEP):
    """Make dst a copy of src (minus COPY_IGNORE) without writing any file in place (see above).
    When dst is the LIVE copy (no git safety net -- mirror and public are repos, live is not),
    the old dir is backed up outside the surveyed skills tree first, with bounded retention.
    Returns the list of LEFT paths."""
    if dry_run:
        print("  DRY-RUN: would replace %s <- %s" % (dst, src))
        return []
    if _is_link(dst):
        # The skill dir ITSELF is a link (a dev link into a working copy, say). Following it would
        # prune and write in whatever it names; replacing it would undo a deliberate setup. LEFT.
        print("  LEFT: %s -- is a link (symlink or junction): not followed and not replaced, and the "
              "place it names is untouched. Make it a real directory (or remove it), then re-run." % dst)
        return [dst]
    if dst.exists():
        if backup_root is not None:
            # Microsecond stamp + urandom suffix: sub-second re-applies neither collide nor tie
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            bdir = backup_root / ("%s-%s-%s" % (dst.name, stamp, os.urandom(3).hex()))
            bdir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(dst, bdir)
            print("  live copy backed up -> %s" % bdir)
            pruned = prune_skill_backups(backup_root, dst.name, backup_keep)
            if pruned:
                print("  pruned %d older %s backup(s) beyond retention (%d)" % (len(pruned), dst.name, backup_keep))
    left = []
    sync_tree(src, dst, left)
    return left


def age_minutes(mtime):
    """Minutes since mtime; 'infinitely old' for an empty/absent copy (mtime 0)."""
    return (time.time() - mtime) / 60.0 if mtime else 1e9


def fmt_age(mtime):
    if not mtime:
        return "empty"
    mins = age_minutes(mtime)
    if mins < 90:
        return "%dmin ago" % int(mins)
    if mins < 60 * 48:
        return "%.1fh ago" % (mins / 60)
    return "%dd ago" % int(mins / 60 / 24)


# ---- destination gate (G#513) ------------------------------------------------ #
# A GENERALIZED public copy has its OWN gate that the central repo's verify roster
# cannot see. The public copy is deliberately NOT byte-identical -- codenames and
# docket ids are stripped -- so a byte-identity check is the wrong instrument by
# construction, and the thing that differs is exactly the thing nobody re-tests.
#
# Measured: a propagation left `context-skills`' validate.sh at rc=1 with 10 tests
# red, and it stayed red through a wrap that recorded the propagation as SHIPPED.
# It surfaced only because an unrelated task ran validate.sh by hand two commits
# later. Content parity was green the whole time -- correctly, and uselessly.
#
# Convention: a destination repo's gate is `validate.sh` at its ROOT. Absence or an
# unrunnable gate is reported EXPLICITLY and fails the apply, because a gate that
# could not run its checks is not a green gate (G#62) -- and here the silent
# direction is precisely the measured incident. --skip-destination-gate is the
# explicit opt-in for the environments that genuinely cannot run it.
DESTINATION_GATE_NAME = "validate.sh"


def destination_gate(public_root):
    """Run the destination repo's own gate.

    Returns (status, detail) where status is "pass" | "fail" | "absent" | "unrunnable".
    Only "pass" licenses a propagation-complete claim.
    """
    repo = Path(public_root).parent           # .../context-skills/skills -> .../context-skills
    gate = repo / DESTINATION_GATE_NAME
    if not gate.is_file():
        return "absent", "no %s at %s" % (DESTINATION_GATE_NAME, repo)
    try:
        # git_child_env: the gate's own git calls must answer for THIS repo, never for one a GIT_DIR
        # (or GIT_WORK_TREE / GIT_INDEX_FILE) leaked by a hook points at -- same helper as _git_run.
        r = subprocess.run(["bash", str(gate)], cwd=str(repo), env=git_child_env(), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=900)
    except FileNotFoundError:
        # Real on this estate: bash is NOT on PowerShell's PATH (Git ships it in
        # Git\bin, deliberately off PATH so it never shadows WSL).
        return "unrunnable", "bash not found on PATH -- run the gate from a bash shell"
    except subprocess.TimeoutExpired:
        return "unrunnable", "%s timed out after 900s" % DESTINATION_GATE_NAME
    except (OSError, subprocess.SubprocessError) as e:
        return "unrunnable", "%s: %s" % (type(e).__name__, e)
    tail = "\n".join((r.stdout or "").strip().splitlines()[-12:])
    return ("pass" if r.returncode == 0 else "fail"), "rc=%d\n%s" % (r.returncode, tail)


def report_destination_gate(public_root, skip):
    """G#513 after a verified apply that wrote into the public repo: print the gate's verdict and
    return 2 when the apply must stop there, None when it may report success. ONE body for --apply
    and --apply-pair, so the two claim the same thing on the same evidence with the same exit codes."""
    if skip:
        print("  destination gate: SKIPPED by --skip-destination-gate -- propagation verified "
              "for CONTENT ONLY. Run `bash %s` in the public repo and report the result."
              % DESTINATION_GATE_NAME)
        return None
    gstatus, gdetail = destination_gate(public_root)
    if gstatus == "pass":
        print("  destination gate: %s PASS (public repo)" % DESTINATION_GATE_NAME)
        return None
    if gstatus == "absent":
        # A destination with NO gate is a legitimate configuration, not a skipped
        # check -- so this reports rather than blocks. It is printed on every apply
        # precisely so a gate that gets RENAMED stops being silent: the line changes
        # from PASS to NOT FOUND in the operator's face.
        print("  destination gate: NOT FOUND -- %s. Propagation verified for CONTENT ONLY; "
              "if that repo does have a gate, it did not run." % gdetail)
        return None
    # fail  -> the measured incident (red public gate recorded as shipped).
    # unrunnable -> the gate EXISTS and should have run. A gate that did not run
    # is not a green gate (G#62), and the silent direction here is the incident.
    label = "FAILED" if gstatus == "fail" else "COULD NOT RUN"
    print("PROPAGATION NOT COMPLETE: the bytes landed and match, but the destination "
          "repo's own gate %s.\n  %s" % (label, gdetail))
    if gstatus == "fail":
        print("  The public copy is deliberately NOT byte-identical, so content parity "
              "cannot see this. Fix the public copy, then re-run.")
    else:
        print("  Run `bash %s` in the public repo yourself, or pass "
              "--skip-destination-gate and say so in the wrap."
              % DESTINATION_GATE_NAME)
    return 2


def lies_under(path, root):
    """Is `path` inside `root` (or `root` itself), compared by real path? Unknowable -> False."""
    try:
        p = os.path.normcase(os.path.realpath(str(path)))
        r = os.path.normcase(os.path.realpath(str(root)))
        return os.path.commonpath([p, r]) == r
    except (OSError, ValueError):
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live-root", default=str(DEFAULT_LIVE))
    ap.add_argument("--mirror-root", default=str(DEFAULT_MIRROR))
    ap.add_argument("--public-root", default=str(DEFAULT_PUBLIC))
    ap.add_argument("--denylist", default=str(DEFAULT_DENYLIST))
    ap.add_argument("--skill", help="limit to one skill")
    ap.add_argument("--verbose", action="store_true", help="per-file hash detail for drifted skills")
    ap.add_argument("--apply", action="store_true", help="propagate one skill (requires --skill and --direction)")
    ap.add_argument("--apply-pair", metavar="NAME", help="propagate one 2-way pair (requires --direction)")
    ap.add_argument("--direction", choices=list(PAIR_DIRECTIONS) + ["live-to-all", "mirror-to-all", "public-to-all", "live-to-mirror"])
    ap.add_argument("--recent-minutes", type=int, default=30, help="RECENT-WRITE guard window (default 30)")
    ap.add_argument("--force", action="store_true", help="override the RECENT-WRITE guard (never the denylist, never a sanction)")
    ap.add_argument("--sanctions", default=str(DEFAULT_SANCTIONS), help="sanctioned-divergence record file (G#36)")
    ap.add_argument("--sanction", metavar="SKILL", help="record SKILL's current mirror<->public divergence as adjudicated (requires --reason)")
    ap.add_argument("--unsanction", metavar="SKILL", help="drop SKILL's sanctioned-divergence record")
    ap.add_argument("--reason", help="adjudication note stored with --sanction (why the public copy deliberately differs)")
    ap.add_argument("--override-sanction", action="store_true", help="let --apply overwrite a CURRENTLY-sanctioned divergence")
    ap.add_argument("--dry-run", action="store_true", help="--apply/--apply-pair only: show what would be copied, write nothing")
    ap.add_argument("--skip-destination-gate", action="store_true",
                    help="G#513: skip running the public repo's own validate.sh after an apply that "
                         "touched it. The gate normally FAILS the apply when it cannot run, because a "
                         "skipped gate reading as green is the exact incident it exists to prevent; use "
                         "this only where the gate genuinely cannot run (no bash), and say so in the wrap")
    ap.add_argument("--allow-unversioned-roots", action="store_true",
                    help="report mode: skip a mirror or public copy with NO git repo on its path (no "
                         "propagation check, the pre-strict behaviour) instead of reporting it "
                         "PROPAGATION UNKNOWN. Both roles are repo-backed by design, so a real run never "
                         "needs this; it exists for a deliberate non-repo sandbox (the test suite's). "
                         "The verdict counts the copies it skipped")
    ap.add_argument("--no-pairs", action="store_true", help="skip the 2-way pairs section")
    ap.add_argument("--pairs-json", metavar="FILE", help="override the 2-way pair table (JSON {name: [pathA, pathB]})")
    ap.add_argument("--catalog-root", default=None,
                    help="catalog root for default pair resolution (default: ~/.claude/catalog)")
    ap.add_argument("--central-root", default=None,
                    help="central repo root for default pair resolution")
    ap.add_argument("--no-watched", action="store_true", help="skip the single-copy watched section")
    ap.add_argument("--watched-json", metavar="FILE", help="override the watched-dir table (JSON {name: dirPath})")
    ap.add_argument("--no-alt", action="store_true", help="skip the out-of-roster harness survey (G#336)")
    ap.add_argument("--alt-root", action="append", metavar="NAME=DIR",
                    help="override/add an out-of-roster harness root (repeatable), e.g. codex=/path/to/skills")
    ap.add_argument("--no-commands", action="store_true", help="skip the slash-commands section (G#299)")
    ap.add_argument("--sanction-command", metavar="NAME", help="record a published command's deliberate public generalization as adjudicated (requires --reason)")
    ap.add_argument("--unsanction-command", metavar="NAME", help="drop a command's sanctioned-divergence record")
    ap.add_argument("--commands-live-root", default=str(COMMAND_LIVE))
    ap.add_argument("--commands-mirror-root", action="append", metavar="DIR",
                    help="override the commands mirror root(s) (repeatable)")
    ap.add_argument("--commands-public-root", default=str(COMMAND_PUBLIC))
    ap.add_argument("--backup-root", metavar="DIR",
                    help="where overwritten live skill copies are backed up (default: <live-root>/../sync-skills-backup, outside surveyed skill trees)")
    ap.add_argument("--backup-keep", type=int, default=DEFAULT_BACKUP_KEEP, metavar="N",
                    help="newest recovery snapshots retained per skill in --backup-root (default %d; >= 1)" % DEFAULT_BACKUP_KEEP)
    args = ap.parse_args()

    if args.alt_root:
        alt_roots = {}
        for spec in args.alt_root:
            if "=" not in spec:
                sys.exit("--alt-root needs NAME=DIR, got %r" % spec)
            k, v = spec.split("=", 1)
            alt_roots[k] = Path(v)
    else:
        alt_roots = ALT_HARNESS_ROOTS
    cmd_mirrors = tuple(Path(p) for p in args.commands_mirror_root) if args.commands_mirror_root else COMMAND_MIRRORS

    roots = {"live": Path(args.live_root), "mirror": Path(args.mirror_root), "public": Path(args.public_root)}
    pairs = (load_pairs(args.pairs_json) if args.pairs_json
             else build_pairs(args.catalog_root, args.central_root, roots["mirror"], roots["public"]))
    watched = load_watched(args.watched_json) if args.watched_json else WATCHED
    patterns = load_denylist(args.denylist)
    if not patterns:
        print("WARNING: denylist empty or missing (%s) -- the publish leak-gate is INERT" % args.denylist)

    # ---- pair apply ----
    if args.apply_pair:
        if args.apply_pair not in pairs:
            sys.exit("unknown pair %r; known: %s" % (args.apply_pair, ", ".join(pairs)))
        proles = pair_roles(args.apply_pair)
        valid_pdirs = ("%s-to-%s" % (proles[0], proles[1]), "%s-to-%s" % (proles[1], proles[0]))
        if args.direction not in valid_pdirs:
            sys.exit("--apply-pair %s needs --direction %s" % (args.apply_pair, "|".join(valid_pdirs)))
        a, b = pairs[args.apply_pair]
        src_idx = PAIR_DIRECTIONS[args.direction]
        src, dst = (a, b) if src_idx == 0 else (b, a)
        src_role, dst_role = proles[src_idx], proles[1 - src_idx]
        if not src.is_file():
            sys.exit("pair source missing: %s" % src)
        if dst_role == "public":
            phits = file_denylist_hits(src, patterns)
            if phits:
                print("BLOCKED: denylist hits in %s copy of pair %s -- publishing would leak. Generalize first:"
                      % (src_role, args.apply_pair))
                for rel, n, raw, text in phits[:25]:
                    print("  %s:%d  [%s]  %s" % (rel, n, raw, text))
                sys.exit(2)
        if not args.force:
            rstate, age_min, why = recent_write_verdict(dst_role, dst, args.recent_minutes)
            if rstate == "block":
                print("BLOCKED: %s modified %dmin ago (< %d) -- possible concurrent writer; --force to override"
                      % (dst, int(age_min), args.recent_minutes))
                print("  not exempt: %s" % why)
                sys.exit(2)
            if rstate == "exempt":
                print(recent_write_note("%s copy %s" % (dst_role, dst), age_min))
        if args.dry_run:
            print("DRY-RUN: would copy %s -> %s" % (src, dst))
            sys.exit(0)
        install_file(src, dst)   # rename-or-leave; a LEFT copy fails the verify below
        ok = sha256_file(a) == sha256_file(b)
        print("pair %s: %s -> %s : %s" % (args.apply_pair, src.name, dst, "VERIFIED identical" if ok else "VERIFY FAILED"))
        # G#513 for pairs too: a pair whose destination lies in the PUBLIC repo (recall-index,
        # mirror-to-public) runs that repo's gate before claiming success, exactly as --apply does.
        if ok and lies_under(dst, roots["public"].parent):
            gate_exit = report_destination_gate(roots["public"], args.skip_destination_gate)
            if gate_exit:
                sys.exit(gate_exit)
        sys.exit(0 if ok else 2)

    # ---- skill roster ----
    if not roots["public"].is_dir():
        sys.exit("public root not found: %s" % roots["public"])
    # dot-dirs are never skills: a --public-root pointed at a repo ROOT (rather than its
    # skills/ subdir) would otherwise enrol `.git` as a phantom skill and report it as drift.
    roster = sorted(d.name for d in roots["public"].iterdir() if d.is_dir() and not d.name.startswith("."))
    if args.skill:
        if args.skill not in roster:
            sys.exit("skill %r not in the public roster (%s)" % (args.skill, ", ".join(roster)))
        roster = [args.skill]
    sanctions = load_sanctions(args.sanctions)

    # ---- sanction record / unrecord (G#36) ----
    if args.unsanction:
        if args.unsanction not in sanctions:
            print("no sanction recorded for %r in %s" % (args.unsanction, args.sanctions))
            sys.exit(2)
        del sanctions[args.unsanction]
        save_sanctions(args.sanctions, sanctions)
        print("%s: sanction record dropped -- the divergence (if any) flags normally again" % args.unsanction)
        sys.exit(0)
    if args.sanction:
        name = args.sanction
        if not (roots["public"] / name).is_dir():
            sys.exit("skill %r not in the public roster" % name)
        if not (args.reason or "").strip():
            print("BLOCKED: --sanction requires --reason -- the record IS the adjudication; "
                  "a reason-less sanction just re-pays the 'why does public differ?' question later")
            sys.exit(2)
        mans = {r: skill_manifest(roots[r] / name) for r in ROLE_ORDER}
        state, ok = classify(mans)
        if state != "live=mirror, public differs":
            print("BLOCKED: %s is %r -- only the sanctioned-generalization shape "
                  "(live=mirror, public differs) is sanctionable. In-sync has nothing to sanction; "
                  "any live drift must be resolved first so the record captures ONLY the deliberate "
                  "public generalization." % (name, state))
            sys.exit(2)
        # PUBLIC DENYLIST screen. A sanction ADOPTS public's current bytes as the adjudicated
        # generalization -- a publish decision with no --apply in between, so until 2026-10-29 it
        # was the one path to the public repo with no leak check at any step (measured 2026-10-16: a
        # hand-copied comment naming two private projects was sanctioned at exit 0). Same predicate
        # as the --apply gate, over the PUBLIC copy only: live and mirror may carry codenames. Runs
        # before anything is written; no flag bypasses it.
        pub_hits = denylist_hits(roots["public"] / name, patterns)
        if pub_hits:
            print("BLOCKED: the public copy of %s carries %d denylist hit(s) -- sanctioning it would record a "
                  "leak candidate as the adjudicated generalization. Nothing recorded. Generalize these lines "
                  "in the public copy, run the public gate (%s), then --sanction again:"
                  % (name, len(pub_hits), DESTINATION_GATE_NAME))
            for rel, n, raw, text in pub_hits[:25]:
                print("  %s:%d  [%s]  %s" % (rel, n, raw, text))
            if len(pub_hits) > 25:
                print("  (+%d more hit(s) not shown)" % (len(pub_hits) - 25))
            sys.exit(2)
        sanctions[name] = {
            "mirror": manifest_digest(mans["mirror"]),
            "public": manifest_digest(mans["public"]),
            "reason": args.reason.strip(),
            "date": time.strftime("%Y-%m-%d"),
        }
        save_sanctions(args.sanctions, sanctions)
        print("%s: sanctioned-divergence recorded (%s) -- report will show SANCTIONED-DIVERGENT "
              "until either the mirror or the public copy changes" % (name, args.sanctions))
        sys.exit(0)

    # ---- sanction / unsanction (one command, G#299) ----
    if args.unsanction_command:
        key = command_key(args.unsanction_command)
        if key not in sanctions:
            sys.exit("no sanction record for command %r" % args.unsanction_command)
        sanctions.pop(key)
        save_sanctions(args.sanctions, sanctions)
        print("%s: command sanction record dropped" % args.unsanction_command)
        sys.exit(0)

    if args.sanction_command:
        fname = args.sanction_command
        if not fname.endswith(".md"):
            fname += ".md"
        rows = command_survey(Path(args.commands_live_root), cmd_mirrors,
                              Path(args.commands_public_root), only=fname)
        if not rows:
            sys.exit("command %r not found in any commands root" % fname)
        if not (args.reason or "").strip():
            print("BLOCKED: --sanction-command requires --reason -- the record IS the adjudication")
            sys.exit(2)
        _, state, _, published = rows[0]
        if not published or not state.startswith("live=mirror, public differs"):
            print("BLOCKED: %s is %r -- only the sanctioned-generalization shape "
                  "(live=mirror, public differs) is sanctionable." % (fname, state))
            sys.exit(2)
        mp = next((m / fname for m in cmd_mirrors if (m / fname).is_file()), None)
        sanctions[command_key(fname)] = {
            "mirror": sha256_file(mp),
            "public": sha256_file(Path(args.commands_public_root) / fname),
            "reason": args.reason.strip(),
            "date": time.strftime("%Y-%m-%d"),
        }
        save_sanctions(args.sanctions, sanctions)
        print("%s: command sanctioned-divergence recorded (%s)" % (fname, args.sanctions))
        sys.exit(0)

    # ---- apply (one skill) ----
    if args.apply:
        APPLY_DIRECTIONS = ("live-to-all", "mirror-to-all", "public-to-all", "live-to-mirror")
        if not args.skill or args.direction not in APPLY_DIRECTIONS:
            sys.exit("--apply needs --skill <name> and --direction " + "|".join(APPLY_DIRECTIONS))
        # live-to-mirror (G#74): the sanctioned-divergence path. Writes ONLY the mirror leg from
        # live and HOLDS public byte-for-byte, so a sanctioned skill whose live copy legitimately
        # carries codenames can be re-synced without the public denylist fail-closing the whole
        # apply -- the exact drift the sanction system predicts but which the -to-all directions
        # could not close (their public leg trips the denylist, with no bypass).
        if args.direction == "live-to-mirror":
            src_role, targets = "live", ["mirror"]
        else:
            src_role = args.direction.split("-")[0]
            targets = [r for r in ROLE_ORDER if r != src_role]
        involved = [src_role] + targets
        if args.backup_keep < 1:
            print("BLOCKED: --backup-keep must be >= 1 (got %d) -- recovery copies are retained on live overwrites"
                  % args.backup_keep)
            sys.exit(2)
        backup_root = (Path(args.backup_root) if args.backup_root
                       else (roots["live"].resolve().parent / "sync-skills-backup"))
        if "live" in targets:
            surveyed = ([("live", roots["live"]), ("mirror", roots["mirror"]), ("public", roots["public"])]
                        + [("alt:%s" % k, v) for k, v in sorted(alt_roots.items())])
            for srole, sroot in surveyed:
                if _inside_or_equal(backup_root, sroot):
                    print("BLOCKED: --backup-root %s sits inside surveyed skills root %s (%s) -- "
                          "backups must live outside surveyed skill trees" % (backup_root, sroot, srole))
                    sys.exit(2)
        src = roots[src_role] / args.skill
        if not src.is_dir():
            sys.exit("source copy missing: %s" % src)
        # live-to-mirror is ONLY for a sanctioned-divergent skill (it deliberately leaves public
        # un-propagated; on an ordinary skill that would be a silent half-sync). Require a record.
        if args.direction == "live-to-mirror" and not sanctions.get(args.skill):
            sys.exit("--direction live-to-mirror needs a sanctioned-divergent skill (one with a "
                     "recorded public fork); %s has no sanction record -- use live-to-all." % args.skill)
        # An empty / noise-only source would rmtree every target and then VERIFY clean
        # (all copies empty and equal) -- a silent wipe with a green verify (gate finding
        # 2026-07-05). Refuse before any destructive step.
        if not skill_manifest(src):
            print("BLOCKED: source copy %s has no propagatable content (empty or noise-only) -- "
                  "refusing to blank the targets" % src)
            sys.exit(2)
        # SANCTION guard (G#36, hardened): a sanction record -- CURRENT or STALE -- means the
        # public copy was DELIBERATELY generalized (forked from mirror). A -to-all direction would
        # overwrite that public copy from the source, silently un-generalizing it AND then printing
        # a green VERIFY. So ANY *-to-all against a skill that carries a sanction record blocks until
        # the operator makes an explicit decision. Its own flag (--override-sanction), never --force
        # (that is the race guard). live-to-mirror is EXEMPT (G#74): holding public is its entire
        # purpose, so a sanction record is expected there, not a blocker -- exempt from THIS block
        # only; the STALE-MIRROR guard right after it still reads the record for that direction.
        # (Earlier this blocked ONLY a CURRENT record; a STALE record fell straight through to a
        # silent public clobber with a green verify -- an external review caught it.)
        rec = sanctions.get(args.skill)
        if args.direction != "live-to-mirror" and rec and not args.override_sanction:
            # sanction_state only reads mirror+public -- don't hash the live copy for nothing
            smans = {r: skill_manifest(roots[r] / args.skill) for r in ("mirror", "public")}
            sstate = sanction_state(rec, smans)
            if sstate == "current":
                print("BLOCKED: %s has a CURRENT sanctioned public divergence (adjudicated %s: %s) -- "
                      "this apply would overwrite the adjudicated generalization. --override-sanction to "
                      "proceed; afterwards --sanction again (re-generalized) or --unsanction (re-unified). "
                      "(To re-sync ONLY the mirror while holding public, use --direction live-to-mirror.)"
                      % (args.skill, rec.get("date", "?"), rec.get("reason", "")))
                sys.exit(2)
            # STALE: content changed since adjudication. A stale record is NOT "no divergence" --
            # public was still deliberately generalized once, so a -to-all would silently overwrite
            # it. Require an explicit re-adjudication (or an explicit override) first -- and name the
            # one that fits the copy that MOVED (stale_direction): live-to-mirror when the mirror is
            # BEHIND would copy stale live bytes over a newer mirror. Only now is live hashed.
            sdir = stale_direction(rec, manifest_digest(skill_manifest(roots["live"] / args.skill)),
                                   manifest_digest(smans["mirror"]), manifest_digest(smans["public"]))
            print("BLOCKED: %s has a STALE sanctioned public divergence (adjudicated %s: %s; a copy has "
                  "changed since). A %s would overwrite the generalized public copy and could silently "
                  "un-generalize it, then report green. %s "
                  "Use --override-sanction only to intentionally discard the public divergence."
                  % (args.skill, rec.get("date", "?"), rec.get("reason", ""), args.direction,
                     stale_remedy(sdir, args.skill, roots["live"] / args.skill,
                                  roots["mirror"] / args.skill, "apply")))
            sys.exit(2)
        # STALE-MIRROR guard (live-to-mirror). That direction copies LIVE over the MIRROR, so against a
        # record whose mirror moved past the adjudicated copy while live did not (mirror-newer: a build
        # or a pull landed in the mirror) it wrote the OLD live bytes over the NEWER mirror, then printed
        # the re-adjudication screen, and a --sanction after it recorded the revert -- the d2ac5ba
        # incident class, still reachable by typing the step or following an old note after no report
        # named it there any more. Read the copies exactly as the report does BEFORE anything is
        # written, and refuse the answers in which the copy can destroy newer mirror bytes
        # (LIVE_TO_MIRROR_REFUSED), printing that answer's own remedy. No flag bypasses it:
        # --override-sanction means "discard the public divergence" on a -to-all, which this direction
        # never does, and --force is the race guard. --dry-run refuses too (the honest preview).
        if args.direction == "live-to-mirror":
            l2m_dir = stale_direction(rec, *(manifest_digest(skill_manifest(roots[r] / args.skill))
                                             for r in ROLE_ORDER))
            if l2m_dir in LIVE_TO_MIRROR_REFUSED:
                print("BLOCKED: re-syncing the mirror of %s from live could overwrite a NEWER mirror (sanction "
                      "adjudicated %s: %s; the copies read %s) -- nothing was written. %s"
                      % (args.skill, rec.get("date", "?"), rec.get("reason", ""), l2m_dir,
                         stale_remedy(l2m_dir, args.skill, roots["live"] / args.skill,
                                      roots["mirror"] / args.skill, "apply")))
                sys.exit(2)
        # RECENT-WRITE guard across the involved copies (a fresh source is fine only with --force
        # too: a concurrent writer may still be mid-batch on it). live-to-mirror touches only
        # live+mirror, so a recent write on the untouched public copy is irrelevant to it.
        # A recent copy that is committed-clean (nothing mid-edit) is exempt and SAYS so;
        # see recent_write_verdict for the rule and why live never qualifies.
        if not args.force:
            for role in involved:
                rstate, age_min, why = recent_write_verdict(role, roots[role] / args.skill, args.recent_minutes)
                if rstate == "block":
                    print("BLOCKED: %s copy of %s written %dmin ago (< %d) -- possible concurrent session mid-edit. "
                          "Coordinate first, or --force." % (role, args.skill, int(age_min), args.recent_minutes))
                    print("  not exempt: %s" % why)
                    sys.exit(2)
                if rstate == "exempt":
                    print(recent_write_note("%s copy of %s" % (role, args.skill), age_min))
        # DENYLIST gate -- absolute: no --force bypass, ever, when public is a target. It fires
        # only when public is an ACTUAL target, so live-to-mirror (public not a target) skips it
        # by construction -- that is the whole point of the direction, not an oversight.
        if "public" in targets:
            hits = denylist_hits(src, patterns)
            if hits:
                print("BLOCKED: denylist hits in %s copy of %s -- publishing would leak. Generalize these lines first:" % (src_role, args.skill))
                for rel, n, raw, text in hits[:25]:
                    print("  %s:%d  [%s]  %s" % (rel, n, raw, text))
                sys.exit(2)
        left = []
        for role in targets:
            left += copy_skill(src, roots[role] / args.skill, args.dry_run,
                               backup_root=backup_root if role == "live" else None,
                               backup_keep=args.backup_keep)
        if args.dry_run:
            sys.exit(0)
        if left:
            print("%s: LEFT %d path(s) as they were (each LEFT line above says why): %s -- "
                  "re-run this apply once that is resolved."
                  % (args.skill, len(left), ", ".join(str(p) for p in left)))
        mans = {r: skill_manifest(roots[r] / args.skill) for r in ROLE_ORDER}
        if args.direction == "live-to-mirror":
            # public is deliberately still divergent, so classify() reads "live=mirror, public
            # differs" -- that is SUCCESS here, not a failure. Verify the mirror leg landed, then
            # tell the operator the pair is now STALE and must be re-recorded (never claim green).
            if left or manifest_digest(mans["live"]) != manifest_digest(mans["mirror"]):
                print("%s: live-to-mirror VERIFY FAILED -- live and mirror still differ after copy" % args.skill)
                sys.exit(2)
            print("%s: applied live -> mirror : PUBLIC HELD; RE-ADJUDICATION REQUIRED" % args.skill)
            print("  public copy untouched (byte-for-byte); live == mirror now. The sanction's "
                  "{mirror,public} digest pair is STALE -- this skill is NOT 'in sync' until you re-record it:")
            # The public step, from the report's own remedy text: a bare "--sanction" here skipped
            # it on the first screen the operator reads after the apply (until 2026-10-15).
            print("    " + live_to_mirror_next(rec, mans, args.skill, roots["live"] / args.skill,
                                               roots["mirror"] / args.skill))
            sys.exit(0)
        state, ok = classify(mans)
        if left and ok:
            # Only a refused prune of an ignored name (a live __pycache__) leaves the manifests
            # equal; a LEFT file is still a failed apply.
            state, ok = "%d file(s) LEFT" % len(left), False
        print("%s: applied %s -> %s : %s" % (args.skill, src_role, "+".join(targets), "VERIFIED IN-SYNC" if ok else "VERIFY FAILED (%s)" % state))
        # G#513: content parity says the bytes arrived; it says NOTHING about whether the
        # destination repo still works. Run THAT repo's own gate before claiming the
        # propagation is complete -- and name which gate ran, so a green line here can
        # never be read as estate-wide.
        if ok and "public" in targets:
            gate_exit = report_destination_gate(roots["public"], args.skip_destination_gate)
            if gate_exit:
                sys.exit(gate_exit)
        if ok:
            print("reminders: commit the mirror (central repo) + public repo (no push unless wrapping); "
                  "if mirror/live changed skills the running session loaded, restart Claude Code to reload.")
        sys.exit(0 if ok else 2)

    # ---- report ----
    print("== /sync-skills report ==")
    print("roster: %d skill(s) from %s" % (len(roster), roots["public"]))
    drift = 0
    unpropagated = 0
    propagation_unknown = 0
    unversioned_skipped = 0   # mirror/public copies skipped under --allow-unversioned-roots
    public_leaks = []         # (skill, hit count): a public denylist hit keeps the run off ALL IN SYNC
    warnings = []
    for name in roster:
        copies = {r: roots[r] / name for r in ROLE_ORDER}
        mans = {r: skill_manifest(copies[r]) for r in ROLE_ORDER}
        state, ok = classify(mans)
        ages = {r: newest_mtime(copies[r]) for r in ROLE_ORDER}
        # Sanctioned-divergence overlay (G#36): suppression is EXACT -- the shape must be
        # the sanctionable one AND both recorded digests must match now. A live drift on a
        # sanctioned skill (THREE-WAY) or any post-adjudication edit flags normally.
        rec = sanctions.get(name)
        sstate = sanction_state(rec, mans)
        sanctioned = (not ok and sstate == "current" and state == "live=mirror, public differs")
        if sanctioned:
            ok = True  # adjudicated state IS the in-sync state for drift/warning purposes
            line = "%-18s SANCTIONED-DIVERGENT (adjudicated %s: %s)" % (name, rec.get("date", "?"), rec.get("reason", ""))
        else:
            line = "%-18s %s" % (name, state)
            if not ok:
                drift += 1
                line += "   [newest: " + ", ".join("%s %s" % (r, fmt_age(ages[r])) for r in ROLE_ORDER if ages[r]) + "]"
                if sstate == "stale":
                    # Name the remedy for the copy that MOVED (stale_direction), not a bare
                    # "re-adjudicate" -- the only remedy anyone knew reverted a newer mirror.
                    sdir = stale_direction(rec, *(manifest_digest(mans[r]) for r in ROLE_ORDER))
                    line += stale_note(rec, stale_remedy(sdir, name, copies["live"], copies["mirror"], "report"))
                elif sstate == "current":
                    # Name the remedy, not just the state: no -to-all direction fixes this shape
                    # (the sanction blocks mirror-to-all by design), and a bare "live drifted" left
                    # a session hand-copying files outside every guard after a pull. bootstrap
                    # --install-skills reseeds live from the mirror (backing live up first, never
                    # touching public); live-to-mirror keeps live's edits and holds public.
                    line += ("   [sanctioned mirror<->public pair intact; live drifted -- if the mirror "
                             "is ahead (a pull): the central checkout's bootstrap script with "
                             "--install-skills (backs live up first); if live holds edits: --apply "
                             "--skill %s --direction live-to-mirror]" % name)
            elif rec:
                warnings.append("%s: sanction record OBSOLETE (copies now in sync) -- --unsanction to clean up" % name)
        # PROPAGATION gate (G#48). Content parity is not propagation: a copy matching its
        # siblings byte-for-byte but sitting uncommitted in its repo is invisible to the
        # other machine's `git pull` / bootstrap. On an ALREADY-DRIFTED skill the same dirt
        # stays a plain advisory -- drift fails the report by itself, and there the dirt is
        # usually a sibling session's in-flight work rather than a strand.
        unpropped = []
        unknown = []
        unversioned = []
        for role in ("mirror", "public"):
            dirty, last = git_advice(copies[role])
            if dirty is None:
                # REPO-REQUIRED ROLES: no `.git` anywhere on the copy's path. Both roles are
                # repo-backed by design, so this is a deleted .git or a root pointed at a plain
                # copy -- never "nothing to commit". Only the explicit opt-out skips it.
                if args.allow_unversioned_roots:
                    unversioned_skipped += 1
                else:
                    unversioned.append(role)
                continue
            if isinstance(dirty, GitStatusFailed):
                # Tested BEFORE truthiness, and on a drifted skill too: a broken repo is not a
                # sibling session's in-flight work, and committing would not clear it.
                unknown.append("%s (%s)" % (role, dirty.label()))
                continue
            if not dirty:
                continue
            if ok:
                unpropped.append(role)
            else:
                warnings.append("%s: %s copy has UNCOMMITTED changes (%s) -- possibly another session's in-flight work" % (name, role, last))
        if unpropped:
            unpropagated += 1
            line += "   [NOT PROPAGATED: uncommitted in %s]" % "+".join(unpropped)
            warnings.append("%s: NOT PROPAGATED -- content matches, but uncommitted changes remain in: %s. "
                            "Commit them; a pull or bootstrap on the other machine would not carry this."
                            % (name, ", ".join(unpropped)))
        if unknown or unversioned:
            propagation_unknown += 1   # one ITEM, whichever way (or both ways) git could not answer
        if unknown:
            line += "   [PROPAGATION UNKNOWN: git status failed in %s]" % "+".join(unknown)
            warnings.append("%s: %s" % (name, UNKNOWN_ADVICE % ", ".join(unknown)))
        if unversioned:
            line += "   [PROPAGATION UNKNOWN: no git repo for %s]" % "+".join(unversioned)
            warnings.append("%s: %s" % (name, UNVERSIONED_ADVICE % ", ".join(
                "%s (%s)" % (r, copies[r].as_posix()) for r in unversioned)))
        print(line)
        if not ok:
            # Same shared predicate as --apply: a committed-clean recent copy would not
            # block an apply, so it must not be reported as a reason not to apply either.
            fresh = []
            for r in ROLE_ORDER:
                if not ages[r]:
                    continue
                rstate, age_min, _why = recent_write_verdict(r, copies[r], args.recent_minutes, mtime=ages[r])
                if rstate == "block":
                    fresh.append(r)
                elif rstate == "exempt":
                    print("    " + recent_write_note("%s copy of %s" % (r, name), age_min))
            if fresh:
                warnings.append("%s: RECENT-WRITE (<%dmin) on %s -- do not apply without coordinating" % (name, args.recent_minutes, "+".join(fresh)))
        if args.verbose and not ok:
            allrels = sorted(set().union(*(set(m or {}) for m in mans.values())))
            for rel in allrels:
                hs = [(mans[r] or {}).get(rel) for r in ROLE_ORDER]
                if len(set(hs)) > 1:
                    print("    %s  live=%s mirror=%s public=%s" % (rel, *(h[:8] if h else "ABSENT" for h in hs)))
        pub_hits = denylist_hits(copies["public"], patterns)
        for rel, n, raw, text in pub_hits:
            warnings.append("%s: DENYLIST HIT ALREADY IN PUBLIC copy %s:%d [%s] %s -- leak candidate, fix upstream+public" % (name, rel, n, raw, text))
        if pub_hits:
            public_leaks.append((name, len(pub_hits)))
    if not args.no_pairs:
        print("-- pairs --")
        for pname, (a, b) in pairs.items():
            proles = pair_roles(pname)
            for pr_role, pr_file in zip(proles, (a, b)):
                if pr_role == "public" and pr_file.is_file():
                    phits = file_denylist_hits(pr_file, patterns)
                    for rel, n, raw, text in phits:
                        warnings.append("%s: DENYLIST HIT ALREADY IN PUBLIC copy %s:%d [%s] %s -- leak candidate, fix upstream+public"
                                        % (pname, rel, n, raw, text))
                    if phits:
                        public_leaks.append((pname, len(phits)))
            if not (a.is_file() and b.is_file()):
                print("%-18s MISSING (%s%s)" % (pname, "" if a.is_file() else a, "" if b.is_file() else b))
                drift += 1
                continue
            if sha256_file(a) != sha256_file(b):
                drift += 1
                print("%-18s DIVERGED / DIFFERS (%s %s vs %s %s)" % (pname, a.name, fmt_age(a.stat().st_mtime), b.name, fmt_age(b.stat().st_mtime)))
                continue
            # Same PROPAGATION gate as the skills leg. The pair copies live in two DIFFERENT
            # repos (catalog / central, or public / mirror), so either can strand alone -- and this
            # is the leg the 2026-07-09 incident actually went through.
            advice = [(role, git_advice(p)[0]) for role, p in zip(proles, (a, b))]
            # isinstance BEFORE truthiness: a GitStatusFailed is truthy, never a borrowed "dirty"
            unknown = ["%s (%s)" % (role, d.label())
                       for role, d in advice if isinstance(d, GitStatusFailed)]
            unpropped = [role for role, d in advice if d and not isinstance(d, GitStatusFailed)]
            # A pair copy with no `.git` on its path is WARNED about, never silently clean -- but it
            # does not fail the run: --pairs-json may retarget the table at a non-repo copy on purpose.
            nogit = [role for role, d in advice if d is None]
            tags = ""
            if unpropped:
                unpropagated += 1
                tags += "   [NOT PROPAGATED: uncommitted in %s]" % "+".join(unpropped)
                warnings.append("%s: NOT PROPAGATED -- pair copies match, but uncommitted changes remain in: %s. "
                                "Commit them; the other machine's pull would not carry this."
                                % (pname, ", ".join(unpropped)))
            if unknown:
                propagation_unknown += 1
                tags += "   [PROPAGATION UNKNOWN: git status failed in %s]" % "+".join(unknown)
                warnings.append("%s: %s" % (pname, UNKNOWN_ADVICE % ", ".join(unknown)))
            if nogit:
                tags += "   [NO-GIT: %s]" % "+".join(nogit)
                where = dict(zip(proles, (a, b)))
                warnings.append("%s: NO-GIT -- the %s copy is outside any git repo (%s), so its propagation "
                                "cannot be assessed (a deleted .git, or a --pairs-json path at a plain copy?). "
                                "Warned, not failed: a retargeted pair table may point at a non-repo copy on "
                                "purpose." % (pname, "+".join(nogit),
                                              ", ".join(where[r].as_posix() for r in nogit)))
            print("%-18s IN-SYNC%s" % (pname, tags))
    # WATCHED leg (G#67): single-copy artifacts have no twin to hash against, so content
    # parity is undefined -- commit status is the ONLY propagation signal. Members are
    # enumerated live from the directory, never a hand-list.
    if not args.no_watched:
        print("-- watched (single-copy; commit status is the only propagation signal) --")
        for wname, wdir in watched.items():
            if not wdir.is_dir():
                print("%-18s MISSING (%s)" % (wname, wdir))
                drift += 1
                continue
            dirty = dirty_paths(wdir)
            if dirty is None:
                print("%-18s NO-GIT" % wname)
                warnings.append("%s: watched dir is outside any git repo (%s) -- propagation cannot be assessed" % (wname, wdir))
            elif isinstance(dirty, GitStatusFailed):   # BEFORE `elif dirty:` -- it is truthy
                propagation_unknown += 1
                print("%-18s [PROPAGATION UNKNOWN: %s]" % (wname, dirty.describe()))
                warnings.append("%s: %s" % (wname, UNKNOWN_ADVICE % ("%s (%s)" % (wdir, dirty.label()))))
            elif dirty:
                unpropagated += 1
                print("%-18s NOT PROPAGATED   [uncommitted: %d file(s)]" % (wname, len(dirty)))
                shown = ", ".join(dirty[:5]) + (" (+%d more)" % (len(dirty) - 5) if len(dirty) > 5 else "")
                warnings.append("%s: NOT PROPAGATED -- single-copy artifact(s) with uncommitted changes: %s. Commit them; "
                                "no twin exists to recover from and the other machine's pull would not carry this." % (wname, shown))
            else:
                print("%-18s COMMITTED" % wname)
    # COMMANDS leg (G#299). Same report loop as skills, but each command's expected role
    # set is derived per-command: only published commands carry a public copy, and an
    # unpublished one prints NOT-PUBLISHED rather than counting as drift, so the verdict
    # says what it does and does not cover.
    if not args.no_commands:
        print("-- commands (G#299) --")
        crows = command_survey(Path(args.commands_live_root), cmd_mirrors,
                               Path(args.commands_public_root), only=args.skill,
                               sanctions=sanctions)
        if not crows:
            print("(no commands found)")
        for fname, state, ok, published in crows:
            print("%-18s %s" % (Path(fname).stem, state))
            if not ok:
                drift += 1
                warnings.append("command %s: %s -- adjudicate direction, then propagate by hand "
                                "(commands have no --apply path yet)" % (fname, state))
        npub = sum(1 for _, _, _, p in crows if p)
        print("(%d command(s): %d published 3-way, %d live+mirror only)"
              % (len(crows), npub, len(crows) - npub))

    # OUT-OF-ROSTER HARNESS leg (G#336). Enumerated and REPORTED, never policed -- see the
    # ALT_HARNESS_ROOTS comment for why byte-identity is the wrong contract here. This leg
    # does not touch the exit code; what it fixes is that the verdict can no longer read a
    # bare "ALL IN SYNC" over a copy this roster never looked at.
    alt_rows = []
    if not args.no_alt:
        alt_rows = alt_harness_survey(alt_roots, roots["live"], only=args.skill)
        print("-- out-of-roster harness copies (G#336: enumerated, NOT policed) --")
        if not alt_rows:
            print("(none found)")
        for harness, name, state in alt_rows:
            print("%-18s %-8s %s" % (name, harness, state))
        if alt_rows:
            ndiff = sum(1 for _, _, s in alt_rows if s == "DIFFERS")
            nalt = sum(1 for _, _, s in alt_rows if s == "ALT-ONLY")
            print("(%d out-of-roster copy(ies): %d DIFFERS, %d ALT-ONLY -- none policed by this roster)"
                  % (len(alt_rows), ndiff, nalt))
            warnings.append("G#336: %d out-of-roster harness copy(ies) enumerated (%d differ from the "
                            "live roster copy). This roster does not police them; any IN-SYNC verdict "
                            "below is scoped to the 3-way roster only." % (len(alt_rows), ndiff))

    if warnings:
        print("-- warnings --")
        for w in warnings:
            print("  ! " + w)
    # A PROPAGATION UNKNOWN item is neither clean nor an uncommitted edit: it keeps the run
    # off ALL IN SYNC and off exit 0, and is counted on its own, never folded into either.
    # So does a PUBLIC DENYLIST HIT: a leak candidate already in the public repo was a warning
    # under ALL IN SYNC at exit 0 until 2026-10-29, and the verdict line is what gets read.
    in_sync = drift == 0 and unpropagated == 0 and propagation_unknown == 0
    clean = in_sync and not public_leaks
    unknown_clause = ("%d item(s) PROPAGATION UNKNOWN -- git could not answer for the copy's own repo "
                      "(see the warnings); repair the repo(s) or point the root at the real checkout, "
                      "then re-report" % propagation_unknown)
    if clean:
        verdict = "ALL IN SYNC"
    elif in_sync:
        verdict = "CONTENT IN SYNC"   # held off ALL IN SYNC by the public-leak clause below alone
    elif drift == 0:
        if unpropagated:
            verdict = ("CONTENT IN SYNC, but %d item(s) NOT PROPAGATED -- commit the uncommitted "
                       "copies, then re-report" % unpropagated)
            if propagation_unknown:
                verdict += "; " + unknown_clause
        else:
            verdict = "CONTENT IN SYNC, but " + unknown_clause
    else:
        verdict = ("%d item(s) drifted -- adjudicate direction (mtimes+git above are advisory), "
                   "then --apply per skill" % drift)
        if unpropagated:
            verdict += "; %d item(s) NOT PROPAGATED (uncommitted)" % unpropagated
        if propagation_unknown:
            verdict += "; %d item(s) PROPAGATION UNKNOWN (git could not answer)" % propagation_unknown
    # The leak LEADS the verdict, whatever else it carries: it is the one finding already public.
    if public_leaks:
        verdict = ("PUBLIC DENYLIST HIT -- %d hit(s) in the public copy of %s: a leak candidate in the public "
                   "repo; generalize the line(s) named in the warnings in the public copy, run the public gate "
                   "(%s), then re-report. Otherwise: %s"
                   % (sum(n for _, n in public_leaks),
                      ", ".join("%s (%d)" % leak for leak in public_leaks), DESTINATION_GATE_NAME, verdict))
    # The opt-out skips a check, so the verdict says so with its count (G#493) -- a skipped
    # check never reads as a bare green.
    if unversioned_skipped:
        verdict += (" -- propagation NOT ASSESSED for %d mirror/public copy(ies) outside any git repo "
                    "(--allow-unversioned-roots)" % unversioned_skipped)
    # G#336 verdict scoping: an unqualified "ALL IN SYNC" over a four-copy estate is the
    # silent-scope bug itself -- the green was always a 3-of-4 claim that read as total.
    # While any out-of-roster copy exists the verdict names its own denominator.
    if alt_rows:
        ndiff = sum(1 for _, _, s in alt_rows if s == "DIFFERS")
        verdict = ("%s -- SCOPED TO THE 3-WAY ROSTER: %d out-of-roster harness copy(ies) "
                   "enumerated (%d differ), none policed" % (verdict, len(alt_rows), ndiff))
    print("verdict: %s" % verdict)
    sys.exit(0 if clean else 1)


if __name__ == "__main__":
    main()
