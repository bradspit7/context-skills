#!/usr/bin/env python
"""fresh-nudge-check.py -- does context-nudge.py's fresh line pay where it fires?

Read-only, aggregates only. Joins two existing measurements and retypes neither:
  - the hook's own BoundaryReader, fill_pct() and decide() (context-nudge.py, loaded with
    context-boundary-scan.py's load_hook, each prompt's auto-compact window resolved with its
    window_for(), as the hook resolves it today), replayed prompt by prompt over every main
    transcript fresh-session.py prices;
  - fresh-session.py's sessions, requests and positional pricing (load(), policy_cost()),
    the method behind a delegate check (2026-12-06, in the source repo), "A fresh session per new
    task".

THE JOIN. A prompt's decision belongs to the request holding the first reply after the
prompt (its message id, threaded from the transcript, never re-derived). When that reply is
the request's first, the prompt opens the request; else it is a prompt inside a request (a
host-sent report, a peer message). A prompt whose reply another file owns (a fork's or a
resume's copy) is decided in that file's own replay.

FOLLOWING THE LINE. The line fires on the prompt being submitted, and that prompt is answered
in the session ("Then continue with their request normally"); it asks for the NEXT task to go
fresh. Two timings:
  next  as worded: the request after one the line spoke in starts fresh;
  same  the request the line speaks on starts fresh, as if the user had the line before
        typing it (it opens at a committed boundary, the hook's sign of a new task). A line
        relayed in the reply is too late for it; only a hook that held the prompt back could
        do this.
Once a session starts fresh it is small, so the line would not speak again until the fresh
session grows: every later prompt is decided again with decide() on the fresh session's fill
(the prompt's fill less what fresh-session.py's model takes off, Session.removed()) and its
compactions since the fresh start, at the same boundary state and window. So every fresh
start here is at a prompt where today's rule speaks too.

CONDITIONS. The same replay with one more test on the request that would start fresh: its
gap (fresh-session.py's: the previous reply to its first reply) or its context (L, the
conversation carried in, starting context included, about the fill the line reports). Each
is a replay of its own, since passing over one firing changes where the line speaks later.

CHECKS. The per-start split adds up to the totals (asserted); fresh-session.py's own case 2b
("a request after a gap over 1 hour") is priced through the same call as a positive control
(the delegate check reports its starts and net saving over the same window).

    python fresh-nudge-check.py [--days 14] [--until YYYY-MM-DDTHH:MM:SS]
                                [--all-usage USD] [--hook <context-nudge.py>]

The --until and --all-usage defaults reproduce the source setup's own measurement window; pass
your own (--all-usage is that window's total usage in USD, as delegation-metrics.py prints it).
"""
import argparse
import importlib.util
import json
import os
import sys
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
HOUR, FIVE_MIN = 3600, 300
SIZE_EDGES = (200_000, 300_000, 400_000)     # the split's context buckets, tokens


