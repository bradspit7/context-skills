---
name: <kebab-case-name>
category: Hook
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

# Hook-specific
hook-event: PostToolUse      # SessionStart | UserPromptSubmit | PreToolUse | PostToolUse | Stop | SubagentStop
hook-scope: global           # global (~/.claude/settings.json) | project (.claude/settings.json)
matcher: ""                  # regex or literal, if the event supports it
---

# <Display Name>

## What it is

<1-3 sentences. What behavior does this hook automate? What event triggers it?>

## When to use

- <concrete scenario>
- <another>

## When NOT to use

- <when memory/preferences would be cleaner than a hook>
- <performance concern — hooks run synchronously in many events>

## Install

Add to `~/.claude/settings.json` (global) or `.claude/settings.json` (project):

```json
{
  "hooks": {
    "<EventName>": [
      {
        "matcher": "<regex or literal>",
        "hooks": [
          {
            "type": "command",
            "command": "<shell command>"
          }
        ]
      }
    ]
  }
}
```

**Verify:** trigger the event (e.g., submit a prompt for `UserPromptSubmit`, run a matching tool for `PreToolUse`) and confirm the command executes.

## Invocation

Automatic on `<hook-event>` when `<matcher>` matches. No direct invocation by Claude.

## Example

<Realistic scenario: user does X, hook fires, runs <command>, result is Y>

## Pitfalls

- <blocking vs non-blocking concern>
- <JSON output parsing requirement>
- <stdin/stdout conventions for the hook>
- <failure behavior — does the tool call get blocked?>

## Alternatives

- [[Prompt-templates/<alternative>]] — when a prompt-based approach is cleaner
- [[Slash-commands/<alternative>]] — when explicit invocation is better than automatic triggering
