"""tool-output-scan.py -- which tool OUTPUTS put the most tokens into context, and what re-reading them cost.

  python tool-output-scan.py [--flat-weights] [--root <dir>] <start YYYY-MM-DDTHH:MM> <end YYYY-MM-DDTHH:MM> [project-substring]

Walks ~/.claude/projects/**/*.jsonl the way usage-week.py does (same window, same
dedup of calls by message.id keep-last, same main/subagent split) and pairs each
tool_use block with its tool_result (by tool_use_id). For every result it measures the
text characters and counts image blocks separately (image tokens are estimated from the
image header: pixels/750 after the API's resize, capped ~1600). A token that enters
context is re-read on every later call until the session compacts or ends, so each
result also gets a re-read figure:

  later calls L  = assistant calls (distinct message.id, in the window, owned by this
                   file) after the result in the same transcript, stopping at a
                   compact_boundary record
  exposure       = result tokens x L                       (the brief's definition)
  cache reads    = result tokens x max(L-1, 0)             (the call right after the
                   result writes it to the cache; only the calls after that read it)

Tokens are ESTIMATED at 3.5 characters per token for text. Cache-read shares divide
by the week's actual cache_read_input_tokens (the same deduped calls usage-week.py
uses). Call totals are priced per model via usage_prices.rates_for(model, prompt_tokens)
by default (or usage_prices.FLAT_WEIGHTS under --flat-weights); any model lacking rates
in usage_prices.py is named in the output and never priced by guess. To say what the
rest of the cache reads are, the same re-read arithmetic is applied to two more things:
each call's own output (exact: usage.output_tokens, which includes thinking, so an upper
bound for later context) and the user's text blocks (characters / 3.5), and the first
call of each file is taken as the fixed starting context. Whatever is left (hook and
attachment injections, skill text, compaction summaries, rounding) is reported as the
remainder, not itemised.

Read-only: touches no transcript. Results from before the window still count toward
re-read cost when a later call falls inside the window (they are in context), but
result counts and size percentiles use only results timestamped inside it.

Limits: a rewind branch (abandoned turns) is read as if still in context; a result
shown to the model truncated is measured as stored (the preview); a fork copy of earlier
records is deduped by tool_use_id for counts and by call ownership for re-reads.
"""
import argparse
import base64
import collections
import datetime
import json
import math
import os
import re
import struct
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.append(HERE)
import usage_prices as prices  # noqa: E402
from usage_records import transcript_files  # noqa: E402

CPT = 3.5  # characters per token (estimate)


def local_ts(ts):
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)


def project_of(dirname):
    """Folded project name: strip the drive prefix, fold worktree dirs into their parent.
    The prefix is CLAUDE_PROJECTS_PREFIX, the encoded projects root (for example
    "C--Users-me-code-"); unset, nothing is stripped."""
    n = dirname
    prefix = os.environ.get("CLAUDE_PROJECTS_PREFIX", "")
    if prefix and n.startswith(prefix):
        n = n[len(prefix):]
    wt = "--claude-worktrees-" in n
    return n.split("--claude-worktrees-")[0], wt


