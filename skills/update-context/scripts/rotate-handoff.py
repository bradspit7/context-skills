#!/usr/bin/env python3
"""rotate-handoff -- move finished HANDOFF prose (sections, single items, old pickup points)
into an archive file, under update-context's Step 5 rotation contract.

It is the sibling of rotate-docket.py (closed docket rows) and imports that tool for the
shared machinery: byte decoding, line-ending detection, the fence / HTML-comment region
scan, the relative-link re-pointing and the atomic temp-file write. Nothing is copied.

    python ~/.claude/skills/update-context/scripts/rotate-handoff.py \\
        --source HANDOFF.md --archive archive/HANDOFF-history-2026-11.md \\
        --section "Session 2026-11-01"                    dry run
    ... --apply                                           write
    ... --item "- **Done:** the old export"               one top-level list item or paragraph
    ... --sections-matching "^Pickup point" --keep-newest 3   keep the first 3, move the rest
    ... --pointer "Older sessions archived -> archive/HANDOFF-history-2026-11.md"
    ... --standing "moved from HANDOFF 2026-11-12, each still binds"
    ... --selftest

SELECTORS (each repeatable, any mix in one run)
    --section TEXT     a heading whose text (hashes and surrounding spaces dropped) is
                       exactly TEXT, through the line before the next heading of the same or
                       a higher level. TEXT may also be the whole heading line ('## X').
    --item TEXT        the one top-level block whose first line starts with TEXT: a column-0
                       list item with its continuation and nested lines, or a paragraph.
    --sections-matching REGEX --keep-newest N
                       of the headings REGEX finds (re.search on the heading text), keep the
                       first N in file order (--newest-last: the last N) and move the rest.
                       Fewer than N+1 matches moves nothing from that selector.

THE CONTRACT (in this order; any miss stops the run)
    1. every check runs in memory and nothing is written if one fails;
    2. the moved blocks are appended verbatim to the archive under '## Rotated <date>'
       (or '## Standing rulings ...' with --standing; a new archive gets a short header;
       an existing one's earlier bytes are never rewritten);
    3. the archive is RE-READ from disk and each block is looked for: the whole block,
       plus at least three distinctive strings from its head, middle and tail;
    4. only then is the source written without the blocks (the --pointer sentence, when
       given, stands once where the first moved block stood).
    On a miss in 3 the source is untouched; the archive is put back only when it still
    holds exactly what this run wrote, and the report says it may hold an appended copy.

REFUSALS (exit 1, nothing written, the reason named)
    a selector matching zero blocks or more than one; a block that a code fence or a
    multi-line HTML comment crosses, or that sits inside one; a block holding either half
    of a machine-read marker pair (<!-- NAME --> ... <!-- /NAME -->); a source carrying
    <!-- rotation-hold: until YYYY-MM-DD ... --> whose date has not passed; a source whose
    name matches *WORKFLOW*, *PIPELINE*, *RUNBOOK* or *PLAYBOOK*; two selectors whose
    blocks overlap; and a standing ruling that the rotation would make disappear.

RULINGS
    analyze-context's rulings.py decides what a ruling is and how each file counts
    (a standing file: every ruling; an archive: only its standing sections; a file the
    briefing does not read: none). The rulings counted in the source and the archive now
    are compared, with rulings.py's own kept_as_ruling(), against those counted in the
    planned bytes. An uncommitted <!-- ruling-withdrawn: "<phrase>" why --> acknowledgement in
    a standing file of this git repository clears only the one ruling sentence it quotes, read
    through rulings.py's own Project.acks() and apply_acks(): one HEAD already holds (moved or
    re-saved) is not uncommitted, and one whose phrase also fits another drop -- this wrap's,
    or a commit's that rulings.py --lost reads -- or a ruling standing in another file clears
    nothing. Any unacknowledged ruling not
    kept refuses the run and is printed. A source the briefing would not read is treated as
    standing (the safe direction). With --standing TEXT
    the moved blocks are appended under a '## Standing rulings ...' heading that rulings.py
    reads as standing, and every ruling in the moved blocks must appear under that heading
    in both the planned archive and the archive re-read from disk.

LINE ENDINGS
    Bytes in, bytes out. Every source line outside a moved block keeps its exact bytes;
    the appended text takes the archive's own line ending (a new archive: the source's).

EXIT STATUS
    0 a clean dry run, nothing to rotate, or a write done; 1 a refusal or a failed check;
    2 bad usage or an unreadable file (argparse exits 2 on an unknown argument).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import fnmatch
import importlib.util
import io
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _import_sibling(name, path):
    """Import a hyphen-named sibling from its source bytes (no bytecode cache is written)."""
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    with open(str(path), "rb") as fh:
        src = fh.read()
    exec(compile(src, str(path), "exec"), mod.__dict__)
    return mod


RD_PATH = HERE / "rotate-docket.py"
if not RD_PATH.is_file():
    sys.stderr.write("rotate-handoff: rotate-docket.py is not installed beside this tool (%s)\n"
                     % RD_PATH)
    sys.exit(2)
rd = _import_sibling("_rotate_handoff_rd", RD_PATH)

HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
CLOSING_HASHES = re.compile(r"(?:^|[ \t]+)#+[ \t]*$")
LIST_ITEM_RE = re.compile(r"^(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)")
MARKER_OPEN_RE = re.compile(r"<!--\s*([A-Za-z][A-Za-z0-9_.:-]*)\s*-->")
HOLD_RE = re.compile(r"<!--\s*rotation-hold:\s*until\s+(\S+)", re.I)
HR_RE = re.compile(r"^ {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$")
TRAILING_POINTER_RE = re.compile(
    r"^(?:[*_> \t]*)(?:[-*+][ \t]+)?(?:[*_ \t]*)(?:"
    r"(?:older|earlier|previous)\s+"
    r"(?:pickup\s+points?|sessions?|entries|history|logs?|notes?|updates?|items?|blocks?|rulings?)\b"
    r"|\d+\s+block\(s\)\s+rotated\b"
    r"|archived\s+(?:pickup\s+points?|sessions?|entries|history|older)\b"
    r"|prior\s+(?:pickup\s+points?|sessions?|entries|history)\b"
    r"|archive(?:\s*[:\u2014-]|\s+->|\s+\u2192)"
    r")",
    re.I,
)
POINTER_REF_RE = re.compile(r"\]\(|->|\u2192|\barchive/", re.I)
FOOTER_MARKER_RE = re.compile(
    r"^[ \t]*<!--\s*(?:footer|trailing-footer|rotation-footer|end-sections?)\s*-->[ \t]*$",
    re.I,
)
STANDING_PREFIX_RE = re.compile(r"^standing\s+rulings?\b", re.I)
PROTECTED_NAMES = ("*WORKFLOW*", "*PIPELINE*", "*RUNBOOK*", "*PLAYBOOK*")
PROBE_MIN = 3


class Refusal(Exception):
    """A reason this run will not write anything (exit 1)."""


# --------------------------------------------------------------------------------------
# Small file helpers (bytes only)
# --------------------------------------------------------------------------------------

def read_bytes(p):
    with open(str(p), "rb") as fh:
        return fh.read()


def read_back(p):
    """The archive's bytes as they are on disk now (the re-read probe reads through this)."""
    return read_bytes(p)


