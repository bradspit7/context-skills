#!/usr/bin/env python
"""codex-mcp-guard.py -- PreToolUse guard on the Codex MCP tools (G#852; the delegation design,
as amended while it was built).

codex-ask.py is the ONE way a Claude session starts Codex: it holds the user's rules
(2026-10-19: agents stop at 85% weekly Codex usage, the last 15% being the user's; no
opinion from a model or effort below the allow-list), takes Codex's own account reading inside a
one-call lock, and logs every call. The MCP route can do none of that -- it cannot take the
lock, a successful call leaves no record, and a codex-reply continues a thread whose cwd,
model and sandbox it cannot see -- so this guard DENIES every Codex MCP tool call and points
at codex-ask.py (Codex review and second opinion, 2026-10-19; the plan's first version allowed
a checked MCP call). The user's own Codex use (the Codex app or CLI) never passes through
here.

MATCHER is an anchored RegExp (the harness treats any matcher with characters outside
[A-Za-z0-9_|, -] as an unanchored RegExp, measured on Claude Code 2.1.293), so the guard also
covers a Codex server registered under another name. decide() applies the same pattern, so
a payload for any other tool is allowed. Fail CLOSED: unreadable stdin denies. A deny is one
metadata-only rule event via hooklib (never the prompt). ASCII-only.
"""
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "codex-mcp-guard"
CARD = "codex-mcp-route"
MATCHER = r"^mcp__[A-Za-z0-9_-]*codex[A-Za-z0-9_-]*__codex(-reply)?$"
TOOL_RE = re.compile(MATCHER)
MESSAGE = ("Claude sessions start Codex only through codex-ask.py, which holds the user's 85% "
           "agent cap, the model floor and the one-call lock and logs the call; the Codex MCP tools "
           "cannot. Run: python ~/.claude/codex-ask.py --kind <second-opinion|root-cause|"
           "review-deep|review|ui> --cwd <dir> --prompt-file <file> (in the background; "
           "--status shows the budget).")


def decide(payload):
    """None to allow, else the deny message."""
    tool = payload.get("tool_name")
    if isinstance(tool, str) and TOOL_RE.match(tool):
        return MESSAGE
    return None


def log_deny(payload):
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
    except Exception:  # noqa: BLE001 -- a half-run install must not cost the deny
        return

    def text(key):
        v = payload.get(key)
        return v if isinstance(v, str) else ""
    hooklib.rule_event(text("session_id"), text("cwd"), HOOK, CARD, "deny",
                       text("tool_use_id") or None)


def main():
    payload = None
    try:
        raw = sys.stdin.buffer.read()
        payload = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
        if not isinstance(payload, dict):
            raise ValueError("the hook payload is not an object")
        message = decide(payload)
    except Exception as exc:  # noqa: BLE001 -- fail CLOSED, see docstring
        message = "codex-mcp-guard could not read this call (%s), so it is blocked. %s" % (
            type(exc).__name__, MESSAGE)
    if message is None:
        return 0
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": message,
    }}) + "\n")
    sys.stdout.flush()
    try:
        if isinstance(payload, dict):
            log_deny(payload)
    except Exception:  # noqa: BLE001 -- the deny is already written
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
