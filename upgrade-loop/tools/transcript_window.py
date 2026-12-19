"""transcript_window.py -- which transcript events fall inside a reporting window.

A Claude Code transcript (<slug>/<session>.jsonl) holds one JSON event per line, and
nearly every event carries its own ISO `timestamp`. A session resumed after weeks appends
to its old file, so the FILE's modification time says "now" while most of its events are
weeks old; a copied or touched file does the same. A scanner that calls a file "recent"
by its mtime and then counts everything in it counts work from outside the window it was
asked for. The scanners decide by each EVENT's own time instead, through this module.

THE RULE, one behaviour for every scanner that imports this module:

  * An event's time is its own `timestamp`, normalised to a UTC 'YYYY-MM-DDTHH:MM:SS' key
    by baseline-metrics.py's ts_key (the parser delegation-metrics.py windows with), and
    kept only when the timestamp is a real date and time with nothing trailing (a Z
    timestamp is parsed here too: baseline-metrics only slices it) and the key has that
    shape.
  * MISSING OR UNPARSEABLE TIMESTAMP: the event takes the time of the nearest earlier
    line in the same file whose own timestamp parses (carry-forward, in read order). An
    event with no such line before it takes the file's mtime, the only evidence left (an
    upper bound on when the line was written). Real transcripts interleave undated
    metadata lines (api-request-blob, last-prompt, file-history-snapshot, ...) with dated
    events; the carry-forward dates them with their neighbours, so an undated line inside
    weeks-old history stays out of the window, and one written beside today's events
    stays in. A file holding no dated line at all (a synthetic hook fixture) is decided
    by its mtime, which is what every scanner did before.
  * In the window means: time >= the window's start. There is no end bound (none of the
    scanners has one). A window with no start admits everything.
  * KEEP: the window limits COUNTING, never READING. A scanner that carries state
    forward (a tool call paired with its later result, a reader's context fill, a
    de-dup against an earlier usage snapshot) still feeds every event in order, and asks
    the clock only whether the event it is about to COUNT is in the window.

THE MTIME ACCELERATOR (Window.file_may_hold): a file is skipped unread only when its mtime
is older than the window start minus SKEW_SECONDS. That direction is safe: every event is
appended to its file at or after the moment its timestamp records, so the file's last
write (its mtime) is no earlier than its newest event, and an mtime before the start means
every event in it, dated or carried, is before the start. SKEW_SECONDS (one day) absorbs a
clock difference between the process that stamped the events and the filesystem (a
transcript copied from another machine with its mtime kept). The converse is never used:
a recent mtime says nothing about the age of the events inside (a resumed, copied or
touched file), so a file that passes is read whole and every event is decided by its own
time. Only a file whose mtime was deliberately set EARLIER than its own newest event (a
backdating touch) can be skipped wrongly. There is no tail probe: every admitted file is
read in full.

Library only; no command line. Its test suite (tests/test-transcript-window.py) stays in the
source repo and is not published.
"""
import datetime
import importlib.util
import json
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "baseline_metrics", os.path.join(HERE, "baseline-metrics.py"))
_bm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_bm)

SKEW_SECONDS = 86400
_KEY_SHAPE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\Z")
_MARK_STR = '"timestamp"'
_MARK_BYTES = b'"timestamp"'


def ts_key(value):
    """An event timestamp as a sortable UTC key, or None when it is missing or does not
    parse. baseline-metrics' ts_key trusts any 19+ character string ending in Z (it keeps
    the first 19 characters and parses nothing), so a Z timestamp is parsed here: it must
    be a real date and time with nothing between it and the Z. 2026-99-99T99:99:99Z,
    2026-11-31T12:00:00Z and 2026-12-02T12:00:00garbageZ do not parse, so they take the
    unparseable fallback instead of replacing the carried time with a made-up one."""
    key = _bm.ts_key(value)
    if key is None or not _KEY_SHAPE.match(key):
        return None
    if value.endswith("Z"):
        try:
            moment = datetime.datetime.fromisoformat(value[:-1])
        except ValueError:
            return None
        # an offset before the Z (12:00:00+05:00Z) is not a UTC time either
        if moment.tzinfo is not None or moment.strftime("%Y-%m-%dT%H:%M:%S") != key:
            return None
    return key


