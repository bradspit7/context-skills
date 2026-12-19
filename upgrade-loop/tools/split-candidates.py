#!/usr/bin/env python3
"""Split INGESTED-BUT-UNDISPOSITIONED candidate bodies out of roadmap.md, leaving stubs.

WHY (the decision the roadmap header reserved to the user, discharged 2026-09-08):
`READPATH_KB_LIMIT=900` fired at 980KB. The header set a falsification clause first --
"if the ceiling fires for any reason OTHER than the ingest continuing, the structural split
is not the answer" -- and it was discharged before this tool was written: of the 354,188 B
added since the closed-row rotation, 353,276 B (99.7%) came from `Ingest tranche N` commits
and 912 B from the one session wrap. The growth driver is the ingest, as predicted.

WHAT MOVES: a row that is OPEN and carries the ingest provenance marker
`_(ingested YYYY-MM-DD from \x60DOCKET-INBOX-...\x60)_`. That is a claim filed from another
project's inbox and not yet dispositioned -- 182 rows and 45.2% of the docket's bytes at the
time of writing. What stays: every row this project raised for itself, and every closed row
(those already rotate to `archive/` via `rotate-docket.py`, a different predicate on the
same machinery).

WHY IT IS NOT BYTE-SHUFFLING. A stub carries the id, the status glyph, the head claim and a
pointer -- which is exactly what a session-start read of a docket needs: what is open, what
is it, is it mine to work. The 2.5KB measured-incident body is what you read when you pick
the row UP. Measured on the session that built this: a slim-path briefing read the five
lead rows at ~40KB of context to produce five one-line summaries. The stubs ARE those
summaries.

WHY THE CANDIDATES FILE SITS AT THE REPO ROOT, beside the docket, and not in a subdirectory:
G#614 -- rotating content one directory deeper silently breaks every relative link in the
moved text, measured at 12 broken links across 6 archive files here, three of them created
by this repo's own rotation an hour before it was noticed. A same-directory move makes every
relative link correct BY CONSTRUCTION rather than by a rewrite that has to be trusted. The
invariant is still asserted (`links_ok`), so that if the file is ever relocated the check
goes RED instead of the links going quietly dead.

WHY IT IS NOT IN THE READ-PATH SUM, and why that is not the ceiling being gamed: the
candidates file is structurally an on-demand topic file -- reached from an index (the stubs)
only when you work that row -- and `session-evidence.sh` has excluded that class from the
sum since it was written, with a stated reason. The guard against abuse is that the same
script's complement line now reports the skipped set's BYTES rather than a file count, so a
relocation is visible AS a relocation (G#385: the cheapest way to silence a gate must never
be the defect the gate exists to catch).

BOTH DIRECTIONS ARE VERIFIED BEFORE ANYTHING IS WRITTEN (G#59):
  rejects-bad  -- every split body appears in the candidates file byte-identically, and no
                  split body is left behind in the docket
  accepts-good -- every RETAINED row survives byte-identically, and the docket's own parser
                  reports the same total/open/closed counts and the same id sequence
                  afterwards (a stub is still a row; a split moves bytes, never state)

APPEND, NOT CREATE-ONCE: unlike a dated archive, this file is a living holding pen -- each
ingest tranche adds rows that a later run splits. The already-split set is DERIVED from the
candidates file's real `- **G#N**` rows, never from a prose manifest (G#42: a declared list
is not an inventory; the 07 archive's `Rotated:` line does not parse and the 08 one is short
by 43 ids).

Usage:
  python split-candidates.py                # dry run (the default)
  python split-candidates.py --apply
  python split-candidates.py --promote 610 614
  python split-candidates.py --selftest
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# The central tooling repo: UPGRADE_LOOP_REPO, else the folder above this one.
REPO = Path(os.environ.get("UPGRADE_LOOP_REPO") or Path(__file__).resolve().parents[1])
DOCKET = REPO / "roadmap.md"
CANDIDATES = REPO / "roadmap-candidates.md"
POINTER = "roadmap-candidates.md"

# The provenance stamp `file-row.py` writes on every row it files from an inbox filing.
# Keyed on the CONSTRUCT the filer emits, not on a vocabulary guess (G#411): the same
# literal is asserted against `file-row.py`'s own source by `roster_check()` below, so a
# change to the filer's stamp fails loudly here instead of silently splitting nothing.
INGEST_RE = re.compile(r"_\(ingested \d{4}-\d{2}-\d{2} from `DOCKET-INBOX-[^`]+`\)_")
ROW_RE = re.compile(r"^- \*\*G#(\d+)\*\*[ \t]+(\S)")
LINK_RE = re.compile(r"\]\(([^)#\s][^)]*)\)")

HEADER = """# Roadmap candidates — ingested, awaiting disposition

