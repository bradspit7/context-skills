#!/usr/bin/env python3
"""rotate-docket -- move CLOSED docket rows into a dated archive, leaving a one-line stub, and
old history out of OPEN rows, leaving a pointer.

It ships with update-context, whose Step 5 rotation contract it implements, so a wrap in
ANY project can run it. (It used to live only in the repo that built it, where no other
project's wrap could reach it; a hand-rolled substitute then cut 11 of 12 stubs inside a
bold span.)

    python ~/.claude/skills/update-context/scripts/rotate-docket.py              dry run
    python ~/.claude/skills/update-context/scripts/rotate-docket.py --apply      write
    ... --docket continuation/memory/roadmap.md    when a project has several docket files
    ... --row '#275' --from '<text>' --until '<text>' --summary-file <file>    one open row's span
    ... --row '#275' --from '<text>' --until-end --summary-file <file>         to the row's end
    ... --open-history [--row '#275'] [--keep 2]   older dated updates of open rows
    ... --selftest

AN OPEN ROW'S HISTORY (two modes; everything else below is the closed-row mode)
    Both move text out of a row that stays open, to <docket dir>/archive/<docket stem>-history-
    <YYYY-MM>.md (or --archive), under a '## Moved <date>' heading that names the row. Both are
    dry runs that print the text, its bytes and the destination; --apply writes, in the order
    given under HOW IT WRITES. The row keeps its id and state, every other line of the docket
    keeps its bytes, and the row gets ONE '[older history ...]' pointer to that archive (none when
    it already holds one). The pointer is not a stub and the archive gets no row id, so the row
    still rotates when it closes.

    --row ... --summary-file moves the span from the --from text up to the --until text (or
    through the end of the row with --until-end). Each named text must be in the row exactly once.
    --until is exclusive: the natural end of a span is the start of the next text the row keeps;
    --until-end takes the span to the row's end instead (for rows that prepend new updates at the
    top so the oldest text sits last). When --until opens a list item or a marked line, the span ends at
    the end of the line before it, so that item keeps its list mark. The summary file holds the one
    line that takes the span's place. It refuses (exit 1, nothing written): a text found twice or
    not at all, --until before --from, a row id that is missing, on two rows, closed, a stub or of
    unclear state, a row whose shape --open-history would leave alone, a span that would take the
    row's id, marker or state, or cut inside open bold, code, a link, a parenthesis, an HTML
    comment or '_' / '__' emphasis (an underscore inside a word is text), and a span that touches a
    standing ruling or decision (the two-half screen below; the message names the line).

    WHAT A RULING OR A DECISION REACHES, in both modes: the whole sentence that carries it, however
    long, so a span of a part of it, or of an exception at its end, is refused like the whole. A
    sentence ends at a '.', '!' or '?' with a space after it, never at a ';' or ':', and not inside
    a parenthesis, bracket, quotation, code span or emphasis, after an abbreviation, an initial or
    a part's number ('1.'), before a lower-case word, a numbered part, an opening quotation or
    parenthesis, or before a sentence that limits it ('Except ...', 'Unless ...', 'But ...', 'Only
    ...', 'Not ...'). A list item or a blank line ends it too, and then a line that ends with ':'
    carries the items under it, at any depth. Every doubt makes the reach longer. A sentence, or an
    item of a list, BESIDE the one that carries it is free to move.

    --open-history reads a row's dated updates and moves the older ones, over one open row or
    every open row of the docket. An update opens with a bold lead that starts with its date:
    '**2026-11-18 (PC): ...', '**UPDATE 2026-11-18 ...' or '**Session 108 (2026-11-18): ...', at
    the start of a line or list item, or after a sentence end or a status glyph on the row's first
    line. The newest --keep (default 2) stay. The dates must run one way; newest first and newest
    last both read. These updates stay too, and the report says why: one that touches a standing
    ruling or decision; one that says anywhere that it is open; one that is the row's own head; one
    an earlier pointer sits inside of; and the last one on a row's first line: updates are prepended
    there, so the row's own text follows the oldest, and nothing marks where.

    An update SAYS IT IS OPEN, before its bold lead, in it or after it, with a status glyph that
    docket_corpus.py (or the project's docket-corpus.json) does not read as closed, a colour tag, one
    of docket_corpus.py's open words in capitals (OPEN, NEW, PARTIAL, BLOCKED, DEFERRED, PARKED,
    PENDING, TODO, HOLD, ACTIVE ...) or in any case before a colon ('Open: ...'), or, as whole words
    in any case, 'still open', 'pending', 'waiting', 'todo', 'blocked', 'unfinished' or 'not yet'.
    Narrative holds some of these too, and that is the cheap error: an update kept for one is seen
    in the docket and named in the report with the word, while unfinished work that moved is silent.
    A row is all or nothing. It is left alone, and reported, when a fence, HTML comment or table is
    in it, markdown does not end it cleanly, its lines end in two ways, its id is on two rows, a
    dated bold may or may not open an update, its dated items sit at different list levels, its
    dates run in no one order, another marked item sits inside an update, markdown is open where
    the text would be cut, or the result would not read as the same docket and archive rows.

WHICH ROWS MOVE
    A row moves when it is CLOSED, is not already a stub, has no copy in any archive file
    of the project, carries no standing ruling, and is longer than the stub that would
    replace it. Rows, their exact line spans and their state come from analyze-context's
    docket_corpus.py -- the parse the session-start briefing uses -- so '- **G#N**' rows
    and bare '#N' rows (bold closed after the id, or running on past it) are read the way
    the briefing reads them, and a row ENDS at the next row, heading, rule or top-level
    list item. That last rule matters: a column-0 '- **Hygiene ...**' note under a closed
    row is its own item, not the row's body, and moving it would archive live work.

WHAT NEVER MOVES
    Open and unknown rows (a no-entry glyph reads 'unknown' unless the project maps it in
    its docket-corpus.json); stubs; rows already in an archive; a row under --min-bytes
    (default 600, the floor a measured condensation of closed rows used: below it a stub
    saves too little to be worth the extra hop); a row already shorter than its own stub;
    a row whose lines a code fence or multi-line HTML comment crosses, or that sits inside
    one (the shared parser reads neither, so a '# comment' in a fence looks to it like a
    heading); a row markdown does not end cleanly -- after the head, a column-0 line that
    follows a blank line, opens an HTML block, a table or a fence, or a line directly below
    the row that markdown would join to it (a quote or list continuation, a setext
    underline) -- which is reported, never guessed at; a closed row with an open line in
    its body (a sub-bullet that reopened it); and a row that carries a standing decision.
    That last screen has two halves. analyze-context's rulings.py decides what a RULING
    is, read over the WHOLE file as the briefing reads it (a 'Ruled out' section heading
    makes the rows under it rulings), so every row the briefing's RULED OUT section or the
    wrap's ruling-loss check would count stays live. A wider net then keeps any closed row
    that still says what must or must not happen: 'do not re-<verb>', an owner who
    ratified, ruled, decided, said, asked for, declined or rejected something, a
    'Decision:' or 'decided', an ADOPTED / RATIFIED / POLICY / RULE / LOCKED / NEVER /
    MUST NOT / DO NOT in capitals, 'must not be reverted', or a thing that 'stays' live or
    thin. Keeping a row live is the observable, cheap error; archiving a live decision is
    the silent, expensive one. Lower-case 'never' and 'do not' are NOT in the net:
    narrative uses them constantly, and they held back 11 of 13 candidates in one docket.

WHERE CLOSED ROWS GO
    <docket dir>/archive/<docket stem>-closed-<YYYY-MM>.md, or --archive. A new file gets a
    short header. An existing one is APPENDED to under a '## Rotated <date>' heading, and
    its earlier bytes are never rewritten (an open row's history archive works the same way).
    Relative links inside moved text are re-pointed for the archive's directory, but only a
    link that fails there and resolves from the docket (G#614); a link that resolves nowhere
    is left alone and reported.

STUBS
    A stub keeps the row's id, its marker and the start of its head, then a pointer in the
    docket's OWN existing stub style ('[full row -> X]', an arrow and a bold link, or an
    arrow and '[archive](X)'), so every reference to the id still resolves in the docket.
    The head is cut only where no bracket, parenthesis, code span, italic or HTML comment
    is open; an open bold is closed. It prefers the end of the second bold pair (a short
    head claim), then a sentence end, then a word end.

HOW IT WRITES (the Step 5 contract, in order; any miss stops the run)
    1. every check below runs in memory, and nothing is written if one fails;
    2. the archive is written (temp file, read back, then replace);
    3. the archive is RE-READ from disk and every moved text is looked for in it;
    4. only then is the docket written, re-read and re-parsed: the same rows, ids and
       states in the same order (a stub is still its row).
    Each file is compared with the bytes the plan was made from immediately before it is
    replaced; a change by another session, a failed write or a miss in 3 or 4 stops the
    run with the files as they were. A rollback only puts back bytes this run wrote: if
    another session wrote in between, nothing is overwritten and the report says to check.

LINE ENDINGS
    Bytes are read and written exactly: an LF docket stays LF, a CRLF docket stays CRLF,
    and no line outside a moved row changes. Moved rows take the archive's line ending (an
    appended CRLF archive stays CRLF); the identity check compares text with the CR before
    each LF dropped on both sides, and the report says when rows were converted.

EXIT STATUS
    0 dry run or write done (including 'nothing to rotate'); 1 a check failed or a row or text
    was refused and nothing was written, or a write was rolled back; 2 a usage or environment
    problem (no docket, several dockets and no --docket, a UTF-16 or non-UTF-8 file,
    analyze-context missing, one mode's flag beside another mode's, an unusable summary file).
"""
from __future__ import annotations

import argparse
import bisect
import contextlib
import datetime
import functools
import io
import os
import re
import subprocess
import sys
import tempfile
import types
import unicodedata
from collections import Counter
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
# The sibling skill, found the way session-evidence.sh finds it: installs keep skills side
# by side, so this path holds in the live tree, the committed mirror and the public copy.
SIBLING = HERE.parent.parent / "analyze-context" / "scripts"

ARROW, ELLIPSIS, DASH = "→", "…", "—"
BUDGET = 220        # a stub head aims to end at or before this many characters
HARD_MAX = 400      # and never runs past this one when no earlier point is clean
PAIR2_MAX = 280     # the second bold pair's end is preferred only when it closes this early
PAREN_MAX = 900     # max closing position when stepping past an early outcome parenthetical
BARE_LEAD_STOP_RE = re.compile(r"[:\u2014\u2013]\s*\S|\)")

MIN_BYTES = 600     # a closed row smaller than this stays live (see WHAT NEVER MOVES)

# The wider standing-decision net (see WHAT NEVER MOVES). Recall-oriented on purpose.
DECISION_RES = (
    re.compile(r"\b(?:do|does)\s*(?:n[o']t|not)\s+re-?[a-z]", re.I),
    re.compile(r"\bowner\b[^.\n]{0,60}?\b(?:ratif\w*|rul(?:ed|ing)\w*|decid\w*|decision|"
               r"approv\w*|chose|sign(?:ed)?[- ]?off|said|says|asked|wants|declin\w*|"
               r"reject\w*|veto\w*)", re.I),
    re.compile(r"\b(?:per the owner|decision\s*[(:]|decided)\b", re.I),
    re.compile(r"\b(?:ADOPTED|RATIFIED|STANDING|STANDS|POLICY|REQUIRED|REQUIRES|REQUIRE|RULE|"
               r"RULES|LOCKED|BANNED|FORBIDDEN|NEVER|MUST NOT|MUST NEVER|DO NOT|DON'T)\b"),
    re.compile(r"\b(?:stays?|remains?)\s+(?:live|thin|open|off|out|as is|in place)\b", re.I),
    re.compile(r"\bmust (?:not|never) be (?:reverted|removed|lowered|raised|changed|re-?[a-z]+)",
               re.I),
)
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^#{1,6}(?:\s|$)")
SETEXT_RE = re.compile(r"^ {0,3}(?:=+|-+)\s*$")

ID_GRAMMARS = {"central-g", "hash-bullet", "hash-para", "numbered", "alpha-bullet"}
LIST_HEAD = re.compile(r"^(?:> ?)?(?:[-*+] |\d+\. )")
MIN_KEEP_RE = re.compile(r"^\s*(?:> ?)?(?:[-*+] |\d+\. )?(?:\*\*|__)?[^\s*]+(?:\*\*|__)?[ \t]*\S*")
STYLE_RES = (
    ("arrow-link", re.compile(r"\[full row " + ARROW + r" `[^`]+`\]\([^)]*\)[*_]*\s*$")),
    ("plain", re.compile(r"\[full row -> [^\]]+\]\s*$")),
    ("archive-link", re.compile(ARROW + r" \[archive\]\([^)]+\)")),
)
LINK_RE = re.compile(r"\]\(([^)#\s][^)]*)\)")

# Test seam for the write path: the selftest sets this to prove the rollback runs. Never
# set outside --selftest.
_FAULT = None


class EnvError(Exception):
    """A usage or environment problem: reported with exit 2, never as a failed check."""


# --------------------------------------------------------------------------------------
# Loading the shared parser and the ruling grammar
# --------------------------------------------------------------------------------------

@functools.lru_cache(maxsize=None)
def _load(name):
    """A sibling module compiled from source (no bytecode cache, the G#130 loader), once a run."""
    p = SIBLING / (name + ".py")
    if not p.is_file():
        raise EnvError("could not rotate: %s is not installed beside this skill (looked in %s)"
                       % (p.name, SIBLING))
    mod = types.ModuleType("_rotate_docket_" + name)
    mod.__file__ = str(p)
    exec(compile(p.read_text(encoding="utf-8"), str(p), "exec"), mod.__dict__)
    return mod


def load_deps():
    dc = _load("docket_corpus")
    if not hasattr(dc, "parse_bytes"):
        raise EnvError("could not rotate: %s is older than this tool (it has no parse_bytes); "
                       "update analyze-context" % dc.__file__)
    rl = _load("rulings")
    if not hasattr(rl, "rulings_in_text"):
        raise EnvError("could not rotate: %s has no rulings_in_text" % rl.__file__)
    return dc, rl


# --------------------------------------------------------------------------------------
# Bytes, text and line endings
# --------------------------------------------------------------------------------------

BOM = b"\xef\xbb\xbf"


def decode(raw, name):
    """(text, has_bom). UTF-8 only: a file this tool cannot write back exactly is refused."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        raise EnvError("could not rotate: %s is UTF-16; only UTF-8 files are rewritten" % name)
    bom = raw[:3] == BOM
    try:
        return (raw[3:] if bom else raw).decode("utf-8"), bom
    except UnicodeDecodeError as e:
        raise EnvError("could not rotate: %s is not valid UTF-8 (%s)" % (name, e))


def encode(text, bom):
    return (BOM if bom else b"") + text.encode("utf-8")


def eol_of(text, default="\n"):
    """The line ending most of a text's line breaks use."""
    n = text.count("\n")
    if not n:
        return default
    return "\r\n" if text.count("\r\n") * 2 > n else "\n"


def lf(s):
    return s.replace("\r\n", "\n")


def uncr(line):
    return line[:-1] if line.endswith("\r") else line


def blank(line):
    return not line.strip()


# --------------------------------------------------------------------------------------
# Markdown-safe stubs
# --------------------------------------------------------------------------------------

def scan(s):
    """Walk markdown inline syntax. Returns (cut_points, bold_toggles, final_state).

    A cut point is (p, bold_open, sentence_end): s[:p] ends a word, and no bracket,
    parenthesis, code span, italic, HTML comment or quotation is open there. A bold may be
    open (the stub closes it). A stray closer never counts as open. Quotes are not markdown,
    so they only steer the cut (a stub ending '"last assigned:' reads wrong); balanced()
    ignores them. A straight quote after a digit is an inch mark, not an opener.
    """
    pts, toggles = [], []
    bold = italic = code = comment = quote = strike = False
    br = par = 0
    i, n = 0, len(s)
    while i < n:
        if s[i] == "\\" and not (code or comment):     # an escaped character is plain text
            i += 2
            continue
        if comment:
            if s.startswith("-->", i):
                comment = False
                i += 3
            else:
                i += 1
        elif code:
            if s[i] == "`":
                code = False
            i += 1
        elif s.startswith("<!--", i):
            comment = True
            i += 4
        elif s[i] == "`":
            code = True
            i += 1
        elif s.startswith("**", i):
            bold = not bold
            toggles.append(i)
            i += 2
        elif s.startswith("~~", i):
            strike = not strike
            i += 2
        elif s[i] == "*":
            italic = not italic
            i += 1
        elif s[i] == "[":
            br += 1
            i += 1
        elif s[i] == "]":
            br = max(0, br - 1)
            i += 1
        elif s[i] == "(":
            par += 1
            i += 1
        elif s[i] == ")":
            par = max(0, par - 1)
            i += 1
        elif s[i] == '"' and not (i and s[i - 1].isdigit()):
            quote = not quote
            i += 1
        elif s[i] == "“":
            quote = True
            i += 1
        elif s[i] == "”":
            quote = False
            i += 1
        else:
            i += 1
        p = i
        if (0 < p and not s[p - 1].isspace() and (p == n or s[p].isspace())
                and s[p - 1] != "\\" and not (code or comment or italic or quote or strike)
                and br == 0 and par == 0):
            end = s[:p].rstrip("*_`")
            pts.append((p, bold, end[-1:] in (".", ";", ":", "!", "?")))
    return pts, toggles, {"bold": bold, "italic": italic, "code": code, "comment": comment,
                          "bracket": br, "paren": par, "strike": strike}


_CODE_SPAN = re.compile(r"`[^`\n]*`")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_LINK_TARGET = re.compile(r"\]\((?:<[^>\n]*>|[^)\n]*)\)")


def pairs(s):
    """[(kind, start, end)] of what opens AND closes in one block: '`' a code span, '<' an HTML
    comment, '(' '[' '"' a parenthesis, a bracket with its link target, a quotation, '*' '_' an
    emphasis of any length. What never closes is no pair, with two exceptions: an HTML comment and a
    parenthesis or bracket run to the end of the block, because nothing says where they stop.
    An underscore inside a word is text (snake_case), by markdown's own rule.
    """
    out, stack, marks, i, n = [], [], [], 0, len(s)

    def close(kind, end):
        for k in range(len(stack) - 1, -1, -1):
            if stack[k][0] == kind:
                out.append((kind, stack[k][1], end))
                del stack[k:]
                return True
        return False

    while i < n:
        ch = s[i]
        if ch == "\\":
            i += 2
            continue
        if s.startswith("<!--", i):
            j = s.find("-->", i + 4)
            end = n if j < 0 else j + 3
            out.append(("<", i, end))
            i = end
            continue
        if ch == "`":
            run = re.match(r"`+", s[i:]).end()
            m = re.compile(r"(?<!`)`{%d}(?!`)" % run).search(s, i + run)
            if m:
                out.append(("`", i, m.end()))
            i = m.end() if m else i + run
            continue
        if ch in "([":
            stack.append((ch, i))
        elif ch == ")":
            close("(", i + 1)
        elif ch == "]":
            m = _LINK_TARGET.match(s, i)
            end = m.end() if m else i + 1
            close("[", end)
            i = end
            continue
        elif ch in '"\u201c\u201d':
            before, after = s[i - 1:i] if i else "", s[i + 1:i + 2]
            closes = ch != "\u201c" and before.strip() and not after.isalnum()
            opens = ch != "\u201d" and after.strip() and not before.isalnum()
            if not (closes and close('"', i + 1)) and opens:
                stack.append(('"', i))
        elif ch in "*_":
            j = i
            while j < n and s[j] == ch:
                j += 1
            before, after = s[i - 1:i] if i else "", s[j:j + 1]
            size, word = j - i, before.isalnum() and after.isalnum()
            # a space, or punctuation facing a word, on one side: the run works on the other side only
            closes = bool(before.strip()) and (before.isalnum() or not after.isalnum())
            opens = bool(after.strip()) and (after.isalnum() or not before.isalnum())
            if ch == "_" and word:              # snake_case: text
                closes = opens = False
            while closes and size:
                k = max([k for k, o in enumerate(marks) if o[0] == ch] or [-1])
                if k < 0:
                    break
                take = min(size, marks[k][2])
                size -= take
                marks[k][2] -= take
                out.append((ch, marks[k][1], j - size))
                del marks[k + 1 if marks[k][2] else k:]
            if opens and size:
                marks.append([ch, j - size, size])
            i = j
            continue
        i += 1
    return out + [(kind, a, n) for kind, a in stack if kind in "(["]


def loose_underscores(s):
    """How many underscore runs of a text open or close an emphasis that has no other end.

    Written apart from pairs(), as balanced() is from scan(): whole emphases are taken out of each
    block, innermost first, and what can still open or close one is counted. A run inside a word
    can do neither.
    """
    s = _COMMENT.sub("\x00", s)
    n, starts = 0, block_starts(s) + [len(s)]
    for a, b in zip(starts, starts[1:]):
        t = re.sub(r"\\.", "\x00", _CODE_SPAN.sub("\x00", s[a:b]))    # not "": that joins two words
        t = _LINK_TARGET.sub("]", t)
        while True:
            t, hit = re.subn(r"(?<!\w)(_{1,3})(?![\s_])((?:[^_]|(?<=[^\W_])_+(?=[^\W_]))*?)(?<![\s_])\1"
                             r"(?!\w)", r"\2", t)
            if not hit:
                break
        n += len(re.findall(r"(?<!\w)_+(?=[^\s_])|(?<=[^\s_])_+(?!\w)", t))
    return n


def balanced(s):
    """(ok, what is left open) for a finished stub line.

    Written apart from scan() on purpose: this is the pre-write check on what the cutter
    produced, and a check that reuses the cutter's own walk shares its blind spots.
    """
    left = []
    t = _COMMENT.sub("", s)
    if "<!--" in t:
        left.append("comment")
    t = _CODE_SPAN.sub("", t)
    if "`" in t:
        left.append("code")
    t = re.sub(r"\\.", "", t)                      # escaped characters are plain text
    if t.count("**") % 2:
        left.append("bold")
    if t.replace("**", "").count("*") % 2:
        left.append("italic")
    if t.count("~~") % 2:
        left.append("strikethrough")
    if loose_underscores(s):
        left.append("underscore")
    for opener, closer, name in (("[", "]", "bracket"), ("(", ")", "paren")):
        depth = 0
        for ch in t:
            if ch == opener:
                depth += 1
            elif ch == closer:
                depth = max(0, depth - 1)
        if depth:
            left.append(name)
    return not left, left


