#!/usr/bin/env python
"""delegation-metrics.py -- how much main-session usage a delegate-by-default rule could move.

The measurement behind a delegate-by-default design (2026-11-15, in the source repo). Re-run it on the same
window definition after the design ships to compare like with like (G#361: a
re-measurement reproduces the original's quantity and estimator first).

Read-only. Aggregates only: it never prints or writes transcript text.

Usage:
  python delegation-metrics.py --days 14
  python delegation-metrics.py --days 14 --json <out.json>
  python delegation-metrics.py --days 14 --handoff-at 10 --handoff-above 200000

DEFINITIONS (shared with baseline-metrics.py, whose helpers this imports)
  period       [until - days, until) on each event's own timestamp (UTC).
  call         one API response, counted once with the LAST jsonl line's usage
               (dedup by message.id). Model "<synthetic>" is skipped. Across main
               transcripts too: a forked or resumed session copies earlier replies into
               its new file (same message id and timestamp), so a reply found in several
               main files is kept in the LAST of them, ordered by each file's latest event
               timestamp, then path (the copy whose session ran on). The other files drop
               it, with its tool calls, before any request is counted. (Until 2026-12-06
               each file kept its own copy: hundreds of replies, about 6% of two days' cost,
               counted twice; Codex 20261206-123816-8f2da9.) Helper transcripts the
               same way: a fork copies a helper's file under the same agent name, so a
               reply in several helper files is kept in the one whose last reply is
               latest, then path (about 1% of a fortnight's cost was such duplicates). A
               copy whose first reply was dropped has no first reply, so B (below)
               counts each helper's first reply once. (Until 2026-12-06 such a copy's
               first SURVIVING reply stood in: when both copies ran on after the fork,
               a grown context entered B; a Codex review reproduced an 8K start read as
               a 54K median.)
  prompt(c)    input + cache_creation + cache_read tokens of the call.
  weighted(c)  API-list equivalent USD, using the call's exact model and separate
               five-minute and one-hour cache writes. This is not the bill or the
               subscription meter. Unknown models are unpriced, not free.
               JSON fields ending in _w, and weighted, now hold USD subtotals;
               cost_unit and price_date identify the new units and price snapshot.
  sensitive    any path holding a TRANSCRIPT_SENSITIVE_PROJECTS marker (baseline-metrics'
               is_sensitive): only usage fields, tool names and the structural fields are
               read; no text is searched (baseline-metrics rule).
  main thread  a main transcript's lines that are not isSidechain.
  user message  a main-thread user line that is a genuine human message
               (baseline-metrics is_human, except that a turnOrigin other than
               "human" is never human), a queued human message, or a line whose
               turnOrigin is "sdk" (a started session's brief, or a message from the
               session that started it), or a host-sent line (turnOrigin
               "host_synthetic") when no request is open yet (a started session's
               brief can arrive that way). Task notifications, side-session events,
               peer messages and later host reminders are not user messages: the
               work they wake belongs to the request in force.
  request      the main-thread calls from one user message to the next.
  tool calls   tool_use blocks in a request's main-thread calls.
  work run     a request with >= --run-min (default 10) tool calls; else "short".
  big call     a main-thread call with prompt() > --big (default 250,000).
  helper       an Agent/Task subagent transcript or a Workflow agent transcript.
  started session  a main transcript whose first user message is sdk- or host-sent.
  result size  chars of the task-notification that carried a helper's report (linked
               by tool-use id, else by its agent id), else of a non-stub tool_result,
               x 0.331 tokens/char. Sensitive results are not read.

COUNTERFACTUAL (an estimate, printed with its inputs)
  The hand-off point H of a request (--handoff-at N, --handoff-above T):
    N = 0     the request's first call: the whole work run moves (the 2026-11-15 design's
              quantity, and the default);
    N >= 1    the reply that makes the request's Nth tool call, or its 2Nth, 3Nth, ...,
              whichever first comes at a prompt above T: what a check acting at every Nth
              tool call could do. That reply is paid in place; the calls AFTER it move.
              A request with no such reply is not handed off.
    compute()'s handoff_points (a dict: main transcript path -> message ids) replaces
    the finder: the first listed reply of a request is its hand-off point, as N >= 1.
    For N >= 1 and handoff_points the reply is chosen from the WHOLE request (all its
    kept calls; the Nth tool call counts from its first call), C0 is read from it even
    before the window, and only the in-window calls after it move and are priced; a
    reply after the window's end hands nothing off in it. (Until 2026-12-06 the count
    started at the window: 9 tool calls before it and 11 inside made --handoff-at 10
    pick the request's 19th call, and a listed reply before the window was never found.)
    N = 0 still starts at the request's first IN-WINDOW call, C0 included.
  For a handed-off run R with prompt C0 at H and moved calls i = 1..n:
    rate(i)   = prompt dollars of call i / prompt(i)   (keeps cache hits and misses)
    in-run saving moving R to a unit that starts at B tokens
              = sum_i (min(prompt(i), C0) - B, never below 0) * rate(i)
                - the unit's first five-minute cache write.
              The unit re-reads its own growth, so call i saves the context it does not
              carry, C0 - B; capped at the call's own context, a call after a compaction
              (prompt below C0) saves only prompt(i) - B. (Until 2026-12-06 every call
              saved C0 - B, so a run that compacted part way could save more than it cost:
              one run saved more than half again its own cost; Codex 20261206-123816-8f2da9.)
    carried saving: R left (C_next - C0) tokens in the main context; delegated, it
              would leave RETURN tokens. Every later main call j in the session, until
              a compaction, re-reads the difference: sum_j D * rate(j), with the total
              removed never taking a call below the session's first-call prompt.
    main-side overhead per delegation: OVERHEAD_CALLS main calls at C0 (brief, check)
              + BRIEF_OUT output tokens + RETURN tokens written to cache.
  B is the measured median first request of lean-builder/lean-reader helpers (lean)
  or of started sessions (full sub-session). New writes assume five minutes and the
  request's first model. Savings hold observed per-call prompt rates fixed, even
  across a price-tier boundary. Requests containing unpriced calls have no estimate.
"""
import argparse
import datetime
import importlib.util
import json
import os
import statistics
import sys
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.append(HERE)
import usage_prices as prices  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "baseline_metrics", os.path.join(HERE, "baseline-metrics.py"))
bm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bm)

