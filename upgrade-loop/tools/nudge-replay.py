#!/usr/bin/env python
"""nudge-replay.py -- replay the OLD and NEW reflection-nudge triggers over real
transcripts, read-only, and print COUNTS ONLY.

Why it exists: the U2 re-key changes the nudge's fire volume in BOTH directions (failed
and rejected edits stop counting; `git -C "<path>" commit` and subagent work start
counting -- an agent's FAILED calls do not, fail:<tool> is the main thread's own; one
session can now fire once per new signal key). This measures that
change before it ships and re-measures it after, per spec 2.5 (pre-register a rate per
exposure).

NEW is the SHIPPED trigger, not a re-implementation: summarize_tool_use / count_keys /
feed_event, the piece of work (new_piece / piece_feed / piece_prompt) and the decision
(due / apply_fire) are loaded from upgrade-reflection-nudge.py in UPGRADE_LOOP_SCRIPTS (default
~/.claude, where it installs; this repo ships it as skills/reflect-upgrades/hooks/) and the
pairing from the hooklib.py beside it. OLD is a frozen copy of the pre-U2 trigger (every
Edit/Write/MultiEdit/NotebookEdit tool_use counted, no result read; raw substring
"git commit"; main transcript only; latched once per session). The per-key U2 trigger the
piece rule replaced (2026-11-13) is measured by running this file at a commit before it:
30 days on a desktop, 706 sessions, it fired 1,122 times; the piece rule 989.

Replay model: every event of a session (main + subagent + workflow agent files) is
merged by its time as the window reads it (a UTC key, so an offset timestamp sorts by
its real moment; an undated line takes the nearest earlier dated line's). The hook is evaluated at each prompt point of the MAIN file (a
non-sidechain, non-meta user line that carries no tool_result) over the events before it.
Machine-injected prompts count as prompt points for both arms alike. A user's prompt
(origin kind `human`) reaches the piece AFTER its own evaluation: the harness writes a
prompt's line after its UserPromptSubmit hook ran.

Window (--days): on each event's own timestamp (transcript_window.py), not on the main
file's mtime: a session resumed after weeks rewrites its file's mtime, and its weeks-old
prompts are not in the window. Every event is still read and replayed in order (KEEP: a
call is paired with its later result, a piece of work and the fired keys carry forward);
only prompt points dated in the window count (prompts, fires, the OLD latch), and the
paired / errored / denied / background counts are kept for the events dated in it.

Privacy: the classification reads tool names, is_error, toolDenialKind, bashEditDiff and
the command string (the git matcher, exactly as the hook does). Nothing but counts and
signal KEYS is printed -- never a command, a path, a prompt or a result.

Usage:
  python nudge-replay.py [--root DIR] [--days N] [--timing]
  python nudge-replay.py --selftest
"""
import argparse
import glob
import json
import os
import shutil
import sys
import tempfile
import time
import importlib.util
import types
from collections import Counter

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
# The hook under replay, first found of: UPGRADE_LOOP_SCRIPTS (or, when that is a repo's scripts/,
# the same repo's skills/reflect-upgrades/hooks/); ~/.claude (a flat install);
# ~/.claude/skills/reflect-upgrades/hooks/ (where this repo's installer puts it); this checkout's
# own skills/reflect-upgrades/hooks/. hooklib.py comes from UPGRADE_LOOP_SCRIPTS when it holds one,
# else the hook's own lookup, with this checkout's scripts/ as the last fallback.
_NUDGE_NAME = "upgrade-reflection-nudge.py"
_CLAUDE_HOME = os.path.join(os.path.expanduser("~"), ".claude")
_CHECKOUT = os.path.normpath(os.path.join(HERE, "..", ".."))


def _find_nudge():
    cands = []
    env = os.environ.get("UPGRADE_LOOP_SCRIPTS")
    if env:
        cands += [os.path.join(env, _NUDGE_NAME),
                  os.path.join(env, "..", "skills", "reflect-upgrades", "hooks", _NUDGE_NAME)]
    cands += [os.path.join(_CLAUDE_HOME, _NUDGE_NAME),
              os.path.join(_CLAUDE_HOME, "skills", "reflect-upgrades", "hooks", _NUDGE_NAME),
              os.path.join(_CHECKOUT, "skills", "reflect-upgrades", "hooks", _NUDGE_NAME)]
    for c in cands:
        if os.path.isfile(c):
            return os.path.normpath(c)
    return cands[0]


