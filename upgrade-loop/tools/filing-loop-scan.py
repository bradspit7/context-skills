# -*- coding: utf-8 -*-
"""Measure the inbox->docket filing loop. G#54: script + cohort published. This script computes
arrivals, kernels, half-window trend, origin split, disposition and conversion OVER ITS OWN
COHORT (roadmap.md + archive/*.md, deduped by id). Two caveats before citing it:
  * figures move as the corpus moves -- a filing committed after a run changes arrivals,
    kernels and the trend, so quote a figure WITH the date/HEAD it was computed at.
  * the Open-candidates SECTION count (the docket's headline 'N open') is a different
    denominator from this script's all-files id count; do not mix them in one sentence.
The reflection-loop zero rate is NOT computed here (run `python ~/.claude/upgrade-ledger.py`).
Known gaps, unfixed: compound-id rows (`- **G#a/G#b**`) match nothing, and the U+2716
retired marker is unhandled.

Cohort: every DOCKET-INBOX-*.md add-event in git history, and every G# row in
roadmap.md + archive/*.md. No sampling.

ROW DISPOSITION -- the discriminator a naive scan gets wrong (fixed 2026-07-26 after an
external review; v1 of this file carried the defect):
  * the HEAD marker decides -- the emoji immediately after `- **G#N** `.
  * a row whose head is open BUT whose body carries a BOLDED `**<check> RESOLVED ...**`
    closure clause is CLOSED (the marker was never flipped -- G#294/G#297/G#298).
  * a bare check-mark elsewhere in the body is NOT a closure: rows quote other rows'
    markers as subject matter (G#204 contains "`G#163 <check> RESOLVED`") and carry
    per-sub-item markers (G#2). v1 searched the first 240 chars for any check and so
    falsely CLOSED G#204 + G#2 and falsely OPENED G#294/G#297/G#298.
Both directions are pinned by `--selftest` against those exact rows, so the selftest runs only
against the source setup's own docket; elsewhere it stops at the first row it cannot find.
The docket is read from UPGRADE_LOOP_REPO, else the folder above this one.
"""
import io, os, re, subprocess, collections, sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CHECK, CROSS = u"✅", u"❌"
ROW = re.compile(u"^- \\*\\*(G#\\d+)\\*\\*\\s*(\\S*)")
BODY_CLOSE = re.compile(u"\\*\\*\\s*" + CHECK + u"\\s*(RESOLVED|SHIPPED|DONE|CLOSED)")
# A REOPEN in the head SUPERSEDES any body closure clause: G#295/G#296 carry a bolded
# `**<check> RESOLVED 2026-07-24**` in the body AND a head reading `**REOPENED ...**`.
# Whichever rule fires first wins, so this must be tested BEFORE BODY_CLOSE.
HEAD_REOPEN = re.compile(u"^- \\*\\*G#\\d+\\*\\*\\s*\\S*\\s*\\*\\*(REOPENED|PARTIAL)\\b")
ROOT = os.environ.get("UPGRADE_LOOP_REPO") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def classify(line):
    """Return (gid, 'resolved'|'retired'|'open') for one docket row line, else (None, None)."""
    m = ROW.match(line)
    if not m:
        return None, None
    gid, marker = m.group(1), m.group(2)
    if marker.startswith(CHECK):
        return gid, "resolved"
    if marker.startswith(CROSS):
        return gid, "retired"
    if HEAD_REOPEN.match(line):          # REOPENED/PARTIAL head beats any body closure
        return gid, "open"
    if BODY_CLOSE.search(line):          # head never flipped, body carries the closure
        return gid, "resolved"
    return gid, "open"


def load_ids():
    files = [os.path.join(ROOT, "roadmap.md")]
    adir = os.path.join(ROOT, "archive")
    if os.path.isdir(adir):
        files += [os.path.join(adir, x) for x in sorted(os.listdir(adir)) if x.endswith(".md")]
    ids, origin, seen = {}, collections.Counter(), set()
    for path in files:
        try:
            txt = io.open(path, encoding="utf-8").read()
        except Exception:
            continue
        for line in txt.split("\n"):
            gid, st = classify(line)
            if not gid:
                continue
            if gid not in ids or (ids[gid] == "open" and st != "open"):
                ids[gid] = st
            if gid not in seen:
                seen.add(gid)
                origin["inbox" if "DOCKET-INBOX" in line else "self"] += 1
    return ids, origin


