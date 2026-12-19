# Tool catalog (structure only)

A curated catalog of everything that can make Claude Code more capable: plugins, skills, MCPs,
connectors, CLIs, hooks, slash-commands, keybindings, prompt-templates and workflow-recipes. It is
an Obsidian vault at `~/.claude/catalog/`, read by Claude in any project, and Claude consults it
before recommending a tool.

This folder publishes the catalog's **structure**, so you can build your own: the schema and
navigation rules (`CLAUDE.md`), the one-time Obsidian setup (`SETUP.md`), one starter template
per category (`_templates/`) and the curation rules (`_meta/curation-guide.md`). The source
catalog's roughly 280 entries are not published, and neither are its changelog, lint log or
per-project tooling map. The one category that is published in full is the workflow recipes, in
this repo's `workflows/` folder.

## Layout

```
~/.claude/catalog/
  CLAUDE.md                vault instructions: navigation order, schema contract, conventions
  README.md                category map and orientation (your own copy of this file)
  SETUP.md                 one-time Obsidian setup
  MCPs/                    one folder per category ...
    _index.md              ... each with an index of its entries (one-liner per entry)
    context7.md            ... and one entry file per tool, named after its `name:` field
  Skills/  Plugins/  Connectors/  CLIs/  Hooks/  Slash-commands/
  Keybindings/  Prompt-templates/  Workflow-recipes/
  _templates/              one starter per category (copy, rename, fill)
  _meta/                   curation-guide.md, changelog.md, log.md, sources.md
  raw/                     pre-curation material, never entries
    clippings/             Obsidian Web Clipper's save target
    registry-dumps/        bulk imports (skills.sh, the plugin marketplace, MCP registries)
    notes/                 ad-hoc scratch
  _attachments/            images
```

In your own vault's `README.md` the folder column is wiki-links, so it renders as clickable links in
Obsidian (`SETUP.md` step 5 checks this):

| Category | Folder | What it is |
|---|---|---|
| **MCP** | [[MCPs/_index]] | Model Context Protocol servers |
| **Skill** | [[Skills/_index]] | Installable agent skills (skills.sh, anthropic-skills, superpowers, etc.) |
| **Plugin** | [[Plugins/_index]] | Claude Code plugins (bundle of skills + commands + hooks) |
| **Connector** | [[Connectors/_index]] | Service integrations (GitHub, Slack, Linear, etc.) |
| **CLI** | [[CLIs/_index]] | Command-line tools Claude invokes (yt-dlp, gh, ffmpeg, etc.) |
| **Hook** | [[Hooks/_index]] | Automated harness behavior configured via settings.json |
| **Slash-command** | [[Slash-commands/_index]] | `/foo` commands (global or project scope) |
| **Keybinding** | [[Keybindings/_index]] | Custom keyboard shortcuts |
| **Prompt-template** | [[Prompt-templates/_index]] | Reusable prompt patterns |
| **Workflow-recipe** | [[Workflow-recipes/_index]] | Multi-step patterns combining entries across categories |

A category MAY sub-divide by distribution channel (`<Category>/<sub-source>/<name>.md`, for
example `Plugins/godot-assetlib/`); see `_meta/curation-guide.md` for when.

## Building your own

1. Copy this folder to `~/.claude/catalog/` and create the category folders above.
2. Give each category an `_index.md`. Its shape, using the workflow-recipe category as the example:

   ````markdown
   ---
   category-index: Workflow-recipe
   ---

   # Workflow-recipes

   One line on what the category holds.

   ## All entries

   ```dataview
   TABLE rating, status, tags, last-verified
   FROM "Workflow-recipes"
   WHERE category = "Workflow-recipe"
   SORT rating DESC, file.name ASC
   ```

   The table above renders only in Obsidian; this list is the same set as plain text, for a
   reader of the raw file (Claude). Keep it in step when an entry is added.

   - [[Workflow-recipes/<name>]] (<status>): <one-liner>.
   ````

   The plain list matters: Claude reads the raw markdown, where a Dataview block is only code.
3. Create `_meta/changelog.md` and `_meta/log.md` empty; `CLAUDE.md` says when to write to each.
4. Add entries by copying `_templates/<category>.md` (the steps are in `CLAUDE.md`, *Adding a new
   entry*).
5. Add a `.gitattributes` with `* text=auto eol=lf` if the vault is a git repo on Windows. Without
   it every checkout re-introduces CRLF, and a CRLF'd `*.workflow.js` passed to the Workflow tool by
   `scriptPath` is refused by the permission layer ("control characters").
6. Do the Obsidian setup in `SETUP.md` (Dataview is required for the index tables).

## How the global rulebook tells Claude to consult it

The global `~/.claude/CLAUDE.md` carries a pointer block, so every project knows the catalog
exists. The source setup's block, lightly generalized, which you can paste as is:

```markdown
## Tool catalog

A curated catalog of plugins, skills, MCPs, connectors, CLIs, hooks, slash-commands, keybindings,
prompt-templates, and workflow-recipes that upgrade Claude Code lives at `~/.claude/catalog/`.

**When to consult it:** whenever the user says anything like:
- "What's good for [X]?"
- "Is there a tool/MCP/skill/plugin for [Y]?"
- "Recommend something for this project"
- "How do I do [task]?" — where a specialized tool might exist
- Proactively: when the user describes a new project and mentions a use-case (research, video,
  frontend, game-dev, data, etc.) that matches a catalog tag

**How to consult it:**

1. Read `~/.claude/catalog/CLAUDE.md` first — it has the vault's navigation rules and schema.
2. Start at `~/.claude/catalog/README.md` for category orientation.
3. Go to the relevant `<category>/_index.md` before opening individual entries. **Do NOT glob all
   `*.md` files** — the per-category index exists to avoid that.
4. Only read individual entries when you need the "When to use", "Example", or "Pitfalls" details.

**When recommending:** cite the full path to the entry file (e.g.,
`~/.claude/catalog/MCPs/context7.md`) so the user can click through in Obsidian. Rank by fit (not
rating alone) — an `untested` entry that perfectly matches the use-case beats a 5-star entry that
only partially fits.

**When Claude adds/modifies catalog content:** follow the vault's `CLAUDE.md` schema contract; add
dated entries to `_meta/changelog.md` for notable changes.
```

The global rulebook also points at individual recipes by path where a rule depends on one (for
example the review-fleet runnable and the preview-harness recipe), which is why the recipes keep
their `~/.claude/catalog/Workflow-recipes/` paths.

The source setup adds two optional ways in: a `/catalog` slash command (`/catalog research MCPs`,
`/catalog python CLI`) that follows the same index-first rules, and a catalog-consultant skill that
triggers on tool-recommendation questions. Neither is required: the pointer block alone is enough.

## How to use it as a person

Browse in Obsidian. Each category's `_index.md` shows its entries plus a Dataview table, and the
graph view shows how tools relate through their `requires:` and `alternatives:` links. Two useful
queries:

```dataview
TABLE rating, status, tags
FROM "MCPs"
WHERE rating >= 4
SORT rating DESC
```

```dataview
LIST
FROM ""
WHERE contains(tags, "research")
SORT file.name
```
