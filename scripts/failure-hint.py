#!/usr/bin/env python
"""failure-hint.py -- PostToolUseFailure hook for known infrastructure failures (B65 / NEW-H1).

Advisory only: PostToolUseFailure runs after a tool that started executing threw an error or
returned an MCP error result; it does not fire on schema rejections or permission denials.
When the error matches a known, documented infrastructure fault, emit one concise recovery
line via PostToolUseFailure additionalContext so the session stops retrying blindly.

Deliberate failing test runs (pytest, unittest, the bootstrap script's --test/--verify,
tests/test-*, npm/pnpm/yarn test, node --test, cargo/go test) and interrupted calls
(is_interrupt: true) emit nothing. Unknown errors emit nothing.

Privacy (NEW-H1-storage / N74): each matched hint logs only its fixed infrastructure code via
hooklib.rule_event (hook="failure-hint", card=<code>, action="hint") in
~/.claude/run/rule-events/<session>.jsonl. Error text, tool inputs and hashes of error text
are never logged anywhere.
ASCII-only (project hook rule).
"""
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "failure-hint"
SHELL_TOOLS = ("Bash", "PowerShell", "mcp__terminal__run_in_terminal")

_TEST_CMD_RE = re.compile(
    r"(?:^|[\s;&|(\"'])"
    r"(?:"
    r"pytest\b|py\.test\b"
    # Codex review 2026-12-07 (P3): `py -3 -m unittest`, `python -X utf8 -m pytest`, and a test
    # script named by `./tests/...` or an absolute path are test runs too.
    r"|(?:python[0-9.]*|py)(?:\.exe)?\b[^\n;&|]*?\s-m\s+(?:pytest|unittest)\b"
    r"|bootstrap-laptop\.sh\b[^\n;|&]*\s(?:--test|--verify)\b"
    r"|(?:[^\s;&|\"']*[/\\])?tests[/\\]test-[A-Za-z0-9_.-]+"
    r"|(?:[^\s;&|\"']*[/\\])?tests[/\\]mutations[/\\][A-Za-z0-9_.-]+"
    r"|[A-Za-z0-9_./\\-]+\.test\.(?:js|mjs|cjs|ts)\b"
    r"|--selftest\b"
    r"|(?:npm|pnpm|yarn)\s+(?:run\s+)?test\b"
    r"|npx\s+(?:vitest|jest)\b"
    r"|node(?:\.exe)?\s+--test\b"
    r"|(?:cargo|go)\s+test\b"
    r")",
    re.IGNORECASE,
)


def is_test_run(tool_name, tool_input):
    """True when a shell tool call is running a test suite or selftest."""
    if tool_name not in SHELL_TOOLS or not isinstance(tool_input, dict):
        return False
    cmd = str(tool_input.get("command") or "")
    if not cmd.strip():
        return False
    return _TEST_CMD_RE.search(cmd) is not None


def _match_disabled_or_disconnected_mcp(tool_name, err_low):
    if not (tool_name.startswith("mcp__") or "mcp server" in err_low):
        return False
    markers = (
        "not connected",
        "server is disabled",
        "tool is disabled",
        "is disabled in settings",
        "connection closed",
        "transport closed",
    )
    return any(m in err_low for m in markers)


def _match_python3_store_alias(tool_name, err_low):
    if tool_name not in SHELL_TOOLS:
        return False
    return (
        "python was not found; run without arguments to install from the microsoft store" in err_low
        or ("app execution aliases" in err_low and "python" in err_low)
    )


def _match_powershell_chain(tool_name, err_low):
    if tool_name not in SHELL_TOOLS:
        return False
    return (
        "the token '&&' is not a valid statement separator" in err_low
        or "the token '||' is not a valid statement separator" in err_low
    )


def _match_subagent_handback(tool_name, err_low):
    return (
        "only the auto-mode classifier can allow subagenthandback" in err_low
        or (tool_name == "SubagentHandback" and "not in auto mode" in err_low)
    )


def _match_workflow_scriptpath(tool_name, err_low):
    return (
        tool_name == "Workflow"
        and "scriptpath must be a script path this tool returned, or a file you can already read" in err_low
    )


def _match_proposal_not_pending(tool_name, err_low):
    return (
        tool_name == "mcp__ccd_session__start_session"
        and "no longer pending" in err_low
    )


