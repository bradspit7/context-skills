#!/usr/bin/env python
"""Arrival-path unrun test tier open-item parser for currency-check.sh."""
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HEAD_RE = re.compile(r"^(#{1,6})[ \t]+(.*?)\s*$")
PAST_HEAD_RE = re.compile(
    r"(?:^|[^a-z])(?:recently\s+shipped|shipped|history|archive|archived|closed|resolved)(?:[^a-z]|$)"
)
LIVE_HEAD_LEAD_RE = re.compile(
    r"^(?:open(?:\s+items?)?|active|current|pending|live|next(?:\s+session)?|todo|owed|still\s+open|unrun|blockers?)\b",
    re.I,
)
FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
TABLE_ROW_RE = re.compile(r"^[ \t]*\|")
TABLE_DONE_CELL_RE = re.compile(
    r"^[ \t]*(?:done|resolved|closed|cleared|shipped|completed|\u2705)[ \t]*$", re.I
)
CHECKED_RE = re.compile(r"^[ \t]*[-*+][ \t]*\[[xX]\][ \t]+")


def is_past_heading(title):
    stripped = re.sub(r"\([^()]*\)", " ", title).strip()
    if LIVE_HEAD_LEAD_RE.match(stripped):
        return False
    return bool(PAST_HEAD_RE.search(stripped))


PHRASE_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(?:"
    r"(?P<qt>[Qq]uick tier not run on this wrap(?:'|\u2019)s commit)(?![A-Za-z0-9_-])"
    r"|"
    r"(?P<vl>[Vv]erify loop not run on `?(?P<sha>[0-9a-fA-F]{7,40})`?)(?![A-Za-z0-9_-])"
    r")"
)

LABEL_WORDS = (
    r"(?:open(?:\s+items?)?|still\s+open|pending|todo|owed|next(?:\s+session)?|"
    r"verify|quick\s+tier|test\s+tier|blocker|not\s+run(?:\s+on\s+what\s+went\s+live)?)"
)
DATE_PRE = r"(?:(?:\d{4}-\d{2}-\d{2}|\d{2}-\d{2})(?:[ \t]*\([^()\n]{1,40}\))?[ \t]*(?:[:\u2014\u2013-][ \t]*|[ \t]+))"
ALLOWED_PRE_RE = re.compile(
    r"^[ \t]*"
    r"(?:(?:[-*+]|\d+[.)])[ \t]+)?"
    r"(?:\[[ ]\][ \t]+)?"
    r"(?:" + DATE_PRE + r")?"
    r"(?:" + LABEL_WORDS + r":[ \t]*)?"
    r"(?:" + DATE_PRE + r")?"
    r"[\*_` \t]*$",
    re.I,
)
META_POST_RE = re.compile(
    r"^[ \t]*[`\*]*[ \t]*(?:item|phrase|line|note|marker|string|text|rule|clause|entry|"
    r"open\s+item|should\s+have|would\s+have|had\b)\b",
    re.I,
)
# Only an affirmative status about this item can discharge it. A bare colour or
# an unqualified result can refer to another run. Report that ambiguity.
STATUS_LABEL_RE = re.compile(
    r"^(?:is\s+)?(?:resolved|done|cleared|folded|completed|superseded)\s*[:,]\s*(.*)$",
    re.I,
)
FUTURE_RE = re.compile(r"\b(?:when\s+you\s+arrive|will\s+run|run\s+next|next\s+session)\b", re.I)
LABEL_OPEN_RE = re.compile(
    r"^(?:not\s+(?:yet|run|done|fixed|cleared|resolved|tested)\b|nothing(?:\s+yet)?\b"
    r"|no\b(?!\s+longer\b)|never\b|none(?:\s+yet)?\b|nope\b|pending\b|outstanding\b"
    r"|unresolved\b|open\b|tbd\b|waiting\b|blocked\b|deferred\b|skipped\b|owed\b"
    r"|still\s+(?:open|owed|pending|unresolved|waiting|needed|unrun|red|failing)\b)",
    re.I,
)
LABEL_DONE_RE = re.compile(
    r"^(?:(?:still\s+)?(?:green|passed|passing)\b|(?:now\s+)?(?:ran|run|verified|tested)\b"
    r"|by\b|on\s+`?[0-9a-f]{7,40}\b|after\b|no\s+longer\s+open\b|not\s+needed\b|n/?a\b"
    r"|recorded\s+in\b|folded\b|cleared\b|completed\b|superseded\b|fixed\b|shipped\b|\u2705)",
    re.I,
)
# A positive word followed by a deferral or a contradiction ("Done: by Friday", "Resolved:
# ran out of time", "Done: green locally, CI still red") is not a completion: report it.
DEFER_RE = re.compile(
    r"\b(?:tomorrow|tonight|later|soon|eventually|next\s+(?:week|time|wrap|run|arrival)"
    r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day|out\s+of\s+time|once|when|until|if"
    r"|still\s+(?:red|failing|open|owed|pending|unrun|waiting|running)|not\s+(?:yet|run)"
    r"|(?:result|outcome)s?\s+(?:(?:is|are)\s+)?(?:pending|unknown|not\s+(?:yet\s+)?(?:recorded|known|in))"
    r"|waiting|in\s+progress|unfinished|not\s+(?:finished|complete|completed))\b",
    re.I,
)
# A run "in the background" has finished only if the same clause names its result.
BACKGROUND_RE = re.compile(r"\bin\s+the\s+background\b", re.I)
RESULT_WORD_RE = re.compile(r"\b(?:green|passed|passing)\b|\d+\s*/\s*\d+|\b\d+\s+(?:passed|failed)\b|\u2705", re.I)


