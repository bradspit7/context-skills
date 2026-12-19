#!/usr/bin/env python
"""instructions-loaded-log.py -- U4: one metadata-only rule-event line per InstructionsLoaded.

The proof that a path rule reaches the work (spec U4; plan
docs/superpowers/plans/2026-10-06-u4-rulebook-shrink.md Task 0.3): every load of a CLAUDE.md or a
rules file appends one line to ~/.claude/run/rule-events/<session>.jsonl using
hooklib.rule_events_root(), with
  hook       "instructions-loaded"
  card       "<memory_type>/<file basename>"
  action     "<load_reason>[:<trigger extension>][@<agent_type>]"
  bytes      stat byte size of the loaded file (int or None; never reads file content)
  agent_type "main", named subagent type, or "subagent" when only agent_id is present
  glob_count integer count of non-empty globs on the event (0 when absent)
The trigger file is reduced to its extension: in a project that handles sensitive personal data
its path can carry a person's name. A load inside a subagent names the agent type (measured
2026-10-06: the payload carries agent_id/agent_type there), so adoption counts can tell a main-thread load from a reader's.

Observational only (the event cannot block anything): it prints nothing and always exits 0.
ASCII-only (project hook rule).
"""
import json
import os
import re
import socket
import stat
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

_SID_BAD_RE = re.compile(r"[^A-Za-z0-9_.-]")


def record_failure(sid, cwd, hook_name, exc):
    """Write one metadata-only card-error row to rule-events/<session>.jsonl.

    Uses hooklib.rule_event when available and falls back to the same metadata-only
    JSONL schema directly when hooklib itself failed to import or run. Never writes
    exception messages, file paths or file content.
    """
    reason = type(exc).__name__
    try:
        import hooklib
        if hooklib.rule_event(sid, cwd, hook_name, hook_name, "card-error", None, reason=reason):
            return
    except Exception:  # noqa: BLE001 -- fall back to direct metadata write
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
    except Exception:  # noqa: BLE001 -- observational hook, never in the way
        pass


def main():
    sid = None
    cwd = None
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        try:
            p = json.loads(raw) if raw.strip() else {}
        except ValueError:
            return 0
        if not isinstance(p, dict) or p.get("hook_event_name") != "InstructionsLoaded":
            return 0
        sid = p.get("session_id")
        cwd = p.get("cwd")
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
        root = hooklib.rule_events_root()
        raw_fp = p.get("file_path")
        byte_size = None
        if isinstance(raw_fp, str) and raw_fp and "\x00" not in raw_fp:
            try:
                st = os.stat(raw_fp)
                if stat.S_ISREG(st.st_mode):
                    byte_size = int(st.st_size)
            except OSError:
                byte_size = None
        clean_fp = str(raw_fp or "").replace("\x00", "").replace("\\", "/")
        name = os.path.basename(clean_fp) or "unknown"
        scope = str(p.get("memory_type") or "unknown")
        action = str(p.get("load_reason") or "unknown")
        trig = str(p.get("trigger_file_path") or "").replace("\x00", "").replace("\\", "/")
        ext = os.path.splitext(os.path.basename(trig))[1].lower()
        if ext:
            action += ":" + ext
        raw_agent = p.get("agent_type")
        raw_aid = p.get("agent_id")
        if isinstance(raw_agent, str) and raw_agent.strip():
            agent_val = raw_agent.strip()
            action += "@" + agent_val
        elif isinstance(raw_aid, str) and raw_aid.strip():
            agent_val = "subagent"
            action += "@subagent"
        else:
            agent_val = "main"
        globs = p.get("globs")
        if isinstance(globs, list):
            glob_count = sum(1 for g in globs if isinstance(g, str) and g.strip())
        else:
            glob_count = 0
        sname = _SID_BAD_RE.sub("_", str(sid or "")) or "unknown"
        rec = {
            "t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "host": socket.gethostname(),
            "project": os.path.basename(str(cwd or "").replace("\\", "/").rstrip("/")),
            "hook": "instructions-loaded",
            "card": scope + "/" + name,
            "action": action,
            "tool_use_id": None,
            "bytes": byte_size,
            "agent_type": agent_val,
            "glob_count": glob_count,
        }
        try:
            os.makedirs(root, exist_ok=True)
            with open(os.path.join(root, sname + ".jsonl"), "a", encoding="utf-8", newline="") as fh:
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
        except OSError:
            pass
    except Exception as exc:  # noqa: BLE001 -- observational hook, never in the way
        record_failure(sid, cwd, "instructions-loaded-log", exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
