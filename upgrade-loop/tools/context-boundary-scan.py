#!/usr/bin/env python3
"""context-boundary-scan.py -- the measurement behind context-nudge.py's fresh line.

Replays the hook's own BoundaryReader, window resolution and decide() prompt by prompt over
every main session transcript on this machine (~/.claude/projects/<slug>/<session>.jsonl;
subagent transcripts are not sessions and are skipped), so what it measures is the rule
that ships. Each prompt's fill is measured against the auto-compact window the hook would
resolve for it TODAY (this machine's settings and environment, with its transcript's latest
model and Claude Code version, and the project its cwd belongs to: a Desktop worktree's
<project>/.claude/worktrees/<name> is its main checkout, where the hook's CLAUDE_PROJECT_DIR
points, since transcripts do not record it), or against --window for every session.
Replay uses the recorded prompt text and turnOrigin. A hook payload or origin absent
from the transcript cannot be reconstructed. It prints:

  1. how often a session passed each fill level (percent of its window) at a recorded
     boundary vs mid-task, and what the 1M rule (fresh from 50% of 1M at a boundary,
     URGENT from 75% of 1M anywhere; 2026-11-12 to 2026-12-05) vs this one would have said;
  2. what a fresh session's start costs here (first call, and the fill when the second
     prompt arrives);
  3. the sums: for each boundary prompt, the API calls the session went on to make before
     it ended, compacted, sat idle 60+ minutes, or reached its window (where a smaller
     window than it ran under would have compacted it), against the calls a fresh start
     needs to pay back its start;
  4. what the app's compactions were: the idle time before each one, the fill after it,
     and how many each session made;
  5. the compaction rule: boundary prompts after 1, 2 and 3+ compactions, their fill, the
     calls that followed and the compactions still to come.

--since is a window on each event's own timestamp (transcript_window.py), not on the
file's mtime: a session resumed after weeks rewrites its file's mtime, and its weeks-old
prompts are not "since". Every line is still fed to the reader (its fill level at an
in-window prompt depends on the calls before it); only prompts, first calls and
compactions dated in the window are counted.

Calls are priced per model from usage_prices.rates_for(model, prompt_tokens) in API-list
USD equivalents by default (never plan-quota truth: list prices are not the subscription meter),
or with usage_prices.FLAT_WEIGHTS under --flat-weights. Models with no rates in
usage_prices.py are named in the output and never priced by guess.

Usage:
  python context-boundary-scan.py [--flat-weights]
         [--hook <context-nudge.py>] [--root <projects dir>]
         [--since YYYY-MM-DD] [--window <tokens>]
"""
import argparse
import datetime
import glob
import importlib.util
import json
import os
import re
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
OLD_WINDOW = 1_000_000          # the window the hook measured against until 2026-12-05
IDLE_MIN = 60
LEVELS = (30, 40, 50, 60, 75, 85)
if HERE not in sys.path:
    sys.path.append(HERE)
import transcript_window  # noqa: E402  (the shared event-time window, beside this file)
import usage_prices as prices  # noqa: E402


