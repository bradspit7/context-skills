#!/usr/bin/env python
"""conservation-check.py -- U4: prove a rulebook cut dropped no rule.

U4 shrinks the always-loaded global rulebook by moving each section's rules to where they act
(a core kernel, a user-level path rule, an armed guard card, a firing skill, a runnable
constant) and its incident narrative to the reference file. The silent direction is LOSS: a
how-to-apply clause that no destination carries reads exactly like a good edit (G#845: rule
and story share bullets, so no mechanical extraction is safe). This checker is the gate.

It reads a MANIFEST (one per stage of the cut; the source setup kept them as
upgrade-loop/u4/manifest-stage<N>.json) mapping every rule unit of the cut sections to a
destination, and checks it against the FROZEN copy of the rulebook (the manifest's `frozen`
file names it and its sha256, for example archive/global-CLAUDE-<date>.md):

  FROZEN     the frozen file's sha256 equals frozen.json's (else INVALID, exit 2)
  SECTIONS   each named section heading occurs exactly once in the frozen copy
  SOURCE     each item's `source` is a verbatim span (whitespace-collapsed) of its section
  COVERAGE   DERIVED from the frozen bytes, never from the manifest's own list (G#411): every
             bold lead that opens a bullet or paragraph, and every **Rule** / **How to apply** /
             **Fix** / **Remedy** clause up to its first sentence end, must lie inside some
             item's source. `partial: {heading: span}` limits a section to the text up to the
             end of `span`, so a section cut in two stages is not over-counted.
             `hold: {heading: [span, ...]}` keeps mid-section spans that STAY verbatim in the
             core for a later stage: their units and refs are out of scope, but only while
             the core still carries each span byte-identically.
  HELD       each held span occurs byte-identically in the current core (an edited or
             dropped held span is a finding, never a silent pass)
  REFS       every G#NNN of the (in-scope) section occurs in what this cut wrote: core lines
             absent from the frozen copy, reference lines absent at the frozen source commit,
             and the files the items name (never an untouched section that still cites it)
  ANCHOR     each item's `anchor` occurs in its destination file
  DEST       the destination is a valid kind: core | rule:<file> | reference |
             skill:<update-context|analyze-context>/<file> | runnable:<path> (+ an existing
             `test`) | card:<id> (in guard_cards.CARDS with mode deny/warn/rewrite: a `log`
             card never reaches the model) | dropped
  RULEFILES  a rule:<file> destination has a non-empty `paths:` list, unless the manifest's
             `rules` map declares it {"unconditional": true} (then the size ratchet counts it)
  DROPPED    every dropped item is printed with its reason, which must be >= 20 characters

Destinations are read from the worktree, or from a git revision with --ref (then the output
says how many uncommitted files were NOT included, G#432). Zero items or zero coverage units
is INVALID, never a clean 0.

Exit: 0 = conserved, 1 = findings, 2 = INVALID / usage.

Usage:  python conservation-check.py <manifest.json> [--ref REV] [--repo DIR]
        python conservation-check.py --selftest
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# The central tooling repo: UPGRADE_LOOP_REPO, else the folder above this one.
REPO = Path(os.environ.get("UPGRADE_LOOP_REPO") or Path(__file__).resolve().parent.parent)
# Repo-relative destinations, read from the worktree or from a git revision (--ref): the
# committed rulebook copy, the path-rule folder, the provenance reference, the guard-card
# module and the skills folder. Each is overridable through the environment.
CORE = os.environ.get("UPGRADE_LOOP_RULEBOOK", "global/CLAUDE.md")
RULES_DIR = os.environ.get("UPGRADE_LOOP_RULES_DIR", "rules")
REFERENCE = os.environ.get("UPGRADE_LOOP_PROVENANCE", "global/provenance.md")
CARDS_MODULE = os.environ.get("UPGRADE_LOOP_CARDS_MODULE", "scripts/guard_cards.py")
SKILLS_DIR = os.environ.get("UPGRADE_LOOP_SKILLS_DIR", "skills")
FIRING_SKILLS = ("update-context", "analyze-context")
ARMED_MODES = ("deny", "warn", "rewrite")
CHECKS = ("FROZEN", "SECTIONS", "SOURCE", "COVERAGE", "REFS", "ANCHOR", "DEST", "RULEFILES",
          "DROPPED", "HELD")

REF_RE = re.compile(r"\bG#(\d+)\b")
BLOCK_START_RE = re.compile(r"^(?:[-*] |\d+\. )")
LEAD_RE = re.compile(r"^(?:[-*] |\d+\. )?\*\*(.+?)\*\*", re.S)
MARKER_RE = re.compile(r"\*\*(?:Rule|How to apply|Fix|Remedy)\b")


class Invalid(Exception):
    pass


def ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def norm(s):
    """Whitespace-collapsed, markdown emphasis and backticks dropped (comparison form)."""
    return ws(re.sub(r"[*`]", "", s or ""))


def span_end(haystack, needle):
    """Raw end offset of `needle` in `haystack`, matching across any whitespace run, or -1."""
    toks = ws(needle).split(" ")
    if not toks or toks == [""]:
        return -1
    m = re.search(r"\s+".join(re.escape(t) for t in toks), haystack)
    return m.end() if m else -1


def span_range(haystack, needle):
    """(start, end) raw offsets of `needle` in `haystack`, matching across any whitespace run,
    or None."""
    toks = ws(needle).split(" ")
    if not toks or toks == [""]:
        return None
    m = re.search(r"\s+".join(re.escape(t) for t in toks), haystack)
    return (m.start(), m.end()) if m else None


def sections(text):
    """{heading text after '## ': section text including its heading line}, in order."""
    out, order = {}, []
    cur, buf = None, []
    for line in text.split("\n"):
        if line.startswith("## "):
            if cur is not None:
                out.setdefault(cur, []).append("\n".join(buf))
            cur, buf = line[3:].strip(), [line]
            order.append(cur)
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        out.setdefault(cur, []).append("\n".join(buf))
    return out


def units(section_text, limit=None):
    """The rule units of one section, derived from its bytes: [(offset, unit text)].

    A unit is a bold lead opening a block (a top-level bullet, a numbered item, or the first
    line of a paragraph), or a **Rule**-family clause up to its first sentence end (at most
    200 characters). `limit` (a raw offset) drops units that start at or after it."""
    found = []
    lines = section_text.split("\n")
    offset = 0
    prev_blank = True
    for i, line in enumerate(lines):
        is_start = (bool(BLOCK_START_RE.match(line)) or (prev_blank and line.strip()
                    and not line.startswith(("#", " ", "|", ">"))))
        if is_start and i > 0:
            block = [line]
            for nxt in lines[i + 1:]:
                if not nxt.strip() or BLOCK_START_RE.match(nxt):
                    break
                block.append(nxt)
            joined = "\n".join(block)
            m = LEAD_RE.match(joined)
            if m and ws(m.group(1)):
                found.append((offset, "**" + ws(m.group(1)) + "**"))
            else:
                # A block with no bold lead still carries a rule (a plain-prose section
                # would otherwise derive ZERO units, and deleting it whole would pass):
                # its first sentence, at most 160 characters, is the unit.
                body = BLOCK_START_RE.sub("", joined, count=1)
                sm = re.search(r"(?<=[.!?:])(?:\s|$)", body)
                first = ws(body[:sm.start()] if sm else body)[:160]
                if first:
                    found.append((offset, first))
        prev_blank = not line.strip()
        offset += len(line) + 1
    for m in MARKER_RE.finditer(section_text):
        tail = section_text[m.start():m.start() + 400]
        end_m = re.search(r"(?<=[.!?])(?:\s|$)|\n\s*\n|\n[-*] ", tail[3:])
        clause = tail[:end_m.start() + 3] if end_m else tail
        found.append((m.start(), ws(clause[:200])))
    found = [(o, u) for (o, u) in found if limit is None or o < limit]
    seen, out = set(), []
    for o, u in sorted(found):
        if u not in seen:
            seen.add(u)
            out.append((o, u))
    return out


def load_cards(repo):
    path = repo / CARDS_MODULE
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("guard_cards_cc", str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    modes = {c[0]: c[2] for c in getattr(mod, "CARDS", [])}
    # A card armed for some shell tools only (guard_cards.TOOL_MODES) is not an unqualified
    # destination: a rule moved to it would be enforced under one shell and only logged under
    # the other (Codex 20261029-192335-6a1485). Its mode reads e.g. "rewrite; PowerShell: log",
    # which is not in ARMED_MODES, so the DEST check refuses it.
    for cid, per in (getattr(mod, "TOOL_MODES", None) or {}).items():
        weak = sorted("%s: %s" % (t, m) for t, m in per.items() if m not in ARMED_MODES)
        if cid in modes and weak:
            modes[cid] = "%s; %s" % (modes[cid], ", ".join(weak))
    return modes


def frontmatter_paths(text):
    if not text.startswith("---"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    fm = parts[1]
    m = re.search(r"^paths:[ \t]*(.*)$", fm, re.M)
    if not m:
        return None
    inline = m.group(1).strip()
    if inline:
        return [p.strip().strip("'\"") for p in inline.strip("[]").split(",") if p.strip()]
    items = []
    for line in fm[m.end():].split("\n"):
        mm = re.match(r"^\s+-\s+(.+)$", line)
        if mm:
            items.append(mm.group(1).strip().strip("'\""))
        elif line.strip() and not line.startswith((" ", "\t")):
            break
    return items


class Reader(object):
    """Destination file text from the worktree or from a git revision."""

    def __init__(self, repo, ref=None):
        self.repo, self.ref, self.cache = repo, ref, {}

    def text(self, rel):
        if rel in self.cache:
            return self.cache[rel]
        val = None
        if self.ref:
            r = subprocess.run(["git", "show", "%s:%s" % (self.ref, rel)], cwd=str(self.repo),
                               capture_output=True)
            if r.returncode == 0:
                val = r.stdout.decode("utf-8", "replace")
        else:
            p = self.repo / rel
            if p.is_file():
                val = p.read_text(encoding="utf-8", errors="replace")
        self.cache[rel] = val
        return val

    def rule_files(self):
        if self.ref:
            r = subprocess.run(["git", "ls-tree", "--name-only", self.ref, RULES_DIR + "/"],
                               cwd=str(self.repo), capture_output=True)
            names = r.stdout.decode("utf-8", "replace").split() if r.returncode == 0 else []
            return [n for n in names if n.endswith(".md")]
        d = self.repo / RULES_DIR
        return sorted("%s/%s" % (RULES_DIR, f.name) for f in d.glob("*.md")) if d.is_dir() else []


def dest_path(dest):
    """(kind, repo-relative path or card id) for a destination string."""
    if dest == "core":
        return "core", CORE
    if dest == "reference":
        return "reference", REFERENCE
    if dest == "dropped":
        return "dropped", None
    kind, _, rest = dest.partition(":")
    if kind == "rule" and rest:
        return "rule", "%s/%s" % (RULES_DIR, rest)
    if kind == "skill" and rest:
        return "skill", "%s/%s" % (SKILLS_DIR, rest)
    if kind == "runnable" and rest:
        return "runnable", rest
    if kind == "card" and rest:
        return "card", rest
    return "unknown", None


def run(manifest_path, repo=REPO, ref=None):
    """Return (exit code, output lines)."""
    lines = []
    findings = {c: [] for c in CHECKS}
    try:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return 2, ["INVALID: manifest unreadable: %s" % exc]
    try:
        frozen_meta = json.loads((repo / manifest.get("frozen", "")).read_text(encoding="utf-8"))
        frozen_bytes = (repo / frozen_meta["path"]).read_bytes()
    except (OSError, ValueError, KeyError) as exc:
        return 2, ["INVALID: frozen copy or its metadata unreadable: %s" % exc]
    if hashlib.sha256(frozen_bytes).hexdigest() != frozen_meta.get("sha256"):
        return 2, ["INVALID: FROZEN sha256 of %s does not match frozen.json (the frozen copy "
                   "changed; it must never be edited)" % frozen_meta["path"]]
    frozen = frozen_bytes.decode("utf-8")
    items = manifest.get("items") or []
    names = manifest.get("sections") or []
    if not items or not names:
        return 2, ["INVALID: the manifest names no sections or no items"]

    reader = Reader(repo, ref)
    if ref:
        r = subprocess.run(["git", "status", "--porcelain"], cwd=str(repo), capture_output=True)
        dirty = [l for l in r.stdout.decode("utf-8", "replace").splitlines() if l.strip()]
        lines.append("evaluated: %s (%d uncommitted file(s) NOT included)" % (ref, len(dirty)))
    else:
        lines.append("evaluated: worktree")

    secs = sections(frozen)
    scope = {}
    held = {}
    for name in names:
        bodies = secs.get(name, [])
        if len(bodies) != 1:
            findings["SECTIONS"].append("%r occurs %d time(s) in the frozen copy" % (name, len(bodies)))
            continue
        body = bodies[0]
        limit = None
        span = (manifest.get("partial") or {}).get(name)
        if span:
            limit = span_end(body, span)
            if limit < 0:
                findings["SECTIONS"].append("%r: partial span not found: %r" % (name, span[:80]))
                limit = None
        scope[name] = (body, limit)
        for hspan in (manifest.get("hold") or {}).get(name, []):
            rng = span_range(body, hspan)
            if rng is None:
                findings["SECTIONS"].append("%r: held span not found: %r" % (name, ws(hspan)[:80]))
                continue
            held.setdefault(name, []).append(rng)
            if body[rng[0]:rng[1]] not in (reader.text(CORE) or ""):
                findings["HELD"].append("%r: held span no longer in the core byte-identically: %r"
                                        % (name, ws(hspan)[:80]))

    by_section = {}
    for it in items:
        sec = it.get("section")
        if sec not in scope:
            findings["SOURCE"].append("item names a section outside the manifest's scope: %r" % sec)
            continue
        body, _limit = scope[sec]
        if span_end(body, it.get("source", "")) < 0:
            findings["SOURCE"].append("%s: source not a verbatim span: %r"
                                      % (sec, ws(it.get("source", ""))[:100]))
        by_section.setdefault(sec, []).append(it)

    n_units = 0
    for name, (body, limit) in scope.items():
        sources = [norm(it.get("source", "")) for it in by_section.get(name, [])]
        for _off, unit in units(body, limit):
            if any(s <= _off < e for s, e in held.get(name, [])):
                continue
            n_units += 1
            if not any(norm(unit) in s for s in sources):
                findings["COVERAGE"].append("%s: unmapped unit %r" % (name, unit[:120]))
    if n_units == 0:
        return 2, lines + ["INVALID: zero rule units derived from the named sections"]

    cards = None
    rules_meta = manifest.get("rules") or {}
    dest_texts = {}
    for it in items:
        dest = it.get("dest", "")
        kind, target = dest_path(dest)
        label = "%s -> %s" % (it.get("section"), dest)
        if kind == "unknown":
            findings["DEST"].append("%s: unknown destination kind" % label)
            continue
        if kind == "dropped":
            reason = ws(it.get("reason", ""))
            lines.append("DROPPED %s: %r -- %s" % (it.get("section"), ws(it.get("source", ""))[:100],
                                                     reason or "(no reason)"))
            if len(reason) < 20:
                findings["DROPPED"].append("%s: reason shorter than 20 characters" % label)
            continue
        if kind == "card":
            if cards is None:
                cards = load_cards(repo) or {}
            mode = cards.get(target)
            if mode is None:
                findings["DEST"].append("%s: no such card in guard_cards.CARDS" % label)
            elif mode not in ARMED_MODES:
                findings["DEST"].append("%s: card mode %r never reaches the model (needs %s)"
                                        % (label, mode, "/".join(ARMED_MODES)))
            anchor = it.get("anchor")
            if anchor and anchor not in (reader.text(CARDS_MODULE) or ""):
                findings["ANCHOR"].append("%s: anchor %r not in %s" % (label, anchor, CARDS_MODULE))
            continue
        if kind == "skill" and target[len(SKILLS_DIR) + 1:].split("/")[0] not in FIRING_SKILLS:
            findings["DEST"].append("%s: skill is not one that measurably fires (%s)"
                                    % (label, ", ".join(FIRING_SKILLS)))
            continue
        if kind == "runnable":
            test = it.get("test")
            if not test or not (repo / test).is_file():
                findings["DEST"].append("%s: a runnable destination needs an existing `test`" % label)
        text = reader.text(target)
        if text is None:
            findings["ANCHOR"].append("%s: destination file missing: %s" % (label, target))
            continue
        dest_texts[target] = text
        anchor = it.get("anchor") or ""
        if not anchor:
            findings["ANCHOR"].append("%s: no anchor" % label)
        elif anchor not in text and ws(anchor) not in ws(text):
            findings["ANCHOR"].append("%s: anchor %r not in %s" % (label, anchor[:80], target))
        if kind == "rule":
            name = target.rsplit("/", 1)[-1]
            if not (rules_meta.get(name) or {}).get("unconditional"):
                paths = frontmatter_paths(text)
                if not paths:
                    findings["RULEFILES"].append("%s: no paths: list (declare it unconditional in "
                                                 "the manifest's rules map if that is intended)" % target)

    # REFS counts only text this cut can have put there (U4 Stage 2 review): core lines absent from
    # the frozen copy, reference lines absent from the reference at the frozen source commit, and
    # the files this manifest's items name. Counting the WHOLE core let G#249 and G#439 pass REFS
    # because an untouched later section still cited them, while no Stage 2 destination did
    # (G#447: a guard sharing the implementation's scope cannot see a missing member).
    frozen_lines = set(frozen.split("\n"))
    core_new = "\n".join(l for l in (reader.text(CORE) or "").split("\n") if l not in frozen_lines)
    ref_text = reader.text(REFERENCE) or ""
    ref_base = None
    if frozen_meta.get("source_commit"):
        r = subprocess.run(["git", "show", "%s:%s" % (frozen_meta["source_commit"], REFERENCE)],
                           cwd=str(repo), capture_output=True)
        if r.returncode == 0:
            ref_base = set(r.stdout.decode("utf-8", "replace").split("\n"))
    if ref_base is not None:
        ref_text = "\n".join(l for l in ref_text.split("\n") if l not in ref_base)
    else:
        lines.append("REFS: no reference baseline at the frozen source commit; the whole "
                     "reference file is counted")
    union = "\n".join([core_new, ref_text] + [v for k, v in dest_texts.items()
                                               if k not in (CORE, REFERENCE)])
    union_refs = set(REF_RE.findall(union))
    for name, (body, limit) in scope.items():
        text = body if limit is None else body[:limit]
        for s, e in sorted(held.get(name, []), reverse=True):
            text = text[:s] + text[e:]
        for ref_no in sorted(set(REF_RE.findall(text)), key=int):
            if ref_no not in union_refs:
                findings["REFS"].append("%s: G#%s occurs in no destination" % (name, ref_no))

    total = 0
    for c in CHECKS:
        n = len(findings[c])
        total += n
        lines.append("CHECK %-9s %d finding(s)" % (c, n))
        lines.extend("  %s %s" % (c, f) for f in findings[c])
    lines.append("sections: %d   items: %d   derived units: %d" % (len(scope), len(items), n_units))
    lines.append("VERDICT: %s" % ("CONSERVED" if total == 0 else "%d finding(s)" % total))
    return (0 if total == 0 else 1), lines


# --------------------------------------------------------------------------- #
# selftest
# --------------------------------------------------------------------------- #

FROZEN_FIXTURE = """# Rulebook

