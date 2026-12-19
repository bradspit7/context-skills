#!/usr/bin/env python
"""rule-loads.py -- U4 adoption report: how often each CLAUDE.md / rule file actually loaded.

Reads the rule-event logs (~/.claude/run/rule-events/*.jsonl, or --root, or the
CLAUDE_RULE_EVENTS_DIR environment variable) written by an InstructionsLoaded hook
(instructions-loaded-log.py in the source setup; one JSON line per load with hook
"instructions-loaded", t, card "<memory_type>/<file basename>", action
"<load_reason>[:<ext>][@<agent_type>]", agent_type, bytes and glob_count) and prints, per rule file, its total loads,
the loads by reason and by agent, and the last time it loaded. Then it names every installed
rule file (~/.claude/rules/*.md, or --rules-dir) with NO load in the window: that is the
denominator (G#493), and a path rule that never loads is a rule that never reaches the work.

An empty log is reported out loud, never as a blank.

Usage:  python rule-loads.py [--days N] [--root DIR] [--rules-dir DIR]
"""
import argparse
import datetime as dt
import glob
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "instructions-loaded"


def default_root():
    env = os.environ.get("CLAUDE_RULE_EVENTS_DIR")
    if env:
        return env
    return os.path.join(os.path.expanduser("~"), ".claude", "run", "rule-events")


def parse_t(s):
    try:
        return dt.datetime.strptime(str(s), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        return None


def split_action(action):
    """'path_glob_match:.ps1@lean-reader' -> ('path_glob_match', 'lean-reader')."""
    action = str(action or "unknown")
    agent = "main"
    if "@" in action:
        action, agent = action.split("@", 1)
    reason = action.split(":", 1)[0]
    return reason, agent or "main"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=float, default=30.0)
    ap.add_argument("--root", default=None)
    ap.add_argument("--rules-dir", default=os.path.join(os.path.expanduser("~"), ".claude", "rules"))
    a = ap.parse_args(argv)
    root = a.root or default_root()
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=a.days)

    stats = {}
    for path in sorted(glob.glob(os.path.join(root, "*.jsonl"))):
        try:
            fh = open(path, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict) or rec.get("hook") != HOOK:
                    continue
                t = parse_t(rec.get("t"))
                if t is None or t < cutoff:
                    continue
                card = str(rec.get("card") or "unknown")
                reason, action_agent = split_action(rec.get("action"))
                raw_agent = rec.get("agent_type")
                agent = raw_agent.strip() if isinstance(raw_agent, str) and raw_agent.strip() else action_agent
                s = stats.setdefault(card, {
                    "total": 0, "reasons": {}, "agents": {}, "last": t,
                    "sized_loads": 0, "loaded_bytes": 0, "last_bytes": None, "last_bytes_t": None,
                    "last_globs": None, "last_globs_t": None,
                })
                s["total"] += 1
                s["reasons"][reason] = s["reasons"].get(reason, 0) + 1
                s["agents"][agent] = s["agents"].get(agent, 0) + 1
                if t > s["last"]:
                    s["last"] = t
                raw_bytes = rec.get("bytes")
                if isinstance(raw_bytes, int) and not isinstance(raw_bytes, bool) and raw_bytes >= 0:
                    s["sized_loads"] += 1
                    s["loaded_bytes"] += raw_bytes
                    if s["last_bytes_t"] is None or t >= s["last_bytes_t"]:
                        s["last_bytes_t"] = t
                        s["last_bytes"] = raw_bytes
                raw_globs = rec.get("glob_count")
                if isinstance(raw_globs, int) and not isinstance(raw_globs, bool) and raw_globs >= 0:
                    if s["last_globs_t"] is None or t >= s["last_globs_t"]:
                        s["last_globs_t"] = t
                        s["last_globs"] = raw_globs

    print("rule loads, last %g day(s), from %s" % (a.days, root))
    if not stats:
        print("  no instructions-loaded events in the window")
    for card, s in sorted(stats.items(), key=lambda kv: (-kv[1]["total"], kv[0])):
        reasons = " ".join("%s=%d" % kv for kv in sorted(s["reasons"].items()))
        agents = " ".join("%s=%d" % kv for kv in sorted(s["agents"].items()))
        if s["sized_loads"] > 0:
            meta = "loaded_bytes=%dB sized=%d/%d latest=%dB" % (
                s["loaded_bytes"], s["sized_loads"], s["total"], s["last_bytes"]
            )
        else:
            meta = "bytes=unrecorded"
        if s["last_globs"] is not None:
            meta += " globs=%d" % s["last_globs"]
        print("  %-40s %5d  %s  [%s]  last %s  %s"
              % (card, s["total"], reasons, agents, s["last"].strftime("%Y-%m-%dT%H:%MZ"), meta))

    installed = sorted(os.path.basename(p) for p in glob.glob(os.path.join(a.rules_dir, "*.md")))
    loaded = {c.split("/", 1)[-1] for c in stats}
    never = [n for n in installed if n not in loaded]
    print("installed rule files: %d (%s)" % (len(installed), a.rules_dir))
    print("never loaded: %s" % (", ".join(never) if never else "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
