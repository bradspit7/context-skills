# Guards and hooks

The Claude Code hooks in this folder install flat into `~/.claude/` (each script beside
`hooklib.py` and `guard_cards.py`, which they import from their own folder) and are wired in
`~/.claude/settings.json`. `settings.example.json` holds the `hooks` and `statusLine` blocks to
merge into yours: every hook below, with its event and matcher.

## How these guards are designed

- **A hook `matcher` is a tool-name filter, not an effect filter.** A guard wired to one tool
  name never fires for a sibling tool with the same effect. Measured once: a build-script guard
  matched to `Bash` was a silent no-op on the PowerShell tool, which is often the main shell on
  Windows. So each matcher names every tool that can do the harm: `Bash|PowerShell` (plus the
  app's terminal tool) for commands, `Edit|MultiEdit|Write` for file changes, `Agent|Task` for
  helpers (`Task` is the older name of the same tool). A matcher made only of letters, digits,
  `_`, `|`, `,`, space and `-` is a list of exact names. Anything else is an unanchored regular
  expression, so those matchers start with `^`. `check-hook-wiring.py` checks the event and the
  matcher a script is wired under, not just that its name occurs somewhere in the file.
- **Deny rather than advise when the harm happens before advice could arrive.** A PreToolUse
  hook's `additionalContext` reaches the model with the tool's result, after the call ran. A
  Workflow returns at launch, so advice would arrive after its fan-out had started. Measured
  once: a warned patch heredoc matched nothing, and the unjoined next line rewrote five live
  pages. So a card whose harm is done by the call itself denies, and its reason is the only
  text the model gets. Advice (a PostToolUse hint) is for what can still be fixed afterwards.
- **One dispatcher runs every card.** `bash-guard.py` (shell tools) and `edit-guard.py` (file
  tools) are thin dispatchers over one registry, `guard_cards.py`. A card is one predicate for
  one known trap. The registry, not the card, sets what a hit does: `deny` (the call is
  blocked), `warn` (the message goes in as context and the call runs), `log` (an event line
  only) or `rewrite` (the call's input is changed and a note says how). The offline replay that
  measures a card's precision imports the same predicates, so what was measured is what ships.
  A text-heuristic card ships as `log` and moves to its designed mode only when the replay shows
  a precision of at least 0.8 over at least 5 fires. A card that rests on a mechanism rather
  than a heuristic may ship armed on the user's say-so.
- **Fail direction is chosen per guard.** A guard that protects discipline fails OPEN: a card
  that raises is logged as `card-error` and the others still run, and a missing library exits 0
  with a note on stderr. A guard bug must never wedge every shell call. The guard that protects
  money (`mcp-read-allowlist-guard.py`) fails CLOSED, because a silent allow is the risk it
  exists for.
- **Every verdict is one metadata-only line** in `~/.claude/run/rule-events/<session>.jsonl`
  (time, host, project folder name, hook, card, action, reason code). It never holds the
  command, the prompt or the file. `$CLAUDE_RULE_EVENTS_DIR` moves it (tests use this).
- **A deny never teaches its own bypass.** Where an override exists, the deny reason does not
  name it. An override is always logged as action `override`.
- The scripts are ASCII-only except a few comment and display characters in
  `skill-redirect-guard.py` and `statusline.py`, reconfigure stdout and stderr to UTF-8 (a Windows console is
  cp1252), and are run by `python`, never by bare `python3`: on Windows, `python3` is a
  Microsoft Store stub that opens the Store.

## Install

1. Copy `scripts/*.py` into `~/.claude/`.
2. Merge the `hooks` and `statusLine` blocks of `settings.example.json` into
   `~/.claude/settings.json`. Keep the hooks whose scripts you installed. The example also
   wires hooks from other parts of this repo, at the paths they install to:
   `recall-layer/hooks/fts-recall.py` and `fts-refresh.py` (`~/.claude/hooks/`),
   `skills/reflect-upgrades/hooks/upgrade-reflection-nudge.py`, the Codex hooks in this folder
   (`codex-mcp-guard.py`, `codex-triggers-hook.py`; described in `codex/README.md`), the
   design-comparison picks hook (`compare-picks-hook.py`; see `skills/design-variants/SKILL.md`),
   and the search-console guard (`gsc-regexfilter-guard.py`, below).
3. If you guard an MCP server, copy `mcp-read-allowlist.example.json` to
   `~/.claude/mcp-read-allowlist.json` and edit it. Put the same server names in
   `mcp-read-allowlist-guard.py`'s `MATCHER` and in the settings matcher (see that guard below).
4. Set the configuration variables you need (in your shell profile, or in `settings.json`'s
   `env`):

| Variable | Read by | Default | Meaning |
|---|---|---|---|
| `CLAUDE_CENTRAL_REPO` | `hooklib.py` (`git-central` card, `central-git-guard.py`) | `~/projects/central-repo` | The shared checkout many sessions work in at once. Its last two path segments are matched. |
| `CROSS_PROJECT_GUARD_ROOT` | `cross-project-dispatch-guard.py` | `~/projects` | The folder your projects live in. |
| `CLAUDE_SENSITIVE_PROJECT_MARKERS` | `claims-stop-log.py` | empty | Comma-separated path fragments of projects that handle sensitive personal data. Their transcripts are never opened. |
| `GOOGLE_ACCESS_ACCOUNT`, `GOOGLE_NO_ACCESS_ACCOUNT` | `google-account-hint.py` | a plain description | The Google account that holds access to your Search Console, Business Profile and Netlify, and the one that does not, as the pages show them. |

Some hooks call or name a companion outside this set: `codex-ask.py` and `codex_budget.py`
(the Codex helper), `file-inbox.py`, `machine_load.py` (memory headroom and test-tier records),
`wait-started-sessions.py` and `page-write-check.js`. Install each one beside the hooks in
`~/.claude/` if you use it. A missing companion never blocks a call. The hook then says it
could not check, or skips that part.

## The dispatchers and their cards

### bash-guard.py

- **Event and matcher:** PreToolUse, `Bash|PowerShell|mcp__terminal__run_in_terminal`.
- **What it does:** runs every card in `guard_cards.CARDS` over the command and answers once.
  The first deny in registry order wins. Otherwise it returns the first rewrite and every warn.
  The app's terminal tool gets only the `owner-grants` card, over every text in its input.
- **Override:** `CU_GUARD_ALLOW=1` anywhere in the command, for the `git-central` card only. It
  is allowed, printed on stderr and logged as `override`.
- **Test knobs** (only with `BASH_GUARD_TEST=1`): `BASH_GUARD_TEST_RAISE=<card>` makes a card
  raise, and `BASH_GUARD_TEST_MODES=card:mode,...` overrides modes.

The shell cards, in registry order:

| Card | Mode | The trap it stops |
|---|---|---|
| `git-central` | deny | In the shared central checkout: a `git commit` without `-- <paths>` commits the whole index, including what a parallel session staged between your `add` and your `commit`. And `git switch` or a branch `git checkout` pulls the working tree out from under every other live session. Use a pathspec commit and `git worktree add`. Override: `CU_GUARD_ALLOW=1`. |
| `bare-python3` | deny | `python3` on Windows opens the Microsoft Store stub. Use `python` or `py -3`. |
| `command-length` | deny | Windows Bash tool: a command of 8,091 or more effective characters cannot run at all. |
| `worktree-identity` | deny | `git config user.*` inside a linked worktree writes the main repository's shared config. |
| `env-bypass` | deny | A hook-bypass-shaped `NAME=value` prefix on `git commit` or `git push`. |
| `codex-direct` | deny | A direct Codex run from a shell tool skips the usage budget and model floor that `codex-ask.py` holds. Free subcommands (version, help, login) pass. It reads through shell wrappers, launchers, encoded commands and inline programs, and its known gaps are listed in the code. `codex sandbox` is not a free subcommand: it is denied with its own message, and no token lets an agent run it; the user runs it in their own terminal if they want it. |
| `netlify-prod-config` | deny | `netlify deploy --prod` from a folder where netlify-cli finds no `netlify.toml`: the deploy goes out with Netlify's defaults. Measured once: its pretty-URL step rewrote every page's internal links into redirects while every smoke check passed. |
| `idle-wait` | deny | A helper looping on placeholder calls (`echo waiting`, `sleep`) while its own background command, which will wake it, is still running. Each call re-reads the whole context. Measured once: 1,101 such calls in one 31-minute test run. |
| `owner-grants` | deny | An agent's shell command that changes the user's own MCP grants file or the live read list, or runs `mcp-owner-grants.py add/remove/--migrate`. Only the user changes those, in their own terminal. Reading them is fine. |
| `c-drive-redirect` | log | Bash: a redirect to an unquoted `C:\...` path writes a stray `C:...` file in the cwd instead of the target. |
| `grep-i-multi` | log | git-bash grep 3.0 crashes (exit 134, empty output) on `-i` with `-F` or with two or more patterns, unless a UTF-8 locale is set. |
| `masked-background-exit` | log | A background launch piped into `tail`, `head` or `grep` reports the pipe's exit status, not the command's. |
| `commit-after-check` | log | A `git commit` after a check runner in the same command commits whatever the check said. |
| `heredoc-py-escape` | deny | The Bash tool halves backslash runs after the hook has read the command. A python heredoc that compiles to a different program once halved (a syntax error, a control byte or a changed literal) is denied. |
| `heredoc-backtick` | log | An unquoted heredoc whose body holds a backtick. |
| `check-ignore-slash` | log | `git check-ignore` with a path that ends in `/`. |
| `gui-launch` | log | A command that opens a window on the user's desktop (a GUI app, a document, a URL). |
| `chromium-version-probe` | deny | On Windows, a Chromium-family browser given `--version` launches the browser and hangs instead of printing a version. |
| `sed-i-crlf` | deny | An in-place `sed` without `-b` on a file with CRLF line endings strips them unintentionally. |
| `msys-drive-path` | deny | With `MSYS_NO_PATHCONV` (or `MSYS2_ARG_CONV_EXCL`) in force, a native program given a `/c/...` file operand resolves it as `C:\c\...`. The deny names the `C:/...` form. |
| `msys-drive-path-hint` | log | The same for an argument whose role is unknown: it may be a path, or a value kept literal on purpose. |
| `command-length-band` | log | Windows Bash tool: 7,606 to 8,090 effective characters, the band that has not been bisected yet. |
| `no-verify` | log | `git commit` or `git push` with `--no-verify`. |
| `conflict-marker-commit` | deny | A commit whose staged diff adds conflict-marker lines. |
| `ignored-add-commit` | deny | Committing a path the fetched default branch still ignores. A pull can then silently replace another clone's local copy. |
| `ps-tilde` | log | PowerShell 5.1 hands an unquoted leading `~` to a native program as written. |
| `session-trailer-explicit` | deny (Bash), log (PowerShell) | A commit that writes the `Claude-Session` trailer itself, which would replace or contradict the real one. |
| `session-trailer` | rewrite (Bash), log (PowerShell) | Every commit a session makes gets its `Claude-Session` trailer, so each commit records which session made it. |

### edit-guard.py

- **Event and matcher:** PreToolUse, `Edit|MultiEdit|Write`. (It also answers PostToolUse with
  an `edit-non-ascii` warn if you wire it there. The example does not.)
- **What it does:** runs `guard_cards.EDIT_CARDS`. A `Write` of a path that no card judges
  exits before the card module loads.
- **Override:** none.

| Card | Mode | The trap it stops |
|---|---|---|
| `owner-grants-file` | deny | An Edit or Write of the user's MCP grants file (`mcp-owner-grants.json`, anywhere) or of the live read list (`.claude/mcp-read-allowlist.json`), by its own path or through a link. The committed copy stays editable. |
| `edit-trailing-join` | deny | The Edit tool strips trailing whitespace from `new_string` in non-markdown files, so an edit whose `old_string` ends in a space joins the next word. |
| `edit-tail-join` | log | An empty `new_string` also deletes the line break after the match, so removing the tail of a line joins the next line on. Measured once: closing a docket row removed a trailing sentence. |
| `playwright-route-default` | log | A Playwright route handler that cannot take `(route, request)`: a defaulted second parameter gets the Request, and a keyword-only default raises TypeError. |

## Dispatch guards

### cross-project-dispatch-guard.py

- **Trap:** a session dispatches helpers or a Workflow that write into a different project's
  repo. Measured once: asked to act on an audit it found in another project, a session ran a
  44-agent page-build Workflow and a second one writing into that project's worktree, on the
  wrong project's rules, memory and docket, while that project's own session already existed.
- **Event and matcher:** PreToolUse, `Workflow|Agent|Task`.
- **Denies** a dispatch whose prompt, description, cwd, script, script file or args name a
  folder under the projects root that is a different git repo from the session's own. It is
  silent for the session's own repo and its worktrees, a `lean-reader` (no write tools), the
  `--repo` argument of a `file-inbox.py` call, and a repo listed in the session repo's
  `.claude/dispatch-siblings.json` (`{"siblings": ["<folder name>"]}`).
- **Override:** for a dispatch that only READS the other project, the session re-issues it with
  `CU_CROSS_PROJECT_OK=<that folder name>` in the text. A dispatch that WRITES there needs the
  user's confirmation first, or goes to that project's session as a filed handoff.
- It also runs two cards on the calls it did not deny:
  - `workflow-snapshot` (warn, once per uncommitted version): a by-name Workflow call runs a
    snapshot of the project's `.claude/workflows/<name>.js`, not the uncommitted edit. Measured
    once: a verifier reading the working copy certified code that never ran.
  - `codex-route` (deny): a Claude reading helper (`lean-reader`, `Explore`, `Plan`) must open
    a brief line with `Route: Claude -- <reason>`, naming why the second model cannot take the
    job. The reasons are: browser or sign-in, connector, personal data, money, keys, secrets or
    credentials, checks Codex's work, the user mid-job, briefing, guard, hook, rulebook or skill
    text, review fleet, review owed, or `Codex refused <call id>` (checked against the Codex call
    log). Any other route line is denied, and a pass is logged with its reason.

### agent-worktree-base-guard.py

- **Event and matcher:** PreToolUse, `Agent|Task|mcp__ccd_session__start_session`.
- **Trap 1, a stale worktree base:** worktree isolation starts helpers from
  `origin/<default branch>` (the `worktree.baseRef` setting, default `fresh`), not from your
  local HEAD. Measured once: 14 agents started 20 commits behind, and a memory note and two
  handoff files that said so never fired. For an `Agent` call with `isolation: "worktree"`
  while local HEAD is ahead, the hook **rewrites** the prompt: it adds the local sha and the
  reset that puts the helper on it. For a desktop-app `start_session` with
  `use_worktree: true`, it **denies** and hands over paste-ready ancestry lines, because that
  tool's input cannot carry a base. A brief already holding `merge-base --is-ancestor` passes.
- **Trap 2, memory headroom:** each live session holds about 1.5 to 2 GB of commit. Measured
  once: 80 sessions held 39.7 GB while commit headroom fell to 1.2 GB, and a laptop
  blue-screened twice at 89% commit. A `start_session` on this machine is **denied** below the
  floors in `~/.claude/machine-headroom.json` (defaults 6 GB commit headroom, 4 GB physical),
  read through `machine_load.py`. A failed reading never blocks.
- **Trap 3, started sessions reporting old state:** a `start_session` brief must carry a naming
  line (the session titles itself `<device>s <M/D> <h:mm><am|pm> <task>`) and a record line (it
  writes `~/.claude/run/started-sessions/<id>/<name>.md` with `PHASE:` lines). Without them the
  call is **denied once**, and the reason carries exactly the lines to paste. A call with a
  `proposal_id` gets a note: the session is already open, so send the brief as a message.
- **Override:** paste the lines the deny hands over. For trap 1, set `worktree.baseRef: head`,
  or carry the full local sha in the prompt.

### skill-redirect-guard.py

- **Event and matcher:** PreToolUse, `Skill|AskUserQuestion`.
- **Denies** `AskUserQuestion` (the user prefers one plain-prose question with a recommendation
  to choice buttons). It also redirects superseded superpowers skills to this repo's
  replacements (`brainstorm`, `write-plan`, `execute-plan`, `orchestrate`).
- **Override:** none. Edit `REDIRECTS` to your own skill set.

### mcp-read-allowlist-guard.py

- **Trap:** an MCP connector that can spend money added write tools that stayed callable for
  weeks, because the only block was a hand-kept deny list.
- **Event and matcher:** PreToolUse, `^mcp__(<your guarded servers>)__`. The example uses
  `ad-platform-server`. The server segment of a claude.ai connector's tool names is an id that
  differs per account, so set `MATCHER` in the script and the settings matcher to your own,
  equal to `build_matcher(<the config's servers>)`.
- **Denies** every tool of a guarded server unless its EXACT name is on that server's
  `read_tools` list in `~/.claude/mcp-read-allowlist.json`, or in the user's own grants file.
  It fails CLOSED: a missing or broken list denies with the reason.
- **Override:** the user (never an agent) allows a tool on one machine by running
  `python $HOME/.claude/mcp-owner-grants.py add <tool>` in their own terminal. To allow it
  everywhere, check that it cannot write or spend, then add it to the committed list.

### gsc-regexfilter-guard.py

- **Trap:** a common Search Console MCP server advertises a `regexFilter` argument on
  `search_analytics` but never applies it. It returns the property's UNFILTERED top rows with
  success, so an empty local match reads as "no demand". Separately, sessions send a
  `sc-domain:` property where the account holds a URL-prefix property (or the reverse), which
  fails on permissions.
- **Event and matcher:** PreToolUse, an anchored matcher reaching the property tools of any
  server whose name contains a `gsc` or `searchconsole` token (a token, not a substring, so
  `gscraper` is not caught).
- **Denies** a `search_analytics` call with a non-empty `regexFilter` (whitespace included;
  empty, null and absent pass), and a `search_analytics`, `enhanced_search_analytics` or
  `index_inspect` call whose `siteUrl` names a domain you mapped in the script's
  `DOMAIN_PROPERTIES` with the wrong property form, or carries stray whitespace or a malformed
  `https://sc-domain:` prefix. Unmapped domains pass unchanged.
- Fails OPEN on bad input; each deny logs one metadata-only rule event.

## Hints (advise only)

### context-nudge.py

- **Event:** UserPromptSubmit (no matcher).
- **Advises** three things. At a recorded boundary (the last turn committed, nothing is still
  running, no edit since), when the session is past 50% of its auto-compact window or has
  compacted twice, a big new task opens in a fresh session. It says once, at the start, and
  again after a request that ran 10 or more tool calls itself, to hand big jobs to lean helpers
  or the Codex helper. And it reports a red project test tier. The measurements behind each
  threshold are in the script's docstring.

### google-account-hint.py

- **Event and matcher:** PostToolUse, the Claude in Chrome and built-in browser navigation and
  selection tools (anchored regex in `settings.example.json`).
- **Advises:** on Search Console, Business Profile or Netlify, which account holds access
  (`GOOGLE_ACCESS_ACCOUNT`), and to switch browsers itself, by the account the page shows,
  never by its "Browser N" name. On a sign-in page, try every connected browser before
  reporting the site signed out. On Business Profile, check page writes with
  `page-write-check.js`. After a browser selection, confirm it held.

### review-before-ready-hint.py

- **Event and matcher:** PostToolUse, `^(Artifact|mcp__.+__(batch|update))$` (an Artifact
  publish or a Claude Docs write).
- **Advises,** once per artifact: when someone will sign, post, file or be audited on this
  document, run one independent review of the version you are about to call ready. Measured
  once: legal forms called ready seven minutes after the first write drew about 30 findings in
  review, several High.

### failure-hint.py

- **Event:** PostToolUseFailure (no matcher).
- **Advises** one recovery line for a known infrastructure failure: a disabled or disconnected
  MCP server, the `python3` Store alias, a PowerShell chain separator, a helper's handback
  outside auto mode, a Workflow `scriptPath` scope error, a `proposal_id` that is no longer
  pending, and a Search Console property mismatch. Deliberate failing test runs and unknown
  errors get nothing.

### open-write-crash-hint.py

- **Events and matcher:** PostToolUse and PostToolUseFailure, `Bash|PowerShell`.
- **Advises:** after a Python traceback, names the files the command's inline Python opened for
  writing before it worked out what to write. Such a file may now be empty or cut short.

### taskstop-leftovers.py

- **Events and matcher:** PreToolUse and PostToolUse, `TaskStop`.
- **Advises:** it takes a snapshot of the session's processes before a TaskStop. After a
  successful stop it names the child processes that outlived it. Needs `psutil`.

### yaml-frontmatter-lint.py

- **Event and matcher:** PostToolUse, `Edit|Write|MultiEdit`.
- **Trap:** an unquoted `: ` in a skill or agent description fails YAML parsing, or silently
  turns the value into a mapping. Either way the skill or agent stops being discovered.
- **Advises:** exit 2 feeds the finding back to the model at once. The write has already
  happened, so it cannot block it.
- **Rule files:** files under `~/.claude/rules/` are held to the rule-file checks. Set
  `CLAUDE_RULES_MIRROR` to the folders (separated by the OS path separator) where you mirror
  them in a tooling repo, and those count too.

## Logs and tools

- **instructions-loaded-log.py** (InstructionsLoaded, async): one metadata line per loaded
  CLAUDE.md or rule file, which proves that a path rule reaches the work. The trigger file is
  reduced to its extension, because a path in a sensitive project can carry a person's name.
- **claims-stop-log.py**: a log-only Stop hook that classifies completion claims as evidenced
  or not. It is not wired: two replays found 2 real misses in 13 fires, under the 0.8 arming
  bar, so only its offline `--replay --projects-root <dir>` is used.
- **central-git-guard.py**: the `git-central` rule as a standalone PreToolUse hook (exit 2
  blocks). `bash-guard.py` runs the same rule as a card and takes its settings slot.
- **mcp-owner-grants.py**: the user's own per-machine MCP grants (`--list`, `add`, `remove`).
- **check-hook-wiring.py** `<settings.json> <script> <event|statusLine> <matcher|->`: exit 0
  when the script is wired under exactly that event and matcher, 1 otherwise.
- **statusline.py** (`statusLine`): a context-fill gauge that nudges toward `/update-context`
  past about 50%.
- **hooklib.py** and **guard_cards.py**: the shared libraries (command lexer, git-call
  resolver, transcript reader, rule-event log, the card registry).