def deferred(s):
    return bool(DEFER_RE.search(s) or (BACKGROUND_RE.search(s) and not RESULT_WORD_RE.search(s)))


# A later clause of the same item reopens a completion only when it OPENS with a deferral about
# this run ("Still waiting on the result.", "Result pending."), never when it defers something
# else ("Full tier pending.") or negates one ("nothing pending").
LATER_DEFER_RE = re.compile(
    r"^(?:(?:the\s+)?(?:result|outcome)s?\s+(?:(?:is|are)\s+)?)?"
    r"(?:still\s+(?:waiting|running|pending|red|failing|open|owed|unrun)|pending|waiting|in\s+progress"
    r"|unfinished|unknown|not\s+(?:yet|run|finished|complete|completed|recorded|known))\b",
    re.I,
)
# "ran", "run", "by" and "after" name no result on their own ("Done: run started", "Done: after
# the merge"): they close only beside a commit or a result. The other LABEL_DONE_RE leads do.
WEAK_LEAD_RE = re.compile(r"^(?:now\s+)?(?:ran|run|by|after)\b", re.I)
RESULT_RE = re.compile(
    r"\b[0-9a-f]{7,40}\b|\b(?:green|passed|passing)\b|\d+\s*/\s*\d+"
    r"|\b\d+\s+(?:passed|failed|ran)\b|\u2705",
    re.I,
)
DONE_RE = re.compile(
    r"^(?:(?:is\s+)?(?:resolved|done|cleared|folded|completed|superseded)(?:$|\s+(?:by|on|after)\b)"
    r"|(?:since|already|marked|was)\s+run\b"
    r"|(?:now\s+run|ran|run)\s+on\s+`?[0-9a-f]{7,40}`?(?:$|[,:])"
    r"|recorded\s+in\s+(?:fold\s+)?commit\b|no\s+longer\s+open\b|\u2705)", re.I)
MAYBE_RE = re.compile(
    r"^(?:(?:it|this item|the (?:quick )?tier)\s+)?"
    r"(?:(?:is|was|now|may|be|possibly|probably|apparently)\s+)*"
    r"(?:green|passed|ran|run|recorded|done|resolved|completed|cleared)\b", re.I)


def completion(suffix):
    uncertain = False
    # A soft wrap can split a status or its negation. Only an explicit status
    # label on the next line opens a new clause without punctuation.
    suffix = re.sub(r"\n(?!(?:resolved|completed|cleared|done|superseded|folded):)", " ", suffix, flags=re.I)
    clauses = re.split(r"->|[;|\n]|\.(?=\s|$)", suffix)
    for ci, clause in enumerate(clauses):
        text = clause.strip(" \t,`")
        if not text:
            continue
        # A later clause of the same item that opens with a deferral ("Done: ran on abc1234. Still
        # waiting on the result.") contradicts the completion just as one in the same clause does.
        # Wrapping punctuation is not content: "(Still waiting on the result.)" opens with "Still".
        later_defer = any(LATER_DEFER_RE.match(c.lstrip(" \t,`()[]*_\"'\u2014\u2013-:")) for c in clauses[ci + 1:])
        # A label inside parentheses ("(done: ran on abc1234, green)") is still a label.
        labelled = text
        if labelled.startswith("("):
            labelled = labelled[1:].strip(" \t,`")
            if labelled.endswith(")") and "(" not in labelled:
                labelled = labelled[:-1].rstrip(" \t,`")
        lm = STATUS_LABEL_RE.match(labelled)
        if lm:
            rhs = lm.group(1).strip(" \t\u2014\u2013-,`")
            while rhs.startswith("(") and rhs.endswith(")"):
                rhs = rhs[1:-1].strip(" \t\u2014\u2013-,`")
            if rhs and "?" not in rhs and not FUTURE_RE.search(rhs):
                if LABEL_OPEN_RE.match(rhs):
                    continue
                if LABEL_DONE_RE.match(rhs):
                    if (deferred(rhs) or later_defer
                            or (WEAK_LEAD_RE.match(rhs) and not RESULT_RE.search(rhs))):
                        uncertain = True
                        continue
                    return "done"
            uncertain = True
            continue
        for part in re.split(r"[()]", text):
            status = part.strip(" \t,`")
            if not status:
                continue
            if DONE_RE.match(status) and "?" not in status and not FUTURE_RE.search(status):
                if deferred(text) or later_defer:
                    uncertain = True
                    continue
                return "done"
            if MAYBE_RE.match(status):
                uncertain = True
    return "uncertain" if uncertain else "open"


