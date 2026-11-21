#!/usr/bin/env python
"""verify-scope.py -- how much of the test tier a merge's verify must run (device-sync Step 1a step 5).

WHY. An arrival's merge used to run only the suites reading the conflicted files whenever every
conflict was in a handoff or docket record. Which files conflicted is the wrong question: git merges
interacting code changes without a conflict, beside one in HANDOFF.md, and the combination can break
what each side passed on its own (Codex review of af184fb, P1). The question is what each SIDE changed
since the merge base. When one side changed nothing but context records, the merge is the other side's
tree plus those records, and the other side was verified where it was made: the suites reading those
records are the whole question. When both sides changed anything else, their changes can interact, and
the verify is the whole quick tier.

CONTEXT RECORDS. A HANDOFF*.md; the docket (roadmap*.md, docket*.md, never a DOCKET-INBOX filing);
their archived history (archive/HANDOFF-history-2026-11.md, roadmap-closed-*.md: the same names); a
memory note or its index (a .md under a memory/ folder, or a MEMORY.md). Anything else, markdown
included (a SKILL.md is instructions a model runs), is not.

Usage:
  python verify-scope.py [--repo DIR] [--commit SHA]     (default: HEAD, the merge just committed)

Prints one line per side, then exactly one verdict:
  SCOPE narrow <name>...   run only the suites reading these file names (the records-only side's files,
                           so every conflicted file is among them)
  SCOPE whole              run the whole quick tier
Exit 0 with a verdict, 2 when it cannot decide (not a two-parent merge, several merge bases, git
failed), with no verdict line. Anything but a SCOPE narrow line means the whole tier.
"""
import argparse
import re
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

EXIT_VERDICT = 0
EXIT_UNDECIDED = 2
SHOWN = 6

_RECORD_NAME_RE = re.compile(r"^(?:handoff[^/]*|roadmap[^/]*|(?!docket-inbox)docket[^/]*|memory)\.md$", re.I)
_MEMORY_DIRS = {"memory"}


class Undecided(Exception):
    pass


def git(repo, *args):
    try:
        p = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, encoding="utf-8",
                           errors="replace", timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Undecided("git %s could not run: %s" % (" ".join(args), exc))
    if p.returncode != 0:
        raise Undecided("git %s failed: %s" % (" ".join(args), (p.stderr or "").strip()))
    return p.stdout


def is_context_record(path):
    parts = path.replace("\\", "/").split("/")
    name = parts[-1]
    if not name.lower().endswith(".md"):
        return False
    if _RECORD_NAME_RE.match(name):
        return True
    return any(p.lower() in _MEMORY_DIRS for p in parts[:-1])


def changed(repo, base, side):
    out = git(repo, "diff", "--name-only", "--no-renames", "-z", base, side)
    return sorted(p for p in out.split("\0") if p)


def scope(repo, commit):
    """(side report lines, verdict line)."""
    sha = git(repo, "rev-parse", "--verify", "%s^{commit}" % commit).strip()
    parents = git(repo, "rev-list", "--parents", "-n", "1", sha).split()[1:]
    if len(parents) != 2:
        raise Undecided("%s has %d parent(s): not a two-parent merge" % (sha[:12], len(parents)))
    bases = git(repo, "merge-base", "--all", parents[0], parents[1]).split()
    if len(bases) != 1:
        raise Undecided("%s has %d merge bases: no one base to diff each side against" % (sha[:12], len(bases)))
    base = bases[0]
    report, records_only = [], []
    for label, side in (("local", parents[0]), ("remote", parents[1])):
        paths = changed(repo, base, side)
        other = [p for p in paths if not is_context_record(p)]
        head = "side %s %s: %d path(s) since merge base %s" % (label, side[:12], len(paths), base[:12])
        if paths and not other:
            records_only.append(paths)
            report.append(head + ", all context records")
        else:
            more = " (+%d more)" % (len(other) - SHOWN) if len(other) > SHOWN else ""
            report.append(head + ", %d not context records: %s%s" % (len(other), ", ".join(other[:SHOWN]), more))
    if not records_only:
        return report, "SCOPE whole"
    names = sorted({p.rsplit("/", 1)[-1] for paths in records_only for p in paths})
    return report, "SCOPE narrow " + " ".join(names)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Say whether a merge's verify can run only the suites reading "
                                             "its context records (SCOPE narrow) or needs the whole tier.")
    ap.add_argument("--repo", default=".", help="repository path (default: current directory)")
    ap.add_argument("--commit", default="HEAD", help="the two-parent merge commit (default: HEAD)")
    args = ap.parse_args(argv)
    try:
        report, verdict = scope(args.repo, args.commit)
    except Undecided as exc:
        print("verify-scope: cannot decide, so run the whole tier: %s" % exc, file=sys.stderr)
        return EXIT_UNDECIDED
    for line in report:
        print(line)
    print(verdict)
    return EXIT_VERDICT


if __name__ == "__main__":
    sys.exit(main())
