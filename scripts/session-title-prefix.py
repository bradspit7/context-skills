#!/usr/bin/env python
"""session-title-prefix.py -- shared formatter for sidebar session titles.

Produces the user's canonical sidebar title prefix (the user's rulings of 2026-11-18
and 2026-11-20):
    <device><m|s> <M/D> <h:mm><am|pm>[ <what the session is doing>]

Examples:
    PCm 11/18 9:05pm Sidebar look
    LTm 11/20 9:08am Docket pass
    PCs 11/18 9:05pm

Rules enforced in one place:
  - Device is `PC` on the desktop and `LT` on the laptop, never the retired `Laptop`
    spelling. The hostname -> device map is configurable: set SESSION_TITLE_HOSTS to
    comma-separated `hostname=TAG` pairs (case-insensitive hostnames), e.g.
        SESSION_TITLE_HOSTS="MY-DESKTOP=PC,MY_LAPTOP=LT,WORKSTATION-7=WS"
    Those entries are added to (and override) the built-in aliases below. A hostname
    that matches nothing still falls back: one containing "laptop" is `LT`, one ending
    in `_pc` (or `pc` itself) is `PC`, anything else is the hostname with every
    character outside [A-Za-z0-9_-] removed.
  - Role letter is `m` (main, user-started) or `s` (sub, started by another session).
  - Date and time reflect when the session began (local time, no leading zeros on
    month, day, or 12-hour clock hour; lowercase `am`/`pm`), and stay fixed once set.
  - `--keep "<current title>"` preserves an already-set `<device><m|s> <M/D> <h:mm><am|pm>`
    prefix verbatim — keeping its device, its `m` or `s` role letter (never re-deriving
    `s` as `m`), and its start timestamp — and falls back to `--device`/`--hostname`,
    `--role`, and `--start` (else local now) when no valid prefix is present yet.
"""
import argparse
import os
import re
import socket
import sys
from datetime import datetime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

PREFIX_RE = re.compile(
    r"^(?P<prefix>(?P<device>[A-Za-z0-9_-]+?)(?P<role>[ms])\s+"
    r"(?P<md>[1-9]\d?/[1-9]\d?)\s+"
    r"(?P<hm>(?:1[0-2]|[1-9]):[0-5]\d(?:am|pm)))(?:\s+.*)?$"
)

# Built-in aliases (lower-cased). Add each of your own machines' hostnames through
# SESSION_TITLE_HOSTS (see the module docstring); those entries win over these.
HOST_TO_DEVICE = {
    "pc": "PC",
    "desktop": "PC",
    "office-pc": "PC",
    "lt": "LT",
    "laptop-lt": "LT",
}
HOSTS_ENV = "SESSION_TITLE_HOSTS"


def host_map(env=None) -> dict:
    """HOST_TO_DEVICE plus the `hostname=TAG` pairs in SESSION_TITLE_HOSTS (comma-separated,
    hostnames case-insensitive). A pair with no `=`, an empty side, or the retired tag
    `Laptop` is an error, never silently skipped."""
    env = os.environ if env is None else env
    out = dict(HOST_TO_DEVICE)
    for pair in (env.get(HOSTS_ENV) or "").split(","):
        if not pair.strip():
            continue
        host, sep, tag = pair.partition("=")
        host, tag = host.strip(), tag.strip()
        if not sep or not host or not tag or tag.lower() == "laptop":
            raise ValueError(f"invalid {HOSTS_ENV} entry {pair.strip()!r} (expected hostname=TAG, "
                             f"never the retired tag 'Laptop')")
        out[host.lower()] = tag
    return out


