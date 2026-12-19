#!/usr/bin/env python
"""Codex stdin adapter. Install in <website>/.codex/hooks. Never execute a tool's command."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[2]
SHELL = {"bash", "powershell", "shell_command", "exec_command", "shell"}
EVENTS = {
    "file-edit-guard.py": "PreToolUse", "build-script-guard.py": "PreToolUse",
    "html-compliance-lint.py": "PostToolUse", "yaml-frontmatter-lint.py": "PostToolUse",
    "state-check": "Stop", "cache-bump-check.sh": "Stop", "date-bomb-check.py": "Stop",
    "guard-selftest-check.py": "Stop",
}
HEADER = re.compile(r"^\*\*\* (Add File|Update File|Delete File|Move to): (.+)$")


def path_for(name, cwd):
    if not isinstance(name, str) or not name.strip() or re.search(r"[\0-\x1f\x7f]", name):
        raise ValueError("invalid edit path")
    name = name.strip()
    if name.startswith(("'", '"')):
        if len(name) < 3 or name[-1] != name[0]:
            raise ValueError("invalid quoted path")
        name = name[1:-1]
    name = name.replace("\\", "/")
    if name.startswith("//?/") and re.match(r"^[a-zA-Z]:/", name[4:]):
        name = name[4:]
    if name.startswith("//"):
        raise ValueError("network/device path cannot be checked as a local website edit")
    if os.name == "nt":
        if ":" in re.sub(r"^[A-Za-z]:/", "", name):
            raise ValueError("ambiguous drive or stream path")
        name = "/".join(part if part in (".", "..") else part.rstrip(". ") for part in name.split("/"))
    # Check the named path AND the actual target of an existing link.
    return Path(os.path.abspath(cwd / name))


def patch_edits(command):
    """(name, removed text). None denotes a whole-file operation, including either rename leg."""
    lines = command.strip().replace("\r\n", "\n").split("\n")
    if lines[:1] != ["*** Begin Patch"] or lines[-1:] != ["*** End Patch"]:
        raise ValueError("expected apply_patch begin and end markers")
    paths = []
    current = None
    for line in lines[1:-1]:
        match = HEADER.fullmatch(line)
        if match:
            action, name = match.groups()
            if action == "Move to":
                if current is None or current[1] is None:
                    raise ValueError("move without update")
                current[1] = None
            current = [name, [] if action == "Update File" else None]
            paths.append(current)
        elif current is None or (line.startswith("***") and line != "*** End of File"):
            raise ValueError("unsupported patch header")
        elif line.startswith("-") and current[1] is not None:
            current[1].append(line[1:] + "\n")
    if not paths:
        raise ValueError("patch contains no file operations")
    for name, removed in paths:
        yield name, None if removed is None else "".join(removed)


# Literal writes only. Interpreters, variables and computed paths still need the Git and ship gates.
TOKEN = re.compile(r"""(?:'[^']*'|"[^"]*"|[^\s'"|;&<>])+|>>?|[|;&\n]""")
WRITES = {"set-content", "add-content", "out-file", "new-item", "remove-item",
          "move-item", "rename-item", "copy-item", "tee-object", "mv", "cp", "rm", "del", "tee"}


def shell_edits(command, cwd):
    if re.match(r"^\s*apply_patch\b", command, re.I):
        start, end = command.find("*** Begin Patch"), command.rfind("*** End Patch")
        if start < 0 or end < start:
            raise ValueError("use the native apply_patch tool for this edit")
        yield from patch_edits(command[start:end + len("*** End Patch")])
        return
    op = None
    targets = []
    directories = []
    expecting_path = False
    for token in TOKEN.findall(command):
        key = token.lower()
        if key in {"|", ";", "&", "\n"}:
            op = None
            targets = []
            expecting_path = False
        elif key in {">", ">>"}:
            op, targets = key, []
        elif op is None:
            op = key
            if op == "pop-location" and directories:
                cwd = directories.pop()
        elif op in {"cd", "set-location", "push-location"}:
            if key.startswith("-"):
                continue
            if op == "push-location":
                directories.append(cwd)
            cwd, op = path_for(token, cwd), "done"
        elif op in WRITES or op in {">", ">>"}:
            if key in {"-path", "-literalpath", "-filepath", "-destination", "-newname"}:
                expecting_path = True
                continue
            if key.startswith("-"):
                continue
            if not expecting_path and targets and op in {"set-content", "add-content", "out-file", "tee-object"}:
                continue
            expecting_path = False
            if op == "rename-item" and targets:
                token = str(path_for(targets[0], cwd).parent / token.strip("'\""))
            targets.append(token)
            # One website project explicitly allows append via >> on its minified stylesheet (public/styles.css).
            if not (op == ">>" and path_for(token, cwd) == ROOT / "public/styles.css"):
                yield str(path_for(token, cwd)), None
            if op in {">", ">>"}:
                op = "done"


