# Setup — First time opening this vault

Follow once after vault creation. Takes ~5 minutes.

## 1. Open the vault in Obsidian

1. Launch Obsidian.
2. If prompted with the "Quick start" / vault picker: click **Open folder as vault**.
3. If already in a vault: click the vault switcher (bottom-left) → **Open another vault** → **Open folder as vault**.
4. Navigate to `~/.claude/catalog/` (on Windows, `%USERPROFILE%\.claude\catalog\`) and click **Open**.
5. When Obsidian asks about enabling restricted mode: **Turn off restricted mode** (needed for community plugins below).

On first open, Obsidian creates `.obsidian/` inside the vault — this is normal and expected.

## 2. Install the required community plugins

These are not included with Obsidian; install each once.

### Dataview (critical — category `_index.md` queries depend on it)

1. Open **Settings** (gear icon bottom-left) → **Community plugins** → **Browse**
2. Search: `Dataview`
3. Click **Install** → **Enable**
4. No configuration needed.

**Why:** Every category `_index.md` uses Dataview to auto-render tables of all entries, filtered by rating/status/tags. Without Dataview these queries render as code blocks.

### Local Images Plus (for Web Clipper)

1. **Community plugins → Browse**
2. Search: `Local Images Plus`
3. Install → Enable
4. Settings → Local Images Plus:
   - **Attachment folder**: `_attachments`
   - Enable: download images for pasted content, download for clipped content

**Why:** Without this, Obsidian Web Clipper leaves images as external URLs that break if the source page changes. This plugin saves clipped images into `_attachments/` locally.

### Templater (optional but nice for new entries)

1. **Community plugins → Browse**
2. Search: `Templater`
3. Install → Enable
4. Settings → Templater:
   - **Template folder location**: `_templates`
   - **Trigger Templater on new file creation**: off (keep it manual)

**Why:** Lets you right-click a folder → "Create new note from template" and pick a category template. Without Templater, just copy the template file manually.

## 3. Configure Obsidian Web Clipper to save into `raw/clippings/`

Install the Obsidian Web Clipper browser extension first, then point it here:

1. Click the **Obsidian Web Clipper** icon in the Chrome toolbar.
2. Click the **⚙ settings** icon at top-right of the clipper popup.
3. In **Vaults**, ensure your `catalog` vault is listed. If not:
   - Click **Add vault**
   - Paste the vault's full path (`~/.claude/catalog`, expanded for your machine)
4. In the active template (default is called "Default"):
   - **Note location**: change from `Clippings/` to `raw/clippings/`
   - Name format: keep default, or use `{title}` if you prefer
5. Save.

**Test:** navigate to any article, click the clipper, click **Add to Obsidian**. The file should appear in `raw/clippings/` inside the vault.

## 4. Optional: theme

Settings → Appearance → Base color scheme: **Dark** (or your preference). Community themes are safe to add but not required.

## 5. Verify

- Open `README.md` — should render with clickable category links
- Open `MCPs/_index.md` — should render a Dataview table (may be empty until entries are seeded; that's fine)
- Open graph view (left sidebar's graph icon) — should show nodes for existing files

## 6. After setup

- Claude can immediately read/write the vault via the filesystem (no MCP/sync needed).
- To let Claude consult the catalog from any project, ensure `~/.claude/CLAUDE.md` has the pointer block (the snippet is in this folder's `README.md`).
- New entries: copy a template from `_templates/` or right-click → "Create from template" (if Templater is installed).
