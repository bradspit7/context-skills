---
paths:
  - "**/*.ps1"
  - "**/*.py"
  - "**/*.sh"
  - "**/*.cmd"
  - "**/hooks/**"
  - "**/settings*.json"
  - "**/.gitattributes"
  - "**/.gitignore"
  - "**/.dockerignore"
  - "**/.npmignore"
  - "**/.eslintignore"
---
# Windows and shell authoring rules

Loaded when a file of these types inside the project is read or edited. The always-loaded global
`CLAUDE.md` keeps a one-line kernel of each trap that also bites on a shell command, on the first
write of a new file, or on a live `~/.claude/` file; this file holds the full rule. Every entry was
measured on a real machine; "file-proven" means reproduced with a file on disk, not reasoned.

## PowerShell scripts (`.ps1`)

PS 5.1 behaviour below was file-proven on two machines (PS 5.1.26100 and 5.1.26100.8655). PowerShell
7 (`pwsh`) was installed on neither, so every PowerShell 7 clause here is documented, not probed.

- **Windows PowerShell 5.1 reads a BOM-less `.ps1` as ANSI**, so any non-ASCII character (em-dash,
  arrow, box-drawing, smart quote) silently corrupts the script and can break it. Hook scripts and any
  `.ps1` you write stay pure ASCII; emit a needed special character with `[char]0xNNNN`.
- **An embedded `"` in a string passed to a native executable (`git`, `py`, any `.exe`) splits the
  argument under PS 5.1**, even when the string came from a single-quoted here-string: the
  here-string is fine, it is the content's quotes PS 5.1 fails to escape when it builds the native
  command line. File-proven (PS 5.1.26100, `PSNativeCommandArgumentPassing` unset):
  `one "two three" four` passed as `-m $msg` arrives as `["-m", "one two", "three four"]`. Strip the
  embedded quotes, or write the text to a file and use the tool's file flag (`git commit -F <file>`).
  PowerShell 7's default argument passing escapes them for native `.exe` calls; only the legacy
  `cmd`/`.bat` family stays split there (`$PSNativeCommandArgumentPassing = 'Standard'` covers those).
- **A leading `~` reaches a native program (`python`, `git`, `node`, any `.exe`) as written under PS
  5.1**: only a provider path, a cmdlet's or an alias's parameter (`Get-Content ~/x`, `cd ~/x`),
  resolves it. File-proven twice: python's argv held `~/x.py`, `~\y.py` and a bare `~` literally
  while `$HOME/x.py` arrived expanded, and `python ~/x.py` exits 2 ("can't open file"), which a tool
  whose own exit 2 means "refused" turns into a false refusal. Skill command lines are written
  `python ~/.claude/...` for bash: from PowerShell write `$HOME/...` (`python $HOME/.claude/...`) or
  use the Bash tool. The `bash-guard.py` hook logs the native case as its `ps-tilde` card.
- **`Start-Process -ArgumentList @(...)` joins the array with spaces and quotes nothing**:
  `@('--path', 'C:\...\some path\x.txt')` reaches the child as three argv entries, while a direct
  native call (`& python script.py --path $p`) passes it intact. The symptom is a silent fast child
  exit, not an error. Quote the element yourself (`'"' + $path + '"'`) or call the executable
  directly. PS7's `$PSNativeCommandArgumentPassing` does not govern `Start-Process`.
- **A `--double-dash` token is a positional value, never a parameter name**. Only when the
  script has no positional slot to absorb it (e.g. a `[CmdletBinding()]` advanced function) does it
  fail `PositionalParameterNotFound`; with no
  `param()` block it lands in `$args`; with a positional `[string]` param it is silently swallowed as
  that value. Single-dash `-style-only` gives `NamedParameterNotFound` instead. The absolute-path
  invocation does not help (byte-identical errors), nor does `--%`. Call scripts with single-dash
  syntax (`-StyleOnly`), or give the script a `ValueFromRemainingArguments` catch-all.
