#!/usr/bin/env python3
"""PreToolUse guard: mechanically redirect superseded superpowers skills
to their personal replacements (see global CLAUDE.md precedence table),
and deny AskUserQuestion outright (user dislikes the choice-button UI,
confirmed 2026-05-15; violations recurred in 3+ projects per the
2026-06-10 transcript-mining campaign).

Matcher: Skill|AskUserQuestion. Fails open on any error — this guard
must never block legitimate tool use.
"""
import json
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REDIRECTS = {
    "superpowers:brainstorming": "brainstorm",
    "superpowers:writing-plans": "write-plan",
    "superpowers:executing-plans": "execute-plan",
    "superpowers:subagent-driven-development": "orchestrate",
    "superpowers:dispatching-parallel-agents": "orchestrate",
}


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return  # fail open
    if payload.get("tool_name") == "AskUserQuestion":
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": (
                    "AskUserQuestion is banned (global CLAUDE.md: user "
                    "dislikes the multi-choice button UI). Ask in plain "
                    "prose with a single recommendation instead."
                ),
            }
        }))
        return
    if payload.get("tool_name") != "Skill":
        return
    requested = (payload.get("tool_input") or {}).get("skill", "")
    replacement = REDIRECTS.get(requested)
    if not replacement:
        return  # not a superseded skill — allow
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"'{requested}' is superseded by the personal skill "
                f"'{replacement}' (global CLAUDE.md precedence table). "
                f"Invoke the Skill tool again with skill='{replacement}'."
            ),
        }
    }))


if __name__ == "__main__":
    main()
