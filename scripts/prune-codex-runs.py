#!/usr/bin/env python
"""prune-codex-runs.py -- dry-run-first pruning helper for ~/.claude/run/codex (B36).

Codex's runtime directory (~/.claude/run/codex, see codex-ask.py and codex-page.py)
accumulates raw `--json` event streams (`calls/<id>/events.jsonl`), intermediate
`codex_see.py` render snapshots (`calls/<id>/see/`), old fallback meter-ping folders
(`calls/ping-*`), leftover `.render/` stubs, and settled `pages/<key>/shots/` captures.

Age alone is NOT a safe deletion rule: `codex-page.py` stores working page copies
(`site/`, `integrated/`, `BRIEF.md`, `REVIEW.md`) under `pages/<key>/`, `images/` and
`calls/<id>/images/` hold generated deliverables, active calls hold OS byte-0 slot locks
or `unmeasured` markers, and review/outcome records in `calls.jsonl` refer to call and
page directories.

Default mode is DRY-RUN: prints every disposable candidate with byte size and reason,
summarizes protected items, and deletes nothing. Pass `--apply` to remove only the
listed disposable candidates. Any unreadable, missing, or wholly corrupt log/lock/pending
record fails CLOSED (exit 2) before touching a single byte, and so does a `calls/` or
`pages/` folder that is a link or junction. Under --apply a candidate whose path passes
through a link, or whose real path is outside the run dir, is never removed; a removal
that raises is printed as FAILED, the rest still run, and the exit is 1.
"""
import argparse
import glob
import json
import os
import re
import shutil
import stat
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    import msvcrt
except ImportError:
    msvcrt = None
    import fcntl

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import codex_budget as cb  # noqa: E402

EXIT_OK = 0
EXIT_REMOVE_FAILED = 1  # --apply: at least one candidate's removal raised; the others still ran
EXIT_BLOCKED = 2
EXIT_USAGE = 64

DEFAULT_KEEP_DAYS = 14.0
PAGE_LOOKBACK_DAYS = 45.0
MARKER_MAX_AGE_S = 86400.0
KEEP_NEWEST_READINGS = getattr(cb, "NEWEST_FILES", 20)
REVIEW_KINDS = ("review", "review-deep", "second-opinion", "root-cause")


class PruneBlocked(Exception):
    """Fail-closed error when runtime state cannot be safely determined."""


def _is_link(path):
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _norm(path):
    try:
        real = os.path.realpath(path)
    except (OSError, ValueError):
        real = os.path.abspath(path)
    return os.path.normcase(os.path.normpath(real))


def _inside_git_repo(path):
    p = os.path.abspath(path)
    while True:
        if os.path.lexists(os.path.join(p, ".git")):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _epoch_iso(ts):
    if not isinstance(ts, str) or not ts.strip():
        return None
    s = ts.strip()
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return cb._epoch(ts)


def _tree_stats(path):
    """(bytes, file_count) without following links."""
    if _is_link(path):
        return 0, 0
    if os.path.isfile(path):
        try:
            return os.path.getsize(path), 1
        except OSError:
            return 0, 1
    total_b, total_f = 0, 0
    for dp, dirnames, filenames in os.walk(path, followlinks=False):
        dirnames[:] = [d for d in dirnames if not _is_link(os.path.join(dp, d))]
        for fn in filenames:
            fp = os.path.join(dp, fn)
            if _is_link(fp):
                continue
            try:
                total_b += os.path.getsize(fp)
                total_f += 1
            except OSError:
                pass
    return total_b, total_f


def _newest_mtime(path):
    if _is_link(path):
        return 0.0
    try:
        newest = os.path.getmtime(path)
    except OSError:
        newest = 0.0
    if os.path.isdir(path):
        for dp, dirnames, filenames in os.walk(path, followlinks=False):
            dirnames[:] = [d for d in dirnames if not _is_link(os.path.join(dp, d))]
            for fn in filenames:
                fp = os.path.join(dp, fn)
                if _is_link(fp):
                    continue
                try:
                    m = os.path.getmtime(fp)
                    if m > newest:
                        newest = m
                except OSError:
                    pass
    return newest


