#!/usr/bin/env python
"""wrap-output-split.py -- what do an update-context wrap's OUTPUT tokens produce?

A wrap (end-of-session context save) spends a median ~25K output tokens on the main
thread, and model time tracks output. This splits each wrap's output tokens by what
they produced, so a later cut targets real waste (text written twice, a file re-typed
whole where an edit would do, a report repeating the handoff) and not content the user
reads.

Read-only. Prints numbers per wrap and per category, never message text; for sensitive
transcripts (baseline-metrics.py's is_sensitive, from the TRANSCRIPT_SENSITIVE_PROJECTS
markers) only the project name and numbers.

Usage:
  python wrap-output-split.py                      # last 45 days
  python wrap-output-split.py --days 3
  python wrap-output-split.py --since 2026-10-01 --json <out.json>
  python wrap-output-split.py --session <uuid prefix>
Tests: tests/test-wrap-output-split.py in the source repo (not published).
Windows: `python`, never bare `python3` (Store alias).

DEFINITIONS (the contract; change one and you have changed every figure)
------------------------------------------------------------------------
wrap      wrap-timing.py's, imported by path and never retyped: it opens where
          wt.wrap_opens opens and closes where wt.measure_wrap closes. Its window is
          the records in [open, next open) whose timestamp is <= open + elapsed_s
          (+0.051 s, because elapsed_s is rounded to 0.1 s).
message   one assistant API message = every JSONL line sharing message.id (one content
          block per line). Lines are deduped by uuid; its output tokens are the max
          usage.output_tokens over its lines. It belongs to the wrap whose window holds
          its FIRST line.
category  per visible block: text:final (stop_reason end_turn) or text:narration;
          file:<target>:write / :edit-new / :edit-old (Write content+path, Edit or
          MultiEdit new_string and old_string, NotebookEdit new_source);
          shell:commit ("git commit" in the command) or shell:other; tool:agent-prompt
          (Agent/Task) or tool:other (input JSON length). Residuals: thinking:hidden,
          thinking:recorded (non-empty thinking text), unattributed (output with no
          visible block and no thinking block). <target>: handoff, memory, docket,
          other, or unclassified (every sensitive file).
estimate  chars / RATIO[kind], kind = text, file, shell or tool. RATIO is calibrated
          as the median chars per output token over the measured wraps' messages that
          have no thinking block and visible blocks of one kind only; under 20 such
          messages the kind keeps DEFAULT_RATIO and the report says `default`.
apportion per message the categories sum EXACTLY to its output tokens. With a hidden
          (empty or redacted) thinking block the visible blocks keep their estimate and
          thinking:hidden takes the rest (all scaled down when the estimate exceeds the
          output); otherwise the visible blocks are scaled to the output.
          thinking:hidden is therefore a residual ESTIMATE.
overwrite tokens of Write blocks whose result says the file was updated (an existing
          file re-typed whole).
dup       per block, the share of its 8-word shingles already output earlier in the
          same wrap (edit-old excluded), times the block's tokens.
copied    the same against every tool result read earlier in the same transcript
          (main thread), from its start up to the block.
skip      foreground-subagent: the window holds an Agent/Task call without
          run_in_background true (its writing happens off the main thread).
          no-output: no assistant output tokens in the window. Counted, never in medians.
sensitive read: block types, tool names, stop_reason, usage, timestamps, payload
          LENGTHS and the run_in_background flag. Nothing is classified, no
          dup/copied/overwrite analysis runs, and no path, command or text is printed.
"""
import argparse
import bisect
import datetime
import fnmatch
import importlib.util
import json
import os
import re
import socket
import statistics
import sys
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("wrap_timing", os.path.join(HERE, "wrap-timing.py"))
wt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wt)

KINDS = ("text", "file", "shell", "tool")
DEFAULT_RATIO = {"text": 2.8, "file": 2.4, "shell": 1.6, "tool": 1.6}
MIN_CALIB = 20
SHINGLE = 8
CLOSE_EPS_S = 0.051
AGENT_TOOLS = ("Agent", "Task")
FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
DOCKET_NAMES = frozenset(("roadmap.md", "roadmap-candidates.md", "upgrade-queue.md",
                          "upgrade-next.md", "upgrade-notes.md", "self-audit.md"))
