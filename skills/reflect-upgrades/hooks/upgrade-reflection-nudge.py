#!/usr/bin/env python3
"""UserPromptSubmit hook: when the session produces a NEW signal worth reflecting on,
inject a non-blocking nudge to run the reflect-upgrades skill.

SIGNALS come from PAIRED tool calls -- each tool_use matched by id to its tool_result --
read from the main transcript AND every subagent / workflow agent transcript of the
session (<session>/subagents/*.jsonl, <session>/subagents/workflows/*/*.jsonl; a
workflow journal.jsonl is not a transcript). Classification uses structural fields only
(is_error, toolDenialKind, the tool name, the harness's bashEditDiff), never the text of
a result, so no free text from a live-data project is ever pattern-matched or logged:

  fail:<tool>        >= UPGRADE_NUDGE_FAIL_THRESHOLD errored results of that tool
                     (is_error true, not a denial) made in the MAIN transcript
  denied:<kind>      a hook/permission deny, a user rejection (the event's toolDenialKind)
  commit             a Bash/PowerShell call whose command, AFTER parsing (hooklib's
                     executable_text: quoted and heredoc data removed), runs `git commit`,
                     and whose result did not error
  memory-write       a successful Edit/Write/MultiEdit/NotebookEdit to */memory/*.md
  edits              the weak activity fallback: >= UPGRADE_NUDGE_EDIT_THRESHOLD
                     successful edits plus files a shell command wrote (bashEditDiff),
                     except a command that runs a HEAD-moving git subcommand (pull,
                     merge, checkout, ...: hooklib.git_tree_sync), whose files were
                     not written in the session

A failed or rejected edit is not an edit, `echo "git commit"` is not a commit, and a
`git pull` that fast-forwarded 114 files is not 114 edits.

WHICH TRANSCRIPTS COUNT TOWARD WHICH SIGNAL. denied:<kind>, commit, memory-write and
edits count calls from every transcript of the session: an agent's commit or file write
is the session's work. fail:<tool> counts only the MAIN transcript's own failed calls. An
errored result in a subagent or workflow agent transcript is that agent's normal probing,
and counting it reported a fan-out as a session in trouble: `fail:Bash (224 failed calls)`
from ~130 workflow agents (2026-09-23), `fail:Grep` / `fail:Read` on a session whose own
thread had no failing Grep or Read call (2026-09-24). The origin is the
transcript the call was PAIRED in (feed_event's `agent` tag), so an agent's background
launch stays the agent's even though its notification is read from the main file.

BACKGROUND shell calls count by their OUTCOME, never by their launch. The tool_result of a
background call is written when it starts (is_error false, "running in background"), so
it is parked until a task-notification names its tool_use id (hooklib.task_notifications:
queue-operation, queued_command attachment or user-message carrier, read once per id).
failed -> fail:<tool>; completed -> its commit key; stopped / killed -> nothing. A
background call whose notification never reaches a transcript never counts. Agent
transcripts are scanned before the main one, because an agent's notifications land in
the MAIN transcript and a notification read before its launch is ignored.

ONE NUDGE PER PIECE OF WORK. A piece of work is what the session does for one request of
the user's, through to the commit that lands it: its edits, commit and memory writes
share ONE nudge, and the next piece fires only once the user has asked again after that
landing and the new work reaches UPGRADE_NUDGE_PIECE_THRESHOLD file edits. The first piece
fires when any member reaches its bar (the old per-key bars) and its later members are
absorbed. A memory write never starts a piece (a memory edit counts as a memory write,
never as a file edit here); a follow-up that lands below the piece bar is not a new piece.
The user's request is a main-thread prompt whose origin kind is `human` (a
task-notification or a peer session's message is not one); a session with none after its
landing -- a session another session started, say -- has one piece. Piece steps are fed in
transcript-time order (agent files are read first, for the background rule below).
Measured on one machine, 30 days, 706 sessions (a replay of these rules over the past
transcripts): the per-key hook fired 1,122 times; this rule 989, of which 125 start a later
piece. A follow-up request's work has a median of 9 file edits against 27 for a session's
first piece, hence the bar of 25. Why: 3 nudges on one piece in one session, and 517 of
1,197 reflections said nothing (a review, 2026-11-05); a conductor nudged for a commit and
82 edits, then 4 hours later for a memory write while only recording a user answer
(2026-11-12).
The price: a merged later member's reflection is not prompted here. Of the 228 fires this
rule drops, the ledger matches 135 to a response and 26 of those produced something (about
1 in 5, against about 1 in 4 for first fires); the wrap's reflection still lists the
memory files written.

The trouble keys -- fail:<tool>, denied:<kind> -- DEDUPE PER SIGNAL, never a
once-per-session latch: each fires at most once per session, and a later NEW key fires
again, naming only the new key(s), whatever the piece is doing. A state saved before
pieces existed, or a session the older once-per-session hook nudged (its bare marker
`<session>`), starts with its piece nudged and open: it absorbs work until a commit is seen.

The judgment ("did we actually learn something tool-worthy") is left to the
reflect-upgrades skill the nudge points to -- a hook cannot make that call.

RECORD AFTER OUTPUT. The nudge text is written and flushed first; only then is the
fires.log row appended and the state saved (atomically: tmp file, then os.replace). If
the output fails, nothing is recorded and the next prompt fires again -- the old hook
wrote its marker first and a failed write silenced the session for good.

INCREMENTAL. The state file keeps a byte offset per transcript file, the calls still in
flight, the background calls awaiting their notification, and the running counts, so
each prompt reads only new bytes. A trailing line
with no newline is never consumed; a file that SHRANK resets the scan (fired keys stay
fired). A scan budget bounds the time one prompt spends; unread bytes wait for the next.

ASCII-only (project hook rule). Fails open: any error -> exit 0, no output. Needs
hooklib.py beside it or in ~/.claude/ (this repo's scripts/ folder installs it flat
there); without it the hook is silent.

Env tunables:
  UPGRADE_NUDGE_EDIT_THRESHOLD   successful edits needed for `edits` (default 3)
  UPGRADE_NUDGE_FAIL_THRESHOLD   errored results of one tool for `fail:<tool>` (default 3)
  UPGRADE_NUDGE_PIECE_THRESHOLD  file edits a later piece needs (default 25; never below
                                 the edit threshold)
  UPGRADE_NUDGE_SCAN_BUDGET_S    seconds one prompt may spend scanning (default 3)
  UPGRADE_NUDGE_DISABLE=1        silence the hook entirely

State, under ~/.claude/run/upgrade-nudge/:
  <session>.signals.json   {"v", "fired", "files", "pending", "bg", "counts", "piece"} --
                           metadata only (pending/bg hold per-call flags, never the tool
                           input; "fired" holds trouble keys, "piece" the work group)
  fires.log                one tab-separated row per fire: ISO time, project (cwd),
                           signal (the comma-joined NEW keys), session
"""
import json
import os
import re
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
WORK_KEYS = ("commit", "edits", "memory-write")
STATE_VERSION = 2
_UNSAFE = re.compile(r"[^A-Za-z0-9_.:-]")
_FIELD_UNSAFE = re.compile(r"[\t\r\n]")


