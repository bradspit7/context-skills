#!/usr/bin/env python3
"""PostToolUse hook (Edit|Write|MultiEdit): lint YAML frontmatter in .claude/ markdown.

Mechanizes the colon trap: an unquoted `: ` inside a SKILL.md / agent .md
description either fails yaml.safe_load outright or silently turns the value
into a nested mapping -- both break skill/agent discovery. Scope: markdown
under .claude/skills/, .claude/agents/, .claude/commands/, the per-project
memory dirs .claude/projects/<proj>/memory/ (any depth; the substring check
also covers the global ~/.claude/ trees), and user-level rule files
(.claude/rules/ live, plus any mirror named in CLAUDE_RULES_MIRROR; U4), whose `paths` value must be
a string or a list of strings. Memory fact files carry the same
name/description frontmatter as skills, so the colon trap applies identically.

Frontmatter is MANDATORY for skills/agents, OPTIONAL for slash-commands (found
in the 2026-06-12 gap audit) and memory files -- a command or memory note
without a '---' block is valid, so those are linted only when a block is
present; a missing block is not an error there.

NOT checked here: frontmatter trailing whitespace (the 'metadata: ' class).
That is deliberately left to the wrap-time HYGIENE check in session-evidence.sh.
The auto-memory normalizer rewrites memory frontmatter on every write and
re-emits `metadata: ` with a trailing space, so a write-time strip would fight
it on every edit; stripping once at wrap (after all normalization churn) is the
correct, loop-free place. yaml.safe_load parses the trailing space cleanly, so
it never breaks discovery -- the checks below are about validity, not hygiene.

Exit 2 feeds stderr back to Claude so the bad frontmatter gets fixed
immediately; exit 0 otherwise. Never blocks the write (PostToolUse runs after).

FILE-ARGUMENT MODE (queued 2026-10-06):

    python yaml-frontmatter-lint.py <file.md> [<file.md> ...]

Any positional argument switches the lint to checking those files directly, and
stdin is then never read. Before this mode existed the arguments were silently
ignored: with stdin empty or closed the lint exited 0 at once (a "clean" that
read nothing, which a plan recorded as its verify), and with an open stdin it
blocked forever. One verdict line per path goes to stdout (CLEAN / FINDING /
MISSING / UNREADABLE / SKIPPED, the path, and what was checked), the finding
detail goes to stderr in the hook's own wording, then a summary line. Exit 2 if
any path has a finding, else 1 if any path could not be checked (missing,
unreadable, not a .md file, or no PyYAML on this interpreter), else 0.

An explicitly named path is the scope: a .md file outside the hook's trees is
LINTED, not skipped -- the hook's path filter exists so a PostToolUse hook does
not fire on every markdown write in every project, which does not apply to a
file someone asked about by name. Classification is by the file's ABSOLUTE
path, so a relative argument lands in the right tree. Inside the hook's trees
the hook's rules apply unchanged; outside them frontmatter is optional (linted
when a '---' block is present), except that a file named SKILL.md is held to
the skill rule wherever it lives (a skills mirror in a tooling repo and a public
skills repo are SKILL.md files outside .claude/skills/).

CLAUDE_RULES_MIRROR: optional list of folders (separated by the OS path separator)
that mirror ~/.claude/rules/ in a tooling repo, e.g. ~/projects/tooling/rules. Files
under them are linted as rule files. Unset means only ~/.claude/rules/ counts.
"""
import os
import sys


def _rules_mirrors():
    """Folders named in CLAUDE_RULES_MIRROR, normalised like the paths they are compared with."""
    raw = os.environ.get("CLAUDE_RULES_MIRROR", "")
    out = []
    for part in raw.split(os.pathsep):
        part = part.strip()
        if part:
            out.append(os.path.abspath(os.path.expanduser(part)).replace("\\", "/").rstrip("/").lower())
    return out

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

yaml = None
_YAML_CHECKED = False


def _load_yaml():
    """Import PyYAML only after scope checks confirm frontmatter must be linted."""
    global yaml, _YAML_CHECKED
    if not _YAML_CHECKED:
        _YAML_CHECKED = True
        try:
            import yaml as _yaml
        except ImportError:  # no PyYAML on this interpreter: the hook stays silent, file mode refuses
            yaml = None
        else:
            yaml = _yaml
    return yaml


