---
name: source-command-recall
description: "Run /recall to find prior decisions in shared notes by keyword and, where installed, semantic search. Return source-backed results."
---

# Recall shared notes in Codex

Read `~/.claude/commands/recall.md` now. Follow `~/.agents/skills/source-command-memory-search/SKILL.md` for the text query through `python "$HOME/.claude/memory-sync/build-search-index.py" --query "$query" --limit 10`. Use the current query as one literal argument.

Confirm a local semantic index and runnable search helper before adding semantic hits. If unavailable, say the search was keyword-only. Interleave and deduplicate by file, labeling actual evidence as `[fts]`, `[sem]` or `[both]`. Follow a concept miss into the relevant project memory index. Verify matches against current files before quoting. Keep unrelated personal details private. Do not alter notes or invoke an external embedding service.
