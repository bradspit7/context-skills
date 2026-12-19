# Tool catalog — vault instructions

## What this vault is

A curated catalog of things that make Claude Code more capable: MCPs, Skills, Plugins, Connectors, CLIs, Hooks, Slash-commands, Keybindings, Prompt-templates, and Workflow-recipes. Every entry has a standardized schema so you (Claude) can reason about fit for a given project.

## Navigation order — FASTEST-FIRST

**Do NOT glob `**/*.md` across the vault.** The per-category `_index.md` files exist so you don't have to.

1. **`README.md`** — category map + orientation
2. **`<category>/_index.md`** — all entries in a category with one-liner summaries
3. **Individual entry files** — only when you need the details (When-to-use, Example, Pitfalls, etc.)

## Query patterns

- "Tools for [use-case]" → grep `tags:` across all category folders, or read all `_index.md` files and filter
- "MCPs rated ≥ 4" → filter entries in `MCPs/` on `rating:` field
- "What works with X" → follow the `requires:` and `alternatives:` wiki-links from X's entry
- "What's new since [date]" → check `_meta/log.md` and `_meta/changelog.md`

## Schema contract

Every entry MUST have YAML frontmatter (universal + category-specific) followed by body sections in fixed order:

1. What it is
2. When to use
3. When NOT to use
4. Install
5. Invocation / Usage
6. Example
7. Pitfalls
8. Alternatives

Optional body sections (add only when useful): Why rated X, Config snippets, Related reading, Changelog.

See `_templates/<category>.md` for the exact per-category starter.

### Required universal frontmatter

```yaml
---
name: <canonical-name>
category: MCP | Skill | Plugin | Connector | CLI | Hook | Slash-command | Keybinding | Prompt-template | Workflow-recipe
status: stable | active | experimental | deprecated | untested
rating: 0-5 | blank                    # personal rating of fit+quality, not install popularity
last-verified: YYYY-MM-DD              # when the curator last confirmed behavior
tags: [lowercase-hyphenated-use-case-tags]
source: <canonical URL to docs/repo/product>
home: official | community | first-party | unknown      # parenthetical qualifier allowed, e.g. "first-party (project)"
license: <SPDX identifier or "unknown">
cost: free | freemium | paid
requires: []                           # wiki-links to other catalog entries; OR free-text for external constraints like "Godot 4.4+"
conflicts: []                          # things that shouldn't be used together
aliases: []                            # alternate names for fuzzy lookup
---
```

Category-specific YAML extensions live in each template.

**Status notes:** `stable` and `active` are equivalent for filtering; `active` is shorthand for "stable + currently load-bearing in a live project." See `_meta/curation-guide.md` for the full enum.

**Sub-categorization:** entries MAY live in a sub-folder within their category (`<Category>/<sub-source>/<name>.md`) when a category has distinct distribution channels. The Plugins/ folder currently sub-divides into plugins from the Claude Code marketplace (flat `Plugins/*.md`) vs the Godot AssetLibrary (`Plugins/godot-assetlib/*.md`). Dataview queries use `FROM "<Category>"` (recursive by default); grep-based lookups must use recursive tools (Grep/rg/find), not single-depth shell globs like `*/*.md`.

## Adding a new entry

1. Copy `_templates/<category>.md` to `<category>/<name>.md` (filename matches `name:` field, kebab-case)
2. Fill frontmatter completely. `last-verified: YYYY-MM-DD` = today's date
3. Cross-link via `requires:` and `alternatives:` using `[[Folder/filename-without-md]]` form
4. Add a one-liner to `<category>/_index.md` under "All entries"
5. If notable, add a dated line to `_meta/changelog.md`

## Updating an existing entry

- Bump `last-verified:` to today
- If behavior changed, append a dated note to the body's optional "Changelog" section
- Update `status:` if state changed (stable ↔ experimental ↔ deprecated ↔ untested)

## Flagging issues

When you spot problems during browsing:

- **Orphan entries** (no `requires:` in, no `alternatives:` out) → note in `_meta/log.md`
- **Contradictions** between entries → note in `_meta/log.md`
- **Stale claims** (install commands that don't work, URLs that 404) → note in `_meta/log.md`, also bump `status:` to `untested` if you can't verify

Format: `- YYYY-MM-DD: <brief description> — <entry path>`

## Raw folder protocol

- **`raw/clippings/`** — Obsidian Web Clipper's default save location. Contains raw HTML-to-markdown captures. NOT entries.
- **`raw/registry-dumps/`** — Bulk imports from skills.sh, Claude Code plugin marketplace, modelcontextprotocol.io/servers, etc. Pre-curation source material; filename format: `<source>-YYYY-MM-DD.md`.
- **`raw/notes/`** — Ad-hoc scratch. Promote to a real entry once it's worth a proper writeup.

When curating from `raw/`: create the real entry in its type folder, do NOT delete the raw material (historical reference).

## Conventions

- **Tags**: lowercase, hyphenated (`#research`, `#web-scraping`, `#python`, `#documentation`)
- **Category values**: TitleCase-hyphenated matching folder name (`MCP`, `Slash-command`, `Workflow-recipe`)
- **Wiki-links**: `[[Folder/filename-without-md]]` form
- **Dates**: ISO `YYYY-MM-DD`
- **Filenames**: kebab-case, matches `name:` field exactly

## Do NOT

- Add entries about the vault itself (meta-entries). Use `_meta/*.md` for that.
- Create duplicate entries because a tool fits two categories. Pick one canonical home by "how is it installed / invoked." Cross-reference via `alternatives:`.
- Inline large attachments. Save images to `_attachments/` and link via `![[image.png]]`.
- Glob all files in the vault — wastes tokens and defeats the index-first design.
- Treat `raw/clippings/*.md` as entries. They're raw source material, not curated content.

## When recommending entries to the user

Always cite the entry's vault path, e.g., `~/.claude/catalog/MCPs/context7.md`, so they can click to open it in Obsidian.

Rank recommendations by fit (not rating alone). An `untested` entry that perfectly matches the use-case beats a 5-star entry that only partially fits.
