# Path rules

Three rule files that Claude Code loads only when a matching file is touched, so their detail costs
nothing in a session that never reads or edits such a file. Each file's `paths:` frontmatter lists
the globs that trigger it; the always-loaded global `CLAUDE.md` keeps a one-line kernel of each rule
that also bites outside those files.

| File | Covers | Loads when you read or edit |
|---|---|---|
| `testing.md` | Mutation-testing a regression guard, gates validated in both directions, assertions that cannot fail, Windows test-path traps, write-path and verification test mechanics | `test_*.py`, `test-*.py`, `*_test.*`, `*.test.*`, `*.spec.*`, `conftest.py`, anything under `tests/` or `mutations/` |
| `mutation-batteries.md` | The mutation ladder (did the run happen, did the mutation mutate, did the right thing die), reading a survivor, `NOT DISCRIMINATING` verdicts, cache-independent Python harnesses | anything under `mutations/`, or a file named `*mutation*`, `*mutate*` or `*batter*` |
| `windows-authoring.md` | PowerShell 5.1, Python console-encoding, shell-script, hook-config, line-ending, `.gitignore` and bash/native path traps on Windows | `*.ps1`, `*.py`, `*.sh`, `*.cmd`, `hooks/**`, `settings*.json`, `.gitattributes`, `.gitignore`, `.dockerignore`, `.npmignore`, `.eslintignore` |

A glob sees a file's name, never its content: a mutation check written inside an ordinary test file
does not load `mutation-batteries.md` on its own, so read it by hand before writing one. Helpers
started without `CLAUDE.md` (see `agents/`) are told to read these files before their first write of
a matching type.

**Install:** copy the three `.md` files into `~/.claude/rules/` (user level, every project) or into a
project's `.claude/rules/` (that project only):

```bash
mkdir -p ~/.claude/rules && cp rules/testing.md rules/mutation-batteries.md rules/windows-authoring.md ~/.claude/rules/
```

Each rule records the failure it came from. Edit the globs to match your own test layout.
