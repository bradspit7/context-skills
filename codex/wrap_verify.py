"""Start the central repo's quick tier after a Codex wrap or reconcile it with a saved commit.

Keep the existing machine_load lock, process liveness and last-result store. No
background Git writes. Exit codes for status: 0 green, 1 red, 2 error, 3 pending.
"""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

# WRAP_VERIFY_REPO: the central tooling repo this checks (default: the checkout this file sits in, as
# codex/wrap_verify.py). WRAP_VERIFY_SCRIPTS: the folder holding machine_load.py (default: the flat install in
# ~/.claude). WRAP_VERIFY_RUNNER: the repo's own test runner at its root, a bash script that takes --test
# (default: verify.sh).
ROOT = Path(os.environ.get("WRAP_VERIFY_REPO") or Path(__file__).resolve().parents[1]).resolve()
SCRIPTS = Path(os.environ.get("WRAP_VERIFY_SCRIPTS") or Path.home() / ".claude")
RUNNER = os.environ.get("WRAP_VERIFY_RUNNER") or "verify.sh"
sys.path.insert(0, str(SCRIPTS))
import machine_load as tiers  # noqa: E402

TESTLIKE_SUFFIXES = (".py", ".sh", ".js", ".mjs", ".cjs", ".ts")


def is_test_like(rel):
    """A path the runner would collect as a suite: test-* or test_*, or *.test.*, with a script suffix.
    Images and lint engines stay out."""
    name = rel.rsplit("/", 1)[-1]
    return (name.endswith(TESTLIKE_SUFFIXES) and
            (name.startswith(("test-", "test_")) or ".test." in name))


def same_checkout(record):
    return os.path.normcase(tiers.norm_path(record.get("cwd") or record.get("project") or "")) == os.path.normcase(tiers.norm_path(ROOT))


def current(sha):
    if tiers.git_head(ROOT) != sha or tiers._git(ROOT, "status", "--porcelain", "-uno") != "":
        raise ValueError("refused to verify a moved or modified checkout")
    others = tiers._git(ROOT, "ls-files", "--others", "--exclude-standard", "-z")
    if others is None or any(is_test_like(path) for path in others.split("\0")):
        raise ValueError("cannot establish a clean test roster; check untracked suites")


def live():
    return [r for r, alive in tiers.records(tiers.tiers_dir()) if alive is True and same_checkout(r)]


def result(sha):
    rec = tiers.last_record(ROOT)
    if (rec and same_checkout(rec) and rec.get("sha") == sha
            and rec.get("mode") in ("test", "verify") and rec.get("tier") in ("quick", "full")
            and tiers.tier_verdict(rec) != tiers.INVALID):
        return rec
    return None


def status(sha):
    for job in live():
        if job.get("label") == "codex-wrap " + sha:
            print(job.get("state"), tiers.describe(job))
            return 3
    rec = result(sha)
    if not rec:
        print("OWED: no matching live run or completed result for", sha)
        return 3
    print(*tiers.gate_lines(rec, ROOT), sep="\n")
    return 0 if tiers.tier_verdict(rec) == tiers.GREEN else 1


def run(sha):
    # This step runs INSIDE the shared lock, which may have been busy at launch.
    if not os.environ.get(tiers.HELD_ENV) or not os.environ.get(tiers.SUMMARY_ENV):
        raise ValueError("missing tier lock or result channel")
    current(sha)
    bash = "C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else "bash"
    ret = subprocess.run([bash, RUNNER, "--test"], cwd=ROOT)
    current(sha)
    return ret.returncode


def start(sha):
    current(sha)
    if os.environ.get(tiers.HELD_ENV):
        raise ValueError("refused to launch a nested background tier")
    folder = tiers.tiers_dir() / "wraps"
    folder.mkdir(parents=True, exist_ok=True)
    lock = tiers._try_lock(folder / (tiers.project_key(ROOT) + ".lock"))
    if lock is None:
        raise ValueError("start in progress, check status before retrying")
    try:
        for job in live():
            label = job.get("label") or ""
            if label == "codex-wrap " + sha or re.fullmatch(
                    re.escape(RUNNER) + r" --(?:test|verify)(?: --full)?", label):
                print("already registered", tiers.describe(job))
                if label != "codex-wrap " + sha:
                    print("OWED until the running tier reports a result for", sha)
                return 0
        previous = result(sha)
        if previous and tiers.tier_verdict(previous) == tiers.GREEN:
            print("already verified", *tiers.gate_lines(previous, ROOT), sep="\n")
            return 0

        log = folder / (sha + "-" + uuid.uuid4().hex[:10] + ".log")
        py = [sys.executable, "-I", "-B"]
        args = py + [str(SCRIPTS / "machine_load.py"), "tier-run", "--label", "codex-wrap " + sha,
                     "--log", str(log), "--cwd", str(ROOT), "--expected-sha", sha,
                     "--"] + py + [str(Path(__file__).resolve()), "_run", sha]
        flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
                 if os.name == "nt" else 0)
        with log.open("xb") as output:
            child = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=output,
                                     stderr=subprocess.STDOUT, env=tiers._git_env(),
                                     creationflags=flags, start_new_session=os.name != "nt")
        # A successful spawn alone is not evidence of a queued test.
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            if any(r.get("pid") == child.pid and r.get("log") == str(log) for r in live()):
                print("started", sha, "pid", child.pid, "log", log)
                return 0
            if child.poll() is not None:
                rec = result(sha)
                if rec and rec.get("pid") == child.pid and rec != previous:
                    return status(sha)
                break
            time.sleep(0.05)
        raise ValueError(f"registration unconfirmed, leave verification open and check {log}")
    finally:
        tiers._unlock(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "status", "_run"])
    parser.add_argument("commit", help="full saved commit ID")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", args.commit):
        parser.error("use the full commit ID")
    if Path.cwd().resolve() != ROOT or not (ROOT / RUNNER).is_file():
        parser.error("run from the central repo root")
    try:
        return {"start": start, "status": status, "_run": run}[args.action](args.commit)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print("Wrap verification incomplete:", exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