def _load_hooklib():
    """hooklib.py beside this file (a flat install), else in ~/.claude/ (this hook in a skill's
    hooks/ folder, the library installed flat). Imported here, inside main's fail-open path, so a
    missing library silences the hook instead of crashing it."""
    here = os.path.dirname(os.path.abspath(__file__))
    for d in (here, os.path.join(os.path.expanduser("~"), ".claude")):
        if os.path.isfile(os.path.join(d, "hooklib.py")):
            here = d
            break
    if here not in sys.path:
        sys.path.insert(0, here)
    import hooklib
    return hooklib


def _int_env(name, default, minimum=1):
    try:
        v = int(os.environ.get(name, str(default)))
    except ValueError:
        return default
    return v if v >= minimum else default


def _float_env(name, default):
    try:
        v = float(os.environ.get(name, str(default)))
    except ValueError:
        return default
    return v if v >= 0 else default


def safe_key(s):
    """Signal keys are metadata: ASCII, no tabs, no separators other than ':'."""
    return _UNSAFE.sub("_", str(s))[:80] or "_"


# --------------------------------------------------------------------------- #
# Classification -- pure functions, shared with a replay tool that re-runs them over past transcripts
# --------------------------------------------------------------------------- #

def summarize_tool_use(tu, hooklib):
    """What is kept while a call is in flight: flags, never the input itself."""
    name = str(tu.get("name") or "")
    inp = tu.get("input")
    inp = inp if isinstance(inp, dict) else {}
    s = {"t": safe_key(name)}
    if name in EDIT_TOOLS:
        s["e"] = 1
        fp = str(inp.get("file_path") or inp.get("notebook_path") or "").replace("\\", "/")
        if "/memory/" in fp and fp.endswith(".md"):
            s["m"] = 1
    elif name in SHELL_TOOLS:
        cmd = inp.get("command")
        if isinstance(cmd, str) and hooklib.GIT_COMMIT_RE.search(hooklib.executable_text(cmd)):
            s["c"] = 1
        if isinstance(cmd, str) and hooklib.git_tree_sync(cmd):
            s["g"] = 1
        if inp.get("run_in_background") is True:
            s["b"] = 1
    return s