# Report groups: (name, category prefixes). edit-old is matched by suffix across targets,
# so the target groups and edit-old overlap by design.
GROUPS = (
    ("handoff", ("file:handoff:",)),
    ("memory", ("file:memory:",)),
    ("docket", ("file:docket:",)),
    ("files-other", ("file:other:",)),
    ("files-unclassified", ("file:unclassified:",)),
    ("edit-old", None),
    ("shell:commit", ("shell:commit",)),
    ("shell:other", ("shell:other",)),
    ("agent-prompt", ("tool:agent-prompt",)),
    ("tool:other", ("tool:other",)),
    ("text:final", ("text:final",)),
    ("text:narration", ("text:narration",)),
    ("thinking", ("thinking:",)),
    ("unattributed", ("unattributed",)),
)
COLS = (("handoff", "handoff"), ("memory", "memory"), ("docket", "docket"),
        ("f-other", "files-other"), ("f-uncl", "files-unclassified"),
        ("edit-old", "edit-old"), ("commit", "shell:commit"), ("shell", "shell:other"),
        ("agent", "agent-prompt"), ("tool", "tool:other"), ("final", "text:final"),
        ("narr", "text:narration"), ("think", "thinking"), ("unatt", "unattributed"))


def _s(v):
    return v if isinstance(v, str) else ""


def _jlen(inp):
    try:
        return len(json.dumps(inp, ensure_ascii=False))
    except (TypeError, ValueError):
        return 0


def classify_target(path):
    """handoff / memory / docket / other, from a file path (non-sensitive only)."""
    p = _s(path).replace("\\", "/").lower()
    base = p.rsplit("/", 1)[-1]
    if (fnmatch.fnmatchcase(base, "handoff*.md") or base == "context.md"
            or p.endswith("continuation/context.md")):
        return "handoff"
    if "/memory/" in p or base == "memory.md":
        return "memory"
    # The broad name patterns are for documents only: docket_corpus.py, test-docket.py and
    # roadmap.ts are code, and a wrap's own docket_wrap.py helper is "other" like any script.
    if base in DOCKET_NAMES or (base.endswith(".md") and (
            base.startswith(("docket-inbox-", "roadmap", "running-log")) or "docket" in base)):
        return "docket"
    return "other"


# Read's tool_result puts a line number before every line ("12→text" or "    12\ttext").
# Left in, the number joins the line's first word, so text re-typed from a Read never
# matches; with four words a line, no 8-word shingle matches at all.
_LINE_NO = re.compile("^[ \t]*[0-9]+(?:→|\t)", re.M)


def strip_line_numbers(text):
    return _LINE_NO.sub("", text)


def block_items(b, final, sensitive):
    """[(category, kind, chars, shingle text or None, Write tool_use id or None)] for one
    visible content block. Under a sensitive transcript only lengths are read and the text is None."""
    t = b.get("type")
    if t == "text":
        s = _s(b.get("text"))
        return [("text:final" if final else "text:narration", "text", len(s),
                 None if sensitive else s, None)]
    if t == "thinking":
        s = _s(b.get("thinking"))
        return [("thinking:recorded", "text", len(s), None, None)] if s else []
    if t != "tool_use":
        return []
    name, inp = b.get("name"), b.get("input")
    inp = inp if isinstance(inp, dict) else {}
    if name in FILE_TOOLS:
        path = inp.get("notebook_path") if name == "NotebookEdit" else inp.get("file_path")
        tgt = "unclassified" if sensitive else classify_target(path)

        def keep(s):
            return None if sensitive else s
        if name == "Write":
            c = _s(inp.get("content"))
            return [("file:%s:write" % tgt, "file", len(c) + len(_s(path)), keep(c), b.get("id"))]
        if name == "NotebookEdit":
            c = _s(inp.get("new_source"))
            return [("file:%s:write" % tgt, "file", len(c), keep(c), None)]
        edits = inp.get("edits") if name == "MultiEdit" else [inp]
        out = []
        for e in edits if isinstance(edits, list) else []:
            if not isinstance(e, dict):
                continue
            new, old = _s(e.get("new_string")), _s(e.get("old_string"))
            out.append(("file:%s:edit-new" % tgt, "file", len(new), keep(new), None))
            out.append(("file:%s:edit-old" % tgt, "file", len(old), None, None))
        return out
    if name in wt.bm.SHELL_TOOLS:
        cmd = None if sensitive else _s(inp.get("command"))
        cat = "shell:commit" if (cmd is not None and "git commit" in cmd) else "shell:other"
        return [(cat, "shell", _jlen(inp), cmd, None)]
    if name in AGENT_TOOLS:
        return [("tool:agent-prompt", "tool", _jlen(inp),
                 None if sensitive else _s(inp.get("prompt")), None)]
    return [("tool:other", "tool", _jlen(inp), None, None)]


