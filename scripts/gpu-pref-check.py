#!/usr/bin/env python3
r"""gpu-pref-check.py -- say when Windows' "which graphics chip" setting for Claude points at a
copy of the app that no longer exists, so it has silently stopped applying.

THE INCIDENT (a laptop, 2026-11-12, after two blue screens in Windows' graphics memory
manager). Months earlier the user set Windows' per-app graphics preference for Claude to the
high-performance chip. Windows keeps that setting under
HKCU\Software\Microsoft\DirectX\UserGpuPreferences as one value per app, NAMED BY THE APP'S
FULL PATH (data like "GpuPreference=2;"). Both of the user's Claude entries named
...\WindowsApps\Claude_1.3109.0.0_...\app\claude.exe and ...\claude-code\2.1.111\claude.exe;
every update installs to a new versioned folder, so both files were long gone and the setting
applied to nothing. Nothing said so.

WHAT IT DOES. Reads that key and, for every value whose file name is claude.exe and whose data
sets a GpuPreference other than 0 ("let Windows decide"), checks that the file still exists.
For each one that does not, it prints ONE line naming the stale entry and the steps to set the
preference again, with the newest installed copy's path when it can find one (a sibling
versioned folder beside the stale one, or, for the Store-packaged app whose WindowsApps folder
cannot be listed, the package's install folder from Windows' package repository key). An
entry whose newest copy already carries its own GPU preference is the user having set it
again: nothing is printed for it.

A PACKAGE-WIDE ENTRY COVERS THE APP (the same laptop, 2026-11-13). Setting the preference in
Settings by picking the Store app from its list writes a value named "<package family>!<app id>"
(Claude_pzs8sxrjxfjjc!Claude), which applies to every version of the package. The user had
re-set it that way, the app's processes held memory on the NVIDIA chip, and this check still
reported the old WindowsApps path entry as lapsed. A gone entry inside a package's install
folder (...\WindowsApps\<full package name>\...) whose package carries such an entry with a
real preference is now silent. Only the install folder: GetPackageFullName on the laptop's
claude-code process returned APPMODEL_ERROR_NO_PACKAGE, so a process started from anywhere
else runs without the package's identity and a package-wide entry does not reach it.

THE CLI IS NEVER REPORTED (the user's ruling, 2026-11-13). An entry for the CLI's
claude.exe (a path through a claude-code folder, in any layout) is skipped: the CLI holds no
graphics memory (none on either chip on the laptop), and its folder changes with every update,
so a per-path setting for it lapses within days and the line would return at every arrival.
--explain counts the skipped entries.

IT ONLY REPORTS. It never writes the registry; the setting is the user's to change.

SILENT BY DESIGN, never failing a run: no Claude entry, a missing key, a read that fails, or a
machine without the Windows registry prints nothing and exits 0. An unexpected internal error
prints one line on stderr and still exits 0, so a bug shows without breaking bootstrap.
--explain adds one line saying what was read and why nothing (or something) was printed: the
denominator behind a silent run.

Called by the central tooling repo's bootstrap script (its ordinary run and --verify), which
prints each line as a warning; any installer can do the same. Installed live as
~/.claude/gpu-pref-check.py.

usage:
  python gpu-pref-check.py [--explain]
  python gpu-pref-check.py --registry-json FILE [--explain]   (tests: an injected listing,
      {"values": [[name, data], ...], "package_roots": [folder, ...]}; the filesystem is real)
"""
import argparse
import json
import ntpath
import os
import re
import sys

PREF_KEY = r"Software\Microsoft\DirectX\UserGpuPreferences"
PKG_KEY = (r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
           r"\AppModel\Repository\Packages")
APP_EXE = "claude.exe"
CLI_FOLDER = "claude-code"
VERSION = re.compile(r"\d+(?:\.\d+)+")
# A Store-packaged app's setting, made in Settings by picking the app from its list, is a value
# NAMED "<package family>!<app id>" (Claude_pzs8sxrjxfjjc!Claude), and a package install folder
# is named <Name>_<Version>_<Arch>_<ResourceId>_<PublisherId>; its family is <Name>_<PublisherId>.
APP_ID_ENTRY = re.compile(r"\A([^\\/!]+)![^\\/!]+\Z")
FULL_NAME = re.compile(r"\A([^_\\/]+)_\d+(?:\.\d+)+_[^_\\/]*_[^_\\/]*_([^_\\/]+)\Z")
PREF_NAMES = {"1": "Power saving", "2": "High performance"}
SETTINGS_PATH = "Settings > System > Display > Graphics"

