"""usage-sessions.py -- one window's usage by SESSION (a main transcript plus its helpers), with
the patterns behind it: idle-wait calls (a Bash/PowerShell call that only echoes or sleeps, or a
polling tool), full re-cache writes (over 100K written in one call), small-output calls, context
bands, the read cost above a context ceiling, each session's first-call floor, the context right
after a compaction, user-started (PCm) vs session-started (PCs) sessions, and main sessions active
per hour. The who-started split reads a session-title convention of the source setup: a title
opening `<device>m` for a session the user started and `<device>s` for one another session
started, where this reads the desktop's `PC` prefix; any other title counts as untitled/other.

  python usage-sessions.py 2026-12-05T15:00 2026-12-06T12:45   (local time)

Same parse as usage-week.py beside it (dedup by message.id, keep last). Each call is priced at
its OWN model's standard list prices, from usage_prices.rates_for(model, prompt tokens): input,
output, 5-minute cache write, 1-hour cache write and cache read, in USD per token (the pricing
delegation-metrics.py uses through usage_prices.measure). No single read weight fits: an Opus 5.5
read is 0.05x its input price, a Fable 5.2 read 0.025x. The total is printed in USD as an
API-list equivalent: not the bill, and not the plan meter. Every share is a share of that priced
total. Every read saving is priced at the call's own cache-read rate: the context ceilings, the
floor, the per-10K figure and the replay's saving. The replay's hand-off overhead is priced at
the rates of the call where the hand-off happens (the helper is assumed to run that model). A
call with no confirmed price (for example `<synthetic>`, or an unknown model id) is counted and
printed by model, and left out of every figure.

Built 2026-12-06 for a usage review in the source repo; until the same day's fix it priced every
call with one relative index (cache read 0.1x input). Reads only this machine's transcripts. The
idle pattern is a regex over the command text, so it is a lower bound.
"""
import json, os, sys, datetime, collections
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.append(HERE)
import usage_prices as prices  # noqa: E402
from usage_records import call_tools, is_idle  # noqa: E402
if len(sys.argv) != 3:
    sys.exit("usage: usage-sessions.py <start YYYY-MM-DDTHH:MM> <end YYYY-MM-DDTHH:MM>  (local time)")
