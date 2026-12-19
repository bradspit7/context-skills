#!/usr/bin/env python
"""Name files an inline Python write may have truncated before a traceback."""
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

TRACEBACK = "Traceback (most recent call last)"
MESSAGE = (
    "Python crashed. It opens {} for writing before computing what to write. "
    "Check size first. The file may be empty or cut short. If damaged, "
    "`git show HEAD:<file>` shows the committed copy and `git checkout -- <file>` restores it. "
    "Leave intact files alone. Checkout discards uncommitted edits."
)


def hint(raw):
    import json

    payload = json.loads(raw)
    event = payload.get("hook_event_name")
    tool = payload.get("tool_name")
    if tool not in ("Bash", "PowerShell"):
        return
    if event == "PostToolUseFailure":
        strings = (payload.get("error"),)
    elif event == "PostToolUse":
        response = payload.get("tool_response")
        strings = response.values() if isinstance(response, dict) else (response,)
    else:
        return
    if not any(isinstance(s, str) and TRACEBACK in s for s in strings):
        return

    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str) or not command.strip():
        return

    import guard_cards
    import hooklib

    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""
    ctx = guard_cards.Ctx(tool, command, cwd=cwd,
                          background=tool_input.get("run_in_background") is True,
                          session_id=payload.get("session_id"),
                          host_session_id=os.environ.get("CLAUDE_CODE_HOST_SESSION_ID"),
                          agent_id=payload.get("agent_id"),
                          transcript_path=payload.get("transcript_path"),
                          tool_use_id=payload.get("tool_use_id"))
    names = []
    for _form, expr in guard_cards.open_write_matches(ctx):
        if expr and expr not in names:
            names.append(expr)
            if len(names) == 3:
                break
    if not names:
        return

    # Escape control characters and keep the recovery steps even for long expressions.
    limit = 80
    shown = []
    for expr in names:
        name = "".join(c if " " <= c <= "~" else ascii(c)[1:-1] for c in expr[-limit:])
        if len(expr) > limit or len(name) > limit:
            name = "..." + name[-(limit - 3):]
        shown.append(name)
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": event, "additionalContext": MESSAGE.format(", ".join(shown)),
    }}))
    hooklib.rule_event(ctx.session_id, cwd, "open-write-crash-hint", "open-write-inline",
                       "hint", ctx.tool_use_id)


def main():
    try:
        raw = sys.stdin.buffer.read()
        if TRACEBACK.encode("ascii") not in raw:
            return 0
        hint(raw)
    except Exception:
        pass  # A malformed payload or a failed log must never block the session.
    return 0


if __name__ == "__main__":
    sys.exit(main())