def extend_past_paren(head, chosen, eligible):
    """When `within` stopped at a bare status/date lead (no outcome or title yet) right before an
    early parenthetical that closes past BUDGET, step past the parenthetical to keep both the
    outcome in parentheses and the row's title."""
    p, bold_open, _ = chosen
    if p >= BUDGET // 2 or BARE_LEAD_STOP_RE.search(head[:p].rstrip("*_ \t")):
        return chosen
    if not head[p:].lstrip().startswith("("):
        return chosen
    after = [t for t in eligible if t[0] > p]
    if not after or after[0][0] > PAREN_MAX:
        return chosen
    p_close = after[0][0]
    if bold_open:
        for t in after:
            if t[0] > p_close + PAIR2_MAX:
                break
            if not t[1]:
                if t[0] == p_close and head[p_close:].lstrip().startswith(("\u2014", "\u2013", "--", ":")):
                    break
                return t
    tail = [t for t in after if t[0] <= p_close + BUDGET]
    sent = [t for t in tail if t[2] and t[0] > p_close]
    if sent:
        return sent[0]
    return tail[-1] if tail else after[0]


def stub_head(head, block=None):
    """The start of a row's head, cut where markdown is closed, with an open bold closed. `block` is
    the head and the lines that carry it on, where an emphasis that the head opens may close."""
    pts, toggles, _ = scan(head)
    # never inside an underscore emphasis: a stub closes an open bold and nothing else
    under = [(a, b) for kind, a, b in pairs(block or head) if kind == "_"]
    pts = [t for t in pts if not any(a < t[0] < b for a, b in under)]
    m = MIN_KEEP_RE.match(head)
    min_keep = m.end() if m else 0
    by_pos = {p: (p, b, e) for p, b, e in pts}
    chosen = None
    if len(toggles) >= 4:                       # the end of the second bold pair: a head claim
        p2 = toggles[3] + 2
        if p2 <= PAIR2_MAX and p2 in by_pos and p2 > min_keep:
            chosen = by_pos[p2]
    if chosen is None:
        eligible = [t for t in pts if t[0] > min_keep]
        within = [t for t in eligible if t[0] <= BUDGET]
        sentence = [t for t in within if t[2] and t[0] >= BUDGET // 2]
        if sentence:
            chosen = sentence[-1]
        elif within:
            chosen = extend_past_paren(head, within[-1], eligible)
        else:
            lead = (min_keep, head[:min_keep].count("**") % 2 == 1, False)
            ext = extend_past_paren(head, lead, eligible)
            if ext is not lead:
                chosen = ext
            else:
                beyond = [t for t in eligible if t[0] <= HARD_MAX]
                chosen = beyond[0] if beyond else None
    if chosen is None:                          # nothing clean: keep just the id and marker
        cut = min_keep
        bold_open = head[:cut].count("**") % 2 == 1
    else:
        cut, bold_open = chosen[0], chosen[1]
    out = head[:cut].rstrip()
    if bold_open:
        out += "**"
    return out, cut < len(head.rstrip())


def pointer(style, rel):
    target = "<%s>" % rel if " " in rel else rel
    if style == "history":              # an OPEN row's: never a shape STYLE_RES reads as a stub
        return " [older history %s `%s`](%s)" % (ARROW, rel, target)
    if style == "plain":
        return " [full row -> %s]" % rel
    if style == "archive-link":
        return " %s [archive](%s)" % (ARROW, target)
    return " %s **[full row %s `%s`](%s)**" % (ELLIPSIS, ARROW, rel, target)


def make_stub(head, style, rel, block=None):
    h, _truncated = stub_head(head, block)
    return h + pointer(style, rel)


def stub_style(lines):
    """The docket's own stub style: the most common one already in it (else arrow-link)."""
    counts = {name: 0 for name, _ in STYLE_RES}
    for ln in lines:
        ln = uncr(ln)
        for name, rx in STYLE_RES:
            if rx.search(ln):
                counts[name] += 1
                break
    best = max(counts, key=lambda k: (counts[k], k == "arrow-link"))
    return (best if counts[best] else "arrow-link"), counts


# --------------------------------------------------------------------------------------
# Links
# --------------------------------------------------------------------------------------

REFDEF_RE = re.compile(r"^( {0,3}\[[^\]\n]+\]:[ \t]*)(<[^>\n]+>|\S+)", re.M)


def rewrite_links(text, from_dir, to_dir, source_first=True):
    """Re-point relative links in text moved from from_dir into to_dir (G#614).

    A moved row was written against from_dir, so a link that resolves there is re-pointed
    at the same target from to_dir -- even when a same-named file happens to exist in to_dir
    (source_first). --repair-links reads archives that may already be archive-relative, so it
    passes source_first=False: a link that already resolves at the destination stays.
    Inline links and reference definitions both count; an angle-bracket target keeps its
    brackets; a link inside a code span is never touched; a #fragment or ?query rides along.
    A target counts when it is a FILE, or a directory written with a trailing slash (prose
    such as '[[G#87]](a)' can name a folder by accident). A link that resolves nowhere is
    left alone and returned for the report.
    """
    changed, unresolved = [], []
    from_dir, to_dir = Path(from_dir), Path(to_dir)
    spans = [m.span() for m in _CODE_SPAN.finditer(text)]

    def in_code(pos):
        return any(a <= pos < b for a, b in spans)

    def target(link):
        """(new link or None, whether it resolved anywhere)."""
        angle = link.startswith("<") and link.endswith(">")
        inner = link[1:-1] if angle else link
        if inner.startswith(("http://", "https://", "mailto:", "#", "~", "/")) or \
                re.match(r"^[A-Za-z]:[\\/]", inner) or re.match(r"^[a-z][a-z0-9+.-]*:", inner):
            return None, True
        cut = min([k for k in (inner.find("#"), inner.find("?")) if k >= 0] or [len(inner)])
        path, tail = inner[:cut], inner[cut:]
        if not path:
            return None, True

        def ok(p):
            return p.is_file() or (path.endswith("/") and p.is_dir())

        at_dest, at_src = ok(to_dir / path), ok(from_dir / path)
        if at_dest and (not source_first or not at_src):
            return None, True
        if not at_src:
            return None, False
        try:
            new = os.path.relpath(str((from_dir / path).resolve()),
                                  str(to_dir.resolve())).replace("\\", "/")
        except ValueError:                      # another drive on Windows
            return None, False
        if path.endswith("/") and not new.endswith("/"):
            new += "/"
        if new == path:
            return None, True
        return ("<%s>" % (new + tail)) if angle else (new + tail), True

    def inline(m):
        if in_code(m.start()):
            return m.group(0)
        new, found = target(m.group(1))
        if new is None:
            if not found:
                unresolved.append(m.group(1))
            return m.group(0)
        changed.append((m.group(1), new))
        return "](%s)" % new

    def refdef(m):
        if in_code(m.start()):
            return m.group(0)
        new, found = target(m.group(2))
        if new is None:
            if not found:
                unresolved.append(m.group(2))
            return m.group(0)
        changed.append((m.group(2), new))
        return m.group(1) + new

    out = LINK_RE.sub(inline, text)
    spans = [m.span() for m in _CODE_SPAN.finditer(out)]
    return REFDEF_RE.sub(refdef, out), changed, unresolved


# --------------------------------------------------------------------------------------
# Planning (pure: reads bytes it is given, writes nothing)
# --------------------------------------------------------------------------------------

def _spans(row_of):
    spans = {}
    for i, r in enumerate(row_of):
        if r is not None:
            if id(r) in spans:
                spans[id(r)][1] = i
            else:
                spans[id(r)] = [i, i]
    return spans


def spliced(lines, rotations):
    """The docket's lines with each rotation's lines a..c replaced by its `repl` lines."""
    out = list(lines)
    for rot in sorted(rotations, key=lambda r: r["a"], reverse=True):
        out[rot["a"]:rot["c"] + 1] = rot["repl"]
    return out


def archived_ids(dc, root, archive_files):
    ids = set()
    for p in archive_files:
        raw = Path(p).read_bytes()
        rows, _ro, _l, _e = dc.parse_bytes(raw, root=root, kind="archive", rel=Path(p).name)
        ids |= {r["id"].casefold() for r in rows if is_id_row(r)}
    return ids


def block_regions(lines):
    """[(first, last)] of every fenced code block and multi-line HTML comment (inclusive).

    The shared parser tracks neither, so a '# comment' inside a fence reads to it as a
    heading and a '- **#N**' inside one as a row. A row that a region crosses, or whose head
    sits inside one, is never moved.
    """
    out, i, n = [], 0, len(lines)
    while i < n:
        ln = uncr(lines[i])
        m = FENCE_RE.match(ln)
        if m:
            mark, j = m.group(1), i + 1
            while j < n:
                m2 = FENCE_RE.match(uncr(lines[j]))
                if (m2 and m2.group(1)[0] == mark[0] and len(m2.group(1)) >= len(mark)
                        and not uncr(lines[j]).strip()[len(m2.group(1)):].strip()):
                    break
                j += 1
            out.append((i, min(j, n - 1)))
            i = j + 1
            continue
        k = ln.find("<!--")
        if k >= 0 and ln.find("-->", k + 4) < 0:
            j = i + 1
            while j < n and "-->" not in lines[j]:
                j += 1
            out.append((i, min(j, n - 1)))
            i = j + 1
            continue
        i += 1
    return out


def crosses_block(regions, a, c):
    """A fence or comment overlaps lines a..c without lying wholly inside them."""
    return any(s <= c and e >= a and not (s >= a and e <= c) for s, e in regions)


def body_is_one_item(lines, a, c):
    """Markdown reads lines a..c as ONE item. After the head, a column-0 line may only be a
    lazy continuation: no blank line before it, and not the start of an HTML block, a table
    or a fence. Only a list row may carry indented lines after a blank line."""
    list_head = bool(LIST_HEAD.match(uncr(lines[a])))
    prev_blank = False
    for raw in lines[a + 1:c + 1]:
        ln = uncr(raw)
        if not ln.strip():
            prev_blank = True
            continue
        col0 = ln[:1] not in (" ", "\t")
        if col0 and (ln.startswith(("<", "|")) or FENCE_RE.match(ln)):
            return False
        if prev_blank and (col0 or not list_head):
            return False
        prev_blank = False
    return True


def ends_cleanly(lines, head_lines, a, b, c):
    """Nothing directly below the row (with no blank line between) is something markdown
    would join to it: a quote or list continuation, an HTML block, a setext underline."""
    if b > c:
        return True
    nxt = c + 1
    if nxt >= len(lines):
        return True
    ln = uncr(lines[nxt])
    if not ln.strip() or nxt in head_lines or HEADING_RE.match(ln):
        return True
    if SETEXT_RE.match(ln):                    # '---' under a stub turns it into a heading
        return False
    head = uncr(lines[a])
    return bool(LIST_HEAD.match(head) and not head.startswith(">")
                and re.match(r"^(?:[-*+] |\d+\. )", ln))


LEAD_RE = re.compile(r"^\s*(?:>\s*)*(?:[-*+] |\d+\. )?")


def is_id_row(r):
    return r["grammar"] in ID_GRAMMARS and not r["key"].startswith("@")


def row_shape(lines, row_of, regions, head_lines, r, a, b):
    """(c, problem): the row's last non-blank line, and why the row is left alone (or None)."""
    if any(row_of[i] is not r for i in range(a, b + 1)):
        return b, "split"
    c = b
    while c > a and blank(lines[c]):
        c -= 1
    if crosses_block(regions, a, c):
        return c, "fence"
    if not body_is_one_item(lines, a, c) or not ends_cleanly(lines, head_lines, a, b, c):
        return c, "ambiguous"
    return c, None


def read_docket(dc, rl, docket_raw, docket_rel, root):
    """The docket as every mode reads it: its lines, rows, spans, block regions and rulings."""
    text, bom = decode(docket_raw, docket_rel)
    lines = text.split("\n")
    rows, row_of, dlines, cfg_err = dc.parse_bytes(docket_raw, root=root, kind="docket",
                                                    rel=docket_rel)
    if len(dlines) != len(lines):
        raise EnvError("could not rotate: the shared parser read %d lines, this tool %d"
                       % (len(dlines), len(lines)))
    spans = _spans(row_of)
    # Rulings are read over the WHOLE file, as the briefing reads them: a section heading
    # such as 'Ruled out' makes the rows under it rulings, which the row alone cannot show.
    rulings = rl.rulings_in_text(docket_rel, "\n".join(uncr(ln) for ln in lines))
    return types.SimpleNamespace(
        raw=docket_raw, text=text, bom=bom, lines=lines, rows=rows, row_of=row_of, spans=spans,
        cfg_err=cfg_err, regions=block_regions(lines), rulings=rulings,
        head_lines={spans[id(r)][0] for r in rows if is_id_row(r)})


def archive_with(archive_raw, archive_rel, text, header, block):
    """(the archive's new bytes, its line ending): `block` appended, or a new file opened by
    `header`. Appended text takes the archive's own line ending, a new file the docket's."""
    if archive_raw is None:
        prefix, a_bom, dest_eol = "", False, eol_of(text)
        new = header + block
    else:
        a_text, a_bom = decode(archive_raw, archive_rel)
        dest_eol = eol_of(a_text, eol_of(text))
        prefix = a_text
        if prefix and not prefix.endswith("\n"):
            prefix += dest_eol
        new = [""] + block
    return encode(prefix + dest_eol.join(lf("\n".join(new)).split("\n")), a_bom), dest_eol


def back_link(docket_dir, docket_rel, archive_path):
    """A link from the archive's directory back to the docket."""
    back = os.path.relpath(str(Path(docket_dir) / Path(docket_rel).name),
                           str(Path(archive_path).parent)).replace("\\", "/")
    return "<%s>" % back if " " in back else back


def plan(dc, rl, *, docket_raw, docket_rel, docket_dir, root, archive_path, archive_raw,
         archive_rel, archived, date_text, min_bytes=MIN_BYTES):
    """Everything the run would do, as data. Nothing touches disk here."""
    d = read_docket(dc, rl, docket_raw, docket_rel, root)
    text, lines, rows, spans = d.text, d.lines, d.rows, d.spans
    style, style_counts = stub_style(lines)
    ptr_rel = os.path.relpath(str(archive_path), str(docket_dir)).replace("\\", "/")
    ruling_lines = {h["line"] - 1 for h in d.rulings}
    skipped = {k: [] for k in ("open", "unknown", "stub", "archived", "ruling", "decision",
                               "reopened", "small", "fence", "ambiguous", "short", "split")}
    rotations = []
    n_id_rows = 0
    for idx, r in enumerate(rows):
        if not is_id_row(r):
            continue
        n_id_rows += 1
        a, b = spans[id(r)]
        if r["state"] != "closed":
            skipped["open" if r["state"] == "open" else "unknown"].append(r["id"])
            continue
        if r["stub"]:
            skipped["stub"].append(r["id"])
            continue
        c, problem = row_shape(lines, d.row_of, d.regions, d.head_lines, r, a, b)
        if problem:
            skipped[problem].append(r["id"])
            continue
        if r["id"].casefold() in archived:
            skipped["archived"].append(r["id"])
            continue
        body_lines = [uncr(ln) for ln in lines[a:c + 1]]
        body = "\n".join(body_lines)
        if len(body.encode("utf-8")) < min_bytes:
            skipped["small"].append(r["id"])
            continue
        if any(i in ruling_lines for i in range(a, c + 1)) or rl.rulings_in_text(docket_rel, body):
            skipped["ruling"].append(r["id"])
            continue
        if any(rx.search(body) for rx in DECISION_RES):
            skipped["decision"].append(r["id"])
            continue
        if any(dc.status_of(LEAD_RE.sub("", ln, count=1)) == "open"
               for ln in body_lines[1:] if ln.strip()):
            skipped["reopened"].append(r["id"])
            continue
        stub = make_stub(body_lines[0], style, ptr_rel, body[:(block_starts(body)[1:] or [None])[0]])
        if len(stub) >= len(body):
            skipped["short"].append(r["id"])
            continue
        stub += "\r" if lines[a].endswith("\r") else ""
        rotations.append({"row": r, "index": idx, "a": a, "c": c, "b": b, "body": body,
                          "stub": stub, "repl": [stub]})

    # The docket with each moved row's lines (a..c) replaced by its stub; any blank lines
    # after a row (c+1..b) stay, so the stub occupies its row's place in the list.
    new_lines = spliced(lines, rotations)
    new_docket_raw = encode("\n".join(new_lines), d.bom)

    # The archive block.
    link_changes, link_unresolved, chunks, moved = [], [], [], []
    for rot in rotations:
        body, ch, un = rewrite_links(rot["body"], docket_dir, Path(archive_path).parent)
        link_changes += ch
        link_unresolved += un
        rot["archived_body"] = body
        moved.append(body)
        chunks.append(body)
        chunks.extend([""] * (rot["b"] - rot["c"]))
    while chunks and chunks[-1] == "":
        chunks.pop()
    heading = "## Rotated %s %s %d closed row%s" % (date_text, DASH, len(rotations),
                                                   "" if len(rotations) == 1 else "s")
    name = Path(docket_rel).name
    header = ["# Closed docket rows %s %s" % (DASH, name), "",
              "Rows rotated out of [`%s`](%s) by update-context's `rotate-docket.py`. Each "
              "row is moved verbatim (relative links re-pointed for this directory); a "
              "one-line stub with the same id and marker, pointing here, stays in the "
              "docket." % (name, back_link(docket_dir, docket_rel, archive_path)), ""]
    new_archive_raw, dest_eol = archive_with(archive_raw, archive_rel, text, header,
                                             [heading, ""] + chunks + [""])
    # Counted per LINE, not by comparing the two files' majorities: a CRLF line inside an LF
    # docket is converted too, and the report must say so.
    converted = 0
    for rot in rotations:
        for i in range(rot["a"], rot["c"] + 1):
            if i == len(lines) - 1:
                continue                        # the file's last line carries no terminator
            if lines[i].endswith("\r") != (dest_eol == "\r\n"):
                converted += 1

    return {
        "mode": "closed", "text": text, "lines": lines, "rows": rows, "rotations": rotations,
        "skipped": skipped, "n_id_rows": n_id_rows, "style": style, "min_bytes": min_bytes,
        "style_counts": style_counts, "pointer_rel": ptr_rel, "cfg_err": d.cfg_err,
        "new_lines": new_lines, "new_docket_raw": new_docket_raw,
        "new_archive_raw": new_archive_raw, "moved": moved, "dest_eol": dest_eol,
        "converted": converted, "link_changes": link_changes,
        "link_unresolved": link_unresolved, "archive_raw": archive_raw,
    }


# --------------------------------------------------------------------------------------
# An OPEN row's history: two ways to pick it, one engine to move it
# --------------------------------------------------------------------------------------

class Refused(Exception):
    """The row or the text named cannot be moved safely: reported with exit 1."""


KEEP = 2            # --open-history keeps this many of a row's newest updates
HISTORY_RE = re.compile(r"\[older history " + ARROW + r" `[^`]+`\]\((?:<[^>\n]*>|[^)\n]*)\)")
ITEM_RE = re.compile(r"[ \t]*(?:>[ \t]?)*(?:[-*+]|\d+[.)])[ \t]+")
BLOCKY_RE = re.compile(r"\s*(?:>\s*)*(?:[-*+] |\d+[.)] )?(?:`{3,}|~{3,}|\|)")
# A dated lead, read right after its '**': the date first, or after UPDATE or 'Session N ('.
UPDATE_RE = re.compile(r"(?:UPDATE:?\s+|[Ss]ession \d+ \()?(\d{4}-\d{2}-\d{2})(?!\d)")
DATED_BOLD_RE = re.compile(r"\*\*" + UPDATE_RE.pattern)
LEAD_FORM_RE = re.compile(r":(?:\s|$)")
BEFORE_LEAD = set(".!?:;)]\"'*`_>|") | set("”’…·•")     # what may stand before an inline lead

LEFT_ALONE = (
    ("split", "its lines are not contiguous"),
    ("fence", "a code fence, HTML comment or table is in the row"),
    ("ambiguous", "markdown does not end the row cleanly"),
    ("eol", "its lines end in two different ways"),
    ("dup", "its id is on more than one row"),
    ("markup", "bold, code, emphasis, a link or a bracket is open where the text would be cut"),
    ("unclear", "a dated bold may or may not open an update"),
    ("layout", "its dated items sit at different list levels"),
    ("order", "its update dates run in no one order"),
    ("items", "another marked item sits inside an update"),
    ("archive", "the moved text would read as a docket row in the archive"),
    ("parse", "the docket would no longer read as the same rows"),
)
LEFT_TEXT = dict(LEFT_ALONE)
STAYS = (
    ("ruling", "carry a standing ruling"),
    ("decision", "carry an owner or standing decision"),
    ("open", "are marked open themselves"),
    ("head", "are the row's own head"),
    ("end", "have no mark showing where they end and the row's own text begins"),
)


def open_shape(d, r, a, b):
    """row_shape(), and stricter: text is cut INSIDE an open row, so a fence, comment or table
    anywhere in it is a reason to leave it alone, and so are two kinds of line ending."""
    c, problem = row_shape(d.lines, d.row_of, d.regions, d.head_lines, r, a, b)
    if problem:
        return c, problem
    if (any(s <= c and e >= a for s, e in d.regions)
            or any(BLOCKY_RE.match(ln) for ln in d.lines[a:c + 1])):
        return c, "fence"
    last = len(d.lines) - 1                     # the file's last line carries no terminator
    if len({d.lines[i].endswith("\r") for i in range(a, c + 1) if i != last}) > 1:
        return c, "eol"
    return c, None


def row_body(d, a, c):
    return "\n".join(uncr(ln) for ln in d.lines[a:c + 1])


def block_starts(body):
    """Where each markdown block of a row begins: its head, a list item, a line after a blank."""
    out, off, fresh = [], 0, True
    for ln in body.split("\n"):
        if ln.strip() and (fresh or ITEM_RE.match(ln)):
            out.append(off)
        fresh = not ln.strip()
        off += len(ln) + 1
    return out


def open_at(body, pos):
    """The inline markdown still open at body[pos], read from the start of its block."""
    start = max([s for s in block_starts(body) if s <= pos] or [0])
    return scan(body[start:pos])[2]


def cut_problem(body, s, e):
    """What body[s:e] cannot be cut out of, or None: nothing may be open at either end, and the
    text between leaves an italic and a parenthesis as it found them."""
    x, y = open_at(body, s), open_at(body, e)
    for name in ("code", "comment", "bold", "strike", "bracket"):
        if x[name] or y[name]:
            return name
    for name in ("italic", "paren"):
        if x[name] != y[name]:
            return name
    if in_underscores(body, s) or in_underscores(body, e):
        return "underscore"
    return None


def in_underscores(body, pos):
    """body[pos] sits inside an emphasis written with underscores ('_so_', '__so__'): between its
    marks, or between the marks' own characters."""
    starts = block_starts(body) + [len(body)]
    k = max(0, bisect.bisect_right(starts[:-1], pos) - 1)
    return any(kind == "_" and a < pos - starts[k] < b
               for kind, a, b in pairs(body[starts[k]:starts[k + 1]]))


# ---- Sentences: how far a ruling or a decision reaches

# An abbreviation's dot ends no sentence. Taking one that ends a sentence for an abbreviation only
# makes a protected sentence longer.
ABBREVIATIONS = frozenset(
    "c p v eg ie etc vs cf al ca approx est dept inc ltd co corp llc bros mr mrs ms dr prof gen gov sen rep "
    "hon capt sgt st jr sr no nos fig figs sec ver vol rev para pt pp ch ed eds esp incl excl max min "
    "avg misc ref refs resp tel ext ave blvd jan feb mar apr jun jul aug sep sept oct nov dec mon tue "
    "tues wed thu thur thurs fri sat sun".split())
SENTENCE_RE = re.compile("[.!?]+[*_~\"'\u201d\u2019]*(?=\\s|$)")
# A sentence that opens with one of these limits the one before it, so the two are read as one.
LIMITS = (r"except|exceptions?|unless|until|but|however|only|not|nor|and|or|other than|apart from|"
          r"this (?:is only|applies|does not)|applies|limited to|scoped to|(?:the|with|one)\s+(?:only |one )?"
          r"exception")
LIMITS_RE = re.compile(r"[\s*_~\"'\u201c\u2018(\[\u00b7]*(?:%s)\b" % LIMITS, re.I)
LEAD_MARKUP = " \t\n*_~\"'\u201c\u2018(["
PART_RE = re.compile(r"(?:\d{1,2}|[A-Za-z])[.)]\s")           # '2. ', '2) ', 'B. ': the next part of a list
JOINED = frozenset("(\"\u201c\u2018'\u00b7\u2022\u2014\u2013-+&")  # what follows adds to the sentence before it


@functools.lru_cache(maxsize=512)
def sentence_ends(block):
    """Where the sentences of a block end: after a '.', '!' or '?' (with any closing emphasis or
    quotation mark) that a space or the block's end follows. It is NOT an end inside a pair (a
    parenthesis, bracket, quotation, code span, emphasis), after an abbreviation, an initial, a
    part's number or an ellipsis, before a lower-case word, a numbered part or a mark that adds to it
    (JOINED), or before a sentence that limits this one (LIMITS). A ';' or ':' never ends one. Every
    doubt makes the sentence longer."""
    inside = [(a, b) for _kind, a, b in pairs(block)]
    out = []
    for m in SENTENCE_RE.finditer(block):
        p = m.end()
        word = re.search(r"[\w.]*$", block[max(0, m.start() - 24):m.start()]).group(0)
        if any(a < p < b for a, b in inside):
            continue
        if ".." in m.group(0) or word.endswith("."):
            continue
        if m.group(0)[0] == "." and (word.lower() in ABBREVIATIONS or re.fullmatch(r"[A-Z]|\d{1,2}", word)
                                     or re.fullmatch(r"(?:[^\W\d_]\.)+[^\W\d_]", word)):
            continue
        rest = block[p:].lstrip(LEAD_MARKUP)
        if rest[:1].islower() or PART_RE.match(rest) or LIMITS_RE.match(block, p):
            continue
        if block[p:].lstrip(" \t\n*_~")[:1] in JOINED:
            continue
        out.append(p)
    return tuple(out)


def sentence_from(block, x):
    """Where the sentence that holds block[x] starts."""
    return max([p for p in sentence_ends(block) if p <= x] or [0])


INDENT_RE = re.compile(r"[ \t]*")


def indent_at(body, p):
    return len(INDENT_RE.match(body, p).group(0))


def introductions(body, starts, k, x):
    """[(start, end)] of the sentences that introduce block k, read up to body[x]: a line that ends
    with ':' (or, as a block's last line, with a dash) above it in its own block or in a block it is
    an item of, at any depth; and the sentence before it when block k opens with a word that limits
    that one. 'The owner chose:' carries the items under it."""
    bounds, out = starts + [len(body)], []

    def lines_of(q, stop, dash):
        a, text = bounds[q], body[bounds[q]:min(bounds[q + 1], stop)]
        last = len(text.rstrip())
        for m in re.finditer(r"[^\n]+", text):
            end = len(text[:m.end()].rstrip(" \t*_"))
            if text[:end].endswith(":") or (
                    dash and m.end() >= last and text[:end].endswith(("\u2014", "\u2013", " -"))):
                out.append((a + sentence_from(text, max(0, end - 1)), a + m.end()))

    line = body.rfind("\n", 0, x) + 1
    if line > starts[k]:
        lines_of(k, line, False)
    item = ITEM_RE.match(body, starts[k])
    if k and LIMITS_RE.match(body, item.end() if item else starts[k]):
        above = body[bounds[k - 1]:bounds[k]].rstrip()
        out.append((bounds[k - 1] + sentence_from(above, max(0, len(above) - 1)),
                    bounds[k - 1] + len(above)))
    level, listy, q = indent_at(body, starts[k]), bool(item), k
    while q > 0:
        q -= 1
        at = indent_at(body, starts[q])
        q_item = bool(ITEM_RE.match(body, starts[q]))
        if at < level or (at == level and listy and not q_item):
            lines_of(q, len(body), True)
            level, listy = at, q_item
    return out


def reach(body, s, e):
    """(start, end, introductions) of the whole sentences body[s:e] touches: what a span takes a part
    of, it is read as taking. A block (a list item, a paragraph) ends its last sentence."""
    if not body[s:e].strip():
        return s, e, []
    x, y = s + len(body[s:e]) - len(body[s:e].lstrip()), s + len(body[s:e].rstrip())
    starts = block_starts(body)
    bounds = starts + [len(body)]
    i, j = (max(0, bisect.bisect_right(starts, p) - 1) for p in (x, y - 1))
    first, last = body[bounds[i]:bounds[i + 1]], body[bounds[j]:bounds[j + 1]]
    start = bounds[i] + sentence_from(first, x - bounds[i])
    end = bounds[j] + min([p for p in sentence_ends(last) if p >= y - bounds[j]] or [len(last.rstrip())])
    intros = introductions(body, starts, i, x)
    for k in range(i + 1, j + 1):
        intros += introductions(body, starts, k, starts[k])
    return start, end, [p for p in dict.fromkeys(intros) if not (start <= p[0] and p[1] <= end)]


def without(body, start, end, s):
    """The row with those whole sentences (reach) stood in for by a word of one: the list mark, the
    row's id and the sentences beside them stay where they were, so a ruling that reads differently
    without them is one that was read with them."""
    starts = block_starts(body)
    mark = ITEM_RE.match(body, start) if start in starts else None
    x = max(start, mark.end() if mark else 0, min(s, MIN_KEEP_RE.match(body).end()))
    out, inner = body[:x] + " x.", [p for p in starts if start < p < end]
    if inner:                                   # the last block they touch keeps its own line
        mark = ITEM_RE.match(body, inner[-1])
        out += body[inner[-1] - 1:mark.end() if mark else inner[-1]] + "x."
    return out + body[end:]


EMPHASIS_RE = re.compile(r"\*+|~~|(?<![^\W_])_+|_+(?![^\W_])")


def folded(text):
    """(the text with emphasis marks dropped and each run of space one blank, where each of its
    characters was): a word is read the same in bold, in underscores or over a line's end."""
    plain = EMPHASIS_RE.sub(lambda m: " " * len(m.group(0)), text)
    keep = [i for i, ch in enumerate(plain) if not ch.isspace() or (i and not plain[i - 1].isspace())]
    return "".join(" " if plain[i].isspace() else plain[i] for i in keep), keep


def decision_in(text):
    """Where the wider net first matches in `text`, as written or folded, with the words; or None."""
    flat, at = folded(text)
    found = [m.start() for m in (rx.search(text) for rx in DECISION_RES) if m]
    found += [at[m.start()] for m in (rx.search(flat) for rx in DECISION_RES) if m]
    if not found:
        return None
    p = min(found)
    return p, " ".join(text[max(0, p - 30):p + 60].split())


def ruling_counts(hits):
    """The rulings of a text, by their markers' words, the sentences they are read with and their
    list items: a cut that takes a ruling's subject and leaves its marker changes the second."""
    return Counter((tuple(h["kinds"]), tuple(h["anchors"]), h["fragment"],
                    tuple(sorted(" ".join(sorted(it["tokens"])) for it in h["items"])))
                   for h in hits)


def standing_in(ctx, a, c, body, s, e):
    """(docket line, 'ruling' or 'decision', its words) when body[s:e] touches one, else None.

    The closed mode's two halves, over the whole sentences and list items the text touches (reach):
    a text that holds a part of a ruling or a decision, or an exception to one, is refused like the
    whole of it. rulings.py reads those sentences alone, however long, and then the WHOLE file with
    and without them and with and without the text itself: a ruling that is gone in the second
    reading was in what was left out. Any text of a row under a 'Ruled out' heading, or of an item
    that a 'Standing rulings' label opens, is one too. Then the wider net reads the sentences.
    """
    d = ctx.d
    start, end, intros = reach(body, s, e)
    line_of = lambda p: a + body.count("\n", 0, p) + 1
    at = set(range(min(line_of(s), line_of(start)), max(line_of(e), line_of(end)) + 1))
    row, label = set(range(a + 1, c + 2)), getattr(ctx.rl, "LABEL_RE", None)
    labelled = lambda h: h["marker"] == "label" or (
        label and label.match(uncr(d.lines[h["lines"][0] - 1])))
    whole = [h for h in d.rulings if (h["section_key"] and row & set(h["lines"]))
             or (labelled(h) and at & set(h["lines"]))]
    if not whole:
        for x, y in [(start, end)] + intros:    # under a heading: no header block, no ruling section
            whole += ctx.rl.rulings_in_text(ctx.docket_rel, "## x\n\n" + body[x:y], line_of(x) - 2)
    if not whole:
        for left in (body[:s] + body[e:], without(body, start, end, s)):
            cut = [uncr(ln) for ln in d.lines]
            cut[a:c + 1] = left.split("\n")
            gone = (ruling_counts(d.rulings)
                    - ruling_counts(ctx.rl.rulings_in_text(ctx.docket_rel, "\n".join(cut))))
            whole += [h for h in d.rulings if gone[next(iter(ruling_counts([h])))]]
        whole.sort(key=lambda h: not at & set(h["lines"]))
    if whole:
        return whole[0]["line"], "ruling", whole[0]["summary"]
    for x, y in [(start, end)] + intros:
        found = decision_in(body[x:y])
        if found:
            return line_of(x + found[0]), "decision", found[1]
    return None


# ---- Form A: a span the caller names

def pick_row(ctx, row_id):
    """(index, row, a, c, body) of the one OPEN row with this id; Refused for anything else."""
    d = ctx.d
    hits = [(i, r) for i, r in enumerate(d.rows)
            if is_id_row(r) and r["id"].casefold() == row_id.strip().casefold()]
    if not hits:
        raise Refused("there is no row %s in %s" % (row_id, ctx.docket_rel))
    if len(hits) > 1:
        raise Refused("%s is on %d rows (lines %s)" % (
            row_id, len(hits), ", ".join(str(r["line"]) for _i, r in hits)))
    i, r = hits[0]
    if r["stub"]:
        raise Refused("%s is a stub: its text is already in an archive" % r["id"])
    if r["state"] == "closed":
        raise Refused("%s is closed: a run with no --row moves closed rows" % r["id"])
    if r["state"] != "open":
        raise Refused("%s has no clear open state (it reads %s)" % (r["id"], r["state"]))
    a, b = d.spans[id(r)]
    c, problem = open_shape(d, r, a, b)
    if problem:
        raise Refused("%s is left alone: %s" % (r["id"], LEFT_TEXT[problem]))
    return i, r, a, c, row_body(d, a, c)


def find_once(body, text, flag, rid):
    at = body.find(text)
    if at < 0:
        raise Refused("the %s text is not in %s: %r" % (flag, rid, text[:80]))
    if body.find(text, at + 1) >= 0:
        raise Refused("the %s text is in %s more than once: %r" % (flag, rid, text[:80]))
    return at


def item_lines(ctx, body):
    """Offsets of the lines that open an item of the row (a list item, a marked or bold lead, a
    line after a blank), as opposed to the ones that carry the line above on."""
    out, off, fresh = [], 0, True
    for ln in body.split("\n"):
        kind = line_kind(ctx.dc, ln)
        if kind != "blank" and (fresh or kind != "text"):
            out.append(off)
        fresh = kind == "blank"
        off += len(ln) + 1
    return out


def select_span(ctx, row_id, frm, until, summary, until_end=False):
    """The one rotation of a named span. --until is exclusive: its own text stays in the row;
    --until-end runs the span through the end of the row."""
    i, r, a, c, body = pick_row(ctx, row_id)
    s = find_once(body, frm, "--from", r["id"])
    e = len(body) if until_end else find_once(body, until, "--until", r["id"])
    if e < s:
        raise Refused("the --until text comes before the --from text in %s" % r["id"])
    if e < s + len(frm):
        raise Refused("the --until text starts inside the --from text in %s" % r["id"])
    if s < MIN_KEEP_RE.match(body).end():
        raise Refused("the span would take the id and marker of %s" % r["id"])
    opened = [] if until_end else [x for x in item_lines(ctx, body) if s < x <= e]
    if opened:
        ls = body.rfind("\n", 0, e) + 1
        if ls != opened[-1] or not is_prefix(ctx.dc, body[ls:e]):
            raise Refused("--until falls inside a later item of %s: the rest of that item would be "
                          "joined to the line --from is on. End at the start of an item" % r["id"])
        e = len(body[:ls].rstrip())             # the item's own line, mark and all, stays
        if e < s + len(frm.rstrip()):
            raise Refused("the --until item starts inside the --from text in %s" % r["id"])
    if not body[s:e].strip():
        raise Refused("the span holds no text to move in %s" % r["id"])
    problem = cut_problem(body, s, e)
    if problem:
        raise Refused("the span starts or ends inside open markdown (%s)" % problem)
    held = standing_in(ctx, a, c, body, s, e)
    if held:
        raise Refused("line %d of the docket carries a standing %s, so the span stays: %s"
                      % (held[0], held[1], held[2][:160]))
    mark = ITEM_RE.match(body, s) if body[s - 1] == "\n" else None
    add = (mark.group(0) if mark else "") + summary
    add += "" if ctx.ptr.strip() in body[:s] + body[e:] else ctx.ptr
    if not body[s - 1].isspace():
        add = " " + add
    if body[e:e + 1] and not body[e].isspace():
        add += " "
    rot = make_rot(ctx, i, r, a, c, body, [("keep", body[:s]), ("move", body[s:e]), ("add", add),
                                           ("keep", body[e:])], [])
    problem = rot_problem(ctx, rot)
    if problem:
        raise Refused("%s is left alone: %s" % (r["id"], LEFT_TEXT[problem]))
    return rot


# ---- Form B: a row's older dated updates

def is_mark(dc, ch):
    return ch in dc.GLYPHS or unicodedata.category(ch) == "So"


def mark_back(dc, body, pos, floor):
    """Where the status marks standing right before body[pos] begin (pos when there are none)."""
    i, first = pos, pos
    while i > floor and (body[i - 1] in " \t\ufe0f" or is_mark(dc, body[i - 1])):
        i -= 1
        if is_mark(dc, body[i]):
            first = i
    return first


def is_prefix(dc, text):
    """Only indentation, a list mark and status marks."""
    m = ITEM_RE.match(text)
    return all(ch in " \t>\ufe0f" or is_mark(dc, ch) for ch in text[m.end() if m else 0:])


def line_kind(dc, ln):
    s = ln.strip()
    if not s:
        return "blank"
    if ITEM_RE.match(ln):
        return "list"
    if HISTORY_RE.match(s):
        return "pointer"
    if s.startswith(">"):
        return "quote"
    if is_mark(dc, s[0]):
        return "mark"
    return "bold" if s.startswith(("**", "__")) else "text"


def indent_of(ln):
    return len(ln) - len(ln.lstrip(" \t"))


def item_end(dc, blines, i, leads):
    """(last line, whether that end is sure) of the item that opens on line i: its deeper lines
    and the lines that carry its text on, up to the next item at its level."""
    k, listy, last, n = indent_of(blines[i]), bool(ITEM_RE.match(blines[i])), i, i + 1
    while n < len(blines):
        kind = line_kind(dc, blines[n])
        if kind == "blank":
            m = n
            while m < len(blines) and blank(blines[m]):
                m += 1
            if m == len(blines) or indent_of(blines[m]) <= k:
                return last, True
            n = m
            continue
        if indent_of(blines[n]) <= k and kind != "text":
            return last, n in leads or kind in ("mark", "pointer") or (kind == "list" and listy)
        last, n = n, n + 1
    return last, True


def own_text(r, text):
    """The text before a row's first update says something of its own (not just its id and mark)."""
    return bool(re.search(r"[a-z]{3}", _CODE_SPAN.sub("", text.replace(r["id"], "", 1))))


def dated_updates(ctx, r, body):
    """(updates in row order, problem): every dated bold lead that opens an update, and where the
    update ends. An update whose end nothing marks has end None. A problem means the row cannot
    be read for certain, and it is left alone."""
    dc = ctx.dc
    blines = body.split("\n")
    offs = [0]
    for ln in blines:
        offs.append(offs[-1] + len(ln) + 1)
    head_last = 0
    while head_last + 1 < len(blines) and line_kind(dc, blines[head_last + 1]) == "text":
        head_last += 1
    bolds, starts = [], block_starts(body) + [len(body)]
    for s0, s1 in zip(starts, starts[1:]):
        t = scan(body[s0:s1])[1]
        if len(t) % 2 and DATED_BOLD_RE.search(body[s0:s1]):
            return [], "markup"
        bolds += [(s0 + t[k], s0 + t[k + 1] + 2) for k in range(0, len(t) - 1, 2)]
    inline, on_line = [], {}
    for o, x in bolds:
        m = UPDATE_RE.match(body, o + 2)
        if not m or m.end() > x - 2:
            continue
        li = body.count("\n", 0, o)
        g = mark_back(dc, body, o, offs[li])
        up = {"start": g, "end": None, "date": m.group(1), "lead": o, "close": x, "li": li}
        if li > head_last:
            if is_prefix(dc, body[offs[li]:o]):
                on_line[li] = dict(up, start=offs[li])
            continue                            # a dated bold inside another item is its text
        placed = g < o or body[:o].rstrip()[-1:] in BEFORE_LEAD
        inner = body[m.end():x - 2]
        formed = bool(LEAD_FORM_RE.search(inner) or inner.rstrip()[-1:] in (".", "!", "?")
                      or body[x:x + 1] == ":")
        if placed != formed:
            return [], "unclear"
        if placed:
            inline.append(up)
    if inline and not own_text(r, body[:inline[0]["start"]]):
        inline[0]["head"] = True
    # The last one's end stays None: updates are prepended, so the row's own text follows the
    # oldest one on the same line, and nothing marks where.
    for up, nxt in zip(inline, inline[1:]):
        up["end"] = nxt["start"]
    lines, n = [], head_last + 1
    while n < len(blines):
        if n not in on_line:
            n += 1
            continue
        last, sure = item_end(dc, blines, n, on_line)
        up = dict(on_line[n], end=min(offs[last + 1], len(body)))
        if not sure:
            return [], "unclear"
        lines.append(up)
        n = last + 1
    if lines:
        k = indent_of(blines[lines[0]["li"]])
        between = [ln for ln in blines[head_last + 1:lines[-1]["li"] + 1]
                   if line_kind(dc, ln) not in ("blank", "text")]
        if any(indent_of(ln) < k for ln in between) or any(
                indent_of(blines[u["li"]]) != k for u in lines):
            return [], "layout"
    for up in inline + lines:
        ptrs = [m for m in HISTORY_RE.finditer(body)
                if up["end"] is not None and up["start"] < m.start() < up["end"]]
        if ptrs:                                # an earlier run's pointer stays in the row
            rest = HISTORY_RE.sub("", body[ptrs[0].start():up["end"]]).strip()
            up["end"] = None if rest or up["li"] > head_last else ptrs[0].start()
        up["items"] = up["end"] is not None and any(
            up["lead"] < o < up["end"] and mark_back(dc, body, o, up["lead"]) < o
            for o, _x in bolds)
    return inline + lines, None


def newest_first(ups):
    """True or False when the dates run one way, None when they run in no one order."""
    dates = [u["date"] for u in ups]
    down = all(x >= y for x, y in zip(dates, dates[1:]))
    up = all(x <= y for x, y in zip(dates, dates[1:]))
    return None if down == up else down


# What says, anywhere in an update and in any letter case, that its work is not finished.
UNFINISHED_RE = re.compile(r"\b(?:still[ -]open|pending|waiting|to-?do|blocked|unfinished|not[ -]yet)\b",
                           re.I)


def open_signal(ctx, text):
    """The first thing in an update that says it is open, or None, wherever it stands: a status glyph
    docket_corpus.py (or the project's docket-corpus.json) does not read as closed, a colour tag, one
    of its open words in capitals ('OPEN', 'PARTIAL', 'PARKED' ...), one of those in any case before a
    colon ('Open: ...'), or a phrase of UNFINISHED_RE."""
    dc, flat = ctx.dc, folded(text)[0]
    state = lambda mark: ctx.smap.get(mark) or dc.DEFAULT_GLYPH.get(mark, "unknown")
    glyphs = set(dc.GLYPHS) | {k for k in ctx.smap if len(k) == 1 and not k.isalnum()}
    found = [(i, ch) for i, ch in enumerate(flat) if ch in glyphs and state(ch) != "closed"]
    found += [(m.start(), m.group(0)) for m in dc.TAG_RE.finditer(flat)
              if m.group(1) in dc.COLOR_TAGS or ctx.smap.get(m.group(0)) == "open"]
    for m in re.finditer(r"(?<![A-Za-z])" + dc.WORD_RE.pattern, flat):
        if any(w in dc.OPEN_WORDS or ctx.smap.get(w) == "open" for w in dc._word_candidates(m.group(1))):
            found.append((m.start(), m.group(1)))
    found += [(m.start(), m.group(0)) for m in re.finditer(
        r"\b(?:%s)\s*:" % "|".join(sorted(dc.OPEN_WORDS, key=len, reverse=True)), flat, re.I)]
    found += [(m.start(), m.group(0)) for m in UNFINISHED_RE.finditer(flat)]
    return min(found)[1] if found else None


def older_updates(ctx, r, a, c, body, keep):
    """(updates to move, updates that stay with why, problem) of one open row."""
    ups, problem = dated_updates(ctx, r, body)
    if problem:
        return [], [], problem
    if len(ups) <= keep:
        return [], [], None
    down = newest_first(ups)
    if down is None:
        return [], [], "order"
    move, stay = [], []
    for up in (ups[keep:] if down else ups[:-keep]):
        why = None
        if up["end"] is None:
            why = "end"
        elif up.get("head"):
            why = "head"
        else:
            held = standing_in(ctx, a, c, body, up["start"], up["end"])
            # in it, or in the words of its first sentence that stand before its lead ('OPEN: **2026-...')
            said = open_signal(ctx, body[up["start"]:up["end"]]) or open_signal(
                ctx, body[reach(body, up["start"], up["end"])[0]:up["start"]])
            if held:
                why = held[1]
            elif up["items"]:
                return [], [], "items"
            elif said:
                why, up["said"] = "open", said
        if why:
            stay.append((up, why))
            continue
        if cut_problem(body, up["start"], up["end"]):
            return [], [], "markup"
        move.append(up)
    return move, stay, None


def history_segments(ctx, body, move):
    """The row cut into text kept, text moved, space dropped and the one pointer added."""
    segs, at = [], 0
    add = ctx.ptr.strip()
    if add in body:
        add = ""                                # this archive's pointer is already in the row
    for up in move:
        core = body[up["start"]:up["end"]].rstrip()
        end = up["start"] + len(core)
        segs.append(("keep", body[at:up["start"]]))
        segs.append(("move", core))
        space = body[end:up["end"]]
        if add:
            m = ITEM_RE.match(core)
            lead = m.group(0) if m else core[:indent_of(core)]
            segs.append(("add", lead + add))
            segs.append(("keep", space))
            add = ""
        else:
            segs.append(("drop", space))
            if not space and body[up["end"]:up["end"] + 1] in ("", "\n"):
                drop_tail_space(segs)
        at = up["end"]
    segs.append(("keep", body[at:]))
    return segs


def drop_tail_space(segs):
    """A line whose last text moved keeps no space at its end."""
    for k in range(len(segs) - 1, -1, -1):
        kind, t = segs[k]
        if kind == "add":
            return
        if kind == "keep" and t:
            core = t.rstrip()
            segs[k:k + 1] = [("keep", core), ("drop", t[len(core):])]
            if core:
                return


def select_history(ctx, row_id, keep):
    """(rotations, rows left alone by reason, updates that stay by reason, rows with no older
    update) over one open row, or over every one of the docket."""
    d = ctx.d
    left, stays, none, rots = {k: [] for k, _t in LEFT_ALONE}, [], [], []
    if row_id is not None:
        picked = [pick_row(ctx, row_id)[:2]]
    else:
        picked = [(i, r) for i, r in enumerate(d.rows)
                  if is_id_row(r) and r["state"] == "open" and not r["stub"]]
    ids = Counter(r["id"].casefold() for r in d.rows if is_id_row(r))
    for i, r in picked:
        a, b = d.spans[id(r)]
        c, problem = open_shape(d, r, a, b)
        body = row_body(d, a, c)
        if ids[r["id"].casefold()] > 1:
            problem = "dup"
        if len(DATED_BOLD_RE.findall(body)) <= keep:
            none.append(r["id"])
            continue
        move, stay = [], []
        if not problem:
            move, stay, problem = older_updates(ctx, r, a, c, body, keep)
        if not problem and move:
            names = [(up["date"], a + up["li"] + 1, body[up["start"]:up["end"]].rstrip())
                     for up in move]
            rot = make_rot(ctx, i, r, a, c, body, history_segments(ctx, body, move), names)
            problem = rot_problem(ctx, rot)
        if problem:
            left[problem].append(r["id"])
            continue
        stays += [(r["id"], up["date"] + (" (%s)" % up["said"] if why == "open" else ""), why)
                  for up, why in stay]
        if move:
            rots.append(rot)
        elif not stay:
            none.append(r["id"])
    return rots, left, stays, none


# ---- The engine both forms share

def make_rot(ctx, index, r, a, c, body, segs, names):
    lines = ctx.d.lines
    new = "".join(t for kind, t in segs if kind in ("keep", "add"))
    out = new.split("\n")
    eol, last = ("\r" if lines[k].endswith("\r") else "" for k in (a, c))
    texts = [t for kind, t in segs if kind == "move"]
    rot = {"row": r, "index": index, "a": a, "c": c, "b": ctx.d.spans[id(r)][1], "body": body,
           "new": new, "segs": segs, "texts": texts, "names": names,
           "repl": [ln + eol for ln in out[:-1]] + [out[-1] + last],
           "links": [], "unresolved": []}
    archived = []
    for t in texts:
        t, changed, unresolved = rewrite_links(t, ctx.docket_dir, ctx.archive_dir)
        archived.append(t)
        rot["links"] += changed
        rot["unresolved"] += unresolved
    rot["archived"] = archived
    rot["archived_body"] = "\n\n".join(archived)
    return rot


def rot_problem(ctx, rot):
    """Why this row's edit is not safe on its own, or None."""
    probe = ("# x\n\n" + rot["archived_body"] + "\n").encode("utf-8")
    if any(x["grammar"] in ID_GRAMMARS for x in ctx.dc.parse_bytes(
            probe, root=ctx.root, kind="archive", rel="probe.md")[0]):
        return "archive"
    if not markup_kept(rot):
        return "markup"
    raw = encode("\n".join(spliced(ctx.d.lines, [rot])), ctx.d.bom)
    rows, row_of, _l, _e = ctx.dc.parse_bytes(raw, root=ctx.root, kind="docket",
                                              rel=ctx.docket_rel)
    if (seq(rows) != seq(ctx.d.rows) or [x["stub"] for x in rows] != [x["stub"] for x in ctx.d.rows]
            or not owns_lines(rows, row_of, [rot])):
        return "parse"
    return None


def markup_kept(rot):
    """Neither what the row keeps nor what moved leaves markdown open that was not open before."""
    before, after = set(balanced(rot["body"])[1]), [rot["new"]] + rot["texts"]
    return (all(set(balanced(t)[1]) <= before for t in after)
            and sum(map(loose_underscores, after)) <= loose_underscores(rot["body"]))


def rebuilds(rot):
    """The kept and the moved text are the old row, in order, and only space was dropped."""
    segs = rot["segs"]
    return ("".join(t for kind, t in segs if kind != "add") == rot["body"]
            and "".join(t for kind, t in segs if kind in ("keep", "add"))
            == "\n".join(uncr(ln) for ln in rot["repl"])
            and not any(t.strip() for kind, t in segs if kind == "drop"))


def one_pointer(rot, text):
    """The row points at the archive: by the pointers it kept, or else by exactly one new one."""
    kept = "".join(t for kind, t in rot["segs"] if kind == "keep").count(text)
    return rot["new"].count(text) == max(1, kept)


def owns_lines(rows, row_of, rotations):
    """Every line a changed row keeps still belongs to that row."""
    shift = 0
    for rot in sorted(rotations, key=lambda r: r["a"]):
        start, n = rot["a"] - shift, len(rot["repl"])
        if any(row_of[k] is not rows[rot["index"]] for k in range(start, start + n)):
            return False
        shift += rot["c"] - rot["a"] + 1 - n
    return True


def open_context(dc, rl, docket_raw, docket_path, archive_path, root, docket_rel):
    """What the open-row functions share: the parsed docket, its names and the pointer."""
    ptr_rel = os.path.relpath(str(archive_path), str(docket_path.parent)).replace("\\", "/")
    return types.SimpleNamespace(
        dc=dc, rl=rl, root=root, docket_rel=docket_rel, docket_dir=docket_path.parent,
        archive_dir=archive_path.parent, ptr=pointer("history", ptr_rel),
        smap=dc._status_map(dc._load_config(root)[0]),      # the project's own status marks
        d=read_docket(dc, rl, docket_raw, docket_rel, root))


def plan_open(ctx, select, *, archive_path, archive_raw, archive_rel, date_text):
    """Everything an open-row run would do, as data. Nothing touches disk here."""
    d = ctx.d
    rots, left, stays, none = select(ctx)
    name = Path(ctx.docket_rel).name
    header = ["# History of open docket rows %s %s" % (DASH, name), "",
              "Older text of OPEN rows, moved out of [`%s`](%s) by update-context's "
              "`rotate-docket.py`. Each text is moved verbatim (relative links re-pointed for "
              "this directory); its row stays in the docket with a pointer here."
              % (name, back_link(ctx.docket_dir, ctx.docket_rel, archive_path)), ""]
    block = []
    for rot in rots:
        block += ["## Moved %s %s history of open row %s" % (date_text, DASH, rot["row"]["id"]),
                  "", rot["archived_body"], ""]
    new_archive_raw, dest_eol = archive_with(archive_raw, archive_rel, d.text, header, block)
    new_lines = spliced(d.lines, rots)
    return {
        "mode": "open", "text": d.text, "lines": d.lines, "rows": d.rows, "rotations": rots,
        "left": left, "stays": stays, "none": none, "cfg_err": d.cfg_err,
        "n_id_rows": sum(1 for r in d.rows if is_id_row(r)),
        "n_open": sum(1 for r in d.rows if is_id_row(r) and r["state"] == "open"),
        "new_lines": new_lines, "new_docket_raw": encode("\n".join(new_lines), d.bom),
        "new_archive_raw": new_archive_raw, "archive_raw": archive_raw, "dest_eol": dest_eol,
        "original_docket_raw": d.raw, "pointer": ctx.ptr.strip(),
        "converted": sum(t.count("\n") for rot in rots for t in rot["texts"]
                         if d.lines[rot["a"]].endswith("\r") != (dest_eol == "\r\n")),
        "link_changes": [x for rot in rots for x in rot["links"]],
        "link_unresolved": [x for rot in rots for x in rot["unresolved"]],
    }


# --------------------------------------------------------------------------------------
# Checks (both directions, before anything is written)
# --------------------------------------------------------------------------------------

def seq(rows):
    """Every row's identity, state and grammar, in order. A row with no docket-wide id is named
    by its line number, which a removed line above it changes, so its head stands in for it."""
    return [(r["head"] if r["key"].startswith("@") else r["id"], r["state"], r["grammar"])
            for r in rows]


def outside_unchanged(lines, new_lines, rotations):
    """Every line outside a moved row survives byte-identically and in order, and each
    moved row's lines are replaced by exactly its own replacement (its stub, or what an open
    row keeps)."""
    rots = sorted(rotations, key=lambda r: r["a"])
    moved = set()
    for rot in rots:
        moved.update(range(rot["a"], rot["c"] + 1))
    kept_old = [ln for i, ln in enumerate(lines) if i not in moved]
    repl_at, want, shift = [], [], 0
    for rot in rots:
        start = rot["a"] - shift
        repl_at.extend(range(start, start + len(rot["repl"])))
        want.extend(rot["repl"])
        shift += rot["c"] - rot["a"] + 1 - len(rot["repl"])
    if any(i >= len(new_lines) for i in repl_at):
        return False
    at = set(repl_at)
    kept_new = [ln for i, ln in enumerate(new_lines) if i not in at]
    return kept_old == kept_new and [new_lines[i] for i in repl_at] == want


def stub_left(rot):
    """What a stub leaves open. A loose underscore the row already had (a bare '_name') is the
    row's own; one more than the row had is a cut."""
    left = set(balanced(uncr(rot["stub"]))[1])
    if loose_underscores(rot["stub"]) <= loose_underscores(rot["body"]):
        left.discard("underscore")
    return left


def checks(dc, pl, root, docket_rel, archive_rel):
    out = []
    rows, rots, is_open = pl["rows"], pl["rotations"], pl["mode"] == "open"
    new_rows, row_of, _l, _e = dc.parse_bytes(pl["new_docket_raw"], root=root, kind="docket",
                                              rel=docket_rel)
    out.append(("the docket still reads as the same rows, ids and states, in order",
                seq(rows) == seq(new_rows)))
    idx = set() if is_open else {rot["index"] for rot in rots}
    if not is_open:
        out.append(("every moved row now reads as a stub",
                    len(new_rows) == len(rows) and all(new_rows[i]["stub"] for i in idx)))
    out.append(("no other row became or stopped being a stub",
                len(new_rows) == len(rows) and all(new_rows[i]["stub"] == rows[i]["stub"]
                                                   for i in range(len(rows)) if i not in idx)))
    out.append(("every line outside a moved row is unchanged, in order",
                outside_unchanged(pl["lines"], pl["new_lines"], rots)))
    arch_lf = lf(pl["new_archive_raw"].decode("utf-8", errors="replace"))
    if is_open:
        out.append(("every line a changed row keeps still belongs to it",
                    len(new_rows) == len(rows) and owns_lines(new_rows, row_of, rots)))
        out.append(("the kept and the moved text are the old row exactly, in order",
                    all(rebuilds(rot) for rot in rots)))
        out.append(("no kept or moved text leaves markdown open that was not open before",
                    all(markup_kept(rot) for rot in rots)))
        out.append(("no moved text is left in its row",
                    not any(t in rot["new"] for rot in rots for t in rot["texts"])))
        out.append(("every changed row holds a pointer to this archive, and at most one is new",
                    all(one_pointer(rot, pl["pointer"]) for rot in rots)))
        out.append(("every moved text is in the archive (CR before LF ignored)",
                    all(lf(t) in arch_lf for rot in rots
                        for t in rot["archived"] + [rot["archived_body"]])))
    else:
        bad = [rot["row"]["id"] for rot in rots if stub_left(rot)]
        out.append(("every new stub leaves no bold, italic, code, comment, bracket or "
                    "parenthesis open" + (" (open in %s)" % ", ".join(bad) if bad else ""),
                    not bad))
        new_docket_lf = lf(pl["new_docket_raw"].decode("utf-8", errors="replace"))
        out.append(("no moved row's body is left in the docket",
                    not any(rot["body"] in new_docket_lf for rot in rots)))
        out.append(("every moved row is in the archive (CR before LF ignored)",
                    all(lf(rot["archived_body"]) in arch_lf for rot in rots)))
    old_blank = sum(1 for ln in pl["lines"] if blank(ln))
    new_blank = sum(1 for ln in pl["new_lines"] if blank(ln))
    interior = sum(sum(map(blank, rot["body"].split("\n"))) - sum(map(blank, rot["repl"]))
                   for rot in rots)
    out.append(("blank lines change only by those inside moved rows",
                old_blank - new_blank == interior))
    if pl["archive_raw"] is not None:
        out.append(("the archive's existing bytes are untouched (append only)",
                    pl["new_archive_raw"].startswith(pl["archive_raw"].rstrip(b"\r\n"))))
        old_a = dc.parse_bytes(pl["archive_raw"], root=root, kind="archive", rel=archive_rel)[0]
    else:
        old_a = []
    new_a = dc.parse_bytes(pl["new_archive_raw"], root=root, kind="archive", rel=archive_rel)[0]
    old_ids, new_ids = ([r["id"] for r in x if r["grammar"] in ID_GRAMMARS] for x in (old_a, new_a))
    if is_open:
        # A row id in the archive would read as "already in an archive" when the row closes.
        out.append(("the archive gained no docket row", new_ids == old_ids))
    else:
        out.append(("the archive gained exactly the moved rows, in order",
                    new_ids[len(old_ids):] == [rot["row"]["id"] for rot in rots]))
    return out


# --------------------------------------------------------------------------------------
# Writing (the contract's order, with rollback)
# --------------------------------------------------------------------------------------

def atomic_write_bytes(path, data):
    """Temp sibling, read back, replace -- the real file is never opened for writing.

    The same contract as the central atomic_write_text (G#651), in bytes so line endings
    survive exactly; that helper is not installed with skills, so it cannot be imported.
    """
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        with open(tmp, "rb") as fh:
            if fh.read() != data:
                raise IOError("temp file did not round-trip; %s left untouched" % path)
        os.replace(tmp, str(path))
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def restore(path, raw):
    if raw is None:
        try:
            Path(path).unlink()
        except FileNotFoundError:
            pass
    else:
        atomic_write_bytes(path, raw)


def apply(dc, pl, *, docket_path, archive_path, root, docket_rel, archive_rel):
    """Write in the contract's order. Returns (ok, message); an OS error never escapes.

    Each file is compared with the bytes this plan was made from immediately before it is
    replaced, and a rollback only puts back bytes THIS run wrote -- never over a write that
    another session made in between.
    """
    docket_path, archive_path = Path(docket_path), Path(archive_path)

    def archive_now():
        return archive_path.read_bytes() if archive_path.exists() else None

    def undo_archive(why, docket_note="docket untouched"):
        if archive_now() not in (pl["new_archive_raw"], data):
            return False, (why + "; the archive changed again after this run wrote it, so it "
                           "was NOT restored -- check it; " + docket_note)
        try:
            restore(archive_path, pl["archive_raw"])
        except OSError as e:
            return False, why + "; restoring the archive failed too (%s) -- check it" % e
        return False, why + "; archive restored, " + docket_note

    if docket_path.read_bytes() != pl["original_docket_raw"]:
        return False, "the docket changed on disk after it was read (another session?); re-run"
    if archive_now() != pl["archive_raw"]:
        return False, "the archive changed on disk after it was read (another session?); re-run"
    data = pl["new_archive_raw"]
    if _FAULT == "archive-short":           # selftest only: the re-read below must catch it
        data = data[:-40]
    try:
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(archive_path, data)
    except OSError as e:
        return False, "could not write the archive (%s); nothing changed" % e
    raw_back = archive_now() or b""
    back = lf(raw_back.decode("utf-8", errors="replace"))
    missing = [rot["row"]["id"] for rot in pl["rotations"]
               if lf(rot["archived_body"]) not in back]
    if pl["archive_raw"] is not None and not raw_back.startswith(pl["archive_raw"].rstrip(b"\r\n")):
        missing.append("its earlier bytes")
    if missing:
        return undo_archive("the archive re-read from disk is missing %s" % ", ".join(missing))
    if _FAULT == "docket-changes":          # selftest only: another session edits the docket now
        docket_path.write_bytes(docket_path.read_bytes() + b"- **#99** added by another session\n")
    if docket_path.read_bytes() != pl["original_docket_raw"]:
        return undo_archive("the docket changed while the archive was written (another session?)")
    try:
        if _FAULT == "docket-raise":        # selftest only: a sharing violation on the docket
            raise PermissionError(13, "simulated: the docket is open in another program")
        atomic_write_bytes(docket_path, pl["new_docket_raw"])
    except OSError as e:
        return undo_archive("could not write the docket (%s)" % e)
    got = docket_path.read_bytes()
    if got != pl["new_docket_raw"]:
        return False, ("the docket changed right after this run wrote it (another session?); "
                       "neither file was restored, so that write is not overwritten -- check that "
                       "what moved is in %s and only a stub or a pointer is left in %s"
                       % (archive_path.name, docket_path.name))
    after = dc.parse_bytes(got, root=root, kind="docket", rel=docket_rel)[0]
    if seq(after) != seq(pl["rows"]):
        try:
            atomic_write_bytes(docket_path, pl["original_docket_raw"])
        except OSError as e:
            return False, ("the docket re-parse did not match and restoring it failed (%s) -- "
                           "check it" % e)
        return undo_archive("the docket re-parse did not match", "docket restored")
    return True, "%s and rewrote %s" % (archive_path.name, docket_path.name)


# --------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------

def git_root(start):
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=str(start),
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=20)
        if out.returncode == 0 and out.stdout.strip():
            return Path(out.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def find_docket(dc, root):
    files = [f for f in dc.discover(project="root:%s" % root) if f["kind"] == "docket"]
    with_rows = []
    for f in files:
        raw = Path(f["path"]).read_bytes()
        rows = dc.parse_bytes(raw, root=root, kind="docket", rel=Path(f["path"]).name)[0]
        if any(r["grammar"] in ID_GRAMMARS and not r["key"].startswith("@") for r in rows):
            with_rows.append(Path(f["path"]))
    if len(with_rows) == 1:
        return with_rows[0]
    if not with_rows:
        raise EnvError("could not rotate: no docket file with row ids found under %s "
                       "(pass --docket)" % root)
    raise EnvError("could not rotate: several docket files under %s -- pass --docket one of: %s"
                   % (root, ", ".join(str(p) for p in with_rows)))


def read_summary(path):
    """The summary file's one line of text."""
    p = Path(path)
    if not p.is_file():
        raise EnvError("could not rotate: the summary file %s is not a file" % path)
    text = lf(decode(p.read_bytes(), p.name)[0]).strip()
    if not text or "\n" in text:
        raise EnvError("could not rotate: the summary file %s must hold one line of text" % path)
    if not balanced(text)[0]:
        raise EnvError("could not rotate: the summary leaves markdown open (%s)"
                       % ", ".join(balanced(text)[1]))
    return text


def run(args):
    dc, rl = load_deps()
    if args.docket:
        docket_path = Path(args.docket).resolve()
        if not docket_path.is_file():
            raise EnvError("could not rotate: %s is not a file" % args.docket)
        root = Path(args.root).resolve() if args.root else (
            git_root(docket_path.parent) or Path.cwd().resolve())
    else:
        root = Path(args.root).resolve() if args.root else (git_root(Path.cwd()) or Path.cwd().resolve())
        docket_path = find_docket(dc, root)
    stamp = args.stamp or datetime.date.today().strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-\d{2}", stamp):
        raise EnvError("--stamp must be YYYY-MM, got %r" % stamp)
    kind = "closed" if args.mode == "closed" else "history"
    archive_path = (Path(args.archive).resolve() if args.archive else
                    docket_path.parent / "archive" / ("%s-%s-%s.md" % (docket_path.stem, kind, stamp)))
    try:
        docket_rel = docket_path.relative_to(root).as_posix()
    except ValueError:
        docket_rel = docket_path.name
    try:
        archive_rel = archive_path.relative_to(root).as_posix()
    except ValueError:
        archive_rel = archive_path.name

    if args.repair_links:
        return repair_links(docket_path.parent, archive_path.parent, apply_=args.apply)

    docket_raw = docket_path.read_bytes()
    archive_raw = archive_path.read_bytes() if archive_path.exists() else None
    date_text = args.date or datetime.date.today().isoformat()
    paths = dict(docket_path=docket_path, archive_path=archive_path, root=root,
                 docket_rel=docket_rel, archive_rel=archive_rel)
    if args.mode != "closed":
        ctx = open_context(dc, rl, docket_raw, docket_path, archive_path, root, docket_rel)
        if args.mode == "span":
            summary = read_summary(args.summary_file)
            until = None if args.until_end else lf(args.until_text)
            select = lambda ctx: ([select_span(ctx, args.row, lf(args.from_text),
                                               until, summary, until_end=args.until_end)], {}, [], [])
        else:
            select = lambda ctx: select_history(ctx, args.row, args.keep or KEEP)
        pl = plan_open(ctx, select, archive_path=archive_path, archive_raw=archive_raw,
                       archive_rel=archive_rel, date_text=date_text)
        report_open(pl, docket_path, archive_path, root, args.keep or KEEP)
        return finish(dc, pl, args.apply, "no open row has an older update that can move (see above)",
                      **paths)
    files = [Path(f["path"]) for f in dc.discover(project="root:%s" % root)
             if f["kind"] == "archive"]
    if archive_path.exists() and all(os.path.normcase(str(p.resolve())) !=
                                     os.path.normcase(str(archive_path)) for p in files):
        files.append(archive_path)
    archived = archived_ids(dc, root, files)
    pl = plan(dc, rl, docket_raw=docket_raw, docket_rel=docket_rel,
              docket_dir=docket_path.parent, root=root, archive_path=archive_path,
              archive_raw=archive_raw, archive_rel=archive_rel, archived=archived,
              date_text=date_text, min_bytes=MIN_BYTES if args.min_bytes is None else args.min_bytes)
    pl["original_docket_raw"] = docket_raw
    report(pl, docket_path, archive_path, len(files), root)
    return finish(dc, pl, args.apply, "no closed row is eligible (see 'kept' above)", **paths)


def finish(dc, pl, write, nothing, *, docket_path, archive_path, root, docket_rel, archive_rel):
    """Every check, then the write when it is asked for: the same end for every mode."""
    res = checks(dc, pl, root, docket_rel, archive_rel)
    print()
    for name, ok in res:
        print("%s %s" % ("PASS" if ok else "FAIL", name))
    failed = [n for n, ok in res if not ok]
    print()
    if not pl["rotations"]:
        print("EFFECT   nothing to rotate: %s" % nothing)
        return 1 if failed else 0
    if failed:
        print("REFUSING TO WRITE - %d check(s) failed: %s" % (len(failed), "; ".join(failed)))
        return 1
    if not write:
        print("DRY RUN - nothing written. Re-run with --apply.")
        return 0
    ok, msg = apply(dc, pl, docket_path=docket_path, archive_path=archive_path, root=root,
                    docket_rel=docket_rel, archive_rel=archive_rel)
    print(("WROTE " if ok else "REFUSED - ") + msg)
    return 0 if ok else 1


def eol_name(e):
    return "CRLF" if e == "\r\n" else "LF"


def report_files(pl, docket_path, archive_path, root):
    """Where the text comes from and where it goes."""
    rel = lambda p: os.path.relpath(str(p), str(root)).replace("\\", "/")
    print("docket:      %s  (%s bytes, %s)" % (rel(docket_path),
                                               format(len(pl["original_docket_raw"]), ","),
                                               eol_name(eol_of(pl["text"]))))
    if pl["archive_raw"] is None:
        print("archive:     %s  (NEW)" % rel(archive_path))
    else:
        print("archive:     %s  (APPEND to %s bytes, %s)" % (rel(archive_path),
                                                            format(len(pl["archive_raw"]), ","),
                                                            eol_name(pl["dest_eol"])))


def report_effect(pl):
    """What the move converts, re-points, and does to the two files' sizes."""
    if pl["converted"]:
        print("line ends:   %d moved line(s) converted to %s to match the archive"
              % (pl["converted"], eol_name(pl["dest_eol"])))
    print("links:       %d re-pointed for the archive dir, %d resolve nowhere (left as is)"
          % (len(pl["link_changes"]), len(set(pl["link_unresolved"]))))
    for o, n in pl["link_changes"][:6]:
        print("             %s -> %s" % (o, n))
    b_old, b_new = len(pl["original_docket_raw"]), len(pl["new_docket_raw"])
    print("docket:      %s -> %s bytes (%+d)" % (format(b_old, ","), format(b_new, ","),
                                                  b_new - b_old))
    print("archive:     %s -> %s bytes" % (format(len(pl["archive_raw"] or b""), ","),
                                           format(len(pl["new_archive_raw"]), ",")))


def size(text):
    return format(len(text.encode("utf-8")), ",")


def report_open(pl, docket_path, archive_path, root, keep):
    report_files(pl, docket_path, archive_path, root)
    if pl["cfg_err"]:
        print("config:      %s" % pl["cfg_err"])
    print("rows:        %d with an id, %d of them open" % (pl["n_id_rows"], pl["n_open"]))
    rots = pl["rotations"]
    texts = [t for rot in rots for t in rot["texts"]]
    print("moving:      %d text(s) of %d open row(s), %s bytes"
          % (len(texts), len(rots), size("".join(texts))))
    for rot in rots:
        print("  %s (line %d): %s bytes, the row keeps %s of %s"
              % (rot["row"]["id"], rot["a"] + 1, size("".join(rot["texts"])), size(rot["new"]),
                 size(rot["body"])))
        for date, line, text in rot["names"]:
            print("    update %s, line %d, %s bytes: %s" % (date, line, size(text),
                                                            " ".join(text.split())[:90]))
        if not rot["names"]:
            for t in rot["texts"]:
                flat = " ".join(t.split())
                line = rot["a"] + 1 + rot["body"].count("\n", 0, rot["body"].find(t))
                print("    span from line %d, %s bytes" % (line, size(t)))
                print("    starts: %s" % flat[:110])
                print("    ends:   %s" % flat[-110:])
                print("    keeps:  %s" % "".join(x for k, x in rot["segs"] if k == "add").strip())
    for key, label in STAYS:
        v = ["%s %s" % (rid, date) for rid, date, why in pl["stays"] if why == key]
        if v:
            print("stay:        %4d update(s) %s  %s" % (len(v), label, ", ".join(v[:12])
                                                        + (" ..." if len(v) > 12 else "")))
    for key, label in LEFT_ALONE:
        v = pl["left"].get(key) or []
        if v:
            print("left alone:  %4d row(s): %s  %s" % (len(v), label, " ".join(v[:12])
                                                       + (" ..." if len(v) > 12 else "")))
    if pl["none"]:
        print("no change:   %4d open row(s) have no dated update older than their newest %d"
              % (len(pl["none"]), keep))
    for x in sorted(set(pl["link_unresolved"]))[:12]:
        print("unresolved:  %s resolves nowhere (left as is)" % x)
    report_effect(pl)


def report(pl, docket_path, archive_path, n_archives, root):
    report_files(pl, docket_path, archive_path, root)
    print("stub style:  %s  (existing stubs: %s)" % (
        pl["style"], ", ".join("%s %d" % kv for kv in pl["style_counts"].items())))
    if pl["cfg_err"]:
        print("config:      %s" % pl["cfg_err"])
    print("rows:        %d with an id; archives read: %d" % (pl["n_id_rows"], n_archives))
    ids = [rot["row"]["id"] for rot in pl["rotations"]]
    print("rotating:    %d%s" % (len(ids), ("  " + " ".join(ids)) if ids else ""))
    labels = (("stub", "already a stub"), ("archived", "already in an archive"),
              ("ruling", "carry a standing ruling (stay live)"),
              ("decision", "carry a standing decision (stay live)"),
              ("reopened", "closed head but an open line in the body (stay live)"),
              ("small", "under %d bytes (a stub would save too little)" % pl["min_bytes"]),
              ("short", "already shorter than their stub"),
              ("fence", "a code fence or HTML comment crosses the row (not guessed at)"),
              ("ambiguous", "markdown does not end the row cleanly (not guessed at)"),
              ("split", "rows whose lines are not contiguous"),
              ("unknown", "state unknown (no status, or glyph and word disagree)"),
              ("open", "open"))
    for key, label in labels:
        v = pl["skipped"][key]
        if v:
            shown = " ".join(v[:12]) + (" ..." if len(v) > 12 else "")
            print("kept:        %4d %s%s" % (len(v), label,
                                            "" if key in ("stub", "small", "short", "open")
                                            else "  " + shown))
    report_effect(pl)


def repair_links(docket_dir, archive_dir, apply_):
    """Re-point relative links in existing archive files that older rotations moved as is."""
    total, files = 0, 0
    for p in sorted(Path(archive_dir).glob("*.md")):
        raw = p.read_bytes()
        text, bom = decode(raw, p.name)
        out, changed, unres = rewrite_links(text, docket_dir, archive_dir, source_first=False)
        if changed:
            files += 1
            total += len(changed)
            print("%s: %d link(s) re-pointed" % (p.name, len(changed)))
            for o, n in changed[:8]:
                print("    %s -> %s" % (o, n))
            if apply_:
                atomic_write_bytes(p, encode(out, bom))
        if unres:
            print("%s: %d link(s) resolve nowhere (left as is)" % (p.name, len(set(unres))))
    print("\nre-pointed %d link(s) across %d file(s)%s"
          % (total, files, "" if apply_ else " (DRY RUN, nothing written)"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--docket", help="the docket file (default: the project's only docket file)")
    ap.add_argument("--archive", help="archive file (default: <docket dir>/archive/"
                                      "<stem>-closed-<YYYY-MM>.md, or -history- for an open row)")
    ap.add_argument("--root", help="project root (default: the docket's git top level)")
    ap.add_argument("--stamp", help="archive month, YYYY-MM (default: this month)")
    ap.add_argument("--date", help="date for the archive heading (default: today)")
    ap.add_argument("--min-bytes", type=int,
                    help="closed rows smaller than this stay live (default %d)" % MIN_BYTES)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="write (default is a dry run)")
    g.add_argument("--dry-run", action="store_true", help="report only; write nothing (default)")
    g.add_argument("--selftest", action="store_true", help="run the built-in fixtures")
    ap.add_argument("--repair-links", action="store_true",
                    help="re-point links in existing archive files (dry run unless --apply)")
    o = ap.add_argument_group("an open row's history")
    o.add_argument("--row", metavar="ID", help="the open row, as the docket writes its id ('#275')")
    o.add_argument("--from", dest="from_text", metavar="TEXT",
                   help="where the span starts: text the row holds exactly once")
    o.add_argument("--until", dest="until_text", metavar="TEXT",
                   help="where the span stops: this text stays in the row")
    o.add_argument("--until-end", action="store_true",
                   help="run the span to the end of the row (instead of --until)")
    o.add_argument("--summary-file", metavar="FILE", help="the one line the span leaves behind")
    o.add_argument("--open-history", action="store_true",
                   help="move older dated updates of every open row, or of --row")
    o.add_argument("--keep", type=int, metavar="N",
                   help="newest updates each row keeps (default %d)" % KEEP)
    args = ap.parse_args(argv)
    args.mode = mode_of(args, ap.error)
    try:
        if args.selftest:
            return selftest()
        return run(args)
    except EnvError as e:
        print(str(e), file=sys.stderr)
        return 2
    except Refused as e:
        print("REFUSED - %s; nothing written" % e)
        return 1


def mode_of(args, error):
    """'closed', 'span' or 'history'. A flag of one mode beside another's is a usage error."""
    span = {"--from": args.from_text, "--until": args.until_text,
            "--summary-file": args.summary_file}
    until_end = getattr(args, "until_end", False)
    if args.open_history:
        mode = "history"
        given = [k for k, v in span.items() if v is not None] + (["--until-end"] if until_end else [])
        if given:
            error("--open-history finds its own text: drop %s" % ", ".join(given))
    elif args.row is not None or until_end or any(v is not None for v in span.values()):
        mode = "span"
        if until_end and args.until_text is not None:
            error("give --until TEXT or --until-end, not both")
        req = {k: v for k, v in span.items() if not (until_end and k == "--until")}
        missing = [k for k, v in dict(req, **{"--row": args.row}).items() if not v]
        if missing:
            error("a span needs --row, --from, --until (or --until-end) and --summary-file "
                  "(missing or empty: %s); or use --open-history" % ", ".join(missing))
    else:
        mode = "closed"
    if args.keep is not None and (mode != "history" or args.keep < 1):
        error("--keep is a number of 1 or more, and only --open-history takes it")
    if mode != "closed" and (args.repair_links or args.min_bytes is not None):
        error("--repair-links and --min-bytes are for closed rows, not an open row's history")
    return mode


# --------------------------------------------------------------------------------------
# Selftest: every arm is discriminating -- each would fail on the defect it names.
# --------------------------------------------------------------------------------------

def selftest_open(expect, dc, rl, tmp):
    """The two open-row modes, driven through main() as a wrap would call them."""
    global _FAULT
    OPEN, HIST = "\U0001F7E1 **OPEN " + DASH + " ", "archive/roadmap-history-2026-11.md"
    PTR = "[older history %s `%s`](%s)" % (ARROW, HIST, HIST)

    def make(name, docket, **more):
        root = tmp / ("o-" + name)
        root.mkdir()
        (root / "roadmap.md").write_bytes(docket.encode("utf-8"))
        (root / "notes.md").write_bytes(b"x")
        (root / "summary.txt").write_bytes("Two tries, in the archive.\r\n".encode("utf-8"))
        for rel, data in more.items():
            (root / rel).write_bytes(data)
        return root

    def cli(root, *args):
        out = io.StringIO()
        base = ["--docket", str(root / "roadmap.md"), "--root", str(root), "--date", "2026-11-24"]
        if "--stamp" not in args:
            base += ["--stamp", "2026-11"]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                rc = main(base + list(args))
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue()

    def files(root):
        return {p.relative_to(root).as_posix(): p.read_bytes()
                for p in sorted(root.rglob("*")) if p.is_file()}

    def text(root, rel="roadmap.md"):
        p = root / rel
        return p.read_bytes().decode("utf-8") if p.is_file() else ""

    def span(root, rid, frm, until, *more):
        return cli(root, "--row", rid, "--from", frm, "--until", until, "--summary-file",
                   str(root / "summary.txt"), *more)

    # ---- one mode's flags beside another's
    s0 = make("flags", "# D\n\n- **#1** " + OPEN + "x.** One. Two. Three.\n")
    summary = ["--summary-file", str(s0 / "summary.txt")]
    usage = [
        ("span: a missing --summary-file", ["--row", "#1", "--from", "One", "--until", "Two"]),
        ("span: an empty --from", ["--row", "#1", "--from", "", "--until", "Two"] + summary),
        ("span: --row alone", ["--row", "#1"]),
        ("span: --min-bytes", ["--row", "#1", "--from", "One", "--until", "Two", "--min-bytes",
                               "5"] + summary),
        ("span: --repair-links", ["--row", "#1", "--from", "One", "--until", "Two",
                                  "--repair-links"] + summary),
        ("span: --keep", ["--row", "#1", "--from", "One", "--until", "Two", "--keep", "1"] + summary),
        ("history: --from", ["--open-history", "--from", "One"]),
        ("history: --summary-file", ["--open-history"] + summary),
        ("history: --min-bytes", ["--open-history", "--min-bytes", "5"]),
        ("history: --repair-links", ["--open-history", "--repair-links"]),
        ("history: --keep 0", ["--open-history", "--keep", "0"]),
        ("closed: --keep", ["--keep", "2"]),
        ("closed: --until", ["--until", "Two"]),
        ("span: --until with --until-end", ["--row", "#1", "--from", "One", "--until", "Two",
                                            "--until-end"] + summary),
        ("span: empty --until with --until-end", ["--row", "#1", "--from", "One", "--until", "",
                                                  "--until-end"] + summary),
        ("span: --until-end missing --summary-file", ["--row", "#1", "--from", "One", "--until-end"]),
        ("span: --until-end alone", ["--until-end"]),
        ("history: --until-end", ["--open-history", "--until-end"]),
    ]
    for label, args in usage:
        before = files(s0)
        rc, out = cli(s0, *args)
        expect(rc == 2 and "usage:" in out and files(s0) == before,
               "open flags: %s is a usage error" % label)
    for label, data in (("a missing file", None), ("two lines", b"One.\nTwo.\n"), ("no text", b" \n"),
                        ("an open bold", b"It **reads three.\n")):
        root = make("sum-" + label.replace(" ", "-"),
                    "# D\n\n- **#1** " + OPEN + "x.** One. Two. Three.\n")
        (root / "summary.txt").unlink()
        if data is not None:
            (root / "summary.txt").write_bytes(data)
        before = files(root)
        rc, out = span(root, "#1", "Two", "Three", "--apply")
        expect(rc == 2 and "summary" in out and files(root) == before,
               "open flags: a summary file with %s is refused" % label)

    # ---- form A: a named span
    row32 = ("- **#32** " + OPEN + "the widget gate.** It reads three files. First try (see "
             "[notes](notes.md) and [gone](nowhere.md)): it read two. **Second try:** it read three,"
             " with `a flag` and [a link](notes.md) set. Next: wire it, then wire it in.\n"
             "  - step one is done\n"
             "  - \U0001F7E2 **step two:** still open\n")
    docket_s = ("# Docket\n\n<!-- last assigned: #41 -->\n\n"
                "- **#31** \U0001F7E2 **OPEN " + DASH + " another row.** It says nothing here.\n" + row32
                + "- **#33** ✅ **DONE 2026-09-01 " + DASH + " shipped.**\n"
                "- **#34** \U0001F7E1 **OPEN.** " + ELLIPSIS + " **[full row " + ARROW + " `archive/"
                "roadmap-closed-2026-09.md`](archive/roadmap-closed-2026-09.md)**\n"
                "- **#35** " + OPEN + "one of two.** First try here. **Second try:** there.\n"
                "- **#35** " + OPEN + "two of two.**\n"
                "- **#36** ⛔ **WONT " + DASH + " unclear.**\n")
    sa = make("span", docket_s)
    frm, until = "First try (see", "**Second try:**"
    moved = "First try (see [notes](../notes.md) and [gone](nowhere.md)): it read two. "
    before = files(sa)
    rc, out = span(sa, "#32", frm, until)
    expect(rc == 0 and files(sa) == before and "DRY RUN" in out,
           "span: a dry run changes nothing on disk")
    expect("span from line 6, %d bytes" % len(moved.replace("../", "")) in out and HIST in out
           and "starts: First try (see" in out,
           "span: the dry run prints the span, its bytes and the destination")
    expect("nowhere.md resolves nowhere" in out, "span: a link that resolves nowhere is reported")
    refusals = [
        ("the --from text is not in the row", ("#32", "Third try", until), "not in #32"),
        ("the --until text is not in the row", ("#32", frm, "Third try"), "not in #32"),
        ("the --from text is in the row twice", ("#32", "wire it", until), "more than once"),
        ("the --until text is in the row twice", ("#32", frm, "wire it"), "more than once"),
        ("--until comes before --from", ("#32", until, frm), "comes before"),
        ("--until starts inside --from", ("#32", frm, "(see"), "inside the --from"),
        ("a row id that is missing", ("#99", frm, until), "no row #99"),
        ("a closed row", ("#33", "shipped", "**"), "#33 is closed"),
        ("a stub", ("#34", "full", "row"), "#34 is a stub"),
        ("a row id on two rows", ("#35", frm, until), "#35 is on 2 rows"),
        ("a row of unclear state", ("#36", "unclear", "."), "no clear open state"),
        ("the row's own id and marker", ("#32", "**#32**", until), "id and marker"),
        ("a cut inside a bold", ("#32", "widget gate", "First"), "(bold)"),
        ("a cut inside a code span", ("#32", "flag` and", "Next:"), "(code)"),
        ("a cut inside a link", ("#32", "link](notes.md) set", "Next:"), "(bracket)"),
        ("a cut inside a parenthesis", ("#32", "[notes]", until), "(paren)"),
        ("an end inside a later item", ("#32", "Next: wire it,", "is done"), "later item"),
        ("an --until item that starts inside --from",
         ("#32", "then wire it in.\n  - ", "step one is"), "item starts inside"),
    ]
    for label, (rid, f, u), needle in refusals:
        rc, out = span(sa, rid, f, u, "--apply")
        expect(rc == 1 and needle in out and "REFUSED" in out and files(sa) == before,
               "span refuses: %s" % label)
    rc, out = span(sa, "#32", frm, until, "--apply")
    want = docket_s.replace(moved.replace("../", ""), "Two tries, in the archive. " + PTR + " ")
    arch = text(sa, HIST)
    expect(rc == 0 and text(sa) == want,
           "span: the row keeps its text, the summary and one pointer; every other line is as it was")
    expect(arch.split("\n").count(moved) == 1,
           "span: the archive on disk holds the span byte for byte, its links re-pointed")
    expect("## Moved 2026-11-24 " + DASH + " history of open row #32" in arch,
           "span: the archive heading is dated and names the row")
    rows = lambda root: seq(dc.parse_bytes((root / "roadmap.md").read_bytes(), root=root)[0])
    expect(rows(sa) == seq(dc.parse_bytes(docket_s.encode("utf-8"), root=sa)[0]),
           "span: every row keeps its id and state in the re-parse")
    first = text(sa, HIST)
    rc, out = span(sa, "#32", "Next: wire it,", "\U0001F7E2 **step two:**", "--apply")
    expect(rc == 0 and first and text(sa, HIST).startswith(first.rstrip("\n"))
           and "Next: wire it, then wire it in.\n  - step one is done\n" in text(sa, HIST),
           "span: a second span is appended and the archive's earlier bytes are kept")
    expect(text(sa).count(PTR) == 1 and "set. Two tries, in the archive.\n  - \U0001F7E2 **step two:**"
           in text(sa), "span: a row that has the pointer gets no second one, and the item --until "
           "opens keeps its mark")

    root = make("elsewhere", docket_s)
    rc, out = span(root, "#32", frm, until, "--archive", str(root / "old" / "kept.md"), "--apply")
    expect(rc == 0 and moved in text(root, "old/kept.md")
           and "[older history %s `old/kept.md`](old/kept.md)" % ARROW in text(root)
           and not (root / "archive").exists(), "span: --archive names another destination")

    # closing the row later: the pointer is no stub and the history file holds no row id
    closed = text(sa).replace("- **#32** \U0001F7E1 **OPEN", "- **#32** ✅ **DONE").replace(
        "\U0001F7E2 **step two:** still open", "step two " + "is done. " * 80)
    (sa / "roadmap.md").write_bytes(closed.encode("utf-8"))
    files_a = [Path(f["path"]) for f in dc.discover(project="root:%s" % sa) if f["kind"] == "archive"]
    expect([p.name for p in files_a] == ["roadmap-history-2026-11.md"]
           and archived_ids(dc, sa, files_a) == set(),
           "closing later: the history archive is read, and holds no row id")
    rc, out = cli(sa, "--apply")
    expect(rc == 0 and "rotating:    1  #32" in out
           and "\n- **#32** ✅ **DONE" in text(sa, "archive/roadmap-closed-2026-11.md"),
           "closing later: the closed mode still rotates the row")
    root = make("line-end", "# D\n\n- **#40** " + OPEN + "x.** One part. Old part.\n  - sub one\n")
    rc, out = span(root, "#40", "Old part", "sub one", "--apply")
    row = text(root).split("\n")[2]
    (root / "roadmap.md").write_bytes(text(root).replace("\U0001F7E1 **OPEN", "✅ **DONE").replace(
        "sub one", "sub one " + "is done. " * 80).encode("utf-8"))
    rc2, out2 = cli(root)
    expect(rc == 0 and row.endswith(PTR) and rc2 == 0 and "rotating:    1  #40" in out2,
           "closing later: a pointer that ends the row's first line is no stub")

    # ---- --until-end: span through the row's end, keeping every --until refusal
    def span_end(root, rid, frm, *more):
        return cli(root, "--row", rid, "--from", frm, "--until-end", "--summary-file",
                   str(root / "summary.txt"), *more)

    ue_doc = (
        "# Docket\n\n"
        "- **#70** " + OPEN + "prepended row.** **2026-12-05:** newest stays. "
        "**2026-11-20:** older one (see [notes](notes.md)). **2026-11-10:** oldest at row end.\n"
        "- **#71** " + OPEN + "multi-item row.** Head stays.\n"
        "  - **2026-12-05:** newest sub-item stays.\n"
        "  - **2026-11-18:** older sub-item one moves.\n"
        "  - **2026-11-02:** oldest sub-item two moves.\n"
        "- **#72** " + OPEN + "ruled tail.** **2026-12-05:** newest. **2026-11-01:** Do not re-propose dark header.\n"
        "- **#73** " + OPEN + "decision tail.** **2026-12-05:** newest. **2026-11-01:** The owner chose CSV only.\n"
        "- **#74** " + OPEN + "bold cut.** **2026-12-05: open bold across cut** tail.\n"
        "- **#75** ✅ **DONE 2026-12-01 " + DASH + " closed.** Old tail.\n"
        "- **#76** \U0001F7E1 **OPEN.** " + ELLIPSIS + " **[full row " + ARROW
        + " `archive/roadmap-closed-2026-09.md`](archive/roadmap-closed-2026-09.md)**\n"
        "- **#77** ⛔ **WONT " + DASH + " unclear.** Old tail.\n"
        "- **#78** [NOTE] \U0001F7E1 One part. Old tail.\n"
    )
    sue = make("until-end", ue_doc)
    before_ue = files(sue)
    for label, (rid, f), needle in [
            ("a standing ruling inside the span", ("#72", "**2026-11-01:**"), "standing ruling"),
            ("an owner decision inside the span", ("#73", "**2026-11-01:**"), "standing decision"),
            ("a cut inside an open bold", ("#74", "across cut**"), "(bold)"),
            ("the row's own id and marker", ("#70", "- **#70**"), "id and marker"),
            ("text that holds the row's open state", ("#78", "\U0001F7E1 One part."), "no longer read as the same rows"),
            ("a closed row", ("#75", "Old tail."), "#75 is closed"),
            ("a stub", ("#76", "full row"), "#76 is a stub"),
            ("a row of unclear state", ("#77", "Old tail."), "no clear open state"),
            ("missing --from text", ("#70", "No such text"), "not in #70")]:
        rc, out = span_end(sue, rid, f, "--apply")
        expect(rc == 1 and needle in out and "REFUSED" in out and files(sue) == before_ue,
               "until-end refuses: %s" % label)
    rc, out = span_end(sue, "#70", "**2026-11-20:**", "--apply")
    expect(rc == 0 and "**2026-12-05:** newest stays. Two tries, in the archive. " + PTR + "\n" in text(sue)
           and "**2026-11-20:**" not in text(sue)
           and "**2026-11-20:** older one (see [notes](../notes.md)). **2026-11-10:** oldest at row end.\n"
           in text(sue, HIST),
           "until-end: moves a single-line row's tail updates, re-points links and leaves one pointer")
    rc, out = span_end(sue, "#71", "  - **2026-11-18:**", "--apply")
    expect(rc == 0
           and "  - **2026-12-05:** newest sub-item stays.\n  - Two tries, in the archive. " + PTR + "\n" in text(sue)
           and "**2026-11-18:**" not in text(sue) and "**2026-11-02:**" not in text(sue)
           and "  - **2026-11-18:** older sub-item one moves.\n  - **2026-11-02:** oldest sub-item two moves.\n"
           in text(sue, HIST),
           "until-end: moves multiple trailing sub-items of an open row")

    # ---- what a span may not take
    held = ("# D\n\n## Ruled out (owner rulings)\n\n"
            "- **#37** " + OPEN + "under a ruling heading.** One part. Two parts. Three parts.\n"
            "  - a plain sub-point of it, with four parts. Five parts.\n\n## Work\n\n"
            "- **#38** " + OPEN + "the price row.** Old text one. The price page is a dead lever. Old "
            "text two. The team chose the short form; the owner picked it, and the owner decided it. "
            "Old text three.\n  - the plain line. Old text four. Tail.\n"
            "- **#39** " + OPEN + "a list.** Do not re-propose:\n" + "".join(
                "  - the %s banner that was tried in the spring and taken down again\n" % w
                for w in "red green blue white black brown pink grey".split())
            + "  - the plain export\n  - the last one\n"
            "- **#41** " + OPEN + "a subject.** Plan B is a purple menu. Do not re-propose. Tail.\n"
            "- **#42** " + OPEN + "a label.** Text.\n  - **Standing rulings:** " + "One of them. " * 40
            + "The final ruling. The end.\n")
    sh = make("held", held)
    lever, decided = "The price page is a dead lever. ", "the owner picked it, and the owner decided"
    expect(rl.rulings_in_text("roadmap.md", lever)
           and not any(rx.search(lever) for rx in DECISION_RES)
           and not rl.rulings_in_text("roadmap.md", decided)
           and any(rx.search(decided) for rx in DECISION_RES),
           "held premise: each half of the screen reads only its own line")
    before = files(sh)
    for label, (rid, f, u), needle in [
            ("a standing ruling, naming the line", ("#38", "Old text one", "Old text two"),
             "line 10 of the docket carries a standing ruling"),
            ("an owner decision, naming the line", ("#38", "Old text two", "Old text three"),
             "line 10 of the docket carries a standing decision"),
            ("a row under a 'Ruled out' heading", ("#37", "One part", "Three parts"),
             "line 5 of the docket carries a standing ruling"),
            ("a sub-point of a row under a 'Ruled out' heading", ("#37", "with four", "Five parts"),
             "line 5 of the docket carries a standing ruling"),
            ("an item of a ruling's own list", ("#39", "the plain export", "the last one"),
             "line 12 of the docket carries a standing ruling"),
            ("the subject of a ruling whose marker stays", ("#41", "Plan B is", "Do not"),
             "line 23 of the docket carries a standing ruling"),
            ("the end of a long ruling label", ("#42", "The final ruling", "The end"),
             "line 25 of the docket carries a standing ruling")]:
        rc, out = span(sh, rid, f, u, "--apply")
        expect(rc == 1 and needle in out and files(sh) == before, "span refuses: %s" % label)
    rc, out = span(sh, "#38", "the plain line", "Tail", "--apply")
    expect(rc == 0 and "the plain line. Old text four. " in text(sh, HIST),
           "held: ... but plain text beside them in the same row moves")

    # ---- a part of a ruling or a decision is refused like the whole of it
    chose, dead = "The owner chose ", "The price page is a dead lever, "
    parts_of = ", ".join("component %d" % k for k in range(45))
    two = " Context one is a sentence. "
    longest = "Do not re-propose the pricing page, including " + parts_of + ", except for the export page."
    reaches = [
        ("decision: its last words", two + chose + "CSV only. Tail.", "CSV only.", "Tail."),
        ("decision: its first words", two + "The team lead and the owner chose CSV only. Tail.",
         "The team lead", "and the owner"),
        ("decision: past a ';'", two + chose + "CSV; No other format. Tail.", "No other format.", "Tail."),
        ("decision: past an abbreviation", two + chose + "Acme Inc. CSV only. Tail.", "CSV only.", "Tail."),
        ("decision: past an initial", two + chose + "Plan B. CSV only. Tail.", "CSV only.", "Tail."),
        ("decision: past an ellipsis", two + chose + "it... CSV only. Tail.", "CSV only.", "Tail."),
        ("decision: a lower-case rest", two + chose + "it. csv only. Tail.", "csv only.", "Tail."),
        ("decision: past a part's number", two + chose + "two: 1. CSV only. Tail.", "CSV only.", "Tail."),
        ("decision: a numbered part of it", two + chose + "two: 1. CSV. 2. Excel too. Tail.", "Excel too.",
         "Tail."),
        ("decision: a parenthesis after it", two + chose + "CSV. (Excel is out.) Tail.", "Excel is", "out.)"),
        ("decision: a quotation after it", two + 'The owner decided it. "Excel is out." Tail.', '"Excel',
         "Tail."),
        ("decision: an item after a middle dot", two + chose + "CSV. \u00b7 Excel too. Tail.", "Excel too.",
         "Tail."),
        ("decision: inside its parenthesis", two + chose + "CSV (one file. No other. Not two) for it. Tail.",
         "No other.", "Not two)"),
        ("decision: inside its quotation", two + 'The owner said "CSV only. No Excel ever. No more." Tail.',
         "No Excel ever.", "No more."),
        ("decision: inside its italics", two + "*The owner chose it. No Excel ever. No more.* Tail.",
         "No Excel ever.", "No more."),
        ("decision: a sentence that limits it", two + chose + "CSV. **Except** for one page. Tail.",
         "for one page.", "Tail."),
        ("decision: over a line's end", two + "The owner\n    chose CSV only. Tail.", "CSV only.", "Tail."),
        ("decision: its word in underscores", two + "The __owner__ chose CSV only. Tail.", "CSV only.", "Tail."),
        ("decision: an item under it", two + chose + "two:\n  - CSV. Excel too. Tail.", "Excel too.", "Tail."),
        ("decision: an item under an item under it", two + chose + "two:\n  - formats\n    - CSV. Excel "
         "too. Tail.", "Excel too.", "Tail."),
        ("decision: a line under it", two + "\n  " + chose + "two:\n  CSV. Excel too. Tail.", "Excel too.",
         "Tail."),
        ("decision: an item that limits the one above", two + "\n  - " + chose + "CSV.\n  - Except for one "
         "page. Tail.", "for one page.", "Tail."),
        ("ruling: an exception past the clip", two + longest + " Tail.", "except for the", "Tail."),
        ("ruling: a subject past the clip", two + "Plan B, including " + parts_of + ", is a menu. Do not "
         "re-propose. Tail.", "including component 0,", "component 9,"),
        ("ruling: its last words", two + dead + "and the old one too. Tail.", "and the old one too.", "Tail."),
        ("ruling: an item under it", two + "The dead levers:\n  - the menu. Too. Tail.", "Too.", "Tail."),
        ("ruling: a label's text beside a marker", two + "\n  - **Standing rulings:** Do not re-propose the "
         "menu. Keep the list. Tail.", "Keep the list.", "Tail."),
        ("ruling: a quotation cut open before it", two + 'Old "big page. Small" one. Other text. The long '
         "price page that was tried twice is a dead lever. Tail.", 'Old "big', "page. Small"),
    ]
    for k, (label, row, f, u) in enumerate(reaches):
        root = make("part-%d" % k, "# D\n\n- **#50** " + OPEN + "the row.**" + row + "\n\n## Next\n")
        before = files(root)
        rc, out = span(root, "#50", f, u, "--apply")
        expect(rc == 1 and "carries a standing " + label.split(":")[0] in out and files(root) == before,
               "span refuses: a part of a %s" % label)
    expect(len(rl.rulings_in_text("roadmap.md", longest)) == 1
           and "export" not in rl.rulings_in_text("roadmap.md", longest)[0]["fragment"],
           "part premise: rulings.py clips the long ruling before its exception")
    beside = [
        ("the sentence before a decision", two + chose + "CSV only. Tail.", "Context one", "The owner"),
        ("the sentence after a decision", two + chose + "CSV only. One more. Tail.", "One more.", "Tail."),
        ("the sentence after a quoted decision", two + 'The owner said "CSV only." One more. Tail.',
         "One more.", "Tail."),
        ("the sentence after a bold decision", two + "**The owner chose CSV. Only it.** One more. Tail.",
         "One more.", "Tail."),
        ("an item beside a decision's", two + "Notes:\n  - " + chose + "CSV.\n  - Old part. Tail.",
         "Old part.", "Tail."),
        ("the sentence after a long ruling", two + longest + " One more. Tail.", "One more.", "Tail."),
        ("the sentence before a long ruling", two + longest + " Tail.", "Context one", "Do not"),
    ]
    for k, (label, row, f, u) in enumerate(beside):
        root = make("beside-%d" % k, "# D\n\n- **#50** " + OPEN + "the row.**" + row + "\n\n## Next\n")
        rc, out = span(root, "#50", f, u, "--apply")
        expect(rc == 0 and "\n" + f in text(root, HIST) and f not in text(root),
               "span: %s moves" % label)
    items = ["Do not re-propose: " + " \u00b7 ".join("the %s banner" % w for w in ws.split()) for ws in (
        "red green blue", "red green white")]
    root = make("first", "# D\n\n- **#50** \U0001F7E1 Context one is a sentence. " + longest + " Tail.\n")
    rc, out = span(root, "#50", "one is", "a sentence", "--apply")
    expect(rc == 0 and "\none is" in text(root, HIST),
           "span: a part of a row's first sentence moves from beside a long ruling")
    counts = [ruling_counts([dict(rl.rulings_in_text("roadmap.md", x)[0], fragment="")]) for x in items]
    expect(counts[0] != counts[1], "rulings: two lists that differ in one item are not the same ruling")

    # ---- underscore emphasis
    under = [
        ("__so__", " Old one. __Old text. Tail.__ End.", "Old text.", "Tail."),
        ("_so_", " Old one. _Old text. Tail._ End.", "Old text.", "Tail."),
        ("__so__, the span all inside it", " Old one. __Two. Old text. Tail.__ End.", "Old text.", "Tail."),
        ("_so_, the span ending inside it", " Old one. Old text. _Two. Tail._ End.", "Old text.", "Tail."),
        ("_so_ over a line's end", " Old one. _Old text.\n    Tail._ End.", "Old text.", "Tail."),
        ("_so_ after a parenthesis that opens it", " Old one (_so far). Old text. Tail._ End.", "Old text.",
         "Tail."),
    ]
    for k, (label, row, f, u) in enumerate(under):
        root = make("under-%d" % k, "# D\n\n- **#51** " + OPEN + "x.**" + row + "\n\n## Next\n")
        before = files(root)
        rc, out = span(root, "#51", f, u, "--apply")
        expect(rc == 1 and "(underscore)" in out and files(root) == before,
               "span refuses: a cut inside %s" % label)
    names = ("Old one in file_name and `__init__` and __init__.py. Old text of a_b_c and `_x`. Tail of _private "
             "and other_name, a \\_ and [a_b](a_b_c.md), _whole_ and __all__ of it, after __dirname and x_.")
    root = make("names", "# D\n\n- **#51** " + OPEN + "x.** " + names + "\n\n## Next\n")
    rc, out = span(root, "#51", "Old text", "Tail of", "--apply")
    expect(rc == 0 and "Old text of a_b_c and `_x`." in text(root, HIST),
           "span: underscores inside words, code and names, and whole emphasis, stop no cut")
    root = make("sum-under", "# D\n\n- **#1** " + OPEN + "x.** One. Two. Three.\n")
    (root / "summary.txt").write_bytes(b"It __reads three.\n")
    before = files(root)
    rc, out = span(root, "#1", "Two", "Three", "--apply")
    expect(rc == 2 and "(underscore)" in out and files(root) == before,
           "open flags: a summary file with an open underscore emphasis is refused")
    for s in ("Context. __ Summary. Tail.__", "_Old text.", "__Old text. And", "Tail._ End", "a _b c", "x (_y) z"):
        expect("underscore" in balanced(s)[1], "balanced: rejects the loose underscore of %r" % s)
    for s in ("file_name and a_b_c", "`__init__` and `_x`", "__init__ and __init__.py", "_so_, __so__ and ___so___",
              "a _b __c d__ e_ f", "x \\_y", "[a](_b_c.md)", "a __ b _ c", "(_so_)", "snake_case_ish __so far__."):
        expect("underscore" not in balanced(s)[1], "balanced: accepts %r" % s)
    rot = {"body": "a _b. Two. Three", "new": "a _b. Three", "texts": ["Two."]}
    expect(markup_kept(rot) and not markup_kept(dict(rot, texts=["_Two."])),
           "markup kept: a loose name in the row is no licence for a second loose underscore")
    h, _t = stub_head("- **#19** \u2705 DONE " + "word " * 25 + "__so " + "far " * 60 + "gone.__ End")
    expect(balanced(h)[0] and "__so" not in h, "stub head: never cut inside an underscore emphasis")
    root = make("under-closed", "# D\n\n" + "".join(
        "- **#%d** \u2705 DONE %s%s%s\n" % (n, "word " * 25, mid, "far " * 200 + "gone")
        for n, mid in ((61, "x_ and _private now "), (62, "__so "))) + "  over__ the line's end.\n")
    rc, out = cli(root, "--apply")
    stubs = text(root).split("\n")[2:4]
    expect(rc == 0 and "rotating:    2  #61 #62" in out and "_private" in stubs[0],
           "closed: a loose name in a row's head stops no rotation")
    expect(rc == 0 and "__so" not in stubs[1],
           "closed: a stub is not cut inside an emphasis that closes on a later line")

    # ---- rows no text is cut out of
    body4 = "- **#40** " + OPEN + "x.** One part. Two parts. Three parts.\n"
    shapes = [
        ("a code fence", body4 + "  ```\n  code\n  ```\n", "fence"),
        ("a fence deep in a sub-item", body4 + "  - sub\n\n      ```\n      code\n      ```\n", "fence"),
        ("an HTML comment", body4 + "  <!-- a\n  comment -->\n", "fence"),
        ("a table", body4 + "  | a | b |\n  |---|---|\n  | 1 | 2 |\n", "table"),
        ("an unclean ending", body4 + "\nA column-0 paragraph.\n", "end the row cleanly"),
        ("two line endings", body4.replace("parts.\n", "parts.\r\n") + "  - sub\n  - sub two\n",
         "end in two different ways"),
    ]
    for label, row, needle in shapes:
        root = make("shape-" + label.replace(" ", "-"), "# D\n\n" + row + "\n## Next\n")
        before = files(root)
        rc, out = span(root, "#40", "Two parts", "Three parts", "--apply")
        expect(rc == 1 and "left alone" in out and needle in out and files(root) == before,
               "span refuses: a row with %s" % label)
    root = make("rowlike", "# D\n\n- **#40** " + OPEN + "x.** One part. **#31 note:** two. Three.\n")
    before = files(root)
    rc, out = span(root, "#40", "**#31 note:**", "Three", "--apply")
    expect(rc == 1 and "read as a docket row in the archive" in out and files(root) == before,
           "span refuses: text that would read as a row of the archive")
    root = make("state", "# D\n\n- **#40** [NOTE] \U0001F7E1 One part. Two parts.\n")
    before = files(root)
    rc, out = span(root, "#40", "\U0001F7E1 One part", "Two parts", "--apply")
    expect(rc == 1 and "no longer read as the same rows" in out and files(root) == before,
           "span refuses: text that holds the row's open state")
    root = make("sum-stub", "# D\n\n- **#40** " + OPEN + "x.** One part. Two parts. Three.\n")
    (root / "summary.txt").write_bytes(("See " + ARROW + " [archive](a.md).").encode("utf-8"))
    before = files(root)
    rc, out = span(root, "#40", "Two parts", "Three", "--apply")
    expect(rc == 1 and "no longer read as the same rows" in out and files(root) == before,
           "span refuses: a summary that would read as a stub's pointer")
    for label, line in (("mint a row", b"- **#31** a row of its own."), ("end the row", b"## A heading")):
        root = make("sum-" + label.replace(" ", "-"), "# D\n\n**#40** " + OPEN
                    + "x.** One part.\nTwo parts start here.\nThree parts.\n")
        (root / "summary.txt").write_bytes(line)
        before = files(root)
        rc, out = span(root, "#40", "Two parts", "Three parts", "--apply")
        expect(rc == 1 and "no longer read as the same rows" in out and files(root) == before,
               "span refuses: a summary that would %s" % label)

    # ---- line endings, and the write under failure
    root = make("crlf", docket_s.replace("\n", "\r\n"))
    (root / "archive").mkdir()
    (root / HIST).write_bytes(b"# Old history\n\nolder text\n")
    rc, out = span(root, "#32", "Next: wire it,", "\U0001F7E2 **step two:**", "--apply")
    raw, a_raw = (root / "roadmap.md").read_bytes(), (root / HIST).read_bytes()
    expect(rc == 0 and raw.count(b"\r\n") == raw.count(b"\n") and b"\r" not in a_raw
           and b"wire it in.\n  - step one is done\n" in a_raw and "line ends:   1 moved line(s) converted" in out,
           "span: a CRLF row stays CRLF, and text moved to an LF archive takes LF and is reported")
    for fault, needle, label in (
            ("archive-short", "missing #32", "a short archive write leaves both files as they were"),
            ("docket-raise", "could not write the docket", "a failed docket write restores the archive"),
            ("docket-changes", "docket changed", "another session's docket edit is not overwritten")):
        root = make("w-" + fault, docket_s)
        before = files(root)
        _FAULT = fault
        try:
            rc, out = span(root, "#32", frm, until, "--apply")
        finally:
            _FAULT = None
        after = files(root)
        if fault == "docket-changes":
            before["roadmap.md"] += b"- **#99** added by another session\n"
        expect(rc == 1 and needle in out and after == before, "span write: %s" % label)

    # ---- form B: the acceptance fixture
    four = ("- **#12** " + OPEN + "the export.** It writes one file a day.\n"
            "  - **Session 9 (2026-11-18): the fourth run.** D text.\n"
            "  - **2026-11-12 LATE (PC): the third run.** C text, see [notes](notes.md).\n"
            "  - **UPDATE 2026-11-06 (PC): the answer.** Owner ruling (2026-11-06): CSV only.\n"
            "  - **2026-11-01 (PC): the first run.** A text, see [notes](notes.md)\n"
            "    and a second line of it.\n"
            "  - what is left: the header row. **2026-10-20: its first note.** Keep.\n")
    docket_h = ("# Docket\n\n- **#11** " + OPEN + "a row with no updates.** body\n" + four
                + "- **#13** ✅ **DONE " + DASH + " closed.**\n\n## Notes\n\nA last line.\n")
    sb = make("hist", docket_h)
    before = files(sb)
    rc, out = cli(sb, "--open-history")
    expect(rc == 0 and files(sb) == before and "DRY RUN" in out and HIST in out,
           "history: a dry run changes nothing on disk and names the destination")
    named = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("update ")]
    one = "  - **2026-11-01 (PC): the first run.** A text, see [notes](notes.md)\n    and a second line of it."
    expect(len(named) == 1 and named[0].startswith("update 2026-11-01, line 8, %d bytes:" % len(one)),
           "history: the dry run names the one update it would move, its line and its bytes: %s" % named)
    expect("#12 2026-11-06" in out and "carry a standing ruling" in out,
           "history: the update that quotes an owner ruling is reported as staying")
    rc, out = cli(sb, "--open-history", "--apply")
    want = docket_h.replace(one, "  - " + PTR)
    expect(rc == 0 and text(sb) == want,
           "history: --apply leaves the newest two, the ruling update and one pointer, and every "
           "other line as it was")
    expect("\n\n" + one.replace("(notes.md)", "(../notes.md)") + "\n" in text(sb, HIST),
           "history: the archive on disk holds the moved update, all its lines")
    expect(rows(sb) == seq(dc.parse_bytes(docket_h.encode("utf-8"), root=sb)[0]),
           "history: the row count, ids and states are unchanged")
    before = files(sb)
    rc, out = cli(sb, "--open-history", "--apply")
    expect(rc == 0 and "nothing to rotate" in out and files(sb) == before,
           "history: a second run moves nothing")
    root = make("hist-crlf", docket_h.replace("\n", "\r\n"))
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and text(root) == want.replace("\n", "\r\n")
           and "(../notes.md)\r\n    and a second line" in text(root, HIST),
           "history: a CRLF docket and its new archive stay CRLF")

    # ---- form B on one line, the newest update prepended
    def inline(name, updates, head="- **#20** \U0001F7E1 ", tail=" The row's own text."):
        return make(name, "# D\n\n" + head + " ".join(updates) + tail + "\n\n- **#21** " + OPEN
                    + "next.** body\n")

    u5 = ["**2026-11-18 (PC): e.** E text.", "**2026-11-15 (PC): d.** D text, about **2026-11-14** "
          "and later.", "**2026-11-12 (PC): c.** C text.", "**2026-11-06: b.** B text.",
          "**2026-11-01: a.** A text."]
    root = inline("line", u5)
    rc, out = cli(root, "--open-history", "--apply")
    line = text(root).split("\n")[2]
    expect(rc == 0 and line == "- **#20** \U0001F7E1 " + " ".join(u5[:2] + [PTR, u5[4]])
           + " The row's own text.",
           "history on one line: the older updates move and leave one pointer; a bold date inside a "
           "sentence opens nothing: %s" % line[-90:])
    expect("#20 2026-11-01" in out and "own text begins" in out,
           "history on one line: the oldest stays, because nothing marks where it ends")
    expect("\n\n" + u5[2] + "\n\n" + u5[3] + "\n" in text(root, HIST),
           "history on one line: the archive holds each moved update")
    # a newer update is prepended, next month: the first pointer stays, and one new one is added
    (root / "roadmap.md").write_bytes(text(root).replace(
        "\U0001F7E1 **2026-11-18", "\U0001F7E1 **2026-12-02: f.** F text. **2026-11-18").encode("utf-8"))
    rc, out = cli(root, "--open-history", "--apply", "--stamp", "2026-12")
    line = text(root).split("\n")[2]
    new = PTR.replace("2026-11", "2026-12")
    expect(rc == 0 and line == "- **#20** \U0001F7E1 " + " ".join(
        ["**2026-12-02: f.** F text.", u5[0], new, PTR, u5[4]]) + " The row's own text.",
        "history on one line: an earlier pointer is no update's text, so it stays in the row: %s"
        % line[-230:])
    root = inline("tail", u5, tail=" The row's own text, then a span's summary. " + PTR + " More of it.")
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and text(root).split("\n")[2] == "- **#20** \U0001F7E1 " + " ".join(
        u5[:2] + [u5[4]]) + " The row's own text, then a span's summary. " + PTR + " More of it.",
        "history on one line: a pointer in the row's own text marks no end, and is not doubled")
    root = inline("inside", u5[:2] + ["**2026-11-12: c.** A summary. " + PTR + " More of c."] + u5[3:])
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and PTR + " More of c." in text(root) and "**2026-11-12: c.**" in text(root)
           and u5[3] not in text(root), "history on one line: an update a pointer sits inside of stays whole")
    root = inline("keep", u5)
    rc, out = cli(root, "--open-history", "--keep", "1", "--apply")
    expect(rc == 0 and text(root).split("\n")[2].startswith(
        "- **#20** \U0001F7E1 " + u5[0] + " " + PTR + " " + u5[4]), "history: --keep 1 keeps one")
    old_first = list(reversed(u5))
    root = inline("up", old_first, head="- **#20** " + OPEN + "the claim.** ", tail="")
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and text(root).split("\n")[2] == "- **#20** " + OPEN + "the claim.** " + PTR + " "
           + " ".join(old_first[3:]), "history: newest-last updates keep the last two")
    root = inline("head", old_first, tail="")
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and text(root).split("\n")[2] == "- **#20** \U0001F7E1 " + " ".join(
        [old_first[0], PTR] + old_first[3:]) and "the row's own head" in out,
        "history: an update that is the row's own head stays")
    mixed = [u5[0], u5[1], "**2026-11-12: c.** The price page is a dead lever.",
             "**2026-11-08: b.** The owner chose it.", "**2026-11-06: b.** B text.",
             "\U0001F7E1 **2026-11-03: a.** A text.", u5[4]]
    root = inline("stay", mixed)
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and u5[0] in text(root) and mixed[2] in text(root)
           and "#20 2026-11-12" in out and "carry a standing ruling" in out,
           "history: an update with a standing ruling stays and the others move")
    expect(mixed[3] in text(root) and "owner or standing decision  #20 2026-11-08" in out,
           "history: an update with an owner decision stays")
    expect(mixed[5] in text(root) and "marked open themselves  #20 2026-11-03" in out,
           "history: an update that is marked open stays")
    expect(mixed[4] not in text(root) and mixed[4] in text(root, HIST),
           "history: ... and the plain one between them moves")

    # ---- an update that says it is open, wherever it says so
    older = "  - **2026-11-01 (PC): old note.** Done.\n"
    newer = "  - **2026-11-09 (PC): newest.** One.\n  - **2026-11-08 (PC): second.** Two.\n"
    lead = "**2026-11-03 (PC): event.** "

    def says(name, line, **more):
        root = make(name, "# D\n\n- **#22** " + OPEN + "x.** Text.\n" + newer + line + older, **more)
        rc, out = cli(root, "--open-history", "--apply")
        kept = line in text(root)
        return (rc == 0 and older not in text(root)     # the plain update beside it still moves
                and kept == ("marked open themselves  #22 2026-11-03" in out)), kept

    open_texts = [
        ("OPEN in the lead", "**2026-11-03 (PC): OPEN - call the vendor.** Unread."),
        ("OPEN after the lead", lead + "OPEN: call the vendor."),
        ("OPEN in the middle", lead + "We called. It stays PARTIALLY done."),
        ("a glyph after the lead", lead + "\U0001F7E1 Call the vendor."),
        ("a glyph in the lead", "**\u23f8 2026-11-03 (PC): event.** Call.".replace(
            "**\u23f8 2026-11-03", "**2026-11-03 \u23f8")),
        ("a glyph before the lead", "\U0001F7E1 " + lead + "Call the vendor."),
        ("an unclear glyph", lead + "\u26d4 the vendor."),
        ("a colour tag", lead + "[YELLOW] the vendor."),
        ("an open word before a colon", lead + "Done. Open: call the vendor."),
        ("an open word in bold before a colon", lead + "Done. **Deferred**: the vendor."),
        ("a word of two", lead + "Read IN-PROGRESS/DONE there."),
        ("OPEN on a later line", lead + "We called.\n    Part (b) is OPEN."),
    ] + [("'%s'" % p, lead + "This %s there." % p) for p in (
        "is still open", "IS STILL\n    OPEN", "is Pending", "was waiting", "is a todo", "is a TO-DO", "is Blocked",
        "is unfinished", "has not yet landed", "has Not **yet** landed")]
    for k, (label, body) in enumerate(open_texts):
        expect(says("says-%d" % k, "  - " + body + "\n") == (True, True),
               "history: an update that says it is open stays: %s" % label.replace("\n", " "))
    for k, (label, body) in enumerate([
            ("a closed glyph", "\u2705 " + lead + "\u2705 Called."), ("a symbol of no state", lead + "\U0001F536 Called."),
            ("'opened', 'reopen' and 'unblocked'", lead + "We opened it, to reopen it unblocked."),
            ("an open word in lower case", lead + "A new page for an active idea.")]):
        expect(says("moves-%d" % k, "  - " + body + "\n") == (True, False), "history: an update with %s moves" % label)
    config = '{"status": {"LIVE": "open", "\U0001F536": "open", "\u26d4": "closed"}}'.encode("utf-8")
    for k, (label, mark, want) in enumerate((("a word", "LIVE", True), ("a symbol", "\U0001F536", True),
                                             ("a closed glyph", "\u26d4", False))):
        expect(says("map-%d" % k, "  - " + lead + mark + " there.\n", **{"docket-corpus.json": config})
               == (True, want), "history: the project's own status map is read, '%s'" % label)
    said = [u5[0], u5[1], "**2026-11-12: c.** C text. OPEN:", "**2026-11-08: b.** Call.", u5[3], u5[4]]
    root = inline("before-lead", said)
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and said[3] in text(root) and "#20 2026-11-08 (OPEN" in out and u5[3] not in text(root),
           "history on one line: an update that the words before its lead mark open stays")

    # ---- rows form B does not read: reported, and the readable row beside them still moves
    good = "- **#21** \U0001F7E1 " + " ".join(u5) + " Tail.\n"
    item = lambda ind, d: "%s- **2026-%s: x.** t\n" % (" " * ind, d)
    left = [
        ("a dated bold that may open nothing",
         u5[:2] + ["C text. **2026-11-13** we re-ran.", u5[3], u5[4]], "may or may not open"),
        ("a dated lead in the middle of a sentence",
         u5[:2] + ["C text, see the **2026-11-13: c** note.", u5[3], u5[4]], "may or may not open"),
        ("dates in no one order", [u5[0], u5[2], u5[1], u5[3], u5[4]], "no one order"),
        ("one date on every update", ["**2026-11-18: %s.** t." % x for x in "abcd"], "no one order"),
        ("another marked item inside an update",
         u5[:3] + ["\U0001F7E1 **Call the vendor.** Soon.", u5[3], u5[4]], "another marked item"),
        ("a bold that never closes", u5[:3] + ["**2026-11-06: b. B text.", u5[4]], "bold, code"),
        ("a parenthesis left open in an update",
         u5[:2] + ["**2026-11-12: c.** A (bracket.", u5[3], u5[4]], "bold, code"),
    ]
    for k, (label, ups, needle) in enumerate(left):
        root = make("left-%d" % k, "# D\n\n- **#20** \U0001F7E1 " + " ".join(ups) + " Tail.\n" + good)
        rc, out = cli(root, "--open-history", "--apply")
        hit = [ln for ln in out.splitlines() if ln.startswith("left alone:") and needle in ln]
        expect(rc == 0 and len(hit) == 1 and hit[0].endswith(" #20")
               and text(root).split("\n")[2] == "- **#20** \U0001F7E1 " + " ".join(ups) + " Tail."
               and u5[2] in text(root, HIST),
               "history leaves alone: %s (and moves the row beside it)" % label)
    blocks = [
        ("dated items at two list levels", item(2, "11-18") + item(2, "11-12") + item(4, "11-08")
         + item(2, "11-06") + "  - **Other item**\n" + item(4, "11-01"), "different list levels"),
        ("dated items of a sub-item", "  - Part (d):\n" + item(4, "11-18") + item(4, "11-12")
         + item(4, "11-06") + item(4, "11-01"), "different list levels"),
        ("a fence", item(2, "11-18") + item(2, "11-12") + item(2, "11-06") + "  ```\n  c\n  ```\n", "fence"),
        ("text markdown may not join to it", item(2, "11-18") + item(2, "11-12") + item(2, "11-06")
         + "\nA column-0 paragraph.\n\n", "end the row cleanly"),
    ]
    for k, (label, sub, needle) in enumerate(blocks):
        row = "- **#20** " + OPEN + "x.** Text.\n" + sub
        root = make("block-%d" % k, "# D\n\n" + good + row + "\n## Next\n")
        rc, out = cli(root, "--open-history", "--apply")
        hit = [ln for ln in out.splitlines() if ln.startswith("left alone:") and needle in ln]
        expect(rc == 0 and len(hit) == 1 and hit[0].endswith(" #20") and row in text(root)
               and u5[2] in text(root, HIST), "history leaves alone: %s (and moves the row beside it)" % label)
    para = ("**#20** " + OPEN + "x.** Text.\n\U0001F536 **2026-11-18:** d\n\U0001F536 **2026-11-12:** c\n"
            "\U0001F536 **2026-11-06:** b, found:\n- a point\n- another\n\U0001F536 **2026-11-01:** a\n")
    root = make("para", "# D\n\n" + para)
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and text(root) == "# D\n\n" + para and "may or may not open" in out,
           "history leaves alone: a list that may belong to the update above it")
    steps = "**#20** " + OPEN + "x.** Steps:\n" + "".join(
        "%d. ✅ **2026-11-%s: x.** t\n" % (k + 1, day) for k, day in enumerate(("18", "12", "06", "01")))
    root = make("steps", "# D\n\n" + good + steps)
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and steps in text(root) and "as a docket row in the archive  #20" in out
           and u5[2] in text(root, HIST),
           "history leaves alone: updates that would read as rows of the archive (and moves the row "
           "beside it)")
    root = make("marks", "# D\n\n" + para.replace("- a point\n- another\n", "  more of b\n"))
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and text(root).endswith("\U0001F536 **2026-11-12:** c\n" + PTR + "\n")
           and "**2026-11-06:** b, found:\n  more of b\n\n" in text(root, HIST),
           "history: marked lines of a paragraph row move whole, the last one with no blank left")
    root = make("dup", "# D\n\n" + good.replace("#21", "#20") + "- **#20** " + OPEN + "again.**\n" + good)
    rc, out = cli(root, "--open-history", "--apply")
    expect(rc == 0 and text(root).startswith("# D\n\n" + good.replace("#21", "#20"))
           and "on more than one row  #20 #20" not in out and "more than one row  #20" in out
           and u5[2] in text(root, HIST), "history leaves alone: an id on two rows")
    rc, out = cli(root, "--open-history", "--row", "#20")
    expect(rc == 1 and "#20 is on 2 rows" in out, "history: --row on an id that is on two rows refuses")
    root = make("pick", "# D\n\n" + good.replace("#21", "#20") + good)
    rc, out = cli(root, "--open-history", "--row", "#21", "--apply")
    expect(rc == 0 and text(root).startswith("# D\n\n" + good.replace("#21", "#20") + "- **#21**")
           and text(root).count(PTR) == 1, "history: --row moves that row only")
    rc, out = cli(root, "--open-history", "--row", "#99")
    expect(rc == 1 and "no row #99" in out, "history: --row refuses a missing id")
    other = [("a closed row", good.replace("\U0001F7E1", "✅ **DONE.**")),
             ("a stub", good.replace("Tail.", "Tail. **[full row " + ARROW + " `archive/a.md`](archive/a.md)**"))]
    for label, row in other:
        root = make("not-" + label.replace(" ", "-"), "# D\n\n" + row.replace("#21", "#20") + good)
        rc, out = cli(root, "--open-history", "--apply")
        expect(rc == 0 and text(root).startswith("# D\n\n" + row.replace("#21", "#20"))
               and text(root).count(PTR) == 1, "history: %s is not read" % label)

    # ---- rejects-bad: each open-row check fails on the defect it names
    root = make("checks", docket_h)
    dpath, apath = root / "roadmap.md", root / HIST

    def open_plan():
        ctx = open_context(dc, rl, dpath.read_bytes(), dpath, apath, root, "roadmap.md")
        return plan_open(ctx, lambda c: select_history(c, None, KEEP), archive_path=apath,
                         archive_raw=None, archive_rel=HIST, date_text="2026-11-24")

    def with_(change=None, **kw):
        q = open_plan()
        q.update(kw)
        if change:
            change(q["rotations"][0])
        return dict(checks(dc, q, root, "roadmap.md", HIST))

    good_checks = with_()
    expect(len(good_checks) >= 10 and all(good_checks.values()), "open checks: all pass on a right plan")
    pl = open_plan()

    def seg(kind, fn):
        def change(rot):
            rot["segs"] = [(k, fn(t) if k == kind else t) for k, t in rot["segs"]]
        return change

    for k, (key, got) in enumerate((
            ("every line outside a moved row is unchanged, in order",
             with_(new_lines=[ln for ln in pl["new_lines"] if "A last line" not in ln])),
            ("every line a changed row keeps still belongs to it",
             with_(new_docket_raw=pl["new_docket_raw"].replace(b"  - what is left", b"## What is left"))),
            ("the kept and the moved text are the old row exactly, in order",
             with_(seg("move", lambda t: t.replace("second", "other")))),
            ("no kept or moved text leaves markdown open that was not open before",
             with_(lambda rot: rot.update(texts=[rot["texts"][0] + " **open"]))),
            ("no moved text is left in its row",
             with_(lambda rot: rot.update(new=rot["new"] + rot["texts"][0]))),
            ("every changed row holds a pointer to this archive, and at most one is new",
             with_(lambda rot: rot.update(new=rot["new"] + PTR))),
            ("the kept and the moved text are the old row exactly, in order",
             with_(seg("add", lambda t: t + " more"))),
            ("the kept and the moved text are the old row exactly, in order",
             with_(lambda rot: rot.update(segs=[("drop" if k == "move" else k, t)
                                                for k, t in rot["segs"]]))),
            ("every moved text is in the archive (CR before LF ignored)",
             with_(new_archive_raw=pl["new_archive_raw"].replace(b"a second line", b""))),
            ("the archive gained no docket row",
             with_(new_archive_raw=pl["new_archive_raw"] + b"\n- **#12** a row\n")),
            ("no other row became or stopped being a stub",
             with_(new_docket_raw=pl["new_docket_raw"].replace(b"[older history", b"[full row").replace(
                 b"one file a day.", b"one file a day. [full row -> x]"))))):
        expect(key in got and not got[key], "open checks: rejects-bad %d, '%s'" % (k, key))

    # ---- a row named by its line number (no docket-wide id) may move up the file
    root = make("local", "# D\n\n" + "- **#2** ✅ **DONE 2026-09-01 " + DASH + " shipped.** " + "Words. " * 120
                + "\n  - a second line\n\n## Loose\n\n\U0001F7E2 **OPEN " + DASH + " a loose item with no id**\n")
    rc, out = cli(root)
    expect(rc == 0 and "rotating:    1  #2" in out and "FAIL" not in out,
           "a loose item below a row that loses lines is still the same row")