TOK_PER_CHAR = 0.331     # measured tokens/byte for the source setup's markdown
OVERHEAD_CALLS = 3       # brief call + two check calls on the main thread
BRIEF_OUT = 2000         # output tokens to write a brief
AGENT_TOOLS = ("Agent", "Task")
START_TOOLS = ("mcp__ccd_session__start_session", "mcp__ccd_session__hand_off_to_session")
LEAN_TYPES = ("lean-builder", "lean-reader")
COMMAND_KINDS = {
    "analyze-context": "briefing", "device-sync": "briefing", "analyze-handoff": "briefing",
    "update-context": "wrap", "device-handoff": "wrap",
}


def project_of(slug):
    base = slug.split("--claude-worktrees-")[0]
    # CLAUDE_PROJECTS_PREFIX: the encoded projects-root prefix trimmed from a folder name.
    name = base.replace(os.environ.get("CLAUDE_PROJECTS_PREFIX", ""), "")
    for m in bm.SENSITIVE_MARKERS:  # a sensitive project shows as its marker only
        if m in name.upper():
            return m
    return name or slug


def _text_len(content):
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        n = 0
        for b in content:
            if isinstance(b, dict):
                if isinstance(b.get("text"), str):
                    n += len(b["text"])
                elif isinstance(b.get("content"), (str, list)):
                    n += _text_len(b["content"])
        return n
    return 0


def _tag(txt, name):
    i = txt.find("<%s>" % name)
    if i < 0:
        return None
    j = txt.find("</%s>" % name, i)
    return txt[i + len(name) + 2:j].strip() if j > i else None


def _add_notif(notif, txt):
    """Record a task-notification's size under its tool-use id and its task id (an
    Agent helper's task id is its agent id; older notifications carry only that)."""
    if not txt.lstrip().startswith("<task-notification"):
        return
    for key in (("tool:", _tag(txt, "tool-use-id")), ("task:", _tag(txt, "task-id"))):
        if key[1]:
            notif[key[0] + key[1]] = notif.get(key[0] + key[1], 0) + len(txt)


def user_msg_kind(o, sensitive):
    """None, or the kind of user message this main-thread line is."""
    t = o.get("type")
    if t == "attachment":
        return "queued" if bm.is_queued_human(o) else None
    if t != "user" or o.get("isSidechain"):
        return None
    to = o.get("turnOrigin")
    content = (o.get("message") or {}).get("content")
    if to == "sdk":
        return "sdk" if not bm.has_tool_result(content) and not o.get("isMeta") else None
    if to == "host_synthetic":
        ok = not bm.has_tool_result(content) and not o.get("isMeta")
        return "host-first" if ok else None
    if to is not None and to != "human":
        return None
    human, _ = bm.is_human(o, allow_text=not sensitive)
    if not human and to == "human" and not o.get("isMeta") and not bm.has_tool_result(content):
        cmd = bm.command_line(content)
        human = not (cmd and cmd[0] == "builtin")
    if not human:
        return None
    name = bm.command_name(content)
    if name:
        base = name.split(":")[-1]
        return "cmd:" + COMMAND_KINDS.get(base, "other")
    return "human"


def scan_main(path, start_k, end_k):
    sensitive = bm.is_sensitive(path)
    calls = {}          # mid -> dict
    order = []
    reqs = []           # list of dicts
    cur = None
    compactions = []    # index into order at which a compaction happened
    first_user_msg = None
    last_ts = None      # the latest reply's timestamp: orders copies across files
    agent_uses = {}     # tool_use_id -> (subagent_type, request index, time), by finish_main
    returns = {}        # tool_use_id -> chars returned (sync result)
    notif = {}          # tool_use_id -> chars of task-notification (async)
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return None
    with fh:
        for line in fh:
            if ('"assistant"' not in line and '"user"' not in line
                    and '"queued_command"' not in line):
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("isSidechain"):
                continue
            t = o.get("type")
            k = user_msg_kind(o, sensitive)
            if k == "host-first":
                # host messages do not start requests, except a session's first message:
                # a started session's brief can arrive that way
                k = "sdk" if cur is None else None
            if k:
                if first_user_msg is None:
                    first_user_msg = k
                cur = {"kind": k, "calls": [], "tools": 0, "agent": 0, "start": 0,
                       "workflow": 0, "ts": bm.ts_key(o.get("timestamp"))}
                reqs.append(cur)
                continue
            if t == "attachment":
                # a background helper's result arrives as a queued task-notification
                a = o.get("attachment")
                if (not sensitive and isinstance(a, dict) and a.get("type") == "queued_command"
                        and a.get("commandMode") == "task-notification"
                        and isinstance(a.get("prompt"), str)):
                    _add_notif(notif, a["prompt"])
                continue
            if t == "user":
                if o.get("isCompactSummary"):
                    compactions.append(len(order))
                content = (o.get("message") or {}).get("content")
                if isinstance(content, list):
                    for b in content:
                        if (isinstance(b, dict) and b.get("type") == "tool_result"
                                and b.get("tool_use_id") in agent_uses):
                            c = b.get("content")
                            stub = (not sensitive and "Async agent launched"
                                    in (c if isinstance(c, str) else str(c))[:400])
                            returns[b["tool_use_id"]] = (_text_len(c), stub)
                if (not sensitive and o.get("turnOrigin") == "task_notification"):
                    _add_notif(notif, bm._content_text(content))
                continue
            if t != "assistant":
                continue
            msg = o.get("message") or {}
            u = msg.get("usage")
            if not isinstance(u, dict) or msg.get("model") == "<synthetic>":
                continue
            # A reply with no id is its own call, never the same call as another file's.
            mid = msg.get("id") or ("_anon:%s:%d" % (path, len(order)))
            tk = bm.ts_key(o.get("timestamp"))
            if tk and (last_ts is None or tk > last_ts):
                last_ts = tk
            rec = calls.get(mid)
            if rec is None:
                rec = {"ts": tk, "u": u, "tools": 0, "tl": [], "req": len(reqs) - 1}
                calls[mid] = rec
                order.append(mid)
                if cur is not None:
                    cur["calls"].append(mid)
            else:
                rec["u"] = u
            rec["model"] = prices.model_id(msg.get("model"))
            rec["d"] = prices.measure(rec["model"], u)
            content = msg.get("content")
            if isinstance(content, list):
                for b in content:
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    # (name, tool-use id, subagent type, time): finish_main() counts the
                    # request's tools, hand-outs and starts from the calls a file keeps.
                    rec["tl"].append((b.get("name"), b.get("id"),
                                      inp.get("subagent_type") or "general-purpose", tk))
                    if b.get("name") in AGENT_TOOLS:
                        agent_uses[b.get("id")] = None   # its tool_result is a helper's return
    return finish_main({"path": path, "sensitive": sensitive, "calls": calls, "order": order,
                        "reqs": reqs, "compactions": compactions, "first_user_msg": first_user_msg,
                        "agent_uses": agent_uses, "returns": returns, "notif": notif,
                        "starts": Counter(), "last_ts": last_ts}, set(order))