def result_texts(content):
    """[(tool_use_id, text)] for each tool_result in a user line's content."""
    out = []
    if not isinstance(content, list):
        return out
    for b in content:
        if isinstance(b, dict) and b.get("type") == "tool_result":
            c = b.get("content")
            if isinstance(c, list):
                c = "\n".join(_s(x.get("text")) for x in c
                              if isinstance(x, dict) and x.get("type") == "text")
            out.append((b.get("tool_use_id"), _s(c)))
    return out


def is_update(text):
    return text.lstrip().startswith("The file ") and "has been updated" in text


def shingles(text):
    w = text.lower().split()
    return {hash(tuple(w[i:i + SHINGLE])) for i in range(len(w) - SHINGLE + 1)}


def group_messages(recs):
    """Assistant messages in first-line order: {first, out, stop, blocks[(idx, block)]}."""
    msgs, seen = {}, set()
    for idx, (ts, o) in enumerate(recs):
        if o.get("type") != "assistant":
            continue
        u = o.get("uuid")
        if u is not None:
            if u in seen:
                continue
            seen.add(u)
        m = o.get("message")
        if not isinstance(m, dict):
            continue
        key = m.get("id") or ("line", idx)
        g = msgs.get(key)
        if g is None:
            g = msgs[key] = {"first": idx, "out": 0, "stop": None, "blocks": []}
        usage = m.get("usage")
        ot = usage.get("output_tokens") if isinstance(usage, dict) else None
        if type(ot) is int and ot > g["out"]:
            g["out"] = ot
        if m.get("stop_reason"):
            g["stop"] = m.get("stop_reason")
        content = m.get("content")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        if isinstance(content, list):
            g["blocks"].extend((idx, b) for b in content if isinstance(b, dict))
    return sorted(msgs.values(), key=lambda g: g["first"])


