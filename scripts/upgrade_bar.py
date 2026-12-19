"""upgrade_bar -- the G#846 global-rulebook bar and the structured-lesson check.

Stdlib only; no CLI. Installed flat beside file-inbox.py (the installer copies every
scripts/*.py to ~/.claude/), and loaded BY PATH -- never from sys.path:

    transcript-mining/file-row.py   loads <central-repo>/claude-infra/scripts/upgrade_bar.py
    file-inbox.py --lesson          loads the upgrade_bar.py sitting next to itself

THE BAR (G#846, ruled 2026-09-09). A docket row may Target the always-loaded rulebook --
the global CLAUDE.md, or Codex's global AGENTS.md -- only on SECOND BITE (the same
mechanism measured in two different projects) or when it is STRUCTURALLY UNSCOPEABLE (a
platform/toolchain/harness property no project can own). The row declares which, in its
body: `gate: second-bite (<projectA>, <projectB>)` or `gate: unscopeable (<layer>)`.

  * Scope is the GLOBAL rulebook only: `global CLAUDE.md` / `global AGENTS.md` (plain,
    quoted or with markdown emphasis: `global **CLAUDE.md**`), `CLAUDE.md (global)`, the
    committed mirrors `claude-infra/global-CLAUDE.md` and `codex-infra/global-AGENTS.md`,
    and the live files under a home directory (~, $HOME, %USERPROFILE%, C:\\Users\\<name>).
    A project's own CLAUDE.md or AGENTS.md is that project's file and is never in scope.
  * The Target is the row's `target` field, else EVERY `**Target:**` clause in the body, each
    ending at the next bold `**Label:**` clause -- a later "Scope note: not global CLAUDE.md"
    is not a Target, and a quoted label earlier in the prose does not hide the real clause.
  * A second-bite gate must name two DIFFERENT projects, at least one of them not the origin
    (see PROJECT NAMES below). Each entry is a project name, optionally followed by its
    incident, and only the entry's first word is compared: "(ACME #218, ACME #230)",
    "(ACME, acme)" and "(SHOP, SHOPSITE)" are each one project named twice, and the
    refusal's own `<projectA>` template, '?' or '...' name no project. The gate names
    projects, not rows; the row-level check is the lesson's second_bite.

WHY A DECLARATION AND NOT A CLASSIFIER. A mechanical classifier was built and measured
first: grouping the legacy rows by rulebook section put most of them in multi-project
sections, but a section is not a mechanism, and a keyword probe for platform terms flagged
41% with obvious false positives. So the gate is judgment the filer states, and the bar
checks that it is stated in a checkable form. Legacy rows filed before the ruling are not
rewritten by this module.

THE LESSON CHECK (U2). `file-inbox.py --lesson` files a lesson only if its file opens
with a front-matter block:

    ---
    origin_project: ACME
    route: b                      # a | b | c | d  (see ROUTES)
    second_bite: ABC-Website:218  # <project>:<row id>; required for route b
    mechanism: one line naming the failure mechanism
    target: the file or skill the fix edits
    ---

Keys are case-insensitive and `second-bite` reads as `second_bite`; values may be quoted,
and a ` # comment` after a value is not part of it (so the example above files as written;
a value that is only a comment, `mechanism: # TODO`, counts as missing). Route b's second
bite must be a DIFFERENT project from the origin and a ROW that the U2 corpus helper
(docket_corpus.py) finds in that project's real docket files -- open, closed or of
unreadable state all count as recorded; 'absent' is refused, and a project in which the
corpus finds no docket file at all is "cannot verify", never "absent". If the helper cannot
be loaded, route b is refused ("cannot verify second bite"): fail closed. Routes a, c and d
need no lookup. The bar applies to lessons too: a lesson whose target is the global
rulebook must be route a (platform trap) or route b (verified second bite).

PROJECT NAMES. The estate's projects are DIRECTORIES, and a filer's label is often shorter
(measured: 'ACME' for a directory named 'ACME TOOLS - ...', 'SHOPSITE' for
'SHOPSITE-main'). Names are compared case-folded with spaces and punctuation dropped, and a
name that BEGINS another is the same project (`same_project`): so 'SHOP'/'SHOPSITE' and
'ACME'/'ACME TOOLS ...' are one project -- in a row gate and against the origin.
The second bite's project and the origin must be plain NAMES: the corpus reads 'here',
'all', 'project:<dir>', 'root:<path>', '.' and any directory path as a scope, which a name
comparison cannot see through (the origin's own directory spelled as a path is not the
string 'ACME'), so those are refused. The label resolves ONLY through the list of projects
directly under the estate parent -- never the cwd's own checkout, which the corpus adds when
run from elsewhere -- to the ONE directory it names; none, or several ('ABC' when ABC-Website
and ABC-Tools both exist), is refused. The origin check runs on the label, on the directory
it resolves to, and for a central docket row (id G#N) on the project its `CANDIDATE
(<project> <date>, ...)` stamp says FILED it: the central repo records other projects'
lessons, so its row for the origin's own filing is the first bite, not a second. A central
row with no stamp cannot be attributed and is refused. Known limit: an alias that is not a
prefix (an abbreviation such as 'SW' for a longer name) is not recognised.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

# --- scope: the global rulebook, never a project's own file ----------------------------
# A Windows user name may contain a space, so the user segment runs to the next separator.
_HOME = r"(?:~|\$HOME|%USERPROFILE%|\b[A-Za-z]:[\\/]Users[\\/][^\\/`'\"\n]+)"
_EMPH = r"[`'\"*_]*"   # quotes or markdown emphasis between the words: global **CLAUDE.md**
RULEBOOK_PATTERNS = (
    r"\bglobal[ -]+" + _EMPH + r"CLAUDE\.md",        # "global CLAUDE.md", claude-infra/global-CLAUDE.md
    r"\bCLAUDE\.md" + _EMPH + r"\s*\(global\)",      # "`CLAUDE.md` (global)"
    _HOME + r"[\\/]\.claude[\\/]CLAUDE\.md",         # the live file: ~/.claude/CLAUDE.md
    r"\bglobal[ -]+" + _EMPH + r"AGENTS\.md",        # Codex: "global AGENTS.md", codex-infra/global-AGENTS.md
    r"\bAGENTS\.md" + _EMPH + r"\s*\(global\)",      # "`AGENTS.md` (global)"
    _HOME + r"[\\/]\.codex[\\/]AGENTS\.md",          # the live file: ~/.codex/AGENTS.md
)
RULEBOOK_TARGET_RE = re.compile("|".join(RULEBOOK_PATTERNS), re.I)
GATE_RE = re.compile(r"gate:\s*(second-bite|unscopeable)\b([^\n]*)", re.I)
# The body's Target clause runs from `**Target:**` to the next bold `**Label:**`, the
# row's `_(...)` provenance stamp, or the end of the body.
TARGET_CLAUSE_RE = re.compile(
    r"\*\*Target(?:\s*\([^)\n]*\))?(?::\*\*|\*\*:)\s*(.*?)"
    r"(?=\*\*[A-Z][^*\n]{0,60}?(?::\*\*|\*\*:)|_\(|\Z)", re.S)


def project_key(name):
    """One comparable spelling of a project name: case-folded, spaces and punctuation gone."""
    return re.sub(r"[\W_]+", "", str(name or "").casefold())


def same_project(a, b):
    """Are two project names one project? Equal keys, or one key a PREFIX of the other.

    Labels and directory names differ in practice (measured on the live estate: the label
    'ACME' for a directory 'ACME TOOLS - ...', 'SHOPSITE' for 'SHOPSITE-main',
    and 'SHOP' used for SHOPSITE in the docket itself). For a second-bite check the safe
    reading of a prefix pair is ONE project: the cost is a refusal a filer can answer by
    naming a genuinely different project, never a second bite granted inside the origin.
    """
    ka, kb = project_key(a), project_key(b)
    if not ka or not kb:
        return ka == kb
    return ka.startswith(kb) or kb.startswith(ka)


# The refusal prints `<projectA>, <projectB>`; pasting that back (with or without the angle
# brackets) is the cheapest way to silence it, so those are not project names (G#385).
_TEMPLATE_NAMES = ("projecta", "projectb")


def gate_projects(inner):
    """The project each comma-separated entry of a `gate: second-bite (...)` names.

    An entry is a project name, optionally followed by its incident -- the refusal asks for
    "the incident in each" -- so only the entry's FIRST word is the project: 'ACME #218'
    and 'ACME mailer' both name ACME. Cutting a multi-word name to its first word
    ('Central tooling' -> 'Central') can only make two entries MORE alike, i.e. more often
    refused, never let one project count twice. Entries with no letter or digit ('?', '...'),
    template placeholders and entries that start with the incident ('#218 in X') name nothing.
    """
    out = []
    for entry in str(inner or "").split(","):
        e = entry.strip()
        if not e or "<" in e or ">" in e:
            continue
        lead = re.split(r"[\s#:(\[]", e, 1)[0]
        key = project_key(lead)
        if not key or key in _TEMPLATE_NAMES:
            continue
        out.append(lead)
    return out


def target_clause(row):
    """The row's Target: its `target` field if non-blank, else EVERY Target clause in the body.

    Every clause, not the first: measured on the live docket, rows that discuss Target
    parsing quote the `**Target:**` label in prose before their real Target clause, and a
    first-clause read let four of them escape the bar. Each clause still ends at the next
    bold label, so a later "Scope note: not global CLAUDE.md" is not part of any clause.
    """
    tgt = row.get("target")
    if tgt is not None and str(tgt).strip():
        return str(tgt)
    body = row.get("body") or ""
    return "\n".join(m.group(1) for m in TARGET_CLAUSE_RE.finditer(body))


def names_rulebook(text):
    return bool(RULEBOOK_TARGET_RE.search(text or ""))


def bar_violation(row, origin=None):
    """None if the row clears the G#846 bar, else the operator-facing reason.

    `origin` is the filing project; it defaults to row['project'].
    """
    if not names_rulebook(target_clause(row)):
        return None
    if origin is None:
        origin = row.get("project")

    g = GATE_RE.search((row.get("target") or "") + " " + (row.get("body") or ""))
    if not g:
        return ("Target names the global rulebook (CLAUDE.md or AGENTS.md) but the row declares no\n"
                "    G#846 gate. Add ONE of these to the row body:\n"
                "      gate: second-bite (<projectA>, <projectB>)   -- name BOTH, with the incident in each\n"
                "      gate: unscopeable (<layer>)                  -- the platform/toolchain/harness layer that owns it\n"
                "    No gate clears -> re-Target to the ORIGINATING project's docket or a skill,\n"
                "    and add `promote-on: second bite` so a recurrence PROMOTES it instead of\n"
                "    re-deriving it. A kernel you are confident generalises is exactly the case\n"
                "    the bar is about: a second project is the evidence FOR that confidence.")
    kind, rest = g.group(1).lower(), g.group(2)
    if kind == "second-bite":
        # Both projects must be NAMED. "gate: second-bite" alone is the shape that
        # would let the bar be satisfied by asserting it.
        inner = rest[rest.find("(") + 1:rest.find(")")] if "(" in rest and ")" in rest else ""
        named = gate_projects(inner)
        # ONE guard for both shapes: fewer than two names, or two names that are one
        # project. (A separate count check was measured redundant: its mutation survived.)
        distinct = [p for i, p in enumerate(named)
                    if not any(same_project(p, q) for q in named[:i])]
        if len(distinct) < 2:
            if len(named) < 2:
                return ("declares `gate: second-bite` but names %d project(s) -- name BOTH,\n"
                        "    each entry STARTING with the project's name, e.g.\n"
                        "    `gate: second-bite (ACME #218, ABC-Website #44)`. Second bite is a CLAIM\n"
                        "    about two measurements; a gate that does not name them cannot be checked\n"
                        "    (template placeholders and entries with no letters name no project)."
                        % len(named))
            return ("declares `gate: second-bite (%s)` but that is ONE project named %d times\n"
                    "    (only each entry's first word is its project; names are compared case-folded,\n"
                    "    ignoring spaces and punctuation, and a name that begins another -- SHOP /\n"
                    "    SHOPSITE -- is the same project). A second bite is the same mechanism\n"
                    "    measured in a DIFFERENT project%s."
                    % (inner.strip(), len(named),
                       " than the origin %r" % origin if origin else ""))
        # 'Same project' is a PREFIX relation, and a prefix relation is not transitive:
        # ABC-Website and ABC-Tools are two projects, yet each one is the origin 'ABC'. So two
        # distinct names do NOT imply one differs from the origin -- check it.
        if origin and all(same_project(p, origin) for p in distinct):
            return ("declares `gate: second-bite (%s)` but every project it names is the origin %r\n"
                    "    under another name (a name that begins another is the same project). A\n"
                    "    second bite is the same mechanism measured in a project OTHER than the origin."
                    % (inner.strip(), origin))
    else:
        if "(" not in rest or ")" not in rest or not rest[rest.find("(") + 1:rest.find(")")].strip():
            return ("declares `gate: unscopeable` but names no owning layer -- say which\n"
                    "    layer owns it, e.g. `gate: unscopeable (Windows git-bash)`.")
    return None


# --- structured lessons ------------------------------------------------------------------

class FrontMatterError(ValueError):
    """The file opens a front-matter block that cannot be read."""


# A value's comment starts at a `#` that opens the value, or that follows whitespace and
# is followed by whitespace or the end: YAML's rule, narrowed so that row ids such as
# `#218` or `G#691` inside a value stay part of it.
_VALUE_COMMENT_RE = re.compile(r"^#|\s#(?:\s|$)")


def _front_matter_value(raw):
    """One value: a quoted value keeps everything inside its quotes; otherwise a trailing
    comment is dropped. A value that was only a comment ('# TODO') comes back empty, which
    the lesson check then reports as a MISSING key."""
    v = raw.strip()
    if v[:1] in ("'", '"'):
        end = v.find(v[0], 1)
        if end > 0:
            after = v[end + 1:].strip()
            if not after or after.startswith("#"):
                return v[1:end].strip()
    m = _VALUE_COMMENT_RE.search(v)
    return v[:m.start()].strip() if m else v


def parse_front_matter(text):
    """(meta, body). Only a block that starts on the file's FIRST line counts.

    `---` / `key: value` lines / `---`. CRLF and a leading BOM are tolerated, keys are
    lower-cased with hyphens read as underscores, matching quotes around a value are
    dropped, blank lines and `#` comment lines are skipped, and a trailing ` # comment`
    after a value is not part of it (`_front_matter_value`). A file without the block gives
    ({}, text) unchanged. An unclosed block, a line that is not `key: value`, or a
    repeated key raises FrontMatterError -- never a silently partial read.
    """
    src = text[1:] if text.startswith("\ufeff") else text
    lines = src.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return {}, text
    meta = {}
    for i, raw in enumerate(lines[1:], start=2):
        line = raw.rstrip("\r\n")
        if line.strip() == "---":
            return meta, "".join(lines[i:])
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if ":" not in s:
            raise FrontMatterError("front matter line %d is not `key: value`: %r" % (i, s[:80]))
        key, _, value = s.partition(":")
        key = key.strip().lower().replace("-", "_")
        value = _front_matter_value(value)
        if not key:
            raise FrontMatterError("front matter line %d has no key: %r" % (i, s[:80]))
        if key in meta:
            raise FrontMatterError("front matter key %r appears twice (line %d)" % (key, i))
        meta[key] = value
    raise FrontMatterError("front matter opened with --- on line 1 but was never closed with ---")


LESSON_KEYS = ("origin_project", "route", "mechanism", "target")
ROUTES = {
    "a": "a platform/OS/harness trap any project can hit",
    "b": "a second project has the same mechanism (a verified docket row)",
    "c": "the fix edits a shared skill, hook, runnable, catalog entry or shared-toolkit script",
    "d": "catastrophic-if-wrong: shared on the first bite, written at mechanism level only",
}
RULEBOOK_ROUTES = ("a", "b")
_ROUTE_RE = re.compile(r"^([a-z])(?:$|[\s:()\-_.,].*)", re.S)


def parse_route(value):
    """'b', 'B', 'b-second-bite', 'c (shared artifact)' -> the letter; anything else -> None."""
    m = _ROUTE_RE.match(str(value or "").strip().lower())
    if not m or m.group(1) not in ROUTES:
        return None
    return m.group(1)


def parse_second_bite(value):
    """'<project>:<row id>' -> (project, row_id). Raises ValueError on any other shape."""
    s = str(value or "").strip()
    project, sep, row_id = s.rpartition(":")
    project, row_id = project.strip(), row_id.strip()
    if not sep or not project or not row_id or any(c.isspace() for c in row_id):
        raise ValueError("second_bite must be <project>:<row id>, e.g. ABC-Website:218 -- got %r" % s)
    return project, row_id


class CorpusUnavailable(RuntimeError):
    """The U2 corpus helper could not be found or loaded."""


def corpus_candidates():
    """Where docket_corpus.py lives relative to this file, installed layout first."""
    here = Path(__file__).resolve().parent
    rel = Path("skills") / "analyze-context" / "scripts" / "docket_corpus.py"
    return [here / rel,            # ~/.claude/upgrade_bar.py -> ~/.claude/skills/...
            here.parent / rel]     # <repo>/claude-infra/scripts/ -> <repo>/claude-infra/skills/...


def load_corpus():
    for p in corpus_candidates():
        if p.is_file():
            try:
                spec = importlib.util.spec_from_file_location("docket_corpus", str(p))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            except Exception as e:  # a broken helper is as unusable as a missing one
                raise CorpusUnavailable("docket_corpus.py at %s failed to load: %s: %s"
                                        % (p, type(e).__name__, e))
            return mod
    raise CorpusUnavailable("docket_corpus.py not found (looked in %s)"
                            % ", ".join(str(p) for p in corpus_candidates()))


_NOT_A_NAME_RE = re.compile(r"[\\/:]")
_SCOPE_WORDS = ("here", "all", ".", "..")


def name_problem(label):
    """None if `label` is a plain project NAME, else why it is not.

    The corpus reads a project argument as a SCOPE when it can: 'here', 'all',
    'project:<dir>', 'root:<path>', '.', or any existing directory path. A name check that
    compares strings cannot see through that -- 'root:<the origin's own directory>' is not
    the string 'ACME' -- so a second bite (and the origin it is compared with) must be a
    name the estate lists, never a scope or a path.
    """
    s = str(label or "").strip()
    if _NOT_A_NAME_RE.search(s) or s.casefold() in _SCOPE_WORDS:
        return ("%r is a path or a corpus scope, not a project name -- write the project's name "
                "as the estate lists it (e.g. ABC-Website)" % s)
    if not project_key(s):
        return "%r has no letter or digit, so it is not a project name" % s
    return None


def estate_projects(dc):
    """[(name, root)] for every project DIRECTLY under the estate parent.

    Asked from the parent itself, so the corpus adds no 'current' project: run from outside
    the estate, the corpus lists the cwd's own checkout as a project, and that checkout is
    usually the ORIGIN. Anything still marked current is dropped for the same reason.
    """
    par = dc.default_parent()
    _par, listing = dc.projects(par, cwd=par)
    return [(str(p["name"]), str(p["root"])) for p in listing if not p.get("current")]


def resolve_project(dc, label):
    """((name, root), None) for the ONE estate project the label names, else (None, reason).

    An exact (case-folded) directory name wins; otherwise the label resolves to the single
    project that is the same project by `same_project` -- a directory 'SHOPSITE-main' for
    the label 'SHOPSITE'. None or several: refused, never guessed.
    """
    try:
        estate = estate_projects(dc)
    except Exception as e:
        return None, "the estate's project list could not be read: %s: %s" % (type(e).__name__, e)
    want = str(label).strip().casefold()
    exact = [e for e in estate if e[0].casefold() == want]
    hits = exact if len(exact) == 1 else sorted({e for e in estate if same_project(e[0], label)})
    if len(hits) == 1:
        return hits[0], None
    if not hits:
        return None, ("no project in the estate is named %r or begins with it (known: %s)"
                      % (label, ", ".join(sorted({n for n, _ in estate})) or "none"))
    return None, ("the label %r is ambiguous -- it names %s; write the project's directory name"
                  % (label, ", ".join(n for n, _ in hits)))


def _names_origin(sb, origin, via=None):
    return ("second bite %s names the origin project %r%s -- a second bite is a DIFFERENT\n"
            "    project (names compared case-folded; a name that begins another is the same project)"
            % (sb, origin, " (it resolves to %r)" % via if via else ""))


# A central docket row (id G#N) records a lesson FILED BY another project, and says which in
# its stamp: `- **G#691** <glyph> **CANDIDATE (ABC-Website 2026-08-22, ingested from ...)`.
STAMP_RE = re.compile(r"^\s*(?:>\s*)?-\s+\*\*G#\d+\*\*\s+\S+\s+\*\*[A-Z][A-Za-z-]*\s*\(([^,;)\n]*)")


def stamp_project(head):
    """The filing project a central row's stamp names ('ABC-Website'), or None."""
    m = STAMP_RE.match(head or "")
    if not m:
        return None
    proj = re.sub(r"\s*\d{4}-\d{2}-\d{2}.*$", "", m.group(1)).strip()
    return proj or None


