#!/usr/bin/env python
"""session-start-build-scan.py -- did the session-start build actually start? A measurement script,
not a gated tool.

Since 2026-09-29 (in the source setup) a wrap never builds and a session with a non-empty
UPGRADE-QUEUE.md starts its first item in the background right after its briefing (a later change
extended that to /device-sync arrivals). This prints, for every main-thread transcript on THIS machine touched since
--since, a timeline of: the slash commands the human typed (name only), Skill calls, Agent and
Workflow calls (description, background flag, isolation, type), the briefing's 'upgrade queue:'
line, and any assistant text block containing 'safe to close' (its first 140 characters). Read it
as: a session whose RESULT line shows a queue should show Skill reflect-upgrades and a bg=True
Agent right after its briefing; a wrap's report should open 'Done -- safe to close.'

Scope, stated because it is the whole caveat: transcripts are per-machine and do not travel, so the
other machine's sessions are absent here. Transcripts of a sensitive project (a folder name holding a
marker listed, comma-separated, in TRANSCRIPT_SENSITIVE_PROJECTS) are skipped entirely (no content
read).

First run, 2026-10-01 (a laptop): the central tooling repo and a website project each started a
background build right after the briefing; the one /device-sync arrival (a second website project,
5 queued) started none -- the arrival path forbade it, and the fix let arrivals start the build too.

    python session-start-build-scan.py [--since 2026-09-29T19:36:17]
"""
import argparse
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.expanduser("~/.claude/projects")
# Folder-name markers of the projects that handle sensitive personal data (comma-separated,
# case-insensitive): their transcripts are never opened. Unset, none.
SENSITIVE_MARKERS = tuple(m.strip().upper() for m in
                          os.environ.get("TRANSCRIPT_SENSITIVE_PROJECTS", "").split(",") if m.strip())
# The encoded projects-root prefix trimmed from a transcript folder name for display (for
# example "C--Users-me-code-"). Unset, nothing is trimmed.
PROJECTS_PREFIX = os.environ.get("CLAUDE_PROJECTS_PREFIX", "")
CMD_RE = re.compile(r"<command-name>/?([^<]+)</command-name>")


def text_of(content):
    if isinstance(content, str):
        return content
    out = []
    for c in content or []:
        if isinstance(c, dict):
            if c.get("type") == "text":
                out.append(c.get("text", ""))
            elif c.get("type") == "tool_result":
                out.append(text_of(c.get("content")))
    return "\n".join(out)


def scan(path):
    """(first timestamp, last timestamp, [(timestamp, event)]) for one main-thread transcript."""
    events = []
    first = last = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            try:
                rec = json.loads(raw)
            except ValueError:
                continue
            if rec.get("isSidechain"):
                continue
            ts = rec.get("timestamp") or ""
            if ts:
                first = first or ts
                last = ts
            content = (rec.get("message") or {}).get("content")
            kind = rec.get("type")
            if kind == "user":
                if isinstance(content, str):
                    for m in CMD_RE.finditer(content):
                        events.append((ts, "HUMAN /" + m.group(1).strip()))
                    continue
                for c in content or []:
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") == "text":
                        for m in CMD_RE.finditer(c.get("text", "")):
                            events.append((ts, "HUMAN /" + m.group(1).strip()))
                    elif c.get("type") == "tool_result":
                        for line in text_of(c.get("content")).splitlines():
                            if line.startswith("upgrade queue:"):
                                events.append((ts, "RESULT " + line[:110]))
                                break
            elif kind == "assistant":
                for c in content or []:
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") == "tool_use":
                        name = c.get("name", "")
                        inp = c.get("input") or {}
                        if name == "Skill":
                            events.append((ts, "SKILL " + str(inp.get("skill"))))
                        elif name in ("Agent", "Task"):
                            events.append((ts, "AGENT %r bg=%s iso=%s type=%s" % (
                                inp.get("description"), inp.get("run_in_background"),
                                inp.get("isolation"), inp.get("subagent_type"))))
                        elif name == "Workflow":
                            events.append((ts, "WORKFLOW"))
                    elif c.get("type") == "text":
                        tx = c.get("text", "")
                        i = tx.lower().find("safe to close")
                        if i >= 0:
                            flat = tx.strip().replace("\n", " ")
                            events.append((ts, "TEXT[safe to close @%d] %s" % (i, flat[:140])))
    return first, last, events


def main():
    ap = argparse.ArgumentParser(description="Session-start build and wrap-opening timeline, this machine only.")
    ap.add_argument("--since", default="2026-09-29T19:36:17",
                    help="ISO UTC time; default is when the session-start build rule went live in the source setup")
    since = ap.parse_args().since
    shown = 0
    for d in sorted(os.listdir(ROOT)):
        full = os.path.join(ROOT, d)
        if any(m in d.upper() for m in SENSITIVE_MARKERS) or not os.path.isdir(full):
            continue
        for fn in sorted(os.listdir(full)):
            if not fn.endswith(".jsonl"):
                continue
            first, last, events = scan(os.path.join(full, fn))
            if not last or last < since:
                continue
            shown += 1
            print("=" * 100)
            print("%s  %s  first=%s last=%s" % ((d[len(PROJECTS_PREFIX):] if PROJECTS_PREFIX and d.startswith(PROJECTS_PREFIX) else d), fn[:8], first, last))
            for ts, e in events:
                if ts >= since or e.startswith("RESULT"):
                    print("   ", ts[:19], e)
    print("\nsessions shown: %d (this machine's transcripts touched since %s; sensitive projects skipped)" % (shown, since))


if __name__ == "__main__":
    main()
