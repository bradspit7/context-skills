#!/usr/bin/env python
"""fresh-session.py -- would starting a fresh session for each new task save usage, net of
what a fresh session costs?

Read-only, aggregates only. Builds on delegation-metrics.py (scan_main, drop_copies, request
boundaries) and the three-way split of a main-thread prompt from floor-split.py (a measurement
script in the source repo, not published).

THE MODEL. In a session with starting context B (its first call's prompt), a request r starts
with the conversation carried from earlier requests, L(r) tokens long: the previous reply's
prompt plus its output, capped at the request's first prompt S(r). The new user message and
anything after it belong to r. A prompt is laid out [0,B) starting context, [B,L) carried
conversation, [L,P) this request. Its cache use is a prefix too: [0,cr) read, then [cr,cr+cw)
written, then [cr+cw,P) uncached input. So any token range of a call can be priced exactly at
the rates that call paid for those positions ("positional pricing").

A fresh start at request f drops the carried range: every later call of the fresh session
(until the next fresh start, the session's end, or a compaction) is D = L(f) - B tokens
shorter, removed from position B, so

  history saved   = sum over those calls of the positional cost of [B, B + min(D, P - B))
  fresh floor     = the fresh session's first call writes its own starting context: B tokens
                    at the token mix real first calls of sessions paid in this window (part of
                    it is read from other sessions' cache), less what the actual call paid for
                    [0,B). "Full write" prices all B at the cache-write rate instead. A third
                    figure uses the project's median started-session first prompt (no briefing
                    skill loaded) as the fresh session's size, when smaller than B.
  re-reads        = a lower bound on files the fresh session must read again: Claude Code
                    refuses an Edit (or an overwriting Write) of a file not read in this
                    conversation, so every file edited after f whose only read was before f is
                    re-read once. Cost: one extra call at the call's remaining prompt (cache
                    read) + 150 output tokens, the file written to cache once, then read by each
                    later call of the span. Size = the last result or written content seen for
                    that path, x 0.331 tokens/char. Sensitive paths (baseline-metrics'
                    is_sensitive) are never read: those fresh starts take the mean re-read cost
                    per non-sensitive fresh start.
  brief           = only if the old session starts the new one: one old-session call at its
                    whole context (cache read) + 2,000 output tokens. Shown apart.

  net = history saved - fresh floor - re-reads (and - brief, where shown)

Calls keep their recorded timing, so cache behaviour inside a span is unchanged; output is
unchanged. What it cannot see: the work a fresh session needs to recover what the old one
knew (briefing, re-searching, re-reading files it only looked at), beyond the Edit-forced
reads; that is why a "new task" test matters (case 3).

CASES. 1: every user request after a session's first starts fresh. 2: only requests that
start after an idle gap longer than T (5 minutes, 1 hour; gap = previous reply to the
request's first reply). 3: only requests a signal calls a new task: the model's own label
(the app's update_plan "scope", or a start_session "offer"), no file overlap with earlier
requests, or the gap.

    python fresh-session.py [--days 14] [--until YYYY-MM-DDTHH:MM:SS]
                            [--all-usage USD] [--selftest]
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
PLAN = "mcp__ccd_turn__update_plan"
START = "mcp__ccd_session__start_session"
READ_TOOLS = {"Read"}
WRITE_TOOLS = {"Write"}
EDIT_TOOLS = {"Edit", "MultiEdit", "NotebookEdit"}
REREAD_OUT = 150      # output tokens of the extra Read call
BRIEF_OUT = 2000      # output tokens of a brief (delegation-metrics BRIEF_OUT)


def load_dm():
    spec = importlib.util.spec_from_file_location(
        "dm_fresh", os.path.join(HERE, "delegation-metrics.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def secs(a, b):
    """Seconds from key a to key b ('YYYY-MM-DDTHH:MM:SS'), or None."""
    if not a or not b:
        return None
    fa = datetime.datetime.fromisoformat(a[:19])
    fb = datetime.datetime.fromisoformat(b[:19])
    return (fb - fa).total_seconds()


def seg_cost(prices, c, a, b):
    """USD the call paid for prompt positions [a, b): read, written, uncached, in that order."""
    d = c["d"]
    if d.get("unpriced") or b <= a:
        return 0.0
    cr, cw, inn = d["cr"], d["cw"], d["in"]
    r = prices.rates_for(c["model"], cr + cw + inn)
    if not r:
        return 0.0
    cw_rate = (d["cw5"] * r["cw5"] + d["cw1"] * r["cw1"]) / cw if cw else r["cw1"]

    def ov(lo, hi):
        return max(0, min(b, hi) - max(a, lo))
    return ov(0, cr) * r["cr"] + ov(cr, cr + cw) * cw_rate + ov(cr + cw, cr + cw + inn) * r["in"]


def seg_parts(prices, c, a, b):
    """(read, written) USD of positions [a, b)."""
    d = c["d"]
    if d.get("unpriced") or b <= a:
        return 0.0, 0.0
    cr, cw = d["cr"], d["cw"]
    r = prices.rates_for(c["model"], cr + cw + d["in"])
    if not r:
        return 0.0, 0.0
    cw_rate = (d["cw5"] * r["cw5"] + d["cw1"] * r["cw1"]) / cw if cw else r["cw1"]
    rd = max(0, min(b, cr) - max(a, 0)) * r["cr"]
    wr = max(0, min(b, cr + cw) - max(a, cr)) * cw_rate
    return rd, wr


def norm_path(p):
    return os.path.normcase(os.path.normpath(p)) if isinstance(p, str) and p else None


def scan_tools(dm, path):
    """tool-use id -> [name, path, scope, initiation, chars]: chars is the written content
    for Write, else the size of the tool's result; 'created' marks a Write that made a new
    file. Never called on sensitive files."""
    info = {}
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return info
    with fh:
        for line in fh:
            if '"tool_use"' not in line and '"tool_result"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("isSidechain"):
                continue
            content = (o.get("message") or {}).get("content")
            if not isinstance(content, list):
                continue
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use" and o.get("type") == "assistant":
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    name = b.get("name")
                    rec = [name, norm_path(inp.get("file_path") or inp.get("notebook_path")),
                           inp.get("scope") if name == PLAN else None,
                           inp.get("initiation") if name == START else None, 0, False]
                    if name in WRITE_TOOLS and isinstance(inp.get("content"), str):
                        rec[4] = len(inp["content"])
                    info[b.get("id")] = rec
                elif b.get("type") == "tool_result" and o.get("type") == "user":
                    rec = info.get(b.get("tool_use_id"))
                    if not rec:
                        continue
                    c = b.get("content")
                    if rec[0] in WRITE_TOOLS:
                        head = c if isinstance(c, str) else json.dumps(c)[:300]
                        rec[5] = "created successfully" in head[:300]
                    else:
                        rec[4] = dm._text_len(c)
    return info


class Session:
    """One main transcript's requests with calls, in order, and what each needs."""

    def __init__(self, dm, prices, res, info, first_mid):
        self.res = res
        self.sensitive = res["sensitive"]
        self.calls = res["calls"]
        self.B = res.get("base") or 0
        self.true_start = bool(res["order"]) and res["order"][0] == first_mid
        pos = {m: i for i, m in enumerate(res["order"])}
        self.comp = sorted(res["compactions"])
        self.reqs = []
        prev = None
        for ri, r in enumerate(res["reqs"]):
            mids = [m for m in r["calls"] if m in self.calls]
            if not mids:
                continue
            c0 = self.calls[mids[0]]
            S = dm.prices.prompt_tokens(c0["u"])
            if prev is not None:
                pc = self.calls[prev]
                L = min(S, dm.prices.prompt_tokens(pc["u"]) + pc["d"]["out"])
                gap = secs(pc["ts"], c0["ts"])
                newmsg = S - (dm.prices.prompt_tokens(pc["u"]) + pc["d"]["out"])
            else:
                L, gap, newmsg = S, None, None
            self.reqs.append({"ri": ri, "kind": r["kind"], "mids": mids, "S": S, "L": L,
                              "gap": gap, "newmsg": newmsg, "i0": pos[mids[0]],
                              "first": not self.reqs and self.true_start})
            prev = mids[-1]
        self.pos = pos
        self.info = info
        self._signals()

    def _signals(self):
        """Per request: the model's label, file overlap with earlier requests, and the
        files it reads, writes or edits (non-sensitive only)."""
        pre = self.res["_pre_reqs"]      # request index -> tool ids, before copies dropped
        touched_before = set()
        known_upto = []                  # per request index: paths known before it
        for ri in range(len(self.res["reqs"])):
            known_upto.append(set(touched_before))
            for tid in pre.get(ri, ()):
                rec = self.info.get(tid)
                if rec and rec[1] and rec[0] in READ_TOOLS | WRITE_TOOLS | EDIT_TOOLS:
                    touched_before.add(rec[1])
        self.known_upto = known_upto
        for q in self.reqs:
            label = None
            paths = set()
            for tid in pre.get(q["ri"], ()):
                rec = self.info.get(tid)
                if not rec:
                    continue
                if rec[3] == "offer" and label is None:
                    label = "offer"
                if rec[2] and label is None:
                    label = rec[2]
                if rec[1] and rec[0] in READ_TOOLS | WRITE_TOOLS | EDIT_TOOLS:
                    paths.add(rec[1])
            q["label"] = label or ("n/a sensitive" if self.sensitive else "unlabelled")
            if self.sensitive:
                q["overlap"] = "n/a sensitive"
            elif not paths:
                q["overlap"] = "no files"
            else:
                q["overlap"] = ("overlap" if paths & known_upto[q["ri"]] else "no overlap")

    def comp_between(self, i_lo, i_hi):
        """A compaction between kept-order index i_lo and call index i_hi (in (i_lo, i_hi])."""
        return any(i_lo < k <= i_hi for k in self.comp)

    def removed(self, f, m, P):
        """Tokens a fresh start at request f takes off call m's prompt P: the carried range
        [B, L(f)), capped at P - B, and nothing once a compaction came after f."""
        if self.comp_between(f["i0"], self.pos[m]):
            return 0
        return min(max(0, f["L"] - self.B), max(0, P - self.B))