def _read_slot_record(path):
    """Read a codex-ask slot/ticket JSON record past locked byte 0 (or full file if unlocked)."""
    try:
        with open(path, "rb") as fh:
            fh.seek(1)
            tail = fh.read()
    except OSError:
        return None
    if not tail:
        return None
    try:
        rec = json.loads("{" + tail.decode("utf-8"))
        if isinstance(rec, dict):
            return rec
    except (UnicodeDecodeError, ValueError):
        pass
    try:
        with open(path, "rb") as fh:
            rec = json.loads(fh.read().decode("utf-8"))
            return rec if isinstance(rec, dict) else None
    except (OSError, UnicodeDecodeError, ValueError):
        return None


def _file_lock_held(path, rec=None):
    """Non-destructively probe whether another process holds byte 0 of `path` (matching codex-ask.py slot_held_now)."""
    if not os.path.exists(path):
        return False
    if msvcrt is not None:
        try:
            with open(path, "rb") as fh:
                try:
                    fh.read(1)
                except PermissionError:
                    return True
                return False
        except PermissionError:
            return True
        except OSError as exc:
            raise PruneBlocked("cannot probe lock file %s: %s" % (path, exc))
    else:
        pid = (rec or {}).get("pid") if isinstance(rec, dict) else None
        if pid is not None:
            try:
                os.kill(int(pid), 0)
                return True
            except (TypeError, ValueError, ProcessLookupError):
                return False
            except PermissionError:
                return True
        try:
            with open(path, "rb") as fh:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                except OSError:
                    return True
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
                return False
        except OSError as exc:
            raise PruneBlocked("cannot probe lock file %s: %s" % (path, exc))


def _call_stream_locked(cpath):
    """Check whether events.jsonl or stderr.log directly inside `calls/<id>/` is OS-locked."""
    for fn in ("events.jsonl", "stderr.log"):
        fp = os.path.join(cpath, fn)
        if os.path.isfile(fp) and not _is_link(fp):
            try:
                if _file_lock_held(fp):
                    return True
            except PruneBlocked:
                return True
    return False