def _row_head(path, line):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as fh:
            for i, text in enumerate(fh, start=1):
                if i == line:
                    return text.rstrip("\r\n")
    except OSError:
        return None
    return None


def central_row_problem(rows, sb, origin):
    """Why a G# row cannot be the origin's second bite, else None.

    The project that RECORDED a central row is the one its stamp names, not the central
    repo: citing 'central:G#N' for a lesson the origin itself filed would count one project
    twice. A central row none of whose copies carries a stamp cannot be attributed, so it
    cannot verify anything (fail closed). Each stamp is compared whole and by its first word
    ('ACME invoices' is ACME).
    """
    central = [r for r in rows if str(r.get("id", "")).upper().startswith("G#")]
    if not central:
        return None
    stamps = [stamp_project(_row_head(r.get("path"), r.get("line"))) for r in central]
    named = [s for s in stamps if s]
    if not named:
        return ("cannot verify second bite %s -- it is a central docket row (G#), which records a\n"
                "    lesson FILED BY some project, and no copy of it carries a `CANDIDATE (<project>\n"
                "    <date>, ...)` stamp naming which one. Cite the row in that project's own docket."
                % sb)
    for s in named:
        if same_project(s, origin) or same_project(s.split()[0], origin):
            return ("second bite %s is the origin's OWN filing: its CANDIDATE stamp says the central\n"
                    "    docket recorded it from %r, which is the origin %r. That is the first bite;\n"
                    "    a second bite is a row recorded by a DIFFERENT project." % (sb, s, origin))
    return None


