#!/usr/bin/env python3
"""Rotate CLOSED docket rows out of roadmap.md into a dated archive, leaving stubs.

FOR A WRAP, USE THE SHIPPED TOOL: ~/.claude/skills/update-context/scripts/rotate-docket.py
(this repo ships it as skills/update-context/scripts/rotate-docket.py). It reads any
project's docket dialect, appends to an existing monthly archive and keeps rows carrying a
standing decision live. This file stays because split-candidates.py imports its
split_rows() and make_stub() for this repo's G#N docket.

Third time this estate has done this by hand (2026-07, 2026-08, 2026-09), and the
hand-runs drifted: `archive/roadmap-closed-2026-08.md` states that "one-liner stubs
with `-> archive` pointers remain in the docket" -- measured, ZERO of the 69 rows it
rotated carry any pointer. A prose claim about an operation nothing re-performs is
the G#415 shape; this script is the mechanism.

WHY STUBS AND NOT DELETION (G#547): a `[[G#NNN]]` cross-reference resolves against the
docket. Deleting a closed row severs every reference to it while leaving the reference
text intact -- a set-membership check still passes, so nothing reports the break. A stub
keeps the anchor present and points at the full body.

WHAT IS NOT ROTATED: a row already present in a prior archive. That set is DERIVED from
the archives' real `- **G#N**` rows, never from their `Rotated:` prose line -- the 07
archive's line does not even parse, and a declared list is not an inventory (G#42).

BOTH DIRECTIONS ARE VERIFIED before anything is written (G#59):
  rejects-bad  -- every rotated body must appear in the archive byte-identically
  accepts-good -- every retained row must survive unchanged, and the docket's own
                  parser must report the SAME open/closed counts afterwards (a stub
                  is still a row; rotation moves bytes, never state)

Usage:
  python rotate-docket.py --dry-run      # report, write nothing
  python rotate-docket.py --apply
  python rotate-docket.py --selftest
"""

from __future__ import annotations

import argparse
import importlib.util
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
ARCHIVE_DIR = REPO / "archive"
ROW_RE = re.compile(r"^- \*\*G#(\d+)\*\*[ \t]+(\S)")
POINTER = "archive/roadmap-closed-%s.md"


