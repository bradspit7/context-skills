#!/usr/bin/env python3
"""Append text to an EXISTING docket row's body, in place, with both directions verified.

`file-row.py` files NEW rows and refuses to touch existing ones -- deliberately, since
"every pre-existing row survives byte-identically" is one of its checks. But a large
share of ingest dispositions are STRENGTHEN_G#NNN_IN_PLACE: the mechanism is already
owned by an open row and the filing adds an axis, a measurement, or a failure direction
that belongs IN that row rather than under a second id (two owners for one mechanism is
the G#404 shape). Until now that meant hand-editing a 650 KB file -- "~100 hand-edits,
each one a chance to clobber a neighbouring row", which is the exact hazard file-row.py's
own docstring cites as its reason to exist. This is that tool for the amend case.

The JUDGMENT is not mechanised: this never decides what to amend or what to say, only
how to splice it in without collateral damage.

WHERE A ROW LIVES IS DERIVED, NEVER NAMED (G#553). The docket is two files -- roadmap.md
holds every row, and an ingested candidate's body is relocated to roadmap-candidates.md
behind a one-line stub. Amending the stub would put the text somewhere no reader of the
body will ever see it, so the home is resolved by looking: the file whose row line is NOT
a stub. Zero homes and two non-stub homes are both hard errors, never a silent pick.

VERIFIED, BOTH DIRECTIONS (G#59), before anything is written:
  rejects-bad   -- every targeted row actually gained its text
  accepts-good  -- every row NOT targeted survives byte-identically
  plus: the row set is unchanged (no row added, removed or renumbered), open/closed
  counts are unchanged, the next-goal-id counter is untouched, no duplicate ids appear,
  each amended row keeps its head marker, each amended row stays on ONE line, and each
  amended row is bold-balanced afterwards.

Bold balance is scoped to the rows THIS run amends, for the same reason file-row.py
scopes it: the live docket carries pre-existing rows with an odd `**` count, and a tool
must not go red for someone else's defect nor silently rewrite rows it was not asked to
touch.

Rows are read from a JSON file: a list of objects with
    id      the docket id to amend, e.g. 451 or "G#451"
    append  the text to append to that row's body (no newlines -- a docket row is one line)

Usage:
  python amend-row.py --rows amends.json [--apply]
  python amend-row.py --selftest

--dry-run is the default; --apply writes. Nothing is written unless every check passes.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# The central tooling repo: UPGRADE_LOOP_REPO, else the folder above this one.
REPO = Path(os.environ.get("UPGRADE_LOOP_REPO") or Path(__file__).resolve().parents[1])
DOCKET = REPO / "roadmap.md"
CANDIDATES = REPO / "roadmap-candidates.md"
COUNTER_RE = re.compile(r"<!-- next-goal-id: (\d+) -->")
ROW_RE = re.compile(r"^- \*\*G#(\d+)\*\*[ \t]+(\S)", re.M)
STUB_MARK = "[full row -> roadmap-candidates.md]"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# One shared definition each (G#651/G#415): a second copy of the atomic writer, the
# docket parser or the bold counter would be the duplicate-artifact trap those tools
# already warn about, and the bold counter in particular encodes a subtlety (count over
# the markdown layer, not the raw bytes) that a re-derivation would silently lose.
atomic_write_text = _load("atomic_write", Path(__file__).resolve().parent / "atomic_write.py").atomic_write_text
_cd = _load("count_docket", Path(__file__).resolve().parent / "count-docket.py")
_fr = _load("file_row", Path(__file__).resolve().parent / "file-row.py")
_bold_count = _fr._bold_count


def row_line_index(lines, gid):
    """Return the index of the line starting row `gid`, or None."""
    head = "- **G#%d**" % gid
    for i, ln in enumerate(lines):
        if ln.startswith(head):
            return i
    return None


def resolve_home(gid, texts):
    """Return the path whose copy of row `gid` carries the BODY, never the stub.

    texts: {path: source}. Raises on zero homes or an ambiguous pair -- a silent pick
    here would append into a stub, where no reader of the body would ever see it.
    """
    homes, seen = [], []
    for path, src in texts.items():
        i = row_line_index(src.split("\n"), gid)
        if i is None:
            continue
        seen.append(path)
        if STUB_MARK not in src.split("\n")[i]:
            homes.append(path)
    if not seen:
        raise SystemExit("G#%d: not found in %s" % (
            gid, " or ".join(p.name for p in texts)))
    if not homes:
        raise SystemExit("G#%d: every copy is a stub -- no body to amend (found in %s)" % (
            gid, ", ".join(p.name for p in seen)))
    if len(homes) > 1:
        raise SystemExit("G#%d: ambiguous body -- non-stub copies in %s" % (
            gid, ", ".join(p.name for p in homes)))
    return homes[0]


def apply_amends(src, amends):
    """Return new text. Pure -- writes nothing. `amends` is [(gid, text)]."""
    lines = src.split("\n")
    for gid, text in amends:
        i = row_line_index(lines, gid)
        if i is None:
            raise SystemExit("G#%d: row vanished between resolve and apply" % gid)
        lines[i] = lines[i].rstrip() + " " + text.strip()
    return "\n".join(lines)


def verify(src, out, amends):
    """Return [(label, ok)] -- both directions."""
    checks = []
    gids = [g for g, _ in amends]

    before_rows = ROW_RE.findall(src)
    after_rows = ROW_RE.findall(out)
    checks.append(("the row set is unchanged (nothing added, removed or renumbered)",
                   [g for g, _ in before_rows] == [g for g, _ in after_rows]))
    checks.append(("no duplicate ids introduced",
                   len({g for g, _ in after_rows}) == len(after_rows)))
    checks.append(("every amended row keeps its head marker",
                   all(dict(before_rows).get(str(g)) == dict(after_rows).get(str(g))
                       for g in gids)))

    b, a = _cd.count(src), _cd.count(out)
    checks.append(("open row count unchanged", a["open"] == b["open"]))
    checks.append(("closed row count unchanged", a["closed"] == b["closed"]))

    mb, ma = COUNTER_RE.search(src), COUNTER_RE.search(out)
    checks.append(("the next-goal-id counter is untouched",
                   (mb.group(1) if mb else None) == (ma.group(1) if ma else None)))

    # rejects-bad: each target actually gained its text.
    out_lines = out.split("\n")
    gained = []
    for gid, text in amends:
        i = row_line_index(out_lines, gid)
        gained.append(i is not None and out_lines[i].endswith(text.strip()))
    checks.append(("every targeted row gained its appended text", all(gained)))

    # accepts-good: every row NOT targeted is byte-identical. Split on the row head so a
    # row's whole text (its single line) is the compared unit.
    def rowmap(text):
        d = {}
        for ln in text.split("\n"):
            m = re.match(r"^- \*\*G#(\d+)\*\*", ln)
            if m:
                d[int(m.group(1))] = ln
        return d
    rb, ra = rowmap(src), rowmap(out)
    untouched = [g for g in rb if g not in gids]
    checks.append(("every row NOT targeted survives byte-identically",
                   all(rb[g] == ra.get(g) for g in untouched)))
    checks.append(("every targeted row actually CHANGED (no silent no-op)",
                   all(rb.get(g) != ra.get(g) for g in gids)))

    # A docket row is one line; an embedded newline would split it into two rows, and the
    # row-set check above would catch that -- but say so explicitly, since the append text
    # is the one caller-supplied value that can do it.
    checks.append(("no amended row gained a newline",
                   all("\n" not in t for _, t in amends)))

    checks.append(("every AMENDED row is bold-balanced",
                   all(_bold_count(ra[g]) % 2 == 0 for g in gids if g in ra)))
    return checks


def load_amends(path):
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise SystemExit("--rows must be a non-empty JSON list")
    out = []
    for r in rows:
        gid = r["id"]
        if isinstance(gid, str):
            gid = int(gid.lstrip("G#"))
        text = r["append"]
        if not text.strip():
            raise SystemExit("G#%d: empty append" % gid)
        if "\n" in text:
            raise SystemExit("G#%d: append contains a newline (a docket row is one line)" % gid)
        out.append((gid, text))
    ids = [g for g, _ in out]
    if len(set(ids)) != len(ids):
        raise SystemExit("the same id is amended twice in one batch: %s" % ids)
    return out


def run(amends, apply_it):
    texts = {DOCKET: DOCKET.read_text(encoding="utf-8"),
             CANDIDATES: CANDIDATES.read_text(encoding="utf-8")}
    by_home = {}
    for gid, text in amends:
        by_home.setdefault(resolve_home(gid, texts), []).append((gid, text))

    ok = True
    planned = {}
    for home, batch in by_home.items():
        src = texts[home]
        out = apply_amends(src, batch)
        print("\n%s -- %d row(s): %s" % (
            home.name, len(batch), ", ".join("G#%d" % g for g, _ in batch)))
        for label, good in verify(src, out, batch):
            print("%s %s" % ("PASS" if good else "FAIL", label))
            ok = ok and good
        # UTF-8 BYTES, not characters: the docket carries multi-byte emoji, so a str
        # length under-reports (the idiom file-row.py already uses).
        b0, b1 = len(src.encode("utf-8")), len(out.encode("utf-8"))
        print("bytes: %d -> %d (+%d)" % (b0, b1, b1 - b0))
        planned[home] = out

    if not ok:
        print("\nREFUSED -- a check failed; nothing written.")
        return 1
    if not apply_it:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return 0
    for home, out in planned.items():
        atomic_write_text(home, out)
        print("WROTE %s" % home.name)
    return 0


def selftest():
    ok = True

    def expect(n, c):
        nonlocal ok
        print("%s %s" % ("PASS" if c else "FAIL", n))
        ok = ok and c

    src = ("# Roadmap\n\n<!-- next-goal-id: 100 -->\n\n"
           "## Open candidates\n\n> **A standing note.**\n"
           "- **G#99** \U0001F7E0 **CANDIDATE** first row body\n"
           "- **G#98** \U0001F7E1 **CANDIDATE** second row body\n"
           "- **G#97** ✅ **RESOLVED 2026-01-01 — closed.** third\n")

    out = apply_amends(src, [(98, "**Added.** more text")])
    checks = dict(verify(src, out, [(98, "**Added.** more text")]))
    for label, good in checks.items():
        expect("clean amend: " + label, good)
    expect("the amended row is one line",
           len([l for l in out.split("\n") if l.startswith("- **G#98**")]) == 1)
    expect("an untargeted row is byte-identical",
           "- **G#99** \U0001F7E0 **CANDIDATE** first row body" in out)

    # --- discriminating arms: each must make a SPECIFIC check fail ---
    # (a) a no-op append must not read as a successful amend
    noop = dict(verify(src, src, [(98, "x")]))
    expect("MUTATION no-op is caught by the CHANGED check",
           not noop["every targeted row actually CHANGED (no silent no-op)"])
    expect("MUTATION no-op is caught by the gained-text check",
           not noop["every targeted row gained its appended text"])
    # (b) collateral damage to an untargeted row must fail accepts-good
    damaged = out.replace("- **G#99** \U0001F7E0 **CANDIDATE** first row body",
                          "- **G#99** \U0001F7E0 **CANDIDATE** CLOBBERED")
    dmg = dict(verify(src, damaged, [(98, "**Added.** more text")]))
    expect("MUTATION clobbering a neighbour fails accepts-good",
           not dmg["every row NOT targeted survives byte-identically"])
    # (c) a dropped row must fail the row-set check
    dropped = "\n".join(l for l in out.split("\n") if not l.startswith("- **G#97**"))
    drp = dict(verify(src, dropped, [(98, "**Added.** more text")]))
    expect("MUTATION a dropped row fails the row-set check",
           not drp["the row set is unchanged (nothing added, removed or renumbered)"])
    # (d) a flipped head marker must be caught
    flipped = out.replace("- **G#98** \U0001F7E1", "- **G#98** ✅")
    flp = dict(verify(src, flipped, [(98, "**Added.** more text")]))
    expect("MUTATION a flipped head marker is caught",
           not flp["every amended row keeps its head marker"])
    expect("MUTATION a flipped head marker also moves the open/closed counts",
           not flp["open row count unchanged"])
    # (e) an odd-bold append must be caught
    odd = apply_amends(src, [(98, "**unclosed bold")])
    oddc = dict(verify(src, odd, [(98, "**unclosed bold")]))
    expect("MUTATION an odd-** append fails bold balance",
           not oddc["every AMENDED row is bold-balanced"])
    # (f) the counter must be pinned
    bumped = out.replace("<!-- next-goal-id: 100 -->", "<!-- next-goal-id: 101 -->")
    bmp = dict(verify(src, bumped, [(98, "**Added.** more text")]))
    expect("MUTATION a bumped counter is caught",
           not bmp["the next-goal-id counter is untouched"])

    # --- the printed `bytes:` figure is UTF-8 BYTES, never characters ---
    # The docket carries multi-byte emoji, so a str length under-reports: on 2026-10-15
    # this line read `bytes: 265324 -> 266190` while `git show HEAD:roadmap.md | wc -c`
    # read 268503. Asserted on the OBSERVABLE -- the line run() itself prints, captured
    # from a dry run against fixture files -- never on a re-derivation of its formula.
    def printed_bytes_lines(docket_src, amends):
        global DOCKET, CANDIDATES
        saved = DOCKET, CANDIDATES
        buf = io.StringIO()
        with tempfile.TemporaryDirectory() as td:
            DOCKET = Path(td) / "roadmap.md"
            CANDIDATES = Path(td) / "roadmap-candidates.md"
            DOCKET.write_bytes(docket_src.encode("utf-8"))
            CANDIDATES.write_bytes(b"# Candidates\n")
            try:
                with contextlib.redirect_stdout(buf):
                    rc = run(amends, False)
            finally:
                DOCKET, CANDIDATES = saved
        return rc, [l for l in buf.getvalue().split("\n") if l.startswith("bytes: ")]

    def byte_figure_arm(name, docket_src, amends):
        want_out = apply_amends(docket_src, amends)
        b0, b1 = len(docket_src.encode("utf-8")), len(want_out.encode("utf-8"))
        rc, lines = printed_bytes_lines(docket_src, amends)
        expect(name + ": the dry run passes and prints exactly one bytes: line",
               rc == 0 and len(lines) == 1)
        m = re.match(r"^bytes: (\d+) -> (\d+) \(\+(\d+)\)$", lines[0] if lines else "")
        got = tuple(int(x) for x in m.groups()) if m else None
        expect(name + ": printed %r equals UTF-8 bytes (%d -> %d, +%d)" % (
            lines[0] if lines else None, b0, b1, b1 - b0), got == (b0, b1, b1 - b0))
        return docket_src, want_out

    mb_amend = [(98, "**Added.** \U0001F534 red-circle text")]
    mb_src, mb_out = byte_figure_arm("multi-byte bytes figure", src, mb_amend)
    # The arm only discriminates if characters and bytes DIFFER on all three figures.
    expect("multi-byte fixture premise: chars != bytes before, after AND in the delta",
           len(mb_src) != len(mb_src.encode("utf-8"))
           and len(mb_out) != len(mb_out.encode("utf-8"))
           and (len(mb_out) - len(mb_src))
           != (len(mb_out.encode("utf-8")) - len(mb_src.encode("utf-8"))))
    ascii_src = ("# Roadmap\n\n<!-- next-goal-id: 100 -->\n\n"
                 "## Open candidates\n\n"
                 "- **G#99** X **CANDIDATE** first row body\n"
                 "- **G#98** X **CANDIDATE** second row body\n")
    a_src, a_out = byte_figure_arm("all-ASCII bytes figure", ascii_src,
                                   [(98, "**Added.** plain text")])
    expect("all-ASCII fixture premise: chars == bytes, so the figure is unchanged",
           len(a_src) == len(a_src.encode("utf-8"))
           and len(a_out) == len(a_out.encode("utf-8")))

    # --- home resolution (G#553): derived, never named ---
    stubbed = ("# Roadmap\n\n<!-- next-goal-id: 100 -->\n\n"
               "- **G#50** \U0001F7E0 **CANDIDATE** head only " + STUB_MARK + "\n")
    bodies = "# Candidates\n\n- **G#50** \U0001F7E0 **CANDIDATE** the real body\n"
    A, B = Path("a-roadmap.md"), Path("b-candidates.md")
    home = resolve_home(50, {A: stubbed, B: bodies})
    expect("home resolution picks the BODY file, not the stub", home == B)
    try:
        resolve_home(51, {A: stubbed, B: bodies})
        expect("an absent id raises", False)
    except SystemExit:
        expect("an absent id raises", True)
    try:
        resolve_home(50, {A: stubbed, B: stubbed})
        expect("an all-stub id raises rather than amending a stub", False)
    except SystemExit:
        expect("an all-stub id raises rather than amending a stub", True)
    try:
        resolve_home(50, {A: bodies, B: bodies})
        expect("two non-stub homes raise rather than silently picking", False)
    except SystemExit:
        expect("two non-stub homes raise rather than silently picking", True)

    print("\n%s" % ("ALL GREEN" if ok else "FAILURES ABOVE"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rows", help="JSON file: [{id, append}, ...]")
    ap.add_argument("--apply", action="store_true", help="write (default is a dry run)")
    ap.add_argument("--dry-run", action="store_true", help="explicit no-op default")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.rows:
        ap.error("--rows is required (or --selftest)")
    return run(load_amends(a.rows), a.apply and not a.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