def _rel(path, root):
    try:
        return os.path.relpath(str(path), str(root)).replace("\\", "/")
    except ValueError:
        return ""


def find_root(start):
    """The nearest ancestor holding a .git entry (no git process is run), else start."""
    d = Path(start).resolve()
    for cand in [d] + list(d.parents):
        if (cand / ".git").exists():
            return cand
    return d


# --------------------------------------------------------------------------------------
# Block finding (pure: lines in, line spans out)
# --------------------------------------------------------------------------------------

def headings(lines, regions):
    """[(index, level, text)] of every ATX heading outside a fence or multi-line comment."""
    inside = set()
    for s, e in regions:
        inside.update(range(s, e + 1))
    out = []
    for i, ln in enumerate(lines):
        if i in inside:
            continue
        m = HEADING_RE.match(rd.uncr(ln))
        if m:
            text = CLOSING_HASHES.sub("", m.group(2) or "").strip()
            out.append((i, len(m.group(1)), text))
    return out


def last_line(lines):
    """Index of the last real line (a trailing '' after the final newline is not one)."""
    n = len(lines) - 1
    return n - 1 if n > 0 and lines[n] == "" else n


def is_divider(lines, idx, after, inside):
    """True when lines[idx] is a horizontal rule outside fences/comments (never a setext underline)."""
    if idx <= after or idx in inside:
        return False
    if not HR_RE.match(rd.uncr(lines[idx])):
        return False
    prev = lines[idx - 1]
    return idx - 1 == after or rd.blank(prev) or bool(LIST_ITEM_RE.match(rd.uncr(prev)))


def is_footer_tail(lines, start, end, inside):
    """True when the non-blank lines in lines[start..end] are a recognizable file-level
    footer/pointer block (never ordinary section prose) or begin with an explicit footer
    boundary comment (<!-- footer -->)."""
    first = start
    while first <= end and rd.blank(lines[first]):
        first += 1
    if first > end:
        return False
    if first not in inside and FOOTER_MARKER_RE.match(rd.uncr(lines[first])):
        return True
    i = first
    saw_para = False
    while i <= end:
        if rd.blank(lines[i]):
            i += 1
            continue
        p_start = i
        while i <= end and not rd.blank(lines[i]):
            if i in inside:
                return False
            i += 1
        p_end = i - 1
        para_first = rd.uncr(lines[p_start]).strip()
        para_text = "\n".join(rd.uncr(lines[m]) for m in range(p_start, p_end + 1))
        if not (TRAILING_POINTER_RE.match(para_first) and POINTER_REF_RE.search(para_text)):
            return False
        saw_para = True
    return saw_para


def siblings_close_with_divider(lines, heads, k, inside):
    """True when every earlier section at heads[k]'s level under the same parent heading (at
    least one) ends in a divider right before the next heading: the file closes each section
    with '---', so the last section's own closing '---' ends that section too."""
    level = heads[k][1]
    sibs = []
    for j in range(k - 1, -1, -1):
        if heads[j][1] < level:
            break
        if heads[j][1] == level:
            sibs.append(j)
    if not sibs:
        return False
    for j in sibs:
        start = heads[j][0]
        end = next(i for i, lv, _x in heads[j + 1:] if lv <= level)
        last = end - 1
        while last > start and rd.blank(lines[last]):
            last -= 1
        if not is_divider(lines, last, start, inside):
            return False
    return True


def trim_trailing_footer(lines, a, b, floor, inside, closed=False):
    """For the LAST section in the file (lines a..b, last sub-heading at `floor`), keep trailing
    file-level footer/pointer lines (or an explicit <!-- footer --> boundary) in the source.
    `closed` (siblings_close_with_divider) means the file's own structure closes each section
    with '---': the last divider closes this one, and whatever follows it stays, whatever its
    wording. The closed rule reads only the lowest divider: when nothing follows it, the search
    goes on upward and every divider above is judged by the wording check alone. Otherwise an
    ordinary internal divider followed by non-footer prose stays inside the section. Returns
    (c, b) for the section."""
    hr = None
    lowest = True
    for j in range(b, floor, -1):
        if is_divider(lines, j, floor, inside):
            if closed and lowest:
                lowest = False
                if any(not rd.blank(lines[m]) for m in range(j + 1, b + 1)):
                    if any(not rd.blank(lines[m]) for m in range(a + 1, j)):
                        hr = j
                    break
                continue
            if any(not rd.blank(lines[m]) for m in range(j + 1, b + 1)):
                if (any(not rd.blank(lines[m]) for m in range(a + 1, j))
                        and is_footer_tail(lines, j + 1, b, inside)):
                    hr = j
                break
    if hr is not None:
        # If a divider already precedes this section (e.g. '---' between every section), this
        # closing '---' belongs to the moved section so the previous section's '---' stays once
        # above the footer. Otherwise '---' is the footer's own divider and stays in the source.
        p = a - 1
        while p >= 0 and rd.blank(lines[p]):
            p -= 1
        prev_is_hr = p >= 0 and p not in inside and bool(HR_RE.match(rd.uncr(lines[p])))
        if prev_is_hr:
            c = hr
            new_b = hr
            while new_b + 1 <= b and rd.blank(lines[new_b + 1]):
                new_b += 1
            return c, new_b
        new_b = hr - 1
        c = new_b
        while c > a and rd.blank(lines[c]):
            c -= 1
        return c, new_b

    for j in range(b, floor, -1):
        if j not in inside and FOOTER_MARKER_RE.match(rd.uncr(lines[j])):
            if any(not rd.blank(lines[m]) for m in range(a + 1, j)):
                new_b = j - 1
                c = new_b
                while c > a and rd.blank(lines[c]):
                    c -= 1
                return c, new_b
            break

    last_nonblank = b
    while last_nonblank > floor and rd.blank(lines[last_nonblank]):
        last_nonblank -= 1
    tail_start = last_nonblank
    while tail_start > floor + 1 and not rd.blank(lines[tail_start - 1]):
        tail_start -= 1
    if (tail_start > floor + 1 and rd.blank(lines[tail_start - 1])
            and all(m not in inside for m in range(tail_start, last_nonblank + 1))
            and any(not rd.blank(lines[m]) for m in range(a + 1, tail_start - 1))):
        tail_text = "\n".join(rd.uncr(lines[m]) for m in range(tail_start, last_nonblank + 1))
        first = rd.uncr(lines[tail_start]).strip()
        if TRAILING_POINTER_RE.match(first) and POINTER_REF_RE.search(tail_text):
            new_b = tail_start - 1
            c = new_b
            while c > a and rd.blank(lines[c]):
                c -= 1
            return c, new_b

    c = b
    while c > a and rd.blank(lines[c]):
        c -= 1
    return c, b


def section_span(lines, heads, k, regions=()):
    """(a, c, b) of the section headed by heads[k]: first line, last non-blank, last line."""
    a, level, _t = heads[k]
    b = last_line(lines)
    has_next = False
    for i, lv, _x in heads[k + 1:]:
        if lv <= level:
            b = i - 1
            has_next = True
            break
    if not has_next:
        inside = {i for s, e in regions for i in range(s, e + 1)}
        floor = max([a] + [i for i, _lv, _x in heads[k + 1:]])
        closed = siblings_close_with_divider(lines, heads, k, inside)
        c, b = trim_trailing_footer(lines, a, b, floor, inside, closed)
        return a, c, b
    c = b
    while c > a and rd.blank(lines[c]):
        c -= 1
    return a, c, b