def resolve_device(device_arg: str | None, hostname_arg: str | None) -> str:
    hosts = host_map()
    if device_arg is not None:
        raw = device_arg.strip()
        if not raw or raw.lower() == "laptop":
            raise ValueError(f"invalid --device {device_arg!r} (use PC or LT, never retired 'Laptop')")
        mapped = hosts.get(raw.lower())
        return mapped if mapped else raw

    host = (hostname_arg or os.environ.get("COMPUTERNAME") or socket.gethostname() or "").strip()
    low = host.lower()
    if low in hosts:
        return hosts[low]
    if "laptop" in low:
        return "LT"
    if low.endswith("_pc") or low == "pc":
        return "PC"
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", host)
    if not cleaned:
        raise ValueError("cannot determine device name from empty hostname")
    return cleaned


def resolve_role(role_arg: str) -> str:
    low = (role_arg or "").strip().lower()
    if low in ("m", "main"):
        return "m"
    if low in ("s", "sub", "side", "started"):
        return "s"
    raise ValueError(f"invalid --role {role_arg!r} (expected main|sub|m|s)")


def parse_start(start_arg: str | None) -> datetime:
    if not start_arg or not start_arg.strip():
        return datetime.now().astimezone()
    raw = start_arg.strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", raw):
        return datetime.fromtimestamp(float(raw)).astimezone()
    iso = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError as exc:
        raise ValueError(f"invalid --start timestamp {start_arg!r}: {exc}") from exc
    if dt.tzinfo is not None:
        return dt.astimezone()
    return dt


def format_start(dt: datetime) -> str:
    month = dt.month
    day = dt.day
    hour24 = dt.hour
    minute = dt.minute
    ampm = "am" if hour24 < 12 else "pm"
    hour12 = hour24 % 12
    if hour12 == 0:
        hour12 = 12
    return f"{month}/{day} {hour12}:{minute:02d}{ampm}"


def extract_kept_prefix(keep_arg: str | None) -> str | None:
    if not keep_arg:
        return None
    m = PREFIX_RE.match(keep_arg.strip())
    if not m:
        return None
    dev = m.group("device")
    if dev.lower() == "laptop":
        return None
    return m.group("prefix")


def build_title(
    device: str | None = None,
    hostname: str | None = None,
    role: str = "main",
    start: str | None = None,
    keep: str | None = None,
    task: str | None = None,
) -> str:
    kept = extract_kept_prefix(keep)
    if kept is not None:
        # Validate role/start args only if caller passed explicit bad values? Keep role & start from kept prefix!
        resolve_role(role)
        prefix = kept
    else:
        dev = resolve_device(device, hostname)
        r_letter = resolve_role(role)
        dt = parse_start(start)
        prefix = f"{dev}{r_letter} {format_start(dt)}"

    clean_task = " ".join((task or "").split())
    return f"{prefix} {clean_task}" if clean_task else prefix


def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        prog="session-title-prefix.py",
        description="Format the canonical sidebar session-title prefix (<device><m|s> <M/D> <h:mm><am|pm>).",
    )
    ap.add_argument("--device", default=None, help="Explicit device tag (PC or LT).")
    ap.add_argument("--hostname", default=None, help="Machine hostname to map (through SESSION_TITLE_HOSTS, e.g. MY-DESKTOP=PC,MY_LAPTOP=LT).")
    ap.add_argument("--role", default="main", help="Session role: main (m) or sub (s).")
    ap.add_argument("--start", default=None, help="Session start timestamp (ISO-8601 or epoch seconds; local now if omitted).")
    ap.add_argument("--keep", default=None, help="Existing session title; if it already opens with a valid prefix, keep that prefix.")
    ap.add_argument("--task", default=None, help="Short task description (telling word first) to append after the prefix.")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    try:
        args = parse_args(argv)
        out = build_title(
            device=args.device,
            hostname=args.hostname,
            role=args.role,
            start=args.start,
            keep=args.keep,
            task=args.task,
        )
    except (ValueError, SystemExit) as exc:
        if isinstance(exc, SystemExit):
            return int(exc.code) if exc.code else 0
        print(f"session-title-prefix.py: {exc}", file=sys.stderr)
        return 2
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