Full bodies of docket rows that entered via the `DOCKET-INBOX-*` ingest and have not yet
been dispositioned. Each one keeps a one-line stub in [`roadmap.md`](roadmap.md) carrying
its id, status glyph and head claim, so `[[G#N]]` cross-references still resolve there and
`count-docket.py` still counts it as an open row. This file is the BODY; the docket is the
INDEX.

Split out by `split-candidates.py` on the measured basis that the ingest,
not ordinary docket growth, drove `roadmap.md` past its read-path ceiling (99.7% of the
bytes added after the 2026-09 closed-row rotation came from ingest tranches).

**This file is not on the session-start read path.** It is opened when you pick a row up.
Its size is reported by `session-evidence.sh` under *not in the start set*, in bytes, so
relocation can never read as retirement.

**To bring a row back into the docket proper** (you are working it, or it grew a decision):
`python split-candidates.py --promote <id>` — that replaces the stub with
the full body and removes it from here. Rows are never edited in both places.

---

"""


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _cd():
    """Reuse the committed classifier rather than re-deriving one (G#447).

    The real parser resolves RESOLVED -> REOPENED -> RESOLVED chains and takes the LAST
    declared state. A fresh regex here would be a second opinion nothing compares.
    """
    return _load("count_docket", Path(__file__).resolve().parent / "count-docket.py")


def _rd():
    """Reuse the rotation's row splitter and stub builder.

    `make_stub` is bold-balance-safe and blank-separator-aware; both properties were paid
    for by real defects on this docket, and a second copy here would be the G#415 trap --
    a duplicated construct with a comment asking someone to keep it in sync.
    """
    return _load("rotate_docket", Path(__file__).resolve().parent / "rotate-docket.py")


atomic_write_text = _load(
    "atomic_write", Path(__file__).resolve().parent / "atomic_write.py").atomic_write_text


def candidate_ids(text):
    """Ids already held by the candidates file, DERIVED from its real rows (G#42)."""
    return {int(x) for x in re.findall(r"^- \*\*G#(\d+)\*\*", text, re.M)}


def is_candidate(marker, text, cd):
    """OPEN + carries the ingest provenance stamp. Both halves are load-bearing.

    Dropping the OPEN half would move closed rows here instead of to the dated archive,
    splitting one lifecycle across two destinations; dropping the ingest half would move
    rows this project raised for itself, which are not awaiting disposition -- they are
    the work.
    """
    return marker not in cd.CLOSED_MARKERS and bool(INGEST_RE.search(text))


def split(src, prev_ids, cd, rd):
    """Return (new_docket, new_bodies, moved, all_rows, stubs, skipped_small). Pure."""
    header, rows, _ = rd.split_rows(src)
    out_rows, moved, stubs, skipped_small = [], [], [], []
    for gid, marker, text in rows:
        if is_candidate(marker, text, cd) and gid not in prev_ids:
            stub = rd.make_stub(text, POINTER)
            # A row already shorter than its own stub is ALREADY a summary; "splitting" it
            # would replace it with a longer pointer to itself and move nothing.
            if len(stub) >= len(text):
                skipped_small.append((gid, marker, text))
                out_rows.append(text)
                continue
            moved.append((gid, marker, text))
            stubs.append(stub)
            # Carry the row's trailing blank separator across. A bare stub silently deletes
            # it -- measured on the closed-row rotation as 111 vanished blank lines, which
            # retabbed a loose list into a tight one while every content check stayed green.
            out_rows.append(stub + text[len(text.rstrip("\n")):])
        else:
            out_rows.append(text)
    new_docket = "\n".join(header.split("\n") + out_rows) if header else "\n".join(out_rows)
    if not new_docket.endswith("\n"):
        new_docket += "\n"
    new_bodies = "\n".join(text for _, _, text in moved)
    if new_bodies and not new_bodies.endswith("\n"):
        new_bodies += "\n"
    return new_docket, new_bodies, moved, rows, stubs, skipped_small


def promote(src, cand, ids, rd):
    """Move full bodies back from the candidates file into the docket, replacing stubs.

    The resolution path. Without it this file is a one-way trap: durable and resolvable but
    with no way back, which is the third part of G#340 (a durable intermediate state owes a
    resolution path, not just a representation).
    """
    header, drows, _ = rd.split_rows(src)
    chdr, crows, _ = rd.split_rows(cand)
    bodies = {g: t for g, _, t in crows}
    missing = [g for g in ids if g not in bodies]
    out, restored = [], []
    for gid, _m, text in drows:
        if gid in ids and gid in bodies:
            body = bodies[gid]
            # Keep the stub's trailing separator so the docket's shape is unchanged.
            out.append(body.rstrip("\n") + text[len(text.rstrip("\n")):])
            restored.append(gid)
        else:
            out.append(text)
    new_docket = "\n".join(header.split("\n") + out) if header else "\n".join(out)
    if not new_docket.endswith("\n"):
        new_docket += "\n"
    kept = [t for g, _, t in crows if g not in set(restored)]
    new_cand = "\n".join(chdr.split("\n") + kept) if chdr else "\n".join(kept)
    if not new_cand.endswith("\n"):
        new_cand += "\n"
    return new_docket, new_cand, restored, missing


def links_ok(moved, src_dir, dst_dir):
    """Every relative link in a moved body must resolve the same from the destination.

    True by construction while both files share a directory -- which is exactly why it is
    asserted rather than assumed. If the candidates file is ever moved into a subdirectory,
    this goes RED and names the links, instead of them dying silently the way G#614's 12
    archive links did over months of correct, by-the-book rotations.
    """
    bad = []
    for _g, _m, text in moved:
        for m in LINK_RE.finditer(text):
            link = m.group(1)
            if link.startswith(("http://", "https://", "mailto:", "#", "~")):
                continue
            at_src = (src_dir / link).exists()
            at_dst = (dst_dir / link).exists()
            if at_src and not at_dst:
                bad.append(link)
    return bad


def verify(src, new_docket, all_bodies, moved, cd, rd, stubs):
    """Both directions, before anything is written. Returns [(name, ok)]."""
    checks = []
    before, after = cd.count(src), cd.count(new_docket)
    checks.append(("row count preserved (a stub is still a row)",
                   before["total"] == after["total"]))
    checks.append(("open count unchanged (a split moves bytes, not state)",
                   before["open"] == after["open"]))
    checks.append(("closed count unchanged", before["closed"] == after["closed"]))
    checks.append(("no unknown markers introduced", not after["unknown"]))
    checks.append(("no duplicate ids introduced", not after["duplicate_ids"]))
    # rejects-bad
    checks.append(("every moved body is byte-identical in the candidates file",
                   all(text in all_bodies for _, _, text in moved)))
    checks.append(("no moved body left behind in the docket",
                   not any(text in new_docket for _, _, text in moved)))
    # accepts-good
    _, old_rows, _ = rd.split_rows(src)
    moved_ids = {g for g, _, _ in moved}
    retained = [t for g, _, t in old_rows if g not in moved_ids]
    checks.append(("every retained row survives byte-identically",
                   all(t in new_docket for t in retained)))
    # ID SEQUENCE, not just the count. A count is preserved by a stub that lost its id or
    # by two rows swapping places; the docket's cross-references key on the id, so the
    # sequence is the thing that must not move.
    ids_before = [g for g, _, _ in old_rows]
    ids_after = [g for g, _, _ in rd.split_rows(new_docket)[1]]
    checks.append(("the docket's id sequence is unchanged", ids_before == ids_after))
    checks.append(("the candidates file holds every moved id",
                   candidate_ids(all_bodies) >= moved_ids))
    checks.append(("every GENERATED stub is bold-balanced",
                   all(t.count("**") % 2 == 0 for t in stubs)))
    # STRUCTURAL. Every check above scores CONTENT, and all of them stayed green on the
    # sibling rotation while a first cut silently deleted 111 blank lines. Damage done
    # where a row was REMOVED is invisible to checks that only score retained rows.
    def _blanks(s):
        return sum(1 for l in s.split("\n") if not l.strip())

    interior = sum(_blanks(t[:len(t.rstrip("\n"))]) for _g, _m, t in moved)
    checks.append(("blank-line count changes by exactly the moved bodies' interior blanks",
                   _blanks(src) - _blanks(new_docket) == interior))
    # LINE-EXACT, not startswith(): the header ends in a newline, so a prefix test still
    # passes when the blank line separating header from first row is squashed -- precisely
    # the join bug this shape is meant to catch.
    _hdr = rd.split_rows(src)[0].split("\n")
    checks.append(("the header region is line-identical",
                   new_docket.split("\n")[:len(_hdr)] == _hdr))
    bad = links_ok(moved, DOCKET.parent, CANDIDATES.parent)
    checks.append(("every relative link in a moved body still resolves at the destination",
                   not bad))
    return checks


def roster_check():
    """Assert the provenance stamp this tool keys on is the one the FILER actually writes.

    A keyword-keyed guard silently exempts every instance not containing its token (G#411),
    and the token here lives in a different file. So derive rather than trust: read
    `file-row.py`'s source and require the literal shape to be present. If the filer's stamp
    changes, this fails loudly instead of splitting zero rows and reporting a clean run --
    a degenerate partition is INVALID, not "nothing found" (G#427).
    """
    src = (Path(__file__).resolve().parent / "file-row.py").read_text(encoding="utf-8")
    return "(ingested " in src and "DOCKET-INBOX-" in src


def selftest():
    cd, rd = _cd(), _rd()
    ok = True

    def expect(name, cond):
        nonlocal ok
        print("%s %s" % ("PASS" if cond else "FAIL", name))
        ok = ok and cond

    stamp = "_(ingested 2026-09-08 from `DOCKET-INBOX-2026-01-01-X.md`)_"
    # Bodies must exceed their own stub or every row takes the skip-small branch and the
    # split path is never exercised -- a fixture that silences the branch under test proves
    # nothing (G#416).
    filler = " padding that makes this body exceed its own stub length." * 12
    src = (
        "# Docket\n\n<!-- next-goal-id: 9 -->\n\n## Open\n\n"
        "- **G#1** \U0001F7E0 **CANDIDATE (ingested) — an ingested open row.** body." + filler + " " + stamp + "\n"
        "  continuation line owned by G#1\n\n"
        "- **G#2** \U0001F7E0 **CANDIDATE — a HOME-GROWN open row.** body." + filler + "\n\n"
        "- **G#3** ✅ **RESOLVED 2026-01-01 — a closed row.** body." + filler + " " + stamp + "\n\n"
        "- **G#4** \U0001F7E2 **CANDIDATE (ingested) — second ingested row.** body." + filler + " " + stamp + "\n"
    )
    new, bodies, moved, allr, stubs, small = split(src, set(), cd, rd)
    expect("moves ingested OPEN rows only", [g for g, _, _ in moved] == [1, 4])
    expect("a HOME-GROWN open row stays in the docket",
           "a HOME-GROWN open row" in new and "a HOME-GROWN open row" not in bodies)
    expect("a CLOSED ingested row stays (it belongs to the dated archive, not here)",
           "a closed row" in new and "a closed row" not in bodies)
    expect("multi-line body follows its row", "continuation line owned by G#1" in bodies)
    expect("multi-line body left the docket", "continuation line owned by G#1" not in new)
    for name, cond in verify(src, new, bodies, moved, cd, rd, stubs):
        expect("verify: " + name, cond)

    # already-split rows are not moved twice
    _n2, _b2, moved2, _a2, _s2, _k2 = split(src, {1}, cd, rd)
    expect("a row already in the candidates file is skipped", [g for g, _, _ in moved2] == [4])

    # DISCRIMINATING: each check must go RED under the defect it names.
    def named(chks, needle):
        return next(v for n, v in chks if needle in n)

    holed = bodies.replace("continuation line owned by G#1", "")
    expect("DISCRIMINATING: a missing body fails byte-identity",
           not named(verify(src, new, holed, moved, cd, rd, stubs), "byte-identical in the candidates"))
    leftover = new + "\n" + moved[0][2]
    expect("DISCRIMINATING: a body left behind in the docket is caught",
           not named(verify(src, leftover, bodies, moved, cd, rd, stubs), "left behind"))
    dropped = new.replace(stubs[0] + "\n\n", stubs[0] + "\n")
    expect("DISCRIMINATING: dropping a stub's trailing blank fails the blank check",
           dropped != new and
           not named(verify(src, dropped, bodies, moved, cd, rd, stubs), "blank-line count"))
    hdr = rd.split_rows(src)[0]
    squashed = new.replace(hdr + "\n- **G#1**", hdr.rstrip("\n") + "\n- **G#1**", 1)
    expect("DISCRIMINATING: a squashed header fails the header check",
           squashed != new and
           not named(verify(src, squashed, bodies, moved, cd, rd, stubs), "header region"))
    renum = new.replace("- **G#4**", "- **G#5**", 1)
    expect("DISCRIMINATING: a changed id fails the sequence check",
           not named(verify(src, renum, bodies, moved, cd, rd, stubs), "id sequence"))
    bad_stubs = [s.replace("[full row ->", "**oops [full row ->") for s in stubs]
    expect("DISCRIMINATING: an unbalanced stub fails the balance check",
           not all(s.count("**") % 2 == 0 for s in bad_stubs))

    # DISCRIMINATING: the skip is a SIZE threshold, not "short rows never move". Without
    # this arm, "skipped" is indistinguishable from "no ingested row ever reached the
    # split branch at all".
    src2 = (
        "# Docket\n\n## Open\n\n"
        "- **G#7** \U0001F7E0 **CANDIDATE — short head.** " + stamp + "\n"
        "  " + ("a very long continuation line owned by G#7. " * 20) + "\n"
        "- **G#8** \U0001F7E0 " + stamp + "\n"
    )
    _n3, _b3, m3, _a3, _s3, k3 = split(src2, set(), cd, rd)
    expect("DISCRIMINATING: a short-headed row with a long body DOES move",
           [g for g, _, _ in m3] == [7] and [g for g, _, _ in k3] == [8])

    # The link invariant, both directions.
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "sub").mkdir()
        (root / "target.md").write_text("x", encoding="utf-8")
        body = [(1, "\U0001F7E0", "- **G#1** x see [a](target.md) and [b](nowhere.md)\n")]
        expect("same-directory move breaks no link", not links_ok(body, root, root))
        expect("DISCRIMINATING: a move into a subdirectory IS caught",
               links_ok(body, root, root / "sub") == ["target.md"])
        expect("a link resolving nowhere at the source is not blamed on the move",
               "nowhere.md" not in links_ok(body, root, root / "sub"))

    # promote(), the way back.
    cand = HEADER + bodies
    pd, pc, restored, missing = promote(new, cand, {1}, rd)
    expect("promote restores the full body to the docket",
           "continuation line owned by G#1" in pd and restored == [1])
    expect("promote removes it from the candidates file",
           "continuation line owned by G#1" not in pc)
    expect("promote leaves the other candidate alone", "second ingested row" in pc)
    expect("promote preserves the docket's id sequence",
           [g for g, _, _ in rd.split_rows(pd)[1]] == [g for g, _, _ in rd.split_rows(new)[1]])
    _pd2, _pc2, _r2, missing2 = promote(new, cand, {99}, rd)
    expect("promote REPORTS an id the candidates file does not hold", missing2 == [99])

    expect("the provenance stamp matches what file-row.py writes", roster_check())

    print()
    print("selftest: %s" % ("ALL GREEN" if ok else "FAILURES"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=False)
    g.add_argument("--apply", action="store_true", help="write the candidates file and rewrite the docket")
    g.add_argument("--selftest", action="store_true", help="run the built-in fixtures")
    g.add_argument("--promote", nargs="+", metavar="ID", type=int,
                   help="move rows back from the candidates file into the docket")
    ap.add_argument("--dry-run", action="store_true", help="report only; write nothing")
    args = ap.parse_args()
    # No action named: the safe one. An unknown-argument fall-through to the destructive
    # branch is the G#448 shape; here the default is read-only.
    if not (args.apply or args.selftest or args.promote):
        args.dry_run = True

    if args.selftest:
        return selftest()

    cd, rd = _cd(), _rd()
    src = DOCKET.read_text(encoding="utf-8")
    cand = CANDIDATES.read_text(encoding="utf-8") if CANDIDATES.exists() else ""

    if args.promote:
        if not cand:
            print("REFUSING - %s does not exist; nothing to promote" % CANDIDATES.name)
            return 1
        new_docket, new_cand, restored, missing = promote(src, cand, set(args.promote), rd)
        if missing:
            print("REFUSING - the candidates file does not hold: %s"
                  % ", ".join("G#%d" % g for g in missing))
            return 1
        before, after = cd.count(src), cd.count(new_docket)
        if before["total"] != after["total"] or before["open"] != after["open"]:
            print("REFUSING - promote changed the docket's row/open counts")
            return 1
        print("promoting: %s" % ", ".join("G#%d" % g for g in restored))
        print("docket bytes: %d -> %d" % (len(src.encode("utf-8")),
                                          len(new_docket.encode("utf-8"))))
        if args.dry_run:
            print("DRY RUN - nothing written.")
            return 0
        atomic_write_text(DOCKET, new_docket)
        atomic_write_text(CANDIDATES, new_cand)
        print("WROTE both files.")
        return 0

    if not roster_check():
        # A degenerate partition is INVALID, not "nothing found" (G#427). If the filer's
        # provenance stamp has changed, this tool would split zero rows and report a clean
        # no-op -- byte-indistinguishable from "everything is already split".
        print("REFUSING - the ingest provenance stamp is not present in file-row.py; the "
              "predicate this tool keys on may have drifted. Re-derive it before splitting.")
        return 1

    prev = candidate_ids(cand)
    new_docket, new_bodies, moved, all_rows, stubs, skipped_small = split(src, prev, cd, rd)
    all_bodies = (cand if cand else HEADER) + new_bodies
    checks = verify(src, new_docket, all_bodies, moved, cd, rd, stubs)

    b_src, b_new = (len(x.encode("utf-8")) for x in (src, new_docket))
    b_cand = len(all_bodies.encode("utf-8"))
    print("docket:              %s" % DOCKET)
    print("rows total:          %d" % len(all_rows))
    print("already split:       %d (derived from %s's real rows)"
          % (len(prev), CANDIDATES.name))
    print("splitting now:       %d" % len(moved))
    print("skipped (already shorter than their own stub): %d" % len(skipped_small))
    _odd = sum(1 for l in new_docket.splitlines()
               if ROW_RE.match(l) and l.count("**") % 2)
    print("pre-existing row lines with odd ** (untouched, not ours): %d" % _odd)
    # BYTES, not len(str): this docket is full of em-dashes and emoji markers, so a
    # character count under-reports by ~12KB here (G#567 was filed on that confusion).
    print("docket bytes:        %d -> %d  (%+d)" % (b_src, b_new, b_new - b_src))
    print("candidates bytes:    %d -> %d" % (len(cand.encode('utf-8')), b_cand))
    print("read-path ceiling:   %dKB -> %dKB (limit 900KB)" % (b_src // 1024, b_new // 1024))
    print()
    for name, okc in checks:
        print("%s %s" % ("PASS" if okc else "FAIL", name))
    failed = [n for n, o in checks if not o]
    print()
    if not moved:
        # Say NOTHING TO DO in its own words. A no-op borrowing the wording of a real run
        # is the G#632/G#649 shape -- the operator's next move is decided by this line.
        print("EFFECT   nothing to split: every ingested open row is already in %s"
              % CANDIDATES.name)
    else:
        print("EFFECT   docket shrinks by %d bytes (%.1f%%); %d bytes relocated, not retired"
              % (b_src - b_new, 100.0 * (b_src - b_new) / b_src, b_cand - len(cand.encode('utf-8'))))
    if failed:
        print("REFUSING TO WRITE - %d check(s) failed: %s" % (len(failed), "; ".join(failed)))
        return 1
    if args.dry_run:
        print("DRY RUN - nothing written. Re-run with --apply.")
        return 0
    atomic_write_text(CANDIDATES, all_bodies)
    atomic_write_text(DOCKET, new_docket)
    print("WROTE %s and rewrote %s" % (CANDIDATES.name, DOCKET.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
