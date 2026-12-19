#!/usr/bin/env python
"""compare-picks-hook.py -- UserPromptSubmit hook: tells a session what the user picked on a
comparison page, so they never have to paste their picks back.

compare-choices.py writes ~/.claude/run/compare-picks/<manifest id>-<hash of its path>.json when the
user presses "This one". On each prompt this reads the records whose project folder is the session's cwd or
holds it, and adds the picks and their comments as context, once per session per set of them. Which session
has been told what lives in a sidecar beside the record, named after it (.delivered.json for .json): session
id -> a hash of them, the newest 20; a hash of the picks alone while there are no comments, so a session told
before comments existed is not told again. Every session's hook in the folder shares that sidecar, so its read,
change and write happen under an OS lock on <sidecar>.lock (2026-11-11: unlocked, two hooks at once could each
read it and the later write drop the other's entry, and with it what that session was told, so a pick it was
told and that was later cleared never reached it as withdrawn). The lock is waited for up to 2 seconds and
taken only where a sidecar is read; not had in that time, or failing in any way, the hook carries on unlocked.
A record over 7 days old, or one with neither picks nor comments,
is ignored, and so is one whose manifest is missing or newer than it: this cannot check a pick against the
manifest, and the pick may name a choice it no longer has. A serve restart or a new pick rewrites the record,
and it resumes. A comment is the user's own words, flattened to one line and quoted; a malformed one is skipped, and
the picks beside it still go.

Each pick names when it was made, "(picked 2026-11-11T14:02:33Z)", from the record's picked_at (UTC, written by
compare-choices.py since 2026-11-11), so a session can tell a pick made while it was itself driving a browser on
the page (2026-11-11: a session checking the page clicked This one by a stale reference, and that pick reached it
as the user's). A pick with no picked_at, or one that is not a string, is told without a time. A time alone
moving does not tell the picks again.

A pick a session was told and that is no longer picked is WITHDRAWN: that session is told so in one line, once,
naming the decision and the choice it was, beside the picks that still stand (if any). Before 2026-11-11 a
withdrawal said nothing, so a session would go on acting on a pick that had been cleared. For this the sidecar's
entry for a session is {"stamp": <hash>, "told": {<decision id>: [<decision title>, <choice name>]}}; an entry
from before, a bare hash, still counts for its stamp and claims no withdrawal. A pick changed to another choice
is told as the new pick, not as withdrawn.

Only the session that owns the page is told them (2026-11-06, 2026-11-10: a pick reached a sibling session, and
later two arrivals on other machines, as an instruction already acted on). The record's owner_session is the
CLAUDE_CODE_SESSION_ID its serve ran under, the id a hook gets as session_id. The owning session gets the picks
as always. Another session in the folder gets one line naming the owning session and saying not to act on them,
once per set of picks, and the picks if the page later becomes its own. A record naming no owning session
(written before they were recorded, or by a serve started outside a session) goes to every session as before,
saying no owning session is known, so the reader checks before acting.

It runs on every prompt, so it is fast (standard library only, no other process; what a record in
another project does not need is imported only once one matches) and it fails open:
anything wrong means no output and exit 0, never a blocked prompt. A corrupt record is skipped, and a
corrupt sidecar is removed so that the next prompt starts clean rather than that comparison staying
silent for good. The record's shape and the default folder are compare-choices.py's: the hook cannot
import it (a large script, with a hyphen), so a test that runs the two together guards it (kept in the central
tooling repo: tests/test-compare-picks-hook.py, with the mutation battery tests/mutations/compare_picks.py).
"""
import json
import os
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

MAX_AGE_SECONDS = 7 * 24 * 60 * 60
KEEP_SESSIONS = 20
SIDECAR_SUFFIX = ".delivered.json"
LOCK_WAIT_SECONDS = 2.0


def picks_dir():
    """The folder knob counts only while COMPARE_PICKS_TEST=1, as in compare-choices.py."""
    if os.environ.get("COMPARE_PICKS_TEST") == "1" and os.environ.get("COMPARE_PICKS_DIR"):
        return os.environ["COMPARE_PICKS_DIR"]
    return os.path.join(os.path.expanduser("~"), ".claude", "run", "compare-picks")


def norm(path):
    return os.path.normcase(os.path.normpath(path))


def cwd_forms(cwd):
    """The record's folder is real (junctions resolved) and a session's cwd may not be: both forms."""
    return norm(cwd), norm(os.path.realpath(cwd))


def in_project(project, forms):
    """The cwd is the project folder or inside it, whichever way either is spelled."""
    project = norm(project)
    return any(form == project or form.startswith(project + os.sep) for form in forms)