def _corpus_blind(dc, scope, name):
    """Why the corpus cannot vouch for an absence in this project, else None."""
    try:
        res = dc.discover(project=scope)
    except Exception as e:
        return "the corpus could not index %s: %s: %s" % (name, type(e).__name__, e)
    errors = list(getattr(res, "errors", None) or [])
    if errors:
        return "the corpus hit read errors in %s (%s)" % (name, "; ".join(errors)[:300])
    if list(getattr(res, "no_docket", None) or []):
        return ("the corpus found no docket file in %s (a roadmap.md, docket.md or *-docket.md at\n"
                "    its root, context/, continuation/ or docs/, or a path listed in its\n"
                "    docket-corpus.json), so a missing row there proves nothing. Register the\n"
                "    project's docket path in %s/docket-corpus.json and file again." % (name, name))
    return None


def verify_second_bite(project, row_id, corpus=None, origin=None):
    """None if <project>'s docket files hold row <row_id>, else the reason. Fails closed.

    `project` must be a plain name (`name_problem`) and resolves ONLY through the estate's
    project list -- never through the corpus's own reading of it as a scope or path.
    `origin` (the filing project) may not be the second bite's project: checked on the label,
    on the directory it resolves to, and -- for a central G# row -- on the project its
    stamp says filed it.
    """
    sb = "%s:%s" % (project, row_id)
    bad = name_problem(project)
    if bad:
        return "cannot verify second bite %s -- %s" % (sb, bad)
    if origin and same_project(project, origin):
        return _names_origin(sb, origin)
    try:
        dc = corpus if corpus is not None else load_corpus()
    except CorpusUnavailable as e:
        return "cannot verify second bite %s -- %s" % (sb, e)
    hit, why = resolve_project(dc, project)
    if hit is None:
        return "cannot verify second bite %s -- %s" % (sb, why)
    name, root = hit
    if origin and same_project(name, origin):
        return _names_origin(sb, origin, name)
    scope = "root:%s" % root
    try:
        detail = dc.state_detail(scope, row_id)
        st = detail["state"]
    except Exception as e:  # any lookup failure is an unverified claim, never a pass
        return "cannot verify second bite %s -- %s: %s" % (sb, type(e).__name__, e)
    if st == "absent":
        blind = _corpus_blind(dc, scope, name)
        if blind:
            return "cannot verify second bite %s:%s -- %s" % (name, row_id, blind)
        return ("second bite %s:%s is ABSENT: no row %s in %s's docket files.\n"
                "    A second bite is a ROW that already records the same mechanism in that project:\n"
                "    file it there first, or keep the lesson in its own project with\n"
                "    `promote-on: second bite`." % (name, row_id, row_id, name))
    if st not in ("open", "closed", "unknown"):
        return "cannot verify second bite %s:%s -- unexpected state %r" % (name, row_id, st)
    if origin:
        return central_row_problem(detail.get("rows") or [], "%s:%s" % (name, row_id), origin)
    return None


