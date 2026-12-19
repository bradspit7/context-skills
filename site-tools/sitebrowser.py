#!/usr/bin/env python
"""sitebrowser.py -- the one browser launch the shared website render tools use.

Moved here from one website project's scripts/_browser.py, whose render gates may still carry that
copy until they move here too. Measured 2026-10-15 on a
laptop: the python playwright package imported but its bundled Chromium was missing, so a gate
died at p.chromium.launch with "Executable doesn't exist": exit 1, the code that gate used for a
FINDING. A run that measured nothing read as a verdict.

open_browser(tag, engine="chromium", **launch_kwargs):
  chromium  tries, in order, the bundled Chromium, the installed Chrome (channel="chrome") and the
            installed Edge (channel="msedge");
  webkit    the bundled WebKit build (Safari's engine; installed with
            `python -m playwright install webkit`). There is no installed-browser fallback: on Windows
            nothing else renders with WebKit, so a missing build is INSTRUMENT SUSPECT, never a silent
            Chromium render labelled as Safari (one website project's October option rounds checked iPhone
            profiles in WebKit because Safari renders some layouts differently).
It prints which browser will measure (and why each earlier one did not start) and yields
(browser, label). When playwright will not import, its driver will not start, or no browser starts,
it prints `result: INSTRUMENT SUSPECT` with the fix and yields (None, None); the caller then exits 2,
never 1. Each tool's own controls still run on whichever browser started.

Usage: python sitebrowser.py --selftest   (fake playwright objects; no browser is launched)
"""
import contextlib
import io
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

FIX = {"chromium": "python -m playwright install chromium", "webkit": "python -m playwright install webkit"}
# Tried in this order; the first that starts measures. The labels are what the tools print.
CANDIDATES = {
    "chromium": (("bundled Chromium", {}), ("installed Chrome", {"channel": "chrome"}),
                 ("installed Edge", {"channel": "msedge"})),
    "webkit": (("bundled WebKit", {}),),
}


def _why(e):
    lines = str(e).strip().splitlines()
    return (lines[0] if lines else type(e).__name__)[:160]


def suspect(tag, why, fix):
    print("%s: result: INSTRUMENT SUSPECT - %s; fix: %s -- this is NOT a verdict" % (tag, why, fix))


def launch(p, tag, engine="chromium", **kw):
    """(browser, label) for the first candidate of `engine` that starts, else (None, None) after the
    SUSPECT line."""
    failed = []
    for label, extra in CANDIDATES[engine]:
        try:
            browser = getattr(p, engine).launch(**dict(kw, **extra))
        except Exception as e:  # noqa: BLE001
            failed.append("%s did not start (%s)" % (label, _why(e)))
            continue
        print("%s: browser: %s %s%s" % (tag, label, getattr(browser, "version", "?"),
                                        " -- fallback: " + "; ".join(failed) if failed else ""))
        try:  # playwright's device profiles live on the started driver; a tool emulating a phone reads them here
            browser.site_devices = getattr(p, "devices", {})
        except Exception:  # noqa: BLE001
            pass
        return browser, label
    for f in failed:
        print("%s: %s" % (tag, f))
    suspect(tag, "no browser started (%s)" % ", ".join(label for label, _ in CANDIDATES[engine]), FIX[engine])
    return None, None


@contextlib.contextmanager
def open_browser(tag, _start=None, engine="chromium", **kw):
    """Yield (browser, label), or (None, None) when nothing can measure. `_start` is for the selftest: a
    callable returning a started playwright object (the real one is sync_playwright().start())."""
    if engine not in CANDIDATES:
        raise ValueError("unknown engine %r (known: %s)" % (engine, ", ".join(sorted(CANDIDATES))))
    if _start is None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            suspect(tag, "playwright did not import (%s)" % _why(e), "python -m pip install playwright && " + FIX[engine])
            yield None, None
            return
        _start = lambda: sync_playwright().start()  # noqa: E731
    try:
        pw = _start()
    except Exception as e:  # noqa: BLE001
        suspect(tag, "the playwright driver did not start (%s)" % _why(e),
                "python -m pip install --force-reinstall playwright")
        yield None, None
        return
    browser = None
    try:
        browser, label = launch(pw, tag, engine, **kw)
        yield browser, label
    finally:
        try:
            if browser is not None:
                browser.close()
        finally:
            pw.stop()


class FakeBrowser:
    def __init__(self, channel):
        self.channel, self.version, self.closed = channel, "0.0-fake-" + (channel or "bundled"), False

    def close(self):
        self.closed = True


class FakeEngine:
    def __init__(self, owner, name):
        self.owner, self.name = owner, name

    def launch(self, **kw):
        self.owner.calls.append(dict(kw, engine=self.name))
        channel = kw.get("channel", "")
        if (self.name, channel) not in self.owner.starts:
            raise RuntimeError("BrowserType.launch: Executable doesn't exist at fake\\%s\nlong log line"
                               % (channel or self.name))
        return FakeBrowser(channel)


class FakePlaywright:
    """A started-playwright stand-in: each engine's launch() starts only the (engine, channel) pairs in
    `starts` ('' = the bundled build)."""

    def __init__(self, starts):
        self.starts, self.calls, self.stopped = set(starts), [], False
        self.chromium = FakeEngine(self, "chromium")
        self.webkit = FakeEngine(self, "webkit")

    def stop(self):
        self.stopped = True


