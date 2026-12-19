"""Queue automatic commit reviews and plan second opinions.

The user's opt-in can cover a project that handles sensitive personal data. Its
plans can name people, so its rules turn plans off (a plans-off project's plan
text is never written to the store) and set isolate_cwd, which runs its reviews
from a fresh temporary folder holding only the prompt, with no commit subject in
it. Admission checks the meter before launch.
One automatic call can take usage past 70 percent by its own size.
"""
import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from fnmatch import fnmatchcase
from pathlib import Path

import codex_budget as cb

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PACKET_LIMIT = 120 * 1024
TIMEOUT_MIN = 45  # the call timeout the worker passes to codex-ask (--timeout-min)
HEARTBEAT = 30  # seconds between a running call's lease refreshes
DUPLICATE = {"succeeded", "covered", "pending", "running"}
CONFIG_KEYS = ("auto_cap_percent", "settle_seconds", "expire_hours", "max_attempts", "defaults", "projects")
ISOLATED = "codex-trigger-review-"  # an isolated review's folder in Temp
STALE_ISOLATED = (TIMEOUT_MIN + 75) * 60  # 2 hours, well past any call: a killed worker's leftover
STRANDED = 24 * 3600  # a delivery held back this long by its worktree alone is logged once


def root():
    return Path(cb.test_knob("CODEX_TRIGGERS_DIR") or Path(cb.run_dir()) / "triggers").resolve()


def config_path():
    """The trigger config's file: ~/.claude/codex-triggers.json, or the one a test names."""
    return Path(cb.test_knob("CODEX_TRIGGERS_CONFIG") or Path.home() / ".claude/codex-triggers.json")


def config():
    cfg = read(config_path())
    if not isinstance(cfg, dict) or any(k not in cfg for k in CONFIG_KEYS):
        raise ValueError("trigger config missing or incomplete")
    return cfg


def read(path, default=None):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return default


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = tmp.name
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            os.unlink(name)
            raise
    try:
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=True) + "\n").encode("ascii")


def try_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle  # close releases the OS lock, including on worker death


def replay(changes):
    base = root()
    for rel, value in changes.items():
        path = base / rel
        if value is None:
            path.unlink(missing_ok=True)
            if rel.startswith("packets/"):
                try:
                    path.parent.rmdir()  # an ended target's packet folder, once empty
                except OSError:
                    pass
        else:
            atomic(path, encoded(value))
    (base / "transaction.json").unlink()


def save(changes):
    # Queue, claim, plan revision, receipt and delivery can span several files.
    # Repeat any interrupted transition before another participant sees it.
    atomic(root() / "transaction.json", encoded(changes))
    replay(changes)


@contextmanager
def state(timeout=1):
    """The store lock. Hooks keep the 1 s default; a worker holding a finished call's answer waits longer."""
    path = root() / "state.lock"
    deadline = time.monotonic() + timeout
    while True:
        handle = try_lock(path)
        if handle is not None:
            break
        if time.monotonic() >= deadline:
            raise TimeoutError("trigger store busy")
        time.sleep(0.01)
    with handle:
        journal = read(path.parent / "transaction.json")
        if journal is not None:
            replay(journal)
        yield


def event(action, key="", **fields):
    """Append one complete JSON line under the state lock."""
    path = root() / "log.jsonl"
    try:
        previous = path.read_bytes()
    except FileNotFoundError:
        previous = b""
    atomic(path, previous + encoded(dict(t=time.time(), event=action, key=key, **fields)))


def log(action, **fields):
    with state():
        event(action, **fields)


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def child_env():
    # A hook may inherit GIT_DIR for an entirely different worktree.
    return {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}


def git(top, *args, timeout=60):
    return subprocess.run(["git", "--literal-pathspecs", "-C", str(top), *args],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                          check=True, timeout=timeout, env=child_env(), creationflags=NO_WINDOW).stdout


def worktree_top(directory):
    directory = Path(directory).resolve(strict=True)
    for parent in (directory, *directory.parents):
        if (parent / ".git").exists():
            return parent
    raise ValueError("outside a worktree")


def target(kind, top, session, created):
    top = worktree_top(top)
    repo = cb.project_id(str(top))
    return dict(kind=kind, top=str(top), repo=repo, project=Path(repo).resolve().parent.name,
                session=session, created=time.time() if created is None else created)


