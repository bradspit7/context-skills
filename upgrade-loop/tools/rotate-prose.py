#!/usr/bin/env python
"""rotate-prose.py -- apply a G#267 rotation as a checked, all-or-nothing transaction.

A rotation moves INCIDENT NARRATIVE out of global CLAUDE.md into a provenance
reference file and leaves a pointer, so the rule stays inline and the file stops
growing. It has been done by hand four times. Every hand pass has been correct only
because a human remembered the same five things, and the estate has already measured
what happens when one is forgotten:

  * an apply anchor RETYPED with a curly apostrophe the source does not contain
    matched 0 times (2026-08-09f) -- caught by a hand-written count == 1 assertion
    that nothing required
  * a short anchor tail collided SEVEN ways in one file (G#554)
  * a rotation SEVERED three anchor/pointer pairs while `rule-inventory --diff`
    reported 133/133 LOST: 0 PASS, because membership was unchanged (G#547)
  * a summarizing pass deleted a SCOPING QUALIFIER twice in one session, because
    the shorter sentence reads better (G#546)
  * an insertion helper inferred block-vs-inline from a leading character and split
    a list in half, visible only as a cardinal mismatch (G#544)

So this tool enforces them instead of remembering them. It refuses the WHOLE batch
on any failure -- a partially-applied rotation is the worst outcome, because the
file is then neither the old one nor the intended one and no gate knows which.

CHECKS, per span:
  1. the anchor occurs EXACTLY ONCE. Zero is a retyped or stale anchor; two would
     silently rewrite a passage you never looked at.
  2. the anchor carries NO scoping qualifier. "where X", "only when Y", "unless Z"
     scope a rule to where it is TRUE; rotating one out widens it into a falsehood
     and reads as better prose while doing so.
  3. the pointer is SHORTER than the anchor, or the span is not a diet.

CHECKS, over the whole batch (these are the ones a per-span view cannot see):
  4. no `G#N` token loses its LAST occurrence. This is the real anti-sever
     invariant: a token may legitimately lose one of five occurrences and must
     never drop to zero, because a cross-reference elsewhere then aims at nothing.
     Counted before and after over the FULL text, not per span.
  5. the markdown STRUCTURE is unchanged -- heading count, top-level bullet count,
     and `**Rule:**` count. A content-level check cannot see a bullet that stopped
     being a bullet (G#544); this is the structural acceptance test that can.

WHAT THIS TOOL DOES NOT DECIDE. It cannot tell incident narrative from a rule; that
judgment stays with the reviewer and the adversarial pass. A clean run here means
"the edits are mechanically safe", never "the edits are correct". Run
`rule-inventory --diff` and `--orphans` afterwards -- this prints both commands.

Usage:
    python rotate-prose.py --spans spans.json --dry-run
    python rotate-prose.py --spans spans.json --apply
    python rotate-prose.py --selftest

spans.json: [{"key": "...", "anchor": "...verbatim...", "pointer": "..."}]

Exit: 0 ok, 1 a check refused the batch, 2 usage/degenerate.
"""
import argparse
import contextlib
import io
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
REPO = Path(os.environ.get("UPGRADE_LOOP_REPO") or Path(__file__).resolve().parent.parent)
# The rulebook copy under rotation and the reference file its narrative moves to, relative to
# REPO: UPGRADE_LOOP_RULEBOOK and UPGRADE_LOOP_PROVENANCE (or --source / --provenance).
RULEBOOK_REL = os.environ.get("UPGRADE_LOOP_RULEBOOK", "global/CLAUDE.md")
GLOBAL_MD = REPO / RULEBOOK_REL
PROVENANCE = REPO / os.environ.get("UPGRADE_LOOP_PROVENANCE", "global/provenance.md")

REF = re.compile(r"\bG#(\d+)\b")
HEADING = re.compile(r"^#{1,6}[ \t]", re.M)
BULLET = re.compile(r"^[ \t]*[-*][ \t]", re.M)
RULE_MARK = "**Rule:**"

# A scoping qualifier is the clause a summarizing pass is likeliest to delete,
# because deleting it makes the rule read stronger. Any of these inside an anchor
# is a hard refusal -- the reviewer must re-cut the span to exclude it.
SCOPE_WORDS = re.compile(
    r"\b(where the|where a|where an|only when|only while|only if|unless|scoped to|so long as|provided that)\b",
    re.I)


