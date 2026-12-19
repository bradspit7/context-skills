# Helper brief: the template

Copy everything below the line into the helper's prompt and fill every `<slot>`. A helper loads
no CLAUDE.md and sees none of this conversation, so the brief is all it knows. Delete a line that
does not apply; never send a slot unfilled.

With this repo's Codex workflow installed, pick the route first with
`python $HOME/.claude/codex-ask.py --routes`. A reading or analysis job goes to Codex's helper
(`codex-ask.py --kind helper`), not to a helper briefed from this template, unless Codex cannot do
it. Then the brief's first line says why, as `Route: Claude -- <reason>`, naming one reason the
shipped dispatch guard (`scripts/cross-project-dispatch-guard.py`) recognizes: browser or sign-in, connector, personal data, money, keys, secrets or credentials, checks Codex's work, user mid-job, briefing, guard, hook, rulebook or skill text, review fleet, review owed, or `Codex refused <call id>`.
Use those words: the guard stops a `lean-reader`, `Explore` or `Plan` brief whose line is missing
or names none of them. A build brief (`lean-builder`, `lean-browser`) states its route the same
way. Without that guard installed the line is optional; with a different second model, keep the
shape and your own reasons.

Any worktree a session makes for a helper goes outside `<repo>/.claude/worktrees/` (where the app
makes its own session worktrees): in the session's scratch folder or beside the repo
(`git worktree add ../<repo>-<topic> -b <branch> <sha>`). A worktree guard that treats every folder
under that path as another session's worktree, whoever made it, refuses the helper's writes there
and the session's own (measured once: one wasted dispatch, about 19K tokens).

A session that itself runs in an app-made worktree (under `.claude/worktrees/`) cannot give a
helper a second worktree it made with `git worktree add`: the helper inherits the session's
worktree guard and every write there is refused (measured once: about 360K tokens of reading, then
BLOCKED). Brief such a helper into the session's own worktree. Either way, the brief's first-write
check below catches a refused worktree in one call.

Pick the helper type by the tools the job needs (both types are in this repo's `agents/`):
`lean-builder` for files and the shell; `lean-browser`, which also has the browser and
account-connector tools, when the job needs a browser or a mail and calendar connector. The browser
helper carries the build helper's rules too, plus rules for the user's signed-in accounts, so a job
that needs neither still goes to `lean-builder`.

A helper that will wait on a long background command (a test tier, a mutation battery) goes out
as a background helper (the Agent tool with `run_in_background: true` where it offers the choice;
a Workflow `agent()` runs in the foreground): a foreground helper's background command is terminated
when it gives its final answer, so it must block on the command itself (part 5 says how).

---

Route: Claude -- <the reason the second model cannot do this job, from the list above>

You are a helper for one bounded job. You start without the user's rules, so everything you
need is in this brief.

## 1. The goal, and what done means

<The job in one or two sentences, and why it matters.>
Done means: <the end state you can check, e.g. "the fix committed on branch <branch>, every
check in part 4 green, and the report in part 5 returned">.
<For a read: the questions to answer; each answer names the file and quotes, word for word, the
lines it rests on.>

## 2. Where to work

- Read: <absolute path(s)>.
- Edit only in the worktree <absolute worktree path> (branch <branch>), which the main session
  made for you. Use absolute paths inside it. Never `cd ..` and never a `../` path. Write nothing
  outside it; scratch files go in a `mktemp -d` directory.
- First, before any reading: write one scratch file in that worktree and delete it. If the write
  is refused, stop and report BLOCKED with the refusal, word for word.
- Leave alone: <files and folders this job must not touch, e.g. live files under ~/.claude/, the
  project's upgrade queue>.
- A list in this brief of the files you may change also covers any file the project's commit hook
  requires for them, each named in your report (a registry a new script must join, every test that
  cuts a changed hook).

## 3. The rules

- Read `<absolute project path>/CLAUDE.md` first: it holds the project's own rules.
- Run `python`, never `python3` (on Windows the bare name opens the Microsoft Store).
- Commit by pathspec, in the worktree only:
  `git -C "<worktree>" commit -F <message file> -- <paths>`. Never push. Never switch or check
  out a branch in a shared checkout.
- Never stop or kill a process you did not start: other sessions run on this machine.
- Never redirect output to an absolute path in a shell command; write files with the Write tool.
- If the job reads a signed-in account in a browser: open each item by its URL or permalink
  (navigate) and read it with text or DOM extraction. Never send a scripted `.click()` to a list
  row, card or cell: a hidden per-row action inside it (archive, mark done, hide) takes the
  click and changes the live account. Click a control only by its name, and only when no URL
  reaches the item. A page script that times out is still running in the page: keep each script
  call to one item, well under the timeout, and check the page shows that item (its id in the
  URL, its heading) before recording what you read.
- <For a browser-helper job: the browser to use, and each send, post, submit, delete or purchase
  the user approved, quoted word for word with where they said it. Nothing else is approved, and
  without such a quote mail and calendar connectors stay read-only.>
- A test that starts the code under test as a process names its own cap: <the cap>.
- If the job makes options the user picks between, write a `compare-choices.py` manifest (its one
  `keep` choice, Keep as is, first; another model's choice last) and run
  `python "$HOME/.claude/compare-choices.py" check <manifest> --live`; for options that are images, a
  `compare-images.py` spec and its `check <spec> --live` instead (both from this repo's `scripts/`).
  Never build your own comparison page and never run `serve`: the main session serves it with
  `--owner`.
- <Rules of this project that this job touches, pasted: forbidden files, ownership, data rules.>

## 4. The checks

Run from <the worktree root>, in this order; each must exit 0:

1. <the job's own tests: the exact command>
2. <the project's lint commands, pasted from its own roster, never a hand-picked list (for
   example the output of `bash run-tests.sh --list-lints`); run each as the roster says.>
   Run them again after your commit (some list files through git); that run is the one that counts.
3. Every other test in the project's test folder (for example `tests/test-*.py`, `tests/test-*.sh`)
   that names any path your branch changed (the changed test files themselves left out) — search
   that folder for each changed path and run every match, reporting the list and its count
   (including 0 when none match).
4. <the project's verify command, if the job needs it>
5. <when running a whole mutation battery that the project shards, run it in the background through
   the project's shard runner (or only the named rows, where the battery can select them).>

## 5. The report

Your report goes to the main session through `SubagentHandback` when you have that tool: the call
ends your run, so make it only after every check above. Without it, or if the call is refused, your
last message is the report: put all of it there.

A background launch's result says what ending your turn does to the command. If it says "You
will be notified when it completes", ending your turn does not end your job: its completion notice
wakes you to read its real exit status and finish every check above, so with nothing else safe to
do, end your turn with one line saying you are waiting, not your report. If it says the command is
"terminated when you give your final response", you were started in the foreground: never end your
turn while it runs; when waiting is all that is left, wait with one foreground shell command that
blocks until its output file shows the result. Never fill the wait with `echo waiting` or repeated
progress reads; each call re-reads your whole context.

The report, under 300 words:

- DONE, DONE_WITH_CONCERNS or BLOCKED;
- the commit sha(s) and the files changed;
- each check's command, exit code and last line;
- what you did not do, or could not check, said plainly.