def count_keys(summary, result, event, hooklib):
    """The count keys ONE paired call contributes. Structural fields only. A summary
    tagged "a" (feed_event: the call was made in an agent transcript) contributes no
    failure -- an agent's failed call is its own probing, not the session's trouble."""
    if hooklib.is_error(result):
        kind = hooklib.denial_kind(event)
        if kind:
            return ["denied:" + safe_key(kind)]
        if summary.get("a"):
            return []
        return ["fail:" + summary.get("t", "_")]
    keys = []
    if summary.get("e"):
        keys.append("edits")
    if summary.get("m"):
        keys.append("memory-write")
    if summary.get("c"):
        keys.append("commit")
    # bashEditDiff is the working-tree diff around the WHOLE call, so a HEAD-moving git
    # call (pull, merge, checkout, ... -- hooklib.GIT_TREE_SYNC_RE) reports files it did
    # not author. Such a call adds no edits, and a compound command containing one is
    # skipped whole: the diff cannot be split per part, and missing a rare real edit only
    # quiets an advisory nudge.
    if summary.get("t") in SHELL_TOOLS and not summary.get("g"):
        keys.extend(["edits"] * hooklib.bash_edit_count(event))
    return keys


def is_background_launch(summary, result, event, hooklib):
    """A shell call that was LAUNCHED in the background: its result was written at launch
    and says nothing about how the command ends. Either the input asked for it or the
    result carries a backgroundTaskId (the harness also backgrounds calls on its own). A
    launch that ERRORED is an outcome already -- nothing is running."""
    return (summary.get("t") in SHELL_TOOLS and not hooklib.is_error(result)
            and bool(summary.get("b") or hooklib.background_task_id(event)))


def outcome_keys(summary, status, hooklib):
    """The count keys a background call contributes once its notification says how it
    ended. `stopped` / `killed` (someone stopped it) and any unknown status count nothing."""
    if status == "completed":
        return count_keys(summary, {"is_error": False}, None, hooklib)
    if status == "failed":
        return count_keys(summary, {"is_error": True}, None, hooklib)
    return []