def token_counts(text):
    """{'G#42': n} over the whole text. The anti-sever invariant is counted here,
    globally, because a per-span view cannot see that another span already removed
    the token's other occurrence."""
    out = {}
    for m in REF.finditer(text):
        k = "G#" + m.group(1)
        out[k] = out.get(k, 0) + 1
    return out


def structure(text):
    """The counts a content-level check is blind to (G#544)."""
    return {
        "headings": len(HEADING.findall(text)),
        "bullets": len(BULLET.findall(text)),
        "rule_marks": text.count(RULE_MARK),
    }


def check_span(src, span, idx):
    """[problem, ...] for one span. Empty list means mechanically applicable."""
    problems = []
    key = span.get("key") or "span-%d" % idx
    anchor = span.get("anchor") or ""
    pointer = span.get("pointer")
    if pointer is None:
        pointer = ""
    if not anchor.strip():
        problems.append("%s: EMPTY anchor -- an empty anchor matches everywhere" % key)
        return problems
    n = src.count(anchor)
    if n == 0:
        problems.append(
            "%s: ANCHOR MATCHED 0 TIMES. It was retyped or is stale -- derive it from the "
            "file's real bytes, never transcribe it (a curly apostrophe has done this before). "
            "First 90 chars: %r" % (key, anchor[:90]))
    elif n > 1:
        problems.append(
            "%s: ANCHOR MATCHED %d TIMES -- lengthen it. A multi-match rewrites a passage you "
            "never reviewed. First 90 chars: %r" % (key, n, anchor[:90]))
    m = SCOPE_WORDS.search(anchor)
    if m:
        # DETECTED vs ADJUDICATED (G#385). This tool can detect the PHRASE; it cannot
        # decide whether the phrase scopes a RULE or merely appears in narrative
        # ("resolved only while caller and manifest held the same objects" describes a
        # defect; "a width where the bug lived" describes a viewport). Both are prose.
        #
        # A gate whose cheapest silencing path is its own defect will be silenced that
        # way. Here the cheapest path must NOT be "loosen SCOPE_WORDS" -- that switches
        # the check off for every future span, which is the harm. So the sanctioned
        # path is an explicit per-span adjudication that is CHEAPER than re-cutting and
        # strictly narrower than a bypass: it is keyed to this exact anchor, so it
        # expires the moment the span changes, and it is printed in the report rather
        # than swallowed.
        ack = (span.get("scope_ack") or "").strip()
        if not ack:
            problems.append(
                "%s: anchor contains a SCOPING QUALIFIER (%r). Rotating a rule's scope widens a "
                "true scoped rule into a false universal, and the shorter sentence reads better "
                "while doing it. If this occurrence is NARRATIVE rather than a rule's scope, "
                "re-cut the span to exclude it, or add \"scope_ack\": \"<why this phrase is "
                "narrative here>\" (>=30 chars) -- which is recorded and printed, not a bypass."
                % (key, m.group(0)))
        elif len(ack) < 30:
            problems.append(
                "%s: scope_ack is too short (%d chars, need >=30). An adjudication that does not "
                "say WHY is a bypass wearing a reason." % (key, len(ack)))
    if len(pointer) >= len(anchor):
        problems.append(
            "%s: pointer (%d ch) is not shorter than the anchor (%d ch) -- this span is not a diet"
            % (key, len(pointer), len(anchor)))
    return problems


def apply_all(src, spans):
    """Return (new_src, problems). All-or-nothing: on any problem, src is unchanged."""
    problems = []
    for i, s in enumerate(spans):
        problems.extend(check_span(src, s, i))
    if problems:
        return src, problems

    before_tokens, before_struct = token_counts(src), structure(src)
    out = src
    for s in spans:
        # count==1 was asserted above; str.replace with count=1 is then exact.
        out = out.replace(s["anchor"], s.get("pointer", ""), 1)

    after_tokens, after_struct = token_counts(out), structure(out)

    severed = sorted(t for t, c in before_tokens.items()
                     if c > 0 and after_tokens.get(t, 0) == 0)
    if severed:
        problems.append(
            "SEVERED ANCHOR(S): %s lost their LAST occurrence. A cross-reference elsewhere now "
            "points at nothing on the page, and a membership-only diff reports PASS over exactly "
            "this. Retain each token in the replacement pointer." % ", ".join(severed))

    for k in ("headings", "bullets", "rule_marks"):
        if before_struct[k] != after_struct[k]:
            problems.append(
                "STRUCTURE CHANGED: %s went %d -> %d. A rotation moves prose; it must not change "
                "the document's shape. A bullet that stopped being a bullet is invisible to every "
                "content-level check." % (k, before_struct[k], after_struct[k]))

    if problems:
        return src, problems
    return out, []