def scope(low):
    """The linted trees a lower-cased, forward-slash path sits in (the hook's scope rules)."""
    in_skills = "/.claude/skills/" in low
    in_agents = "/.claude/agents/" in low
    in_commands = "/.claude/commands/" in low
    # Per-project memory: ~/.claude/projects/<proj>/memory/*.md. Optional
    # frontmatter (like commands) -- the MEMORY.md index and any plain note
    # legitimately have none; lint only when a '---' block is present.
    in_memory = "/.claude/projects/" in low and "/memory/" in low
    # U4: user-level rule files, live (~/.claude/rules/) and any mirror in CLAUDE_RULES_MIRROR.
    # Optional frontmatter (a rule without one loads unconditionally, by design); but a
    # MALFORMED block means the harness cannot read its paths: list, so the rule would
    # silently load in every session of every project.
    in_rules = "/.claude/rules/" in low or any(
        low.startswith(m + "/") for m in _rules_mirrors())
    return in_skills, in_agents, in_commands, in_memory, in_rules


def check_text(path, text, required, in_rules):
    """Lint one file's text. Returns (rc, message, note).

    rc is 2 on a finding (message is the stderr text) and 0 when clean (message is '').
    note is a short phrase saying what was found, for file mode's verdict line.
    `required`: the '---' block is mandatory (SKILL.md and agent defs).
    """
    if not text.startswith("---"):
        # Mandatory for SKILL.md and agent defs; optional for slash-commands,
        # memory files, and a skill's reference/sub-files (a reference .md
        # inside a skill dir legitimately ships no frontmatter).
        if not required:
            return 0, "", "no '---' block, and frontmatter is optional here"
        return 2, (
            "[yaml-frontmatter-lint] %s has no leading '---' frontmatter block; "
            "skills/agents need one (name + description).\n" % path
        ), "no '---' frontmatter block, and one is required here"

    parts = text.split("---", 2)
    if len(parts) < 3:
        return 2, (
            "[yaml-frontmatter-lint] %s: frontmatter never closes (missing the "
            "second '---').\n" % path
        ), "frontmatter never closes"

    try:
        fm = yaml.safe_load(parts[1])
    except yaml.YAMLError as exc:
        return 2, (
            "[yaml-frontmatter-lint] %s: frontmatter fails yaml.safe_load -- "
            "likely an unquoted ': ' in a value (the colon trap). Quote the whole "
            "value or rephrase. Parser said: %s\n" % (path, exc)
        ), "frontmatter fails yaml.safe_load"

    if not isinstance(fm, dict):
        return 2, (
            "[yaml-frontmatter-lint] %s: frontmatter parsed to %s, expected a "
            "mapping with name/description keys.\n" % (path, type(fm).__name__)
        ), "frontmatter is not a mapping"

    checked = "frontmatter parses to a mapping"
    if in_rules and "paths" in fm:
        paths = fm["paths"]
        ok = isinstance(paths, str) or (
            isinstance(paths, list) and paths and all(isinstance(x, str) for x in paths))
        if not ok:
            return 2, (
                "[yaml-frontmatter-lint] %s: 'paths' must be a glob string or a list of "
                "glob strings (got %r); a rule whose paths cannot be read loads in every "
                "session. Quote each glob.\n" % (path, paths)
            ), "'paths' is not a glob string or a list of glob strings"
        checked += "; paths is a glob string or list of glob strings"

    for key in ("name", "description"):
        if key in fm and not isinstance(fm[key], str):
            return 2, (
                "[yaml-frontmatter-lint] %s: '%s' parsed as %s, not a string -- "
                "an unquoted ': ' silently nested it (the colon trap). Quote the "
                "value.\n" % (path, key, type(fm[key]).__name__)
            ), "'%s' is not a string (the colon trap)" % key

    present = [key for key in ("name", "description") if key in fm]
    if present:
        checked += "; %s %s" % ("/".join(present),
                                "is a string" if len(present) == 1 else "are strings")
    return 0, "", checked


