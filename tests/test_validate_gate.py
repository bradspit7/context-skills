#!/usr/bin/env python
"""Both directions of validate.sh's own checks, run on throwaway fixture repos.

validate.sh is a gate, so its own validation pins both directions: every seeded defect makes it
print that defect's FAIL line and exit 1 (rejects bad), and the clean fixture, which carries the
look-alike each check must let through, passes with exit 0 (accepts good). A third fixture runs the
gate with python and node made unusable and asserts each check that cannot run says so (a SKIPPED
line) instead of going quiet.

The fixtures are minimal repos (a copy of validate.sh, a few skills, a stub script at every path
validate.sh lists as a selftest), never this repo: a gate run takes seconds and cannot recurse into
this test. The seeded files exist only in the temp folder this test removes.

Run:  python tests/test_validate_gate.py   (needs bash on PATH -- git-bash on Windows)
"""
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO = Path(__file__).resolve().parent.parent
GATE_BYTES = (REPO / "validate.sh").read_bytes()
GATE_SRC = GATE_BYTES.decode("utf-8")

try:
    import yaml  # optional: an independent parser to confirm each fixture's premise length
except ImportError:
    yaml = None

passed = failed = 0


def check(cond, name, extra=""):
    global passed, failed
    if cond:
        passed += 1
        print("  PASS %s" % name)
    else:
        failed += 1
        print("  FAIL %s %s" % (name, extra))


def listed_selftests():
    """The paths validate.sh lists in SELFTESTS, read from its source (so a stub exists for each)."""
    m = re.search(r"^SELFTESTS='\n(.*?)^'$", GATE_SRC, re.S | re.M)
    return [ln.strip() for ln in m.group(1).splitlines() if ln.strip()] if m else []


def git_env():
    """This environment minus the variables that would point a child git at another repository."""
    names = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True,
                           text=True).stdout.split()
    drop = {n.upper() for n in names}
    env = {k: v for k, v in os.environ.items() if k.upper() not in drop}
    env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    return env


ENV = git_env()


def have_node():
    try:
        return subprocess.run(["node", "--version"], capture_output=True).returncode == 0
    except OSError:
        return False


HAVE_NODE = have_node()
SELFTESTS = listed_selftests()
# The two paths the seeded run breaks (one fails, one is removed). Placeholders stand in when the
# gate lists fewer than two, so a gate with no list fails those assertions instead of crashing here.
SEL = (SELFTESTS + ["skills/demo/scripts/st-a.sh", "skills/demo/scripts/st-b.py"])[:2]

# ---------------------------------------------------------------------------- fixture content

def wrapped(text):
    """`text` split at spaces into lines of about 70 chars; joining them with one space gives it back."""
    lines = textwrap.wrap(text, 70, break_long_words=False, break_on_hyphens=False)
    assert " ".join(lines) == text, "premise: the wrap must be lossless"
    return lines


def words(n_chars, seed):
    """Plain words (no colon, no #, one em dash) exactly n_chars characters long."""
    s = (seed + " \u2014 ")
    while len(s) < n_chars + 20:
        s += "word%d " % len(s)
    s = s[:n_chars]
    if s.endswith(" "):
        s = s[:-1] + "x"
    return s


def skill(name, desc_yaml, body="# Skill\n\nBody text.\n"):
    return "---\nname: %s\n%s\n---\n\n%s" % (name, desc_yaml, body)


def folded_clip(text):          # value: text + one line break
    return "description: >\n" + "".join("  %s\n" % ln for ln in wrapped(text)).rstrip("\n")


def literal_strip(lines):       # value: the lines joined by line breaks
    return "description: |-\n" + "\n".join("  " + ln for ln in lines)


def dquoted_multi(text):        # value: the lines folded with single spaces
    ls = wrapped(text)
    return 'description: "%s\n%s"' % (ls[0], "\n".join("  " + ln for ln in ls[1:]))


def plain_multi(text):          # value: the lines folded with single spaces
    ls = wrapped(text)
    return "description: %s\n%s" % (ls[0], "\n".join("  " + ln for ln in ls[1:]))


EDGE_TEXT = words(1023, "edge")                  # folded clip: 1023 + the kept line break = 1024
OVER_TEXT = words(1024, "over")                  # 1025: one past the cap
LIT_LINES = wrapped(words(1100, "literal"))      # joined by "\n": the same length as by " "
LIT_LEN = len("\n".join(LIT_LINES))
DQ_TEXT = words(1100, "quoted")
PL_TEXT = words(1100, "plain")

