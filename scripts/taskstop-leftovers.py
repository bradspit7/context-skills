#!/usr/bin/env python
"""Report descendants that outlived a successful TaskStop."""
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from collections import defaultdict
from pathlib import Path

MATCHER = "TaskStop"
PS = "C:/Program Files/Git/usr/bin/ps.exe"
PRE_CAP = 2
POST_CAP = 4
EPSILON = 0.000001
PREFIX = "taskstop-leftovers-"
# A dash separates the two IDs. A tilde introduces a hashed component.
SESSION_PART = r"(?:[a-z0-9_-]{1,80}|~[0-9a-f]{64})"
CALL_PART = r"(?:[a-z0-9_]{1,80}|~[0-9a-f]{64})"
OWN_FILE = re.compile(re.escape(PREFIX) + SESSION_PART + "-" + CALL_PART
                      + r"\.json(?:\.[a-z0-9_]{8}\.tmp)?")


class Unchecked(Exception):
    """Only fixed reasons, safe to show in hook output."""


def component(value, pattern):
    if not isinstance(value, str) or not value:
        raise Unchecked("the hook payload is missing an ID")
    if not value.startswith("~") and re.fullmatch(pattern, value):
        return value
    return "~" + hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()


def snapshot_path(payload):
    session = component(payload.get("session_id"), SESSION_PART)
    call = component(payload.get("tool_use_id"), CALL_PART)
    return Path.home() / ".claude" / "run" / f"{PREFIX}{session}-{call}.json"


def expire(directory):
    cutoff = time.time() - 86400
    for path in directory.glob(PREFIX + "*.json*"):
        if OWN_FILE.fullmatch(path.name):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
            except OSError:
                pass


def msys_parents(table):
    lines = table.splitlines()
    if not lines or lines[0].split()[:4] != ["PID", "PPID", "PGID", "WINPID"]:
        return {}, False
    windows = {}
    parents = {}
    for line in lines[1:]:
        cells = line.split()
        if cells and not cells[0].isdigit():  # optional MSYS status flag
            cells = cells[1:]
        if len(cells) >= 4 and all(x.isdecimal() for x in cells[:4]):
            pid, ppid, _, winpid = map(int, cells[:4])
            windows[pid] = winpid
            parents[winpid] = ppid
    return {w: windows.get(p) for w, p in parents.items() if p > 1}, bool(windows)


def parent(rows, row, field):
    pid = row[field]
    if pid in rows and pid != row["pid"] and rows[pid]["born"] <= row["born"]:
        return pid
    return None


def descendants(seeds, children):
    found = set(seeds)
    pending = list(found)
    while pending:
        for pid in children.get(pending.pop(), ()):
            if pid not in found:
                found.add(pid)
                pending.append(pid)
    return found


def session_pids(rows):
    children = defaultdict(set)
    for pid, row in rows.items():
        for field in ("win", "msys"):
            ppid = parent(rows, row, field)
            if ppid is not None:
                children[ppid].add(pid)
    return descendants((p for p in rows if rows[p]["tagged"]), children)


