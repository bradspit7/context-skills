#!/usr/bin/env python
"""count-docket.py -- G#337: the docket open/closed counter, as a committed instrument.

This estate kept re-deriving the open-row count with a throwaway grep, and the
throwaway got it wrong twice in measurably different ways:

  1. LAST-TOKEN classification (2026-07-26). A row's closing provenance clause
     routinely NARRATES a superseded state, so "most recent state token wins" read
     a RESOLVED row as open: G#266's row ends `_(filed 2026-07-21; ... later
     REOPENED by external review ...)_` -- a historical reference, not a state
     assertion -- while its head reads `✅ RESOLVED`. Position in a string is not
     chronology; a footer sits last while describing the earliest state.

  2. INCOMPLETE MARKER SET (2026-08-04). A hand-written `grep -cE '(🔴|🟠|🟡)'`
     returned 109 against a true 279, because the author enumerated the markers
     they remembered and 🟢 -- the single largest class, 170 rows -- was not among
     them. The count looked plausible and nothing failed.

  3. NARROWED SCAN SET (2026-08-05), and this tool committed it itself. v1's
     drift check skipped every closed head and read only the FIRST bold closure
     token in a body. Those compose: a reopened row gets flagged stale-open, a
     reader flips the head closed, and the row is then skipped forever -- so the
     gate reports clean over its own false closure. Two rows (G#295, G#296) were
     closed this way and the report stayed green. Precision on its selected set
     was 3/5 against a claimed 5/5.

All three are the same disease: a classifier whose denominator is narrower than
the corpus, reporting a confident number. So this tool's central invariant is
that EVERY row must classify. An unrecognised head marker is a hard ERROR (exit
3), never a silently skipped row -- if the docket grows a new marker, this tool
stops rather than quietly under-counting. Defect 3 is why `--drift` now examines
closed heads too, and why it reports a CONTRADICTION instead of naming a side.

Design rules, each traceable to the kernel:
  * classify on the row's HEAD marker only -- the character straight after `G#N**`
  * strip the trailing `_(...)_` provenance clause before any body-state scanning
  * assert open + closed == total rows parsed, and total > 0
  * `--expect N` reports agreement, and says out loud that agreement is NOT
    corroboration unless the two derivations are independent (2026-07-26: a wrong
    recount coincidentally reproduced the figure it was meant to check, and would
    have read as confirmation)

Usage:
    python count-docket.py [--docket PATH] [--expect N] [--json]
    python count-docket.py --selftest

Exit codes: 0 = counted, 1 = --expect mismatch, 2 = degenerate/usage, 3 = unknown marker.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# The central tooling repo: UPGRADE_LOOP_REPO, else the folder above this one.
REPO = Path(os.environ.get("UPGRADE_LOOP_REPO") or Path(__file__).resolve().parent.parent)
DEFAULT_DOCKET = REPO / "roadmap.md"
# The docket is TWO files since the 2026-09-08 structural split: `roadmap.md` holds
# every row (ingested candidates as one-line stubs), and `roadmap-candidates.md` holds
# those candidates' full BODIES. Counts are unaffected -- a stub is still a row -- but
# anything reading a row's BODY (the `**Target:**` a collision scan groups on) must
# reassemble, or it silently scans a corpus with 180+ bodies missing and reports a
# clean, vacuous zero. Measured: the split took the collision scan's denominator from
# a comfortable majority to 204 of 427, and the committed vacuity guard caught it.
DEFAULT_CANDIDATES = REPO / "roadmap-candidates.md"
# The RULEBOOK the G#560 landing arm resolves Targets against. Most open rows name it
# as their destination, so it is the one file a shared landing site can be shared IN.
# UPGRADE_LOOP_RULEBOOK: the repo's committed copy of the global rulebook, relative to REPO.
DEFAULT_RULEBOOK = REPO / os.environ.get("UPGRADE_LOOP_RULEBOOK", "global/CLAUDE.md")

# Head markers, exhaustively. A marker absent from BOTH sets is an error, not a skip.
OPEN_MARKERS = {
    "\U0001F534": "critical",    # red
    "\U0001F7E0": "high",        # orange
    "\U0001F7E1": "medium",      # yellow
    "\U0001F7E2": "low",         # green
}
CLOSED_MARKERS = {
    "✅": "resolved",        # check
    "❌": "refuted",         # cross
}

ROW_RE = re.compile(r"^- \*\*G#(\d+)\*\*[ \t]+(\S)", re.M)

# A trailing `_(...)_` clause is out-of-band provenance narrative, not a state
# assertion. Only relevant to body scanning -- head classification never reads it.
PROVENANCE_RE = re.compile(r"_\([^\n]*\)_\s*$")


def strip_provenance(row_text):
    """Remove the trailing _(...)_ provenance clause from a row's text."""
    return PROVENANCE_RE.sub("", row_text).rstrip()


# A row whose HEAD marker CONTRADICTS its own body's last status declaration --
# in EITHER direction. Both directions have now been measured on this docket:
#
#   head OPEN / body CLOSED (2026-08-04). Five rows (G#294-G#298, one lockstep
#   pass) shipped on 2026-07-24, said so in their bodies ever since, and were
#   counted OPEN for 11 days because nobody flipped the head marker.
#
#   head CLOSED / body OPEN (2026-08-05). The pass that fixed the above flipped
#   G#295 and G#296 as well, and both were wrong -- their ordered clauses run
#   RESOLVED -> REOPENED -> RESOLVED -> REOPENED. The v1 detector could not see
#   it, for two independent reasons: it skipped closed heads outright, and it
#   took the FIRST bold closure token in a body with no handling for a later
#   reopen. Those compose into a self-sealing loop -- flag stale-open, head gets
#   flipped closed, row skipped forever, clean drift report over its own false
#   closure. Precision on its selected set was 3/5, not the claimed 5/5.
#
# So v2 reads the LAST declaration, examines EVERY row regardless of head, and
# reports a CONTRADICTION rather than licensing a closure. That last part is not
# cosmetic: v1's output was read as an instruction to flip, which is the
# mechanism by which two rows were falsely closed.
#
# THE BOLD STATUS FORM IS STILL THE DISCRIMINATOR, and it must stay. A naive
# search for a closure token anywhere in the body has a measured 29% false-
# positive rate (2 of 7) on this very docket, because two rows are ABOUT the
# token -- G#204's kernel is literally "`✅ RESOLVED` in a docket is only true
# relative to a ref", and G#215 quotes "✅ DONE" from a slicing bug it describes.
# Both wear the needle as content, in BACKTICKS. Requiring the bolded form
# excludes both; v2 additionally forbids a backtick between the bold marker and
# the token, so that widening the token set cannot re-admit them. G#204/G#215
# are the discriminating fixture for any future change here (G#416: a fixture
# that does not silence the other disjuncts proves nothing).
OPEN_STATES = {"REOPENED", "PARTIAL", "INCOMPLETE"}
CLOSED_STATES = {"RESOLVED", "DONE", "SHIPPED", "REFUTED"}

LIFECYCLE_RE = re.compile(
    r"\*\*\s*[^\w\s`]{0,4}\s*"
    r"(RESOLVED|DONE|SHIPPED|REFUTED|REOPENED|PARTIAL|INCOMPLETE)\b"
)


def parse_rows(src):
    """Return [(id, marker)] for every docket row, in file order."""
    return [(int(m.group(1)), m.group(2)) for m in ROW_RE.finditer(src)]


def last_declared_state(body):
    """Return ('open'|'closed', matched_text) for a body's LAST bolded status
    declaration, or None when it declares none.

    LAST, not first: this docket APPENDS lifecycle clauses, so the final in-band
    declaration is the current one. Provenance is stripped first, because the
    trailing `_(...)_` clause narrates history rather than asserting state -- that
    was G#337's original kernel, and reading it here would re-introduce the very
    chronology error this function exists to avoid.
    """
    hits = list(LIFECYCLE_RE.finditer(strip_provenance(body)))
    if not hits:
        return None
    tok = hits[-1].group(1)
    return ("open" if tok in OPEN_STATES else "closed"), hits[-1].group(0).strip()