def commit_target(top, sha, branch, session, created=None):
    if not re.fullmatch(r"[0-9a-fA-F]{4,64}", sha):
        raise ValueError("invalid commit id")
    t = target("commit", top, session, created)
    sha = git(t["top"], "rev-parse", "--verify", sha + "^{commit}", timeout=3).decode("ascii").strip()
    parents = git(t["top"], "show", "-s", "--format=%P", sha, timeout=3).strip()
    return dict(t, sha=sha, range=commit_range(sha, parents), branch=branch)


def commit_range(sha, parents):
    """A full commit id's diff range: from its first parent, or from the empty tree for a root commit."""
    empty = hashlib.new("sha256" if len(sha) == 64 else "sha1", b"tree 0\0").hexdigest()
    return (sha + "^" if parents else empty) + ".." + sha


def plan_target(top, plan_key, text, session, advisory=False, created=None):
    return dict(target("plan", top, session, created), plan_key=plan_key,
                content_hash=digest(text), advisory=advisory)


def key_of(t):
    parts = [t["range"]] if t["kind"] == "commit" else [t["plan_key"], t["content_hash"]]
    return digest("|".join([t["kind"], t["repo"], *parts]))[:24]


def claim(key):
    return read(root() / "claims" / (key + ".json"), {})


def spawn():
    if cb.test_knob("CODEX_TRIGGERS_NO_SPAWN") == "1":
        return
    nt = os.name == "nt"
    # The store root as cwd: a worker started from a hook must not hold the session's worktree folder open.
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "worker"], cwd=str(root()),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, env=child_env(), start_new_session=not nt,
                     creationflags=(subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                                    | NO_WINDOW) if nt else 0)


def leftovers(key):
    """The review text a target keeps in the store: its plan snapshot and its packet. Both go when it ends."""
    return {"snapshots/" + key + ".md": None, "packets/" + key + "/prompt.md": None}


def submit(t, plan_text=None):
    """Submit a commit_target or a plan_target with its exact source text. Return the target key."""
    t = dict(t)
    key = key_of(t)
    refusal = None
    if t["kind"] == "plan":
        if digest(plan_text) != t["content_hash"]:
            raise ValueError("plan snapshot changed")
        try:
            policy(config(), t)  # plans off (an isolated project): no snapshot, so the plan text never reaches the store
        except Skip as exc:
            refusal = str(exc)
    with state():
        old = claim(key)
        if old.get("state") in DUPLICATE:
            event("skipped", key, reason="already " + old["state"])
        elif refusal is not None:
            save({"claims/" + key + ".json": dict(key=key, state="skipped", attempts=0, reason=refusal)})
            event("skipped", key, reason=refusal)
            return key
        else:
            changes = {}
            status = "pending"
            if t["kind"] == "plan":
                series = "plans/" + digest("|".join(["plan", t["repo"], t["plan_key"]])) + ".json"
                last = read(root() / series, {})
                seen = last.get("seen", 0)
                same = last.get("key") == key
                t["revision"] = last["revision"] if same else seen + 1
                snapshot = root() / "snapshots" / (key + ".md")
                t["snapshot"] = str(snapshot)
                if last and not same and last["created"] > t["created"]:
                    status = "superseded"
                    changes[series] = dict(last, seen=max(seen, t["revision"]))
                    event("coalesced", key, revision=t["revision"], replacement=last["revision"])
                else:
                    changes[series] = dict(key=key, revision=t["revision"], seen=max(seen, t["revision"]),
                                           created=max(t["created"], last["created"]) if same else t["created"])
                    prior = last.get("key")
                    if prior and prior != key and claim(prior).get("state") == "pending":
                        changes["claims/" + prior + ".json"] = dict(claim(prior), state="superseded")
                        changes["queue/" + prior + ".json"] = None
                        changes.update(leftovers(prior))
                        event("coalesced", prior, revision=last["revision"], replacement=t["revision"])
                    atomic(snapshot, plan_text.encode("utf-8"))
            changes["queue/" + key + ".json"] = t if status == "pending" else None
            changes["claims/" + key + ".json"] = dict(key=key, state=status, attempts=0)
            save(changes)
            event("submitted", key, state=status)
    spawn()
    return key


class Skip(Exception):
    pass


