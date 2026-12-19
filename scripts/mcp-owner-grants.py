#!/usr/bin/env python
"""mcp-owner-grants.py -- the user's own list of allowed MCP tools on this machine.

mcp-read-allowlist-guard.py denies every tool of a guarded MCP server (an ad platform that can
spend money) unless its exact name is on the verified read list, mcp-read-allowlist.json. That
list is committed, and every bootstrap installs the committed copy over the live one, so a name
the user added to the live list by hand used to disappear. The user's own names now live in their
own file, which no bootstrap overwrites:

    ~/.claude/mcp-owner-grants.json
    {"servers": {"<server id>": {"owner_tools": ["<exact tool name>", ...]}}}

It is the user's, on this machine only: never committed, never seeded, never overwritten or
removed by bootstrap. A name in it works until THE USER removes it. The guard reads it on every
call, so a change takes effect on the next call with no restart.

The user runs these themselves, in their own terminal. An agent is refused: guard_cards.py's
owner-grants cards deny its shell, Edit and Write calls that would change either live file.

    python $HOME/.claude/mcp-owner-grants.py --list
    python $HOME/.claude/mcp-owner-grants.py add <tool>
    python $HOME/.claude/mcp-owner-grants.py remove <tool>

<tool> is the exact name after mcp__<server>__ (the whole mcp__... name works too). Exact names
only, never a pattern. --server <id> picks the server when more than one is guarded.

Two modes are for the bootstrap script; both print one "ok<TAB>text" or "warn<TAB>text" per line:
  --migrate --mirror <committed list>  runs before the committed list is installed. Every name the
      live list holds and the committed one lacks is added to the grants file and printed once.
      It only adds: it never deletes a grant and never writes the live list. Exit 0: the install
      may go ahead. Exit 3: something would be lost or cannot be read (a broken live list, a
      broken committed list, a broken grants file there are names to add to, a write that failed),
      so bootstrap leaves the live list as it is. It reads the names to keep from the live list
      alone, so a grant the user removed does not come back once that list has been installed.
  --report --mirror <committed list>   for --verify: the user's grants in plain words, and the live
      names that are neither committed nor granted.

KNOWN LIMIT: --migrate cannot tell a name the user added from one the committed list has since
DROPPED. Dropping a name from the committed list therefore turns it into a grant on every machine
that still had it (bootstrap prints "kept as your own: <name>"). After dropping a name, remove it
on each machine: python $HOME/.claude/mcp-owner-grants.py remove <tool>.

The folder is --home, else $CLAUDE_HOME, else ~/.claude. Every write is atomic (a temp file
beside the target, then a rename) and keeps what the file holds. add, remove and --migrate each
hold one lock (mcp-owner-grants.json.lock, beside the file and left there) from the read to the
rename, so a remove that lands while bootstrap runs is never undone; one that cannot get the lock
in LOCK_WAIT seconds changes nothing. An edit by hand takes no lock: a write is retried when the
file changed underneath it. A grants file that is broken is never overwritten. Exit codes: 0 done
(or nothing to do), 1 refused or broken, 2 usage, 3 (--migrate) do not install. ASCII-only.
"""
import argparse
import contextlib
import json
import os
import re
import sys
import time
try:
    import msvcrt
except ImportError:                     # not Windows
    msvcrt = None
    import fcntl

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

GRANTS_NAME = "mcp-owner-grants.json"
ALLOWLIST_NAME = "mcp-read-allowlist.json"
SIZE_LIMIT = 1 << 20                    # the guard's GRANTS_LIMIT: a longer file is broken there
LOCK_WAIT = 10                          # seconds
OWNER_COMMAND = "python $HOME/.claude/mcp-owner-grants.py"
_TOOL_RE = re.compile(r"[A-Za-z0-9_-]+")
_PLAIN_RE = re.compile(r"[A-Za-z0-9_.*?-]+")


class Broken(Exception):
    """A file that cannot give an answer; str() is the reason shown."""


class Missing(Broken):
    """The file is not there."""


def show(name):
    """`name` on one printable ASCII line, as written when it is a plain one."""
    return name if _PLAIN_RE.fullmatch(name) else ascii(name)


def fwd(path):
    return path.replace("\\", "/")


