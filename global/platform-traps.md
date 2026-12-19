# Platform traps

Traps in Claude Code, its desktop app, the Workflow tool, Windows and the tools around them, plus a
few traps in building checks and measurements on top of them. Every entry came from a real failure:
something that looked fine, was measured, and was not. Version numbers and dates are kept where the
behaviour may change; re-check a trap against your own version before relying on its details.

Each entry says what happens, how to detect it, and the fix. The Windows authoring traps for
specific file types (`.ps1`, `.py`, `.sh`, hook configs, `.gitattributes`, `.gitignore`) live in
`rules/windows-authoring.md`; the testing traps in `rules/testing.md`.

---

## Claude Code harness

### An agent type pins its own model and rulebook

**What happens.** In the Agent tool and Workflow `agent()` calls, `agentType` resolves to an agent
definition whose frontmatter can pin a model, and that pin silently wins over the session's model
when the call omits `model`. `Explore` pins a fast model: a fleet of seven deep readers, a prior
extractor and a completeness critic dispatched as `agentType: 'Explore'` with no `model`, meant to
inherit a frontier model, all ran on Haiku, and manufactured gaps at a high rate (10 of 12 candidates
refuted by the stronger verify layer). A review runnable's own defaults were `undefined` under a
comment claiming "undefined inherits the session model", false under `Explore`. The agent type also
decides the **rulebook**: `Explore` and `Plan` omit the user's `CLAUDE.md` files, while the default
workflow agent and `general-purpose` load all of them. Measured on one identical tiny read task: the
default workflow agent's first request was 175,627 tokens, a custom `omitClaudeMd: true` reader's
4,979. Over 30 days, median first requests were 148,833 (default workflow agent), 36,785 (`Explore`)
and 42,156 (`Plan`).

**Detect.** Read the run's per-agent `model` field when auditing a fleet's quality.

**Fix.** When the reasoning tier matters, set `model` explicitly beside the agent type
(`{agentType: 'Explore', model: 'opus'}`); omit it only when the definition's default tier is fine
(bulk mechanical reads). Default role models in a runnable to an explicit pin, not `undefined`.
Remember `omitClaudeMd` drops the **project's** `CLAUDE.md` too: an agent with no rulebook and a shell
in a live-write project has lost its safety rules, which is why a lean reader gets no Bash (see
`agents/`). A new agent file may not be found by a Workflow call made a minute after creation ("agent
type not found"); the harness picks it up mid-session later and announces it, so re-probe after that
notice instead of concluding it needs a new session.

### A read-only review lens needs a prompt guard as well as a tool limit

**What happens.** A write-capable completeness critic on the default workflow agent (which holds
`Write` and `Edit`) once edited a live production file in the middle of a gate that was meant to be
advisory only. A gate that can mutate the artifact under review is not a gate.

**Detect.** Check every non-orchestrator agent's type in a review or verify fleet: reviewers,
verifiers, critics, synthesizers and any parse or transform helper.

**Fix.** Two layers, both required. (1) Tool level: a read-only agent type (`Explore`, `Plan`, or a
dedicated tools-restricted reviewer), which removes `Edit`/`Write`/`NotebookEdit`. (2) Prompt level:
`Explore` and `Plan` **keep `Bash`**, so tell each lens to use read-only inspection only (no
`git reset/checkout/clean/commit`, no `rm`/`mv`, no output redirection). A prompt-level "review only"
alone is not a guard while the agent holds write tools. A read-only `Explore` lens composes with the
Workflow `schema` option (forced structured output still fires); whether a breadth-tuned type reviews
as deeply as a general agent is worth validating for deep verifiers.

### The Edit and Write tools strip trailing whitespace

**What happens.** In a file that is not `.md`, the Edit and Write tools remove trailing spaces and tabs
from every line of `new_string` / `content` (a `.md` file keeps them, for markdown hard breaks). The
trim happens before the call is recorded, so the transcript, and almost certainly a PreToolUse hook,
already sees the trimmed value.
- **Edit, the harmful case:** an `old_string` ending in a space is matched and consumed, but the
  trailing space of `new_string` is dropped, so the replacement joins the next word. `alpha. ` →
  `ALPHA. ` on `alpha. beta gamma` wrote `ALPHA.beta gamma`, and the tool reported success; a website
  shipped two words run together this way.
- **Write:** `one two \nthree \n` written to a `.txt` file arrived as `one two\nthree\n`, so a fixture
  that needs trailing whitespace can make its test vacuous.
- **`\uXXXX` escapes:** an Edit whose `new_string` held `"\u2018\u2019"` inside a Python string
  literal wrote the two literal characters into an ASCII-only hook file (measured twice). The call's
  parameters travel as JSON, where `\u2018` is itself an escape and decodes before the tool sees it.

**Detect.** Byte-check the result (a whitespace or non-ASCII scan), never the tool's success message.
An ASCII-only test on hook files catches the escape case.

**Fix.** End both Edit strings on the next word, never on a space. Write whitespace-significant
fixtures with Python byte I/O and assert the bytes afterwards. In an ASCII-only file, write escapes
with a byte-level script that builds the backslash as `chr(92)`, then byte-scan the file. A guard can
compare an Edit's two strings' trailing whitespace; the Write half can only be documented.

### The auto-memory normalizer re-adds a trailing space

**What happens.** Claude Code's auto-memory system normalizes a memory file's YAML frontmatter on
every Edit or Write to a live memory folder (`~/.claude/projects/<slug>/memory/`): it slugifies
`name`, quotes `description`, converts a flat `type:` into a nested `metadata` block (adding
`node_type` and `originSessionId`), and writes the `metadata` key line with a **trailing space**. It
is internal to the harness, with no visible hook, so it cannot be fixed from a repo. It was the whole
source of a "metadata trailing space" defect one wrap cleaned from nine files: not sloppiness, but the
normalizer's output on every memory write.

**Detect.** A frontmatter lint run just after a memory write shows the space reappearing.

**Fix.** Catch trailing whitespace in memory frontmatter at **wrap time** (one strip after all
normalization churn, just before the commit), never at write time: a write-time strip fights the
normalizer on every edit (strip, re-add, strip again).

### An unquoted `: ` breaks a SKILL.md description

**What happens.** A SKILL.md `description:` written as a plain YAML scalar breaks if the text contains
`: ` (colon then space): YAML reads a nested mapping and parsing fails. Claude Code then falls back to
the title-cased name with **no** description, so the skill stops triggering and nobody notices. One
skill's frontmatter never parsed for weeks because its description quoted a `"Session update: ..."`
message; a later scan of 43 skills found another with an unquoted `Trigger keywords: ...` tail.

**Detect.** A skill shown in the session's skill list as its bare title-cased name. One-liner:
`python -c "import yaml; print(yaml.safe_load(open('SKILL.md',encoding='utf-8').read().split('---')[1])['description'][:60])"`.

**Fix.** No `: ` inside an unquoted value: reword, or quote the whole scalar. Mechanize it with a
PostToolUse hook on `Edit|Write|MultiEdit` that safe-loads the frontmatter of any
`.claude/skills|agents/**/*.md` and exits 2 with feedback (failing open without PyYAML). The hook sees
only files edited through Claude's tools, so re-run the batch scan after any `npx skills add`-style
install.

### Auto mode refuses rulebook edits as self-modification

**What happens.** In auto permission mode the harness's classifier refuses an `Edit` to the global
rulebook, labelled `[Self-Modification]`; bypass mode does not. Two more shapes: removing the agent's
own `permissions.deny` entries is refused the same way, even right after the user said yes (adding
deny entries is always allowed, so a gate the agent can close but not reopen locks it in), and an MCP
write tool with no `permissions.allow` entry cannot run in auto mode at all: the classifier "gave no
verdict (it skipped this action)", a hard failure, not a transient one. An explicit allow entry let
the writes run. An edit batched with a refused one can still go through.

**Detect.** The refusal names `[Self-Modification]`; the MCP case says the classifier skipped the
action.

**Fix.** Never route around the refusal. Hand the user a script holding the exact old and new text
that asserts each occurs once, and say in one line that auto mode blocks this one edit and why. If an
edit batched with the refused one went through, check whether the two belong together and undo it if
so. A plan that gates a live-write connector by a deny list must, at setup, either have the user
approve standing `allow` entries for the tools a build will unblock, or name the user's step (an allow
entry, or bypass mode) up front; never discover it at build time.