def load_hook(path):
    lib = os.path.dirname(os.path.abspath(path))
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import hooklib
    spec = importlib.util.spec_from_file_location("context_nudge", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, hooklib


def ts(value):
    try:
        return datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


WORKTREE_RE = re.compile(r"[\\/]\.claude[\\/]worktrees[\\/].*$")


def project_of(cwd):
    """The project a transcript's cwd belongs to: a Desktop worktree's
    (<project>/.claude/worktrees/<name>, or a folder in it) is <project>, the main checkout
    the hook's CLAUDE_PROJECT_DIR names; any other cwd is its own."""
    return WORKTREE_RE.sub("", cwd) if isinstance(cwd, str) else cwd


def window_for(cn, cwd, model, version, fixed, cache):
    """The window the hook resolves for a prompt (its own effective_window, with this
    process's environment minus CLAUDE_PROJECT_DIR, which belongs to whatever session runs
    the scan), or --window."""
    if fixed:
        return fixed
    key = (cwd, model, version)
    if key not in cache:
        env = {k: v for k, v in os.environ.items() if k != cn.PROJECT_ENV}
        cache[key] = cn.effective_window({"cwd": project_of(cwd)}, model, env=env,
                                         version=version)
    return cache[key]


def scan_session(path, cn, hooklib, window=None, fixed=None, cache=None, flat=False):
    """One transcript's prompts, first call, second-prompt fill and compactions. Every
    line is fed to the reader (KEEP); with a window, only what is dated in it is
    returned, and "touched" says whether any line is."""
    window = window or transcript_window.Window()
    cache = {} if cache is None else cache
    clock = window.clock(path)
    touched = not window.bounded
    first_in = False
    reader = cn.BoundaryReader(hooklib)
    prompts, call_times, call_tokens, seen, comps = [], [], [], set(), []
    read_prices = []
    start_cost = None
    unpriced = {}
    first = None
    last_t = last_asst_t = None
    last_user = None
    cwd = None
    with open(path, "rb") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                continue
            clock.see(ev)       # every parsed line, sidechain too: undated ones carry its time
            if not isinstance(ev, dict) or ev.get("isSidechain"):
                continue
            touched = touched or clock.admits()
            reader.feed(ev)
            if isinstance(ev.get("cwd"), str) and ev.get("cwd"):
                cwd = ev["cwd"]
            t = ts(ev.get("timestamp"))
            typ = ev.get("type")
            if typ == "system" and ev.get("subtype") == "compact_boundary":
                md = ev.get("compactMetadata") or {}
                idle = None
                if last_user and last_asst_t:
                    idle = (last_user - last_asst_t).total_seconds() / 60
                comps.append({"at_call": len(call_times), "pre": md.get("preTokens"),
                              "trigger": md.get("trigger"), "idle": idle, "post": None,
                              "in": clock.admits()})
                continue
            msg = ev.get("message")
            if typ == "assistant" and isinstance(msg, dict):
                if t:
                    last_asst_t = t
                usage = msg.get("usage")
                if isinstance(usage, dict) and msg.get("id") not in seen:
                    seen.add(msg.get("id"))
                    call_times.append(t)
                    tokens = sum(usage[k] for k in ("input_tokens", "cache_read_input_tokens",
                                                    "cache_creation_input_tokens")
                                 if cn._num(usage.get(k)))
                    call_tokens.append(tokens)
                    if (comps and comps[-1]["post"] is None
                            and comps[-1]["at_call"] == len(call_times) - 1):
                        comps[-1]["post"] = tokens
                    mdl = prices.model_id(msg.get("model"))
                    d = prices.token_counts(usage)
                    ptok = d["in"] + d["cw"] + d["cr"]
                    rates = prices.rates_for(mdl, ptok)
                    if clock.admits() and rates is None:
                        unpriced[mdl] = unpriced.get(mdl, 0) + 1
                    if flat:
                        rates = prices.FLAT_WEIGHTS
                    read_prices.append((d["cr"], rates["cr"] if rates else None))
                    if len(prompts) < 2:
                        # Charge the recorded input and writes once per call. Only the
                        # first cache read belongs to the startup estimate.
                        model = prices.ALIASES.get(mdl, mdl)
                        cost = None
                        if rates and (flat or not d["cw_assumed"]):
                            cost = sum(d[k] * rates[k] for k in ("in", "cw5", "cw1"))
                        if first is None:
                            if cost is not None:
                                cost += d["cr"] * rates["cr"]
                            first = dict(prompt=ptok, read=d["cr"], write=d["cw"],
                                         model=model, cost=cost)
                            start_cost = cost
                            first_in = clock.admits()
                        elif start_cost is not None:
                            if cost is None or model != first["model"]:
                                start_cost = None
                            else:
                                start_cost += cost
            elif typ == "user" and isinstance(msg, dict):
                if t and not ev.get("isCompactSummary"):
                    last_user = t
                if not list(hooklib.tool_results(ev)) and cn._is_real_prompt(ev, msg):
                    res = reader.result()
                    res["window"] = window_for(cn, cwd, res["model"], res["version"], fixed,
                                               cache)
                    res["pct"] = cn.fill_pct(res["tokens"], res["window"])
                    prompt_text = "\n".join(cn._text_blocks(msg))
                    out = cn.decide(res["pct"], res, prompt_text)
                    level = ""
                    if out:
                        level = out["hookSpecificOutput"]["additionalContext"].split(" | ")[1].split("]")[0]
                    full = res["pct"] is not None and res["pct"] >= cn.FRESH_PCT
                    compacted = res["compactions"] >= cn.FRESH_COMPACTIONS
                    p_mdl = prices.model_id(res.get("model"))
                    if (clock.admits() and res.get("tokens") is not None
                            and prices.rates_for(p_mdl, res["tokens"]) is None
                            and p_mdl not in unpriced):
                        unpriced[p_mdl] = 0
                    prompts.append({"tokens": res["tokens"], "boundary": res["boundary"],
                                    "why": res["why"], "says": level, "pct": res["pct"],
                                    "window": res["window"], "compactions": res["compactions"],
                                    "on": ("both" if full and compacted else "fill" if full
                                           else "compactions") if level else "",
                                    "at_call": len(call_times), "seen": len(comps),
                                    "model": prices.ALIASES.get(p_mdl, p_mdl),
                                    "in": clock.admits()})
            if t and typ in ("user", "assistant"):
                last_t = t
    for p in prompts:
        # The compactions after the prompt by their place among the lines, never by call count:
        # one made just before the prompt, no reply between, has the prompt's own call count
        # (Codex 20261205-183000-12b854).
        later = comps[p["seen"]:]
        end = len(call_times)
        if later:
            end = min(end, later[0]["at_call"])
        for j in range(p["at_call"], end):
            # Where the prompt's window (smaller than the one the session ran under) would
            # have compacted it: the first later call at or past the window.
            if call_tokens[j] >= p["window"]:
                end = j
                break
        for j in range(p["at_call"] + 1, end):
            a, b = call_times[j - 1], call_times[j]
            if a and b and (b - a).total_seconds() / 60 >= IDLE_MIN:
                end = j
                break
        p["remaining"] = max(0, end - p["at_call"])
        p["read_prices"] = read_prices  # one shared call ledger per transcript
        p["comps_after"] = len(later)
    fill2 = prompts[1]["tokens"] if len(prompts) > 1 and prompts[1]["in"] else None
    return {"prompts": [p for p in prompts if p["in"]], "first": first if first_in else None,
            "fill2": fill2, "start_cost": start_cost,
            "comps": [c for c in comps if c["in"]], "touched": touched,
            "n_comps": len(comps), "unpriced": unpriced}


def q(values, qs=(0.25, 0.5, 0.75)):
    v = sorted(values)
    return [v[int(x * (len(v) - 1))] for x in qs] if v else []


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hook", default=DEFAULT_HOOK)
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--since", default=None)
    ap.add_argument("--window", type=int, default=None,
                    help="measure every session against this window (tokens) instead of the "
                         "one the hook resolves for it")
    ap.add_argument("--flat-weights", action="store_true",
                    help="use legacy flat relative index from usage_prices.FLAT_WEIGHTS "
                         "instead of per-model API-list rates")
    a = ap.parse_args(argv)
    cn, hooklib = load_hook(a.hook)
    files = sorted(glob.glob(os.path.join(a.root, "*", "*.jsonl")))
    window = transcript_window.Window(
        datetime.datetime.fromisoformat(a.since).timestamp() if a.since else None)
    files = [f for f in files if window.file_may_hold(f)]
    sessions, kept, cache = [], [], {}
    for f in files:
        try:
            got = scan_session(f, cn, hooklib, window, a.window, cache, a.flat_weights)
        except OSError as exc:
            print("skipped %s: %s" % (f, exc), file=sys.stderr)
            continue
        if got["touched"]:
            sessions.append(got)
            kept.append(f)
    if not sessions:
        print("INVALID: no transcripts under %s" % a.root)
        return 2
    mt = [os.path.getmtime(f) for f in kept]
    allp = [p for s in sessions for p in s["prompts"]]
    windows = {}
    for p in allp:
        windows[p["window"]] = windows.get(p["window"], 0) + 1
    print("cohort: %d main transcripts (last written %s to %s), %d prompts; hook %s (FRESH_PCT %d, FRESH_COMPACTIONS %d); windows %s" % (
        len(sessions), datetime.date.fromtimestamp(min(mt)), datetime.date.fromtimestamp(max(mt)),
        len(allp), os.path.normpath(a.hook), cn.FRESH_PCT, cn.FRESH_COMPACTIONS,
        ", ".join("%s on %d prompts" % (cn.size_text(w), n) for w, n in sorted(windows.items()))))
    unpriced_all = {}
    for s in sessions:
        for m, n in s["unpriced"].items():
            unpriced_all[m] = unpriced_all.get(m, 0) + n
    print("weights: " + (prices.FLAT_LABEL if a.flat_weights else prices.LIST_LABEL))
    print(prices.unpriced_line(unpriced_all, flat=a.flat_weights))

    def past(p, lv):
        return p["pct"] is not None and p["pct"] >= lv

    print("\n1. fill levels (percent of each prompt's window) passed at a recorded boundary vs mid-task")
    for lv in LEVELS:
        ps = [p for p in allp if past(p, lv)]
        b = sum(1 for p in ps if p["boundary"])
        passed = reached = 0
        for s in sessions:
            sp = [p for p in s["prompts"] if past(p, lv)]
            if sp:
                passed += 1
                reached += any(p["boundary"] for p in sp)
        print("   >=%d%%: %5d prompts, %4d at a boundary (%2.0f%%), %5d mid-task; %3d sessions passed it, %3d reached a boundary past it" % (
            lv, len(ps), b, 100.0 * b / max(1, len(ps)), len(ps) - b, passed, reached))
    old = [p for p in allp if p["tokens"] and (p["tokens"] >= 0.75 * OLD_WINDOW
                                               or (p["boundary"] and p["tokens"] >= 0.5 * OLD_WINDOW))]
    said = [p for p in allp if p["says"]]
    print("   the 1M rule (fresh from 50%% of 1M at a boundary, URGENT from 75%% of 1M) spoke on %d prompts; this one speaks on %d (%d on the fill, %d on compactions, %d on both)" % (
        len(old), len(said), sum(1 for p in said if p["on"] == "fill"),
        sum(1 for p in said if p["on"] == "compactions"), sum(1 for p in said if p["on"] == "both")))
    why = {}
    for p in allp:
        if past(p, cn.FRESH_PCT) and not p["boundary"]:
            for w in p["why"].split("; "):
                key = "background call(s) still running" if "background" in w else w
                why[key] = why.get(key, 0) + 1
    print("   mid-task reasons past %d%%: %s" % (cn.FRESH_PCT, why))

    print("\n2. a fresh session's start")
    firsts = [s["first"] for s in sessions if s["first"]]
    f2 = [s["fill2"] for s in sessions if s["fill2"] is not None]
    baselines = {}
    if not firsts or not f2:
        print("   none in this window: %d first call(s), %d second-prompt fill(s); no start "
              "cost to report" % (len(firsts), len(f2)))
    else:
        print("   first call: median %d tokens (cache read %d, cache write %d); quartiles %s" % (
            statistics.median(f["prompt"] for f in firsts),
            statistics.median(f["read"] for f in firsts),
            statistics.median(f["write"] for f in firsts), q([f["prompt"] for f in firsts])))
        print("   fill when the second prompt arrives: median %d (quartiles %s)" %
              (statistics.median(f2), q(f2)))
        pairs = {}
        for s in sessions:
            f = s["first"]
            if f and s["fill2"] is not None and s["start_cost"] is not None:
                pairs.setdefault(f["model"], []).append(
                    (s["fill2"], s["start_cost"], f["prompt"], f["cost"]))
        for model, rows in sorted(pairs.items()):
            s2, cost2, s1, cost1 = map(statistics.median, zip(*rows))
            baselines[model] = ((s2, cost2), (s1, cost1))
            fmt = (lambda v: "%d input-token equivalents" % v) if a.flat_weights else prices.dollars
            print("   %s start overhead: %s estimated to the second prompt (first prompt cost "
                  "plus later input and writes); %s for the first call alone (%d paired starts)"
                  % (model, fmt(cost2), fmt(cost1), len(rows)))
        if not baselines:
            print("   start overhead: estimate unavailable (no fully priced same-model pairs)")

    def sums(bp, label, level=None):
        """Use the boundary model's startup sample and each later call's observed read tier.
        Cap saved reads at what the call actually read. Break-even assumes the observed
        mix of later calls repeats at the threshold fill (section 5 uses actual fill)."""
        models = {}
        for p in bp:
            models.setdefault(p["model"], []).append(p)
        for model, prompts in sorted(models.items()):
            wins = [0, 0]
            break_even = [[], []]
            complete = []
            for p in prompts:
                if model not in baselines or p["tokens"] is None:
                    continue
                i = p["at_call"]
                calls = p["read_prices"][i:i + p["remaining"]]
                if any(rate is None for _, rate in calls):
                    continue
                threshold = level * p["window"] / 100 if level is not None else p["tokens"]
                complete.append(p["remaining"])
                for k, (start, cost) in enumerate(baselines[model]):
                    saved = sum(min(read, p["tokens"] - start) * rate for read, rate in calls)
                    wins[k] += saved > cost
                    if calls:
                        at_threshold = sum(min(read, threshold - start) * rate for read, rate in calls)
                        break_even[k].append(cost * len(calls) / at_threshold
                                             if at_threshold > 0 else float("inf"))
            n = len(complete)
            if n < len(prompts):
                print("   %s: %s estimate unavailable for %d/%d boundary prompts "
                      "(missing startup sample, fill or later call rate)" %
                      (label, model, len(prompts) - n, len(prompts)))
            if n:
                be = ["%.1f" % statistics.median(v) if v else "unavailable" for v in break_even]
                print("   %s: %s %d boundary prompts, later calls quartiles %s; median estimated "
                      "break-even at %s is %s calls (start to the second prompt) / %s (first call "
                      "alone); a fresh start pays off on %d (%2.0f%%) / %d (%2.0f%%)" %
                      (label, model, n, q(complete), "threshold fill" if level else "boundary fill",
                       be[0], be[1], wins[0], 100 * wins[0] / n, wins[1], 100 * wins[1] / n))

    print("\n3. the sums at boundary prompts (calls made before end, compaction, a %d-minute idle or the window)" % IDLE_MIN)
    if not baselines:
        print("   skipped: the sums need section 2's start cost; estimate unavailable")
    for lv in LEVELS[:-1]:
        sums([p for p in allp if p["boundary"] and past(p, lv)], ">=%d%%" % lv, lv)

    print("\n4. compactions")
    comps = [c for s in sessions for c in s["comps"]]
    idle = [c["idle"] for c in comps if c["idle"] is not None]
    print("   %d compactions (%s), preTokens quartiles %s; %d of %d came after %d+ idle minutes" % (
        len(comps), sorted(set(str(c["trigger"]) for c in comps)),
        q([c["pre"] for c in comps if c["pre"]]),
        sum(1 for x in idle if x >= IDLE_MIN), len(comps), IDLE_MIN))
    print("   fill at the first call after a compaction: quartiles %s" % q(
        [c["post"] for c in comps if c["post"]]))
    per = {}
    for s in sessions:
        k = min(s["n_comps"], 3)
        per[k] = per.get(k, 0) + 1
    print("   sessions by compactions made: %s" % ", ".join(
        "%s: %d" % ("3+" if k == 3 else k, per[k]) for k in sorted(per)))

    print("\n5. boundary prompts by compactions made before them")
    for k, label in ((1, "after 1"), (2, "after 2"), (3, "after 3+")):
        hold = [(s, p) for s in sessions for p in s["prompts"] if p["boundary"]
                and (p["compactions"] == k if k < 3 else p["compactions"] >= 3)]
        bp = [p for _, p in hold]
        if not bp:
            print("   %s: none" % label)
            continue
        print("   %s: %4d boundary prompts in %d sessions; fill quartiles %s; later calls quartiles %s; compactions still to come quartiles %s" % (
            label, len(bp), len(set(id(s) for s, _ in hold)),
            q([p["tokens"] for p in bp if p["tokens"]]), q([p["remaining"] for p in bp]),
            q([p["comps_after"] for p in bp])))
        sums(bp, "   " + label)
    return 0


if __name__ == "__main__":
    sys.exit(main())
