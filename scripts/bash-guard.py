#!/usr/bin/env python
"""bash-guard.py -- the U3 PreToolUse dispatcher for shell commands (matcher MATCHER below).

Runs every card in guard_cards.CARDS over the command and answers Claude Code once:
  - any deny  -> {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                  "permissionDecision": "deny", "permissionDecisionReason": <first deny>}}
                 (exit 0; the first deny in registry order wins)
  - a rewrite -> updatedInput (the command rewritten) + additionalContext naming it
  - warns     -> additionalContext, the messages joined by a newline
  - logs only -> nothing on stdout
Every verdict is also one metadata-only line in ~/.claude/run/rule-events/<session>.jsonl
(time, host, project, hook, card, action, tool_use_id -- never the command).

It takes over central-git-guard.py's settings slot: the central checkout's git rule is the
`git-central` card, and CU_GUARD_ALLOW=1 still overrides it (allowed, printed on stderr,
logged as `override`). It lets no Codex run through: the codex-direct card has no override.

The app's terminal tool (guard_cards.TERMINAL_TOOLS) is judged by guard_cards.TERMINAL_CARDS
alone: the owner-grants card, over every text in its input.

A helper's (subagent's) call carries agent_id; it, transcript_path and tool_use_id reach the
cards through Ctx, so idle-wait can read the helper's own transcript.

Fail direction: OPEN. A card that raises is logged as `card-error` and the other cards
still run; any other error, and a missing guard_cards.py / hooklib.py, exits 0 with
nothing on stdout. A guard bug must never wedge every shell call estate-wide.

Test knobs, honoured only with BASH_GUARD_TEST=1: BASH_GUARD_TEST_RAISE=<card_id> makes
that card raise; BASH_GUARD_TEST_MODES=card:mode,... overrides modes.
ASCII-only (project hook rule).
"""
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "bash-guard"
# settings.example.json wires exactly this; the central tooling repo's test pins it to
# guard_cards.SHELL_TOOLS + TERMINAL_TOOLS and to the bootstrap script's wiring.
MATCHER = "Bash|PowerShell|mcp__terminal__run_in_terminal"

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import guard_cards
except Exception as _exc:  # noqa: BLE001 -- any import failure must fail open
    print("bash-guard: guard_cards.py / hooklib.py could not be imported (%s) -- failing "
          "OPEN, nothing checked; re-run the installer to install them"
          % type(_exc).__name__, file=sys.stderr)
    sys.exit(0)


def main():
    try:
        payload = guard_cards.read_payload(sys.stdin.buffer)
        if payload is None:
            return 0
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict):
            return 0
        if payload.get("tool_name") in guard_cards.TERMINAL_TOOLS:
            raise_card, modes = guard_cards.test_knobs("BASH_GUARD")
            verdicts = guard_cards.evaluate_terminal(
                tool_input, payload.get("cwd") if isinstance(payload.get("cwd"), str) else "",
                modes=modes, raise_card=raise_card)
            guard_cards.log_verdicts(payload, HOOK, verdicts)
            out = guard_cards.reply(verdicts, tool_input)
            if out is not None:
                sys.stdout.write(json.dumps(out) + "\n")
            return 0
        if payload.get("tool_name") not in guard_cards.SHELL_TOOLS:
            return 0
        command = tool_input.get("command")
        if not isinstance(command, str) or not command.strip():
            return 0
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""
        ctx = guard_cards.Ctx(payload["tool_name"], command, cwd=cwd,
                              background=tool_input.get("run_in_background") is True,
                              session_id=payload.get("session_id"),
                              host_session_id=os.environ.get("CLAUDE_CODE_HOST_SESSION_ID"),
                              agent_id=payload.get("agent_id"),
                              transcript_path=payload.get("transcript_path"),
                              tool_use_id=payload.get("tool_use_id"))
        raise_card, modes = guard_cards.test_knobs("BASH_GUARD")
        verdicts = guard_cards.evaluate(ctx, modes=modes, raise_card=raise_card)
        guard_cards.log_verdicts(payload, HOOK, verdicts)
        for v in verdicts:
            if v.action == "override":
                print(v.message, file=sys.stderr)
        out = guard_cards.reply(verdicts, tool_input)
        if out is not None:
            sys.stdout.write(json.dumps(out) + "\n")
        return 0
    except Exception:  # noqa: BLE001 -- fail OPEN, see docstring
        return 0


if __name__ == "__main__":
    sys.exit(main())