### Hook events: a nudge uses UserPromptSubmit; a guard must deny

**What happens.** A `Stop` hook can make Claude act only by **blocking** the stop (`decision: block`),
which interrupts the user, and non-blocking `Stop` output does not reliably reach the model. A
`UserPromptSubmit` hook's `hookSpecificOutput.additionalContext` reliably reaches the model and
interrupts nothing: it rides along on the user's next turn. A **PreToolUse** hook's
`additionalContext` arrives **after** the tool has run (read from the CLI bundle: it is pushed into the
same array as the tool's result); for a Workflow or any background dispatch the result is
`async_launched`, so an advisory lands after the fan-out has started. `additionalContext` is also
dropped outright for a subagent running with `delegatedObservation`. A `permissionDecision: "deny"`
is decided before the call runs, and `updatedInput` takes effect before execution.

**Detect.** A PreToolUse "warning" that the model only acts on after the harm is done.

**Fix.** For a nudge ("you did substantial work, consider reflecting") use `UserPromptSubmit` +
`additionalContext`, gate it once per session with a marker file keyed by the sanitized `session_id`,
detect the trigger deterministically from the `transcript_path` JSONL (count edit tool uses, flag a
`git commit`), leave semantic judgment to the skill it points at, and make it fail open, ASCII-only and
env-tunable. For a guard whose harm happens at dispatch, deny (with an override marker), never advise.
Do not rely on `additionalContext` reaching every subagent.

### The desktop app renders neither statuslines nor hook `systemMessage`

**What happens.** `statusLine` is a terminal-CLI feature: in the desktop app a custom statusline is
inert, and a hook's `systemMessage` does not show either. The desktop app does run hooks exactly like
the terminal, and has its own usage ring (from the model picker) showing context and plan usage.

**Detect.** Ask, or check, which surface the user is on (terminal, desktop, IDE) before building a
surface-specific mechanism. A spec that called for a statusline and was marked "settled" predated
knowing the user worked in the desktop app.

**Fix.** The desktop-compatible channel for hook output is `hookSpecificOutput.additionalContext`: it
reaches the model, which relays it. Set `systemMessage` too only as a hedge for the terminal.

### Hook payloads carry no context-window figure

**What happens.** The `statusLine` stdin payload carries `context_window` (`used_percentage`,
`context_window_size`, token totals) and `rate_limits` (`five_hour`, `seven_day`). The
`UserPromptSubmit` hook payload does not: it carries `session_id`, `transcript_path`, `cwd`,
`permission_mode`, `prompt`, and (in the desktop app) `hook_event_name`, `prompt_id`,
`scratchpad_dir`, `session_title`, but no `context_window`. A transcript's `usage.input_tokens` is an
unreliable streaming placeholder (it reads about 0 to 2).

**Detect.** Print the payload a hook receives before designing on a field.

**Fix.** Compute context fill from the transcript: sum the latest assistant turn's
`cache_read_input_tokens` + `cache_creation_input_tokens`. Read the auto-compact window from
`CLAUDE_CODE_AUTO_COMPACT_WINDOW`, else the first settings file that sets one (project local, project
shared, then the user's; `modelSettings.<model>.autoCompactWindow` before the top-level
`autoCompactWindow`), else Claude Code's default (400K on current 1M-context models from v2.1.334).
In a desktop worktree session `CLAUDE_PROJECT_DIR`, which Claude Code exports to hooks, is the main
checkout.

### Auto-compaction follows an idle hour, not a full window

**What happens.** Over 904 transcripts, 105 of 115 compactions came when a prompt or notification
arrived after an idle hour (the one-hour prompt cache had expired), at a median of 421K tokens and any
fill from about 212K to 899K, leaving a median of 181K. Only one session ever filled a 1M window. A
fresh session's first call is about 155K tokens, about 234K once its first turn is done.

**Detect.** Count `compact_boundary` records (`trigger: auto`) in transcripts and compare their times
with the gap before them.

**Fix.** Do not read "N sessions ran out of context" as N full windows: most are idle returns. A
monitor that suggests a fresh session should speak at a committed boundary (the last turn finished a
commit, nothing edited since, no background call running) once the session is past half its
auto-compact window or has compacted twice, and stay quiet mid-task however full.

### Desktop-app MCP servers are connectors, not `~/.claude.json` entries

**What happens.** When Claude Code runs as the desktop app, active MCP servers live in the app's own
connector store. `~/.claude.json` has no root `mcpServers` key (only empty per-project blocks), and
the `claude` CLI may not be on PATH. Hand-editing `~/.claude.json` to register a server does nothing
and risks a large live config file.

**Detect.** `~/.claude.json` lacks the server you can see working in the app.

**Fix.** Build and validate the server yourself (wrapper, isolation, smoke test through its own CLI),
then hand the registration to the user as one step: the app's connector settings, or
`claude mcp add <name> --scope user -- <cmd> <args>` from a terminal with the bundled CLI, then a
restart. Registration is per machine. (Sibling trap: `codex exec` hangs on a fresh `CODEX_HOME` unless
stdin is closed, `< NUL` on Windows.)

### The desktop app's CLI is not the one on PATH

**What happens.** On Windows the desktop app (an MSIX install) embeds the full Claude Code CLI, which
is neither on PATH nor at `~/.local/bin/claude.exe` as documented. It has moved: first under
`%APPDATA%\Claude\claude-code\<version>\claude.exe`, then one level deeper in a build-hash folder,
then to `%LOCALAPPDATA%\Claude-Data\<package-id>\claude-code\<version>\<build-hash>\claude.exe`. The
MSIX `app\claude.exe` under `WindowsApps` is only the Electron shell: `--version` works, but `plugin`
subcommands silently do nothing. An older npm-installed `claude` on PATH may also exist, and its
`plugin list` is no evidence of what the app loads: it listed a working mod as "failed to load" and
two plugins as "not found in marketplace" while the app's own CLI listed all three enabled. And the
embedded `claude.exe -p` is **not signed in** (the app holds its own auth): every headless run answers
"Not logged in", although hooks such as `InstructionsLoaded` still fire before the login check.

**Detect.** Find the running CLI from the live process (`Get-Process claude | Select Path`), never
from a remembered path; the app's version is `Get-AppxPackage -Name Claude | Select Version`. git-bash
`ls` may append `*` to executables (an `ls -F` alias), so never feed `ls` output back in as a path.

**Fix.** Install plugins with either CLI (they share user settings), but read a plugin's status only
from the embedded CLI. A script cannot start a Claude run headlessly through it, so have the running
session start one, or probe inside the live session with a temporary hook in the git-ignored
`.claude/settings.local.json`. A plugin installed while the app is open shows only after
`/reload-plugins` or a restart.

### A plugin update can leave a hollow cache clone

**What happens.** Two failures of `claude plugin update`: (1) it dies with
`ENOENT: scandir ...temp_git_...` from stale marketplace state; (2) a run that prints "updated"
registers the new version but leaves the cache clone unmaterialized: `.git` correctly at the release
tag, the working tree missing (159 tracked files gone, `skills/` included). Loading it silently yields
a plugin with no skills.

**Detect.** After any plugin update, check both `installed_plugins.json` (the version) and that the
cache folder actually contains `skills/`; `git status` there shows mass ` D`.

**Fix.** For (1), run `claude plugin marketplace update <marketplace>` first, then retry. For (2),
`cd ~/.claude/plugins/cache/<marketplace>/<plugin>/<version> && git checkout HEAD -- .`, spot-check
`skills/`, and re-run `git status` (leftover `?? .in_use/` and `?? *.orphaned_at` are the updater's
bookkeeping: leave them). A restart applies it. Registration and materialization are separate steps
that can diverge.

### Project memory is keyed by the project's absolute path

**What happens.** Claude Code derives a project's memory folder from its absolute path
(`~/.claude/projects/<sanitized-path>/memory/`). The same project cloned to `C:/work/foo/` on one
machine and `C:/projects/Foo/` on another gets two memory folders that never meet.

**Detect.** Compare the `~/.claude/projects/` folder names on each machine for the same project.

**Fix.** Clone each project to the exact same path on every machine, and have the bootstrap script
refuse to run from the wrong path. Version the `~/.claude/` machinery a project needs inside its repo
and restore it with a one-way bootstrap (seed only: edits to live `~/.claude/` files must be copied
back by hand before committing); a vault that must sit at a fixed `~/.claude/` path gets its own repo.
Plugins, desktop connectors and app installs stay per-machine manual steps.

### Each agent harness loads from its own root

**What happens.** "Mirror `~/.claude/`" is a rule for one harness, not a portability rule. Codex, for
example, loads global instructions from `~/.codex/AGENTS.md` and skills from `~/.agents/skills/` (the
skills.sh root, a different folder from `~/.codex`). A setup that mirrored only the Claude side left a
correct live state on one machine and a silently missing one on the other.

**Detect.** Enumerate every harness that loads machinery and the root each reads from; a root with no
committed source is the gap.

**Fix.** Give each harness root its own mirror leg. Where a file is byte-identical for two harnesses,
seed both destinations from one committed source: a second committed copy is a duplicate nothing
compares, and it drifts. Author each harness's global instructions separately, never as a text
transform of the other's.

### Concurrent sessions share one skills tree and one checkout

**What happens.** Every Claude Code session on a machine shares the same live `~/.claude/skills/` tree
and the same working tree of any repo they all use. When a sibling session edits a skill and copies it
into the repo's mirror, those uncommitted changes appear in **your** `git status --porcelain` although
your session never touched them.

**Detect.** A modified file you did not edit; a sync tool's recent-write warning (an mtime under 30
minutes) or an uncommitted-mirror advisory.

