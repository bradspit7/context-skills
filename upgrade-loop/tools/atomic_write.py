#!/usr/bin/env python3
"""Write a file without ever truncating the real one. One definition, several consumers.

WHY THIS EXISTS (ingested 2026-09-08 as G#651, measured on a website project 2026-08-18):
a `"w"`-mode open TRUNCATES AT OPEN, before any of your content is written. So every
failure between open and close -- an encoding error, a disk-full, a KeyboardInterrupt, a
TypeError in an f-string -- is a TOTAL-LOSS event on the target. Measured there: a one-line
edit to a 248 KB docket raised `UnicodeEncodeError` mid-write and left the file at ZERO
BYTES, 147 rows gone; the traceback named the encoding bug and said nothing about the
destruction, so the natural next action (fix the escape, re-run) had no reason to suspect
an empty target.

It defeats the obvious defences: a try/except around the write is too late (truncation
already happened), checking the content beforehand is irrelevant (the content is fine, the
WRITE fails), and asserting the result afterwards is detection, not prevention.

The window scales with the value of the file: the bigger and more hand-curated the
artifact, the longer serialization takes and the more code runs inside the window.

THIS REPO'S OWN EXPOSURE, which is why it is a module rather than a note: `rotate-docket.py`
and `file-row.py` both rewrite `roadmap.md` -- 866 KB and 603 hand-curated rows at the time
this was written -- with `Path.write_text()`, which is exactly the truncating pattern.

Being in git narrows the loss; it does not remove it. Recovery via `git checkout` works only
if the file is tracked AND has no uncommitted changes -- and in a session that has already
edited the docket, that second condition is false.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def atomic_write_text(path, text, encoding="utf-8", verify=True):
    """Serialize to a temp sibling, read it back, then os.replace() onto the target.

    The real file is not opened for writing at any point, so every failure path leaves it
    byte-identical to how it started. `os.replace` is atomic on POSIX and Windows.

    verify=True re-reads the temp and asserts it round-trips, so a silent short write or an
    encoding substitution is caught while the original is still intact -- prevention rather
    than the after-the-fact detection that a post-write check gives you.
    """
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp-atomic")
    try:
        # newline IS A LITERAL, deliberately, not a parameter: this estate writes LF
        # everywhere and a caller-supplied newline made this call UNDECIDABLE to
        # tests/lint-text-mode-repo-write.py, which would then have needed a standing
        # exemption. Removing the knob is narrower than adjudicating one (G#384), and no
        # caller wanted it.
        with open(tmp, "w", encoding=encoding, newline="\n") as fh:
            fh.write(text)
        if verify:
            back = open(tmp, encoding=encoding, newline="").read()
            if back.replace("\r\n", "\n") != text.replace("\r\n", "\n"):
                raise IOError(
                    "atomic_write_text: temp file did not round-trip (%d chars written, "
                    "%d read back) -- target %s left untouched" % (len(text), len(back), path))
        os.replace(tmp, path)
    finally:
        # A failed run must not leave a stray sibling; os.replace consumed it on success.
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
    return len(text)


def _selftest():
    import tempfile
    ok = True

    def expect(name, cond):
        nonlocal ok
        print("%s %s" % ("PASS" if cond else "FAIL", name))
        ok = ok and cond

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "target.md"
        p.write_text("ORIGINAL CONTENT\n", encoding="utf-8")
        atomic_write_text(p, "new content\n")
        expect("writes the new content", p.read_text(encoding="utf-8") == "new content\n")
        expect("leaves no temp sibling", not list(Path(td).glob("*.tmp-atomic")))

        # DISCRIMINATING: the whole point. A mid-write failure must leave the ORIGINAL intact,
        # where a `w`-mode open on the real file would have left it at zero bytes.
        p.write_text("PRECIOUS 248KB OF DOCKET\n", encoding="utf-8")
        lone_surrogate = "\ud83d"          # the exact shape that destroyed the measured file
        try:
            atomic_write_text(p, "prefix " + lone_surrogate + " suffix")
            raised = False
        except (UnicodeEncodeError, UnicodeError):
            raised = True
        expect("DISCRIMINATING: a mid-write encoding failure still RAISES", raised)
        expect("DISCRIMINATING: and the ORIGINAL is untouched (this is the whole rule)",
               p.read_text(encoding="utf-8") == "PRECIOUS 248KB OF DOCKET\n")
        expect("no temp sibling survives the failure",
               not list(Path(td).glob("*.tmp-atomic")))

        # Control: prove the naive pattern really does destroy, so the guard above is not
        # asserting a property the failure mode never had (G#416 -- silence the other arm).
        q = Path(td) / "naive.md"
        q.write_text("PRECIOUS\n", encoding="utf-8")
        try:
            with open(q, "w", encoding="utf-8") as fh:
                fh.write("prefix " + lone_surrogate + " suffix")
        except (UnicodeEncodeError, UnicodeError):
            pass
        expect("CONTROL: the naive `w` open DOES destroy the file (0 bytes)",
               q.stat().st_size == 0)

        # newline= is honoured (the docket is written LF-only on Windows)
        r = Path(td) / "nl.md"
        atomic_write_text(r, "a\nb\n")
        expect("always writes LF, never CRLF, even on Windows",
               open(r, "rb").read() == b"a\nb\n")

    print()
    print("selftest: %s" % ("ALL GREEN" if ok else "FAILURES"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(_selftest())