def feed_event(ev, pairer, background, hooklib, stats=None, agent=False):
    """The count keys ONE transcript event contributes, as one list PER CALL (a call's own
    keys stay together: a memory edit's `edits` and `memory-write` are one call, which the
    piece tracker needs to tell a memory write from a file edit).

    Paired calls count at once -- except a background launch, which is parked in
    `background` ({tool_use_id: summary}) until a task-notification names its id; the
    notification's status is the outcome. A notification is read at most once per id
    (pop): the harness delivers one through up to three carriers. A notification read
    BEFORE its launch is ignored, which is why scan() reads agent transcripts before the
    main one (an agent's notifications land in the MAIN transcript). `agent` is True
    when `ev` comes from a subagent / workflow agent transcript: its paired calls are
    tagged "a" BEFORE they are counted or parked, so an agent's background failure stays
    the agent's even though its notification is read from the main file. `stats`, when
    given, is a Counter the replay tool fills; the hook passes None."""
    calls = []
    for summary, result, event in pairer.feed(ev):
        if agent:
            summary = dict(summary, a=1)
        if stats is not None:
            stats["paired"] += 1
            if hooklib.is_error(result):
                k = hooklib.denial_kind(event)
                stats["denied:" + k if k else "errored"] += 1
        if is_background_launch(summary, result, event, hooklib):
            tid = result.get("tool_use_id")
            if isinstance(tid, str) and tid:
                background[tid] = summary
                if stats is not None:
                    stats["bg:launched"] += 1
            continue
        calls.append(count_keys(summary, result, event, hooklib))
    for tid, status in hooklib.task_notifications(ev):
        summary = background.pop(tid, None)
        if summary is not None:
            if stats is not None:
                stats["bg:" + safe_key(status)] += 1
            calls.append(outcome_keys(summary, status, hooklib))
    return [c for c in calls if c]


def agents_first(paths):
    """Scan order: the agent transcripts, then the main one (paths[0]). A background
    launch inside an agent is notified in the MAIN transcript (measured 94 of 94), so the
    launch must be parked before the main file's notification is read."""
    return list(paths[1:]) + list(paths[:1])


def signals(counts, edit_threshold, fail_threshold):
    """The keys whose counts have reached their bar."""
    out = set()
    for k, n in counts.items():
        if k == "edits":
            if n >= edit_threshold:
                out.add(k)
        elif k.startswith("fail:"):
            if n >= fail_threshold:
                out.add(k)
        elif n >= 1:
            out.add(k)
    return out


# --------------------------------------------------------------------------- #
# One piece of work -- the work keys share ONE nudge per piece
# --------------------------------------------------------------------------- #

def new_piece():
    """The work group's state. `pc` counts the current piece's members: edits (file edits
    that are NOT memory writes), commit, memory-write. `fired`: the piece was nudged.
    `closed`: it landed (a commit in it), or it fired with no file edit (a record, complete
    when written). `asked`: after it closed, the user typed a new request. `nxt`: the work
    of that request, which becomes the next piece at the piece bar -- None until a file
    edit starts it."""
    return {"fired": False, "closed": False, "asked": False, "pc": {}, "nxt": None}


def _add(c, n_edits, n_commit, mem):
    if n_edits:
        c["edits"] = c.get("edits", 0) + n_edits
    if n_commit:
        c["commit"] = c.get("commit", 0) + n_commit
    if mem:
        c["memory-write"] = c.get("memory-write", 0) + 1


def is_owner_prompt(ev, hooklib):
    """The user's own typed prompt (a slash command included): a main-thread user line whose
    origin kind is `human`. A task-notification, a peer session's message and a hook's
    injected text carry another kind, or none."""
    if (ev.get("type") != "user" or ev.get("isSidechain") or ev.get("isMeta")
            or ev.get("isCompactSummary")):
        return False
    origin = ev.get("origin")
    if not isinstance(origin, dict) or origin.get("kind") != "human":
        return False
    return not any(True for _ in hooklib.tool_results(ev))


def piece_prompt(piece):
    """The user typed a new request, in transcript order. It opens the way to a next
    piece only once the nudged piece has landed: a request made before the landing is
    more of the same piece."""
    if piece["fired"] and piece["closed"] and piece["nxt"] is None:
        piece["asked"] = True


