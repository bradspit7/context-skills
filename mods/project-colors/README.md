# project-colors

A Claude Code mod that gives each project's sessions their own dark color theme in the Claude desktop and phone apps, so you can tell at a glance which project a session belongs to before you type into it.

The project table at the top of `hooks/register.ts` ships with three example projects. Replace them with your own:

| Project (example) | Folder under the projects folder | Color |
| --- | --- | --- |
| Dev tools (the central tooling repo) | `Dev tools`, `dt-*` | orange |
| Website (a website project) | `website-main`, `website-*` | purple |
| Records app (a project that handles sensitive personal data) | `Records-App` (renamed twice), `RecordsTool*` | blue, the only blue |

The projects folder is the folder every project sits in, named by `PROJECTS_PARENT` at the top of `hooks/register.ts` (default `projects`, so `~/projects/<folder>` or `C:\projects\<folder>`). A session is matched by its git repository's main folder first, so every worktree (a sibling folder or `.claude\worktrees\<name>`) gets its project's color whatever it is called; when git gives no answer, the folder names above decide. Names match whatever separates their words, so `Records App`, `Records-App` and `records_app` are one name: a rename that only swaps spaces for hyphens keeps the color (measured once: such a rename lost its sessions' colors until this rule went in). A folder of no listed project keeps the app's normal look. Give the project whose sessions are most costly to mistake (in the source setup, the one that writes sensitive personal data) a hue no other project comes within 60 degrees of.

Every palette is dark only. The backgrounds are the same plain near-black in every project (`#050505` to `#151515`, never pure black) and body text is plain white. The project's color is on the dimmer text, borders, icons, links and buttons. Errors stay red, success green and warnings amber everywhere. Nothing else is drawn: no band, pane, status line, toast or command. The terminal and VS Code draw no theme.

An earlier look, with each project's color on the backgrounds and all text white, is still in the code: set `STYLE` to `'tinted-page'` at the top of `hooks/register.ts`.

Since 0.4.0 the desktop app also draws the conversation's rows in a style of their own, beside the colors, which it leaves as they are: your own messages sit in a box with a very faint fill of the project's color and a thin border in it (Claude's replies stay unboxed); tool-call rows are in the code font and a dimmer tone of the project's color, on the chat area's own color so they show no box; headings are semibold at 17 pt, still white; and message text has a little more line height (24 pt). Its values are `ROW` and `rowStyleFor` in `hooks/register.ts`. A tool row takes no font size, and one heading size covers every heading level. A Claude build before 2.1.336 refuses a theme carrying a style, so the mod then sends the look without it. `node project-colors/preview/rows.mjs` writes `preview/rows.html`, every project with and without the style.

Since 0.5.0 each project's code blocks use a highlighting theme of its own, by the name the desktop app's code theme picker gives it (in the examples: Ayu Dark for Dev tools, Rosé Pine for Website, Tokyo Night for Records app). These themes bring their own colors and background to a code block, in place of the app's Claude Dark colored from the project's palette. Each is `code` in the project table; a name the app does not offer is ignored there in silence, so `CODE_THEMES` in `hooks/register.ts` lists the ones it does.

Each project also has a small mark behind the chat (in the examples: a hub, a bright centre wired to five rings, for Dev tools; rising chevrons for Website; a shield for Records app). The hub replaced an eye in a triangle in 0.5.0, picked from a side-by-side comparison that `node project-colors/preview/accents.mjs <out dir>` builds for `compare-choices.py`. On the desktop it sits top-left of the chat area, just right of the session list (the right-hand panel covers the top-right corner); on the phone, top-right below the header. The background around it is transparent and the app's panels stay solid, so the dark looks the same as without it. The marks are built into `hooks/marks.js` by `python preview/make-marks.py` (it needs Pillow, numpy and opencv-python). Besides drawing marks outright, it can read a project's own logo file from its repository (under `PROJECTS_ROOT`, default `~/projects`) and trace it into filled outlines (`traced_mark`; an example line is in the script); run it again if a logo changes. Every mark must be a line drawing: the app's background loads nothing, and a logo placed in it as a picture never shows there, though a browser preview shows it (two traced-logo marks were missing for that reason until 0.3.1). Their placement is `MARK` in `hooks/register.ts`. A project with no mark still gets its colors and row style, with no background.

## Where it lives and how it starts

This folder is both the mod and a local plugin marketplace named `local-mods`. Installing it keeps a copy in `~/.claude/plugins/cache/local-mods/project-colors/<version>/`, and it starts by itself in every new session on that machine. After editing it, raise `version` in `.claude-plugin/plugin.json` and run `claude plugin update project-colors@local-mods` so the copy is refreshed (measured 2026-11-15: an edit without this left the copy on the old version). A session that is already open keeps its look until `/reload-plugins` or a restart.

The mod sends its look in the shape the running Claude build takes. A background is named `scene` from build 2.1.325 and `id` in 2.1.321, and a build refuses the shape it does not know whole, colors included: on 0.3.1 a machine on 2.1.321 showed no theme at all, with no message (measured 2026-11-16). Since 0.3.2 the mod tries each shape, newest first, then the colors alone. The test kit applies the running build's own check, so run `claude plugin test project-colors` with the app's own CLI on each machine; the `claude` on PATH can be an older CLI that cannot load the mod. The tests (`tests/project-colors.test.ts`) need that test kit (`claude-code/testing`); they do not run under plain node.

## Turning it off

```bash
claude plugin disable project-colors@local-mods
```

`claude plugin enable project-colors@local-mods` turns it back on. To remove it entirely: `claude plugin uninstall project-colors@local-mods`, then `claude plugin marketplace remove local-mods`. In the desktop app the `claude` command is the embedded CLI under `%LOCALAPPDATA%\Claude-Data\...\claude-code\<version>\<hash>\claude.exe`.

## Installing

From a shell, with this repo checked out:

```bash
claude plugin marketplace add "<path-to-this-repo>/mods/project-colors"
```

```bash
claude plugin install project-colors@local-mods --scope user
```

On another machine, `git pull` first, then the same two commands.

## Adding a project or changing a color

The project table is at the top of `hooks/register.ts`: one line per project, with its folder, any worktree prefixes and its hue. Set `PROJECTS_PARENT` there to your projects folder's name. Give the project a mark in `MARKS` in `preview/make-marks.py` and run that script again, and update the tables in `tests/project-colors.test.ts` (its cases, `SCENE`, `CODE_THEME` and `MARK_PIECE`), which name every listed project. Then:

```bash
claude plugin validate project-colors
```

```bash
claude plugin test project-colors
```

```bash
node project-colors/preview/build.mjs
```

The last one writes `preview/palettes.html`, a side-by-side sketch of every palette in both styles, built from the same data the mod sends.
