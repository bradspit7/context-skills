# reflect-upgrades Step 5: build one per session, early (never at a wrap)

`reflect-upgrades` Step 5 sends a session here before it chooses, starts, checks, lands or parks a build: after its briefing, at a mid-session firing, when a build helper returns, and when a wrap or a departure stops and parks a running build (item 4). A reflection that chooses, starts, checks, lands and parks no build, moves no entry onto the build list and records no build's adoption never needs this file. This text was moved out of `SKILL.md` with its numbering kept, so "Step N" still points into that file, while "item N", "above" and "below" point into this one. The rule that a wrap and a departure never build is kept in `SKILL.md` too.

---

**A wrap never builds, and neither does a departure.** They record their lesson (Step 4) and end with
nothing left running. Measured 2026-09-29 (the user: *"30 MINUTE UPDATE CONTEXT??"*): the wrap itself
finished in 10.5 minutes, but the build it had started in the background kept the session looking busy
for 17 more, and its report promised to apply the build "when it returns", so the user waited for it.
A build started at the wrap is one the user waits for, however it runs.

**A session's build starts early** (one per session), so it lands while the user is still working:
- **At session start:** when the briefing's `UPGRADES` line shows entries in `UPGRADE-QUEUE.md`,
  take its **first** entry and **check it against the rule (Step 3) right before building**. If it fails,
  move it to `UPGRADE-NOTES.md` with the reason and take the next. An empty `UPGRADE-QUEUE.md` with entries
  in `UPGRADE-NEXT.md` moves the top one up, then takes it through the same check. Rows named on the
  `docket high rows not yet weighed` line are weighed first, before the top of `UPGRADE-NEXT.md` moves up,
  and each ends queued or noted with its id in the `Source:` bullet. Commit any move with a
  pathspec before any helper starts. **No candidate means no build.** The builder has no duty to stay busy.
  Start the one that passes right after the briefing, in the background, and go on with the user's
  request. **When that entry carries a `- **Partial:** <patch> at <base>` bullet** (an earlier helper's
  parked work, item 4), the build starts from it, not from scratch:
  `python $HOME/.claude/skills/reflect-upgrades/scripts/park-worktree.py --unpark <patch> --into <worktree dir> --branch build/<topic>`
  creates the helper's worktree at the patch's base with the partial applied (read from its committed
  blob); the helper commits that as its starting point, merges the local HEAD, then builds. Anything the
  partial recorded (a FAILED count, a passing run) is a **lead, not a result**: re-run it.
- **Mid-session:** a nudge or manual firing starts this session's build when none has started yet. File
  order is build order here too: a new lesson on rungs 1-5 is placed by Step 4's order, and the build is
  the first entry that passes Step 3, which is the new lesson only if it was placed first. On a full list,
  a lesson that would land last goes to `UPGRADE-NEXT.md` and is not this session's build.
- **An entry no helper may build:** one with a `- **Needs own session:**` bullet, or whose target item 6
  forbids, is not started by a helper, and "first" means the first entry a helper may build. The briefing
  names it and offers it as its own user-started session (a session whose whole task it is), or it moves
  to the project's docket so it stops using a list slot.
- **Room on the list:** when `UPGRADE-QUEUE.md` holds fewer than about 10, move the top of `UPGRADE-NEXT.md`
  up. A docket row comes on only if it passes the rule (central: from `## Open — pick up here` in
  `roadmap.md`), its `- **Source:**` naming the row id; the row stays in the docket until the build that
  lands it closes it. Rows named on the `docket high rows not yet weighed` line are weighed first, before the top
  of `UPGRADE-NEXT.md` moves up, and each ends queued or noted with its id in the `Source:` bullet.
- **A small correction may not need a helper at all:** a misleading line can be fixed in passing, with no
  helper and no review.

1. **Look again before building** — if the build edits a hook or script, query the capability index
   for other copies of it. Shared logic lives once; project differences live in per-project config;
   a fix to a shared tool goes to its shared owner.
