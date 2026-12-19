---
name: <kebab-case-name>
category: Keybinding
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

# Keybinding-specific
chord: "ctrl+shift+x"        # the key combo
action: "command"            # command | insert-text | submit | tool-call
---

# <Display Name>

## What it is

<1-3 sentences. What does this keybinding do? What workflow does it accelerate?>

## When to use

- <scenario where repeated typing is eliminated>
- <when the action is frequent enough to warrant muscle memory>

## When NOT to use

- <when the chord conflicts with OS/terminal bindings>
- <when the action is rare — keybindings have cognitive cost too>

## Install

Add to `~/.claude/keybindings.json`:

```json
{
  "keybindings": [
    {
      "key": "<chord>",
      "command": "<command-to-run or text to insert>"
    }
  ]
}
```

**Verify:** restart Claude Code (or use the keybindings hot-reload if available), press the chord, confirm the action executes.

## Invocation

Press `<chord>` in the Claude Code session.

## Example

<What user's workflow looks like before and after — the accelerated action>

## Pitfalls

- <OS-level conflicts (Windows vs macOS chord differences)>
- <terminal emulator interception>
- <chord discovery — easy to forget without a reminder>

## Alternatives

- [[Slash-commands/<alt>]] — explicit invocation via `/<name>`
- [[Prompt-templates/<alt>]] — paste-based approach