def img_tokens(b64):
    """Estimate tokens for a base64 image from its header (PNG/JPEG); 1000 when unreadable."""
    try:
        n = min(len(b64), 131072)
        n -= n % 4
        head = base64.b64decode(b64[:n])
    except Exception:
        return 1000
    w = h = None
    if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
        w, h = struct.unpack(">II", head[16:24])
    elif head[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(head):
            if head[i] != 0xFF:
                i += 1
                continue
            mk = head[i + 1]
            if mk == 0xFF:
                i += 1
                continue
            if 0xC0 <= mk <= 0xCF and mk not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", head[i + 5:i + 9])
                break
            if mk in (0xD8, 0x01) or 0xD0 <= mk <= 0xD7:
                i += 2
                continue
            i += 2 + struct.unpack(">H", head[i + 2:i + 4])[0]
    if not w or not h:
        return 1000
    long_edge = max(w, h)
    if long_edge > 1568:
        s = 1568 / long_edge
        w, h = w * s, h * s
    if w * h > 1.15e6:
        s = math.sqrt(1.15e6 / (w * h))
        w, h = w * s, h * s
    return min(1600, int(w * h / 750))


def bash_prog(cmd):
    """Leading program of a shell command (git/gh/npm/npx keep their subcommand)."""
    c = (cmd or "").strip()
    for _ in range(4):  # drop leading `cd x &&`
        if c.startswith("cd ") and "&&" in c:
            c = c.split("&&", 1)[1].strip()
        elif c.startswith("cd ") and ";" in c:
            c = c.split(";", 1)[1].strip()
        else:
            break
    toks = c.split()
    while toks and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]):
        toks.pop(0)
    if not toks:
        return "(variable assignments / empty)"
    t0 = toks[0]
    if any(ch in t0 for ch in "\"';(){}$`") or t0 in ("for", "while", "if", "do", "done", "then", "{"):
        return "(shell loop / quoted / compound)" if t0 in ("for", "while", "if") or t0[0] in "({" else "(shell variables / quoted)"
    p = os.path.basename(t0.replace("\\", "/")).lower()
    if p.endswith(".exe"):
        p = p[:-4]
    if p in ("git", "gh", "npm", "npx", "pnpm") and len(toks) > 1:
        sub = toks[1] if not toks[1].startswith("-") else (toks[2] if len(toks) > 2 else "")
        return f"{p} {sub}".strip()
    return p


_UUID_RE = re.compile(r"^mcp__([0-9a-f]{8})-[0-9a-f-]{27}__")


def nm(key, width):
    """Display name: connector uuid servers shortened to their first 8 hex digits."""
    return _UUID_RE.sub(lambda m: f"mcp__{m.group(1)}__", key)[:width]


def group_of(name):
    """One row per MCP server; built-in tools keep their own name."""
    if name.startswith("mcp__"):
        srv = _UUID_RE.sub(lambda m: f"mcp__{m.group(1)}__", name).split("__")[1]
        return "mcp server " + srv
    return name


BROWSER_WORDS = ("playwright", "chrome", "claude_browser", "computer-use", "computer_use")
BANDS = [("<2K", 2000), ("2-10K", 10000), ("10-30K", 30000), ("30K+", float("inf"))]


def rtok(res):
    return res["chars"] / CPT, res["itok"]


def band_of(tok):
    for nm_, hi in BANDS:
        if tok < hi:
            return nm_


def newagg():
    return dict(n=0, sizes=[], txt=0.0, img=0.0, nimg=0, expo_t=0.0, expo_i=0.0, reads_t=0.0, reads_i=0.0)


def pct(xs, q):
    if not xs:
        return 0
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def M(x):
    return f"{x/1e6:,.1f}M" if abs(x) >= 1e6 else f"{x/1e3:,.1f}K"


