#!/usr/bin/env python
"""site-tools-line.py -- the briefing's one line about the shared website tools.

analyze-context's currency-check.sh runs it in every project when it is installed
(~/.claude/site-tools/). It prints NOTHING for a project roster.json does not list and that has
no site-tools.json, so every other project is unaffected. For a website project it prints a
section header and one state line:

  SITE TOOLS: 3 central · still local: scripts/x.py (central copy exists) · shadowing: workflow
  "section-options" in .claude/workflows/ hides the central one · new shared: scripts/y.py is
  also in other-site · 44 shared files pending consolidation · install current

What each part means:
  still local   a tracked file at a path a central tool replaced: delete it in the change that
                moves its callers.
  shadowing     a project workflow whose meta.name, or a project agent whose file name, matches a
                central one: Claude Code runs the PROJECT copy (it overrides the user-scope one).
  new shared    a tracked tool file whose path (or, for a script, basename) also exists in a
                sibling project and that roster.json neither centralizes, lists as pending, nor
                accepts as a deliberate local duplicate: a fork made since the inventory.
  pending       this project's files on roster.json's list of shared files not yet moved.
  install       the project's config schema against the installed manifest, and the installed
                commit against the central checkout's HEAD.
Exclusions (roster.json "exclude": sandbox/, archive/, fixtures/, and a prefix such as one project's
scripts/staged-other/ snapshots of another site) apply to this project and to its siblings, and the line says how many it skipped.

  python site-tools-line.py [--root DIR] [--roster FILE] [--installed DIR]
  python site-tools-line.py --selftest

Exit 0 clean (or not a website project), 1 findings (a still-local copy, a shadow, a new fork,
a missing or stale install), 2 could not check or incomplete (an unreadable sibling). Read-only.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sitetools  # noqa: E402

SCRIPT_EXT = (".py", ".js", ".mjs", ".sh")


def _git_env():
    blocked = {
        "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
        "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() not in blocked}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_OPTIONAL_LOCKS"] = "0"
    return env


def git_lines(root, *args):
    r = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=_git_env())
    if r.returncode != 0:
        raise RuntimeError("git %s failed in %s: %s" % (" ".join(args), root, r.stderr.strip()))
    return [l for l in r.stdout.splitlines() if l]


def site_tools_unchanged(source, manifest_commit, central_head):
    """True only when git confirms both commits exist in `source` and site-tools/ is unchanged."""
    if not (isinstance(source, str) and source and os.path.isdir(source)):
        return False
    for rev in (manifest_commit, central_head):
        if not isinstance(rev, str) or not rev or rev.startswith("-"):
            return False
        try:
            chk = subprocess.run(["git", "-C", source, "cat-file", "-e", "%s^{commit}" % rev],
                                 capture_output=True, encoding="utf-8", errors="replace",
                                 env=_git_env(), timeout=30)
        except (OSError, subprocess.SubprocessError):
            return False
        if chk.returncode != 0:
            return False
    try:
        diff = subprocess.run(
            ["git", "-C", source, "diff", "--quiet", manifest_commit, central_head, "--", "site-tools"],
            capture_output=True, encoding="utf-8", errors="replace", env=_git_env(), timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return diff.returncode == 0


def excluded(path, exclude):
    parts = path.split("/")
    return any(p in exclude.get("parts", []) for p in parts) or \
        any(path.startswith(pre) for pre in exclude.get("prefixes", []))


def tool_files(root, roster):
    """(kept, skipped): tracked files under the tool dirs, minus the declared exclusions."""
    files = git_lines(root, "ls-files", "--", *roster["tool_dirs"])
    kept = [f for f in files if not excluded(f, roster["exclude"])]
    return kept, len(files) - len(kept)


def workflow_name(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as fh:
            return sitetools.meta_name(fh.read())
    except OSError:
        return None


def analyse(root, roster, installed=None, central_head=None):
    """(parts, status, could_not): the line's parts, 0 clean / 1 findings / 2 incomplete, and a
    reason the check could not run at all (None when it ran)."""
    name = sitetools.project_name(root)
    listed = name in roster["projects"]
    has_cfg = os.path.isfile(os.path.join(root, sitetools.CONFIG_NAME))
    if not listed and not has_cfg:
        return None, 0, None
    parts, status = [], 0
    cfg = None
    if has_cfg:
        try:
            cfg = sitetools.load(root, roster)
        except sitetools.ConfigError as exc:
            return None, 0, str(exc)
    else:
        parts.append("no site-tools.json yet")
    try:
        mine, skipped = tool_files(root, roster)
    except RuntimeError as exc:
        return None, 0, str(exc)
    mine_set = set(mine)
    tools = roster["tools"]
    parts.append("%d central" % len(tools))

    replaced = {}
    for tname, t in tools.items():
        for p in t.get("replaces", []):
            replaced[p] = tname
    local = sorted(p for p in mine if p in replaced)
    if local:
        status = max(status, 1)
        parts.append("still local: " + ", ".join("%s (central %s exists)" % (p, replaced[p]) for p in local))

    shadows = []
    central_workflows = {t.get("name"): n for n, t in tools.items() if t.get("kind") == "workflow"}
    central_agents = {t.get("name"): n for n, t in tools.items() if t.get("kind") == "agent"}
    for p in mine:
        if p.startswith(".claude/workflows/") and p.endswith(".js"):
            wn = workflow_name(root, p)
            if wn and wn in central_workflows:
                shadows.append('workflow "%s" in %s hides the central one' % (wn, p))
        if p.startswith(".claude/agents/") and p.endswith(".md"):
            an = os.path.basename(p)[:-3]
            if an in central_agents:
                shadows.append('agent "%s" in %s hides the central one' % (an, p))
    if shadows:
        status = max(status, 1)
        parts.append("shadowing: " + "; ".join(shadows))

    known = set(roster["pending"]) | set(replaced) | {a["path"] for a in roster["accepted_local"]}
    siblings = []
    if cfg and cfg["site"].get("siblings"):
        siblings = [(os.path.basename(s.rstrip("/\\")), s) for s in cfg["site"]["siblings"]]
    else:
        siblings = [(n, p["path"]) for n, p in roster["projects"].items() if n != name]
    new_shared, missing = [], []
    mine_base = {}
    for p in mine:
        if p.endswith(SCRIPT_EXT):
            mine_base.setdefault(os.path.basename(p), []).append(p)
    for sname, spath in siblings:
        if not os.path.isdir(spath):
            missing.append(sname)
            continue
        try:
            theirs, _ = tool_files(spath, roster)
        except RuntimeError:
            missing.append(sname)
            continue
        hits = set(p for p in theirs if p in mine_set)
        for p in theirs:
            if p.endswith(SCRIPT_EXT):
                hits.update(mine_base.get(os.path.basename(p), []))
        for p in sorted(hits):
            if p not in known:
                new_shared.append("%s is also in %s" % (p, sname))
    if new_shared:
        status = max(status, 1)
        parts.append("new shared: " + "; ".join(new_shared))
    if missing:
        status = 2  # the new-fork check did not cover every sibling: incomplete, not clean
        parts.append("INCOMPLETE: sibling(s) not readable: " + ", ".join(missing))

    pend = sum(1 for p in mine if p in set(roster["pending"]))
    parts.append("%d shared file(s) pending consolidation" % pend)

    manifest = sitetools.read_manifest(installed) if installed else None
    if installed is None or manifest is None:
        status = max(status, 1)
        parts.append("install: no manifest (bootstrap has not installed site-tools here)")
    else:
        notes = []
        if cfg and cfg["schema"] not in manifest.get("schema_versions", []):
            status = max(status, 1)
            notes.append("config schema %s, install supports %s (run bootstrap)"
                         % (cfg["schema"], manifest.get("schema_versions")))
        moved_no_change = False
        if central_head and manifest.get("commit") and central_head != manifest["commit"]:
            if site_tools_unchanged(manifest.get("source"), manifest["commit"], central_head):
                moved_no_change = True
            else:
                status = max(status, 1)
                notes.append("installed from %s, central HEAD is %s (run bootstrap)"
                             % (manifest["commit"][:8], central_head[:8]))
        default_install = "current (central moved, no site-tools change)" if moved_no_change else "current"
        parts.append("install: " + ("; ".join(notes) if notes else default_install))
    if skipped:
        parts.append("%d excluded file(s) not examined" % skipped)
    return parts, status, None


def central_head_of(installed):
    m = sitetools.read_manifest(installed) if installed else None
    src = (m or {}).get("source")
    if not src or not os.path.isdir(src):
        return None
    try:
        return git_lines(src, "rev-parse", "HEAD")[0]
    except (RuntimeError, IndexError):
        return None


def run(root, roster_path=None, installed=None):
    try:
        roster = sitetools.load_roster(roster_path)
    except sitetools.ConfigError as exc:
        print("\n== SITE TOOLS ==\nSITE TOOLS: could not check -- %s" % exc)
        return sitetools.EXIT_REFUSED
    parts, status, why = analyse(root, roster, installed, central_head_of(installed))
    if parts is None and why is None:
        return sitetools.EXIT_OK
    print("\n== SITE TOOLS (shared website tools; plan: %s) ==" % roster.get("spec", "?"))
    if why:
        print("SITE TOOLS: could not check -- %s" % why)
        return sitetools.EXIT_REFUSED
    print("SITE TOOLS: " + " · ".join(parts))
    return status


# ---------------------------------------------------------------- selftest
def _git(cwd, *args):
    r = subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-C", cwd, *args],
                       check=True, capture_output=True, encoding="utf-8", errors="replace", env=_git_env())
    return r.stdout.strip()


def _repo(base, name, files):
    root = os.path.join(base, name)
    os.makedirs(root)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@example.invalid")
    _git(root, "config", "user.name", "t")
    for rel, text in files.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "fixture")
    return root


def selftest():
    fails = []

    def case(cond, label, extra=""):
        print("  %s %s%s" % ("PASS" if cond else "FAIL", label, (" -- " + extra) if extra and not cond else ""))
        if not cond:
            fails.append(label)

    base = tempfile.mkdtemp(prefix="site-tools-line-")
    try:
        wf = "export const meta = {\n  name: 'opt-flow',\n  description: 'x',\n}\n"
        alpha = _repo(base, "alpha", {
            "scripts/old-gate.py": "x\n",           # replaced by a central tool -> still local
            ".claude/workflows/opt.js": wf,          # meta.name matches a central workflow -> shadowing
            "scripts/shared-pending.py": "a\n",      # on the pending list -> counted, not a finding
            "scripts/kept-local.py": "a\n",          # an accepted duplicate -> quiet
            "scripts/forked.py": "a\n",              # also in beta, on no list -> new shared
            "scripts/sub/renamed-fork.py": "a\n",    # same basename at another path in beta -> new shared
            "scripts/only-alpha.py": "a\n",          # nowhere else -> quiet
            "scripts/sandbox/forked.py": "a\n",      # excluded part, inside a tool dir
        })
        beta = _repo(base, "beta", {
            "scripts/shared-pending.py": "b\n",
            "scripts/kept-local.py": "b\n",
            "scripts/forked.py": "b\n",
            "scripts/renamed-fork.py": "b\n",
            "scripts/staged/only-staged.py": "b\n",  # excluded prefix in the sibling
        })
        clean = _repo(base, "clean", {"scripts/only-clean.py": "c\n"})
        roster = {
            "spec": "fixture",
            "projects": {"alpha": {"path": alpha}, "beta": {"path": beta}, "clean": {"path": clean}},
            "tool_dirs": [".claude/workflows", ".claude/agents", "scripts"],
            "exclude": {"parts": ["sandbox"], "prefixes": ["scripts/staged/"]},
            "tools": {"gate": {"kind": "script", "replaces": ["scripts/old-gate.py"]},
                      "opt": {"kind": "workflow", "name": "opt-flow",
                              "replaces": [".claude/workflows/opt.js"]}},
            "pending": ["scripts/shared-pending.py"],
            "accepted_local": [{"path": "scripts/kept-local.py", "reason": "fixture"}],
        }
        rpath = os.path.join(base, "roster.json")
        with open(rpath, "w", encoding="utf-8") as fh:
            json.dump(roster, fh)
        r = sitetools.load_roster(rpath)
        parts, found, why = analyse(alpha, r)
        line = " | ".join(parts or [])
        case(why is None and found, "alpha: a finding project reports findings", line)
        case("scripts/old-gate.py (central gate exists)" in line and "still local:" in line,
             "reports-bad: a file a central tool replaced", line)
        case('workflow "opt-flow"' in line and "hides the central one" in line,
             "reports-bad: a project workflow shadowing a central one, keyed on meta.name", line)
        case("scripts/forked.py is also in beta" in line, "reports-bad: a new fork at the same path", line)
        case("scripts/sub/renamed-fork.py is also in beta" in line,
             "reports-bad: a new fork under the same basename at another path", line)
        case("kept-local" not in line, "accepts-good: an accepted local duplicate stays quiet", line)
        case("shared-pending.py is also" not in line and "1 shared file(s) pending" in line,
             "accepts-good: a pending file is counted, not reported as new", line)
        case("only-alpha" not in line, "accepts-good: a file in no sibling stays quiet", line)
        case("1 excluded file(s) not examined" in line, "the exclusion is counted, not silent", line)
        case("no site-tools.json yet" in line, "a listed project without a config says so", line)
        case("install: no manifest" in line, "no installed manifest is said, not assumed", line)

        cur = os.path.join(base, "cur")
        os.makedirs(cur)
        with open(os.path.join(cur, sitetools.MANIFEST_NAME), "w", encoding="utf-8") as fh:
            json.dump({"schema_versions": [1], "commit": "c" * 40, "source": ""}, fh)
        parts, found, why = analyse(clean, r, cur, "c" * 40)
        line = " | ".join(parts or [])
        case(why is None and found == 0 and "0 shared file(s) pending" in line and "install: current" in line,
             "accepts-good: a listed project with nothing shared has no finding", line)
        # The sibling side honours the exclusions too: beta's staged copy must not surface in alpha.
        case("only-staged" not in " | ".join(analyse(alpha, r)[0]), "the sibling's excluded prefix is skipped")

        other = _repo(base, "other", {"scripts/forked.py": "o\n"})
        case(analyse(other, r) == (None, 0, None), "silent: a project neither listed nor configured")
        # Codex 20261101-151450-fa8509: a status, not just text.
        case(analyse(clean, r, None)[1] == 1, "reports-bad: no installed manifest is a finding (exit 1)")
        case(analyse(clean, r, cur, "d" * 40)[1] == 1, "reports-bad: an install behind central is a finding (exit 1)")
        r_gone = {**r, "projects": {**r["projects"], "ghost": {"path": os.path.join(base, "no-such-repo")}}}
        parts, found, why = analyse(clean, r_gone, cur, "c" * 40)
        case(found == 2 and "INCOMPLETE: sibling(s) not readable: ghost" in " | ".join(parts or []),
             "incomplete: an unreadable sibling exits 2, not clean")
        # A project workflow whose meta lists phases before name still shadows the central one.
        late = _repo(base, "late", {".claude/workflows/renamed.js":
                                    "export const meta = {\n  phases: [{ title: 'Design' }],\n  name: 'opt-flow',\n}\n"})
        r_late = {**r, "projects": {**r["projects"], "late": {"path": late}}}
        line = " | ".join(analyse(late, r_late, cur, "c" * 40)[0] or [])
        case('workflow "opt-flow" in .claude/workflows/renamed.js hides the central one' in line,
             "reports-bad: shadowing found whatever the order of meta's keys", line)

        with open(os.path.join(alpha, "site-tools.json"), "w", encoding="utf-8") as fh:
            json.dump({"schema": 1, "site": {"docroot": "site"}}, fh)
        parts, found, why = analyse(alpha, r)
        case(why is not None and "sandbox_dir" in why, "could not check: an invalid config is named", str(why))
        with open(os.path.join(alpha, "site-tools.json"), "w", encoding="utf-8") as fh:
            json.dump({"schema": 1, "site": {"docroot": "site", "sandbox_dir": "sandbox"}}, fh)
        inst = os.path.join(base, "inst")
        os.makedirs(inst)
        with open(os.path.join(inst, sitetools.MANIFEST_NAME), "w", encoding="utf-8") as fh:
            json.dump({"schema_versions": [2], "commit": "a" * 40, "source": ""}, fh)
        parts, found, why = analyse(alpha, r, inst, "b" * 40)
        line = " | ".join(parts or [])
        case("config schema 1, install supports [2]" in line, "reports-bad: a config schema the install lacks", line)
        case("installed from aaaaaaaa, central HEAD is bbbbbbbb" in line, "reports: an install behind central", line)
        case("no site-tools.json yet" not in line, "a configured project does not say it has no config", line)

        # Central moved outside vs inside site-tools/, and an unknown commit (added 2026-12-05).
        central = _repo(base, "central", {
            "site-tools/sitetools.py": "# v1\n",
            "docs/notes.md": "initial\n",
        })
        c_installed = _git(central, "rev-parse", "HEAD")
        with open(os.path.join(central, "docs", "notes.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("unrelated doc edit\n")
        _git(central, "add", "-A")
        _git(central, "commit", "-q", "-m", "doc edit outside site-tools")
        c_doc_move = _git(central, "rev-parse", "HEAD")

        inst_central = os.path.join(base, "inst-central")
        os.makedirs(inst_central)
        with open(os.path.join(inst_central, sitetools.MANIFEST_NAME), "w", encoding="utf-8") as fh:
            json.dump({"schema_versions": [1], "commit": c_installed, "source": central}, fh)
        parts, found, why = analyse(clean, r, inst_central, c_doc_move)
        line = " | ".join(parts or [])
        case(why is None and found == 0
             and "install: current (central moved, no site-tools change)" in line
             and "run bootstrap" not in line,
             "accepts-good: central moved outside site-tools/ stays current", line)

        # Schema-version mismatch stays a finding even when site-tools files did not move.
        inst_schema = os.path.join(base, "inst-schema")
        os.makedirs(inst_schema)
        with open(os.path.join(inst_schema, sitetools.MANIFEST_NAME), "w", encoding="utf-8") as fh:
            json.dump({"schema_versions": [2], "commit": c_installed, "source": central}, fh)
        with open(os.path.join(clean, "site-tools.json"), "w", encoding="utf-8") as fh:
            json.dump({"schema": 1, "site": {"docroot": "site", "sandbox_dir": "sandbox"}}, fh)
        parts_s, found_s, _ = analyse(clean, r, inst_schema, c_doc_move)
        line_s = " | ".join(parts_s or [])
        case(found_s == 1 and "config schema 1, install supports [2] (run bootstrap)" in line_s,
             "reports-bad: schema mismatch still reports even when central moved outside site-tools", line_s)
        os.remove(os.path.join(clean, "site-tools.json"))

        # Unknown manifest commit (not fetched / rewritten) fails closed and keeps "run bootstrap".
        inst_unknown = os.path.join(base, "inst-unknown")
        os.makedirs(inst_unknown)
        unknown_sha = "f" * 40
        with open(os.path.join(inst_unknown, sitetools.MANIFEST_NAME), "w", encoding="utf-8") as fh:
            json.dump({"schema_versions": [1], "commit": unknown_sha, "source": central}, fh)
        parts_u, found_u, _ = analyse(clean, r, inst_unknown, c_doc_move)
        line_u = " | ".join(parts_u or [])
        case(found_u == 1 and ("installed from %s, central HEAD is %s (run bootstrap)"
                               % (unknown_sha[:8], c_doc_move[:8])) in line_u,
             "reports-bad: an unknown manifest commit in central still asks for bootstrap", line_u)

        # Commit inside site-tools/ reports behind and asks for bootstrap.
        with open(os.path.join(central, "site-tools", "sitetools.py"),
                  "w", encoding="utf-8", newline="\n") as fh:
            fh.write("# v2 changed\n")
        _git(central, "add", "-A")
        _git(central, "commit", "-q", "-m", "site-tools change")
        c_tool_move = _git(central, "rev-parse", "HEAD")
        parts_b, found_b, _ = analyse(clean, r, inst_central, c_tool_move)
        line_b = " | ".join(parts_b or [])
        case(found_b == 1 and ("installed from %s, central HEAD is %s (run bootstrap)"
                               % (c_installed[:8], c_tool_move[:8])) in line_b,
             "reports-bad: central moved inside site-tools/ asks for bootstrap", line_b)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("site-tools-line selftest: %d failure(s)" % len(fails))
    return sitetools.EXIT_FAIL if fails else sitetools.EXIT_OK


def main(argv=None):
    ap = argparse.ArgumentParser(description="The briefing's line about the shared website tools.")
    ap.add_argument("--root")
    ap.add_argument("--roster")
    ap.add_argument("--installed", default=HERE)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    root = a.root or sitetools.find_root()
    if not root:
        return sitetools.EXIT_OK
    return run(root, a.roster, a.installed)


if __name__ == "__main__":
    sys.exit(main())