def lesson_violation(meta, corpus=None):
    """None if the front matter makes a fileable lesson, else every problem, one per line."""
    meta = meta or {}
    problems = []
    missing = [k for k in LESSON_KEYS if not str(meta.get(k) or "").strip()]
    if missing:
        problems.append("missing required front-matter key(s): %s" % ", ".join(missing))
    origin = str(meta.get("origin_project") or "").strip()
    if origin and name_problem(origin):
        # A path or scope here would slip past every origin comparison below.
        problems.append("origin_project: %s" % name_problem(origin))
        origin = ""
    route_raw = str(meta.get("route") or "").strip()
    route = parse_route(route_raw)
    if route_raw and route is None:
        problems.append("route %r is not a route -- use one of: %s" % (
            route_raw, "; ".join("%s = %s" % kv for kv in sorted(ROUTES.items()))))
    if route == "b":
        sb = str(meta.get("second_bite") or "").strip()
        if not sb:
            problems.append("route b needs `second_bite: <project>:<row id>` -- the row in ANOTHER "
                            "project that records the same mechanism")
        else:
            try:
                project, row_id = parse_second_bite(sb)
            except ValueError as e:
                problems.append(str(e))
            else:
                why = verify_second_bite(project, row_id, corpus, origin)
                if why:
                    problems.append(why)
    target = str(meta.get("target") or "")
    if route in ROUTES and route not in RULEBOOK_ROUTES and names_rulebook(target):
        problems.append("target names the global rulebook, which G#846 reserves for route a "
                        "(a platform trap) or route b (a verified second bite); route %s -- "
                        "re-target to the artifact the fix edits" % route)
    return "\n".join(problems) or None


def lesson_text_violation(text, corpus=None):
    """(meta, reason-or-None) for a whole lesson file."""
    try:
        meta, _body = parse_front_matter(text)
    except FrontMatterError as e:
        return {}, str(e)
    return meta, lesson_violation(meta, corpus)