def head_side(marker):
    """'open' | 'closed' for a known head marker, else None."""
    if marker in OPEN_MARKERS:
        return "open"
    if marker in CLOSED_MARKERS:
        return "closed"
    return None


def row_bodies(src):
    """Yield (id, marker, body) per docket row -- body is the row's text after the head.

    One extraction, shared by every body-reading caller. A second hand-copy of the
    line-slicing would be the G#415 duplicate-artifact shape: two blocks kept in
    step by nothing, drifting silently the first time the row format moves.
    """
    for m in ROW_RE.finditer(src):
        line_end = src.find("\n", m.end())
        yield (int(m.group(1)), m.group(2),
               src[m.end():line_end if line_end != -1 else len(src)])


def status_drift(src):
    """Return [(id, marker, declared, head_side, body_side)] for every row whose head
    marker contradicts its body's last status declaration -- in EITHER direction.

    Reports the contradiction; it does NOT say which side is right. A reader who
    treats this as "flip the head to match the body" reproduces the 2026-08-05
    false closure, because the body's earlier clause is sometimes the stale one.
    """
    out = []
    for gid, marker, body in row_bodies(src):
        side = head_side(marker)
        if side is None:
            continue  # an unknown marker is count()'s hard error, not drift's business
        declared = last_declared_state(body)
        if declared is None:
            continue
        body_side, text = declared
        if body_side != side:
            out.append((gid, marker, text, side, body_side))
    return out


def classify(rows):
    """Split rows into open/closed by HEAD marker. Unknown markers are returned, not dropped."""
    opened, closed, unknown = [], [], []
    for gid, marker in rows:
        if marker in OPEN_MARKERS:
            opened.append((gid, marker))
        elif marker in CLOSED_MARKERS:
            closed.append((gid, marker))
        else:
            unknown.append((gid, marker))
    return opened, closed, unknown


def count(src):
    """Full count. Returns a dict; never raises on content."""
    rows = parse_rows(src)
    opened, closed, unknown = classify(rows)
    by_sev = {}
    for _, m in opened:
        by_sev[OPEN_MARKERS[m]] = by_sev.get(OPEN_MARKERS[m], 0) + 1
    by_closed = {}
    for _, m in closed:
        by_closed[CLOSED_MARKERS[m]] = by_closed.get(CLOSED_MARKERS[m], 0) + 1
    ids = [g for g, _ in rows]
    dupes = sorted({g for g in ids if ids.count(g) > 1})
    return {
        "total": len(rows),
        "open": len(opened),
        "closed": len(closed),
        "unknown": [{"id": g, "marker": m} for g, m in unknown],
        "open_by_severity": by_sev,
        "closed_by_kind": by_closed,
        "duplicate_ids": dupes,
        "open_ids": [g for g, _ in opened],
    }


def state_of(src, ids):
    """Return {id: 'open'|'closed'|'absent'} for each requested G# id.

    Exists because hand-maintained status lists in a HANDOFF drift from the docket
    silently. Measured 2026-08-04: the handoff's "pre-existing HIGH rows" line named
    `G#317 (blocks G#309)` when BOTH had been resolved on 2026-07-26 -- the claim had
    propagated across wraps unchecked, because nothing compared the prose list against
    the docket. A row's state is decidable; asserting it should not be manual.
    """
    rows = dict()
    for gid, marker in parse_rows(src):
        if marker in OPEN_MARKERS:
            rows[gid] = "open"
        elif marker in CLOSED_MARKERS:
            rows[gid] = "closed"
        else:
            rows[gid] = "unknown-marker"
    return {i: rows.get(i, "absent") for i in ids}


def parse_ids(text):
    """Extract G# ids from free text ('G#314 · G#305/G#306' -> [314, 305, 306])."""
    return [int(m) for m in re.findall(r"G#(\d+)", text)]


# ---------------------------------------------------------------------------
# G#554: rows sharing a landing anchor clobber each other.
#
# The estate has a rule for what a row's remedy is checked against (G#537) and
# one for how a rotation is accepted (G#547), but none for the ORDER in which
# rows sharing a DESTINATION ship. The cost is not duplicated effort: the second
# author writes against bytes the first already changed, so the later rewrite
# either silently reverts the earlier clause or produces a bullet nobody
# designed. Each row's Target is individually correct and reads self-contained,
# so nothing in the docket surfaces the collision -- the one time it was caught,
# the shipping session happened to grep.
#
# TWO ARMS, and the second is the one that earns the tool. The motivating
# incident was four rows -- G#389, G#542, G#434, G#345 -- all naming the SAME
# global CLAUDE.md contrast bullet, and their Target strings are NOT verbatim
# identical ("rewrite in place per G#247" / "a one-clause AMENDMENT to the
# existing contrast bullet" / "one sentence folded into the existing contrast
# rule" / "beside the axe/gradient contrast rule"). So exact-string grouping --
# the obvious implementation, and the one the row's own sketch suggests --
# would MISS the case the row was filed for while reporting clean. It still
# earns its place: it catches the verbatim collisions measured separately
# (G#394/G#396, G#373/G#385), which are a distinct symptom of the same fact.
#
# The second arm groups by DISTINCTIVE TOKEN. Distinctiveness is derived from
# document frequency across the live Targets, never from a hand-written
# stoplist: a hand list is the G#42 shape -- an inventory of the author's own
# vocabulary, which silently exempts every word they did not think of. Under df
# the ubiquitous terms ("global", "claude.md", "the", "beside") exclude
# themselves because they appear everywhere, and a rare noun like "contrast"
# clusters its four rows with no tuning. Output is the cluster itself, never a
# similarity score -- a reader adjudicates "these four name one bullet" in a
# glance, where a fuzzy number would manufacture false precision.
#
# OPEN rows only: a closed row's Target has already landed and cannot be
# clobbered. And the denominator is reported beside the verdict (G#493) --
# a "0 collisions" over rows that carry no parseable Target at all is a
# vacuous zero, and it is the one value that reads as "nothing was skipped".
TARGET_MARK = "**Target:**"
DEFAULT_DF_CAP = 6
# G#560 landing arm: above this many rows, a shared section is a BACKLOG, not a
# collision. Measured on the live docket the day the arm shipped: 176 rows resolved
# into 12 sections, the largest holding 60. That output is accurate and useless --
# "60 rows target Claims need fresh evidence" is the section's whole queue, and a
# reader cannot act on it, whereas the measured incident was a PAIR about to bump one
# cardinal. Reporting both at the same visual weight is how a real signal gets lost
# in a true one. Large groups are still COUNTED (never dropped -- that would be the
# silent direction), just summarised rather than enumerated.
DEFAULT_LANDING_MAX = 6

# The provenance clause, matched ANYWHERE rather than anchored to end-of-string.
# PROVENANCE_RE above is deliberately end-anchored for body-state scanning; reusing
# it here is what produced the swallowed-receipt defect target_of() documents.
PROVENANCE_INLINE = re.compile(r"_\([^\n)]*\)_")

# length >= 3 keeps 'md'/'in'/'at' out without a stoplist; '.#-_' hold
# 'claude.md', 'G#247' and 'write-plan' together as single tokens.
TOKEN_RE = re.compile(r"[a-z][a-z0-9.#_-]{2,}")


def target_of(body):
    """Return a row's raw **Target:** text, or None when it declares none.

    Takes the LAST occurrence: a row that quotes the marker while discussing it
    would otherwise hand back the quotation instead of its own destination.

    The Target ends at the row's `_(...)_` provenance clause WHEREVER that clause
    sits -- NOT only when it is trailing. v1 used strip_provenance(), whose regex is
    anchored to end-of-string, and that was correct only for a row nothing had been
    appended to. This docket's own convention appends lifecycle receipts AFTER the
    provenance clause ("... **Target:** X. _(ingested ...)_ **SHIPPED ...**"), so on
    every row carrying a receipt the provenance stopped being trailing and the whole
    receipt paragraph was swallowed into the Target.

    Measured on the live docket the hour this was written: 13 of 252 open Targets
    were bloated this way -- 8 of them on rows this session never touched, so the
    defect shipped with the feature rather than being introduced by the receipts.
    The symptom is not a crash but SILENT NOISE: token clusters fill with generic
    prose ("did", "first", "run") lifted out of receipt text, which degrades the
    signal the collision scan exists to produce and can manufacture false groups.
    """
    b = body
    i = b.rfind(TARGET_MARK)
    if i == -1:
        return None
    seg = b[i + len(TARGET_MARK):]
    m = PROVENANCE_INLINE.search(seg)
    if m:
        seg = seg[:m.start()]
    return seg.strip() or None


