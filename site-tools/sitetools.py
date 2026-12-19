#!/usr/bin/env python
"""sitetools.py -- the loader every shared website tool uses to read its project's values.

The user's website projects (three of them at the time) used to carry their own copy of each
shared tool, and the copies drifted (found 2026-11-01). A shared tool now lives once in the
tooling repo's site-tools/, the installer ("bootstrap") copies it into ~/.claude/site-tools/, and
each project keeps ONE file at its root, site-tools.json, holding only its own values:

  {"schema": 1,
   "site":  {"docroot": "site", "sandbox_dir": "sandbox", "canonical_host": "https://...",
             "url_suffix": "", "preview": "python scripts/preview.py",
             "siblings": ["<projects-root>/other-site"]},
   "tools": {"<tool name from roster.json>": {...that tool's own keys...}}}

The loader is strict on purpose: an unknown top-level or site key, a missing required key, a
wrong type, a tool name roster.json does not list, or a schema this install does not support is
an ERROR (exit 2, "could not check"), never a silent default. A tool that falls back to another
project's values is how the drift began.

  python sitetools.py check [--root DIR]           validate the project's site-tools.json
  python sitetools.py args TOOL [--root DIR]       print {"site": ..., "tool": ..., "home": ...} as JSON
                                                   (what a caller passes a workflow as args)
  python sitetools.py manifest                     print the installed manifest.json
  python sitetools.py write-manifest --source DIR  bootstrap only: record the install
  python sitetools.py --selftest

A project root is --root, else the git top level of the working directory, else
CLAUDE_PROJECT_DIR. Exit 0 ok, 1 selftest failure, 2 could not check / refused, 64 usage.

private_copy() / private_tree() are for mutation batteries: a battery that rewrites a tool to
prove its checks can fail must rewrite a PRIVATE copy, never the installed file every project
runs (a Codex review finding, 20261101-141018-29f7b0 P1).
"""
import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_NAME = "site-tools.json"
ROSTER_NAME = "roster.json"
MANIFEST_NAME = "manifest.json"
# The config schemas this code reads. Bump when a config change needs new code, so an old
# install refuses a newer project config instead of misreading it.
SCHEMA_VERSIONS = (1,)
TOP_KEYS = {"schema": int, "site": dict, "tools": dict}
SITE_REQUIRED = {"docroot": str, "sandbox_dir": str}
SITE_OPTIONAL = {"canonical_host": str, "url_suffix": str, "preview": str, "siblings": list,
                 "required_strings": dict}
# Named facts for each page path. compare-choices.py checks these before serving a design.
REQUIRED_STRINGS_SPEC = {
    "type": "map", "values": {
        "type": "object", "keys": {
            name: {"type": "map", "values": {"type": "string"}}
            for name in ("text", "form_names", "field_names")
        }
    }
}
EXIT_OK, EXIT_FAIL, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2, 64


class ConfigError(Exception):
    """The config cannot be used. The message names the file and the key."""


