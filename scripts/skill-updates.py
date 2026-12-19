#!/usr/bin/env python
"""skill-updates.py -- audit installed skills against catalog-documented sources.

The user's tool catalog (~/.claude/catalog/Skills/<name>.md, `source:` field)
is the AUTHORITATIVE source registry for every installed skill. skills.sh's own
lockfile (~/.agents/.skill-lock.json) tracks only the handful it installed; the
catalog documents them all. This tool joins the two:

  installed skill  ->  catalog `source:`  ->  GitHub freshness check

and reports: which skills have a newer upstream, which are first-party/local
(no remote to check), and -- critically -- which are installed but MISSING from
the catalog (a documentation gap that must be filled, so the registry never rots).

Two catalog-aware refinements of an UPDATE verdict (impeccable, 2026-10-17):
  * an entry declaring a top-level `update-command:` frontmatter field gets THAT
    command printed instead of the `npx skills add` line (some upstreams must not
    be refreshed through the registry route). A field this parser cannot read
    with certainty prints NO command and a visible "could not be parsed" line --
    never a partial command, never the npx fallback;
  * a skill whose name is no longer at the source repo's HEAD -- no SKILL.md
    folder of that name, no manifest `name:` of that name, and not the lockfile's
    recorded skillPath -- is RETIRED-UPSTREAM, not UPDATE: no update can satisfy
    it. Checked only for UPDATE candidates without their own update-command; one
    HEAD-tree listing per repo, then one manifest call per repo only on a
    would-be retirement. Anything that cannot prove the absence leaves the row UPDATE.

Freshness needs `gh` (authenticated). Without it, the source-resolution and
gap audit still run -- only the up-to-date/outdated column degrades to "n/a".

Usage:  python ~/.claude/skill-updates.py
        python ~/.claude/skill-updates.py --json     # machine-readable
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HOME = Path.home()
SKILL_DIRS = [HOME / ".claude" / "skills", HOME / ".agents" / "skills"]
CATALOG = HOME / ".claude" / "catalog" / "Skills"
LOCKFILE = HOME / ".agents" / ".skill-lock.json"
PLUGINS_ROOT = HOME / ".claude" / "plugins"

# Derived/agent-generated skill wrappers that are intentionally NOT cataloged
# (e.g. Codex command-skill wrappers auto-generated from slash commands). They
# are not standalone installable skills, so a missing catalog entry is not a gap.
KNOWN_NON_CATALOG = {"source-command-memory-search", "source-command-recall"}


def installed_skills():
    """name -> dir, deduped across the agent skill roots (first root wins)."""
    found = {}
    for base in SKILL_DIRS:
        if not base.is_dir():
            continue
        for d in sorted(base.iterdir()):
            if (d / "SKILL.md").is_file() and d.name not in found:
                found[d.name] = d
    return found


def catalog_source(name):
    """Return the catalog entry's `source:` value.
    None  = no catalog entry at all (gap).
    ''    = entry exists but has no/blank source (gap).
    str   = the documented source.
    """
    entry = CATALOG / f"{name}.md"
    if not entry.is_file():
        return None
    in_fm = False
    for line in entry.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip() == "---":
            if not in_fm:
                in_fm = True
                continue
            break  # end of frontmatter
        m = re.match(r"\s*source:\s*(.+?)\s*$", line)
        if m:
            return m.group(1).strip()
    return ""


class FieldError(ValueError):
    """A frontmatter field is present but written in a form this parser does not
    read with certainty. Callers SURFACE it; they never fall back as if the field
    were absent (for update-command that fallback is the harmful npx route)."""


# Plain YAML scalars that resolve to null, or to a bool/number (never a string).
_PLAIN_NULL = re.compile(r"~|null|Null|NULL")
_PLAIN_NOT_STR = re.compile(
    r"true|True|TRUE|false|False|FALSE|yes|Yes|YES|no|No|NO|on|On|ON|off|Off|OFF"
    r"|[-+]?(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][-+]?\d+)?"
    r"|0x[0-9a-fA-F_]+|0o[0-7_]+|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN)")


def _continues(following):
    """True when the next non-blank, non-comment frontmatter line is indented,
    i.e. the value goes on past its key line (multi-line scalar or nested node)."""
    for ln in following:
        st = ln.strip()
        if not st or st.startswith("#"):
            continue
        return ln[:1] in (" ", "\t")
    return False


def _yaml_scalar(rest, following):
    """Parse the text after `key:` as ONE single-line YAML scalar, without PyYAML
    (bootstrap does not install it, and the result must not depend on the machine).

    Returns the string, None for an absent value (blank, a bare comment, or a
    plain null), and raises FieldError for anything it cannot read with certainty:
    block scalars (| >), flow collections, anchors/aliases/tags, a quote that is
    not closed on its line, an escape other than \\" and \\\\, text after a closing
    quote, a plain value containing ': ', a value continued on the next line, a
    plain bool/number, or an empty quoted string.
    """
    if rest[:1] not in ("", " ", "\t"):
        raise FieldError("no space after the colon (YAML does not read that as this key)")
    s = rest.strip()
    if not s or s.startswith("#"):
        if _continues(following):
            raise FieldError("the value is on the following indented line(s) (multi-line or nested value)")
        return None
    c = s[0]
    if c == "'":
        out, i = [], 1
        while True:
            j = s.find("'", i)
            if j < 0:
                raise FieldError("unterminated single-quoted value")
            out.append(s[i:j])
            if s[j + 1:j + 2] == "'":  # '' is an escaped single quote
                out.append("'")
                i = j + 2
                continue
            tail = s[j + 1:]
            break
        val = "".join(out)
    elif c == '"':
        out, i = [], 1
        while True:
            if i >= len(s):
                raise FieldError("unterminated double-quoted value")
            ch = s[i]
            if ch == "\\":
                nxt = s[i + 1:i + 2]
                if nxt in ('"', "\\"):
                    out.append(nxt)
                    i += 2
                    continue
                raise FieldError(f"unsupported escape \\{nxt} in a double-quoted value" if nxt
                                 else "unterminated double-quoted value")
            if ch == '"':
                tail = s[i + 1:]
                break
            out.append(ch)
            i += 1
        val = "".join(out)
    elif c in "|>":
        raise FieldError(f"block scalar ({s.split()[0]}) is not supported")
    elif c in "[{":
        raise FieldError("a flow collection is not a single string")
    elif c in "&*!":
        raise FieldError("anchors, aliases and tags are not supported")
    elif c in "@`%,]}":
        raise FieldError(f"a plain value cannot start with {c!r}")
    elif c in "-?:" and (len(s) == 1 or s[1] in " \t"):
        raise FieldError("a sequence or mapping indicator is not a single string")
    else:
        val = re.sub(r"[ \t]#.*$", "", s).rstrip()
        if re.search(r":(?:[ \t]|$)", val):
            raise FieldError("a plain value containing ': ' is read by YAML as a nested mapping")
        if _continues(following):
            raise FieldError("the value continues onto the next line (multi-line plain scalar)")
        if _PLAIN_NULL.fullmatch(val):
            return None
        if _PLAIN_NOT_STR.fullmatch(val):
            raise FieldError(f"{val!r} is a YAML bool/number, not a string")
        return val
    if tail.strip() and not re.match(r"[ \t]+#", tail):
        raise FieldError("text after the closing quote")
    if _continues(following):
        raise FieldError("the value continues onto the next line")
    if not val.strip():
        raise FieldError("the quoted value is empty")
    return val


def _frontmatter_field(lines, key, require_leading=False):
    """Top-level `key:` of the frontmatter in `lines`, parsed by _yaml_scalar.
    None when the frontmatter or key is absent; FieldError when the key is written
    in a form this parser does not read (incl. a duplicate key or a quoted key).
    Frontmatter starts at the first `---` line (as catalog_source reads it), or
    only at line 1 when require_leading (a SKILL.md manifest)."""
    start = None
    for i, ln in enumerate(lines):
        if ln.strip() == "---":
            start = i
            break
        if require_leading:
            return None
    if start is None:
        return None
    end = next((j for j in range(start + 1, len(lines)) if lines[j].strip() == "---"), None)
    if end is None:
        if any(ln.startswith(key + ":") for ln in lines[start + 1:]):
            raise FieldError("the frontmatter is never closed")
        return None
    fm = lines[start + 1:end]
    hits = [i for i, ln in enumerate(fm) if ln.startswith(key + ":")]
    if any(re.match(r"""["']%s["'][ \t]*:""" % re.escape(key), ln) for ln in fm):
        raise FieldError("a quoted key is not supported")
    if not hits:
        return None
    if len(hits) > 1:
        raise FieldError(f"the key appears {len(hits)} times")
    i = hits[0]
    return _yaml_scalar(fm[i][len(key) + 1:], fm[i + 1:])


def catalog_update_command(name):
    """The catalog entry's own `update-command:` frontmatter value, else None.
    Raises FieldError when the field is present but unreadable -- the caller then
    prints NO command for that skill and says so, never the npx fallback.

    Some skills must not be refreshed through `npx skills add`: impeccable commits
    one build per harness side by side, and the registry route installs the
    generic `.agents` build into ~/.claude (measured 2026-10-17). Such an entry
    names its own updater here and the report prints that instead.

    Deliberately a frontmatter FIELD, never a scrape of the entry's `## Install`
    section: those sections mix first installs, fallback re-installs and `ls`
    restore hints (harden's holds a curl install AND an `npx skills add`), so no
    rule can pick "the update command" out of them unambiguously.
    """
    entry = CATALOG / f"{name}.md"
    if not entry.is_file():
        return None
    lines = entry.read_text(encoding="utf-8", errors="replace").splitlines()
    return _frontmatter_field(lines, "update-command")


def parse_remote(source):
    """(owner, repo, path) for a checkable GitHub source, else None (local/first-party).
    Handles github.com/<o>/<r>[/tree/<branch>/<path>] and skills.sh/<o>/<r>/... (a github wrapper)."""
    if not source:
        return None
    s = source.strip()
    m = re.match(r"https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?(?:/tree/[^/]+/(.+))?/?$", s)
    if m:
        return (m.group(1), m.group(2), (m.group(3) or "").rstrip("/"))
    m = re.match(r"https?://skills\.sh/([^/]+)/([^/]+)/", s)
    if m:
        return (m.group(1), m.group(2), "")  # repo-level (skills.sh hides the in-repo path)
    return None  # ~/..., file://, C:/..., or anything non-remote


def gh_available():
    try:
        return subprocess.run(["gh", "auth", "status"], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=15).returncode == 0
    except Exception:
        return False


def gh_latest(owner, repo, path=""):
    """Latest upstream date: commit touching `path` if known, else repo pushed_at. (date_iso, granularity)."""
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    try:
        if path:
            q = f"repos/{owner}/{repo}/commits?path={path}&per_page=1"
            out = subprocess.run(["gh", "api", q, "--jq", ".[0].commit.committer.date"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=30)
            d = out.stdout.strip()
            if d:
                return (d, "path")
        out = subprocess.run(["gh", "api", f"repos/{owner}/{repo}", "--jq", ".pushed_at"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=30)
        d = out.stdout.strip()
        return (d, "repo") if d else (None, None)
    except Exception:
        return (None, None)


# Only the SKILL.md blob paths of the HEAD tree, so a 5k-entry repo costs a few KB.
_TREE_JQ = ('{truncated: .truncated, paths: [.tree[] | select(.type == "blob") | .path'
            ' | select(. == "SKILL.md" or endswith("/SKILL.md"))]}')


def _parse_skill_listing(text):
    """The SKILL.md paths at upstream HEAD (sorted tuple) from gh_upstream_skills'
    listing, or None when the listing cannot PROVE an absence -- None leaves a row
    UPDATE (the noisy, visible direction), never RETIRED-UPSTREAM.

    None when: unparseable; the tree is truncated or does not say it is complete;
    a root-level SKILL.md exists (the repo IS a skill whose name lives only in its
    frontmatter); or no SKILL.md was found at all (a degenerate listing must never
    retire a whole repo).
    """
    try:
        data = json.loads(text)
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("truncated") is not False:
        return None
    paths = data.get("paths")
    if not isinstance(paths, list):
        return None
    found = set()
    for p in paths:
        parts = str(p).split("/")
        if parts[-1] != "SKILL.md":
            continue
        if len(parts) < 2:
            return None
        found.add(str(p))
    return tuple(sorted(found)) or None


def _folder_names(paths):
    """Parent-dir basenames of SKILL.md paths: per-harness builds (`.claude/skills/x`,
    `.agents/skills/x`, ...) collapse to one name. A folder name is only the CHEAP
    identity: an installed dir comes from the manifest's `name:`, which can differ
    (vercel-labs/agent-skills ships skills/react-best-practices/SKILL.md declaring
    `name: vercel-react-best-practices`), so a folder miss alone proves nothing."""
    return {p.split("/")[-2] for p in paths}


def gh_upstream_skills(owner, repo):
    """The SKILL.md paths in the source repo's HEAD tree (tuple), or None if unknown.
    Same transport, auth and timeout handling as gh_latest; audit() calls it at
    most once per repo, and only for UPDATE candidates."""
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    try:
        out = subprocess.run(["gh", "api", f"repos/{owner}/{repo}/git/trees/HEAD?recursive=1",
                              "--jq", _TREE_JQ],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return _parse_skill_listing(out.stdout)


# Most SKILL.md manifests resolved for one repo, in ONE GraphQL call. Measured
# 2026-11-02 across every GitHub repo the catalog cites: 26, 20, 18, 3 and 1
# manifests, and one outlier at 184 (thedivergentai/gd-agentic-skills), which took
# 6.9 s and 2.2 MB in a single call -- close to GitHub's ~10 s GraphQL budget. 100
# covers the rest about four times over at roughly half that cost; a repo above it
# is UNKNOWN, so its rows stay UPDATE.
MANIFEST_CAP = 100


def _manifest_name(text):
    """The `name:` of one SKILL.md, or None when it has no parseable name (no
    leading frontmatter, no key, or a value _yaml_scalar refuses)."""
    if not isinstance(text, str):
        return None
    try:
        name = _frontmatter_field(text.lstrip("﻿").splitlines(), "name", require_leading=True)
    except FieldError:
        return None
    return name.strip() if name and name.strip() else None


def _parse_manifest_names(text, count):
    """Manifest names from a GraphQL response holding aliases f0..f<count-1>, or
    None on ANY doubt: unparseable JSON, a GraphQL `errors` entry, a missing repo,
    a missing alias, an object that is not a readable text blob (null when the
    path is gone, binary, truncated), or a manifest with no parseable name -- one
    unnamed manifest could be the very name being checked."""
    try:
        data = json.loads(text)
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("errors"):
        return None
    repo = (data.get("data") or {}).get("repository")
    if not isinstance(repo, dict):
        return None
    names = set()
    for i in range(count):
        obj = repo.get(f"f{i}")
        if (not isinstance(obj, dict) or obj.get("__typename") != "Blob"
                or obj.get("isBinary") is not False or obj.get("isTruncated") is not False):
            return None
        name = _manifest_name(obj.get("text"))
        if name is None:
            return None
        names.add(name)
    return names


def gh_upstream_manifest_names(owner, repo, paths):
    """The `name:` of every SKILL.md in `paths` at upstream HEAD (set), or None if
    unknown. ONE `gh api graphql` call with an aliased `object(expression:)` per
    path: N REST calls would multiply the round trips and the rate-limit exposure.
    The expressions travel as GraphQL VARIABLES (no path is ever spliced into the
    query text) and the request body goes over stdin (no Windows command-line
    limit). None above MANIFEST_CAP, on any gh failure, or per _parse_manifest_names."""
    paths = list(paths or ())
    if not paths or len(paths) > MANIFEST_CAP:
        return None
    decl = ", ".join(f"$e{i}: String!" for i in range(len(paths)))
    sel = " ".join(f"f{i}: object(expression: $e{i}) {{ __typename ... on Blob {{ text isBinary isTruncated }} }}"
                   for i in range(len(paths)))
    query = f"query($o: String!, $r: String!, {decl}) {{ repository(owner: $o, name: $r) {{ {sel} }} }}"
    variables = {"o": owner, "r": repo, **{f"e{i}": f"HEAD:{p}" for i, p in enumerate(paths)}}
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    try:
        out = subprocess.run(["gh", "api", "graphql", "--input", "-"],
                             input=json.dumps({"query": query, "variables": variables}),
                             capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return _parse_manifest_names(out.stdout, len(paths))


def lock_skill_paths():
    """skill name -> (source repo, lowercased; skillPath) from the skills.sh lockfile.
    Only a POSITIVE signal for retirement: a manual install has no entry, so the
    lockfile can rescue a row from RETIRED-UPSTREAM but never put one there."""
    if not LOCKFILE.is_file():
        return {}
    try:
        data = json.loads(LOCKFILE.read_text(encoding="utf-8"))
        return {k: (str(v.get("source") or "").lower(), str(v.get("skillPath") or ""))
                for k, v in data.get("skills", {}).items() if isinstance(v, dict)}
    except Exception:
        return {}


def _retired_upstream(name, owner, repo, slug, cache, lock_paths):
    """True only when the source repo's HEAD provably no longer ships `name`: a
    complete listing exists, no SKILL.md folder is named `name`, the lockfile's
    recorded skillPath (same repo) is gone, AND no manifest declares `name:`.
    Every unknown answers False (the row stays UPDATE). Network: one tree listing
    per repo, then one manifest call per repo, and only on a would-be retirement."""
    if slug not in cache["paths"]:
        cache["paths"][slug] = gh_upstream_skills(owner, repo)
    paths = cache["paths"][slug]
    if not paths:
        return False
    if name in _folder_names(paths):
        return False
    lock_src, lock_path = lock_paths.get(name, ("", ""))
    if lock_src == slug.lower() and lock_path in paths:
        return False
    if slug not in cache["manifests"]:
        cache["manifests"][slug] = gh_upstream_manifest_names(owner, repo, paths)
    names = cache["manifests"][slug]
    return names is not None and name not in names


def lock_dates():
    """skill name -> updatedAt ISO, from the skills.sh lockfile (more accurate than mtime when present)."""
    if not LOCKFILE.is_file():
        return {}
    try:
        data = json.loads(LOCKFILE.read_text(encoding="utf-8"))
        return {k: v.get("updatedAt") or v.get("installedAt", "")
                for k, v in data.get("skills", {}).items()}
    except Exception:
        return {}


def local_iso(path, locks, name):
    if name in locks and locks[name]:
        return locks[name]
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Plugin leg (G#53, 2026-07-10): skills were audited, PLUGINS were invisible.
# Two live failures motivated this: superpowers sat 3 months stale (v5.1.0 vs
# the marketplace's v6.1.1 -- nothing in the estate would ever have reported
# it), and `claude plugin update` once reported success while leaving a HOLLOW
# cache clone (.git at the right tag, 159 tracked files unmaterialized).
# Registration and materialization are separate steps that can diverge, so the
# check tests the TREE, not the JSON -- and materialization is checked FIRST:
# a hollow cache's sha is meaningless.
# ---------------------------------------------------------------------------

def _plugin_payload_entries(path):
    """Payload artifacts in a plugin cache dir -- anything beyond the plugin
    manifest dir, the runtime .in_use marker, and .git. An MCP-only plugin's
    whole payload is its .mcp.json (measured: playwright/github/context7 ship
    ONLY .claude-plugin + .mcp.json), so dotfiles count as payload."""
    ignore = {".claude-plugin", ".in_use", ".git"}
    try:
        return [e.name for e in path.iterdir() if e.name not in ignore]
    except OSError:
        return []


def _git_tracked_deleted(path):
    """Tracked-but-missing files in a git-backed cache -- the hollow-clone
    shape (.git intact, worktree unmaterialized). [] when not git / clean / git absent."""
    if not (path / ".git").exists():
        return []
    try:
        out = subprocess.run(["git", "-C", str(path), "ls-files", "--deleted"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        if out.returncode != 0:
            return []
        return [ln for ln in out.stdout.splitlines() if ln.strip()]
    except Exception:
        return []


def _marketplace_pins(plugins_root, mp):
    """plugin name -> pinned source sha ('' when the entry has no sha).
    None = the marketplace manifest itself is missing/unreadable."""
    manifest = plugins_root / "marketplaces" / mp / ".claude-plugin" / "marketplace.json"
    if not manifest.is_file():
        return None
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except Exception:
        return None
    pins = {}
    for entry in data.get("plugins", []):
        if isinstance(entry, dict) and entry.get("name"):
            src = entry.get("source")
            pins[entry["name"]] = (src.get("sha") or "").strip() if isinstance(src, dict) else ""
    return pins


_SHA_RE = re.compile(r"[0-9a-f]{7,64}$")


def _valid_sha(s):
    """A usable commit id: 7-64 hex chars (git's own minimum-unambiguous-prefix
    convention). Without a floor, prefix-tolerant matching lets a 1-char
    'gitCommitSha' match ~1/16 of all pins -- a corrupt registration then
    audits as `current` (external review P1, reproduced 2026-07-10)."""
    return bool(s) and bool(_SHA_RE.fullmatch(s.lower()))


def _sha_matches(a, b):
    """Prefix-tolerant sha equality: installs carry 12-char prefixes, manifests
    40-char. Both sides must independently be usable commit ids first."""
    if not (_valid_sha(a) and _valid_sha(b)):
        return False
    a, b = a.lower(), b.lower()
    return a.startswith(b) or b.startswith(a)


def plugin_audit(plugins_root=PLUGINS_ROOT):
    """Audit every install in installed_plugins.json: materialization first
    (MISSING-CACHE / HOLLOW), then staleness vs the marketplace pin."""
    reg = plugins_root / "installed_plugins.json"
    if not reg.is_file():
        return []  # no registry = a valid empty estate
    # An UNREADABLE registry is an audit failure, never an empty estate (external
    # review P2a): returning [] here printed "nothing registered" over corrupt
    # JSON -- the fail-open direction. Surface it as a distinct registry-level row.
    try:
        data = json.loads(reg.read_text(encoding="utf-8"))
        if not isinstance(data.get("plugins") or {}, dict):
            raise ValueError("'plugins' key is not an object")
    except Exception as e:
        return [dict(name="(plugin registry)", version="", sha="", pin="",
                     status="PLUGIN-REGISTRY-UNREADABLE",
                     detail=f"installed_plugins.json unreadable/malformed ({e}) -- the plugin audit did NOT run; this is not an empty estate")]
    rows = []
    pins_by_mp = {}
    for key, installs in (data.get("plugins") or {}).items():
        name, _, mp = key.partition("@")
        if mp not in pins_by_mp:
            pins_by_mp[mp] = _marketplace_pins(plugins_root, mp)
        pins = pins_by_mp[mp]
        for inst in installs or []:
            raw_path = str(inst.get("installPath") or "").strip()
            sha = (inst.get("gitCommitSha") or "").strip()
            version = inst.get("version") or ""
            pin = "" if pins is None else pins.get(name)
            row = dict(name=key, version=version, sha=sha[:12],
                       pin=(pin or "")[:12], detail="")
            # Registration validity BEFORE any filesystem probe: Path("") is the
            # CWD, so a blank installPath would audit whatever directory the
            # caller happens to run from -- and could pass materialization there
            # (external review P1, reproduced: blank path + 1-char sha == 'current').
            if not raw_path:
                row.update(status="PLUGIN-BAD-REGISTRATION",
                           detail="blank/missing installPath in installed_plugins.json (registry fault; never audited against the cwd)")
                rows.append(row)
                continue
            path = Path(raw_path)
            # Materialization FIRST -- registration and materialization diverge.
            if not path.is_dir():
                row.update(status="PLUGIN-MISSING-CACHE", detail=str(path))
            else:
                deleted = _git_tracked_deleted(path)
                payload = _plugin_payload_entries(path)
                if deleted:
                    row.update(status="PLUGIN-HOLLOW",
                               detail=f"{len(deleted)} tracked file(s) missing from the worktree (hollow clone)")
                elif not payload:
                    row.update(status="PLUGIN-HOLLOW",
                               detail="no payload beyond the plugin manifest (no components, no .mcp.json)")
                elif pins is None:
                    row.update(status="no-mp-manifest")
                elif pin is None:
                    row.update(status="GAP-no-mp-entry")
                elif not pin:
                    row.update(status="no-pin")
                elif not sha:
                    row.update(status="no-sha")
                # A present-but-unusable id on EITHER side is reported, never
                # compared: a too-short sha would otherwise prefix-match into a
                # false 'current' (P1), and comparing against a junk pin is
                # equally meaningless.
                elif not _valid_sha(sha):
                    row.update(status="no-sha", detail=f"gitCommitSha is not a usable commit id ('{sha[:16]}'; needs 7-64 hex chars)")
                elif not _valid_sha(pin):
                    row.update(status="no-pin", detail=f"marketplace pin is not a usable commit id ('{pin[:16]}')")
                elif _sha_matches(sha, pin):
                    row.update(status="current")
                else:
                    row.update(status="PLUGIN-STALE")
            rows.append(row)
    return rows


def audit():
    locks = lock_dates()
    lock_paths = lock_skill_paths()
    have_gh = gh_available()
    rows = []
    # "owner/repo" -> upstream SKILL.md paths / manifest names (None = unknown), fetched lazily
    upstream = {"paths": {}, "manifests": {}}
    for name, d in installed_skills().items():
        local = local_iso(d, locks, name)
        if name in KNOWN_NON_CATALOG:
            rows.append(dict(name=name, status="derived", source="(codex command-skill wrapper)",
                             local=local, upstream="", gran=""))
            continue
        src = catalog_source(name)
        if src is None:
            rows.append(dict(name=name, status="GAP-no-entry", source="", local=local, upstream="", gran=""))
            continue
        if src == "":
            rows.append(dict(name=name, status="GAP-no-source", source="", local=local, upstream="", gran=""))
            continue
        rem = parse_remote(src)
        if rem is None:
            rows.append(dict(name=name, status="local", source=src, local=local, upstream="", gran=""))
            continue
        owner, repo, path = rem
        slug = f"{owner}/{repo}"
        if not have_gh:
            rows.append(dict(name=name, status="no-gh", source=slug, local=local, upstream="", gran=""))
            continue
        latest, gran = gh_latest(owner, repo, path)
        if not latest:
            rows.append(dict(name=name, status="check-failed", source=slug, local=local, upstream="", gran=""))
        elif local and latest > local:
            # An UPDATE is satisfiable only if the source still ships this skill.
            # A declared update-command -- readable or not -- is the authority on
            # how the skill is obtained, so the tree check is skipped for it.
            own_cmd, cmd_error = None, None
            try:
                own_cmd = catalog_update_command(name)
            except FieldError as e:
                cmd_error = f"Skills/{name}.md: update-command could not be parsed ({e})"
            status = "UPDATE"
            if not own_cmd and not cmd_error and _retired_upstream(name, owner, repo, slug, upstream, lock_paths):
                status = "RETIRED-UPSTREAM"
            row = dict(name=name, status=status, source=slug, local=local[:10], upstream=latest[:10], gran=gran)
            # Keys added only when present: no-field rows keep today's shape.
            if own_cmd:
                row["update_command"] = own_cmd
            if cmd_error:
                row["update_command_error"] = cmd_error
            rows.append(row)
        else:
            rows.append(dict(name=name, status="current", source=slug, local=local[:10], upstream=latest[:10], gran=gran))
    return rows, have_gh


def main():
    rows, have_gh = audit()
    plugin_rows = plugin_audit()
    if "--json" in sys.argv:
        print(json.dumps({"have_gh": have_gh, "skills": rows, "plugins": plugin_rows}, indent=2))
        return
    order = {"UPDATE": 0, "RETIRED-UPSTREAM": 1, "GAP-no-entry": 2, "GAP-no-source": 2,
             "check-failed": 3, "no-gh": 4, "current": 5, "local": 6, "derived": 7}
    rows.sort(key=lambda r: (order.get(r["status"], 9), r["name"]))
    print(f"=== Skill source + update audit ({len(rows)} installed skills) ===")
    if not have_gh:
        print("!! gh not authenticated -- source resolution + gap audit ran; freshness check skipped.\n")
    print(f"{'SKILL':<30} {'STATUS':<16} {'INSTALLED':<11} {'UPSTREAM':<11} SOURCE")
    for r in rows:
        flag = "***" if r["status"] == "UPDATE" else (
            "!!" if r["status"].startswith("GAP") or r["status"] == "RETIRED-UPSTREAM" else "")
        up = r["upstream"] + (f"({r['gran']})" if r["gran"] == "repo" else "")
        print(f"{r['name']:<30} {r['status']:<16} {str(r['local'])[:10]:<11} {up:<11} {r['source']}  {flag}")
    updates = [r for r in rows if r["status"] == "UPDATE"]
    retired = [r for r in rows if r["status"] == "RETIRED-UPSTREAM"]
    gaps = [r for r in rows if r["status"].startswith("GAP")]
    extra = f", {len(retired)} retired upstream" if retired else ""
    print(f"\n-- {len(updates)} update(s), {len(gaps)} catalog gap(s){extra} --")
    if updates:
        repos = {}
        own = {}  # the catalog's own update-command -> skill names
        unparsed = []  # declared an update-command this parser cannot read: NO command printed
        for r in updates:
            if r.get("update_command"):
                own.setdefault(r["update_command"], []).append(r["name"])
            elif r.get("update_command_error"):
                unparsed.append(r)
            else:
                repos.setdefault(r["source"], []).append(r["name"])
        print("\nTo update (re-add from source; restart Claude Code after):")
        for slug, names in sorted(repos.items()):
            if "/" in slug and "." not in slug.split("/")[0]:
                sk = " ".join(names)
                print(f"  npx skills add {slug} --full-depth -a claude-code -g -y --skill {sk}")
        for cmd, names in sorted(own.items()):
            print(f"  {cmd}    # {' '.join(names)}: the catalog entry's own update-command")
        for r in unparsed:
            print(f"  !! {r['name']}: NO command printed -- {r['update_command_error']}; fix the catalog entry")
    if retired:
        print("\nRetired upstream (no SKILL.md at the source repo's HEAD carries this name, by folder or by")
        print("manifest `name:` -- no update can satisfy these; retire the installed copy, or re-point its")
        print("catalog `source:`):")
        for r in retired:
            print(f"  {r['name']}  ({r['source']})")
    if gaps:
        print("\nCatalog gaps (installed but undocumented -- add a Skills/<name>.md with a `source:`):")
        for r in gaps:
            print(f"  {r['name']}  ({r['status']})")

    # --- Plugin leg (G#53) ---
    p_order = {"PLUGIN-REGISTRY-UNREADABLE": 0, "PLUGIN-BAD-REGISTRATION": 0,
               "PLUGIN-MISSING-CACHE": 0, "PLUGIN-HOLLOW": 0, "PLUGIN-STALE": 1,
               "GAP-no-mp-entry": 2, "no-mp-manifest": 2, "no-pin": 3, "no-sha": 3, "current": 4}
    plugin_rows.sort(key=lambda r: (p_order.get(r["status"], 9), r["name"]))
    print(f"\n=== Plugin audit ({len(plugin_rows)} registered installs) ===")
    if not plugin_rows:
        print("(no installed_plugins.json -- nothing registered)")
    else:
        print(f"{'PLUGIN':<40} {'STATUS':<21} {'INSTALLED-SHA':<14} {'MP-PIN':<14} DETAIL")
        for r in plugin_rows:
            flag = "!!" if r["status"].startswith("PLUGIN-") else ""
            print(f"{r['name']:<40} {r['status']:<21} {r['sha'] or '-':<14} {r['pin'] or '-':<14} {r['detail']}  {flag}")
        broken = [r for r in plugin_rows if r["status"] in
                  ("PLUGIN-MISSING-CACHE", "PLUGIN-HOLLOW", "PLUGIN-BAD-REGISTRATION", "PLUGIN-REGISTRY-UNREADABLE")]
        stale = [r for r in plugin_rows if r["status"] == "PLUGIN-STALE"]
        print(f"\n-- {len(stale)} stale plugin(s), {len(broken)} broken cache(s) --")
        if stale:
            print("Stale vs the LOCAL marketplace pin (refresh the marketplace first for a fresh pin):")
            for r in stale:
                print(f"  claude plugin marketplace update {r['name'].split('@', 1)[1]} && claude plugin update {r['name']}")
        if broken or stale:
            print("After ANY plugin update: re-run this audit -- an update can report success while")
            print("leaving a hollow cache (registration and materialization are separate steps).")


if __name__ == "__main__":
    main()
