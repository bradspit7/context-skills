#!/usr/bin/env python
"""rule-inventory.py -- the acceptance instrument for a G#267 ROTATION pass.

The diet task's method is ROTATION, not deletion: worked-example / incident prose
moves out to a reference file behind a one-line pointer, and rule SEMANTICS stay
in place. Its stated acceptance is a **before/after rule-inventory diff** -- every
rule clause present before must be present after. This emits that inventory so the
diff is mechanical instead of asserted.

WHAT COUNTS AS A RULE CLAUSE, and why these three axes:

  headings   -- a section is the coarsest unit of "a rule lives here". Losing one
                is the loudest possible rotation failure.
  leads      -- the **bolded lead clause** that opens a rule or bullet. In this
                file the lead IS the rule; the prose after it is the evidence,
                which is exactly what rotation is allowed to move. So the lead set
                is the closest mechanical proxy for "the semantics".
  refs       -- every [[G#NNN]] / (G#NNN) cross-reference. Rotation must not
                orphan a pointer, and a moved incident often carries its own refs.

DELIBERATELY NOT a semantic checker. It cannot tell you a rotated rule still MEANS
the same thing -- only that its lead clause, its section, and its cross-references
survived. Read the moved prose yourself. The instrument narrows what you have to
read; it does not replace reading.

WHY A LEAD IS NORMALIZED: rotation legitimately reflows text. Comparing raw bytes
would report every rewrap as a lost rule and drown the real signal, so a lead is
compared on its collapsed-whitespace, punctuation-stripped, lowercased form.
That is a deliberate sensitivity trade: a lead whose WORDING is rewritten reads as
lost-plus-added, which is the correct thing to surface for review.

USAGE
  python rule-inventory.py <file>                 # print inventory
  python rule-inventory.py --diff <before> <after>
  python rule-inventory.py --diff-git <ref> <path>  # ref vs worktree
  python rule-inventory.py --selftest

--diff exits 1 if any heading, lead, or ref was LOST (additions are fine -- a
rotation pass that also ships new rules is normal). Exit 2 = bad usage.
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# The central tooling repo: UPGRADE_LOOP_REPO, else the folder above this one.
REPO = Path(os.environ.get("UPGRADE_LOOP_REPO") or Path(__file__).resolve().parent.parent)

BOLD = re.compile(r"\*\*(.+?)\*\*", re.S)
REF = re.compile(r"(?:\[\[)?\b(G#\d+)\b(?:\]\])?")
HEADING = re.compile(r"^(#{2,6})\s+(.*)$")


def norm(s):
    """Collapse whitespace, strip markdown/punctuation noise, lowercase."""
    s = re.sub(r"[`*_\[\]]", "", s)
    s = re.sub(r"\s+", " ", s)
    s = s.strip().strip(".,:;—-– ").lower()
    return s


def inventory(text):
    """Return (headings, leads, refs) as normalized sets.

    Leads are extracted from a BLOCK (the opening line plus its continuation
    lines), not from a single line. A rotation pass reflows text, and this file's
    leads are currently one-per-line only because its lines are very long -- a
    line-based search would report every rewrapped lead as a lost rule, i.e. it
    would false-alarm on exactly the edit this instrument exists to check.
    """
    headings, leads = set(), set()
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        m = HEADING.match(line)
        if m:
            headings.add(norm(m.group(2)))
            i += 1
            continue
        stripped = line.lstrip()
        if not (stripped.startswith("- ") or stripped.startswith("**")):
            i += 1
            continue
        # Gather this block: continuation lines are indented or plain prose, and
        # the block ends at a blank line, a new bullet, or a heading.
        block = [line]
        j = i + 1
        while j < len(lines):
            nxt = lines[j]
            if not nxt.strip() or nxt.lstrip().startswith("- ") or HEADING.match(nxt):
                break
            block.append(nxt)
            j += 1
        # The FIRST bolded span in the block is the lead. Only the first: later
        # bolds are emphasis, and counting them makes rewording look like loss.
        m2 = BOLD.search("\n".join(block))
        if m2:
            n = norm(m2.group(1))
            if len(n) >= 12:  # a short bold is emphasis, not a rule lead
                leads.add(n)
        i = j if j > i else i + 1
    refs = set(REF.findall(text))
    return headings, leads, refs


# --------------------------------------------------------------------------- #
# G#555: the CREATION direction of reference rot
# --------------------------------------------------------------------------- #
#
# --diff answers "did a ref LOSE its anchor?" (G#547's SEVERED detector). That is
# the DELETION direction. The CREATION direction has no detector at all and is
# silent in a nastier way: a ref that NEVER HAD an anchor returns 0 LOST / 0
# SEVERED / PASS forever, because there is no anchor whose loss could be observed.
#
# MEASURED (2026-08-09f, 3568adc): global CLAUDE.md carried [[G#366]] inside the
# G#439 corollary -- "Natural companion of [[G#366]] (assert the ANSWER, not the
# POINTER)" -- complete with a parenthetical gloss of the rule's own lead, while
# G#366 had never shipped and was still an OPEN docket row. A reader following that
# pointer got one line of gloss and no rule, and --diff had been green over it every
# run since it was authored.
#
# It is EASY to author and hard to notice: writing a clause that names its own
# future sibling is good practice and this file does it constantly. The pointer is
# written when the RELATION is understood, which is typically before the sibling
# ships, and nothing ever returns to check.
#
# THE DISCRIMINATOR, derived by measurement rather than assumed. The row that filed
# this predicted ~160 false positives on day one from a naive "assert a LEAD exists
# for N" check, and it was right that the naive form is unusable -- but not about
# the mechanism. Measured against the real file: keying on inventory()'s `leads`
# gives 104 unbacked refs, because this file's rules routinely ship as COROLLARIES
# appended inside an existing bullet, which create no lead at all (G#552 is one --
# it shipped a rule and has no lead, so it would have been reported as an orphan).
#
# What actually marks a rule as DEFINED HERE is a BARE `G#N` occurrence: this file
# closes a rule's own header with one -- "... — G#552.**", "(central repo G#42).**"
# -- while a POINTER is always wrapped, `[[G#N]]`. So:
#
#   bare >= 1                -> DEFINED HERE. Nothing to check.
#   pointer-only, and every
#   occurrence sits in a
#   section that DECLARES
#   the docket convention    -> SANCTIONED. The file itself says a bare [[G#NNN]]
#                               "resolves to the roadmap docket" throughout that
#                               section, so the pointer has a real destination.
#                               DERIVED from the file's own declaration, never a
#                               hardcoded section name (G#42/G#447).
#   pointer-only, elsewhere  -> resolve against the docket:
#                               absent -> ORPHAN      (points at nothing, anywhere)
#                               open   -> FORWARD-REF (the measured G#366 class:
#                                         aims at a rule that has not shipped)
#                               closed -> CITATION    (resolvable; reported as INFO)
#
# Measured on the live file at authoring time: 163 refs, 136 defined here, 27
# pointer-only, of which 24 are sanctioned or resolvable citations and 3 are worth a
# human read. That is the difference between a usable instrument and 163 false
# positives.

LINK_REF = re.compile(r"\[\[(G#\d+)\]\]")
SECTION_RE = re.compile(r"^#{2,6}[ \t].*$", re.M)

# The file DECLARES where a wrapped ref legitimately means "see the docket". Read
# that declaration rather than hardcoding which section carries it -- a hardcoded
# name is an inventory of the author's own vocabulary (G#411) and goes stale the
# first time the section is retitled.
CONVENTION_RE = re.compile(r"resolve[sd]?\s+to\s+the\s+.{0,60}?docket", re.I | re.S)


def sections(text):
    """[(heading, start, end)] over level-2+ headings, with any preamble first."""
    marks = [(m.start(), m.group(0).strip()) for m in SECTION_RE.finditer(text)]
    if not marks:
        return [("(whole file)", 0, len(text))]
    out = []
    if marks[0][0] > 0:
        out.append(("(preamble)", 0, marks[0][0]))
    for i, (pos, head) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        out.append((head, pos, end))
    return out


def sentence_around(text, pos, width=150):
    """The readable span around an offset -- what a reviewer needs to adjudicate."""
    lo = max(0, pos - width)
    hi = min(len(text), pos + width)
    return re.sub(r"\s+", " ", text[lo:hi]).strip()


def _docket_states(docket_text, ids):
    """{id: 'open'|'closed'|'absent'} via count-docket.py -- the single source of truth.

    Imported by path rather than reimplemented: a second hand-copy of the head-marker
    classification is the duplicate-artifact trap (G#415), and that classifier has
    already been wrong twice in measurably different ways.
    """
    import importlib.util
    p = Path(__file__).resolve().parent / "count-docket.py"
    spec = importlib.util.spec_from_file_location("_cd", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.state_of(docket_text, ids)


def orphan_report(text, docket_text=None):
    """Classify every G# ref in `text`. Returns a dict of buckets; never raises."""
    linked_at = {}
    for m in LINK_REF.finditer(text):
        linked_at.setdefault(m.group(1), []).append(m.start())
    masked = LINK_REF.sub(lambda m: "@" * len(m.group(0)), text)
    bare = {}
    for m in REF.finditer(masked):
        bare[m.group(1)] = bare.get(m.group(1), 0) + 1

    secs = sections(text)
    sanctioned_spans = [(s, e) for head, s, e in secs if CONVENTION_RE.search(text[s:e])]

    def in_sanctioned(pos):
        return any(s <= pos < e for s, e in sanctioned_spans)

    defined = sorted(set(bare), key=lambda r: int(r[2:]))
    pointer_only = sorted(set(linked_at) - set(bare), key=lambda r: int(r[2:]))

    sanctioned, unresolved = [], []
    for r in pointer_only:
        (sanctioned if all(in_sanctioned(p) for p in linked_at[r]) else unresolved).append(r)

    buckets = {"ORPHAN": [], "FORWARD-REF": [], "CITATION": [], "UNKNOWN": []}
    if unresolved:
        if docket_text is None:
            # No docket to resolve against. UNKNOWN, never a clean bucket -- the one
            # value that would read as "nothing was skipped" (G#493).
            for r in unresolved:
                buckets["UNKNOWN"].append((r, sentence_around(text, linked_at[r][0])))
        else:
            st = _docket_states(docket_text, [int(r[2:]) for r in unresolved])
            for r in unresolved:
                s = st[int(r[2:])]
                key = {"absent": "ORPHAN", "open": "FORWARD-REF"}.get(s, "CITATION")
                buckets[key].append((r, sentence_around(text, linked_at[r][0])))

    return {
        "refs_total": len(set(linked_at) | set(bare)),
        "defined_here": defined,
        "pointer_only": pointer_only,
        "sanctioned": sanctioned,
        "sanctioned_sections": [head for head, s, e in secs
                                if CONVENTION_RE.search(text[s:e])],
        "buckets": buckets,
    }


def orphans(path, docket_path=None):
    text = read(path)
    docket_text = read(docket_path) if docket_path and Path(docket_path).is_file() else None
    rep = orphan_report(text, docket_text)
    b = rep["buckets"]

    # Denominator first and always (G#493): a clean orphan report over a file with no
    # refs parsed is a broken parse wearing a PASS.
    print("refs: %d   defined here (bare occurrence): %d   pointer-only: %d"
          % (rep["refs_total"], len(rep["defined_here"]), len(rep["pointer_only"])))
    print("sanctioned by the file's own docket convention: %d   (declaring section(s): %s)"
          % (len(rep["sanctioned"]),
             "; ".join(s[:60] for s in rep["sanctioned_sections"]) or "none found"))
    if rep["refs_total"] == 0:
        print("INVALID: parsed 0 refs -- a clean report here is a broken parse, not a clean file")
        return 2
    if docket_text is None and b["UNKNOWN"]:
        print("\nUNKNOWN (%d): no docket supplied, so these could not be resolved."
              % len(b["UNKNOWN"]))
        for r, sent in b["UNKNOWN"]:
            print("  %-7s %s" % (r, sent[:150]))
        print("\nUNKNOWN is not a pass. Re-run with --docket to resolve them.")
        return 1

    for key, gloss in (("ORPHAN", "points at NO rule here and NO docket row -- it resolves to nothing"),
                       ("FORWARD-REF", "the docket row is still OPEN -- the rule has not shipped, "
                                       "yet the text points at it as if present (the G#366 class)")):
        if b[key]:
            print("\n%s (%d) -- %s" % (key, len(b[key]), gloss))
            for r, sent in b[key]:
                print("  %-7s %s" % (r, sent[:170]))

    if b["CITATION"]:
        print("\nINFO -- resolvable docket citations outside a declaring section (%d): %s"
              % (len(b["CITATION"]), ", ".join(r for r, _ in b["CITATION"])))

    bad = len(b["ORPHAN"]) + len(b["FORWARD-REF"])
    if bad:
        print("\nRESULT: %d ref(s) need a read. A FORWARD-REF is not automatically wrong --"
              % bad)
        print("a PARTIAL row may already have landed its global half without a self-naming")
        print("token. Adjudicate each; the fix is usually to state the sibling in prose")
        print("instead of linking it until it ships.")
        return 1
    print("\nRESULT: PASS -- every ref is defined here, sanctioned, or resolves to a closed row")
    return 0


def read(p):
    return Path(p).read_text(encoding="utf-8")


def show(path):
    h, l, r = inventory(read(path))
    print("headings: %d\nleads:    %d\nrefs:     %d" % (len(h), len(l), len(r)))
    for x in sorted(h):
        print("  H  %s" % x[:120])
    for x in sorted(l):
        print("  L  %s" % x[:120])
    return 0


def ref_counts(text):
    """Every G# reference with its OCCURRENCE count, not just set membership.

    The set-diff above answers "did any ref vanish entirely?". It cannot see the
    commonest rotation defect: a rule with an ANCHOR (the tagged clause that IS the
    thing) and a POINTER to it elsewhere, where rotation removes the anchor and
    leaves the pointer. Membership is unchanged -- the token still occurs -- so the
    ref count comes back clean while the cross-reference now points at nothing on
    the page. MEASURED (2026-08-08d round-3 rotation): refs reported 133/133 while
    G#416, G#427 and G#69 each dropped 2->1 or 3->2, all three severing a real
    anchor->pointer pair, and only an external critic caught it.
    """
    counts = {}
    for r in REF.findall(text):
        counts[r] = counts.get(r, 0) + 1
    return counts


def diff(before_text, after_text, label_a="before", label_b="after"):
    hb, lb, rb = inventory(before_text)
    ha, la, ra = inventory(after_text)
    lost = {"heading": sorted(hb - ha), "lead": sorted(lb - la), "ref": sorted(rb - ra)}
    added = {"heading": sorted(ha - hb), "lead": sorted(la - lb), "ref": sorted(ra - rb)}

    # Occurrence-level severing: still present, but fewer times than before.
    cb, ca = ref_counts(before_text), ref_counts(after_text)
    severed = sorted(((r, cb[r], ca.get(r, 0)) for r in cb
                      if 0 < ca.get(r, 0) < cb[r]),
                     key=lambda t: t[1] - t[2], reverse=True)

    n_lost = sum(len(v) for v in lost.values())
    for kind in ("heading", "lead", "ref"):
        for x in lost[kind]:
            print("LOST  %-8s %s" % (kind, x[:150]))
    for r, b, a in severed:
        print("SEVERED  ref %-8s %d -> %d occurrence(s) (still present, but an "
              "anchor may have been rotated out from under a pointer)" % (r, b, a))
    for kind in ("heading", "lead", "ref"):
        for x in added[kind]:
            print("added %-8s %s" % (kind, x[:150]))

    print("\n%s: %d headings / %d leads / %d refs" % (label_a, len(hb), len(lb), len(rb)))
    print("%s: %d headings / %d leads / %d refs" % (label_b, len(ha), len(la), len(ra)))
    print("bytes: %d -> %d (%+d)" % (len(before_text.encode("utf-8")),
                                     len(after_text.encode("utf-8")),
                                     len(after_text.encode("utf-8")) - len(before_text.encode("utf-8"))))
    print("LOST: %d  ADDED: %d  SEVERED: %d"
          % (n_lost, sum(len(v) for v in added.values()), len(severed)))
    if n_lost:
        result = "FAIL — rotation dropped rule content"
    elif severed:
        result = ("REVIEW REQUIRED — %d ref(s) lost occurrences; adjudicate each "
                  "(a legitimate consolidation is fine, a severed anchor is not)" % len(severed))
    else:
        result = "PASS"
    print("RESULT: %s" % result)
    return 1 if (n_lost or severed) else 0


SELFTEST_BEFORE = """## Section One

- **A rule that must survive rotation.** Measured in 2026: a long incident story
  with lots of detail that is pure evidence and nothing else at all.
- **A second rule clause here.** More incident prose.

## Section Two

**A standalone bold lead rule.** Evidence follows referencing [[G#111]].
"""

# Rotation done RIGHT: incident prose gone, leads/headings/refs all intact.
SELFTEST_GOOD = """## Section One

- **A rule that must survive rotation.** (incident: memory `ref_file`.)
- **A second rule clause here.** (incident: memory `ref_file`.)

## Section Two

**A standalone bold lead rule.** [[G#111]]; incident rotated to memory.
"""

# Rotation done WRONG: the second lead and a heading were deleted, ref orphaned.
SELFTEST_BAD = """## Section One

- **A rule that must survive rotation.** (incident: memory `ref_file`.)
"""


def selftest():
    passed = failed = 0

    def check(cond, label):
        nonlocal passed, failed
        if cond:
            passed += 1
            print("PASS %s" % label)
        else:
            failed += 1
            print("FAIL %s" % label)

    hb, lb, rb = inventory(SELFTEST_BEFORE)
    check(len(hb) == 2, "accepts-good: finds both headings (%d)" % len(hb))
    check(len(lb) == 3, "accepts-good: finds all three leads (%d)" % len(lb))
    check(rb == {"G#111"}, "accepts-good: finds the ref (%r)" % rb)

    import io
    from contextlib import redirect_stdout
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc_good = diff(SELFTEST_BEFORE, SELFTEST_GOOD)
    check(rc_good == 0, "accepts-good: a faithful rotation passes")
    check("LOST" not in buf.getvalue().replace("LOST: 0", ""),
          "accepts-good: a faithful rotation reports no LOST line")

    buf2 = io.StringIO()
    with redirect_stdout(buf2):
        rc_bad = diff(SELFTEST_BEFORE, SELFTEST_BAD)
    out2 = buf2.getvalue()
    check(rc_bad == 1, "rejects-bad: a lossy rotation fails")
    check("LOST  heading" in out2, "rejects-bad: names the dropped heading")
    check("LOST  lead" in out2, "rejects-bad: names the dropped lead")
    check("LOST  ref" in out2, "rejects-bad: names the orphaned ref")

    # --- severed-anchor detection, both directions (G#59) ---------------------
    # A ref that still OCCURS but fewer times: the anchor was rotated out from
    # under a surviving pointer. Set membership cannot see this; occurrence count
    # can. Measured on the 2026-08-08d rotation, where three pairs were severed
    # while the ref set came back 133/133 clean.
    SEV_BEFORE = ("- **A rule with an anchor.** The tagged clause (G#222) is the thing itself, "
                  "stated here with its evidence.\n\n"
                  "- **A rule that points at it.** [[G#222]] governs the other case; this one "
                  "governs mine.\n")
    SEV_AFTER = ("- **A rule with an anchor.** The tagged clause is the thing itself "
                 "(evidence → memory `ref_file`).\n\n"
                 "- **A rule that points at it.** [[G#222]] governs the other case; this one "
                 "governs mine.\n")
    buf3 = io.StringIO()
    with redirect_stdout(buf3):
        rc_sev = diff(SEV_BEFORE, SEV_AFTER)
    out3 = buf3.getvalue()
    check(rc_sev == 1, "rejects-bad: a severed anchor is not reported as PASS")
    check("SEVERED  ref G#222" in out3, "rejects-bad: names the severed ref")
    check("LOST: 0" in out3,
          "rejects-bad: the severed ref is NOT miscounted as LOST (it still occurs)")

    buf4 = io.StringIO()
    with redirect_stdout(buf4):
        rc_keep = diff(SEV_BEFORE, SEV_BEFORE)
    out4 = buf4.getvalue()
    check(rc_keep == 0 and "SEVERED" not in out4.replace("SEVERED: 0", ""),
          "accepts-good: an unchanged anchor/pointer pair reports no severing")

    # --- rotation mode, both directions, committed rather than ad-hoc (G#59) ---
    ROT_ORIG = ("- **A rule that stays.** Measured in 2026: a long narrative about how it was "
                "discovered by a bisection. The remedy is to always check the thing before "
                "shipping it anywhere.\n")
    ROT_SLIM = ("- **A rule that stays.** The remedy is to always check the thing before "
                "shipping it anywhere.\n")
    ROT_GOOD = ("## A rule that stays\n\nMeasured in 2026: a long narrative about how it was "
                "discovered by a bisection.\n")
    ROT_BAD = "## A rule that stays\n\n(nothing recorded)\n"
    b4 = io.StringIO()
    with redirect_stdout(b4):
        rc_rot_good = rotation(ROT_ORIG, ROT_SLIM, ROT_GOOD)
    check(rc_rot_good == 0, "accepts-good: prose that MOVED is accounted for")
    b5 = io.StringIO()
    with redirect_stdout(b5):
        rc_rot_bad = rotation(ROT_ORIG, ROT_SLIM, ROT_BAD)
    check(rc_rot_bad == 1, "rejects-bad: prose DELETED rather than rotated is flagged")
    check("UNACCOUNTED" in b5.getvalue(), "rejects-bad: names the unaccounted sentence")
    # The boundary that made the accepts-good case fail on the first cut: a bold lead
    # fusing to its first evidence sentence across `.** `.
    # Both halves must clear the 40-char fragment filter, or this asserts the filter
    # rather than the boundary -- the first cut used a short lead and failed for that
    # reason, which is the [[G#443]] shape (the fixture, not the code, was wrong).
    _fused = ("- **A lead clause long enough to clear the fragment filter.** "
              "An evidence sentence also long enough to clear the fragment filter.")
    check(len(_sentences(_fused)) == 2,
          "sentence split survives a `.**` boundary (the fused-lead defect), got %d"
          % len(_sentences(_fused)))

    # Reflow must NOT read as loss -- the whole point of normalizing.
    reflowed = SELFTEST_BEFORE.replace("A rule that must survive rotation.",
                                       "A rule that\n  must survive rotation.")
    buf3 = io.StringIO()
    with redirect_stdout(buf3):
        rc_re = diff(SELFTEST_BEFORE, reflowed)
    check(rc_re == 0, "accepts-good: a pure line-rewrap is not reported as loss")

    # ---- G#555: the CREATION direction --------------------------------------
    # A rule DEFINED here closes its own header with a bare G#N; a POINTER is
    # always wrapped. These fixtures are the real forms, not invented ones.
    DEFINED = ("## S\n\n- **A rule about things — G#900.** Body text here.\n")
    POINTED = ("## S\n\n- **A rule about things — G#900.** Body, and a "
               "companion of [[G#901]] (glossed as if present).\n")
    DOCKET_OPEN = "- **G#901** \U0001F7E0 **CANDIDATE** not shipped yet\n"
    DOCKET_CLOSED = "- **G#901** ✅ **RESOLVED** shipped\n"

    r = orphan_report(DEFINED, DOCKET_OPEN)
    check(r["defined_here"] == ["G#900"] and r["pointer_only"] == [],
          "accepts-good(orphans): a bare G#N marks the rule DEFINED here")
    # paired non-zero on the same fixture path, so the clean result above cannot
    # mean "the scan never ran" (G#374)
    check(r["refs_total"] == 1, "accepts-good(orphans): over a NON-EMPTY ref set")

    r2 = orphan_report(POINTED, DOCKET_OPEN)
    check([x[0] for x in r2["buckets"]["FORWARD-REF"]] == ["G#901"],
          "rejects-bad(orphans): pointer-only + OPEN docket row is a FORWARD-REF")
    check(r2["defined_here"] == ["G#900"],
          "rejects-bad(orphans): the DEFINED rule in the same file is not flagged")

    r3 = orphan_report(POINTED, DOCKET_CLOSED)
    check(not r3["buckets"]["FORWARD-REF"] and
          [x[0] for x in r3["buckets"]["CITATION"]] == ["G#901"],
          "accepts-good(orphans): pointer-only + CLOSED row is a legitimate citation")

    r4 = orphan_report(POINTED, "")
    check([x[0] for x in r4["buckets"]["ORPHAN"]] == ["G#901"],
          "rejects-bad(orphans): pointer-only + NO docket row anywhere is an ORPHAN")

    # The file's own declaration sanctions a section; DERIVED, never hardcoded.
    SANCTIONED = ("## Mutation stuff\n\nBare [[G#NNN]] tokens throughout this section "
                  "resolve to the central repo's roadmap.md docket.\n\n"
                  "- **A rule — G#900.** companion of [[G#901]].\n")
    r5 = orphan_report(SANCTIONED, "")
    check(r5["sanctioned"] == ["G#901"] and not r5["buckets"]["ORPHAN"],
          "accepts-good(orphans): a pointer inside a DECLARING section is sanctioned")
    # ...and the SAME text without the declaration does fire -- proving the pass
    # above is the declaration being read, not the check being asleep.
    r6 = orphan_report(SANCTIONED.replace("resolve to the central repo's roadmap.md docket",
                                          "are just tokens"), "")
    check([x[0] for x in r6["buckets"]["ORPHAN"]] == ["G#901"],
          "DISCRIMINATING(orphans): remove the declaration and the same ref fires")

    # THE MEASURED G#366 WITNESS, and the reason this mode exists at all: --diff is
    # STRUCTURALLY BLIND to a ref that never had an anchor. Same before/after pair,
    # two instruments, opposite verdicts.
    buf2 = io.StringIO()
    with redirect_stdout(buf2):
        rc_blind = diff(DEFINED, POINTED)
    check(rc_blind == 0,
          "DISCRIMINATING(orphans): --diff reports PASS over a newly-added orphan "
          "pointer -- it can only see an anchor that was LOST")
    check([x[0] for x in orphan_report(POINTED, DOCKET_OPEN)["buckets"]["FORWARD-REF"]]
          == ["G#901"],
          "DISCRIMINATING(orphans): --orphans catches exactly what --diff missed")

    # denominator: a report over zero refs is a broken parse, not a clean file.
    r7 = orphan_report("## S\n\nno refs at all here\n", "")
    check(r7["refs_total"] == 0, "orphans: a ref-free file reports a ZERO denominator")

    # no docket supplied -> UNKNOWN, never a silent pass (G#493).
    r8 = orphan_report(POINTED, None)
    check([x[0] for x in r8["buckets"]["UNKNOWN"]] == ["G#901"] and
          not r8["buckets"]["ORPHAN"],
          "orphans: with no docket, an unresolvable ref is UNKNOWN, not clean")

    print("\n%d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


# A boundary may carry closing markdown between the terminator and the space, e.g.
# "...stays.** Measured in 2026...". Without consuming it, a bold LEAD fuses to its
# first evidence sentence and a faithful rotation reports as unaccounted -- measured
# on this tool's own accepts-good fixture.
SENT = re.compile(r"(?<=[.!?])[*`)\]]*\s+(?=[A-Z*`\[(])")


def _sentences(text):
    out = []
    for para in text.split("\n"):
        for s in SENT.split(para):
            n = norm(s)
            if len(n) >= 40:  # skip fragments; they generate noise, not signal
                out.append((n, s.strip()))
    return out


def rotation(original, slimmed, rotated):
    """Every sentence that LEFT the section must appear in the rotated block.

    This is the half rule-inventory's set-diff cannot see: leads/headings/refs can
    all survive while the evidence under them is quietly deleted rather than moved.
    A rotation is only a rotation if the prose landed somewhere.

    Reworded-but-kept sentences show up here too -- the check is deliberately a
    REVIEW LIST, not a pass/fail oracle. Each unaccounted line is something a human
    looks at; the count is what must go to zero after adjudication.
    """
    keep = norm(slimmed)
    moved = norm(rotated)
    unaccounted = []
    for n, raw in _sentences(original):
        if n in keep or n in moved:
            continue
        unaccounted.append(raw)
    for u in unaccounted:
        print("UNACCOUNTED  %s" % u[:200])
    print("\noriginal sentences: %d" % len(_sentences(original)))
    print("unaccounted (neither kept verbatim nor rotated verbatim): %d" % len(unaccounted))
    print("bytes: original %d / slimmed %d / rotated %d"
          % (len(original.encode()), len(slimmed.encode()), len(rotated.encode())))
    print("RESULT: %s" % ("REVIEW REQUIRED" if unaccounted else "PASS"))
    return 1 if unaccounted else 0


def main():
    ap = argparse.ArgumentParser(description="Rule-inventory instrument for a rotation (diet) pass.")
    ap.add_argument("args", nargs="*")
    ap.add_argument("--rotation", action="store_true",
                    help="rotation audit: --rotation ORIGINAL SLIMMED ROTATED")
    ap.add_argument("--diff", action="store_true", help="compare two files: --diff BEFORE AFTER")
    ap.add_argument("--diff-git", action="store_true", help="compare a git ref to the worktree: --diff-git REF PATH")
    ap.add_argument("--orphans", action="store_true",
                    help="G#555: report refs that never had an anchor here -- the CREATION "
                         "direction --diff is structurally blind to. Usage: --orphans FILE")
    ap.add_argument("--docket", default=str(REPO / "roadmap.md"), metavar="PATH",
                    help="docket used to resolve pointer-only refs (default: roadmap.md)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        return selftest()
    if a.orphans:
        if len(a.args) != 1:
            print("usage: --orphans <file> [--docket <path>]", file=sys.stderr)
            return 2
        return orphans(a.args[0], a.docket)
    if a.rotation:
        if len(a.args) != 3:
            print("usage: --rotation <original> <slimmed> <rotated>", file=sys.stderr)
            return 2
        return rotation(read(a.args[0]), read(a.args[1]), read(a.args[2]))
    if a.diff_git:
        if len(a.args) != 2:
            print("usage: --diff-git <ref> <path>", file=sys.stderr)
            return 2
        ref, path = a.args
        r = subprocess.run(["git", "show", "%s:%s" % (ref, path)], cwd=str(REPO),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            print("git show failed: %s" % r.stderr.strip(), file=sys.stderr)
            return 2
        if not r.stdout.strip():
            # An absent path yields empty output at exit 0 -- test the OUTPUT (G#29).
            print("INVALID: %s:%s is empty or absent" % (ref, path), file=sys.stderr)
            return 2
        return diff(r.stdout, read(REPO / path), ref, "worktree")
    if a.diff:
        if len(a.args) != 2:
            print("usage: --diff <before> <after>", file=sys.stderr)
            return 2
        return diff(read(a.args[0]), read(a.args[1]), a.args[0], a.args[1])
    if len(a.args) != 1:
        ap.print_usage(sys.stderr)
        return 2
    return show(a.args[0])


if __name__ == "__main__":
    sys.exit(main())