_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)


def epoch_key(epoch):
    """Seconds since the epoch as the same UTC key. Built from a timedelta, not
    fromtimestamp(), which refuses a negative epoch on Windows (a window of 36500 days)."""
    try:
        moment = _EPOCH + datetime.timedelta(seconds=epoch)
    except OverflowError:
        moment = datetime.datetime.min if epoch < 0 else datetime.datetime.max
    return moment.strftime("%Y-%m-%dT%H:%M:%S")


class Window(object):
    """[start, no end) on each event's own time. start is epoch seconds, or None for a
    window that admits everything."""

    def __init__(self, start=None):
        self.start = start
        self.start_key = None if start is None else epoch_key(start)

    @classmethod
    def last_days(cls, days, now=None):
        return cls((time.time() if now is None else now) - days * 86400)

    @property
    def bounded(self):
        return self.start is not None

    def admits(self, key):
        """Is an event whose time is this UTC key inside the window? The per-event
        decision: everything a scanner counts passes through here."""
        if self.start_key is None:
            return True
        return key is not None and key >= self.start_key

    def file_may_hold(self, path):
        """The accelerator: False only when the file's mtime is older than the start
        minus SKEW_SECONDS, which proves every event in it is older than the start (see
        the module docstring). An unreadable mtime is read anyway: the scanner's own
        error handling reports it."""
        if self.start is None:
            return True
        try:
            return os.path.getmtime(path) >= self.start - SKEW_SECONDS
        except OSError:
            return True

    def clock(self, path=None):
        return Clock(self, path)


class Clock(object):
    """One file's time, advanced line by line in read order. Feed it EVERY line of the
    file (see() for a parsed event, see_line() for a raw line), then ask admits() about
    the line just fed."""

    def __init__(self, window, path=None):
        self.window = window
        self.path = path
        self.key = None            # time of the last line whose own timestamp parsed
        self._mtime_key = False    # resolved lazily; None when the mtime cannot be read

    def see(self, ev):
        """Advance over one parsed event; return its time (own, carried, or the file's
        mtime when nothing dated came before it)."""
        if isinstance(ev, dict):
            own = ts_key(ev.get("timestamp"))
            if own is not None:
                self.key = own
        return self.now()

    def see_line(self, raw):
        """Advance over one raw line (str or bytes). Returns the parsed event when the
        line was parsed for its timestamp (a dict), else None; a line that does not
        contain the timestamp key at all cannot carry one and is not parsed."""
        mark = _MARK_BYTES if isinstance(raw, bytes) else _MARK_STR
        if mark not in raw:
            return None
        try:
            ev = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(ev, dict):
            return None
        self.see(ev)
        return ev

    def now(self):
        """The time of the line just fed."""
        if self.key is not None:
            return self.key
        return self.resolve(None)

    def resolve(self, key):
        """A recorded time, or the file's mtime in place of None (nothing dated yet)."""
        if key is not None:
            return key
        if self._mtime_key is False:
            self._mtime_key = None
            if self.path is not None:
                try:
                    self._mtime_key = epoch_key(os.path.getmtime(self.path))
                except OSError:
                    pass
        return self._mtime_key

    def admits(self):
        """Is the line just fed in the window?"""
        if not self.window.bounded:
            return True
        return self.window.admits(self.now())

    def admits_time(self, key):
        """Is a time recorded earlier from this clock (self.key at some line, possibly
        None when nothing dated had been seen yet) in the window?"""
        if not self.window.bounded:
            return True
        return self.window.admits(self.resolve(key))