def finish_main(res, keep):
    """res with only the calls in keep (message ids): its order, each request's calls and
    tool counts (tools, hand-outs to Agent/Task, session starts, workflows), its Agent uses
    and starts, and its compactions moved to the kept calls' positions. scan_main() calls it
    with every call; compute() again with the calls this file owns once copies across
    files are dropped. res["base"], the session's first-call prompt, is set the first time
    only (a fork's copies are still where its session began)."""
    calls = res["calls"]
    if "base" not in res and res["order"]:
        res["base"] = prices.prompt_tokens(calls[res["order"][0]]["u"])
    kept_before = []
    n = 0
    for mid in res["order"]:
        kept_before.append(n)
        n += mid in keep
    res["compactions"] = [kept_before[k] if k < len(kept_before) else n
                          for k in res["compactions"]]
    res["order"] = [m for m in res["order"] if m in keep]
    res["calls"] = {m: calls[m] for m in res["order"]}
    uses = {}
    starts = Counter()
    for ri, r in enumerate(res["reqs"]):
        r["calls"] = [m for m in r["calls"] if m in keep]
        r["tools"] = r["agent"] = r["start"] = r["workflow"] = 0
        for m in r["calls"]:
            for name, tid, atype, tk in calls[m]["tl"]:
                r["tools"] += 1
                if name in AGENT_TOOLS:
                    r["agent"] += 1
                elif name in START_TOOLS:
                    r["start"] += 1
                elif name == "Workflow":
                    r["workflow"] += 1
    for m in res["order"]:
        rec = calls[m]
        rec["tools"] = len(rec["tl"])
        for name, tid, atype, tk in rec["tl"]:
            if name in AGENT_TOOLS:
                uses[tid] = (atype, rec["req"], tk)
            elif name in START_TOOLS:
                starts[name.rsplit("__", 1)[-1]] += 1
    res["agent_uses"] = uses
    res["starts"] = starts
    return res


def scan_helper(path, start_k, end_k):
    calls = {}
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return None
    first = None
    with fh:
        for line in fh:
            if '"assistant"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("type") != "assistant":
                continue
            msg = o.get("message") or {}
            u = msg.get("usage")
            if not isinstance(u, dict) or msg.get("model") == "<synthetic>":
                continue
            mid = msg.get("id") or ("_anon%d" % len(calls))
            if mid not in calls:
                calls[mid] = [bm.ts_key(o.get("timestamp")), u, prices.model_id(msg.get("model"))]
                if first is None:
                    first = mid
            else:
                calls[mid][1] = u
                calls[mid][2] = prices.model_id(msg.get("model"))
    return {"calls": calls, "first": first}


def in_period(tk, start_k, end_k):
    return tk is not None and start_k <= tk < end_k


def pct(a, b):
    return "%.1f%%" % (100.0 * a / b) if b else "n/a"


def M(x):
    return "%.1fM" % (x / 1e6)


def K(x):
    return ("%.1fK" if abs(x) < 10000 else "%.0fK") % (x / 1e3)


def med(xs):
    return statistics.median(xs) if xs else 0


def handoff_index(rc, calls, handoff_at, handoff_above):
    """The index in rc, the request's kept calls from its first (compute() passes all of
    them, not only the window's), of the reply that makes the request's Nth (2Nth, 3Nth,
    ...) tool call at a prompt above handoff_above, or None (module docstring,
    COUNTERFACTUAL). Every tool call counts; a reply that makes several is the hand-off
    point when one of them is."""
    seen = 0
    for i, m in enumerate(rc):
        p = prices.prompt_tokens(calls[m]["u"])
        for _ in calls[m]["tl"]:
            seen += 1
            if seen % handoff_at == 0 and p > handoff_above:
                return i
    return None