def comment_rows(rec):
    """[(decision id, choice id, decision title, choice name, the user's words on one line)], in the record's order."""
    said = rec.get("comments")
    rows = []
    for did, choices in (said.items() if isinstance(said, dict) else ()):
        for cid, e in (choices.items() if isinstance(choices, dict) else ()):
            if isinstance(e, dict) and isinstance(e.get("text"), str) and e["text"].strip():
                rows.append((did, cid, str(e.get("decision_title")), str(e.get("choice_name")), " ".join(e["text"].split())))
    return rows


def picks_digest(picks, said=()):
    import hashlib
    rows = sorted((did, p["choice_id"], p["choice_name"]) for did, p in picks.items())
    if said:
        rows = [rows, sorted(said)]
    return hashlib.sha256(json.dumps(rows).encode("utf-8")).hexdigest()[:16]


def read_seen(path):
    """The sidecar: session id -> digest. A corrupt one is removed and raises, so this prompt adds
    nothing and the next one starts clean."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        test_pause()
        return {}
    try:
        seen = json.loads(text)
        if not isinstance(seen, dict):
            raise ValueError("not an object")
    except Exception:
        os.remove(path)
        raise
    test_pause()
    return seen


def test_pause():
    """Tests only (COMPARE_PICKS_TEST=1): hold here, between reading the sidecar and writing it, for
    COMPARE_PICKS_TEST_PAUSE seconds, first creating the file COMPARE_PICKS_TEST_PAUSED so a test knows it is
    here. This is how tests/test-compare-picks-hook.py lines up two hooks on one sidecar."""
    if os.environ.get("COMPARE_PICKS_TEST") != "1" or not os.environ.get("COMPARE_PICKS_TEST_PAUSE"):
        return
    if os.environ.get("COMPARE_PICKS_TEST_PAUSED"):
        open(os.environ["COMPARE_PICKS_TEST_PAUSED"], "wb").close()
    time.sleep(float(os.environ["COMPARE_PICKS_TEST_PAUSE"]))


def _os_lock(fh):
    """codex-ask.py's non-blocking OS lock on the file's first byte: raises OSError while another holds it."""
    fh.seek(0)
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _os_unlock(fh):
    try:
        fh.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def lock_sidecar(sidecar):
    """Take the lock file beside the sidecar (<sidecar>.lock) so that one hook at a time reads, changes and
    writes it: unlocked, two hooks could each read the sidecar and the later write drop the other's entry.
    Retried for up to LOCK_WAIT_SECONDS. Fails open: a lock not had in that time, or any error about locking,
    gives None and the hook carries on unlocked, as it did before the lock; a prompt is never blocked."""
    fh = None
    try:
        fh = open(sidecar + ".lock", "ab+")
        deadline = time.monotonic() + LOCK_WAIT_SECONDS
        while True:
            try:
                _os_lock(fh)
                return fh
            except OSError:
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.01)
    except Exception:
        pass
    if fh is not None:
        fh.close()
    return None


def unlock_sidecar(fh):
    if fh is None:
        return
    try:
        _os_unlock(fh)
        fh.close()
    except Exception:
        pass


def write_seen(path, seen):
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="") as fh:
        json.dump(seen, fh)
    try:
        for attempt in range(3):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:          # another session's hook has it open, for a moment
                if attempt == 2:
                    raise
                time.sleep(0.02)
    except BaseException:
        os.remove(tmp)
        raise


def owner_of(rec):
    """The session that ran the page (compare-choices.py's owner_session), or None when none is known."""
    owner = rec.get("owner_session")
    return owner if isinstance(owner, str) and owner else None


def when(p):
    """" (picked <UTC time>)" for a pick whose record says when it was made, else nothing."""
    at = p.get("picked_at")
    return " (picked %s)" % at if isinstance(at, str) and at else ""


def context_for(rec, picks, said=(), owned=True):
    lines = "; ".join("%s: %s" % (p["decision_title"], p["choice_name"]) + when(p) for p in picks.values())
    parts = ['The user\'s picks on the comparison page "%s": %s.' % (rec["title"], lines) if picks
             else 'The user has commented on the comparison page "%s" and picked nothing yet.' % rec["title"]]
    if said:
        parts.append("Their comments, each on one option and quoted as they typed them: %s." % "; ".join(
            "%s, %s: %s" % (dt, cn, json.dumps(text, ensure_ascii=False)) for _d, _c, dt, cn, text in said))
    if not owned:
        parts.append("No session is known to own this page, so another session may have acted on these already: "
                     "check before you act.")
    parts.append('Treat these as the user\'s answer and don\'t ask them to paste them. Full list: python '
                 '~/.claude/compare-choices.py picks "%s"' % rec["manifest"])
    return " ".join(parts)


def elsewhere_for(rec, owner):
    """One line for a session in the folder that does not own the page: no picks, no comments, nothing to do."""
    return ('A comparison page in this folder ("%s") belongs to another session (%s): its picks and comments go to '
            'that session, so do not act on them here.' % (rec["title"], owner))


def stamp_of(entry):
    """What a sidecar entry says this session was told: a hash, from an entry of either shape."""
    if isinstance(entry, dict):
        entry = entry.get("stamp")
    return entry if isinstance(entry, str) else None


def told_of(entry):
    """{decision id: (decision title, choice name)} of the picks a sidecar entry says were told; {} when it cannot say."""
    told = entry.get("told") if isinstance(entry, dict) else None
    out = {}
    for did, row in (told.items() if isinstance(told, dict) else ()):
        if isinstance(row, list) and len(row) == 2 and all(isinstance(v, str) for v in row):
            out[did] = tuple(row)
    return out


def withdrawn_for(rec, gone):
    """One line for picks this session was told that are no longer picked."""
    one = len(gone) == 1
    return ('%s on the comparison page "%s" %s withdrawn: %s. %s no longer stand%s, so do not act on %s.'
            % ("A pick" if one else "Picks", rec["title"], "was" if one else "were",
               "; ".join("%s (it was %s)" % row for row in gone.values()), "It" if one else "They",
               "s" if one else "", "it" if one else "them"))


def manifest_moved_on(rec, updated):
    """The manifest is missing, or newer than the record (in whole seconds, as the record's date is)."""
    try:
        return int(os.stat(rec["manifest"]).st_mtime) > updated
    except OSError:
        return True


def deliver(path, forms, session, now):
    """The context this record owes this session, or None."""
    with open(path, encoding="utf-8") as fh:
        rec = json.load(fh)
    if not in_project(rec["project"], forms):
        return None
    import calendar
    updated = calendar.timegm(time.strptime(rec["updated"], "%Y-%m-%dT%H:%M:%SZ"))
    if now - updated > MAX_AGE_SECONDS:
        return None
    if manifest_moved_on(rec, updated):
        return None
    picks = rec["picks"]
    said = comment_rows(rec)
    owner = owner_of(rec)
    mine = owner is None or owner == session
    sidecar = path[:-len(".json")] + SIDECAR_SUFFIX
    if not picks and not said and not mine:
        return None                          # nothing stands, and this session was never told the picks
    lock = lock_sidecar(sidecar)
    try:
        return tell(rec, picks, said, owner, mine, sidecar, session)
    finally:
        unlock_sidecar(lock)


def tell(rec, picks, said, owner, mine, sidecar, session):
    """Read the sidecar, decide what this session is owed, record it, all under the sidecar's lock."""
    if not picks and not said:
        # Nothing stands. A session told picks that are gone now hears they were withdrawn, once; any other, nothing.
        seen = read_seen(sidecar)
        gone = told_of(seen.get(session))
        if not gone:
            return None
        stamp, told, text = picks_digest(picks), {}, withdrawn_for(rec, gone)
    else:
        digest = picks_digest(picks, said)
        # What this session was told: the digest for the picks themselves, the digest and the owner for the line
        # saying the page is another's, so a session the page later moves to is told the picks then.
        stamp = digest if mine else "%s@%s" % (digest, owner)
        seen = read_seen(sidecar)
        if stamp_of(seen.get(session)) == stamp:
            return None
        text = context_for(rec, picks, said, owner is not None) if mine else elsewhere_for(rec, owner)
        told = {did: [str(p["decision_title"]), str(p["choice_name"])] for did, p in picks.items()} if mine else {}
        gone = {did: row for did, row in told_of(seen.get(session)).items() if did not in picks} if mine else {}
        if gone:
            text = withdrawn_for(rec, gone) + "\n" + text
    seen.pop(session, None)
    seen[session] = {"stamp": stamp, "told": told}
    for old in list(seen)[:-KEEP_SESSIONS]:
        del seen[old]
    # Unlocked, two hooks racing here lost one session's entry, and with it the record of what that session was
    # told, so a pick it was told and that was later cleared never reached it as withdrawn: the lock prevents it.
    write_seen(sidecar, seen)
    return text


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    cwd, session = data["cwd"], data["session_id"]
    if not (isinstance(cwd, str) and cwd and isinstance(session, str) and session):
        return
    folder = picks_dir()
    now = time.time()
    forms = cwd_forms(cwd)
    told = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json") or name.endswith(SIDECAR_SUFFIX):
            continue
        try:
            text = deliver(os.path.join(folder, name), forms, session, now)
        except Exception:                    # one bad record never stops another
            continue
        if text:
            told.append(text)
    if told:
        out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "\n".join(told)}}
        sys.stdout.buffer.write(json.dumps(out).encode("utf-8"))
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    try:
        main()
    except Exception:                        # fail open: never a blocked prompt
        pass
    sys.exit(0)
