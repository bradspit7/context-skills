#!/usr/bin/env python
"""guard-replay.py -- replay every U3 guard card over the transcript corpus, read-only,
and decide which `log` cards have earned their designed mode.

The cards are the SHIPPED ones: guard_cards.py is imported from the shared scripts folder
(UPGRADE_LOOP_SCRIPTS, default ~/.claude, where guard_cards.py and hooklib.py install), never
copied (G#415), and every card is forced to `log` for the run. Each shell call is paired
with its result (hooklib.paired_calls) and judged with the cwd its session had; each Edit /
MultiEdit is judged against the originalFile its result carries (an edit whose result has
none -- subagent transcripts carry no toolUseResult -- is counted, not judged); each Write
is judged from its own content (no result needed). Agent/Task route fires (a reading helper
the codex-route card would deny) are counted at tool_use, per 1,000 Agent/Task calls, even
when no result follows; a stated route that passes is counted apart (agent_passes).

PRECISION, pre-registered per card (plan Task 8) -- a fire is a TRUE fire when its result
shows the failure the card predicts:
  bare-python3                       is_error, or "Python was not found"
  command-length, command-length-band,
  heredoc-backtick                   "unexpected EOF while looking for matching"
  grep-i-multi                       the result starts "Exit code 134"
  msys-drive-path,                   a not-found error naming the git-bash drive form it was
  msys-drive-path-hint               handed, as a desktop printed them (2026-11-01): git
                                     "cannot change to '/c/...'" and "could not read log file
                                     '/c/...'", python "can't open file 'C:\\c\\...'" and
                                     "No such file or directory: '/c/...'", node "Cannot find
                                     module 'C:\\c\\...'" -- and since Codex 20261101-121821-
                                     bd87e3 P5 the path named must be the very one the card
                                     says the program received (SIGNAL_DETAIL)
  heredoc-py-escape                  the failure the card predicts python hits once the Bash tool
                                     has halved the body's backslashes (guard_cards.
                                     heredoc_py_escape_detail, handed over through SIGNAL_DETAIL):
                                     "SyntaxError" for a predicted SyntaxError; an invalid-escape
                                     warning naming one of the predicted escapes otherwise. A
                                     prediction that leaves no trace in the result (a control
                                     byte or a changed literal written into a file) is REFUSED:
                                     counted beside the precision, never in it
  ps-tilde                          a not-found error naming the literal `~` it was handed,
                                     as PS 5.1 printed them (a desktop, 2026-10-28): python
                                     "can't open file '...\\~\\...'", git "cannot change to
                                     '~...'", node "Cannot find module '...\\~\\...'"
  edit-trailing-join                 exact: the character after the match (in originalFile,
                                     as the earlier edits of the call leave it) is neither
                                     whitespace nor end-of-file
Every other card leaves no signal in its result and is reported as fires only
("unmeasurable"); playwright-route-default (Edit/MultiEdit/Write of a .py) is one of them,
per 1,000 edit calls judged plus Write calls.

ARMING RULE (plan decision 3): a card now in `log` whose precision is >= 0.8 over >= 5
fires is proposed for its designed mode -- `warn` for the hint cards, `deny` for
edit-trailing-join and msys-drive-path (a queue decision, 2026-10-17: no form of such a command
can work, so a deny that carries the fix costs nothing a warn would save). The script only
reports; the modes are changed in guard_cards.CARDS.

PRIVACY: any path containing a marker listed in TRANSCRIPT_SENSITIVE_PROJECTS (comma-separated,
case-insensitive; the projects that handle sensitive personal data) is skipped before it is
opened, so no regex ever runs over it (the same rule as baseline-metrics.py). Output is counts
only -- never a command, a path from a transcript, or a result.

--rewrite-check (commit responsibility record, design revision 4, build step 3) replays the
session-trailer card instead, each call with its own placeholder session ids and with
amend_reads off (the replay never runs git log), and judges every rewrite against the
independent parse-only oracles in rewrite_oracle.py: mvdan/sh (shfmt --to-json) for Bash
calls, from its own virtual environment (--shfmt), and PowerShell's parser for PowerShell
calls. It reports calls read / evaluated / unevaluated, rewritten calls and sites per tool,
skips by reason, FALSE REWRITES (a rewritten site that is not a commit site to the oracle),
re-parse failures, gaps (commit sites not rewritten) by shape, and session-trailer-explicit
fires on calls with no commit site. Zero false rewrites, zero re-parse and edit failures,
zero false denies and every rewritten call evaluated is what moves session-trailer to
`rewrite` and session-trailer-explicit to `deny`; the script only reports. Exit 0 PASS,
1 FAIL or INCOMPLETE, 2 INVALID (an oracle that could not run, or a tool with no rewrites).

Usage:
  python guard-replay.py [--root DIR] [--json OUT]
  python guard-replay.py --rewrite-check [--root DIR] [--json OUT] [--shfmt PATH]
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
# The shared hook modules (guard_cards.py, hooklib.py): UPGRADE_LOOP_SCRIPTS, else ~/.claude,
# where they install flat. Point it at a repo's scripts folder to replay an uninstalled change.
SCRIPTS = os.environ.get("UPGRADE_LOOP_SCRIPTS") or os.path.join(os.path.expanduser("~"), ".claude")
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, HERE)
import guard_cards  # noqa: E402
import hooklib  # noqa: E402
import rewrite_oracle  # noqa: E402

SHELL_TOOLS = guard_cards.SHELL_TOOLS
EDIT_TOOLS = guard_cards.EDIT_TOOLS
WRITE_TOOLS = guard_cards.WRITE_TOOLS
EOF_SIG = "unexpected EOF while looking for matching"
_EXIT134_RE = re.compile(r"\s*Exit code 134\b")
# ps-tilde: captured through the PowerShell tool on a desktop 2026-10-28 (PS 5.1.26100.9711),
# each tied to the `~` it was handed, so a not-found error on a `~`-less path never counts:
#   python ~/missing-zz.py  ...python.exe: can't open file
#                           'C:\\work\\repo\\~\\missing-zz.py': [Errno 2] ...
#   git -C ~ status         fatal: cannot change to '~': No such file or directory
#   git -C ~/zz-missing     fatal: cannot change to '~/zz-missing': No such file or directory
#   node ~/missing-zz.js    Error: Cannot find module 'C:\work\repo\~\missing-zz.js'
_PS_TILDE_SIG_RE = re.compile(
    r"can't open file '[^'\n]*[\\/]~(?:[\\/]|')"
    r"|cannot change to '~(?:[\\/][^'\n]*)?'"
    r"|Cannot find module '[^'\n]*[\\/]~(?:[\\/]|')")
# msys-drive-path: captured through the Bash tool on a desktop 2026-11-01 (git-bash 5.2.37), each
# tied to the single-letter drive directory the `/c/...` form becomes, so a not-found error on a
# Windows-form path never counts (git commit -F's line is from a 2026-08 corpus result):
#   MSYS_NO_PATHCONV=1 git -C /c/Windows/zz-missing-probe status
#     fatal: cannot change to '/c/Windows/zz-missing-probe': No such file or directory
#   MSYS_NO_PATHCONV=1 python /c/Windows/zz-missing-probe.py
#     ...python.exe: can't open file 'C:\\c\\Windows\\zz-missing-probe.py': [Errno 2] ...
#   MSYS_NO_PATHCONV=1 python -c "import sys; open(sys.argv[1])" /c/Windows/zz-missing-probe.txt
#     FileNotFoundError: [Errno 2] No such file or directory: '/c/Windows/zz-missing-probe.txt'
#   MSYS_NO_PATHCONV=1 node /c/Windows/zz-missing-probe.js
#     Error: Cannot find module 'C:\c\Windows\zz-missing-probe.js'
#   MSYS_NO_PATHCONV=1 git commit -F "/c/Users/.../msg.txt"
#     fatal: could not read log file '/c/Users/.../msg.txt': No such file or directory
# Codex 20261101-121821-bd87e3 P5: a one-letter first directory is an ordinary Windows path
# (`C:\w\proj\gone.py`); a suppressed conversion of `/c/x` gives `C:\c\x` -- the drive letter
# repeated as the first directory (backreference, case-insensitive). With the card's own
# argument in hand (the replay passes it), the error must name THAT path: msys_drive_signal.
_MSYS_DRIVE_SIG_RE = re.compile(
    r"cannot change to '/[A-Za-z]/"
    r"|could not read log file '/[A-Za-z]/"
    r"|No such file or directory: '/[A-Za-z]/"
    r"|can't open file '([A-Za-z]):\\{1,2}\1\\{1,2}"
    r"|Cannot find module '([A-Za-z]):\\{1,2}\2\\{1,2}", re.I)


def _named_path_re(path):
    """A quoted error path that IS `path` (a git-bash drive path, `/c/x/y`): as the program was
    handed it (`'/c/x/y'`), or resolved on the current drive (`'C:\\c\\x\\y'`, `'C:\\\\c\\\\...'`
    as python's repr prints it)."""
    body = r"[\\/]{1,2}".join(re.escape(p) for p in path.rstrip("/").split("/"))
    return re.compile(r"'(?:[A-Za-z]:)?" + body + r"[\\/]*'", re.I)


def msys_drive_signal(txt, path=None):
    """msys-drive-path's signal: the result names the drive-form path the card says the program
    received (`path`), or -- with no path given -- a path of the shape a suppressed conversion
    leaves (_MSYS_DRIVE_SIG_RE)."""
    if path:
        return bool(_named_path_re(path).search(txt))
    return bool(_MSYS_DRIVE_SIG_RE.search(txt))


def heredoc_py_escape_signal(txt, detail=None):
    """heredoc-py-escape's signal: True when the result shows the failure the card predicts
    (`detail`, guard_cards.heredoc_py_escape_detail of the call) -- a SyntaxError, or an
    invalid-escape warning naming one of the escapes it predicts (read with the card's own
    guard_cards.escapes_named) -- False when it does not, and None (refused) when the
    prediction is silent: a control byte or a changed literal written into a file leaves no
    trace in the result of the call that writes it."""
    if not detail:
        return False
    reasons, escapes, _line = detail
    if "syntax-error" in reasons:
        return "SyntaxError" in txt
    if "invalid-escape" in reasons:
        return bool(set(escapes) & set(guard_cards.escapes_named(txt)))
    return None

# card -> fn(is_error, result_text) -> True for a fire the result confirms, False for one it
# does not, None for one it cannot judge (refused: counted, never in the precision)
SIGNALS = {
    "bare-python3": lambda err, txt: err or "Python was not found" in txt,
    "command-length": lambda err, txt: EOF_SIG in txt,
    "command-length-band": lambda err, txt: EOF_SIG in txt,
    "heredoc-backtick": lambda err, txt: EOF_SIG in txt,
    "grep-i-multi": lambda err, txt: bool(_EXIT134_RE.match(txt[:200])),
    "msys-drive-path": lambda err, txt, path=None: msys_drive_signal(txt, path),
    "msys-drive-path-hint": lambda err, txt, path=None: msys_drive_signal(txt, path),
    "heredoc-py-escape": lambda err, txt, detail=None: heredoc_py_escape_signal(txt, detail),
    "ps-tilde": lambda err, txt: bool(_PS_TILDE_SIG_RE.search(txt)),
}
# card -> fn(ctx) -> the extra argument its signal takes: the msys cards' drive-form path, so a
# not-found error on ANOTHER path never confirms the fire (Codex 20261101-121821-bd87e3 P5).
SIGNAL_DETAIL = {
    "msys-drive-path": lambda ctx: guard_cards.msys_drive_path_detail(ctx, "msys-drive-path"),
    "msys-drive-path-hint": lambda ctx: guard_cards.msys_drive_path_detail(
        ctx, "msys-drive-path-hint"),
    # heredoc-py-escape: what the halving makes python hit, so the result is read for THAT.
    "heredoc-py-escape": lambda ctx: guard_cards.heredoc_py_escape_detail(ctx),
}
EDIT_CARD = "edit-trailing-join"
ARM_PRECISION = 0.8
ARM_MIN_FIRES = 5


DESIGNED_DENY = (EDIT_CARD, "msys-drive-path")


def designed_mode(card):
    return "deny" if card in DESIGNED_DENY else "warn"


SENSITIVE_MARKERS = tuple(m.strip().upper() for m in
                          os.environ.get("TRANSCRIPT_SENSITIVE_PROJECTS", "").split(",") if m.strip())


def is_sensitive(path):
    return any(m in str(path).upper() for m in SENSITIVE_MARKERS)


def classify(rel_parts):
    """main / task / workflow for a transcript path relative to the root, else None
    (baseline-metrics.py's layout; journal.jsonl is a workflow journal, not a transcript)."""
    name = rel_parts[-1]
    if not name.endswith(".jsonl") or name == "journal.jsonl":
        return None
    if len(rel_parts) == 2:
        return "main"
    if len(rel_parts) == 4 and rel_parts[2] == "subagents":
        return "task"
    if len(rel_parts) == 6 and rel_parts[2] == "subagents" and rel_parts[3] == "workflows":
        return "workflow"
    return None


def discover(root, counts):
    """[(path, kind)] for every transcript under root. Sensitive dirs are pruned before they
    are listed and sensitive files before they are opened."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        keep = []
        for d in dirnames:
            if is_sensitive(os.path.join(dirpath, d)):
                counts["sensitive_paths_skipped"] += 1
            elif d not in ("tool-results", "memory"):
                keep.append(d)
        dirnames[:] = keep
        for fn in filenames:
            if not fn.endswith(".jsonl"):
                continue
            p = os.path.join(dirpath, fn)
            if is_sensitive(p):
                counts["sensitive_paths_skipped"] += 1
                continue
            kind = classify(os.path.relpath(p, root).replace("\\", "/").split("/"))
            if kind is None:
                counts["ignored_jsonl"] += 1
                continue
            found.append((p, kind))
    return found


def summarize(tu):
    """What the replay needs from a tool_use, and only for shell and edit calls."""
    name = tu.get("name")
    inp = tu.get("input")
    if not isinstance(inp, dict):
        return None
    if name in SHELL_TOOLS:
        cmd = inp.get("command")
        if not isinstance(cmd, str):
            return None
        return {"t": name, "c": cmd, "bg": inp.get("run_in_background") is True}
    if name in EDIT_TOOLS or name in WRITE_TOOLS:
        return {"t": name, "i": inp}
    return None


def new_row():
    return {"fires": 0, "numerator": 0, "judged": 0, "refused": 0, "card_errors": 0}


def replay(root):
    counts = Counter()
    rows = defaultdict(new_row)
    t0 = time.time()
    def summarize_call(tu):
        if tu.get("name") not in guard_cards.AGENT_TOOLS:
            return summarize(tu)
        counts["agent_calls"] += 1
        ctx = guard_cards.AgentCtx.from_tool_input(tu["name"], tu.get("input"))
        if ctx is not None:
            for v in guard_cards.evaluate(ctx, force="log", cards=guard_cards.AGENT_CARDS):
                if v.passed:  # a stated route: the hook logs it, it never fires
                    counts["agent_passes"] += 1
                    continue
                rows[v.card]["card_errors" if v.action == "card-error" else "fires"] += 1
        return None  # the pairer never retains a helper prompt

    for path, kind in discover(root, counts):
        counts["transcripts"] += 1
        counts["transcripts_" + kind] += 1
        try:
            pairs = list(hooklib.paired_calls([path], summarize_call))
        except (OSError, ValueError, MemoryError):
            counts["unreadable"] += 1
            continue
        for summary, result, event in pairs:
            if summary is None:
                continue
            err = hooklib.is_error(result)
            txt = hooklib.result_text(result)
            cwd = event.get("cwd") if isinstance(event.get("cwd"), str) else ""
            if summary["t"] in SHELL_TOOLS:
                counts["shell_calls"] += 1
                ctx = guard_cards.Ctx(summary["t"], summary["c"], cwd=cwd,
                                      background=summary["bg"])
                for v in guard_cards.evaluate(ctx, force="log"):
                    row = rows[v.card]
                    if v.action == "card-error":
                        row["card_errors"] += 1
                        continue
                    row["fires"] += 1
                    sig = SIGNALS.get(v.card)
                    if sig is not None:
                        detail = SIGNAL_DETAIL.get(v.card)
                        args = (err, txt) if detail is None else (err, txt, detail(ctx))
                        verdict = sig(*args)
                        if verdict is None:
                            row["refused"] += 1     # no result can judge this fire
                            continue
                        row["judged"] += 1
                        if verdict:
                            row["numerator"] += 1
                continue
            if summary["t"] in WRITE_TOOLS:
                counts["write_calls"] += 1
                wctx = guard_cards.EditCtx.from_tool_input(summary["t"], summary["i"], cwd)
                if wctx is None:
                    continue
                for v in guard_cards.evaluate(wctx, force="log", cards=guard_cards.EDIT_CARDS):
                    row = rows[v.card]
                    if v.action == "card-error":
                        row["card_errors"] += 1
                    else:
                        row["fires"] += 1
                continue
            counts["edit_calls"] += 1
            tur = event.get("toolUseResult")
            orig = tur.get("originalFile") if isinstance(tur, dict) else None
            if not isinstance(orig, str):
                continue
            ectx = guard_cards.EditCtx.from_tool_input(summary["t"], summary["i"], cwd,
                                                       file_text=orig)
            if ectx is None:
                continue
            counts["edit_calls_judged"] += 1
            for v in guard_cards.evaluate(ectx, force="log", cards=guard_cards.EDIT_CARDS):
                row = rows[v.card]
                if v.action == "card-error":
                    row["card_errors"] += 1
                    continue
                row["fires"] += 1
                if v.card != EDIT_CARD:
                    continue                   # fires only: no exact signal for the others
                row["judged"] += 1
                detail = guard_cards.edit_join_detail(ectx.file_path, orig, ectx.edits)
                if detail is not None:
                    _i, cur, end = detail
                    if end < len(cur) and not cur[end].isspace():
                        row["numerator"] += 1
    counts["seconds"] = int(time.time() - t0)
    return counts, rows


def table(counts, rows):
    edit_cards = set(c[0] for c in guard_cards.EDIT_CARDS)
    agent_cards = set(c[0] for c in guard_cards.AGENT_CARDS)
    out = {}
    for card, _, mode in guard_cards.CARDS + guard_cards.EDIT_CARDS + guard_cards.AGENT_CARDS:
        r = rows.get(card, new_row())
        measurable = card in SIGNALS or card == EDIT_CARD
        if card == EDIT_CARD:
            den, of = counts.get("edit_calls_judged", 0), "edit calls judged"
        elif card in edit_cards:
            den = counts.get("edit_calls_judged", 0) + counts.get("write_calls", 0)
            of = "edit and write calls judged"
        elif card in agent_cards:
            den, of = counts.get("agent_calls", 0), "Agent/Task calls"
        else:
            den, of = counts.get("shell_calls", 0), "shell calls"
        precision = (r["numerator"] / float(r["judged"])) if (measurable and r["judged"]) else None
        arm = None
        if mode == "log" and measurable and r["judged"] >= ARM_MIN_FIRES \
                and precision is not None and precision >= ARM_PRECISION:
            arm = designed_mode(card)
        # A per-tool exception (guard_cards.TOOL_MODES) is shown beside the registry mode, so
        # "already rewrite" never hides a shell the card only logs on (Codex 20261029-192335-6a1485).
        per_tool = getattr(guard_cards, "TOOL_MODES", {}).get(card, {})
        out[card] = {
            "mode_now": mode + "".join("; %s: %s" % kv for kv in sorted(per_tool.items())),
            "fires": r["fires"],
            "per_1000": round(r["fires"] * 1000.0 / den, 2) if den else None,
            "per_1000_of": of,
            "measurable": measurable,
            "numerator": r["numerator"] if measurable else None,
            "denominator": r["judged"] if measurable else None,
            "refused": r["refused"] if measurable else None,
            "precision": round(precision, 3) if precision is not None else None,
            "card_errors": r["card_errors"], "arm": arm}
    return out


def fmt_precision(row):
    if not row["measurable"]:
        return "unmeasurable"
    refused = (" +%d refused" % row["refused"]) if row.get("refused") else ""
    if not row["denominator"]:
        return "0/0 (no fires)" + refused
    return "%d/%d (%.2f)%s" % (row["numerator"], row["denominator"], row["precision"], refused)


REWRITE_CARD = "session-trailer"
EXPLICIT_CARD = "session-trailer-explicit"
COMMAND_TYPE = {"Bash": "CallExpr", "PowerShell": "CommandAst"}
QUIET_REASONS = ("stampable", "cli-only")


# A word that could name git: its three letters with only quotes or backslashes between them
# (`git`, `g\it`, `"g"it`). A call with no such sequence cannot name git without an
# expansion, so it is counted, not parsed; a call the card rewrites or denies is parsed
# whatever its spelling (Codex 124247-4b2e5a: a plain `git` substring test dropped `g\it`).
_GIT_LETTERS = re.compile(r"""g[\\'"]*i[\\'"]*t""", re.I)


def shell_tool_uses(path, counts):
    """(tool, command, background, cwd) for every Bash / PowerShell tool_use of one
    transcript, with or without a result after it (a parse needs none; Codex: pairing with
    results dropped interrupted calls). A line that is not JSON is counted as malformed; a
    file that cannot be read is counted as unreadable."""
    out, seen = [], set()
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    counts["malformed_lines"] += 1
                    continue
                msg = ev.get("message") if isinstance(ev, dict) else None
                content = msg.get("content") if isinstance(msg, dict) else None
                if not isinstance(content, list):
                    continue
                cwd = ev.get("cwd") if isinstance(ev.get("cwd"), str) else ""
                for block in content:
                    if not isinstance(block, dict) or block.get("type") != "tool_use":
                        continue
                    tid = block.get("id")
                    if isinstance(tid, str) and tid:     # a repeated record of one call
                        if tid in seen:
                            continue
                        seen.add(tid)
                    s = summarize(block)
                    if s is not None and s["t"] in SHELL_TOOLS:
                        out.append((s["t"], s["c"], s["bg"], cwd))
    except OSError:
        counts["unreadable"] += 1
        return []
    return out


def collect_rewrite_calls(root, counts):
    """One record per shell call that could name git, with both trailer cards' verdicts
    under that call's own placeholder ids (`own` is the trailer value the card must write)."""
    calls = []
    for path, kind in discover(root, counts):
        counts["transcripts"] += 1
        counts["transcripts_" + kind] += 1
        for tool, text, bg, cwd in shell_tool_uses(path, counts):
            counts["shell_calls"] += 1
            cli, app = rewrite_oracle.placeholder_ids(counts["shell_calls"])
            ctx = guard_cards.Ctx(tool, text, cwd=cwd, background=bg, session_id=cli,
                                  host_session_id=app, amend_reads=False)
            rec = {"tool": tool, "text": text, "hit": None, "explicit": False,
                   "card_error": False, "own": cli + " " + app}
            try:
                rec["hit"] = guard_cards.card_session_trailer(ctx)
                rec["explicit"] = guard_cards.card_session_trailer_explicit(ctx) is not None
            except Exception:  # noqa: BLE001 -- counted, and the call is unevaluated
                rec["card_error"] = True
            hit = rec["hit"]
            if not (rec["card_error"] or rec["explicit"] or (hit is not None and hit.rewrite)
                    or _GIT_LETTERS.search(text)):
                counts["calls_without_git_letters"] += 1
                continue
            calls.append(rec)
    return calls


def judge_rewrites(calls, results, arg_opts):
    """The report's counters from the card's records and the oracles' parses. Every
    failure counter is kept per tool ("<name>_<tool>"), so each tool gets its own verdict."""
    c = Counter()
    reasons, false_at, reparse, edit_fail, gaps = (Counter(), Counter(), Counter(), Counter(),
                                                   Counter())
    for i, rec in enumerate(calls):
        tool, hit = rec["tool"], rec["hit"]
        c["calls_read"] += 1
        if rec["card_error"]:
            c["unevaluated_card_error"] += 1
            c["unevaluated_card_error_" + tool] += 1
            continue
        res = results[i]
        rewritten = hit is not None and hit.rewrite is not None
        if hit is not None:
            for code in (hit.reason or "").split(","):
                if code:
                    reasons[code] += 1
        if rewritten:
            c["rewritten_calls_" + tool] += 1
        if rec["explicit"]:
            c["explicit_fires"] += 1
        if res.get("error"):
            c["unevaluated_parse_error"] += 1
            if rewritten:
                c["rewritten_calls_unevaluated_" + tool] += 1
                c["rewritten_sites_unevaluated_" + tool] += len(hit.edits or ())
            if rec["explicit"]:
                c["explicit_unevaluated_" + tool] += 1
            continue
        c["calls_evaluated"] += 1
        sites, uncertain = rewrite_oracle.commit_sites(res, arg_opts, tool)
        c["uncertain_commit_words"] += len(uncertain)
        c["commit_sites_" + tool] += len(sites)
        if rec["explicit"] and not rewrite_oracle.explicit_justified(res, arg_opts, tool):
            # A deny on a call whose positions the parse cannot fix may be a commit that
            # writes the trailer: not certified, but not a proven false deny either (Codex
            # 20261029-145824-c1f4b7). A call that provably runs no commit stays false.
            if uncertain:
                c["explicit_uncertain_" + tool] += 1
            else:
                c["explicit_false_denies_" + tool] += 1
        stamped = set()
        if rewritten:
            spans, err = rewrite_oracle.check_edits(rec["text"], hit.rewrite, hit.edits,
                                                    own=rec["own"])
            if err:
                edit_fail["%s:%s" % (tool, err)] += 1
                c["edit_failures_" + tool] += 1
            else:
                for site, _pre, _suf in spans:
                    c["rewritten_sites_" + tool] += 1
                    stamped.add(site)
                    if site in sites:
                        continue
                    if site in uncertain:
                        c["rewritten_sites_uncertain_" + tool] += 1
                        continue
                    c["false_rewrites_" + tool] += 1
                    false_at["%s:%s" % (tool, rewrite_oracle.node_type_at(res, site))] += 1
                fails = rewrite_oracle.compare_trees(res, results[(i, "new")], spans, arg_opts,
                                                     tool, COMMAND_TYPE[tool])
                c["reparse_checked"] += 1
                if fails:
                    c["reparse_failed_calls_" + tool] += 1
                    for f in fails:
                        reparse["%s:%s" % (tool, f)] += 1
        why = "not-seen" if hit is None else ",".join(
            r for r in sorted(set((hit.reason or "").split(","))) if r and r not in QUIET_REASONS) \
            or "none"
        for site, shape in sites.items():
            if site not in stamped:
                gaps["%s | %s | card: %s" % (tool, shape, why)] += 1
    for name in ("false_rewrites", "reparse_failed_calls", "edit_failures",
                 "explicit_false_denies", "rewritten_calls_unevaluated",
                 "rewritten_sites_unevaluated", "rewritten_sites_uncertain",
                 "explicit_unevaluated", "explicit_uncertain"):
        c[name] = sum(c[name + "_" + t] for t in SHELL_TOOLS)
    return c, reasons, false_at, reparse, edit_fail, gaps


FAILURE_COUNTERS = ("false_rewrites", "reparse_failed_calls", "edit_failures",
                    "explicit_false_denies")
# Not wrong, but not certified: a rewrite or a deny the oracle could not judge.
UNCERTIFIED_COUNTERS = ("rewritten_calls_unevaluated", "unevaluated_card_error",
                        "rewritten_sites_uncertain", "explicit_unevaluated",
                        "explicit_uncertain")


def tool_verdict(c, tool):
    """PASS / FAIL / INCOMPLETE / INVALID for one tool's share of the corpus."""
    if any(c[n + "_" + tool] for n in FAILURE_COUNTERS):
        return "FAIL"
    if c["rewritten_sites_" + tool] == 0:
        return "INVALID"
    if any(c[n + "_" + tool] for n in UNCERTIFIED_COUNTERS):
        return "INCOMPLETE"
    return "PASS"


def rewrite_report(calls, results, arg_opts, counts=None):
    """(report dict, overall verdict). The overall verdict is the worst tool's: FAIL, then
    INVALID, then INCOMPLETE; PASS only when every tool passes."""
    c, reasons, false_at, reparse, edit_fail, gaps = judge_rewrites(calls, results, arg_opts)
    c.update(counts or {})
    by_tool = dict((t, tool_verdict(c, t)) for t in SHELL_TOOLS)
    verdict = next((v for v in ("FAIL", "INVALID", "INCOMPLETE") if v in by_tool.values()),
                   "PASS")
    report = {"counts": dict(c), "skips_by_reason": dict(reasons),
              "false_rewrites_by_node": dict(false_at), "reparse_failures": dict(reparse),
              "edit_failures": dict(edit_fail), "gaps_by_shape": dict(gaps),
              "git_arg_opts": sorted(arg_opts), "verdict_by_tool": by_tool,
              "verdict": verdict}
    return report, verdict


def parse_calls(calls, shfmt=None):
    """{call index (original) or (index, "new") (the rewrite): parse result}."""
    results = {}
    for tool in SHELL_TOOLS:
        reqs, keys = [], {}
        for i, rec in enumerate(calls):
            if rec["tool"] != tool or rec["card_error"]:
                continue
            hit = rec["hit"]
            rewritten = hit is not None and hit.rewrite is not None
            reqs.append(("o%d" % i, rec["text"], rewritten))
            keys["o%d" % i] = i
            if rewritten:
                reqs.append(("n%d" % i, hit.rewrite, True))
                keys["n%d" % i] = (i, "new")
        got = rewrite_oracle.run_oracle(tool, reqs, shfmt=shfmt)
        for rid, res in got.items():
            results[keys[rid]] = res
    return results


def rewrite_check(root, shfmt=None):
    """(report dict, verdict) for --rewrite-check. Raises rewrite_oracle.OracleError when an
    oracle cannot run (INVALID, never a pass)."""
    counts = Counter()
    t0 = time.time()
    calls = collect_rewrite_calls(root, counts)
    arg_opts = rewrite_oracle.git_arg_opts()
    results = parse_calls(calls, shfmt)
    counts["seconds"] = int(time.time() - t0)
    return rewrite_report(calls, results, arg_opts, counts)


def print_rewrite_report(report):
    c = Counter(report["counts"])
    print("guard-replay --rewrite-check: %s judged by independent parsers over the transcript "
          "corpus (read-only; counts only)" % REWRITE_CARD)
    print("DENOMINATOR  transcripts %d (main %d, task %d, workflow %d) / sensitive paths skipped "
          "%d / unreadable %d / malformed lines %d / shell calls %d (with or without a "
          "result) / with no g-i-t letter sequence (cannot name git without an expansion; not "
          "parsed) %d / %ds"
          % (c["transcripts"], c["transcripts_main"], c["transcripts_task"],
             c["transcripts_workflow"], c["sensitive_paths_skipped"], c["unreadable"],
             c["malformed_lines"], c["shell_calls"], c["calls_without_git_letters"],
             c["seconds"]))
    print("ORACLES  Bash: mvdan/sh (shfmt --to-json, virtual environment) / PowerShell: its "
          "own parser / git global options taking a value, from git(1): %s"
          % " ".join(report["git_arg_opts"]))
    print("calls read %d: evaluated %d, unevaluated %d (parse error %d, card error %d); "
          "`commit` words in calls whose positions the parse cannot fix (an expansion that "
          "may be several words, or none) %d"
          % (c["calls_read"], c["calls_evaluated"],
             c["unevaluated_parse_error"] + c["unevaluated_card_error"],
             c["unevaluated_parse_error"], c["unevaluated_card_error"],
             c["uncertain_commit_words"]))
    for tool in SHELL_TOOLS:
        print("%-10s commit sites (oracle) %d; rewritten calls %d, sites %d; not certified: "
              "rewritten calls it could not parse %d, rewritten sites in uncertain calls %d, "
              "denies on calls it could not parse %d, denies on uncertain calls %d -- %s"
              % (tool, c["commit_sites_" + tool], c["rewritten_calls_" + tool],
                 c["rewritten_sites_" + tool], c["rewritten_calls_unevaluated_" + tool],
                 c["rewritten_sites_uncertain_" + tool], c["explicit_unevaluated_" + tool],
                 c["explicit_uncertain_" + tool], report["verdict_by_tool"][tool]))
    print("skips by reason (per call): %s" % (", ".join(
        "%s %d" % kv for kv in sorted(report["skips_by_reason"].items())) or "none"))
    print("FALSE REWRITES (rewritten, not a commit site): %d%s" % (
        c["false_rewrites"], "".join("\n  %s: %d" % kv for kv in
                                     sorted(report["false_rewrites_by_node"].items()))))
    print("re-parse: %d rewritten calls checked, %d failed%s" % (
        c["reparse_checked"], c["reparse_failed_calls"], "".join(
            "\n  %s: %d" % kv for kv in sorted(report["reparse_failures"].items()))))
    print("edit check failures: %d%s" % (sum(report["edit_failures"].values()), "".join(
        "\n  %s: %d" % kv for kv in sorted(report["edit_failures"].items()))))
    print("%s: fires %d, with no git commit call in the call that writes the trailer itself %d"
          % (EXPLICIT_CARD, c["explicit_fires"], c["explicit_false_denies"]))
    gaps = report["gaps_by_shape"]
    print("GAPS (a commit site not rewritten): %d%s" % (sum(gaps.values()), "".join(
        "\n  %s: %d" % kv for kv in sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0])))))
    v = report["verdict"]
    tail = {"PASS": "%s may move to `rewrite` and %s to `deny` (this script only reports; "
                    "the modes are changed in guard_cards.CARDS)" % (REWRITE_CARD, EXPLICIT_CARD),
            "FAIL": "the cards stay `log`",
            "INCOMPLETE": "rewrites or denies the oracle could not certify; the cards stay "
                          "`log`",
            "INVALID": "a tool has no rewritten site in this corpus, so its oracle certified "
                       "nothing; the cards stay `log`"}[v]
    print("VERDICT: %s (%s) -- %s" % (v, ", ".join(
        "%s %s" % kv for kv in sorted(report["verdict_by_tool"].items())), tail))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Replay the U3 guard cards over the transcript "
                                             "corpus (read-only, counts only).")
    ap.add_argument("--root", default=os.path.join(os.path.expanduser("~"), ".claude", "projects"))
    ap.add_argument("--json", help="also write the counts as JSON to this path")
    ap.add_argument("--rewrite-check", action="store_true",
                    help="judge the session-trailer card's rewrites against independent parsers")
    ap.add_argument("--shfmt", help="the shfmt binary for the Bash oracle (default: "
                    "$REWRITE_ORACLE_SHFMT, else %s)" % rewrite_oracle.default_shfmt())
    a = ap.parse_args(argv)
    if a.rewrite_check:
        try:
            report, verdict = rewrite_check(a.root, a.shfmt)
        except rewrite_oracle.OracleError as exc:
            print("VERDICT: INVALID -- an oracle could not run: %s" % exc)
            return 2
        print_rewrite_report(report)
        if a.json:
            with open(a.json, "w", encoding="utf-8", newline="") as fh:
                json.dump(report, fh, indent=2, sort_keys=True)
                fh.write("\n")
        return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 1, "INVALID": 2}[verdict]
    counts, rows = replay(a.root)
    tab = table(counts, rows)
    den = dict((k, counts.get(k, 0)) for k in (
        "transcripts", "transcripts_main", "transcripts_task", "transcripts_workflow",
        "sensitive_paths_skipped", "ignored_jsonl", "unreadable", "shell_calls", "edit_calls",
        "edit_calls_judged", "write_calls", "agent_calls", "agent_passes", "seconds"))
    print("guard-replay: every card forced to `log` over the transcript corpus (read-only; counts only)")
    print("DENOMINATOR  transcripts %(transcripts)d (main %(transcripts_main)d, task "
          "%(transcripts_task)d, workflow %(transcripts_workflow)d) / sensitive paths skipped "
          "%(sensitive_paths_skipped)d / unreadable %(unreadable)d / shell calls %(shell_calls)d / "
          "edit calls %(edit_calls)d (judged %(edit_calls_judged)d) / write calls "
          "%(write_calls)d / Agent/Task calls %(agent_calls)d (stated routes %(agent_passes)d) / "
          "%(seconds)ds" % den)
    print("%-24s %-8s %7s %10s  %-18s %s" % ("card", "mode", "fires", "per 1,000", "precision",
                                            "arming (>= 0.8 over >= 5 fires)"))
    for card, row in tab.items():
        arm = ("ARM -> %s" % row["arm"]) if row["arm"] else (
            "stays log" if row["mode_now"] == "log" else "already %s" % row["mode_now"])
        per = "-" if row["per_1000"] is None else "%.2f" % row["per_1000"]
        print("%-24s %-8s %7d %10s  %-18s %s%s" % (card, row["mode_now"], row["fires"], per,
                                                 fmt_precision(row), arm,
                                                 "  (card errors %d)" % row["card_errors"]
                                                 if row["card_errors"] else ""))
    print("(per 1,000 shell calls; edit-trailing-join per 1,000 edit calls judged; the other "
          "edit-guard cards per 1,000 edit calls judged plus write calls; codex-route per "
          "1,000 Agent/Task calls)")
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="") as fh:
            json.dump({"denominators": den, "cards": tab}, fh, indent=2, sort_keys=True)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
