#!/usr/bin/env python
"""wrap-timing.py -- where does an update-context wrap's wall-clock time go?

Asked for 2026-09-28: the user reported wraps taking 15+ minutes each, one of them almost
30 minutes. This measures every wrap in THIS
machine's transcripts and splits its time by what the session was waiting on, so a fix
targets the step that actually costs the time rather than the one that looks expensive.

Read-only. Prints aggregates plus one row per wrap (tool descriptions of the longest
calls, never message text; none at all for sensitive transcripts: baseline-metrics.py's
is_sensitive, from the TRANSCRIPT_SENSITIVE_PROJECTS markers).

Usage:
  python wrap-timing.py                  # last 45 days
  python wrap-timing.py --days 14 --json <out.json>
  python wrap-timing.py --session <uuid>  # one session (a control)
  python wrap-timing.py --selftest
Windows: `python`, never bare `python3` (Store alias).

DEFINITIONS (the contract; change one and you have changed every figure)
------------------------------------------------------------------------
open     where baseline-metrics.py opens an update-context window (METRICS c): an
         assistant Skill tool_use for update-context, or a genuine-human
         /update-context command line. Imported from that file, never retyped (G#415).
         Opens less than 5 s apart are one wrap (the command line and its skill body).
turn     ends at a system stop_hook_summary record, or just before a genuine human
         message that arrives when no tool call is in flight. A human message typed
         while Claude was busy (delivered after a tool result) does NOT end the turn.
close    the end of the first turn of the wrap -- or, when that turn did not commit
         and one of the next two turns runs the wrap's commit (a Bash call running
         `git commit` whose command names "Session update"), the end of that turn.
         A wrap that never commits is measured over its first turn only.
elapsed  close - open.
active   elapsed minus every gap that ends at a genuine human message (the user's
         own thinking time between turns). This is how long the user waited.
event    a timestamped user, assistant or system line on the main thread. Attachment
         and queue-operation lines are bookkeeping written around an event: they never
         end a gap, and the only thing read from them is hook time (see span).
span     one hook's run: the durationMs on a main-thread hook_* attachment line, or on a
         hookInfos entry of a stop_hook_summary line, ending at that line's timestamp.
         Hooks run in parallel, so spans overlap; they are merged inside the window, so
         overlapping time counts once. An entry with no usable durationMs gives no span
         and is counted in the HOOKS line. Only durationMs is read, never a hook's
         command, name or output.
gap      the time between two consecutive events inside the window. The part of it
         inside a span is charged to hooks, unless the gap ends at a genuine human
         message: that gap stays whole, so hook lines can never move `active`. The rest
         is charged to what the session was waiting on when the gap ended:
           a tool result      -> that call's category (below)
           an assistant line  -> model (the model generating the next block)
           a task-notification-> bgwait (waiting on a background agent or command)
           a human message    -> human (excluded from active)
           stop_hook_summary  -> hooks;   compact boundary / summary -> compact
           anything else      -> other
         The gaps partition the window exactly: nothing is counted twice, and
         parallel tool calls are charged to whichever result closed each gap. A line
         carrying an older timestamp than the one before it (a compaction re-writes old
         lines) ends no gap and does not move the clock back.
category agent (Agent/Task), workflow, skill-load, read (Read/Grep/Glob),
         edit (Edit/Write/MultiEdit/NotebookEdit), mcp, other-tool, and for shell calls
         (non-sensitive only; first match wins): evidence, sync-skills, tests,
         bootstrap-install, ledger, reflect-lookup, wrap-scripts, git, bash-other.
         Sensitive shell calls are charged to `bash` unclassified, and sensitive wraps are
         measured over their first turn (their command text is never read).
epoch    `pre` / `post` the U2 policy commit c504450 ("the wrap builds one"),
         2026-09-23T19:33:50Z. A rate compared across a mid-series policy change is
         meaningless unless it is segmented at that change.
machine  transcripts are per-machine and do not travel: a wrap run on the other machine
         is absent here, and the header names this machine.
"""
import argparse
import datetime
import importlib.util
import json
import os
import socket
import statistics
import sys
import tempfile
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "baseline_metrics", os.path.join(HERE, "baseline-metrics.py"))
bm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bm)

POLICY_SHA = "c504450"
POLICY_TS = datetime.datetime(2026, 9, 23, 19, 33, 50, tzinfo=datetime.timezone.utc)
SAME_OPEN_S = 5
MAX_EXTRA_TURNS = 2
WRAP = "update-context"

SHELL_RULES = (  # (category, needles) -- first match wins
    ("evidence", ("session-evidence.sh",)),
    ("sync-skills", ("sync-skills.py",)),
    ("tests", ("--verify", "--test", "pytest", "validate.sh", "--selftest",
               "python tests/", "python tests\\", "mutations/")),
    ("bootstrap-install", ("bootstrap-laptop.sh", "--install-skills")),
    ("ledger", ("upgrade-ledger.py",)),
    ("reflect-lookup", ("capability-index.py", "docket_corpus.py", "file-inbox.py")),
    ("wrap-scripts", ("rotate-docket.py", "memory-hygiene.sh", "wrap-metrics.sh",
                      "rulings-line.sh", "rulings.py", "count-docket.py")),
    ("git", ("git ",)),
)
CATEGORIES = ("agent", "bgwait", "workflow", "tests", "model", "evidence", "sync-skills",
              "bootstrap-install", "ledger", "reflect-lookup", "wrap-scripts", "git",
              "bash-other", "bash", "edit", "read", "skill-load", "mcp", "other-tool",
              "hooks", "compact", "other")


