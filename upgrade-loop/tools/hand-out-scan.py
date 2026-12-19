#!/usr/bin/env python3
"""hand-out-scan.py -- the measurement behind context-nudge.py's reminder for a request
that handed work out and still did a big job itself.

Replays the hook's own BoundaryReader (so a request is the shipped definition) over every
main session transcript on this machine touched since --since
(~/.claude/projects/<slug>/<session>.jsonl; subagent transcripts are not sessions and are
skipped), and reads the reader's own per-request counts: all tool calls, the hand-out
calls, the task-list calls. The hook and hooklib are loaded the way context-boundary-scan.py
loads them, from UPGRADE_LOOP_SCRIPTS (set it to a repo's scripts folder to measure the rule in
that tree, as the source setup does), else from ~/.claude, or from --hook. Counts only: no transcript text is printed.

What counts as a request: every bucket the reader opened at a prompt, a prompt with no
reply after it (the one a transcript ends on) included. The reader also starts with one
bucket for whatever comes before the first prompt. That one counts only when the reader
recorded a reply in it (a session a host-sent brief opened); left unused, as it is in an
ordinary session, it is not a request.

It prints:

  1. the cohort: transcripts, requests, how many handed nothing out and how many did;
  2. on how many requests that handed nothing out the hook's first rule speaks
     (DELEGATE_MIN_TOOLS or more tool calls);
  3. for the requests that did hand work out, the tool calls they still made in place
     (quartiles), with and without their task-list calls, and per hand-out;
  4. on how many of those requests each candidate rule would speak. R4 is the SHIPPED
     rule, computed from the hook's own constants (DELEGATE_MIN_TOOLS plus
     HANDED_ALLOWANCE for each hand-out, task-list calls left out); R1, R2, R3 and R5 are
     the candidates it was chosen against.

The window is on each event's own timestamp (transcript_window.py), not on the file's
mtime: a session resumed after weeks rewrites its file's mtime, and its weeks-old requests
are not "since". A request is in the window when its first dated line is (the prompt that
opened it); the reader is still fed every line, so its state is the shipped reading.

A scan that read no transcript, or found no request that handed work out, measured nothing:
it says INVALID and exits 2, never a clean zero.

Usage:
  python hand-out-scan.py --since YYYY-MM-DD
         [--hook <context-nudge.py>] [--root <projects dir>]
"""
import argparse
import datetime
import glob
import importlib.util
import os
import statistics
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
# The hook under measurement: context-nudge.py in UPGRADE_LOOP_SCRIPTS, else in ~/.claude,
# where it installs flat (or --hook). Point the variable at a repo's scripts folder to
# measure the rule in that tree before it installs.
DEFAULT_HOOK = os.path.join(os.environ.get("UPGRADE_LOOP_SCRIPTS")
                            or os.path.join(os.path.expanduser("~"), ".claude"), "context-nudge.py")
if HERE not in sys.path:
    sys.path.append(HERE)
import transcript_window  # noqa: E402  (the shared event-time window, beside this file)


