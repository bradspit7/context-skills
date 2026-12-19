# Curation Guide

Self-rules for adding, rating, and maintaining catalog entries. Consult before making judgment calls; update when those calls reveal a new rule.

Written in the curator's own voice: "I" and "my" are whoever curates the catalog.

## Rating scale (0-5)

Rating reflects **my assessment of fit + quality**, not install popularity.

| Rating | Meaning |
|---|---|
| **5** | Essential. I'd be frustrated to work without it. Reach-for-first in its category. |
| **4** | Strong. Clearly earns its slot; recommend frequently. |
| **3** | Solid. Works well for its niche, not universally applicable. |
| **2** | Marginal. Works but has meaningful friction or overlap with better options. |
| **1** | Keep for reference. Either obsolete or only useful in narrow scenarios. |
| **0** | Kept as a cautionary entry — actively don't use, but it's worth remembering why. |
| *(blank)* | `status: untested` — haven't tried it yet, rating pending. |

Rating is relative to its category, not absolute. A 5-star CLI and a 5-star MCP are the best-in-class of their respective shapes, not interchangeable.

## Status

| Status | Meaning |
|---|---|
| `stable` | Works reliably, I've used it in real work. |
| `active` | Shorthand for "stable + currently in use in a live project." Equivalent to `stable` for query/filter purposes. Accepted when an entry is the canonical tool in an ongoing project and I want that fact legible at a glance. |
| `experimental` | Works but has rough edges; I use it but with caveats. |
| `deprecated` | Superseded by a better alternative (linked in `alternatives:`). Keep the entry for historical reference. |
| `untested` | Added based on docs/research, not personally verified. Always paired with blank `rating:`. |

Bump `status:` as evidence accumulates. Don't leave 6-month-old `experimental` entries unexamined — they're either `stable` or `deprecated` by now; pick one.

**Query semantics:** tools that filter on `status:` should treat `stable` and `active` as equivalent for recommendation purposes. The distinction is human-readable — it tells me which of my stable tools are currently load-bearing in a project.

### Status-promotion rubric

What actually counts as "evidence" to bump from one state to the next:

| From → To | Evidence bar |
|---|---|
| `untested` → `experimental` | Installed + invoked at least once; basic workflow executes without errors. No correctness validation needed yet. |
| `experimental` → `stable` | **3+ real uses with no manual correction required** (pattern detected right, no invented claims, outputs accurate without touch-up) — OR auto-research convergence at ≥95% pass rate against representative eval suite. Whichever comes first. |
| `stable` → `active` | Currently load-bearing on an ongoing project. Not an upgrade in quality — just a visibility tag signaling "this is live in a real workstream right now." |
| `active` → `stable` | Workstream ended / project shipped. The tool is still good, just no longer load-bearing on a live project. |
| Any → `deprecated` | Superseded by a better alternative (which MUST be named in `alternatives:`). Keep the entry for historical reference; don't delete. |
| `deprecated` → `untested`/`experimental` | Unusual but valid — if upstream revived or the tool found a new use-case niche. Reset the `last-verified` date. |

**Evidence collection for skills I created myself:**

When I create a skill for the catalog (like `catalog-consultant`, `update-context`, `analyze-context`), I track validation evidence at `_meta/auto-research/<skill>/usage-log.md`. Each real use appends an entry with what worked + what didn't + any eval criteria suggested by observed failures. After 3+ clean entries OR 5 entries with enough failure signal to run auto-research, promote to `stable`.

For skills I didn't create (anything with a community/official/first-party home value), promotion still follows the same bar — 3 clean real uses or formal eval convergence — but the evidence lives in my head or ad-hoc notes unless I explicitly decide to track it.

## When to create an entry

**Do create** for:
- Anything installable that upgrades Claude Code (matches the 10 categories)
- Things I've used even briefly — the catalog is a record, not just a recommendation engine
- Things mentioned to me that I want to evaluate later — mark `status: untested`, rating blank

**Don't create** for:
- Built-in Claude Code features (they're in Claude's system prompt already)
- General-purpose tools with no Claude-specific angle (`curl`, `grep`, `ls`)
- Personal rough-draft ideas — use `raw/notes/` until the idea crystallizes

## When a tool fits two categories

Pick by **how it's installed and invoked**, not by what it does:

