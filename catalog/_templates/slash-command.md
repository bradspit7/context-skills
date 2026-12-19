---
name: <kebab-case-name>
category: Slash-command
status: untested
rating: 
last-verified: YYYY-MM-DD
tags:
  - <use-case-tag>
source: 
home: first-party
license: 
cost: free
requires: []
conflicts: []
aliases: []

# Slash-command-specific
command-name: /<name>
location: global             # global (~/.claude/commands/) | project (.claude/commands/)
takes-arguments: true        # whether $ARGUMENTS is used
---

# <Display Name>

## What it is

<1-3 sentences. What does this slash-command do when invoked?>

## When to use

- <concrete trigger scenario>
- <typical invocation example>

## When NOT to use

- <when natural-language prompting is equivalent>
- <when a skill's auto-triggering would serve better>

## Install

Save to `~/.claude/commands/<name>.md` (global) or `.claude/commands/<name>.md` (project):

```markdown
---
description: <short description shown in /help>
---

<the prompt body; use $ARGUMENTS for user input>
```

**Restart Claude Code** (or wait for next session) to load the new command.

## Invocation

```
/<name> [arguments]
```

## Example

**Input:** `/<name> some argument`

**Claude's response:** <what happens>

## Pitfalls

- <argument parsing edge case>
- <scope visibility — global vs project precedence>
- <name collision with built-in commands>

## Alternatives

- [[Skills/<auto-triggered-alternative>]] — when auto-triggering is preferred
- [[Prompt-templates/<manual>]] — when flexibility matters more than brevity