2. **Write the spec on the main thread:** the incident command and output, the target file, the RED
   condition (Step 3's five fields). **The lesson must be in `UPGRADE-QUEUE.md` before the helper
   starts** — a queued item already is; write a new lesson's entry now, at its place in the order, and on
   a full list move the last entry down to `UPGRADE-NEXT.md`: the entry moved down is never the one being
   built. The queue entry is what carries the lesson if the build never lands.
3. **Hand it to a fresh small-context helper in the background** that builds the check, or has Codex
   build it, in its own worktree **outside the project root**. **A build Codex can do goes to Codex
   first:** a queue item or fix-forward with a clear "done" line, in any project: a script, a guard card,
   a test, a mutation battery, a website tool, a doc that states facts. It stays Claude-written when it is
   the rulebook, memory or skill instruction text, touches money, keys, sign-ins or sensitive personal
   data, or needs a browser, the user's sign-ins or a question to the user mid-build. The worktree is made
   by hand from the local HEAD (a session that itself runs in an app-made worktree builds in that worktree
   instead: its helper inherits the session's worktree guard, so every write in a second worktree the
   session made is refused; measured once: about 360K tokens and nothing built):
   `git worktree add ../<repo>-<topic> -b build/<topic> <local HEAD sha>` (`-b codex/<topic>` marks a
   Codex build by name, but any branch serves: the implement call's record names it), then the Agent tool with
   `run_in_background: true` and `subagent_type: lean-builder` (this repo's `agents/`; general-purpose
   where that type is not installed), an agent type that has a shell and **no isolation flag**. It loads
   no `CLAUDE.md`, so the brief carries the project's rules (item 6's forbidden files included) and names
   the suites to run: the build's own and the project's cross-cutting lints, which scan every test file
   (5 builds on it, 2026-11-07, each about 110K tokens lighter at the start than general-purpose). Start
   the brief from `~/.claude/skills/orchestrate/helper-brief.md`; this item adds the build-specific lines.
   Where the project's runner prints its lint roster, the brief pastes that output, never a hand list
   (for example `bash run-tests.sh --list-lints`; three hand lists each left one out). It is told to work
   only in that worktree's absolute path, **never to use `cd ..` or a `../` path, and to put scratch
   files in a `mktemp -d` dir** (2 of 3 helpers told only "write nothing outside it" still wrote a
   scratch file one level up, into a parent no `git status` sees), and **never to edit `UPGRADE-QUEUE.md`:
   the landing removes the entry**. Never name your branch's own commit shas in a committed file (the landing
   commits the branch's bytes, not its commits, so those shas dangle). A battery or selftest it writes that copies the tree and runs git
   **copies no `.git`, file or directory, and runs its git through the shared module**
   `~/.claude/git_child_env.py`, which removes the variables `git rev-parse --local-env-vars` lists from
   the environment (a git hook in a linked worktree exports `GIT_DIR` and `GIT_INDEX_FILE`, and a child
   that inherits them re-initialises or stages into the real repository). It returns the diff
   plus RED and GREEN evidence. **A Codex build is written first and checked after, so no
   helper waits while Codex works** (measured: three builds in one day woke the main session 15 times
   and were each proved twice):
   - **The session writes one brief, for Codex:** the queue entry, the files it may change, the
     behaviour wanted, the RED and GREEN evidence and mutation rows, the test command and what done
     means. It runs
     `python $HOME/.claude/codex-ask.py --kind implement --risk <routine|high> --task-id <queue slug> --cwd <worktree> --prompt-file <brief>`
     in the background (read-only, so Codex returns a patch; a build that names no risk is high;
     `--rules` says when one may start) and goes on with the user's work.
     The brief also carries the project's house checks, so the build passes them the first time (three
     Codex builds, 2026-12-09 to 2026-12-13, each went back once for one its brief never named). Its
     "done" line carries the project's lint list as the project's runner prints it, never a hand list
     (for example the output of `bash run-tests.sh --list-lints`). A closed list of files
     for a build that adds a file ends "plus any file the project's commit hook requires for these, each
     named in your report" (a registry a new script must join, every test that cuts a changed hook), or
     the session learns those files first, by staging empty stand-ins in a scratch clone and running the
     hook, and lists them. Codex runs read-only and cannot stage a change, so the brief asks it to name
     every registry or companion file it believes the hook requires, and the checker runs the project's
     real commit hook, or its gate runner, on the staged result before the build counts as done.
   - **When it returns, one fresh `lean-builder` checks it,** briefed from `codex-check-brief.md`
     beside this file. `applies=false` on the `CODEX-ASK` line is no usable build, so no checker goes
     out. The checker reads the whole patch before anything in it runs, proves that the test fails on
     the base for the reason the brief names (not an import error or a missing option) and passes on
     the build, runs the mutation rows and suites on the committed branch, judges the code, and writes
     the `--build-review` file. Codex's own test runs are never the proof. A docs-only build has no test
     to fail: the checker checks each changed claim against its source instead.
   - **The session reads the checker's report, not the diff,** against what the user asked for: the
     risk is named right, every stage ran, nothing changed outside the files named, and the tree is
     the branch tip's. It opens the diff on a doubt, an exception or a repair, and never repeats the
     proof.
   - **On a failed proof the checker looks first** and says what is wrong: the build, the test, the
     old-code proof, the machine, or a failure that was there before. Only a wrong build goes back to
     Codex, once: the checker commits a checkpoint and hands back what Codex should hear, the session
     runs the retry (the same `--task-id`) and sends the same checker back to it. The failing-first
     proof stays on the original base. After that the checker repairs the build or it is dropped. **A
     repair makes the checker its author,** so the session reads that repair's diff before the landing.

   **A mutation proof is delivered as a committed harness** in the project's
   own harness home (the brief names the folder and a model file) or inside the build's own test file,
   never a scratch run, and the brief's list of files it may change includes that harness (two builds
   in one project proved their guards from a scratch copy and deleted it; each cost a second build). (Not the
   Agent tool's `isolation` option: it creates `<project root>/.claude/worktrees/agent-<id>/`, inside
   the tree, and, unless the `worktree.baseRef` setting is `head`, cuts it from origin's default
   branch rather than the local HEAD. Measured once, 2026-10-05: while one existed, every `rglob` test
   in the main checkout saw each source file twice.)
   The session's own context is too large to build in.