def main(argv=None):
    ap = argparse.ArgumentParser(
        usage="tool-output-scan.py [--flat-weights] [--root DIR] <start YYYY-MM-DDTHH:MM> <end YYYY-MM-DDTHH:MM> [project-substring]  (local time)"
    )
    ap.add_argument("start", help="window start YYYY-MM-DDTHH:MM (local time)")
    ap.add_argument("end", help="window end YYYY-MM-DDTHH:MM (local time)")
    ap.add_argument("project", nargs="?", default=None, help="optional project substring filter")
    ap.add_argument("--flat-weights", action="store_true",
                    help="use legacy flat relative index from usage_prices.FLAT_WEIGHTS")
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"),
                    help="transcripts projects root (default: ~/.claude/projects)")
    args = ap.parse_args(argv)

    start = datetime.datetime.fromisoformat(args.start)
    end = datetime.datetime.fromisoformat(args.end)
    pfilter = args.project
    root = args.root

    # ---------------------------------------------------------------- pass 1: parse
    files = []  # (path, proj, wt, sub)
    try:
        for proj, p in transcript_files(root, start.timestamp(), pfilter, ordered=True):
            pn, wt = project_of(proj)
            files.append((p, pn, wt, "subagents" in os.path.dirname(p).replace("\\", "/")))
    except OSError as exc:
        print(f"INVALID: could not read transcripts under {root}: {exc}", file=sys.stderr)
        return 2

    recs = {}        # message.id -> (file index, usage, model)  keep-last, window only
    results = {}     # tool_use_id -> dict (first occurrence)
    file_events = []  # per file: list of events
    file_first_mid = []
    nparse = 0
    for fi, (p, pn, wt, sub) in enumerate(files):
        events = []
        pending = {}  # tool_use_id -> (name, subkey, path)
        first_mid = None
        seen_mid = set()
        with open(p, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.startswith('{"parentUuid"'):
                    continue
                if '"attachment":{' in line[:300]:
                    continue  # attachments are not itemised (see docstring)
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                nparse += 1
                t = o.get("type")
                if t == "system":
                    if o.get("subtype") == "compact_boundary":
                        events.append(("B",))
                    continue
                m = o.get("message") or {}
                if t == "assistant":
                    mid = m.get("id")
                    if not mid:
                        continue
                    if first_mid is None:
                        first_mid = mid
                    if mid not in seen_mid:
                        seen_mid.add(mid)
                        events.append(("C", mid))
                    u = m.get("usage")
                    ts = o.get("timestamp")
                    if u and ts:
                        tt = local_ts(ts)
                        if start <= tt < end:
                            recs[mid] = (fi, u, m.get("model"))
                    c = m.get("content")
                    if isinstance(c, list):
                        for b in c:
                            if isinstance(b, dict) and b.get("type") == "tool_use":
                                name = b.get("name", "?")
                                inp = b.get("input") or {}
                                sk = ""
                                path_ = ""
                                if name == "Bash":
                                    sk = bash_prog(inp.get("command", ""))
                                elif name == "Read":
                                    path_ = str(inp.get("file_path", ""))
                                    ext = os.path.splitext(path_)[1].lower() or "(none)"
                                    lim = "limit" if (inp.get("limit") or inp.get("offset")) else "whole"
                                    sk = f"{ext} {lim}"
                                elif name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                                    events.append(("E", str(inp.get("file_path") or inp.get("notebook_path") or "")))
                                pending[b.get("id")] = (name, sk, path_)
                elif t == "user":
                    c = m.get("content")
                    uch = 0
                    if isinstance(c, str):
                        uch = len(c)
                    elif isinstance(c, list):
                        for b in c:
                            if isinstance(b, dict) and b.get("type") == "text":
                                uch += len(b.get("text") or "")
                    if uch:
                        events.append(("U", uch))
                    if not isinstance(c, list):
                        continue
                    ts = o.get("timestamp")
                    tt = local_ts(ts) if ts else None
                    for b in c:
                        if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                            continue
                        tid = b.get("tool_use_id")
                        cc = b.get("content")
                        chars = 0
                        nimg = 0
                        itok = 0
                        if isinstance(cc, str):
                            chars = len(cc)
                        elif isinstance(cc, list):
                            for x in cc:
                                if not isinstance(x, dict):
                                    continue
                                xt = x.get("type")
                                if xt == "text":
                                    chars += len(x.get("text") or "")
                                elif xt == "image":
                                    nimg += 1
                                    itok += img_tokens((x.get("source") or {}).get("data") or "")
                        if tid not in results:
                            name, sk, path_ = pending.get(tid, ("(unmatched)", "", ""))
                            results[tid] = dict(name=name, sk=sk, path=path_, chars=chars, nimg=nimg, itok=itok, ts=tt,
                                                proj=pn, wt=wt, sub=sub, fi=fi,
                                                inwin=bool(tt and start <= tt < end))
                        events.append(("R", tid))
        file_events.append(events)
        file_first_mid.append(first_mid)

    # ---------------------------------------------------------------- totals (same as usage-week.py)
    tot_r = 0
    cost = 0.0
    priced_n = 0
    unpriced = collections.Counter()
    missing_duration = 0
    ctx_by_mid = {}
    out_by_mid = {}
    for mid, (fi, u, mdl) in recs.items():
        mdl_id = prices.model_id(mdl)
        d = prices.token_counts(u)
        ctx = d["in"] + d["cw"] + d["cr"]
        tot_r += d["cr"]
        ctx_by_mid[mid] = ctx
        out_by_mid[mid] = d["out"]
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
        cost += sum(d[k] * rt[k] for k in prices.KEYS)
    owner = {mid: v[0] for mid, v in recs.items()}

    # ---------------------------------------------------------------- pass 2: re-read exposure
    agg = collections.defaultdict(newagg)
    by_proj = collections.defaultdict(lambda: collections.defaultdict(float))  # proj -> tool -> cache-read tokens
    by_kind = collections.defaultdict(lambda: collections.defaultdict(float))  # main/sub -> tool -> cache-read tokens
    sub_agg = collections.defaultdict(lambda: dict(n=0, sizes=[], reads=0.0, expo=0.0))  # (tool, subkey)
    band_exp = collections.defaultdict(lambda: collections.defaultdict(float))
    band_n = collections.defaultdict(lambda: collections.defaultdict(int))
    read_paths = collections.defaultdict(lambda: dict(n=0, tok=0.0, reads=0.0, dup_n=0, dup_reads=0.0))
    state = dict(pre_window_reads=0.0, prefix_reads=0.0, prefix_files=0, n_calls=0, out_reads=0.0, user_reads=0.0,
                 user_tok=0.0, dup_reads_total=0.0)
    prefix_by_kind = collections.defaultdict(lambda: [0.0, 0, 0.0])  # kind -> [reads, files, first-call ctx sum]
    calib = []  # (estimated context, actual context, kind) per call, files without compaction
    proj_reads_total = collections.defaultdict(float)  # project -> its own cache-read tokens

    # result-level stats, once per tool_use_id, window only
    for tid, res in results.items():
        if not res["inwin"]:
            continue
        key = res["name"]
        a = agg[key]
        tt, it = rtok(res)
        a["n"] += 1
        a["sizes"].append(tt + it)
        a["txt"] += tt
        a["img"] += it
        a["nimg"] += res["nimg"]
        if key in ("Bash", "Read"):
            s = sub_agg[(key, res["sk"])]
            s["n"] += 1
            s["sizes"].append(tt + it)
        band_n[key][band_of(tt + it)] += 1
        if key == "Read" and res["path"]:
            rp = read_paths[res["path"]]
            rp["n"] += 1
            rp["tok"] += tt + it

    for fi, events in enumerate(file_events):
        p, pn, wt, sub = files[fi]
        kind = "subagent" if sub else "main"
        cnt = 0
        counted = set()
        active = []  # (kind, ref, count at entry, tokens, dup)
        seen_r = set()
        seen_paths = set()  # Read paths read in this segment and not edited since
        first_ctx = None    # calibration: the file's first call, when it is ours
        run_res = run_out = run_user = 0.0
        compacted = False

        def close():
            for k, ref, c0, tokv, dup in active:
                L = cnt - c0
                if L <= 0:
                    continue
                rd = max(L - 1, 0)
                if k == "o":
                    state["out_reads"] += tokv * rd
                    continue
                if k == "u":
                    state["user_reads"] += tokv * rd
                    state["user_tok"] += tokv
                    continue
                res = results[ref]
                tt, it = rtok(res)
                key = res["name"]
                a = agg[key]
                a["expo_t"] += tt * L
                a["expo_i"] += it * L
                a["reads_t"] += tt * rd
                a["reads_i"] += it * rd
                tot = (tt + it) * rd
                by_proj[pn][key] += tot
                by_kind[kind][key] += tot
                band_exp[key][band_of(tt + it)] += tot
                if key in ("Bash", "Read"):
                    s = sub_agg[(key, res["sk"])]
                    s["reads"] += tot
                    s["expo"] += (tt + it) * L
                if key == "Read" and res["path"]:
                    rp = read_paths[res["path"]]
                    rp["reads"] += tot
                    if dup:
                        rp["dup_n"] += 1
                        rp["dup_reads"] += tot
                        state["dup_reads_total"] += tot
                if not res["inwin"]:
                    state["pre_window_reads"] += tot

        for ev in events:
            k = ev[0]
            if k == "C":
                if owner.get(ev[1]) == fi and ev[1] not in counted:
                    counted.add(ev[1])
                    cnt += 1
                    active.append(("o", None, cnt, out_by_mid[ev[1]], False))
                    if cnt == 1 and ev[1] == file_first_mid[fi]:
                        first_ctx = ctx_by_mid[ev[1]]
                    elif first_ctx is not None and not compacted:
                        calib.append((first_ctx + run_res + run_out + run_user, ctx_by_mid[ev[1]], kind))
                    run_out += out_by_mid[ev[1]]
                    proj_reads_total[pn] += recs[ev[1]][1].get("cache_read_input_tokens", 0) or 0
            elif k == "R":
                if ev[1] in seen_r:
                    continue
                seen_r.add(ev[1])
                res = results[ev[1]]
                dup = False
                if res["name"] == "Read" and res["path"]:
                    dup = res["path"] in seen_paths
                    seen_paths.add(res["path"])
                active.append(("r", ev[1], cnt, 0.0, dup))
                run_res += (res["chars"] / CPT) + res["itok"]
            elif k == "U":
                if cnt >= 1:
                    active.append(("u", None, cnt, ev[1] / CPT, False))
                    run_user += ev[1] / CPT
            elif k == "E":
                seen_paths.discard(ev[1])
            else:  # compact_boundary
                close()
                active = []
                seen_paths = set()
                compacted = True
        close()
        state["n_calls"] += cnt
        # fixed starting context: the first call of the file, when that call is in the window and ours
        fm = file_first_mid[fi]
        if fm is not None and owner.get(fm) == fi and cnt > 1:
            pr = prefix_by_kind[kind]
            pr[0] += ctx_by_mid[fm] * (cnt - 1)
            pr[1] += 1
            pr[2] += ctx_by_mid[fm]
            state["prefix_reads"] += ctx_by_mid[fm] * (cnt - 1)
            state["prefix_files"] += 1

    # ---------------------------------------------------------------- report
    P = lambda x: f"{100*x/max(1,tot_r):.1f}%"
    tot_reads_all = sum(a["reads_t"] + a["reads_i"] for a in agg.values())
    n_res = sum(a["n"] for a in agg.values())
    print(f"tool-output-scan  window {start} .. {end}  (local time)  transcript files={len(files)}  records parsed={nparse:,}")
    print(f"weights: {prices.FLAT_LABEL if args.flat_weights else prices.LIST_LABEL}")
    print(f"estimate: text tokens = characters / {CPT}; image tokens from the image header (pixels/750, capped ~1600). All token figures are estimates.")
    if args.flat_weights:
        print(f"calls={len(recs):,} (owned & counted here={state['n_calls']:,})  cost index={cost/1e6:.1f}M (usage-week.py --flat-weights reports the same figures on the same window)")
        print(prices.unpriced_line(unpriced, flat=True))
    else:
        unp_n = sum(unpriced.values()) + missing_duration
        if priced_n == 0 and unp_n > 0:
            cost_txt = "unpriced"
        else:
            cost_txt = f"${cost:,.2f}" + (" + unpriced" if unp_n > 0 else "")
        print(f"calls={len(recs):,} (priced={priced_n:,}, unpriced={unp_n:,}; owned & counted here={state['n_calls']:,})  "
              f"API-list equivalent={cost_txt} (usage-week.py reports the same figures on the same window)")
        print(prices.unpriced_line(unpriced, flat=False))
        if missing_duration:
            print(f"estimate unavailable for {missing_duration} call(s) with unknown cache-write duration")
    print(f"total cache-read tokens in window = {M(tot_r)}  ({tot_r:,})")
    print(f"tool results seen: {len(results):,} unique ({n_res:,} timestamped inside the window); tool_use_ids unmatched to a tool name: {agg['(unmatched)']['n']}")

    print("\nWHAT THE WEEK'S CACHE READS ARE MADE OF (estimate; the rows add to 100%)")
    other = tot_r - tot_reads_all - state["prefix_reads"] - state["out_reads"] - state["user_reads"]
    rows = [
        ("tool results (every tool, text + images)", tot_reads_all),
        ("fixed starting context (first call of each file, re-read on every later call)", state["prefix_reads"]),
        ("the assistant's own output (thinking + text + tool-call inputs; exact tokens, upper bound)", state["out_reads"]),
        ("the user's text blocks (typed prompts, injected reminders, skill text, compaction summaries)", state["user_reads"]),
        ("remainder (attachment/hook injections, files re-injected after compaction, rounding)", other),
    ]
    for lab, v in rows:
        print(f"  {P(v):>6s}  {M(v):>9s}  {lab}")
    print(f"  (results from before the window that were still in context: {M(state['pre_window_reads'])})")
    for kd in ("main", "subagent"):
        pr = prefix_by_kind[kd]
        if pr[1]:
            print(f"  starting context, {kd}: {pr[1]} files, average first call {pr[2]/pr[1]/1e3:.0f}K tokens, re-read {M(pr[0])} = {P(pr[0])}")

    ranked = sorted(agg.items(), key=lambda kv: -(kv[1]["expo_t"] + kv[1]["expo_i"]))
    print("\nTOP 15 TOOLS BY RE-READ COST   (exposure = result tokens x later calls; cache-read share uses later calls minus 1)")
    hdr = f"{'tool':62s} {'results':>7s} {'median':>8s} {'p90':>8s} {'total':>9s} {'imgs':>5s} {'exposure':>10s} {'cache-read':>10s} {'share':>6s} {'cum':>6s}"
    print(hdr)
    print("-" * len(hdr))
    cum = 0.0
    for key, a in ranked[:15]:
        rd = a["reads_t"] + a["reads_i"]
        cum += rd
        print(f"{nm(key,62):62s} {a['n']:7d} {pct(a['sizes'],.5):8.0f} {pct(a['sizes'],.9):8.0f} {M(a['txt']+a['img']):>9s} {a['nimg']:5d} "
              f"{M(a['expo_t']+a['expo_i']):>10s} {M(rd):>10s} {100*rd/max(1,tot_r):5.1f}% {100*cum/max(1,tot_r):5.1f}%")
    print("(median / p90 = tokens per result; total = tokens entering context; exposure and cache-read in tokens)")
    rest = ranked[15:]
    rest_reads = sum(a["reads_t"] + a["reads_i"] for _, a in rest)
    print(f"all other {len(rest)} tools together: {M(rest_reads)} cache-read tokens = {P(rest_reads)}")

    print("\nTOOLS RANKED 16-40 (cache-read share, results, median tokens)")
    for key, a in ranked[15:40]:
        rd = a["reads_t"] + a["reads_i"]
        print(f"  {nm(key,62):62s} {a['n']:6d} results  median {pct(a['sizes'],.5):6.0f}  cache-read {M(rd):>8s} ({P(rd)})")

    print("\nBY SERVER (one row per MCP server; built-in tools one row each), top 12 by cache-read tokens")
    grp = collections.defaultdict(lambda: [0, 0.0, 0.0])
    for key, a in agg.items():
        g = grp[group_of(key)]
        g[0] += a["n"]
        g[1] += a["txt"] + a["img"]
        g[2] += a["reads_t"] + a["reads_i"]
    for g, v in sorted(grp.items(), key=lambda kv: -kv[1][2])[:12]:
        print(f"  {g[:44]:44s} {v[0]:7d} results  enter {M(v[1]):>8s}  cache-read {M(v[2]):>9s} ({P(v[2])})")

    print("\nBROWSER TOOLS (any tool of a Playwright, Claude-in-Chrome, built-in browser or computer-use server) - the Codex 'bulky snapshots' check")
    bt = [(k, a) for k, a in agg.items() if any(w in k.lower() for w in BROWSER_WORDS)]
    bsum = sum(a["reads_t"] + a["reads_i"] for _, a in bt)
    for k, a in sorted(bt, key=lambda kv: -(kv[1]["reads_t"] + kv[1]["reads_i"]))[:12]:
        rd = a["reads_t"] + a["reads_i"]
        print(f"  {nm(k,62):62s} {a['n']:6d} results  median {pct(a['sizes'],.5):6.0f}  p90 {pct(a['sizes'],.9):6.0f}  cache-read {M(rd):>8s} ({P(rd)})")
    print(f"  all browser tools together: {sum(a['n'] for _, a in bt):,} results, {M(sum(a['txt']+a['img'] for _, a in bt))} tokens entered, cache-read {M(bsum)} = {P(bsum)} of the week's cache reads")
    pw = [(k, a) for k, a in agg.items() if "playwright" in k.lower()]
    print(f"  Playwright MCP tools in this week's transcripts: {len(pw)} tool names, {sum(a['n'] for _, a in pw)} results")

    print("\nTOP 10 TOOLS BY TOKENS ENTERING CONTEXT (size alone, before re-reading)")
    for key, a in sorted(agg.items(), key=lambda kv: -(kv[1]["txt"] + kv[1]["img"]))[:10]:
        print(f"  {nm(key,62):62s} {M(a['txt']+a['img']):>9s}  in {a['n']:,} results")

    print("\nSIZE BANDS: where each top tool's cache-read tokens come from (share of that tool's own cache reads; result counts in brackets)")
    print(f"  {'tool':50s} " + " ".join(f"{b:>18s}" for b, _ in BANDS))
    for key, a in ranked[:8]:
        tl = sum(band_exp[key].values()) or 1
        print(f"  {nm(key,50):50s} " + " ".join(f"{100*band_exp[key][b]/tl:5.1f}% [{band_n[key][b]:>6d}]" for b, _ in BANDS))

    print("\nBY PROJECT (worktrees folded into their parent): top 8 projects, cache-read tokens from tool results, and top 4 tools in each")
    proj_tot = {p: sum(v.values()) for p, v in by_proj.items()}
    for pn, tv in sorted(proj_tot.items(), key=lambda kv: -kv[1])[:8]:
        top = sorted(by_proj[pn].items(), key=lambda kv: -kv[1])[:4]
        print(f"  {pn[:46]:46s} {M(tv):>9s} ({P(tv)} of week; {100*tv/max(1,proj_reads_total[pn]):.0f}% of the project's own cache reads)  " +
              "; ".join(f"{nm(k,40).replace('mcp__','')} {100*v/max(1,tv):.0f}%" for k, v in top))

    print("\nMAIN vs SUBAGENT (cache-read tokens from tool results)")
    for kind in ("main", "subagent"):
        tv = sum(by_kind[kind].values())
        top = sorted(by_kind[kind].items(), key=lambda kv: -kv[1])[:5]
        print(f"  {kind:9s} {M(tv):>9s} ({P(tv)} of week)  " +
              "; ".join(f"{nm(k,40).replace('mcp__','')} {100*v/max(1,tv):.0f}%" for k, v in top))

    print("\nBASH BY LEADING PROGRAM (top 12 by cache-read tokens)")
    for (tool, sk), s in sorted([x for x in sub_agg.items() if x[0][0] == "Bash"], key=lambda kv: -kv[1]["reads"])[:12]:
        print(f"  {sk[:34]:34s} {s['n']:6d} results  median {pct(s['sizes'],.5):7.0f}  p90 {pct(s['sizes'],.9):7.0f}  cache-read {M(s['reads']):>9s} ({P(s['reads'])})")
    print("\nREAD BY FILE TYPE AND WHETHER A LIMIT/OFFSET WAS GIVEN (top 10)")
    for (tool, sk), s in sorted([x for x in sub_agg.items() if x[0][0] == "Read"], key=lambda kv: -kv[1]["reads"])[:10]:
        print(f"  {sk[:34]:34s} {s['n']:6d} results  median {pct(s['sizes'],.5):7.0f}  p90 {pct(s['sizes'],.9):7.0f}  cache-read {M(s['reads']):>9s} ({P(s['reads'])})")
    rd_all = agg["Read"]["reads_t"] + agg["Read"]["reads_i"]
    print(f"\nREPEAT READS: a Read of a path already read earlier in the same stretch of a transcript and not edited since "
          f"= {M(state['dup_reads_total'])} cache-read tokens = {100*state['dup_reads_total']/max(1,rd_all):.0f}% of Read's cache reads ({P(state['dup_reads_total'])} of the week)")
    print("\nTOP 15 FILES READ (by cache-read tokens; reads = results in the window, avg = tokens per read, repeat = reads of an unchanged file seen earlier in the stretch)")
    for path, v in sorted(read_paths.items(), key=lambda kv: -kv[1]["reads"])[:15]:
        pp = path.replace("\\", "/")
        pp = pp if len(pp) <= 78 else "..." + pp[-75:]
        print(f"  {M(v['reads']):>8s} ({P(v['reads'])})  {v['n']:4d} reads  avg {v['tok']/max(1,v['n']):6.0f}  repeat {v['dup_n']:3d}  {pp}")

    print("\n15 LARGEST SINGLE RESULTS IN THE WINDOW (tokens, tool, project, session file)")
    big = sorted((r for r in results.values() if r["inwin"]), key=lambda r: -(r["chars"] / CPT + r["itok"]))[:15]
    for r in big:
        print(f"  {r['chars']/CPT + r['itok']:9.0f}  {nm(r['name'],46):46s} {r['proj'][:30]:30s} {os.path.basename(files[r['fi']][0])[:12]}{'  (subagent)' if r['sub'] else ''}")

    print("\nCALIBRATION OF THE ESTIMATE (do starting context + results + outputs + user text rebuild each call's actual context?)")
    print("  per call, in files that never compacted and whose first call is in the window: estimated context / actual context (input + cache write + cache read)")
    for kd in ("main", "subagent", "all"):
        xs = [(e, a) for e, a, k in calib if kd == "all" or k == kd]
        if not xs:
            continue
        ratios = [e / a for e, a in xs if a]
        print(f"  {kd:9s} {len(xs):6d} calls  ratio median {pct(ratios,.5):.2f}  p10 {pct(ratios,.1):.2f}  p90 {pct(ratios,.9):.2f}  "
              f"sum(estimate)/sum(actual) = {sum(e for e, _ in xs)/max(1,sum(a for _, a in xs)):.2f}")
    print("  below 1.00 = the estimate misses some context (attachments and hook injections are not itemised); above 1.00 = it over-counts (3.5 chars/token too low, or older thinking dropped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