def scan(session, commands=False):
    try:
        import psutil
    except ImportError:
        raise Unchecked("psutil is missing") from None

    links, table_ok = {}, True
    if os.name == "nt":
        table_ok = False
        try:
            ps = subprocess.run([PS, "-e"], capture_output=True, encoding="utf-8",
                                errors="replace", timeout=0.6,
                                creationflags=subprocess.CREATE_NO_WINDOW)
            if ps.returncode == 0:
                links, table_ok = msys_parents(ps.stdout)
        except (OSError, subprocess.TimeoutExpired):
            pass

    me = psutil.Process()
    excluded = {me.pid, *(p.pid for p in me.parents())}
    rows = {}
    processes = {}
    readable = denied = 0
    # psutil on Windows otherwise takes a new system-wide PPID snapshot per PID.
    get_parents = getattr(psutil, "_ppid_map", None) if os.name == "nt" else None
    started = time.time()
    parents = get_parents() if get_parents else None
    pids = parents if parents is not None else psutil.pids()
    for pid in pids:
        if pid in excluded:
            continue
        try:
            proc = psutil.Process(pid)
            # Refused environments are cheap to detect before Windows' slow creation-time fallback.
            try:
                tagged = proc.environ().get("CLAUDE_CODE_SESSION_ID") == session
            except psutil.AccessDenied:
                denied += 1
                continue
            readable += 1
            born = proc.create_time()
            if born > started:
                continue
            try:
                win = parents[pid] if parents is not None else proc.ppid()
            except psutil.AccessDenied:
                win = None
            try:
                name = proc.name()
            except psutil.AccessDenied:
                name = "(unknown program)"
            rows[pid] = dict(pid=pid, born=born, win=win, msys=links.get(pid),
                             name=name, tagged=tagged)
            if commands:
                processes[pid] = proc
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            continue
    if denied and not readable:
        raise Unchecked("environment access was denied on every process")
    if commands:
        for pid in session_pids(rows):
            try:
                proc = processes[pid]
                cmd = " ".join(proc.cmdline())[:100]
                if proc.is_running():
                    rows[pid]["cmd"] = cmd
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                pass  # keep the row: a process missing from the snapshot is never named
    return {"rows": rows, "table": table_ok}


def live_pids(before, after):
    return {pid for pid, row in before.items() if pid in after
            and abs(row["born"] - after[pid]["born"]) <= EPSILON}


def require_table(leftovers, others, *snapshots):
    if others and not leftovers and not all(s["table"] for s in snapshots):
        raise Unchecked("Git ps returned no process table")


def find_leftovers(before, after):
    rows = before["rows"]
    session = session_pids(rows)
    if not session:
        raise Unchecked("the snapshot contained no process of this session")
    live = live_pids(rows, after["rows"])
    stopped = session - live
    children = defaultdict(list)
    for pid in session & live:
        row = rows[pid]
        win = parent(rows, row, "win")
        msys = parent(rows, row, "msys")
        # A dying fork stub can have handed off to a different, live MSYS tree.
        if win is None or (win in stopped and msys in live):
            win = msys
        children[win].append(pid)
    leftovers = descendants(stopped, children) - stopped
    reportable = {pid for pid in session & live if rows[pid]["name"].lower() != "conhost.exe"}
    leftovers &= reportable
    others = reportable - leftovers
    require_table(leftovers, others, before, after)
    return leftovers, others


def message(rows, leftovers, others):
    if not leftovers:
        return ""
    pids = sorted(leftovers, key=lambda pid: (rows[pid]["born"], pid))
    count = len(pids)
    lines = [f"The stop left {count} {'process' if count == 1 else 'processes'} running."]
    for pid in pids[:10]:
        row = rows[pid]
        cmd = row.get("cmd") or "(command line unavailable)"
        lines.append(f'{pid} {row["name"]}  {cmd}'.replace("\n", " ").replace("\r", " "))
    if count > 10:
        lines.append(f"{count - 10} more are still running.")
    if others:
        n = len(others)
        subject = "process of this session is" if n == 1 else "processes of this session are"
        verb = "is" if n == 1 else "are"
        lines.append(f"{n} other {subject} still running and {verb} not from this stop.")
    lines.append("First check that each command line belongs to the stopped task. "
                 "Then run this command in Git Bash to end them.")
    roots = [p for p in pids if parent(rows, rows[p], "win") not in leftovers]
    lines.append("taskkill //T //F" + "".join(f" //PID {pid}" for pid in roots))
    return "\n".join(lines)


