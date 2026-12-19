---
name: <kebab-case-name>
category: Skill
status: untested
rating: 
last-verified: YYYY-MM-DD
tags:
  - <use-case-tag>
source: https://
home: community         # official | community | first-party (Anthropic) | unknown
license: unknown
cost: free
requires: []
conflicts: []
aliases: []

# Skill-specific
skill-install: npx-skills   # npx-skills | clone | plugin-marketplace | manual
trigger-patterns:
  - "how do I X"
  - "is there a skill for Y"
---

# <Display Name>

## What it is

<1-3 sentences. What does this skill do? When does Claude invoke it?>

## When to use

- <concrete trigger>
- <scenario>

## When NOT to use

- <anti-pattern>
- <other skills that fit better for overlapping cases>

## Install

```bash
npx skills add <owner>/<repo> --skill <skill-name> --agent claude-code -g -y
```

**Alternative install** (if npx-skills doesn't support it): clone directly and copy to `~/.claude/skills/<name>/`:
```bash
git clone <repo> /tmp/<name>
cp -r /tmp/<name>/<skill-dir> ~/.claude/skills/<name>
```

## Invocation

Claude auto-discovers installed skills on session start. Invoke via the `Skill` tool:
- Skill name: `<name>` (or `<plugin>:<name>` if plugin-namespaced)
- Trigger phrases: <list from `trigger-patterns:` above>

## Example

<Realistic example: user says "...", Claude invokes skill, skill output is "...">

## Pitfalls

- <known issue>
- <conflict with another skill>

## Alternatives

- [[Skills/<similar-entry>]] — <1-line how it differs>
- [[Workflow-recipes/<manual-recipe>]] — <1-line manual alternative>