def file_events(data):
    tool = data["tool_name"].lower()
    inp = data["tool_input"]
    cwd = Path(data["cwd"])
    if tool in SHELL and inp.get("workdir"):
        cwd = cwd / inp["workdir"]
    if not cwd.is_absolute():
        raise ValueError("expected absolute cwd")
    if tool in SHELL:
        edits = shell_edits(inp["command"], cwd)
    elif tool == "apply_patch" or "command" in inp:
        edits = patch_edits(inp["command"])
    elif tool in {"edit", "multiedit", "write"}:
        edits = [(inp[key], None) for key in ("file_path", "path", "notebook_path") if key in inp]
        if not edits:
            raise ValueError("missing edit target")
    else:
        raise ValueError("unsupported edit tool")
    by_path = {}
    for name, removed in edits:
        lexical = path_for(name, cwd)
        for path in dict.fromkeys([lexical, lexical.resolve()]):
            if os.name == "nt" and path.is_relative_to(ROOT):
                # One project's generated-file table uses lowercase keys, including files yet to be added.
                path = ROOT / str(path.relative_to(ROOT)).lower()
            prior = by_path.get(path, "")
            by_path[path] = None if removed is None or prior is None else prior + removed
    for path, removed in by_path.items():
        if tool in {"edit", "multiedit", "write"} and "command" not in inp:
            yield dict(data, tool_input={**inp, "file_path": str(path)})
        else:
            fields = {"file_path": str(path)}
            if removed is not None:
                fields["old_string"] = removed
            yield dict(data, tool_name="Write" if removed is None else "Edit", tool_input=fields)


def git_bash():
    if os.name == "nt":
        git = Path(shutil.which("git") or "git").resolve()
        bash = git.parents[1] / "bin/bash.exe"
        if bash.is_file():
            return str(bash)
    return shutil.which("bash") or "bash"