def drop_copies(mains):
    """Keep each reply in the last main file holding it (module docstring, "call"); the
    mains that still hold a call, and the copies dropped as (message id, file) pairs."""
    mains.sort(key=lambda r: (r.get("last_ts") or "", r["path"]))
    owner = {}
    for i, res in enumerate(mains):
        for mid in res["order"]:
            owner[mid] = i
    dropped = []
    kept = []
    for i, res in enumerate(mains):
        keep = {m for m in res["order"] if owner[m] == i}
        if len(keep) != len(res["order"]):
            dropped += [(m, res) for m in res["order"] if m not in keep]
            finish_main(res, keep)
        if res["order"]:
            kept.append(res)
    return kept, dropped


def drop_helper_copies(scanned):
    """A helper's file copied into a fork's session holds the same replies under the same
    ids: keep each reply in the copy whose last reply is latest (then by path), as
    drop_copies does for main files, and drop it from the others. A copy whose first reply
    was dropped has no first reply (res["first"] None), so H0 counts each helper's first
    reply once. Returns how many copies were dropped."""
    def last(item):
        ts = [c[0] for c in item[3]["calls"].values() if c[0]]
        return (max(ts) if ts else "", item[0])
    order = sorted(range(len(scanned)), key=lambda i: last(scanned[i]))
    owner = {}
    for i in order:
        for mid in scanned[i][3]["calls"]:
            if not mid.startswith("_anon"):
                owner[mid] = i
    dropped = 0
    for i, (_, _, _, res) in enumerate(scanned):
        gone = [m for m in res["calls"] if m in owner and owner[m] != i]
        for m in gone:
            del res["calls"][m]
        dropped += len(gone)
        if res["first"] not in res["calls"]:
            # The helper's first reply is counted in the copy that kept it. A later reply
            # here is no start: standing in, it would put a grown context into H0.
            res["first"] = None
    return dropped