def normalize_target(text):
    """Fold a Target to a comparable form: no markdown, collapsed space, lowercase."""
    t = re.sub(r"\[\[([^\]]*)\]\]", r"\1", text)   # [[G#42]] -> G#42
    t = re.sub(r"`([^`]*)`", r"\1", t)             # `count-docket.py` -> count-docket.py
    # '*' is emphasis, but '_' is load-bearing INSIDE filenames -- splitting it
    # would shatter `mutation_harness.py`, one of the strongest anchors there is,
    # into two weak tokens. Emphasis underscores are already gone: the trailing
    # `_(...)_` provenance clause is stripped before a Target is ever read.
    t = t.replace("*", "")
    t = re.sub(r"\s+", " ", t)
    return t.strip().strip(".;,: ").lower()


def reassemble(docket_src, candidates_src):
    """Return the docket with each row's FULL body, drawn from wherever it lives.

    BODY-PREFERRED, and that is the whole subtlety: a split row appears in BOTH files
    -- as a stub in the docket and as a body in the candidates file -- under the SAME
    id. Naive concatenation therefore counts every split row twice, which makes the
    with-target RATIO worse than not reassembling at all (the stub contributes to the
    denominator and nothing to the numerator) and mints a duplicate-id finding out of
    thin air. So: take the body where one exists, the docket row otherwise, once each.

    Order follows the DOCKET, so `[[G#N]]` neighbourhood and reading order are the
    docket's, not the candidates file's append order.
    """
    if not candidates_src:
        return docket_src
    bodies = {}
    for m in re.finditer(r"^- \*\*G#(\d+)\*\*", candidates_src, re.M):
        gid = int(m.group(1))
        start = m.start()
        nxt = re.search(r"^- \*\*G#\d+\*\*", candidates_src[start + 1:], re.M)
        end = start + 1 + nxt.start() if nxt else len(candidates_src)
        bodies[gid] = candidates_src[start:end].rstrip("\n")
    if not bodies:
        return docket_src
    out, pos = [], 0
    for m in re.finditer(r"^- \*\*G#(\d+)\*\*", docket_src, re.M):
        gid = int(m.group(1))
        if gid not in bodies:
            continue
        start = m.start()
        nxt = re.search(r"^- \*\*G#\d+\*\*", docket_src[start + 1:], re.M)
        end = start + 1 + nxt.start() if nxt else len(docket_src)
        out.append(docket_src[pos:start])
        out.append(bodies[gid] + "\n")
        pos = end
    out.append(docket_src[pos:])
    return "".join(out)


def read_corpus(docket_path=None, candidates_path=None):
    """Docket text reassembled with split-out bodies, for body-reading consumers."""
    dp = Path(docket_path) if docket_path else DEFAULT_DOCKET
    cp = Path(candidates_path) if candidates_path else (
        dp.with_name("roadmap-candidates.md"))
    d = dp.read_text(encoding="utf-8")
    c = cp.read_text(encoding="utf-8") if cp.is_file() else ""
    return reassemble(d, c)


# --- G#560: the THIRD arm -- group by RESOLVED LANDING SITE, not by string -------
#
# The two arms above both operate on the Target STRING, and that is their shared
# blind spot: a landing site is the RESOLUTION of that string against the
# destination file, so two rows can name ONE destination in words that overlap
# nowhere and the scan is silent BY CONSTRUCTION -- a shared destination is not a
# shared vocabulary.
#
# Measured (G#560, on the very batch the handoff prescribed running the scan over):
# the token arm named G#544/G#151 on the bare token "material" and rated it weak,
# while the REAL pair was G#544 + G#547 -- Targets reading "beside the
# cardinal-drift/G#314 material" and "the search/verification family beside
# [[G#62]]", sharing no distinctive token, both landing in the SAME section. Shipped
# separately each bumps that section's cardinal Eight -> Nine, and the second lands a
# TENTH bullet under a nine: a G#314 cardinal drift MANUFACTURED by the very scan
# meant to prevent the collision. They were caught only because a fan-out happened to
# check both rows in one pass.
#
# HOW A TARGET RESOLVES. Rows name their destination by G# tag ("beside [[G#62]]",
# "the G#314 material"). Each tag is located in the rulebook and mapped to the
# SECTION that contains it; two rows collide when their resolved section sets
# intersect. This is a set-grouping over data the estate already holds -- the
# heading structure rule-inventory.py parses -- not a new parser.
#
# UNRESOLVED IS REPORTED, NEVER A SILENT PASS (G#493). Not every Target resolves:
# plenty name a script, a skill or a catalog entry, and those carry no rulebook
# section at all. An unresolvable Target is counted and returned by reason, so the
# arm's own denominator is visible beside its verdict rather than a zero that reads
# as "nothing was skipped".
SECTION_RE = re.compile(r"^#{2,6}[ \t].*$", re.M)
GREF_RE = re.compile(r"g#(\d{1,4})")
# A Target resolves against the rulebook only if it actually names it. A Target
# naming a script or skill is UNRESOLVED-BY-KIND, which is a different fact from
# "names the rulebook but its tag is not in there" -- and conflating them is what
# would turn this arm's denominator back into a vacuous number.
RULEBOOK_NAMES = ("global claude.md", "claude.md")


def sections_of(text):
    """[(heading, start, end)] over level-2+ headings, with any preamble first.

    Deliberately the same shape as rule-inventory.py's sections(): this arm groups
    by the SAME heading structure that instrument reports on, so a reader can take a
    collision here straight to `rule-inventory --show`.
    """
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


BOLD_SPAN = re.compile(r"\*\*(.+?)\*\*", re.S)


def section_index(rulebook_text):
    """{gref_number: heading} -- where each G# tag's ANCHOR lives in the rulebook.

    THE ANCHOR, NOT THE FIRST MENTION, and the difference is not academic. A tag is
    CITED far more often than it is DEFINED, and citations routinely precede the
    definition in file order -- so "first occurrence wins" resolves a tag to whichever
    section happened to reference it earliest. Measured while building this arm
    against the live rulebook: G#314 and G#62 both resolved to `## Claims need fresh
    evidence`, which merely CITES them, rather than to the `(G#62)` section where both
    anchors actually sit. The two rows still grouped -- consistently wrong resolves to
    one place -- so the collision fired for the wrong reason and would have named a
    section a reader could not find the rules in. G#547's own rule is the precedent:
    an anchor is the tagged clause that IS the thing; a pointer merely names it.

    Three tiers, strongest first:
      1. the tag appears in the section's own HEADING     -- an anchor by definition
      2. the tag appears inside a BOLD span (a rule lead) -- the estate's anchor form
      3. bare first mention                               -- last resort, still better
                                                             than dropping the tag
    A stronger tier always overrides a weaker one already recorded, so file order
    cannot beat anchor strength.
    """
    RANK = {"heading": 3, "lead": 2, "mention": 1}
    best = {}

    def offer(tag, heading, kind):
        cur = best.get(tag)
        if cur is None or RANK[kind] > RANK[cur[1]]:
            best[tag] = (heading, kind)

    for heading, start, end in sections_of(rulebook_text):
        chunk = rulebook_text[start:end]
        low = chunk.lower()
        for m in GREF_RE.finditer(heading.lower()):
            offer(m.group(1), heading, "heading")
        for b in BOLD_SPAN.finditer(chunk):
            for m in GREF_RE.finditer(b.group(1).lower()):
                offer(m.group(1), heading, "lead")
        for m in GREF_RE.finditer(low):
            offer(m.group(1), heading, "mention")
    return {tag: h for tag, (h, _) in best.items()}