NUDGE = _find_nudge()
FAIL_SWEEP = (1, 2, 3, 5, 8)
EDIT_THRESHOLD = 3
DEFAULT_FAIL = 3
PIECE_THRESHOLD = 25
if HERE not in sys.path:
    sys.path.append(HERE)
import transcript_window  # noqa: E402  (the shared event-time window, beside this file)


def load_nudge(path=NUDGE):
    src = open(path, encoding="utf-8").read()
    mod = types.ModuleType("upgrade_reflection_nudge")
    mod.__file__ = path
    exec(compile(src, path, "exec"), mod.__dict__)
    env = os.environ.get("UPGRADE_LOOP_SCRIPTS")
    if env and os.path.isfile(os.path.join(env, "hooklib.py")) and "hooklib" not in sys.modules:
        spec = importlib.util.spec_from_file_location("hooklib", os.path.join(env, "hooklib.py"))
        hl = importlib.util.module_from_spec(spec)
        sys.modules["hooklib"] = hl
        spec.loader.exec_module(hl)
    fallback = os.path.join(_CHECKOUT, "scripts")
    if os.path.isfile(os.path.join(fallback, "hooklib.py")) and fallback not in sys.path:
        sys.path.append(fallback)
    return mod, mod._load_hooklib()


# ------------------------------------------------------------------ OLD (frozen pre-U2)

OLD_EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def old_flags(tu):
    name = tu.get("name", "")
    inp = tu.get("input") or {}
    if not isinstance(inp, dict):
        inp = {}
    if name in OLD_EDIT_TOOLS:
        fp = str(inp.get("file_path", "")).replace("\\", "/")
        return (1, "/memory/" in fp and fp.endswith(".md"), False)
    if name in ("Bash", "PowerShell"):
        return (0, False, "git commit" in str(inp.get("command", "")))
    return (0, False, False)


# ------------------------------------------------------------------ extraction

def is_prompt(ev, hooklib):
    if ev.get("type") != "user" or ev.get("isSidechain") or ev.get("isMeta") \
            or ev.get("isCompactSummary"):
        return False
    msg = ev.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, str):
        return True
    if isinstance(content, list):
        return not any(True for _ in hooklib.tool_results(ev))
    return False


def extract(main, nudge, hooklib, stats, window=None):
    """Compact, text-free event tuples for one session, sorted by time.

    Files are read in the hook's own order (nudge.agents_first) with ONE background
    table per session, so a background call counts at its task-notification exactly as
    the hook counts it (an agent's notifications land in the main transcript).

    Every event is read and fed (KEEP); a prompt point records whether it is dated in
    the window (its sixth field), and the hook's counts go to `stats` only for events
    dated in the window (the rest to a scratch counter, so the pairing state is whole)."""
    window = window or transcript_window.Window()
    out = []
    paths = hooklib.session_transcripts(main)
    main_path = paths[0] if paths else None
    background = {}
    launched_inside = set()     # background launches dated in the window
    scratch = Counter()
    for fi, p in enumerate(nudge.agents_first(paths)):
        is_main = p == main_path
        clock = window.clock(p)
        pairer = hooklib.CallPairer(lambda tu: nudge.summarize_tool_use(tu, hooklib))
        try:
            for li, (line, _end) in enumerate(hooklib.iter_complete_lines(p, 0)):
                stats["bytes"] += len(line) + 1
                if (not is_main and b'"tool_use"' not in line and b'"tool_result"' not in line
                        and b"task-notification" not in line):
                    clock.see_line(line)    # every line: undated ones carry its time
                    continue
                ev = hooklib.parse_event(line)
                if ev is None:
                    stats["bad_lines"] += 1
                    continue
                clock.see(ev)
                inside = clock.admits()
                # Ordered by the time the window decides by: the event's own timestamp as a
                # UTC key, else the nearest earlier dated line's, else the file's mtime ("" if
                # even that is unreadable). The raw strings put 00:45:00+01:00 (23:45 UTC the
                # day before) after a later 00:05:00Z. Ties keep file, then line, order.
                order = (clock.now() or "", fi, li)
                if is_main and is_prompt(ev, hooklib):
                    # A task-notification user message is a (machine) prompt point AND a
                    # carrier: the prompt point first, so its outcome counts from the next one.
                    out.append(order + ("P", nudge.is_owner_prompt(ev, hooklib), inside))
                if is_main:
                    for tu in hooklib.tool_uses(ev):
                        e, m, c = old_flags(tu)
                        if e or m or c:
                            out.append(order + ("O", e, m, c))
                before = set(background) if inside else None
                for call in nudge.feed_event(ev, pairer, background, hooklib,
                                             stats if inside else scratch,
                                             agent=not is_main):
                    out.append(order + ("K", tuple(call)))
                if inside:
                    launched_inside.update(set(background) - before)
        except OSError:
            stats["unreadable_files"] += 1
    stats["bg:never-notified"] += sum(1 for tid in background if tid in launched_inside)
    out.sort(key=lambda t: t[:3])
    return out