- A tool distributed as an MCP server → `MCPs/`, regardless of what service it wraps
- A tool distributed as a skill → `Skills/`, regardless of the task it automates
- A tool distributed as a CLI binary → `CLIs/`
- A tool distributed as a plugin bundle → `Plugins/` (the bundled parts can be cross-linked from their own category's `_index.md` if notable)

Cross-reference via `alternatives:` if the boundary is genuinely blurry (e.g., a service with both MCP and CLI installs — create one canonical entry for the shape I actually use, reference the other in `alternatives:`).

## Sub-categorization within a category folder

Allowed when a category has two or more meaningfully-distinct distribution channels that benefit from being grouped separately.

**Pattern:** `<Category>/<sub-source>/<name>.md` — sub-source folder name is lowercase, hyphenated, and describes the source/channel.

**When to use:**
- Different distribution channels with different install mechanics, discovery patterns, or trust profiles
- The sub-group has or will have 3+ entries (don't sub-categorize for 1-2 entries)
- The sub-group benefits from its own `_index.md` with channel-specific notes

**Examples:**
- `Plugins/godot-assetlib/` — Godot AssetLibrary addons (installed via Godot Editor → AssetLib tab, not Claude Code's plugin system)
- *(hypothetical)* `CLIs/homebrew/`, `CLIs/winget/` — if I curated dozens of platform-specific installs
- *(hypothetical)* `MCPs/first-party/`, `MCPs/community/` — if first-party-vs-community warranted a visual split

**When NOT to use:**
- When the `home:` field (`official` / `community` / `first-party`) already captures the distinction adequately — don't double-encode it
- When there's only 1-2 entries in the sub-group — flat is better
- For ephemeral distinctions that might not matter in 6 months

**Sub-folder `_index.md`** should include:
- One-line description of what the sub-source is
- Install mechanism (because it differs from the parent category's default)
- Sub-group-specific guidance (e.g., "install discipline" notes, phase-of-project fit tables)

**Dataview queries** in the parent category's `_index.md` should use `FROM "ParentCategory"` — Obsidian Dataview's `FROM` is recursive by default, so sub-folders are included automatically. Verify when adding a new sub-folder that parent-category queries still include its entries.

**Grep/recursive search** for Claude's catalog-consultant and `/catalog` skill: use tools that recurse by default (the Grep tool, `rg`, `find`) rather than single-depth glob patterns (`*/*.md`). See the skill's navigation cheat sheet for canonical patterns.

## Writing "When to use" and "When NOT to use"

**"When to use":** concrete trigger scenarios, not generic descriptions. Bad: "use for data analysis". Good: "use when the user asks to analyze a CSV larger than 10MB" or "use when a Python notebook is already open."

**"When NOT to use":** the hardest section, and the most valuable. Surface:
- Overlap with another catalog entry that fits better in the scenario
- Scale ceilings (works at 100 files, not 10K)
- Authentication/permission/cost considerations
- Platform limitations

An entry without a thoughtful "When NOT to use" section is half-finished.

## Tags

- **Format:** lowercase, hyphenated. `#web-scraping`, not `#webScraping` or `#web_scraping`.
- **Use-case tags only.** Tags describe *what the tool is for*, not *what type it is* (category handles that).
- **Standard tag list** (add to this as the catalog grows):

  **Work domain:** `research`, `coding`, `writing`, `documentation`, `debugging`, `testing`, `design`, `data-analysis`, `devops`, `automation`
  **Content format:** `video`, `image`, `audio`, `pdf`, `markdown`, `spreadsheet`, `code`
  **Integration:** `github`, `google-drive`, `slack`, `notion`, `linear`, `obsidian`
  **Language/stack:** `python`, `javascript`, `typescript`, `rust`, `go`, `bash`
  **Attribute:** `local-only`, `cloud`, `free`, `paid`, `experimental`

- **Avoid over-tagging.** 2-5 tags per entry; more than 7 is noise.

## Cross-linking

Always fill `alternatives:` if genuine alternatives exist. The graph view is only useful if entries are linked.

Rules for `requires:`:
- List only *hard* prerequisites (the tool won't work without them)
- Don't list transitive deps (the required entry's own `requires:` handle that)
- If it's a soft suggestion ("works better with X"), mention in the body, not `requires:`

**Accepted `requires:` value shapes:**
1. **Wiki-links to catalog entries** — the canonical form: `- "[[CLIs/python]]"` — use whenever the requirement is itself something worth cataloging
2. **Free-text for external constraints** — acceptable for engine/platform/version constraints that aren't catalog-worthy entries on their own: `- "Godot 4.4+"`, `- "macOS only"`, `- "Node 18+"`

The Obsidian graph view only renders wiki-link requires. Free-text requires still show up when reading the entry but won't contribute to the graph. That's intentional — external-engine requirements are noise in the graph.

**Conventions on `home:`:**

Standard values: `official` | `community` | `first-party` | `unknown`.

Parenthetical qualifiers are allowed when a standard value needs nuance: `first-party (project)`, `community (fork)`, `official (archived)`. Query/filter tools should match on the base word (`first-party`, `community`, etc.) — the qualifier is for human readers.

## When to flag to `_meta/log.md`

- Orphan entries (no `requires:` in, no `alternatives:` out): add a linting note if the orphan state is surprising, skip if it's a truly standalone tool
- Contradictions between entries (entry A says X is fine, entry B says X is broken): always flag
- Stale claims (install command doesn't work, URL 404s): always flag + bump `status: untested`
- Missing templates, broken Dataview queries, schema drift: always flag

Format:
```
- YYYY-MM-DD: <brief description> — <entry path>
```

## Ratings evolution

Rate conservatively. A new entry starts at 3 unless I have strong evidence. Bumping to 4 or 5 should follow sustained use, not first impressions. Dropping to 2 or 1 should follow a specific failure, documented in the body's Pitfalls section.

Never rate based on:
- GitHub stars
- skills.sh install counts
- Social media hype
- My mood on a given day

## Review cadence

- **Every major addition** (10+ new entries in a session): scan `_meta/log.md`, resolve anything overdue.
- **Monthly** (manual reminder): pass through `last-verified` dates; anything >6 months gets re-checked or bumped to `status: untested`.
- **Quarterly**: read 10 random entries cold; are they still useful? Does the schema still fit? Adjust templates/CLAUDE.md if drift accumulated.