def split_transcript(recs, todo, sensitive, project, session):
    """Pass 1 for one transcript: (measured rows with per-message items, skipped rows).
    Token apportioning waits for the calibration (pass 2, finish())."""
    msgs = group_messages(recs)
    firsts = [g["first"] for g in msgs]
    heads, result_idx = {}, []
    if not sensitive:
        for idx, (ts, o) in enumerate(recs):
            if o.get("type") == "user":
                rt = result_texts((o.get("message") or {}).get("content"))
                if rt:
                    result_idx.append(idx)
                for tid, s in rt:
                    heads.setdefault(tid, s[:600])
    reads, ptr = set(), 0
    measured, skipped = [], []
    for oi, stop, w in todo:
        end_ts = recs[oi][0] + datetime.timedelta(seconds=w["elapsed_s"] + CLOSE_EPS_S)
        lo, hi = bisect.bisect_left(firsts, oi), bisect.bisect_left(firsts, stop)
        win = [g for g in msgs[lo:hi] if recs[g["first"]][0] <= end_ts]
        base = {"open": w["open"], "project": project, "session": None if sensitive else session,
                "sensitive": sensitive, "elapsed_s": w["elapsed_s"]}
        foreground = any(
            b.get("type") == "tool_use" and b.get("name") in AGENT_TOOLS
            and not (isinstance(b.get("input"), dict)
                     and b["input"].get("run_in_background") is True)
            for g in win for _, b in g["blocks"])
        total = sum(g["out"] for g in win)
        reason = "foreground-subagent" if foreground else ("no-output" if total == 0 else None)
        if reason:
            skipped.append(dict(base, reason=reason))
            continue
        mrows, flat = [], []
        for g in win:
            final = g["stop"] == "end_turn"
            m = {"out": g["out"], "hidden": False, "thinking": False, "items": []}
            for idx, b in g["blocks"]:
                bt = b.get("type")
                if bt == "redacted_thinking" or (bt == "thinking" and not _s(b.get("thinking"))):
                    m["hidden"] = m["thinking"] = True
                    continue
                m["thinking"] = m["thinking"] or bt == "thinking"
                for cat, kind, chars, txt, tid in block_items(b, final, sensitive):
                    it = {"cat": cat, "kind": kind, "chars": chars, "dup": 0.0,
                          "copied": 0.0, "overwrite": False}
                    m["items"].append(it)
                    if not sensitive:
                        it["overwrite"] = tid is not None and is_update(heads.get(tid, ""))
                        flat.append((idx, it, txt))
            mrows.append(m)
        if not sensitive:
            seen_out = set()
            for idx, it, txt in sorted(flat, key=lambda x: x[0]):
                while ptr < len(result_idx) and result_idx[ptr] < idx:
                    for _, s in result_texts((recs[result_idx[ptr]][1].get("message") or {})
                                             .get("content")):
                        reads |= shingles(strip_line_numbers(s))
                    ptr += 1
                sh = shingles(txt) if txt else set()
                if not sh:
                    continue
                it["dup"] = len(sh & seen_out) / len(sh)
                it["copied"] = len(sh & reads) / len(sh)
                seen_out |= sh
        measured.append(dict(base, total=total, msgs=mrows))
    return measured, skipped


def calib_samples(rows):
    """kind -> [chars / output_tokens] over single-kind messages with no thinking block."""
    samples = defaultdict(list)
    for r in rows:
        for m in r["msgs"]:
            if m["thinking"] or m["out"] <= 0 or not m["items"]:
                continue
            kinds = {it["kind"] for it in m["items"]}
            chars = sum(it["chars"] for it in m["items"])
            if len(kinds) == 1 and chars > 0:
                samples[kinds.pop()].append(chars / m["out"])
    return samples


def calibrate(samples):
    ratio, info = {}, {}
    for k in KINDS:
        xs = sorted(samples.get(k, []))
        if len(xs) >= MIN_CALIB:
            ratio[k] = statistics.median(xs)
            info[k] = {"n": len(xs), "default": False, "ratio": ratio[k],
                       "p25": wt.pctl(xs, 0.25), "p75": wt.pctl(xs, 0.75)}
        else:
            ratio[k] = DEFAULT_RATIO[k]
            info[k] = {"n": len(xs), "default": True, "ratio": ratio[k]}
    return ratio, info


def apportion(msg, ratio):
    """(tokens per item, residual categories). Together they sum EXACTLY to msg["out"]."""
    out = msg["out"]
    ests = [it["chars"] / ratio[it["kind"]] for it in msg["items"]]
    est_sum = sum(ests)
    alloc = {}
    if msg["hidden"]:
        if est_sum <= out:
            toks = ests
            alloc["thinking:hidden"] = out - est_sum
        else:
            toks = [e * out / est_sum for e in ests]
            alloc["thinking:hidden"] = 0.0
    elif est_sum > 0:
        toks = [e * out / est_sum for e in ests]
    else:
        toks = [0.0] * len(ests)
        alloc["unattributed"] = float(out)
    return toks, alloc


def finish(row, ratio):
    """Pass 2: apportion every message of a measured wrap into its categories."""
    cats, dup, copied = Counter(), Counter(), Counter()
    over, hidden, msgs = 0.0, 0, row.pop("msgs")
    for m in msgs:
        toks, alloc = apportion(m, ratio)
        hidden += m["hidden"]
        for it, t in zip(m["items"], toks):
            cats[it["cat"]] += t
            if it["dup"]:
                dup[it["cat"]] += t * it["dup"]
            if it["copied"]:
                copied[it["cat"]] += t * it["copied"]
            if it["overwrite"]:
                over += t
        for k, v in alloc.items():
            cats[k] += v
    row.update(cats=dict(cats), dup=dict(dup), copied=dict(copied), overwrite=over,
               messages=len(msgs), hidden_msgs=hidden)
    return row


