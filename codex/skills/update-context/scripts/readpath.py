"""Explain a captured session-start threshold warning without changing either limit."""
import argparse
import json
from pathlib import Path
import re
import sys

try:
    import tomllib
except ImportError:
    tomllib = None


def limit(path, loader, *sections):
    if loader is None:
        return None
    try:
        value = loader(Path(path).read_text(encoding="utf-8-sig"))
        for section in (*sections, "READPATH_KB_LIMIT"):
            value = value[section]
        if re.fullmatch(r"[0-9]{1,10}", str(value)):
            return int(value)
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("measured", type=int, help="KB in the existing THRESHOLD message")
    parser.add_argument("applied", type=int, help="KB limit in that message")
    args = parser.parse_args()
    if args.applied < 0 or args.measured <= args.applied:
        parser.error("expected a captured warning with measured KB above the applied limit")
    settings = ".claude/settings.json"
    config = ".codex/config.toml"
    project = limit(settings, json.loads, "env")
    local = limit(config, tomllib.loads if tomllib else None, "shell_environment_policy", "set")
    print(f"Measured {args.measured} KB, applied {args.applied} KB.")
    if local is None:
        print(f"{config} limit unavailable.")
    else:
        relation = "matches" if local == args.applied else "differs from"
        print(f"The applied value {relation} {config} ({local} KB).")
    if project is None:
        print(f"{settings} project limit unavailable. Keep the original warning.")
    else:
        verdict = "over project limit" if args.measured > project else "within project limit"
        print(f"{settings} declares {project} KB, {verdict}.")
        if args.applied < project:
            print("Check the stricter setting's intent. Preserve explicit overrides.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    main()