def piece_feed(piece, call_keys, piece_threshold):
    """Advance the piece by ONE call's keys, in transcript order. Mutates `piece`.

    Before the first nudge everything accumulates. A nudged piece that has not landed
    absorbs its edits and memory writes; its commit closes it. After it closed, work
    belongs to the landed piece until the user asks again; then file edits start the
    candidate next piece, and a commit landing it below the piece bar discards it (a small
    follow-up, not a new piece). A memory write never starts a piece."""
    mem = "memory-write" in call_keys
    n_edits = 0 if mem else call_keys.count("edits")
    n_commit = call_keys.count("commit")
    if not (n_edits or n_commit or mem):
        return
    if not piece["fired"]:
        _add(piece["pc"], n_edits, n_commit, mem)
    elif not piece["closed"]:
        if n_commit:
            piece["closed"] = True
    elif piece["asked"]:
        nxt = piece["nxt"]
        if nxt is None:
            if not n_edits:
                return
            nxt = piece["nxt"] = {}
        _add(nxt, n_edits, n_commit, mem)
        if n_commit and nxt.get("edits", 0) < piece_threshold:
            piece["nxt"] = None


def piece_due(piece, edit_threshold, piece_threshold):
    """-> (work keys to name at this prompt, the counts that describe them, later_piece).
    The first piece's members at their bars; after it, nothing until the next piece's file
    edits reach the piece bar. Pure: piece_fire() applies a delivered fire."""
    if not piece["fired"]:
        c, later = piece["pc"], False
    elif piece["nxt"] is not None and piece["nxt"].get("edits", 0) >= piece_threshold:
        c, later = piece["nxt"], True
    else:
        return [], {}, False
    keys = [k for k in WORK_KEYS if c.get(k, 0) >= (edit_threshold if k == "edits" else 1)]
    return keys, c, later


def piece_fire(piece):
    """The work keys piece_due() named were delivered: that piece is now the nudged one."""
    if piece["fired"]:
        piece["pc"], piece["nxt"] = piece["nxt"] or {}, None
    piece["fired"], piece["asked"] = True, False
    pc = piece["pc"]
    piece["closed"] = pc.get("commit", 0) > 0 or pc.get("edits", 0) == 0


def due(st, edit_threshold, fail_threshold, piece_threshold):
    """-> (new keys, counts to describe them, later_piece). Trouble keys (fail:<tool>,
    denied:<kind>) fire once per key per session, as before; the work keys fire once per
    piece of work. Pure; apply_fire() records a delivered fire."""
    trouble = signals(st["counts"], edit_threshold, fail_threshold) - set(WORK_KEYS)
    trouble -= set(st["fired"])
    work, wc, later = piece_due(st["piece"], edit_threshold, piece_threshold)
    desc = dict(st["counts"])
    desc.update((k, wc.get(k, 0)) for k in work)
    return sorted(trouble | set(work)), desc, later


def apply_fire(st, new):
    """Record a DELIVERED fire of `new` keys in `st`."""
    trouble = [k for k in new if k not in WORK_KEYS]
    st["fired"] = sorted(set(st["fired"]) | set(trouble))
    if len(trouble) < len(new):
        piece_fire(st["piece"])


def describe(key, n):
    if key == "edits":
        return "edits (%d successful file edit%s)" % (n, "" if n == 1 else "s")
    if key == "commit":
        return "commit (%d landed)" % n
    if key == "memory-write":
        return "memory-write (%d)" % n
    if key.startswith("fail:"):
        return "%s (%d failed call%s)" % (key, n, "" if n == 1 else "s")
    if key.startswith("denied:"):
        return "%s (%d denied call%s)" % (key, n, "" if n == 1 else "s")
    return "%s (%d)" % (key, n)


# --------------------------------------------------------------------------- #
# State
# --------------------------------------------------------------------------- #

def _fresh_state():
    return {"v": STATE_VERSION, "fired": [], "files": {}, "pending": {}, "bg": {},
            "counts": {}, "piece": new_piece()}


def _valid_piece(p):
    return (isinstance(p, dict) and isinstance(p.get("fired"), bool)
            and isinstance(p.get("closed"), bool) and isinstance(p.get("asked"), bool)
            and isinstance(p.get("pc"), dict)
            and (p.get("nxt") is None or isinstance(p.get("nxt"), dict)))


