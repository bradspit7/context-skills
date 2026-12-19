#!/usr/bin/env python
"""catalog-lint.py -- catalog/docs integrity lint (G#270, built 2026-08-08).

Two halves, per the G#270 row + its build amendment:

  1. CATALOG INTEGRITY -- every entry file in the vault's category dirs has
     parseable frontmatter carrying the full universal schema (measured
     230/230 compliant at build time, so the strict check is real
     accepts-good, not aspiration), name matches filename, status is in the
     documented enum, and every [[wiki-link]] outside code resolves to a real
     vault file. Category `_index.md` rosters are checked ONLY when
     hand-listed -- a dataview-driven index derives from the directory by
     construction, so demanding per-entry mentions there would manufacture
     findings (G#526: an under-powered exclusion destroys the gate).

  2. MODEL-ID STALENESS -- retired API ids (would 404) are FAIL; deprecated
     ids (work today, retiring) are WARN; model-shaped ids in none of the
     lists are WARN, never FAIL -- a strict valid-model allowlist as sole
     authority would turn legitimate NEW model names red (the G#270
     amendment). Detection keys on the model FAMILY pattern, not bare
     `claude-*`: measured at build time, a bare net catches 189
     `claude-plugins-official` and dozens of repo names against ONE real
     model id in the whole corpus.

Scanned roots (exact, not "the estate" -- G#447): the catalog vault
(`~/.claude/catalog`), and under the central repo (--repo) its committed rulebook copy
(UPGRADE_LOOP_RULEBOOK, default global/CLAUDE.md), Codex's (UPGRADE_LOOP_AGENTS_MD, default
codex/global-AGENTS.md), its memory mirror (UPGRADE_LOOP_MEMORY_DIR, default memory/) and its
rules (UPGRADE_LOOP_RULES_DIR, default rules/; user-level rule files are globally loaded
instructions too; U4). Override with --catalog / --repo.

Model lists cached from the claude-api reference 2026-08-08. To refresh:
re-run `/claude-api` (shared/models.md, "Retired Model Replacements" +
"Deprecated Models") and update the three sets below -- they live HERE as
the single source (the routing matrix is prose, not a machine list; a second
copy would be the G#415 duplicate-artifact trap).

Exit codes: 0 clean (warns allowed), 1 any FAIL or cannot-run, 2 unknown
argument (G#448: a typo must not be indistinguishable from a red run).
"""
import argparse
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# --- model-id lists (single source; provenance in the docstring) -----------

RETIRED_IDS = {
    # would 404 on the API today
    "claude-3-7-sonnet-20250219",
    "claude-3-5-haiku-20241022",
    "claude-3-opus-20240229",
    "claude-3-5-sonnet-20241022",
    "claude-3-5-sonnet-20240620",
    "claude-3-sonnet-20240229",
    "claude-2.1",
    "claude-2.0",
    "claude-mythos-preview",
    # -fast variants: retired (4-6 silently falls back; 4-7 errors)
    "claude-opus-4-6-fast",
    "claude-opus-4-7-fast",
}

DEPRECATED_IDS = {
    # still served, retirement scheduled/announced
    "claude-3-haiku-20240307",
    "claude-opus-4-20250514",
    "claude-sonnet-4-20250514",
    "claude-opus-4-0",
    "claude-sonnet-4-0",
    "claude-opus-4-1",
    "claude-opus-4-1-20250805",
}

CURRENT_IDS = {
    "claude-fable-5",
    "claude-mythos-5",
    "claude-opus-5",
    "claude-opus-4-8",
    "claude-opus-4-7",
    "claude-opus-4-6",
    "claude-sonnet-5",
    "claude-sonnet-4-6",
    "claude-haiku-4-5",
    "claude-haiku-4-5-20251001",
    "claude-opus-4-5",
    "claude-opus-4-5-20251101",
    "claude-sonnet-4-5",
    "claude-sonnet-4-5-20250929",
}

# retired model FAMILIES referenced by friendly name in prose (warn-tier;
# prose can be legitimately historical)
RETIRED_FRIENDLY_RE = re.compile(
    r"\b(?:Sonnet 3\.[57]|Haiku 3(?:\.5)?|Opus 3|Claude 2(?:\.[01])?|claude-instant[a-z0-9.-]*)\b"
)

