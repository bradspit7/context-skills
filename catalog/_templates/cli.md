---
name: <kebab-case-name>
category: CLI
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

# CLI-specific
binary-name: <bin>
install-via: pip             # pip | npm | homebrew | winget | scoop | cargo | go-install | curl | manual
platform: cross              # cross | windows-only | unix-only | macos-only
---

# <Display Name>

## What it is

<1-3 sentences. What task does this CLI do? Why would Claude use it vs alternatives?>

## When to use

- <concrete scenario>
- <another>

## When NOT to use

- <anti-pattern — when a built-in tool or MCP is better>
- <performance/scale limit>

## Install

```bash
<exact install command for the user's primary platform>
```

**Other platforms:**
- Windows (winget): `winget install <id>`
- macOS (brew): `brew install <formula>`
- Linux (apt/yum/pacman): `<command>`

**Verify:**
```bash
<binary> --version
```

## Invocation

Common invocations Claude uses:
```bash
<example command 1>
<example command 2>
```

Via `python -m <module>` if not on PATH after pip install.

## Example

<Realistic end-to-end: user asks X, Claude runs `<command>`, parses output, responds with Y>

## Pitfalls

- <PATH issue>
- <version incompatibility>
- <known flag gotcha>

## Alternatives

- [[CLIs/<similar>]] — <differences>
- [[MCPs/<similar-mcp>]] — <when the MCP is better>