def item_span(lines, a, heads_at, end):
    """(a, c, b) of the top-level block that starts at line a."""
    is_list = bool(LIST_ITEM_RE.match(rd.uncr(lines[a])))
    c = a
    j = a + 1
    while j <= end:
        ln = rd.uncr(lines[j])
        if j in heads_at or ln.startswith("<!--") or rd.FENCE_RE.match(ln) and not ln[:1].isspace():
            break
        if rd.blank(ln):
            k = j
            while k <= end and rd.blank(lines[k]):
                k += 1
            if is_list and k <= end and k not in heads_at and rd.uncr(lines[k])[:1] in (" ", "\t"):
                j = k
                continue
            break
        if not ln[:1].isspace() and LIST_ITEM_RE.match(ln):
            break                                   # the next top-level item (or a list after a paragraph)
        c = j
        j += 1
    b = c
    while b + 1 <= end and rd.blank(lines[b + 1]):
        b += 1
    return a, c, b


def block_starts(lines, heads_at, end):
    """Line indexes where a top-level block may start: a column-0 list item, or a paragraph's
    first line (after a blank, a heading or the top of the file)."""
    out = set()
    for i in range(end + 1):
        ln = rd.uncr(lines[i])
        if rd.blank(ln) or ln[:1].isspace() or i in heads_at:
            continue
        if LIST_ITEM_RE.match(ln) or i == 0 or rd.blank(lines[i - 1]) or (i - 1) in heads_at:
            out.add(i)
    return out


def one(desc, matches):
    """The single match of a selector; zero or several is a refusal."""
    if len(matches) != 1:
        where = ", ".join("line %d" % (m[0] + 1) for m in matches[:6])
        raise Refusal("%s matches %d blocks%s; it must match exactly one"
                      % (desc, len(matches), (" (" + where + ")") if matches else ""))
    return matches[0]


def select(lines, regions, args):
    """[(desc, a, c, b)] for every selector, in the order given. Raises Refusal."""
    heads = headings(lines, regions)
    heads_at = {h[0] for h in heads}
    end = last_line(lines)
    blocks = []
    for sel in args.section or []:
        want = sel.strip()
        idx = [k for k, (i, _lv, t) in enumerate(heads)
               if t == want or rd.uncr(lines[i]).strip() == want]
        span = one("--section %r" % sel, [section_span(lines, heads, k, regions) for k in idx])
        blocks.append(("--section %r" % sel,) + span)
    starts = block_starts(lines, heads_at, end)
    for sel in args.item or []:
        hits = [i for i in sorted(starts) if rd.uncr(lines[i]).startswith(sel)]
        span = one("--item %r" % sel, [item_span(lines, i, heads_at, end) for i in hits])
        blocks.append(("--item %r" % sel,) + span)
    for rx in args.sections_matching or []:
        try:
            pat = re.compile(rx)
        except re.error as e:
            raise Refusal("--sections-matching %r is not a valid regex (%s)" % (rx, e))
        idx = [k for k, (_i, _lv, t) in enumerate(heads) if pat.search(t)]
        if not idx:
            raise Refusal("--sections-matching %r matches no heading" % rx)
        order = list(reversed(idx)) if args.newest_last else idx
        for k in sorted(order[args.keep_newest:]):
            blocks.append(("--sections-matching %r (%s)" % (rx, heads[k][2]),)
                          + section_span(lines, heads, k, regions))
    return blocks


# --------------------------------------------------------------------------------------
# The refusals that read the source as a whole
# --------------------------------------------------------------------------------------

def protected_name(name):
    up = name.upper()
    return next((p for p in PROTECTED_NAMES if fnmatch.fnmatchcase(up, p)), None)


def hold_reason(text, today):
    for m in HOLD_RE.finditer(text):
        raw = m.group(1).rstrip("-").strip()
        try:
            until = datetime.date.fromisoformat(raw[:10])
        except ValueError:
            return "a rotation-hold marker carries a date this tool cannot read (%r)" % raw
        if until >= today:
            return "the source carries a rotation-hold until %s (today is %s)" % (until, today)
    return None


def marker_pairs_in(block_text, source_text):
    """Names of machine-read marker pairs (<!-- NAME --> ... <!-- /NAME -->) in the source
    of which the block holds either half."""
    names = set()
    for m in MARKER_OPEN_RE.finditer(source_text):
        name = m.group(1)
        close = re.compile(r"<!--\s*/" + re.escape(name) + r"\s*-->")
        if close.search(source_text, m.end()):
            if m.group(0) in block_text or close.search(block_text):
                names.add(name)
    return sorted(names)


# --------------------------------------------------------------------------------------
# The probe (the same function checks the planned bytes and the bytes re-read from disk)
# --------------------------------------------------------------------------------------