def selftest():
    global _FAULT
    dc, rl = load_deps()
    passed = failed = 0

    def expect(cond, name):
        nonlocal passed, failed
        print("%s %s" % ("PASS" if cond else "FAIL", name))
        if cond:
            passed += 1
        else:
            failed += 1

    # Long enough that every row meant to move clears the --min-bytes floor on its own.
    filler = " More words that make the row longer than any stub it could leave." * 10
    tmp = Path(tempfile.mkdtemp(prefix="rotate-docket-selftest-"))
    try:
        # ---- Fixture A: bare #N rows, an existing arrow-link stub, a CRLF archive to append to
        a = tmp / "a"
        (a / "archive").mkdir(parents=True)
        (a / "notes.md").write_bytes(b"x")
        docket_a = (
            "# Docket\n\n<!-- last assigned: #9 -->\n\n"
            "- **#1** \U0001F7E2 **OPEN " + DASH + " an open row.** body\n"
            "- **#2** ✅ **DONE 2026-09-01 " + DASH + " shipped the widget (see [notes](notes.md));"
            " the gate reads 8/8 again.**" + filler + "\n"
            "- **Hygiene " + DASH + " a top-level note that is not part of #2 and is still open**\n"
            "- **#3 ✅ DONE 2026-09-02 (machine, owner-delegated): the whole head runs in bold"
            " past the id (with a long parenthetical that must never be cut in half, because a"
            " cut inside it would leave the paren open for the rest of the page) and it keeps"
            " going well past any budget" + filler + "**\n"
            "  - an indented sub-point owned by #3\n"
            "- **#4** ✅ **CLOSED 2026-09-03.** Do not re-propose the XLSX export for billing."
            + filler + "\n"
            "- **#5** ✅ **DONE.**\n"
            "- **#6** ⛔ **WONT " + DASH + " declined.**" + filler + "\n"
            "- **#7** ✅ **DONE 2026-08-01 " + DASH + " already archived.**" + filler + "\n"
            "- **#8** ✅ **DONE " + DASH + " shipped.** " + ELLIPSIS + " **[full row " + ARROW
            + " `archive/roadmap-closed-2026-08.md`](archive/roadmap-closed-2026-08.md)**\n"
            "- **#10** ✅ **DONE 2026-09-05 " + DASH + " the page wave stops at 7.** New effort goes"
            " to the hubs; the owner chose that on 2026-09-26." + filler + "\n"
            "- **#11** ✅ **DONE 2026-09-06 (machine, owner-delegated): shipped the gate.**"
            + filler + "\n"
            "- **#9** ✅ **DONE 2026-09-04 " + DASH + " a row whose body markdown ends.**"
            + filler + "\n\nA column-0 paragraph after a blank line: markdown ended the item.\n"
        )
        (a / "roadmap.md").write_bytes(docket_a.encode("utf-8"))
        (a / "archive" / "roadmap-closed-2026-08.md").write_bytes(
            ("# Old\n\n- **#7** ✅ **DONE 2026-08-01 " + DASH + " already archived.** old body\n")
            .encode("utf-8"))
        old_archive = "# Closed rows\r\n\r\n- **#0** ✅ **DONE.** an older row\r\n"
        (a / "archive" / "roadmap-closed-2026-09.md").write_bytes(old_archive.encode("utf-8"))

        def plan_for(root, stamp="2026-09"):
            dpath = root / "roadmap.md"
            apath = root / "archive" / ("roadmap-closed-%s.md" % stamp)
            files = [Path(f["path"]) for f in dc.discover(project="root:%s" % root)
                     if f["kind"] == "archive"]
            pl = plan(dc, rl, docket_raw=dpath.read_bytes(), docket_rel="roadmap.md",
                      docket_dir=root, root=root, archive_path=apath,
                      archive_raw=apath.read_bytes() if apath.exists() else None,
                      archive_rel="archive/" + apath.name,
                      archived=archived_ids(dc, root, files), date_text="2026-09-27")
            pl["original_docket_raw"] = dpath.read_bytes()
            return pl, dpath, apath

        pl, dpath, apath = plan_for(a)
        ids = [rot["row"]["id"] for rot in pl["rotations"]]
        expect(ids == ["#2", "#3", "#11"],
               "A: moves exactly the eligible closed rows (#2, #3, #11): %s" % ids)
        sk = pl["skipped"]
        # #10 must stay a decision the ruling GRAMMAR does not read, or the decision arm below
        # tests the grammar instead of the net. It did go stale once: #10 used to read OWNER
        # RATIFIED, which the rulings rebuild taught the grammar, so the net was never reached.
        row10 = next(ln for ln in docket_a.split("\n") if ln.startswith("- **#10**"))
        expect(not rl.rulings_in_text("roadmap.md", row10),
               "A premise: the ruling grammar does not read #10's owner decision")
        expect(sk["ruling"] == ["#4"], "A: a row carrying a standing ruling stays live")
        expect(sk["decision"] == ["#10"],
               "A: a row carrying an owner decision the ruling grammar does not read stays live")
        expect("#11" in ids, "A: ... but 'owner-delegated' alone is not a decision, so #11 moves")
        expect(sk["small"] == ["#5"], "A: a row under --min-bytes stays")
        pl0 = plan(dc, rl, docket_raw=(a / "roadmap.md").read_bytes(), docket_rel="roadmap.md",
                   docket_dir=a, root=a, archive_path=a / "archive" / "roadmap-closed-2026-09.md",
                   archive_raw=None, archive_rel="x", archived=set(), date_text="2026-09-27",
                   min_bytes=0)
        expect("#5" in pl0["skipped"]["short"],
               "A: with no floor, a row already shorter than its stub still stays")
        expect("#6" in sk["unknown"], "A: a no-entry row reads unknown and stays")
        expect(sk["archived"] == ["#7"], "A: a row already in an archive stays")
        expect("#8" in sk["stub"], "A: an existing stub stays")
        expect(sk["ambiguous"] == ["#9"], "A: a list row whose markdown body ended is not guessed at")
        expect("#1" in sk["open"], "A: an open row stays")
        new_a = pl["new_docket_raw"].decode("utf-8")
        expect("a top-level note that is not part of #2" in new_a,
               "A: a column-0 sibling note under a closed row stays in the docket")
        arch_new = pl["new_archive_raw"].decode("utf-8")
        expect("a top-level note that is not part of #2" not in arch_new,
               "A: ... and is not copied into the archive")
        expect("an indented sub-point owned by #3" in arch_new and
               "an indented sub-point owned by #3" not in new_a,
               "A: an indented sub-point moves with its row")
        expect(pl["style"] == "arrow-link", "A: the stub style is read from the docket's own stubs")
        stubs = [uncr(rot["stub"]) for rot in pl["rotations"]]
        expect(all(s.endswith("(archive/roadmap-closed-2026-09.md)**") for s in stubs),
               "A: stubs point at this month's archive in that style")
        expect(all(balanced(s)[0] for s in stubs),
               "A: no stub leaves bold, code, bracket or parenthesis open")
        s3 = stubs[1]
        expect("(with a long parenthetical" not in s3 or s3.count("(") == s3.count(")"),
               "A: the #3 stub never cuts inside its parenthetical")
        expect(s3.startswith("- **#3 ✅ DONE") and len(s3) < len(docket_a),
               "A: the #3 stub keeps the id, marker and status word")
        expect("](../notes.md)" in arch_new and "](notes.md)" in new_a,
               "A: a link moved into archive/ is re-pointed; the docket's copy is untouched")
        expect(pl["dest_eol"] == "\r\n" and "\r\n- **#2**" in arch_new and pl["converted"],
               "A: rows appended to a CRLF archive take CRLF, and the report says so")
        expect(pl["new_archive_raw"].startswith(old_archive.encode("utf-8")),
               "A: the archive's existing bytes are kept as its prefix")
        expect(b"\r" not in pl["new_docket_raw"], "A: the LF docket stays LF")
        res = dict(checks(dc, pl, a, "roadmap.md", "archive/roadmap-closed-2026-09.md"))
        expect(all(res.values()), "A: every pre-write check passes on a correct plan")

        # ---- rejects-bad: each check must fail on the defect it names
        def with_(**kw):
            q = dict(pl)
            q.update(kw)
            return dict(checks(dc, q, a, "roadmap.md", "archive/roadmap-closed-2026-09.md"))

        dropped = [ln for ln in pl["new_lines"] if "Hygiene" not in ln]
        expect(not with_(new_lines=dropped)["every line outside a moved row is unchanged, in order"],
               "rejects-bad: losing the sibling note fails the unchanged-lines check")
        bad_rot = [dict(r) for r in pl["rotations"]]
        bad_rot[1]["stub"] = bad_rot[1]["stub"].replace("**[full row", "(**[full row")
        key = [k for k in with_(rotations=bad_rot) if k.startswith("every new stub")][0]
        expect(not with_(rotations=bad_rot)[key], "rejects-bad: a stub with an open paren fails")
        holed = pl["new_archive_raw"].replace(b"an indented sub-point owned by #3", b"")
        expect(not with_(new_archive_raw=holed)["every moved row is in the archive (CR before LF ignored)"],
               "rejects-bad: an archive missing a moved body fails")
        rewritten = pl["new_archive_raw"].replace(b"an older row", b"an edited row")
        expect(not with_(new_archive_raw=rewritten)["the archive's existing bytes are untouched (append only)"],
               "rejects-bad: rewriting the archive's earlier bytes fails")
        flipped = pl["new_docket_raw"].replace("**#1** \U0001F7E2 **OPEN".encode("utf-8"),
                                              "**#1** ✅ **DONE".encode("utf-8"))
        expect(not with_(new_docket_raw=flipped)[
            "the docket still reads as the same rows, ids and states, in order"],
            "rejects-bad: a row whose state changed fails the row check")

        # ---- the write path, in the contract's order
        ok, msg = apply(dc, pl, docket_path=dpath, archive_path=apath, root=a,
                        docket_rel="roadmap.md", archive_rel="archive/roadmap-closed-2026-09.md")
        expect(ok and dpath.read_bytes() == pl["new_docket_raw"]
               and apath.read_bytes() == pl["new_archive_raw"], "A: --apply writes both files")
        pl2, _d, _a = plan_for(a)
        expect(not pl2["rotations"], "A: a second run finds nothing left to rotate")

        # ---- Fixture B: central G#N rows, plain stubs, a NEW archive, CRLF docket
        b = tmp / "b"
        (b / "archive").mkdir(parents=True)
        docket_b = ("# Roadmap\r\n\r\n<!-- next-goal-id: 5 -->\r\n\r\n"
                    "- **G#1** \U0001F7E0 **CANDIDATE** open\r\n"
                    "- **G#2** ✅ **RESOLVED 2026-01-01 " + DASH + " a closed row.** body." + filler + "\r\n"
                    "  continuation line owned by G#2\r\n"
                    "- **G#3** \U0001F7E2 **CANDIDATE** open\r\n"
                    "- **G#4** ✅ **RESOLVED " + DASH + " earlier.** [full row -> archive/roadmap-closed-2026-01.md]\r\n")
        (b / "roadmap.md").write_bytes(docket_b.encode("utf-8"))
        (b / "archive" / "roadmap-closed-2026-01.md").write_bytes(
            ("- **G#4** ✅ **RESOLVED " + DASH + " earlier.** body\n").encode("utf-8"))
        plb, dpb, apb = plan_for(b, "2026-02")
        expect([r["row"]["id"] for r in plb["rotations"]] == ["G#2"], "B: moves the closed G#N row")
        expect(plb["style"] == "plain", "B: plain stub style read from the docket")
        stub_b = uncr(plb["rotations"][0]["stub"])
        expect(stub_b == "- **G#2** ✅ **RESOLVED 2026-01-01 " + DASH + " a closed row.** "
               "[full row -> archive/roadmap-closed-2026-02.md]",
               "B: the stub ends at the second bold pair, then the plain pointer")
        nb = plb["new_docket_raw"]
        expect(nb.count(b"\r\n") == nb.count(b"\n") and plb["rotations"][0]["stub"].endswith("\r"),
               "B: a CRLF docket stays CRLF, stub line included")
        expect(plb["archive_raw"] is None and b"# Closed docket rows" in plb["new_archive_raw"]
               and plb["dest_eol"] == "\r\n", "B: a new archive gets a header and the docket's CRLF")
        expect(b"continuation line owned by G#2" in plb["new_archive_raw"]
               and b"continuation line owned by G#2" not in nb,
               "B: a continuation line moves with its row")
        resb = dict(checks(dc, plb, b, "roadmap.md", "archive/roadmap-closed-2026-02.md"))
        expect(all(resb.values()), "B: every pre-write check passes")

        # ---- rollback: a short archive write is caught by the re-read; nothing is left changed
        before_d, before_a = dpb.read_bytes(), apb.exists()
        _FAULT = "archive-short"
        try:
            ok, msg = apply(dc, plb, docket_path=dpb, archive_path=apb, root=b,
                            docket_rel="roadmap.md", archive_rel="archive/roadmap-closed-2026-02.md")
        finally:
            _FAULT = None
        expect(not ok and dpb.read_bytes() == before_d and apb.exists() == before_a,
               "rollback: a short archive write stops the run; docket untouched, archive removed")

        # ---- a concurrent edit between read and write stops the run
        dpb.write_bytes(before_d + b"- **G#9** CANDIDATE a row another session just added\r\n")
        ok, msg = apply(dc, plb, docket_path=dpb, archive_path=apb, root=b,
                        docket_rel="roadmap.md", archive_rel="archive/roadmap-closed-2026-02.md")
        expect(not ok and "changed on disk" in msg, "a docket edited after it was read stops the run")

        # ---- review findings (2026-09-27): each fixture is the reviewer's own reproduction
        def quick(name, docket):
            root = tmp / name
            (root / "archive").mkdir(parents=True, exist_ok=True)
            (root / "roadmap.md").write_bytes(docket.encode("utf-8"))
            return plan_for(root)[0]

        closed = lambda n, extra="": ("- **#%d** ✅ **DONE 2026-09-01 %s shipped.**%s%s"
                                      % (n, DASH, filler, extra))
        para = lambda n, extra="": ("**#%d** ✅ **DONE 2026-09-01 %s shipped.**%s%s"
                                    % (n, DASH, filler, extra))
        OPEN = "\U0001F7E2 **OPEN " + DASH + " next.** body"
        p = quick("r1", "# D\n\n" + para(5, " Run it:") + "\n```bash\n# run it nightly\n"
                  "python backup.py\n```\nFollow-up text of #5.\n\n**#6** " + OPEN + "\n")
        expect(p["skipped"]["fence"] == ["#5"] and not p["rotations"],
               "review H1: a fence inside a row, holding a '# line', keeps the row live")
        p = quick("r2", "# D\n\n" + closed(5) + "\n<!--\n## old notes (hidden)\n-->\n- **#6** "
                  + OPEN + "\n")
        expect(p["skipped"]["fence"] == ["#5"] and not p["rotations"],
               "review H1: a multi-line HTML comment crossing a row keeps it live")
        p = quick("r3", "# D\n\n```\n" + closed(41) + "\n```\n\n- **#42** " + OPEN + "\n")
        expect("#41" in p["skipped"]["fence"] and not p["rotations"],
               "review H1: a row inside a code fence is an example, not a row")
        p = quick("r4", "# D\n\n" + para(5) + "\n\n- **Hygiene " + DASH + " an open note**\n"
                  "- \U0001F7E2 **OPEN " + DASH + " a live glyph item**\n\n"
                  "<!-- last assigned: #6 -->\n\n**#6** " + OPEN + "\n")
        expect(p["skipped"]["ambiguous"] == ["#5"] and not p["rotations"],
               "review H2: a paragraph row followed by open list items is not guessed at")
        p = quick("r5", "# D\n\n" + closed(5) + "\n<!-- last assigned: #6 -->\n\n- **#6** "
                  + OPEN + "\n")
        expect(p["skipped"]["ambiguous"] == ["#5"],
               "review H2: an HTML block directly under a list row is not moved with it")
        p = quick("r6", "# D\n\n" + para(5) + "\nQ4 plan\n-------\n\n**#6** " + OPEN + "\n")
        expect(p["skipped"]["ambiguous"] == ["#5"],
               "review H2: a setext underline below the row keeps it live")
        p = quick("r7", "# D\n\n## Ruled out (owner rulings)\n\n- **#12** ❌ **REFUTED** "
                  "2026-08-01: an XLSX export for billing is ruled dead; CSV is the format."
                  + filler + "\n")
        expect(p["skipped"]["ruling"] == ["#12"],
               "review H3: a row under a 'Ruled out' heading is a ruling and stays live")
        p = quick("r8", "# D\n\n> " + closed(20) + "\n> continuation of the quoted row\n\n"
                  "- **#21** " + OPEN + "\n")
        expect(p["skipped"]["ambiguous"] == ["#20"],
               "review M3: a quoted row with a quote continuation is not split")
        p = quick("r9", "# D\n\n" + para(30, " Steps taken:") + "\n1. **Backed up** the data\n"
                  "2. **Ran** the job\n\n**#31** " + OPEN + "\n")
        expect(p["skipped"]["ambiguous"] == ["#30"],
               "review M3: a paragraph row followed directly by a list is not split")
        p = quick("r10", "# D\n\n" + closed(60) + "\n  - \U0001F7E1 **REOPENED 2026-09-20:** "
                  "still open.\n")
        expect(p["skipped"]["reopened"] == ["#60"], "review M4: a reopened body keeps the row live")
        phrases = ["Decision (owner, 2026-09-01): exports stay CSV-only.",
                   "Alex decided 2026-09-01: keep the legacy URL scheme.",
                   "Per the owner: never auto-merge on Fridays.",
                   "NEVER re-enable the nightly purge job.",
                   "RULE: the gate stays at 8/8.", "LOCKED 2026-09-01: CSV only.",
                   "Owner said no to the XLSX export.",
                   "Must not be reverted without a new measurement."]
        p = quick("r11", "# D\n\n" + "\n".join(closed(70 + k, " " + ph)
                                              for k, ph in enumerate(phrases)) + "\n")
        expect(len(p["skipped"]["decision"]) == len(phrases) and not p["rotations"],
               "review M5: eight common phrasings of a standing decision keep their rows (%d)"
               % len(p["skipped"]["decision"]))
        lk = tmp / "links"
        (lk / "archive").mkdir(parents=True)
        (lk / "scripts").mkdir()
        for f in ("notes.md", "my notes.md", "README.md", "archive/README.md"):
            (lk / f).write_bytes(b"x")
        out, ch, un = rewrite_links("see `[n5](notes.md)` and [n7](notes.md) [n1](<my notes.md>)"
                                    " [n6](README.md) [n3](scripts/)\n[r4]: notes.md",
                                    lk, lk / "archive")
        expect("`[n5](notes.md)`" in out, "review M6: a link inside a code span is not touched")
        expect("[n7](../notes.md)" in out and "(<../my notes.md>)" in out,
               "review M6: plain and angle-bracket links are re-pointed")
        expect("[n6](../README.md)" in out,
               "review M6: a same-named file in the archive does not capture the link")
        expect("[n3](../scripts/)" in out and "[r4]: ../notes.md" in out,
               "review M6: a directory link and a reference definition are re-pointed")

        # the write path under failure
        def write_case(name, fault):
            global _FAULT
            root = tmp / name
            (root / "archive").mkdir(parents=True)
            (root / "roadmap.md").write_bytes(("# D\n\n" + closed(1) + "\n- **#2** " + OPEN
                                               + "\n").encode("utf-8"))
            q, dp, ap = plan_for(root)
            before = dp.read_bytes()
            _FAULT = fault
            try:
                res = apply(dc, q, docket_path=dp, archive_path=ap, root=root,
                            docket_rel="roadmap.md", archive_rel="archive/" + ap.name)
            finally:
                _FAULT = None
            return res, dp, ap, before

        (ok, msg), dp, ap, before = write_case("w1", "docket-raise")
        expect(not ok and "could not write the docket" in msg and dp.read_bytes() == before
               and not ap.exists(),
               "review M2: a failed docket write restores the archive; no traceback")
        (ok, msg), dp, ap, before = write_case("w2", "docket-changes")
        expect(not ok and b"added by another session" in dp.read_bytes() and not ap.exists(),
               "review M1: a docket edited mid-run is left as the other session wrote it")
        expect(stub_style(["- **#1** ✅ x (" + ARROW + " [archive](archive/a.md))*"])[0]
               == "archive-link", "review L2: an archive-link stub is recognised mid-line")
        h7, _t = stub_head("- **#18** ✅ **DONE** " + "word " * 38 + "~~struck " + "x " * 90)
        expect(balanced(h7)[0] and "~~" not in h7, "review L1: never cut inside a strikethrough")

        # ---- stub heads, directly
        h, _t = stub_head("- **#12 ✅ DONE: (a parenthetical that opens early and runs " +
                          "on for a very long time " * 20 + ") tail")
        expect(balanced(h)[0] and h.startswith("- **#12 ✅"),
               "stub head: a parenthetical still open at the budget is never cut inside")
        h2, _t = stub_head("- **#13** ✅ DONE " + "word " * 30 + "`a code span (that runs on "
                           + "x " * 100 + "` tail")
        expect(balanced(h2)[0] and "`" not in h2, "stub head: never cut inside a code span")
        h3, _t = stub_head("- **#14** ✅ **DONE <!-- a comment that runs on " + "x " * 200 + "-->**")
        expect(balanced(h3)[0] and "<!--" not in h3, "stub head: never cut inside an HTML comment")
        h4, _t = stub_head("- **#15** ✅ **DONE " + "word " * 60 + "**")
        expect(h4.endswith("word**") and balanced(h4)[0],
               "stub head: a bold still open at the cut is closed")
        # The measured shape: the quoted colon is the LAST sentence end inside the budget, and
        # the head runs past the second-bold-pair shortcut, so without quote tracking the cut
        # lands on 'assigned:' and leaves the quotation open. (A fixture whose quote closes
        # well before the cut passes either way -- that was this arm's first, inert version.)
        h5, _t = stub_head("- **#16** ✅ **DONE 2026-09-27 (machine): `scripts/check-markers.py` "
                           "(run by the ship check) now compares the \"last assigned: #N\" line with "
                           "the highest row id in this file and fails when the line is BEHIND (the "
                           "next id would collide); a line AHEAD is fine. Measured on the live "
                           "docket: 301 rows, 0 findings, and the selftest scores 10/10 again.**")
        expect(h5.count('"') % 2 == 0 and "assigned:" not in h5[-12:],
               "stub head: never ends inside a quotation (%s)" % h5[-40:])
        h6, _t = stub_head("- **#17** ✅ **DONE: a 24\" monitor " + "word " * 60 + "**")
        expect(len(h6) > 60, "stub head: an inch mark (24\") opens no quotation")
        # A real #115 shape: long parenthesised outcome directly after CLOSED <date>,
        # followed by ' — [TAG] <title>.**'. Cutting before '(' would drop outcome and title.
        h8, _t = stub_head(
            "**#115 ✅ CLOSED 2026-11-12 (post-deploy battery sub-session, `PC`: "
            "post-deploy battery green " + DASH + " sentinel `-v14` 302, arms 2-6 as expected, "
            "arm 7 parity 124 of 124 match at `b06cc55`, arm 8 zombies 0; the live homepage "
            "carries `<style id=\"home-bar-labels\">`, its gold labels paint 5.04:1 at their "
            "lowest and the menu row stays one line at 1440 in Chrome and WebKit) " + DASH
            + " [A11Y/CONTRAST] The homepage menu's gold labels are under the contrast "
            "minimum.** *The Program* and *Assessment* paint at **4.11:1**.")
        expect(balanced(h8)[0] and "(post-deploy battery sub-session," in h8
               and "Chrome and WebKit)" in h8
               and "gold labels are under the contrast minimum.**" in h8
               and "*The Program*" not in h8,
               "stub head: an early long parenthetical keeps outcome and title")
        h9, _t = stub_head(
            "**#116 ✅ CLOSED 2026-11-12 (" + "outcome words " * 25 + ")** " + DASH
            + " [TAG] Plain title after bold outcome. Extra body sentence.")
        expect(balanced(h9)[0] and "[TAG] Plain title after bold outcome." in h9
               and "Extra body sentence" not in h9,
               "stub head: bold closing on ')' before '—' still keeps the title sentence")
        h10, _t = stub_head(
            "**#117 ✅ CLOSED 2026-11-12 (" + "very long runaway parenthetical " * 40
            + ") " + DASH + " [TAG] Title.**")
        expect(balanced(h10)[0] and len(h10) < 60,
               "stub head: a runaway parenthetical past PAREN_MAX still stops before '('")
        (tmp / "c" / "archive").mkdir(parents=True)
        (tmp / "c" / "a").mkdir()
        out, ch, un = rewrite_links("[a](nowhere.md) [[G#87]](a) [x](https://e.x/y.md)",
                                    tmp / "c", tmp / "c" / "archive")
        expect(not ch and "nowhere.md" in un and "[[G#87]](a)" in out,
               "links: prose naming a folder, a link resolving nowhere and a URL are left alone")
        (tmp / "c" / "doc.md").write_bytes(b"x")
        out, ch, un = rewrite_links("see [d](doc.md#part-2)", tmp / "c", tmp / "c" / "archive")
        expect(out == "see [d](../doc.md#part-2)",
               "links: a file link keeps its #fragment when re-pointed (%s)" % out)
        selftest_open(expect, dc, rl, tmp)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n%d passed, %d failed" % (passed, failed))
    print("selftest: %s" % ("ALL GREEN" if not failed else "FAILURES"))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
