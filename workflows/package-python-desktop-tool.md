---
name: package-python-desktop-tool
category: Workflow-recipe
status: experimental
tags:
  - packaging
  - pyinstaller
  - python
  - desktop
  - path-resolution
  - frozen-app
  - data-loss
source: "the central tooling repo, filed from a desktop-app project session 2026-09-02"
home: first-party (personal)
license: unknown
cost: "free: PyInstaller + stdlib ast"
requires:
  - "PyInstaller (or an equivalent freezer)"
  - "python 3.8+ (the roster walk is stdlib `ast` only)"
conflicts: []
aliases:
  - freeze-python-app
  - pyinstaller-path-audit

# Workflow-recipe-specific
steps: 5
combines:
  - "[[Workflow-recipes/preview-harness]]"
time-estimate: "2-4 h for a first freeze; the roster walk is minutes and re-runnable"
---

# Package a Python desktop tool (without silently relocating its data)

Freezing an app is **not a build step**. It is a simultaneous change to every path- and
module-resolution rule the code relies on, and **none of that change is visible in the
source**. This recipe is the audit that makes the change visible.

## What it is

Two failure modes, both invisible until a user loses data:

- **Module-relative paths** (`Path(__file__).parent / "data"`) resolve, when frozen, to
  somewhere inside PyInstaller's `_internal` directory — **the folder an update
  replaces**. Data written there is destroyed by the next upgrade.
- **cwd-relative literals** (`open("state.json")`) resolve to wherever the OS happened to
  start the process. Double-clicked from a shortcut, that is rarely where you think.

Measured (a desktop-app project, 2026-09-02): **five** modules resolved data locations one of those two
ways, and the data in question cost real audited third-party lookups to regenerate — so a
silent relocation was unrecoverable, not merely inconvenient.

## When to use

- Any first freeze of a Python app with PyInstaller, cx_Freeze, Nuitka, or py2exe.
- Any time a frozen app gains a **new module that touches the filesystem**.
- After any refactor that moves file-touching code between modules — the roster is only
  as current as its last run.
- When a frozen app "loses settings after an update." That symptom is this bug.

## When NOT to use

- **Pure libraries and CLIs distributed as wheels.** Nothing is frozen, so no resolution
  rule changes.
- **Single-file scripts with no persistent state.** There is nothing to relocate.
- As a substitute for reading the freezer's own docs on `sys._MEIPASS` and one-file vs
  one-folder mode — this recipe assumes you have.

## Install

Nothing to install beyond the freezer. The roster walk is stdlib `ast`.

## Invocation / Usage

Five steps. Steps 2 and 4 are the load-bearing ones.

1. **Freeze once**, one-folder mode first — it makes `_internal` visible, which is the
   whole point.
2. **Derive the import-closure roster** with an AST walk from the entry point. **Derived,
   never hand-listed** — a hand list of consumers is exactly what a guard sharing the
   implementation's boundary looks like, and in the measured case the walk found the four
   modules the docket had already named **and would have found a fifth**.
3. **Give the app one explicit app-root resolver** and route every data path through it
   (`%LOCALAPPDATA%\<App>` on Windows, `~/.local/share/<app>` on Linux,
   `~/Library/Application Support/<App>` on macOS). Never `__file__`, never bare relative.
4. **Add a `--selftest` that WRITES every resolved location** plus a containment line, and
   prove it by running the frozen exe **from a temp directory** and checking that the temp
   directory and the repo both gained nothing. That is asserting the observable, not
   asserting that resolution code ran.
5. **Handle the config override by location**, not by `sys.path` (see Pitfalls).

## Example

The roster walk — queue every import statement, **module-level and inside a function**,
restricted to files under the repo root:

```python
#!/usr/bin/env python
"""Import-closure roster for a frozen app: which of OUR modules can the entry point reach,
and which of those resolve a filesystem path in a freeze-unsafe way?"""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UNSAFE = ("__file__", "getcwd", "abspath", "dirname")


def local_module(name):
    """Map a dotted import to a file at the repo root, or None if it is third-party."""
    p = ROOT / (name.split(".")[0] + ".py")
    return p if p.is_file() else None


def closure(entry):
    seen, queue, out = set(), [entry], []
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        out.append((path, tree))
        # ast.walk reaches imports nested inside functions -- a module-level-only
        # scan is the usual way a fifth module goes missing from the roster.
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module] if node.module else []
            else:
                continue
            for n in names:
                m = local_module(n)
                if m:
                    queue.append(m)
    return out


def main():
    entry = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "main.py")
    if not entry.is_file():
        print(f"no such entry point: {entry}", file=sys.stderr)
        return 2
    findings = 0
    for path, tree in closure(entry):
        for node in ast.walk(tree):
            hit = None
            if isinstance(node, ast.Name) and node.id in UNSAFE:
                hit = node.id
            elif isinstance(node, ast.Attribute) and node.attr in UNSAFE:
                hit = node.attr
            if hit:
                findings += 1
                print(f"{path.name}:{node.lineno}: freeze-unsafe resolver `{hit}`")
    print(f"\n{len(list(closure(entry)))} local module(s) in closure, {findings} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
```

Pair it with a containment selftest in the app itself:

```python
def selftest():
    """Write every resolved location, then assert containment. Run the FROZEN exe from a
    temp dir and confirm the temp dir and the repo gained nothing."""
    root = app_root()                      # the one explicit resolver
    for label, p in resolved_locations().items():
        print(f"{label}: {p}")
    ok = all(str(p).startswith(str(root)) for p in resolved_locations().values())
    print(f"containment: {'every path is under the app root' if ok else 'ESCAPED'}")
    return 0 if ok else 1
```

## Pitfalls

- **A hand-listed roster is the defect, not the shortcut.** Derive it from the entry
  point. The measured case had a fifth module nobody would have listed.
- **Module-level-only import scanning misses function-local imports**, which are common in
  exactly the lazy-loading code that touches files. Use `ast.walk`, not a scan of
  `tree.body`.
- **A packaged app's config override is not on `sys.path`.** A `config_local.py` sitting
  beside a frozen exe will *not* be found by a `find_spec`-based resolver, which silently
  returns the committed default — a silent wrong-config, not an error. Load it **by
  location** when frozen (`importlib.util.spec_from_file_location`), and pin with a test
  that a frozen resolve never consults `sys.path`.
- **`sys._MEIPASS` is read-only-by-convention and replaced on update.** It is the right
  place for bundled *resources* and the wrong place for anything the user creates.
- **One-file mode hides the problem.** It unpacks to a fresh temp dir per run, so a
  `__file__`-relative write "works" and vanishes. Audit in one-folder mode.
- **Running the selftest from the repo root proves nothing** — that is the one cwd where a
  cwd-relative path resolves correctly. Run it from a temp directory.
- **The containment check must assert the observable.** "Resolution code ran" is not the
  claim; "the temp dir and the repo gained no files" is.

## Alternatives

- **`platformdirs`** — the right library for step 3, and it removes most of the
  hand-rolled app-root logic. It does not solve steps 2 or 4: nothing in it tells you
  *which* of your modules still resolve paths the old way.
- **`briefcase` / `pyapp`** — opinionated packaging toolchains that impose a data-dir
  convention. Good if you are starting fresh; this recipe is for auditing an app that
  already exists.
- **Shipping unfrozen** (a venv plus a launcher script) sidesteps the entire class. Worth
  considering when the audience can tolerate it.