**Fix.** At a wrap, classify such paths as pre-existing and `git add` only your own paths: never
`git add -A`, never fold them into your commit. Find the owning session (`list_sessions`, matching cwd
or title) and coordinate by message. Honour a recent-write warning by coordinating, never by
force-applying over it, which races a live writer.

### TaskStop can leave a background command's children running

**What happens.** TaskStop on a backgrounded Bash command stops the tracked shell, but on Windows its
children can keep running and writing. Measured: a stopped test run kept going while a second run
wrote to the same log, which ended up with two verdict blocks and a failure that did not reproduce
alone; a process listing right after TaskStop showed the runner, its `timeout` wrapper and the current
suite's `python` all alive, and the live runner had already launched the next suite. A session
handoff can do the same: a task notification said `stopped` while the run finished 15 minutes later
with a full verdict. In one case, killing only the leaf children made the surviving script record a
failure and **start a source-rewriting mutation harness** in a live checkout. And a process found by
command line may be **another session's**: one session killed a sibling's hour-long landing verify,
whose log then stopped mid-list with exit 1 and no summary. Killing a helper's background run also
wakes the helper, which may restart it.

**Detect.** Two verdict blocks in one log, or a failure that does not reproduce alone. On Windows
`ps -W | grep` prints exe paths without arguments and can come back empty over a live run; use
`Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match '<name>' }`, and from git-bash
`MSYS_NO_PATHCONV=1 tasklist /FI "PID eq <pid>" /NH | grep -q " <pid> "` as an exit test. A tier log
that stops mid-list with exit 1 and no verdict is the signature of a kill: look for a `taskkill` or
`Stop-Process` call in sibling sessions' transcripts at that minute before suspecting the suite.