def detect_active_runs(rdir, now):
    """Return (active_call_ids, active_projects). Raises PruneBlocked on busy global locks or unreadable slot state."""
    for glock in ("admission.lock", "calls.jsonl.lock"):
        gp = os.path.join(rdir, glock)
        if os.path.exists(gp) and _file_lock_held(gp):
            raise PruneBlocked("%s is currently held by another Codex process" % glock)

    active_ids = set()
    active_projects = set()

    # 1. Slots and legacy lock files
    slot_files = [os.path.join(rdir, "lock")] + [
        os.path.join(rdir, "lock.%d" % n) for n in range(2, getattr(cb, "LEGACY_SLOTS", 4) + 1)
    ]
    slots_d = os.path.join(rdir, "slots")
    if os.path.exists(slots_d):
        if not os.path.isdir(slots_d):
            raise PruneBlocked("slots path is not a directory: %s" % slots_d)
        try:
            slot_files.extend(os.path.join(slots_d, fn) for fn in sorted(os.listdir(slots_d)))
        except OSError as exc:
            raise PruneBlocked("cannot list slots directory %s: %s" % (slots_d, exc))

    for sp in slot_files:
        if not os.path.isfile(sp):
            continue
        if _file_lock_held(sp):
            rec = _read_slot_record(sp)
            if rec is None:
                raise PruneBlocked("slot %s is held with an unreadable slot record (failing closed)" % sp)
            if rec.get("phase") == "status" and not rec.get("call_id"):
                continue
            cid = rec.get("call_id")
            if not isinstance(cid, str) or not cid.strip():
                raise PruneBlocked("slot %s is held without a call_id in its record (failing closed)" % sp)
            active_ids.add(cid.strip())
            proj = rec.get("project")
            if isinstance(proj, str) and proj.strip():
                active_projects.add(proj.strip())

    # 2. Queue waiter tickets
    queue_d = os.path.join(rdir, "queue")
    if os.path.exists(queue_d):
        if not os.path.isdir(queue_d):
            raise PruneBlocked("queue path is not a directory: %s" % queue_d)
        try:
            qnames = sorted(os.listdir(queue_d))
        except OSError as exc:
            raise PruneBlocked("cannot list queue directory %s: %s" % (queue_d, exc))
        for qn in qnames:
            if not qn.endswith(".ticket"):
                continue
            qp = os.path.join(queue_d, qn)
            if _file_lock_held(qp):
                rec = _read_slot_record(qp)
                if rec is None or not isinstance(rec.get("call_id"), str) or not rec["call_id"].strip():
                    raise PruneBlocked("queue ticket %s is held with an unreadable call_id" % qp)
                active_ids.add(rec["call_id"].strip())

    # 3. unmeasured*.json active/in-flight markers (written by codex-ask.py before run_codex starts)
    try:
        unmeasured_paths = sorted(glob.glob(os.path.join(glob.escape(rdir), "unmeasured*.json")))
    except OSError as exc:
        raise PruneBlocked("cannot scan unmeasured markers in %s: %s" % (rdir, exc))
    for up in unmeasured_paths:
        try:
            with open(up, "r", encoding="utf-8") as fh:
                uobj = json.load(fh)
            if not isinstance(uobj, dict):
                raise ValueError("marker is not a JSON object")
            mtime = os.path.getmtime(up)
        except (OSError, ValueError) as exc:
            raise PruneBlocked("unreadable unmeasured marker %s: %s" % (up, exc))
        uid = uobj.get("id")
        if not uid and os.path.basename(up).startswith("unmeasured.") and up.endswith(".json"):
            uid = os.path.basename(up)[len("unmeasured."):-len(".json")]
        ts_ep = _epoch_iso(uobj.get("t"))
        recent = (now - mtime <= MARKER_MAX_AGE_S) or (ts_ep is not None and now - ts_ep <= MARKER_MAX_AGE_S)
        if recent:
            if isinstance(uid, str) and uid.strip():
                active_ids.add(uid.strip())
            else:
                raise PruneBlocked("recent unmeasured marker %s carries no call id" % up)

    return active_ids, active_projects


def load_log_and_pending(rdir, strict_log=False):
    """Return (records, torn_lines_raw). Raises PruneBlocked when log/pending is unreadable or corrupt."""
    calls_d = os.path.join(rdir, "calls")
    pages_d = os.path.join(rdir, "pages")
    has_artifacts = False
    call_dirs = []
    for d in (calls_d, pages_d):
        if os.path.isdir(d):
            try:
                entries = [x for x in os.listdir(d) if not (d == calls_d and x == "account")]
            except OSError as exc:
                raise PruneBlocked("cannot list %s: %s" % (d, exc))
            if entries:
                has_artifacts = True
            if d == calls_d:
                call_dirs = [x for x in entries if os.path.isdir(os.path.join(d, x))]

    log_path = os.path.join(rdir, "calls.jsonl")
    records = []
    torn_lines = []
    if not os.path.exists(log_path):
        if has_artifacts:
            raise PruneBlocked("calls.jsonl is missing while run artifacts exist under %s" % rdir)
    else:
        if not os.path.isfile(log_path) or _is_link(log_path):
            raise PruneBlocked("calls.jsonl is not a regular file: %s" % log_path)
        try:
            with open(log_path, "r", encoding="utf-8", errors="strict") as fh:
                raw_text = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            raise PruneBlocked("cannot read calls.jsonl: %s" % exc)
        non_blank = 0
        for lineno, line in enumerate(raw_text.splitlines(), 1):
            if not line.strip():
                continue
            non_blank += 1
            try:
                obj = json.loads(line)
            except ValueError:
                torn_lines.append((lineno, line))
                continue
            if not isinstance(obj, dict):
                torn_lines.append((lineno, line))
                continue
            records.append(obj)
        if non_blank > 0 and not records:
            raise PruneBlocked("calls.jsonl has %d non-empty line(s) and 0 valid JSON object records" % non_blank)
        # An empty or whitespace-only log beside call folders would silently drop every protection
        # the records give (Codex review I). Counted before calls.pending is read: those are
        # in-flight records, never the record of a finished call folder.
        if call_dirs and not records:
            raise PruneBlocked("calls.jsonl yields 0 records while calls/ holds %d call folder(s)"
                               % len(call_dirs))
        if strict_log and torn_lines:
            raise PruneBlocked("calls.jsonl has %d malformed line(s) (first at line %d)"
                               % (len(torn_lines), torn_lines[0][0]))

    pending_d = os.path.join(rdir, "calls.pending")
    if os.path.exists(pending_d):
        if not os.path.isdir(pending_d):
            raise PruneBlocked("calls.pending is not a directory: %s" % pending_d)
        try:
            pfiles = sorted(os.listdir(pending_d))
        except OSError as exc:
            raise PruneBlocked("cannot list calls.pending: %s" % exc)
        for pf in pfiles:
            pp = os.path.join(pending_d, pf)
            if not os.path.isfile(pp):
                continue
            try:
                with open(pp, "r", encoding="utf-8", errors="strict") as fh:
                    pobj = json.load(fh)
                if not isinstance(pobj, dict):
                    raise ValueError("pending record is not a JSON object")
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                raise PruneBlocked("unreadable pending record %s: %s" % (pp, exc))
            records.append(pobj)

    return records, torn_lines