def read_json(path):
    """(document, raw bytes) of a JSON object file, or Missing / Broken."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(SIZE_LIMIT + 1)
    except FileNotFoundError:
        raise Missing("it is missing")
    except OSError as exc:
        raise Broken("it cannot be read (%s)" % type(exc).__name__)
    if len(raw) > SIZE_LIMIT:
        raise Broken("it is longer than %d bytes" % SIZE_LIMIT)
    try:
        doc = json.loads(raw.decode("utf-8").lstrip("\ufeff"))
    except Exception as exc:  # noqa: BLE001 -- RecursionError (deep nesting) is not a ValueError
        raise Broken("it is not valid UTF-8 JSON (%s)" % type(exc).__name__)
    if not isinstance(doc, dict) or not isinstance(doc.get("servers"), dict):
        raise Broken('it has no "servers" object')
    return doc, raw


def entry_names(doc, server, key):
    """The names under servers[server][key], [] when the server has no entry, or Broken."""
    if server not in doc["servers"]:
        return []
    entry = doc["servers"][server]
    names = entry.get(key) if isinstance(entry, dict) else None
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise Broken('its entry for server %s has no "%s" list of names' % (server, key))
    return names


def read_allowlist(path):
    """{server: [read tool names]} for a read list, or Missing / Broken."""
    doc, _raw = read_json(path)
    return dict((s, entry_names(doc, s, "read_tools")) for s in doc["servers"])


def read_grants(path):
    """(document, raw bytes or None) of the grants file; an empty document when there is none."""
    try:
        return read_json(path)
    except Missing:
        return {"servers": {}}, None


def save(path, doc, raw):
    """Write `doc` over the file whose bytes were `raw` (None: it did not exist), atomically.
    False when the file changed since it was read (the caller reads again)."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, ".%s.new.%d" % (GRANTS_NAME, os.getpid()))
    data = (json.dumps(doc, indent=2, ensure_ascii=True) + "\n").encode("ascii")
    if len(data) > SIZE_LIMIT:
        raise Broken("it would be longer than %d bytes" % SIZE_LIMIT)
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        for attempt in range(10):
            try:
                with open(path, "rb") as fh:
                    now = fh.read()
            except FileNotFoundError:
                now = None
            if now != raw:
                return False
            try:
                os.replace(tmp, path)
                return True
            except PermissionError:      # Windows: another process has it open right now
                if attempt == 9:
                    raise
                time.sleep(0.1)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