def _git(root, *args):
    return subprocess.run(["git", "-C", root, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def find_root(start=None):
    """The project root: the git top level of `start` (default: cwd), else CLAUDE_PROJECT_DIR."""
    r = _git(start or os.getcwd(), "rev-parse", "--show-toplevel")
    if r.returncode == 0 and r.stdout.strip():
        return os.path.normpath(r.stdout.strip())
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    return os.path.normpath(env) if env else None


def project_name(root):
    """The MAIN checkout's folder name, so a linked worktree of a project is that project."""
    r = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    common = r.stdout.strip() if r.returncode == 0 else ""
    if common and os.path.basename(common.rstrip("/\\")) == ".git":
        return os.path.basename(os.path.dirname(common.rstrip("/\\")))
    return os.path.basename(os.path.normpath(root))


def load_roster(path=None):
    path = path or os.path.join(HERE, ROSTER_NAME)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ConfigError("%s: %s" % (path, exc))
    for key in ("projects", "tools", "pending", "accepted_local", "exclude"):
        if key not in data:
            raise ConfigError("%s: missing key %r" % (path, key))
    return data


def validate(data, roster, where=CONFIG_NAME):
    """Every problem with a parsed config, as a list of messages (empty = usable)."""
    errs = []
    if not isinstance(data, dict):
        return ["%s: the top level must be a JSON object" % where]
    for key in data:
        if key not in TOP_KEYS:
            errs.append("%s: unknown key %r (allowed: %s)" % (where, key, ", ".join(sorted(TOP_KEYS))))
    for key, typ in TOP_KEYS.items():
        if key not in data and key != "tools":
            errs.append("%s: missing key %r" % (where, key))
        elif key in data and (not isinstance(data[key], typ) or isinstance(data[key], bool)):
            errs.append("%s: %r must be %s" % (where, key, typ.__name__))
    if isinstance(data.get("schema"), int) and not isinstance(data.get("schema"), bool) \
            and data["schema"] not in SCHEMA_VERSIONS:
        errs.append("%s: schema %d is not supported by this install (supports %s); reinstall "
                    "site-tools from the tooling repo (bootstrap)" % (where, data["schema"],
                                                     ", ".join(map(str, SCHEMA_VERSIONS))))
    site = data.get("site")
    if isinstance(site, dict):
        for key in site:
            if key not in SITE_REQUIRED and key not in SITE_OPTIONAL:
                errs.append("%s: unknown site key %r" % (where, key))
        for key, typ in SITE_REQUIRED.items():
            if key not in site:
                errs.append("%s: missing site key %r" % (where, key))
        for key, typ in {**SITE_REQUIRED, **SITE_OPTIONAL}.items():
            if key in site and not isinstance(site[key], typ):
                errs.append("%s: site key %r must be %s" % (where, key, typ.__name__))
        for key in SITE_REQUIRED:
            if isinstance(site.get(key), str) and not site[key].strip():
                errs.append("%s: site key %r is empty" % (where, key))
        if isinstance(site.get("siblings"), list):
            for s in site["siblings"]:
                if not isinstance(s, str):
                    errs.append("%s: every site.siblings entry must be a path string" % where)
        if "required_strings" in site:
            facts = site["required_strings"]
            at = "%s: site.required_strings" % where
            errs.extend(check_spec(facts, REQUIRED_STRINGS_SPEC, at))
            if isinstance(facts, dict):
                for path, groups in facts.items():
                    if not path.startswith("/") or "?" in path or "#" in path:
                        errs.append("%s: page %r must be a URL path starting with /, without ? or #" % (at, path))
                    if isinstance(groups, dict):
                        for names in groups.values():
                            if isinstance(names, dict) and any(not name.strip() for name in names):
                                errs.append("%s[%r]: every fact needs a non-empty name" % (at, path))
    tools = data.get("tools", {})
    if isinstance(tools, dict):
        known = set(roster.get("tools", {}))
        for name, block in tools.items():
            if name not in known:
                errs.append("%s: tool %r is not in roster.json (central tools: %s)"
                            % (where, name, ", ".join(sorted(known)) or "none yet"))
            elif not isinstance(block, dict):
                errs.append("%s: tools.%s must be an object" % (where, name))
            elif isinstance(roster["tools"][name].get("config"), dict):
                errs.extend(check_spec(block, {"type": "object", "keys": roster["tools"][name]["config"]},
                                       "%s: tools.%s" % (where, name)))
    return errs


# A tool's roster.json entry may carry "config": {key: spec}, the keys its block may hold. A spec is
# {"type": T, "required": bool, ...}: T "string" (non-empty unless "empty": true), "boolean", "number",
# "array" ("items": spec), "object" ("keys": {key: spec}; any other key is refused) or "map" (any key,
# "values": spec). The block is then checked as strictly as the site block: an unknown key (a typo
# would otherwise be a silent default), a missing required key or a wrong type is an error.
SPEC_TYPES = {"string": str, "boolean": bool, "number": (int, float), "array": list, "object": dict,
              "map": dict}


def check_spec(value, spec, where):
    t = spec.get("type")
    want = SPEC_TYPES.get(t)
    if want is None:
        return ["%s: roster.json spec has an unknown type %r" % (where, t)]
    if not isinstance(value, want) or (t == "number" and isinstance(value, bool)):
        return ["%s must be %s" % (where, "a string" if t == "string" else "an " + t if t[0] in "aeiou" else "a " + t)]
    if t == "string" and not spec.get("empty") and not value.strip():
        return ["%s is empty" % where]
    errs = []
    if t == "array":
        for i, item in enumerate(value):
            errs.extend(check_spec(item, spec.get("items", {"type": "string"}), "%s[%d]" % (where, i)))
    elif t == "object":
        keys = spec.get("keys", {})
        for key in value:
            if key not in keys:
                errs.append("%s: unknown key %r (allowed: %s)" % (where, key, ", ".join(sorted(keys))))
        for key, sub in keys.items():
            if key in value:
                errs.extend(check_spec(value[key], sub, "%s.%s" % (where, key)))
            elif sub.get("required"):
                errs.append("%s: missing key %r" % (where, key))
    elif t == "map":
        for key, sub in value.items():
            errs.extend(check_spec(sub, spec.get("values", {"type": "string"}), "%s.%s" % (where, key)))
    return errs


def load(root, roster=None):
    """The validated config of the project at `root`. Raises ConfigError, never defaults."""
    path = os.path.join(root, CONFIG_NAME)
    if not os.path.isfile(path):
        raise ConfigError("%s is missing" % path)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ConfigError("%s: %s" % (path, exc))
    errs = validate(data, roster if roster is not None else load_roster(), path)
    if errs:
        raise ConfigError("; ".join(errs))
    data.setdefault("tools", {})
    return data


def tool_args(cfg, name, roster=None):
    """What a tool (or a workflow's args) receives: the shared site block, its own block and the
    home directory (a workflow has no Node access and a read-only agent no shell, so neither can
    ask). A name roster.json does not list is refused: a typo must not hand a workflow an empty
    block."""
    known = (roster if roster is not None else load_roster())["tools"]
    if name not in known:
        raise ConfigError("tool %r is not in roster.json (central tools: %s)"
                          % (name, ", ".join(sorted(known)) or "none yet"))
    return {"site": cfg["site"], "tool": cfg["tools"].get(name, {}), "home": os.path.expanduser("~")}


def _skip_string(text, i):
    """Index just past the JS string literal opening at text[i]."""
    q, j = text[i], i + 1
    while j < len(text) and text[j] != q:
        j += 2 if text[j] == "\\" else 1
    return j + 1


def meta_object(text):
    """The text of a workflow's `meta = { ... }` object, brace-matched with strings skipped, or
    None. Claude Code keys a workflow by meta.name, so this must not stop at a nested object."""
    m = re.search(r"\bmeta\s*=\s*\{", text)
    if not m:
        return None
    depth, i = 0, m.end() - 1
    while i < len(text):
        c = text[i]
        if c in "'\"`":
            i = _skip_string(text, i)
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[m.end() - 1:i + 1]
        i += 1
    return None


def meta_name(text):
    """The top-level `name` of a workflow's meta object, wherever it sits among its keys."""
    obj = meta_object(text)
    if obj is None:
        return None
    depth, i = 0, 0
    while i < len(obj):
        c = obj[i]
        if c in "'\"`":
            i = _skip_string(obj, i)
            continue
        if c in "{[(":
            depth += 1
        elif c in "}])":
            depth -= 1
        elif depth == 1:
            m = re.match(r"""name\s*:\s*['"`]([^'"`]+)['"`]""", obj[i:])
            if m and (i == 0 or not (obj[i - 1].isalnum() or obj[i - 1] in "_$")):
                return m.group(1)
        i += 1
    return None


def installed_dir():
    return os.path.join(os.path.expanduser("~"), ".claude", "site-tools")


def private_copy(paths, dest=None, installed=None):
    """Copy `paths` (a tool and the files it imports) into a fresh private folder and return it.
    Refuses a destination inside the installed site-tools folder (`installed`, default the real
    one): a battery that mutates its copy must never be able to mutate what every project runs."""
    if not paths:
        raise ConfigError("private_copy: nothing to copy")
    dest = dest or tempfile.mkdtemp(prefix="site-tools-private-")
    inst = os.path.normcase(os.path.realpath(installed or installed_dir()))
    real = os.path.normcase(os.path.realpath(dest))
    if real == inst or real.startswith(inst + os.sep):
        raise ConfigError("private_copy: %s is inside the installed site-tools folder" % dest)
    os.makedirs(dest, exist_ok=True)
    for p in paths:
        if not os.path.isfile(p):
            raise ConfigError("private_copy: %s is not a file" % p)
        shutil.copy2(p, os.path.join(dest, os.path.basename(p)))
    return dest


@contextlib.contextmanager
def private_tree(paths):
    """private_copy() as a context manager that removes the folder afterwards, pass or fail."""
    dest = private_copy(paths)
    try:
        yield dest
    finally:
        shutil.rmtree(dest, ignore_errors=True)


def read_manifest(folder=None):
    path = os.path.join(folder or HERE, MANIFEST_NAME)
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def primary_checkout(source):
    """The primary checkout of the repository when `source` is a linked worktree of it (git's common dir is
    <primary>/.git, its own git dir is not), else `source` as given. land-build's close runs bootstrap in a linked
    worktree it removes afterwards: a manifest naming that folder names nothing later, so the briefing could never see
    the install go stale (close review 2026-12-19)."""
    r = _git(source, "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir")
    dirs = r.stdout.splitlines() if r.returncode == 0 else []
    if len(dirs) != 2:
        return source
    own, common = (os.path.normcase(os.path.normpath(d)) for d in dirs)
    primary = os.path.dirname(os.path.normpath(dirs[1]))
    if own == common or os.path.basename(common) != ".git" or not os.path.isdir(primary):
        return source
    return primary


def write_manifest(folder, source):
    """Record the install: `source` is the checkout the files came from; the manifest's commit (and dirty) are that
    checkout's, its source the primary checkout when that is a linked worktree (primary_checkout)."""
    r = _git(source, "rev-parse", "HEAD")
    commit = r.stdout.strip() if r.returncode == 0 else ""
    dirty = _git(source, "status", "--porcelain", "--", "site-tools",
                 "workflows").stdout.strip() != ""
    data = {"source": os.path.normpath(primary_checkout(source)).replace("\\", "/"), "commit": commit,
            "dirty": dirty, "schema_versions": list(SCHEMA_VERSIONS),
            "installed_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    with open(os.path.join(folder, MANIFEST_NAME), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return data


def selftest():
    fails = []

    def case(cond, label):
        print("  %s %s" % ("PASS" if cond else "FAIL", label))
        if not cond:
            fails.append(label)

    roster = {"projects": {}, "tools": {"demo": {}}, "pending": [], "accepted_local": [],
              "exclude": []}
    good = {"schema": 1, "site": {"docroot": "site", "sandbox_dir": "sandbox"},
            "tools": {"demo": {"x": 1}}}
    case(validate(good, roster) == [], "accepts-good: the minimal config with one roster tool")
    case(validate({"schema": 1, "site": {"docroot": "public", "sandbox_dir": "sandbox",
                                         "siblings": ["C:/x"]}}, roster) == [],
         "accepts-good: no tools block, an optional site key")

    def refused(data, needle, label):
        errs = validate(data, roster)
        case(any(needle in e for e in errs), label + " (got %s)" % (errs or "no error"))

    refused({**good, "extra": 1}, "unknown key 'extra'", "refuses: an unknown top-level key")
    refused({"site": good["site"]}, "missing key 'schema'", "refuses: no schema")
    refused({**good, "schema": 99}, "schema 99 is not supported", "refuses: a schema this install lacks")
    refused({**good, "schema": True}, "'schema' must be int", "refuses: a boolean schema")
    refused({"schema": 1, "site": {"docroot": "site"}}, "missing site key 'sandbox_dir'",
            "refuses: a missing required site key")
    refused({"schema": 1, "site": {"docroot": "site", "sandbox_dir": "s", "docrot": "x"}},
            "unknown site key 'docrot'", "refuses: a misspelt site key")
    refused({"schema": 1, "site": {"docroot": 3, "sandbox_dir": "s"}}, "must be str",
            "refuses: a wrongly typed site key")
    refused({"schema": 1, "site": {"docroot": " ", "sandbox_dir": "s"}}, "is empty",
            "refuses: an empty docroot")
    refused({**good, "tools": {"demo2": {}}}, "not in roster.json", "refuses: a tool roster.json lacks")
    refused({**good, "tools": {"demo": []}}, "must be an object", "refuses: a tool block that is not an object")
    refused([], "top level must be a JSON object", "refuses: a non-object config")

    spec_roster = {**roster, "tools": {"demo": {}, "spec": {"config": {
        "css": {"type": "array", "required": True},
        "wrap": {"type": "map", "values": {"type": "object", "keys": {
            "host": {"type": "string", "required": True}, "note": {"type": "string", "empty": True}}}},
        "on": {"type": "boolean"}}}}}
    spec_ok = {**good, "tools": {"spec": {"css": ["/a.css"], "wrap": {"w": {"host": "h", "note": ""}}, "on": True}}}
    case(validate(spec_ok, spec_roster) == [], "accepts-good: a tool block that matches its roster spec")

    def spec_refused(block, needle, label):
        errs = validate({**good, "tools": {"spec": block}}, spec_roster)
        case(any(needle in e for e in errs), label + " (got %s)" % (errs or "no error"))

    spec_refused({"css": [], "cssx": 1}, "unknown key 'cssx'", "refuses: a misspelt key in a tool block")
    spec_refused({"on": True}, "missing key 'css'", "refuses: a tool block missing a required key")
    spec_refused({"css": "/a.css"}, "tools.spec.css must be an array", "refuses: a wrongly typed tool key")
    spec_refused({"css": [], "wrap": {"w": {"note": "x"}}}, "tools.spec.wrap.w: missing key 'host'",
                 "refuses: a map entry missing its required key")
    spec_refused({"css": [], "wrap": {"w": {"host": " "}}}, "tools.spec.wrap.w.host is empty",
                 "refuses: an empty string in a tool block")
    spec_refused({"css": [3]}, "tools.spec.css[0] must be a string", "refuses: a wrongly typed array item")
    spec_refused({"css": [], "on": 1}, "tools.spec.on must be a boolean", "refuses: a number where a boolean belongs")

    case(tool_args(good, "demo", roster) == {"site": good["site"], "tool": {"x": 1}, "home": os.path.expanduser("~")},
         "args: the site block, the tool's own block and the home directory")
    roster2 = {**roster, "tools": {"demo": {}, "plain": {}}}
    case(tool_args(good, "plain", roster2)["tool"] == {}, "args: a listed tool with no block gets an empty one")
    try:
        tool_args(good, "demmo", roster)
        case(False, "args: refuses a tool name roster.json does not list")
    except ConfigError:
        case(True, "args: refuses a tool name roster.json does not list")
    wf = ("export const meta = {\n  phases: [{ title: 'Design' }],\n  description: 'a { b',\n"
          "  name: 'opt-flow',\n}\n")
    case(meta_name(wf) == "opt-flow", "meta_name: found after a nested object and a brace inside a string")
    case(meta_name("export const meta = {\n  phases: [{ name: 'inner' }],\n}\n") is None,
         "meta_name: a nested name is not the workflow's name")

    tmp = tempfile.mkdtemp(prefix="sitetools-selftest-")
    try:
        cfg_path = os.path.join(tmp, CONFIG_NAME)
        with open(cfg_path, "w", encoding="utf-8") as fh:
            json.dump(good, fh)
        case(load(tmp, roster)["tools"]["demo"] == {"x": 1}, "load: reads and validates a file")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        try:
            load(tmp, roster)
            case(False, "load: refuses unparseable JSON")
        except ConfigError:
            case(True, "load: refuses unparseable JSON")
        os.remove(cfg_path)
        try:
            load(tmp, roster)
            case(False, "load: refuses a missing file")
        except ConfigError as exc:
            case("is missing" in str(exc), "load: refuses a missing file")

        src = os.path.join(tmp, "gate.py")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write("ORIGINAL\n")
        with private_tree([src]) as d:
            copy = os.path.join(d, "gate.py")
            with open(copy, "w", encoding="utf-8") as fh:
                fh.write("MUTANT\n")
            case(os.path.isfile(copy), "private_tree: the copy exists inside the block")
        with open(src, encoding="utf-8") as fh:
            case(fh.read() == "ORIGINAL\n", "private_tree: mutating the copy leaves the source unchanged")
        case(not os.path.exists(d), "private_tree: the folder is removed afterwards")
        # A stand-in for the installed folder, never the real one: under a mutation that disables
        # this refusal, the copy must land in the temp tree, not in what every project runs.
        fake_inst = os.path.join(tmp, "installed-site-tools")
        os.makedirs(fake_inst)
        try:
            private_copy([src], os.path.join(fake_inst, "x"), installed=fake_inst)
            case(False, "private_copy: refuses a destination inside the installed folder")
        except ConfigError:
            case(not os.path.exists(os.path.join(fake_inst, "x")),
                 "private_copy: refuses a destination inside the installed folder")
        try:
            private_copy([os.path.join(tmp, "absent.py")])
            case(False, "private_copy: refuses a missing source")
        except ConfigError:
            case(True, "private_copy: refuses a missing source")

        # land-build's close runs bootstrap in a linked worktree it removes afterwards (close review 2026-12-19).
        central, wt = os.path.join(tmp, "central"), os.path.join(tmp, "close-tree")
        os.makedirs(os.path.join(central, "site-tools"))
        with open(os.path.join(central, "site-tools", "t.py"), "w", encoding="utf-8") as fh:
            fh.write("v1\n")
        ident = ("-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c", "commit.gpgsign=false")
        for args in (("init", "-q"), ("add", "-A"), ident + ("commit", "-q", "-m", "v1")):
            _git(central, *args)
        c0 = _git(central, "rev-parse", "HEAD").stdout.strip()
        made = _git(central, "worktree", "add", "--detach", wt, c0).returncode == 0
        m_wt = write_manifest(tmp, wt) if made else {}
        _git(central, "worktree", "remove", "--force", wt)
        with open(os.path.join(central, "site-tools", "t.py"), "w", encoding="utf-8") as fh:
            fh.write("v2\n")
        _git(central, *(ident + ("commit", "-q", "-am", "v2")))
        c1 = _git(central, "rev-parse", "HEAD").stdout.strip()
        src = m_wt.get("source") or ""
        head = _git(src, "rev-parse", "HEAD").stdout.strip() if os.path.isdir(src) else ""
        case(made and m_wt.get("commit") == c0 and os.path.isdir(src) and os.path.samefile(src, central)
             and head == c1 != c0,
             "write_manifest: from a linked worktree, the source is the primary checkout (its HEAD moves with main) "
             "and the commit the worktree's (got %r, HEAD there %r)" % (m_wt, head))
        m_main = write_manifest(tmp, central)
        case(m_main.get("source") == os.path.normpath(central).replace("\\", "/") and m_main.get("commit") == c1,
             "write_manifest: from the primary checkout, the source is the folder given and the commit its HEAD "
             "(got %r)" % m_main)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    real = load_roster()
    case(all(k in real for k in ("projects", "tools", "pending", "accepted_local", "exclude")),
         "the shipped roster.json loads with every key")
    print("sitetools selftest: %d failure(s)" % len(fails))
    return EXIT_FAIL if fails else EXIT_OK


def main(argv=None):
    ap = argparse.ArgumentParser(description="Per-project config loader for the shared website tools.")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("check")
    p.add_argument("--root")
    p = sub.add_parser("args")
    p.add_argument("tool")
    p.add_argument("--root")
    sub.add_parser("manifest")
    p = sub.add_parser("write-manifest")
    p.add_argument("--source", required=True)
    p.add_argument("--into", default=HERE)
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd in ("check", "args"):
        root = a.root or find_root()
        if not root:
            print("REFUSED: no project root (not in a git repo and CLAUDE_PROJECT_DIR unset)")
            return EXIT_REFUSED
        try:
            cfg = load(root)
        except ConfigError as exc:
            print("REFUSED: %s" % exc)
            return EXIT_REFUSED
        if a.cmd == "check":
            print("OK: %s (schema %d, %d tool block(s))" % (os.path.join(root, CONFIG_NAME),
                                                           cfg["schema"], len(cfg["tools"])))
        else:
            try:
                print(json.dumps(tool_args(cfg, a.tool), indent=1, sort_keys=True))
            except ConfigError as exc:
                print("REFUSED: %s" % exc)
                return EXIT_REFUSED
        return EXIT_OK
    if a.cmd == "manifest":
        m = read_manifest()
        if m is None:
            print("not installed: no %s beside %s" % (MANIFEST_NAME, HERE))
            return EXIT_REFUSED
        print(json.dumps(m, indent=1, sort_keys=True))
        return EXIT_OK
    if a.cmd == "write-manifest":
        print(json.dumps(write_manifest(a.into, a.source), sort_keys=True))
        return EXIT_OK
    ap.print_usage()
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