def _extract_dir_mentions(text, call_names, page_names, rdir_norm):
    """Find any call_id or page_key mentioned by path, relative subpath, or exact name in `text`."""
    prot_calls = set()
    prot_pages = set()
    if not isinstance(text, str) or not text:
        return prot_calls, prot_pages
    norm_txt = text.replace("\\", "/")
    low_txt = norm_txt.lower()
    rdir_slash = rdir_norm.replace("\\", "/").rstrip("/").lower()

    # Check explicit subpaths calls/<name> and pages/<name> (both absolute under run_dir and relative)
    for m in re.finditer(r"(?:^|[\s\"'`=/])calls/([A-Za-z0-9._-]+)", norm_txt):
        cand = m.group(1)
        if cand in call_names:
            prot_calls.add(cand)
    for m in re.finditer(r"(?:^|[\s\"'`=/])pages/([A-Za-z0-9._-]+)", norm_txt):
        cand = m.group(1)
        if cand in page_names:
            prot_pages.add(cand)

    # Also check any exact call dir name or page dir name token present in text
    if rdir_slash and rdir_slash in low_txt:
        for cn in call_names:
            if cn.lower() in low_txt:
                prot_calls.add(cn)
        for pn in page_names:
            if pn.lower() in low_txt:
                prot_pages.add(pn)
    for cn in call_names:
        if len(cn) >= 12 and cn in norm_txt:
            prot_calls.add(cn)
    for pn in page_names:
        if ("--" in pn or len(pn) >= 8) and pn in norm_txt:
            prot_pages.add(pn)
    return prot_calls, prot_pages