_IMPORT = object()  # main()'s default: import the real winreg module


def gpu_preference(data):
    """The GpuPreference value in a 'k=v;k=v;' string, or None."""
    if not isinstance(data, str):
        return None
    for part in data.split(";"):
        key, sep, value = part.partition("=")
        if sep and key.strip().lower() == "gpupreference":
            return value.strip()
    return None


def claude_entries(values):
    """[(path, preference)] for every Claude entry that sets a real GPU preference."""
    out = []
    for item in values:
        if not (isinstance(item, (list, tuple)) and len(item) >= 2):
            continue
        name, data = item[0], item[1]
        if not isinstance(name, str):
            continue
        if re.split(r"[\\/]", name)[-1].lower() != APP_EXE:
            continue
        pref = gpu_preference(data)
        if pref and pref != "0":
            out.append((name, pref))
    return out


def package_wide(values):
    """Lower-cased package families whose "<family>!<app id>" entry sets a real preference."""
    out = set()
    for item in values:
        if not (isinstance(item, (list, tuple)) and len(item) >= 2):
            continue
        name, data = item[0], item[1]
        if not isinstance(name, str):
            continue
        m = APP_ID_ENTRY.match(name)
        if not m:
            continue
        pref = gpu_preference(data)
        if pref not in (None, "", "0"):
            out.add(m.group(1).lower())
    return out


def install_family(path):
    """The lower-cased package family of a path inside a package's install folder
    (...\\WindowsApps\\<full package name>\\...), or None. Only the install folder: a process
    started from it runs with the package's identity, which is what a package-wide entry
    follows. The CLI, started from its own folder, runs without one."""
    parts = [p for p in re.split(r"[\\/]", path) if p != ""]
    for i in range(1, len(parts)):
        m = FULL_NAME.match(parts[i])
        if m and parts[i - 1].lower() == "windowsapps":
            return ("%s_%s" % (m.group(1), m.group(2))).lower()
    return None


def _version_key(text):
    return tuple(int(p) for p in text.split("."))


def _listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def newest_copy(stale, package_roots, listdir=_listdir, exists=os.path.isfile):
    """The newest existing copy of the app the stale path named, or None.

    The last path component carrying a version (Claude_1.3109.0.0_x64__...) is the one an
    update changes. Siblings of it that differ only in that version are searched for the same
    tail. WindowsApps refuses a listing, so the package repository's install folders stand in
    for it."""
    parts = [p for p in re.split(r"[\\/]", stale) if p != ""]
    idx = None
    for i in range(1, len(parts) - 1):  # never the drive, never the file name
        if VERSION.search(parts[i]):
            idx = i
    if idx is None:
        return None
    parent = "\\".join(parts[:idx])
    if len(parts[0]) == 2 and parts[0].endswith(":") and idx == 1:
        parent += "\\"
    comp, tail = parts[idx], tuple(parts[idx + 1:])
    m = list(VERSION.finditer(comp))[-1]
    name_re = re.compile(re.escape(comp[:m.start()]) + r"(\d+(?:\.\d+)+)"
                         + re.escape(comp[m.end():]) + r"\Z", re.I)
    names = set(listdir(parent))
    for root in package_roots or ():
        if isinstance(root, str) and ntpath.dirname(root.rstrip("\\/")).lower() == parent.lower():
            names.add(ntpath.basename(root.rstrip("\\/")))
    found = []
    for name in names:
        hit = name_re.match(name)
        if not hit:
            continue
        path = ntpath.join(parent, name, *tail)
        if exists(path):
            found.append((_version_key(hit.group(1)), _mtime(path), path))
    if not found:
        return None
    return max(found)[2]


def report_line(stale, pref, current):
    want = PREF_NAMES.get(pref, "GpuPreference=%s" % pref)
    where = ("paste %s as the file name" % current) if current else \
        "pick the Claude app's current claude.exe"
    return ("GPU setting lapsed: Windows' graphics preference \"%s\" for Claude is keyed to %s, "
            "which no longer exists, so it no longer applies. To set it again: %s > Add desktop "
            "app > Browse, %s, then set that app's GPU preference to %s and Save. "
            "(Reported only; nothing was changed.)" % (want, stale, SETTINGS_PATH, where, want))