def logical_items(lines):
    parts = []
    bullet = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
    after_blank = False
    for line in lines:
        if not line.strip():
            after_blank = True
            continue
        separate = HEAD_RE.match(line) or FENCE_RE.match(line) or TABLE_ROW_RE.match(line) or line.lstrip().startswith(">")
        continuation = parts and bullet.match(parts[0]) and line[:1].isspace()
        if parts and (separate or bullet.match(line) or (after_blank and not continuation)):
            yield "\n".join(parts)
            parts = []
        if separate:
            yield line
        else:
            parts.append(line)
        after_blank = False
    if parts:
        yield "\n".join(parts)


def quoted_around(line, start, end):
    b, a = line[:start], line[end:]
    return any(b.endswith(o) and a.startswith(c)
               for o, c in (('"', '"'), ("'", "'"), ("\u201c", "\u201d"), ("\u2018", "\u2019")))


CMD_START_RE = re.compile(
    r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)*"
    r"(?:bash|sh|python|py|pytest|npm|pnpm|yarn|npx|node|cargo|go|make|just|dotnet|gradle|\./\S+)(?:\s|$)"
)
PLACEHOLDER_RE = re.compile(r"<[A-Za-z][A-Za-z0-9_.-]*>")
SLASH_CMD_RE = re.compile(r"^/[A-Za-z0-9_-]+(?:\s|$)")


def valid_cmd(c):
    c = c.strip()
    if not c or "\n" in c or "\r" in c:
        return None
    if SLASH_CMD_RE.match(c) or PLACEHOLDER_RE.search(c):
        return None
    if not CMD_START_RE.match(c):
        return None
    return c