def simulate(events, nudge, fail_threshold, piece_threshold=PIECE_THRESHOLD):
    """-> (old_fired: bool, new_fires: [tuple(new_keys)], prompts: int, later_pieces: int)
    NEW is decided by the hook's own due() / apply_fire() over its own piece state.
    Every prompt point is evaluated, so the state carries forward (KEEP); only those
    dated in the window (extract's sixth field) are counted: their prompts, their fires,
    and the OLD trigger's latch when it latched at one of them."""
    o_edits = 0
    o_mem = o_commit = False
    old_fired = old_counted = False
    st = {"counts": Counter(), "fired": [], "piece": nudge.new_piece()}
    fires = []
    prompts = later_n = 0
    for ev in events:
        kind = ev[3]
        if kind == "P":
            inside = ev[5] if len(ev) > 5 else True
            prompts += 1 if inside else 0
            if not old_fired and (o_edits >= EDIT_THRESHOLD or o_mem or o_commit):
                old_fired = True
                old_counted = inside
            new, _desc, later = nudge.due(st, EDIT_THRESHOLD, fail_threshold, piece_threshold)
            if new:
                if inside:
                    fires.append(tuple(new))
                    later_n += 1 if later else 0
                nudge.apply_fire(st, new)
            if ev[4]:
                nudge.piece_prompt(st["piece"])   # its line is written after its own hook
        elif kind == "O":
            o_edits += ev[4]
            o_mem = o_mem or ev[5]
            o_commit = o_commit or ev[6]
        else:
            for k in ev[4]:
                st["counts"][k] += 1
            nudge.piece_feed(st["piece"], list(ev[4]), piece_threshold)
    return old_counted, fires, prompts, later_n


def bucket(n):
    return str(n) if n < 5 else "5+"