def call(role, event):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(CLAUDE_PROJECT_DIR=str(ROOT), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    if role == "state-check":
        args = ["git", "status", "--porcelain", "--", "HANDOFF.md", "continuation/",
                "CLAUDE.md", ".claude/settings.json", ".claude/launch.json"]
    else:
        script = ROOT / ".claude/hooks" / role
        if not script.is_file() or not script.resolve().is_relative_to(ROOT):
            raise ValueError(f"missing or external policy file {role}")
        args = [git_bash()] if role.endswith(".sh") else [sys.executable, "-B"]
        args.append(script.as_posix())
    return subprocess.run(args, cwd=ROOT, env=env, input=json.dumps(event), capture_output=True,
                          encoding="utf-8", errors="replace")


def save_notice(role, session, text):
    # One latest expanded notice per role and session, outside the shared Git checkout.
    # Neither the event payload nor a user-controlled session ID belongs in a file path.
    key = hashlib.sha256(str(session).encode()).hexdigest()[:12]
    home = Path.home().resolve()
    folder = home / ".codex/website-checks" / ROOT.name
    if folder.resolve() != folder:
        raise OSError("redirected notice directory")
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{Path(role).stem}-{key}.txt"
    fd, name = tempfile.mkstemp(dir=folder)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write((text + "\n").encode("utf-8"))
        os.replace(temp, dest)
    finally:
        temp.unlink(missing_ok=True)
    return "~/" + dest.relative_to(home).as_posix()


CHECKED_ROOT = re.compile(
    r"\[guard-selftest-check\] (?:"
    r"checked [^\n]+ \([^\n]+ @ [0-9a-f]{8,}\), from the session's cwd in the hook input|"
    r"judging [^\n]+ \(the main checkout\), chosen from the Stop payload's cwd \([^\n]+\))")
INCOMPLETE = "NOT ENFORCED this Stop, no verdict either way: "


def guard_summary(message):
    # Count the authoritative list only. The hook can also quote some of it in
    # its own proof warning, and a skip reason can itself contain semicolons.
    entries = message.partition(INCOMPLETE)[2].split(" | ", 1)[0]
    budget = len(re.findall(r"\d+s of the hook's \d+s budget left, under its own \d+s limit", entries))
    separate = entries.count("it declares STOP_BATTERY_SKIP (")
    other = entries.count("(by hand: python ") - budget - separate
    parts = []
    if budget:
        parts.append(f"{budget} deferred for time")
    if separate:
        parts.append(f"{separate} separate run" + ("s" if separate != 1 else "") + " required")
    if other > 0:
        parts.append(f"{other} without a verdict")
    for label in ("STRANDED", "COULD NOT VERIFY", "CONCURRENT EDIT", "THIS HOOK'S OWN PROOF DID NOT RUN",
                  "NOT STARTED", "COULD NOT CHECK", "COULD NOT RUN", "TIMED OUT", "NOT PROVEN",
                  "NO VERDICT", "NOT RUN (index)", "NOT RUN (strand)", "NOT RUN (lock)", "DEFERRED to /ship-check",
                  "WRITE TRACE OFF", "COULD NOT RECORD", "SPLIT UNRELIABLE", "HEAD's version still owes a verdict"):
        if label in message:
            parts.append(label)
    if parts:
        return "Guard checks incomplete. " + ", ".join(parts) + "."
    return "Review guard output. " + " ".join(message.split())[:120] + "…"


def stop_notice(role, data, message, result):
    """Change only the presentation of a successful Stop. Blocking output stays intact."""
    if role == "state-check" and result.stdout.strip() and not result.stderr.strip():
        entries = result.stdout.splitlines()
        new = sum(line.startswith("?? ") for line in entries)
        counts = [f"{n} {label}" for n, label in ((len(entries) - new, "changed"), (new, "untracked")) if n]
        return f"Uncommitted project state ({', '.join(counts)}). Review git status at handoff."
    if role == "guard-selftest-check.py":
        if not result.stdout.strip() and CHECKED_ROOT.fullmatch(message):
            return ""
        if "WRITE TRACE OFF" in result.stderr and "WRITE TRACE OFF" not in message:
            message += " | WRITE TRACE OFF"
    if len(message) <= 280 and len(message.splitlines()) <= 4:
        return message
    if role == "guard-selftest-check.py":
        summary = guard_summary(message)
    elif role == "cache-bump-check.sh":
        warnings = []
        if "HTML changed" in message:
            warnings.append("HTML changed without a sw.js update")
        if "A shared asset" in message:
            warnings.append("check shared asset versions")
        if "[public-tree check]" in message:
            warnings.append("uncommitted public files")
        if "[edit-guard check]" in message:
            warnings.append("edit guard still unlocked")
        summary = "Review website changes. " + ", ".join(warnings) + "." if warnings else "Review cache warning."
    else:
        summary = " ".join(message.split())[:150] + "…"
    details = message
    if result.stderr.strip() and result.stderr.strip() not in message:
        details += "\n\n" + result.stderr.strip()
    try:
        path = save_notice(role, data.get("session_id") or "latest", details)
    except (OSError, RuntimeError, ValueError):
        return message  # Never hide details we could not save.
    return f"{summary} Details in {path}"


def main(role):
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    event = EVENTS[role]
    if data["hook_event_name"] != event:
        raise ValueError("unexpected hook event")
    if event == "Stop":
        calls = [data]  # preserve cwd, session_id and stop_hook_active
    elif role == "build-script-guard.py":
        cmd = data["tool_input"]["command"]
        if not isinstance(cmd, str) or not cmd:
            raise ValueError("missing generator command")
        calls = [data]
    else:
        calls = list(file_events(data))
    failures, notices = [], []
    for item in calls:
        result = call(role, item)
        out, err = result.stdout.strip(), result.stderr.strip()
        if role == "state-check" and out:
            out = ("Uncommitted project state. Update the context and docket if needed. "
                   "Only push on explicit instruction.\n" + out)
        if result.returncode:
            if out.startswith("{"):
                out = json.loads(out).get("systemMessage") or out
            failures.append("\n".join(filter(None, [err, out])) or f"{role} exited {result.returncode}")
        elif out.startswith("{"):
            obj = json.loads(out)
            notices.append(obj.get("systemMessage") or
                           obj.get("hookSpecificOutput", {}).get("additionalContext") or err or out)
        elif out or err:
            notices.append("\n".join(filter(None, [out, err])))
    if failures:
        print("\n".join(failures + notices), file=sys.stderr)
        return 2
    if notices:
        message = "\n".join(notices)
        if event == "Stop":
            message = stop_notice(role, data, message, result)
            if message:
                print(json.dumps({"systemMessage": message}))
        else:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": message}}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1]))
    except Exception as exc:
        print(f"[website-hook] check incomplete ({type(exc).__name__}) {exc}", file=sys.stderr)
        sys.exit(2)
