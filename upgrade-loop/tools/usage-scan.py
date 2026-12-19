#!/usr/bin/env python
"""usage-scan.py -- attribute Claude Code token usage across projects.

Parses the `usage` object on assistant turns in the transcript .jsonl files
under ~/.claude/projects and buckets REAL token counts (not disk bytes) by
project x day x model x kind(main-session vs Workflow-fleet subagent). Answers
"where did my usage go" and "how much was Fable vs Opus" in seconds instead of a
from-scratch scan.

DEDUP (fixed 2026-07-11 -- the pre-fix parser OVER-COUNTED 3-8x): one API
response is written to the transcript as MULTIPLE .jsonl records (one per
content block: thinking / tool_use / text), each repeating the same
`message.id` and its usage. Summing per-line therefore multiple-counts every
turn. Measured 2026-07-11: an interactive website-project session inflated 8.29x
(332 records / 60 unique ids), a plain session 3.01x, fleet agents ~3.3x --
and the inflation is NON-UNIFORM, so pre-fix per-session rankings and shares
are unreliable, not just absolutes. This parser now keeps ONE record per
(file, message.id) -- the LAST one, because fleet-agent records carry EVOLVING
usage snapshots per id (output_tokens grows across records). Run --selftest to
prove the dedup behavior.

Usage:
  python usage-scan.py                 # last 4 days of records, prints per-day breakdown
  python usage-scan.py 2026-07-05      # focus a specific day (still needs the day within maxage)
  python usage-scan.py 2026-07-05 14   # + widen the window to 14 days
  python usage-scan.py --selftest      # regression fixture: multi-record messages count ONCE

Notes / honest caveats:
  * Dollar figures are API-list equivalents, not real plan billing, the subscription
    meter, or plan-quota draw. Per-model plan-limit attribution CANNOT be recovered
    from this index. Reconcile against /usage or an account usage export for plan truth.
  * Each exact model and cache duration uses the shared usage_prices table.
    Unconfirmed models stay unpriced. Unsplit cache writes assume five minutes.
  * The window is on each record's own `timestamp` (transcript_window.py), and so is
    day-bucketing: a session resumed after weeks rewrites its file's mtime, and its
    weeks-old records stay out. A file's mtime only skips files that cannot hold a
    record in the window. The de-dup runs over EVERY record of the file first, then
    the kept (last) snapshot of each message is counted if ITS time is in the window.
  * Windows: invoke `python` (not bare `python3` -> Store alias). See global CLAUDE.md.
"""
import os, sys, json, glob, time
from collections import defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.append(HERE)
import transcript_window  # noqa: E402  (the shared event-time window, beside this file)
import usage_prices as prices  # noqa: E402

ROOT = os.path.expanduser("~/.claude/projects")


def proj_of(path, root):
    return os.path.relpath(path, root).split(os.sep)[0]


def scan_file(path, window=None):
    """Return one (day, model, vals) per unique message.id in the file.

    Keeps the LAST record per id (fleet agents stream evolving usage snapshots).
    Records without a message.id are kept individually (each counts once).
    With a window (transcript_window.Window), every record is still read and de-duped
    (KEEP), and a kept record is returned only when its own time is in the window.
    """
    clock = (window or transcript_window.Window()).clock(path)
    seen = {}   # message.id -> ((day, model, vals), time); last write wins
    anon = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                parsed = clock.see_line(line)   # every line: undated ones carry its time
                if '"usage"' not in line:
                    continue
                try:
                    o = parsed if parsed is not None else json.loads(line)
                except Exception:
                    continue
                if not isinstance(o, dict):
                    continue
                msg = o.get("message") or {}
                usage = msg.get("usage") or o.get("usage")
                if not isinstance(usage, dict):
                    continue
                ts = o.get("timestamp") or ""
                day = ts[:10] if len(ts) >= 10 else "no-date"
                model = prices.model_id(msg.get("model"))
                vals = prices.measure(model, usage)
                rec = ((day, model, vals), clock.key)
                mid = msg.get("id")
                if mid:
                    seen[mid] = rec           # keep-LAST: later snapshot supersedes
                else:
                    anon.append(rec)
    except OSError:
        return []
    return [r for r, at in list(seen.values()) + anon if clock.admits_time(at)]