def report(root, days, timing):
    nudge, hooklib = load_nudge()
    window = transcript_window.Window.last_days(days, time.time())
    mains = sorted(p for p in glob.glob(os.path.join(root, "*", "*.jsonl"))
                   if window.file_may_hold(p))
    stats = Counter()
    per_session = []
    t0 = time.time()
    for m in mains:
        evs = extract(m, nudge, hooklib, stats, window)
        per_session.append(evs)
    dt = time.time() - t0

    def counted(x):
        return x[3] == "P" and (len(x) < 6 or x[5])

    with_prompt = [e for e in per_session if any(counted(x) for x in e)]
    print("nudge replay, read-only -- COUNTS ONLY")
    print("root: <projects dir>  window: last %d days (by event time)" % days)
    print("sessions scanned: %d   with >=1 prompt point: %d" % (len(mains), len(with_prompt)))
    print("prompt points: %d   paired tool calls: %d   errored: %d   denied: %s"
          % (sum(sum(1 for x in e if counted(x)) for e in per_session), stats["paired"],
             stats["errored"],
             ", ".join("%s=%d" % (k[7:], v) for k, v in sorted(stats.items())
                       if k.startswith("denied:")) or "0"))
    print("background shell calls (counted at their notification): launched %d; %s; "
          "never notified %d"
          % (stats["bg:launched"],
             ", ".join("%s %d" % (k[3:], v) for k, v in sorted(stats.items())
                       if k.startswith("bg:") and k not in ("bg:launched", "bg:never-notified"))
             or "none notified", stats["bg:never-notified"]))
    print("bytes read: %.1f MB in %.1f s; unparseable lines: %d; unreadable files: %d"
          % (stats["bytes"] / 1e6, dt, stats["bad_lines"], stats["unreadable_files"]))
    print()
    old_n = sum(1 for e in with_prompt if simulate(e, nudge, DEFAULT_FAIL)[0])
    print("OLD trigger (edits>=3 | memory write | 'git commit' substring; once per session):")
    print("  sessions that fire: %d / %d" % (old_n, len(with_prompt)))
    print()
    print("NEW trigger, edit threshold %d, piece threshold %d, failure threshold swept:"
          % (EDIT_THRESHOLD, PIECE_THRESHOLD))
    print("  %-6s %-14s %-8s %s" % ("fail>=", "sessions fire", "fires", "fires/session 0/1/2/3/4/5+"))
    default_hist = Counter()
    default_dist = Counter()
    both = old_only = new_only = default_later = 0
    for ft in FAIL_SWEEP:
        dist = Counter()
        n_fire = n_fires = 0
        for e in with_prompt:
            old_fired, fires, _p, later_n = simulate(e, nudge, ft)
            if ft == DEFAULT_FAIL:
                default_later += later_n
            dist[bucket(len(fires))] += 1
            n_fires += len(fires)
            if fires:
                n_fire += 1
            if ft == DEFAULT_FAIL:
                for f in fires:
                    for k in f:
                        default_hist[k] += 1
                if old_fired and fires:
                    both += 1
                elif old_fired:
                    old_only += 1
                elif fires:
                    new_only += 1
        if ft == DEFAULT_FAIL:
            default_dist = dist
        print("  %-6d %-14s %-8d %s" % (ft, "%d / %d" % (n_fire, len(with_prompt)), n_fires,
                                       "/".join(str(dist[b]) for b in ("0", "1", "2", "3", "4", "5+"))))
    print()
    print("NEW at the shipped defaults (edits>=%d, fail>=%d):" % (EDIT_THRESHOLD, DEFAULT_FAIL))
    print("  fires per session: %s" % ", ".join("%s:%d" % (b, default_dist[b])
                                               for b in ("0", "1", "2", "3", "4", "5+")))
    print("  overlap with OLD: both fire %d, OLD only %d, NEW only %d" % (both, old_only, new_only))
    print("  fires that started a LATER piece of work (the user's next request, landed "
          "first): %d" % default_later)
    print("  signal-key histogram (fires carrying the key):")
    for k, v in sorted(default_hist.items(), key=lambda kv: (-kv[1], kv[0])):
        print("    %-48s %d" % (k, v))
    if timing:
        print()
        print("hook scan cost, worst case (a FRESH state over the largest sessions):")
        sizes = []
        for m in mains:
            tot = 0
            for p in hooklib.session_transcripts(m):
                try:
                    tot += os.path.getsize(p)
                except OSError:
                    pass
            sizes.append((tot, m))
        for tot, m in sorted(sizes, reverse=True)[:3]:
            st = nudge._fresh_state()
            t1 = time.perf_counter()
            nudge.scan(st, hooklib.session_transcripts(m), hooklib, 1e9, PIECE_THRESHOLD)
            el = time.perf_counter() - t1
            st2_t = time.perf_counter()
            nudge.scan(st, hooklib.session_transcripts(m), hooklib, 1e9, PIECE_THRESHOLD)
            el2 = time.perf_counter() - st2_t
            print("  %7.1f MB  first prompt %.2f s  (%.0f MB/s)  next prompt %.3f s"
                  % (tot / 1e6, el, tot / 1e6 / el if el else 0, el2))
    return 0


# ------------------------------------------------------------------ selftest

def _w(path, objs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="") as fh:
        for o in objs:
            fh.write(json.dumps(o) + "\n")