## Alpha section (G#7)

- **Lead one is a rule.** It applies like this. (G#7)
- **Lead two.** **Rule:** do the thing carefully every time it matters. Narrative story here.

## Other section

Unrelated text.
"""

CORE_FIXTURE = "# Core\n\n- KERNEL-ONE: one-clause kernel (G#7)\n"
RULE_FIXTURE = '---\npaths:\n  - "**/*.x"\n---\n- RULE-TWO: the full how-to-apply.\n'
REF_FIXTURE = "# Reference\n\nSTORY: the incident.\n"
CARDS_FIXTURE = ('CARDS = [("deny-card", None, "deny"), ("log-card", None, "log"), '
                 '("mixed-card", None, "rewrite")]\n'
                 'TOOL_MODES = {"mixed-card": {"PowerShell": "log"}}\n')


def base_manifest():
    return {
        "frozen": "upgrade-loop/u4/frozen.json",
        "sections": ["Alpha section (G#7)"],
        "rules": {"w.md": {"unconditional": False}},
        "items": [
            {"section": "Alpha section (G#7)",
             "source": "**Lead one is a rule.** It applies like this. (G#7)",
             "dest": "core", "anchor": "KERNEL-ONE"},
            {"section": "Alpha section (G#7)",
             "source": "**Lead two.** **Rule:** do the thing carefully every time it matters.",
             "dest": "rule:w.md", "anchor": "RULE-TWO"},
            {"section": "Alpha section (G#7)", "source": "Narrative story here.",
             "dest": "reference", "anchor": "STORY"},
        ],
    }


def build(root, frozen=FROZEN_FIXTURE, core=CORE_FIXTURE, rule=RULE_FIXTURE, manifest=None,
          tamper=False):
    def put(rel, text):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
    put("archive/frozen.md", frozen)
    sha = hashlib.sha256(frozen.encode("utf-8")).hexdigest()
    put("upgrade-loop/u4/frozen.json", json.dumps({"path": "archive/frozen.md", "sha256": sha}))
    if tamper:
        put("archive/frozen.md", frozen.replace("Lead one", "Lead 0ne", 1))
    put(CORE, core)
    if rule is not None:
        put(RULES_DIR + "/w.md", rule)
    put(REFERENCE, REF_FIXTURE)
    put(CARDS_MODULE, CARDS_FIXTURE)
    put("m.json", json.dumps(manifest or base_manifest()))
    return root / "m.json"


def selftest():
    passed = failed = 0

    def case(label, expect_rc, expect_checks, **kw):
        nonlocal passed, failed
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            m = build(root, **kw)
            rc, out = run(m, repo=root)
        got = {l.split()[0] for l in out if l.startswith("  ")}
        ok = rc == expect_rc and got == set(expect_checks)
        if ok:
            passed += 1
            print("  PASS %s" % label)
        else:
            failed += 1
            print("  FAIL %s: rc=%s findings=%s\n%s" % (label, rc, sorted(got), "\n".join(out)))

    def mutate(fn):
        m = base_manifest()
        fn(m)
        return m

    case("accepts-good: rewritten leads, every unit mapped, every anchor present", 0, [])
    case("ANCHOR: a kernel's anchor removed from core", 1, ["ANCHOR"],
         core=CORE_FIXTURE.replace("KERNEL-ONE", "KERNEL-0NE"))
    case("COVERAGE: a lead's item deleted", 1, ["COVERAGE"],
         manifest=mutate(lambda m: m["items"].pop(0)))
    case("REFS: G#7 carried by no destination", 1, ["REFS"],
         core=CORE_FIXTURE.replace(" (G#7)", ""))
    case("SOURCE: a source that is not a verbatim span", 1, ["SOURCE"],
         manifest=mutate(lambda m: m["items"][2].update(source="Narrative story hare.")))
    case("DEST: a log-mode card as destination is refused", 1, ["DEST"],
         manifest=mutate(lambda m: m["items"][2].update(dest="card:log-card", anchor="")))
    case("DEST: a deny-mode card is accepted", 0, [],
         manifest=mutate(lambda m: m["items"][2].update(dest="card:deny-card", anchor="")))
    case("DEST: a card armed for one shell only (TOOL_MODES) is refused", 1, ["DEST"],
         manifest=mutate(lambda m: m["items"][2].update(dest="card:mixed-card", anchor="")))
    case("DEST: a skill that does not measurably fire is refused", 1, ["DEST"],
         manifest=mutate(lambda m: m["items"][2].update(dest="skill:orchestrate/SKILL.md")))
    case("RULEFILES: a rule with no paths: list, not declared unconditional", 1, ["RULEFILES"],
         rule="- RULE-TWO: the full how-to-apply.\n")
    case("RULEFILES: the same rule declared unconditional passes", 0, [],
         rule="- RULE-TWO: the full how-to-apply.\n",
         manifest=mutate(lambda m: m["rules"].update({"w.md": {"unconditional": True}})))
    case("DROPPED: a drop with a 5-character reason", 1, ["DROPPED"],
         manifest=mutate(lambda m: m["items"][2].update(dest="dropped", reason="short")))
    case("DROPPED: a drop with a real reason passes (and is printed)", 0, [],
         manifest=mutate(lambda m: m["items"][2].update(
             dest="dropped", reason="duplicates the kernel's own sentence word for word")))
    case("INVALID: an empty items list", 2, [], manifest=mutate(lambda m: m.update(items=[])))
    case("INVALID: the frozen copy changed one byte", 2, [], tamper=True)
    extra = FROZEN_FIXTURE.replace("Narrative story here.\n",
                                   "Narrative story here.\n- **Lead three later.** More.\n")
    case("partial: a unit after the declared span is out of scope", 0, [], frozen=extra,
         manifest=mutate(lambda m: m.update(partial={"Alpha section (G#7)": "Narrative story here."})))
    case("partial: without the span the later unit is required", 1, ["COVERAGE"], frozen=extra)
    case("partial: a unit before the span is still required", 1, ["COVERAGE"], frozen=extra,
         manifest=mutate(lambda m: (m.update(partial={"Alpha section (G#7)": "Narrative story here."}),
                                    m["items"].pop(0))))

    # hold: a mid-section span that STAYS verbatim in the core for a later stage (U4 Stage 3: the
    # fleet-parameters paragraph waits for its held runnable constants). Its units and refs are out
    # of scope, but only while the core still carries it byte-identically: a held span that was
    # edited or dropped is a HELD finding, never a silent pass.
    held_text = "- **Held lead.** Held text stays (G#9)."
    held_frozen = FROZEN_FIXTURE.replace("Narrative story here.\n",
                                         "Narrative story here.\n" + held_text + "\n")
    held_core = CORE_FIXTURE + "\n" + held_text + "\n"
    hold_m = lambda m: m.update(hold={"Alpha section (G#7)": [held_text]})
    case("hold: a held span carried verbatim by the core is out of scope", 0, [],
         frozen=held_frozen, core=held_core, manifest=mutate(hold_m))
    case("hold: without the hold key its unit and ref are required", 1, ["COVERAGE", "REFS"],
         frozen=held_frozen, core=held_core)
    case("hold: a held span the core no longer carries verbatim is caught", 1, ["HELD"],
         frozen=held_frozen, core=held_core.replace("Held text stays", "Held text changed"),
         manifest=mutate(hold_m))
    case("hold: a held span not in the frozen section is caught, and the real span stays required",
         1, ["SECTIONS", "COVERAGE", "REFS"],
         frozen=held_frozen, core=held_core,
         manifest=mutate(lambda m: m.update(hold={"Alpha section (G#7)": ["- **No such lead.** Nope."]})))
    case("hold: a unit outside the held span is still required", 1, ["COVERAGE"],
         frozen=held_frozen, core=held_core,
         manifest=mutate(lambda m: (hold_m(m), m["items"].pop(0))))

    with tempfile.TemporaryDirectory() as d:
        u = [x for _o, x in units(FROZEN_FIXTURE.split("## Other")[0])]
    expect = ["**Lead one is a rule.**", "**Lead two.**",
              "**Rule:** do the thing carefully every time it matters."]
    if u == expect:
        passed += 1
        print("  PASS units: two leads and one Rule clause, in order")
    else:
        failed += 1
        print("  FAIL units: %r" % u)
    plain = "## Plain\n\nNever trust a retyped one-liner. File-prove it instead.\n\n- a bullet with no lead. More.\n"
    u2 = [x for _o, x in units(plain)]
    want2 = ["Never trust a retyped one-liner.", "a bullet with no lead."]
    if u2 == want2:
        passed += 1
        print("  PASS units: a block with no bold lead yields its first sentence")
    else:
        failed += 1
        print("  FAIL units (plain blocks): %r" % u2)
    case("COVERAGE: a plain-prose section dropped whole is caught", 1, ["COVERAGE"],
         frozen=FROZEN_FIXTURE.replace("Unrelated text.", "Never run it unproven. Prove it first."),
         manifest=mutate(lambda m: m["sections"].append("Other section")))
    # REFS must not count an UNTOUCHED core section: the kernel drops G#7, and the only remaining
    # core mention is a frozen line of another section (the U4 Stage 2 review's G#249/G#439 shape).
    cited = FROZEN_FIXTURE.replace("Unrelated text.", "Unrelated text (G#7).")
    case("REFS: a ref surviving only in an untouched core section is caught", 1, ["REFS"],
         frozen=cited,
         core="# Core\n\n- KERNEL-ONE: one-clause kernel\n\n## Other section\n\nUnrelated text (G#7).\n")
    case("REFS: the same ref carried by a NEW kernel line passes", 0, [],
         frozen=cited,
         core="# Core\n\n- KERNEL-ONE: one-clause kernel (G#7)\n\n## Other section\n\nUnrelated text (G#7).\n")

    # The paths parser must read a YAML list as its items. A `\s*` after `paths:` once ran
    # past the newline and read the first item as an inline value, which RULEFILES still
    # accepted (any non-empty list is truthy), so only an exact-value arm catches it.
    fm_cases = [
        ('---\npaths:\n  - "**/*.ps1"\n  - "**/*.py"\n---\nx\n', ["**/*.ps1", "**/*.py"]),
        ('---\npaths: "**/*.ps1, **/*.py"\n---\nx\n', ["**/*.ps1", "**/*.py"]),
        ("---\nname: x\n---\nx\n", None),
        ("no frontmatter\n", None),
    ]
    for text, want in fm_cases:
        got = frontmatter_paths(text)
        if got == want:
            passed += 1
            print("  PASS frontmatter_paths -> %r" % (want,))
        else:
            failed += 1
            print("  FAIL frontmatter_paths: want %r got %r" % (want, got))

    print("\nselftest: %d passed, %d failed" % (passed, failed))
    return 0 if failed == 0 else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="U4 rulebook-cut conservation checker")
    ap.add_argument("manifest", nargs="?")
    ap.add_argument("--ref", default=None)
    ap.add_argument("--repo", default=str(REPO))
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.manifest:
        ap.print_usage()
        return 2
    rc, out = run(a.manifest, repo=Path(a.repo), ref=a.ref)
    print("\n".join(out))
    return rc


if __name__ == "__main__":
    sys.exit(main())
