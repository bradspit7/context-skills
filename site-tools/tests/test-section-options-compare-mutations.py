#!/usr/bin/env python
"""Mutation battery for section-options-compare.py: each guard its selftest claims is watched FAILING.

Every mutant re-introduces one defect the writer exists to prevent (a changed copy served, a page carrying the
section twice counted as a rollout page, a user caution cut, an id found in a data-id / comment / script text,
a lone surrogate crashing the digest, a frame shown unwidened, a stylesheet test that trusts a basename, a print-only
or a disabled link, a replace_text counted byte for byte where compare-choices ignores line endings; and, from
2026-11-12, Codex's folder outside the repo left where it is, its copy counting a text file's line
endings or ignoring a binary's CR bytes, leaving an unchanged page to the base, copying an identical file, keeping an
earlier run's copy, taking any choice id, copying a folder already inside the repo, or passing a missing folder on;
and, from Codex 20261112-191800-5090e0, removing the earlier copy before the new one is staged, leaving a failed
stage behind, or leaving an absolute map target pointing at the original folder). The writer and the files it imports are copied with sitetools.private_copy() into a fresh
folder that also holds compare-choices.py one level up (where the installed layout puts it), the COPY is mutated,
and the copy's own --selftest must fail with exactly the named cases and nothing else. The installed
~/.claude/site-tools/ and the checkout are never written. compare-choices.py comes from the repo's
skills/design-variants/scripts/. The central tooling repo's tests/test-section-options-mutations.py runs this
(glob).

  python site-tools/tests/test-section-options-compare-mutations.py
  python site-tools/tests/test-section-options-compare-mutations.py --only "replace_text counted byte for byte"

--only <substring> (repeatable) runs only the mutants whose name holds it; both baselines still run. A value that
names no mutant, or any other argument, exits 2 before anything runs.

Exit 0 when every mutant is killed and both baselines (an unmutated copy, before and after) are green.
"""
import os
import shutil
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

TESTS = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(TESTS)
REPO_SCRIPTS = os.path.join(os.path.dirname(SITE), "skills", "design-variants", "scripts")
sys.path.insert(0, SITE)
import sitetools  # noqa: E402

TOOL = "section-options-compare.py"
COPY = [os.path.join(SITE, f) for f in (TOOL, "section-options-measure.py", "sitetools.py", "roster.json",
                                        "sitebrowser.py", "harden-fragment-css.py")]
NODE = bool(shutil.which("node"))

OLD_SCAN = "        return len(id_scan(html_text, replace_id))\n"
# The replace_text count with line endings ignored (2026-11-02). Its escapes are built from chr(92), so
# no tool that rewrites escapes in what it writes can turn them into the characters themselves.
BS = chr(92)
CRLF_LIT, LF_LIT = '"' + BS + "r" + BS + 'n"', '"' + BS + 'n"'
NORMALISED_COUNT = ("    return html_text.replace(%s, %s).count(replace_text.replace(%s, %s))\n"
                    % (CRLF_LIT, LF_LIT, CRLF_LIT, LF_LIT))
REGEX_SCAN = ('        return len(re.findall(r"""\\bid\\s*=\\s*(["\']?)%s\\1(?=[\\s>/])""" % re.escape(replace_id), '
              'html_text))\n')