def resolve_landing(norm_target, idx):
    """(sorted headings, reason) for one NORMALIZED Target.

    reason is None when it resolved; otherwise the machine-readable why, so the
    caller can report UNRESOLVED by kind instead of dropping the row.
    """
    if not any(n in norm_target for n in RULEBOOK_NAMES):
        return ([], "not-rulebook")
    refs = GREF_RE.findall(norm_target)
    if not refs:
        return ([], "rulebook-but-no-tag")
    hits = sorted({idx[r] for r in refs if r in idx})
    if not hits:
        return ([], "tag-not-in-rulebook")
    return (hits, None)


def collisions(src, df_cap=DEFAULT_DF_CAP, rulebook_text=None):
    """Group OPEN rows by shared landing anchor. Returns a dict; never raises on content."""
    targeted, untargeted = [], []
    for gid, marker, body in row_bodies(src):
        if marker not in OPEN_MARKERS:
            continue
        raw = target_of(body)
        if raw is None:
            untargeted.append(gid)
        else:
            targeted.append((gid, normalize_target(raw)))

    by_norm = {}
    for gid, norm in targeted:
        by_norm.setdefault(norm, []).append(gid)
    exact = sorted(((n, sorted(ids)) for n, ids in by_norm.items() if len(ids) > 1),
                   key=lambda kv: (-len(kv[1]), kv[0]))

    freq, toks_by_row = {}, {}
    for gid, norm in targeted:
        toks = set(TOKEN_RE.findall(norm))
        toks_by_row[gid] = toks
        for t in toks:
            freq[t] = freq.get(t, 0) + 1
    clusters = sorted(
        ((t, sorted(g for g, ts in toks_by_row.items() if t in ts))
         for t, c in freq.items() if 2 <= c <= df_cap),
        key=lambda kv: (-len(kv[1]), kv[0]))

    # G#560 third arm. Off unless a rulebook is supplied -- the caller decides what
    # the destination file is, so a run with none reports the arm as not-run rather
    # than as a clean zero.
    landing_groups, unresolved = [], {}
    landing_ran = rulebook_text is not None
    if landing_ran:
        idx = section_index(rulebook_text)
        by_head = {}
        for gid, norm in targeted:
            heads, why = resolve_landing(norm, idx)
            if why is not None:
                unresolved.setdefault(why, []).append(gid)
                continue
            for h in heads:
                by_head.setdefault(h, []).append(gid)
        landing_groups = sorted(((h, sorted(set(ids))) for h, ids in by_head.items()
                                 if len(set(ids)) > 1),
                                key=lambda kv: (-len(kv[1]), kv[0]))
        unresolved = {k: sorted(v) for k, v in unresolved.items()}

    return {
        "open_total": len(targeted) + len(untargeted),
        "with_target": len(targeted),
        "without_target": sorted(untargeted),
        "exact_groups": exact,
        "token_clusters": clusters,
        "df_cap": df_cap,
        "landing_ran": landing_ran,
        "landing_groups": landing_groups,
        "landing_unresolved": unresolved,
        "landing_resolved": (len(targeted) - sum(len(v) for v in unresolved.values())) if landing_ran else 0,
    }