def load_file(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def replay(path, cn, hooklib, cbs, cache):
    """The hook's decision at every real prompt of one transcript, as context-boundary-scan
    replays it (every non-sidechain line fed to the reader; the prompt line fed before the
    reading), plus the reply whose usage is the reading's fill (last_mid), the first reply
    after the prompt (next_mid), and per reply the compactions the reader had seen."""
    reader = cn.BoundaryReader(hooklib)
    prompts, pending, comp_at = [], [], {}
    last_mid = cwd = None
    with open(path, "rb") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                continue
            if not isinstance(ev, dict) or ev.get("isSidechain"):
                continue
            reader.feed(ev)
            if isinstance(ev.get("cwd"), str) and ev["cwd"]:
                cwd = ev["cwd"]
            typ = ev.get("type")
            if typ == "system" and ev.get("subtype") == "compact_boundary":
                last_mid = None          # the reader dropped its fill here too
                continue
            msg = ev.get("message")
            if not isinstance(msg, dict):
                continue
            if typ == "assistant":
                mid = msg.get("id")
                # the reader keeps a reply in its request's calls only when its usage counted
                if isinstance(mid, str) and mid in reader.req_calls[-1]:
                    last_mid = mid
                    comp_at.setdefault(mid, reader.compactions)
                    for p in pending:
                        p["next_mid"] = mid
                    pending = []
            elif (typ == "user" and not list(hooklib.tool_results(ev))
                  and cn._is_real_prompt(ev, msg)):
                res = reader.result()
                res["window"] = cbs.window_for(cn, cwd, res["model"], res["version"], None,
                                               cache)
                res["pct"] = cn.fill_pct(res["tokens"], res["window"])
                said = cn.decide(res["pct"], res)
                on = ""
                if said:
                    full = res["pct"] is not None and res["pct"] >= cn.FRESH_PCT
                    comp = res["compactions"] >= cn.FRESH_COMPACTIONS
                    on = "both" if full and comp else "fill" if full else "compactions"
                p = {"res": res, "last_mid": last_mid, "next_mid": None, "fires": bool(said),
                     "on": on}
                prompts.append(p)
                pending.append(p)
    return prompts, comp_at


class Joined:
    """One fresh-session Session with its prompts' decisions joined to its requests."""

    def __init__(self, s, prompts, comp_at):
        self.s = s
        self.comp_at = comp_at
        req_of = {m: k for k, q in enumerate(s.reqs) for m in q["mids"]}
        self.opening = defaultdict(list)
        self.inner = defaultdict(list)
        self.unjoined = []
        for p in prompts:
            k = req_of.get(p["next_mid"])
            if k is None:
                self.unjoined.append(p)
            elif s.reqs[k]["mids"][0] == p["next_mid"]:
                self.opening[k].append(p)
            else:
                self.inner[k].append(p)


def cf_fires(cn, prices, j, p, f, comp0):
    """decide() at prompt p in the session that started fresh at request f (None: the
    session as it ran): the fill less the carried range a fresh start at f takes off the
    reply the fill was read from, the compactions since the fresh start."""
    if f is None:
        return p["fires"]
    res = dict(p["res"])
    tok = res["tokens"]
    m = p["last_mid"]
    if tok is not None and m in j.s.calls:
        tok -= j.s.removed(f, m, prices.prompt_tokens(j.s.calls[m]["u"]))
    res["tokens"] = tok
    res["compactions"] = max(0, res["compactions"] - comp0)
    return bool(cn.decide(cn.fill_pct(tok, res["window"]), res))


def simulate(cn, prices, j, timing, cond):
    """The requests of j's session that start fresh when the user follows the line (timing
    'next' or 'same') wherever cond(session, request) also holds."""
    s = j.s
    picks, f, comp0, pending, prev = set(), None, 0, False, []
    for k, q in enumerate(s.reqs):
        opening, inner = j.opening.get(k, []), j.inner.get(k, [])
        picked = False
        if not q["first"] and cond(s, q):
            if timing == "same":
                picked = any(cf_fires(cn, prices, j, p, f, comp0) for p in opening)
            else:
                picked = pending
        if picked:
            # a fresh session is never fuller than the one that ran: the line speaks here today
            assert any(p["fires"] for p in (opening if timing == "same" else prev)), k
            picks.add(id(q))
            f, comp0 = q, j.comp_at.get(q["mids"][0], 0)
        if timing == "next":
            # the opening prompt of a fresh start is the fresh session's first: nothing to say
            evals = inner if picked else opening + inner
            fired = [p for p in evals if cf_fires(cn, prices, j, p, f, comp0)]
            pending, prev = bool(fired), fired
    return picks


def gap_bucket(q):
    g = q["gap"]
    return ("unknown" if g is None else "over 1 h" if g > HOUR else
            "5 to 60 min" if g > FIVE_MIN else "under 5 min")


def size_bucket(q):
    L = q["L"]
    lo = 0
    for edge in SIZE_EDGES:
        if L < edge:
            return "%dK-%dK" % (lo / 1e3, edge / 1e3) if lo else "under %dK" % (edge / 1e3)
        lo = edge
    return "%dK+" % (lo / 1e3)


GAPS = ("under 5 min", "5 to 60 min", "over 1 h", "unknown")
BEFORE = "before the window"
SIZES = tuple(size_bucket({"L": x}) for x in (0,) + SIZE_EDGES)


def net_of(t):
    rr = t["reread"] + t["reread_sensitive_est"]
    return t["saved"] - t["floor_mix"] - rr, t["saved"] - t["floor_full"] - rr, rr


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--until", default="2026-12-06T12:45:00")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--all-usage", type=float, default=4259.95,
                    help="all usage in the window, USD (as the delegate check measured it)")
    ap.add_argument("--hook", default=None, help="context-nudge.py to replay (default: the "
                    "one context-boundary-scan.py loads: UPGRADE_LOOP_SCRIPTS, else ~/.claude)")
    a = ap.parse_args(argv)
    fs = load_file("fresh_session_nc", "fresh-session.py")
    cbs = load_file("context_boundary_scan_nc", "context-boundary-scan.py")
    cn, hooklib = cbs.load_hook(a.hook or cbs.DEFAULT_HOOK)
    w = fs.load(a.days, a.until, a.projects_root)
    dm, prices, sessions, mix, in_period = (w["dm"], w["prices"], w["sessions"], w["mix"],
                                            w["in_period"])
    all_usage = a.all_usage

    cache, joined = {}, []
    for s in sessions:
        prompts, comp_at = replay(s.res["path"], cn, hooklib, cbs, cache)
        joined.append(Joined(s, prompts, comp_at))

    def in_win(j, mid):
        return mid in j.s.calls and in_period(j.s.calls[mid]["ts"])

    p = print
    p("fresh-nudge-check  %s .. %s UTC; %d main transcripts; hook %s (FRESH_PCT %d, "
      "FRESH_COMPACTIONS %d); all usage $%.2f"
      % (w["sk"], w["ek"], len(sessions), os.path.normpath(a.hook or cbs.DEFAULT_HOOK),
         cn.FRESH_PCT, cn.FRESH_COMPACTIONS, all_usage))
    wins = Counter()
    for k, v in cache.items():
        wins[v] += 1
    p("windows resolved (cwd, model, version keys): " + ", ".join(
        "%s x%d" % (cn.size_text(x), n) for x, n in sorted(wins.items())))

    # where today's rule speaks, prompts whose reply is in the window
    n_prompts = Counter()
    sess_fired = set()
    for j in joined:
        for kind, groups in (("opening", j.opening), ("inner", j.inner)):
            for k, ps in groups.items():
                for pr in ps:
                    if in_win(j, pr["next_mid"]):
                        n_prompts[kind] += 1
                        if pr["fires"]:
                            n_prompts[kind + " fires"] += 1
                            n_prompts["on " + pr["on"]] += 1
                            sess_fired.add(id(j))
        for pr in j.unjoined:
            n_prompts["unjoined"] += 1
            n_prompts["unjoined fires"] += pr["fires"]
    req_fire = [(j, q) for j in joined for k, q in enumerate(j.s.reqs)
                if not q["first"] and in_win(j, q["mids"][0])
                and any(pr["fires"] for pr in j.opening.get(k, []))]
    p("")
    p("WHERE THE LINE SPEAKS TODAY (prompts whose first reply is in the window)")
    p("  prompts opening a request %d, the line on %d; inside a request %d, on %d; in %d "
      "sessions; by what fired: fill %d, compactions %d, both %d"
      % (n_prompts["opening"], n_prompts["opening fires"], n_prompts["inner"],
         n_prompts["inner fires"], len(sess_fired), n_prompts["on fill"],
         n_prompts["on compactions"], n_prompts["on both"]))
    p("  prompts not joined to a request here (the reply is a copy another file owns, or "
      "never came; any window): %d, the line on %d"
      % (n_prompts["unjoined"], n_prompts["unjoined fires"]))
    later = [(j, q) for j in joined for q in j.s.reqs
             if not q["first"] and in_win(j, q["mids"][0])]
    p("  later requests in the window %d; the line spoke on the opening prompt of %d"
      % (len(later), len(req_fire)))
    for name, fn in (("gap", gap_bucket), ("context", size_bucket)):
        c_all, c_fire = Counter(fn(q) for _, q in later), Counter(fn(q) for _, q in req_fire)
        order = GAPS if name == "gap" else SIZES
        p("  by %s: " % name + "; ".join("%s %d of %d" % (b, c_fire[b], c_all[b])
                                         for b in order if c_all[b]))

    def first_in(s, q):
        return in_period(s.calls[q["mids"][0]]["ts"])

    def key(s, q):
        return (gap_bucket(q) if first_in(s, q) else BEFORE, size_bucket(q))

    def row(name, t):
        net, net_full, rr = net_of(t)
        n = t["starts"] or 1
        p("  %-64s %5d %6d %9.2f %9.2f %8.2f %9.2f %6.1f%% %9.2f  %6.2f %9.2f %7.2f"
          % (name, t["starts"], t["calls"], t["saved"], t["floor_mix"], rr, net,
             100 * net / all_usage, net_full, net / n, t["saved_cw"], t["brief"]))

    head = ("  %-64s %5s %6s %9s %9s %8s %9s %7s %9s  %6s %9s %7s"
            % ("fresh start at", "start", "calls", "history", "floor", "re-read", "net",
               "share", "net,full", "/start", "rewritten", "brief"))
    p("")
    p("COLUMNS: history = carried conversation taken off later calls; rewritten = the part of "
      "it the old session had written to cache again (after an idle hour); floor = the fresh "
      "start less what the old call paid for its starting context; net = history - floor - "
      "re-reads; brief = extra if the old session writes the fresh one a brief (not in net)")

    def priced(pick, name):
        """One row, its per-start split (asserted to add up to the row), and the part of
        the row that fresh starts made before the window carry into it."""
        t = fs.policy_cost(sessions, dm, prices, pick, mix, in_period)
        tb = fs.policy_cost(sessions, dm, prices, pick, mix, in_period, key=key)
        for fld in ("starts", "calls", "saved", "floor_mix", "floor_full", "reread",
                    "reread_sensitive_est"):
            tot = sum(v[fld] for v in tb.values())
            assert abs(tot - t[fld]) < 1e-6, (name, fld, tot, t[fld])
        row(name, t)
        spill = Counter()
        for (g, sz), v in tb.items():
            if g == BEFORE:
                spill.update(v)
        n_before = sum(1 for j in joined for q in j.s.reqs
                       if not q["first"] and pick(j.s, q) and not first_in(j.s, q))
        if n_before:
            p("  %-64s of it, $%.2f net from %d fresh starts before the window (their calls in "
              "it count, their start does not)" % ("", net_of(spill)[0], n_before))
        return t, tb

    # positive control: fresh-session.py's case 2b through the same call
    p("")
    p("CONTROL (fresh-session.py case 2b, priced through the same policy_cost call)")
    p(head)

    def gap_hour(s, q):
        return q["gap"] is not None and q["gap"] > HOUR
    priced(gap_hour, "2b. a request after a gap over 1 hour (compare with fresh-session.py's own case 2b)")
    priced(lambda s, q: gap_hour(s, q) and first_in(s, q),
           "2b, fresh starts in the window only")

    conds = [
        ("as it fires today", lambda s, q: True),
        ("only when that request comes after a gap over 1 hour", gap_hour),
        ("only when that request comes after a gap over 5 minutes",
         lambda s, q: q["gap"] is not None and q["gap"] > FIVE_MIN),
        ("only when the context is 300K or more", lambda s, q: q["L"] >= 300_000),
        ("only when the context is 400K or more", lambda s, q: q["L"] >= 400_000),
        ("only after over 1 hour, or at 400K or more",
         lambda s, q: gap_hour(s, q) or q["L"] >= 400_000),
        ("only when the model did not call that request a continuation",
         lambda s, q: q["label"] != "continuation"),
    ]
    labels = {"next": "AS WORDED: the request after the line starts fresh",
              "same": "BEST TIMING: the request the line speaks on starts fresh "
                      "(the line would have to hold the prompt back)"}
    ests = {"anywhere": "fresh starts wherever the line leads (fresh-session.py's method)",
            "window": "fresh starts in the window only (sessions enter it as they ran)"}
    splits = {}
    for est in ("anywhere", "window"):
        for timing in ("next", "same"):
            p("")
            p("%s; %s" % (labels[timing], ests[est]))
            p(head)
            for ci, (cname, cond) in enumerate(conds):
                if est == "window":
                    cond = (lambda c: lambda s, q: first_in(s, q) and c(s, q))(cond)
                picks = set()
                for j in joined:
                    picks |= simulate(cn, prices, j, timing, cond)

                def pick(s, q, picks=picks):
                    return id(q) in picks
                t, tb = priced(pick, cname)
                if ci == 0:
                    splits[(est, timing)] = tb
                    if est == "window":
                        lb = fs.policy_cost(sessions, dm, prices, pick, mix, in_period,
                                            key=lambda s, q: q["label"])
                        p("  %-64s by the model's label on that request: " % "" + "; ".join(
                            "%s %d ($%+.2f)" % (k2, v["starts"], net_of(v)[0])
                            for k2, v in sorted(lb.items(), key=lambda x: -x[1]["starts"])))

    for (est, timing), tb in sorted(splits.items()):
        p("")
        p("SPLIT, %s, %s, as it fires today: net USD (starts) by the gap before the request "
          "that starts fresh and its context" % (timing.upper(), est))
        p("  %-18s" % "" + "".join("%20s" % sz for sz in SIZES) + "%20s" % "all")
        gaps = GAPS + ((BEFORE,) if est == "anywhere" else ())
        for g in gaps:
            cells, tot = [], Counter()
            for sz in SIZES:
                t = tb.get((g, sz))
                if t:
                    tot.update(t)
                cells.append("%+10.2f (%4d)" % (net_of(t)[0], t["starts"]) if t
                             else "%17s" % "-")
            p("  %-18s" % g + "".join("%20s" % c for c in cells)
              + "%20s" % ("%+10.2f (%4d)" % (net_of(tot)[0], tot["starts"])))
        cells = []
        for sz in SIZES:
            tot = Counter()
            for g in gaps:
                tot.update(tb.get((g, sz), Counter()))
            cells.append("%+10.2f (%4d)" % (net_of(tot)[0], tot["starts"]))
        p("  %-18s" % "all" + "".join("%20s" % c for c in cells))
        per = []
        for g in GAPS:
            tot = Counter()
            for sz in SIZES:
                tot.update(tb.get((g, sz), Counter()))
            if tot["starts"]:
                per.append("%s: history $%.2f, floor $%.2f, net $%.2f" % (
                    g, tot["saved"] / tot["starts"], tot["floor_mix"] / tot["starts"],
                    net_of(tot)[0] / tot["starts"]))
        p("  per start in the window: " + "; ".join(per))
    return 0

if __name__ == "__main__":
    sys.exit(main())