# the family net: model-shaped, NOT bare `claude-*` (see docstring)
MODEL_ID_RE = re.compile(
    r"\bclaude-(?:opus|sonnet|haiku|fable|mythos|instant|2\.[01]|3)[a-z0-9.-]*",
    re.IGNORECASE,
)

# --- catalog schema contract (vault CLAUDE.md) ------------------------------

REQUIRED_FIELDS = [
    "name", "category", "status", "rating", "last-verified", "tags",
    "source", "home", "license", "cost", "requires", "conflicts", "aliases",
]
VALID_STATUS = {"stable", "active", "experimental", "deprecated", "untested"}
CATEGORY_DIRS = [
    "CLIs", "Connectors", "Hooks", "Keybindings", "MCPs", "Plugins",
    "Prompt-templates", "Skills", "Slash-commands", "Workflow-recipes",
]

WIKILINK_RE = re.compile(r"\[\[([^\]\[]+)\]\]")
FENCE_RE = re.compile(r"^(```|~~~)")


def strip_code(text):
    """Remove fenced blocks and inline code spans so example links don't count."""
    out, in_fence = [], False
    for line in text.splitlines():
        if FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(re.sub(r"`[^`]*`", "", line))
    return "\n".join(out)


class Lint:
    def __init__(self):
        self.fails = []   # (check, path, detail)
        self.warns = []

    def fail(self, check, path, detail):
        self.fails.append((check, str(path), detail))

    def warn(self, check, path, detail):
        self.warns.append((check, str(path), detail))


def parse_frontmatter(text):
    """Return (dict-of-top-level-keys, raw-fm-text) or (None, None)."""
    if not text.startswith("---"):
        return None, None
    end = text.find("\n---", 3)
    if end < 0:
        return None, None
    fm = text[3:end]
    keys = {}
    for m in re.finditer(r"^([A-Za-z-]+):[ \t]*(.*)$", fm, re.M):
        keys[m.group(1)] = m.group(2).strip()
    return keys, fm


def classify_model_id(token):
    t = token.lower().rstrip(".-")
    if t in RETIRED_IDS:
        return "retired", t
    if t in DEPRECATED_IDS:
        return "deprecated", t
    if t in CURRENT_IDS:
        return "current", t
    return "unrecognized", t


def scan_model_ids(lint, path, text):
    for m in MODEL_ID_RE.finditer(text):
        verdict, t = classify_model_id(m.group(0))
        if verdict == "retired":
            lint.fail("retired-model-id", path, t)
        elif verdict == "deprecated":
            lint.warn("deprecated-model-id", path, t)
        elif verdict == "unrecognized":
            lint.warn("unrecognized-model-id", path, t)
    for m in RETIRED_FRIENDLY_RE.finditer(strip_code(text)):
        lint.warn("retired-friendly-name", path, m.group(0))


def vault_stems(catalog):
    """Every .md stem in the vault (for bare wikilink resolution)."""
    stems = set()
    for f in catalog.rglob("*.md"):
        if ".git" in f.parts or ".obsidian" in f.parts:
            continue
        stems.add(f.stem)
    return stems


def check_entry(lint, catalog, f, stems):
    rel = f.relative_to(catalog)
    text = f.read_text(encoding="utf-8", errors="replace")
    keys, _ = parse_frontmatter(text)
    if keys is None:
        lint.fail("frontmatter-missing", rel, "no leading --- block")
        return
    missing = [k for k in REQUIRED_FIELDS if k not in keys]
    if missing:
        lint.fail("frontmatter-field-missing", rel, ",".join(missing))
    name = keys.get("name", "")
    if name and name != f.stem:
        lint.fail("name-filename-mismatch", rel, "name=%r stem=%r" % (name, f.stem))
    status = keys.get("status", "")
    # allow a parenthetical qualifier after the enum value, mirroring `home:`
    status_word = status.split("(")[0].split("|")[0].strip()
    if status_word and status_word not in VALID_STATUS:
        lint.fail("status-invalid", rel, status)
    # wiki-links outside code. Unresolved links are WARN, not FAIL: in an
    # Obsidian vault an unresolved link is a legitimate placeholder (this
    # estate's own memory convention blesses exactly that), and ~37 real
    # instances existed at build time -- a permanently-red gate gets switched
    # off (G#526), while a WARN stays visible every run.
    for m in WIKILINK_RE.finditer(strip_code(text)):
        target = m.group(1).split("|")[0].split("#")[0].strip()
        if not target or target.startswith("G#"):
            continue
        if "/" in target:
            if not (catalog / (target + ".md")).is_file():
                lint.warn("unresolved-wikilink", rel, target)
        else:
            if target not in stems:
                lint.warn("unresolved-wikilink", rel, target)
    scan_model_ids(lint, rel, text)


