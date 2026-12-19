---
description: Audit installed skills against catalog-documented sources and report which have upstream updates
---

Audit every installed skill against its **catalog-documented source** and report what's outdated. The user's tool catalog (`~/.claude/catalog/Skills/<name>.md`, `source:` field) is the AUTHORITATIVE source registry — far more complete than the skills.sh lockfile, which tracks only the handful it installed. Never answer "where did this skill come from?" or "is it up to date?" from the lockfile alone.

## Step 1 — Run the auditor

```bash
python ~/.claude/skill-updates.py
```

Use `python` (never bare `python3` on Windows — it opens the Store stub). The script joins each installed skill (`~/.claude/skills/`, `~/.agents/skills/`) to its catalog `source:`, then checks GitHub freshness with `gh`. If `gh` isn't authenticated it still reports sources + gaps and skips only the freshness column — say so.

`--json` gives machine-readable output if you need to post-process.

## Step 2 — Read and summarize

The report has these statuses:
- **UPDATE** — upstream is newer than the installed copy. A `(repo)` upstream date is a *repo-level* signal (the source repo changed since install — not a guarantee that this exact skill folder did); a bare date is *path-level* (precise). Call out the distinction so a same-day reinstall isn't mistaken for a real update.
- **RETIRED-UPSTREAM** — upstream is newer, but no SKILL.md at the source repo's HEAD carries this name, so no update can satisfy it (e.g. impeccable's former standalone `polish`/`critique`/… skills, now verbs inside the one `impeccable` skill). "Carries this name" is checked three ways, and any one keeps the row **UPDATE**: a SKILL.md *folder* of that name; the skills.sh lockfile's recorded `skillPath` for this skill and repo is still in the tree; or a SKILL.md *manifest* declares `name: <name>`. The manifest check matters because an installed folder is named from the manifest, which can differ from the upstream folder (`vercel-labs/agent-skills` ships `skills/react-best-practices/` declaring `name: vercel-react-best-practices`). Checked only for UPDATE candidates without their own `update-command:`. Network: one tree listing per repo, then one GraphQL manifest call per repo, and only when a folder miss would otherwise retire something. On any doubt the row stays **UPDATE**: the listing is unavailable, truncated, has no SKILL.md at all, or has a repo-root SKILL.md; the repo has more than 100 manifests; a manifest fetch fails; or any manifest has no parseable `name:`. A name kept alive only by an upstream test fixture also stays UPDATE.
- **GAP-no-entry / GAP-no-source** — the skill is installed but the catalog has no entry / no `source:`. This is a documentation hole in the registry.
- **local** — first-party/project skill (source under `~/.claude` or a project path). Maintained here, NOT pulled from a registry. **Never "update" these.**
- **current** — up to date.

Summarize: how many updates, grouped by source repo, the retired-upstream skills, and the catalog gaps.

## Step 3 — Offer to act (report-first; confirm before any change)

- **Updates:** offer the exact commands the script prints, grouped by repo. By default that is `npx skills add <repo> --full-depth -a claude-code -g -y --skill <names>` (re-adding overwrites the local copy with latest). A skill whose catalog entry declares a top-level `update-command:` frontmatter field gets **that** command instead, annotated `# <names>: the catalog entry's own update-command` (impeccable: `npx impeccable update`, because the registry route installs its generic `.agents` build into `~/.claude`). The field is the only contract: the script never scrapes an entry's `## Install` section. It must be one single-line YAML string: plain (a ` #` comment is stripped), `'single-quoted'` (`''` is a quote), or `"double-quoted"` (only `\"` and `\\` escapes). Anything else is **refused, not guessed**: block scalars (`|`, `>-`), flow collections, other escapes, an unclosed quote, a value continued on the next line, a duplicate key, or a bool/number. A refused field prints **no command at all** for that skill, never a partial one and never the npx fallback. Instead the report prints `!! <name>: NO command printed -- Skills/<name>.md: update-command could not be parsed (<reason>)`, and the JSON row carries `update_command_error`. Offer to fix the catalog entry, not to run anything for that skill. **Restart Claude Code afterward** for refreshed skills to load. Do not run them without the user's go-ahead.
- **Retired upstream:** never offer an update. Offer to retire the installed copy (with a backup, and only on the user's go-ahead), or to re-point its catalog `source:` if the skill moved to another repo.
- **Catalog gaps:** offer to add a `~/.claude/catalog/Skills/<name>.md` entry (committed in the catalog repo) with a real `source:`, so the registry stops rotting. For a first-party skill the source is its `~/.claude/skills/<name>/SKILL.md` path; for a 3rd-party one, find the origin repo first.
- **Never** auto-update a `local` skill, and never bulk-`skills update` blind — target the specific outdated names.

End after reporting (and after applying only what the user confirmed).
