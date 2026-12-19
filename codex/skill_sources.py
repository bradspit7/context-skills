"""Validate skill ownership before install. No file copying or text generation."""
import argparse
import json
from pathlib import Path
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).resolve().parent
# The repo root: the Claude skills (skills/), commands (commands/) and the bundles' commands
# (recall-layer/commands/, project-scans/commands/) that the Codex adapters in codex/skills/ map to.
SHARED = BASE.parent
BUNDLES = ("recall-layer", "project-scans")
FRONT = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)", re.M | re.S)


def unique_keys(pairs):
    """Never silently discard an earlier ownership entry from the JSON."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate source map key: {key}")
        result[key] = value
    return result


def valid_header(name, text):
    """The managed variants use single-line name and description fields."""
    match = FRONT.match(text)
    if not match:
        return False
    fields = {}
    for key, value in re.findall(r"^(name|description):[ \t]*(.*)$", match[1], re.M):
        if key in fields:
            return False
        value = value.strip()
        if value.startswith('"'):
            try:
                value = json.loads(value)
            except ValueError:
                return False
        elif value.startswith("'"):
            if not value.endswith("'"):
                return False
            value = value[1:-1].replace("''", "'")
        elif value.startswith("#") or value in ("|", ">", "null", "~"):
            return False
        fields[key] = value.strip()
    return fields.get("name") == name and bool(fields.get("description"))


def blind_copy(original, body):
    # Ignore front matter and whitespace. Wrapping a migrated command in a
    # new header and preamble still leaves the entire stale procedure inside.
    source = original.casefold()
    target = " ".join(body.casefold().split())
    for candidate in (source, source.replace("claude", "codex")):
        normalized = " ".join(candidate.split())
        if normalized and (normalized == target or ("\n" in candidate and normalized in target)):
            return True
    return False


def check(live):
    table = json.loads((BASE / "skill-sources.json").read_text(encoding="utf-8"),
                       object_pairs_hook=unique_keys)
    if not isinstance(table, dict) or set(table) != {"adapted", "native", "external"}:
        raise ValueError("unsupported source map, only adapted, native and external allowed")
    adapted, native, external = table["adapted"], table["native"], table["external"]
    if not isinstance(adapted, dict) or not isinstance(native, list) or not isinstance(external, dict):
        raise ValueError("expected adapted and external maps and a native list")
    if len(set(adapted.values())) != len(adapted):
        raise ValueError("duplicate shared procedure assignment")
    names = [*adapted, *native, *external]
    if len(set(names)) != len(names) or any(not re.fullmatch("[a-z0-9-]+", name) for name in names):
        raise ValueError("duplicate or unsafe skill name")
    expected = set(adapted) | set(native)
    errors = []
    for folder in (BASE / "skills").glob("*/"):
        if folder.name not in expected:
            errors.append(f"unmapped Codex source: {folder.name}")
    procedures = {src.relative_to(SHARED).as_posix()
                  for pattern in ("skills/*/SKILL.md", "commands/*.md",
                                  *("%s/commands/*.md" % bundle for bundle in BUNDLES))
                  for src in SHARED.glob(pattern) if src.is_file()}
    for rel in sorted(procedures.difference(adapted.values())):
        errors.append(f"shared procedure lacks a Codex mapping: {rel}")
    for name in sorted(expected):
        path = BASE / "skills" / name / "SKILL.md"
        if not path.is_file() or path.is_symlink() or path.parent.resolve() != path.parent:
            errors.append(f"missing Codex variant or unsafe path: {name}")
            continue
        text = path.read_text(encoding="utf-8-sig")
        body = FRONT.sub("", text).strip()
        if not valid_header(name, text) or not body:
            errors.append(f"invalid Codex skill header or empty body: {name}")
        if name not in adapted:
            continue
        rel = adapted[name]
        if rel not in procedures or not (SHARED / rel).resolve().is_relative_to(SHARED):
            errors.append(f"missing or unsafe shared procedure: {name}")
            continue
        original = FRONT.sub("", (SHARED / rel).read_text(encoding="utf-8-sig")).strip()
        if not original:
            errors.append(f"empty shared procedure: {rel}")
        elif blind_copy(original, body):
            errors.append(f"blind copy refused: {name}")
        # the installer puts the bundles' commands under ~/.claude/commands.
        link = ".claude/" + re.sub(r"^(?:%s)/" % "|".join(BUNDLES), "", rel)
        if not re.search(r"(?:~|\$HOME)/" + re.escape(link) + r"(?=$|[\s`'\"),]|\.(?:\s|$))", body):
            errors.append(f"missing shared procedure link: {name} must point to ~/{link}")
    local = {p.parent.name for p in live.glob("*/SKILL.md") if not p.parent.name.startswith(".")}
    print(f"Codex sources: {len(adapted)} adapted, {len(native)} native.")
    print("External skills, unmanaged: " + (", ".join(sorted(local & set(external))) or "none"))
    for name in sorted(local - set(names)):
        print("Local skill unmanaged: " + name)
    for name in sorted(set(external) - local):
        print("External skill absent: " + name)
    if errors:
        raise ValueError("\n".join(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("live", type=Path)
    try:
        check(parser.parse_args().live)
    except (OSError, ValueError, TypeError) as exc:
        sys.exit(str(exc))