def check_index(lint, catalog, cat_dir, entries):
    idx = cat_dir / "_index.md"
    rel = idx.relative_to(catalog)
    if not idx.is_file():
        if entries:
            lint.fail("index-missing", rel, "%d entries, no _index.md" % len(entries))
        return
    text = idx.read_text(encoding="utf-8", errors="replace")
    if "```dataview" in text or "~~~dataview" in text:
        return  # derived from the directory by construction -- nothing to roster-check
    for e in entries:
        if e.stem not in text:
            lint.warn("index-missing-entry", rel, e.stem)


def run(catalog, extra_files, extra_dirs):
    lint = Lint()
    if not catalog.is_dir():
        print("CANNOT RUN: catalog dir not found: %s" % catalog)
        print("RESULT: FAIL (a gate that could not run is not a green gate)")
        return 1
    stems = vault_stems(catalog)
    n_entries = 0
    for cat in CATEGORY_DIRS:
        d = catalog / cat
        if not d.is_dir():
            continue
        entries = sorted(
            f for f in d.rglob("*.md")
            if f.name != "_index.md" and ".git" not in f.parts
        )
        n_entries += len(entries)
        for f in entries:
            check_entry(lint, catalog, f, stems)
        check_index(lint, catalog, d, entries)
    # non-entry vault docs still get the model-id scan
    for f in catalog.rglob("*.md"):
        if ".git" in f.parts or ".obsidian" in f.parts:
            continue
        if any(p in CATEGORY_DIRS for p in f.relative_to(catalog).parts[:1]):
            continue
        scan_model_ids(lint, f.relative_to(catalog), f.read_text(encoding="utf-8", errors="replace"))
    n_extra = 0
    for f in extra_files:
        if f.is_file():
            n_extra += 1
            scan_model_ids(lint, f, f.read_text(encoding="utf-8", errors="replace"))
        else:
            lint.warn("scan-target-absent", f, "listed root not found")
    for d in extra_dirs:
        if d.is_dir():
            for f in sorted(d.glob("*.md")):
                n_extra += 1
                scan_model_ids(lint, f, f.read_text(encoding="utf-8", errors="replace"))
        else:
            lint.warn("scan-target-absent", d, "listed root not found")

    for check, path, detail in lint.fails:
        print("FAIL %-26s %s: %s" % (check, path, detail))
    for check, path, detail in lint.warns:
        print("WARN %-26s %s: %s" % (check, path, detail))
    # denominator line: a run that scanned nothing must not read as clean (G#59/G#435)
    print("scanned: %d catalog entries + %d extra files" % (n_entries, n_extra))
    if n_entries == 0:
        print("RESULT: INVALID (0 entries discovered -- roster/glob problem, not a clean vault)")
        return 1
    print("FINDINGS: %d fail / %d warn" % (len(lint.fails), len(lint.warns)))
    if lint.fails:
        print("RESULT: FAIL")
        return 1
    print("RESULT: PASS%s" % (" (with warnings)" if lint.warns else ""))
    return 0


def main(argv):
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--catalog", default=str(Path.home() / ".claude" / "catalog"))
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parent.parent),
                    help="central tooling repo root (for the global/memory mirrors)")
    ap.add_argument("--no-repo-targets", action="store_true",
                    help="lint the catalog only (used by hermetic tests)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        # argparse exits 2 on unknown args already; preserve that contract
        raise
    repo = Path(args.repo)
    extra_files, extra_dirs = [], []
    if not args.no_repo_targets:
        extra_files = [
            repo / os.environ.get("UPGRADE_LOOP_RULEBOOK", "global/CLAUDE.md"),
            repo / os.environ.get("UPGRADE_LOOP_AGENTS_MD", "codex/global-AGENTS.md"),
        ]
        extra_dirs = [repo / os.environ.get("UPGRADE_LOOP_MEMORY_DIR", "memory"),
                      repo / os.environ.get("UPGRADE_LOOP_RULES_DIR", "rules")]
    return run(Path(args.catalog), extra_files, extra_dirs)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