def load_state(path, legacy_marker):
    st = None
    try:
        with open(path, encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = None
    ok = (isinstance(st, dict) and st.get("v") == STATE_VERSION
          and isinstance(st.get("fired"), list) and isinstance(st.get("files"), dict)
          and isinstance(st.get("pending"), dict) and isinstance(st.get("counts"), dict))
    if not ok:
        st = _fresh_state()
    if not isinstance(st.get("bg"), dict):
        st["bg"] = {}
    fired = set(k for k in st["fired"] if isinstance(k, str))
    if not ok or not _valid_piece(st.get("piece")):
        # A state saved before pieces existed, or a session the older hook nudged (its bare
        # marker; every fire it made was a work fire): its work was nudged, but when cannot
        # be placed against the events still to scan, so the piece counts as nudged and
        # OPEN -- it absorbs work until a commit is seen, then the next piece can fire.
        piece = new_piece()
        if fired & set(WORK_KEYS) or (not ok and os.path.exists(legacy_marker)):
            piece["fired"] = True
        st["piece"] = piece
    st["fired"] = sorted(fired - set(WORK_KEYS))
    return st


def save_state(path, st):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        json.dump(st, fh, sort_keys=True)
    os.replace(tmp, path)


def scan(st, paths, hooklib, budget_s, piece_threshold=25):
    """Advance the per-file offsets, pairing, counting and the piece. Mutates `st`.
    Returns True when any byte was consumed or the state was reset."""
    files = st["files"]
    changed = False
    for p in paths:
        try:
            if os.path.getsize(p) < int(files.get(p, 0)):
                # A transcript that SHRANK was rewritten: offsets are meaningless. Fired
                # stays fired: a nudged piece is re-opened, so the re-read work it covered
                # is absorbed rather than counted as a new piece.
                st["files"], st["pending"], st["bg"], st["counts"] = {}, {}, {}, {}
                piece = st["piece"]
                piece["closed"], piece["asked"], piece["nxt"] = False, False, None
                if not piece["fired"]:
                    piece["pc"] = {}
                files = st["files"]
                changed = True
                break
        except (OSError, ValueError, TypeError):
            continue
    pairer = hooklib.CallPairer(lambda tu: summarize_tool_use(tu, hooklib), st["pending"])
    background = st["bg"]
    counts = st["counts"]
    # The piece needs TRANSCRIPT order, but the files are read agents first (see
    # agents_first): an agent's file edits made after the user's request would otherwise be
    # fed before the main file's prompt line. So piece steps are collected here, with their
    # event timestamps, and fed in time order after the read (ties keep read order).
    trail = []
    deadline = time.monotonic() + budget_s
    main_path = paths[0] if paths else None
    for p in agents_first(paths):
        agent = p != main_path
        last_ts = ""
        try:
            start = int(files.get(p, 0))
        except (ValueError, TypeError):
            start = 0
        try:
            for line, end in hooklib.iter_complete_lines(p, start):
                files[p] = end
                changed = True
                human = not agent and b'"kind"' in line and b'"human"' in line
                if (b'"tool_use"' in line or b'"tool_result"' in line
                        or b"task-notification" in line or human):
                    ev = hooklib.parse_event(line)
                    if ev is not None:
                        ts = ev.get("timestamp")
                        last_ts = ts if isinstance(ts, str) else last_ts
                        if human and is_owner_prompt(ev, hooklib):
                            trail.append((last_ts, len(trail), None))
                        for call in feed_event(ev, pairer, background, hooklib, agent=agent):
                            for k in call:
                                counts[k] = counts.get(k, 0) + 1
                            trail.append((last_ts, len(trail), call))
                if time.monotonic() >= deadline:
                    break
        except OSError:
            continue
        if time.monotonic() >= deadline:
            break
    for _ts, _n, call in sorted(trail, key=lambda t: (t[0], t[1])):
        if call is None:
            piece_prompt(st["piece"])
        else:
            piece_feed(st["piece"], call, piece_threshold)
    st["pending"] = pairer.pending
    return changed


# --------------------------------------------------------------------------- #
# The hook
# --------------------------------------------------------------------------- #

def build_message(new_keys, counts, session_id, later_piece=False):
    what = ", ".join(describe(k, counts.get(k, 0)) for k in new_keys)
    if later_piece:
        what += " - a new piece of work: the one an earlier nudge covered has landed"
    return (
        "[upgrade-reflection] New signal(s) this session: %s. Before moving on, "
        "consider the reflect-upgrades skill - scan whether anything here warrants a "
        "new or upgraded tool, hook, subagent, slash command, or rule, and file the "
        "real candidates. Matching, routing and filing are reflect-upgrades' Steps 3-4 - "
        "follow the skill, which is the single source for them; this hook deliberately does "
        "not carry a second copy of that rule. Nothing tool-worthy is a fine answer - and record whichever "
        "way it lands (the session id below makes the fires<->responses join "
        "exact; a considered zero is invisible otherwise): "
        "python ~/.claude/upgrade-ledger.py record --layer nudge "
        "--status <filed-central|filed-project|zero|...> "
        "--candidate <ref or -> --reason \"...\" --session %s"
        " -- tag each ref with its scope (<ref>@central / @project / @catalog): --status keeps only "
        "the STRONGEST outcome, so a reflection that files both ways loses its project leg unless "
        "the scope rides on the ref." % (what, session_id)
    )


def main():
    if os.environ.get("UPGRADE_NUDGE_DISABLE") == "1":
        return
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except Exception:
        return
    if not isinstance(data, dict):
        return
    session_id = str(data.get("session_id") or "").strip()
    transcript = str(data.get("transcript_path") or "").strip()
    if not session_id or not transcript or not os.path.isfile(transcript):
        return
    hooklib = _load_hooklib()

    state_dir = os.path.join(os.path.expanduser("~"), ".claude", "run", "upgrade-nudge")
    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in session_id)
    legacy_marker = os.path.join(state_dir, safe_id)
    state_path = os.path.join(state_dir, safe_id + ".signals.json")

    st = load_state(state_path, legacy_marker)
    paths = hooklib.session_transcripts(transcript)
    edit_threshold = _int_env("UPGRADE_NUDGE_EDIT_THRESHOLD", 3)
    piece_threshold = max(edit_threshold, _int_env("UPGRADE_NUDGE_PIECE_THRESHOLD", 25))
    changed = scan(st, paths, hooklib, _float_env("UPGRADE_NUDGE_SCAN_BUDGET_S", 3.0),
                   piece_threshold)

    new, desc, later = due(st, edit_threshold, _int_env("UPGRADE_NUDGE_FAIL_THRESHOLD", 3),
                           piece_threshold)
    if not new:
        if changed:
            try:
                os.makedirs(state_dir, exist_ok=True)
                save_state(state_path, st)
            except OSError:
                pass  # progress only; the next prompt rescans from the old offsets
        return

    # OUTPUT FIRST. Nothing is recorded unless the nudge was actually delivered.
    payload = json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": build_message(new, desc, session_id, later),
        }
    })
    try:
        sys.stdout.write(payload)
        sys.stdout.flush()
    except Exception:
        return  # undelivered: record nothing, so the next prompt fires again

    # Log the fire (fail-open): one row per fire, metadata only, exactly 4 fields.
    try:
        from datetime import datetime
        os.makedirs(state_dir, exist_ok=True)
        proj = str(data.get("cwd") or os.path.dirname(transcript) or "?")
        row = [datetime.now().isoformat(timespec="seconds"), proj, ",".join(new), session_id]
        row = [_FIELD_UNSAFE.sub(" ", f) or "-" for f in row]
        with open(os.path.join(state_dir, "fires.log"), "a", encoding="utf-8", newline="") as lf:
            lf.write("\t".join(row) + "\n")
    except Exception:
        pass

    apply_fire(st, new)
    try:
        os.makedirs(state_dir, exist_ok=True)
        save_state(state_path, st)
    except OSError:
        pass  # worst case the same keys fire again next prompt -- never a silent session


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