**Fix.** Give the next run a new output path. Before killing a test, landing or bootstrap process,
prove it is this session's (its parent chain reaches this session's shell, or its log path is in this
session's scratchpad); leave one you cannot prove and report it. Kill the script's own `bash` first
(the whole tree, `taskkill /T /F`), never only its leaf children, re-list until empty, then run
`git diff` before anything else runs from that checkout. To take over a helper's run, TaskStop the
helper first, then stop what it left running, then restore the worktree. A `stopped` notification
describes the harness's record, not the process: look for the live run before re-running.

### Token usage comes from transcripts, de-duplicated by message id

**What happens.** Disk bytes mislead about usage: they undercount long interactive sessions that
re-send context every turn, and PDFs and screenshots inflate bytes without matching token cost. Worse,
one API response is written to the transcript as **several records** (one per content block:
thinking, tool use, text), each repeating the same `message.id` and `usage`, so summing per line
over-counts 3 to 8 times, **non-uniformly** (8.29x for one interactive session, 3.01x for another,
about 3.3x for fleet agents), which breaks rankings and shares, not just totals.

**Detect.** Count distinct `message.id` values against usage-bearing lines in one transcript.

**Fix.** Read each assistant turn's `usage` (`input_tokens`, `output_tokens`,
`cache_creation_input_tokens`, `cache_read_input_tokens`) and `message.model`, de-duplicate by
`(file, message.id)` keeping the **last** record (fleet agents write evolving snapshots per id), and
bucket by project, day, model and kind; prove the de-duplication with a selftest. Cache reads are the
cheap part; cache creation and output are what cost. For the always-loaded rulebook, the desktop app's
context categories are authoritative: measured at 0.331 tokens per byte, where estimates of 0.37 to
0.46 overstated the rulebook by 10 to 30%. A per-token weight applied to every model is a relative
index, not plan-quota draw: a premium model's real share is higher. In the measured heavy day the
drivers cut across projects (Workflow fleets about 45% of the day, premium-model use about a quarter),
not one runaway project.

### Worktrees start from origin, not your local HEAD

**What happens.** `agent(..., {isolation: 'worktree'})` implementers started at the pushed
`origin/main` while local `main` was one unpushed commit ahead; the one task that edited a file that
commit changed could not find its line, and reviewers of the other branches flagged a spurious
"deletion". From the CLI bundle: the base is the `worktree.baseRef` setting. `"fresh"` (the default)
cuts from `origin/<default branch>` (refetched when `FETCH_HEAD` is over 24 hours old), never from
the branch's upstream; `"head"` cuts from local HEAD and applies to `--worktree`, `EnterWorktree` and
agent isolation. It takes effect after a restart. Whether Workflow `agent()` isolation honours it was
not measured.

**Detect.** Have each implementer print `git rev-parse HEAD` first and compare it with the intended
base.

**Fix.** Set `worktree.baseRef` to `"head"` in `~/.claude/settings.json` (a bootstrap can write and
verify it). For workflows, also pass the intended base sha in `args`; an implementer whose HEAD
differs checks `git merge-base --is-ancestor HEAD <base>` and runs `git reset --keep <base>` (a clean
fast-forward; never switch or check out). Merge the resulting branches with a real merge, never by
applying `git diff <base>..<branch>`, which would revert the unpushed commit. A PreToolUse hook can
prefix an isolation helper's prompt with the local sha and that reset when HEAD is ahead, but it
cannot see Workflow `agent()` worktrees.

### Claude Code mods: what the desktop app does not tell you

**What happens.** Building mods (function-hook plugins) hit a run of silent traps:
- **You cannot screenshot Claude's own window** from inside the session (computer use refuses it).
- **The desktop draws mod text in its proportional UI font**, not on the code-font cell grid, so rows
  padded to an exact character count come out too wide and every truncating `Text` shrinks to an
  ellipsis at every width.
- **`$.ui.status` lines do not show on desktop**; the `AbovePrompt` band does. A band hook that
  returns its own tree without calling `next(e)` hides every mod beneath it.
- **Test-kit answers are wrapped**: `state.get` → `{ value: { value, version } }`, `state.set` →
  `{ value: { isSet, version } }`, `command.register` → `{ value: { command } }`. A bare
  `{ value: X, version }` is read as a state record that is X itself, so the mod silently draws its
  empty state. Atoms carry an engine-assigned `shape`, so a test cannot hand-seed atom state.
- **A folder-marketplace install keeps a cache copy that a folder edit does not refresh**, so
  sessions keep showing the old version.
- **A mod built on one CLI build can be refused whole by another, in silence**: one build named a
  theme's background key `scene`, an older one `id` and refused any set that said `scene`, colors
  included, while the mod's own `catch` hid the refusal. `claude plugin validate` passes either way.
- **A theme backdrop "runs no script and loads nothing"**, and the app counts an embedded picture as
  a load, a data-URI `<image>` included: it never draws, while a browser preview and the test kit's
  mount both show it.
- **A hidden contrast floor**: the desktop refuses a whole theme when primary text on the warning fill
  is under 3:1. **Unknown code-theme names are ignored silently.** **The app's own "increase contrast"
  setting draws plain rows instead of any theme's message style** (a toast says so), so a style reads
  as "doing nothing".
- **A theme is colors only**: it cannot restyle the session sidebar (no font, size or spacing), and
  no render component draws there.
- `tsc` under the engine's tsconfig rejects a `./x.ts` import (TS5097); keep a mod in one module plus
  `.js` imports.

**Detect.** Run `claude plugin test <mod>` with **that machine's** embedded CLI: the kit applies the
running build's own argument check before a test's stand-in hears the call. Compare CLI versions
between machines before saying a mod is on.

**Fix.** Put the layout in a pure view module (data and width in, rows out), render it in a browser
preview page, and test with `$.ui.mount` on both `terminal` and `desktop`. Build rows from flex boxes
(fixed-width cells, `flexGrow` fills with `overflow="hidden"`). Let the mod write its own state in
tests (an in-memory store, `$.session.start`, `mock.clock`). Any function receiving `$` must be a
top-level declaration. After editing an installed mod: bump `version`, run
`claude plugin marketplace update <marketplace>` and `claude plugin update <mod>@<marketplace>`,
compare the new cache folder with the source, then `/reload-plugins`. Try each argument shape newest
first. Draw logos as traced outlines, and have the mod's test refuse `<image`, `href`, `data:` or
`url(` in a backdrop. A mutation harness edits a copy: a dev-mods folder hot-reloads the live
session.