def selftest():
    """G#59 both directions, against the real rows that broke v1."""
    road = io.open(os.path.join(ROOT, "roadmap.md"), encoding="utf-8").read().split("\n")
    by = {}
    for l in road:
        g, st = classify(l)
        if g and g not in by:
            by[g] = st
    cases = [("G#204", "open", "quotes another row's marker as subject matter"),
             ("G#2", "open", "carries per-sub-item markers, no row-level closure"),
             ("G#294", "resolved", "bolded body closure, head never flipped"),
             ("G#297", "resolved", "bolded body closure, head never flipped"),
             ("G#298", "resolved", "bolded body closure, head never flipped"),
             ("G#266", "resolved", "head marker IS the check"),
             ("G#276", "open", "PARTIAL head -- one declared Target leg still unlanded"),
             ("G#295", "open", "REOPENED head SUPERSEDES its bolded body closure"),
             ("G#296", "open", "REOPENED head SUPERSEDES its bolded body closure"),
             ("G#317", "resolved", "flipped by the G#72 pass -- head marker is the check")]
    bad = 0
    for gid, want, why in cases:
        got = by.get(gid)
        ok = got == want
        bad += 0 if ok else 1
        print("  %s %-7s want=%-8s got=%-8s  (%s)" % ("PASS" if ok else "FAIL", gid, want, got, why))
    print("\nselftest: %d failed" % bad)
    return 1 if bad else 0


def git(*a):
    # -C ROOT so this runs from ANY cwd: without it the git calls return nothing in a
    # foreign directory and main() died on an empty day list (caught by the G#155 review).
    return subprocess.run(["git", "-C", ROOT] + list(a), capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout


def main():
    out = git("log", "--all", "--diff-filter=A", "--format=@%h|%ad", "--date=short",
              "--name-only", "--", "DOCKET-INBOX-*.md")
    sha = date = None
    seen, uniq = set(), []
    for line in out.split("\n"):
        line = line.strip()
        if line.startswith("@"):
            sha, date = line[1:].split("|")
        elif line.startswith("DOCKET-INBOX") and sha and (sha, line) not in seen:
            seen.add((sha, line))
            uniq.append((date, sha, line))

    byday = collections.Counter(d for d, _, _ in uniq)
    days = sorted(byday)
    print("1. INBOX ARRIVALS (every add-event in history, n=%d)" % len(uniq))
    print("   window %s .. %s over %d filing days" % (days[0], days[-1], len(days)))
    for d in days:
        print("     %s  %s (%d)" % (d, "#" * byday[d], byday[d]))

    kern = 0
    for d, s, f in uniq:
        blob = git("show", "%s:%s" % (s, f))
        n = len(re.findall(r"(?m)^##\s+Candidate", blob))
        kern += n if n else len(re.findall(r"(?m)^##\s+", blob))
    print("\n2. KERNELS: %d across %d filings (mean %.1f)" % (kern, len(uniq), kern / float(len(uniq))))

    h = len(days) // 2
    a = [byday[k] for k in days[:h]]
    b = [byday[k] for k in days[h:]]
    ra, rb = sum(a) / float(len(a)), sum(b) / float(len(b))
    print("\n3. TREND (filings per filing-day, window halves)")
    print("   %s..%s = %.2f   ->   %s..%s = %.2f   [%s]"
          % (days[0], days[h - 1], ra, days[h], days[-1], rb,
             "DECELERATING" if rb < ra else "ACCELERATING"))
    print("   caveat: the final day may be partial; zero-filing days are absent from the window.")

    ids, origin = load_ids()
    tot = origin["inbox"] + origin["self"]
    print("\n4. ORIGIN SPLIT (n=%d rows)" % tot)
    print("   self-originated (central session): %4d (%.0f%%)" % (origin["self"], 100.0 * origin["self"] / tot))
    print("   from an inbox filing:              %4d (%.0f%%)" % (origin["inbox"], 100.0 * origin["inbox"] / tot))

    c = collections.Counter(ids.values())
    print("\n5. DISPOSITION (n=%d ids)" % len(ids))
    for k in ("open", "resolved", "retired"):
        print("     %-9s %d" % (k, c.get(k, 0)))
    closed = c.get("resolved", 0) + c.get("retired", 0)
    print("   CONVERSION: %d of %d = %.0f%%   BACKLOG: %d open"
          % (closed, len(ids), 100.0 * closed / len(ids), c.get("open", 0)))
    print("\n   NOTE: the reflection-loop zero rate is NOT computed here --")
    print("         run `python ~/.claude/upgrade-ledger.py` and cite that separately.")
    return 0


if __name__ == "__main__":
    sys.exit(selftest() if "--selftest" in sys.argv else main())