def scan(root, start, until, session=None):
    found, counts = wt.bm.discover(root, start)
    den = Counter(found=counts.get("found", 0))
    measured, skipped = [], []
    for path, kind, rel in found:
        if kind != "main":
            continue
        if session and not os.path.basename(path).startswith(session):
            continue
        den["main_scanned"] += 1
        sensitive = wt.bm.is_sensitive(path)
        try:
            recs, hook_lines = wt.load_records(path)
        except OSError:
            den["unreadable"] += 1
            continue
        opens = wt.wrap_opens(recs, sensitive)
        todo = []
        for n, oi in enumerate(opens):
            if not (start <= recs[oi][0] < until):
                continue
            stop = opens[n + 1] if n + 1 < len(opens) else len(recs)
            todo.append((oi, stop, wt.measure_wrap(recs, hook_lines, oi, stop, sensitive)))
        if todo:
            m, s = split_transcript(recs, todo, sensitive, wt.project_of(rel[0]),
                                    os.path.basename(path)[:8])
            measured.extend(m)
            skipped.extend(s)
    samples = calib_samples(measured)
    ratio, info = calibrate(samples)
    for r in measured:
        finish(r, ratio)
    measured.sort(key=lambda r: r["open"])
    skipped.sort(key=lambda r: r["open"])
    den["wraps"] = len(measured) + len(skipped)
    den["measured"] = len(measured)
    den["measured_sensitive"] = sum(1 for r in measured if r["sensitive"])
    for r in skipped:
        den["skipped_" + r["reason"]] += 1
    return {"wraps": measured, "skipped": skipped, "den": den, "ratio": ratio,
            "calib_info": info, "calib_n": sum(len(v) for v in samples.values())}


# ---------------------------------------------------------------- report

def gsum(cats, name):
    prefixes = dict(GROUPS)[name]
    if prefixes is None:
        return sum(v for k, v in cats.items() if k.endswith(":edit-old"))
    return sum(v for k, v in cats.items() if k.startswith(prefixes))


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def opened(r):
    ts = wt.parse_ts(r["open"])
    return ts.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M") if ts else r["open"][:16]


def summarize(rows, waste):
    if not rows:
        return {}
    pooled_total = sum(r["total"] for r in rows)
    out = {"wraps": len(rows), "median_total": statistics.median(r["total"] for r in rows),
           "groups": {}}
    for name, _ in GROUPS:
        per = [gsum(r["cats"], name) for r in rows]
        g = {"median": statistics.median(per), "share_pct": pct(sum(per), pooled_total)}
        if waste:
            g["dup_pct"] = pct(sum(gsum(r["dup"], name) for r in rows), sum(per))
            g["copied_pct"] = pct(sum(gsum(r["copied"], name) for r in rows), sum(per))
        out["groups"][name] = g
    if waste:
        ov = [r["overwrite"] for r in rows]
        out["overwrite"] = {"median": statistics.median(ov), "share_pct": pct(sum(ov), pooled_total)}
    return out


def print_medians(title, summ, waste):
    print(title)
    if not summ:
        print("  (none)")
        return
    for name, g in summ["groups"].items():
        line = "  %-19s median %8.0f  share %5.1f%%" % (name, g["median"], g["share_pct"])
        if waste:
            line += "  dup %5.1f%%  copied %5.1f%%" % (g["dup_pct"], g["copied_pct"])
        print(line)
    if waste:
        print("  %-19s median %8.0f  share %5.1f%%" % (
            "overwrite", summ["overwrite"]["median"], summ["overwrite"]["share_pct"]))
    print("  median total output per wrap %.0f" % summ["median_total"])