def parse_ts(s):
    if not isinstance(s, str) or len(s) < 19:
        return None
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt


def project_of(slug):
    # CLAUDE_PROJECTS_PREFIX: the encoded projects-root prefix (for example "C--Users-me-code-").
    for head in tuple(h for h in (os.environ.get("CLAUDE_PROJECTS_PREFIX", ""), "C--") if h):
        if slug.startswith(head):
            return slug[len(head):]
    return slug


def classify_call(name, inp, sensitive):
    if name in ("Agent", "Task"):
        return "agent"
    if name == "Workflow":
        return "workflow"
    if name == "Skill":
        return "skill-load"
    if name in ("Read", "Grep", "Glob"):
        return "read"
    if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return "edit"
    if name in bm.SHELL_TOOLS:
        if sensitive:
            return "bash"
        cmd = (inp or {}).get("command") or ""
        for cat, needles in SHELL_RULES:
            if any(n in cmd for n in needles):
                return cat
        return "bash-other"
    if isinstance(name, str) and name.startswith("mcp__"):
        return "mcp"
    return "other-tool"


def call_label(name, inp, sensitive):
    """A short label for a call: its tool description, never message text."""
    if sensitive:
        return name
    inp = inp or {}
    d = inp.get("description") or inp.get("skill") or ""
    if not d and name in ("Read", "Edit", "Write"):
        d = os.path.basename(inp.get("file_path") or "")
    bg = " [bg]" if inp.get("run_in_background") is True else ""
    return ("%s: %s%s" % (name, d, bg))[:90]


def is_wrap_commit(inp):
    cmd = (inp or {}).get("command") or ""
    return "git commit" in cmd and "Session update" in cmd


def notification_tool_id(content):
    """The <tool-use-id> of a task-notification line. Structural: the content must START
    WITH the tag, and only str.find runs on it (the sensitive-safe anchor baseline-metrics
    uses for command lines)."""
    if not isinstance(content, str) or not content.startswith("<task-notification>"):
        return None
    i = content.find("<tool-use-id>", 0, 2000)
    if i < 0:
        return ""
    i += len("<tool-use-id>")
    j = content.find("</tool-use-id>", i, i + 200)
    return content[i:j].strip() if j > 0 else ""


EVENT_TYPES = ("user", "assistant", "system")


def hook_durations(o):
    """One entry per hook run this line records: seconds, or None with no usable duration.
    Reads type fields and durationMs only, never a hook's command, name or output, so a
    sensitive transcript stays structural. The hook_ prefix is required because a duration
    alone does not make a hook: goal_status attachments carry the goal's whole running
    time (measured: 86 minutes). hook_additional_context and hook_system_message carry
    none because they report a hook's output, not a run."""
    if o.get("type") == "attachment":
        a = o.get("attachment")
        if (not isinstance(a, dict) or "durationMs" not in a
                or not str(a.get("type")).startswith("hook_")):
            return []
        entries = [a]
    elif o.get("type") == "system" and o.get("subtype") == "stop_hook_summary":
        infos = o.get("hookInfos")
        entries = [h for h in infos if isinstance(h, dict)] if isinstance(infos, list) else []
    else:
        return []
    out = []
    for h in entries:
        ms = h.get("durationMs")
        out.append(ms / 1000.0 if type(ms) in (int, float) and ms >= 0 else None)
    return out


def load_records(path):
    """(events, hook_lines). events: timestamped main-thread EVENTS, in file order.
    Attachment lines (hook output, reminders, the queued-message marker) and
    queue-operation lines are bookkeeping the harness writes around an event, often in the
    same instant: counted as events they take the gap away from the event they belong to
    (measured: an 18-minute wait on a background build agent read as `other` because an
    enqueue line landed first). hook_lines: (timestamp, seconds or None), one per hook run,
    because dropping those lines outright charged a hook's time to whatever event came
    next (measured: a 500 s Stop hook whose gap ended at a meta line, which reads as `other`)."""
    out, hook_lines = [], []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("isSidechain"):
                continue
            ts = parse_ts(o.get("timestamp"))
            if ts is None:
                continue
            hook_lines.extend((ts, secs) for secs in hook_durations(o))
            if o.get("type") in EVENT_TYPES:
                out.append((ts, o))
    return out, hook_lines


def window_spans(hook_lines, t0, t1):
    """(merged spans inside [t0, t1], spans read, entries with no duration)."""
    spans, no_duration = [], 0
    for end, secs in hook_lines:
        if secs is None:
            no_duration += t0 <= end <= t1
            continue
        start = end - datetime.timedelta(seconds=secs)
        if start < t1 and end > t0:
            spans.append((max(start, t0), min(end, t1)))
    merged = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged, len(spans), no_duration


def covered_s(merged, a, b):
    """Seconds of the gap (a, b) inside the merged spans."""
    return sum((min(e, b) - max(s, a)).total_seconds() for s, e in merged if s < b and e > a)