def selftest():
    """Regression fixture: thinking/tool_use/text records of ONE message count ONCE
    (keeping the LAST usage snapshot), independent messages still count separately."""
    import tempfile

    def rec(mid, out, day="2026-07-11", model="claude-opus-4-8"):
        m = {"usage": {"input_tokens": 1, "output_tokens": out,
                       "cache_creation_input_tokens": 10, "cache_read_input_tokens": 100},
             "model": model}
        if mid:
            m["id"] = mid
        return json.dumps({"timestamp": day + "T12:00:00Z", "message": m})

    lines = [
        rec("msg_A", 10),   # same message, three content-block records,
        rec("msg_A", 20),   # usage snapshot evolving 10 -> 20 -> 30
        rec("msg_A", 30),
        rec("msg_B", 5),    # a second, independent message
        rec(None, 7),       # a record with no id: counts once, as-is
    ]
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        recs = scan_file(path)
        total_out = sum(v["out"] for (_, _, v) in recs)
        assert len(recs) == 3, "expected 3 deduped records (A,B,anon), got %d" % len(recs)
        assert total_out == 30 + 5 + 7, "expected out=42 (keep-LAST for msg_A), got %d" % total_out
        assert sum(v["cw"] for (_, _, v) in recs) == 30, "cw must count once per message"
        # naive comparison: proves the fixture would inflate without dedup
        naive_out = 10 + 20 + 30 + 5 + 7
        assert naive_out != total_out
        print("selftest OK: 5 records -> 3 messages, out=%d (naive would be %d)" % (total_out, naive_out))
        return 0
    finally:
        os.unlink(path)


def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    focus_day = sys.argv[1] if len(sys.argv) > 1 else None
    maxage_days = int(sys.argv[2]) if len(sys.argv) > 2 else 4
    window = transcript_window.Window.last_days(maxage_days, time.time())

    accum = defaultdict(lambda: defaultdict(int))
    scanned = 0
    for f in glob.glob(os.path.join(ROOT, "**", "*.jsonl"), recursive=True):
        if not window.file_may_hold(f):
            continue
        kind = "fleet" if ("subagents" in f and "workflows" in f) else "main"
        proj = proj_of(f, ROOT)
        scanned += 1
        for day, model, vals in scan_file(f, window):
            k = accum[(proj, day, model, kind)]
            for kk, vv in vals.items():
                k[kk] += vv

    days = sorted({day for (_, day, _, _) in accum})
    if focus_day:
        days = [d for d in days if d == focus_day]
    print(prices.HEADER)
    print(prices.SCOPE)
    print(prices.WRITE_ASSUMPTION)
    print("Dollar totals and shares cover priced calls only; unpriced calls are listed separately.")
    print("files scanned (mtime<=%dd): %d   [dedup by (file, message.id), keep-last]\n" % (maxage_days, scanned))

    for label in days:
        per_proj, per_model, per_kind = (defaultdict(lambda: defaultdict(int)) for _ in range(3))
        cells = []
        for (proj, day, model, kind), d in accum.items():
            if day != label:
                continue
            for kk, vv in d.items():
                per_proj[proj][kk] += vv
                per_model[model][kk] += vv
                per_kind[kind][kk] += vv
            cells.append((d["usd"], proj, model, kind, dict(d)))
        total = defaultdict(int)
        for d in per_proj.values():
            for key, value in d.items():
                total[key] += value
        tot = total["usd"]

        def share(d):
            if not d.get("priced") or not tot:
                return "n/a"
            return "%.1f%%" % (100 * d["usd"] / tot)

        print("############ %s  (API-list equivalent %s) ############" % (
            label, prices.cost_label(total)))
        for proj, d in sorted(per_proj.items(), key=lambda kv: kv[1]["usd"], reverse=True):
            print("  %6s  %-48s %s out=%.2fM cw5=%.2fM cw1=%.2fM cr=%.2fM" % (
                share(d), proj[:48], prices.cost_label(d), d["out"] / 1e6,
                d["cw5"] / 1e6, d["cw1"] / 1e6, d["cr"] / 1e6))
        print("  model:")
        for line in prices.model_lines(per_model):
            print(line)
        print("  kind :", ", ".join("%s %s (%s)" % (k, prices.cost_label(d), share(d))
              for k, d in sorted(per_kind.items(), key=lambda kv: kv[1]["usd"], reverse=True)))
        print("  top cells:")
        for c, proj, model, kind, d in sorted(cells, reverse=True)[:10]:
            print("    %6s  %-42s %s %-6s %s" % (
                share(d), proj[:42], model, kind, prices.cost_label(d)))
        print()


if __name__ == "__main__":
    main()
