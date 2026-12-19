#!/usr/bin/env python
"""Stage a content-addressed Codex guard, merge just our registration, never set trust."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

for stream in (sys.stdout, sys.stderr):
    stream.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
# The repo's flat-install scripts folder (scripts/ at the repo root, beside codex/).
SHARED = HERE.parents[1] / "scripts"
SOURCES = ("guard_cards.py", "hooklib.py", "cross-project-dispatch-guard.py",
           "agent-worktree-base-guard.py", "gsc-regexfilter-guard.py",
           "mcp-read-allowlist.json")
MATCHER = (r"^(Bash|PowerShell|apply_patch|Edit|MultiEdit|Write|spawn_agent|followup_task|"
           r"Agent|Task|Workflow|AskUserQuestion|mcp__.*)$")
LABEL = "Checking Codex continuity guards"
MANAGED = re.compile(r"""/continuity-guards/[a-f0-9]{64}/pre_tool_use\.py['"]?$""")
TRUST = ("Trust unverified. In Codex Settings > Hooks or CLI /hooks, review this user "
         "PreToolUse command and confirm it is enabled and trusted.")


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def encoded(doc):
    return (json.dumps(doc, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bundle(home, projects, config):
    files = {name: (SHARED / name).read_bytes() for name in SOURCES}
    files["pre_tool_use.py"] = (HERE / "pre_tool_use.py").read_bytes()
    # The reviewed per-install settings (guard-config.example.json): bundled and content-addressed like the code,
    # so a settings change is a new command path for review too.
    files["guard-config.json"] = config.read_bytes()
    for name, data in files.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
    manifest = {"projects": projects.as_posix(),
                "files": {name: digest(data) for name, data in files.items()}}
    files["manifest.json"] = encoded(manifest)
    version = digest(files["manifest.json"])
    return home / "continuity-guards" / version, files


def registration(folder):
    exe = Path(sys.executable).resolve().as_posix()
    script = (folder / "pre_tool_use.py").as_posix()
    if os.name == "nt":
        # No reliance on PATH or the session checkout. Keep the invocation valid in
        # cmd, PowerShell and Git Bash. A quoted executable requires shell-specific syntax.
        if not re.fullmatch(r"[\w.:/+-]+", exe) or re.search(r'["$%!\x60\r\n]', script):
            raise ValueError("unsafe command path")
        operand = script if re.fullmatch(r"[\w.:/+-]+", script) else f'"{script}"'
        command = f"{exe} -I -B {operand}"
    else:
        command = shlex.join([exe, "-I", "-B", script])
    return {"matcher": MATCHER, "hooks": [{"type": "command", "command": command,
                                          "statusMessage": LABEL, "timeout": 15}]}


def merged(original, group):
    doc = {} if original is None else json.loads(original.decode("utf-8-sig"),
                                                 object_pairs_hook=unique)
    events = doc.setdefault("hooks", {})
    entries = events.setdefault("PreToolUse", [])
    if not isinstance(entries, list):
        raise ValueError("invalid PreToolUse")
    found = False
    unchanged = False
    for index, existing in enumerate(entries):
        handlers = existing["hooks"]
        if not isinstance(handlers, list) or not all(isinstance(h, dict) for h in handlers):
            raise ValueError("invalid handler group")
        for handler in handlers:
            if not MANAGED.search(handler.get("command", "")):
                if handler.get("statusMessage") == LABEL:
                    raise ValueError("modified managed command")
                continue
            if found or len(handlers) != 1 or handler.get("statusMessage") != LABEL:
                raise ValueError("ambiguous ownership")
            found = True
            if group == existing:
                unchanged = True
                continue
            entries[index] = group
    if not found:
        entries.append(group)
    return original if unchanged else encoded(doc)


def check_bundle(folder):
    result = subprocess.run([sys.executable, "-I", "-B", folder / "pre_tool_use.py",
                             "--check-bundle"], stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=10)
    if result.returncode or result.stdout or result.stderr:
        raise ValueError("unreviewed or invalid policy")


def write_atomic(path, data, original):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        file.write(data)
    try:
        if (path.read_bytes() if path.exists() else None) != original:
            raise ValueError("hooks changed during install")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--apply", action="store_true")
    modes.add_argument("--verify", action="store_true")
    parser.add_argument("--home", type=Path, default=Path.home() / ".codex")
    parser.add_argument("--project-root", type=Path,
                        default=Path(os.environ.get("CODEX_GUARD_PROJECTS_ROOT") or Path.home() / "projects"))
    parser.add_argument("--config", type=Path, default=HERE / "guard-config.json")
    args = parser.parse_args()
    home, projects = args.home.resolve(), args.project_root.resolve()
    if not projects.is_dir():
        raise ValueError("invalid projects root")
    target = home / "hooks.json"
    folder, files = bundle(home, projects, args.config)
    if target.is_symlink() or target.resolve() != target or folder.resolve() != folder:
        raise ValueError("unexpected link")
    group = registration(folder)
    before = target.read_bytes() if target.exists() else None
    after = merged(before, group)
    exists = folder.exists()
    if exists:
        for name, data in files.items():
            path = folder / name
            if path.is_symlink() or path.read_bytes() != data:
                raise ValueError("modified version directory")
        check_bundle(folder)
    changed = before != after
    if args.apply:
        if not exists:
            folder.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
                stage = Path(tmp) / folder.name
                stage.mkdir()
                for name, data in files.items():
                    (stage / name).write_bytes(data)
                check_bundle(stage)
                stage.rename(folder)
        if changed:
            if before is not None:
                with tempfile.NamedTemporaryFile(dir=folder.parent, prefix="hooks-",
                                                 suffix=".bak", delete=False) as file:
                    file.write(before)
                print("Previous registration saved to", file.name)
            write_atomic(target, after, before)
        if target.read_bytes() != after or any(
                (folder / name).read_bytes() != data for name, data in files.items()):
            raise ValueError("post-install verification failed")
    elif not exists or changed:
        print("User PreToolUse registration or guard bundle needs installation.")
        return 1 if args.verify else 0
    print("Verified user PreToolUse registration and guard bytes at", folder)
    print(TRUST)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError,
            SyntaxError, subprocess.TimeoutExpired) as exc:
        print("Guard install failed. Check the source, user hooks and versioned bundle for "
              "missing, malformed, duplicated or changed files (" + type(exc).__name__ + ").",
              file=sys.stderr)
        sys.exit(1)