STUB_SH = ('#!/usr/bin/env bash\ncase "${1:-}" in\n  --selftest) echo "SELFTEST PASS (stub)"; exit %d ;;\n'
           'esac\nexit 2\n')
STUB_PY = ('import sys\nif sys.argv[1:] == ["--selftest"]:\n    print("selftest: stub %s")\n'
           '    sys.exit(%d)\nsys.exit(2)\n')


def stub(path, rc=0):
    return STUB_SH % rc if path.endswith(".sh") else STUB_PY % ("PASS" if rc == 0 else "FAIL", rc)


def base_files():
    """The clean fixture: every check has something to look at, and every look-alike is present."""
    names = {"demo", "edge"} | {p.split("/")[1] for p in SELFTESTS}
    files = {
        "validate.sh": GATE_BYTES,
        # README.md documents the token form with an example: exempt from section 9
        "README.md": "Skills: %s\n\nScripts carry tokens such as G#505.\n" % ", ".join(sorted(names)),
        "CLAUDE.md": "Skills: %s\n" % ", ".join(sorted(names)),
        "skills/demo/SKILL.md": skill("demo", "description: Use when testing the gate."),
        # exactly 1024 characters as YAML reads it, one of them a 3-byte em dash: no FAIL
        "skills/edge/SKILL.md": skill("edge", folded_clip(EDGE_TEXT)),
        # a script may keep a provenance token; the docstring names --selftest in prose only
        "scripts/tool_ok.py": '"""A tool. Its sibling runs compare-choices.py --selftest."""\n# G#123: kept\nX = 1\n',
        "rules/form.md": "Tokens look like G#NNN; none is written out here.\n",
        "workflows/ok.workflow.js": "const a = 1;\nmodule.exports = { a };\n",
        "catalog/data.json": b'{\r\n  "crlf": "fine for json"\r\n}\r\n',
        "global/hook-ok": "#!/usr/bin/env bash\necho ok\n",
    }
    for p in SELFTESTS:
        files["skills/%s/SKILL.md" % p.split("/")[1]] = skill(p.split("/")[1], "description: A stub skill.")
        files[p] = stub(p)
    return files


def build(files, root):
    d = Path(tempfile.mkdtemp(prefix="fixture-", dir=str(root)))
    for rel, data in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode("utf-8")
        p.write_bytes(data)
    subprocess.run(["git", "init", "-q", str(d)], check=True, capture_output=True, env=ENV)
    own = subprocess.run(["git", "-C", str(d), "rev-parse", "--absolute-git-dir"], capture_output=True,
                         text=True, env=ENV).stdout.strip()
    assert own and os.path.samefile(own, str(d / ".git")), "premise: the fixture is its own repo"
    subprocess.run(["git", "-C", str(d), "add", "-A"], check=True, capture_output=True, env=ENV)
    return d


def gate(d, env=None):
    r = subprocess.run(["bash", "validate.sh"], cwd=str(d), capture_output=True, env=env or ENV,
                       encoding="utf-8", errors="replace", timeout=300)
    out = r.stdout + r.stderr
    return r.returncode, out, [ln for ln in out.splitlines() if ln.startswith("FAIL ")]


def tail(out):
    return "\n" + "\n".join(out.splitlines()[-25:])