def hook_main():
    """The PostToolUse hook: the edited file's path arrives as a JSON payload on stdin."""
    try:
        raw_stdin = sys.stdin.buffer.read()
        if not raw_stdin or not raw_stdin.strip():
            return 0
        import json
        data = json.loads(raw_stdin.decode("utf-8", "replace"))
    except Exception:
        return 0
    if not isinstance(data, dict):
        return 0

    ti = data.get("tool_input")
    raw = (ti.get("file_path", "") if isinstance(ti, dict) else "") or ""
    if not isinstance(raw, str):
        return 0
    path = raw.replace("\\", "/")
    low = path.lower()
    if not low.endswith(".md"):
        return 0
    in_skills, in_agents, in_commands, in_memory, in_rules = scope(low)
    if not (in_skills or in_agents or in_commands or in_memory or in_rules):
        return 0
    if not os.path.exists(raw):
        return 0

    try:
        with open(raw, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError):
        return 0

    if _load_yaml() is None:  # no PyYAML on this interpreter -> stay silent
        return 0

    required = (in_skills and low.endswith("/skill.md")) or in_agents
    rc, message, _ = check_text(path, text, required, in_rules)
    if message:
        sys.stderr.write(message)
    return rc


def classify(raw):
    """File mode: (label, required, in_rules) for a named path, keyed on its ABSOLUTE path.

    Inside the hook's trees this is the hook's classification exactly. Outside them the
    file is still linted (it was named), frontmatter optional, except a SKILL.md.
    """
    low = os.path.abspath(raw).replace("\\", "/").lower()
    in_skills, in_agents, in_commands, in_memory, in_rules = scope(low)
    skill_md = low.endswith("/skill.md")
    if in_skills or in_agents or in_commands or in_memory or in_rules:
        required = (in_skills and skill_md) or in_agents
        if in_agents:
            label = "agent definition"
        elif in_skills:
            label = "skill" if skill_md else "skill sub-file"
        elif in_commands:
            label = "slash command"
        elif in_memory:
            label = "memory file"
        else:
            label = "rule file"
        return label, required, in_rules
    if skill_md:
        return "SKILL.md outside .claude/skills/", True, False
    return "outside the hook's trees", False, False


def verdict(word, path, what):
    print("%-10s %s -- %s" % (word, path, what))


def file_main(args):
    """Lint each named path directly; stdin is never read. Exit 2 / 1 / 0 (see the docstring)."""
    if _load_yaml() is None:
        sys.stderr.write(
            "[yaml-frontmatter-lint] cannot lint: PyYAML is not importable on %s, so "
            "nothing was checked (%d path(s) named). Install PyYAML or use another "
            "interpreter.\n" % (sys.executable, len(args))
        )
        return 1

    clean = findings = unchecked = 0
    for raw in args:
        path = raw.replace("\\", "/")
        if not os.path.exists(raw):
            verdict("MISSING", path, "no such file; nothing was checked")
            unchecked += 1
            continue
        if not path.lower().endswith(".md"):
            verdict("SKIPPED", path, "not a .md file; this lint reads markdown frontmatter only")
            unchecked += 1
            continue
        try:
            with open(raw, encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            verdict("UNREADABLE", path, "%s: %s; nothing was checked" % (type(exc).__name__, exc))
            unchecked += 1
            continue

        label, required, in_rules = classify(raw)
        rc, message, note = check_text(path, text, required, in_rules)
        if rc:
            findings += 1
            verdict("FINDING", path, "%s: %s (detail on stderr)" % (label, note))
            sys.stdout.flush()
            sys.stderr.write(message)
            sys.stderr.flush()
        else:
            clean += 1
            verdict("CLEAN", path, "%s: %s" % (label, note))

    print("[yaml-frontmatter-lint] %d path(s) named: %d clean, %d with findings, %d not checked"
          % (len(args), clean, findings, unchecked))
    if findings:
        return 2
    return 1 if unchecked else 0


def main():
    args = sys.argv[1:]
    if args:
        return file_main(args)
    return hook_main()


if __name__ == "__main__":
    sys.exit(main())