def result_kind(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            value = {"message": value} if re.match(r"(error|failed)\b", value, re.I) else {}
    if isinstance(value, dict):
        msg = value.get("message")
        if (value.get("is_error") or value.get("isError") or value.get("error")
                or value.get("status") in ("error", "failed") or value.get("type") == "error"
                or value.get("success") is False
                or ("task_type" in value and value["task_type"] != "local_bash")
                or isinstance(msg, str) and re.match(r"(error|failed)\b", msg, re.I)):
            return "skip"
        if isinstance(msg, str) and msg.startswith("Successfully stopped task:") and value.get("task_id"):
            return "success"
    return "unknown"


def write_snapshot(path, snapshot):
    handle = tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp",
                                         mode="w", encoding="utf-8", delete=False)
    try:
        with handle:
            json.dump(snapshot, handle, separators=(",", ":"))
        os.replace(handle.name, path)
    finally:
        Path(handle.name).unlink(missing_ok=True)


def consume(path, needed):
    try:
        if needed:
            snap = json.loads(path.read_text(encoding="utf-8"))
            snap["rows"] = {int(k): v for k, v in snap["rows"].items()}
            if not isinstance(snap["table"], bool):
                raise ValueError
            for pid, row in snap["rows"].items():
                if (row["pid"] != pid or not isinstance(row["born"], (int, float))
                        or not isinstance(row["tagged"], bool) or not isinstance(row["name"], str)
                        or not all(row[k] is None or type(row[k]) is int for k in ("win", "msys"))
                        or not isinstance(row.get("cmd", ""), str) or len(row.get("cmd", "")) > 100):
                    raise ValueError
            return snap
    except FileNotFoundError:
        return None
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        raise Unchecked("the snapshot was unreadable") from None
    finally:
        path.unlink(missing_ok=True)


def handle(payload, pre, kind):
    path = snapshot_path(payload)
    session = payload["session_id"]
    if pre:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        expire(path.parent)
        write_snapshot(path, scan(session, commands=True))
        return ""
    before = consume(path, kind == "success")
    if kind == "skip":
        return ""
    if kind == "unknown":
        raise Unchecked("the TaskStop result was unrecognized")
    after = scan(session)
    if before is None:
        raise Unchecked("the snapshot is missing")
    leftovers, others = find_leftovers(before, after)
    if leftovers:
        time.sleep(1)
        final = scan(session)
        alive = live_pids(before["rows"], final["rows"])
        leftovers &= alive
        others &= alive
        require_table(leftovers, others, before, after, final)
    return message(before["rows"], leftovers, others)


def could_not(reason):
    return f"Could not check whether the stopped command left processes running because {reason}."


def emit(context):
    if context:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                                "additionalContext": context}}), flush=True)


def worker():
    payload, pre, kind = json.load(sys.stdin.buffer)
    try:
        context = handle(payload, pre, kind)
    except Unchecked as exc:
        context = could_not(str(exc))
    except Exception:
        context = could_not("the snapshot or process scan could not be read")
    print(json.dumps(context), flush=True)


def main():
    payload = json.load(sys.stdin.buffer)
    if not isinstance(payload, dict) or payload.get("tool_name") != MATCHER:
        return
    event = payload.get("hook_event_name")
    if event not in ("PreToolUse", "PostToolUse"):
        return
    pre = event == "PreToolUse"
    kind = None if pre else result_kind(payload.get("tool_response"))
    ids = {key: payload.get(key) for key in ("session_id", "tool_use_id")}
    # An independent watchdog still runs if a native psutil call holds the GIL.
    # subprocess.run times out only our worker, using its own process handle.
    try:
        work = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker"],
                              input=json.dumps([ids, pre, kind]), capture_output=True,
                              encoding="utf-8", errors="replace", timeout=PRE_CAP if pre else POST_CAP,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=True)
        context = json.loads(work.stdout)
    except subprocess.TimeoutExpired:
        context = could_not("the time limit expired")
        try:
            snapshot_path(ids).unlink(missing_ok=True)
        except (OSError, Unchecked):
            pass
    except (OSError, ValueError, subprocess.CalledProcessError):
        context = could_not("the process scan failed")
    if not pre and kind != "skip":
        emit(context)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--worker"]:
            worker()
        else:
            main()
    except Exception:
        os._exit(0)