def plan_prune(rdir, keep_days=DEFAULT_KEEP_DAYS, strict_log=False, now=None):
    """Compute pruning plan for `rdir`.

    Returns dict with:
      candidates: list of (abs_path, rel_posix, bytes_count, file_count, reason)
      protected_active: sorted list of active call IDs
      protected_calls: sorted list of record-protected call IDs
      protected_pages: sorted list of record-protected page keys
      torn_lines: list of (lineno, raw)
    """
    now = time.time() if now is None else float(now)
    rdir = os.path.abspath(rdir)
    home_norm = _norm(os.path.expanduser("~"))
    rdir_norm = _norm(rdir)
    if rdir_norm == home_norm or os.path.dirname(rdir_norm) == rdir_norm:
        raise PruneBlocked("refusing --run-dir at home or filesystem root: %s" % rdir)
    git_holder = _inside_git_repo(rdir)
    if git_holder:
        raise PruneBlocked("refusing --run-dir inside git repository %s: %s" % (git_holder, rdir))

    if not os.path.exists(rdir):
        return {
            "candidates": [],
            "protected_active": [],
            "protected_calls": [],
            "protected_pages": [],
            "torn_lines": [],
        }
    if not os.path.isdir(rdir) or _is_link(rdir):
        raise PruneBlocked("run-dir is not a real directory: %s" % rdir)
    calls_d = os.path.join(rdir, "calls")
    pages_d = os.path.join(rdir, "pages")
    for sub_d in (calls_d, pages_d):
        if _is_link(sub_d):
            raise PruneBlocked("%s is a link or junction, so what it holds may lie outside the run dir: %s"
                               % (os.path.basename(sub_d), sub_d))

    active_ids, active_projects = detect_active_runs(rdir, now)
    records, torn_lines = load_log_and_pending(rdir, strict_log=strict_log)

    call_names = set()
    if os.path.isdir(calls_d):
        call_names = {n for n in os.listdir(calls_d) if os.path.isdir(os.path.join(calls_d, n)) and n != "account"}
    page_names = set()
    if os.path.isdir(pages_d):
        page_names = {n for n in os.listdir(pages_d) if os.path.isdir(os.path.join(pages_d, n))}

    # Validate sandbox markers in pages/<key>/.codex-sandbox.json (fail closed on corrupt marker)
    for pk in sorted(page_names):
        marker = os.path.join(pages_d, pk, cb.SANDBOX_MARKER)
        if os.path.exists(marker):
            try:
                with open(marker, "r", encoding="utf-8") as fh:
                    mobj = json.load(fh)
                if not isinstance(mobj, dict):
                    raise ValueError("sandbox marker is not a JSON object")
            except (OSError, ValueError) as exc:
                raise PruneBlocked("unreadable page sandbox marker %s: %s" % (marker, exc))

    cutoff = now - keep_days * 86400.0
    page_cutoff = now - max(keep_days, PAGE_LOOKBACK_DAYS) * 86400.0

    call_recs = {}
    outcomes_by_id = {}
    protected_calls = set(active_ids)
    protected_pages = set(p for p in active_projects if p in page_names)

    for rec in records:
        rtype = rec.get("type")
        if rtype == "call" and isinstance(rec.get("id"), str):
            call_recs[rec["id"]] = rec
        elif rtype == "outcome" and isinstance(rec.get("id"), str):
            outcomes_by_id.setdefault(rec["id"], []).append(rec)

    # Protect anything mentioned in torn raw lines conservatively
    for _ln, raw in torn_lines:
        pc, pp = _extract_dir_mentions(raw, call_names, page_names, rdir_norm)
        protected_calls |= pc
        protected_pages |= pp

    # A running call's record reaches calls.jsonl only when it finishes, so its prompt.md is the only
    # place that says which OTHER call and page folders it is reading (Codex review H). Running means
    # detect_active_runs saw it (slot, queue ticket, recent marker) or its own events.jsonl or
    # stderr.log is held right now. A prompt.md that exists but cannot be read fails closed.
    for cn in sorted(call_names - active_ids):
        cpath = os.path.join(calls_d, cn)
        if not _is_link(cpath) and _call_stream_locked(cpath):
            active_ids.add(cn)
    protected_calls |= active_ids
    for cid in sorted(active_ids):
        prompt_p = os.path.join(calls_d, cid, "prompt.md")
        if not os.path.lexists(prompt_p):
            continue
        try:
            with open(prompt_p, "r", encoding="utf-8", errors="replace") as fh:
                prompt_text = fh.read()
        except OSError as exc:
            raise PruneBlocked("cannot read running call's prompt %s: %s" % (prompt_p, exc))
        pc, pp = _extract_dir_mentions(prompt_text, call_names, page_names, rdir_norm)
        protected_calls |= pc
        protected_pages |= pp

    # Protect from outcome records:
    # 1. Recent outcomes (within keep_days, or missing/unparseable timestamp -> fail safe) protect their call_id
    #    and any associated page key.
    # 2. EVERY outcome record's note (and any extra string fields) protects any directory it names!
    for cid, orecs in outcomes_by_id.items():
        for orec in orecs:
            o_ep = _epoch_iso(orec.get("t"))
            if o_ep is None or o_ep >= cutoff:
                protected_calls.add(cid)
                crec = call_recs.get(cid)
                if crec and crec.get("project") in page_names:
                    protected_pages.add(crec["project"])
            for k, v in orec.items():
                if k in ("id", "type", "outcome", "t"):
                    continue
                if isinstance(v, str):
                    pc, pp = _extract_dir_mentions(v, call_names, page_names, rdir_norm)
                    protected_calls |= pc
                    protected_pages |= pp

    # Protect from call records:
    # - Recent calls (within keep_days, or unparseable timestamp on non-ping) stay intact.
    # - Unmarked review calls (`kind` in REVIEW_KINDS with exit == 0 and no outcome yet) protect their own
    #   call dir, their project page sandbox, AND any dir named in their record or prompt.md / answer.md!
    # - Unmarked page calls (`ui` or `review*` on `pages/<key>` within PAGE_LOOKBACK_DAYS) protect `pages/<key>`!
    for cid, crec in call_recs.items():
        kind = crec.get("kind")
        c_ep = _epoch_iso(crec.get("t"))
        if c_ep is None and kind != "ping":
            protected_calls.add(cid)
        elif c_ep is not None and c_ep >= cutoff:
            protected_calls.add(cid)

        has_outcome = cid in outcomes_by_id
        proj = crec.get("project")
        if proj in page_names and crec.get("exit") == 0:
            if not has_outcome or (c_ep is not None and c_ep >= page_cutoff):
                if kind == "ui" or (isinstance(kind, str) and kind.startswith("review")):
                    if not has_outcome or (c_ep is not None and c_ep >= cutoff):
                        protected_pages.add(proj)

        if kind in REVIEW_KINDS and crec.get("exit") == 0 and not has_outcome:
            protected_calls.add(cid)
            if proj in page_names:
                protected_pages.add(proj)
            for field in ("reason", "note", "cwd"):
                if isinstance(crec.get(field), str):
                    pc, pp = _extract_dir_mentions(crec[field], call_names, page_names, rdir_norm)
                    protected_calls |= pc
                    protected_pages |= pp
            cdir = os.path.join(calls_d, cid)
            for doc_name in ("prompt.md", "answer.md"):
                dp = os.path.join(cdir, doc_name)
                if os.path.isfile(dp):
                    try:
                        with open(dp, "r", encoding="utf-8", errors="replace") as fh:
                            pc, pp = _extract_dir_mentions(fh.read(), call_names, page_names, rdir_norm)
                            protected_calls |= pc
                            protected_pages |= pp
                    except OSError as exc:
                        raise PruneBlocked("cannot read review artifact %s: %s" % (dp, exc))

    # Protect newest KEEP_NEWEST_READINGS reading.jsonl files across calls/ so budget fallback never degrades
    reading_files = []
    if os.path.isdir(calls_d):
        for cn in call_names:
            rp = os.path.join(calls_d, cn, "reading.jsonl")
            if os.path.isfile(rp):
                try:
                    reading_files.append((os.path.getmtime(rp), cn))
                except OSError:
                    protected_calls.add(cn)
    reading_files.sort(reverse=True)
    newest_reading_calls = {cn for _mt, cn in reading_files[:KEEP_NEWEST_READINGS]}

    # Explicit deliverable paths named in `images` arrays of call records
    deliverable_files = set()
    for crec in call_recs.values():
        imgs = crec.get("images")
        if isinstance(imgs, list):
            for im in imgs:
                if isinstance(im, str) and im.strip():
                    deliverable_files.add(_norm(im))

    candidates = []

    def add_candidate(abs_p, reason):
        if _is_link(abs_p):
            return
        sz, fc = _tree_stats(abs_p)
        rel_p = os.path.relpath(abs_p, rdir).replace("\\", "/")
        candidates.append((abs_p, rel_p, sz, fc, reason))

    # Scan calls/<cid>
    if os.path.isdir(calls_d):
        for cn in sorted(call_names):
            cpath = os.path.join(calls_d, cn)
            if _is_link(cpath):
                continue
            if cn in active_ids or cn in protected_calls:
                continue
            if _call_stream_locked(cpath):
                active_ids.add(cn)
                protected_calls.add(cn)
                continue

            mtime = _newest_mtime(cpath)
            if mtime >= cutoff:
                continue

            crec = call_recs.get(cn)
            images_sub = os.path.join(cpath, "images")
            has_deliverable = os.path.isdir(images_sub) or any(
                df.startswith(_norm(cpath) + os.sep) for df in deliverable_files
            )

            # Old fallback ping folders (no deliverables, not in newest readings) are wholly disposable
            if (cn.startswith("ping-") or (crec and crec.get("kind") == "ping")) and not has_deliverable:
                if cn not in newest_reading_calls:
                    add_candidate(cpath, "old fallback ping folder (> %gd)" % keep_days)
                    continue

            # Inside an old, inactive, unreferenced call dir: prune disposable bulk (`see/`, `events.jsonl`, `stderr.log`)
            # while keeping `prompt.md`, `answer.md`, `reading.jsonl`, and generated `images/` deliverables!
            see_dir = os.path.join(cpath, "see")
            if os.path.isdir(see_dir) and not _is_link(see_dir):
                add_candidate(see_dir, "disposable codex_see render cache (> %gd)" % keep_days)
            for bulk_fn, label in (("events.jsonl", "disposable exec event stream"),
                                   ("stderr.log", "disposable stderr log")):
                bp = os.path.join(cpath, bulk_fn)
                if os.path.isfile(bp) and not _is_link(bp) and _norm(bp) not in deliverable_files:
                    add_candidate(bp, "%s (> %gd)" % (label, keep_days))

    # Scan pages/<key>: NEVER touch site/, integrated/, BRIEF.md, REVIEW.md, .codex-sandbox.json, reference/,
    # or top-level deliverables. Only `.render/` leftovers and old settled `shots/` are disposable!
    if os.path.isdir(pages_d):
        for pk in sorted(page_names):
            ppath = os.path.join(pages_d, pk)
            if _is_link(ppath) or pk in protected_pages:
                continue

            render_stub = os.path.join(ppath, ".render")
            if os.path.isdir(render_stub) and not _is_link(render_stub) and _newest_mtime(render_stub) < cutoff:
                add_candidate(render_stub, "leftover .render request stub (> %gd)" % keep_days)

            shots_dir = os.path.join(ppath, "shots")
            if os.path.isdir(shots_dir) and not _is_link(shots_dir) and _newest_mtime(shots_dir) < cutoff:
                has_deliv_in_shots = any(df.startswith(_norm(shots_dir) + os.sep) for df in deliverable_files)
                if not has_deliv_in_shots:
                    add_candidate(shots_dir, "settled codex-page capture shots (> %gd)" % keep_days)

    return {
        "candidates": candidates,
        "protected_active": sorted(active_ids),
        "protected_calls": sorted(protected_calls),
        "protected_pages": sorted(protected_pages),
        "torn_lines": torn_lines,
    }