@contextlib.contextmanager
def locked(path):
    """Hold the one lock on `path`, or Broken. The operating system lets it go when the process
    ends, however it ends; the lock file itself stays (removing it would let two runs in)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path + ".lock", os.O_RDWR | os.O_CREAT)
    try:
        until = time.monotonic() + LOCK_WAIT
        while True:
            try:
                if msvcrt is not None:
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= until:
                    raise Broken("another run is changing it and was not done in %d seconds" % LOCK_WAIT)
                time.sleep(0.05)
        try:
            yield
        finally:
            if msvcrt is not None:
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def change(path, server, edit):
    """edit(names) -> the new names, or None for no change. Returns True when written."""
    with locked(path):
        for _ in range(5):
            doc, raw = read_grants(path)
            new = edit(list(entry_names(doc, server, "owner_tools")))
            if new is None:
                return False
            doc["servers"].setdefault(server, {})["owner_tools"] = new
            if save(path, doc, raw):
                return True
    raise Broken("it kept changing while it was being written")


def say(text):
    print(text)


def refuse(text):
    print(text, file=sys.stderr)
    return 1


def pick(tool, server, servers):
    """(server, tool) for the user's words; `servers` are the ids to choose from. Broken when
    they do not name one tool of one server."""
    if tool.startswith("mcp__"):
        for s in servers:
            prefix = "mcp__%s__" % s
            if tool.startswith(prefix) and server in (None, s):
                return s, tool[len(prefix):]
        raise Broken("%s is not a tool of a guarded server (%s)"
                     % (show(tool), ", ".join(sorted(servers)) or "none"))
    if server is None:
        if len(servers) != 1:
            raise Broken("say which server with --server <id>: %s"
                         % (", ".join(sorted(servers)) or "none is known"))
        server = list(servers)[0]
    return server, tool


def cmd_add(home, tool, server):
    grants, allow = os.path.join(home, GRANTS_NAME), os.path.join(home, ALLOWLIST_NAME)
    try:
        reads = read_allowlist(allow)
    except Broken as exc:
        return refuse("Not added: the read list %s cannot be used: %s. Run bootstrap first; until "
                      "then the guard denies every tool of the server." % (fwd(allow), exc))
    try:
        server, tool = pick(tool, server, reads)
    except Broken as exc:
        return refuse("Not added: %s." % exc)
    if server not in reads:
        return refuse("Not added: %s is not a guarded server (%s), so nothing denies its tools."
                      % (show(server), ", ".join(sorted(reads)) or "none"))
    if not _TOOL_RE.fullmatch(tool):
        return refuse("Not added: %s is not a tool name. Exact names only (letters, digits, _ and "
                      "-): a pattern matches no tool." % show(tool))
    if tool in reads[server]:
        return refuse("Nothing to do: %s is already allowed, the read list %s holds it."
                      % (tool, fwd(allow)))
    try:
        new = change(grants, server, lambda names: None if tool in names else names + [tool])
    except (Broken, OSError) as exc:
        return refuse("Not added: your grants file %s could not be changed: %s. It was left as it "
                      "is; fix it and run this again." % (fwd(grants), why(exc)))
    say("%s %s. It stays allowed on this machine until you remove it. No restart needed."
        % ("Added" if new else "Already yours:", tool))
    say("Your list: %s" % fwd(grants))
    return 0


def cmd_remove(home, tool, server):
    grants, allow = os.path.join(home, GRANTS_NAME), os.path.join(home, ALLOWLIST_NAME)
    try:
        reads = read_allowlist(allow)
    except Broken:
        reads = {}
    try:
        doc, _raw = read_grants(grants)
        server, tool = pick(tool, server, reads or doc["servers"])
        gone = change(grants, server,
                      lambda names: [n for n in names if n != tool] if tool in names else None)
    except (Broken, OSError) as exc:
        return refuse("Not removed: %s (your grants file is %s)." % (why(exc), fwd(grants)))
    if gone:
        say("Removed %s from your list." % show(tool))
    else:
        refuse("Nothing to do: %s is not on your list." % show(tool))
    if tool in reads.get(server, []):
        say("It is still allowed: the read list %s holds it too." % fwd(allow))
    elif gone:
        say("The guard denies it from the next call on.")
    say("Your list: %s" % fwd(grants))
    return 0 if gone else 1


def why(exc):
    return str(exc) if isinstance(exc, Broken) else type(exc).__name__


def cmd_list(home):
    grants, allow = os.path.join(home, GRANTS_NAME), os.path.join(home, ALLOWLIST_NAME)
    say("Your list: %s" % fwd(grants))
    try:
        doc, raw = read_grants(grants)
        rows = [(s, entry_names(doc, s, "owner_tools")) for s in sorted(doc["servers"])]
    except Broken as exc:
        return refuse("It is broken: %s. None of the names in it counts until it is fixed." % exc)
    if raw is None:
        say("There is no such file, so you have allowed nothing of your own.")
        return 0
    try:
        guarded = read_allowlist(allow)
    except Broken:
        guarded = {}
    for server, names in rows:
        note = "" if server in guarded or not guarded else " (not a guarded server: no effect)"
        say("Server %s%s" % (show(server), note))
        for name in names:
            say("  %s" % show(name))
        if not names:
            say("  (none)")
    if not rows:
        say("It is empty.")
    return 0


def line(kind, text):
    print("%s\t%s" % (kind, text))


def cmd_migrate(home, mirror):
    grants, allow = os.path.join(home, GRANTS_NAME), os.path.join(home, ALLOWLIST_NAME)
    try:
        committed = read_allowlist(mirror)
    except Broken as exc:
        line("warn", "The committed MCP read list %s cannot be used: %s" % (fwd(mirror), exc))
        return 3
    try:
        doc, _raw = read_json(allow)
        extra = {}
        for server in committed:
            held = entry_names(doc, server, "read_tools")
            names = [n for n in dict.fromkeys(held) if n not in committed[server]]
            if names:
                extra[server] = names
    except Missing:
        return 0
    except Broken as exc:
        line("warn", "Your live MCP read list %s cannot be used: %s. Nothing was read from it and "
             "nothing is installed over it; the guard denies every guarded tool until you fix or "
             "delete it." % (fwd(allow), exc))
        return 3
    try:
        for server in sorted(extra):
            kept = []

            def edit(names, server=server, kept=kept):
                kept[:] = [n for n in extra[server] if n not in names]
                return names + kept if kept else None
            change(grants, server, edit)
            for name in kept:
                line("ok", "kept as your own: %s" % show(name))
    except (Broken, OSError) as exc:
        line("warn", "Your grants file %s could not be changed: %s. The live MCP read list is left "
             "as it is, so the names you added there are not lost; fix the grants file and run "
             "bootstrap again." % (fwd(grants), why(exc)))
        return 3
    return 0


def cmd_report(home, mirror):
    grants, allow = os.path.join(home, GRANTS_NAME), os.path.join(home, ALLOWLIST_NAME)
    granted = {}
    try:
        doc, raw = read_grants(grants)
        for server in sorted(doc["servers"]):
            granted[server] = entry_names(doc, server, "owner_tools")
        names = [n for s in sorted(granted) for n in granted[s]]
        if not names:
            line("ok", "Your own MCP tools on this machine: none (%s)" % fwd(grants))
        for name in names:
            line("ok", "Your own MCP tool on this machine: %s -- allowed until you run: %s remove %s"
                 % (show(name), OWNER_COMMAND, show(name)))
    except Broken as exc:
        granted = {}
        line("warn", "Your grants file %s is broken: %s. None of the names in it counts until it is "
             "fixed." % (fwd(grants), exc))
    try:
        committed, live = read_allowlist(mirror), read_json(allow)[0]
        loose, lacking = [], []
        for server in sorted(committed):
            held = entry_names(live, server, "read_tools")
            loose += [n for n in dict.fromkeys(held)
                      if n not in committed[server] and n not in granted.get(server, [])]
            lacking += [n for n in committed[server] if n not in held]
    except Missing:
        return 0                        # bootstrap --verify reports a missing live list itself
    except Broken as exc:
        line("warn", "MCP read allowlist: the live or the committed list cannot be used: %s (live: "
             "%s)" % (exc, fwd(allow)))
        return 0
    if loose:
        line("warn", "MCP read allowlist differs from mirror: %s holds %s, which the committed list "
             "lacks and you have not granted -- the next bootstrap keeps it as your own"
             % (fwd(allow), ", ".join(show(n) for n in loose)))
    if lacking:
        line("warn", "MCP read allowlist differs from mirror: %s lacks %s -- re-run bootstrap"
             % (fwd(allow), ", ".join(show(n) for n in lacking)))
    if not loose and not lacking:
        line("ok", "MCP read allowlist present: mcp-read-allowlist.json (every name in it is "
             "committed or yours)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="mcp-owner-grants.py", allow_abbrev=False,
        description="Your own list of allowed MCP tools on this machine. Run it yourself, in your "
                    "own terminal; an agent is refused.")
    ap.add_argument("action", nargs="?", choices=("add", "remove"))
    ap.add_argument("tool", nargs="?", help="the exact tool name")
    ap.add_argument("--list", action="store_true", help="show the tools you allowed yourself")
    ap.add_argument("--server", help="the server id, when more than one is guarded")
    ap.add_argument("--migrate", action="store_true", help="bootstrap only")
    ap.add_argument("--report", action="store_true", help="bootstrap --verify only")
    ap.add_argument("--mirror", help="the committed read list (with --migrate or --report)")
    ap.add_argument("--home", help="the folder to work in (default: $CLAUDE_HOME, else ~/.claude)")
    a = ap.parse_args(argv)
    modes = sum((bool(a.action), a.list, a.migrate, a.report))
    if modes != 1:
        ap.error("give one of: --list, add <tool>, remove <tool>")
    if a.action and not a.tool:
        ap.error("%s needs the exact tool name" % a.action)
    if (a.migrate or a.report) and not a.mirror:
        ap.error("--migrate and --report need --mirror")
    home = os.path.abspath(a.home or os.environ.get("CLAUDE_HOME")
                           or os.path.join(os.path.expanduser("~"), ".claude"))
    if a.action == "add":
        return cmd_add(home, a.tool, a.server)
    if a.action == "remove":
        return cmd_remove(home, a.tool, a.server)
    if a.list:
        return cmd_list(home)
    return (cmd_migrate if a.migrate else cmd_report)(home, a.mirror)


if __name__ == "__main__":
    sys.exit(main())
