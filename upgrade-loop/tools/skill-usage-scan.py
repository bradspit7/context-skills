#!/usr/bin/env python
"""skill-usage-scan.py -- roster-wide skill invocation census.

Answers "which installed skills actually fire" so unused ones can be archived
(every ~/.claude/skills/<name> description loads into the system prompt of
EVERY session of EVERY project, so dead skills tax every turn's cache).

Signals counted per skill, across ~/.claude/projects/**/*.jsonl, for the lines
whose own event time falls in the window (transcript_window.py: a resumed
session's weeks-old lines stay out even though its file was written today):
  * body-load marker: "Base directory for this skill: ...skills/<name>"
    (fires for BOTH slash-command dispatch and Skill-tool invocation)
  * Skill tool_use records: input.skill (catches plugin skills too)

Reported: events, last-seen date, distinct projects, description bytes
(the per-session system-prompt cost of keeping it installed).

Caveats: per-machine corpus (this disk's transcripts only -- a skill used
exclusively on the other machine reads as zero here; say so before archiving);
counts are relative signal, not deduped exact invocations.

Usage:  python skill-usage-scan.py [window_days=90]
Windows: `python`, never bare `python3` (Store alias).
"""
import os, re, sys, json, glob, time
from collections import defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.append(HERE)
import transcript_window  # noqa: E402  (the shared event-time window, beside this file)

ROOT = os.path.expanduser("~/.claude/projects")
SKILLS = os.path.expanduser("~/.claude/skills")
WINDOW_DAYS = 90       # the CLI sets it from argv[1] below (window_days)
USAGE = "usage: python skill-usage-scan.py [window_days=90]"


def window_days(argv):
    """The window in days from argv[1] (default 90). -h/--help prints the usage and
    exits 0; anything that is not a whole number of days, 1 or more, exits 2 with the
    usage (it used to die on int('--help') before printing anything)."""
    if len(argv) < 2:
        return 90
    arg = argv[1]
    if arg in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)
    try:
        days = int(arg)
    except ValueError:
        days = 0
    if days < 1:
        print("skill-usage-scan: window_days must be a whole number of days, 1 or more; "
              "got %r\n%s" % (arg, USAGE), file=sys.stderr)
        sys.exit(2)
    return days

# [\\/]+ (one-or-more) not [\\/]: raw .jsonl lines carry JSON-escaped paths
# (skills\\device-sync), and a single-char class cannot bridge the doubled
# backslash -- proven by a seeded-positive (this session's own device-sync
# fire read as zero under the single-char form).
BODY_RE = re.compile(r"Base directory for this skill:\s*\S*[\\/]+skills[\\/]+([A-Za-z0-9_:.-]+)")

def desc_bytes(skill_dir):
    p = os.path.join(skill_dir, "SKILL.md")
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("description:"):
                    return len(line) - len("description:")
    except OSError:
        pass
    return 0

def main():
    window = transcript_window.Window.last_days(WINDOW_DAYS, time.time())
    events = defaultdict(int)
    last_seen = defaultdict(str)
    projects = defaultdict(set)
    scanned = 0
    for f in glob.glob(os.path.join(ROOT, "**", "*.jsonl"), recursive=True):
        if not window.file_may_hold(f):
            continue
        proj = os.path.relpath(f, ROOT).split(os.sep)[0]
        scanned += 1
        clock = window.clock(f)
        try:
            with open(f, "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    parsed = clock.see_line(line)   # every line: undated ones carry its time
                    hits = []
                    if "Base directory for this skill" in line:
                        m = BODY_RE.search(line)
                        if m:
                            hits.append(m.group(1))
                    if '"Skill"' in line and '"skill"' in line:
                        try:
                            o = parsed if parsed is not None else json.loads(line)
                            content = ((o.get("message") or {}).get("content")) or []
                            if isinstance(content, list):
                                for b in content:
                                    if (isinstance(b, dict) and b.get("type") == "tool_use"
                                            and b.get("name") == "Skill"):
                                        s = (b.get("input") or {}).get("skill")
                                        if s:
                                            hits.append(s)
                        except Exception:
                            pass
                    if not hits or not clock.admits():
                        continue
                    ts = ""
                    if '"timestamp"' in line:
                        m2 = re.search(r'"timestamp"\s*:\s*"([0-9T:.-]+)', line)
                        if m2:
                            ts = m2.group(1)[:10]
                    for s in hits:
                        events[s] += 1
                        projects[s].add(proj)
                        if ts > last_seen[s]:
                            last_seen[s] = ts
        except OSError:
            continue

    installed = sorted(d for d in os.listdir(SKILLS)
                       if os.path.isdir(os.path.join(SKILLS, d)))
    print("files scanned (mtime<=%dd): %d\n" % (WINDOW_DAYS, scanned))
    print("== installed personal skills (%d) ==" % len(installed))
    print("%-28s %6s %6s %11s  %5s" % ("skill", "events", "projs", "last-seen", "desc-B"))
    rows = [(events.get(n, 0), n) for n in installed]
    for ev, n in sorted(rows):
        print("%-28s %6d %6d %11s  %5d" % (
            n, ev, len(projects.get(n, ())), last_seen.get(n, "-") or "-",
            desc_bytes(os.path.join(SKILLS, n))))
    dead = [n for ev, n in rows if ev == 0]
    dead_bytes = sum(desc_bytes(os.path.join(SKILLS, n)) for n in dead)
    print("\nzero-use in window: %d skills, %d description bytes (~%d tokens/session)" % (
        len(dead), dead_bytes, dead_bytes // 4))
    print("\n== invoked but NOT in ~/.claude/skills (plugin/command/other) ==")
    for s, ev in sorted(events.items(), key=lambda kv: -kv[1]):
        if s not in installed:
            print("%-40s %6d  last %s" % (s[:40], ev, last_seen.get(s, "-")))

if __name__ == "__main__":
    WINDOW_DAYS = window_days(sys.argv)
    main()
