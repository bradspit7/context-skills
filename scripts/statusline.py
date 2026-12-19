#!/usr/bin/env python3
"""Claude Code statusline: live context-window fill gauge.

Past ~50% fill it nudges toward /update-context, so a session gets
rotated before it starts re-billing a bloated context on every turn.
Wired via the `statusLine` setting in ~/.claude/settings.json.
"""
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

RESET = "\033[0m"
DIM = "\033[2m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[1;31m"

DEBUG_MARKER = os.path.expanduser("~/.claude/.statusline-debug")
DEBUG_DUMP = os.path.expanduser("~/.claude/.statusline-last.json")


def build_statusline():
    raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        data = {}

    # When the marker file exists, capture the raw payload for debugging.
    if os.path.exists(DEBUG_MARKER):
        try:
            with open(DEBUG_DUMP, "w", encoding="utf-8") as fh:
                fh.write(raw)
        except OSError:
            pass

    model = (data.get("model") or {}).get("display_name") or "Claude"
    pct = context_pct(data)
    if pct is None:
        return f"{DIM}{model} · ctx —{RESET}"
    return f"{DIM}{model}{RESET} · {render_gauge(pct)}"


def context_pct(data):
    """Context-fill percent (0-100 int), or None if the payload lacks it."""
    cw = data.get("context_window")
    if not isinstance(cw, dict):
        return None

    used = cw.get("used_percentage")
    if _num(used):
        return _clamp(used)

    # Older Claude Code builds may omit used_percentage - derive it.
    total_in = cw.get("total_input_tokens")
    size = cw.get("context_window_size")
    if _num(total_in) and _num(size) and size > 0:
        return _clamp(total_in / size * 100)
    return None


def _num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _clamp(value):
    return max(0, min(100, int(round(value))))


def render_gauge(pct):
    if pct < 50:
        return f"{GREEN}\U0001f7e2 {pct}% ctx{RESET}"
    if pct < 75:
        return f"{YELLOW}\U0001f7e1 {pct}% ctx — wrap soon: /update-context{RESET}"
    return f"{RED}\U0001f534 {pct}% ctx — WRAP NOW: /update-context{RESET}"


def emit(text):
    payload = text.encode("utf-8", errors="replace")
    try:
        sys.stdout.buffer.write(payload)
        sys.stdout.buffer.flush()
    except (AttributeError, OSError):
        try:
            sys.stdout.write(text)
        except Exception:
            pass


if __name__ == "__main__":
    try:
        emit(build_statusline())
    except Exception:
        pass