def compute(root, days, until, run_min, big, handoff_at=0, handoff_above=0,
            handoff_points=None):
    end = until
    start = end - datetime.timedelta(days=days)
    start_k = start.strftime("%Y-%m-%dT%H:%M:%S")
    end_k = end.strftime("%Y-%m-%dT%H:%M:%S")
    found, counts = bm.discover(root, start)

    tot = defaultdict(lambda: Counter())     # project -> counters
    buckets = defaultdict(lambda: Counter())  # (bucket) -> counters
    kinds = Counter()
    helper_rows = []
    started = []
    mains = []
    helper_by_tool = {}
    sessions_peak = []
    peaks = []
    models = defaultdict(Counter)
    unpriced_runs = 0

    # helpers first (needed for H0 / return linkage)
    scanned = []
    for path, kind, rel in found:
        if kind == "main":
            continue
        res = scan_helper(path, start_k, end_k)
        if res:
            scanned.append((path, kind, rel, res))
    n_helper_copies = drop_helper_copies(scanned)
    for path, kind, rel, res in scanned:
        if not res["calls"]:
            continue
        meta = bm.read_meta(path)
        proj = project_of(rel[0])
        atype = meta.get("agentType") or ("workflow-subagent" if kind == "workflow" else "unknown")
        s_prompt = s_w = 0.0
        n = 0
        for mid, (tk, u, model) in res["calls"].items():
            if not in_period(tk, start_k, end_k):
                continue
            n += 1
            s_prompt += prices.prompt_tokens(u) + (u.get("output_tokens") or 0)
            d = prices.measure(model, u)
            s_w += d["usd"]
            models[model].update(d)
            tot[proj]["priced"] += d["priced"]
            tot[proj]["unpriced"] += d["unpriced"]
        if n == 0:
            continue
        fp = prices.prompt_tokens(res["calls"][res["first"]][1]) if res["first"] else None
        row = {"project": proj, "kind": kind, "type": atype, "calls": n, "tokens": s_prompt,
               "weighted": s_w, "first": fp, "tool_use_id": meta.get("toolUseId"),
               "agent_id": os.path.basename(path)[len("agent-"):-len(".jsonl")],
               "sensitive": bm.is_sensitive(path)}
        helper_rows.append(row)
        tot[proj]["helper_tokens"] += s_prompt
        tot[proj]["helper_w"] += s_w
        if row["tool_use_id"]:
            helper_by_tool[row["tool_use_id"]] = row

    for path, kind, rel in found:
        if kind != "main":
            continue
        res = scan_main(path, start_k, end_k)
        if not res or not res["order"]:
            continue
        res["project"] = project_of(rel[0])
        mains.append(res)
    mains, dropped = drop_copies(mains)
    # A dropped copy is gone from its file's calls: price it from the copy that was kept.
    owner_calls = {}
    for res in mains:
        owner_calls.update(res["calls"])
    copies_usd = sum(owner_calls[m]["d"]["usd"] for m, _ in dropped
                     if m in owner_calls and in_period(owner_calls[m]["ts"], start_k, end_k))
    n_copies = sum(1 for m, _ in dropped
                   if m in owner_calls and in_period(owner_calls[m]["ts"], start_k, end_k))
    handoff_mode = handoff_points is not None or handoff_at > 0

    lean_firsts = [r["first"] for r in helper_rows
                   if r["type"] in LEAN_TYPES and r["first"]]
    started_firsts = []
    for res in mains:
        res["active"] = any(in_period(c["ts"], start_k, end_k) for c in res["calls"].values())
        if res["first_user_msg"] == "sdk" and res["active"]:
            fm = res["order"][0]
            started_firsts.append(prices.prompt_tokens(res["calls"][fm]["u"]))
    H0 = med(lean_firsts) or 8000
    S0 = med(started_firsts) or 170000

    # returns: chars of the result each linked helper put back into the main thread
    ret_tokens = []
    unlinked = 0
    for res in mains:
        if res["sensitive"]:
            continue
        for tid, (atype, ri, tk) in res["agent_uses"].items():
            if not in_period(tk, start_k, end_k):
                continue
            row = helper_by_tool.get(tid)
            chars = res["notif"].get("tool:" + tid)
            if chars is None and row is not None:
                chars = res["notif"].get("task:" + row["agent_id"])
            if chars is None and tid in res["returns"] and not res["returns"][tid][1]:
                chars = res["returns"][tid][0]
            if chars is None:
                unlinked += 1
                continue
            if row is not None:
                row["return_tokens"] = chars * TOK_PER_CHAR
            ret_tokens.append(chars * TOK_PER_CHAR)
    RETURN = med(ret_tokens) or 3000

    run_rows = []
    for res in mains:
        proj = res["project"]
        calls, order = res["calls"], res["order"]
        is_started = res["first_user_msg"] == "sdk"
        if is_started and res["active"]:
            sw = sum(c["d"]["usd"] for c in calls.values() if in_period(c["ts"], start_k, end_k))
            started.append({"project": proj, "weighted": sw, "calls": len(order),
                            "first": prices.prompt_tokens(calls[order[0]]["u"]),
                            "peak": max(prices.prompt_tokens(c["u"]) for c in calls.values())})
        for name, n in res["starts"].items():
            tot[proj]["n_" + name] += n
        for tid, (atype, ri, tk) in res["agent_uses"].items():
            if in_period(tk, start_k, end_k):
                tot[proj]["n_agent"] += 1
                tot[proj]["n_agent_lean" if atype in LEAN_TYPES else "n_agent_other"] += 1
        peak = 0
        for mid in order:
            c = calls[mid]
            if not in_period(c["ts"], start_k, end_k):
                continue
            u = c["u"]
            p = prices.prompt_tokens(u)
            peak = max(peak, p)
            d = c["d"]
            w = d["usd"]
            models[c["model"]].update(d)
            tot[proj]["priced"] += d["priced"]
            tot[proj]["unpriced"] += d["unpriced"]
            tk_all = p + (u.get("output_tokens") or 0)
            tot[proj]["main_tokens"] += tk_all
            tot[proj]["main_w"] += w
            tot[proj]["main_calls"] += 1
            if p > big:
                tot[proj]["big_tokens"] += tk_all
                tot[proj]["big_w"] += w
                tot[proj]["big_calls"] += 1
                tot[proj]["big_cw"] += d["cw_usd"]
        if peak:
            sessions_peak.append((proj, peak, is_started))

        # requests: classify, bucket, counterfactual
        reqs = res["reqs"]
        base = res["base"]          # the session's first call, before copies were dropped
        comp_at = set(res["compactions"])
        pos = {mid: i for i, mid in enumerate(order)}
        req_of_call = {}
        for ri, r in enumerate(reqs):
            for mid in r["calls"]:
                req_of_call[mid] = ri
        removed = 0.0
        prev_p = None
        estimated_calls = set()
        for ri, r in enumerate(reqs):
            rc = [m for m in r["calls"] if in_period(calls[m]["ts"], start_k, end_k)]
            if not rc:
                continue
            n_t = r["tools"]
            if n_t >= 50:
                b = "50+"
            elif n_t >= 20:
                b = "20-49"
            elif n_t >= run_min:
                b = "%d-19" % run_min
            elif n_t >= 5:
                b = "5-%d" % (run_min - 1)
            else:
                b = "0-4"
            work = n_t >= run_min
            r_w = sum(calls[m]["d"]["usd"] for m in rc)
            r_big_w = sum(calls[m]["d"]["usd"] for m in rc
                          if prices.prompt_tokens(calls[m]["u"]) > big)
            buckets[b]["requests"] += 1
            buckets[b]["w"] += r_w
            buckets[b]["big_w"] += r_big_w
            buckets[b]["calls"] += len(rc)
            kname = r["kind"] if r["kind"].startswith("cmd:") else (
                "started-brief" if r["kind"] == "sdk" else "user")
            kinds[(kname, "work" if work else "short", "w")] += r_w
            kinds[(kname, "work" if work else "short", "big_w")] += r_big_w
            kinds[(kname, "work" if work else "short", "n")] += 1
            tot[proj]["work_big_w" if work else "short_big_w"] += r_big_w
            tot[proj]["work_w" if work else "short_w"] += r_w
            if n_t == 0:
                continue
            if any(calls[m]["d"]["unpriced"] for m in rc):
                unpriced_runs += 1
                continue
            # The hand-off point (module docstring, COUNTERFACTUAL): the whole run from its
            # first call, or the calls after the reply a check could act at.
            if not handoff_mode:
                h, hm, moved, deleg = 0, rc[0], rc, work
            else:
                # The check sees the whole request, wherever the window starts: its Nth
                # tool call counts from the request's first call, and a listed reply before
                # the window is still found. Only the in-window calls after it move.
                seq = r["calls"]
                if handoff_points is not None:
                    pts = handoff_points.get(res["path"], ())
                    h = next((i for i, m in enumerate(seq) if m in pts), None)
                else:
                    h = handoff_index(seq, calls, handoff_at, handoff_above)
                if h is None:
                    continue                # never asked: nothing moves, nothing is paid
                hm = seq[h]
                in_window = set(rc)
                moved, deleg = [m for m in seq[h + 1:] if m in in_window], True
                if not moved and hm not in in_window:
                    continue                # asked after the window: nothing in it moves
                if calls[hm]["d"]["unpriced"]:
                    unpriced_runs += 1      # C0's reply, before the window, has no price
                    continue
            if deleg:
                estimated_calls.update(moved)
            c0 = prices.prompt_tokens(calls[hm]["u"])
            nxt = None
            last_i = pos[rc[-1]]
            for j in range(last_i + 1, len(order)):
                if order[j] not in rc:
                    nxt = order[j]
                    break
            in_lean = in_full = 0.0
            for m in moved:
                u = calls[m]["u"]
                p = prices.prompt_tokens(u)
                rate = calls[m]["d"]["prompt_usd"] / p if p else 0.0
                # The unit re-reads its own growth: a call saves the context it does not
                # carry, capped at the call's own (a compaction can bring it below c0).
                in_lean += max(0.0, min(p, c0) - H0) * rate
                in_full += max(0.0, min(p, c0) - S0) * rate
            model = calls[hm]["model"]
            in_lean -= H0 * prices.rates_for(model, H0)["cw5"]
            in_full -= S0 * prices.rates_for(model, S0)["cw5"]
            read_rates = prices.rates_for(model, c0)
            write_rates = prices.rates_for(model, c0 + RETURN)
            over = (OVERHEAD_CALLS * c0 * read_rates["cr"]
                    + BRIEF_OUT * write_rates["out"] + RETURN * write_rates["cw5"])
            left = 0.0
            if nxt is not None:
                left = max(0.0, prices.prompt_tokens(calls[nxt]["u"]) - c0 - RETURN)
            run_rows.append({"project": proj, "c0": c0, "tools": n_t, "calls": len(rc),
                             "w": r_w, "big_w": r_big_w, "in_lean": in_lean,
                             "in_full": in_full, "over": over, "left": left,
                             "kind": kname, "res": id(res), "last": last_i, "work": work,
                             "deleg": deleg, "path": res["path"], "handoff": h,
                             "handoff_mid": hm, "moved": len(moved),
                             "moved_w": sum(calls[m]["d"]["usd"] for m in moved),
                             "moved_tools": sorted({t[0] for m in moved
                                                    for t in calls[m]["tl"] if t[0]}),
                             "bucket": b, "already": r["agent"] + r["start"] + r["workflow"]})
        # carried saving: walk later calls (handed-off runs only: the ones the design moves)
        runs_here = sorted([x for x in run_rows if x["res"] == id(res) and x["deleg"]],
                           key=lambda x: x["last"])
        in_runs = estimated_calls
        ri_ptr = 0
        removed = 0.0
        prev_p = None
        carried = Counter()
        actual_peak = cf_peak = 0
        for i, mid in enumerate(order):
            u = calls[mid]["u"]
            p = prices.prompt_tokens(u)
            if i in comp_at or (prev_p and p < 0.6 * prev_p):
                removed = 0.0
            prev_p = p
            while ri_ptr < len(runs_here) and runs_here[ri_ptr]["last"] < i:
                removed += runs_here[ri_ptr]["left"]
                ri_ptr += 1
            if not in_period(calls[mid]["ts"], start_k, end_k):
                continue
            cut = min(removed, max(0.0, p - base))
            actual_peak = max(actual_peak, p)
            if mid not in in_runs:
                cf_peak = max(cf_peak, p - cut)
            if not removed or mid in in_runs:
                continue  # a call inside a delegated run is already priced by its in-run saving
            rate = calls[mid]["d"]["prompt_usd"] / p if p else 0.0
            carried[proj] += cut * rate
        if actual_peak:
            peaks.append((proj, actual_peak, cf_peak or base))
        for proj_, v in carried.items():
            tot[proj_]["carried_lean"] += v

    snap = {"cost_unit": "USD", "cost_basis": prices.HEADER,
            "price_date": prices.PRICE_DATE, "price_source": prices.PRICE_SOURCE,
            "price_scope": prices.SCOPE, "write_assumption": prices.WRITE_ASSUMPTION,
            "models": {model: dict(d) for model, d in models.items()},
            "unpriced_calls": sum(d["unpriced"] for d in models.values()),
            "unpriced_runs": unpriced_runs,
            "start": start_k, "end": end_k, "days": days, "run_min": run_min, "big": big,
            "handoff_at": handoff_at, "handoff_above": handoff_above,
            "handoff_points": handoff_points is not None,
            "n_copies": n_copies, "copies_usd": copies_usd,
            "n_helper_copies": n_helper_copies,
            "H0": H0, "S0": S0, "RETURN": RETURN, "n_lean_first": len(lean_firsts),
            "n_started_first": len(started_firsts), "n_returns": len(ret_tokens),
            "n_unlinked": unlinked,
            "discover": dict(counts), "n_main": len(mains), "n_helpers": len(helper_rows),
            "tot": {k: dict(v) for k, v in tot.items()},
            "buckets": {k: dict(v) for k, v in buckets.items()},
            "kinds": {"|".join(k): v for k, v in kinds.items()},
            "runs": run_rows, "helpers": helper_rows, "started": started,
            "sessions_peak": sessions_peak, "peaks": peaks}
    return snap