---

## The Workflow tool

### `args` arrives as a JSON string

**What happens.** Passing `args` to the Workflow tool (`Workflow({scriptPath, args: {target: "...",
votes: 2}})`) delivers a **JSON string** to the script's `args` global, not the object. Code like
`(args && args.target) || DEFAULT` does not error: a non-empty string is truthy, `string.target` is
`undefined`, so every option silently falls back to its default. A review fleet reviewed the clean
working tree instead of its target and returned zero findings twice, which read as "clean code".

**Detect.** Agents acting on the literal default (here they ran `git diff HEAD`); only a seeded-bug
run exposed it, never a green zero-finding run.

**Fix.**
```js
let A = args || {}
if (typeof A === 'string') { try { A = JSON.parse(A) } catch (e) { A = {} } }
const target = A.target || DEFAULT
```

### `await` binds looser than a method chain

**What happens.** `(await parallel(...).filter(Boolean))` parses as
`await (parallel(...).filter(Boolean))`: `.filter` runs on the Promise, throws
`filter is not a function`, and the whole run fails. Same for `.map`, `.flatMap` and `.flat` on any
awaited `parallel()` / `pipeline()` result.

**Detect.** "is not a function" on an array method right after an awaited call.

**Fix.** Close the await first: `(await parallel(...)).filter(Boolean)`. A run that died on this was
saved by fixing the line and resuming with `resumeFromRunId`, so only the calls after the bug re-ran.

### `agent()` can throw, and `forEach` skips the hole it leaves

**What happens.** `agent()` returns `null` for a skipped agent or a terminal API error, but it can also
**throw** (seen when a subagent finished without calling its structured-output tool). In a
hand-rolled worker pool, an uncaught throw kills the worker before `results[i]` is assigned, leaving a
**hole** in `new Array(n)`; `forEach`, `map` and `filter` skip holes, so a retry sweep over the
results never sees the failed slot, and the pool shrinks for the rest of the round.

**Detect.** A crash count above zero with no retry-round logs.

**Fix.** Wrap the worker body (`try { results[i] = await fn(...) } catch (e) { results[i] = null }`)
so a throw becomes an ordinary null crash and the pool keeps its width, and iterate the dense input
array (`slots.forEach((t, k) => { const r = res[k]; ... })`), never the possibly-holey results.

### Big fan-outs trip the server's rate limit under the concurrency cap

**What happens.** The runtime caps concurrent `agent()` calls at `min(16, cpuCores-2)` (about 14), but
that bounds concurrency, not request rate: about 14 multi-request agents sustained over a burst trip
the transient server limit ("Server is temporarily limiting requests · not your usage limit"), and a
crashed `agent()` returns `null`, losing its work. Nested `parallel()` / `pipeline()` cannot bound the
aggregate, because every call schedules into the same global pool. An 85-verifier burst at the
default lost 40 verifiers on every run.

**Detect.** Null results clustered in the largest stage of a run.

**Fix.** Route the whole burst through one explicit pool below the default (there are no timers in the
Workflow sandbox):
```js
async function mapLimit(items, limit, fn) {
  const results = new Array(items.length); let cursor = 0
  const workers = Math.max(1, Math.min(limit, items.length))
  await parallel(Array.from({ length: workers }, () => async () => {
    while (true) { const i = cursor++; if (i >= items.length) return; results[i] = await fn(items[i], i) }
  }))
  return results
}
```
Put a barrier before it so every task is known, run `mapLimit(allTasks, 6, runOne)`, then retry only
the `null` tasks in later, lower-concurrency rounds, and surface anything still null instead of
treating it as a result. At a cap of 6 the same run had zero casualties; lower it (to 4) under heavier
account load.

### A dead fleet can be resumed from its transcripts

**What happens.** When a multi-stage Workflow fleet dies partway (quota, crash, terminal API error),
the finished agents' structured outputs survive verbatim on disk: per-agent transcripts in
`~/.claude/projects/<slug>/<sessionId>/subagents/workflows/<runId>/agent-*.jsonl`, a `journal.jsonl`
beside them (a `started` record per agent, then a `result` record holding its full return value), and
the run-level journal at `<sessionId>/workflows/<runId>.json`.

**Detect.** A run that stopped after its expensive stages; `journal.jsonl` shows which agents
returned.

**Fix.** Extract the finished outputs (for a fleet that died before synthesis, `journal.jsonl` is the
fastest harvest), write a short continuation workflow that copies only the unfinished stages verbatim
(same schemas, prompts and model pins), and embed the extracted JSON as a `const DATA = {...}` literal
generated by a small local script (a 172 KB embed worked). Do not pass it through `args`: Workflow
scripts cannot read files, and `args` arrives as a string and may not survive a `scriptPath` launch.
Commit the extracted JSON and the fleet can resume on another machine. **Hard limit:** if verifier
records carry no finding id, per-finding survival cannot be reconstructed, so a harvested run yields
candidates, never adjudicated results; correlating verdicts back to findings by keyword manufactures
a denominator (141 matches across 123 verdicts). Re-verify, or label them unadjudicated. This differs
from the built-in `resumeFromRunId`, which re-runs the same, unchanged script from its journal.

---

## Windows

### Bare `python3` opens the Microsoft Store

**What happens.** Windows has no real `python3.exe` (python.org installs ship `python.exe`). The bare
name resolves to an App Execution Alias stub at `%LOCALAPPDATA%\Microsoft\WindowsApps\python3.exe`
(a 0-byte reparse point) that opens the Microsoft Store or the Python Install Manager. A plugin hook
that probes `python3` → `python` → `py -3` on every SessionStart, UserPromptSubmit, PostToolUse and
Stop popped a Store window "randomly whenever Claude was running", while its checks still worked
through the fallback, so nothing looked broken. Installing the Python Install Manager did not help:
the problem is the alias, not a missing interpreter.

**Detect.** Store windows appearing during sessions; `where python3` resolving into `WindowsApps`.

**Fix.** Per machine: Settings → Apps → Advanced app settings → App execution aliases → turn **off**
the three "Python (default)" entries (`python.exe`, `python3.exe`, `pythonw.exe`), keep the "Python
install manager" entries on. Afterwards `python3` resolves to nothing in git-bash and PowerShell and
real Python and `py` are unaffected. The alias is harmless until something executes bare `python3`,
so the standing rule is still: write `python` or `py -3`, and pin hook interpreters to full paths. A
plugin installed by hand on one machine may be on another too: check each machine.