def _selftest():
    fails, ran = [], []

    def expect(label, cond):
        print(("PASS " if cond else "FAIL ") + label)
        ran.append(label)
        if not cond:
            fails.append(label)

    def attempt(start, **kw):  # -> (browser, label, captured stdout, error raised out of open_browser or None)
        buf, b, label, err = io.StringIO(), None, None, None
        try:
            with contextlib.redirect_stdout(buf):
                with (open_browser("t", _start=start, **kw) if start else open_browser("t", **kw)) as (b, label):
                    pass
        except Exception as e:  # noqa: BLE001 -- a mutant that lets an error escape must fail a check, not the run
            err = e
        return b, label, buf.getvalue(), err

    def run(starts, **kw):
        fake = FakePlaywright(starts)
        return attempt(lambda: fake, **kw) + (fake,)

    C = lambda ch: ("chromium", ch)  # noqa: E731
    b, label, out, err, fake = run({C(""), C("chrome"), C("msedge")}, headless=True)
    expect("bundled present -> bundled Chromium measures, nothing else is tried",
           err is None and label == "bundled Chromium" and b.channel == "" and len(fake.calls) == 1)
    expect("bundled present -> the browser line names it", "t: browser: bundled Chromium" in out
           and "fallback" not in out)
    expect("the caller's launch kwargs reach every attempt", all(c.get("headless") is True for c in fake.calls))
    b, label, out, err, fake = run({C("chrome"), C("msedge")}, headless=True)
    expect("bundled missing -> installed Chrome measures (the 2026-10-15 laptop case)",
           err is None and label == "installed Chrome" and b.channel == "chrome")
    expect("bundled missing -> the line names installed Chrome AND why the bundled build did not start",
           "t: browser: installed Chrome" in out and "bundled Chromium did not start (BrowserType.launch: "
           "Executable doesn't exist" in out)
    expect("bundled missing -> no SUSPECT line (a fallback that measures is not doubt)",
           err is None and "INSTRUMENT SUSPECT" not in out)
    b, label, out, err, fake = run({C("msedge")}, headless=True)
    expect("bundled + Chrome missing -> installed Edge measures, after Chrome was tried",
           err is None and label == "installed Edge"
           and [c.get("channel", "") for c in fake.calls] == ["", "chrome", "msedge"])
    b, label, out, err, fake = run(set(), headless=True)
    expect("nothing starts -> (None, None), no error escapes", err is None and b is None and label is None)
    expect("nothing starts -> INSTRUMENT SUSPECT with the fix command, NOT a verdict",
           "result: INSTRUMENT SUSPECT" in out and FIX["chromium"] in out and "NOT a verdict" in out)
    expect("nothing starts -> each browser's reason is printed",
           all("%s did not start" % lab in out for lab in ("bundled Chromium", "installed Chrome", "installed Edge")))
    expect("nothing starts -> the playwright driver is still stopped", fake.stopped)
    b, label, out, err, fake = run({C("")})
    expect("the started browser is closed when the block ends", err is None and b.closed and fake.stopped)

    b, label, out, err, fake = run({("webkit", ""), C("")}, engine="webkit")
    expect("webkit -> the bundled WebKit build measures, launched through playwright's webkit",
           err is None and label == "bundled WebKit" and [c["engine"] for c in fake.calls] == ["webkit"])
    b, label, out, err, fake = run({C(""), C("chrome"), C("msedge")}, engine="webkit")
    expect("webkit missing -> INSTRUMENT SUSPECT naming the webkit install, never a Chromium stand-in",
           err is None and b is None and "INSTRUMENT SUSPECT" in out and FIX["webkit"] in out
           and all(c["engine"] == "webkit" for c in fake.calls))
    b, label, out, err = attempt(lambda: FakePlaywright(set()), engine="gecko")
    expect("an unknown engine is refused, never a default", isinstance(err, ValueError))

    def no_driver():
        raise RuntimeError("driver exited")
    b, label, out, err = attempt(no_driver)
    expect("a driver that will not start -> (None, None) + INSTRUMENT SUSPECT",
           err is None and b is None and "INSTRUMENT SUSPECT" in out)
    saved = sys.modules.get("playwright.sync_api", "absent")
    sys.modules["playwright.sync_api"] = None  # makes `from playwright.sync_api import ...` raise ImportError
    try:
        b, label, out, err = attempt(None)
    finally:
        if saved == "absent":
            del sys.modules["playwright.sync_api"]
        else:
            sys.modules["playwright.sync_api"] = saved
    expect("playwright will not import -> (None, None) + INSTRUMENT SUSPECT naming pip install",
           err is None and b is None and "INSTRUMENT SUSPECT" in out and "pip install playwright" in out)
    print("sitebrowser selftest: %d failure(s) (%d cases)" % (len(fails), len(ran)))
    return 1 if fails else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv[1:]:
        sys.exit(_selftest())
    if "--help" in sys.argv[1:] or "-h" in sys.argv[1:]:
        print(__doc__)
        sys.exit(0)
    print("sitebrowser.py is a shared helper module -- run with --selftest", file=sys.stderr)
    sys.exit(64)