def _call(tid, ts, name, inp, is_error=None, denial=None):
    block = {"type": "tool_result", "tool_use_id": tid, "content": "x"}
    if is_error is not None:
        block["is_error"] = is_error
    res = {"type": "user", "timestamp": ts + "1", "message": {"content": [block]}}
    if denial:
        res["toolDenialKind"] = denial
    return [{"type": "assistant", "timestamp": ts + "0",
             "message": {"content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}},
            res]


def _prompt(ts):
    return {"type": "user", "timestamp": ts, "message": {"content": "go"}}


def _bg(tid, ts, command, tur=True):
    """A background shell launch: its result is written at LAUNCH (is_error false)."""
    evs = _call(tid, ts, "Bash", {"command": command, "run_in_background": True}, False)
    if tur:
        evs[1]["toolUseResult"] = {"stdout": "", "stderr": "", "backgroundTaskId": "t" + tid}
    return evs


def _note(tid, ts, status):
    """A task-notification, through the queue-operation carrier."""
    return {"type": "queue-operation", "operation": "enqueue", "timestamp": ts,
            "content": "<task-notification>\n<task-id>t%s</task-id>\n<tool-use-id>%s"
                       "</tool-use-id>\n<status>%s</status>\n</task-notification>"
                       % (tid, tid, status)}


def selftest():
    passed = failed = 0

    def check(cond, label, extra=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            print("  PASS %s" % label)
        else:
            failed += 1
            print("  FAIL %s %s" % (label, extra))

    nudge, hooklib = load_nudge()
    root = tempfile.mkdtemp(prefix="nudge-replay-selftest-")
    try:
        proj = os.path.join(root, "proj")
        # session A: 3 FAILED edits, then an echo of "git commit" -- the OLD trigger fires,
        # the NEW one fires only the failure signal
        a = os.path.join(proj, "a.jsonl")
        evs = [_prompt("2026-09-01T00:00:00")]
        for i in range(3):
            evs += _call("a%d" % i, "2026-09-01T00:01:0%d" % i, "Edit", {"file_path": "C:/x.md"}, True)
        evs += _call("a9", "2026-09-01T00:02:0", "Bash", {"command": 'echo "git commit"'}, False)
        evs.append(_prompt("2026-09-01T00:03:00"))
        _w(a, evs)
        # session B: nothing in main; 3 failures in a WORKFLOW agent, then a real commit
        b = os.path.join(proj, "b.jsonl")
        _w(b, [_prompt("2026-09-02T00:00:00")])
        wf = os.path.join(proj, "b", "subagents", "workflows", "wf_1", "agent-z.jsonl")
        sub = []
        for i in range(3):
            sub += _call("b%d" % i, "2026-09-02T00:01:0%d" % i, "Bash", {"command": "pytest"}, True)
        _w(wf, sub)
        _w(os.path.join(proj, "b", "subagents", "workflows", "wf_1", "journal.jsonl"),
           _call("bj", "2026-09-02T00:01:5", "Bash", {"command": "git commit -m j -- x"}, False))
        _w(b, [_prompt("2026-09-02T00:02:00")]
           + _call("b9", "2026-09-02T00:03:0", "Bash", {"command": 'git -C "C:/a b" commit -m x -- y'}, False)
           + [_prompt("2026-09-02T00:04:00")])

        # session C: 3 background test runs in a WORKFLOW agent and 3 in main (all notified
        # FAILED in the MAIN transcript, as the harness does) and a background commit in
        # main (notified COMPLETED only after the second prompt)
        cpath = os.path.join(proj, "c.jsonl")
        cwf = os.path.join(proj, "c", "subagents", "workflows", "wf_1", "agent-w.jsonl")
        agent = []
        for i in range(3):
            agent += _bg("c%d" % i, "2026-09-03T00:01:0%d" % i, "pytest", tur=False)
        _w(cwf, agent)
        mine = []
        for i in (5, 6, 7):
            mine += _bg("c%d" % i, "2026-09-03T00:01:6%d" % i, "pytest")
        _w(cpath, [_prompt("2026-09-03T00:00:00")]
           + _bg("c9", "2026-09-03T00:01:5", "git commit -m bg -- x") + mine
           + [_note("c%d" % i, "2026-09-03T00:02:0%d" % i, "failed") for i in (0, 1, 2, 5, 6, 7)]
           + [_prompt("2026-09-03T00:03:00"), _note("c9", "2026-09-03T00:04:00", "completed"),
              _prompt("2026-09-03T00:05:00")])

        # session D: one piece of work over three prompts (3 edits; its commit; a memory
        # write), then the user's next request and 25 file edits (a second piece), then its
        # commit. The shipped piece rule fires twice; the per-key rule fired 3 times.
        dpath = os.path.join(proj, "d.jsonl")
        ev_d = [_prompt("2026-09-04T00:00:00")]
        for i in range(3):
            ev_d += _call("d%d" % i, "2026-09-04T00:01:0%d" % i, "Edit", {"file_path": "C:/x.md"})
        ev_d.append(_prompt("2026-09-04T00:02:00"))
        ev_d += _call("dc", "2026-09-04T00:03:0", "Bash", {"command": "git commit -m d -- x"}, False)
        ev_d.append(_prompt("2026-09-04T00:04:00"))
        ev_d += _call("dm", "2026-09-04T00:05:0", "Edit",
                      {"file_path": "C:\\Users\\u\\.claude\\projects\\p\\memory\\n.md"})
        ev_d.append(_prompt("2026-09-04T00:06:00"))
        user_prompt = _prompt("2026-09-04T00:07:00")
        user_prompt["origin"] = {"kind": "human"}
        ev_d.append(user_prompt)
        for i in range(25):
            ev_d += _call("e%02d" % i, "2026-09-04T00:08:%02d" % i, "Edit", {"file_path": "C:/y.md"})
        ev_d.append(_prompt("2026-09-04T00:09:00"))
        ev_d += _call("dc2", "2026-09-04T00:10:0", "Bash", {"command": "git commit -m e -- y"}, False)
        ev_d.append(_prompt("2026-09-04T00:11:00"))
        _w(dpath, ev_d)
        ed = extract(dpath, nudge, hooklib, Counter())
        _o, fires_d, _p, later_d = simulate(ed, nudge, 3)
        check(fires_d == [("edits",), ("edits",)] and later_d == 1,
              "NEW fires ONCE for one piece of work over three prompts, and again for the "
              "user's next request at the piece bar", "%s later=%d" % (fires_d, later_d))
        check(simulate(ed, nudge, 3, piece_threshold=26)[1] == [("edits",)],
              "...a later piece below the piece bar does not fire",
              str(simulate(ed, nudge, 3, piece_threshold=26)[1]))

        stats = Counter()
        ec = extract(cpath, nudge, hooklib, stats)
        check(simulate(ec, nudge, 3)[1] == [("fail:Bash",), ("commit",)],
              "NEW counts background calls at their notification: main's 3 failures at "
              "prompt 2, the commit only at prompt 3", str(simulate(ec, nudge, 3)[1]))
        check(simulate(ec, nudge, 4)[1] == [("commit",)],
              "the agent's 3 background failures (notified in MAIN) are not added to main's 3",
              str(simulate(ec, nudge, 4)[1]))
        check(stats["bg:launched"] == 7 and stats["bg:failed"] == 6 and stats["bg:completed"] == 1
              and stats["bg:never-notified"] == 0, "background launches and outcomes are counted",
              str(dict(stats)))

        stats = Counter()
        ea = extract(a, nudge, hooklib, stats)
        old_a, fires_a, prompts_a, _l = simulate(ea, nudge, 3)
        check(prompts_a == 2, "session A has 2 prompt points", str(prompts_a))
        check(old_a is True, "OLD fires on 3 FAILED edits + a quoted echo (the defect)")
        check(fires_a == [("fail:Edit",)], "NEW fires only fail:Edit for session A", str(fires_a))
        eb = extract(b, nudge, hooklib, stats)
        old_b, fires_b, _p, _l = simulate(eb, nudge, 3)
        check(old_b is False, "OLD is blind to workflow-agent failures and `git -C` commits")
        check(fires_b == [("commit",)],
              "NEW ignores the workflow agent's 3 failures (fail:<tool> is the main thread's "
              "own) and fires the `git -C` commit", str(fires_b))
        check(simulate(eb, nudge, 1)[1] == [("commit",)],
              "...even at failure threshold 1", str(simulate(eb, nudge, 1)[1]))
        check(simulate(ea, nudge, 5)[1] == [],
              "a higher failure threshold silences main's 3-failure signal (session A)",
              str(simulate(ea, nudge, 5)[1]))
        check(stats["errored"] == 6, "6 errored paired calls counted (journal ignored)",
              str(stats["errored"]))
        # the report path runs end to end and prints no command text
        import io
        buf = io.StringIO()
        real = sys.stdout
        sys.stdout = buf
        try:
            rc = report(root, 36500, timing=False)
        finally:
            sys.stdout = real
        text = buf.getvalue()
        check(rc == 0 and "sessions scanned: 4" in text and "landed first): 1" in text,
              "report runs over the fixture root and counts the later piece",
              text[:200])
        check("pytest" not in text and "C:/a b" not in text and "echo" not in text,
              "the report prints no command text")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("\n%d passed, %d failed" % (passed, failed))
    print("selftest: %s" % ("ALL GREEN" if not failed else "FAILURES"))
    return 1 if failed else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Replay the OLD and NEW reflection-nudge "
                                             "triggers over transcripts; counts only.")
    ap.add_argument("--root", default=os.path.join(os.path.expanduser("~"), ".claude", "projects"),
                    help="projects dir holding <slug>/<session>.jsonl (default ~/.claude/projects)")
    ap.add_argument("--days", type=int, default=30, help="window on each event's own time, in days (default 30)")
    ap.add_argument("--timing", action="store_true", help="also time the hook scan on the largest sessions")
    ap.add_argument("--selftest", action="store_true", help="run the built-in fixture checks")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    return report(a.root, a.days, a.timing)


if __name__ == "__main__":
    sys.exit(main())