def rec_kind(o, allow_text):
    """One of: result, assistant, human, notification, stop, compact,
    interrupt-or-meta, other."""
    t = o.get("type")
    content = (o.get("message") or {}).get("content")
    if t == "assistant":
        return "assistant"
    if t == "system":
        st = o.get("subtype")
        if st == "stop_hook_summary":
            return "stop"
        if st == "compact_boundary":
            return "compact"
        return "other"
    if t == "user":
        if o.get("isCompactSummary"):
            return "compact"
        if bm.has_tool_result(content):
            return "result"
        if notification_tool_id(content) is not None:
            return "notification"
        human, _ = bm.is_human(o, allow_text)
        return "human" if human else "interrupt-or-meta"
    return "other"


def wrap_opens(recs, sensitive):
    opens = []
    for idx, (ts, o) in enumerate(recs):
        t = o.get("type")
        content = (o.get("message") or {}).get("content")
        hit = False
        if t == "assistant" and isinstance(content, list):
            for b in content:
                if (isinstance(b, dict) and b.get("type") == "tool_use"
                        and b.get("name") == "Skill"
                        and bm.target_window((b.get("input") or {}).get("skill")) == WRAP):
                    hit = True
        elif t == "user":
            cmd = bm.command_line(content)
            if cmd and cmd[0] == "prompt" and bm.target_window(cmd[1]) == WRAP:
                hit = True
        if hit:
            if opens and (ts - recs[opens[-1]][0]).total_seconds() < SAME_OPEN_S:
                continue
            opens.append(idx)
    return opens


def via_of(recs, open_idx, sensitive):
    """`device-handoff` when that command or skill ran earlier in the same turn."""
    for ts, o in reversed(recs[max(0, open_idx - 400):open_idx]):
        t = o.get("type")
        content = (o.get("message") or {}).get("content")
        if t == "user":
            cmd = bm.command_line(content)
            if cmd and cmd[0] == "prompt":
                return "device-handoff" if cmd[1] == "device-handoff" else "slash"
            if rec_kind(o, not sensitive) == "human":
                break
        if t == "assistant" and isinstance(content, list):
            for b in content:
                if (isinstance(b, dict) and b.get("type") == "tool_use"
                        and b.get("name") == "Skill"
                        and (b.get("input") or {}).get("skill") == "device-handoff"):
                    return "device-handoff"
    o = recs[open_idx][1]
    return "slash" if o.get("type") == "user" else "skill-tool"


def measure_wrap(recs, hook_lines, open_idx, stop_idx, sensitive):
    """Walk from open_idx to (at most) stop_idx. Returns the wrap dict."""
    allow_text = not sensitive
    calls = {}              # tool_use_id -> (name, input, category, label)
    in_flight = set()
    last_meaningful = None
    turn_open = True        # the wrap's first turn is running at the open
    turn_ends = []          # index of the last record of each ended turn
    turn_starts = set()     # human messages that START a turn (user time before them)
    commit_turn = None      # the turn in which the wrap's commit ran
    turn_no = 0
    broke = False
    for idx in range(open_idx, stop_idx):
        ts, o = recs[idx]
        kind = rec_kind(o, allow_text)
        content = (o.get("message") or {}).get("content")
        if kind == "assistant" and isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    name, inp = b.get("name"), b.get("input") or {}
                    calls[b.get("id")] = (name, inp, classify_call(name, inp, sensitive),
                                          call_label(name, inp, sensitive))
                    in_flight.add(b.get("id"))
                    if (commit_turn is None and not sensitive and name in bm.SHELL_TOOLS
                            and is_wrap_commit(inp)):
                        commit_turn = turn_no
        elif kind == "result" and isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    in_flight.discard(b.get("tool_use_id"))
        ended = False
        if kind == "stop" and turn_open:
            turn_ends.append(idx)
            ended = True
        elif kind == "human" and idx > open_idx:
            if not turn_open:
                turn_starts.add(idx)                    # starts the next turn
            elif not in_flight and last_meaningful != "result":
                turn_ends.append(idx - 1)               # ends this turn, starts the next
                turn_starts.add(idx)
                ended = True
            # else: typed while Claude was busy, delivered mid-turn -- not a boundary
        if ended:
            turn_open = False
            if commit_turn is not None or turn_no >= MAX_EXTRA_TURNS:
                broke = True
                break
            turn_no += 1
        if kind in ("assistant", "notification") or idx in turn_starts:
            turn_open = True
        if kind in ("assistant", "result", "human", "notification", "stop"):
            last_meaningful = kind
    if not broke:
        turn_ends.append(stop_idx - 1)   # EOF or the next wrap's open: the last record

    # Close: the turn that ran the commit (within MAX_EXTRA_TURNS), else the first turn.
    if commit_turn is not None and commit_turn < len(turn_ends):
        close_idx, turns, close_reason = turn_ends[commit_turn], commit_turn + 1, "commit"
    else:
        close_idx, turns = turn_ends[0], 1
        close_reason = "eof" if (not broke and len(turn_ends) == 1) else "first-turn"

    # Partition the window [open_idx, close_idx] into gaps.
    by_cat = Counter()
    by_call = Counter()
    agents = []
    spans, n_spans, n_no_duration = window_spans(hook_lines, recs[open_idx][0], recs[close_idx][0])
    prev_ts = recs[open_idx][0]
    for i in range(open_idx + 1, close_idx + 1):
        ts, o = recs[i]
        gap_start, prev_ts = prev_ts, max(prev_ts, ts)   # an old timestamp moves no clock
        gap = (ts - gap_start).total_seconds()
        if gap <= 0:
            continue
        kind = rec_kind(o, allow_text)
        content = (o.get("message") or {}).get("content")
        if kind == "human" and i not in turn_starts:
            kind = "other"               # a message typed mid-turn: Claude was busy
        if kind != "human":              # the user's gap stays whole: `active` cannot move
            hook_s = covered_s(spans, gap_start, ts)
            by_cat["hooks"] += hook_s
            gap -= hook_s
        if kind == "result":
            tid = next((b.get("tool_use_id") for b in content
                        if isinstance(b, dict) and b.get("type") == "tool_result"), None)
            name, inp, cat, label = calls.get(tid, ("?", {}, "other-tool", "?"))
            by_cat[cat] += gap
            by_call[label] += gap
            if cat == "agent":
                agents.append({"label": label, "seconds": round(gap, 1),
                               "background": (inp or {}).get("run_in_background") is True,
                               "isolation": (inp or {}).get("isolation")})
        elif kind == "assistant":
            by_cat["model"] += gap
        elif kind == "notification":
            tid = notification_tool_id(content)
            label = calls.get(tid, (None, None, None, "background task"))[3]
            by_cat["bgwait"] += gap
            by_call["wait: " + (label or "background task")] += gap
        elif kind == "human":
            by_cat["human"] += gap
        elif kind == "stop":
            by_cat["hooks"] += gap
        elif kind == "compact":
            by_cat["compact"] += gap
        else:
            by_cat["other"] += gap
    elapsed = (recs[close_idx][0] - recs[open_idx][0]).total_seconds()
    active = elapsed - by_cat.get("human", 0.0)
    return {
        "open": recs[open_idx][0].isoformat(),
        "elapsed_s": round(elapsed, 1),
        "active_s": round(active, 1),
        "turns": turns,
        "close": close_reason,
        "by_category": {k: round(v, 1) for k, v in by_cat.items()},
        "top_calls": [(k, round(v, 1)) for k, v in by_call.most_common(4)],
        "agents": agents,
        "hook_spans": n_spans,
        "hook_no_duration": n_no_duration,
    }


