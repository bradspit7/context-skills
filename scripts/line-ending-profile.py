#!/usr/bin/env python3
r"""line-ending-profile.py -- count LONE carriage returns (a CR not followed by LF) in every
tracked text file, and compare the counts against a committed per-project baseline.

THE INCIDENT (a project, 2026-09-19). On Windows, patching a CRLF file with text.split("\n")
leaves every element ending in a bare "\r"; appending to one of those elements strands that
CR in the MIDDLE of a line. Content assertions, greps, diffs and parsers all still pass, and
a universal-newline read even turns the stranded CR into an extra line break. Only a
byte-level count of CRs that are NOT part of a CRLF shows it. The same estate also hit a
mixed-ending file (one line CRLF, its neighbour bare LF).

VERDICT-BEARING: the lone-CR count per file, and nothing else. CRLF and bare-LF counts are
printed beside a finding (and mixed files are listed with --verbose) but never change the
exit code -- a repo may legitimately be CRLF.

THE BASELINE (<repo>/.line-ending-baseline.json, or --baseline) maps path -> lone-CR count
and holds only non-zero entries. A file whose count differs from its entry (absent = 0) is
a finding in BOTH directions: an increase is the bug; a decrease means the baseline is
stale and must be refreshed deliberately with --write-baseline. That is also how a file
that legitimately keeps a lone CR is accepted. A baseline entry the scan did not reach
(deleted, renamed, now non-text) is reported as STALE-BASELINE.

WHICH FILES. Tracked files only, enumerated by git itself (`git ls-files --eol -z`), never
by a glob or os.walk: on Windows git pathspecs are case-sensitive and the filesystem is not.
The WORKING-TREE bytes are counted, never the index blob. A file git treats as not-text is
skipped and COUNTED, never silently dropped:
  attribute -text (the `binary` macro included)  -> skipped
  attribute text / text eol=lf / text eol=crlf   -> always scanned
  attribute unset, or text=auto                  -> the content decides, by git's own binary
      rule (a NUL byte, or more than 1 control byte per 128 printable ones) MINUS its
      lone-CR clause. Git calls ANY file holding a lone CR binary, so a skip keyed on git's
      verdict (`i/-text`, `w/-text`) would skip exactly the files this check exists to catch.

EXIT CODES: 0 clean; 1 findings; 2 INVALID -- not a git repo, git output not understood,
baseline missing or unparseable, a tracked text file could not be read, or ZERO files
scanned (a check that scanned nothing must never print clean).

usage:
  python line-ending-profile.py [--repo DIR] [--baseline FILE] [--verbose]
  python line-ending-profile.py [--repo DIR] [--baseline FILE] --write-baseline
  python line-ending-profile.py --selftest
"""
import argparse
import collections
import json
import os
import re
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASELINE_NAME = ".line-ending-baseline.json"

# `git ls-files --eol` prints a CLOSED set of attribute strings (convert.c,
# get_convert_attr_ascii). Anything outside it means git changed under us -> INVALID.
ATTR_STATE = {
    "-text": "skip",
    "text": "text", "text eol=lf": "text", "text eol=crlf": "text",
    "": "auto", "text=auto": "auto", "text=auto eol=lf": "auto", "text=auto eol=crlf": "auto",
}

SKIP_ATTR = "attr -text"
SKIP_BINARY = "binary content"
SKIP_NOT_REGULAR = "symlink or submodule"
SKIP_ABSENT = "missing from working tree"

# git's gather_stats(): bytes below 32 other than BS, HT, FF and ESC are "nonprintable"
# (CR and LF are counted separately), and so is DEL.
_NONPRINT = [c for c in range(32) if c not in (8, 9, 10, 12, 13, 27)] + [127]
_LONE_CR = re.compile(rb"\r(?!\n)")

Counts = collections.namedtuple("Counts", "lone crlf lf line byte")


class GitError(Exception):
    pass


class BaselineError(Exception):
    pass


# ---------------------------------------------------------------- byte-level counting

def lone_cr_count(data):
    """CRs not immediately followed by LF. (A CRLF pair cannot overlap itself.)"""
    return data.count(b"\r") - data.count(b"\r\n")


def first_lone_cr(data):
    """(1-based LF-counted line, byte offset) of the first lone CR, or None."""
    m = _LONE_CR.search(data)
    if m is None:
        return None
    return data.count(b"\n", 0, m.start()) + 1, m.start()


