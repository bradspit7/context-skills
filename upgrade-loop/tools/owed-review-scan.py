#!/usr/bin/env python
"""owed-review-scan.py -- G#402's gate, rebuilt on a structured live-state token.

WHY THIS EXISTS AS A SCRIPT AND NOT A GREP
------------------------------------------
G#402 shipped as prose: `grep -n "OWED\\|not run"` the handoff/docket and promote
any hit to BLOCKING. Literally applied on 2026-08-04 that returned **13 hits, every
one definitional prose** -- G#402's own docket row, G#62's "could not run its
expensive stages", and "not runner-specific" in the handoff. Under its stated
"any hit => BLOCKING" semantics the repository is PERMANENTLY blocking, which
means the gate can never pass and is therefore never run. A gate that cannot pass
is not a strict gate; it is an ignored one.

The principle was never in question -- an unpaid mandated review is a defect in
shipped code, and the measured cost was two P1-class NO-GOs on already-shipped
code, one production-confirmed at 8 occurrences. What was wrong is that the
gate's needle was a WORD, so every sentence *about* owed reviews was a hit. This
is the same disease as the drift gate's first-token scan (G#460) and G#62's
"grep the behavioural CONCEPT, not the keyword": a detector whose needle appears
in its own documentation.

THE TOKEN
---------
A real owed review is recorded as a STANDALONE line:

    <!-- OWED-REVIEW: <surface> | <reviewer> | <scope> | filed:<YYYY-MM-DD> -->

Standalone is the discriminator, and it is decidable from bytes. Prose that
DISCUSSES an owed review mentions the name inline or in backticks; it does not
emit a lone HTML comment at line start. Fenced code blocks are stripped before
scanning, so this file and the skill may show the format without tripping it --
the failure mode that made v1 useless.

Discharge = delete the line, in the same wrap that runs the review (a stale
token beside a discharged pass is G#404's doc-contradiction class).

Usage:
    python owed-review-scan.py [--paths P ...] [--json]
    python owed-review-scan.py --selftest

Exit codes: 0 = no owed reviews, 1 = at least one (BLOCKING), 2 = degenerate/usage.
"""
import argparse
import json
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
DEFAULT_PATHS = ["HANDOFF.md", "roadmap.md"]

# The token must own its line. `^...$` under re.M is the whole discriminator.
TOKEN_RE = re.compile(r"^[ \t]*<!--[ \t]*OWED-REVIEW:[ \t]*(?P<payload>.*?)[ \t]*-->[ \t]*$", re.M)

# Fenced blocks are documentation, not live state.
FENCE_RE = re.compile(r"^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$", re.M | re.S)


def strip_fences(text):
    """Blank out fenced code blocks, preserving line numbering."""
    def blank(m):
        return "\n" * m.group(0).count("\n")
    return FENCE_RE.sub(blank, text)


def scan_text(text):
    """Return [(line_no, payload)] for every standalone OWED-REVIEW token."""
    stripped = strip_fences(text)
    out = []
    for m in TOKEN_RE.finditer(stripped):
        line_no = stripped.count("\n", 0, m.start()) + 1
        out.append((line_no, m.group("payload")))
    return out


def scan_paths(paths):
    """Return (findings, scanned) where findings is [(path, line, payload)]."""
    findings, scanned = [], []
    for p in paths:
        fp = Path(p)
        if not fp.is_absolute():
            fp = REPO / p
        if not fp.is_file():
            continue
        scanned.append(str(fp.relative_to(REPO)) if str(fp).startswith(str(REPO)) else str(fp))
        for line, payload in scan_text(fp.read_text(encoding="utf-8")):
            findings.append((scanned[-1], line, payload))
    return findings, scanned


