#!/usr/bin/env python
"""mcp-read-allowlist-guard.py -- PreToolUse guard: a tool of a guarded MCP server runs only
when its EXACT name is on that server's verified read list, or is one the user allowed
themselves on this machine (UPGRADE-QUEUE 2026-11-23, first entry).

Why: an ad platform's MCP connector (it can spend money) added six write tools that stayed
callable on every machine for weeks, because the only block was a hand-kept per-project
permissions.deny list naming writes one by one. Default-deny turns that around: a tool the
server adds tomorrow is refused on day one, and a read the list lacks is a visible, named
refusal the user fixes in one line. The per-project deny lists stay as a second layer.

Config: mcp-read-allowlist.json BESIDE this script (a committed copy in your tooling repo,
seeded by the bootstrap script to live ~/.claude/; this repo ships the shape as
scripts/mcp-read-allowlist.example.json), shaped
{"servers": {<server>: {"read_tools": [<exact tool names>], "checked": {...}}}}. Membership is
exact string equality, never a pattern or a prefix: a `get_*` rule would let a future
get_or_create_campaign through, and an entry that looks like a pattern is only a name no tool
has.

The user's own names: mcp-owner-grants.json, also BESIDE this script, shaped
{"servers": {<server>: {"owner_tools": [<exact tool names>]}}}. It is the user's file on this
machine: never committed, never seeded, never overwritten by bootstrap (bootstrap only ADDS the
names the live read list held by hand). mcp-owner-grants.py writes it; agents are refused
(guard_cards.py, the owner-grants cards). Same rule as the read list: an exact name, never a
pattern. It only ever ADDS names: the read list is decided first and no grants content changes
it, and while the read list cannot be used no grant counts either. A missing grants file is
normal. One that cannot be read, is longer than GRANTS_LIMIT (so reading it cannot outlast the
hook's timeout, which would let the call run), is not JSON, or has the wrong shape gives NO
names: the read list still applies, every granted name is denied, and the deny says the grants
file is broken. An entry for a server this guard does not guard is never read.

Predicate (this file is the authority): a tool_name matching MATCHER belongs to a guarded
server, the regex group naming the server and everything after `mcp__<server>__` naming the
tool. It is allowed only when that name is in the server's read_tools or in the user's
owner_tools for that server. Any other tool_name (another server's, a non-MCP tool) is
untouched, whatever state the two files are in.

Wiring: settings.example.json, PreToolUse, matcher MATCHER. Claude Code 2.1.293 reads a matcher
made only of [A-Za-z0-9_|, -] as a list of exact names and anything else as an UNANCHORED
RegExp, so MATCHER starts with `^` and names only the guarded servers: no other MCP call
starts a Python process. MATCHER is a literal equal to build_matcher(<the config's servers>);
set it to your own guarded servers (the example names one, ad-platform-server; a claude.ai
connector's server segment is an id that differs per account). The central tooling repo's
tests/test-mcp-read-allowlist-guard.py pins that, and pins bootstrap's wiring and --verify
line to MATCHER, so adding a server fails the test until config, MATCHER and bootstrap agree.

Fail CLOSED, unlike the GSC guard, because a silent allow is the money risk. A guarded tool
whose config is missing, unreadable, malformed or holds no read_tools list for its server is
DENIED with the reason; an unreadable payload is denied too (the matcher starts this hook only
for guarded tools). Contract: a deny is JSON permissionDecision "deny" on stdout, exit 0. Per
the Claude Code hooks documentation, exit 2 is a blocking error (stderr goes to the model and
the call is blocked) while any OTHER non-zero exit is a NON-blocking error and the call RUNS,
so nothing in main() may escape as a traceback: every error becomes a deny, and when even
writing the deny fails, the reason goes to stderr with exit 2. Still fail-open, and outside
this file: the hook never starting (no Python, a syntax error here, the 5 s timeout bootstrap
sets), which the harness reports as a non-blocking error.

Each deny is one metadata-only line in ~/.claude/run/rule-events/<session>.jsonl via hooklib
(a fixed reason code, never the tool input); a missing hooklib or an unwritable log skips only
the log line, never the deny. ASCII-only (project hook rule).
"""
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOOK = "mcp-read-allowlist-guard"
CARD = "mcp-read-allowlist"
CONFIG_NAME = "mcp-read-allowlist.json"
GRANTS_NAME = "mcp-owner-grants.json"
GRANTS_LIMIT = 1 << 20
MIRROR = "the committed copy of " + CONFIG_NAME
MATCHER = "^mcp__(ad-platform-server)__"
GUARDED_RE = re.compile(MATCHER)
_SERVER_NAME_RE = re.compile(r"[A-Za-z0-9_-]+")