### A `.gitattributes` pin does not clean an already-checked-out tree

**What happens.** Committed blobs can be pure LF while working-tree copies still carry CRLF, and a
CR-byte check flags the working files. `* text=auto eol=lf` normalizes only on the next git touch,
not files already present from an earlier checkout, and `git checkout-index -af` /
`git checkout -- <file>` do **not** rewrite them: the stat cache sees them as clean and short-circuits.
A CRLF source copied with `cp` spreads CRLF into every copy. A CRLF Workflow script passed by
`scriptPath` is refused by the permission layer: "script contains control characters that would be
hidden in the approval dialog".

**Detect.** Count CR bytes in the working file (`tr -cd '\r' < f | wc -c`) and in the blob
(`git cat-file blob HEAD:<path> | tr -cd '\r' | wc -c`); a non-zero working count over a zero blob
count is working-tree-only CRLF. On a "control characters" Workflow error, check the script's CR bytes
first.

**Fix.** Strip the bytes directly (`sed -i 's/\r$//' <files>` or `tr -d '\r'`), add the
`.gitattributes` pin if the repo has none, then let `git update-index --refresh` (or an empty diff)
clear the ` M` stat noise; do not chase it with a commit. For a one-off Workflow run, `tr -d '\r'` the
script into the scratchpad and pass that path.

### gawk and sed strip CR when rewriting in place

**What happens.** On Windows, gawk defaults to text-mode I/O and strips `\r` on **read**, so a
terminator-preserving rewrite (`awk '{ cr = sub(/\r$/,"") ? "\r" : ""; ...; print $0 cr }' f > tmp &&
mv tmp f`) still flattens CRLF: by the time `sub` runs there is no `\r` left. Every text-mode sed
in-place form (`-i`, `-i.bak`, `--in-place`, `-ni`, GNU sed 4.9) strips every CR too.

**Detect.** A byte-level test only: CR count before and after (`tr -cd '\r' | wc -c` went 7 → 0 while
the logic tests were green).

**Fix.** awk gets `-v BINMODE=3` (binary read and write; harmless on Linux and macOS). sed gets `-b`
(`sed -b -i`), and then the CR belongs to the line, so an end anchor stops matching: write `a\r\?$`,
not `a$`. Verify any `mv`-swap rewrite with a CR-count diff.

### Detecting a junction from git-bash

**What happens.** `MSYS_NO_PATHCONV=1 cmd //c "fsutil reparsepoint query \"$path\""` defeats itself:
`cmd //c` relies on MSYS rewriting `//c` to `/c`, which `MSYS_NO_PATHCONV=1` suppresses, so `cmd`
starts interactively and you capture its startup banner, non-empty output that reads as "this is a
reparse point". `[ -L "$dir" ]` catches symlinks but misses true junctions. In Python before 3.12,
`Path.is_symlink()` is `False` for a junction while `is_dir()` follows it, so an
`is_dir() and not is_symlink()` walk goes through one.

**Detect.** A "reparse point" result whose text is a `cmd` banner.

**Fix.** Check `[ -L ]` first, then ask PowerShell for `LinkType`:
```bash
NATIVE=$(cygpath -w "$dir")
LT=$(powershell.exe -NoProfile -NonInteractive -Command "\$i = Get-Item -LiteralPath '$NATIVE' -Force -ErrorAction SilentlyContinue; if (\$i.LinkType) { Write-Output (\$i.LinkType + ' -> ' + (\$i.Target -join ',')) }" 2>/dev/null | tr -d '\r')
```
In Python, check the reparse tag:
`os.lstat(p).st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT`.

### File-type defaults live in `UserChoiceLatest`

**What happens.** On recent Windows 11 builds (measured on 26300) the real default app for a file type
is `HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\<ext>\UserChoiceLatest\ProgId`.
The older `...\<ext>\UserChoice` key still exists and keeps the old value after a change, so reading
it says the change failed when it did not. Chrome's own "Set default" button sets only browser types
(http, https, .htm, .html), never .pdf or images, and Chrome is not registered for jpg, png, gif or
bmp, so it is missing from their app list.

**Detect.** Read `UserChoiceLatest\ProgId`, never `UserChoice`.

**Fix.** For an unregistered type, choose "Choose an app on your PC" and browse to `chrome.exe`; the
ProgId then reads `Applications\chrome.exe`. With computer use, the Settings and Open With windows
show masked until access is granted to `systemsettings.exe` and `OpenWith.exe` as well as Settings.

### Parsing `git status --porcelain`

**What happens.** Two traps, both in the unsafe direction for a dirtiness gate. (1) Entries are
`XY<space>path`, so `line[3:]` is the path, but a helper returning `stdout.strip()` strips the whole
capture, eating the leading status space of the **first** line only: `" M skills/a/SKILL.md"` becomes
`"M skills/a/SKILL.md"` and `line[3:]` silently yields `"kills/a/SKILL.md"`. (2) The default `-u`
collapses a wholly untracked folder to one `?? dir/` entry, so an ignore filter matching file paths
(`__pycache__/`, `*.bak`, `*.pyc`) never sees the files inside and reports the folder as a real change.

**Detect.** Probe the real porcelain output with a throwaway script before writing the parser.

**Fix.** Split the **raw** stdout (`.splitlines()`), never a stripped string. Use
`--untracked-files=all` whenever you post-filter paths. Renames appear as `XY orig -> dest`: judge
the destination. Paths with special characters are C-quoted; count an unparseable entry as dirty, so
the gate fails toward flagging. `git status --porcelain -- <absolute-path>` from `subprocess` with a
list argv is safe (no shell, no MSYS mangling).

### Memory headroom on a machine running many sessions

**What happens.** Each live Claude Code session costs roughly 1.5 to 2 GB of commit charge, busy or
idle, with its own MCP server processes. On a 16 GB machine (commit limit about 40 GB), about nine
sessions and one test tier sat at 89% committed; with four test tiers overlapping (some driving
headless browsers) the laptop blue-screened in the Windows graphics memory manager, and a second
identical crash came with only one tier running, so the cause was never isolated from the graphics
driver or an OS build. On a 32 GB machine, about 80 `claude` processes across several
projects held 40 GB; the pagefile grew the commit limit from about 60 to about 104 GB while commit
headroom fell to 1.2 GB and free physical memory to 0.9 GB. Sessions kept alive by Remote Control
count too: the app keeps a session's process alive while Remote Control serves it, so idle sessions
held a laptop at 1.4 to 1.9 GB available.