def reread_tokens(sess, dm, f_idx, end_idx):
    """Edit-forced re-reads for a fresh start at self.reqs[f_idx], span up to end_idx
    (exclusive): list of (call mid, tokens)."""
    if sess.sensitive:
        return None
    pre = sess.res["_pre_reqs"]
    old_known = sess.known_upto[sess.reqs[f_idx]["ri"]]
    size = {}
    # sizes as last seen before f
    for ri in range(sess.reqs[f_idx]["ri"]):
        for tid in pre.get(ri, ()):
            rec = sess.info.get(tid)
            if rec and rec[1] and rec[4]:
                size[rec[1]] = rec[4]
    fresh = set()
    out = []
    for q in sess.reqs[f_idx:end_idx]:
        for m in q["mids"]:
            for t in sess.calls[m]["tl"]:
                rec = sess.info.get(t[1])
                if not rec or not rec[1]:
                    continue
                name, p = rec[0], rec[1]
                if name in READ_TOOLS:
                    fresh.add(p)
                    if rec[4]:
                        size[p] = rec[4]
                elif name in WRITE_TOOLS:
                    if not rec[5] and p not in fresh and p in old_known:
                        out.append((m, size.get(p, 0) * dm.TOK_PER_CHAR))
                    fresh.add(p)
                    if rec[4]:
                        size[p] = rec[4]
                elif name in EDIT_TOOLS:
                    if p not in fresh and p in old_known:
                        out.append((m, size.get(p, 0) * dm.TOK_PER_CHAR))
                    fresh.add(p)
    return out