- **`bash` is not on the PowerShell tool's PATH** even with Git for Windows installed: Git exposes only
  its `cmd\` dir and keeps `bash.exe` in `Git\bin` / `Git\usr\bin`, so it never shadows WSL, and
  reinstalling Git does not change it. Use the Bash tool for POSIX scripts, or call bash by full path.

## Python (`.py`)

- **Every CLI's entry point reconfigures BOTH streams**, then carries on:

  ```python
  if hasattr(sys.stdout, "reconfigure"):
      sys.stdout.reconfigure(encoding="utf-8", errors="replace")
      sys.stderr.reconfigure(encoding="utf-8", errors="replace")
  ```

  A Windows console is cp1252: one non-encodable character in an operator-facing line raises
  `UnicodeEncodeError` and kills the process at exit 1, while the test covering that branch passes,
  because pytest's `capsys` (any in-process capture) swaps in a UTF-8 buffer. An in-process suite is
  structurally blind to this. Prove it with a **subprocess** repro under `PYTHONIOENCODING=cp1252`, and
  decode the child's output as UTF-8 in the parent (`subprocess.run(..., encoding="utf-8",
  errors="replace")`), or the parent's reader crashes on the very bytes that prove the fix.
- **Do it blanket, not where a file provably emits non-ASCII today:** whether a tool prints a glyph is
  a property of its data (names, paths, docket rows, external strings), not of its source literals. The
  reconfigure is a no-op on a UTF-8 console; a missing one kills an operator tool behind an unrelated-
  looking traceback.
- **Keep `--help` / usage text pure ASCII and assert it** (`text.encode("ascii")`): a
  `print(__doc__)` whose docstring carries one glyph dies before the entry point can reconfigure
  anything. Enforce the blanket reconfigure mechanically with a test whose roster is derived from a
  glob (not a hand list), checked in both directions and mutation-proven. This rule is distinct from
  the `.ps1` ASCII rule: that one is a source file's bytes as the interpreter reads them, this one the
  running process's console encoder. Same family as asserting at the real process boundary rather than
  the carrier's round trip (`testing.md`, "The boundary, not the carrier").
- **Never invoke bare `python3` on Windows** (in a command, a script, or a `settings.json` hook
  command): there is no real `python3.exe`, and the name resolves to a Microsoft Store App Execution
  Alias stub that opens the Store or the Python Install Manager GUI (alias on) or errors (alias off).
  Use `python` or `py -3`. A tool that probes `python3` first (the `security-guidance` plugin's
  `sg-python.sh` fires on SessionStart, UserPromptSubmit, PostToolUse and Stop) pops the Store on every
  hook fire, which the user sees as random Store windows. Installing Python does not fix it; the
  per-machine fix is Settings → Apps → Advanced app settings → App execution aliases → turn OFF the
  three "Python (default)" entries (`python.exe`, `python3.exe`, `pythonw.exe`), leaving "Python
  install manager" on. Run the same toggle on every machine where Store pop-ups appear: a plugin
  installed by hand on one machine is easy to forget on another (full write-up:
  `global/platform-traps.md`, "Bare `python3` opens the Microsoft Store").
- **A window or notification must never steal focus from a fullscreen app**. `MB_SETFOREGROUND |
  MB_TOPMOST` on a `MessageBoxW`, a `-topmost` Tk dialog or a forced `SetForegroundWindow` tabs the
  user out of a fullscreen game. Gate every user-facing alert on `SHQueryUserNotificationState`
  (shellapi.h; it returns an HRESULT and writes the state to an out-param):
  1. `SUCCEEDED(hr) && *pquns == QUNS_ACCEPTS_NOTIFICATIONS` (5) → show the modal. Gate on `== 5`
     only, never on an allowlist of block states (the API masks concurrent states).
  2. Otherwise, with a live top-level HWND → taskbar flash via `FlashWindowEx`; `FLASHW_TIMERNOFG` is
     timing-only, so OR it with a target flag (`FLASHW_TRAY | FLASHW_TIMERNOFG`).
  3. Otherwise (a headless job or windowless console) → a tray/toast or another visible channel that
     does not take focus: `FlashWindowEx` on no window is a silent no-op, so a headless alerter needs
     this alternative or must own a real top-level window to flash.
  Invariant, fail closed: an unknown or failed HRESULT is never `SUCCEEDED(hr) && == 5`, so branches 2
  and 3 already route it to the flash (or the tray/toast); it can never reach a modal, and an
  unreadable state must never produce a tab-out. For a drop-in `ctypes` version, the values are:
  `QUERY_USER_NOTIFICATION_STATE` NOT_PRESENT 1, BUSY 2, RUNNING_D3D_FULL_SCREEN 3,
  PRESENTATION_MODE 4, ACCEPTS_NOTIFICATIONS 5, QUIET_TIME 6, APP 7; `FLASHW_TRAY` 0x2,
  `FLASHW_TIMERNOFG` 0xC. Scope: any Windows project popping a native notification (background or
  nightly alerts, GUI tools, Godot editor dialogs). Its test-side sibling: a code path a test can
  reach that raises a modal ships a test-environment stub and a guard test asserting the stub is
  installed (`testing.md`, "Tests must never trigger blocking UI side effects").
- **The developer-side twin is the stronger case**: a screenshot or preview harness that
  builds the real window (`overrideredirect`, `-topmost`, forced focus) steals focus more surely than
  an alert, and in the measured case the focus steal also destroyed the measurement it was taken for
  (the captures were black frames and a shot of the game). Any agent-run
  script that creates a window reads `SHQueryUserNotificationState` first and refuses on anything but
  5 (BUSY 2, D3D-fullscreen 3, presentation 4, quiet-time 6 and a failed HRESULT all mean: do the
  headless work and defer the look). The gate lives in the harness script, not in a memory note; batch
  every screenshot into the one window of time the user grants. This applies to every project that
  carries a `preview_*.py` or screenshot harness.

## Shell scripts (`.sh`) and command lines inside scripts

- **An apostrophe inside a single-quoted `awk` program, even in an awk comment, ends the shell's
  quote**, and `bash -n`'s reported location lies: with an odd count it reports `unexpected EOF
  while looking for matching '` at the awk-closing line; with an even count it exits 0 over a
  corrupted program. Key on the mechanism, never the error text. Drop the apostrophe or write it as
  `'\''`. No lint for this exists yet.