def _contained(path, rdir):
    """True only when `path` lies strictly below `rdir`, no component from `rdir` down to `path`
    (both ends included) is a link or junction, and the real path of `path` is inside the real
    path of `rdir`. Anything that cannot be shown to hold is False (fail closed)."""
    root = os.path.abspath(rdir)
    target = os.path.abspath(path)
    try:
        rel = os.path.relpath(target, root)
    except ValueError:  # another drive
        return False
    parts = rel.split(os.sep)
    if os.path.isabs(rel) or rel == os.curdir or os.pardir in parts:
        return False
    cur = root
    if _is_link(cur):
        return False
    for part in parts:
        cur = os.path.join(cur, part)
        if _is_link(cur):
            return False
    return _norm(target).startswith(_norm(root) + os.sep)


def _remove_candidate(path, rdir):
    if not _contained(path, rdir):
        return False
    if os.path.isdir(path):
        shutil.rmtree(path)
        return True
    if os.path.isfile(path):
        os.remove(path)
        return True
    return False


def _fmt_bytes(n):
    if n >= 1024 * 1024:
        return "%.2f MB (%d B)" % (n / (1024.0 * 1024.0), n)
    if n >= 1024:
        return "%.1f KB (%d B)" % (n / 1024.0, n)
    return "%d B" % n


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="prune-codex-runs.py",
        description="Dry-run-first pruning helper for disposable Codex runtime bulk (B36)."
    )
    ap.add_argument("--run-dir", default=cb.run_dir(),
                    help="Codex run directory to inspect (default: ~/.claude/run/codex)")
    ap.add_argument("--keep-days", type=float, default=DEFAULT_KEEP_DAYS,
                    help="minimum age in days before unreferenced disposable bulk is eligible (default: %g)"
                         % DEFAULT_KEEP_DAYS)
    ap.add_argument("--apply", action="store_true",
                    help="delete the listed disposable candidates (default without --apply is dry-run)")
    ap.add_argument("--dry-run", action="store_true",
                    help="explicit dry-run preview (already the default when --apply is omitted)")
    ap.add_argument("--strict-log", action="store_true",
                    help="fail closed if calls.jsonl contains even one historical torn fragment line")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else EXIT_OK

    if args.apply and args.dry_run:
        print("choose either --dry-run (the default) or --apply, not both", file=sys.stderr)
        return EXIT_USAGE
    if not (args.keep_days >= 0):
        print("--keep-days must be >= 0 (got %r)" % args.keep_days, file=sys.stderr)
        return EXIT_USAGE

    try:
        plan = plan_prune(args.run_dir, keep_days=args.keep_days, strict_log=args.strict_log)
    except PruneBlocked as exc:
        print("CODEX-PRUNE BLOCKED: %s" % exc, file=sys.stderr)
        return EXIT_BLOCKED

    for lineno, _raw in plan["torn_lines"]:
        print("WARNING: calls.jsonl:%d malformed JSON fragment; scanned raw text conservatively" % lineno,
              file=sys.stderr)

    cands = plan["candidates"]
    total_bytes = sum(c[2] for c in cands)
    total_files = sum(c[3] for c in cands)
    mode = "APPLY" if args.apply else "DRY-RUN"
    print("== prune-codex-runs (%s) run_dir=%s keep_days=%g ==" % (mode, os.path.abspath(args.run_dir), args.keep_days))
    print("protected: call log (calls.jsonl), %d active run(s), %d protected call dir(s), "
          "%d protected page sandbox(es), images/ deliverables, and working site/integrated page copies"
          % (len(plan["protected_active"]), len(plan["protected_calls"]), len(plan["protected_pages"])))

    if not cands:
        print("CODEX-PRUNE %s candidates=0 files=0 bytes=0 (nothing disposable to remove)" % mode)
        return EXIT_OK

    for _abs_p, rel_p, sz, fc, reason in cands:
        verb = "REMOVE" if args.apply else "CANDIDATE"
        print("  %-9s %-52s %10d B  (%d file(s))  [%s]" % (verb, rel_p, sz, fc, reason))

    if not args.apply:
        print("CODEX-PRUNE DRY-RUN candidates=%d files=%d reclaimable=%s -- nothing deleted (pass --apply to remove)"
              % (len(cands), total_files, _fmt_bytes(total_bytes)))
        return EXIT_OK

    run_root = os.path.abspath(args.run_dir)
    removed_cands = 0
    removed_bytes = 0
    removed_files = 0
    failed_cands = 0
    for abs_p, rel_p, sz, fc, _reason in cands:
        try:
            removed = _remove_candidate(abs_p, run_root)
        except OSError as exc:
            failed_cands += 1
            print("  FAILED %s (%s)" % (rel_p, exc))
            continue
        if removed:
            removed_cands += 1
            removed_bytes += sz
            removed_files += fc
    print("CODEX-PRUNE APPLIED removed=%d failed=%d files=%d reclaimed=%s"
          % (removed_cands, failed_cands, removed_files, _fmt_bytes(removed_bytes)))
    return EXIT_REMOVE_FAILED if failed_cands else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