def _atomic():
    """One shared definition (G#651); a second copy here would be the G#415 trap."""
    spec = importlib.util.spec_from_file_location(
        "atomic_write", str(Path(__file__).resolve().parent / "atomic_write.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.atomic_write_text


atomic_write_text = _atomic()


def _load_count_docket():
    """Reuse the committed classifier rather than re-deriving one (G#447).

    The real parser handles RESOLVED -> REOPENED -> RESOLVED chains and takes the LAST
    declared state; a fresh regex here would be a second opinion nothing compares.
    """
    spec = importlib.util.spec_from_file_location(
        "count_docket", str(Path(__file__).resolve().parent / "count-docket.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def split_rows(src):
    """[(gid, marker, text)] in file order, plus the header text before the first row.

    A row owns every line up to the next row start -- 15 rows on this docket carry
    multi-line bodies (tables, sub-bullets), and a line-oriented split would orphan them.
    """
    lines = src.split("\n")
    starts = [i for i, l in enumerate(lines) if ROW_RE.match(l)]
    if not starts:
        return "", [], ""
    header = "\n".join(lines[:starts[0]])
    rows = []
    for k, i in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        m = ROW_RE.match(lines[i])
        rows.append((int(m.group(1)), m.group(2), "\n".join(lines[i:end])))
    return header, rows, ""


def archived_ids(archive_dir):
    """IDs already held by a prior archive, DERIVED from its real rows.

    Not from the `Rotated:` prose line: on this estate that line is absent from one
    archive and short by 43 ids in the other, so trusting it would re-rotate 43 rows
    that already live in an archive and duplicate their bodies.
    """
    ids = set()
    for p in sorted(archive_dir.glob("roadmap-closed-*.md")):
        ids |= {int(x) for x in
                re.findall(r"^- \*\*G#(\d+)\*\*", p.read_text(encoding="utf-8"), re.M)}
    return ids


def make_stub(text, pointer):
    """One line that keeps the anchor, the marker, and the head claim; then a pointer.

    Truncation is BOLD-BALANCED. `**` is a paired delimiter, so cutting mid-pair leaks
    emphasis across the rest of the document -- the G#426 family, where a paired-tag
    operation silently damages everything downstream of the cut. We only ever cut at a
    position with an even number of `**` before it, so the stub is closed by construction.
    """
    head = text.split("\n", 1)[0]
    marks = [m.start() for m in re.finditer(r"\*\*", head)]
    # `- **G#N**` is pair 1; the row's head claim is pair 2. Cut after pair 2 when present.
    if len(marks) >= 4:
        cut = marks[3] + 2
    else:
        cut = min(len(head), 220)
        while cut > 0 and head.count("**", 0, cut) % 2:
            cut -= 1
        while cut > 0 and cut < len(head) and not head[cut - 1].isspace():
            cut -= 1
    stub = head[:cut].rstrip()
    if stub.count("**") % 2:                      # never emit an unbalanced stub
        stub += "**"
    return "%s [full row -> %s]" % (stub, pointer)


LINK_RE = re.compile(r"\]\(([^)#\s][^)]*)\)")


def rewrite_links(text, from_dir, to_dir, repo=REPO):
    """Re-point relative links in text moved from `from_dir` into `to_dir`.

    Rotation moves content VERBATIM into an archive one directory deeper than the file
    it came from. Verbatim is right for the prose and wrong for the LINKS: every relative
    path was written against the SOURCE's directory, so it dangles on arrival -- and a
    self-referencing `](archive/X.md)` inside `archive/X.md` now means `archive/archive/X.md`.
    Measured on this repo: 11 such links across 6 archive files, accumulated over months of
    correct, by-the-book rotations. Not one came from a careless edit.

    ONLY rewrites a link that (a) does NOT resolve from the destination and (b) DOES resolve
    from the source. That pair is the whole safety argument: prose like `[[G#87]](a)` and a
    regex inside a code span resolve nowhere, so they are never touched. Anything that
    resolves nowhere is left alone and RETURNED for reporting rather than guessed at.
    """
    changed, unresolved = [], []

    def sub(m):
        link = m.group(1)
        if link.startswith(("http://", "https://", "mailto:", "#", "~")):
            return m.group(0)
        if (to_dir / link).exists():
            return m.group(0)                      # already correct at the destination
        src_target = (from_dir / link).resolve()
        if not src_target.exists():
            unresolved.append(link)                # never guess -- report it
            return m.group(0)
        try:
            new = os.path.relpath(src_target, to_dir).replace("\\", "/")
        except ValueError:
            unresolved.append(link)
            return m.group(0)
        changed.append((link, new))
        return "](%s)" % new

    return LINK_RE.sub(sub, text), changed, unresolved


def rotate(src, prev_ids, stamp, cd):
    """Return (new_docket, archive, rotated, all_rows, stubs, skipped_small).

    Pure -- writes nothing."""
    header, rows, _ = split_rows(src)
    pointer = POINTER % stamp
    rotated, out_rows, stubs, skipped_small = [], [], [], []
    for gid, marker, text in rows:
        if marker in cd.CLOSED_MARKERS and gid not in prev_ids:
            stub = make_stub(text, pointer)
            # A row already shorter than its own stub is ALREADY a summary -- an
            # earlier era left several closed rows as bare one-liners. "Rotating" one
            # moves nothing into the archive that is not already visible, and would
            # replace a 97-byte row with a 150-byte pointer to itself.
            if len(stub) >= len(text):
                skipped_small.append((gid, marker, text))
                out_rows.append(text)
                continue
            rotated.append((gid, marker, text))
            stubs.append(stub)
            # A row's span runs to the NEXT row start, so it carries whatever blank
            # separator lines followed it. Emitting a bare stub silently deletes them:
            # measured, 111 blank lines vanished from a 527-row docket, retabbing a
            # loose list into a tight one. Nothing in the row-count or byte-identity
            # checks can see that -- they only score retained rows. Carry the trailing
            # blanks across so a stubbed row occupies the same shape as the row it
            # replaces, and the diff stays a content diff.
            out_rows.append(stub + text[len(text.rstrip("\n")):])
        else:
            out_rows.append(text)

    # Join header LINES and row texts in one pass. Concatenating a pre-joined header
    # onto the rows drops the blank line that separated the header from the first row
    # (the join swallows the empty final element).
    new_docket = "\n".join(header.split("\n") + out_rows) if header else "\n".join(out_rows)
    if not new_docket.endswith("\n"):
        new_docket += "\n"

    ids = " . ".join("G#%d" % g for g, _, _ in rotated)
    archive = (
        "# Docket - closed rows archive (%s rotation)\n\n"
        "Verbatim rows rotated out of `roadmap.md`'s open-candidates section on %s by\n"
        "`rotate-docket.py`. Bodies are byte-identical to the docket at\n"
        "rotation time and appear in the source docket's order. IDs are stable and never\n"
        "reused; a one-line stub carrying the same head marker and a pointer back here\n"
        "remains in `roadmap.md`, so every `[[G#N]]` cross-reference still resolves.\n\n"
        "Rotated (%d rows): %s\n\n---\n\n" % (stamp, stamp, len(rotated), ids)
    ) + "\n".join(text for _, _, text in rotated) + "\n"
    archive, link_changes, link_unresolved = rewrite_links(
        archive, DOCKET.parent, ARCHIVE_DIR)
    return (new_docket, archive, rotated, rows, stubs, skipped_small,
            link_changes, link_unresolved)


def verify(src, new_docket, archive, rotated, cd, stubs):
    """Both directions, before anything is written. Returns [(name, ok)]."""
    checks = []
    before, after = cd.count(src), cd.count(new_docket)
    checks.append(("row count preserved (a stub is still a row)",
                   before["total"] == after["total"]))
    checks.append(("open count unchanged (rotation moves bytes, not state)",
                   before["open"] == after["open"]))
    checks.append(("closed count unchanged", before["closed"] == after["closed"]))
    checks.append(("no unknown markers introduced", not after["unknown"]))
    checks.append(("no duplicate ids introduced", not after["duplicate_ids"]))
    # rejects-bad: every rotated body must be recoverable byte-identically
    checks.append(("every rotated body is byte-identical in the archive",
                   all(text in archive for _, _, text in rotated)))
    checks.append(("archive holds exactly the rotated ids",
                   [int(x) for x in re.findall(r"^- \*\*G#(\d+)\*\*", archive, re.M)]
                   == [g for g, _, _ in rotated]))
    # accepts-good: retained rows survive untouched
    _, old_rows, _ = split_rows(src)
    rotated_ids = {g for g, _, _ in rotated}
    retained = [t for g, _, t in old_rows if g not in rotated_ids]
    checks.append(("every retained row survives byte-identically",
                   all(t in new_docket for t in retained)))
    checks.append(("no rotated body left behind in the docket",
                   not any(text in new_docket for _, _, text in rotated)))
    # Scoped to the stubs THIS run generates. 24 pre-existing row lines on the live
    # docket already carry an odd `**` count; they pass through untouched, and folding
    # them in would make a real check permanently red for a defect that is not ours and
    # that this tool must not silently rewrite. The count is reported in main() rather
    # than dropped, so the narrowing is visible instead of silent (G#493).
    checks.append(("every GENERATED stub is bold-balanced",
                   all(t.count("**") % 2 == 0 for t in stubs)))
    # STRUCTURAL. Every check above scores CONTENT -- rows, ids, states, byte-identity of
    # retained rows -- and all of them stayed green while a first cut silently deleted 111
    # blank lines (a stub dropped the separator its row had carried, and the header join
    # swallowed one more). Nothing that scores only retained rows can see damage done where
    # a row was removed. So account for the blank lines independently: the only ones that
    # may disappear are those INTERIOR to a rotated body.
    def _blanks(s):
        return sum(1 for l in s.split("\n") if not l.strip())

    interior = 0
    for _g, _m, t in rotated:
        body = t[:len(t.rstrip("\n"))]          # drop the trailing separator
        interior += _blanks(body)
    checks.append(("blank-line count changes by exactly the rotated bodies' interior blanks",
                   _blanks(src) - _blanks(new_docket) == interior))
    # LINE-EXACT, not startswith(): the header ends in a newline, so a prefix test still
    # passes when the blank line separating the header from the first row is squashed --
    # precisely the join bug this is meant to catch. Compare the leading lines instead.
    _hdr_lines = split_rows(src)[0].split("\n")
    checks.append(("the header region is line-identical",
                   new_docket.split("\n")[:len(_hdr_lines)] == _hdr_lines))
    checks.append(("head/body contradictions not increased",
                   len(cd.contradictions(cd_rows(new_docket, cd), new_docket))
                   <= len(cd.contradictions(cd_rows(src, cd), src))
                   if hasattr(cd, "contradictions") else True))
    # NOTE: "the docket got smaller" is deliberately NOT here. It is the expected
    # OUTCOME on real data, not an invariant of the operation -- rotating rows whose
    # bodies are shorter than their own stubs legitimately grows the file, and a
    # correctness gate that blocks on it would refuse a valid rotation. Effectiveness
    # is reported as an advisory in main(); only correctness blocks the write.
    return checks


def cd_rows(src, cd):
    return cd.parse_rows(src)


def selftest():
    """Discriminating fixtures: each must FAIL a specific check when broken."""
    cd = _load_count_docket()
    ok = True

    def expect(name, cond):
        nonlocal ok
        print("%s %s" % ("PASS" if cond else "FAIL", name))
        ok = ok and cond

    # Bodies must be LONGER than the stub they would produce, or every row takes the
    # skip-small branch and the rotation path is never exercised at all -- a fixture
    # that silences the branch under test proves nothing (G#416).
    filler = " padding to exceed the stub length." * 12
    src = (
        "# Docket\n\n<!-- next-goal-id: 6 -->\n\n## Open\n\n"
        "- **G#1** \U0001F7E0 **CANDIDATE** open body\n"
        "- **G#2** ✅ **RESOLVED 2026-01-01 — a closed row.** long body here." + filler + "\n"
        "  continuation line owned by G#2\n"
        "- **G#3** ❌ **REFUTED 2026-01-02 — refuted row.** more body." + filler + "\n"
        "- **G#4** \U0001F7E2 **CANDIDATE** another open row\n"
        "- **G#5** ✅ 2026-01-03 — already a one-liner.\n"
    )
    new, arch, rot, _, stubs, small, _lc, _lu = rotate(src, set(), "2026-09", cd)
    expect("rotates both closed markers, leaves open rows", [g for g, _, _ in rot] == [2, 3])
    expect("a row already shorter than its own stub is skipped, not rotated",
           [g for g, _, _ in small] == [5])
    expect("a skipped-small row stays in the docket verbatim",
           "- **G#5** ✅ 2026-01-03 — already a one-liner." in new)
    expect("a skipped-small row does NOT enter the archive", "G#5" not in arch)
    for name, cond in verify(src, new, arch, rot, cd, stubs):
        expect("verify: " + name, cond)
    expect("multi-line body follows its row into the archive",
           "continuation line owned by G#2" in arch)
    expect("multi-line body no longer in the docket",
           "continuation line owned by G#2" not in new)
    expect("open rows untouched", "- **G#1** \U0001F7E0 **CANDIDATE** open body" in new)

    # already-archived rows are NOT re-rotated
    new2, arch2, rot2, _, _s2, _k2, _l1, _l2 = rotate(src, {2}, "2026-09", cd)
    expect("a row already in a prior archive is skipped", [g for g, _, _ in rot2] == [3])

    # bold-balance: a head with an odd number of ** must still emit a closed stub
    odd = "- **G#9** ✅ **RESOLVED — with an **inner bold that never closes\n"
    stub = make_stub(odd, "archive/x.md")
    expect("stub of an odd-bold row is balanced", stub.count("**") % 2 == 0)

    # DISCRIMINATING: a deliberately broken stub must be caught by the balance check.
    # Asserted against the GENERATED stub list, which is exactly what verify() scores.
    bad_stubs = [s.replace("[full row ->", "**oops [full row ->") for s in stubs]
    expect("DISCRIMINATING: an unbalanced stub fails the balance check",
           not all(s.count("**") % 2 == 0 for s in bad_stubs))

    # DISCRIMINATING: dropping a body from the archive must fail the identity check
    holed = arch.replace("long body here.", "")
    expect("DISCRIMINATING: a missing body fails byte-identity",
           not all(t in holed for _, _, t in rot))

    # DISCRIMINATING: the skip is a SIZE threshold, not "short rows never rotate".
    # A row with a SHORT head and a long multi-line body (the real docket has 15) must
    # rotate -- its stub is genuinely smaller than the row. Without this arm, "skipped"
    # would be indistinguishable from "no closed row ever reaches the rotate branch".
    src2 = (
        "# Docket\n\n## Open\n\n"
        "- **G#7** ✅ **RESOLVED 2026-01-04 — short head.**\n"
        "  " + ("a very long continuation line owned by G#7. " * 20) + "\n"
        "- **G#8** ✅ 2026-01-05 — tiny.\n"
    )
    _n, _a, _r, _x, _s, _k, _l3, _l4 = rotate(src2, set(), "2026-09", cd)
    expect("DISCRIMINATING: a short-headed row with a long body DOES rotate",
           [g for g, _, _ in _r] == [7] and [g for g, _, _ in _k] == [8])
    expect("its long body moved to the archive", "continuation line owned by G#7" in _a)
    expect("its long body left the docket", "continuation line owned by G#7" not in _n)
    # DISCRIMINATING, both structural checks. These exist because the FIRST cut of this
    # script shipped both defects with every content check green; an arm that cannot go
    # red under the original bug is not a guard.
    def _named(chks, needle):
        return next(v for n, v in chks if needle in n)

    src3 = (
        "# Docket\n\n## Open\n\n"
        "- **G#1** \U0001F7E0 **CANDIDATE** open row\n\n"
        "- **G#2** ✅ **RESOLVED 2026-01-01 — closed.** body." + filler + "\n\n"
        "- **G#3** \U0001F7E2 **CANDIDATE** last open row\n"
    )
    good, garch, grot, _gr, gstubs, _gk, _l5, _l6 = rotate(src3, set(), "2026-09", cd)
    expect("baseline fixture is green on both structural checks",
           _named(verify(src3, good, garch, grot, cd, gstubs), "blank-line count")
           and _named(verify(src3, good, garch, grot, cd, gstubs), "header region"))

    # Bug 1: a stub that drops its row's trailing blank separator.
    dropped = good.replace(gstubs[0] + "\n\n", gstubs[0] + "\n")
    expect("DISCRIMINATING: dropping a stub's trailing blank fails the blank check",
           dropped != good and
           not _named(verify(src3, dropped, garch, grot, cd, gstubs), "blank-line count"))

    # Bug 2: the header join swallowing the blank line before the first row.
    hdr = split_rows(src3)[0]
    squashed = good.replace(hdr + "\n- **G#1**", hdr.rstrip("\n") + "\n- **G#1**", 1)
    expect("DISCRIMINATING: a squashed header fails the header check",
           squashed != good and
           not _named(verify(src3, squashed, garch, grot, cd, gstubs), "header region"))

    # Link rewriting, both directions. The safety argument is that a link is re-pointed
    # ONLY when it fails at the destination and resolves at the source, so these arms pin
    # exactly that pair -- including the two shapes that must never be touched.
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "archive").mkdir()
        (root / "target.md").write_text("x", encoding="utf-8")
        (root / "archive" / "sibling.md").write_text("y", encoding="utf-8")
        body = ("see [a](target.md) and [b](archive/sibling.md) and [c](nowhere.md) "
                "and prose [[G#87]](a) and http [d](https://x.example/target.md)")
        out, changed, unres = rewrite_links(body, root, root / "archive")
        expect("a link valid at the SOURCE is re-pointed for the destination",
               "](../target.md)" in out)
        expect("a link already valid AT the destination is left alone",
               "](archive/sibling.md)" not in out and "](sibling.md)" in out)
        expect("a link resolving NOWHERE is left untouched and reported",
               "](nowhere.md)" in out and "nowhere.md" in unres)
        expect("DISCRIMINATING: prose that looks like a link is never rewritten",
               "[[G#87]](a)" in out)
        expect("an absolute URL is never rewritten",
               "](https://x.example/target.md)" in out)
        expect("the changed list names the rewrite", ("target.md", "../target.md") in changed)

    print()
    print("selftest: %s" % ("ALL GREEN" if ok else "FAILURES"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    # NOT required: --dry-run alone must remain a valid invocation, because it is the one
    # the docstring documents and the one a cautious operator reaches for first. It left this
    # group when --repair-links arrived (which needs to combine with it), and `--dry-run` on
    # its own then errored out -- a doc-vs-code drift introduced by the same change.
    g = ap.add_mutually_exclusive_group(required=False)
    g.add_argument("--apply", action="store_true", help="write the archive and rewrite the docket")
    g.add_argument("--selftest", action="store_true", help="run the built-in fixtures")
    g.add_argument("--repair-links", action="store_true",
                   help="re-point relative links in EXISTING archive files (historical "
                        "rotations predate the in-rotation rewrite)")
    ap.add_argument("--dry-run", action="store_true", help="report only; write nothing")
    ap.add_argument("--stamp", default=date.today().strftime("%Y-%m"),
                    help="archive stamp, default this month (YYYY-MM)")
    args = ap.parse_args()
    if not (args.apply or args.selftest or args.repair_links):
        # No action named: the safe one. An unknown-argument fall-through to the
        # destructive branch is the G#448 shape; here the default is read-only.
        args.dry_run = True

    if args.selftest:
        return selftest()

    if args.repair_links:
        # Every archive file was written by a rotation that moved content one directory
        # deeper without re-pointing its relative links. Repair is the same function the
        # rotation now applies, run against what the historical rotations already emitted.
        total, files = 0, 0
        for p in sorted(ARCHIVE_DIR.glob("*.md")):
            body = p.read_text(encoding="utf-8")
            out, changed, unres = rewrite_links(body, REPO, ARCHIVE_DIR)
            if changed:
                files += 1
                total += len(changed)
                print("%s: %d link(s) re-pointed" % (p.name, len(changed)))
                for o, n in changed:
                    print("    %s -> %s" % (o, n))
                if not args.dry_run:
                    atomic_write_text(p, out)
            if unres:
                print("%s: %d link(s) resolve NOWHERE (left untouched, REPORTED)"
                      % (p.name, len(set(unres))))
                for u in sorted(set(unres)):
                    print("    %s" % u)
        print()
        print("repaired %d link(s) across %d file(s)%s"
              % (total, files, " (DRY RUN, nothing written)" if args.dry_run else ""))
        return 0

    cd = _load_count_docket()
    src = DOCKET.read_text(encoding="utf-8")
    prev = archived_ids(ARCHIVE_DIR)
    out_path = ARCHIVE_DIR / ("roadmap-closed-%s.md" % args.stamp)

    (new_docket, archive, rotated, all_rows, stubs, skipped_small,
     link_changes, link_unresolved) = rotate(src, prev, args.stamp, cd)

    print("docket:            %s" % DOCKET)
    print("rows total:        %d" % len(all_rows))
    print("already archived:  %d (derived from %d prior archive file(s))"
          % (len(prev), len(list(ARCHIVE_DIR.glob('roadmap-closed-*.md')))))
    print("rotating now:      %d" % len(rotated))
    print("skipped (already shorter than their own stub): %d" % len(skipped_small))
    _odd = sum(1 for l in new_docket.splitlines()
               if ROW_RE.match(l) and l.count("**") % 2)
    print("pre-existing row lines with odd ** (untouched, not ours): %d" % _odd)
    print("relative links re-pointed for the archive dir: %d" % len(link_changes))
    for _o, _n in link_changes[:8]:
        print("    %s -> %s" % (_o, _n))
    if link_unresolved:
        print("relative links resolving NOWHERE (left untouched, REPORTED): %d"
              % len(link_unresolved))
        for _u in sorted(set(link_unresolved))[:8]:
            print("    %s" % _u)
    # BYTES, not len(str): this docket is full of em-dashes and emoji markers, so a
    # character count under-reports by ~12KB here. G#567 was filed on exactly this
    # confusion -- a character delta published as a byte delta.
    b_src, b_new, b_arc = (len(x.encode("utf-8")) for x in (src, new_docket, archive))
    print("docket bytes:      %d -> %d  (%+d)" % (b_src, b_new, b_new - b_src))
    print("archive bytes:     %d -> %s" % (b_arc, out_path))
    print()
    checks = verify(src, new_docket, archive, rotated, cd, stubs)
    for name, okc in checks:
        print("%s %s" % ("PASS" if okc else "FAIL", name))
    failed = [n for n, o in checks if not o]
    print()
    delta = b_new - b_src
    if not rotated:
        # Say NOTHING TO DO in its own words. A no-op that borrows the warning (or the
        # success) wording of a real run is the G#632/G#649 shape -- the operator's next
        # move is decided by this line.
        print("EFFECT   nothing to rotate: every closed row is already archived")
    elif delta < 0:
        print("EFFECT   docket shrinks by %d bytes (%.1f%%)" % (-delta, -100.0 * delta / b_src))
    else:
        print("EFFECT   WARNING: docket GREW by %d bytes -- the rotated rows were shorter"
              " than their own stubs. Correct, but pointless; check --stamp and the"
              " already-archived set." % delta)
    print("EFFECT   %.1f%% of the pre-rotation docket" % (100.0 * b_new / b_src))
    if failed:
        print("REFUSING TO WRITE - %d check(s) failed: %s" % (len(failed), "; ".join(failed)))
        return 1
    if args.dry_run:
        print("DRY RUN - nothing written. Re-run with --apply.")
        return 0
    if out_path.exists():
        print("REFUSING TO WRITE - %s already exists (pick another --stamp)" % out_path)
        return 1
    atomic_write_text(out_path, archive)
    atomic_write_text(DOCKET, new_docket)
    print("WROTE %s and rewrote %s" % (out_path.name, DOCKET.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