4. **Never wait for it.** Go on with the user's work. (Measured: most builds take 4 to 18 minutes,
   but one whose acceptance includes a serial mutation battery can take far longer -- one battery alone
   ran about 100 minutes -- so time its first rows before giving an ETA.) When the helper returns
   **outside closing mode**, **land it on the main thread with one command**, then run the propagation
   a wrap would run for those files (for a skill, `update-context`'s Step 7 probe):
   `python $HOME/.claude/skills/reflect-upgrades/scripts/land-build.py <worktree> --item "<queue title>" --subject "<subject>" --upgrade "<one plain sentence>" --verify "<the project's quick verify loop>"`
   (for example `--verify "bash run-tests.sh --quick"`, whatever the project's own quick test command
   is), and with `--pre-verify "<the project's lint command>"`, which runs it in the build worktree on the
   committed branch and refuses the landing if it fails (for example
   `--pre-verify "bash run-tests.sh --lints"`). On Windows it runs through Git for Windows' bash exactly
   as written (a chain like `first-command && second-command` works), so write paths with forward slashes; with no Git bash it
   falls back to cmd.exe and refuses a `'` or `&&`. `--item` takes the title after
   `## YYYY-MM-DD · ` or that whole heading, `YYYY-MM-DD · <title>`; a landing with no queue entry (a
   fix-forward of a landed build, a design build) passes `--no-item "<why>"` instead: no queue edit and
   no `Upgrade:` trailer, every other check kept. When the entry's `- **Source:**` names a docket row
   id, add `--source done`, `--source remaining "<what is left>"` or `--source adoption "<what must be
   seen>"`: the landing closes or marks that row in the same commit (a `Source-Row:` trailer), and is
   refused without it. When several builds land in one sitting, land each with `--batch <name>` and a
   targeted `--verify` (its own suites plus the lints), then run the full tier once after the last:
   `--close-batch <name> --verify "<full tier>"` (`--batches` lists what is still owed; the close
   runs the tier in a worktree of its own, detached at the HEAD it reads first, beside the main checkout,
   and removes it after, so a commit to main while the tier runs does not void it; it refuses only when
   that worktree's HEAD moves or tracked files in it are left changed). **Outside a batch, pass the project's quick verify loop, not
   only the build's own test:** cross-cutting lints scan every test file, so a new test can turn a
   DIFFERENT suite red while its own stays green. The script brings the branch's paths over and removes
   the queue entry (and a Partial's `.patch` and `.base`) in one commit with the trailer and a pathspec,
   so a sibling session's staged work stays out. It refuses, changing nothing, a dirty worktree, a path
   main also changed since the branch's base, a main checkout dirty in a path it touches, or a title
   that is not exactly one queue heading. If your setup has the memory-headroom module
   (`~/.claude/machine_load.py`; its contract is in land-build.py's docstring), before it starts a test
   tier it prints the machine's memory headroom and refuses under its floor (exit 75: finish or archive
   an idle session, then land again, or pass `--wait-for-room <minutes>` to wait for room); without one
   it prints that the headroom could not be read and goes on.
   It warns, never refuses, about anything in the worktree's parent newer than the worktree. It byte-checks the COMMITTED tree (a check before `git add`
   reads an untracked new file as deleted and fails on identical bytes), and only then removes the
   worktree, before the gating verify run: `git worktree unlock <path>` first if the harness locked it,
   then `git worktree remove <path>` and `git branch -d build/<topic>` (as `-D`, since main gets the
   branch's bytes, not its commits; the byte check is what licenses it). A harness
   worktree left under `.claude/worktrees/` is a second copy of every file the main checkout's tests
   scan. A worktree it cannot remove (a shell or a test run still inside it) is a `LEFTOVER:` line with
   its cleanup command, and the verify still runs, unless that folder is inside the main checkout (exit
   72). It exits with the verify's code; `--dry-run` prints the plan and changes nothing.
   **It also gets a Claude-written build a Codex review** (when `~/.claude/codex-ask.py` is installed;
   without it, one line says the landing has no review): before the commit it starts `codex-ask.py --kind review` on
   the branch's diff in the background (waiting out another session's Codex call that holds the lock), and
   after the verify prints `CODEX REVIEW RETURNED <call-id> answer=<path>` with the range it reviewed.
   Returned is not adjudicated: check each point against the landed files, fix forward what holds and is
   worth fixing now (a point not fixed on the spot goes through Step 3 like any lesson, and a true one may
   earn only a note), tell
   the user one line per disagreement, then record `codex-ask.py --outcome <call-id> changed|nothing-new`.
   In closing mode that line, like any late event, is recorded only: its call id and answer path.
   A refusal is one line and never blocks the landing. **A risky change is held to more** (money, keys, sign-ins,
   database or state files, a declared contract, an unaudited write path): it needs your own review and
   `codex-ask.py --kind review-deep`, run before the landing (then pass `--no-codex-review`), unless it ships
   its own tests, mutation checks and a seeded positive, where this review and your own are enough. When Codex
   refuses, one fresh Claude reviewer told to refute reads it, the user hears that Codex has not seen it, and
   the user decides before a write-path change goes live. A review that started and gave no usable answer
   owes one Claude reviewer instead: land-build prints `CLAUDE REVIEW OWED` with what to start, keeps the
   debt in a ledger until it is recorded (`land-build.py --claude-review <entry> changed|nothing-new`),
   and `--reviews-owed` lists what is still owed. Pass `--no-codex-review` only for a trivial or mechanical diff, a diff
   Codex already reviewed this session, or content the project's rules keep out of an external prompt.
   **A Codex-written build is checked by Claude before it lands, by its risk, never by Codex**
   (`codex-ask.py --routes` prints the table). A **routine**, reversible build with good tests gets one
   pass by a Claude session other than the one that drove the build (item 3's checker, when the main
   session ran Codex): it reads the diff, proves the test fails on the base and passes on the build, and
   runs the suites, and that one
   pass is both proof and review. A **high**-risk build (stateful writes, filing or matching decisions,
   money, sign-ins, attribution, shared budgets or guards, anything destructive, and every build that
   named no `--risk`) also gets a fresh Claude reviewer with no part in the build, challenging the
   behaviour and the tests themselves (a green test written by the same author can encode the same
   mistake). Findings are fixed and the checks re-run on the final tree. The check goes in a file
   outside the worktree whose first line is `TREE <sha>`, the branch tip's tree
   (`git rev-parse <branch tip>^{tree}`), and which holds the lines `REVIEWER-SESSION: <id>` and
   `BUILD-SESSION: <id>` (they must differ: no session certifies its own build), `BRIEF: <the brief>`,
   `CHECKS: <what was run>` and `VERDICT: PASS`; the landing adds `--build-review <file>`. A fix after the review changes the tree, so it needs a new review. For a
   `codex/` branch, or one an implement call's record names, land-build.py refuses a missing, failing or
   stale review and starts no Codex review. Once it lands or is dropped, record
   `codex-ask.py --outcome <call-id> landed-clean|landed-retry|landed-repaired|dropped`, with `--note`
   saying what Claude repaired and how serious for `landed-repaired`. Add `--claude-minutes N` and
   `--claude-tokens N` (the helper's own figures, where known): the command then prints a
   `CODEX BUILD SUMMARY` block, and **the message telling the user that a Codex build finished
   carries it** (model, effort, time, cost, result), titled in plain words.
   Before the landing, `--receipt --task-id <task>` prints it.
   The trailer is the record (the ledger derives *built* from it, in the repo where it landed), so a
   delivered upgrade gets exactly one, on the commit that delivers it, and a test-only, review-fix or
   fix-up commit gets none. If the session ends first, the entry stays queued and the next session's
   start checks it and builds it. **In closing mode** (from a wrap or departure request on: `update-context`'s
   *Closing mode*, where the session finishes the wrap and starts no new work), **a returned helper is
   recorded only, never landed, and a wrap stops and parks a running
   build, as a departure does.** Its partial diff is parked, never left in a worktree no step names
   (stopped unreported, it sits there untracked and machine-local; measured once, a restart stranded a
   9-file diff that was saved by hand): stop the helper and confirm the stop (its task notification
   reads stopped or killed); classify the worktree's ignored files
   (`git -C <worktree> ls-files --others --ignored --exclude-standard`; the patch leaves them out, so
   copy a valuable one out or name it in the handoff); then park it
   (`park-worktree.py <worktree> --item "<queue title>"`, update-context Step 5, device-handoff Step 1).
   A returned helper's worktree is parked the same way. Parking commits the patch, its base sha and the
   entry's `- **Partial:** <patch> at <base>` bullet, then removes the worktree; when the stop cannot be
   confirmed or an ignored file is unresolved, `--snapshot` commits the same and keeps the worktree,
   and the report names what is unresolved. It refuses a worktree holding a mutation battery's
   sentinel, an emptied one, or one with nothing to park.
   **A Codex build still writing is never stopped:** its worktree stays. One whose patch is back but
   unchecked is applied, unrun, and parked as above. Either way the entry gets a
   `- **Codex call:** <id> on <machine>, risk <routine|high>, worktree <path>, base <sha>` bullet (its
   brief and patch are in `~/.claude/run/codex/calls/<id>/`), and it is picked up on a branch named
   `codex/<topic>`, never `build/<topic>`: the call's record names the old branch, so only the name
   tells the landing that Codex wrote it and Claude must check it.
   **Park only a worktree this session's helper used;** the briefing's and wrap's `WORKTREES` lines
   name every other one, and those are reported, never parked. When the build lands, its commit
   removes the queue entry **and** the partial's `.patch` and `.base` files (`land-build.py` does both).
5. **Too big for one session** → record it by Step 4's rules and take the next entry.
6. **Projects with live external writes or regulated personal data:** the build may only add tests that
   import no write client, and must not touch the project's sensitive-data/secret guard, its git hooks,
   its harness settings, its config/override files or its live runners (the project's own `CLAUDE.md`
   names them). The RED proof uses an in-memory mutant or a synthetic fixture with the live gate forced
   off. The full suite must be green and the project's own reviewer must pass before the commit.
7. **Central lessons** are built by a central session, in list order and early as above, on a branch in a
   central worktree; `main` is fast-forwarded only when the shared checkout is clean and no other
   central session is live.

**Done means adopted, not built.** An upgrade moves **filed → built → adopted → confirmed**. *Built*:
the artifact exists with a RED/GREEN proof. *Adopted*: the project reaches it through its normal work
path — a hook, the runner, a lifecycle step — and it has run that way at least once. *Confirmed*: a later
session recorded it catching, removing or preventing something, as `--event confirmed` (Step 6); the
defect coming back after it shipped is the opposite record, `--event recurrence`. **The user-facing
test:** start from an ordinary request; if anyone has to name the upgrade or remember its command for
the benefit to appear, it is not adopted. The wrap records adoption in the handoff, not just the build.