root = os.path.expanduser("~/.claude/projects")
start = datetime.datetime.fromisoformat(sys.argv[1]); end = datetime.datetime.fromisoformat(sys.argv[2])
recs = {}; tools = collections.defaultdict(list); titles = {}; meta = {}; compacts = collections.Counter()
prompts = collections.defaultdict(list)   # main transcript -> times of user records that are not tool results
for proj in os.listdir(root):
    pd = os.path.join(root, proj)
    if not os.path.isdir(pd):
        continue
    for dp, _, fs in os.walk(pd):
        for f in fs:
            if not f.endswith(".jsonl"):
                continue
            p = os.path.join(dp, f)
            try:
                if os.path.getmtime(p) < start.timestamp():
                    continue
            except OSError:
                continue
            parts = os.path.relpath(p, pd).replace("\\", "/").split("/")
            sub = len(parts) > 1
            sess = parts[0] if sub else f[:-6]
            if sub:
                mp = p[:-6] + ".meta.json"
                try:
                    meta[p] = json.load(open(mp, encoding="utf-8"))
                except Exception:
                    meta[p] = {}
            with open(p, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if not sub and '"user"' in line and '"tool_result"' not in line and '"usage"' not in line:
                        try:
                            o = json.loads(line)
                            if o.get("type") == "user" and o.get("timestamp"):
                                prompts[p].append(datetime.datetime.fromisoformat(o["timestamp"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None))
                        except Exception:
                            pass
                        continue
                    if '"custom-title"' in line and not sub:
                        try:
                            titles[sess] = json.loads(line).get("customTitle") or titles.get(sess)
                        except Exception:
                            pass
                        continue
                    if '"compact_boundary"' in line:
                        try:
                            o = json.loads(line)
                            t = datetime.datetime.fromisoformat(o["timestamp"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
                            if start <= t < end:
                                compacts[(proj, sess)] += 1
                        except Exception:
                            pass
                        continue
                    if '"usage"' not in line:
                        continue
                    try:
                        o = json.loads(line)
                    except Exception:
                        continue
                    m = o.get("message") or {}
                    u = m.get("usage"); ts = o.get("timestamp")
                    if not u or not m.get("id") or not ts:
                        continue
                    t = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
                    tools[m["id"]].extend(call_tools(m))
                    if not (start <= t < end):
                        continue
                    recs[m["id"]] = (proj, sess, p, sub, t, m.get("model", "?"), u)

# ---- price each call at its own model's list prices; set aside the calls with no price ----
RATES = {}; unpriced = collections.Counter()
for mid, (proj, sess, p, sub, t, mdl, u) in list(recs.items()):
    rt = prices.rates_for(mdl, prices.prompt_tokens(u))
    if rt is None:
        unpriced[mdl] += 1
        del recs[mid]
    else:
        RATES[mid] = rt

def cost_of(u, rt):
    """Per-key USD of one call at its own rates, its context, its output and its cache write."""
    d = prices.token_counts(u)
    parts = {k: d[k] * rt[k] for k in prices.KEYS}
    return parts, d["in"] + d["cw"] + d["cr"], d["out"], d["cw"]

S = collections.defaultdict(lambda: collections.Counter())
files = collections.defaultdict(lambda: collections.Counter())
pat = collections.Counter(); T = 0.0
thr_save = collections.Counter(); per10k_main = 0.0
by_model = collections.defaultdict(collections.Counter)
for mid, (proj, sess, p, sub, t, mdl, u) in recs.items():
    rt = RATES[mid]
    parts, ctx, out, cw = cost_of(u, rt); c = sum(parts.values()); T += c
    by_model[mdl]["calls"] += 1; by_model[mdl]["usd"] += c
    key = (proj, sess)
    s = S[key]; s["cost"] += c; s["calls"] += 1
    s["sub_cost" if sub else "main_cost"] += c; s["sub_calls" if sub else "main_calls"] += 1
    if not sub:
        s["main_ctx_sum"] += ctx; s["main_ctx_max"] = max(s["main_ctx_max"], ctx)
        per10k_main += 10_000 * rt["cr"]
    s["read"] += parts["cr"]; s["write"] += parts["cw1"] + parts["cw5"]; s["out"] += parts["out"]
    fk = (proj, sess, p); fc = files[fk]; fc["cost"] += c; fc["calls"] += 1; fc["ctx_sum"] += ctx; fc["ctx_max"] = max(fc["ctx_max"], ctx)
    tl = tools.get(mid, [])
    idle = is_idle(tl)
    if idle:
        s["idle_cost"] += c; s["idle_calls"] += 1; fc["idle_calls"] += 1; fc["idle_cost"] += c; pat["idle-wait calls"] += c
    if cw > 100_000:
        s["recache_cost"] += parts["cw1"] + parts["cw5"]; s["recache_n"] += 1; pat["full re-cache writes (>100K written in one call)"] += parts["cw1"] + parts["cw5"]
    if out < 300:
        s["small_cost"] += c; pat["small-output calls (<300 out)"] += c
    pat["subagent" if sub else "main"] += c
    if any(n == "Agent" or n == "Task" for n, _ in tl):
        s["agent_spawns"] += sum(1 for n, _ in tl if n in ("Agent", "Task"))
    if any(n == "Workflow" for n, _ in tl):
        s["workflows"] += 1
    for th in (150_000, 200_000, 250_000):
        thr_save[(sub, th)] += max(0, (u.get("cache_read_input_tokens", 0) or 0) - th) * rt["cr"]
    hb = "<100K" if ctx < 100e3 else "100-250K" if ctx < 250e3 else "250-400K" if ctx < 400e3 else "400K+"
    pat["ctx " + hb] += c
    if not sub:
        files[fk]["main"] = 1

if T <= 0:
    sys.exit("no priced calls in the window: nothing to share out (unpriced calls by model: %s)" % dict(unpriced))
pct = lambda v: f"{100*v/T:5.1f}%"
main_calls = sum(s["main_calls"] for s in S.values())
print(f"window {start}..{end}  priced calls={len(recs)}  unpriced calls={sum(unpriced.values())}  sessions={len(S)}  total=${T:,.2f}")
print("  " + prices.HEADER)
print("  " + prices.SCOPE)
print("  " + prices.WRITE_ASSUMPTION)
print("  by model: " + ", ".join(f"{m} {v['calls']} calls ${v['usd']:,.2f} ({pct(v['usd']).strip()})"
                                for m, v in sorted(by_model.items(), key=lambda kv: -kv[1]["usd"])))
print("  unpriced (no confirmed list price; left out of every figure): "
      + (", ".join(f"{m} {n} calls" for m, n in unpriced.most_common()) or "none"))
print("  mean main-thread context per call: %.0fK over %d main-thread calls" % (
    sum(s["main_ctx_sum"] for s in S.values()) / (main_calls or 1) / 1e3, main_calls))
print("\nPATTERNS (overlapping, share of the priced USD total):")
for k, v in sorted(pat.items(), key=lambda kv: -kv[1]):
    print(f"  {pct(v)}  {k}")
print("\nREAD COST ABOVE A CONTEXT CEILING (what keeping every call at or under the ceiling would have removed, read component only):")
for th in (150_000, 200_000, 250_000):
    print(f"  ceiling {th//1000}K: main {pct(thr_save[(False, th)])}  helpers {pct(thr_save[(True, th)])}")
print("\nSESSIONS (main + its helpers), top 20:")
print("  share  main%  help%  calls(m/h)  meanCtxM maxCtxM  idle%  recache%  small%  spawns wf cmp  project | title")
for key, s in sorted(S.items(), key=lambda kv: -kv[1]["cost"])[:20]:
    proj, sess = key
    mc = s["main_calls"] or 1
    print(f"  {pct(s['cost'])} {pct(s['main_cost'])} {pct(s['sub_cost'])}  {s['main_calls']:4d}/{s['sub_calls']:<4d}  {s['main_ctx_sum']/mc/1e3:6.0f}K {s['main_ctx_max']/1e3:6.0f}K  "
          f"{100*s['idle_cost']/s['cost']:4.0f}%  {100*s['recache_cost']/s['cost']:5.0f}%  {100*s['small_cost']/s['cost']:5.0f}%  {s['agent_spawns']:4d} {s['workflows']:2d} {compacts[key]:3d}  "
          f"{proj[21:48]} {sess[:8]} | {titles.get(sess, '?')}")
print("\nTOP HELPER FILES, top 12:")
for fk, fc in sorted(((k, v) for k, v in files.items() if not v.get('main')), key=lambda kv: -kv[1]["cost"])[:12]:
    m = meta.get(fk[2], {})
    print(f"  {pct(fc['cost'])}  {fc['calls']:4d} calls  meanCtx {fc['ctx_sum']/fc['calls']/1e3:4.0f}K max {fc['ctx_max']/1e3:4.0f}K  idle {fc['idle_calls']} calls={pct(fc['idle_cost'])} ({100*fc['idle_cost']/fc['cost']:.0f}% of its own)  "
          f"{m.get('agentType','?')}/{m.get('model','?')} '{m.get('description','')[:50]}'  parent {fk[1][:8]} {fk[0][21:48]}")

# ---- floor and post-compact sizes, who-started split, concurrency ----
import statistics
byfile = collections.defaultdict(list)
for mid, (proj, sess, p, sub, t, mdl, u) in recs.items():
    parts, ctx, out, cw = cost_of(u, RATES[mid])
    byfile[(p, sub)].append((t, ctx, sum(parts.values()), sess, RATES[mid]["cr"]))
firsts_main, firsts_sub, post = [], [], []
floor_read = collections.Counter()
for (p, sub), L in byfile.items():
    L.sort()
    f0 = L[0][1]
    (firsts_sub if sub else firsts_main).append(f0)
    for a, b in zip(L, L[1:]):
        if a[1] - b[1] > 100_000:
            post.append(b[1])
    if not sub:
        floor = min(x[1] for x in L)
        floor_read["floor"] += sum(min(x[1], floor) * x[4] for x in L)
print("\nFIRST-CALL CONTEXT  main sessions: median %.0fK (n=%d)   helpers: median %.0fK (n=%d)" % (
    statistics.median(firsts_main)/1e3 if firsts_main else 0, len(firsts_main), statistics.median(firsts_sub)/1e3 if firsts_sub else 0, len(firsts_sub)))
print("CONTEXT RIGHT AFTER A DROP OF >100K (compaction): median %.0fK  n=%d" % (statistics.median(post)/1e3 if post else 0, len(post)))
print("READ COST OF EACH MAIN SESSION'S OWN MINIMUM CONTEXT (the floor paid on every call): %s" % pct(floor_read["floor"]))
print("EACH 10K TOKENS OFF EVERY MAIN-THREAD CALL'S CONTEXT (read at each call's own rate): %s  ($%.2f)" % (
    pct(per10k_main).strip(), per10k_main))
who = collections.Counter()
for (proj, sess), s in S.items():
    ti = titles.get(sess) or ""
    k = "user-started PCm" if ti.startswith("PCm") else "started PCs" if ti.startswith("PCs") else "untitled/other"
    who[k + " main"] += s["main_cost"]; who[k + " helpers"] += s["sub_cost"]
print("\nBY WHO STARTED THE SESSION:"); [print(f"  {pct(v)}  {k}") for k, v in who.most_common()]
act = collections.defaultdict(set)
for mid, (proj, sess, p, sub, t, mdl, u) in recs.items():
    if not sub:
        act[t.strftime("%m-%d %H")].add(sess)
print("\nMAIN SESSIONS ACTIVE PER HOUR:", " ".join(f"{h[6:]}h:{len(v)}" for h, v in sorted(act.items())))

# ---- policy replay: step in at the 10th tool call of one main-thread request ----
# A request is the span after a user record that is not a tool result (a user prompt, a
# host-sent note or a task notification). At every 10th tool-calling reply, if the context is
# above CEIL, the policy hands the rest of the request to a lean helper starting at H0. The
# saving is the read of the context the helper does not carry, min(ctx, c0) - H0 per later
# call (so a compaction mid-request is not over-counted), read at that call's own cache-read
# rate, minus a handover priced at the hand-off call's rates: the helper's first write (H0 at
# the 1-hour write rate, the helper assumed to run the same model), three parent calls reading
# c0, a 2K brief at the output rate and a 1.2K result at the 1-hour write rate. It assumes every
# refused run is handed out: an upper bound for the policy, not the behaviour.
# ELIGIBLE runs use only tools a lean-builder has (plus task-list and tool-search calls).
import bisect
H0, CEIL = 14_000, 200_000
LEAN_TOOLS = {"Read", "Grep", "Glob", "Edit", "Write", "Bash", "PowerShell", "NotebookEdit"}
NEUTRAL = {"mcp__ccd_turn__update_plan", "mcp__ccd_turn__wrap_up", "ToolSearch"}
READ_ONLY = {"Read", "Grep", "Glob"}
mainfile = collections.defaultdict(list)
for mid, (proj, sess, p, sub, t, mdl, u) in recs.items():
    if not sub:
        parts, ctx, out, cw = cost_of(u, RATES[mid])
        mainfile[p].append((t, ctx, sum(parts.values()), mid, RATES[mid]))
rep = collections.Counter(); single = multi = 0; blockers = collections.Counter()
for p, L in mainfile.items():
    L.sort()
    pt = sorted(prompts.get(p, []))
    reqs = collections.defaultdict(list)
    for x in L:
        reqs[bisect.bisect_right(pt, x[0])].append(x)
    for G in reqs.values():
        prev_ro = False
        for x in G:
            names = [n for n, _ in tools.get(x[3], [])]
            if names:
                single += len(names) == 1; multi += len(names) > 1
            ro = bool(names) and set(names) <= READ_ONLY
            if ro and prev_ro:
                rep["batch_ub"] += x[1] * x[4]["cr"]
            prev_ro = ro
        n = 0; h = None
        for i, x in enumerate(G):
            if tools.get(x[3]):
                n += 1
                if n % 10 == 0 and x[1] > CEIL:
                    h = i; break
        if h is None:
            continue
        rest = G[h:]; c0 = G[h][1]; r0 = G[h][4]
        used = {nm for x in rest for nm, _ in tools.get(x[3], [])} - NEUTRAL
        key = "elig" if used <= LEAN_TOOLS else "inel"
        save = sum(max(0, min(x[1], c0) - H0) * x[4]["cr"] for x in rest)
        over = H0 * r0["cw1"] + 3 * c0 * r0["cr"] + 2000 * r0["out"] + 1200 * r0["cw1"]
        if key == "inel":
            for nm in used - LEAN_TOOLS:
                blockers[nm.split("__")[1] if nm.startswith("mcp__") else nm] += sum(x[2] for x in rest)
        rep[key + "_n"] += 1; rep[key + "_actual"] += sum(x[2] for x in rest); rep[key + "_net"] += save - over
print("\nREPLAY: hand the rest of a main-thread request to a lean helper at its 10th tool call above %dK" % (CEIL // 1000))
for k in ("elig", "inel"):
    print(f"  {'file/shell tools only' if k == 'elig' else 'uses other tools   '}: runs {rep[k+'_n']:4d}  cost after the hand-off {pct(rep[k+'_actual'])}  net saving {pct(rep[k+'_net'])}")
print("  what puts the other runs out of a lean-builder's reach (tool or MCP server; cost after the hand-off of runs using it):",
      ", ".join(f"{k} {pct(v)}" for k, v in blockers.most_common(10)))
print(f"  replies that called one tool: {single}, more than one: {multi}")
print(f"  read-only reply right after a read-only reply in the same request (upper bound for batching them): {pct(rep['batch_ub'])}")