def report(res, root, start, until):
    den, info = res["den"], res["calib_info"]
    fmt = "%Y-%m-%dT%H:%MZ"
    print("wrap-output-split  machine=%s  root=%s  window=%s..%s" % (
        socket.gethostname(), root, start.strftime(fmt), until.strftime(fmt)))
    print("DENOMINATOR  transcripts found %d / main scanned %d / wraps found %d / measured %d "
          "(non-sensitive %d, sensitive %d) / skipped %d (foreground-subagent %d, no-output %d)" % (
              den["found"], den["main_scanned"], den["wraps"], den["measured"],
              den["measured"] - den["measured_sensitive"], den["measured_sensitive"],
              len(res["skipped"]), den["skipped_foreground-subagent"], den["skipped_no-output"]))
    parts = []
    for k in KINDS:
        i = info[k]
        if i["default"]:
            parts.append("%s %.2f default (n=%d)" % (k, i["ratio"], i["n"]))
        else:
            parts.append("%s %.2f (n=%d, %.2f-%.2f)" % (k, i["ratio"], i["n"], i["p25"], i["p75"]))
    print("CALIBRATION  chars per output token from %d single-kind messages with no thinking "
          "block: %s" % (res["calib_n"], "  ".join(parts)))
    print("THINKING  messages with a hidden thinking block %d of %d; thinking:hidden is a "
          "residual ESTIMATE (visible tokens are estimated from characters)" % (
              sum(r["hidden_msgs"] for r in res["wraps"]),
              sum(r["messages"] for r in res["wraps"])))
    print("PER WRAP (output tokens; target columns include their edit-old, which edit-old "
          "repeats across targets)")
    print("%-16s %-22s %7s %s | %7s %7s %7s" % (
        "opened (UTC)", "project", "total", " ".join("%7s" % c for c, _ in COLS),
        "overw", "dup", "copied"))
    for r in res["wraps"]:
        cells = " ".join("%7.0f" % gsum(r["cats"], g) for _, g in COLS)
        tail = ("   [sensitive]" if r["sensitive"] else " | %7.0f %7.0f %7.0f" % (
            r["overwrite"], sum(r["dup"].values()), sum(r["copied"].values())))
        print("%-16s %-22s %7d %s%s" % (opened(r), r["project"][:22], r["total"], cells, tail))
    for r in res["skipped"]:
        print("SKIP %s %s %s" % (opened(r), r["project"], r["reason"]))
    plain = [r for r in res["wraps"] if not r["sensitive"]]
    cre = [r for r in res["wraps"] if r["sensitive"]]
    res["summary"] = {"non_sensitive": summarize(plain, True), "sensitive": summarize(cre, False)}
    print_medians("MEDIANS non-sensitive (%d wraps)" % len(plain), res["summary"]["non_sensitive"], True)
    print_medians("MEDIANS sensitive (%d wraps, lengths only)" % len(cre),
                  res["summary"]["sensitive"], False)


def _iso(s):
    return wt.parse_ts(s) or wt.parse_ts(s + "T00:00:00Z")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=45)
    ap.add_argument("--since", default=None, help="ISO time (UTC); overrides --days")
    ap.add_argument("--until", default=None, help="ISO time (UTC); default now")
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--session", default=None, help="restrict to one session id prefix")
    ap.add_argument("--json", default=None, help="also write the per-wrap rows and summary")
    a = ap.parse_args(argv)
    until = _iso(a.until) if a.until else datetime.datetime.now(datetime.timezone.utc)
    if until is None:
        ap.error("--until is not an ISO time")
    start = _iso(a.since) if a.since else until - datetime.timedelta(days=a.days)
    if start is None:
        ap.error("--since is not an ISO time")
    res = scan(a.root, start, until, a.session)
    report(res, a.root, start, until)
    if a.json:
        rnd = lambda d: {k: round(v, 3) for k, v in d.items()}
        rows = [dict(r, cats=rnd(r["cats"]), dup=rnd(r["dup"]), copied=rnd(r["copied"]),
                     overwrite=round(r["overwrite"], 3)) for r in res["wraps"]]
        with open(a.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump({"machine": socket.gethostname(), "root": a.root,
                       "start": start.isoformat(), "until": until.isoformat(),
                       "denominator": dict(res["den"]), "calibration": res["calib_info"],
                       "summary": res["summary"], "wraps": rows, "skipped": res["skipped"]},
                      fh, indent=1)
    if res["den"]["measured"] == 0:
        print("INVALID: no wraps measured -- a zero here is a broken scan, not a cheap wrap")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
