---
name: <kebab-case-name>
category: Plugin
status: untested
rating: 
last-verified: YYYY-MM-DD
tags:
  - <use-case-tag>
source: https://
home: official
license: unknown
cost: free
requires: []
conflicts: []
aliases: []

# Plugin-specific
plugin-source: marketplace    # marketplace | git | local
marketplace-id: <id>
bundles:                       # what's inside the plugin
  skills: []                  # wiki-links to Skills/ entries this plugin bundles
  commands: []                # wiki-links to Slash-commands/ entries
  hooks: []                   # wiki-links to Hooks/ entries
  mcps: []                    # wiki-links to MCPs/ entries
---

# <Display Name>

## What it is

<1-3 sentences. What does this plugin bundle? Who maintains it?>

## When to use

- <concrete trigger>
- <scenario>

## When NOT to use

- <overlap with simpler alternatives>
- <scope mismatch>

## Install

```bash
claude plugin install <marketplace-id>
```

Or via marketplace URL:
```bash
claude plugin marketplace add <url>
claude plugin install <name>
```

## Invocation

After install, the bundled skills/commands/hooks/MCPs become available:
- <list key bundled items and how they trigger>

## Example

<Realistic end-to-end use of one key bundled feature>

## Pitfalls

- <known issue>
- <update/compatibility issue>

## Alternatives

- [[Plugins/<similar>]] — <how it differs>
- Installing individual skills/MCPs from the bundle separately — <when that's preferred>
