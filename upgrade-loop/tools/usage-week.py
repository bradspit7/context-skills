"""usage-week.py -- one usage week on THIS machine, broken down by what drives it.

  python usage-week.py [--flat-weights] [--root <dir>] <start YYYY-MM-DDTHH:MM> <end YYYY-MM-DDTHH:MM>

Shares of API-list USD equivalents priced per call from usage_prices.rates_for(model, prompt_tokens)
by default (never plan-meter percent): per component, per day, per context-size band at each call,
main vs subagent, model, project, top sessions and hours. Pass --flat-weights to use the legacy
flat relative index (usage_prices.FLAT_WEIGHTS) when comparing against pre-2026-12-07 saved
baselines (saved usage-week reports: records, not published). Any model usage_prices.py has no rates for is
named in the output and never priced by guess. Dedup by message.id across files, keep-last (a fork
copies records with the same id). Reads only this machine's transcripts.
"""
import argparse
import collections
import datetime
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.append(HERE)
import usage_prices as prices  # noqa: E402
from usage_records import call_tools, is_idle, transcript_files  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(
        usage="usage-week.py [--flat-weights] [--root DIR] <start YYYY-MM-DDTHH:MM> <end YYYY-MM-DDTHH:MM>  (local time)"
    )
    ap.add_argument("start", help="window start YYYY-MM-DDTHH:MM (local time)")
    ap.add_argument("end", help="window end YYYY-MM-DDTHH:MM (local time)")
    ap.add_argument("--flat-weights", action="store_true",
                    help="use legacy flat relative index from usage_prices.FLAT_WEIGHTS")
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"),
                    help="transcripts projects root (default: ~/.claude/projects)")
    args = ap.parse_args(argv)

    start = datetime.datetime.fromisoformat(args.start)
    end = datetime.datetime.fromisoformat(args.end)
    root = args.root

    recs = {}
    idle_ids = set()
    try:
        for proj, p in transcript_files(root, start.timestamp()):
            sub = "subagents" in os.path.dirname(p).replace("\\", "/")
            with open(p, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"usage"' not in line:
                        continue
                    try:
                        o = json.loads(line)
                    except Exception:
                        continue
                    m = o.get("message") or {}
                    u = m.get("usage")
                    if not u or not m.get("id"):
                        continue
                    ts = o.get("timestamp")
                    if not ts:
                        continue
                    t = datetime.datetime.fromisoformat(
                        ts.replace("Z", "+00:00")
                    ).astimezone().replace(tzinfo=None)
                    if is_idle(call_tools(m)):
                        idle_ids.add(m["id"])
                    if not (start <= t < end):
                        continue
                    # keyed on the message id alone: a fork or resume copies earlier
                    # records into a new file with the same id and usage (Codex call
                    # 20261205-161424-0e599a found 234 such ids, about 1.9% of the index)
                    recs[m["id"]] = (proj, p, sub, t, m.get("model"), u)
    except OSError as exc:
        print(f"INVALID: could not read transcripts under {root}: {exc}", file=sys.stderr)
        return 2

    ctxs_main = []
    comp = collections.Counter()
    day = collections.Counter()
    band = collections.Counter()
    sess = collections.Counter()
    sesscalls = collections.Counter()
    idle_calls = collections.Counter()
    idle_cost = collections.Counter()
    projc = collections.Counter()
    kind = collections.Counter()
    hour = collections.Counter()
    model = collections.Counter()
    unpriced = collections.Counter()
    missing_duration = 0
    priced_n = 0

    for mid, (proj, p, sub, t, mdl, u) in recs.items():
        mdl_id = prices.model_id(mdl)
        d = prices.token_counts(u)
        ctx = d["in"] + d["cw"] + d["cr"]
        list_rt = prices.rates_for(mdl_id, ctx)
        if list_rt is None:
            unpriced[mdl_id] += 1
            if not args.flat_weights:
                continue
        if d["cw_assumed"] and not args.flat_weights:
            missing_duration += 1
            continue
        rt = prices.FLAT_WEIGHTS if args.flat_weights else list_rt
        priced_n += 1
        parts = dict(
            i=d["in"] * rt["in"],
            o=d["out"] * rt["out"],
            c5=d["cw5"] * rt["cw5"],
            c1=d["cw1"] * rt["cw1"],
            r=d["cr"] * rt["cr"],
        )
        cost = sum(parts.values())
        for kk, v in parts.items():
            comp[kk] += v
        b = ("<100K" if ctx < 100e3 else "100-250K" if ctx < 250e3
             else "250-400K" if ctx < 400e3 else "400K+")
        if not sub:
            ctxs_main.append(ctx)
        p29 = proj[21:50] if len(proj) > 21 else proj
        band[b] += cost
        day[t.strftime("%m-%d %a")] += cost
        projc[p29] += cost
        kind["subagent" if sub else "main"] += cost
        model[mdl_id] += cost
        sk = (proj, p)
        sess[sk] += cost
        sesscalls[sk] += 1
        if mid in idle_ids:
            idle_calls[sk] += 1
            idle_cost[sk] += cost
        hour[t.strftime("%m-%d %H")] += cost

    T = sum(comp.values())
    pct = (lambda v: f"{100*v/T:5.1f}%") if T > 0 else (lambda _v: "  n/a")
    mainctx = [c for c in ctxs_main]
    if args.flat_weights:
        print(f"calls={len(recs)}  window {start} .. {end}")
        print(f"weights: {prices.FLAT_LABEL}")
        print(f"total cost index={T/1e6:.1f}M  per call={T/max(1,len(recs))/1e3:.1f}K  "
              f"main calls={len(mainctx)}  mean main context={sum(mainctx)/max(1,len(mainctx))/1e3:.0f}K")
        print(prices.unpriced_line(unpriced, flat=True))
    else:
        unp_n = sum(unpriced.values()) + missing_duration
        print(f"calls={len(recs)} (priced={priced_n}, unpriced={unp_n})  window {start} .. {end}")
        print(f"weights: {prices.LIST_LABEL}")
        if priced_n == 0 and unp_n > 0:
            tot_txt, per_txt = "unpriced", "unpriced"
        else:
            suffix = " + unpriced" if unp_n > 0 else ""
            tot_txt = f"${T:,.2f}{suffix}"
            per_txt = f"${T/max(1,priced_n):,.4f}"
        print(f"total API-list equivalent={tot_txt}  per priced call={per_txt}  "
              f"main calls={len(mainctx)}  mean main context={sum(mainctx)/max(1,len(mainctx))/1e3:.0f}K")
        print(prices.unpriced_line(unpriced, flat=False))
        if missing_duration:
            print(f"estimate unavailable for {missing_duration} call(s) with unknown cache-write duration")

    print("\nCOMPONENT:", ", ".join(f"{k}={pct(v)}" for k, v in comp.most_common()))
    print("\nBY DAY:")
    for k, v in sorted(day.items()):
        print(f"  {k}  {pct(v)}")
    print("\nBY CONTEXT SIZE:")
    for k, v in band.most_common():
        print(f"  {k:9s} {pct(v)}")
    print("\nMAIN vs SUBAGENT:", ", ".join(f"{k}={pct(v)}" for k, v in kind.items()))
    print("MODEL:", ", ".join(f"{k}={pct(v)}" for k, v in model.most_common()))
    print("\nBY PROJECT:")
    for k, v in projc.most_common(10):
        print(f"  {pct(v)}  {k}")
    print("\nTOP TRANSCRIPT FILES (a session's subagents are separate files; project, file, calls):")
    for k, v in sess.most_common(15):
        proj, path = k
        label = proj[21:45] if len(proj) > 21 else proj
        idle = (f"  idle {idle_calls[k]} calls = {pct(idle_cost[k]).strip()} of window"
                if idle_calls[k] else "")
        print(f"  {pct(v)}  {label:24s} {os.path.basename(path)}  {sesscalls[k]} calls{idle}")
    print("\nTOP HOURS:")
    for k, v in hour.most_common(10):
        print(f"  {pct(v)}  {k}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
