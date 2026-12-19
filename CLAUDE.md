# context-skills

This public repo publishes one complete Claude Code working setup, generalized: 14 skills (`analyze-context`, `analyze-handoff`, `update-context`, `reflect-upgrades`, `device-sync`, `device-handoff`, `signoff`, `brainstorm`, `write-plan`, `execute-plan`, `orchestrate`, `design-variants`, `deep-audit`, `codex-sweep`), the global rulebook (`global/`), path rules (`rules/`), helper agent types (`agents/`), hooks, guards and tools (`scripts/`), slash commands (`commands/`, `project-scans/`, `recall-layer/`), the Codex side (`codex/`), Antigravity's rules (`antigravity/`), workflow recipes (`workflows/`), the catalog's structure (`catalog/`), website-work tools (`site-tools/`), the upgrade-loop tools (`upgrade-loop/`), desktop mods (`mods/`) and the installer (`install.sh`). `README.md` explains how the parts fit; each folder has its own README.

## Where the content comes from — read before editing

Almost everything here is a generalized copy of the maintainer's private setup, which flows one way:

1. Live install: `~/.claude/` (skills, scripts, commands, agents, rules, the global CLAUDE.md), `~/.codex/`, `~/.agents/skills/`, `~/.gemini/`.
2. A private mirror of that install, in the maintainer's private tooling repo.
3. Here, generalized: no personal or project names, and examples rewritten.

- Change behaviour in the live copy first, then carry it here generalized. Never edit a mirrored file here first, unless it is repo-native.
- Repo-native files are authored here: `README.md`, `CLAUDE.md`, `INSTALL.md`, `install.sh`, `validate.sh`, `tests/`, and every folder `README.md` written for this repo.
- This repo can drift ahead through GitHub web edits. Pull before any work. If a pull lands content changes, port them back to the live copy and the mirror before any other edit; never overwrite this repo from live.
- Generalized copies are deliberately not byte-identical to their sources. The maintainer's sync tool (`scripts/sync-skills.py`) records which differences are sanctioned. Never "fix" a difference by copying live over this repo: that brings back the names the generalization removed.

## Verify loop

```bash
bash validate.sh          # the gate: exits non-zero on any failure, so it can back a pre-commit hook
```

It checks skill frontmatter, that every skill is named in `README.md` and in this file, shell and Python syntax, CRLF, the duplicated device-pair scripts, the bundled selftests and the tests under `tests/`. The lifecycle diagnostic scripts (`currency-check.sh`, `session-evidence.sh`) are different: they exit 0 and report through `FINDING` / `THRESHOLD` lines, so never read their exit code as a pass.

## Public-content rules

- No personal details: names, accounts, emails, machine names, or personal paths. Say "the user", never "the owner" and never a pronoun that implies one person.
- No project names, and no content specific to one project. A mechanism that came from one project stays, under a generic name.
- No `G#NNN` docket tokens and no pointers into private docs in any `.md` file. Scripts may keep `G#NNN` tokens as opaque provenance citations (README, "Provenance markers"), as long as each comment states its reason in full.
- Scan every diff for these before committing, including commit messages, and grep the existing tree from time to time: the baseline is not guaranteed clean.
- LF line endings everywhere. CRLF in a bash script breaks it when run in place.

## When editing SKILL.md content

Every hardening rule in a skill encodes a real failure: never drop or weaken one while restructuring. Threshold values are field-tuned, so treat them as deliberate.

## Lifecycle overrides

There is no context layer here by design. `update-context` must not scaffold HANDOFF.md or memory/ in this public repo; skill-development session state lives in the maintainer's private tooling repo.
