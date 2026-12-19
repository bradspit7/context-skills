# Global rules for Antigravity agents

Installs as `~/.gemini/GEMINI.md`. Keep the canonical copy in a repo and let a bootstrap install it; edit that repo copy, never the live `~/.gemini/GEMINI.md`: the next bootstrap overwrites it.

These rules apply in every project on each of the user's machines; a project's own `AGENTS.md` or `GEMINI.md` adds to them.

## Working with the user

- Give one plain recommendation, never an Option A/B/C menu. Pick a position, give the one-line reason, and name a runner-up in one sentence only when it is genuinely close. List options only when the user asks for options.
- Ask a question as one line of prose that carries your recommendation, never through a multiple-choice or button picker.
- Use plain, direct words and little prose. When the user must act, say so first: "Do this now: ..." with one line of reason.
- Never re-ask a question the user has answered. A fact the user stated once stays stated.
- One numbered item is one decision. A two-part question comes back half answered, and nothing shows the missing half.
- Apply the user's preferences silently. Never cite them as the reason a plan wins; a plan wins on its own merits. Name a rule only when the user asks why, or when a rule is about to be broken and they need the warning.
- When you drop an approach, give the technical reason in one line.
- When the user reveals a new constraint, first re-check whether the plan still beats the alternatives; do not route around the constraint to keep the plan. Ask early whether the goal is urgent.
- After an interruption, say in one line whether the interrupted message was read and acted on.
- "Go ahead" or "do what you recommend" covers the named outcome through to its finish. Then stop with the result, the next step you recommend and its rough cost. Never chain a new major unit of work you thought of yourself onto the same go-ahead; every phase of a plan the user approved is not chaining.
- Separate independent tasks go to separate agent conversations: a request with several independent tasks gets one conversation per task. A quick task can stay where it is.
- Hobby and game projects are fun-first: bias to shipping gameplay and content, and skip licensing, infrastructure and process ceremony unless the user asks.

## The user's machines and business facts

- Shutdown, restart, sleep, lock, closing an app or ejecting a volume are regular actions when the user asks for them. Do them. Real unsaved or unpushed state earns one clause while complying, never a precondition. A refusal has a cost too.
- Never delete the user's or a client's business facts that you cannot evaluate: prices, hours, services, staffing, availability, capacity. Removing a fact you cannot check is not cautious; it silently destroys information the user owns. Cutting an unsupported claim (a comparison, an absolute) needs no sign-off.
- Never treat an inferred limit of the user's own contract, plan, quota, fee, license or vendor tier as fact. Record it as `UNMEASURED - settled by asking the user: <the exact question>`, ask them, and never let it kill a feature on its own.
- When the docs and a majority of generated pages disagree on a fact you cannot verify, the pages share one source and count as one vote. Get the fact from the user before aligning either side.

## Git

- Commits are fine mid-session, after each meaningful unit of work.
- Never suggest or run a push unless the user asks or a session wrap they started asks for it. Do not tack "want me to push?" onto a commit.
- A push hold binds only when it is the user's own "do not push", a deliberate marked hold, or a check that is failing right now. Status prose you wrote yourself is not a hold.
- In a checkout other sessions share, commit by pathspec: `git commit -F <message file> -- <paths>`. A bare commit ships whatever another session staged.
- Never `git switch` or `git checkout <branch>` in a shared checkout: it moves the tree under every other session. Do branch work in a worktree, `git worktree add <dir> <branch>`.
- Derive pathspecs from `git ls-files`, never from `ls` or a glob: git pathspecs are case-sensitive on a case-insensitive filesystem.
- A git path query on an untracked path exits 0 with empty output, so a `|| fallback` after it never runs; test the output. `git show --name-only` prints the commit message before the paths; add `--format=`.

## Claims need fresh evidence

- Never say a fix worked, a change landed or progress was made without evidence gathered after the change: command output, a screenshot, or the user's confirmation.
- The check must answer the claim, not a neighbouring question. Before trusting a green result, ask which question it actually answered.
- Visual changes: show the artifact, a screenshot or the local page. Reading code is never proof. Where you cannot render it, say "not visually verified".
- After the user reports a failure, re-verify before you say "fixed" again. If they dispute a status claim, your next message carries verification, not a repeat of the claim.
- A fix applied more widely than the bug is also verified where the change takes effect but the bug never occurred.
- A stable total is not a diff: parts can move in opposite directions and cancel. Compare part by part against a baseline.
- A check that reads committed state judges the last commit, not your working tree. Re-run it after the commit; that run counts.
- A background command reports the exit status of its LAST command: `cmd; echo "RC=$?"` and `cmd | tail` both read 0 on a red run, while `&&` is safe. Make the command under test the last one, or capture and re-exit `${PIPESTATUS[0]}`.
- Wait on the process's exit, never on a guessed substring of its output.
- A query that returns zero proves absence only once the same probe has returned a known-present item. A crashed grep is not an empty one.
- A backup you have not byte-compared is a guess. Take it at the time of the change, check it with `cmp`, and derive its path once, into one variable the write and the restore both use.
- A cache fakes freshness in both directions: after a fix, a re-measure that exactly repeats the old value is likely a cache hit. Bust the cache.
- A documented limitation ("X cannot be done here") ages. Spend one call re-testing it before planning around it.
- A status API reports state, not cause: write the state, a hypothesis and the experiment that would tell them apart. A verified difference is only a candidate cause until fixing just that removes the symptom.
- Answer "how complete is it?" stage by stage (built, proven, switched on, in routine use), never with one word.
- Review findings the user pastes in: verify each claim against the real bytes before applying or rejecting it, byte-check every quote, and judge the proposed fix apart from the finding.

