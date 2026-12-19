#!/usr/bin/env python
"""central-git-guard.py -- PreToolUse guard for the shared central checkout (G#182).

The central checkout is the one repo many sessions work in at once (the central tooling repo).
Its path comes from $CLAUDE_CENTRAL_REPO (default ~/projects/central-repo); see
hooklib.central_repo_path().

A thin wrapper: the rule itself lives once, in hooklib.central_git_verdict(), which the U3
dispatcher bash-guard.py also runs as its `git-central` card. tests/test-central-git-guard.py
runs one case list against both entry points so they cannot drift apart. bash-guard.py
takes this script's settings slot; this one stays installed for its exit-code contract.

Blocked, for a git call whose repository resolves to the central checkout (`-C`,
`--git-dir`, `--work-tree` and a `cd <path> &&` earlier in the command are resolved first,
so a scratch repo reached from the central root is not judged as central):
  (a) `git commit` without a ` -- <pathspec>` -- the G#95 index-sweep class: a
      bare commit ships whatever a sibling session staged between your `add`
      and your `commit`. Write `git commit -m "msg" -- <paths>`, or file via
      file-inbox.py (G#181).
  (b) `git switch` (any form) and branch-`git checkout` (no ` -- `) -- the
      tree-yank class: a switch pulls the working tree out from under every
      other live session. Use `git worktree add ../cu-<topic> <branch>` (G#183).

Sanctioned override (LOUD, never silent): the token CU_GUARD_ALLOW=1 anywhere in the
command. The allow is printed so the transcript records it. The deny reasons never name
the token (spec U3: a deny text must not teach its own bypass).

Fail direction: this guard protects DISCIPLINE, not secrets -- an unexpected
error fails OPEN (exit 0) so a guard bug can never brick git estate-wide. The
observable cost of a wrongly-open guard is a visible git accident; the cost of
a wrongly-closed one is every session wedged (fail toward the observable side).

Blocking contract: exit 2 + reason on stderr (Claude Code PreToolUse
convention). Exit 0 = allow. Hook-load timing is HARNESS-VERSION-DEPENDENT:
G#110 recorded settings.json hooks loading at session START, but this guard
measurably fired MID-SESSION in the very session that wired it (2026-08-08,
desktop-app harness) -- never assume the installing session is exempt.
"""
import json
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# The rule lives in hooklib.py beside this file. A module-level ImportError would escape
# main()'s try and exit 1 -- neither the allow (0) nor the block (2) contract -- so a
# missing or broken library fails OPEN here, LOUDLY, like every other guard bug.
try:
    from hooklib import central_git_verdict
except Exception as _exc:  # noqa: BLE001 -- any import failure must fail open
    print("central-git-guard: shared parser hooklib.py could not be imported (%s) -- failing "
          "OPEN, nothing checked; re-run the installer to install it"
          % type(_exc).__name__, file=sys.stderr)
    sys.exit(0)


def main():
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
        payload = json.loads(raw.lstrip("\ufeff"))
        tool_input = payload.get("tool_input") or {}
        command = tool_input.get("command") or ""
        cwd = payload.get("cwd") or ""
        tool = payload.get("tool_name") or ""
        if not command:
            return 0
        allow, reason, _override = central_git_verdict(command, cwd, tool)
    except Exception:
        return 0  # fail OPEN: a guard bug must never brick git (see docstring)
    if allow:
        if reason:
            print(reason, file=sys.stderr)
        return 0
    print(reason, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
