---
name: <kebab-case-name>
category: MCP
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

# MCP-specific
mcp-server-id: <id-used-in-settings.json>
transport: stdio          # stdio | http | sse
install-method: plugin    # plugin | npm | docker | manual
---

# <Display Name>

## What it is

<1-3 plain-English sentences. What problem does this MCP solve? What does it expose?>

## When to use

- <concrete trigger scenario>
- <another scenario>

## When NOT to use

- <anti-pattern or limitation>
- <scale/scope ceiling>

## Install

```bash
<exact install command>
```

**Platform notes:** <Windows / macOS / Linux caveats if any>

**Post-install config** (add to `~/.claude/settings.json` if not auto-registered):
```json
{
  "mcpServers": {
    "<server-id>": {
      "command": "<binary>",
      "args": [],
      "env": {}
    }
  }
}
```

## Invocation

<How the MCP's tools appear to Claude — typical tool names exposed, e.g., `mcp__<name>__<tool>`. What queries/actions trigger them.>

## Example

<Realistic end-to-end scenario: user asks X, Claude calls tool Y, receives Z, responds W.>

## Pitfalls

- <known issue>
- <version gotcha>
- <auth/rate-limit issue>

## Alternatives

- [[MCPs/<similar-entry>]] — <1-line how it differs>
- [[Skills/<alternative>]] — <1-line alternative approach>