def profile_bytes(data):
    crlf = data.count(b"\r\n")
    first = first_lone_cr(data) or (None, None)
    return Counts(lone_cr_count(data), crlf, data.count(b"\n") - crlf, first[0], first[1])


def looks_binary(data):
    """git's convert_is_binary() MINUS its lone-CR clause (see the module docstring)."""
    if b"\0" in data:
        return True
    nonprint = sum(data.count(bytes((c,))) for c in _NONPRINT)
    printable = len(data) - nonprint - data.count(b"\r") - data.count(b"\n")
    if data.endswith(b"\x1a"):  # git: a trailing DOS end-of-file byte is not counted
        nonprint -= 1
    return (printable >> 7) < nonprint


# ---------------------------------------------------------------- git enumeration

def _git(repo, *args):
    try:
        p = subprocess.run(["git", "-C", repo, *args], capture_output=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError("could not run git: %s" % exc)
    if p.returncode != 0:
        raise GitError("`git %s` failed in %s: %s" % (
            " ".join(args), repo, p.stderr.decode("utf-8", "replace").strip()))
    return p.stdout


def repo_top(repo):
    top = _git(repo, "rev-parse", "--show-toplevel").decode("utf-8", "replace").strip()
    if not top:
        raise GitError("%s is not inside a git working tree" % repo)
    return top


def parse_eol_records(raw):
    """[(path, index_eol, worktree_eol, attr)] from `git ls-files --eol -z` bytes.

    A record is "i/<x> w/<y> attr/<a>", space-padded, then a TAB, then the path verbatim.
    <x> or <y> is empty for a non-regular entry; <a> may hold a space ("text eol=lf")."""
    out = []
    for rec in raw.split(b"\0"):
        if not rec:
            continue
        meta, tab, path = rec.partition(b"\t")
        f = meta.decode("ascii", "replace").split()
        if not (tab and path and len(f) >= 3 and f[0].startswith("i/")
                and f[1].startswith("w/") and f[2].startswith("attr/")):
            raise ValueError("unparseable `git ls-files --eol` record: %r" % rec[:120])
        attr = " ".join(f[2:])[len("attr/"):]
        out.append((path.decode("utf-8", "surrogateescape"), f[0][2:], f[1][2:], attr))
    return out


def attr_state(attr):
    """'skip', 'text' or 'auto' for one of git's attribute strings."""
    if attr not in ATTR_STATE:
        raise ValueError("unknown text attribute %r from `git ls-files --eol`" % attr)
    return ATTR_STATE[attr]


def scan(top):
    """(profile {path: Counts}, skipped {path: reason}, unreadable [(path, error)])."""
    profile, skipped, unreadable = {}, {}, []
    for path, i_eol, w_eol, attr in parse_eol_records(_git(top, "ls-files", "--eol", "-z")):
        state = attr_state(attr)
        if not i_eol:
            skipped[path] = SKIP_NOT_REGULAR
            continue
        if not w_eol:
            skipped[path] = SKIP_ABSENT
            continue
        if state == "skip":
            skipped[path] = SKIP_ATTR
            continue
        try:
            with open(os.path.join(top, path), "rb") as fh:
                data = fh.read(8000)
                if state == "auto" and b"\0" in data:  # git's own NUL probe window:
                    skipped[path] = SKIP_BINARY        # a big binary is never read whole
                    continue
                data += fh.read()
        except OSError as exc:
            unreadable.append((path, str(exc)))
            continue
        if state == "auto" and looks_binary(data):
            skipped[path] = SKIP_BINARY
            continue
        profile[path] = profile_bytes(data)
    return profile, skipped, unreadable


# ---------------------------------------------------------------- baseline

def parse_baseline(raw):
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise BaselineError("is unparseable (%s)" % exc)
    if not isinstance(obj, dict):
        raise BaselineError("is not a JSON object of path -> lone-CR count")
    for path, n in obj.items():
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise BaselineError("entry %r must be a positive integer (only files with a "
                                "non-zero lone-CR count belong in it), got %r" % (path, n))
    return obj


def load_baseline(path):
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except FileNotFoundError:
        raise BaselineError("is missing")
    except OSError as exc:
        raise BaselineError("could not be read (%s)" % exc)
    return parse_baseline(raw)


def render_baseline(entries):
    return (json.dumps(entries, indent=2, sort_keys=True) + "\n").encode("utf-8")


def write_baseline(path, entries):
    # Binary mode: text mode would translate "\n" to CRLF on Windows.
    with open(path, "wb") as fh:
        fh.write(render_baseline(entries))


def compare(profile, skipped, baseline):
    """Finding lines, both directions, sorted by path."""
    out = []
    for path in sorted(set(profile) | set(baseline)):
        want = baseline.get(path, 0)
        if path not in profile:
            out.append("STALE-BASELINE %s baseline=%d (not scanned: %s) -- refresh it with "
                       "--write-baseline" % (path, want, skipped.get(path, "not tracked")))
            continue
        c = profile[path]
        if c.lone != want:
            why = ("increase: a CR is stranded mid-line" if c.lone > want else
                   "decrease: the baseline is stale; refresh it deliberately with --write-baseline")
            out.append("LONE-CR %s baseline=%d now=%d line=%s byte=%s crlf=%d lf=%d -- %s" % (
                path, want, c.lone, c.line or "-", "-" if c.byte is None else c.byte,
                c.crlf, c.lf, why))
    return out


def denominator(profile, skipped, entries):
    line = "scanned %d text file(s); skipped %d non-text; baseline entries %s" % (
        len(profile), len(skipped), entries)
    reasons = collections.Counter(skipped.values())
    if reasons:
        line += "\n  skipped by reason: " + ", ".join(
            "%s=%d" % (r, reasons[r]) for r in sorted(reasons))
    return line


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(prog="line-ending-profile.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".", help="any directory inside the repo (default: .)")
    ap.add_argument("--baseline", help="baseline JSON (default: <repo top>/%s)" % BASELINE_NAME)
    ap.add_argument("--write-baseline", action="store_true",
                    help="write the current profile as the baseline, then exit 0")
    ap.add_argument("--verbose", action="store_true", help="also list mixed CRLF/LF files")
    ap.add_argument("--selftest", action="store_true", help="run the built-in cases")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()

    try:
        top = repo_top(args.repo)
        profile, skipped, unreadable = scan(top)
    except (GitError, ValueError) as exc:
        print("INVALID: %s" % exc)
        return 2
    baseline_path = os.path.normpath(args.baseline or os.path.join(top, BASELINE_NAME))

    for path, err in unreadable:
        print("UNREADABLE %s: %s" % (path, err))
    if unreadable or not profile:
        print(denominator(profile, skipped, "UNKNOWN"))
        print("INVALID: %s" % (
            "%d tracked text file(s) could not be read, so the check did not cover them"
            % len(unreadable) if unreadable else
            "scanned zero text files -- a check that scanned nothing cannot report clean"))
        return 2

    if args.write_baseline:
        entries = {p: c.lone for p, c in profile.items() if c.lone}
        write_baseline(baseline_path, entries)
        for p in sorted(entries):
            print("BASELINE %s lone=%d line=%s" % (p, entries[p], profile[p].line))
        print(denominator(profile, skipped, len(entries)))
        print("WROTE %s -- review the entries above, then commit it" % baseline_path)
        return 0

    try:
        baseline = load_baseline(baseline_path)
    except BaselineError as exc:
        print(denominator(profile, skipped, "UNKNOWN"))
        print("INVALID: baseline %s %s -- run line-ending-profile.py --write-baseline once, "
              "review it, and commit it" % (baseline_path, exc))
        return 2

    findings = compare(profile, skipped, baseline)
    for f in findings:
        print(f)
    mixed = sorted(p for p, c in profile.items() if c.crlf and c.lf)
    if mixed:
        print("note: %d file(s) mix CRLF and bare LF endings (informational, not "
              "verdict-bearing%s)" % (len(mixed), "" if args.verbose else "; --verbose lists them"))
        if args.verbose:
            for p in mixed:
                print("  MIXED %s crlf=%d lf=%d" % (p, profile[p].crlf, profile[p].lf))
    print(denominator(profile, skipped, len(baseline)))
    if findings:
        print("FINDINGS: %d file(s) differ from the baseline" % len(findings))
        return 1
    print("CLEAN")
    return 0


# ---------------------------------------------------------------- selftest

def selftest():
    res = []

    def t(name, cond):
        res.append((name, bool(cond)))

    t("CRLF only -> 0 lone", lone_cr_count(b"a\r\nb\r\n") == 0)
    t("bare CR mid-line -> 1", lone_cr_count(b"a\rb\n") == 1)
    t("CR CR LF -> 1 (the first CR is lone)", lone_cr_count(b"a\r\r\n") == 1)
    t("CR at end of file -> 1", lone_cr_count(b"a\r") == 1)
    t("LF CR -> 1", lone_cr_count(b"a\n\rb") == 1)
    t("empty -> 0", lone_cr_count(b"") == 0)

    crlf = b"one\r\ntwo\r\nthree\r\nfour\r\n"
    parts = crlf.decode().split("\n")
    parts[1] += " PATCHED"
    broken = "\n".join(parts).encode()
    t("incident: split-newline patch strands exactly one lone CR", lone_cr_count(broken) == 1)
    t("incident: a content check is blind (string present, LF count unchanged)",
      b" PATCHED" in broken and broken.count(b"\n") == crlf.count(b"\n"))
    t("incident: first lone CR is reported on the patched line",
      first_lone_cr(broken) == (2, broken.index(b"\r PATCHED")))
    lines = crlf.decode().splitlines(keepends=True)
    body = lines[1].rstrip("\r\n")
    lines[1] = body + " PATCHED" + lines[1][len(body):]
    good = "".join(lines).encode()
    t("splitlines(keepends=True) edit leaves zero lone CRs",
      b" PATCHED" in good and lone_cr_count(good) == 0)
    t("profile_bytes counts crlf and bare lf", profile_bytes(b"a\r\nb\nc\rd\n")[:3] == (1, 1, 2))

    t("NUL -> binary", looks_binary(b"a\0b"))
    t("lone CRs alone never make a file binary", not looks_binary(b"x\ry\rz\n" * 50))
    t("control bytes over 1/128 of printable -> binary", looks_binary(b"\x01\x01" + b"a" * 100))
    t("control bytes at 1/128 of printable -> text", not looks_binary(b"a" * 1280 + b"\x01" * 10))
    t("trailing DOS EOF byte is not counted", not looks_binary(b"a" * 10 + b"\x1a"))

    raw = (b"i/lf    w/crlf  attr/text=auto eol=lf \tdir/a b.txt\0"
           b"i/      w/      attr/                 \tsub\0")
    t("ls-files --eol records parse (padding, spaced attr, empty fields)",
      parse_eol_records(raw) == [("dir/a b.txt", "lf", "crlf", "text=auto eol=lf"),
                                 ("sub", "", "", "")])
    try:
        parse_eol_records(b"garbage without a tab\0")
        t("a malformed record raises", False)
    except ValueError:
        t("a malformed record raises", True)
    t("attr states", [attr_state(a) for a in ("-text", "text eol=crlf", "", "text=auto")]
      == ["skip", "text", "auto", "auto"])
    try:
        attr_state("text=bogus")
        t("an unknown attribute string raises", False)
    except ValueError:
        t("an unknown attribute string raises", True)

    def finds(found, prefix):  # exactly one finding, with this prefix -- never an IndexError
        return len(found) == 1 and found[0].startswith(prefix)

    one = Counts(1, 3, 0, 2, 9)
    zero = Counts(0, 3, 0, None, None)
    t("increase is a finding",
      finds(compare({"a": one}, {}, {}), "LONE-CR a baseline=0 now=1 line=2"))
    t("decrease is a finding",
      finds(compare({"a": zero}, {}, {"a": 2}), "LONE-CR a baseline=2 now=0 line=-"))
    t("equal is clean", compare({"a": one, "b": zero}, {}, {"a": 1}) == [])
    t("a baseline path the scan did not reach is stale",
      finds(compare({}, {"g": SKIP_ATTR}, {"g": 1}), "STALE-BASELINE g baseline=1"))

    t("baseline parses (BOM tolerated)", parse_baseline(b'\xef\xbb\xbf{"a": 2}') == {"a": 2})
    for bad in (b'{"a": 0}', b'{"a": true}', b'{"a": "1"}', b"[1]", b"{nope"):
        try:
            parse_baseline(bad)
            t("bad baseline %r is refused" % bad, False)
        except BaselineError:
            t("bad baseline %r is refused" % bad, True)
    t("rendered baseline is sorted, LF-only",
      render_baseline({"b": 1, "a": 2}) == b'{\n  "a": 2,\n  "b": 1\n}\n')
    try:
        __doc__.encode("ascii")
        t("module docstring (--help text) is pure ASCII", True)
    except UnicodeEncodeError:
        t("module docstring (--help text) is pure ASCII", False)

    npass = sum(ok for _, ok in res)
    for name, ok in res:
        print("%s  %s" % ("PASS" if ok else "FAIL", name))
    print("%d pass / %d fail" % (npass, len(res) - npass))
    return 0 if npass and npass == len(res) else 1


if __name__ == "__main__":
    sys.exit(main())