**Detect.** `Get-CimInstance Win32_OperatingSystem` (`FreePhysicalMemory`, `FreeVirtualMemory`); for
sessions, `list_sessions` (`isRunning`, `remoteControlActive`, `lastActivityAt`).

**Fix.** Make it mechanical: a machine-wide lock so test tiers run one at a time (a waiting tier names
whose tier it waits for), and a refusal to start a new session or a landing while commit headroom or
available physical memory is under a per-machine floor (defaults here: 6 GB commit, 4 GB available;
one 16 GB machine measured fine at a 2 GB available floor, and nothing below 2 GB was measured, so
never propose a lower floor without a new measurement, and go under the floor only on the user's
word). Keep
the floors in a per-machine file outside every repo, so a rebuilt machine needs it written again. A
failed reading is reported and never blocks; then read the numbers yourself before starting more.
When the floor blocks work, offer to archive idle sessions by name, never to turn off the user's
Remote Control. Archiving a session also archives its finished side sessions and removes their
worktrees, so check those for uncommitted or untracked files first. Never restart or shut down a
machine on your own initiative.

### A per-app GPU preference lapses when the app updates

**What happens.** Windows' per-app graphics preference
(`HKCU\Software\Microsoft\DirectX\UserGpuPreferences`) is keyed by the full exe path, so an app update
that changes the path silently drops it: entries pointing at old desktop-app and CLI versions applied
to nothing, and no Claude process held dedicated video memory. Picking the Store app in Settings
writes a package-family entry (`<PackageFamily>!<AppId>`) that covers every version. The embedded CLI
runs **without** the package identity, so that entry does not cover it, and its per-path entry lapses
on every update.

**Detect.** Read that registry key and the GPU memory counters
(`Get-Counter '\GPU Process Memory(*)\Dedicated Usage'`; the discrete GPU is the adapter with
dedicated use) before concluding the setting lapsed. A path-only comparison misses the package-wide
entry.

**Fix.** Set the preference on the Store app, not an exe path. Do not alert on CLI entries. The
setting is the user's to change (Settings → System → Display → Graphics).

### Accounting for all of a Windows machine's memory

**What happens.** A list of programs does not answer "what is using my memory". Measured on a 16 GB
laptop: programs' own memory was 6.4 of 13.3 GB in use; kernel pools held 2.9 GB, about 1.0 GB of it
leftover access tokens (pool tag `Toke`), which Fast Startup carried from one boot to the next. The
token pile was a Windows bug (Microsoft Terminal issue 20781: a git-bash launch of its own tools left
one kernel token behind when window focus changed), gone in a later Windows build.
`PrivateMemorySize64` counts paged-out commit (it summed to 19 GB on a 16 GB machine).

**Detect.** Compare total memory in use with the sum of programs' private working sets; a large gap
lives in kernel pools.

**Fix.** Account for the whole total with a read-only, no-admin probe: total in use, programs' private
memory in RAM (sum `WorkingSetPrivate`, never `PrivateMemorySize64`), kernel pools with their top tags,
the token count and the last start types. Only Restart, or Shut down with Fast Startup off, clears
kernel memory. If some memory has no label in Windows' counters, say so with the likely reason:
"memory I can't account for" read to the user as a virus or a miner. Before removing a program, list
its driver packages (`pnputil /enum-drivers`) and check nothing still in use needs them.

### Reading a blue-screen minidump from a session

**What happens.** The full `!analyze -v` analysis hung for ten minutes with no CPU and no downloads
when run from a session.

**Detect.** `Get-WinEvent` on the System log for ids 41, 1001 and 6008 gives the stop code and the
dump path (`C:\Windows\Minidump\<name>.dmp`); Application-log "Windows Error Reporting" events with
`LiveKernelEvent` / `BlueScreen` give the history.

**Fix.**
1. The dump is admin-only: the user copies it out from an administrator terminal
   (`copy C:\Windows\Minidump\<name>.dmp %USERPROFILE%\crash.dmp`). Check the target folder exists
   first (a Desktop folder may not).
