"""Compare reviewed skill pairs to repository or installed files. Default is read-only."""
import argparse
import os
from pathlib import Path
import json
import subprocess
import sys
import tempfile

import hashlib
import re

ROOT = Path(__file__).resolve().parents[1]
# The review record (one entry per paired skill: the reason it was reviewed and the digest of every file in both
# directories) and the source map. The record is yours to keep: create it as {} and --record each pair once
# its Claude and Codex behaviour has been reviewed together.
REVIEW = "codex/skill-parity.json"
SOURCE_MAP = "codex/skill-sources.json"
CLAUDE_FAMILY, CODEX_FAMILY = "skills", "codex/skills"
FAMILIES = (CLAUDE_FAMILY, CODEX_FAMILY)
# Codex update-context invokes this single-source helper from ~/.agents: it is checked against the Claude copy.
SHARED_HELPER = "update-context/scripts/sanction-packet.py"


def read_map(data):
    def unique(items):
        result = dict(items)
        if len(items) != len(result):
            raise ValueError("duplicate key in skill review or source map")
        return result
    value = json.loads(data, object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("expected a skill map")
    return value


def digest(data):
    """SHA-256 of the content Git stores for a text file: CRLF is read as LF in any file without a NUL in its
    first 8000 bytes, so a CRLF re-save of the working copy is the same file to every check."""
    if b"\0" not in data[:8000]:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def paired_files(paths, sources):
    """The shared skills the source map declares, with every file in both directories. A Claude skill with no
    declared Codex adaptation is not a pair and is not checked here: adding one must not block anything."""
    adapted = sources.get("adapted")
    if not isinstance(adapted, dict):
        raise ValueError("missing adapted skill map")
    declared = {name: path for name, path in adapted.items() if path.startswith("skills/")}
    wrong = sorted(n for n, path in declared.items() if path != f"skills/{n}/SKILL.md")
    if not declared or wrong:
        raise ValueError("changed skill mapping: " + (", ".join(wrong) or "no paired skills declared"))
    result = {}
    for name in sorted(declared):
        if not re.fullmatch(r"[a-z0-9-]+", name):
            raise ValueError("invalid paired skill name")
        prefixes = tuple(f"{family}/{name}/" for family in FAMILIES)
        for prefix in prefixes:
            if prefix + "SKILL.md" not in paths:
                raise ValueError("missing " + prefix + "SKILL.md")
        result[name] = {p: paths[p] for p in sorted(paths) if p.startswith(prefixes)}
    return result


def check_reviews(pairs, reviews):
    problems = []
    for name in sorted(set(pairs) | set(reviews)):
        row = reviews.get(name)
        if (name not in pairs or not isinstance(row, dict) or set(row) != {"files", "review"}
                or not isinstance(row["files"], dict) or not isinstance(row["review"], str)
                or not row["review"].strip()):
            problems.append(f"{name}: missing, obsolete or invalid review")
            continue
        current, expected = pairs[name], row["files"]
        for path in sorted(set(current) | set(expected)):
            if path not in current or current[path] != expected.get(path):
                problems.append(f"{name}: {path}")
    if problems:
        raise ValueError("Review Claude and Codex behavior together before updating " + REVIEW
                         + " (see codex/README.md, the parity check).\n  " + "\n  ".join(problems))


def ignored():
    """Files Git ignores under the skill trees (a .bak, a test cache). They never travel
    and the commit hook never sees them, so they are litter, not a disagreement."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        run = subprocess.run(["git", "ls-files", "--others", "--ignored", "--exclude-standard", "-z",
                              "--", *FAMILIES], cwd=ROOT, env=env, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return set()
    if run.returncode:
        return set()  # not a Git checkout: every file counts
    return {p for p in run.stdout.decode("utf-8", errors="replace").split("\0") if p}


def fingerprints():
    """The installer's inputs, untracked files included, less what Git ignores."""
    files = {}
    skip = ignored()

    def descend(folder):
        if folder.is_symlink() or folder.resolve() != folder:
            raise ValueError(f"unsafe skill directory {folder}")
        for file in folder.iterdir():
            rel = file.relative_to(ROOT).as_posix()
            if file.name == "__pycache__":
                continue
            if file.is_symlink():
                raise ValueError(f"symlink inside skill: {rel}")
            if file.is_dir():
                descend(file)
            elif file.suffix not in (".pyc", ".pyo") and rel not in skip:
                files[rel] = digest(file.read_bytes())

    for family in FAMILIES:
        for folder in (ROOT / family).iterdir():
            if folder.is_dir() and not folder.name.startswith("."):
                descend(folder)
    return paired_files(files, read_map((ROOT / SOURCE_MAP).read_bytes()))


def check_live(pairs, homes, holds):
    missed, held = [], set()
    for name, files in pairs.items():
        copies = dict(files)
        claude_helper = CLAUDE_FAMILY + "/" + SHARED_HELPER
        codex_helper = CODEX_FAMILY + "/" + SHARED_HELPER
        if claude_helper in files:
            copies[codex_helper] = files[claude_helper]
        for rel, want in copies.items():
            folder = CODEX_FAMILY if rel.startswith(CODEX_FAMILY + "/") else CLAUDE_FAMILY
            suffix = rel[len(folder) + 1:]
            key = "codex-" + name if folder == CODEX_FAMILY else name
            if rel == codex_helper:
                key = "codex-sanction-packet"
            if key in holds:
                held.add(key)
                continue
            target = homes[folder] / "skills" / suffix
            if not target.is_file() or digest(target.read_bytes()) != want:
                missed.append(rel)
    if held:
        print("HELD, live verification pending: " + ", ".join(sorted(held)))
    if missed:
        raise ValueError("installed file differs or is missing, reconcile before claiming parity:\n  "
                         + "\n  ".join(missed))
    return held


def record(path, before, reviews, name, reason, pairs):
    """Only record a named pair after reviewing its actual behavior. Never run during setup."""
    if name not in pairs or not reason or not reason.strip():
        raise ValueError("specify one shared skill and explain its review with --reason")
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("unsafe review location")
    reviews[name] = {"review": reason.strip(), "files": pairs[name]}
    data = (json.dumps(reviews, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        new = Path(tmp) / path.name
        new.write_bytes(data)
        if path.read_bytes() != before or fingerprints().get(name) != pairs[name]:
            raise ValueError("review or inputs changed, check the diff again")
        os.replace(new, path)
    print(f"Recorded {name} only. Recheck the full set before committing.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="also compare both installed copies")
    mode.add_argument("--record", metavar="SKILL", help="record one completed review, requires --reason")
    parser.add_argument("--reason")
    parser.add_argument("--held", action="append", default=[], help="installer hold key, live check only")
    args = parser.parse_args()
    if args.reason and not args.record:
        parser.error("--reason requires --record")
    try:
        path = ROOT / REVIEW
        before = path.read_bytes()
        reviews = read_map(before)
        pairs = fingerprints()
        if args.record is not None:
            record(path, before, reviews, args.record, args.reason, pairs)
            return 0
        check_reviews(pairs, reviews)
        print(f"Checked {len(pairs)} reviewed skill pairs.")
        alone = sorted(p.name for p in (ROOT / FAMILIES[0]).iterdir()
                       if p.is_dir() and not p.name.startswith(".") and p.name not in pairs)
        if alone:
            print("Claude only, no Codex adaptation declared: " + ", ".join(alone))
        if args.live:
            homes = {CLAUDE_FAMILY: Path(os.environ.get("CLAUDE_HOME") or Path.home() / ".claude"),
                     CODEX_FAMILY: Path(os.environ.get("AGENTS_HOME") or Path.home() / ".agents")}
            if not check_live(pairs, homes, args.held):
                print("All paired live skill files match.")
        return 0
    except (ValueError, OSError, AttributeError) as exc:
        print(f"Skill parity check failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