def load_hook(path):
    lib = os.path.dirname(os.path.abspath(path))
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import hooklib
    spec = importlib.util.spec_from_file_location("context_nudge", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, hooklib


def day(text):
    try:
        return datetime.datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise argparse.ArgumentTypeError("%r is not a date written YYYY-MM-DD" % text)


def scan_session(path, cn, hooklib, window=None):
    """([(tool calls, hand-out calls, task-list calls)] for each request in one transcript
    that falls in the window, whether any line of it falls in the window), read from the
    hook's own reader. The reader's first bucket, the span before any prompt, is a request
    only when the reader marked a reply in it (req_active); until 2026-11-17 it was always
    counted, one request with no hand-out too many for every ordinary transcript (Codex
    20261116-170032-e87232).

    Every line is fed to the reader whatever its time (KEEP: the reader's state carries
    forward); a request is dated by its first dated line, the prompt that opened it, and
    only requests dated in the window are returned."""
    window = window or transcript_window.Window()
    clock = window.clock(path)
    reader = cn.BoundaryReader(hooklib)
    began = [None]          # each request's time: the clock at its first dated line
    touched = False
    with open(path, "rb") as fh:
        for line in fh:
            clock.see_line(line)
            reader.feed_line(line)
            touched = touched or clock.admits()
            while len(began) < len(reader.req_tools):
                began.append(clock.key)
            if began[-1] is None:
                began[-1] = clock.key
    rows = list(zip(reader.req_tools, reader.req_handed, reader.req_task_list, began))
    rows = rows if reader.req_active[0] else rows[1:]
    return [r[:3] for r in rows if clock.admits_time(r[3])], touched


def quartile(ordered, fraction):
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Count, per request, the tool calls made in place beside the calls handed "
                    "out, and on how many requests each candidate reminder rule would speak. "
                    "Counts only: no transcript text is printed.")
    ap.add_argument("--since", required=True, type=day, metavar="YYYY-MM-DD",
                    help="count the requests made on or after this day, by each event's "
                         "own timestamp (a resumed transcript's older requests stay out)")
    ap.add_argument("--hook", default=DEFAULT_HOOK,
                    help="the context-nudge.py whose reader and constants are replayed "
                         "(default: this repo's copy)")
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"),
                    help="the projects folder holding <slug>/<session>.jsonl")
    a = ap.parse_args(argv)
    cn, hooklib = load_hook(a.hook)
    window = transcript_window.Window(a.since.timestamp())
    files = [f for f in sorted(glob.glob(os.path.join(a.root, "*", "*.jsonl")))
             if window.file_may_hold(f)]
    rows, read = [], 0      # rows: (tool calls, hand-out calls, task-list calls) per request
    for f in files:
        try:
            got, touched = scan_session(f, cn, hooklib, window)
            rows.extend(got)
            read += 1 if touched else 0
        except OSError as exc:
            print("skipped %s: %s" % (f, exc), file=sys.stderr)
    since = a.since.date()
    if not read:
        print("INVALID: no transcripts under %s touched since %s" % (a.root, since))
        return 2
    least, allowance = cn.DELEGATE_MIN_TOOLS, cn.HANDED_ALLOWANCE
    print("cohort: main transcripts touched since %s; hook %s (DELEGATE_MIN_TOOLS %d, "
          "HANDED_ALLOWANCE %d)" % (since, os.path.normpath(a.hook), least, allowance))
    solo = [r for r in rows if r[1] == 0]
    mixed = [r for r in rows if r[1] > 0]
    print("transcripts: %d   requests: %d   with no hand-out: %d   with a hand-out: %d" % (
        read, len(rows), len(solo), len(mixed)))
    print("no hand-out, %d+ tool calls (the rule for a request that handed nothing out "
          "speaks): %d" % (least, sum(1 for t, h, p in solo if t >= least)))
    if not mixed:
        print("INVALID: no request handed work out, so no rule for one was measured")
        return 2
    inplace = sorted(t - h for t, h, p in mixed)
    noplan = sorted(t - h - p for t, h, p in mixed)
    per = sorted((t - h - p) / h for t, h, p in mixed)
    print("requests with a hand-out: in-place calls  p25 %d  median %g  p75 %d  max %d" % (
        quartile(inplace, .25), statistics.median(inplace), quartile(inplace, .75), inplace[-1]))
    print("   without task-list calls:               p25 %d  median %g  p75 %d  max %d" % (
        quartile(noplan, .25), statistics.median(noplan), quartile(noplan, .75), noplan[-1]))
    print("   in-place (no task-list) per hand-out:  p25 %.1f  median %.1f  p75 %.1f" % (
        quartile(per, .25), statistics.median(per), quartile(per, .75)))
    rules = [
        ("R1 in-place >= 10", lambda t, h, p: t - h >= 10),
        ("R2 in-place without task-list >= 10", lambda t, h, p: t - h - p >= 10),
        ("R3 without task-list >= 20", lambda t, h, p: t - h - p >= 20),
        ("R4 without task-list >= %d + %d per hand-out (the shipped rule)" % (least, allowance),
         lambda t, h, p: t - h - p >= least + allowance * h),
        ("R5 without task-list >= 10 + 5 per hand-out", lambda t, h, p: t - h - p >= 10 + 5 * h),
    ]
    for label, rule in rules:
        n = sum(1 for t, h, p in mixed if rule(t, h, p))
        print("   %-64s speaks on %3d of %d (%d%%)" % (label, n, len(mixed), 100 * n // len(mixed)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
