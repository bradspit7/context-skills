# global/

`CLAUDE.md` here is a user-global Claude Code rulebook, generalized from a working setup. Claude Code
loads `~/.claude/CLAUDE.md` at the start of every session in every project, so this one file shapes how
Claude behaves more than any skill or hook in the repo: how it reports, when it asks, what it counts as
evidence, how it reviews, and which traps it steps around.

## Install

```bash
cp ~/.claude/CLAUDE.md ~/.claude/CLAUDE.md.bak 2>/dev/null   # keep your current one, if any
cp global/CLAUDE.md ~/.claude/CLAUDE.md
```

If you already have a global `CLAUDE.md`, merge the sections you want instead of overwriting it.
Fill in the placeholders: `<central-repo>` (your own tooling repo) and the hostname table under
"Machine identity". The file points at other parts of this repo by their installed paths:
`~/.claude/rules/*.md` (from `rules/`), `~/.claude/catalog/Workflow-recipes/` (from `workflows/`),
`~/.claude/*.py` tools such as `codex-ask.py`, `sync-skills.py` and `file-inbox.py` (from `scripts/`),
and the skills under `skills/`. A rule that names a piece you did not install still reads as a rule.

## Why it is so dense

It is dense on purpose. Each bullet is a kernel: the rule, the reason it holds, and the cheapest test
that catches its violation, packed into one paragraph so it costs one read per session. Longer how-to
detail lives in the path-scoped rule files, which load only when a matching file is touched.

Every rule came from a real failure: a green suite over a broken feature, a check that answered a
neighbouring question, a guard that failed open, a fix reported done before it was. Where the story
matters to the rule, one sentence of it stays ("measured once: ..."). Private names, project details
and provenance citations were removed; the reasoning was kept.

## Cut what does not fit

Treat it as a starting point, not a contract. Remove the sections that do not match your work: the
Windows and shell traps if you are not on Windows, the Codex and Fable routing if you do not use them,
the hobby-project calibration if you do not build games, the website-specific bullets if you do not
ship sites. A smaller file you agree with beats a larger one you skim.