2. Install the debugger with the user's yes: `winget install --id Microsoft.WinDbg --exact --source
   winget`. The console debugger is `kd.exe` under
   `(Get-AppxPackage Microsoft.WinDbg).InstallLocation\amd64\`.
3. Run a plain listing with stdin redirected from an empty file and a wait limit:
   `Start-Process kd -ArgumentList '-z',<dump>,'-y','"srv*<cache>*https://msdl.microsoft.com/download/symbols"','-logo','"<log>"','-c','".bugcheck; k 45; q"' -RedirectStandardInput <empty file> -RedirectStandardOutput <file> -PassThru`,
   then `WaitForExit(150000)`. It finishes in seconds.
4. Read the stack for third-party frames: only `nt!` and `dxg*` frames mean Windows' own code;
   `nvlddmkm` or `igdkmd*` would name a vendor driver.

---

## Skills ecosystem

### Installing from skills.sh without prompts

**What happens.** skills.sh is the open agent-skills registry and `npx skills` its CLI (no global
install needed). Its install prompts block a non-interactive run.

**Detect.** An `npx skills add` that never returns inside a Claude Code session.

**Fix.** `npx skills add <owner/repo> -s <skill> -a claude-code -g -y`: `-g` installs to
`~/.claude/skills/` (every project), `-a` targets one agent, `-y` skips every prompt (required from
Claude Code), `--copy` copies instead of symlinking. Also `npx skills find [query]`, `list -g`,
`update`, `check`, `remove`. The `find-skills` meta-skill searches the registry by installs and stars.

### The skills.sh lockfile is not a source map

**What happens.** The skills.sh lockfile (`~/.agents/.skill-lock.json`) tracks only the skills
skills.sh itself installed (6 of about 50 in the measured setup). Reading it alone, 18 installed
design skills were reported as "source unknown" while their source repo was recorded elsewhere.

**Detect.** A source-unknown verdict drawn from the lockfile alone.

**Fix.** Keep each installed skill's origin in a registry you control (here, a `source:` field in a
catalog entry per skill) and check it, or run a tool that joins installed skills to their recorded
sources and flags any installed but undocumented, before saying a source is unknown.

---

## Building checks, reviews and measurements

### A check must be clearable by its own advice

**What happens.** A wrap-time memory check fired on the **total** bytes of all memory files (over 150
KB). The consolidation it recommended trims only the session-start read path (the index and the
docket), a small fraction of the total, so doing exactly what it said never cleared it: it nagged
again at the next wrap. The same bug had quietly hit at least three projects before anyone traced it.

**Detect.** Ask of every recommending check (a hook, a threshold, a linter, a verify gate): if the user
does exactly what this says, does it go quiet?

**Fix.** Measure the cost driver the recommended action actually moves (here, session-start
read-path KB, index and docket only, limit 50 KB), not a blunt aggregate that fires on intended,
load-bearing bulk. Prefer a smaller, clearable signal over a broad one with "more coverage".

### Validate a detector with clean input and with seeded positives

**What happens.** A clean-input trial measures **specificity** only (does it avoid false alarms); it
says nothing about recall, because clean input has nothing to catch. A transcript census looked
plausible until a known positive read zero: a skill that had fired in the scanning session itself
showed 0 fires. Paths inside raw `.jsonl` lines carry JSON-escaped backslashes (`skills\\name`), so a
single-character separator class `[\\/]` could not match them; every slash-command-launched skill read
zero while tool-launched ones counted, a shape that looked like a real usage pattern.

**Detect.** Feed a known-positive input (a seeded-bug fixture, a diff with documented defects) and
check the catch rate.

**Fix.** Run both trials and record the ground truth durably, not in a temp folder. When regexing raw
transcript lines, use `[\\/]+` or parse the JSON. A mechanized adjudicator (one that verifies pasted
review claims) is an assist, not an authority: confident prose pairing a true observation with a false
consequence anchored it into a false "confirmed" that the same machinery refuted when it generated the
finding itself. Keep a human check on confirmed claims.

### An LLM judge's boolean drifts from its own reason

**What happens.** A verifier whose `reason` plainly refuted a false claim ("the code correctly guards
the payout") still set `refuted: false` / `consequence_follows: true`: it answered "is the code
fine?" instead of "does the claimed bug occur?". Two such votes false-confirmed a false write-path
claim through a majority gate that counted labels, not prose.

**Detect.** Compare each verdict's label with its written reason on a sample.

**Fix.** Two mitigations that compose. (1) Pin the question in the schema field's `description`,
which reaches the model through the structured-output tool definition at the layer the label is
produced (`refuted`: "true = the CLAIM is rejected; about the CLAIM, never about whether the code is
well written"; `consequence_follows`: "true = the claimed bug actually occurs; if the code prevents
it, false"). That dropped the false-confirm rate to 0 of 45. (2) Classify from the cited evidence,
not the label. Related shape traps from the same gate: a bare count check passing on a dropped plus a
duplicated item (prove a `{1..N}` permutation instead), and a verifier confirming "X is dead code" by
reasoning about a lookalike identifier (require identifier exactness).

### Adjudicating a review: split observation from consequence

**What happens.** Verifying each claim of a pasted review holistically errs both ways. Confident
reviewer prose anchored verifiers into confirming a subtly false claim (a true observation, a false
consequence). Pushing them to refute false consequences then made them reject a **true** security
claim on a confidently wrong premise about an external library's semantics.

**Detect.** A confirmed claim whose consequence does not follow from its observation; a refutation
that rests on a fact outside the code.

**Fix.** Split every claim into an **observation** (what the reviewer says is in the code) and a
**claimed consequence** (the bug that follows). An accurate observation does not validate the claim.
Refute only when the consequence is demonstrably false **from the code** (trace the values); when
judging it needs external library or runtime facts, do not refute: give it the benefit of the doubt
and flag it for a human. For someone else's review, discarding a real finding is worse than flagging a
non-issue. Never auto-apply. For a clean trial, rename or strip any on-disk fixture with planted
`BUG N` comments so neither a filename nor a content search finds the labelled copy: it is an
answer key the trial agents can read (one verifier cited it). Afterwards, grep the verdicts to
confirm the discriminating ones did not cite it, and void a trial where they did.

### A rate is an artifact if its recorder shipped mid-series

**What happens.** A nudge's "5% response rate" (7 of 152 fires) drove two sessions of "the nudge is
broken", but the code that recorded responses shipped mid-series: 122 of the 152 fires predated it and
could never carry a response. The capable-window rate was about 23% (7 of 30), and the real
bottleneck was recording responses, not the nudge.

**Detect.** Before quoting any response, adoption, success or hit rate over time, find when the thing
that records the **numerator** started existing.

**Fix.** Segment at the instrument's ship date (before: unanswerable; the ship day: mixed, its own
bucket; after: capable) and judge the rate on the capable window only. Have the report do the
segmentation itself from an epoch constant.

### A remembered struggle is not a capability ceiling

**What happens.** "Model X struggled with this, so it needs a stronger model" is a hypothesis until
reproduced. Two flagship "the baseline struggled, so this needs the premium model" anchors both failed
on reproduction: a single baseline pass solved one first try (the history had 12 failed iterations
before the root cause surfaced), and every arm solved the other first pass. The historical struggles
were process artifacts: momentum inside the wrong frame, an implementation drifting from its own
spec, a missing adversarial-verify step, or a human supplying the reframe.

**Detect.** A routing decision justified by a past struggle with no reproduction behind it.

**Fix.** Give the same pre-solution decision point, with the answer stripped, to a fresh instance of
the baseline model (single pass and orchestrated), score it against the shipped ground truth, and keep
the judges blind to the tree and on a different model. Route to the stronger model only if the
baseline really fails.

### A tool gets used only where a loaded rule names it

**What happens.** A tool published to a catalog is discoverable but never self-triggering: sessions in
other projects do not consult the catalog on their own (the user never saw a project say "there's a
tool for that in the catalog"). A review runnable was used across projects only because an
always-loaded rule embedded its path.

**Detect.** Zero use of a published tool outside its home project.

**Fix.** A tool meant for use beyond its repo is not done at "published with a catalog entry": add the
trigger wiring, an always-loaded rule, skill step or wrap step that names its path at the decision
point. Without that wiring, expect no organic use.

### A scan prompt manufactures work unless zero is allowed

**What happens.** A prompt that hunts for work (a scan, audit, finder, recommender) fails mainly by
manufacturing findings to fill a perceived quota; three independent review lenses converged on this
for one scan command.

**Detect.** A scan that never returns nothing, or picks real work that cannot run.

**Fix.** (1) Make zero a first-class, explicitly licensed outcome: state the exact zero phrase and the
symmetry ("a move shipped on a clean docket has failed exactly as a 20-item backlog has"). (2) Put the
kill gates **before** matching: trigger readiness (gated, blocked or scheduled work is never scored)
and ownership (another project's or session's work is out) come first, or a candidate collects green
lights against one buried red. A grep counts as grounding only when it quantifies work already
committed to; cap speculative items hard; make the prompt a producer for the project's existing docket
and ID convention, never a second writer racing it.