def scan(root, days, until, session=None):
    start = until - datetime.timedelta(days=days)
    found, counts = bm.discover(root, start)
    wraps = []
    den = Counter(found=counts.get("found", 0), skipped_by_mtime=counts.get("skipped_by_mtime", 0))
    for path, kind, rel in found:
        if kind != "main":
            continue
        if session and not os.path.basename(path).startswith(session):
            continue
        den["main_scanned"] += 1
        sensitive = bm.is_sensitive(path)
        try:
            recs, hook_lines = load_records(path)
        except OSError:
            den["unreadable"] += 1
            continue
        opens = wrap_opens(recs, sensitive)
        for n, oi in enumerate(opens):
            if not (start <= recs[oi][0] < until):
                continue
            stop = opens[n + 1] if n + 1 < len(opens) else len(recs)
            w = measure_wrap(recs, hook_lines, oi, stop, sensitive)
            den["hook_spans"] += w["hook_spans"]
            den["hook_no_duration"] += w["hook_no_duration"]
            w["project"] = project_of(rel[0])
            w["session"] = os.path.basename(path)[:8]
            w["sensitive"] = sensitive
            w["via"] = via_of(recs, oi, sensitive)
            w["epoch"] = "post" if recs[oi][0] >= POLICY_TS else "pre"
            wraps.append(w)
            den["wraps"] += 1
            den["close_" + w["close"]] += 1
            den["sensitive_structural"] += int(sensitive)
    wraps.sort(key=lambda w: w["open"])
    return wraps, den


def pctl(xs, q):
    xs = sorted(xs)
    if not xs:
        return None
    k = max(0, min(len(xs) - 1, int(round(q * len(xs) + 0.5)) - 1))
    return xs[k]


def summarize(wraps):
    out = {}
    for epoch in ("pre", "post"):
        ws = [w for w in wraps if w["epoch"] == epoch]
        if not ws:
            out[epoch] = {"wraps": 0}
            continue
        act = [w["active_s"] for w in ws]
        tot = Counter()
        for w in ws:
            for k, v in w["by_category"].items():
                if k != "human":
                    tot[k] += v
        total = sum(tot.values()) or 1.0
        with_agent = [w for w in ws if w["by_category"].get("agent", 0) > 0]
        agent_s = [w["by_category"].get("agent", 0) for w in with_agent]
        out[epoch] = {
            "wraps": len(ws),
            "active_median_s": round(statistics.median(act), 1),
            "active_p90_s": round(pctl(act, 0.9), 1),
            "active_max_s": round(max(act), 1),
            "over_15min": sum(1 for a in act if a >= 900),
            "with_agent": len(with_agent),
            "agent_median_s": round(statistics.median(agent_s), 1) if agent_s else None,
            "share": {k: round(100.0 * v / total, 1) for k, v in tot.most_common()},
        }
    return out


