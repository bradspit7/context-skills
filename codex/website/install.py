#!/usr/bin/env python
"""Check website Codex continuity. --apply backs up and installs only known local adapters."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
HERE = Path(__file__).resolve().parent
# The website checkouts, each one's project skills and its hook set, and each skill's one-line description, come
# from the site list (sites.json beside this file, or --sites / WEBSITE_SITES_FILE; sites.example.json shows the
# shape). load_sites() fills these before anything else runs.
SKILLS = {}
HOOK_SETS = {}
DESCRIPTIONS = {}
# "edit": the file-edit guard and the guard self-test check. "standard": also the build-script guard, the YAML
# front-matter lint, the uncommitted-state check and the date-bomb check. "full": also the HTML compliance lint and
# the cache-bump check. A site with no skills gets an instruction pointer only, whatever its hook set says.
HOOK_SET_NAMES = ("edit", "standard", "full")


def load_sites(path):
    """Fill SKILLS, HOOK_SETS and DESCRIPTIONS from the site list at `path`. ValueError names what is wrong."""
    if not Path(path).is_file():
        raise ValueError(f"no site list at {path}. Copy sites.example.json to sites.json and list your website checkouts")
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    sites = data.get("sites") if isinstance(data, dict) else None
    descriptions = data.get("descriptions", {}) if isinstance(data, dict) else None
    if not isinstance(sites, dict) or not sites or not isinstance(descriptions, dict):
        raise ValueError(f'{path}: expected {{"sites": {{<checkout folder>: {{"skills": [...], "hooks": ...}}}}, '
                         f'"descriptions": {{<skill>: <one line>}}}}')
    for site, entry in sites.items():
        skills = entry.get("skills", []) if isinstance(entry, dict) else None
        hooks = entry.get("hooks", "edit") if isinstance(entry, dict) else None
        if not isinstance(skills, list) or not all(isinstance(s, str) and s for s in skills):
            raise ValueError(f"{path}: {site}.skills must be a list of skill names")
        if hooks not in HOOK_SET_NAMES:
            raise ValueError(f"{path}: {site}.hooks must be one of {', '.join(HOOK_SET_NAMES)}")
        missing = [s for s in skills if not isinstance(descriptions.get(s), str) or not descriptions[s].strip()]
        if missing:
            raise ValueError(f"{path}: no description for skill(s) {', '.join(missing)}")
        SKILLS[site] = list(skills)
        HOOK_SETS[site] = hooks
    DESCRIPTIONS.update(descriptions)


POINTER = """# Website project instructions for Codex

Read [CLAUDE.md](CLAUDE.md) in full before working, then [HANDOFF.md](HANDOFF.md)
and the project context in the order specified there. Apply the current project
rules, including its review requirements and publication boundaries. Resolve
project paths in this checkout. Keep shared instructions in CLAUDE.md.
"""
SHELL = "Bash|PowerShell|shell|shell_command|exec_command"
EDIT = "apply_patch|Edit|Write|MultiEdit|" + SHELL
HOOK = ".codex/hooks/website-hook.py"
RECORD = ".codex/hooks/website-files.json"


def wrapper(site, name):
    return f"""---
name: {name}
description: "{site} — {DESCRIPTIONS[name]}"
---

# {name} in Codex

Read the checkout's CLAUDE.md and then the complete project procedure in
[.claude/skills/{name}/SKILL.md](../../../.claude/skills/{name}/SKILL.md).
Follow the current procedure, including its gates, exceptions and evidence
requirements. Resolve skill-relative helpers in that source directory.
Resolve repo-relative commands from the project root.