def _match_gsc_invalid_site(tool_name, err_low):
    tlow = tool_name.lower()
    if not (tlow.startswith("mcp__") and ("gsc" in tlow or "search_console" in tlow)):
        return False
    return (
        "not a valid search console site url" in err_low
        or "user does not have sufficient permissions for site" in err_low
    )


# Fixed table of documented infrastructure failures (never mined from session transcripts).
# Each row cites the repository document where the failure was recorded:
#   1. disabled-or-disconnected-mcp -- UPGRADE-NEXT.md (B65 / NEW-H1; B74 unused GitHub MCP)
#   2. python3-store-alias          -- antigravity-infra/global-GEMINI.md (Windows and shell traps)
#                                      and the bootstrap script (PY3_RE Store-alias check)
#   3. powershell-chain-separator   -- docs/antigravity/2026-12-02-audit-harvest/c5-companion-parts-2-4.md
#                                      (row NAT-2-shell)
#   4. subagent-handback-auto-mode  -- UPGRADE-NEXT.md (B59, SubagentHandback outside auto mode)
#   5. workflow-scriptpath-scope    -- UPGRADE-NEXT.md (2026-10-28, Workflow scriptPath scope)
#   6. proposal-id-not-pending      -- agent-worktree-base-guard.py
#                                      (PROPOSAL_ID DENIES section)
#   7. gsc-invalid-site-url         -- UPGRADE-NEXT.md (B63, Search Console property mismatch)
KNOWN_FAILURES = (
    (
        "disabled-or-disconnected-mcp",
        _match_disabled_or_disconnected_mcp,
        "failure-hint [disabled-or-disconnected-mcp]: This MCP server or tool is disabled or disconnected; do not retry the same call -- use a local script/CLI fallback or report the connector state.",
    ),
    (
        "python3-store-alias",
        _match_python3_store_alias,
        "failure-hint [python3-store-alias]: Windows mapped bare `python3` to the Microsoft Store alias stub; run `python` or `py -3`, never bare `python3`.",
    ),
    (
        "powershell-chain-separator",
        _match_powershell_chain,
        "failure-hint [powershell-chain-separator]: Windows PowerShell 5.1 rejects `&&` and `||`; separate commands with `;` and check `$LASTEXITCODE` or `$?`.",
    ),
    (
        "subagent-handback-auto-mode",
        _match_subagent_handback,
        "failure-hint [subagent-handback-auto-mode]: SubagentHandback is unavailable outside auto mode; do not retry it -- put your full report in your final plain-text message instead.",
    ),
    (
        "workflow-scriptpath-scope",
        _match_workflow_scriptpath,
        "failure-hint [workflow-scriptpath-scope]: Workflow refused `scriptPath` outside readable workspace paths; read the workflow file first and pass its source inline via `script` (or use an in-repo copy).",
    ),
    (
        "proposal-id-not-pending",
        _match_proposal_not_pending,
        "failure-hint [proposal-id-not-pending]: That `proposal_id` was already consumed when the session opened; do not retry `start_session` -- find the open session with `list_sessions` and send the brief via `send_message`.",
    ),
    (
        "gsc-invalid-site-url",
        _match_gsc_invalid_site,
        "failure-hint [gsc-invalid-site-url]: Search Console rejected `siteUrl`; check the account's verified property (`list_sites` or the project's GSC script) and pass that exact property.",
    ),
)


def _log_event(sid, cwd, code, tool_use_id):
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
        hooklib.rule_event(sid, cwd, HOOK, code, "hint", tool_use_id)
    except Exception:  # noqa: BLE001 -- logging failure never blocks or breaks the hint
        pass


def main():
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        if not raw.strip():
            return 0
        payload = json.loads(raw)
    except Exception:  # noqa: BLE001 -- fail open
        return 0

    if not isinstance(payload, dict) or payload.get("hook_event_name") != "PostToolUseFailure":
        return 0
    if payload.get("is_interrupt") is True:
        return 0

    tool_name = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    if is_test_run(tool_name, tool_input):
        return 0

    error = payload.get("error")
    if not isinstance(error, str) or not error.strip():
        return 0
    err_low = error.lower()

    for code, matcher_fn, hint in KNOWN_FAILURES:
        if matcher_fn(tool_name, err_low):
            _log_event(
                payload.get("session_id"),
                payload.get("cwd"),
                code,
                payload.get("tool_use_id"),
            )
            out = {
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUseFailure",
                    "additionalContext": hint,
                }
            }
            sys.stdout.write(json.dumps(out) + "\n")
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