# (name, exact source text, replacement, label prefixes of the selftest cases that must FAIL)
MUTANTS = [
    ("the digest check is skipped (a changed copy is served)",
     "    if got != want:\n", "    if False:\n",
     ["a digest mismatch (a changed copy) refuses", "a one-letter drift in the copy is caught"]),
    ("a page carrying the section twice counts as a rollout page",
     "!= 1:\n                continue", "< 1:\n                continue",
     ["rolloutPages lists every page", "a _so.page that carries the id twice refuses"]),
    ("the user caution is dropped under the word cap",
     'return " ".join(pw + cw), cut', 'return " ".join(pw), cut',
     ["a long pitch gives way and the caution is kept whole", "the caution survives the word cap"]),
    ("the element is found by a regex over the whole text (Codex 20261101-203844-4bb4ff #1)",
     OLD_SCAN, REGEX_SCAN,
     ["element scan: a data-id", "element scan: an id in a comment", "element scan: an uppercase ID",
      "element scan: a character reference", "element scan: an id inside script text"]),
    ("a class merely containing the host's name counts as the host",
     "any(self.host in cls for _, cls in self.stack)", 'any(self.host in " ".join(cls) for _, cls in self.stack)',
     ["host scan: a class merely containing"]),
    ("a lone surrogate is written raw (Codex #9)",
     None, None,  # filled from the file: the canonical() return line
     ["canonical() escapes a lone surrogate", "a lone surrogate no longer crashes the digest"]
     + (["node's JSON.stringify and canonical() agree"] if NODE else [])),
    ("a shown page with no host is not checked (Codex #5)",
     "            if found != [True]:\n", "            if False:\n",
     ["port wrap: a shown page with no host"]),
    ("replace_text counted byte for byte (2026-11-02: compare-choices ignores line endings)",
     NORMALISED_COUNT, "    return html_text.count(replace_text)\n",
     ["line endings: a CRLF page counts an LF replace_text once",
      "line endings: an LF page counts a CRLF replace_text once",
      "line endings: the block once in CRLF and once in LF counts 2",
      "line endings: rollout_pages lists a CRLF page for a CRLF replace_text"]),
    # 2026-11-12 (a device switch): a folder choice outside the repo is copied into the run.
    ("a folder choice outside the repo is left where it is (the run serves on the building machine only)",
     '        if c.get("kind") == "folder":\n            cp = folder_copy(c, top, sha, site_root, out_dir)\n'
     "            if cp is not None:\n                copies.append(cp)\n            continue\n",
     '        if c.get("kind") == "folder":\n            continue\n',
     # Codex 20261112-191800-5090e0's two cases run through the copy as well: with nothing copied there is no copy to
     # fail half way (the run passes where it must refuse), and the absolute map target's run is checked with the
     # folder still outside the repo, which compare-choices' check names
     ["codex: the choice names its copy", "codex: a page is copied", "codex: Codex's page", "codex: a file the base lacks",
      "codex: a binary differing only in CR bytes", "codex: the copy holds exactly",
      "codex: with Codex's run folder gone", "codex: a re-run replaces", "codex: a re-run whose copy fails half way",
      "codex: a map target written as an absolute path", "codex: a folder inside the repo",
      "codex: a missing folder", "codex: a choice id"]),
    ("a text file's line endings counted (a CRLF checkout's stylesheet copied for nothing)",
     "_lf(old) == _lf(data)", "old == data",
     ["codex: a stylesheet differing only in line endings", "codex: the copy holds exactly"]),
    ("line endings ignored on every file (a binary's CR bytes taken for line endings)",
     "f.lower().endswith(TEXT_EXT) and _lf(old)", "True and _lf(old)",
     ["codex: a binary differing only in CR bytes", "codex: the copy holds exactly"]),
    ("a page copied only when it changed (its frame served from the base)",
     "        if f.lower().endswith(PAGE_EXT) or f in named:\n", "        if f in named:\n",
     ["codex: a page is copied", "codex: the copy holds exactly"]),
    ("a file identical to the base copied anyway",
     "old == data or (", "False or (",
     ["codex: a binary identical to the base", "codex: the copy holds exactly"]),
    # The copy is staged and then moved into place (Codex 20261112-191800-5090e0 #1), so the defect now lives where the
    # stage replaces the earlier copy: merged over it, every file the new run lacks stays and is served.
    ("an earlier run's copy kept under the new one (a stale file served)",
     '        if os.path.isdir(cp["dest"]):\n            shutil.rmtree(cp["dest"])\n        os.replace(stage, cp["dest"])\n',
     '        shutil.copytree(stage, cp["dest"], dirs_exist_ok=True)\n        shutil.rmtree(stage)\n',
     ["codex: a re-run replaces"]),
    ("any choice id names the copy (../x lands outside the run)",
     "    if not isinstance(cid, str) or not CHOICE_ID.fullmatch(cid):\n", "    if not isinstance(cid, str):\n",
     ["codex: a choice id"]),
    ("a folder inside the repo copied too",
     "    if within(src, top):\n", "    if False:\n",
     ["codex: a folder inside the repo"]),
    ("a missing folder passes on to compare-choices (compare.json written over it)",
     "    if not os.path.isdir(src):\n", "    if False:\n",
     ["codex: a missing folder"]),
    # Codex 20261112-191800-5090e0 on the landing (d7a8887): #1 and #2.
    ("the earlier copy removed before the new one is staged (a failed re-run leaves a half copy)",
     "            staged.append(stage)\n",
     '            staged.append(stage)\n            if os.path.isdir(cp["dest"]):\n                shutil.rmtree(cp["dest"])\n',
     ["codex: a re-run whose copy fails half way"]),
    ("a failed stage left behind",
     "            shutil.rmtree(stage, ignore_errors=True)\n", "            pass\n",
     ["codex: a failed re-run leaves no staging folder"]),
    ("an absolute map target inside the folder left pointing at the original",
     "            if t and os.path.isabs(t) and within(t, src):\n", "            if False:\n",
     ["codex: a map target written as an absolute path"]),
]
if NODE:
    MUTANTS += [
        ("the frame trusts a print-only or a disabled link (Codex #4)",
         '"if(l.disabled||(l.media&&!window.matchMedia(l.media).matches))return false;var u;"', '"var u;"',
         ["frame script: a print-only link", "frame script: a disabled link"]),
        ("the frame compares stylesheet basenames (Codex #4)",
         None, '"return u.pathname.replace(/^.*\\\\//,\'\')===S.replace(/^.*\\\\//,\'\');});"',
         ["frame script: a same-named sheet in another folder"]),
    ]