def fmt_m(s):
    return "%5.1fm" % (s / 60.0)


def report(wraps, den, summ, root, days, until):
    w = print
    w("wrap-timing  machine=%s  root=%s  days=%d  until=%s" % (
        socket.gethostname(), root, days, until.strftime("%Y-%m-%dT%H:%M:%SZ")))
    w("DENOMINATOR  transcripts found %d (skipped by mtime %d) / main scanned %d / wraps %d"
      " (closed at commit %d, first turn only %d, eof %d) / sensitive structural-only %d"
      % (den["found"], den["skipped_by_mtime"], den["main_scanned"], den["wraps"],
         den["close_commit"], den["close_first-turn"], den["close_eof"],
         den["sensitive_structural"]))
    w("HOOKS  spans read %d / hook entries with no duration %d (their time stays with the"
      " event that ended the gap)" % (den["hook_spans"], den["hook_no_duration"]))
    w("")
    w("PER WRAP (oldest first; active = what the user waited; agent/bgwait/tests/model in s)")
    w("%-16s %-22s %-14s %7s %7s %6s %6s %6s %6s  %s" % (
        "opened (UTC)", "project", "via", "elapsed", "active", "agent", "bgwait", "tests",
        "model", "longest calls"))
    for x in wraps:
        c = x["by_category"]
        top = "; ".join("%s %ds" % (k, v) for k, v in x["top_calls"][:3])
        w("%-16s %-22s %-14s %7s %7s %6d %6d %6d %6d  %s" % (
            x["open"][:16], x["project"][:22], x["via"], fmt_m(x["elapsed_s"]),
            fmt_m(x["active_s"]), c.get("agent", 0), c.get("bgwait", 0), c.get("tests", 0),
            c.get("model", 0), top[:150]))
    w("")
    w("BY EPOCH (policy %s 'the wrap builds one', %s)" % (POLICY_SHA, POLICY_TS.isoformat()))
    for epoch in ("pre", "post"):
        s = summ[epoch]
        if not s["wraps"]:
            w("  %-4s wraps 0" % epoch)
            continue
        w("  %-4s wraps %d | active median %s p90 %s max %s | >=15 min: %d | with an agent call:"
          " %d (median %ss)" % (epoch, s["wraps"], fmt_m(s["active_median_s"]),
                                fmt_m(s["active_p90_s"]), fmt_m(s["active_max_s"]),
                                s["over_15min"], s["with_agent"], s["agent_median_s"]))
        w("       share of active time: " + ", ".join(
            "%s %.1f%%" % (k, v) for k, v in list(s["share"].items())[:9]))


# ---------------------------------------------------------------- selftest


def _line(ts, **kw):
    kw["timestamp"] = ts
    kw.setdefault("isSidechain", False)
    return json.dumps(kw)


def _t(base, s):
    return (base + datetime.timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _user_text(base, s, text):
    return _line(_t(base, s), type="user", origin={"kind": "human"},
                 message={"role": "user", "content": text})


def _tool_use(base, s, tid, name, inp):
    return _line(_t(base, s), type="assistant", message={"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": name, "input": inp}]})


def _result(base, s, tid, text="ok"):
    return _line(_t(base, s), type="user", message={"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": text}]})


def _say(base, s, text="done"):
    return _line(_t(base, s), type="assistant", message={"role": "assistant", "content": [
        {"type": "text", "text": text}]})


def _stop(base, s):
    return _line(_t(base, s), type="system", subtype="stop_hook_summary")


def _hook(base, s, ms, atype="hook_success", event="Stop", **extra):
    a = {"type": atype, "hookEvent": event, "hookName": event, "durationMs": ms}
    a.update(extra)
    return _line(_t(base, s), type="attachment", attachment=a)


def _stop_infos(base, s, infos):
    return _line(_t(base, s), type="system", subtype="stop_hook_summary", hookInfos=infos)


def _peer(base, s):
    """A message from another session: a user line, but neither a human nor a tool result."""
    return _line(_t(base, s), type="user", isMeta=True, origin={"kind": "peer"},
                 message={"role": "user", "content": "a message from another session"})