def report(res, expect=None, as_json=False):
    if as_json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print("docket rows parsed: %d" % res["total"])
        print("  open:   %d   %s" % (res["open"], res["open_by_severity"]))
        print("  closed: %d   %s" % (res["closed"], res["closed_by_kind"]))
        if res["duplicate_ids"]:
            print("  !! duplicate G# ids: %s" % res["duplicate_ids"])

    if res["total"] == 0:
        print("ERROR: parsed 0 docket rows -- a zero here is a broken parse, not an empty docket")
        return 2
    if res["unknown"]:
        print("ERROR: %d row(s) carry an unrecognised head marker -- refusing to report a count"
              % len(res["unknown"]))
        for u in res["unknown"][:10]:
            print("   G#%s marker=%r U+%04X" % (u["id"], u["marker"], ord(u["marker"])))
        print("A marker missing from OPEN_MARKERS/CLOSED_MARKERS silently under-counts;"
              " that is the exact defect this tool exists to prevent (G#337). Add it above.")
        return 3
    if res["open"] + res["closed"] != res["total"]:
        print("ERROR: %d open + %d closed != %d total" % (res["open"], res["closed"], res["total"]))
        return 2

    if expect is not None:
        if expect == res["open"]:
            print("\n--expect %d MATCHES the computed open count." % expect)
            print("NOTE: agreement is not corroboration unless the two derivations are")
            print("      INDEPENDENT. Two runs of one flawed instrument agree perfectly")
            print("      (G#337: a wrong recount once reproduced the very figure it was")
            print("      meant to check, and would have read as confirmation).")
        else:
            print("\n--expect %d does NOT match the computed open count %d." % (expect, res["open"]))
            return 1
    return 0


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

    RED, ORANGE, YELLOW, GREEN = "\U0001F534", "\U0001F7E0", "\U0001F7E1", "\U0001F7E2"
    CHECK, CROSS = "✅", "❌"

    # --- accepts-good: each marker classifies to the right side ---------------
    for marker, side in [(RED, "open"), (ORANGE, "open"), (YELLOW, "open"),
                         (GREEN, "open"), (CHECK, "closed"), (CROSS, "closed")]:
        r = count("- **G#1** %s **CANDIDATE** body text\n" % marker)
        check(r["total"] == 1 and r[side] == 1 and not r["unknown"],
              "classifies %r as %s" % (marker, side), repr(r))

    # --- status_drift: head marker contradicts the body's LAST declaration -----
    # SEEDED POSITIVES. The live docket is clean in both directions as of
    # 2026-08-05, so a clean sweep proves specificity ONLY -- sensitivity has to
    # come from seeded rows or the detector could be dead and nothing would say so.
    #
    # DIRECTION 1: head open, body closed (the 2026-08-04 measured class).
    drift_bad = [
        "- **G#1** %s **CANDIDATE …** **%s RESOLVED 2026-07-24** shipped\n" % (YELLOW, CHECK),
        "- **G#2** %s **CANDIDATE …** **%s DONE** landed last week\n" % (GREEN, CHECK),
        "- **G#3** %s body **%s SHIPPED 2026-08-01** yes\n" % (RED, CHECK),
        "- **G#4** %s body ** %s REFUTED 2026-07-01** measured\n" % (ORANGE, CROSS),
    ]
    for row in drift_bad:
        d = status_drift(row)
        check(len(d) == 1 and d[0][3] == "open" and d[0][4] == "closed",
              "rejects-bad(drift, open head): %s" % row.strip()[:52], repr(d))

    # DIRECTION 2: head CLOSED, body's last clause REOPENED. This is the exact
    # G#295/G#296 shape, transcribed from the real rows: a historical RESOLVED
    # sits EARLIER in the body than the reopen, so a first-token scan reads the
    # row as legitimately closed. v1 was blind twice over -- it skipped closed
    # heads, and it would have taken the RESOLVED. Both must stay covered.
    reopened_bad = [
        # G#295's real ordering, compressed: RESOLVED -> REOPENED -> RESOLVED -> REOPENED
        "- **G#295** %s **RESOLVED 2026-07-24 — marker corrected** **REOPENED (external"
        " review) …** **%s RESOLVED 2026-07-24 — and the obvious fix was WRONG** …"
        " **⚠️ REOPENED 2026-07-24 (external review + adjudication)** surviving defects\n"
        % (CHECK, CHECK),
        # the same disease with the other open-state tokens
        "- **G#2** %s **RESOLVED 2026-01-01** then **PARTIAL 2026-02-02** remains\n" % CHECK,
        "- **G#3** %s **%s DONE 2026-01-01** later **INCOMPLETE 2026-03-03** found\n"
        % (CHECK, CHECK),
    ]
    for row in reopened_bad:
        d = status_drift(row)
        check(len(d) == 1 and d[0][3] == "closed" and d[0][4] == "open",
              "rejects-bad(drift, CLOSED head over a reopened body): %s"
              % row.strip()[:52], repr(d))

    # WITNESS for direction 2: prove the v1 rule really was blind, so the case
    # above is not a fixture that passes for reasons unrelated to the defect.
    v1_re = re.compile(r"\*\*\s*(✅|❌)\s*(RESOLVED|DONE|SHIPPED|REFUTED)\b")
    g295 = reopened_bad[0]
    v1_marker = ROW_RE.search(g295).group(2)
    check(v1_marker in CLOSED_MARKERS,
          "DISCRIMINATING: the G#295 fixture carries a CLOSED head, which v1 skipped outright")
    check(v1_re.search(g295) is not None and
          v1_re.search(g295).group(2) == "RESOLVED",
          "DISCRIMINATING: v1's first-token scan would have found RESOLVED, not the reopen")

    # ACCEPTS-GOOD, and these are the measured false positives, not invented ones.
    # A naive "✅ RESOLVED anywhere in the body" search flags 7 rows on the real
    # docket, of which 2 are rows that merely DISCUSS the token -- a 29% FP rate.
    drift_good = [
        # G#204's actual shape: the kernel is ABOUT what a check mark means
        "- **G#1** %s **CANDIDATE — `%s RESOLVED` in a docket is only true relative to a ref.**\n"
        % (GREEN, CHECK),
        # G#215's actual shape: the token is quoted from the bug being described
        "- **G#2** %s **CANDIDATE — the slice swept `%s DONE …`) into the numbered rows.**\n"
        % (GREEN, CHECK),
        # a genuinely open row with no completion language at all
        "- **G#3** %s **CANDIDATE** ordinary body text\n" % (RED,),
        # already closed at the head -- not drift, just a normal resolved row
        "- **G#4** %s **RESOLVED 2026-07-24** body\n" % (CHECK,),
        # completion language in the out-of-band provenance clause is not a status
        "- **G#5** %s body _(filed 2026-08-01; **%s RESOLVED 2026-08-02**)_\n" % (YELLOW, CHECK),
        # THE REPAIRED G#295 SHAPE: an OPEN head over a body whose last clause is
        # a reopen, with a historical RESOLVED earlier. Consistent, so silent --
        # otherwise every correctly-reopened row would report as a contradiction
        # and the gate would be unusable on exactly the rows it was built for.
        "- **G#6** %s **REOPENED — flip withdrawn** **%s RESOLVED 2026-07-24 — the obvious"
        " fix was WRONG** **⚠️ REOPENED 2026-07-24 (external review)** defects remain\n"
        % (YELLOW, CHECK),
        # a closed row that mentions a reopen only inside its provenance clause
        "- **G#7** %s **RESOLVED 2026-08-01** body _(filed 2026-07-01; **REOPENED** once)_\n"
        % (CHECK,),
    ]
    for row in drift_good:
        d = status_drift(row)
        check(d == [], "accepts-good(drift): %s" % row.strip()[:58], repr(d))

    # WITNESS: the bold status form is what discriminates, proved by construction
    # rather than asserted -- same row, same token, only the wrapping differs.
    bare = "- **G#9** %s body `%s RESOLVED` discussed\n" % (YELLOW, CHECK)
    bold = "- **G#9** %s body **%s RESOLVED 2026-01-01** declared\n" % (YELLOW, CHECK)
    check(status_drift(bare) == [] and len(status_drift(bold)) == 1,
          "witness: identical token, only the BOLD STATUS form is flagged")

    # WITNESS: the backtick exclusion. v2 widened the token set, and without this
    # a bold-then-backticked token would re-admit the G#204/G#215 class the bold
    # requirement was introduced to exclude.
    ticked = "- **G#9** %s body **`REOPENED`** as a quoted term\n" % (CHECK,)
    plain = "- **G#9** %s body **REOPENED** as a declaration\n" % (CHECK,)
    check(status_drift(ticked) == [] and len(status_drift(plain)) == 1,
          "witness: a backticked token after the bold marker is content, not a declaration")

    # WITNESS: LAST wins over FIRST, which is the whole v1->v2 change. Same two
    # clauses, same row, only their order differs -- and the verdict flips.
    first_open = "- **G#9** %s **REOPENED** then **%s RESOLVED 2026-02-02**\n" % (CHECK, CHECK)
    first_closed = "- **G#9** %s **%s RESOLVED 2026-02-02** then **REOPENED**\n" % (CHECK, CHECK)
    check(status_drift(first_open) == [] and len(status_drift(first_closed)) == 1,
          "witness: the LAST declaration decides, so clause ORDER flips the verdict",
          repr((status_drift(first_open), status_drift(first_closed))))

    # --- the 2026-08-04 defect: an incomplete marker set must not under-count --
    # 🟢 is the largest real class. A classifier that omits it reports a plausible
    # smaller number and nothing fails -- so assert it is counted, by name.
    src_green = "".join("- **G#%d** %s row\n" % (i, GREEN) for i in range(1, 171))
    r_green = count(src_green)
    check(r_green["open"] == 170 and r_green["open_by_severity"].get("low") == 170,
          "counts 🟢 rows (the class a hand-written grep omitted: 170 -> 109)", repr(r_green))

    # --- rejects-bad: an unknown marker is an ERROR, never a silent skip -------
    r_unk = count("- **G#1** \U0001F535 blue is not a known marker\n")
    check(len(r_unk["unknown"]) == 1, "unknown marker is surfaced, not dropped", repr(r_unk))
    check(r_unk["open"] == 0 and r_unk["closed"] == 0, "unknown marker counts to neither side")
    check(report(r_unk) == 3, "unknown marker makes report() exit 3")

    # --- rejects-bad: a degenerate parse is an error, not a clean zero ---------
    check(report(count("no docket rows here at all\n")) == 2,
          "zero parsed rows exits 2 (degenerate, not clean)")

    # --- THE G#337 KERNEL: head marker wins over a trailing provenance clause --
    # G#266's real shape: head says RESOLVED, footer NARRATES a later REOPENED.
    g266 = ("- **G#266** %s **RESOLVED 2026-07-21** body ... **Caveat CLOSED 2026-07-22** ..."
            " _(filed 2026-07-21; **Opus pass 2026-07-21** -- later REOPENED by external"
            " review, see status)_\n" % CHECK)
    r266 = count(g266)
    check(r266["closed"] == 1 and r266["open"] == 0,
          "G#337: RESOLVED head + REOPENED footer classifies CLOSED (head marker wins)", repr(r266))
    # and prove the rival heuristic really would have failed -- otherwise the case
    # above is a fixture that passes for reasons unrelated to the defect.
    last_token = None
    for tok in ("RESOLVED", "REOPENED"):
        for m in re.finditer(tok, g266):
            if last_token is None or m.start() > last_token[1]:
                last_token = (tok, m.start())
    check(last_token[0] == "REOPENED",
          "DISCRIMINATING: a last-token heuristic really does read this row as REOPENED",
          repr(last_token))

    # --- provenance stripping is what makes body scanning safe ----------------
    stripped = strip_provenance(g266.rstrip("\n"))
    check("REOPENED" not in stripped,
          "strip_provenance removes the trailing _(...)_ narrative", repr(stripped[-90:]))
    check("Caveat CLOSED" in stripped,
          "strip_provenance keeps in-band body text", repr(stripped[-90:]))
    check(strip_provenance("- **G#1** body with no provenance") ==
          "- **G#1** body with no provenance",
          "strip_provenance is a no-op when there is no trailing clause")

    # --- duplicate id detection ----------------------------------------------
    r_dup = count("- **G#7** %s a\n- **G#7** %s b\n" % (RED, CHECK))
    check(r_dup["duplicate_ids"] == [7], "duplicate G# ids are reported", repr(r_dup))

    # --- open + closed == total, always --------------------------------------
    mixed = "".join("- **G#%d** %s x\n" % (i, m) for i, m in
                    enumerate([RED, GREEN, CHECK, CROSS, YELLOW, ORANGE], start=100))
    rm = count(mixed)
    check(rm["open"] + rm["closed"] == rm["total"] == 6, "open + closed == total", repr(rm))

    # --- state_of / parse_ids: the drift guard for hand-maintained ID lists ---
    st_src = ("- **G#100** %s open row\n- **G#200** %s closed row\n" % (RED, CHECK))
    st = state_of(st_src, [100, 200, 999])
    check(st == {100: "open", 200: "closed", 999: "absent"},
          "state_of reports open/closed/absent", repr(st))
    # `absent` must be distinct from `closed` -- an id that fell out of the docket
    # entirely is a different problem from one that was resolved, and collapsing them
    # is how a typo'd id reads as "already done".
    check(st[999] == "absent" and st[999] != st[200],
          "an ABSENT id is not reported as closed (a typo must not read as done)")
    check(parse_ids("G#314 - G#305/G#306 - G#333.") == [314, 305, 306, 333],
          "parse_ids extracts ids from handoff-style free text",
          repr(parse_ids("G#314 - G#305/G#306 - G#333.")))
    check(parse_ids("no ids here") == [], "parse_ids returns empty on no match")
    # the real measured drift: a resolved row named in a prose 'still open' list
    check(state_of("- **G#317** %s **RESOLVED** ...\n" % CHECK, [317]) == {317: "closed"},
          "state_of catches the measured G#317 drift (named open, actually resolved)")

    # --- G#554: shared-landing-anchor collisions ------------------------------
    def row(gid, marker, target):
        return "- **G#%d** %s **CANDIDATE — body.** **Target:** %s _(filed 2026-01-01)_\n" % (
            gid, marker, target)

    # rejects-bad: two OPEN rows naming the identical destination.
    dup = row(1, ORANGE, "global CLAUDE.md's contrast bullet") + \
        row(2, YELLOW, "global CLAUDE.md's contrast bullet")
    c = collisions(dup)
    check(len(c["exact_groups"]) == 1 and c["exact_groups"][0][1] == [1, 2],
          "rejects-bad(collisions): identical Targets group", repr(c["exact_groups"]))

    # accepts-good, PAIRED with the non-zero above on the same fixture path so a
    # zero cannot mean "the scan never ran" (G#374).
    distinct = row(1, ORANGE, "global CLAUDE.md's contrast bullet") + \
        row(2, YELLOW, "the bootstrap verify roster")
    c2 = collisions(distinct)
    check(c2["exact_groups"] == [] and c2["with_target"] == 2,
          "accepts-good(collisions): distinct Targets do NOT group, over a NON-EMPTY scan",
          repr(c2))

    # CLOSED rows are excluded -- a landed Target cannot be clobbered. Same
    # fixture, only the head marker differs, so the exclusion is proved by
    # construction rather than asserted.
    closed_pair = row(1, CHECK, "global CLAUDE.md's contrast bullet") + \
        row(2, YELLOW, "global CLAUDE.md's contrast bullet")
    c3 = collisions(closed_pair)
    check(c3["exact_groups"] == [] and c3["with_target"] == 1,
          "closed rows are excluded from collision grouping", repr(c3))

    # THE DISCRIMINATING WITNESS, and the reason the second arm exists. These are
    # the four real Targets from the measured incident. An exact-string
    # implementation -- the obvious one -- reports CLEAN over the very case the
    # row was filed for; the token arm clusters all four on 'contrast'.
    contrast = (row(389, ORANGE, "global CLAUDE.md, rewrite the contrast bullet in place per [[G#247]]") +
                row(542, ORANGE, "a one-clause AMENDMENT to the existing contrast bullet in global CLAUDE.md") +
                row(434, YELLOW, "one sentence folded into the existing contrast rule in global CLAUDE.md") +
                row(345, YELLOW, "global CLAUDE.md, beside the axe/gradient contrast rule"))
    c4 = collisions(contrast)
    check(c4["exact_groups"] == [],
          "DISCRIMINATING: exact-string grouping MISSES the 4-row contrast incident",
          repr(c4["exact_groups"]))
    tok = dict(c4["token_clusters"])
    check(tok.get("contrast") == [345, 389, 434, 542],
          "the token arm catches all four rows the exact arm missed", repr(c4["token_clusters"]))

    # denominator (G#493): a row with no Target is REPORTED, never silently dropped.
    mixed_t = row(1, ORANGE, "somewhere") + "- **G#2** %s **CANDIDATE** no target clause\n" % YELLOW
    c5 = collisions(mixed_t)
    check(c5["open_total"] == 2 and c5["with_target"] == 1 and c5["without_target"] == [2],
          "untargeted open rows are counted in the denominator, not dropped", repr(c5))

    # a ubiquitous token is not distinctive: df_cap excludes it without a stoplist.
    ubiq = "".join(row(i, ORANGE, "global CLAUDE.md item %d" % i) for i in range(1, 9))
    c6 = collisions(ubiq, df_cap=6)
    check("claude.md" not in dict(c6["token_clusters"]),
          "a token in more open Targets than df_cap is excluded as ubiquitous",
          repr([t for t, _ in c6["token_clusters"]]))
    # ...and the SAME token clusters once it is rare enough -- proving the
    # exclusion is the df rule firing, not the token being unparseable.
    c7 = collisions("".join(row(i, ORANGE, "global CLAUDE.md item %d" % i) for i in (1, 2)),
                    df_cap=6)
    check("claude.md" in dict(c7["token_clusters"]),
          "the same token DOES cluster below df_cap (the exclusion is df, not a parse failure)",
          repr([t for t, _ in c7["token_clusters"]]))

    # normalization is markdown-insensitive: same destination, different emphasis.
    styled = row(1, ORANGE, "`count-docket.py` **Recipe 3**") + row(2, YELLOW, "count-docket.py Recipe 3")
    c8 = collisions(styled)
    check(len(c8["exact_groups"]) == 1,
          "normalize_target folds backticks/bold so one destination is one group",
          repr(c8["exact_groups"]))

    # target_of takes the LAST marker, so a row QUOTING the marker while
    # discussing it does not hand back the quotation as its destination.
    quoted = ("- **G#1** %s body about **Target:** lines in general. **Target:** the real one\n"
              % ORANGE)
    check(target_of(list(row_bodies(quoted))[0][2]) == "the real one",
          "target_of takes the LAST **Target:** marker",
          repr(target_of(list(row_bodies(quoted))[0][2])))

    # A row carrying a lifecycle RECEIPT after its provenance clause -- this
    # docket's own convention, and the shape that a trailing-anchored strip gets
    # wrong. Measured: 13 of 252 live open Targets had swallowed their receipts.
    receipted = ("- **G#1** %s body. **Target:** global CLAUDE.md contrast bullet."
                 " _(filed 2026-01-01)_ **PARTIAL 2026-02-02 (`abc1234`) — the leg"
                 " shipped and here is a long receipt naming did first run real"
                 " things.**\n" % ORANGE)
    got = target_of(list(row_bodies(receipted))[0][2])
    check(got == "global CLAUDE.md contrast bullet.",
          "target_of ends the Target at the provenance clause even when a RECEIPT "
          "follows it (the swallowed-receipt defect)", repr(got))
    # ...and prove the bloat really would have reached the token arm, so the case
    # above is not a fixture passing for reasons unrelated to the defect.
    c_r = collisions(receipted)
    toks = {t for t, _ in c_r["token_clusters"]}
    check("receipt" not in toks and "shipped" not in toks,
          "DISCRIMINATING: receipt prose does not leak into the token clusters",
          repr(sorted(toks)))

    # --- G#560: the THIRD arm -- group by RESOLVED LANDING SITE ---------------
    #
    # A tiny rulebook fixture. The two SECTIONS are what the arm groups on; the
    # tags' ANCHORS are the bold leads, and each tag is deliberately CITED in the
    # other section first so file order and anchor strength disagree -- which is the
    # only way to prove the resolution keys on the anchor.
    RULEBOOK = (
        "# Rules\n\n"
        "## Alpha section\n"
        "Prose that merely cites G#62 and G#314 before either is defined.\n"
        "- **The alpha rule itself (G#900).** Body.\n\n"
        "## Beta section (G#62)\n"
        "- **A completion claim's sweep is a snapshot (G#314).** Body.\n"
        "- **The severed-anchor rule (G#547).** Body.\n"
    )

    # rejects-bad, and it IS the measured incident: G#544's Target read "beside the
    # cardinal-drift/G#314 material" and G#547's "the search/verification family
    # beside [[G#62]]". They share NO distinctive token, so the token arm is silent
    # by construction -- and both land in one section.
    # FILLER IS LOAD-BEARING, not padding. Distinctiveness is DOCUMENT FREQUENCY, so
    # in a 2-row fixture EVERY shared word is distinctive (df=2 <= df_cap) and the
    # token arm groups the pair on "global"/"the"/"beside" -- which is exactly what
    # the first cut of this fixture did, making the discrimination below pass for a
    # reason that does not hold on the real docket. On 475 live Targets those words
    # carry df in the hundreds and are excluded by the cap, so the fixture has to
    # reproduce that condition or it is testing a corpus size that does not exist.
    filler = "".join(
        row(100 + i, ORANGE, "global CLAUDE.md, the %s family beside its bullet" % w)
        for i, w in enumerate(("rotation", "provenance", "encoding", "packaging",
                               "scheduling", "telemetry", "indexing")))
    incident = filler + \
        row(544, ORANGE, "global CLAUDE.md, beside the cardinal-drift/G#314 material") + \
        row(547, ORANGE, "global CLAUDE.md, the search/verification family beside [[G#62]]")
    ci = collisions(incident, rulebook_text=RULEBOOK)
    def first_group(res):
        """(heading, ids) of the first landing group, or ("", []) when there is none.

        Never indexes blind: a mutation that empties landing_groups must FAIL these
        assertions, not raise past them. An exception scores ERROR in the mutation
        harness, and an ERROR certifies nothing -- the guard never ran.
        """
        g = res.get("landing_groups") or []
        return (g[0][0], g[0][1]) if g else ("", [])

    check(len(ci["landing_groups"]) == 1 and first_group(ci)[1] == [544, 547],
          "rejects-bad(landing): the MEASURED incident groups -- one section, no shared token",
          repr(ci["landing_groups"]))
    # DISCRIMINATING: the arm earns its place only because the other two are silent
    # here. If the token arm already caught this pair, the third arm proves nothing.
    check(not ci["exact_groups"] and not any(544 in ids and 547 in ids for _, ids in ci["token_clusters"]),
          "DISCRIMINATING(landing): neither existing arm groups the incident pair",
          "exact=%r tokens=%r" % (ci["exact_groups"], ci["token_clusters"]))
    check(first_group(ci)[0] == "## Beta section (G#62)",
          "landing resolves to the ANCHOR's section, not the section that cites it first",
          repr(first_group(ci)[0]))

    # accepts-good -- the arm that G#560 names as mandatory: two rows sharing HEAVY
    # vocabulary but landing in DIFFERENT sections must NOT group, or this arm has
    # degenerated into the token arm it exists to complement.
    heavy = row(10, ORANGE, "global CLAUDE.md, the verification family sweep material beside [[G#900]]") + \
        row(11, ORANGE, "global CLAUDE.md, the verification family sweep material beside [[G#547]]")
    ch = collisions(heavy, rulebook_text=RULEBOOK)
    check(not ch["landing_groups"],
          "accepts-good(landing): heavy shared vocabulary in DIFFERENT sections does NOT group",
          repr(ch["landing_groups"]))
    # ...and the fixture is only meaningful if those rows really did resolve. A pair
    # that resolved to NOTHING would also produce an empty landing_groups, which is
    # the vacuous pass this check would otherwise sanction (G#374).
    check(ch["landing_resolved"] == 2 and not ch["landing_unresolved"],
          "DISCRIMINATING(landing): the accepts-good pair RESOLVED (2 of 2) -- not a vacuous zero",
          "resolved=%r unresolved=%r" % (ch["landing_resolved"], ch["landing_unresolved"]))
    # ...and the token arm DOES group them, which is what makes them a fair test of
    # the landing arm's independence rather than two rows nothing would ever cluster.
    check(any(10 in ids and 11 in ids for _, ids in ch["token_clusters"]),
          "DISCRIMINATING(landing): the TOKEN arm groups the heavy-vocabulary pair "
          "(so the landing arm's silence is a real discrimination)",
          repr(ch["token_clusters"]))

    # UNRESOLVED IS REPORTED, NEVER A SILENT PASS (G#493 / G#560 design note 1).
    # Three distinct reasons, kept distinct: conflating them is what turns this
    # arm's denominator back into a number that cannot be audited.
    unres = row(20, ORANGE, "tools/count-docket.py, a third arm") + \
        row(21, ORANGE, "global CLAUDE.md, the rotation family") + \
        row(22, ORANGE, "global CLAUDE.md, beside [[G#4321]]")
    cu = collisions(unres, rulebook_text=RULEBOOK)
    check(cu["landing_unresolved"].get("not-rulebook") == [20],
          "landing: a Target naming a SCRIPT reports not-rulebook", repr(cu["landing_unresolved"]))
    check(cu["landing_unresolved"].get("rulebook-but-no-tag") == [21],
          "landing: the rulebook with no G# tag reports rulebook-but-no-tag", repr(cu["landing_unresolved"]))
    check(cu["landing_unresolved"].get("tag-not-in-rulebook") == [22],
          "landing: a tag absent from the rulebook reports tag-not-in-rulebook", repr(cu["landing_unresolved"]))
    check(cu["landing_resolved"] == 0 and sum(len(v) for v in cu["landing_unresolved"].values()) == 3,
          "landing: every unresolved row is COUNTED, so the denominator is auditable",
          "resolved=%r unresolved=%r" % (cu["landing_resolved"], cu["landing_unresolved"]))

    # NOT-RUN is not a clean zero. With no rulebook the arm reports that it did not
    # run, rather than an empty landing_groups a reader would take as "no collisions".
    cn = collisions(incident)
    check(cn["landing_ran"] is False and cn["landing_groups"] == [],
          "landing: with no rulebook the arm reports NOT-RUN, never a clean zero",
          repr((cn["landing_ran"], cn["landing_groups"])))
    check(ci["landing_ran"] is True,
          "landing: supplying a rulebook marks the arm as having run")

    # The live rulebook, if present: the anchor-preferring resolution must hold on
    # real bytes, not only on a fixture built to please it. The ids are the source
    # setup's (its rulebook's G#62 section holds both); a rulebook carrying neither id
    # skips the arm, as a missing rulebook does.
    _rb = DEFAULT_RULEBOOK
    if _rb.is_file() and "G#62" in _rb.read_text(encoding="utf-8") \
            and "G#314" in _rb.read_text(encoding="utf-8"):
        _idx = section_index(_rb.read_text(encoding="utf-8"))
        check(_idx.get("62") == _idx.get("314") and _idx.get("62") is not None
              and "G#62" in (_idx.get("62") or ""),
              "live rulebook: G#62 and G#314 both resolve to the (G#62) section "
              "(the measured incident's real landing site)",
              repr((_idx.get("62"), _idx.get("314"))))

    # --- the real docket, if present: a live non-degenerate denominator -------
    if DEFAULT_DOCKET.is_file():
        live = count(DEFAULT_DOCKET.read_text(encoding="utf-8"))
        check(live["total"] > 100 and not live["unknown"],
              "live docket parses with zero unknown markers (total=%d)" % live["total"],
              repr(live["unknown"][:5]))
        check(live["open"] + live["closed"] == live["total"],
              "live docket: open + closed == total")
        # The collision scan must not go vacuous on real data: most open rows
        # really do carry a Target, so a "0 collisions" is a finding rather than
        # an artifact of nothing being parsed (G#493's denominator, asserted).
        # REASSEMBLED, because a row's Target lives in its BODY and the split moved
        # 180+ bodies out. Scoring the docket alone measures how many rows have NOT
        # been split, which is not what this guard is about.
        lc = collisions(read_corpus())
        check(lc["with_target"] > 0.5 * lc["open_total"],
              "live docket: a majority of open rows carry a parseable Target "
              "(%d of %d) -- so a clean collision scan is not vacuous"
              % (lc["with_target"], lc["open_total"]))
        # DISCRIMINATING: the reassembly must be what rescues it. If scoring the
        # docket ALONE also passed, this arm would be green for a reason unrelated
        # to the fix and would stay green if reassembly were deleted (G#416).
        if DEFAULT_CANDIDATES.is_file():
            bare = collisions(DEFAULT_DOCKET.read_text(encoding="utf-8"))
            check(bare["with_target"] < lc["with_target"],
                  "DISCRIMINATING: reassembly recovers Targets the split moved out "
                  "(%d bare -> %d reassembled)" % (bare["with_target"], lc["with_target"]))
            # And it must not double-count: every id appears exactly once.
            ids = re.findall(r"^- \*\*G#(\d+)\*\*", read_corpus(), re.M)
            check(len(ids) == len(set(ids)),
                  "reassembly introduces no duplicate ids (%d rows, %d distinct)"
                  % (len(ids), len(set(ids))))

    print("\n%d passed, %d failed" % (passed, failed))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description="Count open/closed docket rows (G#337).")
    ap.add_argument("--docket", default=str(DEFAULT_DOCKET), help="path to the docket markdown")
    ap.add_argument("--expect", type=int, default=None,
                    help="compare against an expected OPEN count (see the independence note)")
    ap.add_argument("--json", action="store_true", help="emit JSON")
    ap.add_argument("--state", default=None, metavar="IDS",
                    help="report open/closed/absent for these G# ids (free text; "
                         "'G#314 - G#305/G#306' works). Exits 1 if any is not open.")
    ap.add_argument("--selftest", action="store_true", help="run the both-directions battery")
    ap.add_argument("--drift", action="store_true",
                    help="report rows whose HEAD says open but whose BODY declares completion "
                         "(exit 1 if any); the open count is inflated by exactly these")
    ap.add_argument("--collisions", nargs="?", const="", default=None, metavar="IDS",
                    help="G#554: group OPEN rows by shared landing anchor, so rows that "
                         "rewrite the same bullet are consolidated instead of clobbering "
                         "each other. Pass ids ('G#554 G#553') to filter to those rows. "
                         "Exits 1 when an EXACT target collision exists.")
    ap.add_argument("--landing-max", type=int, default=DEFAULT_LANDING_MAX, metavar="N",
                    help="G#560 landing arm: groups larger than N are summarised as "
                         "section BACKLOGS rather than enumerated as collisions "
                         "(default %d). They are still counted." % DEFAULT_LANDING_MAX)
    ap.add_argument("--rulebook", default=None, metavar="PATH",
                    help="file the G#560 landing arm resolves Targets against "
                         "(default: %s). Absent -> the arm reports NOT-RUN rather "
                         "than a clean zero." % DEFAULT_RULEBOOK.name)
    ap.add_argument("--df-cap", type=int, default=DEFAULT_DF_CAP, metavar="N",
                    help="token-cluster cutoff: a token in more than N open Targets is "
                         "ubiquitous, not distinctive (default %d)" % DEFAULT_DF_CAP)
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    p = Path(args.docket)
    if not p.is_file():
        print("ERROR: docket not found: %s" % p)
        return 2
    src = p.read_text(encoding="utf-8")

    if args.drift:
        drift = status_drift(src)
        rows = parse_rows(src)
        # G#62 denominator: a scan over nothing is not a clean scan.
        if not rows:
            print("ERROR: no docket rows parsed -- a zero here is vacuous, not clean")
            return 2
        for gid, marker, declared, hside, bside in drift:
            print("STATUS-CONTRADICTION G#%-5d head=%s (%s) but the body's LAST "
                  "declaration is %r (%s)" % (gid, marker, hside, declared, bside))
        print("scanned %d row(s); %d contradiction(s)" % (len(rows), len(drift)))
        if drift:
            print("\nThis reports a DISAGREEMENT; it does not say which side is right.")
            print("Adjudicate each row by reading its ordered clauses -- do NOT flip the")
            print("head to match the body. Flipping on a v1 report is exactly how G#295")
            print("and G#296 were falsely closed on 2026-08-04 (G#460).")
        return 1 if drift else 0

    if args.collisions is not None:
        # REASSEMBLED corpus: a Target lives in a row's BODY, and the structural split
        # moved every ingested candidate's body to `roadmap-candidates.md`. Scanning
        # `src` alone silently drops 180+ Targets and reports a clean zero over a
        # corpus that is missing most of what it is meant to group.
        corpus = read_corpus(args.docket)
        rb_path = Path(args.rulebook) if args.rulebook else DEFAULT_RULEBOOK
        rb_text = rb_path.read_text(encoding="utf-8") if rb_path.is_file() else None
        res = collisions(corpus, df_cap=args.df_cap, rulebook_text=rb_text)
        focus = parse_ids(args.collisions)
        # Denominator FIRST and always (G#493): a "0 collisions" over rows that
        # carry no parseable Target is a vacuous zero wearing a clean verdict.
        print("open rows: %d   with a parseable **Target:**: %d   without: %d"
              % (res["open_total"], res["with_target"], len(res["without_target"])))
        if res["open_total"] == 0:
            print("ERROR: no OPEN rows parsed -- a zero here is a broken parse, not a clean docket")
            return 2
        if res["with_target"] == 0:
            print("ERROR: no OPEN row carries a parseable **Target:** -- this scan is vacuous")
            return 2
        if focus:
            print("filtered to: %s" % ", ".join("G#%d" % i for i in focus))

        def keep(ids):
            return not focus or any(i in ids for i in focus)

        exact = [g for g in res["exact_groups"] if keep(g[1])]
        clusters = [c for c in res["token_clusters"] if keep(c[1])]

        landing = [g for g in res["landing_groups"] if keep(g[1])]
        print("\n== LANDING-SITE collisions (rows resolving to ONE rulebook section) ==")
        if not res["landing_ran"]:
            # NOT-RUN is not a clean zero (G#493): say which file was missing.
            print("  NOT RUN -- no rulebook at %s (pass --rulebook PATH)" % rb_path)
        else:
            # The arm's own denominator, beside its verdict. An unresolved Target is
            # reported BY REASON, never silently dropped: "not-rulebook" is a row
            # that legitimately targets a script or skill, and is a different fact
            # from a row that names the rulebook but whose tag is not in it.
            unres = res["landing_unresolved"]
            print("  resolved: %d of %d targeted   unresolved: %s"
                  % (res["landing_resolved"], res["with_target"],
                     ", ".join("%s=%d" % (k, len(v)) for k, v in sorted(unres.items())) or "none"))
            small = [(h, i) for h, i in landing if len(i) <= args.landing_max]
            big = [(h, i) for h, i in landing if len(i) > args.landing_max]
            if small:
                for head, ids in small:
                    print("  %s" % ", ".join("G#%d" % i for i in ids))
                    print("      -> %s" % head[:150])
            else:
                print("  none at or below --landing-max %d" % args.landing_max)
            if big:
                # Counted, never dropped: a section-sized queue is a real fact about
                # the docket, it is just not a clobber risk between two named rows.
                print("  -- section BACKLOGS (> %d rows; a queue, not a collision) --"
                      % args.landing_max)
                for head, ids in big:
                    print("     %3d rows  -> %s" % (len(ids), head[:120]))

        print("\n== EXACT target collisions (identical destination text) ==")
        if exact:
            for norm, ids in exact:
                print("  %s" % ", ".join("G#%d" % i for i in ids))
                print("      -> %s" % (norm[:150] + ("..." if len(norm) > 150 else "")))
        else:
            print("  none")

        print("\n== SHARED-ANCHOR candidates (distinctive token, df <= %d) ==" % res["df_cap"])
        if clusters:
            for tok, ids in clusters:
                print("  %-24s %s" % (tok, ", ".join("G#%d" % i for i in ids)))
        else:
            print("  none")

        print("\nEXACT groups are unambiguous: consolidate them into one pass, or record on")
        print("the rows why they must ship separately. Token clusters are CANDIDATES and")
        print("need a human read -- a shared word is not a shared anchor. This reports a")
        print("possible collision; it never says which row ships first.")
        return 1 if exact else 0

    if args.state is not None:
        ids = parse_ids(args.state)
        if not ids:
            print("ERROR: --state matched no G# ids in %r" % args.state)
            return 2
        st = state_of(src, ids)
        bad = []
        for i in ids:
            flag = "" if st[i] == "open" else "   <-- NOT OPEN"
            if st[i] != "open":
                bad.append((i, st[i]))
            print("G#%-5d %s%s" % (i, st[i], flag))
        if bad:
            print("\n%d of %d id(s) are not open: %s"
                  % (len(bad), len(ids), ", ".join("G#%d=%s" % b for b in bad)))
            return 1
        print("\nall %d id(s) are open" % len(ids))
        return 0

    return report(count(src), expect=args.expect, as_json=args.json)


if __name__ == "__main__":
    raise SystemExit(main())
