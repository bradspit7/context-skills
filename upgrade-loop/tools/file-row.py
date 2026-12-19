#!/usr/bin/env python3
"""File adjudicated inbox candidates into roadmap.md as numbered docket rows.

Ingest is "allocate ids, merge into the docket, delete the file". Doing that by hand
across a 142-file backlog means ~100 hand-edits to a 650 KB file, each one a chance to
clobber a neighbouring row -- so the merge is mechanised and the JUDGMENT is not. This
tool never decides what to file, only how; dispositions come from a human read of the
filing (G#259/G#537: a filer's verdict and a triager's verdict are both provisional).

Rows are read from a JSON file: a list of objects with
    marker  one of the docket's severity glyphs (default the medium marker)
    title   the row's bolded head claim, no trailing period
    body    the row's prose, already in docket style
    source  the DOCKET-INBOX filename the candidate came from
    project source project label, e.g. "Example-Website"
    date    the filing's own date, e.g. "2026-08-10"

Ids are allocated from roadmap.md's own `<!-- next-goal-id -->` marker, sequentially,
and the marker is bumped in the same write -- the counter and the rows can never
disagree because nothing else can interleave between them.

VERIFIED, both directions (G#59), before the write lands:
  - the docket's own parser reports exactly len(rows) more OPEN rows and the same
    number of closed rows (filing never changes an existing row's state)
  - no duplicate id is introduced, and every allocated id is absent beforehand
  - every pre-existing row survives byte-identically
  - the new counter is exactly old + len(rows)

SELF-ORIGINATED ROWS (--self). Not every row comes from an inbox filing: a kernel
measured by the session itself has no DOCKET-INBOX file behind it. Rendering one through
the ingest path stamps `ingested from <file>` anyway, which asserts a pointer that
resolves nowhere AND makes split-candidates.py relocate the row's body out of the docket
on the strength of a provenance claim that was never true. `--self` renders
`_(filed YYYY-MM-DD)_` instead and drops the `source` requirement; the row's origin
clause defaults to "self-originated -- not an inbox ingest" and is overridable per row
with an `origin` key.

The self-mode provenance check is VERIFIED IN BOTH DIRECTIONS against
split-candidates.py's OWN `INGEST_RE` -- imported, never re-typed, so the two tools
cannot drift apart behind a keep-in-sync comment (G#415).

Usage:
  python file-row.py --rows rows.json [--dry-run]
  python file-row.py --rows rows.json --self [--dry-run]
  python file-row.py --selftest

Exit 0 filed (or a clean dry run), 1 a check refused, 3 the docket changed while the
filing was prepared (nothing written; re-run against the current docket).
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import types
from datetime import date
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# The central tooling repo: UPGRADE_LOOP_REPO, else the folder above this one.
REPO = Path(os.environ.get("UPGRADE_LOOP_REPO") or Path(__file__).resolve().parents[1])
DOCKET = REPO / "roadmap.md"
COUNTER_RE = re.compile(r"<!-- next-goal-id: (\d+) -->")
ROW_RE = re.compile(r"^- \*\*G#(\d+)\*\*[ \t]+(\S)", re.M)

# WHERE A FILED ROW GOES. U6 (2026-10-11, `8b971fc`) left the docket with exactly two
# sections: `## Open — pick up here`, ordered by VALUE (the queue top-up reads the FIRST
# open row as the highest-value one), and `## Closed`. A filed row is new and unranked, so
# it goes at the END of the open section, immediately before `## Closed`. Inserting it at
# the top, as the pre-U6 layout did, would silently promote it over every ranked row.
#
# The PRE-U6 layout (`## Open candidates ...` + a standing `> ` blockquote, newest rows at
# the top) is deliberately NOT accepted, for two reasons. (1) DOCKET is this repo's
# roadmap.md and nothing else, and U6 removed that layout from it, so a branch for it would
# be reachable only from a selftest fixture -- which is exactly how this defect hid: from
# 2026-10-11 every real filing refused with "could not locate the open-candidates anchor"
# while the selftest stayed ALL GREEN on old-layout fixtures (measured 2026-10-31). (2) The
# two layouts put a filed row at OPPOSITE ends, so accepting both would make the insertion
# point depend on which heading happened to be present. The old heading is recognised only
# to NAME it in the refusal.
OPEN_HEADING = "## Open — pick up here"
CLOSED_HEADING = "## Closed"
OPEN_HEAD_RE = re.compile("^" + re.escape(OPEN_HEADING) + r"\b[^\n]*$", re.M)
CLOSED_HEAD_RE = re.compile("^" + re.escape(CLOSED_HEADING) + r"\b[^\n]*$", re.M)
SECTION_HEAD_RE = re.compile(r"^## [^\n]*$", re.M)
PRE_U6_HEAD_RE = re.compile(r"^## Open candidates[^\n]*$", re.M)
MEDIUM = "\U0001F7E1"
CODE_SPAN_RE = re.compile(r"`[^`]*`")


def _bold_count(text):
    """Count bold delimiters over the MARKDOWN layer, not the raw bytes.

    A `**` inside a backticked code span is not emphasis -- markdown does not render it --
    so counting raw bytes measures a strictly larger layer that also contains regex
    literals. That is exactly G#662, and this run was in the middle of FILING G#662 when
    its own balance check refused the row for this reason: the assertion was true of the
    bytes and false of the claim. Normalize the haystack to the layer being asserted about.
    """
    return CODE_SPAN_RE.sub("", text).count("**")


def _atomic():
    """One shared definition (G#651); a second copy here would be the G#415 trap."""
    spec = importlib.util.spec_from_file_location(
        "atomic_write", str(Path(__file__).resolve().parent / "atomic_write.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.atomic_write_text


atomic_write_text = _atomic()

# Exit status for a lost race, distinct from 1 (a check refused), so a caller can tell
# "re-run me" from "your rows are wrong".
EXIT_CONFLICT = 3


def write_if_unchanged(path, expected, out):
    """Replace `path` with `out` only while it still holds `expected`; False if it moved.

    The filer reads the docket once, allocates ids and runs every verify check against that
    snapshot. atomic_write_text stops a TRUNCATED docket, not a STALE one: without this, a
    second filing (or any edit) landing between the read and the replace was silently
    overwritten while both callers printed WROTE (Codex 20261031-155607-5923f6 reproduced
    it through main()). Several sessions share this checkout, so the docket can move under
    a filing. Re-reading right before the replace narrows the window from the whole
    compute-and-verify pass to the instant between this read and the rename; a lock would
    not close it either, since an Edit-tool write to roadmap.md takes no lock.
    """
    if Path(path).read_bytes() != expected.encode("utf-8"):
        return False
    atomic_write_text(path, out)
    return True


def _cd():
    spec = importlib.util.spec_from_file_location(
        "count_docket", str(Path(__file__).resolve().parent / "count-docket.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _ingest_stamp_re():
    """split-candidates.py's OWN relocation predicate, imported rather than re-typed.

    The self-mode check asserts a filed row will NOT be relocated. That is a claim about
    what split-candidates.py does, so it has to be asked of split-candidates.py; a second
    copy of the regex here would drift silently behind a KEEP-IN-SYNC comment and this
    check would go on passing against a predicate nothing uses (G#415).
    """
    spec = importlib.util.spec_from_file_location(
        "split_candidates", str(Path(__file__).resolve().parent / "split-candidates.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.INGEST_RE


SELF_ORIGIN = "self-originated \u2014 not an inbox ingest"


# --- G#846: the GLOBAL-RULEBOOK BAR ----------------------------------------
#
# The bar (a row may Target the always-loaded rulebook only on a declared second bite or
# as structurally unscopeable) lives in upgrade_bar.py, so the project-side filer
# (`file-inbox.py --lesson`) and this central ingest enforce ONE copy. Loaded from
# UPGRADE_LOOP_SCRIPTS, else ~/.claude, where it installs flat. A mutation battery that
# rewrites a repo's copy must point UPGRADE_LOOP_SCRIPTS at that copy's folder: a suite
# reading the installed copy would score every mutation a survivor.
# Loaded by compile+exec, not a bytecode cache, so a same-size mutation is always seen
# (G#130). Legacy rows filed before the ruling are grandfathered: this refuses new
# filings only, and never rewrites old rows in bulk.
def _bar():
    path = Path(os.environ.get("UPGRADE_LOOP_SCRIPTS") or Path.home() / ".claude") / "upgrade_bar.py"
    mod = types.ModuleType("upgrade_bar")
    mod.__file__ = str(path)
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), mod.__dict__)
    return mod


bar_violation = _bar().bar_violation
# The refusal's fixed prefix, ONE constant: the selftest tells the bar's refusal from the
# anchor's by it, and a second hand-typed copy would drift silently (G#444).
BAR_REFUSAL = "REFUSED -- the G#846 global-rulebook bar"


def render(row, gid, today, self_mode=False):
    """One docket row, in the estate's own ingested-candidate shape."""
    if self_mode:
        return (
            "- **G#%d** %s **CANDIDATE (%s %s, %s) \u2014 %s** %s "
            "_(filed %s)_" % (
                gid, row.get("marker") or MEDIUM, row["project"], row["date"],
                row.get("origin") or SELF_ORIGIN, row["title"].rstrip(". "),
                row["body"].strip(), today))
    return (
        "- **G#%d** %s **CANDIDATE (%s %s, ingested from `%s`) — %s** %s "
        "_(ingested %s from `%s`)_" % (
            gid, row.get("marker") or MEDIUM, row["project"], row["date"],
            row["source"], row["title"].rstrip(". "), row["body"].strip(),
            today, row["source"]))


def insertion_point(src):
    """Offset of the `## Closed` heading line: filed rows go immediately before it.

    Refuses (SystemExit, naming what it looked for and what it found) unless the post-U6
    shape is unambiguous: exactly one open heading, exactly one closed heading AFTER it, and
    no other `## ` heading between them. With a heading in between, "the end of the open
    section" and "immediately before `## Closed`" stop being the same place, and guessing
    which one was meant is how a row lands in the wrong section. Never falls back to EOF.
    """
    want = "exactly one %r heading followed by exactly one %r heading" % (
        OPEN_HEADING, CLOSED_HEADING)
    opens = list(OPEN_HEAD_RE.finditer(src))
    closes = list(CLOSED_HEAD_RE.finditer(src))
    if len(opens) != 1 or len(closes) != 1:
        found = "found %d open and %d closed heading(s)" % (len(opens), len(closes))
        if PRE_U6_HEAD_RE.search(src):
            found += ("; this is the PRE-U6 `## Open candidates` layout, which this tool no "
                      "longer files into (see the comment above OPEN_HEADING)")
        raise SystemExit("could not locate the open-section anchor: looked for %s; %s"
                         % (want, found))
    o, c = opens[0], closes[0]
    if c.start() < o.end():
        raise SystemExit("could not locate the open-section anchor: looked for %s; the "
                         "closed heading comes BEFORE the open one" % want)
    between = [h.group(0) for h in SECTION_HEAD_RE.finditer(src, o.end(), c.start())]
    if between:
        raise SystemExit("could not locate the open-section anchor: looked for %s; %d other "
                         "heading(s) sit between them, so the end of the open section is "
                         "ambiguous: %r" % (want, len(between), between))
    return c.start()


def apply_rows(src, rows, today, self_mode=False):
    """Return (new_text, allocated_ids). Pure -- writes nothing."""
    # G#846 bar: refuse BEFORE allocating an id, so a refused filing leaves the
    # counter untouched and can simply be re-run once the gate is stated.
    bad = [(r, bar_violation(r)) for r in rows]
    bad = [(r, why) for r, why in bad if why]
    if bad:
        lines = [BAR_REFUSAL + " is not cleared by %d row(s):" % len(bad)]
        for r, why in bad:
            lines.append("  %r" % ((r.get("title") or "<untitled>")[:70]))
            lines.append("    %s" % why)
        raise SystemExit("\n".join(lines))
    m = COUNTER_RE.search(src)
    if not m:
        raise SystemExit("no <!-- next-goal-id --> marker in %s" % DOCKET)
    start = int(m.group(1))
    ids = list(range(start, start + len(rows)))
    # The open section separates rows with a blank line; the filed block keeps that between
    # its own rows and on both sides (a section whose last row abuts `## Closed` gets one).
    rendered = "\n\n".join(render(r, g, today, self_mode) for r, g in zip(rows, ids))

    pos = insertion_point(src)
    lead = "" if src[:pos].endswith("\n\n") else "\n"
    out = src[:pos] + lead + rendered + "\n\n" + src[pos:]
    out = COUNTER_RE.sub("<!-- next-goal-id: %d -->" % (start + len(rows)), out, count=1)
    return out, ids


def verify(src, out, rows, ids, cd, today=None, self_mode=False):
    checks = []
    before, after = cd.count(src), cd.count(out)
    checks.append(("open rows increased by exactly the number filed",
                   after["open"] - before["open"] == len(rows)))
    checks.append(("closed rows unchanged (filing never restates an existing row)",
                   after["closed"] == before["closed"]))
    checks.append(("no duplicate ids introduced", not after["duplicate_ids"]))
    old_ids = {int(x) for x, _ in ROW_RE.findall(src)}
    checks.append(("every allocated id was absent beforehand",
                   not (set(ids) & old_ids)))
    checks.append(("every allocated id is present afterwards",
                   set(ids) <= {int(x) for x, _ in ROW_RE.findall(out)}))
    checks.append(("the counter advanced by exactly the number filed",
                   int(COUNTER_RE.search(out).group(1))
                   - int(COUNTER_RE.search(src).group(1)) == len(rows)))
    # accepts-good: nothing that was already there moved or changed. A row ends at the next
    # row OR the next `## ` heading: the open section's last row is followed by
    # `## Closed`, and a chunk that ran on into the heading would not survive an insertion
    # placed (correctly) between the two.
    old_rows = [c for c in re.split(r"(?=^- \*\*G#\d+\*\*|^## )", src, flags=re.M)
                if c.startswith("- **G#")]
    checks.append(("every pre-existing row survives byte-identically",
                   all(r in out for r in old_rows)))
    # Every OTHER byte, which the row check above cannot see: it is a membership test, so a
    # filing that also moved a neighbour or touched a heading still passes it. Put the
    # counter back and the output must be the source plus ONE contiguous span, holding the
    # filed rows, in order, and nothing else -- no other row head and no heading.
    old_marker = COUNTER_RE.search(src).group(0)
    rev = COUNTER_RE.sub(lambda _m: old_marker, out, count=1)
    p = len(os.path.commonprefix([src, rev]))
    s = len(os.path.commonprefix([src[p:][::-1], rev[p:][::-1]]))
    span = rev[p:len(rev) - s]
    checks.append(("every other byte is unchanged (one contiguous insertion holding "
                   "exactly the filed rows, plus the counter)",
                   p + s == len(src)
                   and [int(x) for x, _ in ROW_RE.findall(span)] == list(ids)
                   and bool(ids) and span.strip().startswith("- **G#%d**" % ids[0])
                   and not SECTION_HEAD_RE.search(span)))
    # Position: below every row already in the open section and immediately above
    # `## Closed`, so a filed row never jumps the value order the queue top-up reads.
    idset = set(ids)
    starts = [(m.start(), int(m.group(1))) for m in ROW_RE.finditer(out)]
    filed_at = [at for at, g in starts if g in idset]
    heads = list(SECTION_HEAD_RE.finditer(out))
    above = [h for h in heads if filed_at and h.start() < min(filed_at)]
    below = [h for h in heads if filed_at and h.start() > max(filed_at)]
    checks.append(("every filed row sits at the END of the open section, in order, "
                   "immediately before `%s`" % CLOSED_HEADING,
                   bool(above) and bool(below)
                   and bool(OPEN_HEAD_RE.match(above[-1].group(0)))
                   and bool(CLOSED_HEAD_RE.match(below[0].group(0)))
                   and [g for _, g in starts if g in idset] == list(ids)
                   and all(at < min(filed_at) for at, g in starts
                           if g not in idset and above[-1].start() < at < below[0].start())))
    # Byte-exact I/O reads a CRLF docket faithfully, and a filed row is LF -- so filing
    # into one would mix line endings without any check above noticing. Refuse instead.
    checks.append(("the docket is LF-only (a filed LF row would mix line endings into it)",
                   "\r" not in src))
    # Provenance, and the direction flips with the mode -- both arms asserted (G#59).
    filed_lines = [l for l in out.split("\n")
                   if any(l.startswith("- **G#%d**" % g) for g in ids)]
    checks.append(("every filed row was located for the provenance check",
                   len(filed_lines) == len(rows)))
    if self_mode:
        stamp = "_(filed %s)_" % today
        checks.append(("every filed row carries its self-originated filing stamp",
                       bool(filed_lines) and len(filed_lines) == len(rows)
                       and all(stamp in l for l in filed_lines)))
        # The load-bearing arm: an ingest stamp on a self-originated row points at a file
        # that does not exist AND makes split-candidates.py relocate the body out of the
        # docket. Asked of split-candidates' own predicate, not a local copy of it.
        ingest_re = _ingest_stamp_re()
        checks.append(("no filed row carries an ingest stamp "
                       "(it would resolve nowhere and trip relocation)",
                       bool(filed_lines) and len(filed_lines) == len(rows)
                       and not any(ingest_re.search(l) for l in filed_lines)))
    else:
        # .get, not [] -- a self-originated row scored under ingest mode must FAIL this
        # check, not raise. A guard that crashes aborts the run before the later arms and
        # reports a traceback where it owes a FAIL (G#348).
        checks.append(("every filed row carries its source filing",
                       all(("ingested from `%s`" % r.get("source")) in out for r in rows)))
    # Scoped to the rows THIS run renders. The live docket carries 24 pre-existing row
    # lines with an odd `**` count; scoring every row in the output would make a real
    # check permanently red for someone else's defect, and this tool must not silently
    # rewrite rows it was not asked to touch. (Second time this scoping error was made
    # in one session -- the first was rotate-docket.py's identical check.)
    filed = {"G#%d" % g for g in ids}
    checks.append(("every FILED row is bold-balanced",
                   all(_bold_count(l) % 2 == 0
                       for l in out.split("\n")
                       if any(l.startswith("- **%s**" % f) for f in filed))))
    return checks


def selftest():
    cd = _cd()
    ok = True

    def expect(n, c):
        nonlocal ok
        print("%s %s" % ("PASS" if c else "FAIL", n))
        ok = ok and c

    # The POST-U6 layout, as roadmap.md has carried it since 2026-10-11: the open heading
    # with no blockquote, rows separated by a blank line, then `## Closed`. Until
    # 2026-10-31 these fixtures were the pre-U6 layout, and this selftest stayed ALL GREEN
    # while every real filing refused -- a fixture can only agree with its author's idea of
    # the docket. tests/test-file-row.py (in the source repo, not published) is the arm that asks
# the real one.
    src = ("# Roadmap\n\n<!-- next-goal-id: 100 -->\n\n"
           "## Open — pick up here\n"
           "- **G#99** \U0001F7E0 **CANDIDATE** the highest-value open row\n\n"
           "- **G#97** \U0001F7E2 **CANDIDATE** a lower-value open row\n\n"
           "## Closed\n\n"
           "- **G#98** ✅ **RESOLVED 2026-01-01 — closed.** body\n")
    rows = [{"marker": "\U0001F7E0", "title": "First filed kernel",
             "body": "**Measured.** Something.", "source": "DOCKET-INBOX-x.md",
             "project": "proj", "date": "2026-08-10"},
            {"marker": None, "title": "Second filed kernel",
             "body": "**Measured.** Else.", "source": "DOCKET-INBOX-x.md",
             "project": "proj", "date": "2026-08-10"}]
    try:
        out, ids = apply_rows(src, rows, "2026-09-08")
    except SystemExit as e:
        # Every arm below needs a filed fixture. A refusal here IS the 2026-10-31 defect,
        # so it is a FAIL line and a summary tail, never a bare traceback.
        expect("post-U6: rows file into the `%s` / `%s` layout (refused: %s)"
               % (OPEN_HEADING, CLOSED_HEADING, e), False)
        print("selftest: FAILURES")
        return 1
    expect("allocates sequentially from the marker", ids == [100, 101])
    for n, c in verify(src, out, rows, ids, cd):
        expect("verify: " + n, c)
    # Asserted as the WHOLE expected output, not a pair of indexes: after the last open
    # row, before `## Closed`, blank-line separated, counter bumped, nothing else touched.
    _head, _tail = src.split(CLOSED_HEADING + "\n", 1)
    want = (_head.replace("<!-- next-goal-id: 100 -->", "<!-- next-goal-id: 102 -->")
            + render(rows[0], 100, "2026-09-08") + "\n\n"
            + render(rows[1], 101, "2026-09-08") + "\n\n"
            + CLOSED_HEADING + "\n" + _tail)
    expect("post-U6: the filed rows land at the END of the open section, before "
           "`## Closed`, counter bumped, every other byte unchanged", out == want)
    expect("post-U6: the highest-value open row is still FIRST (a filed row never jumps "
           "the value order)", [int(x) for x, _ in ROW_RE.findall(out)][:1] == [99])
    expect("post-U6: the counter is bumped by the number filed (100 -> 102)",
           "<!-- next-goal-id: 102 -->" in out and "<!-- next-goal-id: 100 -->" not in out)

    # Section shapes the live docket could plausibly take: the last row abutting the
    # heading with no blank line, and an EMPTY open section. Each must file cleanly with
    # every verify check green, and land in the open section.
    for label, shape in (
            ("the last open row abuts `## Closed` (no blank line)",
             src.replace("lower-value open row\n\n## Closed", "lower-value open row\n## Closed")),
            ("an EMPTY open section",
             "# Roadmap\n\n<!-- next-goal-id: 100 -->\n\n## Open — pick up here\n"
             "## Closed\n\n- **G#98** ✅ **RESOLVED 2026-01-01 — closed.** body\n")):
        try:
            sh_out, sh_ids = apply_rows(shape, rows, "2026-09-08")
            sh_bad = [n for n, c in verify(shape, sh_out, rows, sh_ids, cd) if not c]
        except SystemExit as e:
            sh_bad = ["refused: %s" % e]
        expect("post-U6: %s files with every verify check green%s"
               % (label, (" -- failed: %s" % sh_bad) if sh_bad else ""), not sh_bad)

    # A MOVED neighbour is the shape the row-membership check cannot see (the moved row is
    # still "in" the output). The byte-level check must catch it, and must be the one that
    # does. Same for a filed row placed at the TOP of the open section, the pre-U6 position.
    moved = out.replace("- **G#97** \U0001F7E2 **CANDIDATE** a lower-value open row\n\n", "")
    moved = moved.replace("## Closed\n\n", "## Closed\n\n- **G#97** \U0001F7E2 **CANDIDATE** "
                                           "a lower-value open row\n\n")
    md = dict(verify(src, moved, rows, ids, cd))
    expect("DISCRIMINATING: a moved neighbour fails the every-other-byte check, while the "
           "row-membership check still passes",
           not md["every other byte is unchanged (one contiguous insertion holding exactly "
                  "the filed rows, plus the counter)"]
           and md["every pre-existing row survives byte-identically"])
    filed_block = render(rows[0], 100, "2026-09-08") + "\n\n" + \
        render(rows[1], 101, "2026-09-08") + "\n\n"
    at_top = out.replace(filed_block, "").replace(
        "## Open — pick up here\n", "## Open — pick up here\n" + filed_block)
    expect("DISCRIMINATING: a filed row at the TOP of the open section fails the position check",
           not dict(verify(src, at_top, rows, ids, cd))
           ["every filed row sits at the END of the open section, in order, "
            "immediately before `%s`" % CLOSED_HEADING])
    expect("DISCRIMINATING: a CRLF docket is refused by the LF-only check",
           not dict(verify(src.replace("\n", "\r\n"), out.replace("\n", "\r\n"), rows, ids, cd))
           ["the docket is LF-only (a filed LF row would mix line endings into it)"])

    # --- the anchor is MISSING or AMBIGUOUS: refuse loudly, naming what was looked for. ---
    # Never a silent fallback: appending at EOF would file the row into `## Closed`.
    def _refusal(text):
        try:
            apply_rows(text, rows, "2026-09-08")
        except SystemExit as e:
            return str(e)
        return None

    pre_u6 = ("# Roadmap\n\n<!-- next-goal-id: 100 -->\n\n"
              "## Open candidates — pick up here (prioritized)\n\n"
              "> **A standing note.**\n"
              "- **G#99** \U0001F7E0 **CANDIDATE** an existing row\n"
              "- **G#98** ✅ **RESOLVED 2026-01-01 — closed.** body\n")
    r = _refusal(pre_u6)
    expect("anchor missing: the PRE-U6 layout is refused, and the refusal names it and both "
           "headings it looked for",
           bool(r) and "PRE-U6" in r and OPEN_HEADING in r and CLOSED_HEADING in r)
    r = _refusal("# Roadmap\n\n<!-- next-goal-id: 100 -->\n\n"
                 "- **G#99** \U0001F7E0 **CANDIDATE** a row under no heading\n")
    expect("anchor missing: a docket with neither heading is refused, naming both",
           bool(r) and OPEN_HEADING in r and CLOSED_HEADING in r and "PRE-U6" not in r)
    r = _refusal(src.replace(CLOSED_HEADING + "\n", ""))
    expect("anchor missing: an open section with no `## Closed` is refused (never appended "
           "at EOF)", bool(r) and "found 1 open and 0 closed" in r)
    r = _refusal(src + "\n" + CLOSED_HEADING + "\n")
    expect("anchor ambiguous: two `## Closed` headings are refused",
           bool(r) and "found 1 open and 2 closed" in r)
    r = _refusal(src.replace(CLOSED_HEADING + "\n", "## Parked\n\n" + CLOSED_HEADING + "\n"))
    expect("anchor ambiguous: a heading between the open section and `## Closed` is refused",
           bool(r) and "## Parked" in r)
    r = _refusal("# Roadmap\n\n<!-- next-goal-id: 100 -->\n\n" + CLOSED_HEADING + "\n\n"
                 + OPEN_HEADING + "\n- **G#99** \U0001F7E0 **CANDIDATE** x\n")
    expect("anchor misordered: `## Closed` above the open heading is refused",
           bool(r) and "BEFORE" in r)

    g101 = [l for l in out.split("\n") if l.startswith("- **G#101**")]
    expect("a row with no marker gets the medium default",
           len(g101) == 1 and g101[0].startswith("- **G#101** " + MEDIUM))
    # G#662: the balance check must score the MARKDOWN layer, not raw bytes. A `**` inside
    # a code span is not emphasis, and a row legitimately quoting a regex contains them.
    expect("bold count ignores ** inside a code span",
           _bold_count(r'**real** and `r"^\*\*#"` quoted') == 2)
    expect("DISCRIMINATING: it still counts real emphasis outside code spans",
           _bold_count("**a** **b**") == 4)
    expect("the existing closed row is untouched",
           "- **G#98** ✅ **RESOLVED 2026-01-01 — closed.** body" in out)

    # DISCRIMINATING: a collision with an existing id must be caught, not filed
    src2 = src.replace("<!-- next-goal-id: 100 -->", "<!-- next-goal-id: 98 -->")
    out2, ids2 = apply_rows(src2, rows, "2026-09-08")
    expect("DISCRIMINATING: reusing a live id fails the absent-beforehand check",
           not dict(verify(src2, out2, rows, ids2, cd))
           ["every allocated id was absent beforehand"])

    # DISCRIMINATING: a stale counter that does not advance must fail
    out3 = COUNTER_RE.sub("<!-- next-goal-id: 100 -->", out, count=1)
    expect("DISCRIMINATING: a counter that did not advance is caught",
           not dict(verify(src, out3, rows, ids, cd))
           ["the counter advanced by exactly the number filed"])
    # ---- --self mode (G#841 follow-on): a self-originated row has no inbox file.
    self_rows = [{"marker": "\U0001F7E1", "title": "A kernel measured in-session",
                  "body": "**Measured.** In this very session.",
                  "project": "central", "date": "2026-09-09"}]
    sout, sids = apply_rows(src, self_rows, "2026-09-09", True)
    sline = [l for l in sout.split("\n") if l.startswith("- **G#100**")][0]
    expect("self: the row carries a filed stamp, not an ingest stamp",
           "_(filed 2026-09-09)_" in sline and "ingested from" not in sline)
    expect("self: the default origin clause names it as not an inbox ingest",
           SELF_ORIGIN in sline)
    for n, c in verify(src, sout, self_rows, sids, cd, "2026-09-09", True):
        expect("self verify: " + n, c)
    # The invariant that matters: split-candidates.py must not relocate this row. Asked of
    # ITS regex, not a copy -- if the two ever drift, this arm is what goes red.
    expect("self: split-candidates' own predicate does NOT match the row",
           not _ingest_stamp_re().search(sline))
    expect("DISCRIMINATING: it DOES match a real ingest row (the predicate is alive)",
           bool(_ingest_stamp_re().search(
               [l for l in out.split("\n") if l.startswith("- **G#100**")][0])))
    expect("self: a per-row origin override is honoured",
           "bespoke origin" in apply_rows(
               src, [dict(self_rows[0], origin="bespoke origin")],
               "2026-09-09", True)[0])

    # DISCRIMINATING: an ingest stamp smuggled onto a self-originated row must FAIL the
    # no-ingest-stamp check while every other self-mode check still passes.
    smuggled = sout.replace("_(filed 2026-09-09)_",
                            "_(ingested 2026-09-09 from `DOCKET-INBOX-nope.md`)_")
    sd = dict(verify(src, smuggled, self_rows, sids, cd, "2026-09-09", True))
    expect("DISCRIMINATING: an ingest stamp on a self row trips the relocation check",
           not sd["no filed row carries an ingest stamp "
                 "(it would resolve nowhere and trip relocation)"])
    expect("DISCRIMINATING: and it is the ONLY structural check that fails",
           sd["open rows increased by exactly the number filed"]
           and sd["the counter advanced by exactly the number filed"]
           and sd["every pre-existing row survives byte-identically"])

    # DISCRIMINATING: the ingest arm must still be the one that runs in ingest mode --
    # a self row scored under ingest mode has no source and must not silently pass.
    idict = dict(verify(src, sout, self_rows, sids, cd, "2026-09-09", False))
    expect("DISCRIMINATING: a self-originated row scored as an INGEST row fails",
           not idict.get("every filed row carries its source filing", True))

    print()
    # --- G#846: the global-rulebook bar, BOTH directions ---------------------
    #
    # The bar governs ONE destination, so the accepts-good arms matter as much as
    # the refusals: a row targeting a skill, a script or the catalog must pass
    # through untouched, or the filer stops being usable for the 81 rows that
    # legitimately target something else.
    def _row(target, body_extra="", project="proj", body=None):
        return {"marker": "\U0001F7E0", "title": "A kernel",
                "body": body if body is not None else
                "**Measured.** Something. %s **Target:** %s." % (body_extra, target),
                "source": "DOCKET-INBOX-x.md", "project": project, "date": "2026-09-09"}

    base = ("# Roadmap\n\n<!-- next-goal-id: 200 -->\n\n"
            "## Open — pick up here\n\n"
            "## Closed\n")

    # The bar and the anchor both refuse by SystemExit, so a fixture the anchor rejects
    # would read as "the bar refused" and pass every rejects-bad arm vacuously -- which is
    # what an old-layout `base` would do now. Every refusal that is not the bar's is
    # recorded, and one arm at the end requires there were none.
    not_the_bar = []

    def _filed(target, body_extra="", project="proj", body=None):
        """True if the row FILES, False if the bar refuses it."""
        try:
            apply_rows(base, [_row(target, body_extra, project, body)], "2026-09-09")
            return True
        except SystemExit as e:
            if not str(e).startswith(BAR_REFUSAL):
                not_the_bar.append(str(e)[:160])
            return False

    # rejects-bad: the rulebook named with no gate at all -- the default case, and
    # the one the 401 legacy rows are all in.
    expect("bar rejects-bad: Target names global CLAUDE.md with NO gate declared",
           not _filed("global CLAUDE.md, the write-path family"))
    # rejects-bad: a gate ASSERTED rather than evidenced. "second bite" is a claim
    # about two measurements; a declaration naming neither cannot be checked, and
    # accepting it would make the bar satisfiable by typing the word.
    expect("bar rejects-bad: `gate: second-bite` naming ZERO projects",
           not _filed("global CLAUDE.md, the write-path family", "gate: second-bite"))
    expect("bar rejects-bad: `gate: second-bite` naming only ONE project",
           not _filed("global CLAUDE.md, the write-path family", "gate: second-bite (Alpha)"))
    expect("bar rejects-bad: `gate: unscopeable` naming no owning layer",
           not _filed("global CLAUDE.md, the shell-trap family", "gate: unscopeable ()"))

    # accepts-good: a cleared gate files normally, in both forms.
    expect("bar accepts-good: `gate: second-bite` naming BOTH projects files",
           _filed("global CLAUDE.md, the write-path family",
                  "gate: second-bite (Alpha, Beta-Website)"))
    expect("bar accepts-good: `gate: unscopeable` naming a layer files",
           _filed("global CLAUDE.md, the shell-trap family",
                  "gate: unscopeable (Windows git-bash)"))

    # accepts-good, and this is the arm that keeps the filer usable: the bar is
    # scoped to ONE destination. A row targeting a skill/script/catalog entry never
    # sees it -- if this ever goes red the bar has escaped its scope (G#384).
    expect("bar accepts-good: a row targeting a SKILL is untouched by the bar",
           _filed("`update-context` Step 5"))
    expect("bar accepts-good: a row targeting a SCRIPT is untouched by the bar",
           _filed("`tools/count-docket.py` and its selftest"))
    expect("bar accepts-good: a row targeting the CATALOG is untouched by the bar",
           _filed("the catalog's Workflow-recipes entry"))

    # DISCRIMINATING: the refusal must be the BAR's, not some unrelated validation
    # failing for both. Same row, same everything, gate added -> files. If this arm
    # ever fails while the rejects-bad arms pass, the rows are being refused for a
    # reason that has nothing to do with the bar.
    expect("bar DISCRIMINATING: the SAME row files once its gate is declared",
           (not _filed("global CLAUDE.md, the write-path family"))
           and _filed("global CLAUDE.md, the write-path family",
                      "gate: second-bite (Alpha, Beta-Website)"))

    # The refusal must not burn an id: a refused filing has to be re-runnable once
    # the gate is stated, and a bumped counter would silently strand G#N.
    #
    # NOT `"next-goal-id: 200" in base` -- that asserts a literal is in a string this
    # test just built, which is true whatever apply_rows does. Drive the real
    # sequence instead: refuse, then file, and check the id allocated is still the
    # FIRST one. A mutation that bumps the counter before the bar check kills this.
    #
    # Both calls go through _filed's attribution rule: an anchor refusal here used to be an
    # uncaught SystemExit that ended the selftest before its summary (and before the
    # attribution arm below could report it) -- measured by the file_row_anchor battery.
    try:
        apply_rows(base, [_row("global CLAUDE.md, no gate here")], "2026-09-09")
    except SystemExit as e:
        if not str(e).startswith(BAR_REFUSAL):
            not_the_bar.append(str(e)[:160])
    try:
        _out2, _ids2 = apply_rows(base, [_row("global CLAUDE.md, the write-path family",
                                              "gate: second-bite (Alpha, Beta-Website)")],
                                  "2026-09-09")
    except SystemExit as e:
        if not str(e).startswith(BAR_REFUSAL):
            not_the_bar.append(str(e)[:160])
        _out2, _ids2 = "", None  # the arm below then FAILs rather than the run aborting
    expect("bar: a refused filing does not burn an id (next filing still gets 200)",
           _ids2 == [200] and "<!-- next-goal-id: 201 -->" in _out2)

    # --- U2 acceptance case 1: a second bite names two DIFFERENT projects ----
    # "second bite" is a claim about two projects. Naming one project twice -- in any
    # letter case -- is one project, and the bar must see it as one.
    rb = "global CLAUDE.md, the write-path family"
    expect("bar case 1 rejects-bad: second-bite (Alpha, Alpha) is one project named twice",
           not _filed(rb, "gate: second-bite (Alpha, Alpha)", project="Alpha"))
    expect("bar case 1 rejects-bad: second-bite (Alpha, alpha) is one project after case-folding",
           not _filed(rb, "gate: second-bite (Alpha, alpha)", project="Alpha"))
    expect("bar case 1 rejects-bad: second-bite (proj, PROJ) names only the origin project",
           not _filed(rb, "gate: second-bite (proj, PROJ)", project="proj"))
    expect("bar case 1 accepts-good: second-bite (Alpha, Beta-Website) from origin Alpha files",
           _filed(rb, "gate: second-bite (Alpha, Beta-Website)", project="Alpha"))
    # A label and a longer directory name of ONE project are one project (a docket writes a
    # project by a short label, and its directory name is longer still).
    expect("bar case 1 rejects-bad: second-bite (Gamma, GammaSITE) is one project under two names",
           not _filed(rb, "gate: second-bite (Gamma, GammaSITE)", project="Beta-Website"))
    expect("bar case 1 rejects-bad: second-bite (Alpha, Alpha AUTOMATION v2) is one project",
           not _filed(rb, "gate: second-bite (Alpha, Alpha AUTOMATION v2)", project="Alpha"))
    # The bar's own refusal asks filers to "name BOTH, with the incident in each" -- so an
    # entry is a project name FOLLOWED by an incident, and only the name is compared.
    for gate in ("(Alpha #218, Alpha #230)", "(Alpha 2026-07-09, Alpha 2026-07-26)",
                 "(Alpha mailer, Alpha importer)", "(Alpha G#218, alpha G#230)"):
        expect("bar case 1 rejects-bad: %s is one project with two incidents" % gate,
               not _filed(rb, "gate: second-bite %s" % gate, project="Beta-Website"))
    expect("bar case 1 accepts-good: (Alpha #218, Beta-Website #44) -- incidents in two projects -- files",
           _filed(rb, "gate: second-bite (Alpha #218, Beta-Website #44)", project="Alpha"))
    # The cheapest way to silence the refusal is to paste the template it prints (G#385).
    for gate in ("(<projectA>, <projectB>)", "(projectA, projectB)", "(<your project>, <another project>)",
                 "(Alpha, ?)", "(Alpha, ...)"):
        expect("bar case 1 rejects-bad: %s is not two named projects" % gate,
               not _filed(rb, "gate: second-bite %s" % gate, project="Alpha"))
    # 'same project' is a PREFIX relation, which is not transitive: Beta-Website and
    # Beta-Tools are two projects, and each of them is the origin 'Beta'. Two distinct names
    # must still include one that is not the origin.
    expect("bar case 1 rejects-bad: (Beta-Website, Beta-Tools) from origin Beta names only the origin",
           not _filed(rb, "gate: second-bite (Beta-Website, Beta-Tools)", project="Beta"))
    expect("bar case 1 accepts-good: (Beta-Website, Alpha) from origin Beta files",
           _filed(rb, "gate: second-bite (Beta-Website, Alpha)", project="Beta"))

    # --- U2 acceptance case 2: the scope is the GLOBAL rulebook, never a project's own ---
    # A project's own CLAUDE.md is that project's file; the bar governs the one file every
    # session loads. And the Target clause ends where the next bold label starts -- a later
    # clause that mentions the rulebook ("not global CLAUDE.md") is not the Target.
    expect("bar case 2 accepts-good: a project's OWN CLAUDE.md is outside the bar (no gate)",
           _filed("Alpha's own `CLAUDE.md`, the sensitive-data section"))
    expect("bar case 2 accepts-good: `GammaSITE/CLAUDE.md` is outside the bar (no gate)",
           _filed("`GammaSITE/CLAUDE.md`"))
    expect("bar case 2 accepts-good: a later clause naming the rulebook is not the Target",
           _filed(None, body="**Incident:** something. **Target:** one row in "
                             "`analyze-context` Step 4.5. **Scope note:** measured once. The "
                             "target is a skill, not global `CLAUDE.md`, so the G#846 bar does "
                             "not apply."))
    # Measured on the live docket (G#400, G#554, G#666, G#725): a row can QUOTE the label
    # before its real Target clause. Reading only the first clause let those escape the bar;
    # ANY Target clause that names the rulebook brings the row into scope.
    expect("bar case 2 rejects-bad: a quoted `**Target:**` first does not hide the REAL Target",
           not _filed(None, body="**Measured.** the parser read the first `**Target:**` span. "
                                 "**Target:** global CLAUDE.md, the claims family."))
    expect("bar case 2 rejects-bad: `claude-infra/global-CLAUDE.md` with no gate",
           not _filed("`claude-infra/global-CLAUDE.md` §Claims"))
    expect("bar case 2 rejects-bad: `~/.claude/CLAUDE.md` with no gate",
           not _filed("`~/.claude/CLAUDE.md`"))
    expect("bar case 2 rejects-bad: global `CLAUDE.md` (backticked) with no gate",
           not _filed("global `CLAUDE.md`, the claims family"))
    # Other spellings of the same file: markdown emphasis between the words, the qualifier
    # after the name, and the live file under a home directory in each shell's notation
    # (a Windows user name may contain a space).
    for name, tgt in (("emphasis between the words (CLAUDE.md)", "global **CLAUDE.md**, the claims family"),
                      ("qualifier after the name (CLAUDE.md)", "`CLAUDE.md` (global), the claims family"),
                      ("emphasis between the words (AGENTS.md)", "global **AGENTS.md**, the review section"),
                      ("qualifier after the name (AGENTS.md)", "`AGENTS.md` (global), the review section"),
                      ("home drive form, user name with a space", "`C:\\Users\\Some User\\.claude\\CLAUDE.md`"),
                      ("home drive form", "`C:\\Users\\x\\.claude\\CLAUDE.md`"),
                      ("home USERPROFILE form", "`%USERPROFILE%\\.claude\\CLAUDE.md`"),
                      ("home HOME form", "`$HOME/.codex/AGENTS.md`")):
        expect("bar case 2 rejects-bad: %s with no gate" % name, not _filed(tgt))
    expect("bar case 2 accepts-good: a project's `CLAUDE.md` (project scope) is outside the bar",
           _filed("Alpha's `CLAUDE.md` (project scope), the sensitive-data section"))
    expect("bar case 2 rejects-bad: a caller-supplied EMPTY target does not bypass the body's Target",
           not _filed(None, body="**Measured.** x. **Target:** global CLAUDE.md, a family.")
           and bar_violation(dict(_row("x"), target="",
                                  body="**Target:** global CLAUDE.md.")) is not None)

    # --- U2 acceptance case 3: AGENTS.md -- Codex's always-loaded rulebook -- is covered ---
    expect("bar case 3 rejects-bad: global AGENTS.md with no gate",
           not _filed("global AGENTS.md, the review section"))
    expect("bar case 3 rejects-bad: `codex-infra/global-AGENTS.md` with no gate",
           not _filed("`codex-infra/global-AGENTS.md`"))
    expect("bar case 3 rejects-bad: `~/.codex/AGENTS.md` with no gate",
           not _filed("`~/.codex/AGENTS.md`"))
    expect("bar case 3 accepts-good: global AGENTS.md with an unscopeable gate files",
           _filed("global AGENTS.md, the review section", "gate: unscopeable (Codex CLI)"))
    expect("bar arms: every refusal above was the BAR's, never the anchor or another check%s"
           % ((" -- not the bar: %s" % not_the_bar[:2]) if not_the_bar else ""),
           not not_the_bar)

    # --- the docket can move under a filing (Codex 20261031-155607-5923f6) ---------------
    # Several sessions share this checkout. A filing that read the docket, then replaced it
    # after another writer had landed, used to delete that writer's change while both
    # printed WROTE. Driven through main() itself, against a temp docket, with the other
    # writer landing between the read and the replace.
    tmpd = Path(tempfile.mkdtemp(prefix="file-row-selftest-"))
    saved = {k: globals()[k] for k in ("DOCKET", "apply_rows")}
    saved_argv = sys.argv
    try:
        docket = tmpd / "roadmap.md"
        rows_file = tmpd / "rows.json"
        rows_file.write_bytes(json.dumps(rows).encode("utf-8"))
        other = src.replace("## Closed\n\n", "## Closed\n\n- **G#96** ✅ **RESOLVED "
                                           "2026-01-02 — the other writer's row.** body\n\n")
        real_apply = saved["apply_rows"]

        def racing_apply(*a, **k):
            result = real_apply(*a, **k)
            docket.write_bytes(other.encode("utf-8"))   # the other writer lands now
            return result

        def run_main(apply_fn):
            docket.write_bytes(src.encode("utf-8"))
            globals()["DOCKET"], globals()["apply_rows"] = docket, apply_fn
            sys.argv = ["file-row.py", "--rows", str(rows_file)]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main()
            return rc, docket.read_bytes().decode("utf-8"), buf.getvalue()

        rc, after, said = run_main(racing_apply)
        expect("race: a docket changed during the filing is refused (exit %d), never "
               "overwritten (rc=%r)" % (EXIT_CONFLICT, rc), rc == EXIT_CONFLICT)
        expect("race: the other writer's change survives and nothing of this filing was "
               "written", after == other and "First filed kernel" not in after)
        expect("race: the refusal says the docket changed, never WROTE",
               "changed while this filing was prepared" in said and "WROTE" not in said)
        rc, after, said = run_main(real_apply)
        expect("race accepts-good: with no other writer the filing is written (rc=%r)" % rc,
               rc == 0 and "First filed kernel" in after and "Second filed kernel" in after
               and "<!-- next-goal-id: 102 -->" in after and "WROTE" in said)
    finally:
        globals().update(saved)
        sys.argv = saved_argv
        shutil.rmtree(tmpd, ignore_errors=True)

    print("selftest: %s" % ("ALL GREEN" if ok else "FAILURES"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", help="JSON file of adjudicated rows")
    ap.add_argument("--self", dest="self_mode", action="store_true",
                    help="rows are self-originated: no inbox source, filed-stamp instead")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.rows:
        ap.error("--rows is required unless --selftest")

    cd = _cd()
    rows = json.loads(Path(args.rows).read_text(encoding="utf-8"))
    # Bytes, not read_text(): universal-newline reading would translate a CR away before
    # any check saw it, so "every other byte is unchanged" would be true of the string and
    # false of the file. atomic_write_text writes newline="\n", which translates nothing.
    src = DOCKET.read_bytes().decode("utf-8")
    today = date.today().strftime("%Y-%m-%d")
    if args.self_mode:
        stray = [r.get("source") for r in rows if r.get("source")]
        if stray:
            print("REFUSING: --self rows must not declare a source; got %r" % stray)
            return 1
    else:
        missing = [i for i, r in enumerate(rows) if not r.get("source")]
        if missing:
            print("REFUSING: ingest rows must declare a source; missing at %r "
                  "(use --self for a self-originated row)" % missing)
            return 1
    out, ids = apply_rows(src, rows, today, args.self_mode)
    checks = verify(src, out, rows, ids, cd, today, args.self_mode)
    for n, c in checks:
        print("%s %s" % ("PASS" if c else "FAIL", n))
    bad = [n for n, c in checks if not c]
    print()
    print("filing %d row(s): G#%d..G#%d" % (len(rows), ids[0], ids[-1]))
    c0, c1 = cd.count(src), cd.count(out)
    print("open rows: %d -> %d (%+d); closed rows: %d -> %d"
          % (c0["open"], c1["open"], c1["open"] - c0["open"], c0["closed"], c1["closed"]))
    print("counter: %s -> %s" % (COUNTER_RE.search(src).group(1), COUNTER_RE.search(out).group(1)))
    # Where it lands, named by the row it follows, so the operator can see the value order
    # was not jumped without opening the file.
    last_open = [int(m.group(1)) for m in ROW_RE.finditer(src, 0, insertion_point(src))]
    print("landing: after %s, the last row of the open section, immediately before `%s`"
          % ("G#%d" % last_open[-1] if last_open else "the open heading (section empty)",
             CLOSED_HEADING))
    b0, b1 = len(src.encode("utf-8")), len(out.encode("utf-8"))
    print("docket bytes: %d -> %d (%+d)" % (b0, b1, b1 - b0))
    if bad:
        print("REFUSING TO WRITE - %d check(s) failed: %s" % (len(bad), "; ".join(bad)))
        return 1
    if args.dry_run:
        print("DRY RUN - nothing written.")
        return 0
    if not write_if_unchanged(DOCKET, src, out):
        print("REFUSING TO WRITE - %s changed while this filing was prepared (another "
              "session or edit wrote it); nothing written. Re-run to file against the "
              "current docket." % DOCKET.name)
        return EXIT_CONFLICT
    print("WROTE %s" % DOCKET.name)
    # The filed bodies are now on the session-start read path. Splitting them out is the
    # step that keeps ingest read-path-cheap (~334 B/row instead of ~6,150 B/filing), and
    # it is the step a session in the middle of a 76-file drain will skip -- not from
    # ignorance but because it is a second command under momentum (G#659: a rule that keeps
    # being walked past is a FRICTION problem, and the fix is to put the pointer at the
    # point of action, not more prose in a doc read hours earlier). Named here rather than
    # run here: filing and relocating are separate decisions, and this tool's contract is
    # that it touches the docket only.
    unsplit = sum(1 for _ in re.finditer(
        r"^- \*\*G#\d+\*\*[^\n]*_\(ingested \d{4}-\d{2}-\d{2} from `DOCKET-INBOX-[^`]+`\)_\s*$",
        DOCKET.read_text(encoding="utf-8"), re.M))
    if unsplit:
        # A COUNT, not a bare reminder: the pointer names a surface that can answer, and
        # the number says whether it has anything to do (G#366 -- a pointer at an empty
        # surface is a dead end).
        print("NEXT  %d ingested row body(ies) sit in the docket unsplit -- "
              "python split-candidates.py --apply" % unsplit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