def extract_verify_cmd(path):
    if not os.path.isfile(path):
        return None, "no CLAUDE.md"
    try:
        ctext = open(path, "r", encoding="utf-8", errors="replace").read()
    except OSError:
        return None, "CLAUDE.md could not be read"
    ctext = re.sub(r"<!--.*?-->", "", ctext, flags=re.S)
    specific, general, fenced_cmds = [], [], []
    cfence = None
    in_verify_sec = False
    vsec_lvl = 0
    cur_fenced = []
    used_first_fence = False
    for raw in ctext.splitlines():
        ln = raw.rstrip("\r")
        fm = FENCE_RE.match(ln)
        if fm:
            tok = fm.group(1)
            if cfence is None:
                cfence = (tok[0], len(tok))
                cur_fenced = []
                continue
            elif tok[0] == cfence[0] and len(tok) >= cfence[1]:
                cfence = None
                if in_verify_sec and not used_first_fence:
                    used_first_fence = True
                    cmds = []
                    for fl in cur_fenced:
                        s = re.sub(r"[ \t]+#.*$", "", fl).strip()
                        if not s or s.startswith("#"):
                            continue
                        cmds.append(s)
                    if len(cmds) == 1:
                        vc = valid_cmd(cmds[0])
                        if vc:
                            fenced_cmds.append(vc)
                    elif len(cmds) > 1:
                        fenced_cmds.append("__AMBIGUOUS__")
                continue
        if cfence is not None:
            if in_verify_sec and not used_first_fence:
                cur_fenced.append(ln)
            continue
        hm = HEAD_RE.match(ln)
        if hm:
            lvl = len(hm.group(1))
            ht = hm.group(2).strip().lower()
            if in_verify_sec and lvl <= vsec_lvl:
                in_verify_sec = False
            if ht in ("verify loop", "quick verify loop", "quick test tier", "quick tier"):
                in_verify_sec = True
                vsec_lvl = lvl
                used_first_fence = False
            continue
        for rx in (
            r"(?:the\s+)?quick\s+(?:verify\s+loop|test\s+tier|tier|verify)\s*(?:is|:)\s*`([^`]+)`",
            r"`([^`]+)`\s+runs\s+the\s+(?:quick\s+(?:test\s+)?tier|suites)\s+alone",
            r"^\|\s*\*{0,2}quick\s+(?:verify(?:\s+loop)?|test\s+tier|tier)\*{0,2}\s*\|\s*`([^`]+)`",
        ):
            for pm in re.finditer(rx, ln, re.I):
                vc = valid_cmd(pm.group(1))
                specific.append(vc if vc else "__INVALID__")
        for rx in (
            r"(?:the\s+)?(?<!quick\s)verify\s+loop\s*(?:is|:)\s*`([^`]+)`",
            r"^\|\s*\*{0,2}verify\s+loop\*{0,2}\s*\|\s*`([^`]+)`",
        ):
            for pm in re.finditer(rx, ln, re.I):
                vc = valid_cmd(pm.group(1))
                general.append(vc if vc else "__INVALID__")
    for bucket in (specific, general, fenced_cmds):
        if not bucket:
            continue
        uniq = list(dict.fromkeys(bucket))
        if len(uniq) == 1 and uniq[0] not in ("__INVALID__", "__AMBIGUOUS__"):
            return uniq[0], None
        return None, "CLAUDE.md does not name one unambiguous command"
    return None, "CLAUDE.md does not name a quick verify command"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    doc_path, claude_path, label, name = argv[0], argv[1], argv[2], argv[3]
    says = name or "the handoff"
    item = "the %s item" % name if name else "the handoff item"
    try:
        text = open(doc_path, "r", encoding="utf-8", errors="replace").read()
    except OSError as e:
        print("   %s: cannot tell whether %s holds an unrun-tier open item (%s)" % (label, doc_path, e))
        return 0

    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)

    found_phrase = None
    uncertain_phrase = None
    fence = None
    headings = []
    for line in logical_items(text.splitlines()):
        fm = FENCE_RE.match(line)
        if fm:
            tok = fm.group(1)
            if fence is None:
                fence = (tok[0], len(tok))
                continue
            elif tok[0] == fence[0] and len(tok) >= fence[1]:
                fence = None
                continue
        if fence is not None:
            continue
        hm = HEAD_RE.match(line)
        if hm:
            lvl = len(hm.group(1))
            title = hm.group(2).lower()
            headings = [(l, p) for (l, p) in headings if l < lvl]
            headings.append((lvl, is_past_heading(title)))
            continue
        if any(p for _, p in headings):
            continue
        if CHECKED_RE.match(line) or line.lstrip().startswith(">"):
            continue
        clean = re.sub(r"~~.*?~~", "", line, flags=re.S)
        clean = re.sub(r"(\*\*|__)(.+?)\1", r"\2", clean, flags=re.S)
        clean = re.sub(r"(?<!\w)([*_])(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", clean, flags=re.S)
        # Match across a Markdown soft wrap. Keep the same offsets in the original
        # text, where a newline can still introduce a separate completion status.
        clean = re.sub(r"[ \t]*\n[ \t]*", "\n", clean)
        flat = clean.replace("\n", " ")
        is_table = bool(TABLE_ROW_RE.match(line))
        matches = list(PHRASE_RE.finditer(flat))
        for pos, m in enumerate(matches):
            raw_match = m.group(0)
            if m.group("vl") and raw_match.count("`") == 1:
                b_tick = m.start() > 0 and clean[m.start() - 1] == "`"
                if not (b_tick and raw_match.endswith("`")):
                    continue
            if quoted_around(clean, m.start(), m.end()):
                continue
            prefix_src = flat[:m.start()]
            if is_table:
                cells = prefix_src.split("|")
                if any(TABLE_DONE_CELL_RE.match(c) for c in cells[:-1]):
                    continue
                prefix_src = cells[-1]
            pre = re.split(r";|[.!?]\s+", prefix_src)[-1]
            op = pre.rfind("(")
            if op >= 0 and op > pre.rfind(")"):
                pre = pre[op + 1:]
            # A second obligation can have its own resolution in this same bullet.
            end = matches[pos + 1].start() if pos + 1 < len(matches) else len(clean)
            post = clean[m.end():end]
            if "\u2705" in pre or not ALLOWED_PRE_RE.match(pre):
                continue
            if META_POST_RE.search(flat[m.end():end]):
                continue
            phrase = ("quick tier not run on this wrap's commit" if m.group("qt")
                      else "verify loop not run on " + m.group("sha"))
            state = completion(post)
            if state == "done":
                continue
            if state == "uncertain":
                uncertain_phrase = phrase
                continue
            found_phrase = phrase
            break
        if found_phrase:
            break

    if not found_phrase:
        if uncertain_phrase:
            print("   %s: cannot tell whether %s is still open -- %s" % (label, item, uncertain_phrase))
        return 0

    cmd, why = extract_verify_cmd(claude_path)
    if cmd:
        print("   %s: %s -- %s says %s" % (label, cmd, says, found_phrase))
    else:
        print("   %s: cannot tell this project's quick verify command (%s; none named) -- %s says %s" % (label, why, says, found_phrase))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