def project_rules(cfg, project):
    """A project's rules by its folder name (any case, one "same" alias followed), else None when it is not opted in.
    codex-ask.py reads isolate_cwd through this same lookup: an isolated project's read-only calls run sealed there."""
    projects = {name.casefold(): block for name, block in cfg["projects"].items()}
    block = projects.get(project.casefold())
    if block is None:
        return None
    if "same" in block:
        block = projects[block["same"].casefold()]
        if "same" in block:
            raise ValueError("nested project alias")
    return dict(cfg["defaults"], **block)


def policy(cfg, t):
    rules = project_rules(cfg, t["project"])
    if rules is None:
        raise Skip("project not opted in")
    if not rules[t["kind"]]:
        raise Skip(t["kind"] + ": false")
    return rules


def matches(path, globs):
    path = path.casefold()
    return any(fnmatchcase(path, g.casefold()) or fnmatchcase("/" + path, g.casefold()) for g in globs)


def screen_text(text, rules):
    patterns = rules["never_send_patterns"] + rules.get("extra_never_send_patterns", [])
    for index, pattern in enumerate(patterns):
        if re.search(pattern, text):
            raise Skip("never-send pattern %d" % index)


def plan_packet(t, rules):
    body = Path(t["snapshot"]).read_bytes().decode("utf-8")
    if digest(body) != t["content_hash"]:
        raise Skip("snapshot hash mismatch")
    screen_text(body, rules)
    count = 0
    fence = ""
    for line in body.splitlines():
        marker = re.match(r"^ {0,3}(\x60{3,}|~{3,})(.*)$", line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
        elif marker:
            fence = marker[1]
        elif re.match(r"^(?:#{2,4} (?:Task\b|\d)|\d+\. )", line, re.I):
            count += 1
    if count < 3 and not re.search(r"\b(write path|guard|hook|money|payment|key|secret|token|personal data|patient|health data|credential)\b",
                                   body, re.I):
        raise Skip("fewer than 3 tasks")
    label = "plan %s rev %d" % (t["plan_key"], t["revision"])
    advisory = "Advisory: the plan was already shown to the user.\n" if t["advisory"] else ""
    return ("Second opinion on this plan before it is built: what is wrong, missing or risky; rank by impact.\n"
            + label + "\n" + advisory + "\n" + body), label


def path_batches(paths):
    # Keep native Windows command lines below their UTF-16 length limit.
    batch = []
    size = 0
    for path in paths:
        cost = len(path.encode("utf-16-le")) + 4
        if batch and size + cost > 24000:
            yield batch
            batch, size = [], 0
        batch.append(path)
        size += cost
    if batch:
        yield batch


def commit_packet(t, rules, records):
    branch = t["branch"]
    if branch.startswith(("codex/", "build/")) or any(
            r.get("kind") == "implement" and r.get("project_id") == t["repo"] and r.get("branch") == branch
            for r in records):
        raise Skip("build branch")
    top, sha = t["top"], t["sha"]
    if branch:
        try:
            git(top, "merge-base", "--is-ancestor", sha, "refs/heads/" + branch)
        except subprocess.CalledProcessError as exc:
            if exc.returncode == 1:  # amended or rebased away since the commit: nobody builds on it
                raise Skip("rewritten")
            # Any other failure (the branch is gone) cannot show a rewrite, so the review goes on.
    metadata = git(top, "show", "-s", "--format=%P%x00%s%x00%(trailers:keyonly)", sha)
    parents, subject, trailers = metadata.decode("utf-8").split("\0", 2)
    if len(parents.split()) > 1:
        raise Skip("merge commit")
    for trailer in trailers.splitlines():
        if trailer.casefold() in {"wrap-workflow", "wrap-fold", "upgrade"}:
            raise Skip(trailer + ": trailer")
    diff = ["diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--submodule=short"]
    rows = git(top, *diff, "--numstat", "-z", t["range"], "--").decode("utf-8").split("\0")
    allowed, withheld = [], []
    churn = 0
    code = False
    for row in filter(None, rows):
        added, deleted, path = row.split("\t", 2)
        mechanical = matches(path, rules["skip_globs"])
        code |= not mechanical
        if (matches(path, rules["never_send_globs"] + rules.get("extra_never_send_globs", []))
                or ("send_globs" in rules and not matches(path, rules["send_globs"]))
                or "-" in (added, deleted)):
            withheld.append(path)
        else:
            allowed.append(path)
            if not mechanical:
                churn += int(added) + int(deleted)
    if not code:
        raise Skip("docs-only or mechanical")
    if not allowed:
        raise Skip("no sendable paths")
    if churn < rules["min_churn"] and not any(matches(p, rules["high_impact_globs"]) for p in allowed):
        raise Skip("small change")
    # An isolated project's subject can name a person, so its label is the short sha alone.
    label = "commit " + sha[:7] if rules["isolate_cwd"] else 'commit %s "%s"' % (sha[:7], subject)
    batches = list(path_batches(allowed))
    raw = b"".join(git(top, *diff, t["range"], "--", *batch) for batch in batches)
    body = raw.decode("utf-8", errors="replace")
    # A commit subject or a reference in otherwise sendable code can repeat a private filename.
    if any(Path(path).name in subject or Path(path).name in body for path in withheld):
        raise Skip("withheld filename in review text")
    header = ("Review this commit for correctness bugs; cite file:line; say what you could not check.\n"
              + label + f"\nWithheld: {len(withheld)} path(s) under this project's never-send rules\n\n")
    screen_text(header + body, rules)  # include the tail even if it will be truncated
    if len(raw) > PACKET_LIMIT:
        stats = b"".join(git(top, *diff, "--stat", t["range"], "--", *batch) for batch in batches)
        body = (stats + b"\n" + raw[:PACKET_LIMIT]).decode("utf-8", errors="replace")
        screen_text(body, rules)
    return header + body, label


def covered(t, records):
    kinds = ("review", "review-deep") if t["kind"] == "commit" else ("second-opinion",)
    # Only the target's own session: another session's manual review in this repo reviewed other work.
    return any(r.get("type") == "call" and r.get("kind") in kinds and r.get("project_id") == t["repo"]
               and r.get("exit") == 0 and r.get("trigger", "manual") == "manual"
               and r.get("session") == t["session"]
               and (r.get("started") or cb._epoch(r.get("t") or "") or 0) > t["created"] for r in records)


def ask_path():
    return str(cb.test_knob("CODEX_TRIGGERS_CODEX_ASK") or Path.home() / ".claude/codex-ask.py")


def meter(now):
    reading, roots = cb.newest_reading()
    marks = [read(p, {}).get("t") for p in Path(cb.run_dir()).glob("unmeasured*.json")]
    latest = max((m for m in marks if isinstance(m, str)), default=None)
    fresh, _ = cb.freshness(reading, now, cb.homes_conflict(roots, now), latest)
    if fresh and math.isfinite(reading["used"]) and 0 <= reading["used"] <= 100:
        return reading["used"]
    return None


def admission(cap):
    try:
        used = meter(time.time())
        if used is None:
            subprocess.run([sys.executable, ask_path(), "--status"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180,
                           env=child_env(), check=True, creationflags=NO_WINDOW)
            used = meter(time.time())
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        used = None
    if used is None:
        return "meter unreadable"
    if used >= cap:
        return "meter %g%% >= %g%%" % (used, cap)
    return None


def alive(pid):
    if not isinstance(pid, int) or not 0 < pid < 2**32:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        api.OpenProcess.restype = wintypes.HANDLE
        api.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        api.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = api.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return ctypes.get_last_error() == 5  # access denied
        try:
            return api.WaitForSingleObject(handle, 0) == 258  # WAIT_TIMEOUT
        finally:
            api.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (ProcessLookupError, OverflowError):
        return False
    return True


@contextmanager
def claim_lock(key):
    path = root() / "claims" / (key + ".lock")
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        yield False
        return
    os.close(fd)
    try:
        yield True
    finally:
        path.unlink(missing_ok=True)


def transition(key, old, status, action=None, changes=None, **fields):
    """Under state(): persist all consequences before making a terminal target disappear."""
    changes = {} if changes is None else changes
    c = dict(old, state=status, **fields)
    if status != "running":
        c.pop("worker_pid", None)
        c.pop("heartbeat", None)
    changes["claims/" + key + ".json"] = c
    if status not in {"pending", "running"}:
        changes["queue/" + key + ".json"] = None
        changes.update(leftovers(key))
    save(changes)
    event(action or status, key, **fields)


def retry(key, old, cfg, reason, changes=None, held_until=None):
    attempts = old["attempts"] + 1
    status = "failed" if attempts >= cfg["max_attempts"] else "pending"
    hold = {} if held_until is None else {"held_until": held_until}
    transition(key, old, status, "failed", changes, reason=reason, attempts=attempts, **hold)


def pending(t, key):
    return claim(key).get("state") == "pending" and read(root() / "queue" / (key + ".json")) == t


def due_at(t, c, cfg):
    expires = t["created"] + cfg["expire_hours"] * 3600
    settled = t["created"] + cfg["settle_seconds"][t["kind"]]
    return min(expires, max(settled, c.get("held_until", 0)))


def collect(cfg):
    """Under state(): recover interrupted work and return the next due times."""
    now = time.time()
    work = []
    for path in (root() / "queue").glob("*.json"):
        key, t = path.stem, read(path)
        c = claim(key)
        if c["state"] == "running":
            if alive(c.get("worker_pid")) and now - c.get("heartbeat", 0) <= (TIMEOUT_MIN + 10) * 60:
                work.append((now + 30, key))
                continue
            retry(key, c, cfg, "worker lost")
            c = claim(key)
        if c["state"] == "pending":
            if now >= t["created"] + cfg["expire_hours"] * 3600:
                transition(key, c, "expired")
            else:
                work.append((due_at(t, c, cfg), key))
    return sorted(work)


def heartbeat(key):
    """Refresh a running claim's lease. A busy store skips this tick: it must never kill a paid call."""
    try:
        with state():
            save({"claims/" + key + ".json": dict(claim(key), heartbeat=time.time())})
    except OSError:  # a busy store (TimeoutError) or a failed write: the next tick tries again
        pass


def call(t, key, cwd, prompt):
    # No --wait-lock: admission read the meter just now, and codex-ask's no-room exit (6) is held and retried.
    kind = "review" if t["kind"] == "commit" else "second-opinion"
    argv = [sys.executable, ask_path(), "--kind", kind, "--cwd", str(cwd), "--prompt-file", str(prompt),
            "--trigger", "auto-" + t["kind"], "--session", t["session"], "--timeout-min", str(TIMEOUT_MIN)]
    # The store root as cwd, never the worktree (Windows would lock that folder for the call's life).
    with subprocess.Popen(argv, cwd=str(root()), env=child_env(), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                          creationflags=NO_WINDOW) as proc:
        try:
            while True:
                try:
                    stdout, _ = proc.communicate(timeout=HEARTBEAT)
                    return proc.returncode, stdout
                except subprocess.TimeoutExpired:
                    heartbeat(key)
        except BaseException:
            proc.kill()
            raise


def receipt_for(key, rc, stdout):
    line = next((s for s in reversed(stdout.splitlines()) if s.startswith("CODEX-ASK ")), "")
    match = re.fullmatch(r"CODEX-ASK ([A-Za-z0-9_-]+) (\d+) (answer|refused)=(.+)", line)
    call_id, answer, ok = None, None, False
    if match and int(match[2]) == rc:
        call_id = match[1]
        if match[3] == "answer":
            answer = match[4]
            path = Path(answer)
            if rc == 0 and path.is_absolute() and path.name == "answer.md" and path.is_file():
                try:
                    with path.open("rb") as fh:
                        ok = bool(fh.read(1))
                except OSError:
                    pass
    return dict(key=key, call_id=call_id, answer=answer, rc=rc, ok=ok, finished=time.time()), line


def finish(t, key, cfg, label, receipt, line):
    rc, now = receipt["rc"], receipt["finished"]
    changes = {"receipts/" + key + ".json": receipt}
    c = claim(key)
    if receipt["ok"]:
        call_id = receipt["call_id"]
        changes["deliveries/%s/%s.json" % (t["project"], call_id)] = dict(
            call_id=call_id, key=key, repo=t["repo"], top=t["top"], branch=t.get("branch") or "", kind=t["kind"],
            label=label, answer=receipt["answer"], advisory=t.get("advisory", False), origin_session=t["session"],
            created=now, origin_created=t["created"], shown=[], unanswered=False)
        transition(key, c, "succeeded", changes=changes)
    elif rc in (2, 6):
        transition(key, c, "pending", "held", changes, reason="codex-ask exit %d" % rc,
                   held_until=now + (300 if rc == 6 else 1800))
    elif rc == 3:
        transition(key, c, "refused", changes=changes, reason=line)
    else:
        # No reading (4) or a failed Codex run (5): an immediate retry would most likely meet the same state.
        retry(key, c, cfg, "exit %d without successful answer" % rc, changes,
              held_until=now + 300 if rc in (4, 5) else None)


def process(key, cfg):
    with state():
        t = read(root() / "queue" / (key + ".json"))
        if not t or not pending(t, key):
            return
    try:
        rules = policy(cfg, t)
        records = cb.load_records()
        body, label = (plan_packet(t, rules) if t["kind"] == "plan" else commit_packet(t, rules, records))
        if covered(t, records):
            with state():
                if pending(t, key):
                    transition(key, claim(key), "covered")
            return
        hold = admission(cfg["auto_cap_percent"])
        manual = covered(t, cb.load_records())
    except Exception as exc:  # any target that cannot be prepared is skipped or retried, never a dead worker
        with state():
            if pending(t, key):
                if isinstance(exc, Skip):
                    transition(key, claim(key), "skipped", reason=str(exc))
                else:
                    retry(key, claim(key), cfg, type(exc).__name__)
        return
    # An isolated review runs in a fresh folder outside the store holding only its prompt: Codex's sandbox
    # limits writes, not reads, so a folder beside other targets' packets would show them too.
    isolate = rules["isolate_cwd"]
    folder = isolated_folder() if isolate else root() / "packets" / key
    prompt = folder / "prompt.md"
    cwd = folder if isolate else t["top"]
    try:
        with claim_lock(key) as won:
            if not won:
                return
            with state():
                if not pending(t, key):
                    return
                c = claim(key)
                if time.time() >= t["created"] + cfg["expire_hours"] * 3600:
                    transition(key, c, "expired")
                    return
                if manual:
                    transition(key, c, "covered")
                    return
                if hold:
                    transition(key, c, "pending", "held", reason=hold, held_until=time.time() + 1800)
                    return
                if isolate:
                    # A fresh folder only this worker uses needs no temp file and rename: a worker killed between
                    # the two would leave a folder the sweep keeps, since it deletes only one holding prompt.md.
                    # Owner-only, as the temp file was: on POSIX the folder is 0755 and a default write 0644.
                    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
                    with os.fdopen(os.open(prompt, flags, 0o600), "wb") as fh:
                        fh.write(body.encode("utf-8"))
                else:
                    atomic(prompt, body.encode("utf-8"))
                transition(key, c, "running", "launched", worker_pid=os.getpid(), heartbeat=time.time())
            try:
                rc, stdout = call(t, key, cwd, prompt)
            except (OSError, subprocess.SubprocessError):
                rc, stdout = -1, ""
            receipt, line = receipt_for(key, rc, stdout)
            with state(timeout=120):  # this answer is paid for: wait out a busy store rather than lose it
                finish(t, key, cfg, label, receipt, line)
    finally:
        if isolate:
            shutil.rmtree(folder, ignore_errors=True)


def isolated_folder():
    """A fresh folder in Temp for one isolated review. Never tempfile.mkdtemp: on Python 3.13+ on Windows its folder
    grants only SYSTEM, Administrators and OWNER RIGHTS, which Codex's sandbox cannot read, so codex-ask refuses it
    (codex-ask's sandbox_cannot_read). Made by os.makedirs it inherits Temp's ACL, like codex-ask's ping folder."""
    folder = Path(tempfile.gettempdir(), ISOLATED + uuid.uuid4().hex)
    os.makedirs(folder)
    return folder


def sweep_isolated(now):
    """Under worker.lock: delete the isolated folders (screened diffs) a hard-killed worker left in Temp.
    Only a folder holding nothing but its prompt: one holding anything else is not a leftover of ours."""
    for folder in Path(tempfile.gettempdir()).glob(ISOLATED + "*"):
        try:
            if (folder.is_dir() and now - folder.stat().st_mtime > STALE_ISOLATED
                    and [p.name for p in folder.iterdir()] in ([], ["prompt.md"])):
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


def worker(once=False):
    handle = try_lock(root() / "worker.lock")
    if handle is None:
        return
    with handle:
        # Only a worker holds claim locks. Under the lifetime lock, any old files
        # belong to an interrupted worker. collect() separately checks running leases.
        for path in (root() / "claims").glob("*.lock"):
            path.unlink(missing_ok=True)
        sweep_isolated(time.time())
        idle = time.monotonic()
        while True:
            try:
                cfg = config()
            except Exception as exc:  # a broken config stops the worker with a trace, not a silent traceback
                log("stopped", reason="config " + type(exc).__name__)
                return
            with state():
                work = collect(cfg)
                now = time.time()
                due = [key for when, key in work if when <= now]
                if not due and time.monotonic() - idle >= 90 and (not work or work[0][0] > now + 300):
                    handle.close()  # a concurrent submit can now start our successor
                    return
            for key in due:
                process(key, cfg)
            if once:
                return
            if due:
                idle = time.monotonic()
            else:
                time.sleep(min(2, max(0.05, work[0][0] - now)) if work else 2)


def seen_file(session):
    # Keep ordinary session IDs readable and prevent payload strings becoming paths.
    name = session if re.fullmatch(r"[a-zA-Z0-9-]{1,100}", session) else digest(session)
    return root() / "sessions" / (name + ".json")


def deliver(session_id, cwd, now=None):
    now = time.time() if now is None else now
    repo = cb.project_id(str(cwd))
    project = Path(repo).resolve().parent.name
    try:
        here = os.path.normcase(str(worktree_top(cwd)))
    except (OSError, ValueError):
        here = None  # outside a worktree: only the origin session's own results
    lines = []
    with state():
        atomic(seen_file(session_id), encoded({"last_seen": now}))
        outcomes = {r.get("id") for r in cb.load_records() if r.get("type") == "outcome" and r.get("outcome")}
        for path in sorted((root() / "deliveries" / project).glob("*.json")):
            d = read(path)
            if d["repo"] != repo or d["unanswered"] or d["call_id"] in outcomes:
                continue
            origin = d["origin_session"]
            seen = read(seen_file(origin), {}).get("last_seen", d["origin_created"])
            # A result carries over only inside the worktree it was made in: another worktree is other work.
            # A worktree since removed has nobody left to show it, so it carries to the repo's main checkout (the
            # folder of the common git dir `repo` names), never to another live worktree on another branch.
            top = d.get("top") or ""
            gone = bool(top) and not os.path.isdir(top)
            home = str(Path(d["repo"]).parent) if gone else top
            moved = here is None or os.path.normcase(home) != here
            if origin != session_id and (now - seen < 1800 or moved):
                if moved and now - seen >= 1800 and now - d["created"] >= STRANDED and not d.get("stranded"):
                    # Held back a day by its worktree alone: record that once (no review text), never silently.
                    d["stranded"] = now
                    atomic(path, encoded(d))
                    event("stranded", d["key"], call_id=d["call_id"])
                continue
            where = " on %s" % d["branch"] if d.get("branch") else ""
            lines.append("Codex reviewed %s%s (call %s, automatic%s): read %s, check each point against the files, "
                         "fix what holds, then python ~/.claude/codex-ask.py --outcome %s changed|nothing-new."
                         % (d["label"], where, d["call_id"], ", advisory" if d["advisory"] else "", d["answer"],
                            d["call_id"]))
            d["shown"].append(session_id)
            d["unanswered"] = len(d["shown"]) >= 3
            atomic(path, encoded(d))
            event("delivered", d["key"], call_id=d["call_id"], session=session_id)
            if d["unanswered"]:
                event("unanswered", d["key"], call_id=d["call_id"])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("worker").add_argument("--once", action="store_true")
    sub.add_parser("status")
    delivery = sub.add_parser("deliver")
    delivery.add_argument("--session", required=True)
    delivery.add_argument("--cwd", default=".")
    add = sub.add_parser("submit")
    add.add_argument("--top", default=".")
    add.add_argument("--session", required=True)
    which = add.add_mutually_exclusive_group(required=True)
    which.add_argument("--sha")
    which.add_argument("--plan-file", type=Path)
    add.add_argument("--branch")
    add.add_argument("--plan-key")
    add.add_argument("--advisory", action="store_true")
    a = parser.parse_args()
    if a.command == "worker":
        worker(a.once)
    elif a.command == "deliver":
        value = deliver(a.session, a.cwd)
        if value:
            print(value)
    elif a.command == "status":
        with state():
            print(json.dumps([read(p) for p in sorted((root() / "claims").glob("*.json"))]))
    elif a.sha:
        if a.branch is None:
            parser.error("--sha needs the event's --branch")
        print(submit(commit_target(a.top, a.sha, a.branch, a.session)))
    else:
        text = a.plan_file.read_bytes().decode("utf-8")
        plan_key = a.plan_key or ("exitplan:" + a.session if a.advisory else
                                  a.plan_file.resolve().relative_to(Path(a.top).resolve()).as_posix())
        print(submit(plan_target(a.top, plan_key, text, a.session, a.advisory), text))


if __name__ == "__main__":
    main()