def _selftest_session(base, lines, project="C--work-Demo"):
    with tempfile.TemporaryDirectory(prefix="wrap-timing-") as root:
        d = os.path.join(root, project)
        os.makedirs(d)
        with open(os.path.join(d, "11111111-aaaa.jsonl"), "w", encoding="utf-8",
                  newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        return scan(root, 5, base + datetime.timedelta(days=1))


def selftest():
    base = datetime.datetime(2026, 9, 25, 12, 0, 0, tzinfo=datetime.timezone.utc)
    fails = []

    def check(cond, label):
        print(("PASS " if cond else "FAIL ") + label)
        if not cond:
            fails.append(label)

    CMD = "<command-message>update-context</command-message>\n<command-name>/update-context</command-name>"
    COMMIT = {"command": 'git add HANDOFF.md && git commit -m "Session update: x" -- HANDOFF.md',
              "description": "Commit the wrap"}

    # A: one-turn wrap with a foreground build agent and a message queued mid-turn.
    a = [
        _user_text(base, 0, "do the thing"),
        _say(base, 30), _stop(base, 31),
        _user_text(base, 100, CMD),
        _tool_use(base, 105, "t1", "Bash", {"command": "bash ~/.claude/skills/update-context/scripts/session-evidence.sh", "description": "Gather wrap evidence"}),
        _result(base, 110, "t1"),
        _tool_use(base, 120, "t2", "Agent", {"description": "Build the upgrade", "run_in_background": False, "prompt": "x"}),
        _result(base, 720, "t2"),
        _user_text(base, 721, "by the way this is slow"),   # typed mid-turn, after a result
        _tool_use(base, 725, "t3", "Bash", COMMIT),
        _result(base, 727, "t3"),
        _say(base, 740), _stop(base, 741),
        _user_text(base, 1000, "next task"),
        _say(base, 1010), _stop(base, 1011),
    ]
    wraps, den = _selftest_session(base, a)
    check(den["wraps"] == 1, "A: exactly one wrap found (the earlier turn is not a wrap)")
    x = wraps[0] if wraps else {}
    c = x.get("by_category", {})
    check(x.get("elapsed_s") == 641.0, "A: elapsed runs open->turn end (641 s), got %s" % x.get("elapsed_s"))
    check(x.get("active_s") == 641.0, "A: a message typed mid-turn neither ends the turn nor counts as human wait")
    check(c.get("agent") == 600.0, "A: the foreground agent is charged its 600 s, got %s" % c.get("agent"))
    check(c.get("evidence") == 5.0 and c.get("git") == 2.0, "A: evidence 5 s and git 2 s are classified")
    check(abs(sum(v for k, v in c.items()) - x.get("elapsed_s", -1)) < 0.01,
          "A: the gaps partition the window exactly")
    check(x.get("close") == "commit" and x.get("turns") == 1, "A: closed at the committing turn")
    check(x.get("via") == "slash", "A: via slash")

    # B: the wrap stops to ask, the user answers 300 s later, the commit lands in turn 2.
    b = [
        _user_text(base, 0, CMD),
        _tool_use(base, 5, "t1", "Bash", {"command": "git status --porcelain", "description": "status"}),
        _result(base, 7, "t1"),
        _say(base, 20, "Should I delete x?"), _stop(base, 21),
        _user_text(base, 321, "yes"),
        _tool_use(base, 330, "t2", "Bash", COMMIT),
        _result(base, 332, "t2"),
        _say(base, 340), _stop(base, 341),
        _user_text(base, 900, "unrelated"),
    ]
    wraps, den = _selftest_session(base, b)
    x = wraps[0] if wraps else {}
    check(x.get("turns") == 2 and x.get("close") == "commit", "B: the answered question continues the wrap into turn 2")
    check(x.get("elapsed_s") == 341.0, "B: elapsed includes the user's answer time (341 s)")
    check(x.get("active_s") == 41.0, "B: active excludes the 300 s the user took to answer, got %s" % x.get("active_s"))

    # C: no wrap at all -- text mentioning update-context must not open one (both directions).
    c_lines = [
        _user_text(base, 0, "should we run update-context now?"),
        _say(base, 10, "you could run /update-context later"), _stop(base, 11),
    ]
    wraps, den = _selftest_session(base, c_lines)
    check(den["wraps"] == 0, "C: a mention of update-context in prose opens no wrap")

    # D: the build agent runs in the background; the wrap ends its turn and waits for it.
    d = [
        _user_text(base, 0, CMD),
        _tool_use(base, 5, "t1", "Agent", {"description": "Build the upgrade", "run_in_background": True, "prompt": "x"}),
        _result(base, 6, "t1", "Async agent launched"),
        _say(base, 10, "waiting"),
        _line(_t(base, 10.5), type="attachment", attachment={"type": "hook_success"}),
        _stop(base, 11),
        # The harness enqueues the notification (bookkeeping lines) in the same instant
        # it delivers it; that bookkeeping must not take the wait away from bgwait.
        _line(_t(base, 500), type="queue-operation", operation="enqueue",
              content="<task-notification>\n<task-id>a1</task-id>"),
        _line(_t(base, 500), type="queue-operation", operation="dequeue"),
        _line(_t(base, 500), type="user", message={"role": "user", "content":
              "<task-notification>\n<task-id>a1</task-id>\n<tool-use-id>t1</tool-use-id>\n<status>completed</status>"}),
        _line(_t(base, 500.2), type="attachment", attachment={"type": "hook_additional_context"}),
        _tool_use(base, 505, "t2", "Bash", COMMIT),
        _result(base, 507, "t2"),
        _say(base, 510), _stop(base, 511),
    ]
    wraps, den = _selftest_session(base, d)
    x = wraps[0] if wraps else {}
    c = x.get("by_category", {})
    check(c.get("bgwait") == 489.0, "D: the wait for the background agent is charged to bgwait (489 s), got %s" % c.get("bgwait"))
    check(any(k.startswith("wait: Agent: Build the upgrade") for k, _ in x.get("top_calls", [])),
          "D: the wait is labelled with the agent that was launched")
    check(x.get("active_s") == 511.0 and x.get("turns") == 2, "D: waiting on a notification is not human time")

    # E: device-handoff invokes the wrap through the Skill tool.
    e = [
        _user_text(base, 0, "<command-message>device-handoff</command-message>\n<command-name>/device-handoff</command-name>"),
        _tool_use(base, 3, "t0", "Skill", {"skill": "update-context"}),
        _result(base, 4, "t0", "Launching skill"),
        _tool_use(base, 10, "t1", "Bash", COMMIT),
        _result(base, 12, "t1"),
        _say(base, 20), _stop(base, 21),
    ]
    wraps, den = _selftest_session(base, e)
    x = wraps[0] if wraps else {}
    check(den["wraps"] == 1 and x.get("via") == "device-handoff", "E: a Skill-tool open under /device-handoff is tagged device-handoff")

    # F-I: hook time. The fixture's 10->41 gap ends at a cross-session message, so with no
    # hook line inside it the whole 31 s is `other`. Everything else is fixed: model 17 s
    # (0->5, 7->10, 41->50), git 2 s (5->7), and 1 s of hooks in the 50->51 gap to the stop
    # record, which carries no hookInfos.
    def hook_gap(*inside):
        lines = [_user_text(base, 0, CMD), _tool_use(base, 5, "t1", "Bash", COMMIT),
                 _result(base, 7, "t1"), _say(base, 10)]
        lines.extend(inside)
        lines.extend([_peer(base, 41), _say(base, 50), _stop(base, 51)])
        wraps, den = _selftest_session(base, lines)
        return (wraps[0] if wraps else {}), den

    x, _ = hook_gap()
    c = x.get("by_category", {})
    check(c.get("other") == 31.0 and c.get("hooks") == 1.0,
          "F: control, with no hook line the gap stays other (31 s) and hooks is the 1 s stop gap, got %s/%s" % (c.get("other"), c.get("hooks")))

    x, _ = hook_gap(_hook(base, 40, 30000))      # ran over [10, 40]
    c = x.get("by_category", {})
    check(c.get("hooks") == 31.0, "F: a hook finishing before a cross-session message lands in hooks (31 s), got %s" % c.get("hooks"))
    check(c.get("other") == 1.0, "F: only the second that was not hook time stays in other, got %s" % c.get("other"))
    check(abs(sum(c.values()) - x.get("elapsed_s", -1)) < 0.01 and x.get("elapsed_s") == 51.0,
          "F: hook time is carved out of the gap, so the gaps still partition the window exactly")

    # Sum (45 s) and longest (20 s) both differ from the union (30 s).
    x, _ = hook_gap(_hook(base, 30, 20000), _hook(base, 40, 20000), _hook(base, 40, 5000))
    c = x.get("by_category", {})
    check(c.get("hooks") == 31.0, "G: overlapping hooks count once (union 30 s, plus the stop gap), got %s" % c.get("hooks"))
    check(c.get("other") == 1.0 and abs(sum(c.values()) - 51.0) < 0.01,
          "G: the window still adds up with overlapping hooks, got other %s" % c.get("other"))

    # H: stop_hook_summary.hookInfos reaches back over the 10->41 gap; an entry with no
    # duration gives no span. The record ends the wrap at 51, and its 25 s span is [26, 51].
    lines = [_user_text(base, 0, CMD), _tool_use(base, 5, "t1", "Bash", COMMIT),
             _result(base, 7, "t1"), _say(base, 10), _peer(base, 41),
             _stop_infos(base, 51, [{"command": "x", "durationMs": 25000}, {"command": "y"}])]
    wraps, den = _selftest_session(base, lines)
    x = wraps[0] if wraps else {}
    c = x.get("by_category", {})
    check(c.get("hooks") == 25.0 and c.get("other") == 16.0,
          "H: a hookInfos duration reaches back past the event before the stop record, got hooks %s other %s" % (c.get("hooks"), c.get("other")))
    check(den["hook_spans"] == 1 and den["hook_no_duration"] == 1,
          "H: the denominator counts spans and hook entries with no duration, got %s/%s" % (den["hook_spans"], den["hook_no_duration"]))

    # I: what is not a main-thread hook's running time stays out; other hook outcomes stay in.
    x, _ = hook_gap(_hook(base, 40, 30000, atype="goal_status", event=None))
    check(x.get("by_category", {}).get("hooks") == 1.0,
          "I: a duration on a non-hook attachment (goal_status) is not hook time")
    x, _ = hook_gap(_line(_t(base, 40), isSidechain=True, type="attachment", attachment={
        "type": "hook_success", "hookEvent": "Stop", "durationMs": 30000}))
    check(x.get("by_category", {}).get("hooks") == 1.0, "I: a subagent's hook line is not the main thread's time")
    x, den = hook_gap(_hook(base, 40, True), _hook(base, 40, -5000), _hook(base, 40, "30000"))
    check(x.get("by_category", {}).get("hooks") == 1.0 and den["hook_spans"] == 0 and den["hook_no_duration"] == 3,
          "I: a malformed duration gives no span and is counted, got %s/%s" % (den["hook_spans"], den["hook_no_duration"]))
    x, _ = hook_gap(_hook(base, 20, 10000, atype="hook_cancelled"),
                    _hook(base, 35, 5000, atype="hook_non_blocking_error"))
    check(x.get("by_category", {}).get("hooks") == 16.0,
          "I: a cancelled or failing hook spent its time too (15 s, plus the stop gap)")

    # J: the fix moves seconds between buckets and nothing else. The same wrap with and
    # without its hook lines: a hook inside the user's own gap stays theirs, and a hook
    # inside an agent's gap comes out of the agent, not out of the window.
    j_bare = [
        _user_text(base, 0, CMD),
        _tool_use(base, 5, "t1", "Agent", {"description": "Build", "prompt": "x"}),
        _result(base, 605, "t1"),
        _say(base, 610, "Should I?"), _stop(base, 641),
        _user_text(base, 941, "yes"),
        _tool_use(base, 950, "t2", "Bash", COMMIT),
        _result(base, 952, "t2"),
        _say(base, 960), _stop(base, 961),
    ]
    j_hooked = list(j_bare)
    j_hooked.insert(5, _hook(base, 900, 200000, event="UserPromptSubmit"))  # [700, 900], the user's gap
    j_hooked.insert(4, _hook(base, 640, 30000))                             # [610, 640], before the stop
    j_hooked.insert(2, _hook(base, 600, 100000, event="PostToolUse"))       # [500, 600], the agent's gap
    wraps, _ = _selftest_session(base, j_bare)
    bare = wraps[0] if wraps else {}
    wraps, _ = _selftest_session(base, j_hooked)
    x = wraps[0] if wraps else {}
    c = x.get("by_category", {})
    check(x.get("elapsed_s") == bare.get("elapsed_s") == 961.0,
          "J: hook lines do not change elapsed, got %s and %s" % (x.get("elapsed_s"), bare.get("elapsed_s")))
    check(x.get("active_s") == bare.get("active_s") == 661.0,
          "J: hook lines do not change active, got %s and %s" % (x.get("active_s"), bare.get("active_s")))
    check(c.get("human") == bare.get("by_category", {}).get("human") == 300.0,
          "J: a hook inside the user's gap stays human, got %s" % c.get("human"))
    agents = x.get("agents") or [{}]
    check(c.get("agent") == 500.0 and agents[0].get("seconds") == 500.0,
          "J: a hook inside a tool's gap comes out of that tool, got %s" % c.get("agent"))
    check(abs(sum(c.values()) - 961.0) < 0.01, "J: the gaps partition the window exactly with hooks present")

    # K: a sensitive transcript gets the hook seconds and none of the hook's text. The marker
    # is set for this case only, so the selftest needs no TRANSCRIPT_SENSITIVE_PROJECTS.
    token = "HOOKTEXTTOKEN"
    k = [_user_text(base, 0, CMD), _say(base, 10),
         _hook(base, 40, 30000, command=token, stdout=token, stderr=token, content=token),
         _peer(base, 41), _stop_infos(base, 42, [{"command": token, "durationMs": 1000}])]
    saved_markers = bm.SENSITIVE_MARKERS
    bm.SENSITIVE_MARKERS = ("SENSITIVEDEMO",)
    try:
        wraps, den = _selftest_session(base, k, project="C--work-SensitiveDemo")
    finally:
        bm.SENSITIVE_MARKERS = saved_markers
    x = wraps[0] if wraps else {}
    check(den["sensitive_structural"] == 1 and x.get("by_category", {}).get("hooks") == 31.0,
          "K: hook seconds count on a structural-only sensitive transcript, got %s" % x.get("by_category", {}).get("hooks"))
    check(token not in json.dumps(wraps), "K: no hook command or output reaches a wrap row")

    # L: a compaction re-writes an old line with its old timestamp. The clock does not go
    # back with it, or the time since then is counted a second time.
    l_lines = [
        _user_text(base, 0, CMD),
        _tool_use(base, 5, "t1", "Bash", COMMIT), _result(base, 7, "t1"),
        _say(base, 100),
        _line(_t(base, 101), type="system", subtype="compact_boundary"),
        _line(_t(base, 20), type="user", isCompactSummary=True,
              message={"role": "user", "content": "summary"}),
        _line(_t(base, 102), type="system", subtype="informational"),
        _say(base, 110), _stop(base, 111),
    ]
    wraps, _ = _selftest_session(base, l_lines)
    x = wraps[0] if wraps else {}
    c = x.get("by_category", {})
    check(x.get("elapsed_s") == 111.0 and abs(sum(c.values()) - 111.0) < 0.01 and c.get("other") == 1.0,
          "L: a line with an old timestamp does not count its time twice, buckets %s against elapsed %s" % (round(sum(c.values()), 1), x.get("elapsed_s")))

    print("%d failure(s)" % len(fails))
    return 1 if fails else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=45)
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--until", default=None, help="ISO time (UTC); default now")
    ap.add_argument("--session", default=None, help="restrict to one session id prefix")
    ap.add_argument("--json", default=None, help="also write the per-wrap rows and summary")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    until = (parse_ts(a.until) if a.until else
             datetime.datetime.now(datetime.timezone.utc))
    wraps, den = scan(a.root, a.days, until, a.session)
    summ = summarize(wraps)
    report(wraps, den, summ, a.root, a.days, until)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"machine": socket.gethostname(), "until": until.isoformat(),
                       "days": a.days, "denominator": dict(den), "summary": summ,
                       "wraps": wraps}, fh, indent=1)
    if den["wraps"] == 0:
        print("INVALID: no wraps found -- a zero here is a broken scan, not a fast wrap")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
