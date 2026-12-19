---
name: source-command-memory-search
description: "Run /memory-search against the local shared notes index. Locate exact terms, quoted phrases or Boolean matches and verify the source files."
---

# Search the shared notes from Codex

Read `~/.claude/commands/memory-search.md` for current query syntax, index recovery and reporting. Pass the user's query as data, never as a shell expression. In PowerShell run

```powershell
python "$HOME/.claude/memory-sync/build-search-index.py" --query "$query" --limit 10
```

Verify resolved corpus roots with `--roots` if coverage is uncertain. Follow the shared recovery procedure for a missing index or malformed query. Distinguish missing sources from zero hits. Check a known term before concluding absence. Read the matching documents and link current paths with only relevant snippets. Do not edit source notes, write Codex memory or claim the index includes all sessions.