def report(s):
    out = []
    p = out.append
    money = prices.dollars
    tot = s["tot"]
    p("delegation-metrics  period %s .. %s UTC (%d days)" % (s["start"], s["end"], s["days"]))
    p("transcripts: %d main sessions with calls, %d helper transcripts; discover %s"
      % (s["n_main"], s["n_helpers"], s["discover"]))
    p("copies across main files (a fork or resume): %d in-period replies counted once, %s USD"
      " not counted twice" % (s["n_copies"], prices.dollars(s["copies_usd"])))
    p("copies across helper files (a fork copies the helper's file): %d replies counted once"
      % s.get("n_helper_copies", 0))
    p(prices.HEADER)
    price_total = Counter()
    for amounts in s["models"].values():
        price_total.update(amounts)
    p("API-list equivalent total: " + prices.cost_label(price_total))
    p(prices.SCOPE)
    p(prices.WRITE_ASSUMPTION)
    p("All dollar totals and shares are priced subtotals; %d unpriced calls are excluded."
      % s["unpriced_calls"])
    out.extend(prices.model_lines(s["models"]))
    p("")
    p("1. Usage in main-thread calls above %s of context, per project" % K(s["big"]))
    p("   %-22s %10s %10s %8s | %10s %10s %8s | %9s %8s" % (
        "project", "all tok", "big tok", "share", "all USD", "big USD", "share",
        "big calls", "cw share"))
    G = Counter()
    for proj in sorted(tot, key=lambda k: -(tot[k].get("main_w", 0) + tot[k].get("helper_w", 0))):
        t = Counter(tot[proj])
        all_t = t["main_tokens"] + t["helper_tokens"]
        all_w = t["main_w"] + t["helper_w"]
        G.update(t)
        p("   %-22s %10s %10s %8s | %10s %10s %8s | %9d %8s" % (
            proj[:22], M(all_t), M(t["big_tokens"]), pct(t["big_tokens"], all_t),
            prices.cost_label({"usd": all_w, "priced": t["priced"], "unpriced": t["unpriced"]}),
            money(t["big_w"]), pct(t["big_w"], all_w), t["big_calls"],
            pct(t["big_cw"], t["big_w"])))
    all_t = G["main_tokens"] + G["helper_tokens"]
    all_w = G["main_w"] + G["helper_w"]
    p("   %-22s %10s %10s %8s | %10s %10s %8s | %9d %8s" % (
        "ALL", M(all_t), M(G["big_tokens"]), pct(G["big_tokens"], all_t), money(all_w),
        money(G["big_w"]), pct(G["big_w"], all_w), G["big_calls"], pct(G["big_cw"], G["big_w"])))
    p("   main thread %s USD of %s (%s); helpers %s USD (%s)" % (
        money(G["main_w"]), money(all_w), pct(G["main_w"], all_w), money(G["helper_w"]),
        pct(G["helper_w"], all_w)))
    p("   cw share = how much of the big-call API-list equivalent is cache WRITES (a resend after a gap)")
    p("")
    p("2. Big-call API-list equivalent by request type (work run = %d+ tool calls on one user message)"
      % s["run_min"])
    kinds = s["kinds"]
    rows = sorted({(k.split("|")[0], k.split("|")[1]) for k in kinds})
    for kname, cls in rows:
        n = kinds.get("%s|%s|n" % (kname, cls), 0)
        w = kinds.get("%s|%s|w" % (kname, cls), 0)
        bw = kinds.get("%s|%s|big_w" % (kname, cls), 0)
        p("   %-16s %-6s requests %5d  USD %8s  big USD %8s (%s of all big)" % (
            kname, cls, n, money(w), money(bw), pct(bw, G["big_w"])))
    p("   by tool-call bucket (all request types):")
    order = ["0-4", "5-%d" % (s["run_min"] - 1), "%d-19" % s["run_min"], "20-49", "50+"]
    B = s["buckets"]
    for b in order:
        x = Counter(B.get(b, {}))
        p("     %-6s requests %5d  calls %6d  USD %8s  big USD %8s  USD/request %s" % (
            b, x["requests"], x["calls"], money(x["w"]), money(x["big_w"]),
            money(x["w"] / x["requests"]) if x["requests"] else "-"))
    p("   per project: big USD in work runs vs short requests")
    for proj in sorted(tot, key=lambda k: -tot[k].get("big_w", 0)):
        t = Counter(tot[proj])
        if not t["big_w"]:
            continue
        p("     %-22s work %8s  short %8s  (work = %s of big)" % (
            proj[:22], money(t["work_big_w"]), money(t["short_big_w"]),
            pct(t["work_big_w"], t["work_big_w"] + t["short_big_w"])))
    p("")
    p("3. Counterfactual for work runs (estimates; inputs measured where marked)")
    if s["handoff_points"]:
        p("   hand-off: at the replies a replayed check named; the calls after each move")
    elif s["handoff_at"] > 0:
        p("   hand-off: at the reply making a request's %dth (%dth, ...) tool call above %s;"
          " the calls after it move" % (s["handoff_at"], 2 * s["handoff_at"],
                                        K(s["handoff_above"])))
    else:
        p("   hand-off: a work run's first call (the whole run moves)")
    p("   lean helper start B = %s (median first request of %d lean-builder/lean-reader helpers)"
      % (K(s["H0"]), s["n_lean_first"]))
    p("   full session start B = %s (median first request of %d started sessions)"
      % (K(s["S0"]), s["n_started_first"]))
    p("   result returned = %s tokens (median of %d linked helper results x %.3f tok/char;"
      " %d not linked; sensitive projects not read)" % (K(s["RETURN"]), s["n_returns"], TOK_PER_CHAR,
                                           s["n_unlinked"]))
    p("   overhead = %d main cache reads at C0 + %d output tokens + RETURN written to cache"
      % (OVERHEAD_CALLS, BRIEF_OUT))
    p("   new writes assume five minutes and the request's first model; savings hold observed"
      " prompt rates fixed across price tiers.")
    p("   no estimate for %d requests with tools containing unpriced calls." % s["unpriced_runs"])
    allr = s["runs"]
    p("   lean in-run saving minus overhead, by tool-call bucket (every request with a tool call):")
    for b in ["0-4", "5-%d" % (s["run_min"] - 1), "%d-19" % s["run_min"],
              "20-49", "50+"]:
        rs = [r for r in allr if r["bucket"] == b]
        if not rs:
            continue
        w = sum(r["w"] for r in rs)
        net = sum(r["in_lean"] - r["over"] for r in rs)
        pays = sum(1 for r in rs if r["in_lean"] - r["over"] > 0)
        p("     %-6s requests %4d  actual USD %8s  lean net %8s (%s)  net positive in %d of %d"
          "  start context med %s" % (b, len(rs), money(w), money(net), pct(net, w), pays, len(rs),
                                      K(med([r["c0"] for r in rs]))))
    runs = [r for r in allr if r["deleg"]]
    for label, sel in (("all handed-off runs", lambda r: True),
                       ("user requests only", lambda r: r["kind"] == "user"),
                       ("starting above 250K", lambda r: r["c0"] > s["big"]),
                       ("starting at or below 250K", lambda r: r["c0"] <= s["big"]),
                       ("not already delegating", lambda r: r["already"] == 0)):
        rs = [r for r in runs if sel(r)]
        if not rs:
            continue
        w = sum(r["w"] for r in rs)
        lean_in = sum(r["in_lean"] for r in rs)
        full_in = sum(r["in_full"] for r in rs)
        over = sum(r["over"] for r in rs)
        p("   %-26s runs %4d  actual USD %8s | lean: in-run %8s - overhead %7s = %8s (%s)"
          " | full session: in-run %8s - overhead = %8s (%s)" % (
              label, len(rs), money(w), money(lean_in), money(over), money(lean_in - over),
              pct(lean_in - over, w), money(full_in), money(full_in - over), pct(full_in - over, w)))
    carried = sum(Counter(tot[k]).get("carried_lean", 0) for k in tot)
    p("   carried saving (later main calls re-read less), every handed-off run delegated: %s USD"
      % money(carried))
    lean_net = sum(r["in_lean"] - r["over"] for r in runs) + carried
    p("   lean total = in-run - overhead + carried = %s USD = %s of all usage, %s of main thread"
      % (money(lean_net), pct(lean_net, all_w), pct(lean_net, G["main_w"])))
    c0s = sorted(r["c0"] for r in runs)
    if c0s:
        p("   work-run start context: median %s, p90 %s; tool calls median %d"
          % (K(med(c0s)), K(bm.p90(c0s)), med([r["tools"] for r in runs])))
    p("")
    p("4. Delegation already happening")
    p("   %-22s %7s %7s %7s %7s %7s" % ("project", "Agent", "lean", "other", "start", "handoff"))
    for proj in sorted(tot, key=lambda k: -tot[k].get("n_agent", 0)):
        t = Counter(tot[proj])
        if not (t["n_agent"] or t["n_start_session"] or t["n_hand_off_to_session"]):
            continue
        p("   %-22s %7d %7d %7d %7d %7d" % (proj[:22], t["n_agent"], t["n_agent_lean"],
                                           t["n_agent_other"], t["n_start_session"],
                                           t["n_hand_off_to_session"]))
    hs = s["helpers"]
    by = defaultdict(list)
    for h in hs:
        by[h["type"]].append(h)
    p("   helper cost by agent type (tokens = prompt+output summed over the helper's calls):")
    for t_, xs in sorted(by.items(), key=lambda kv: -sum(h["weighted"] for h in kv[1])):
        rets = [h["return_tokens"] for h in xs if h.get("return_tokens")]
        firsts = [h["first"] for h in xs if h["first"]]
        p("     %-20s n %4d  tokens med %7s p90 %7s sum %8s  USD sum %7s  first med %6s"
          "  return med %5s (n %d)  tokens/return %s" % (
              t_[:20], len(xs), K(med([h["tokens"] for h in xs])),
              K(bm.p90([h["tokens"] for h in xs]) or 0), M(sum(h["tokens"] for h in xs)),
              money(sum(h["weighted"] for h in xs)), K(med(firsts)), K(med(rets)), len(rets),
              ("%.0f" % (med([h["tokens"] for h in xs if h.get("return_tokens")]) / med(rets)))
              if rets else "-"))
    st = s["started"]
    if st:
        p("   started sessions: n %d  first request med %s  peak med %s  USD sum %s (%s of all)"
          % (len(st), K(med([x["first"] for x in st])), K(med([x["peak"] for x in st])),
             money(sum(x["weighted"] for x in st)), pct(sum(x["weighted"] for x in st), all_w)))
    sp = s["sessions_peak"]
    p("   main sessions by peak context: >250K %d, >500K %d, >750K %d of %d" % (
        sum(1 for x in sp if x[1] > 250000), sum(1 for x in sp if x[1] > 500000),
        sum(1 for x in sp if x[1] > 750000), len(sp)))
    pk = s["peaks"]
    p("   the same sessions with every work run delegated (estimated peak): >250K %d,"
      " >500K %d, >750K %d; peak median %s -> %s" % (
          sum(1 for x in pk if x[2] > 250000), sum(1 for x in pk if x[2] > 500000),
          sum(1 for x in pk if x[2] > 750000), K(med([x[1] for x in pk])),
          K(med([x[2] for x in pk]))))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--until", default=None, help="UTC end, YYYY-MM-DD[THH:MM:SS]; default now")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--run-min", type=int, default=10)
    ap.add_argument("--big", type=int, default=250000)
    ap.add_argument("--handoff-at", type=int, default=0,
                    help="0: a work run moves from its first call; N: from the reply making "
                         "a request's Nth (2Nth, ...) tool call above --handoff-above")
    ap.add_argument("--handoff-above", type=int, default=0)
    ap.add_argument("--json", default=None)
    a = ap.parse_args(argv)
    if a.handoff_at < 0:
        ap.error("--handoff-at must be 0 or more")
    until = bm.parse_until(a.until) if a.until else datetime.datetime.now(datetime.timezone.utc)
    snap = compute(a.projects_root, a.days, until, a.run_min, a.big,
                   handoff_at=a.handoff_at, handoff_above=a.handoff_above)
    print(report(snap))
    if a.json:
        slim = dict(snap)
        slim["runs"] = [{k: v for k, v in r.items() if k != "res"} for r in snap["runs"]]
        with open(a.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(slim, fh, indent=1, default=str)
    return 0


if __name__ == "__main__":
    sys.exit(main())