def probe_strings(body):
    """At least PROBE_MIN distinctive strings from the head, middle and tail of a block."""
    rows = [ln.strip() for ln in body.split("\n") if ln.strip()]
    if len(rows) >= PROBE_MIN:
        picks = [rows[0], rows[len(rows) // 2], rows[-1]]
    else:                       # one or two lines: every line, plus three cuts of the longest
        longest = max(rows, key=len) if rows else ""
        w = max(8, min(60, len(longest) // 3))
        mid = max(0, len(longest) // 2 - w // 2)
        picks = rows + [longest[:w], longest[mid:mid + w], longest[-w:]]
    return [p[:80] for p in picks if p]


def probe(archive_raw_now, archive_raw_before, bodies):
    """Misses, as text: [] when every block and every probe string is in the archive bytes."""
    try:
        back = rd.lf(archive_raw_now.decode("utf-8"))
    except UnicodeDecodeError:
        return ["the archive is not valid UTF-8 when re-read"]
    misses = []
    for n, body in enumerate(bodies, 1):
        flat = rd.lf(body)
        if flat not in back:
            misses.append("block %d (whole block)" % n)
        strings = probe_strings(flat)
        lost = [s for s in strings if s not in back]
        if len(strings) < PROBE_MIN or lost:
            misses.append("block %d (%d of %d probe strings missing)" % (n, len(lost), len(strings)))
    if archive_raw_before is not None and not archive_raw_now.startswith(archive_raw_before.rstrip(b"\r\n")):
        misses.append("the archive's earlier bytes")
    return misses


# --------------------------------------------------------------------------------------
# Rulings (analyze-context's rulings.py decides; this compares now with the plan)
# --------------------------------------------------------------------------------------

_DEPS = []


def deps():
    """(docket_corpus, rulings), loaded once per process by rotate-docket's own loader."""
    if not _DEPS:
        _DEPS.extend(rd.load_deps())
    return _DEPS[0], _DEPS[1]


def _config_text(root, name):
    p = Path(root) / name
    if not p.is_file():
        return None
    try:
        return read_bytes(p).decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _contrast_group(rl, group):
    """Judge competing subjects together, even when the old copies lived in different files."""
    counts = Counter(t for r in group for t in rl._toks(r))
    notes = rl._old_notes(group)
    return lambda r: {t for t in rl._toks(r) if counts[t] <= 1}, notes


def _other_wt_removals(rl, proj, planned, unread=()):
    """Prior working-tree drops, or an error if the candidate set could not be read. `unread`: [(rel, text
    now)] of the source and archive being rotated when the briefing does not read them; _head_sources never
    lists such a file, so its earlier drops are HEAD's rulings that neither its copy now nor any source the
    briefing reads still holds (review ag4, B2)."""
    if not proj.git or proj.errors:
        return None, "; ".join(proj.errors) or "no Git history"
    heads, err = rl._head_sources(proj)
    if heads is None:
        return None, err
    def occurrence(r):
        return r["path"], r["line"], rl._copy_ident(r), r["fragment"]

    dropped = []
    for rel, now in unread:
        try:
            head = rl._tree_texts(proj.root, "HEAD", [rel])[rel]
        except ValueError as exc:
            return None, str(exc)
        if head is None:
            continue                    # not in HEAD: nothing there to have dropped
        rs = rl.rulings_in_text(rel, rd.lf(head), limit=rl.THRESHOLD_SUMMARY_MAX)
        still = rl.build_index(rl.rulings_in_text(rel, rd.lf(now or "")))
        present = {occurrence(r) for r in rs}
        elsewhere = [r for r in planned if occurrence(r) not in present]
        own, own_notes = _contrast_group(rl, rs)
        combined, combined_notes = _contrast_group(rl, rs + elsewhere)
        for r in rs:
            if rl.kept_as_ruling(r, still, own(r), own_notes)[0]:
                continue                # its own file still holds it
            # as below: a planned drop's shared words must not keep an earlier drop
            v, where = proj.verdict(r, own(r), own_notes)
            if v == "kept" and elsewhere:
                v, where = proj.verdict(r, combined(r), combined_notes)
            if v != "kept":
                dropped.append(dict(r, verdict=v, where=where, sha=None, head_rel=rel))
    copies = rl._blobs(proj.root, [blob for _, _, blob, _ in heads])
    overlap = Counter(occurrence(r) for r in planned)
    out = []
    for rel, kind, blob, left in heads:
        head = copies.get(blob)
        if head is None:
            return None, "could not read HEAD:%s (git cat-file)" % rel
        rs = [r for r in rl.rulings_in_text(rel, head, limit=rl.THRESHOLD_SUMMARY_MAX)
              if rl._counted(kind, r)]
        # The planned drop is still visible on disk. Its shared words must not
        # let it impersonate an earlier drop in another file. Count it once.
        present = {occurrence(r) for r in rs}
        extra = [r for r in planned if occurrence(r) not in present]
        own, own_notes = _contrast_group(rl, rs)
        combined, combined_notes = _contrast_group(rl, rs + extra)
        for r in rs:
            # Adding another decision can narrow the distinguishing words.
            # A match across files must also pass the original per-file check.
            v, where = proj.verdict(r, own(r), own_notes)
            if v == "kept" and extra:
                v, where = proj.verdict(r, combined(r), combined_notes)
            if v == "kept":
                continue
            # A source can have left the briefing while still being rotated as standing.
            # Count each shared occurrence once. Other drops in that path still compete.
            key = occurrence(r)
            if overlap[key]:
                overlap[key] -= 1
                continue
            if left and v == "lost" and (proj.root / rel).is_file():
                v, where = "left", rel
            r.update(verdict=v, where=where, sha=None, head_rel=rel)
            out.append(r)
    return out + dropped, ""


def _committed_drops(rl, proj):
    """(the committed removals rulings.py --lost reads, error): they compete for an acknowledgement here as
    they do there (review ag4, S1). None and the reason when the history could not be read."""
    committed, errs, _n, _since = rl.removed(proj, rl.DEFAULT_HISTORY, limit=rl.THRESHOLD_SUMMARY_MAX)
    return (None, "; ".join(errs)) if errs else (committed, "")


def _standing_elsewhere(proj, before):
    """The rulings standing now in a file other than the ones being rotated (`before` holds theirs): a phrase
    one of them also carries does not name the rotated ruling alone (review ag4, S2)."""
    rotated = {str(r["path"]).casefold() for r in before}
    return [c for c in proj.current() if str(c.get("path", "")).casefold() not in rotated]


def _same_standing_ruling(rl, target, other):
    """True when `other` (still standing in the source or another standing file) is a word-for-word
    copy of the same ruling as `target` (same core and trailing-note facts, SF2), never a different
    ruling that merely shares a tail."""
    return rl._ident(target) == rl._ident(other)


def _standing_amb(rl, r):
    """Format refusal notes for acknowledgements that also match a different ruling still standing
    in another file (never calling a standing sibling a 'removal')."""
    return "".join(
        ' [ack "%s" at %s:%d also matches a ruling that stands in %s: make it specific]'
        % (rl._cut(a["text"], 0, 60), a["rel"], a["line"], ", ".join(paths) or "another file")
        for a, paths in r.get("standing_ambiguous", [])
    )


def _ack_unique_in_source(rl, before, target_ruling, ack):
    """Other rulings in `before` (the source and archive being rotated, the earlier drops, and the
    rulings standing in other files) whose core text also carries `ack`'s phrase. Non-empty means
    the phrase does not uniquely quote `target_ruling` (for example, a shared tail across two
    similar sibling rulings where one stays)."""
    needle = " %s " % rl._core(ack["phrase"])
    return [o for o in before if o is not target_ruling
            and needle in (" %s " % rl._core(o["fragment"]))]


def ack_rulings(rl, root, src_path, removed_src_lines, before, lost, unread=()):
    """(still_lost, cleared, ack_notes): consult standing-file <!-- ruling-withdrawn -->
    acknowledgements through rulings.py's own Project.acks() and apply_acks(). Fails closed
    outside git, on pre-committed stale acks, on acks inside a rotated-out block, and on any
    ack that matches more than one removal -- this wrap's earlier drops (`unread`: see
    _other_wt_removals) and the committed ones --lost reads -- or matches another ruling in
    `before` or one still standing in another file."""
    if not lost:
        return [], [], []
    # Point DOCKET_CORPUS_PARENT at src_path (a file, not a directory) while Project("here")
    # resolves `root`, so docket_corpus never scans a huge parent folder such as %TEMP%.
    prev_parent = os.environ.get("DOCKET_CORPUS_PARENT")
    os.environ["DOCKET_CORPUS_PARENT"] = str(Path(src_path).resolve())
    try:
        proj = rl.Project(cwd=str(root))
    finally:
        if prev_parent is None:
            os.environ.pop("DOCKET_CORPUS_PARENT", None)
        else:
            os.environ["DOCKET_CORPUS_PARENT"] = prev_parent
    root_key = os.path.normcase(os.path.realpath(str(root)))
    if not proj.ok or os.path.normcase(os.path.realpath(str(proj.root))) != root_key:
        return lost, [], ["acknowledgement check incomplete: could not identify the project root"]
    acks = list(proj.acks())
    src_key = os.path.normcase(os.path.realpath(str(src_path)))
    removed_set = set(removed_src_lines or ())
    if removed_set and acks:
        kept_acks = []
        for a in acks:
            a_key = os.path.normcase(os.path.realpath(str(proj.root / a["rel"])))
            if a_key == src_key and (a["line"] - 1) in removed_set:
                proj.ack_notes.append(
                    'ack "%s" at %s:%d is inside a block being rotated out: it withdraws nothing'
                    % (rl._cut(a["text"], 0, 60), a["rel"], a["line"]))
            else:
                kept_acks.append(a)
        proj._acks = kept_acks
        acks = kept_acks
    if not acks:
        return lost, [], list(proj.ack_notes)
    work = [dict(r, sha=None, _rot_idx=idx) for idx, r in enumerate(lost)]
    others, err = _other_wt_removals(rl, proj, work, unread)
    if others is None:
        return lost, [], list(proj.ack_notes) + ["acknowledgement check incomplete: " + err]
    committed, err = _committed_drops(rl, proj)
    if committed is None:
        return lost, [], list(proj.ack_notes) + ["acknowledgement check incomplete: " + err]
    seen = {rl._ident(r) for r in work + others}
    others += [r for r in committed if rl._ident(r) not in seen]
    _still_all, cleared_all = rl.apply_acks(proj, work + others)
    ack_uses = {}
    for c in cleared_all:
        akey = (c["ack"]["rel"], c["ack"]["line"])
        ack_uses[akey] = ack_uses.get(akey, 0) + 1
    standing = _standing_elsewhere(proj, before)
    lost_ids = {id(x) for x in lost}
    leaving = [b for b in before if id(b) in lost_ids]
    staying_all = [b for b in before if id(b) not in lost_ids]
    cleared_by_idx = {}
    for c in cleared_all:
        if "_rot_idx" not in c:
            continue
        idx = c["_rot_idx"]
        a = c["ack"]
        akey = (a["rel"], a["line"])
        if ack_uses.get(akey, 0) > 1:
            work[idx].setdefault("ambiguous", []).append((a, ack_uses[akey]))
            continue
        rem_sibs = _ack_unique_in_source(rl, leaving + others, lost[idx], a)
        if rem_sibs:
            work[idx].setdefault("ambiguous", []).append((a, 1 + len(rem_sibs)))
            continue
        staying = [b for b in staying_all if not _same_standing_ruling(rl, lost[idx], b)]
        stand_else = [s for s in standing if not _same_standing_ruling(rl, lost[idx], s)]
        stand_sibs = _ack_unique_in_source(rl, staying + stand_else, lost[idx], a)
        if stand_sibs:
            paths = sorted({str(s.get("path") or "") for s in stand_sibs if s.get("path")})
            work[idx].setdefault("standing_ambiguous", []).append((a, paths))
            continue
        cleared_by_idx[idx] = c
    still_lost = []
    for idx, w in enumerate(work):
        w.pop("_rot_idx", None)
        if idx not in cleared_by_idx:
            still_lost.append(w)
    cleared_out = []
    for idx in sorted(cleared_by_idx):
        c = dict(cleared_by_idx[idx])
        c.pop("_rot_idx", None)
        cleared_out.append(c)
    return still_lost, cleared_out, list(proj.ack_notes)


def ruling_loss(dc, rl, root, src_path, src_text_now, src_text_new, arch_path, arch_text_now,
                arch_text_new, removed_src_lines=(), ack_info=None):
    """[ruling dict] that the source and archive count now and the planned bytes do not keep
    (and no standing-file ruling-withdrawn acknowledgement clears)."""
    cfg = rl._snapshot(dc, *[_config_text(root, n) for n in rl.CONFIG_NAMES])
    src_rel = _rel(src_path, root) or Path(src_path).name
    arch_rel = _rel(arch_path, root)
    src_read = rl.source_kind(src_rel, cfg) if not src_rel.startswith("..") else ""
    src_kind = src_read or "standing"       # a source the briefing does not read: the safe side
    arch_kind = rl.source_kind(arch_rel, cfg) if arch_rel and not arch_rel.startswith("..") else ""
    # the files the briefing does not read: their earlier drops are found by their HEAD copies (B2)
    unread = [(rel, text) for rel, read, text in ((src_rel, src_read, src_text_now),
                                                   (arch_rel, arch_kind, arch_text_now))
              if rel and not rel.startswith("..") and not read]

    def counted(rel, kind, text):
        if not kind or text is None:
            return []
        return [r for r in rl.rulings_in_text(rel, rd.lf(text)) if rl._counted(kind, r)]

    before = counted(src_rel, src_kind, src_text_now) + counted(arch_rel, arch_kind, arch_text_now)
    after = counted(src_rel, src_kind, src_text_new) + counted(arch_rel, arch_kind, arch_text_new)
    idx = rl.build_index(after)
    # The index searches both files, so compare the old decisions across both
    # files too. Otherwise a similar archive sibling can vouch for a source drop.
    combined, notes = _contrast_group(rl, before)
    cache = {}
    local = {}
    for rel, text in ((src_rel, src_text_now), (arch_rel, arch_text_now)):
        if rel and text is not None:
            body = rd.lf(text)
            local[rel.casefold()] = (rl._contrast_fn(rel, body, cache, rel),
                                     rl._notes_fn(rel, body, cache, rel))
    lost = []
    for r in before:
        own, own_notes = local[str(r["path"]).casefold()]
        if not (rl.kept_as_ruling(r, idx, lambda: own(r), own_notes)[0]
                and rl.kept_as_ruling(r, idx, combined(r), notes)[0]):
            lost.append(r)
    if lost:
        lost, cleared, notes = ack_rulings(rl, root, src_path, removed_src_lines, before, lost, unread)
        if ack_info is not None:
            ack_info["cleared"] = cleared
            ack_info["notes"] = notes
    return lost, (src_kind, arch_kind or "not read")


def standing_heading(text):
    """The '## Standing rulings ...' heading line for --standing TEXT ('' when empty)."""
    body = re.sub(r"^#{1,6}(?:[ \t]+|$)", "", text.strip()).strip()
    if not body:
        return ""
    if STANDING_PREFIX_RE.match(body):
        return "## " + body
    if body.startswith("("):
        return "## Standing rulings " + body
    return "## Standing rulings %s %s" % (rd.DASH, body)


def standing_rulings_missing(dc, rl, root, src_path, src_text_now, blocks, arch_path, arch_text,
                             heading, heading_line):
    """(missing, heading_ok, arch_kind): rulings in `blocks` of `src_text_now` not found as
    standing rulings under `heading` (1-based `heading_line`) in `arch_text`."""
    cfg = rl._snapshot(dc, *[_config_text(root, n) for n in rl.CONFIG_NAMES])
    src_rel = _rel(src_path, root) or Path(src_path).name
    arch_rel = _rel(arch_path, root)
    src_kind = rl.source_kind(src_rel, cfg) if not src_rel.startswith("..") else ""
    src_kind = src_kind or "standing"
    arch_kind = rl.source_kind(arch_rel, cfg) if arch_rel and not arch_rel.startswith("..") else ""

    moved_lines = set()
    for _d, a, c, _b in blocks:
        moved_lines.update(range(a + 1, c + 2))
    src_lf = rd.lf(src_text_now)
    moved = [r for r in rl.rulings_in_text(src_rel, src_lf)
             if rl._counted(src_kind, r)
             and any(ln in moved_lines for ln in (r.get("lines") or [r["line"]]))]

    arch_lf = rd.lf(arch_text)
    arch_lines = arch_lf.split("\n")
    m_h = HEADING_RE.match(heading)
    h_text = CLOSING_HASHES.sub("", m_h.group(2) or "").strip() if m_h else ""
    heading_stands = bool(m_h and rl._heading_rules(h_text)
                          and rl.STANDING_SECTION_RE.search(rl._plain(h_text)))
    heading_ok = (heading_stands and 1 <= heading_line <= len(arch_lines)
                  and arch_lines[heading_line - 1] == heading)
    if not heading_ok or arch_kind not in ("archive", "standing"):
        return moved, heading_ok, (arch_kind or "not read")

    def sec_line(r):
        sk = r.get("section_key") or ""
        tail = sk.rsplit(":", 1)[1] if ":" in sk else ""
        return int(tail) if tail.isdigit() else 0

    under = [r for r in rl.rulings_in_text(arch_rel, arch_lf)
             if r["line"] > heading_line and r["standing_section"]
             and sec_line(r) >= heading_line]
    idx = rl.build_index(under)
    ccache = {}
    of = rl._contrast_fn(src_rel, src_lf, ccache, src_rel)
    nof = rl._notes_fn(src_rel, src_lf, ccache, src_rel)
    missing = []
    for r in moved:
        contrast = (lambda r=r, of=of: of(r))
        if not rl.kept_as_ruling(r, idx, contrast, nof)[0]:
            missing.append(r)
    return missing, heading_ok, arch_kind


# --------------------------------------------------------------------------------------
# Planning (pure: bytes in, planned bytes and checks out; nothing touches disk)
# --------------------------------------------------------------------------------------

def render(lines, bom):
    return rd.encode("\n".join(lines), bom)


def keep_eof_terminator(text, lines, removed, new_lines):
    """new_lines, ending with a '' when a moved block took the last line of a file with no final
    newline. The retained line that now ends the file keeps the terminator it had ("Stay.\\r\\n"
    stays "Stay.\\r\\n", "Stay.\\n" stays "Stay.\\n"); stripping its CR instead left a CRLF source
    one CR short and the CR check refused the rotation."""
    if not text.endswith("\n") and (len(lines) - 1) in removed and new_lines:
        return new_lines + [""]
    return new_lines


def plan(args, src_path, arch_path, src_raw, arch_raw, today, date_text):
    name = Path(src_path).name
    bad = protected_name(name)
    if bad:
        raise Refusal("%s matches %s: a workflow, pipeline, runbook or playbook is not rotated"
                      % (name, bad))
    text, bom = rd.decode(src_raw, name)
    held = hold_reason(text, today)
    if held:
        raise Refusal(held)
    lines = text.split("\n")
    regions = rd.block_regions(lines)
    blocks = select(lines, regions, args)
    reasons = []
    for desc, a, c, b in blocks:
        if rd.crosses_block(regions, a, c):
            reasons.append("%s (lines %d-%d): a code fence or multi-line HTML comment crosses "
                           "it or holds it" % (desc, a + 1, c + 1))
        body = "\n".join(rd.uncr(x) for x in lines[a:c + 1])
        pairs = marker_pairs_in(body, rd.lf(text))
        if pairs:
            reasons.append("%s (lines %d-%d): holds a machine-read marker pair (%s)"
                           % (desc, a + 1, c + 1, ", ".join(pairs)))
    srt = sorted(blocks, key=lambda x: x[1])
    for x, y in zip(srt, srt[1:]):
        if y[1] <= x[2]:
            reasons.append("%s and %s overlap (lines %d-%d and %d-%d)"
                           % (x[0], y[0], x[1] + 1, x[2] + 1, y[1] + 1, y[2] + 1))
    if reasons:
        raise Refusal("; ".join(reasons))
    if not blocks:
        return {"blocks": []}

    # The new source: drop each block; the pointer stands once where the first one stood.
    drop = {}
    for n, (desc, a, c, b) in enumerate(srt):
        tail_blank = a == 0 or rd.blank(lines[a - 1])
        hi = b if (tail_blank and not (n == 0 and args.pointer)) else c
        drop[a] = hi
    new_lines, i, removed = [], 0, set()
    first_a = srt[0][1]
    while i < len(lines):
        if i in drop:
            if i == first_a and args.pointer:
                cr = "\r" if lines[i].endswith("\r") else ""
                new_lines.append(args.pointer + cr)
            removed.update(range(i, drop[i] + 1))
            i = drop[i] + 1
            continue
        new_lines.append(lines[i])
        i += 1
    new_lines = keep_eof_terminator(text, lines, removed, new_lines)
    new_src_raw = render(new_lines, bom)

    # The archive text.
    src_eol = rd.eol_of(text)
    if arch_raw is not None:
        a_text, a_bom = rd.decode(arch_raw, Path(arch_path).name)
        dest_eol = rd.eol_of(a_text, src_eol)
    else:
        a_text, a_bom, dest_eol = "", False, src_eol
    bodies, changes, unresolved = [], [], []
    for desc, a, c, b in srt:
        body = "\n".join(rd.uncr(x) for x in lines[a:c + 1])
        body, ch, un = rd.rewrite_links(body, Path(src_path).parent, Path(arch_path).parent)
        bodies.append(body)
        changes += ch
        unresolved += un
    standing = getattr(args, "standing", None) is not None
    if standing:
        heading = standing_heading(args.standing)
    else:
        heading = "## Rotated %s %s %d block%s from %s" % (date_text, rd.DASH, len(srt),
                                                        "" if len(srt) == 1 else "s", name)
    chunks = []
    for body in bodies:
        chunks += [body, ""]
    if arch_raw is None:
        back = os.path.relpath(str(src_path), str(Path(arch_path).parent)).replace("\\", "/")
        back = "<%s>" % back if " " in back else back
        block = ["# Rotated prose %s %s" % (rd.DASH, name), "",
                 "Blocks moved verbatim out of [`%s`](%s) by update-context's `rotate-handoff.py` "
                 "(relative links re-pointed for this directory)." % (name, back), "",
                 heading, ""] + chunks
        heading_line = 5
        new_a_text = dest_eol.join("\n".join(block).split("\n"))
    else:
        prefix = a_text
        if prefix and not prefix.endswith("\n"):
            prefix += dest_eol
        heading_line = prefix.count("\n") + 2
        new_a_text = prefix + dest_eol.join("\n".join(["", heading, ""] + chunks).split("\n"))
    new_arch_raw = rd.encode(new_a_text, a_bom)

    return {"blocks": srt, "lines": lines, "text": text, "new_lines": new_lines,
            "removed": removed, "new_src_raw": new_src_raw, "new_arch_raw": new_arch_raw,
            "bodies": bodies, "changes": changes, "unresolved": unresolved,
            "src_raw": src_raw, "arch_raw": arch_raw, "a_text": a_text, "new_a_text": new_a_text,
            "dest_eol": dest_eol, "src_eol": src_eol,
            "heading": heading, "heading_line": heading_line, "standing": standing}


def checks(pl, args):
    """[(label, ok)] over the planned bytes, before anything is written."""
    out = []
    lines, new_lines, removed = pl["lines"], pl["new_lines"], pl["removed"]
    kept_old = [ln for i, ln in enumerate(lines) if i not in removed]
    kept_new = list(new_lines)
    last_cut = not pl["text"].endswith("\n") and (len(lines) - 1) in removed
    if last_cut and kept_new and kept_new[-1] == "":
        kept_new = kept_new[:-1]        # the '' that carries the last retained line's terminator
    if args.pointer:
        first = pl["blocks"][0][1]
        at = sum(1 for i in range(first) if i not in removed)
        kept_new = kept_new[:at] + kept_new[at + 1:]
    same = kept_old == kept_new
    out.append(("every source line outside a moved block keeps its exact bytes, in order", same))
    cr_old = pl["src_raw"].count(b"\r")
    cr_gone = sum(lines[i].count("\r") for i in removed)
    cr_ptr = 1 if args.pointer and lines[pl["blocks"][0][1]].endswith("\r") else 0
    out.append(("the source's CR bytes change only by the moved lines' own (%d -> %d)"
                % (cr_old, pl["new_src_raw"].count(b"\r")),
                pl["new_src_raw"].count(b"\r") == cr_old - cr_gone + cr_ptr))
    src_lf = rd.lf(pl["text"])
    new_lf = rd.lf(pl["new_src_raw"].decode("utf-8", errors="replace"))
    bodies_src = ["\n".join(rd.uncr(x) for x in lines[a:c + 1]) for _d, a, c, _b in pl["blocks"]]
    out.append(("no moved block is left in the source",
                all(new_lf.count(b) == src_lf.count(b) - bodies_src.count(b) for b in bodies_src)))
    misses = probe(pl["new_arch_raw"], pl["arch_raw"], pl["bodies"])
    out.append(("every block is in the planned archive (whole, and %d probe strings each)%s"
                % (PROBE_MIN, (": missing " + "; ".join(misses)) if misses else ""), not misses))
    want_eol = pl["dest_eol"]
    added = pl["new_a_text"][len(pl["a_text"]):]
    eol_ok = (added.count("\r\n") == added.count("\n")) if want_eol == "\r\n" else ("\r\n" not in added)
    out.append(("the appended archive text uses one line ending (%s)"
                % ("CRLF" if want_eol == "\r\n" else "LF"), eol_ok))
    return out


# --------------------------------------------------------------------------------------
# Writing (the contract's order)
# --------------------------------------------------------------------------------------

def apply(pl, src_path, arch_path):
    """(ok, message). The source is written only after the archive re-read holds every block."""
    src_path, arch_path = Path(src_path), Path(arch_path)

    def arch_now():
        return read_bytes(arch_path) if arch_path.exists() else None

    if read_bytes(src_path) != pl["src_raw"]:
        return False, "the source changed on disk after it was read (another session?); nothing written"
    if arch_now() != pl["arch_raw"]:
        return False, "the archive changed on disk after it was read (another session?); nothing written"
    try:
        arch_path.parent.mkdir(parents=True, exist_ok=True)
        rd.atomic_write_bytes(arch_path, pl["new_arch_raw"])
    except OSError as e:
        return False, "could not write the archive (%s); the source is untouched" % e
    try:
        back = read_back(arch_path)
    except OSError as e:
        back, misses = b"", ["the archive could not be re-read (%s)" % e]
    else:
        misses = probe(back, pl["arch_raw"], pl["bodies"])
        if pl.get("standing"):
            try:
                back_text, _bom = rd.decode(back, arch_path.name)
            except rd.EnvError:
                pass
            else:
                dc, rl = deps()
                root = find_root(src_path.parent)
                missing, heading_ok, arch_kind = standing_rulings_missing(
                    dc, rl, root, src_path, pl["text"], pl["blocks"],
                    arch_path, back_text, pl["heading"], pl["heading_line"])
                if not heading_ok:
                    misses.append("the standing heading %r in the re-read archive" % pl["heading"])
                elif arch_kind not in ("archive", "standing"):
                    misses.append("an archive path the ruling-loss reader reads (%s)" % arch_kind)
                if missing:
                    misses.append("%d standing ruling(s) under %r (%s)" % (
                        len(missing), pl["heading"],
                        "; ".join('"%s"' % r["summary"] for r in missing[:3])))
    if misses:
        note = "the archive may hold an appended copy -- check %s" % arch_path
        try:
            if arch_now() == pl["new_arch_raw"]:
                rd.restore(arch_path, pl["arch_raw"])
                note = ("the archive may hold an appended copy: it was put back to its earlier "
                        "bytes, check %s" % arch_path)
        except OSError:
            pass
        return False, ("the archive re-read from disk is missing %s; the SOURCE IS UNTOUCHED; %s"
                       % ("; ".join(misses), note))
    if read_bytes(src_path) != pl["src_raw"]:
        return False, ("the source changed while the archive was written (another session?); "
                       "the source is untouched and the archive may hold an appended copy -- check %s"
                       % arch_path)
    try:
        rd.atomic_write_bytes(src_path, pl["new_src_raw"])
    except OSError as e:
        return False, ("could not write the source (%s); it is untouched and the archive holds "
                       "the appended copy -- check %s" % (e, arch_path))
    if read_bytes(src_path) != pl["new_src_raw"]:
        return False, "the source re-read does not match what was written -- check %s" % src_path
    return True, "appended %d block(s) to %s and rewrote %s" % (len(pl["blocks"]), arch_path.name,
                                                                 src_path.name)


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------

def utf8_console():
    """Run once by the entry point, before anything prints: a cp1252 console would otherwise
    crash on the first non-ASCII byte. Defined above every print so the console-encoding lint
    sees it first in source order; an in-process caller of main() keeps its own streams."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def suggested_pointer(pl, src_path, arch_path):
    rel = os.path.relpath(str(arch_path), str(Path(src_path).parent)).replace("\\", "/")
    return "%d block(s) rotated %s %s [%s](%s)." % (len(pl["blocks"]), pl.get("date", ""),
                                                   rd.ARROW, Path(arch_path).name,
                                                   "<%s>" % rel if " " in rel else rel)


def run(args):
    src_path = Path(args.source).resolve()
    arch_path = Path(args.archive).resolve()
    if not src_path.is_file():
        print("could not rotate: no source file %s" % src_path, file=sys.stderr)
        return 2
    if os.path.normcase(str(src_path)) == os.path.normcase(str(arch_path)):
        print("could not rotate: --source and --archive are the same file", file=sys.stderr)
        return 2
    if not (args.section or args.item or args.sections_matching):
        print("could not rotate: give at least one --section, --item or --sections-matching",
              file=sys.stderr)
        return 2
    if args.sections_matching and args.keep_newest is None:
        print("could not rotate: --sections-matching needs --keep-newest N", file=sys.stderr)
        return 2
    if args.keep_newest is not None and args.keep_newest < 0:
        print("could not rotate: --keep-newest must be 0 or more", file=sys.stderr)
        return 2
    if args.standing is not None:
        if "\n" in args.standing or "\r" in args.standing or not standing_heading(args.standing):
            print("could not rotate: --standing must be a single non-empty line of heading text",
                  file=sys.stderr)
            return 2
    try:
        today = datetime.date.fromisoformat(args.date) if args.date else datetime.date.today()
    except ValueError:
        print("could not rotate: --date must be YYYY-MM-DD", file=sys.stderr)
        return 2
    src_raw = read_bytes(src_path)
    arch_raw = read_bytes(arch_path) if arch_path.exists() else None
    print("source:  %s" % src_path)
    print("archive: %s%s" % (arch_path, "" if arch_raw is not None else " (new file)"))
    try:
        pl = plan(args, src_path, arch_path, src_raw, arch_raw, today, today.isoformat())
    except Refusal as e:
        print("REFUSED: %s. Nothing was written." % e)
        return 1
    if not pl["blocks"]:
        print("nothing to rotate (every --sections-matching selector has %d or fewer matches). "
              "Nothing was written." % args.keep_newest)
        return 0
    pl["date"] = today.isoformat()
    for n, (desc, a, c, _b) in enumerate(pl["blocks"], 1):
        first = rd.uncr(pl["lines"][a]).strip()
        print("block %d: %s -- lines %d-%d, %d bytes: %s" % (
            n, desc, a + 1, c + 1, len(pl["bodies"][n - 1].encode("utf-8")),
            first if len(first) <= 90 else first[:87] + "..."))
    for o, nw in pl["changes"]:
        print("link re-pointed for the archive: %s -> %s" % (o, nw))
    for u in sorted(set(pl["unresolved"])):
        print("link resolves nowhere (left as is): %s" % u)

    dc, rl = deps()
    root = find_root(src_path.parent)
    ack_info = {}
    lost, kinds = ruling_loss(
        dc, rl, root, src_path, pl["text"], pl["new_src_raw"].decode("utf-8", errors="replace"),
        arch_path, pl["a_text"] if arch_raw is not None else None, pl["new_a_text"],
        removed_src_lines=pl["removed"], ack_info=ack_info)
    results = checks(pl, args)
    results.append(("no standing ruling disappears (source read as %s, archive as %s)" % kinds,
                    not lost))
    standing_missing, arch_kind = [], kinds[1]
    if pl.get("standing"):
        standing_missing, heading_ok, arch_kind = standing_rulings_missing(
            dc, rl, root, src_path, pl["text"], pl["blocks"],
            arch_path, pl["new_a_text"], pl["heading"], pl["heading_line"])
        standing_ok = heading_ok and arch_kind in ("archive", "standing") and not standing_missing
        results.append((
            "every moved ruling stands under %r in the archive (archive read as %s)"
            % (pl["heading"], arch_kind), standing_ok))
    for label, ok in results:
        print("%s %s" % ("PASS" if ok else "FAIL", label))
    if pl.get("standing") and arch_kind not in ("archive", "standing"):
        print("NOTE: rulings.py reads standing archive sections only in "
              "archive/{roadmap,docket,handoff}*.md (or files declared in rulings-sources.json / "
              "docket-corpus.json); %s is not read there."
              % (_rel(arch_path, root) or arch_path.name))
    if ack_info.get("cleared"):
        print(rl._acked_line(ack_info["cleared"]))
    for note in ack_info.get("notes", ()):
        print("(%s)" % note)
    for r in lost:
        print('RULING WOULD LEAVE (%s line %d): "%s"%s'
              % (r["path"], r["line"], r["summary"], rl._amb(r) + _standing_amb(rl, r)))
    for r in standing_missing:
        print('STANDING RULING MISSING UNDER HEADING (%s line %d): "%s"'
              % (r["path"], r["line"], r["summary"]))
    if not all(ok for _l, ok in results):
        print("REFUSED: a check failed. Nothing was written.")
        return 1
    if not args.pointer:
        print("suggested pointer: %s" % suggested_pointer(pl, src_path, arch_path))
    if not args.apply:
        print("DRY RUN: nothing written (add --apply to write).")
        return 0
    ok, msg = apply(pl, src_path, arch_path)
    print(("DONE: " if ok else "STOPPED: ") + msg)
    return 0 if ok else 1


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", help="the document to rotate out of (required)")
    ap.add_argument("--archive", help="the archive file to append to (required)")
    ap.add_argument("--section", action="append", help="exact heading text of a section to move")
    ap.add_argument("--item", action="append", help="literal start of one top-level block to move")
    ap.add_argument("--sections-matching", action="append", metavar="REGEX",
                    help="move every matching section except the newest --keep-newest")
    ap.add_argument("--keep-newest", type=int, help="how many matching sections stay")
    ap.add_argument("--newest-last", action="store_true",
                    help="the newest sections are the LAST in the file (default: the first)")
    ap.add_argument("--pointer", help="one sentence left where the first moved block stood")
    ap.add_argument("--standing", metavar="TEXT",
                    help="append under a '## Standing rulings ...' heading so moved rulings stay "
                         "standing in the archive (checked on the re-read archive)")
    ap.add_argument("--date", help="YYYY-MM-DD for the archive heading and the hold check "
                                   "(default: today)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="write (default is a dry run)")
    g.add_argument("--selftest", action="store_true", help="run the built-in check")
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.source or not args.archive:
        ap.print_usage(sys.stderr)
        print("rotate-handoff: --source and --archive are required", file=sys.stderr)
        return 2
    try:
        return run(args)
    except rd.EnvError as e:
        print(str(e), file=sys.stderr)
        return 2


# --------------------------------------------------------------------------------------
# Selftest: a small end-to-end check in a temp directory (the full suite is
# tests/test-rotate-handoff.py in the repository that ships this tool).
# --------------------------------------------------------------------------------------

def selftest():
    passed = failed = 0

    def expect(cond, name):
        nonlocal passed, failed
        print("%s %s" % ("PASS" if cond else "FAIL", name))
        passed, failed = passed + bool(cond), failed + (not cond)

    def call(argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(argv)
        return rc, buf.getvalue()

    tmp = Path(tempfile.mkdtemp(prefix="rotate-handoff-selftest-"))
    try:
        src, arch = tmp / "HANDOFF.md", tmp / "archive" / "HANDOFF-history.md"
        doc = ("# Handoff\r\n\r\n## Current\r\n\r\nLive work.\r\n\r\n"
               "## Session 2026-01-02\r\n\r\nFinished: the export path, verified 3/3.\r\n"
               "- detail one\r\n- detail two\r\n\r\n## Notes\r\n\r\n- keep me\r\n")
        with open(str(src), "wb") as fh:
            fh.write(doc.encode("utf-8"))
        base = ["--source", str(src), "--archive", str(arch), "--section", "Session 2026-01-02"]
        rc, out = call(base)
        expect(rc == 0 and "DRY RUN" in out and not arch.exists() and read_bytes(src) == doc.encode(),
               "a dry run exits 0 and writes nothing")
        rc, out = call(base + ["--apply"])
        got_a = read_bytes(arch) if arch.exists() else b""
        got_s = read_bytes(src)
        expect(rc == 0 and b"Finished: the export path, verified 3/3.\r\n- detail one\r\n- detail two"
               in got_a, "--apply appends the section verbatim (CRLF kept) to a new archive")
        expect(b"Session 2026-01-02" not in got_s and got_s.count(b"\r") == got_s.count(b"\n")
               and b"- keep me\r\n" in got_s, "the source loses the section and stays CRLF")
        rc, out = call(base + ["--apply"])
        expect(rc == 1 and "matches 0 blocks" in out and read_bytes(src) == got_s
               and read_bytes(arch) == got_a, "a second identical --apply refuses and changes nothing")
        rc, out = call(["--source", str(src), "--archive", str(arch), "--item", "- detail"])
        expect(rc == 1 and "REFUSED" in out, "an item selector that matches nothing refuses")
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)
    print("\n%d passed, %d failed" % (passed, failed))
    print("selftest: %s" % ("ALL GREEN" if not failed else "FAILED"))
    return 0 if not failed else 1


if __name__ == "__main__":
    utf8_console()
    sys.exit(main())