def policy_cost(sessions, dm, prices, pick, mix, in_period, key=None):
    """Totals for fresh starts at every request pick(sess, q) is true for. With key, a dict
    of totals by key(sess, q) of each start's request instead: each start brings its own span,
    floor and re-reads, and the sensitive re-read estimate uses the mean over all buckets, so
    the buckets add up to the totals without key (fresh-nudge-check.py asserts it)."""
    tb = defaultdict(Counter)
    sensitive_by = Counter()
    for s in sessions:
        B = s.B
        if not B:
            continue
        starts = [k for k, q in enumerate(s.reqs) if not q["first"] and pick(s, q)]
        for n, k in enumerate(starts):
            end = starts[n + 1] if n + 1 < len(starts) else len(s.reqs)
            f = s.reqs[k]
            kk = key(s, f) if key else None
            t = tb[kk]
            c0 = s.calls[f["mids"][0]]
            if in_period(c0["ts"]) and not c0["d"].get("unpriced"):
                t["starts"] += 1
                # fresh floor at the fresh session's first call
                P0 = prices.prompt_tokens(c0["u"])
                Bf = min(B, P0)
                actual_floor = seg_cost(prices, c0, 0, Bf)
                r = prices.rates_for(c0["model"], P0) or {}
                mix_rate = sum(mix[k2] * r.get(k2, 0.0) for k2 in mix)
                t["floor_mix"] += Bf * mix_rate - actual_floor
                t["floor_full"] += Bf * r.get("cw1", 0.0) - actual_floor
                t["floor_proj"] += min(Bf, s.fresh_B) * mix_rate - actual_floor
                # brief, if the old session writes it
                t["brief"] += f["L"] * r.get("cr", 0.0) + BRIEF_OUT * r.get("out", 0.0)
            # history removed over the span
            removed_at = {}
            for q in s.reqs[k:end]:
                for m in q["mids"]:
                    c = s.calls[m]
                    P = prices.prompt_tokens(c["u"])
                    rem = s.removed(f, m, P)
                    removed_at[m] = rem
                    if in_period(c["ts"]) and not c["d"].get("unpriced"):
                        t["calls"] += 1
                        t["saved"] += seg_cost(prices, c, B, B + rem)
                        t["saved_cw"] += seg_parts(prices, c, B, B + rem)[1]
            if not in_period(c0["ts"]):
                continue
            rr = reread_tokens(s, dm, k, end)
            if rr is None:
                sensitive_by[kk] += 1
                continue
            t["reread_files"] += len(rr)
            if rr:
                t["reread_starts"] += 1
            span = [m for q in s.reqs[k:end] for m in q["mids"]]
            seen_call = set()
            for m, tok in rr:
                c = s.calls[m]
                if not in_period(c["ts"]):
                    continue
                r = prices.rates_for(c["model"], prices.prompt_tokens(c["u"])) or {}
                j = span.index(m)
                later = sum(1 for m2 in span[j + 1:] if in_period(s.calls[m2]["ts"]))
                cost = tok * r.get("cw1", 0.0) + tok * r.get("cr", 0.0) * later
                if m not in seen_call:
                    seen_call.add(m)
                    P = prices.prompt_tokens(c["u"]) - removed_at.get(m, 0)
                    cost += P * r.get("cr", 0.0) + REREAD_OUT * r.get("out", 0.0)
                t["reread"] += cost
                t["reread_tok"] += tok
            t["reread_known_starts"] += 1
    known = sum(t["reread_known_starts"] for t in tb.values())
    per = sum(t["reread"] for t in tb.values()) / known if known else 0.0
    for kk in set(tb) | set(sensitive_by):
        tb[kk]["reread_sensitive_est"] = per * sensitive_by[kk]
        tb[kk]["sensitive_starts"] = sensitive_by[kk]
    if key is None:
        return tb[None]
    return dict(tb)