def resolve(src):
    """Fill the anchors that are read from the file (escape-heavy lines are never retyped)."""
    out = []
    for name, old, new, expect in MUTANTS:
        if old is None and new is None:  # the lone-surrogate line
            i = src.index("    return _LONE_SURROGATE.sub(")
            old, new = src[i:src.index("\n", i) + 1], "    return (lambda f, s: s)(None,\n"
        elif old is None:  # the frame's path comparison
            i = src.index('"return u.origin===location.origin&&')
            old = src[i:src.index("\n", i)]
        out.append((name, old, new, expect))
    return out


def run_copy(mutation=None):
    parent = tempfile.mkdtemp(prefix="so-compare-mut-")
    try:
        shutil.copy(os.path.join(REPO_SCRIPTS, "compare-choices.py"), os.path.join(parent, "compare-choices.py"))
        dest = sitetools.private_copy(COPY, dest=os.path.join(parent, "site-tools"))
        path = os.path.join(dest, TOOL)
        if mutation:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            old, new = mutation
            if text.count(old) != 1:
                return 99, ["ANCHOR NOT FOUND EXACTLY ONCE"], 0, ""
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text.replace(old, new))
        r = subprocess.run([sys.executable, path, "--selftest"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", cwd=dest, timeout=900)
        lines = [l.strip() for l in r.stdout.splitlines()]
        fails = [l[5:] for l in lines if l.startswith("FAIL ")]
        passes = sum(1 for l in lines if l.startswith("PASS "))
        return r.returncode, fails, passes, r.stdout + r.stderr
    finally:
        shutil.rmtree(parent, ignore_errors=True)


def only_args(args):
    """The --only values (each a substring of a mutant's name), or an error line. Any other argument is an error,
    so a mistyped flag never runs every mutant."""
    only, i = [], 0
    while i < len(args):
        if args[i] != "--only":
            return None, "%r is not read here (usage: --only <substring of a mutant name>, repeatable)" % args[i]
        if i + 1 >= len(args) or not args[i + 1] or args[i + 1].startswith("-"):
            return None, "--only needs a value: a substring of a mutant name"
        only.append(args[i + 1])
        i += 2
    return only, None


def main(argv):
    if any(a in ("-h", "--help") for a in argv[1:]):
        print(__doc__)
        return 0
    only, error = only_args(argv[1:])
    if error:
        sys.stderr.write("%s; nothing was run\n" % error)
        return 2
    with open(os.path.join(SITE, TOOL), encoding="utf-8") as fh:
        mutants = resolve(fh.read())
    if only:
        unmatched = [o for o in only if not any(o in m[0] for m in mutants)]
        if unmatched:
            sys.stderr.write("--only names no mutant: %r; nothing was run\n" % unmatched)
            return 2
        mutants = [m for m in mutants if any(o in m[0] for o in only)]
        print("--only: %d of the mutants (both baselines still run)" % len(mutants))
    before = sitetools_digest()
    rc, fails, passes, out = run_copy()
    print("opening baseline (unmutated copy): rc=%d, %d pass / %d fail" % (rc, passes, len(fails)))
    if rc != 0 or fails or passes == 0:
        print(out[-2000:])
        print("result: BASELINE NOT GREEN - no mutant verdict is meaningful")
        return 2
    killed = 0
    for name, old, new, expect in mutants:
        rc, fails, passes, out = run_copy((old, new))
        missing = [e for e in expect if not any(f.startswith(e) for f in fails)]
        extra = [f for f in fails if not any(f.startswith(e) for e in expect)]
        if rc != 0 and not missing and not extra:
            killed += 1
            print("  KILLED  %s: %d expected case(s) FAIL, %d others pass" % (name, len(fails), passes))
        else:
            print("  NOT PROVEN  %s: rc=%d; expected-but-passing=%s; unexpected FAIL=%s" % (name, rc, missing, extra))
    rc, fails, passes, out = run_copy()
    print("closing baseline (unmutated copy): rc=%d, %d pass / %d fail" % (rc, passes, len(fails)))
    closing_ok = rc == 0 and not fails and passes > 0
    untouched = sitetools_digest() == before
    print("the checkout and the installed site-tools are byte-identical after the run: %s" % untouched)
    print("result: %d/%d mutations killed (discriminating)%s" % (
        killed, len(mutants), "" if closing_ok and untouched else "; CLOSING CHECK NOT GREEN"))
    return 0 if killed == len(mutants) and closing_ok and untouched else 1


def sitetools_digest():
    """The bytes of every checkout file this battery copies, and of the whole installed site-tools folder (other
    files in the checkout may be edited by a concurrent session while it runs; they are not this battery's to
    guard)."""
    import hashlib
    paths = list(COPY)
    for dirpath, dirnames, filenames in os.walk(sitetools.installed_dir()):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        paths += [os.path.join(dirpath, fn) for fn in filenames]
    out = {}
    for p in paths:
        with open(p, "rb") as fh:
            out[p] = hashlib.sha256(fh.read()).hexdigest()
    return out


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
