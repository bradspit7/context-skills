---
description: Query the user's tool catalog at ~/.claude/catalog/ for tool recommendations
argument-hint: "[category] [use-case keywords]"
---

You are consulting the user's catalog of Claude Code tools at `~/.claude/catalog/` (an Obsidian vault of one Markdown entry per tool, with `tags:`, a rating and a status in each entry's frontmatter, and an `_index.md` per category).

**Query arguments provided:** $ARGUMENTS

## Resolution logic

Parse `$ARGUMENTS` as follows:

### Case 1 — No arguments
List all 10 categories with entry counts:

```bash
for d in ~/.claude/catalog/MCPs ~/.claude/catalog/Skills ~/.claude/catalog/Plugins ~/.claude/catalog/Connectors ~/.claude/catalog/CLIs ~/.claude/catalog/Hooks ~/.claude/catalog/Slash-commands ~/.claude/catalog/Keybindings ~/.claude/catalog/Prompt-templates ~/.claude/catalog/Workflow-recipes; do
  count=$(ls "$d"/*.md 2>/dev/null | grep -v "_index" | wc -l)
  echo "$(basename $d): $count entries"
done
```

Return the result as a formatted list, pointing the user to each category's `_index.md`.

### Case 2 — First argument is a category name

Recognized categories (case-insensitive): `MCP` (`MCPs`), `Skill` (`Skills`), `Plugin` (`Plugins`), `Connector` (`Connectors`), `CLI` (`CLIs`), `Hook` (`Hooks`), `Slash-command` (`Slash-commands`), `Keybinding` (`Keybindings`), `Prompt-template` (`Prompt-templates`), `Workflow-recipe` (`Workflow-recipes`).

Read `~/.claude/catalog/<Category>/_index.md` and list its entries. If additional use-case keywords follow the category (e.g., `/catalog MCP research`), filter entries whose `tags:` contain the keywords.

### Case 3 — First argument is NOT a category (i.e., use-case keywords)

Treat all arguments as use-case keywords. Search across all content folders for entries tagged with those keywords. **Use the Grep tool (recursive by default) — NOT `grep ... */*.md` which only matches 2 levels and misses sub-categorized entries like `Plugins/godot-assetlib/*.md`.**

```
Grep(pattern: "tags:.*$ARG1", path: "~/.claude/catalog", glob: "*.md")
```

Or equivalent via Bash:
```bash
find ~/.claude/catalog -type f -name "*.md" -not -name "_index.md" -exec grep -l -i "  - $ARG1" {} \;
```

Rank results by tag-match-count × rating (stable/active > experimental > untested).

## Response format

```
## Catalog query: "$ARGUMENTS"

**Top matches:**

1. **[Category/name](~/.claude/catalog/<Category>/<name>.md)** — <rating stars> · <status>
   <1-2 line why it matches>

2. **[Category/name](~/.claude/catalog/<Category>/<name>.md)** — <rating> · <status>
   <why>

3. …

**Also consider:** (if partial matches exist)

- …

**Catalog stats:** N entries matched across M categories.
```

## Rules (the same ones a catalog-consulting skill follows)

1. Always read `~/.claude/catalog/CLAUDE.md` first to confirm navigation rules.
2. Never glob all `*.md` in the vault — use per-category `_index.md` + targeted grep.
3. Cite full file paths so the user can click to open in Obsidian.
4. If no matches, say so explicitly. Don't fabricate entries. Suggest checking `_meta/sources.md` for registries the catalog doesn't cover yet.
5. Honor the curation-guide ranking: fit > rating. A perfect-match untested entry beats an off-topic 5-star entry.