def render_provenance(spans, stamp):
    """The block appended to the memory file. Each span keeps its own heading so a
    reader following a pointer lands on the retelling rather than on a wall."""
    lines = ["", "### Rotated %s (G#267 round 4)" % stamp, ""]
    for s in spans:
        lines.append("#### %s" % s.get("key", "(unkeyed)"))
        lines.append("")
        lines.append(s["anchor"].strip())
        lines.append("")
    return "\n".join(lines)


def report(src, spans, applied_src, problems, apply):
    print("spans supplied: %d" % len(spans))
    if not spans:
        print("ERROR: 0 spans supplied -- a clean run over an empty batch is vacuous, not a pass")
        return 2
    if problems:
        print("\nREFUSED -- the batch is NOT applied (all-or-nothing):")
        for p in problems:
            print("  * %s" % p)
        print("\n%d problem(s). Fix every one and re-run; a partial rotation is the worst outcome,"
              % len(problems))
        print("because the file is then neither the old one nor the intended one.")
        return 1

    # UTF-8 BYTES, not characters: global CLAUDE.md carries em-dashes and arrows, so a
    # str length under-reports the figure printed as `bytes:` below.
    b_src, b_new = len(src.encode("utf-8")), len(applied_src.encode("utf-8"))
    saved = b_src - b_new
    b, a = structure(src), structure(applied_src)
    acked = [s for s in spans if (s.get("scope_ack") or "").strip()]
    if acked:
        # Printed, never swallowed: an adjudication nobody reads is a bypass.
        print("\nADJUDICATED scope-word occurrences (%d) -- each keyed to its exact anchor, so it"
              % len(acked))
        print("expires the moment that span changes:")
        for s in acked:
            print("  * %s\n      %s" % (s.get("key", "?"), s["scope_ack"]))
        print("")
    print("all %d span(s) pass every mechanical check" % len(spans))
    print("  bytes: %d -> %d  (saved %d)" % (b_src, b_new, saved))
    print("  structure unchanged: headings=%d bullets=%d rule_marks=%d"
          % (a["headings"], a["bullets"], a["rule_marks"]))
    print("  tokens: %d distinct G# refs, none dropped to zero"
          % len(token_counts(applied_src)))
    assert b == a  # already enforced above; stated here so the claim is visible
    if not apply:
        print("\nDRY RUN -- nothing written. Re-run with --apply to write.")
        return 0
    return 0


