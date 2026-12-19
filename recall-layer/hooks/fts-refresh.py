#!/usr/bin/env python3
"""SessionStart hook: keep the FTS `search.db` fresh, automatically.

Cheap path: stat the corpus roots for the newest *.md mtime and compare to
`search.db`. If memory changed since the last build, spawn a DETACHED background
rebuild (non-blocking, so session start is never delayed); otherwise no-op. This
is the FTS counterpart to the semantic daily-rebuild schedule - but event-driven
(rebuilds only when memory actually changed) instead of time-driven.

Pure stdlib. Fails silent. Pairs with the on-demand /recall and the always-on
fts-recall hook - both read whatever search.db currently holds, so a slightly-late
rebuild only delays findability of brand-new notes by one session, never breaks
anything. Reversible: remove from ~/.claude/settings.json SessionStart.

Roots are resolved exactly like build-search-index.py:
  CLAUDE_FTS_ROOTS env (os.pathsep-separated) -> fts-roots.txt -> ~/.claude/projects/*/memory.
Env: FTS_RECALL_DB / FTS_RECALL_INDEXER override the db + indexer paths.

Install: wire into ~/.claude/settings.json under SessionStart, e.g.
  {"hooks": {"SessionStart": [ { "hooks": [ {
     "type": "command",
     "command": "python ~/.claude/hooks/fts-refresh.py",
     "shell": "bash" } ] } ] }}
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

_SID_BAD_RE = re.compile(r"[^A-Za-z0-9_.-]")

SYNC = Path.home() / ".claude" / "memory-sync"
DB = Path(os.environ.get("FTS_RECALL_DB", str(SYNC / "search.db")))
INDEXER = Path(os.environ.get("FTS_RECALL_INDEXER", str(SYNC / "build-search-index.py")))
ROOTS_FILE = SYNC / "fts-roots.txt"
SKIP_DIRS = {".git", ".obsidian", "node_modules", ".venv", "__pycache__",
             "vendor", "sound_library", ".codex", "worktrees"}


def roots():
    env = os.environ.get("CLAUDE_FTS_ROOTS")
    if env:
        return [os.path.expanduser(p) for p in env.split(os.pathsep) if p.strip()]
    out = []
    if ROOTS_FILE.exists():
        for line in ROOTS_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                out.append(os.path.expandvars(os.path.expanduser(line)))
    if out:
        return out
    proj = Path.home() / ".claude" / "projects"
    return [str(p) for p in proj.glob("*/memory")] if proj.exists() else []


def newest_md_mtime(dirs):
    newest = 0.0
    for root in dirs:
        if not os.path.isdir(root):
            continue
        for dirpath, subdirs, files in os.walk(root):
            subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS]
            for f in files:
                if f.endswith(".md"):
                    try:
                        m = os.path.getmtime(os.path.join(dirpath, f))
                        if m > newest:
                            newest = m
                    except OSError:
                        pass
    return newest


def _stdin_meta():
    """Return (session_id, cwd) from stdin JSON when piped, else (None, None)."""
    try:
        if sys.stdin is None or sys.stdin.isatty():
            return None, None
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        data = json.loads(raw) if raw.strip() else {}
        if isinstance(data, dict):
            return data.get("session_id"), data.get("cwd")
    except Exception:
        pass
    return None, None


def record_failure(sid, cwd, hook_name, exc, reason=None):
    """Write one metadata-only card-error row to rule-events/<session>.jsonl.

    Uses hooklib.rule_event when available (beside this hook, as in ~/.claude/, or in the repo's
    scripts/ two folders up in a checkout)
    and falls back to the same metadata-only JSONL schema directly otherwise.
    Never logs file paths, exception text or memory contents. `reason` overrides the
    exception's type name (the rebuild's exit code: `indexer-exit-<n>`).
    """
    reason = reason or type(exc).__name__
    here = os.path.dirname(os.path.abspath(__file__))
    repo_scripts = os.path.normpath(os.path.join(here, "..", "..", "scripts"))
    for cand in (here, repo_scripts):
        if os.path.isfile(os.path.join(cand, "hooklib.py")) and cand not in sys.path:
            sys.path.insert(0, cand)
    try:
        import hooklib
        if hooklib.rule_event(sid, cwd, hook_name, hook_name, "card-error", None, reason=reason):
            return
    except Exception:
        pass
    try:
        root = os.environ.get("CLAUDE_RULE_EVENTS_DIR") or os.path.join(
            os.path.expanduser("~"), ".claude", "run", "rule-events"
        )
        os.makedirs(root, exist_ok=True)
        sname = _SID_BAD_RE.sub("_", str(sid or "")) or "unknown"
        rec = {
            "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "host": socket.gethostname(),
            "project": os.path.basename(str(cwd or "").replace("\\", "/").rstrip("/")),
            "hook": hook_name,
            "card": hook_name,
            "action": "card-error",
            "tool_use_id": None,
            "reason": reason,
        }
        with open(os.path.join(root, sname + ".jsonl"), "a", encoding="utf-8", newline="") as fh:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    except Exception:
        pass


RUN_INDEXER = "--run-indexer"


def main(sid=None, cwd=None):
    if not INDEXER.exists():
        return
    db_mtime = os.path.getmtime(DB) if DB.exists() else 0.0
    if newest_md_mtime(roots()) <= db_mtime:
        return  # index already current - no-op
    py = sys.executable or "python"
    # A DETACHED copy of this script runs the rebuild and waits on it, so the hook itself still
    # returns at once (sync or async wiring alike) while a rebuild that exits non-zero is
    # recorded (a review finding, 2026-12-07: a bare Popen of the indexer could never see it fail).
    env = dict(os.environ, FTS_REFRESH_SID=str(sid or ""), FTS_REFRESH_CWD=str(cwd or ""))
    subprocess.Popen(
        [py, os.path.abspath(__file__), RUN_INDEXER],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL, env=env,
    )


def run_indexer():
    """The detached child: run the rebuild, record a non-zero exit or a failure to start it."""
    sid = os.environ.get("FTS_REFRESH_SID") or None
    cwd = os.environ.get("FTS_REFRESH_CWD") or None
    try:
        r = subprocess.run(
            [sys.executable or "python", str(INDEXER), "--rebuild"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
        )
    except Exception as exc:  # noqa: BLE001 -- recorded, never raised
        record_failure(sid, cwd, "fts-refresh", exc, reason="indexer-start-" + type(exc).__name__)
        return
    if r.returncode != 0:
        record_failure(sid, cwd, "fts-refresh", None, reason="indexer-exit-%d" % r.returncode)


if __name__ == "__main__":
    if sys.argv[1:] == [RUN_INDEXER]:
        run_indexer()
        sys.exit(0)
    sid, cwd = _stdin_meta()
    try:
        main(sid, cwd)
    except Exception as exc:
        record_failure(sid, cwd, "fts-refresh", exc)