- **`local VAR; VAR="${VAR:-default}"` discards an inherited env override; the one-line
  `local VAR="${VAR:-default}"` keeps it** (bash expands the assignment word before the new binding
  takes effect; file-proven). Do not "fix" the one-liner. Fix the split form by collapsing it, or read
  into a differently named local (`local corr; corr="${CORR:-default}"`).
- **Command substitution is not byte-exact:** `$(...)` strips all trailing newlines and NUL bytes,
  which drops the last record of an NDJSON payload. Use `curl -o FILE` when the bytes matter. The
  folklore that MSYS git-bash truncates a large `curl` capture to 0 bytes did not reproduce (0 of 80
  captures of 504 KB and 422 KB payloads): do not repeat it. `$(...)` is reliable here at hundreds of
  KB for ordinary text; the `-o FILE` guardrail stands on the deterministic newline and NUL loss, not
  on the folklore.
- **A git path query on an untracked or never-committed path exits 0 with empty output**, so a
  `|| fallback` after it is dead code. Capture and test the output (`${VAR:-fallback}`;
  `out.strip() or "never committed"`); for a hard existence check use
  `git ls-files --error-unmatch <path>` or pipe through `grep -q .`
  (this repo's `skills/analyze-context/scripts/currency-check.sh` was fixed this way). The same empty-output
  shape hides in a hash: `git show "ref:path" | sha256sum` on an absent path prints the digest of
  empty input, so confirm the blob exists before trusting the hash.
- **`git show --name-only` prints the commit message, then the paths**, so grepping it for a
  path greps prose too: a commit message that documents where a secret was written trips its own leak
  check. Use `git show --name-only --format= <sha>` or `git diff-tree --no-commit-id --name-only -r
  <sha>`. Fix the stream, never narrow the grep pattern: a narrower pattern can stop matching a really
  staged path and turn a noisy check silent.
- **git-bash grep 3.0 `-i` SIGABRTs (rc 134, empty stdout, at pattern-compile time, on any input)**
  whenever it engages the fixed-string matcher: `-i` plus `-F` at any pattern count, or `-i` plus two
  or more patterns under any matcher, default BRE included (file-proven, `LANG`/`LC_ALL` empty):

  | command | rc |
  |---|---|
  | `grep -i pat` · `grep -iE pat` (one pattern) | 0 |
  | `grep -i -f one-pattern-file` · `grep -iE -f one-pattern-file` | 0 |
  | `grep -iF pat` (one pattern, `-F`) | **134** |
  | `grep -i -e a -e b` (two patterns, default BRE) | **134** |
  | `grep -iE -e a -e b` · `grep -i -f two-pattern-file` · `grep -niF -f patterns` | **134** |
  | any of the above without `-i` | 0 |

  Prefix `LC_ALL=C.UTF-8` (any UTF-8 locale: `C.utf8`, `C.UTF-8`, `en_US.utf8`; `C` and `POSIX` are
  the broken state). Resolve one UTF-8 locale once and prefix every case-insensitive grep that uses
  `-F` or supplies more than one pattern. macOS/BSD grep lacks the bug, so the prefix is harmless
  there. Run `grep --version` before assuming: upstream fixed it in 3.1, and not every machine's
  git-bash grep has been re-checked. Measured once: a case-insensitive scrub gate written as
  `grep -niF -f patterns` crashed on clean content, and a crashed grep reads like an empty one unless
  the exit code is checked (the reference fix carried a 14-assert battery).
- **A script that needs a complex body goes in a temp `.py`, not a heredoc** when the body carries
  backticks or mixed quoting: the heredoc fails at parse time ("unexpected EOF while looking for
  matching") and nothing runs. Write it outside the repo (e.g. `%LOCALAPPDATA%\Temp\claude\x.py`), run
  it by path, delete it after; do not fight the quoting past the first failure. The same goes for a
  body holding a backslash the program must receive: the Bash tool halves every backslash run not
  followed by `"`, so a python heredoc's `"\\b"` reaches python as `"\b"`, a 0x08 byte, with
  no error (the `bash-guard.py` hook's `heredoc-py-escape` card refuses such a Bash call when the
  halving changes the program python runs).

## Hook configs (`settings*.json`, `hooks/`)

- **A hook `matcher` is a tool-name filter, not an effect filter**: a guard wired to one tool
  name never fires for a sibling tool with the same effect. Measured: a `build-script-guard.py`
  matched to `"Bash"` was a silent no-op on the PowerShell tool, often the primary shell on Windows;
  a file-edit guard keyed to `Write` misses `Edit`/`MultiEdit`. Enumerate the effect the guard
  defends and match every tool that can cause it (`"Bash|PowerShell"` for command execution,
  `"Write|Edit|MultiEdit"` for file mutation): the matcher is a superset of the tools that can do the
  harm, or it fails open silently.
- **On Windows, Claude Code prepends `bash` to any hook command whose path contains `.sh`**, which
  breaks `.cmd`-wrapper or non-bash dispatch of a `*.sh`-named script. Never recommend a bash `.sh`
  hook script to a Windows user: use extensionless script names dispatched through a `.cmd` wrapper
  (the superpowers plugin's `hooks/run-hook.cmd` is a worked example; it probes three bash locations
  and exits 0 if none is found), or keep hooks in Python called through an absolute interpreter path.
- **A hook command never invokes bare `python3`** (see Python above): pin a full interpreter path,
  like the other hooks, or use `py -3`.
- **Hook scripts written in PowerShell stay pure ASCII** (see `.ps1` above).

## Line endings (`.gitattributes`)

- **Detect CRLF by counting CR bytes**: `tr -cd '\r' < file | wc -c` (0 = clean), or
  `open(f, 'rb').read().count(b'\r')`. Under MSYS `grep -U $'\r'` intermittently false-positives on
  clean LF files, and git-bash `cat -A` shows `$` where the file really has `^M$`.
- **The HEAD blob is the wrong baseline for "did my edit change the line endings?"** On a
  `core.autocrlf=true` checkout the blob is LF and the working file CRLF, so after a git-bash
  `sed -i` flips the file to LF its CR count reads 0 against `git show HEAD:<f>`'s 0: "unchanged",
  when every line ending just changed (measured once on a website project, caught only by that
  project's own ship-check). An edit that kept CRLF misreads the other way, N against 0 (a landing
  script's false MISMATCH, measured once). Compare the `w/` column of `git ls-files --eol <f>` captured
  before and after (`w/crlf` before, `w/lf` after, `i/lf` throughout) or, for an edit that keeps the
  number of lines, the pre-edit working copy's count (save `tr -cd '\r' < f | wc -c` before editing;
  adding or removing a CRLF line moves the count with every ending intact), never the HEAD blob.
- **If CRLF matters, pin it with `.gitattributes`; a one-time strip is not durable.** Git-for-Windows
  sets `core.autocrlf=true` at the system level, so every checkout re-introduces CRLF. Add
  `* text=auto eol=lf` (or `*.sh`/`*.py`/`*.md` `eol=lf`); the committed blobs are already LF, so
  this is a working-tree durability fix.
- **Pinning does not clean an already-dirty tree, and `git checkout` will not either:** `eol=lf`
  normalizes only on the next git touch, and `git checkout-index -af` / `git checkout -- <file>`
  silently no-op on CRLF working files because the stat cache sees them as clean. Strip the bytes
  directly (`sed -i 's/\r$//'` / `tr -d '\r'`), then let `git update-index --refresh` (or an empty
  diff) clear the stat noise; do not chase it with a commit. A CRLF'd Workflow script passed by
  `scriptPath` is refused by the permission layer as "script contains control characters": check CR
  bytes first. Repair detail: `global/platform-traps.md`, "A `.gitattributes` pin does not clean an
  already-checked-out tree".

## `.gitignore`

- **`.gitignore` has no inline comments**: `#` starts a comment only at line start, so a
  trailing `# note` becomes part of the pattern and the rule matches nothing, while reading as a
  commented pattern to a human. Put the comment on its own line above the pattern, and verify every
  new rule empirically with `git check-ignore -v <path>` over representative files, never by reading
  it back. It generalizes to `.dockerignore`, `.npmignore`, `.eslintignore` and any `#`-commented
  line-oriented config whose parser rejects trailing comments. Same shape as the hook-matcher trap
  above one layer down: the guard is under-triggered and its body looks right. Git cannot re-include
  a child of an excluded directory: to keep `.claude/rules/` tracked under an ignored `.claude`, the
  pattern must be `.claude/*` followed by `!.claude/rules/`.

## Paths across the bash / native boundary (any script)

- **MSYS rewrites colon-bearing and leading-slash arguments to native executables:** `git show
  branch:path/file` arrives as `branch;path\file` ("unknown revision"). Prefix
  `MSYS_NO_PATHCONV=1` (git-bash) or `MSYS2_ARG_CONV_EXCL='*'` (MSYS2). The prefix also stops the
  rewrite of a `/c/...` path, including one bash builds from `~` or `$HOME`: with it on, a native
  program (python, git, node, npm) gets `/c/...` as written and opens `C:\c\...` ("can't open
  file", "cannot change to"), so write such paths as `C:/...`. MSYS tools (`ls`, `cat`, `diff`)
  read `/c/` themselves. The `bash-guard.py` hook's `msys-drive-path` card denies the native case
  where the argument is a file operand (a script, `git -C`, `-F`, `--prefix`, or a `~` / `$HOME`
  path); a literal `/c/` the prefix keeps on purpose, such as a search pattern, passes.
- **A bash redirect to an UNQUOTED backslash `C:\...` path
  creates a fullwidth-colon file in the current directory** instead of writing the target: silent
  litter that can be committed from a working tree. Bash's quote removal strips the
  backslashes before the redirect opens, so `> C:\x\f` opens the relative name `C:xf`. Quote the
  path or use forward slashes: `> C:/x/f`, `> "C:/x/f"` and `> "C:\x\f"` all write the target
  (measured on two machines). `MSYS_NO_PATHCONV=1` does not help: the redirect is bash's own, not
  an argument to a native program. Doubling the backslashes does not help either: the Bash tool
  halves every backslash run not followed by `"` before bash sees it, so `> C:\\x\\f` as written
  reaches bash as `> C:\x\f` and litters too (measured once: it exited 0 and left `C:zztf.log` in
  the cwd; the `bash-guard.py` hook's `c-drive-redirect` card logs both forms). The Write
  tool or a relative path avoids the question; tell agent and lens prompts "no output redirection
  to absolute paths".
- **git-bash `/tmp` is not the `/tmp` a native Windows binary resolves**: MSYS maps bash
  `/tmp` to `C:/Users/<u>/AppData/Local/Temp`, while a native `python.exe` resolves `/tmp` as
  `C:\tmp`. `curl -o /tmp/page.html` followed by `open('/tmp/page.html')` fails `FileNotFoundError`;
  on a machine where `C:\tmp` exists a native write to `/tmp` silently lands in a different real
  directory. Never hand a bare POSIX absolute path across the boundary: use the session scratchpad
  with an explicit Windows path (`MSYS_NO_PATHCONV=1` prefixed) or a repo-relative path. This is also
  why a `||` fallback over two backup paths never falls through here (the global `CLAUDE.md`'s claims
  section carries that case).
- **git pathspec matching is case-sensitive while the Windows filesystem is not**: derive
  pathspecs for `git rm` / `git add` / `git commit -- <paths>` from `git ls-files`, never from `ls` or
  a shell glob. Diagnose with `git ls-files --error-unmatch <path>` per file and `comm` of the `ls`
  listing against `git ls-files` in both directions (one direction shows equal totals and misleads).
  `git rm` is atomic across its arguments, so one bad path aborts the good ones too, and
  `git status --porcelain` reports nothing wrong. It arises when a file is re-created or copied with
  different casing (an inbox filed by two sessions, a cross-machine copy) or renamed by case only,
  which git ignores on a case-insensitive filesystem unless `core.ignorecase=false`.