def selftest(prices):
    model = "claude-opus-5-5"
    u = {"input_tokens": 100, "cache_read_input_tokens": 1000,
         "cache_creation_input_tokens": 500,
         "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 500},
         "output_tokens": 10}
    c = {"model": model, "u": u, "d": prices.measure(model, u)}
    whole = seg_cost(prices, c, 0, 1600)
    assert abs(whole - c["d"]["prompt_usd"]) < 1e-12, (whole, c["d"]["prompt_usd"])
    r = prices.rates_for(model, 1600)
    assert abs(seg_cost(prices, c, 900, 1100) - (100 * r["cr"] + 100 * r["cw1"])) < 1e-12
    assert abs(seg_cost(prices, c, 1550, 1600) - 50 * r["in"]) < 1e-12
    assert seg_cost(prices, c, 1200, 1200) == 0.0
    assert seg_parts(prices, c, 0, 1600)[1] == 500 * r["cw1"]
    print("selftest ok: positional pricing sums to the call's prompt cost and splits at the "
          "read/write/input boundaries")
    return 0


def load(days, until_s, projects_root):
    """The priced sessions of the window, as main() reports them: a dict of dm, prices,
    sessions, mix (the fresh-start token mix) and mixc, in_period, sk, ek, until, proj_b,
    sdk_b. fresh-nudge-check.py builds on it."""
    dm = load_dm()
    bm, prices = dm.bm, dm.prices
    until = bm.parse_until(until_s)
    start = until - datetime.timedelta(days=days)
    sk = start.strftime("%Y-%m-%dT%H:%M:%S")
    ek = until.strftime("%Y-%m-%dT%H:%M:%S")

    def in_period(tk):
        return dm.in_period(tk, sk, ek)

    found, _ = bm.discover(projects_root, start)
    mains, infos, firsts = [], {}, {}
    for path, kind, rel in found:
        if kind != "main":
            continue
        res = dm.scan_main(path, sk, ek)
        if not res or not res["order"]:
            continue
        firsts[path] = res["order"][0]
        res["_pre_tl"] = {m: list(res["calls"][m]["tl"]) for m in res["order"]}
        res["_pre_reqs"] = {ri: [t[1] for m in r["calls"] for t in res["calls"][m]["tl"]]
                            for ri, r in enumerate(res["reqs"])}
        infos[path] = {} if res["sensitive"] else scan_tools(dm, path)
        res["_project"] = dm.project_of(rel[0])
        mains.append(res)
    mains, _ = dm.drop_copies(mains)
    sessions = [Session(dm, prices, r, infos[r["path"]], firsts[r["path"]]) for r in mains]
    # a project's fresh start: the median first prompt of its sessions started with a brief
    # (no briefing skill loaded), never above the session's own starting context
    sdk_b = defaultdict(list)
    for s in sessions:
        if (s.true_start and s.reqs and s.reqs[0]["kind"] == "sdk"
                and in_period(s.calls[s.res["order"][0]]["ts"])):
            sdk_b[s.res["_project"]].append(s.B)
    proj_b = {k: statistics.median(v) for k, v in sdk_b.items()}
    for s in sessions:
        s.fresh_B = min(s.B, proj_b.get(s.res["_project"], s.B))

    # what real first calls of sessions paid, by token kind: the fresh-start mix
    mixc = Counter()
    for s in sessions:
        if s.true_start:
            c = s.calls[s.res["order"][0]]
            if in_period(c["ts"]) and not c["d"].get("unpriced"):
                for k in ("cr", "cw5", "cw1", "in"):
                    mixc[k] += c["d"][k]
                mixc["n"] += 1
    tot_tok = sum(mixc[k] for k in ("cr", "cw5", "cw1", "in")) or 1
    mix = {k: mixc[k] / tot_tok for k in ("cr", "cw5", "cw1", "in")}
    return {"dm": dm, "prices": prices, "sessions": sessions, "mix": mix, "mixc": mixc,
            "in_period": in_period, "sk": sk, "ek": ek, "until": until,
            "proj_b": proj_b, "sdk_b": sdk_b}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--until", default="2026-12-06T12:45:00")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--all-usage", type=float, default=None,
                    help="all usage in the window, USD; computed with delegation-metrics if absent")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest(load_dm().prices)
    w = load(a.days, a.until, a.projects_root)
    dm, prices, sessions, mix, mixc = w["dm"], w["prices"], w["sessions"], w["mix"], w["mixc"]
    in_period, sk, ek, until = w["in_period"], w["sk"], w["ek"], w["until"]
    proj_b, sdk_b = w["proj_b"], w["sdk_b"]

    # main-thread totals and where cache writes land
    main_prompt = main_usd = 0.0
    pos_check = 0.0
    cw = defaultdict(lambda: [0.0, 0.0, 0.0])   # bucket -> floor, carried, this request
    cwn = Counter()
    hist_all = 0.0
    tok5 = tok1 = 0
    for s in sessions:
        B = s.B
        for q in s.reqs:
            for j, m in enumerate(q["mids"]):
                c = s.calls[m]
                if not in_period(c["ts"]) or c["d"].get("unpriced"):
                    continue
                P = prices.prompt_tokens(c["u"])
                main_prompt += c["d"]["prompt_usd"]
                main_usd += c["d"]["usd"]
                tok5 += c["d"]["cw5"]
                tok1 += c["d"]["cw1"]
                pos_check += seg_cost(prices, c, 0, P)
                if j == 0:
                    if q["first"]:
                        b = "a session's first call"
                    elif q["gap"] is None:
                        b = "first call of a request, gap unknown (fork or resume)"
                    elif q["gap"] > 3600:
                        b = "first call of a request after a gap over 1 hour"
                    elif q["gap"] > 300:
                        b = "first call of a request after a gap of 5 to 60 minutes"
                    else:
                        b = "first call of a request after a gap under 5 minutes"
                else:
                    g = secs(s.calls[q["mids"][j - 1]]["ts"], c["ts"])
                    b = ("a later call, over 1 hour after the one before" if g and g > 3600
                         else "a later call, within the hour")
                Lq = B if q["first"] else max(B, q["L"])
                cw[b][0] += seg_parts(prices, c, 0, min(B, P))[1]
                cw[b][1] += seg_parts(prices, c, B, min(Lq, P))[1]
                cw[b][2] += seg_parts(prices, c, max(Lq, B), P)[1]
                cwn[b] += 1
                if not q["first"]:
                    hist_all += seg_cost(prices, c, B, min(Lq, P))

    all_usage = a.all_usage
    if all_usage is None:
        snap = dm.compute(a.projects_root, a.days, until, 10, 250000)
        all_usage = sum(Counter(d).get("usd", 0.0) for d in snap["models"].values())

    p = print
    p("fresh-session  %s .. %s UTC (%d days); %d main transcripts after dropping copies"
      % (sk, ek, a.days, len(sessions)))
    p(prices.HEADER)
    p("all usage $%.2f; main thread $%.2f (prompt $%.2f); positional pricing re-adds to $%.2f"
      % (all_usage, main_usd, main_prompt, pos_check))
    p("main-thread cache writes: 5-minute %d tokens, 1-hour %d tokens" % (tok5, tok1))
    p("fresh-start token mix (real first calls of %d sessions): read %.1f%%, 1h write %.1f%%, "
      "5m write %.1f%%, uncached %.1f%%" % (mixc["n"], 100 * mix["cr"], 100 * mix["cw1"],
                                             100 * mix["cw5"], 100 * mix["in"]))
    later = [q for s in sessions for q in s.reqs if not q["first"]
             and in_period(s.calls[q["mids"][0]]["ts"])]
    nm = [q["newmsg"] for q in later if q["newmsg"] is not None]
    if nm:
        p("new-message part of a request's first prompt (S - previous prompt - its output): "
          "median %.1fK, p90 %.1fK tokens" % (statistics.median(nm) / 1e3,
                                              statistics.quantiles(nm, n=10)[-1] / 1e3))
    p("fresh start by project (median first prompt of sessions started with a brief): "
      + "; ".join("%s %.0fK (%d)" % (k, proj_b[k] / 1e3, len(sdk_b[k])) for k in sorted(proj_b)))
    p("carried conversation in every later request's calls (floor-split's 'earlier requests', "
      "positional): $%.2f" % hist_all)

    p("")
    p("WHERE CACHE WRITES LAND (main thread; written USD: starting context / carried from "
      "earlier requests / this request)")
    tw = sum(sum(v) for v in cw.values())
    for b in sorted(cw, key=lambda k: -sum(cw[k])):
        v = cw[b]
        p("  %-62s %5d calls  $%7.2f / $%7.2f / $%7.2f" % (b, cwn[b], v[0], v[1], v[2]))
    p("  all cache writes $%.2f (%.1f%% of main-thread prompt cost)" % (tw, 100 * tw / main_prompt))
    rew = cw["first call of a request after a gap over 1 hour"][1]
    p("  carried history re-written at the first call after a gap over 1 hour: $%.2f "
      "(%.1f%% of main-thread prompt cost, %.1f%% of all usage)"
      % (rew, 100 * rew / main_prompt, 100 * rew / all_usage))

    def gap_over(T):
        return lambda s, q: q["gap"] is not None and q["gap"] > T

    def lab(*names):
        return lambda s, q: q["label"] in names

    policies = [
        ("1. every request after the session's first", lambda s, q: True),
        ("2a. requests after a gap over 5 minutes", gap_over(300)),
        ("2b. requests after a gap over 1 hour", gap_over(3600)),
        ("3a. model said new task (offer or new_task)", lab("offer", "new_task")),
        ("3b. model did not say continuation", lambda s, q: q["label"] not in ("continuation",)),
        ("3c. touches files, none touched before", lambda s, q: q["overlap"] == "no overlap"),
        ("3d. gap over 1 hour and no file overlap",
         lambda s, q: q["gap"] is not None and q["gap"] > 3600 and q["overlap"] != "overlap"),
        ("3e. user typed it (not a wrap, command or a parent's follow-up)",
         lambda s, q: q["kind"] in ("human", "queued")),
        ("3f. gap over 1 hour, model did not say continuation",
         lambda s, q: q["gap"] is not None and q["gap"] > 3600 and q["label"] != "continuation"),
        ("3g. gap over 1 hour, model said continuation",
         lambda s, q: q["gap"] is not None and q["gap"] > 3600 and q["label"] == "continuation"),
    ]
    p("")
    p("CASES (fresh start at each picked request; it carries on there until the next pick)")
    p("  %-58s %6s %6s %9s %9s %8s %9s %9s %6s %8s" % (
        "case", "starts", "calls", "history", "floor", "re-read", "net", "net,full", "share",
        "brief"))
    for name, pick in policies:
        t = policy_cost(sessions, dm, prices, pick, mix, in_period)
        rr = t["reread"] + t["reread_sensitive_est"]
        net = t["saved"] - t["floor_mix"] - rr
        net_full = t["saved"] - t["floor_full"] - rr
        p("  %-58s %6d %6d %9.2f %9.2f %8.2f %9.2f %9.2f %5.1f%% %8.2f" % (
            name, t["starts"], t["calls"], t["saved"], t["floor_mix"], rr, net, net_full,
            100 * net / all_usage, t["brief"]))
        n = t["starts"] or 1
        p("  %-58s per start: history $%.2f, floor $%.2f; of the history saved, $%.2f was "
          "re-written to cache; net with the project's started-session size as the fresh "
          "start $%.2f" % ("", t["saved"] / n, t["floor_mix"] / n, t["saved_cw"],
                            t["saved"] - t["floor_proj"] - rr))
        p("  %-58s re-reads: %d files in %d of %d starts read (%.0fK tokens); %d sensitive starts "
          "estimated $%.2f" % ("", t["reread_files"], t["reread_starts"],
                               t["reread_known_starts"], t["reread_tok"] / 1e3,
                               t["sensitive_starts"], t["reread_sensitive_est"]))

    # case 3: how the signals sort the later requests
    p("")
    p("SIGNALS OVER LATER REQUESTS (requests; history saved if each started fresh alone)")
    one = {}
    for s in sessions:
        for q in s.reqs:
            if q["first"]:
                continue
            one[id(q)] = sum(seg_cost(prices, s.calls[m], s.B,
                                      s.B + s.removed(q, m, prices.prompt_tokens(s.calls[m]["u"])))
                             for m in q["mids"] if in_period(s.calls[m]["ts"]))
    for sig in ("label", "overlap", "kind", "gapb"):
        cnt, usd = Counter(), Counter()
        for q in later:
            g = q["gap"]
            q["gapb"] = ("unknown" if g is None else "over 1 h" if g > 3600 else
                         "5 to 60 min" if g > 300 else "under 5 min")
            cnt[q[sig]] += 1
            usd[q[sig]] += one.get(id(q), 0.0)
        p("  by %s: " % sig + "; ".join("%s %d ($%.2f)" % (k, cnt[k], usd[k])
                                         for k in sorted(cnt, key=lambda x: -cnt[x])))
    for a1, a2 in (("label", "overlap"), ("gapb", "label"), ("gapb", "overlap")):
        cross, cusd = Counter(), Counter()
        for q in later:
            cross[(q[a1], q[a2])] += 1
            cusd[(q[a1], q[a2])] += one.get(id(q), 0.0)
        p("  %s x %s: " % (a1, a2) + "; ".join(
            "%s/%s %d ($%.2f)" % (k[0], k[1], v, cusd[k])
            for k, v in sorted(cross.items(), key=lambda x: (x[0][0], -x[1]))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