NOT_LISTED = (
    "%s is not on the verified read list for MCP server %s, so it is denied: a tool of this "
    "server runs only when its EXACT name is listed (no patterns or prefixes), and a tool the "
    "server adds stays refused until someone checks it is a read. The list is %s, installed from "
    "%s in your tooling repo; a tool checked to be a read is added there, for every "
    "machine. To allow it on this machine only, the user runs this themselves, in their own "
    "terminal: "
    "python $HOME/.claude/mcp-owner-grants.py add %s. An agent may not write either live file.")
GRANTS_BROKEN = (
    " The user's own list %s is broken (%s), so none of the names in it counts: if this tool is "
    "one the user allowed, it stays denied until that file is fixed.")
BAD_CONFIG = (
    "%s belongs to the guarded MCP server %s, but its read allowlist %s cannot be used: %s. "
    "The call is denied: this guard fails closed, because a silent allow could spend money. "
    "Fix the file, or restore it from %s in your tooling repo (the bootstrap script seeds it).")
UNREADABLE = (
    "mcp-read-allowlist-guard could not read or decide this call (%s), so it is denied: the "
    "hook runs only for the tools of a guarded MCP server, and it fails closed.")


class ConfigError(Exception):
    """The config cannot answer for this server; str() is the reason the deny shows."""


def build_matcher(servers):
    """The PreToolUse matcher for these server names: `^mcp__(<a>|<b>)__`, sorted. A name
    outside [A-Za-z0-9_-] raises ValueError: it would need escaping, and the harness's RegExp
    dialect is not Python's."""
    names = sorted(servers)
    if not names or not all(isinstance(s, str) and _SERVER_NAME_RE.fullmatch(s) for s in names):
        raise ValueError("server names must be non-empty [A-Za-z0-9_-]: %r" % (names,))
    return "^mcp__(%s)__" % "|".join(names)


def config_path():
    """The config this process reads: mcp-read-allowlist.json beside this script."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(here, CONFIG_NAME).replace("\\", "/")


def load_read_tools(server, path):
    """frozenset of the exact read names for `server`, or raise ConfigError(reason)."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except FileNotFoundError:
        raise ConfigError("it is missing")
    except OSError as exc:
        raise ConfigError("it cannot be read (%s)" % type(exc).__name__)
    try:
        cfg = json.loads(raw.decode("utf-8").lstrip("\ufeff"))
    except ValueError as exc:          # UnicodeDecodeError is a ValueError too
        raise ConfigError("it is not valid UTF-8 JSON (%s)" % type(exc).__name__)
    servers = cfg.get("servers") if isinstance(cfg, dict) else None
    if not isinstance(servers, dict):
        raise ConfigError('it has no "servers" object')
    entry = servers.get(server)
    if not isinstance(entry, dict):
        raise ConfigError("it has no entry for server %s" % server)
    names = entry.get("read_tools")
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ConfigError('its entry for server %s has no "read_tools" list of names' % server)
    return frozenset(names)


def grants_path(config):
    """The user's grants file for this config file: mcp-owner-grants.json beside it."""
    return os.path.join(os.path.dirname(config), GRANTS_NAME).replace("\\", "/")


