#!/usr/bin/env python3
"""Build or query a local SQLite FTS5 search index over markdown memory/notes.

PC-portable variant. Pure stdlib — no pip installs.
Corpus roots come from, in priority order:
  1. CLAUDE_FTS_ROOTS env var — os.pathsep-separated directories
     (Windows: "C:/Users/you/notes;C:/Users/you/vault")
  2. fts-roots.txt next to the DB — one directory per line, # comments allowed
  3. fallback: every ~/.claude/projects/*/memory directory

Results are POINTERS to source, not facts — read the file before quoting.
DB: ~/.claude/memory-sync/search.db (override with --db).
Same query interface as the Mac original, so /memory-search and /recall work unchanged.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sqlite3
import sys
from pathlib import Path

# Windows consoles default to cp1252 — any unicode in a snippet, a path, or a
# ROOT diagnostic crashes the process without this (PC bug 2026-06-10). No-op on
# UTF-8 terminals. MODULE level, not main(): a helper that prints before main()
# runs would otherwise be unprotected, which is exactly how this file regressed
# once, when a stderr diagnostic was added inside rebuild(). (G#332)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOME = Path.home()
SYNC_DIR = HOME / ".claude" / "memory-sync"
DB_PATH = SYNC_DIR / "search.db"
ROOTS_FILE = SYNC_DIR / "fts-roots.txt"
# The harness loads project memory from <this>/<slug>/memory. When several files
# hold the same bytes, the copy under there is the one an indexed pointer should name.
HARNESS_PROJECTS = HOME / ".claude" / "projects"

SKIP_SUFFIXES = (".bak", ".tmp", ".swp", ".swo", ".orig")
SKIP_DIRS = {".git", ".obsidian", "node_modules", ".venv", "__pycache__",
             "vendor", "sound_library", ".codex", "worktrees"}


def corpus_roots() -> list[Path]:
    env = os.environ.get("CLAUDE_FTS_ROOTS")
    if env:
        return [Path(os.path.expanduser(p)) for p in env.split(os.pathsep) if p.strip()]
    if ROOTS_FILE.exists():
        out = []
        for line in ROOTS_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                out.append(Path(os.path.expandvars(os.path.expanduser(line))))
        if out:
            return out
    proj = HOME / ".claude" / "projects"
    return sorted(proj.glob("*/memory")) if proj.exists() else []


def _is_harness_memory(p: Path) -> bool:
    """True for ~/.claude/projects/<slug>/memory/..., the copy the harness loads.

    A sibling backup dir (memory.pre-git-*, memory.pre-junction) is NOT: it sits
    under the same root and often holds the same bytes, but nothing loads it.
    """
    try:
        rel = p.relative_to(HARNESS_PROJECTS)
    except ValueError:
        return False
    return len(rel.parts) > 2 and rel.parts[1] == "memory"


def iter_source_files() -> tuple[list[Path], list[tuple[Path, str, int, int]], int]:
    """Return (files, per-root report, copies collapsed by content).

    Each report row is (root, status, added, dup): `added` files this root put in
    the index, `dup` files it walked that were already there by path or by content.

    DEDUPE IS BY RESOLVED PATH, THEN BY CONTENT. Some projects reach
    their memory through a junction/symlink at ~/.claude/projects/<slug>/memory
    pointing INTO the repo, so once the repo's own memory dir is also a root the
    same file arrives twice under two different names. A set of unresolved Paths
    does not collapse those -- they are genuinely different strings -- and the
    index would carry every such doc twice, skewing bm25 against projects whose
    memory is reachable only once.

    Resolving does not catch a COPY: a committed memory mirror (a tooling repo
    that versions memory, say) and the memory.pre-* backup dirs are separate
    files holding the same bytes.
    Measured 2026-10-30: 148 such copies in a 1,205-doc corpus, and one recall
    probe spent 2 of its 3 slots on the same note via live and mirror paths. So
    files are then grouped by a hash of their bytes and each group keeps ONE path:
    the harness-loaded memory copy if there is one, else the first root in
    corpus_roots() order. Same bytes means the same indexed body, so the only
    thing a collapse drops is a second pointer to identical text. A file that
    cannot be read is never grouped with anything.

    THE REPORT EXISTS BECAUSE THE OLD SILENT `continue` HID A REAL DEFECT. Roots
    were skipped without a word when absent, so a root that had never contributed
    anything looked exactly like one that was working. Measured 2026-09-07: the
    configured roots reached one project's 72 memory docs (its dir IS such a
    junction) but only FOUR for a second -- whose real 63-file corpus lives in the
    repo and was never indexed -- and ZERO for a third. Recall had been quietly
    answering "no memory on this" for two projects. A root contributing 0 files
    is now printed, never swallowed.
    """
    roots = corpus_roots()
    by_resolved: dict[Path, tuple[int, Path]] = {}
    added = [0] * len(roots)
    dup = [0] * len(roots)
    for i, root in enumerate(roots):
        if not root.exists():
            continue
        for f in root.rglob("*.md"):
            if f.suffix in SKIP_SUFFIXES or not f.is_file():
                continue
            if any(part in SKIP_DIRS for part in f.parts):
                continue
            try:
                key = f.resolve()
            except OSError:
                key = f
            if key in by_resolved:
                dup[i] += 1       # already reached via another root (junction)
                continue
            by_resolved[key] = (i, f)

    groups: dict[str, list[tuple[int, Path]]] = {}
    for i, f in by_resolved.values():
        try:
            digest = hashlib.sha256(f.read_bytes()).hexdigest()
        except OSError:
            digest = "unreadable:" + str(f)
        groups.setdefault(digest, []).append((i, f))
    files: list[Path] = []
    collapsed = 0
    for members in groups.values():
        members.sort(key=lambda m: (not _is_harness_memory(m[1]), m[0], str(m[1])))
        keep_root, keep = members[0]
        files.append(keep)
        added[keep_root] += 1
        for i, _f in members[1:]:
            dup[i] += 1           # same bytes as the kept copy
            collapsed += 1

    report: list[tuple[Path, str, int, int]] = []
    for i, root in enumerate(roots):
        if not root.exists():
            report.append((root, "MISSING", 0, 0))
            continue
        # Three distinct states, never one overloaded "0". A root contributing
        # nothing because every file already arrived via a junction or as a
        # copy is HEALTHY; a root contributing nothing because it holds no
        # markdown is a configuration error. Collapsing both into "EMPTY" would
        # report the working case as broken and hide the broken case as ordinary.
        status = "ok" if added[i] else ("dup-of" if dup[i] else "EMPTY")
        report.append((root, status, added[i], dup[i]))
    return sorted(files), report, collapsed


def rebuild(db_path: Path) -> tuple[int, int, int]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("DROP TABLE IF EXISTS docs")
        conn.execute(
            "CREATE VIRTUAL TABLE docs USING fts5("
            "path UNINDEXED, body, "
            "tokenize='unicode61 remove_diacritics 2')"
        )
        files, report, collapsed = iter_source_files()
        for root, status, _added, _dup in report:
            if status != "ok":
                print(f"  ROOT {status}: {root}", file=sys.stderr)
        rebuild.last_report = report
        skipped = 0
        for f in files:
            try:
                body = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                skipped += 1
                continue
            conn.execute("INSERT INTO docs (path, body) VALUES (?, ?)", (str(f), body))
        conn.commit()
        return len(files) - skipped, skipped, collapsed
    finally:
        conn.close()


def query(db_path: Path, q: str, limit: int) -> list[tuple[str, str]]:
    if not db_path.exists():
        raise FileNotFoundError(f"Index not found at {db_path}. Run with --rebuild first.")
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(
            "SELECT path, snippet(docs, 1, '<<', '>>', '...', 16) "
            "FROM docs WHERE docs MATCH ? ORDER BY bm25(docs) LIMIT ?",
            (q, limit),
        )
        return list(cur.fetchall())
    finally:
        conn.close()


def format_results(results: list[tuple[str, str]]) -> str:
    if not results:
        return "(no matches)"
    out = []
    for path, snip in results:
        out.append(f"{path}\n  {' '.join(snip.split())}")
    return "\n\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true",
                        help="Drop and rebuild the index from current source files.")
    parser.add_argument("--query", "-q", type=str,
                        help="FTS5 query. Examples: 'drum rack', '\"session_state\"', 'EQ OR mixing'.")
    parser.add_argument("--limit", "-n", type=int, default=10)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--roots", action="store_true",
                        help="Print the resolved corpus roots and exit.")
    args = parser.parse_args()

    if args.roots:
        # Print the CONTRIBUTION, not just existence. A root that exists and
        # yields nothing is the failure this tool actually had, and "(exists)"
        # reported it as healthy.
        _files, report, collapsed = iter_source_files()
        print("added    dup  status    root")
        for root, status, added, dup in report:
            print(f"{added:5d}  {dup:5d}  {status:8s}  {root}")
        print(f"{len(_files):5d}  {collapsed:5d}  TOTAL     "
              "(deduped by resolved path, then by content; dup total = copies collapsed)")
        return 0
    if args.rebuild:
        n, skipped, collapsed = rebuild(args.db)
        print(f"Indexed {n} files into {args.db} ({skipped} skipped; "
              f"{collapsed} byte-identical copies collapsed).")
    if args.query:
        try:
            print(format_results(query(args.db, args.query, args.limit)))
        except sqlite3.OperationalError as e:
            print(f"Query error: {e}", file=sys.stderr)
            return 1
        except FileNotFoundError as e:
            print(str(e), file=sys.stderr)
            return 1
    if not args.rebuild and not args.query:
        parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