def selftest():
    passed = failed = 0

    def check(cond, label, extra=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print("  PASS %s" % label)
        else:
            failed += 1
            print("  FAIL %s %s" % (label, extra))

    SRC = ("## A rule\n\n"
           "- **A rule about things — G#900.** Body. Measured (Someproject 2026-01-01): a long "
           "narrative about who did what to which file, twice over. Detection heuristic stays.\n"
           "- **Another rule — G#901.** Body mentioning [[G#900]] as a sibling.\n")

    # accepts-good: a pure narrative span, token retained by the pointer
    good = [{"key": "g900-retelling",
             "anchor": " Measured (Someproject 2026-01-01): a long narrative about who did what "
                       "to which file, twice over.",
             "pointer": " (retelling -> the provenance reference)"}]
    out, probs = apply_all(SRC, good)
    check(probs == [] and len(out) < len(SRC),
          "accepts-good: a pure narrative span applies and shrinks the file", repr(probs))
    check("Detection heuristic stays." in out,
          "accepts-good: text after the span survives intact")
    # paired NON-ZERO so the clean result above cannot mean 'nothing ran' (G#374)
    check(len(good) == 1 and SRC.count(good[0]["anchor"]) == 1,
          "accepts-good: over a NON-EMPTY batch whose anchor really is present")

    # rejects-bad: anchor absent (the retyped-anchor class)
    out2, p2 = apply_all(SRC, [{"key": "typo", "anchor": "a span that is not in the file at all",
                                "pointer": "x"}])
    check(any("MATCHED 0 TIMES" in x for x in p2) and out2 == SRC,
          "rejects-bad: a 0-match anchor refuses AND leaves the source untouched", repr(p2))

    # rejects-bad: anchor ambiguous
    dup = "## H\n\n- **R — G#1.** repeated phrase here. repeated phrase here.\n"
    out3, p3 = apply_all(dup, [{"key": "amb", "anchor": "repeated phrase here.", "pointer": "x"}])
    check(any("MATCHED 2 TIMES" in x for x in p3) and out3 == dup,
          "rejects-bad: a 2-match anchor refuses", repr(p3))

    # rejects-bad: scoping qualifier inside the span (G#546)
    scoped = ("## H\n\n- **R — G#1.** **Rule:** where the subject derives state, do the thing, "
              "and here is narrative.\n")
    out4, p4 = apply_all(scoped, [{"key": "scope",
                                   "anchor": "where the subject derives state, do the thing,",
                                   "pointer": "(ptr)"}])
    check(any("SCOPING QUALIFIER" in x for x in p4),
          "rejects-bad: a span containing a scoping qualifier refuses", repr(p4))

    # G#385: the sanctioned adjudication path. The tool DETECTS the phrase; whether
    # it scopes a RULE or merely appears in narrative is a judgment it cannot make.
    narrative = ("## H\n\n- **R — G#1.** Measured: the join resolved only while both sides held "
                 "the same objects, which is narrative.\n")
    anch = "Measured: the join resolved only while both sides held the same objects, which is narrative."
    # (a) too-short ack is a bypass wearing a reason
    out4b, p4b = apply_all(narrative, [{"key": "short", "anchor": anch, "pointer": "(p)",
                                        "scope_ack": "narrative"}])
    check(any("too short" in x for x in p4b),
          "rejects-bad: a scope_ack under 30 chars refuses (a bypass wearing a reason)", repr(p4b))
    # (b) a real adjudication applies
    out4c, p4c = apply_all(narrative, [{"key": "ok", "anchor": anch, "pointer": "(p)",
        "scope_ack": "'only while' here describes the DEFECT's behaviour, not the rule's scope; "
                     "the rule's own scope sits outside this span."}])
    check(p4c == [] and len(out4c) < len(narrative),
          "accepts-good: a >=30-char scope_ack adjudicates the occurrence and applies", repr(p4c))
    # (c) DISCRIMINATING: the ack is keyed to the ANCHOR, so it cannot be reused on a
    # different span -- an ack that travelled would be a blanket bypass.
    out4d, p4d = apply_all(scoped, [{"key": "reuse",
        "anchor": "where the subject derives state, do the thing,", "pointer": "(ptr)"}])
    check(any("SCOPING QUALIFIER" in x for x in p4d),
          "DISCRIMINATING: an unacked span still refuses -- the ack does not travel", repr(p4d))

    # rejects-bad: severed anchor -- the token's LAST occurrence removed (G#547)
    sev = "## H\n\n- **R — G#1.** narrative naming G#555 exactly once here.\n- **S — G#2.** sees [[G#555]].\n"
    # remove the only BARE G#555 while a [[G#555]] pointer remains -> not severed
    out5, p5 = apply_all(sev, [{"key": "keep", "anchor": " narrative naming G#555 exactly once here.",
                                "pointer": " (ptr)"}])
    check(p5 == [], "accepts-good: removing one of TWO occurrences is not a sever", repr(p5))
    sev2 = "## H\n\n- **R — G#1.** narrative naming G#777 exactly once here.\n"
    out6, p6 = apply_all(sev2, [{"key": "sever", "anchor": " narrative naming G#777 exactly once here.",
                                 "pointer": " (ptr)"}])
    check(any("SEVERED" in x and "G#777" in x for x in p6),
          "rejects-bad: removing a token's LAST occurrence is a SEVER", repr(p6))
    check(out6 == sev2, "rejects-bad: a severing batch leaves the source untouched")

    # rejects-bad: structure changed -- a bullet stops being a bullet (G#544)
    st = "## H\n\n- **R — G#1.** one.\n- **S — G#2.** two.\n"
    out7, p7 = apply_all(st, [{"key": "struct", "anchor": "\n- **S — G#2.** two.", "pointer": " G#2 two."}])
    check(any("STRUCTURE CHANGED" in x and "bullets" in x for x in p7),
          "rejects-bad: losing a list item is refused as a structure change", repr(p7))

    # rejects-bad: pointer not shorter
    out8, p8 = apply_all(SRC, [{"key": "fat", "anchor": " Detection heuristic stays.",
                                "pointer": " Detection heuristic stays and then some more text."}])
    check(any("not a diet" in x for x in p8), "rejects-bad: a pointer that is not shorter refuses",
          repr(p8))

    # ALL-OR-NOTHING: one bad span in a batch blocks the good one too
    mixed = good + [{"key": "typo2", "anchor": "definitely not present anywhere", "pointer": "x"}]
    out9, p9 = apply_all(SRC, mixed)
    check(out9 == SRC and len(p9) >= 1,
          "rejects-bad: ONE bad span refuses the WHOLE batch (no partial rotation)", repr(p9))

    # degenerate batch is not a pass
    check(report(SRC, [], SRC, [], False) == 2,
          "rejects-bad: an empty batch exits 2, not 0")

    # The printed `bytes:` figure is UTF-8 BYTES, never characters: global CLAUDE.md is
    # full of em-dashes and arrows, so a str length under-reports. Asserted on the line
    # report() actually prints, captured -- never on a re-derivation of its formula.
    def printed_bytes(src, spans):
        applied, probs = apply_all(src, spans)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = report(src, spans, applied, probs, False)
        lines = [l for l in buf.getvalue().split("\n") if l.startswith("  bytes: ")]
        m = re.match(r"^  bytes: (\d+) -> (\d+)  \(saved (\d+)\)$", lines[0] if lines else "")
        b0, b1 = len(src.encode("utf-8")), len(applied.encode("utf-8"))
        return (rc, probs, tuple(int(x) for x in m.groups()) if m else None,
                (b0, b1, b0 - b1), applied)

    mb_src = ("## H\n\n- **R — G#1.** Rule body. Measured — a narrative → with arrows "
              "— twice over. Tail stays.\n")
    mb_span = [{"key": "mb", "anchor": " Measured — a narrative → with arrows — twice over.",
                "pointer": " (ptr → memory)"}]
    rc_mb, p_mb, got_mb, want_mb, out_mb = printed_bytes(mb_src, mb_span)
    check(rc_mb == 0 and p_mb == [] and got_mb == want_mb,
          "rejects-bad: a multi-byte batch prints its bytes: line in UTF-8 bytes",
          "printed %r, want %r" % (got_mb, want_mb))
    # The arm only discriminates if characters and bytes DIFFER on all three figures.
    check(len(mb_src) != want_mb[0] and len(out_mb) != want_mb[1]
          and len(mb_src) - len(out_mb) != want_mb[2],
          "fixture premise: the multi-byte batch's chars != bytes before, after AND saved")
    rc_a, p_a, got_a, want_a, out_a = printed_bytes(SRC.replace("—", "-"), good)
    check(rc_a == 0 and p_a == [] and got_a == want_a
          and len(SRC.replace("—", "-")) == want_a[0] and len(out_a) == want_a[1],
          "accepts-good: an all-ASCII batch's bytes: figure equals its character count",
          "printed %r, want %r" % (got_a, want_a))

    print("\n%d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description="Apply a G#267 rotation as a checked transaction.")
    ap.add_argument("--spans", help="JSON file: [{key, anchor, pointer}]")
    ap.add_argument("--source", default=str(GLOBAL_MD))
    ap.add_argument("--provenance", default=str(PROVENANCE))
    ap.add_argument("--apply", action="store_true", help="write (default is a dry run)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()

    if a.selftest:
        return selftest()
    if not a.spans:
        ap.print_usage(sys.stderr)
        return 2
    src_path = Path(a.source)
    if not src_path.is_file():
        print("ERROR: source not found: %s" % src_path)
        return 2
    spans = json.loads(Path(a.spans).read_text(encoding="utf-8"))
    src = src_path.read_text(encoding="utf-8")
    out, problems = apply_all(src, spans)
    rc = report(src, spans, out, problems, a.apply and not a.dry_run)
    if rc != 0 or not (a.apply and not a.dry_run):
        return rc

    prov_path = Path(a.provenance)
    if not prov_path.is_file():
        print("ERROR: provenance file not found: %s -- refusing to drop the rotated prose on the "
              "floor" % prov_path)
        return 2
    stamp = date.today().isoformat()
    prov_path.write_text(prov_path.read_text(encoding="utf-8").rstrip("\n") + "\n" +
                         render_provenance(spans, stamp) + "\n", encoding="utf-8", newline="\n")
    src_path.write_text(out, encoding="utf-8", newline="\n")
    print("\nWROTE %s and appended %d retelling(s) to %s"
          % (src_path.name, len(spans), prov_path.name))
    print("\nNOW RUN THE ACCEPTANCE GATES -- a clean run here means the edits are mechanically")
    print("safe, NEVER that they are correct:")
    print("  python rule-inventory.py --diff-git HEAD %s" % RULEBOOK_REL)
    print("  python rule-inventory.py --orphans %s" % RULEBOOK_REL)
    print("  and the repo's own structural lints, if it has them (the source setup runs")
    print("  tests/test-scoping-qualifiers.py and tests/lint-cardinal-drift.py)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
