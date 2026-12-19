#!/usr/bin/env python3
"""Close an OPEN docket row in place -- flip its marker and rewrite its head claim.

The docket had two verbs and needed three. `file-row.py` files NEW rows and refuses to
touch existing ones ("every pre-existing row survives byte-identically" is one of its own
checks); `amend-row.py` APPENDS to an existing row's body and deliberately cannot touch
the head marker. Neither can CLOSE a row, so every "this shipped" flip was a hand-edit to
a 682 KB file -- the exact hazard both of those tools were built to remove, left standing
on the one operation that runs after every shipping session.

Leaving it undone is not cosmetic. A row whose content has shipped but whose marker still
reads open is the shipped-but-never-flipped defect this repo runs a gate for: the docket
over-reports open work, the next session re-adjudicates a rule that is already live, and
`count-docket.py`'s open/closed split silently drifts from reality.

A ROW CAN LIVE IN TWO FILES, AND BOTH HEADS MOVE (G#553). roadmap.md holds every row;
an ingested candidate's BODY was relocated to roadmap-candidates.md behind a one-line
stub, and BOTH lines carry the same head. Closing only the one you happened to look at
leaves the two files disagreeing about the row's state -- so the home is not chosen, it is
ENUMERATED: every file whose row line matches is rewritten, and a row found in zero files
is a hard error, never a silent no-op.

THE HEAD IS REPLACED; THE BODY IS NOT TOUCHED. The estate's convention for a closed row
is `- **G#N** <closed-glyph> **SHIPPED <date> (<machine>) -- <what landed>**` followed by
the row's existing prose. The rule text lives in that prose, so it survives; what is
replaced is only the `CANDIDATE (...) -- <claim>` head, which is superseded the moment the
content ships to its target.

VERIFIED, BOTH DIRECTIONS (G#59), before anything is written:
  rejects-bad   -- every targeted row is actually closed afterwards, in every file it
                   lives in, and its open marker is gone
  accepts-good  -- every row NOT targeted survives byte-identically, in both files, and
                   every targeted row's BODY survives byte-identically too (the close
                   rewrites a head, never prose)
  plus: the row id set is unchanged (nothing added, removed or renumbered), the open
  count falls by exactly the number closed while the closed count rises by the same,
  the next-goal-id counter is untouched, no duplicate ids appear, each closed row stays
  on ONE line, and each closed row is bold-balanced afterwards.

Bold balance is scoped to the rows THIS run closes, for the same reason file-row.py and
amend-row.py scope theirs: the live docket carries pre-existing rows with an odd `**`
count, and a tool must not go red for someone else's defect nor silently rewrite rows it
was not asked to touch.

Rows are read from a JSON file: a list of objects with
    id     the docket id to close, e.g. 822 or "G#822"
    note   what landed -- goes into the head after the em dash (no newlines)
    state  optional; one of SHIPPED / RESOLVED / REFUTED (default SHIPPED)

Usage:
  python close-row.py --rows closes.json --machine <this machine's name> [--apply]
  python close-row.py --selftest

--dry-run is the default; --apply writes. Nothing is written unless every check passes.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from datetime import date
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
# head = id, glyph, then the first balanced bold run (the claim), then the body.
HEAD_RE = re.compile(r"^(- \*\*G#(\d+)\*\* )(\S+)( \*\*)(.*?)(\*\*)(.*)$")
CODE_SPAN_RE = re.compile(r"`[^`]*`")

RESOLVED, REFUTED = "✅", "❌"
STATE_MARKER = {"SHIPPED": RESOLVED, "RESOLVED": RESOLVED, "REFUTED": REFUTED}
OPEN_GLYPHS = {"\U0001F534", "\U0001F7E0", "\U0001F7E1", "\U0001F7E2"}


def _bold_count(text):
    """Count bold delimiters over the MARKDOWN layer, not the raw bytes (G#662)."""
    return CODE_SPAN_RE.sub("", text).count("**")


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(
        name, str(Path(__file__).resolve().parent / filename))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _cd():
    return _load("count_docket", "count-docket.py")


def _atomic():
    """One shared definition (G#651); a second copy here would be the G#415 trap."""
    return _load("atomic_write", "atomic_write.py").atomic_write_text


def norm_id(v):
    s = str(v).strip()
    return int(s[2:] if s.upper().startswith("G#") else s)


def close_head(line, state, today, machine, note):
    """Rewrite ONE row line's head. Returns the new line, or None if it will not parse."""
    m = HEAD_RE.match(line)
    if not m:
        return None
    pre, _gid, glyph, open_b, _claim, close_b, tail = m.groups()
    if glyph not in OPEN_GLYPHS:
        return None  # already closed, or an unknown marker -- never guess
    claim = "%s %s (%s) — %s" % (state, today, machine, note)
    return "%s%s%s%s%s%s" % (pre, STATE_MARKER[state], open_b, claim, close_b, tail)


def apply_closes(texts, rows, today, machine):
    """texts: {path: source}. Returns (new_texts, {id: [paths touched]}). Pure."""
    out = dict(texts)
    touched = {}
    for r in rows:
        gid = norm_id(r["id"])
        state = (r.get("state") or "SHIPPED").upper()
        if state not in STATE_MARKER:
            raise SystemExit("G#%d: unknown state %r" % (gid, state))
        note = (r.get("note") or "").strip()
        if not note or "\n" in note:
            raise SystemExit("G#%d: note must be non-empty and single-line" % gid)
        hit = []
        for path, src in list(out.items()):
            lines = src.split("\n")
            changed = False
            for i, line in enumerate(lines):
                if not line.startswith("- **G#%d** " % gid):
                    continue
                new = close_head(line, state, today, machine, note)
                if new is None:
                    raise SystemExit(
                        "G#%d in %s: head will not parse, or the row is already closed. "
                        "Refusing to guess." % (gid, Path(path).name))
                lines[i] = new
                changed = True
            if changed:
                out[path] = "\n".join(lines)
                hit.append(path)
        if not hit:
            raise SystemExit("G#%d: not found in any docket file" % gid)
        touched[gid] = hit
    return out, touched


def verify(before, after, rows, touched, cd, today, machine, primary):
    """before/after: {path: text}. `primary` is the key of the file holding EVERY
    row -- the state authority. Returns [(name, ok)]."""
    checks = []
    ids = [norm_id(r["id"]) for r in rows]

    # Counts are scored on the PRIMARY docket alone. It holds every row -- a relocated
    # body leaves a stub behind -- so concatenating the two files would make each split
    # row appear twice and read as a duplicate id.
    b, a = cd.count(before[primary]), cd.count(after[primary])
    checks.append(("open rows fell by exactly the number closed",
                   b["open"] - a["open"] == len(ids)))
    checks.append(("closed rows rose by exactly the number closed",
                   a["closed"] - b["closed"] == len(ids)))
    checks.append(("no duplicate ids introduced", not a["duplicate_ids"]))
    same_ids = True
    for path in before:
        same_ids = same_ids and ({int(x) for x, _ in ROW_RE.findall(before[path])}
                                 == {int(x) for x, _ in ROW_RE.findall(after[path])})
    checks.append(("the row id set is unchanged in every file "
                   "(nothing added or renumbered)", same_ids))
    a_ids = {int(x) for x, _ in ROW_RE.findall(after[primary])}
    checks.append(("every targeted id still exists in the primary docket",
                   set(ids) <= a_ids))
    checks.append(("the next-goal-id counter is untouched",
                   [COUNTER_RE.findall(before[p]) for p in sorted(before)]
                   == [COUNTER_RE.findall(after[p]) for p in sorted(after)]))

    # rejects-bad: each targeted row is closed in EVERY file it lives in.
    closed_ok, body_ok, one_line, balanced = True, True, True, True
    for r in rows:
        gid = norm_id(r["id"])
        state = (r.get("state") or "SHIPPED").upper()
        for path in touched[gid]:
            bl = [l for l in before[path].split("\n") if l.startswith("- **G#%d** " % gid)]
            al = [l for l in after[path].split("\n") if l.startswith("- **G#%d** " % gid)]
            one_line = one_line and len(bl) == len(al) == 1
            if not (bl and al):
                closed_ok = False
                continue
            mb, ma = HEAD_RE.match(bl[0]), HEAD_RE.match(al[0])
            if not (mb and ma):
                closed_ok = False
                continue
            closed_ok = closed_ok and ma.group(3) == STATE_MARKER[state] \
                and ma.group(3) not in OPEN_GLYPHS and state in ma.group(5) \
                and machine in ma.group(5) and today in ma.group(5)
            # accepts-good: the BODY is prose and must survive byte-identically.
            body_ok = body_ok and mb.group(7) == ma.group(7)
            balanced = balanced and _bold_count(al[0]) % 2 == 0
    checks.append(("every targeted row is closed in every file it lives in", closed_ok))
    checks.append(("every targeted row's BODY survives byte-identically", body_ok))
    checks.append(("every closed row stays on exactly one line", one_line))
    checks.append(("every CLOSED row is bold-balanced", balanced))

    # accepts-good: untargeted rows are untouched, in both files.
    untouched = True
    for path in before:
        bset = {l for l in before[path].split("\n") if ROW_RE.match(l)
                and int(ROW_RE.match(l).group(1)) not in ids}
        aset = set(after[path].split("\n"))
        untouched = untouched and bset <= aset
    checks.append(("every row NOT targeted survives byte-identically", untouched))
    return checks


def selftest():
    cd = _cd()
    ok = True

    def expect(n, c):
        nonlocal ok
        print("%s %s" % ("PASS" if c else "FAIL", n))
        ok = ok and c

    stub = ("# Roadmap\n\n<!-- next-goal-id: 50 -->\n\n"
            "- **G#10** \U0001F7E0 **CANDIDATE (proj 2026-01-01, ingested from `X.md`) "
            "— a split row.** [full row -> roadmap-candidates.md]\n"
            "- **G#11** \U0001F7E1 **CANDIDATE (proj 2026-01-01) — an unsplit row.** "
            "**Measured.** body prose.\n"
            "- **G#12** \U0001F7E2 **CANDIDATE (proj 2026-01-01) — a bystander.** body\n")
    bodies = ("# Candidates\n\n"
              "- **G#10** \U0001F7E0 **CANDIDATE (proj 2026-01-01, ingested from `X.md`) "
              "— a split row.** **Measured.** the real body. _(ingested 2026-01-01 "
              "from `DOCKET-INBOX-X.md`)_\n")
    before = {"d": stub, "c": bodies}
    rows = [{"id": 10, "note": "landed in the global rules"},
            {"id": "G#11", "note": "landed too", "state": "RESOLVED"}]
    after, touched = apply_closes(before, rows, "2026-09-09", "TestBox")

    expect("a SPLIT row is closed in BOTH files, not just the one you looked at",
           sorted(touched[10]) == ["c", "d"])
    expect("an UNSPLIT row is closed in the one file it lives in", touched[11] == ["d"])
    for n, c in verify(before, after, rows, touched, cd, "2026-09-09", "TestBox", "d"):
        expect("verify: " + n, c)
    d10 = [l for l in after["d"].split("\n") if l.startswith("- **G#10**")][0]
    c10 = [l for l in after["c"].split("\n") if l.startswith("- **G#10**")][0]
    expect("the closed head carries state, date and machine",
           "SHIPPED 2026-09-09 (TestBox)" in d10)
    expect("both copies of a split row get the SAME head",
           d10.split("**")[2] == c10.split("**")[2])
    expect("the stub keeps its pointer", "[full row -> roadmap-candidates.md]" in d10)
    expect("the relocated body is preserved verbatim", "the real body" in c10)
    expect("the bystander row is byte-identical",
           "- **G#12** \U0001F7E2 **CANDIDATE (proj 2026-01-01) — a bystander.** body"
           in after["d"])
    expect("a RESOLVED state is honoured, not silently coerced to SHIPPED",
           "RESOLVED 2026-09-09 (TestBox)" in after["d"])

    # DISCRIMINATING: closing a row that is already closed must be refused, not re-closed.
    try:
        apply_closes(after, [{"id": 10, "note": "again"}], "2026-09-09", "TestBox")
        expect("DISCRIMINATING: re-closing an already-closed row is refused", False)
    except SystemExit as e:
        expect("DISCRIMINATING: re-closing an already-closed row is refused",
               "already closed" in str(e))

    # DISCRIMINATING: an unknown id is a hard error, never a silent no-op.
    try:
        apply_closes(before, [{"id": 999, "note": "ghost"}], "2026-09-09", "TestBox")
        expect("DISCRIMINATING: an unknown id is a hard error", False)
    except SystemExit as e:
        expect("DISCRIMINATING: an unknown id is a hard error", "not found" in str(e))

    # DISCRIMINATING: closing only ONE file of a split row must FAIL the both-files check.
    half = dict(after)
    half["c"] = bodies  # roll the candidates file back to its open state
    hchecks = dict(verify(before, half, [rows[0]], {10: ["c", "d"]}, cd,
                          "2026-09-09", "TestBox", "d"))
    expect("DISCRIMINATING: closing a split row in only ONE file is caught",
           not hchecks["every targeted row is closed in every file it lives in"])

    # DISCRIMINATING: a body edited during the close must FAIL the body-survives check.
    tampered = dict(after)
    tampered["c"] = after["c"].replace("the real body", "a rewritten body")
    tchecks = dict(verify(before, tampered, [rows[0]], {10: ["c", "d"]}, cd,
                          "2026-09-09", "TestBox", "d"))
    expect("DISCRIMINATING: a body rewritten during the close is caught",
           not tchecks["every targeted row's BODY survives byte-identically"])

    expect("bold count ignores ** inside a code span",
           _bold_count("**real** and `r\"^\\*\\*#\"` quoted") == 2)
    print()
    print("selftest: %s" % ("ALL GREEN" if ok else "FAILURES"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rows", help="JSON file of rows to close")
    ap.add_argument("--machine", help="machine name recorded in the closed head")
    ap.add_argument("--date", help="close date (default: today)")
    ap.add_argument("--apply", action="store_true", help="write (default is a dry run)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.rows:
        ap.error("--rows is required unless --selftest")
    if not args.machine:
        ap.error("--machine is required: a closed row records WHERE it was closed")

    cd = _cd()
    today = args.date or date.today().strftime("%Y-%m-%d")
    rows = json.loads(Path(args.rows).read_text(encoding="utf-8"))
    before = {str(p): p.read_text(encoding="utf-8")
              for p in (DOCKET, CANDIDATES) if p.exists()}
    after, touched = apply_closes(before, rows, today, args.machine)

    checks = verify(before, after, rows, touched, cd, today, args.machine,
                    str(DOCKET))
    for n, c in checks:
        print("%s %s" % ("PASS" if c else "FAIL", n))
    bad = [n for n, c in checks if not c]
    print()
    for gid in sorted(touched):
        print("G#%-4d closed in %s" % (gid, ", ".join(Path(p).name for p in sorted(touched[gid]))))
    if bad:
        print("REFUSING TO WRITE - %d check(s) failed: %s" % (len(bad), "; ".join(bad)))
        return 1
    if not args.apply:
        print("\nDRY RUN - nothing written. Re-run with --apply.")
        return 0
    write = _atomic()
    for path, text in after.items():
        if text != before[path]:
            write(Path(path), text)
            print("WROTE %s" % Path(path).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