def load_owner_tools(server, path):
    """frozenset of the exact names the user allowed for `server`; empty when there is no grants
    file or it has no entry for the server. Raises ConfigError(reason) for a file that cannot
    give an answer, whatever is wrong with it, so the caller never allows on a doubt."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(GRANTS_LIMIT + 1)
    except FileNotFoundError:
        return frozenset()
    except OSError as exc:
        raise ConfigError("it cannot be read (%s)" % type(exc).__name__)
    if len(raw) > GRANTS_LIMIT:
        raise ConfigError("it is longer than %d bytes" % GRANTS_LIMIT)
    try:
        doc = json.loads(raw.decode("utf-8").lstrip("\ufeff"))
    except Exception as exc:  # noqa: BLE001 -- RecursionError (deep nesting) is not a ValueError
        raise ConfigError("it is not valid UTF-8 JSON (%s)" % type(exc).__name__)
    servers = doc.get("servers") if isinstance(doc, dict) else None
    if not isinstance(servers, dict):
        raise ConfigError('it has no "servers" object')
    if server not in servers:
        return frozenset()
    entry = servers[server]
    names = entry.get("owner_tools") if isinstance(entry, dict) else None
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ConfigError('its entry for server %s has no "owner_tools" list of names' % server)
    return frozenset(names)


def decide(payload, path=None):
    """None to allow, else (reason code, deny message). Raises on a payload it cannot read."""
    tool = payload.get("tool_name")
    if not isinstance(tool, str):
        raise ValueError("the hook payload has no tool_name string")
    m = GUARDED_RE.match(tool)
    if m is None:
        return None
    server, name = m.group(1), tool[m.end():]
    path = path or config_path()
    try:
        reads = load_read_tools(server, path)
    except ConfigError as exc:
        return "config", BAD_CONFIG % (tool, server, path, exc, MIRROR)
    if name in reads:
        return None
    said = name if _SERVER_NAME_RE.fullmatch(name) else "<exact tool name>"
    message = NOT_LISTED % (tool, server, path, MIRROR, said)
    grants = grants_path(path)
    try:
        granted = load_owner_tools(server, grants)
    except ConfigError as exc:
        return "grants-broken", message + GRANTS_BROKEN % (grants, exc)
    if name in granted:
        return None
    return "not-listed", message


def log_deny(payload, reason):
    """One metadata-only rule event for a deny; any failure (no hooklib) is swallowed."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hooklib
    except Exception:  # noqa: BLE001 -- a half-run bootstrap must not cost the deny
        return

    def text(key):
        v = payload.get(key)
        return v if isinstance(v, str) else ""
    hooklib.rule_event(text("session_id"), text("cwd"), HOOK, CARD, "deny",
                       text("tool_use_id") or None, reason=reason)


def main():
    payload = None
    try:
        raw = sys.stdin.buffer.read()
        payload = json.loads(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
        if not isinstance(payload, dict):
            raise ValueError("the hook payload is not an object")
        verdict = decide(payload)
    except Exception as exc:  # noqa: BLE001 -- fail CLOSED, see docstring
        verdict = ("unreadable-call", UNREADABLE % type(exc).__name__)
    if verdict is None:
        return 0
    reason, message = verdict
    try:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": message,
        }}) + "\n")
        sys.stdout.flush()
    except Exception:  # noqa: BLE001 -- exit 2 still blocks the call (see docstring)
        # A stream whose write failed keeps its unflushed bytes, and interpreter shutdown flushes
        # sys.stdout and sys.stderr again; that second failure turns the exit status into 120
        # (CPython's sys.exit), a NON-blocking hook error, so the call would go through. Detach
        # each failed stream so the 2 survives (Codex review of 177579c, reproduced on a real pipe).
        sys.stdout = None
        try:
            sys.stderr.write(message + "\n")
            sys.stderr.flush()
        except Exception:  # noqa: BLE001 -- nothing left to report through
            sys.stderr = None
        return 2
    try:
        log_deny(payload if isinstance(payload, dict) else {}, reason)
    except Exception:  # noqa: BLE001 -- the deny is already written
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
