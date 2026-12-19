"""Project-scoped continuation report. Never print prompts, titles or tool inputs."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

def _names(variable):
    """Folder names from an environment variable, separated by os.pathsep (";" on Windows, ":" elsewhere)."""
    return {n.strip() for n in os.environ.get(variable, "").split(os.pathsep) if n.strip()}


# The projects this report may read, by folder name under the projects root: an allow-list, so a project it does
# not name is reported as withheld. CONTINUE_CLAUDE_PROJECTS names them; CONTINUE_CLAUDE_PROJECTS_ROOT is the
# folder that holds them (default ~/projects).
PROJECTS = _names("CONTINUE_CLAUDE_PROJECTS")
# Folder-name prefixes (any case) of projects that handle sensitive personal data: a root with any path part
# starting with one is never reported, even inside a listed project. CONTINUE_CLAUDE_WITHHELD names them.
WITHHELD = tuple(n.lower() for n in _names("CONTINUE_CLAUDE_WITHHELD"))
UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", re.I)


def load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


def timestamp(seconds):
    try:
        return datetime.fromtimestamp(seconds).astimezone().isoformat(timespec="seconds")
    except (OSError, OverflowError, ValueError, TypeError):
        return None


def git(root, *args):
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    run = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args],
                         capture_output=True, encoding="utf-8", errors="replace", timeout=25, env=env)
    return run.stdout.splitlines() if run.returncode == 0 else None


def same_folder(value, root):
    return isinstance(value, str) and bool(value) and Path(value) == root


def project_for(home, root):
    # --home also relocates the complete test fixture, including project roots.
    base = (Path(os.environ.get("CONTINUE_CLAUDE_PROJECTS_ROOT") or Path.home() / "projects")
            if home == Path.home().resolve() else home)
    if WITHHELD and any(p.lower().startswith(WITHHELD) for p in root.parts):
        return None
    if not (root / ".git").exists():
        return None
    top = git(root, "rev-parse", "--show-toplevel")
    if not top or not same_folder(top[0], root):
        return None
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return None
    for name in PROJECTS:
        project = base / name
        if project.resolve() != project or not same_folder(common[0], project / ".git"):
            continue
        if root == project:
            return project
        registered = git(project, "worktree", "list", "--porcelain") or []
        if any(same_folder(p[9:], root) for p in registered if p.startswith("worktree ")):
            return project
    return None


def schedule_count(folders, project):
    count = None
    for folder in folders:
        for path in folder.glob("scheduled-tasks.json"):
            rows = load(path).get("scheduledTasks")
            if not isinstance(rows, list):
                return None
            count = count or 0
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("enabled"), bool):
                    return None
                if row["enabled"]:
                    if not isinstance(row.get("cwd"), str) or not row["cwd"]:
                        return None
                    count += int(same_folder(row["cwd"], project))
    return count


def records(path, root, sid):
    """Return only line locators from turns whose session and project both match."""
    rows = {"user_lines": [], "assistant_lines": []}
    with path.open(encoding="utf-8-sig", errors="replace") as f:
        for i, line in enumerate(f, 1):
            try:
                record = json.loads(line)
            except ValueError:
                continue  # A live writer may leave its final line unfinished.
            if not isinstance(record, dict) or record.get("isMeta") or record.get("isSidechain"):
                continue
            role = record.get("type")
            if role not in ("user", "assistant") or record.get("sessionId") != sid:
                continue
            if not same_folder(record.get("cwd"), root):
                continue
            msg = record.get("message")
            content = msg.get("content") if isinstance(msg, dict) else None
            if isinstance(content, str) or (isinstance(content, list) and any(
                    isinstance(part, dict) and part.get("type") == "text" for part in content)):
                rows[role + "_lines"].append(i)
    if not any(rows.values()):
        return {}
    return {"path": str(path), **{key: values[-6:] for key, values in rows.items()}}


def sessions(home, root, folders, limit):
    entries = {}
    for folder in folders:
        for file in folder.glob("local_*.json"):
            data = load(file)
            sid = data.get("cliSessionId")
            if data.get("scheduledTaskId") or not isinstance(sid, str) or not UUID.fullmatch(sid):
                continue
            if not same_folder(data.get("cwd"), root):
                continue
            ms = data.get("lastActivityAt") or data.get("createdAt")
            if isinstance(ms, (int, float)):
                entries[sid] = (ms, bool(data.get("isArchived")))
    projects = home / ".claude/projects"
    result = []
    for sid, (ms, archived) in sorted(entries.items(), key=lambda kv: -kv[1][0])[:limit]:
        row = {"id": sid, "last_active": timestamp(ms / 1000), "archived": archived}
        for file in projects.glob("*/" + sid + ".jsonl"):
            if file.resolve() != file:
                continue
            try:
                turns = records(file, root, sid)
            except OSError:
                continue
            if turns:
                row.update(turns)
                break
        result.append(row)
    return result


def running(pid):
    if not isinstance(pid, int) or not 0 < pid <= 2**31 - 1:
        return None
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False if ctypes.get_last_error() == 87 else None
        kernel.CloseHandle(ctypes.c_void_p(handle))
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return None


def report(home, root, limit):
    out = {"machine": socket.gethostname(), "git": "withheld",
           "sessions": [], "schedules_enabled": None}
    project = project_for(home, root)
    if project is None:
        return out
    base = home / "AppData/Local/Claude-Data"
    folders = list(base.glob("*/claude-code-sessions/*/*"))
    out["project"] = project.name
    out["schedules_enabled"] = schedule_count(folders, project)
    out["handoffs"] = {rel: timestamp((root / rel).stat().st_mtime)
                      for rel in ("HANDOFF.md", "continuation/HANDOFF.md", "NEXT.md", "UPGRADE-NEXT.md")
                      if (root / rel).is_file()}
    out["git"] = {"status": git(root, "status", "--short", "--branch"),
                  "worktrees": git(root, "worktree", "list"),
                  "recent_heads": git(root, "log", "-4", "--format=%h %cI")}
    out["sessions"] = sessions(home, root, folders, limit)
    out["test_jobs"] = []
    for path in (home / ".claude/run/test-tiers").glob("[0-9]*.json"):
        info = load(path)
        if same_folder(info.get("cwd"), root):
            pid = info.get("pid")
            out["test_jobs"].append({"record":str(path), "pid":pid, "pid_present":running(pid),
                                     "child_present":running(info.get("child_pid"))})
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--limit", type=int, choices=range(1, 21), default=3)
    args = parser.parse_args()
    print(json.dumps(report(args.home.resolve(), args.root.resolve(), args.limit), indent=2))