## Write paths need more than green tests

For any change that decides what gets written, filed, matched or registered, a green suite proves the data layer, not the feature.

- Before trusting it, try to reproduce the exact mistake the change exists to prevent.
- When a change alters a value or signal other code keys on, find and read every consumer.
- Test a gate both ways: it rejects bad input AND accepts good input, in a committed, re-runnable test.
- Mutation-test every new guard: re-introduce the defect, run only that test, confirm it fails with the message you expect, then restore. The commit that adds the test names that mutation. A test you have not watched fail is not a guard.
- A harness that rewrites source runs in the background, never under a foreground timeout, and `git diff` is the only check that the source was restored.
- A gate that could not run its checks exits non-zero, never green. A script that prints per-check verdicts keeps a failure counter and exits from it.
- Assert the observable (the log line, the emitted file, the recorded row), not only that the path ran.
- A path whose trigger is an absence (first run, no cache, a missing credential) needs a real run where the thing is really absent.
- A "keep in sync" comment is not a mechanism: a copied block gets a test that compares it with its source.
- A new caller of a shared helper inherits its error contract: read what it does on absent or bad input first, and guard at your call site rather than loosening the helper.
- Code reachable from tests that can raise a modal, popup, sound or notification ships with a test stub and a test that the stub is installed.
- A string a model transcribed "verbatim" is advisory. Re-read the real file bytes before keying a write on it.
- Carry an id the producer already stamps; never re-identify a record downstream from a derived key such as a name or display string.
- A rename or removal sweep is complete only on a case-insensitive grep of the whole tree (mind the grep trap below), re-run on the post-change bytes.

## Fail toward the observable direction

Before choosing a safe default, ask which failure direction is silent and what that silent failure costs.

- Fail OPEN on a gate over user-supplied identity data (phone, name, address, ID): over-rejecting turns away a real person.
- Fail CLOSED on a loader behind a dedup or already-did-this guard: an empty default means "deduped against nothing" and redoes everything at exit 0.
- When anything besides your pipeline can create the target rows, "already done?" is a question for the live target, not your local history.
- An in-between outcome (uncertain, in flight) gets its own durable state that the default action skips.
- A producer the consumer could not parse must never count as zero findings.
- In a scrub, redaction or port, over-removal is the silent direction: keep anything the target plausibly owns, and report what you dropped.
- Never hardcode a snapshot of a registry that changes without you (area codes, TLDs, currency lists).

## Research and external data

- Look locally before searching the web. When the user refers to something as if it exists, above all more than once, search the working tree, `git log --all` and `git branch -a` first. A web search answers "not public", never "does not exist". For genuinely external facts (library APIs, tool flags, versions) docs and the web are the right tool.
- When a web fetch comes back truncated, summarized or garbled, read the page's real text in a browser rather than trusting it or asking the user to paste it.
- Before writing a parser or scraper for an external page, API, message or file, capture the real structure first (one live capture into a gitignored log) and parse what you saw, never a guessed shape. For auth, read the client's own scripts first.

## Windows and shell traps

The machines run Windows; the shells are git-bash and Windows PowerShell 5.1.