Use the Codex shell and available browser or connector tools for equivalent
operations. For a named project reviewer, use the current .claude/agents/
definition as the brief for an independent Codex reviewer. Preserve review
independence and report unavailable checks. A missing tool never counts as
a pass. Preserve owner decisions, approval boundaries and delivery restrictions.
"""


def hook_config(root):
    site = root.name
    actual = json.loads((root / ".claude/settings.json").read_text(encoding="utf-8-sig")).get("hooks", {})
    events = {}
    scripts = []
    if not SKILLS[site]:
        if actual:
            raise ValueError(f"{site} now has project hooks. Review the new hooks.")
        return None, scripts
    plan = {"PreToolUse": [(EDIT, ["file-edit-guard.py"])],
            "Stop": [("", ["guard-selftest-check.py"])]}
    if HOOK_SETS[site] != "edit":
        plan["PreToolUse"].insert(0, (SHELL, ["build-script-guard.py"]))
        plan["PostToolUse"] = [(EDIT, ["yaml-frontmatter-lint.py"])]
        plan["Stop"][0][1][:0] = ["state-check", "date-bomb-check.py"]
    if HOOK_SETS[site] == "full":
        plan["PostToolUse"][0][1].insert(0, "html-compliance-lint.py")
        plan["Stop"][0][1].insert(1, "cache-bump-check.sh")
    if set(actual) != set(plan):
        raise ValueError(f"{site} hook event drift")
    exe = Path(sys.executable).as_posix()
    if not re.fullmatch(r"[\w.:/+-]+", exe):
        if Path(shutil.which("python") or "missing").resolve() != Path(sys.executable).resolve():
            raise ValueError("no shell-independent Python launcher for this interpreter")
        exe = "python"
    path = (root / HOOK).as_posix()
    if any(c in path for c in '"\n\r$%!\x60'):
        raise ValueError("unsupported shell character in website path")
    for event, groups in plan.items():
        events[event] = []
        existing = [h["command"] for group in actual[event] for h in group["hooks"]]
        for matcher, roles in groups:
            hooks = []
            for role in roles:
                fragment = "git status --porcelain" if role == "state-check" else ".claude/hooks/" + role
                if not existing or fragment not in existing.pop(0):
                    raise ValueError(f"{site} {event} changed. Review {role}.")
                if role != "state-check":
                    scripts.append(fragment)
                hooks.append({"type": "command", "command": f'{exe} -I -B -X utf8 "{path}" {role}',
                              "timeout": 600 if role == "guard-selftest-check.py" else 120})
            events[event].append({"matcher": f"^({matcher})$" if matcher else "", "hooks": hooks})
        if existing:
            raise ValueError(f"{site} unmapped {event} commands")
    return encode({"hooks": events}), scripts


def encode(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    return subprocess.run(["git", *args], cwd=root, env=env, capture_output=True, check=True,
                          encoding="utf-8", errors="replace", timeout=30).stdout.strip()


def expected(root):
    site = root.name
    if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError(f"not the expected repository root {root}")
    tracked = set(git(root, "ls-files", "--", "CLAUDE.md", "AGENTS.md", ".claude", ".agents", ".codex").splitlines())
    spec, scripts = hook_config(root)
    sources = ["CLAUDE.md", ".claude/settings.json", *scripts]
    found = {f.parent.name for f in root.glob(".claude/skills/*/SKILL.md")}
    if found != set(SKILLS[site]):
        raise ValueError(f"{site} project skill inventory changed. Review the Codex wrappers.")
    files = {}
    for name in SKILLS[site]:
        sources.append(f".claude/skills/{name}/SKILL.md")
        files[f".agents/skills/{name}/SKILL.md"] = wrapper(site, name).encode()
    if "AGENTS.md" in tracked:
        if "[CLAUDE.md](CLAUDE.md)" not in (root / "AGENTS.md").read_text(encoding="utf-8-sig"):
            raise ValueError(f"review tracked AGENTS.md in {site}")
    else:
        files["AGENTS.md"] = POINTER.encode()
    if spec:
        files[HOOK] = (HERE / "website-hook.py").read_bytes().replace(b"\r\n", b"\n")
        files[".codex/hooks.json"] = spec
    for source in sources:
        path = root / source
        if source not in tracked or not path.is_file() or path.resolve() != path:
            raise ValueError(f"missing, untracked or redirected project source {path}")
    if files and spec:
        files[RECORD] = encode({k: digest(v) for k, v in files.items()})
    conflict = set(files) & tracked
    if conflict:
        raise ValueError(f"{site} would overwrite tracked files {sorted(conflict)}")
    return files


def get(path):
    if path.is_symlink() or path.resolve() != path:
        raise ValueError(f"refusing redirected target {path}")
    return path.read_bytes() if path.exists() else None


def plan(projects):
    known = json.loads((HERE / "legacy.json").read_text(encoding="utf-8"))
    changes = {}
    for site in SKILLS:
        root = projects / site
        if not root.is_dir() or root.resolve() != root:
            raise ValueError(f"missing or redirected checkout {root}")
        targets = expected(root)
        saved = get(root / RECORD) if RECORD in targets else None
        manifest = json.loads(saved) if saved else {}
        for rel, new in targets.items():
            path = root / rel
            old = get(path)
            if old == new:
                continue
            if old is not None and rel != RECORD:
                approved = manifest.get(rel, known.get(f"{site}/{rel}"))
                if digest(old) != approved:
                    raise ValueError(f"unrecognized local changes. Preserving {path}")
            changes[path] = (old, new)
    return changes


def replace(path, old, new):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(new)
    try:
        if get(path) != old:
            raise ValueError(f"concurrent change to {path}")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--projects-root", type=Path,
                        default=Path(os.environ.get("WEBSITE_PROJECTS_ROOT") or Path.home() / "projects"),
                        help="the folder holding every website checkout (default: WEBSITE_PROJECTS_ROOT, else ~/projects)")
    parser.add_argument("--sites", type=Path, default=Path(os.environ.get("WEBSITE_SITES_FILE") or HERE / "sites.json"),
                        help="the site list (default: WEBSITE_SITES_FILE, else sites.json beside this file)")
    parser.add_argument("--apply", action="store_true")
    options = parser.parse_args()
    load_sites(options.sites)
    projects = options.projects_root.resolve()
    changes = plan(projects)
    if not changes:
        print(f"Website adapters current for {len(SKILLS)} checkout(s): instruction pointers, skill wrappers and "
              "policy commands.")
        return 0
    for path in changes:
        print("DRIFT", path)
    if not options.apply:
        return 1
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = (Path.home() / ".codex/backups/continuity-website" / stamp).resolve()
    if backup.is_relative_to(projects):
        raise ValueError("backup path must be outside project roots")
    backup.mkdir(parents=True)
    print("Backing up changed files under", backup)
    for path, (old, _) in changes.items():
        if old is not None:
            copy = backup / path.relative_to(projects)
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(old)
            if copy.read_bytes() != old:
                raise ValueError(f"backup verification failed for {path}")
    (backup / "created.json").write_bytes(encode([p.relative_to(projects).as_posix()
                                                 for p, (old, _) in changes.items() if old is None]))
    for path, (old, new) in changes.items():
        replace(path, old, new)
    if plan(projects):
        raise ValueError("post-install verification failed")
    print(f"Verified {len(changes)} local files. Review changed hooks in Codex before relying on automatic dispatch.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        print(f"Website setup incomplete. {exc}", file=sys.stderr)
        sys.exit(2)