def complement_count(scanned):
    """G#493: how many tracked .md files this run did NOT examine. Derived, not asserted.

    Returns an int, or None when the population cannot be derived (no git, git failure,
    an empty ls-files). None must render as UNKNOWN and never as 0: zero is the one
    value that means "nothing was skipped", so printing it from a FAILED derivation
    manufactures exactly the false all-clear this exists to prevent.

    The population comes from `git ls-files '*.md'` -- an authority neither this scan
    nor its caller invented (G#447). The point is not that scanning two files is wrong;
    it is that "0 owed review(s)" reads as a statement about the repository while being
    a statement about two files, and nothing in the output composed those two facts for
    the reader.
    """
    try:
        r = subprocess.run(["git", "-C", str(REPO), "ls-files", "*.md"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    pop = {line.strip().replace("\\", "/") for line in r.stdout.splitlines() if line.strip()}
    if not pop:
        return None
    seen = {str(s).replace("\\", "/") for s in scanned}
    return len(pop - seen)


def format_window(scanned):
    """The one-line scope report. Complement is DERIVED; UNKNOWN when it cannot be."""
    c = complement_count(scanned)
    total = "UNKNOWN" if c is None else str(len(scanned) + c)
    tail = ("complement UNKNOWN -- population not derivable here"
            if c is None else "%d tracked .md file(s) NOT scanned" % c)
    return "window: %d of %s tracked .md file(s) scanned; %s" % (len(scanned), total, tail)


def selftest():
    passed = failed = 0

    def check(cond, name, extra=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print("  PASS %s" % name)
        else:
            failed += 1
            print("  FAIL %s %s" % (name, extra))

    # --- rejects-bad: a real token, in the shapes it will actually be written --
    bad = [
        "<!-- OWED-REVIEW: registration-core | sensitive-core-reviewer | abc1234 | filed:2026-08-05 -->",
        "  <!-- OWED-REVIEW: write path | review-fleet | G#460 | filed:2026-08-05 -->",
        "<!--OWED-REVIEW:tight|no|spaces|filed:2026-08-05-->",
    ]
    for t in bad:
        r = scan_text("# doc\n\n%s\n\nmore text\n" % t)
        check(len(r) == 1, "rejects-bad: %s" % t.strip()[:56], repr(r))

    # payload is captured, not just the presence
    r = scan_text("<!-- OWED-REVIEW: surface | rev | scope | filed:2026-08-05 -->\n")
    check(r and "surface" in r[0][1] and "filed:2026-08-05" in r[0][1],
          "the payload is captured for the report", repr(r))

    # line numbers are real, so the report can point at the debt
    r = scan_text("a\nb\nc\n<!-- OWED-REVIEW: x -->\n")
    check(r == [(4, "x")], "line number is correct", repr(r))

    # --- accepts-good: the ENTIRE v1 false-positive class -------------------
    # These are the measured 13 hits' shapes, not invented ones. Every one of
    # them made v1 report BLOCKING; none may match here.
    good = [
        "An OWED review is a DEFECT in the change, not process debt.",
        "G#62's 'could not run its expensive stages' discussion.",
        "the trap is not runner-specific; only the runner is fixed",
        "a review recorded as **OWED / not run** is an open defect",
        "grep for `OWED` or 'not run' -- the v1 needle",
        # the token NAME mentioned inline, which documentation does constantly
        "the `OWED-REVIEW` token is written as a standalone HTML comment",
        # the token shape inline rather than standalone -- still not live state
        "write `<!-- OWED-REVIEW: ... -->` on its own line to record the debt",
        # trailing prose on the same line means it is not a standalone token
        "<!-- OWED-REVIEW: x --> and then some prose after it",
    ]
    for t in good:
        r = scan_text("# doc\n\n%s\n" % t)
        check(r == [], "accepts-good: %s" % t[:56], repr(r))

    # --- fenced documentation must not trip the gate -------------------------
    fenced = (
        "Record the debt like this:\n\n"
        "```\n"
        "<!-- OWED-REVIEW: surface | reviewer | scope | filed:2026-08-05 -->\n"
        "```\n\n"
        "Discharge by deleting the line.\n"
    )
    check(scan_text(fenced) == [],
          "a token inside a fenced block is documentation, not live state",
          repr(scan_text(fenced)))
    # ... and the fence stripper must not eat live tokens outside the fence
    mixed = fenced + "\n<!-- OWED-REVIEW: real | r | s | filed:2026-08-05 -->\n"
    check(len(scan_text(mixed)) == 1,
          "a live token AFTER a fenced example is still caught", repr(scan_text(mixed)))
    # line numbering survives fence blanking, or the report points at the wrong line
    check(scan_text(mixed)[0][0] == mixed[:mixed.index("<!-- OWED-REVIEW: real")].count("\n") + 1,
          "fence blanking preserves line numbers", repr(scan_text(mixed)))

    # --- WITNESS: v1's needle really would have fired on the accepts-good set -
    # Without this, the accepts-good cases could be passing for reasons unrelated
    # to the defect (G#416 / the discriminating-fixture rule).
    v1 = re.compile(r"OWED|not run")
    v1_hits = [t for t in good if v1.search(t)]
    check(len(v1_hits) >= 5,
          "DISCRIMINATING: v1's free-text needle fires on %d of the accepts-good set"
          % len(v1_hits), repr(v1_hits[:3]))

    # --- degenerate input is not a clean pass --------------------------------
    check(scan_text("") == [], "empty text yields no findings (but see the denominator)")

    # --- G#493: the scope report names the COMPLEMENT, derived ---------------
    c = complement_count(["HANDOFF.md", "roadmap.md"])
    check(isinstance(c, int), "complement is derived as an int on this repo", repr(c))
    check(isinstance(c, int) and c > 0,
          "NON-VACUOUS: the default window genuinely skips files (else the line is free)",
          repr(c))
    w = format_window(["HANDOFF.md", "roadmap.md"])
    check("NOT scanned" in w, "window line names what was NOT scanned", w)
    check(w.startswith("window: 2 of "), "window line renders scanned-of-total", w)

    # The TRUE zero must still be reachable and must still print 0 -- otherwise
    # UNKNOWN would just be a synonym for "some" and the distinction is cosmetic.
    import subprocess as _sp
    _all = _sp.run(["git", "-C", str(REPO), "ls-files", "*.md"], capture_output=True,
                   text=True, encoding="utf-8", errors="replace", timeout=60)
    if _all.returncode == 0:
        every = [l.strip() for l in _all.stdout.splitlines() if l.strip()]
        check(complement_count(every) == 0,
              "scanning EVERY tracked .md yields a complement of exactly 0",
              repr(complement_count(every)))
        # \b matters: a bare "0 tracked" needle has no LEFT boundary, so "10 tracked"
        # satisfies it too and this assertion would pass on a complement of 10. The
        # estate's own vacuity lint (G#452's numeric-needle detector) flagged exactly
        # that here, in the same session the line was written.
        check(re.search(r"\b0 tracked \.md file\(s\) NOT scanned", format_window(every)) is not None,
              "and the true zero renders as 0, not UNKNOWN", format_window(every))

    # UNKNOWN branch: a FAILED derivation must never render as 0. Exercised by
    # running the real function against a broken git, not by stubbing its result
    # (a canned stub would supply the very value under test -- G#248).
    _self = Path(__file__).read_text(encoding="utf-8")
    _anchor = '    if r.returncode != 0:\n        return None'
    check(_self.count(_anchor) == 1, "UNKNOWN-branch anchor is unique",
          "count=%d" % _self.count(_anchor))
    _ns = {"__name__": "_probe", "__file__": str(Path(__file__))}
    exec(compile(_self, "<probe>", "exec"), _ns)

    class _FailingRun:
        returncode = 1
        stdout = ""

    _ns["subprocess"] = type("S", (), {
        "run": staticmethod(lambda *a, **k: _FailingRun()),
        "SubprocessError": _sp.SubprocessError})
    check(_ns["complement_count"](["HANDOFF.md"]) is None,
          "a failed derivation returns None, not a number")
    _w = _ns["format_window"](["HANDOFF.md"])
    check("UNKNOWN" in _w, "a failed derivation renders UNKNOWN", _w)
    check(re.search(r"\b0 tracked", _w) is None,
          "and NEVER renders 0 -- zero is the one value meaning nothing was skipped", _w)

    # MUTATION: make the failed derivation report 0. The UNKNOWN assertions must die
    # while every other assertion above stays green.
    _mut_src = _self.replace(_anchor, '    if r.returncode != 0:\n        return 0', 1)
    check(_mut_src != _self, "mutation changed the source bytes")
    _mns = {"__name__": "_mut", "__file__": str(Path(__file__))}
    exec(compile(_mut_src, "<mut>", "exec"), _mns)
    _mns["subprocess"] = _ns["subprocess"]
    check(_mns["complement_count"](["HANDOFF.md"]) == 0,
          "RED: the mutant reports a failed derivation as 0")
    check("UNKNOWN" not in _mns["format_window"](["HANDOFF.md"]),
          "RED: the mutant loses UNKNOWN entirely",
          _mns["format_window"](["HANDOFF.md"]))
    check(complement_count(["HANDOFF.md", "roadmap.md"]) == c,
          "DISCRIMINATING: the mutation does not disturb the working derivation")

    print("\n%d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description="Scan for owed-review debt tokens (G#402).")
    ap.add_argument("--paths", nargs="*", default=None,
                    help="files to scan (default: HANDOFF.md roadmap.md)")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    ap.add_argument("--selftest", action="store_true", help="run the both-directions battery")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    paths = args.paths if args.paths else DEFAULT_PATHS
    findings, scanned = scan_paths(paths)

    # G#62 denominator: a scan over nothing is not a clean scan.
    if not scanned:
        print("ERROR: scanned 0 files (asked for: %s) -- a zero here is vacuous, not clean"
              % ", ".join(paths))
        return 2

    if args.json:
        _c = complement_count(scanned)
        print(json.dumps({"scanned": scanned,
                          "not_scanned": ("UNKNOWN" if _c is None else _c),
                          "findings": [{"file": f, "line": l, "payload": p}
                                       for f, l, p in findings]},
                         indent=2, ensure_ascii=False))
    else:
        for f, line, payload in findings:
            print("OWED-REVIEW %s:%d  %s" % (f, line, payload))
        print("scanned %d file(s): %s" % (len(scanned), ", ".join(scanned)))
        print(format_window(scanned))
        print("%d owed review(s)" % len(findings))
        if findings:
            print("\nBLOCKING: an unpaid mandated review is an open defect in shipped code,")
            print("not process debt. Discharge each before new feature work on that surface,")
            print("and DELETE its token in the same wrap that runs the review.")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