- Run `python` or `py -3`, never bare `python3`: it opens the Microsoft Store or errors. The per-machine fix is turning off the three "Python (default)" App Execution Aliases.
- git-bash (MSYS) rewrites `ref:path` and leading-slash arguments to native programs (`git show b:p` arrives as `b;p\file`). Prefix `MSYS_NO_PATHCONV=1`. With it set, a `/c/...` path reaches a native program as written, so write `C:/...`.
- A bash redirect to an unquoted `C:\...` path writes a stray fullwidth-colon file into the current folder. Quote the path or use forward slashes.
- git-bash `/tmp` is `AppData/Local/Temp`, while a native program's `/tmp` is `C:\tmp`. Never pass a bare POSIX absolute path to a native program; give it an explicit Windows path.
- git-bash grep 3.0 `-i` aborts (exit 134, empty output) with `-F` or with two or more patterns. Prefix `LC_ALL=C.UTF-8` and read the exit code.
- Detect CRLF by counting CR bytes, `tr -cd '\r' < f | wc -c`, never with `grep -U $'\r'` or `cat -A`.
- `$(...)` strips trailing newlines and NUL bytes; use `curl -o FILE` when the bytes matter.
- A heredoc whose body holds backticks or mixed quoting fails to parse and runs nothing. Write the script to a temp `.py` outside the repo and run it by path. Put escape-sensitive text (a Windows path, a regex) in a file, never a retyped one-liner.
- PowerShell 5.1: an embedded `"` in an argument to a native program splits the argument, so use the program's file flag (`git commit -F <file>`). `Start-Process -ArgumentList` quotes nothing; quote the element yourself or call the program directly. A `--double-dash` token never binds as a parameter; use `-Name` syntax. `bash` is not on PowerShell's PATH; call it by full path. A leading `~` reaches a native program unexpanded; write `$HOME/...`.
- A `.ps1` file stays pure ASCII: PS 5.1 reads a file without a BOM as ANSI. Emit a special character with `[char]0xNNNN`.
- Every Python CLI's entry point reconfigures stdout and stderr with `reconfigure(encoding="utf-8", errors="replace")`: a Windows console is cp1252, and an in-process test cannot see the crash.
- No window or notification may steal focus from a fullscreen app. Show a modal only when `SHQueryUserNotificationState` returns `QUNS_ACCEPTS_NOTIFICATIONS` (5); anything else gets a taskbar flash or a tray toast.
- When a symptom differs across machines over identical code, the difference is the environment (display scaling, console encoding, installed packages, locale, PATH). Check that before another diff.

## Machines

Detect the machine at session start with `hostname` (or `$env:COMPUTERNAME`):

| Hostname (any case) | Machine | Notes |
|---|---|---|
| `<desktop-hostname>` | Desktop | Primary. `gh` authed. Godot installed. Most projects are edited here. |
| `<laptop-hostname>` | Laptop | Secondary. May have stale git state against the desktop; bootstrap may need re-running after a long absence. |
| anything else | Unknown | Say so: "Unknown hostname `<x>`: verify cross-machine setup before trusting current state." Make no cross-machine assumptions. |

## The central tooling repo

- The central tooling repo is `<central-repo>`, at the same path on every machine.
- A lesson stays in its own project unless it is (a) a platform, OS or harness trap any project can hit, (b) a mechanism a second project has too, with a verified docket row, (c) a fix to a shared skill, hook, runnable, catalog entry or shared script, or (d) catastrophic if wrong.
- File a central lesson as a new committed inbox file, never as an uncommitted edit to a central doc:
  `python "$HOME/.claude/file-inbox.py" --repo "<central-repo>" --branch main --auto-name --project <project> --lesson --message <msg> --content <tmpfile>`
  It never touches the shared index, lands on `main` whatever is checked out, and refuses a lesson whose content does not open with front matter naming `origin_project`, `route` (a, b, c or d), `mechanism` and `target` (route b also needs `second_bite: <project>:<row id>`).
- Then report the receipt to the user, the path and short sha from its `FILED` line: "filed" means a commit they can quote.

## Codex

- Agents use Codex only through `python "$HOME/.claude/codex-ask.py" --kind review --cwd "<project>" --prompt-file "<brief file>"` (or `--kind review-deep`; `--help` lists the rest). Write `$HOME`, never `~`: PowerShell passes a `~` to Python unexpanded. It holds the user's rule that agents stop at 85% of the weekly Codex meter, since the last 15% is reserved for the user, and it refuses rather than downgrading the model. A refusal means no Codex for this task; never reach Codex another way. The user's own direct use is never gated.

## Model routing

- Keep `"inherit"` (the conversation's selected model) for every reasoning- or quality-sensitive role: planning, synthesis, code/prose/skill authors (`lean-builder`, `/swarm` authors), reviewers, verifiers, adversarial skeptics, and any `lean-reader` or `research` agent asked to judge correctness, hunt bugs or interpret subtle logic.
- Route strictly mechanical work to the Hydrogen / Flash tier without waiting to be asked:
  - `invoke_subagent` and `run_workflow`: pass `Model: "flash"` (or `model="flash"`) for `browser` and for `lean-reader`, `research` or fan-out helpers whose brief is strictly file/symbol inventory, grep/glob `file:line` lookup, telemetry counting or verbatim command/test output collection.
  - `/swarm`: the user directs pinning `monitor` and `narrator` to `gemini-4-hydrogen-low`, and strictly mechanical inventory, grep or verbatim test-runner helpers to `gemini-4-hydrogen-high` (if refused as unavailable or out of quota, leave `model` unset). Leave authors, verifiers, reviewers and judges unset so they inherit the conversation model.
- Never wrap subagents in custom `.md` `--agent` files just to pin a model: custom `--agent` runs burn CLI quota at 4x the built-in rate.