root = Path(tempfile.mkdtemp(prefix="validate-gate-"))
try:
    check(len(SELFTESTS) >= 2, "premise: validate.sh lists at least two selftests", SELFTESTS)
    check(len(EDGE_TEXT) == 1023 and len(OVER_TEXT) == 1024, "premise: boundary texts are 1023 and 1024 chars")
    if yaml is not None:
        for label, fm, want in (("edge", folded_clip(EDGE_TEXT), 1024), ("over", folded_clip(OVER_TEXT), 1025),
                                ("literal", literal_strip(LIT_LINES), LIT_LEN),
                                ("double-quoted", dquoted_multi(DQ_TEXT), 1100),
                                ("plain", plain_multi(PL_TEXT), 1100)):
            # the frontmatter exactly as the fixture file holds it: the block ends with its line break
            front = skill(label, fm).split("---\n")[1]
            got = len(yaml.safe_load(front)["description"])
            check(got == want, "premise: PyYAML reads the %s description as %d chars" % (label, want), got)
    else:
        print("SKIP PyYAML not installed: fixture lengths rest on the hand-computed values alone")

    # -- A. the clean fixture passes, and every look-alike is let through -------------------------
    print("clean fixture (accepts good):")
    rc, out, fails = gate(build(base_files(), root))
    check(rc == 0 and out.rstrip().endswith("validate: PASS"), "clean fixture exits 0 with validate: PASS",
          tail(out))
    check(fails == [], "clean fixture prints no FAIL line", fails)
    check("WARN edge/SKILL.md: description 1024 chars" in out,
          "a 1024-char folded description is counted as exactly 1024 (WARN band, no FAIL)", tail(out))
    for p in SELFTESTS:
        check(("OK   selftest: %s (" % p) in out, "listed selftest ran: %s" % p, tail(out))
    if HAVE_NODE:
        check("SKIPPED" not in out and "check(s) SKIPPED" not in out,
              "nothing is reported skipped when python and node are present", tail(out))
    else:
        print("SKIP node not on PATH: the node --check legs are not exercised on this machine")

    # -- B. each seeded defect prints its own FAIL line ---------------------------------------
    print("seeded defects (rejects bad):")
    files = base_files()
    demo_body = "# Demo\n\nSee G#566 for the reason.\n"
    files["skills/demo/SKILL.md"] = skill("demo", "description: Use when testing the gate.", demo_body)
    demo_line = files["skills/demo/SKILL.md"].split("\n").index("See G#566 for the reason.") + 1
    files.update({
        "skills/over/SKILL.md": skill("over", folded_clip(OVER_TEXT)),
        "skills/lit/SKILL.md": skill("lit", literal_strip(LIT_LINES)),
        "skills/dq/SKILL.md": skill("dq", dquoted_multi(DQ_TEXT)),
        "skills/pl/SKILL.md": skill("pl", plain_multi(PL_TEXT)),
        "skills/unterm/SKILL.md": skill("unterm", 'description: "this value never closes\n  at all'),
        "rules/deep/bad.md": "# Rule\n\nBecause of G#95, do this.\n",
        "workflows/bad.js": "function (\n",
        "workflows/crlf.js": b"const a = 1;\r\nmodule.exports = { a };\r\n",
        "scripts/deep/bad.sh": "#!/usr/bin/env bash\nif then fi\n",
        "upgrade-loop/bad.py": "def broken(:\n    pass\n",
        "global/hook-bad": "#!/usr/bin/env bash\nif then fi\n",
        "agents/run-crlf": b"#!/bin/sh\r\necho hi\r\n",
        SEL[0]: stub(SEL[0], rc=1),
    })
    names = ["demo", "edge", "over", "lit", "dq", "pl", "unterm"] + [p.split("/")[1] for p in SELFTESTS]
    files["README.md"] = "Skills: %s\n" % ", ".join(names)
    files["CLAUDE.md"] = "Skills: %s\n" % ", ".join(names)
    files.pop(SEL[1], None)                          # listed, no longer tracked
    expected = [
        "FAIL over/SKILL.md: description is 1025 chars (>1024) - Claude Code silently unregisters it",
        "FAIL lit/SKILL.md: description is %d chars (>1024) - Claude Code silently unregisters it" % LIT_LEN,
        "FAIL dq/SKILL.md: description is 1100 chars (>1024) - Claude Code silently unregisters it",
        "FAIL pl/SKILL.md: description is 1100 chars (>1024) - Claude Code silently unregisters it",
        "FAIL unterm/SKILL.md: description is a quoted value that never closes - its length cannot be checked",
        "FAIL unresolved instruction reference G#566 at skills/demo/SKILL.md:%d (a private docket token in a published .md)" % demo_line,
        "FAIL unresolved instruction reference G#95 at rules/deep/bad.md:3 (a private docket token in a published .md)",
        "FAIL CRLF line endings: workflows/crlf.js",
        "FAIL CRLF line endings: agents/run-crlf",
        "FAIL bash -n failed: scripts/deep/bad.sh",
        "FAIL bash -n failed: global/hook-bad",
        "FAIL py_compile failed: upgrade-loop/bad.py",
        "FAIL selftest: %s (exit 1)" % SEL[0],
        "FAIL selftest listed in validate.sh is not tracked: %s" % SEL[1],
    ]
    if HAVE_NODE:
        expected.append("FAIL node --check failed: workflows/bad.js")
    rc, out, fails = gate(build(files, root))
    check(rc == 1 and out.rstrip().endswith("validate: FAILED"), "seeded fixture exits 1 with validate: FAILED",
          tail(out))
    for line in expected:
        check(line in fails, line[5:], tail(out))
    extra = [f for f in fails if f not in expected]
    check(extra == [], "no FAIL line beyond the seeded ones (%d expected, %d printed)" % (len(expected), len(fails)),
          extra)

    # -- C. python and node unusable: each check that cannot run says so ----------------------
    print("python and node unusable (visible SKIPPED lines, never silence):")
    fake = root / "fakebin"
    fake.mkdir()
    for exe in ("python", "python3", "node"):
        p = fake / exe
        p.write_bytes(b"#!/bin/sh\nexit 1\n")
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    env = dict(ENV, PATH=str(fake) + os.pathsep + ENV.get("PATH", ""))
    files = base_files()
    files["tests/test_dummy.py"] = "print('never run here')\n"
    files["scripts/newtool.py"] = ('import argparse\nap = argparse.ArgumentParser()\n'
                                   'ap.add_argument("--selftest", action="store_true")\n')
    py_selftests = [p for p in SELFTESTS if p.endswith(".py")]
    sh_selftests = [p for p in SELFTESTS if not p.endswith(".py")]
    n_py = sum(1 for k in files if k.endswith(".py"))
    rc, out, fails = gate(build(files, root), env)
    check(rc == 0 and out.rstrip().endswith("validate: PASS") and fails == [],
          "degraded fixture still passes (a missing tool is not a failure)", tail(out))
    want = ["SKIPPED py_compile: no working python on PATH - %d .py file(s) not compiled" % n_py,
            "SKIPPED node --check: no working node on PATH - 1 .js file(s) not parsed",
            "SKIPPED behavioral tests: no working python on PATH - 1 test file(s) not run"]
    want += ["SKIPPED selftest %s: no working python on PATH" % p for p in py_selftests]
    for line in want:
        check(line in out, line, tail(out))
    for p in sh_selftests:
        check(("OK   selftest: %s (" % p) in out, "a bash selftest still runs without python: %s" % p, tail(out))
    check("UNCLASSIFIED selftest, not run by this gate (list it in SELFTESTS or SELFTESTS_EXCLUDED): "
          "scripts/newtool.py" in out, "a new --selftest script in no list is named UNCLASSIFIED", tail(out))
    check("scripts/tool_ok.py" not in out, "a script naming --selftest only in prose is not flagged", tail(out))
    n_skip = len(want) + 1
    check("%d check(s) SKIPPED, UNVERIFIED or UNCLASSIFIED above: this verdict does not cover them" % n_skip in out,
          "the summary above the verdict counts all %d" % n_skip, tail(out))

    # -- D. under a git hook, a test's own temp repo stays its own ----------------------------
    # A hook exports GIT_DIR / GIT_INDEX_FILE. A test that inherits them and runs git init / add /
    # commit in its temp folder writes into the repository under the gate instead.
    print("gate run with a hook's GIT_DIR and GIT_INDEX_FILE exported:")
    files = base_files()
    files["tests/test_child_repo.py"] = (
        "import os, subprocess, tempfile\n"
        "d = tempfile.mkdtemp()\n"
        "env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t',\n"
        "           GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t')\n"
        "subprocess.run(['git', '-C', d, 'init', '-q'], check=True, env=env)\n"
        "open(os.path.join(d, 'child.txt'), 'w').write('x')\n"
        "subprocess.run(['git', '-C', d, 'add', '-A'], check=True, env=env)\n"
        "subprocess.run(['git', '-C', d, 'commit', '-q', '-m', 'child'], check=True, env=env)\n")
    d = build(files, root)
    subprocess.run(["git", "-C", str(d), "commit", "-q", "-m", "fixture"], check=True, capture_output=True,
                   env=ENV)

    def state():
        """What an inherited GIT_DIR damages: the commit (a child's commit lands here) and core.bare
        (a child's `git init` re-initialises this repo with no work tree, writing core.bare=true)."""
        def g(*a):
            return subprocess.run(["git", "-C", str(d)] + list(a), capture_output=True, text=True,
                                  env=ENV).stdout.strip()
        return {"HEAD": g("rev-parse", "HEAD"), "core.bare": g("config", "--get", "core.bare")}

    before = state()
    hook_env = dict(ENV, GIT_DIR=str(d / ".git"), GIT_INDEX_FILE=str(d / ".git" / "index"))
    rc, out, fails = gate(d, hook_env)
    after = state()
    check(bool(before["HEAD"]) and before["core.bare"] == "false",
          "premise: the fixture has a commit and a work tree to compare against", before)
    check(rc == 0 and "OK   behavioral test: tests/test_child_repo.py" in out,
          "the child test ran and passed under the hook environment", tail(out))
    check(after == before, "the child test's git commands left the repository under the gate untouched",
          "before %s, after %s" % (before, after))

    print("\n%d passed, %d failed" % (passed, failed))
    sys.exit(1 if failed else 0)
finally:
    shutil.rmtree(root, ignore_errors=True)