def is_cli(path):
    """True for the CLI's claude.exe: a path through a claude-code folder."""
    return any(p.lower() == CLI_FOLDER for p in re.split(r"[\\/]", path))


def find_lapsed(values, package_roots, exists=os.path.isfile, listdir=_listdir, covered=None,
                skipped_cli=None):
    """(lines, entries) -- one line per Claude entry whose file is gone and not set again.
    A gone entry covered by its package's package-wide entry is appended to `covered`, and
    every CLI entry, never checked, to `skipped_cli`."""
    entries = claude_entries(values)
    with_pref = {name.lower() for name, _ in entries}
    families = package_wide(values)
    lines = []
    for name, pref in entries:
        if is_cli(name):
            if skipped_cli is not None:
                skipped_cli.append(name)
            continue  # the user's ruling, 2026-11-13: the CLI is never reported
        if exists(name):
            continue
        family = install_family(name)
        if family is not None and family in families:
            if covered is not None:
                covered.append(name)
            continue  # the user set it for the whole package, every version
        current = newest_copy(name, package_roots() if callable(package_roots) else package_roots,
                              listdir=listdir, exists=exists)
        if current and current.lower() in with_pref:
            continue  # the user already set the newest copy again
        lines.append(report_line(name, pref, current))
    return lines, entries


def read_registry(winreg):
    """[(name, data)] of the preference key. Raises OSError when it cannot be read."""
    values = []
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PREF_KEY) as key:
        i = 0
        while True:
            try:
                name, data, _type = winreg.EnumValue(key, i)
            except OSError:
                break
            values.append((name, data))
            i += 1
    return values


def read_package_roots(winreg):
    """Install folders of Claude packages from Windows' package repository; [] on failure."""
    roots = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PKG_KEY) as key:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, i)
                except OSError:
                    break
                i += 1
                if not sub.lower().startswith("claude_"):
                    continue
                try:
                    with winreg.OpenKey(key, sub) as pkg:
                        root, _type = winreg.QueryValueEx(pkg, "PackageRootFolder")
                except OSError:
                    continue
                if isinstance(root, str):
                    roots.append(root)
    except OSError:
        return roots
    return roots


def run(args, winreg):
    """(lines, explanation). Never raises for a read failure."""
    if args.registry_json:
        try:
            with open(args.registry_json, encoding="utf-8") as fh:
                doc = json.load(fh)
            values = doc["values"]
            roots = doc.get("package_roots") or []
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return [], "listing not readable (%s): nothing to report" % type(exc).__name__
        if not isinstance(values, list):
            return [], "listing not readable (values is not a list): nothing to report"
        source = "listing %s" % args.registry_json
    else:
        if winreg is None:
            return [], "no Windows registry on this machine: nothing to report"
        try:
            values = read_registry(winreg)
        except OSError as exc:
            return [], "key %s not readable (%s): nothing to report" % (PREF_KEY, exc)
        roots = lambda: read_package_roots(winreg)  # noqa: E731 -- read only when needed
        source = "HKCU\\" + PREF_KEY
    covered, cli = [], []
    lines, entries = find_lapsed(values, roots, covered=covered, skipped_cli=cli)
    return lines, ("read %d value(s) from %s; %d Claude entr%s with a GPU preference; "
                   "%d lapsed; %d covered by a package-wide setting; %d CLI entr%s not checked "
                   "(the CLI uses no graphics chip)"
                   % (len(values), source, len(entries), "y" if len(entries) == 1 else "ies",
                      len(lines), len(covered), len(cli), "y" if len(cli) == 1 else "ies"))


def main(argv=None, winreg_mod=_IMPORT):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Report a lapsed Windows GPU preference for Claude.")
    ap.add_argument("--explain", action="store_true",
                    help="add one line saying what was read and why")
    ap.add_argument("--registry-json", metavar="FILE",
                    help="read an injected listing instead of the registry (tests)")
    args = ap.parse_args(argv)
    if winreg_mod is _IMPORT:
        try:
            import winreg as winreg_mod
        except ImportError:
            winreg_mod = None
    try:
        lines, why = run(args, winreg_mod)
    except Exception as exc:  # noqa: BLE001 -- a bug must show, never fail bootstrap
        print("gpu-pref-check: skipped after an internal error: %s: %s"
              % (type(exc).__name__, exc), file=sys.stderr)
        return 0
    for line in lines:
        print(line)
    if args.explain:
        print("gpu-pref-check: %s" % why)
    return 0


if __name__ == "__main__":
    sys.exit(main())
