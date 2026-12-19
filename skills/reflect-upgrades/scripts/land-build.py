#!/usr/bin/env python
"""land-build.py -- land a build helper's branch on the main checkout in one command, byte-checked.

A build helper (reflect-upgrades Step 5) returns a branch in its own linked worktree. Landing it by hand
is seven steps every session retyped, and prose fixed one hole at a time. Measured: the build's own test
was the only one run, so an estate lint its new test tripped stayed red; and the pre-commit byte check
`git diff --quiet <branch> -- <paths>` exits 1 on IDENTICAL bytes while the new files are not yet added
(git reads an untracked path as deleted). This does the whole step and checks against the COMMIT.

  python land-build.py <worktree> (--item "<queue title>" | --no-item "<why there is no queue entry>")
                       --subject "<commit subject>" [--upgrade "<one plain sentence>"]
                       (--verify "<command>" | --no-verify) [--pre-verify "<lint command>"]
                       [--body-file F] [--trailer "Key: value" ...] [--queue FILE] [--repo <checkout>]
                       [--no-codex-review | --codex-wait-min N] [--wait-for-room MINUTES] [--dry-run]
                       [--batch NAME] [--source done | remaining "<what is left>" | adoption "<what must be seen>"]
                       [--build-review FILE]      (a Codex-written build only: CODEX-WRITTEN BUILDS below)
  python land-build.py --codex-result <review folder>      (a review that outlived its landing: its verdict)
  python land-build.py --claude-review <ledger entry> OUTCOME [--repo <checkout>] [--note "..."]
                                                           (OUTCOME: changed or nothing-new; the owed review, recorded)
  python land-build.py --reviews-owed [--repo <checkout>]  (the Claude reviews this repo's landings still owe)
  python land-build.py --close-batch NAME --verify "<the project's full quick tier>" [--repo <checkout>]
  python land-build.py --batches [--repo <checkout>]       (the open batches, each owing its full tier)

--item takes the entry's title (the text after `## YYYY-MM-DD · `) or that whole heading as written,
`YYYY-MM-DD · <title>`; either must match exactly ONE heading, and --upgrade is required with it. --no-item lands
a branch that has no queue entry (a fix-forward of a landed build, a design build): no queue edit, no `Upgrade:`
trailer (--upgrade is refused with it), and every other check below kept; its one-line reason is printed.

Run it from the main checkout (or name it with --repo). In order:
  1. resolves the worktree's branch and its main checkout (the first entry of `git worktree list`), and
     REFUSES, changing nothing, when: this does not run in that main checkout; the worktree is not a
     registered linked worktree with a branch, or holds uncommitted or untracked files (removing it would
     lose them); the branch holds nothing main's HEAD lacks; a path the branch changed (against the
     merge-base with HEAD) was also changed on main since that merge-base (overlap: the paths are named);
     the main checkout has uncommitted or untracked changes in any path the landing touches; with --item,
     the queue file does not hold exactly ONE heading `## YYYY-MM-DD · <item>` (an exact title or whole
     heading, not a substring); or the branch edits the queue or the entry's partial files itself. The one
     queue edit a branch may carry is the landing's own: the --item entry deleted exactly as cutting it from
     the queue at the branch's base would (and the Partial files that entry names, deleted); that edit is
     left to the landing, which cuts the entry from main's current queue once (a helper did this "as earlier
     builds did", measured 2026-11-01). With --no-item any queue edit on the branch refuses. So does a
     --verify command its shell would not run as written (item 7). A main that
     moved on OTHER files is fine; a sibling session's staged work in other paths stays staged and out of
     the commit;
  2. brings the branch's added, modified and deleted paths over from the branch's COMMITTED tree
     (`git restore --source=<tip> --staged --worktree`, `git rm` for deletions; renames are a deletion
     plus an addition);
  3. removes the queue entry byte-level (line endings untouched) and stages it; when it carries a
     `- **Partial:** <patch> at <base>` bullet (park-worktree.py), removes that patch and its .base too;
  4. commits a TEMPORARY index (GIT_INDEX_FILE): main's HEAD as step 1 read it, plus each landed path exactly as
     the tip's tree holds it, mode included, minus the deleted and Partial paths, plus the staged queue; never the
     real index, so a sibling's staged work stays out, and never a pathspec commit, which re-reads the working tree
     and under core.filemode=false (Windows) lands a branch's 100755 file as 100644 (measured 2026-10-30).
     The commit is made with plumbing bound to that one HEAD: `git commit-tree -p <it>`, then `git update-ref HEAD
     <new> <it>`, a compare-and-swap. A main another session moved since step 1 is refused (exit 70) with nothing
     landed; run it again, and step 1 checks the branch against the new main. (`git commit` took HEAD as the parent
     when IT started, so a sibling's commit after the snapshot got a landing commit holding the snapshot's tree, which
     undid the sibling's change: Codex 2026-11-02.) What `git commit` gave is kept, in its order: the pre-commit hook
     on the temporary index (the tree is written after it, so a hook's own `git add` is committed), the session
     stamp's --trailer, prepare-commit-msg (`<file> message`) and commit-msg on the message file, -F's whitespace
     cleanup, author and committer from the usual config, signing when commit.gpgsign is true, the reflog entry
     `commit: <subject>`, then post-commit (its exit code ignored, as git does). Hooks run through `git hook run`
     (git 2.36 or later). What differs: the hooks get a temp message file, not .git/COMMIT_EDITMSG (which a
     sibling's commit would share); commit.cleanup is not read (always -F's default, whitespace); a message a hook
     empties is not refused; an in-progress merge's MERGE_HEAD is never made a parent; no auto-maintenance runs.
     The message: the subject, the optional body, a blank line, `Upgrade: <sentence>` (none with --no-item),
     then each --trailer line. Commands that fire hooks (hook run, update-ref, branch) run without
     --literal-pathspecs, which git would export to the hooks as GIT_LITERAL_PATHSPECS=1 (a hook's `git ls-files
     "*.py"` then matched nothing: measured 2026-10-28, 2026-11-01); a pathspec they take is `:(literal)`-prefixed
     instead. A commit a hook refuses undoes every write and counts as a refusal;
  5. checks the COMMIT: one new commit on the old HEAD, holding exactly the landed paths; every landed
     path equal to the branch tip, blob AND mode (`git diff --quiet <tip> HEAD -- <path>`; a difference names
     both modes or both blobs), every deleted one absent from HEAD, the queue blob equal to the edited bytes in
     the form git stores them (their eol conversion applied: under core.autocrlf=true a CRLF checkout commits an
     LF blob, and a CRLF blob stays as it is). On any difference it stops loudly and keeps the worktree and branch;
  6. removes the worktree (`git worktree unlock` first when locked) and deletes the branch (`-D`), only
     after step 5 passed and only while the branch still points at the tip that was landed. What could not be
     removed is a `LEFTOVER:` line naming it, the likely holder and the command that removes it (git unregisters
     a worktree before it fails on a held folder, which is then left empty: `rmdir`), repeated after the verify. A
     folder that cannot be read is a leftover too, saying why, never a removed one (only a folder that is not there
     is gone); the command unlocks first only while git still lists the worktree as locked.
     A leftover OUTSIDE the main checkout (the skill's `../<repo>-<topic>` layout), a moved branch or a branch
     git would not delete changes nothing the verify reads, so the verify still runs and its code is the exit
     code (three landings, 2026-10-27 to 2026-11-02, each skipped the gating verify over an empty folder).
     Only a worktree folder left INSIDE the main checkout stops before the verify (exit 72), which would read
     what is left of it as a second copy of the tree;
  7. runs the --verify command from the main checkout, its output shown as it runs, then prints and exits
     with its exit code. On Windows it runs through Git for Windows' bash, as `bash -c "<command>"`, so a chain
     like `bash a.sh && bash b.sh`, a `;`, quotes and `bash -c '...'` all work as written, whether this was
     started from Git Bash or PowerShell: Git's own bin/bash.exe, found from `git --exec-path`, which puts Git's
     tools (tr, grep) on PATH itself; WSL's bash.exe is never used. Bash reads a backslash as an escape, so write
     paths with forward slashes: a command holding a backslash is refused before anything changes. With no Git
     bash found it falls back to cmd.exe, and refuses, before anything changes, a command holding ' or && (cmd.exe
     would split it): install Git for Windows, or put the commands in a script and pass --verify "<script>".
     Elsewhere it runs through /bin/sh. --dry-run and the VERIFY: line name the shell it runs through.
     Pass the project's quick verify loop, not only the build's own test: cross-cutting lints scan every
     test file, so a new test can turn a DIFFERENT suite red. --no-verify must be explicit and says loudly
     that nothing was verified.
--pre-verify "<command>" runs the project's lint command IN THE BUILD WORKTREE, after step 1 and the parent check
and before the Codex review and step 2, through the same shell as --verify (so `first && second` works on Windows).
The worktree holds the helper's commits and nothing uncommitted (step 1), so a lint that scans only the files git
tracks sees the branch's new files: run in the main checkout before the commit it could not (2026-11-12: thirteen
lints green before a helper's commit, one red after it). A non-zero exit refuses the landing with exit 74, naming
the command and showing the end of its output; nothing on main changed and the worktree and branch are kept. The
command is the project's own (for example `bash run-tests.sh --lints`); this tool hardcodes none. It also runs every
other test directly under tests/ (test-*.py, test-*.sh) that names a path the branch changed, literally or through a path the
test builds (Path `/` chains, os.path.join, f-strings, shell variables), the changed test files themselves left out:
`PRE-VERIFY PATH TESTS (<n>)` names them, and one that fails refuses the landing the same way (exit 74).
After a passing pre-verify every plan check runs again: a path this landing touches edited on main meanwhile, or a
new commit on the branch, refuses with exit 70 and the edit is left as it is.
Without the flag a landing is as before and prints one `PRE-VERIFY: none` line; --dry-run names the planned one.
Between steps 1 and 2, on --dry-run too, it checks the worktree's PARENT: every top-level entry newer than the
worktree (the mtime of its `.git` file), skipping the worktree and any repo or worktree, is printed with its
mtime under a `PARENT CHECK WARNING` line, repeated after the verify. A helper that wrote outside its worktree
(a `../` path) leaves a file there that no `git status` sees, and removing the worktree removes the last link to
this build. It warns and never refuses (other sessions write into the same parent), stats entries without
opening or deleting any, changes no exit code, and prints `PARENT CHECK UNKNOWN` when it cannot run.
A landed diff whose added lines name a commit sha (7 to 40 hex characters that git resolves to a commit) not
reachable from main's HEAD is refused in step 1: the landing commits the branch's bytes and deletes the branch, so
a commit only on the branch dangles in this clone and is absent from every other one.
Right before step 2 it starts a Codex review of the branch's diff against its merge-base, in the BACKGROUND,
through `~/.claude/codex-ask.py` (shipped in this repo's scripts/ folder; with no such script it is one skipped
line, and the landing goes on): `codex-ask.py --kind review --cwd <main checkout> --prompt-file <the diff and what
it delivers> --trigger landing [--session <id>] --wait-lock <minutes>` (codex-ask is the one way a session starts
Codex: it holds the agent cap, the model floor and the call log, G#852), its output going to the folder its start
line names. The script's contract: stdout ending in `CODEX-ASK <call-id> <exit> answer=<path>` (or `... refused=
<reason>`, its reason on stderr); exit 6 when other calls leave it no room; `--outcome <call-id> <outcome> --note
"..."` to record what a call changed; an OPINION_OUTCOME_MEANING constant in its source (read, never imported, for
the printed hint); and a `codex_budget.py` beside it (`run_dir()`, `call_log_lines()`, `project_id()`) naming its
call log, which CODEX-WRITTEN BUILDS reads. The prompt names the exact base and tip shas; the
landing then commits exactly that tip, byte-checked (step 5). The review never gates the landing and never
changes an exit code. Other Codex calls leaving codex-ask no room (exit 6) are waited out by codex-ask itself:
the review runs with `--wait-lock`, so it waits in line (first come, first served) up to the blocking calls' own
bounds (each slot record's start + timeout_min, plus a margin) or LOCK_WAIT_CAP_S, writing no refusal record
while it waits. That wait is codex-ask's one copy; land-build keeps none. After the verify (or a
landing that stopped) it waits up to --codex-wait-min minutes (default 15; the first three Codex calls took 6
to 9) and prints `CODEX REVIEW RETURNED <call-id> answer=<path>` with the reviewed range and whether the landing
committed it. Returned is not adjudicated. The lines after it are two CONDITIONS, the ordinary case first:
`Outside closing mode (the usual case):` check each point against the landed files, fix forward what holds, tell
the user one line per disagreement, then record it with the two lines below it, a bash comment saying to write
changed or nothing-new in place of OUTCOME and the command alone on its line, `python "<codex-ask.py>" --outcome
<call-id> OUTCOME --note "..."` (a review still running at the bound prints CALL_ID for the call id it does not know
yet; codex-ask refuses both placeholders as pasted, where the old unquoted `changed|nothing-new` ran a pipe in bash);
`If a wrap or departure has been requested (closing mode):` record only the call id and the answer path, with no
adjudication, fix, landing or new run (from then on a late result supplies information and never authorizes new
work).
land-build cannot tell which holds, so neither line states closing mode as the current state (the old wording led
with `in closing mode (...)`, which read as a fact at four mid-session landings, 2026-10-30).
Room still taken at its bound is one `CODEX REVIEW NOT RUN` line naming the command to run it by hand; any
other refusal (the cap, no usage reading, policy) is one `CODEX REVIEW REFUSED` line; a review still running at
the bound is left running, and its line names the file its `CODEX-ASK` line will reach and the command that
prints its verdict once it ends, `land-build.py --codex-result <its folder>`: the same RETURNED, NOT RUN, REFUSED,
FAILED or UNKNOWN lines, since a review that outlives the landing can still end without running (in closing mode
it is recorded as running, never stopped or adjudicated); codex-ask output without
that line is `CODEX REVIEW UNKNOWN`, never a clean review. It reads a review as still running only while the review's
child holds an OS lock on its folder's review.alive (never by a PID); a folder with no result and no live child is
`CODEX REVIEW UNKNOWN` (exit 1), and a child that cannot start codex-ask writes its result anyway. --no-codex-review skips it, for: a trivial or mechanical diff (a
typo, a rename, a regenerated or reverted file) where a review has nothing to find; a diff Codex already
reviewed this session (a re-landing after a refused first try); or content the project's own rules keep out of
an external prompt.
CLAUDE REVIEW OWED (2026-12-01: Codex sat at its usage cap until 2026-12-03, so every landing shipped with no
independent review). A review that STARTED and ended with no usable answer -- NOT RUN, REFUSED, FAILED, or UNKNOWN
(no `CODEX-ASK` line; or, from --codex-result, no readable review.json or no result and no live child, in a folder
holding prompt.md) -- owes one Claude reviewer instead. This script cannot start one (the app's headless `claude -p`
is not signed in: "Not logged in", re-tested 2026-12-01), so it tells the session that ran it. The debt lives in a
LEDGER outside the temp dir, which a disk cleanup empties: <git common dir>/land-build-reviews/, shared by the repo's
worktrees, one entry per review named as its temp folder is, each holding a copy of prompt.md and diff.patch: the
FULL `git diff base tip`, which codex_start writes beside the prompt in a step of its own (the prompt holds only the
--stat form past CODEX_DIFF_MAX, and the reviewer has no shell to run git); a diff.patch that cannot be written there
is one line, the review still starts, and an entry made later takes its diff from git. The debt is recorded the
moment land() commits, before any post-commit work (the post-commit hook, the byte check, the removal, a verify that
can take 50 minutes): landing.json beside the review's files says committed (and byte_checked, rewritten once the
byte check passes), and the entry gets pending.json, so a landing killed in its verify, or raising past main()'s
handlers, still leaves its review listed, for --codex-result to settle; never in a `finally`, which a killed process
does not run. The landing that reads its own review's end settles that entry itself: no usable answer makes it owed
(owed.json; the pending.json it wrote goes), RETURNED removes the entry (a landing that waited for its answer leaves
none), and a review still running at the bound leaves it PENDING, naming its temp folder. An owed entry holds
owed.json (base, tip, top, why, a UTC stamp, the temp folder's path). Right after the Codex line, `CLAUDE REVIEW
OWED: no Codex answer for <base>..<tip>` names the entry, then the same two CONDITIONS as after RETURNED, the
ordinary case first: `Outside closing mode (the usual case):` start ONE reviewer with the Agent tool (subagent_type
"lean-reader", model "opus"; its brief's first line `Route: Claude -- review owed: no Codex answer`, which the
codex-route guard card requires) on the entry's prompt.md and diff.patch and the landed files they name, adjudicate its
points as a Codex answer's, then record it with the two lines below it: a bash comment saying to write changed or
nothing-new in place of OUTCOME, then the command alone on its line, `python "<this script>" --claude-review
"<entry>" OUTCOME --repo "<main checkout>" --note "..."`. Pasted whole into bash, the command line or both lines run
it once OUTCOME is replaced, and as it stands it is refused (the old `changed|nothing-new` ran a pipe there and
recorded "changed", and the explanation the old line carried after the command was a bash syntax error). `If a wrap
or departure has been requested (closing mode):` record only that the review is owed. Every printed --claude-review
and --reviews-owed command names --repo, so it works from any directory. Whether the landing committed decides it: a
landing KNOWN to have committed nothing (land() raised Refused, 70, or UndoFailed, 73, before its commit, which
main() marks through committed_nothing) owes nothing and prints `NO CLAUDE REVIEW OWED`, since its re-landing starts
its own review; an owed or pending entry the ledger already holds for that review (a --codex-result read while the
landing ran, before that was known) then gets done.json, outcome committed-nothing, and is no longer listed (a
done.json already there is never written over). One that committed (landed, 71, 72, or Refused raised after its
commit: land() sets the flag the moment it commits) or that is not known owes one, a missing review being the
silent direction. landing.json carries that flag, so --codex-result decides the same way: when it reads a no-answer
verdict for a pending entry the entry becomes owed (its pending.json kept), and when it reads RETURNED the entry is
resolved by Codex (done.json, outcome codex-returned, with the call id), which also clears an entry owed too early
on an UNKNOWN read before the review ended. A pending entry whose temp folder is gone can never have its verdict
read, so it is listed as owed (VERDICT LOST). An entry is written once: --codex-result run again keeps it. Where the
repo is unknown (no readable review.json) or the entry cannot be written, the lines name the temp folder's prompt.md
and diff.patch (the full diff, which past the size limit the prompt does not hold) and say it is in no ledger and
must be named for the next session by hand. None of it raises or changes an exit code.
--claude-review <entry> OUTCOME [--repo R] [--note "..."] refuses with exit 2, writing nothing, the literal OUTCOME,
any outcome but changed or nothing-new, an entry with no owed.json (a pending one names its --codex-result), and an
entry already holding done.json; otherwise it writes done.json (outcome, note, a UTC stamp; temp file, then
os.replace). ENTRY may be the entry's path, or its name in --repo's ledger. --reviews-owed [--repo R] reads the
ledger of R's main checkout (default: the current directory's, from any worktree): `CLAUDE REVIEWS OWED: N` (0 too),
one line per owed entry (the entry, the range, why, its age), then the record command (as above, <entry> a
placeholder too), then `CLAUDE REVIEWS PENDING: M` with one line per pending entry naming the --codex-result that
reads it; an entry whose record cannot be read is listed apart, uncounted, and never hides the rest. A ledger that
does not exist yet is 0; one that cannot be listed is one `CLAUDE REVIEWS OWED UNKNOWN` line, exit 1, never a 0.
Every landing and every --dry-run in a repo whose ledger holds owed or pending entries prints `CLAUDE REVIEWS STILL
OWED: N earlier landing(s) in this repo` before its review would start (a landing still running its verify counts
too: its entry is pending), and nothing when it holds none; it never refuses. Not covered, by design: RETURNED
(Codex answered), and a landing where no review started (--no-codex-review, no codex-ask.py, a review that could not
start: nothing was asked, so the landing's own line already says it has no review). Named limits, not fixed: a
review folder typed as a relative path (`--codex-result .`) does not name its entry, which takes the folder's name
(every printed command passes an absolute path); a pending entry whose temp folder survives with its files gone
stays listed as pending, visibly, until it is handled by hand; and two --claude-review runs on one entry at the
same instant can both write its done.json (no lock: no caller runs two).
--dry-run runs every step-1 check, prints the plan (paths, queue entry, partial files, commit message,
the verify command, the review) and changes nothing: it starts no review.

A git call that fails is reported by its END (a hook prints its verdict last) and, when its output is longer than
that tail, also by every earlier line matching FAIL, ERROR, `not ok`, Traceback or failed (with the few lines after
each), printed ahead of the tail, and by a file outside the repo holding its full stdout and stderr, whose path is
printed: a hook can print its failing check early and 170 passing ones after it (measured 2026-10-22, 2026-11-01).

Exit: 0 landed and the verify passed (or --no-verify), even with a LEFTOVER outside the main checkout (a
non-zero code for a passed verify would read as a failed landing to every `&&` and invite a second landing of a
committed one; the LEFTOVER line, repeated last, is how a leftover is reported); the verify's own exit code when
it failed AFTER the landing was committed (the output says so); 2 usage (an empty --upgrade or subject, --upgrade
with --no-item, neither --item nor --no-item, neither --verify nor --no-verify, a malformed --trailer, a --trailer
naming Codex-Build:); 70 refused, nothing changed (dry-run included; --build-review on a branch that is not
Codex-written too); 71 committed, but the commit does not match the branch (the worktree
and branch are kept, the verify is not run); 72 committed and byte-checked, but the worktree's folder is left
INSIDE the main checkout (the verify is not run: it would read that folder); 73 the commit failed AND restoring
the main checkout did not complete (the message names what is left); 74 the --pre-verify command failed in the
build worktree, nothing changed; 75 the machine is short of memory, nothing changed; 76 a Codex-written build with no
current passing Claude review (no --build-review, or one that cannot be read, does not start `TREE <sha>`, holds no
`VERDICT: PASS` or another verdict too, does not name its reviewer's session, the build's session, the brief and the
checks once each, names the build's own session as its reviewer, or names another tree), nothing changed (dry-run
included).

BATCHES (measured: every landing ran the full quick tier, about 50 minutes, one at a time behind the machine's tier
lock). --batch NAME lands as above with the build's TARGETED --verify (its own suites plus
the lints), then records itself in the batch (its commit, item, verify and pre-verify, the verify's exit code) in
<git common dir>/land-build-batches/NAME/, outside every tracked tree, and prints that the batch's full tier is owed.
--close-batch NAME --verify "<full tier>" runs that tier ONCE, on the main checkout's HEAD as it reads it first, in a
worktree of its own: `git worktree add --detach` at that HEAD, beside the main checkout (<its parent>/<repo>-close-
<batch>-<sha7>-<random>, the names cut short: Windows fails some writes past 259 characters), never inside it, the
tier's working directory; it is removed afterwards (`git worktree remove --force`, then `git worktree prune`), whatever
the outcome, and one that cannot be removed is a `LEFTOVER:` line naming it, the likely holder and the command, the
verdict unchanged (it is outside the main checkout). One `TIER TREE:` line before the tier names that worktree and its
HEAD and says a commit to main while the tier runs does not change the files it reads. So another session's commit to
main during a two-hour tier no longer voids it (2026-12-18: a 2 h 6 min tier, 216 suites, 0 failed, was refused
because a notes entry landed 35 seconds in): main's HEAD moving is one `MAIN MOVED:` line, never a refusal, and
uncommitted changes in the main checkout are not read and do not refuse. The close names that HEAD and every landing it
covers. Covered means the landing's commit is in that HEAD; one that is not (made while the tier ran, or on another
line) stays open. Green: the covered records move to a closed-<stamp>-<head> folder, so a later --batch NAME landing
starts a new batch. Red: nothing closes, the batch's landings are named (any of them may be the cause), and the exit
code is the tier's. What still refuses (exit 70, nothing closed) is the tier's OWN tree not holding that HEAD as
committed: its HEAD moved off it while the tier ran (a suite committed or checked out there), tracked paths in it left
changed and uncommitted after the tier (`git status --porcelain --untracked-files=no`: the tier read files the HEAD
does not hold, a Codex review, 2026-11-22), or changed the moment it was made (a checkout hook or filter; no tier
runs), or a git read of it that fails; a worktree that cannot be made runs no tier. The refusal names the paths.
Untracked files do not count. A Ctrl-C at any point, while `git worktree add` makes the worktree included, removes it
or names it in a `LEFTOVER:` line. Not covered: a close killed outright (a kill or a closed console, which runs no
cleanup) leaves its worktree listed by `git worktree list`; remove it with `git worktree remove --force <it>`. The tier
writes its last-tier record (machine_load.py) under the key of the cwd it ran in, the close's worktree, which no reader
asks for, so after the tier the close makes that record (one started since the close began) the main checkout's:
project and key the main checkout's, sha the HEAD the tier ran on, red carried against the main checkout's old record.
A main-checkout record that may be newer is left as it was: one that started at or after the moment the close began,
or whose commit is not in the HEAD the tier ran on (another session's tier on a later commit, red there, can get the
machine's tier lock first; close review 2026-12-19). The worktree-keyed file is removed either way. One `TIER RECORD:`
line says which, or that the tier wrote none; it never changes the verdict. Every record write and the archival
take the batch's lock, NAME/.lock (os.O_EXCL,
held for milliseconds; one older than 60 s is a dead holder's and is removed), so a landing whose targeted verify
ends after the batch closed writes its result into the archived record and reopens nothing. --batches lists the
open batches (exit 0). A landing
without --batch prints one `OPEN BATCH` line for each open batch whose first landing is more than 3 hours old. With no
batch ever opened, a landing prints nothing new. --batch with --no-verify is allowed: the record says no verify ran.

SOURCE ROWS (measured: a landing removed its queue entry and never touched the docket row the entry came from). When
the removed entry's `- **Source:**` bullet names a docket row id -- `G#<n>`, or `#<n>` or
`row <n>` beside a docket file (a .md path whose name holds docket or roadmap) -- the landing needs --source: `done`,
`remaining "<what is left>"` or `adoption "<what must be seen>"`. Without it the landing is REFUSED in step 1, before
anything changes (exit 70), naming the ids. Only ids that exist among this repo's live docket rows count, as
analyze-context's docket_corpus.py reads them (an id the docket does not hold is printed as skipped); when that
module cannot be loaded, or the docket cannot be read cleanly, every candidate id is kept (fail closed). The first
id named is the row; any other is printed as not touched (reword
the Source bullet on main first if the first is not the origin). --source on an entry whose Source names no row is
refused too; with --no-item it is a usage error (exit 2). The commit carries `Source-Row: <id> <disposition>` after the
Upgrade: trailer. For a `G#<n>` row in the checkout's committed roadmap.md (the central tooling repo's
`- **G#<n>** <glyph> **<head>**` grammar) the row is edited IN the landing commit and byte-checked with it: `done` on
an open head replaces the glyph
and the bold head with a check mark and `**SHIPPED <date> (<machine>) -- landed: <entry title> (the landing commit
carries the Source-Row trailer).**` (the head the docket's own row closer writes, with an em dash); otherwise
(`remaining`, `adoption`, or a head already closed) a dated `_(landed <date>: <disposition>; see the Source-Row
trailer)_` is
appended to the row's line. The row holds no sha: the landing commit cannot name itself, and the branch tip is
unreachable once the branch is deleted; the commit is found by its Source-Row trailer. A branch that edits roadmap.md
itself is refused. Any other grammar or file (another docket, a row not found once, roadmap-candidates.md's copy of
the head) is not edited: the exact edit is printed for a hand edit.

CODEX-WRITTEN BUILDS. A branch whose name
starts `codex/`, or one with a matching implement receipt in codex-ask's call log, is a Codex-written build. The
receipt must name the branch. It is excluded only when both project ids are known and differ. A missing base or one
that cannot be verified as a commit in the tip's history still requires review, including after a squash or rebase.
A fresh Claude reviewer reads the build, and Codex does not review its own work.
It lands only with --build-review FILE, a file whose FIRST line is `TREE <sha>`, <sha> the branch
tip's tree (`git rev-parse <tip>^{tree}`, so the review covers exactly the bytes that land), and which holds a line
`VERDICT: PASS` and no other `VERDICT:` line. A tree proves which bytes were reviewed, not who reviewed them (a Codex
review, 2026-12-07), so after the TREE line it also names, one line each, exactly once and with a value (the rest of
the line, stripped): `REVIEWER-SESSION: <id>` (the reviewing session), `BUILD-SESSION: <id>` (the session that built
it), `BRIEF: <a path or a one-line description>` and `CHECKS: <the checks the reviewer ran, one line>`. The two
sessions must differ, compared case-insensitively: a session never certifies its own build. No flag, a file that
cannot be read, a first line that is not `TREE <sha>`, no PASS line, a second verdict beside it, one of the four lines
missing, given twice or empty, a REVIEWER-SESSION equal to the BUILD-SESSION, or another tree (a stale review) is
refused in step 1 with exit 76, nothing changed: on --dry-run too, and again after a pre-verify. --build-review on any
other branch is refused (exit 70): a wrong flag never passes silently. A Codex-written build starts no Codex review;
in its place one line says `Codex-written build: reviewed by Claude, see <file>` (--dry-run's `codex review:` line
says the same). Its commit gains `Codex-Build: <call ids>`, the matching implement calls in log order, after
the Upgrade: and Source-Row: trailers and before the --trailer lines; a --trailer naming Codex-Build: is a usage
error. A `codex/` branch no record names is still Codex-written, never read as Claude-written: its trailer says
`Codex-Build: unrecorded` and one `CODEX BUILD UNRECORDED:` line says why (no call log, one that cannot be read, no
codex_budget.py beside codex-ask to find it, or no matching implement receipt). The log is the one codex-ask
writes: the codex_budget.py beside codex-ask (the copy it imports) names the run dir, and its call_log_lines() reads the
log with the records of calls still being written; a line that is not a JSON object is skipped. A leading UTF-8 BOM in
the review file is ignored. Named limits: an implement call's worktree branch can be any branch (codex-ask --kind
implement takes any clean linked worktree's branch), and only its call log record says Codex built it, so a branch
whose name does not start `codex/`, landed where that log cannot be read (another machine, a log that cannot be read),
is silent and lands as an ordinary branch. And a branch carrying both Claude-written commits and an applied Codex
patch lands as Codex-written: its Claude review covers the whole tree, and it gets no Codex review.

MEMORY AND THE TIER LOCK (optional). Right after the step-1 checks, on --dry-run too, a landing that will run a
--verify or --pre-verify (each one a test tier, which can take a long time) reads this machine's memory headroom
through an optional module at ~/.claude/machine_load.py (LAND_BUILD_MACHINE_LOAD names another copy, honoured only
with LAND_BUILD_TEST=1). Its contract: `check_headroom(what)` returns (verdict, line), the verdict "LOW" under the
machine's floor, "PASS" with room, and anything else when it cannot tell; `holder_line()` returns a line naming the
test tier that holds a machine-wide tier lock, or "" when none does; and, for A RED THAT CAME BEFORE THE LANDING and
the batch close's TIER RECORD, the last-tier record helpers (`last_record`, `tier_verdict`, `GREEN`, `ownership`,
`OTHER`, `short_sha`, `tier_name`, `ended_text`, `failing_text`, `last_dir`, `project_key`, `norm_path`,
`carried_red`). The headroom line is printed as one `MEMORY:` line: commit headroom and available physical memory
against the machine's floors (in the module's own settings). Without --wait-for-room, a "LOW" verdict refuses the
landing with exit 75 and nothing changed: the line names both numbers, both floors and what to finish or archive
first (measured 2026-11-12: four landings' tiers at once preceded a blue screen on one machine, and another fell to
1.2 GB of commit headroom the same night). With no such module, or one that cannot be loaded or raises, it prints
`MEMORY: could not be read` and the landing goes on: a failed read never reads as room, and never blocks.
--wait-for-room MINUTES instead waits up to that many minutes for two passing reads in a row, 30 seconds apart.
Each wait prints one `MEMORY WAIT:` line with the reading, the passing count, the delay and the time left. A low or
unreadable sample resets the count. The time limit uses a monotonic clock; a final wait is shortened to the time
left, and a sample finishing at or after the limit cannot permit a landing. At the limit it exits 75 with nothing
changed. After a successful wait every step-1 check runs again before any tier or write, including on --dry-run.
LAND_BUILD_ROOM_POLL_S shortens the interval only with LAND_BUILD_TEST=1. With no verify or pre-verify there is no
memory check or wait. Before the pre-verify and before the verify, when another test tier holds the machine-wide
tier lock (a project's test runner takes it through the same module), one `TIER LOCK:` line names it, so a landing
that waits for it is not mistaken for a hung one (the pre-verify's own output is captured, so its waiting line would
show only on failure).

A RED THAT CAME BEFORE THE LANDING. Measured 2026-11-22: a landing's tier failed on two suites
that a wrap's tier had already left red about 90 minutes earlier, and VERIFY FAILED read as if the landing had
caused them. So before the verify runs, the main checkout's last-tier record (machine_load.py's, written by every
test tier that ends through that module) is read, and after a VERIFY FAILED line one `ALREADY RED BEFORE THIS
LANDING:` line names the suites that record had red, its commit and when it ended; when the verify wrote a newer
record, two more lines split that verify's red suites into those red again (from before this landing) and those
newly red. A green record, no record, or a machine_load.py that cannot be loaded says nothing.
A newer record is split only when it is shown to be this verify's (a Codex review, 2026-11-23: any newer record was
read as this verify's, so another session's tier that ended meanwhile was pinned on this landing): it started at or
after this landing started its verify (the record's started_epoch), and, when both the record and this process hold a
session id, its session is this one (machine_load.ownership is not OTHER). Any other newer record gets one `  the
latest last-tier record is not shown to be this verify's:` line saying why (it started before the verify, it is
another session's tier, or it holds no start time), and no split.
"""
import argparse
import ast
import contextlib
import json
import math
import ntpath
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath

try:
    import msvcrt
except ImportError:                 # not Windows
    msvcrt = None
    import fcntl

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_QUEUE = "UPGRADE-QUEUE.md"
# = PARTIAL_LEAD in park-worktree.py, which writes the bullet this reads; tests/test-land-build.py asserts they agree.
PARTIAL_LEAD = "- **Partial:** "
HEADING = re.compile(r"^## \d{4}-\d{2}-\d{2} · (.*)$")
PARTIAL = re.compile(r"^(\S+\.patch) at ([0-9a-f]{7,40})$")
TRAILER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*: \S.*$")

# Commit stamp: this helper's own commits carry a Claude-Session trailer naming the Claude Code session
# that ran it (CLAUDE_CODE_SESSION_ID / CLAUDE_CODE_HOST_SESSION_ID), so a project can tell which session
# made a commit. Kept byte-identical in land-build.py and park-worktree.py.
SESSION_TRAILER_KEY = "Claude-Session"
SESSION_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def session_stamp(env=None):
    """(config, trailer): git's `-c` arguments and the `--trailer` arguments that stamp a NEW
    commit with this session's Claude-Session trailer, or ([], []) when there is no valid id.
    The ids are CLAUDE_CODE_SESSION_ID (a UUID, required) and CLAUDE_CODE_HOST_SESSION_ID
    (local_<UUID>, optional; a malformed one stamps nothing). With neither set, as when someone
    runs the helper by hand, nothing is added. The per-key settings override any general
    trailer.* config: the trailer lands at the end and replaces one the message already holds."""
    env = os.environ if env is None else env
    cli = env.get("CLAUDE_CODE_SESSION_ID") or ""
    app = env.get("CLAUDE_CODE_HOST_SESSION_ID") or ""
    if not re.fullmatch(SESSION_UUID, cli) or (
            app and not re.fullmatch("local_" + SESSION_UUID, app)):
        return [], []
    k = SESSION_TRAILER_KEY
    config = ["-c", "trailer.%s.where=end" % k, "-c", "trailer.%s.ifExists=replace" % k,
              "-c", "trailer.%s.ifMissing=add" % k]
    return config, ["--trailer", "%s: %s" % (k, cli + (" " + app if app else ""))]

# The one way a session starts Codex (G#852), as this repo's scripts/ folder installs it; optional (see the
# docstring for its contract).
CODEX_ASK = Path.home() / ".claude" / "codex-ask.py"
# codex-ask.py's last stdout line, per its contract; a test renders codex-ask.py's own two format strings through
# this pattern, so the two copies cannot drift apart (G#415).
CODEX_ASK_LINE = re.compile(r"^CODEX-ASK (\S+) (\d+) (answer|refused)=(.*)$")
CODEX_WAIT_MIN = 15.0
# Past this the prompt names the changed paths instead of pasting the diff.
CODEX_DIFF_MAX = 400000
EXIT_CODEX_LOCKED = 6            # codex-ask: no room right now (slots, or running calls' reservations): waiting can help
REVIEW_CHILD = "--codex-review-child"
DETACHED_FLAGS = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
# The review waits in line inside codex-ask (--wait-lock), up to the blocking calls' own bounds and at most this long.
LOCK_WAIT_CAP_S = 60 * 60
CODEX_RESULT = "--codex-result"
# The review child's proof of life, in its folder: an OS lock on byte 0 that it holds for its whole life (hold_alive).
REVIEW_ALIVE = "review.alive"
# The Claude review owed when a started Codex review ends with no usable answer (CLAUDE REVIEW OWED in the docstring).
REVIEW_PREFIX = "land-build-codex-"          # codex_start's temp folder name; its ledger entry takes the same name
REVIEWS_DIR = "land-build-reviews"           # the ledger, in the repo's git common dir (ledger_root)
OWED_JSON = "owed.json"                      # in a ledger entry: one Claude review is owed
PENDING_JSON = "pending.json"                # in a ledger entry: Codex was still running at the landing's bound
DONE_JSON = "done.json"                      # in a ledger entry: recorded (changed, nothing-new or codex-returned)
CLAUDE_REVIEW = "--claude-review"
REVIEWS_OWED = "--reviews-owed"
CLAUDE_OUTCOMES = ("changed", "nothing-new")
OUTCOME_WORD = "OUTCOME"                     # the printed command's placeholder: refused as pasted
CALL_WORD = "CALL_ID"                        # codex-ask --outcome's call id, before it is known: refused as pasted
# Where codex-ask.py's source sits inside a checkout of the central tooling repo (--repo, or the current
# directory), read only for OPINION_OUTCOME_MEANING; LAND_BUILD_TOOLS_SUBDIR names another folder.
TOOLS_SUBDIR = os.environ.get("LAND_BUILD_TOOLS_SUBDIR") or "scripts"


def _opinion_outcome_meaning():
    """OPINION_OUTCOME_MEANING read from codex-ask.py's AST, so the two scripts hold one copy of the string."""
    candidates = []
    if os.environ.get("LAND_BUILD_TEST") == "1":
        if os.environ.get("LAND_BUILD_CODEX_ASK"):
            candidates.append(Path(os.environ["LAND_BUILD_CODEX_ASK"]))
        if os.environ.get("LAND_BUILD_MACHINE_LOAD"):
            candidates.append(Path(os.environ["LAND_BUILD_MACHINE_LOAD"]).parent / "codex-ask.py")
        if os.environ.get("LAND_BUILD_DOCKET_CORPUS"):
            dc = Path(os.environ["LAND_BUILD_DOCKET_CORPUS"]).resolve()
            if len(dc.parents) > 3:
                candidates.append(dc.parents[3] / "scripts" / "codex-ask.py")
    here = Path(__file__).resolve()
    if len(here.parents) > 3:
        candidates.append(here.parents[3] / "scripts" / "codex-ask.py")
        candidates.append(here.parents[3] / "codex-ask.py")
    if "--repo" in sys.argv:
        idx = sys.argv.index("--repo")
        if idx + 1 < len(sys.argv):
            candidates.append(Path(sys.argv[idx + 1]) / TOOLS_SUBDIR / "codex-ask.py")
    candidates.append(Path.cwd() / TOOLS_SUBDIR / "codex-ask.py")
    candidates.append(CODEX_ASK)
    for path in candidates:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError):
            continue
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "OPINION_OUTCOME_MEANING" for t in node.targets):
                val = ast.literal_eval(node.value)
                if isinstance(val, str) and val:
                    return val
    raise RuntimeError("OPINION_OUTCOME_MEANING not found in codex-ask.py (%s)"
                       % ", ".join(str(p) for p in candidates))


# The line before a printed command (say_cmd): a bash comment, so the two lines pasted together run the command alone.
OUTCOME_NOTE = "# in the command on the next line, write changed or nothing-new in place of %s (%%s)" % OUTCOME_WORD
CALL_NOTE = ("# in the command on the next line, write the call id its CODEX-ASK line names in place of %s, and changed "
             "or nothing-new in place of %s (%%s)" % (CALL_WORD, OUTCOME_WORD))
ENTRY_NOTE = ("# in the command on the next line, write the entry in place of <entry>, and changed or nothing-new in "
              "place of %s" % OUTCOME_WORD)
EXIT_UNKNOWN = 1

# The verify's shell on Windows is Git for Windows' bash (since 2026-11-07). Under cmd.exe, which reads ' as an
# ordinary character and splits at && itself, --verify "bash -c 'a && b'" ran `bash -c 'a`, then `b'`: six landings on
# two machines needed a throwaway verify.sh, and one landing read VERIFY FAILED over a stray quote.
# NO_GIT_BASH=1, honoured only with LAND_BUILD_TEST=1, is a test's stand-in for a machine with no Git bash.
NO_GIT_BASH = "LAND_BUILD_NO_GIT_BASH"

EXIT_USAGE = 2
EXIT_REFUSED = 70
EXIT_MISMATCH = 71
EXIT_KEPT = 72
EXIT_UNDO_FAILED = 73
EXIT_PRE_VERIFY = 74
EXIT_HEADROOM = 75
EXIT_BUILD_REVIEW = 76

# A Codex-written build (CODEX-WRITTEN BUILDS in the docstring).
CODEX_BRANCH = "codex/"
CODEX_BUILD_KEY = "Codex-Build"
CODEX_UNRECORDED = "unrecorded"
REVIEWED_BY_CLAUDE = "Codex-written build: reviewed by Claude, see %s"
REVIEW_TREE = re.compile(r"^TREE ([0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")
REVIEW_PASS = "VERDICT: PASS"
REVIEW_VERDICT = "VERDICT:"
# Who reviewed what (a Codex review, 2026-12-07: a TREE line proves the bytes matched, not who read them): one line
# each, after the TREE line, its value the rest of the line. The two sessions must differ: a session never certifies
# its own build.
REVIEW_REVIEWER = "REVIEWER-SESSION"
REVIEW_BUILDER = "BUILD-SESSION"
REVIEW_NAMES = (REVIEW_REVIEWER, REVIEW_BUILDER, "BRIEF", "CHECKS")

# The machine's memory headroom and its test-tier lock (MEMORY AND THE TIER LOCK in the docstring): an optional
# module; none at this path is one `MEMORY: could not be read` line, never a refusal. LAND_BUILD_MACHINE_LOAD, honoured
# only with LAND_BUILD_TEST=1, names another copy (a test's, never this machine's real reading).
MACHINE_LOAD = Path.home() / ".claude" / "machine_load.py"
ROOM_POLL_S = 30.0


class PreVerifyFailed(Exception):
    """The --pre-verify command exited non-zero in the build worktree; nothing on main was changed."""


class Refused(Exception):
    """Nothing was changed; the message says why."""


class Mismatch(Exception):
    """The landing is committed, but the commit does not match the branch; worktree and branch kept."""


class Kept(Exception):
    """Committed and byte-checked, but the worktree or branch could not be removed."""


class UndoFailed(Exception):
    """The commit failed and the main checkout could not be fully restored."""


class HeadroomLow(Exception):
    """The machine's memory headroom is under its floor; nothing was changed."""


class BuildReviewMissing(Exception):
    """A Codex-written build with no current passing Claude review (--build-review); nothing was changed. Not a
    Refused, so replan() cannot turn it into an exit 70."""


# A failed call's output lines that name a failure, printed ahead of its tail when the tail leaves them out.
FAILURE_LINE = re.compile(r"FAIL|ERROR|not ok|Traceback|failed")
FAILURE_AFTER = 3    # the lines kept after each failure line
FAILURE_MAX = 40     # failure lines (with the lines after them) shown at most; the saved file holds every line


def save_output(r, what):
    """Write a failed call's full stdout and stderr to a new file in the system temp dir, outside every checkout;
    its path, or "" when it could not be written."""
    try:
        fd, path = tempfile.mkstemp(prefix="land-build-output-", suffix=".log")
        with os.fdopen(fd, "wb") as fh:
            fh.write(("%s\nexit %s\n--- stdout ---\n" % (what, r.returncode)).encode("utf-8"))
            fh.write(r.stdout or b"")
            fh.write(b"\n--- stderr ---\n")
            fh.write(r.stderr or b"")
        return path
    except OSError:
        return ""


def tail_text(r, lines=30, what="git"):
    """The END of a failed call's output (stdout, then stderr): its last `lines` lines, led by how many earlier
    ones it leaves out. Never a head slice: git prints a child's output (a hook's, a filter's) first and its own
    verdict last, and a hook prints its passing checks before its failing one, so a head slice keeps the passes and
    cuts the failure. Measured on a 46-check hook: the first 400 characters were all `<label> ok` lines, the
    failing check was cut off, and the last label shown read as the culprit.
    Nor the tail alone: a hook can print its failing check EARLY and pass dozens after it (measured 2026-10-22: 44
    lines hidden, 2026-11-01: 172; the FAIL line sat in the hidden ones both times). So when lines are left out,
    every earlier line matching FAILURE_LINE comes first, numbered, each with the FAILURE_AFTER lines after it, and
    the call's full stdout and stderr go to a file outside the checkout, whose path is printed."""
    rows = []
    for stream in (r.stdout, r.stderr):
        rows += (stream or b"").decode("utf-8", "replace").strip().splitlines()
    dropped = len(rows) - lines
    if dropped <= 0:
        return "\n  ".join(rows)
    keep = set()
    for i, row in enumerate(rows[:dropped]):
        if FAILURE_LINE.search(row):
            keep.update(range(i, min(i + FAILURE_AFTER + 1, dropped)))
    picked = sorted(keep)
    head = []
    if picked:
        head.append("failure lines among the %d earlier lines (FAIL, ERROR, not ok, Traceback, failed, each with up "
                    "to %d after it%s):" % (dropped, FAILURE_AFTER, "; the first %d" % FAILURE_MAX
                                            if len(picked) > FAILURE_MAX else ""))
        prev = None
        for i in picked[:FAILURE_MAX]:
            if prev is not None and i != prev + 1:
                head.append("  ...")
            head.append("  %d: %s" % (i + 1, rows[i]))
            prev = i
    path = save_output(r, what)
    return "\n  ".join(head + ["... (%d earlier line%s not shown)" % (dropped, "" if dropped == 1 else "s"),
                               "full output (%d lines): %s" % (len(rows), path) if path else
                               "full output: could not be saved to the temp dir"] + rows[-lines:])


# git commands that can fire a hook. They run WITHOUT --literal-pathspecs: git exports that flag to every hook as
# GIT_LITERAL_PATHSPECS=1, and a hook's `git ls-files "*.py"` then matches nothing (measured 2026-10-28 and
# 2026-11-01: 0 of 288 files, and the landing was refused). Their pathspecs are protected one by one with
# `:(literal)` instead, and an inherited GIT_LITERAL_PATHSPECS is dropped (it would read `:(literal)` as a name).
# `update-ref` fires reference-transaction and `hook run` runs one, so the landing commit's own steps are among them;
# `worktree add` runs post-checkout (a close's own tree, BATCHES).
HOOK_COMMANDS = ("commit", "merge", "am", "rebase", "cherry-pick", "revert", "branch", "checkout", "switch", "push",
                 "worktree",
                 "update-ref", "hook")


def subcommand(args):
    """git's subcommand in args: the first argument past the global options (`-c key=value` takes two)."""
    i = 0
    while i < len(args):
        if args[i] == "-c":
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            return args[i]
    return ""


def git(cwd, *args, check=True, data=None, env=None):
    """Run git; bytes out (`data`, when given, is its stdin; `env`, when given, its environment). Literal pathspecs
    throughout: the global flag, or for a hook-firing command (HOOK_COMMANDS) a `:(literal)` prefix on every
    argument after `--`. check=True raises Refused with the end of git's own output (tail_text)."""
    args = [str(a) for a in args]
    sub = subcommand(args)
    if sub in HOOK_COMMANDS:
        # In `git hook run <name> -- <args>` what follows `--` is the hook's arguments, not pathspecs.
        if "--" in args and sub != "hook":
            k = args.index("--")
            args = args[:k + 1] + [":(literal)" + a for a in args[k + 1:]]
        env = {k: v for k, v in (os.environ if env is None else env).items() if k != "GIT_LITERAL_PATHSPECS"}
        argv = ["git", "-C", str(cwd)] + args
    else:
        argv = ["git", "--literal-pathspecs", "-C", str(cwd)] + args
    r = subprocess.run(argv, input=data, capture_output=True, env=env)
    if check and r.returncode:
        shown = args[args.index(sub):] if sub else args
        raise Refused("git %s failed (rc %d): %s" % (" ".join(shown[:3]), r.returncode,
                                                     tail_text(r, what=" ".join(argv))))
    return r


def out(r):
    return r.stdout.decode("utf-8", "replace").strip()


def zlist(r):
    """The NUL-separated fields of a -z listing, as str."""
    try:
        return [f for f in r.stdout.decode("utf-8").split("\0") if f]
    except UnicodeDecodeError:
        raise Refused("git listed a path that is not UTF-8: land this one by hand")


def norm(p):
    return os.path.normcase(os.path.normpath(str(p).replace("\\", "/")))


def same_path(a, b):
    def real(p):
        return norm(Path(p).resolve()) if Path(p).exists() else norm(p)
    return norm(a) == norm(b) or real(a) == real(b)


def worktrees(cwd):
    """[{path, branch, locked, prunable}] from `git worktree list --porcelain`; the main checkout first."""
    recs, cur = [], None
    for ln in out(git(cwd, "worktree", "list", "--porcelain")).replace("\r", "").splitlines():
        if ln.startswith("worktree "):
            cur = {"path": ln[len("worktree "):], "branch": "", "locked": False, "prunable": ""}
            recs.append(cur)
        elif cur is None:
            continue
        elif ln.startswith("branch "):
            cur["branch"] = ln[len("branch "):].replace("refs/heads/", "", 1)
        elif ln.startswith("locked"):
            cur["locked"] = True
        elif ln.startswith("prunable"):
            cur["prunable"] = ln[len("prunable"):].strip() or "prunable"
    return recs


def split_lines(raw):
    """bytes -> lines that each keep their own "\\n" (a "\\r" stays part of its line)."""
    parts = raw.split(b"\n")
    return [p + b"\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def cut_entry(raw, item):
    """(new queue bytes, the entry's lines, [partial patch rel paths]) for the ONE heading `item` names exactly: by
    its title (the text after `## YYYY-MM-DD · `) or by the whole heading as written, `YYYY-MM-DD · <title>`, which
    the skill's own examples and a reader copying the heading both pass (refused as `matches 0` three times,
    2026-10-15/19 and 2026-10-30, two projects). The whole heading must match date and title; neither form
    is a substring match."""
    lines = split_lines(raw)

    def names(ln):
        text = ln.rstrip(b"\r\n").decode("utf-8", "replace")
        m = HEADING.match(text)
        return (m.group(1), text[len("## "):]) if m else ()

    heads = [i for i, ln in enumerate(lines) if item in names(ln)]
    if len(heads) != 1:
        raise Refused("--item %r matches %d '## YYYY-MM-DD · <title>' headings exactly (it must match "
                      "exactly one, by its title or by the whole heading 'YYYY-MM-DD · <title>')" % (item, len(heads)))
    h = heads[0]
    end = next((i for i in range(h + 1, len(lines)) if lines[i].startswith(b"## ")), len(lines))
    start = h
    if end == len(lines):
        # The last entry: its blank separator sits before it, not after.
        while start > 0 and not lines[start - 1].strip():
            start -= 1
    entry = lines[h:end]
    patches = []
    for ln in entry[1:]:
        text = ln.rstrip(b"\r\n").decode("utf-8", "replace")
        if not text.startswith(PARTIAL_LEAD):
            continue
        m = PARTIAL.match(text[len(PARTIAL_LEAD):].strip())
        rel = PurePosixPath(m.group(1)) if m else None
        if rel is None or rel.is_absolute() or ".." in rel.parts or ":" in m.group(1):
            raise Refused("the entry's Partial bullet does not read '<patch inside the checkout> at <base>': %s" % text)
        patches.append(rel.as_posix())
    return b"".join(lines[:start] + lines[end:]), entry, patches


def blob_ids(top, rel, data):
    """The blob ids a commit of `data`, written at `rel`, can hold: the bytes as they are, and the bytes through
    rel's clean filters and eol conversion (core.autocrlf, .gitattributes), the form `git add` stores. Under
    core.autocrlf=true with no eol attribute a CRLF checkout of an LF queue commits the converted form; a blob that
    already holds CRLF is committed as it is (the index's safer-autocrlf rule, which `hash-object --path` does not
    apply, so the converted form alone would refuse it)."""
    ids = set()
    for how in (["--no-filters"], ["--path", rel]):
        r = git(top, "hash-object", "--stdin", *how, check=False, data=data)
        if r.returncode == 0 and out(r):
            ids.add(out(r))
    return ids


def message(a, src=None, cb=None):
    """The commit message: subject, optional body, then the trailers -- `Upgrade:` first, except with --no-item: a
    fix-forward or design build delivers no queued upgrade, and the ledger derives *built* from that trailer. A
    source row (source_plan) adds `Source-Row: <id> <disposition>` right after it, and a Codex-written build
    (codex_build) its `Codex-Build:` after those, ahead of the --trailer lines."""
    parts = [a.subject.strip()]
    if a.body_file:
        body = Path(a.body_file).read_bytes().decode("utf-8").replace("\r\n", "\n").strip("\n")
        if body:
            parts.append(body)
    trailers = ([] if a.no_item else ["Upgrade: " + a.upgrade.strip()]) + [t.strip() for t in a.trailer]
    if src:
        trailers.insert(1, src["trailer"])
    if cb:
        trailers.insert(len(trailers) - len(a.trailer), cb["trailer"])
    if trailers:
        parts.append("\n".join(trailers))
    return "\n\n".join(parts) + "\n"


def blob_at(top, rev, rel):
    """The bytes of `rel` in `rev`'s tree, or None when it holds no such file."""
    r = git(top, "cat-file", "blob", "%s:%s" % (rev, rel), check=False)
    return r.stdout if r.returncode == 0 else None


def own_removal(top, p, changes, item):
    """`changes` without the branch's own removal of the --item entry, which the landing makes itself; Refused for
    any other edit to the queue or the entry's Partial files.

    A helper that deleted its own entry "as earlier builds did" got the landing refused (measured 2026-11-01): a
    revert commit and a re-run per build. The branch's queue is the landing's own edit when it equals cut_entry()
    applied to the queue at the branch's BASE (the entry deleted exactly as the landing would, nothing else), and a
    Partial file is when the branch deleted it. Those changes are dropped here, so the landing cuts the entry from
    main's CURRENT queue once (keeping whatever main queued since the base) and an edit to a queue main also moved
    is no overlap. Anything else -- another entry edited, an entry added, a different entry deleted, a Partial file
    edited -- is still refused: the queue is the main thread's."""
    kinds = {path: kind for kind, path in changes}
    owned = [x for x in [p["queue_rel"]] + p["partial_paths"] if x in kinds]
    if not owned:
        return changes
    bad = [x for x in p["partial_paths"] if x in kinds and kinds[x] != "D"]
    if p["queue_rel"] in kinds:
        base_q, tip_q = blob_at(top, p["base"], p["queue_rel"]), blob_at(top, p["tip"], p["queue_rel"])
        try:
            same = base_q is not None and tip_q is not None and cut_entry(base_q, item)[0] == tip_q
        except Refused:
            same = False
        if not same:
            bad.insert(0, p["queue_rel"])
    if bad:
        raise Refused("the branch edits %s itself; the landing owns the queue entry and its partial files (the one "
                      "edit a branch may carry is the landing's own: the --item entry deleted exactly as the landing "
                      "deletes it, and its Partial files deleted)" % ", ".join(bad))
    return [(kind, path) for kind, path in changes if path not in owned]


HEX_TOKEN = re.compile(r"(?<![0-9a-fA-F])([0-9a-fA-F]{7,40})(?![0-9a-fA-F])")
HUNK_NEW = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def check_branch_shas(top, base, tip, head, main_branch, landed):
    """Refuse when the landed diff's added lines name a 7-40 hex token that resolves to a commit not reachable
    from HEAD: land-build commits the branch's bytes and deletes the branch (-D), so commits only on the branch
    become dangling objects absent in every other clone."""
    if not landed:
        return
    r = git(top, "-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", "--no-renames",
            "--unified=0", "--src-prefix=a/", "--dst-prefix=b/", base, tip, "--", *landed)
    landed_set = set(landed)
    occs = []
    cur_path, lineno, in_hunk = None, 0, False
    for raw in r.stdout.decode("utf-8", "replace").splitlines():
        if raw.startswith("diff --git "):
            cur_path, in_hunk = None, False
            continue
        if not in_hunk:
            if raw.startswith("+++ b/"):
                p = raw[len("+++ b/"):]
                if p not in landed_set and p.endswith("\t") and p[:-1] in landed_set:
                    p = p[:-1]
                cur_path = p
            elif raw.startswith("@@ "):
                m = HUNK_NEW.match(raw)
                if m and cur_path is not None:
                    lineno, in_hunk = int(m.group(1)), True
            continue
        if raw.startswith("@@ "):
            m = HUNK_NEW.match(raw)
            if m:
                lineno = int(m.group(1))
            continue
        if raw.startswith("+"):
            for m in HEX_TOKEN.finditer(raw[1:]):
                occs.append((cur_path, lineno, m.group(1)))
            lineno += 1
        elif raw.startswith(" "):
            lineno += 1
    if not occs:
        return
    uniq = list(dict.fromkeys(tok for _p, _ln, tok in occs))
    bc = git(top, "cat-file", "--batch-check=%(objecttype) %(objectname)",
             data=("".join(t + "\n" for t in uniq)).encode("utf-8"), check=False)
    if bc.returncode != 0:
        raise Refused("could not inspect hex tokens with git cat-file: %s" % tail_text(bc, what="git cat-file"))
    commits = {}
    for tok, line in zip(uniq, bc.stdout.decode("utf-8", "replace").splitlines()):
        parts = line.split()
        if len(parts) == 2 and parts[0] == "commit":
            commits[tok] = parts[1]
    if not commits:
        return
    bad_full = set()
    for full in set(commits.values()):
        if git(top, "merge-base", "--is-ancestor", full, head, check=False).returncode != 0:
            bad_full.add(full)
    if not bad_full:
        return
    hits = [(p, ln, tok, commits[tok]) for p, ln, tok in occs if commits.get(tok) in bad_full]
    shown = ["%s:%d: %s (commit %s)" % (p, ln, tok, full[:12]) for p, ln, tok, full in hits[:20]]
    more = "" if len(hits) <= 20 else "\n  ... and %d more" % (len(hits) - 20)
    raise Refused(
        "the landed diff's added lines name %d commit sha(s) not reachable from %s (%s) -- this landing commits "
        "the branch's bytes and deletes the branch, so those commits will dangle in this clone and abort in every "
        "other clone:\n  %s%s\nfix: name a commit on main, or build the fixture state in a temp tree"
        % (len(hits), main_branch, head[:7], "\n  ".join(shown), more))


def implement_base_in_history(top, base, tip):
    """Whether the full object id names a commit reachable from tip. merge-base alone would also accept a tag."""
    if not isinstance(base, str) or len(base) != len(tip) or not re.fullmatch(r"[0-9a-fA-F]+", base):
        return False
    try:
        return (out(git(top, "cat-file", "-t", base, check=False)) == "commit"
                and git(top, "merge-base", "--is-ancestor", base, tip, check=False).returncode == 0)
    except (OSError, subprocess.SubprocessError):
        return False


def implement_calls(top, branch, tip):
    """Return matching implement call ids in log order and the reason for the match or its absence. Never raises.
    Match the short or refs/heads/ branch name unless the project ids are known to differ. Report any matching
    call whose recorded base cannot be verified, keeping its id for the review gate and the landing trailer."""
    where = codex_ask_path().parent / "codex_budget.py"
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("codex_budget_for_land_build", str(where))
        if spec is None or spec.loader is None:
            raise ImportError("no module at %s" % where)
        budget = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(budget)
        log = os.path.join(str(budget.run_dir()), "calls.jsonl")
    except Exception as e:  # noqa: BLE001 -- said as a log that could not be found, never as one that names nothing
        return [], "%s could not be loaded (%s: %s), so codex-ask's call log could not be found" % (
            where, type(e).__name__, e)
    try:
        lines = budget.call_log_lines()
    except Exception:  # noqa: BLE001 -- a pending record it cannot read never hides the log itself
        try:
            with open(log, "r", encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError as e:
            return [], "the call log %s could not be read (%s: %s)" % (log, type(e).__name__, e)
    try:
        project_id = budget.project_id(top)
    except Exception:  # An older helper can supply the log even when it cannot identify the landing repository.
        project_id = None
    ids = []
    unverified = []
    for line in lines:
        try:
            rec = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(rec, dict) or rec.get("type") != "call" or rec.get("kind") != "implement":
            continue
        named = rec.get("branch")
        if isinstance(named, str) and named.startswith("refs/heads/"):
            named = named[len("refs/heads/"):]
        cid = rec.get("id")
        if named != branch or not isinstance(cid, str) or not cid.strip() or cid in ids:
            continue
        if project_id and rec.get("project_id") and rec["project_id"] != project_id:
            continue
        ids.append(cid)
        if not implement_base_in_history(top, rec.get("base"), tip):
            unverified.append(cid)
    if ids:
        why = "the implement call(s) %s in codex-ask's call log name this branch" % ", ".join(ids)
        if unverified:
            why += ", with no verified base commit in the tip's history for " + ", ".join(unverified)
        return ids, why
    if not lines and not os.path.exists(log):
        return [], "the call log %s does not exist" % log
    return [], "no implement call in %s names this branch for repository %s" % (log, top)


def codex_build(top, a, branch, tip):
    """A Codex-written build (CODEX-WRITTEN BUILDS in the docstring): None for any other branch, which Refused for a
    --build-review it was given; for one, its --build-review checked against the tip's tree, raising BuildReviewMissing
    (exit 76, nothing changed) when it is missing, unreadable, failing, conflicting or stale, when it does not name its
    reviewer's session, the build's session, the brief and the checks run (REVIEW_NAMES) exactly once each, a value
    each, or when its reviewer's session is the build's own. Run at the end of plan(), so --dry-run and the re-plan
    after a pre-verify check it too. Returns {"ids", "review", "trailer", "warning"}: the
    implement call ids, the review file's absolute path, the Codex-Build trailer, and the CODEX BUILD UNRECORDED line
    main() prints once ("" when the build is recorded)."""
    ids, why = implement_calls(top, branch, tip)
    named = branch.startswith(CODEX_BRANCH)
    if not (named or ids):
        if a.build_review is not None:
            raise Refused("--build-review %s: %s is not a Codex-written build (its name does not start %s and %s), "
                          "so it lands as any other branch, with its Codex review: leave the flag out"
                          % (a.build_review, branch, CODEX_BRANCH, why))
        return None
    tree = out(git(top, "rev-parse", "--verify", tip + "^{tree}"))
    how = " and ".join((["its name starts %s" % CODEX_BRANCH] if named else []) + ([why] if ids else []))
    if a.build_review is None:
        raise BuildReviewMissing(
            "%s is a Codex-written build (%s), so it lands only on a Claude review of its exact tree: pass "
            "--build-review FILE, a file whose first line is `TREE %s` (the tip %s's tree) and which holds a line "
            "`%s` and one line each `%s: <id>`, `%s: <another session's id>`, `BRIEF: <the brief>` and `CHECKS: "
            "<the checks run>`; nothing changed" % (branch, how, tree, tip[:7], REVIEW_PASS, REVIEW_REVIEWER,
                                                     REVIEW_BUILDER))
    path = os.path.abspath(a.build_review)
    try:
        text = Path(path).read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise BuildReviewMissing("--build-review %s cannot be read (%s: %s): %s is a Codex-written build and lands "
                                 "only on a Claude review of its exact tree; nothing changed"
                                 % (path, type(e).__name__, e, branch))
    lines = text.splitlines()
    first = lines[0].strip() if lines else ""
    m = REVIEW_TREE.match(first)
    if not m:
        raise BuildReviewMissing("--build-review %s: its first line is %r, not TREE <sha> (the tree it reviewed; this "
                                 "tip's is `TREE %s`); nothing changed" % (path, first[:80], tree))
    verdicts = [ln.strip() for ln in lines if ln.strip().startswith(REVIEW_VERDICT)]
    if REVIEW_PASS not in verdicts:
        raise BuildReviewMissing("--build-review %s holds no line %s (%s), so its review did not pass %s; nothing "
                                 "changed" % (path, REVIEW_PASS, "; ".join(v[:80] for v in verdicts) or
                                              "no VERDICT: line at all", branch))
    others = [v for v in verdicts if v != REVIEW_PASS]
    if others:
        raise BuildReviewMissing("--build-review %s holds %s and another verdict (%s): one review, one verdict; "
                                 "nothing changed" % (path, REVIEW_PASS, "; ".join(v[:80] for v in others)))
    # Who reviewed what: each name's values, from the lines after the TREE line (the key exact, then its colon).
    said = {key: [ln.strip()[len(key) + 1:].strip() for ln in lines[1:] if ln.strip().startswith(key + ":")]
            for key in REVIEW_NAMES}
    missing = [key for key in REVIEW_NAMES if not said[key]]
    if missing:
        raise BuildReviewMissing("--build-review %s holds no line %s, so it does not say who reviewed what: a review "
                                 "names the reviewer's session, the build's session, the brief and the checks it ran, "
                                 "one line each (%s); nothing changed"
                                 % (path, " or ".join("`%s: ...`" % key for key in missing), ", ".join(REVIEW_NAMES)))
    twice = [key for key in REVIEW_NAMES if len(said[key]) > 1]
    if twice:
        raise BuildReviewMissing("--build-review %s holds %s: one review, one line of each; nothing changed"
                                 % (path, " and ".join("`%s:` %d times (%s)" % (
                                     key, len(said[key]), "; ".join(v[:80] for v in said[key])) for key in twice)))
    empty = [key for key in REVIEW_NAMES if not all(said[key])]
    if empty:
        raise BuildReviewMissing("--build-review %s: %s %s nothing after the colon (each line names something); "
                                 "nothing changed" % (path, " and ".join("`%s:`" % key for key in empty),
                                                      "holds" if len(empty) == 1 else "hold"))
    own = {v.casefold() for v in said[REVIEW_REVIEWER]} & {v.casefold() for v in said[REVIEW_BUILDER]}
    if own:
        raise BuildReviewMissing("--build-review %s names %s as its %s and its %s: the reviewer is the build's own "
                                 "session, and a session never certifies its own build; a fresh session reviews it; "
                                 "nothing changed" % (path, " and ".join(sorted(own)), REVIEW_REVIEWER, REVIEW_BUILDER))
    if m.group(1).lower() != tree:
        raise BuildReviewMissing("--build-review %s is stale: it reviewed tree %s, not the tip's tree %s (%s at %s); "
                                 "review the tree that lands; nothing changed"
                                 % (path, m.group(1).lower(), tree, branch, tip[:7]))
    warning = ""
    if not ids:
        warning = ("CODEX BUILD UNRECORDED: %s starts %s, but %s, so its commit says %s: %s -- it is still landed as "
                   "Codex-written (its Claude review checked, no Codex review), never as Claude-written"
                   % (branch, CODEX_BRANCH, why, CODEX_BUILD_KEY, CODEX_UNRECORDED))
    return {"ids": ids, "review": path, "warning": warning,
            "trailer": "%s: %s" % (CODEX_BUILD_KEY, ", ".join(ids) or CODEX_UNRECORDED)}


def say_codex_build(p):
    """The CODEX BUILD UNRECORDED line, once per landing (plan() runs again after a memory wait and a pre-verify)."""
    cb = p.get("codex_build")
    if cb and cb["warning"]:
        print(cb["warning"])


def plan(a):
    """Every check; nothing changed. Returns what the landing needs."""
    here = Path(out(git(a.repo or os.getcwd(), "rev-parse", "--show-toplevel")))
    target = Path(a.worktree)
    if not target.is_dir():
        raise Refused("%s is not a directory" % target)
    recs = worktrees(target)
    top = Path(recs[0]["path"])
    if not same_path(here, top):
        raise Refused("run this from the main checkout %s (or pass --repo %s); it runs in %s" % (top, top, here))
    if same_path(target, top):
        raise Refused("%s is the main checkout, not a build worktree" % target)
    rec = next((r for r in recs[1:] if same_path(r["path"], target)), None)
    if rec is None:
        raise Refused("%s is not a worktree registered to %s" % (target, top))
    wt = Path(rec["path"])
    if rec["prunable"]:
        raise Refused("%s is prunable (%s): nothing left to land" % (wt, rec["prunable"]))
    if not rec["branch"]:
        raise Refused("%s has a detached HEAD: land a branch" % wt)
    branch = rec["branch"]
    tip = out(git(top, "rev-parse", "--verify", "refs/heads/%s^{commit}" % branch))
    dirty_wt = out(git(wt, "status", "--porcelain", "--untracked-files=all"))
    if dirty_wt:
        raise Refused("the worktree %s has uncommitted or untracked files (removing it would lose them; commit "
                      "or delete them first):\n  %s" % (wt, "\n  ".join(dirty_wt.splitlines()[:12])))

    head = out(git(top, "rev-parse", "--verify", "HEAD"))
    on = git(top, "symbolic-ref", "--short", "-q", "HEAD", check=False)
    if on.returncode:
        raise Refused("the main checkout %s has a detached HEAD: check its branch out first" % top)
    mb = git(top, "merge-base", head, tip, check=False)
    if mb.returncode or not out(mb):
        raise Refused("%s shares no history with HEAD %s" % (branch, head[:7]))
    base = out(mb)
    if base == tip:
        raise Refused("nothing to land: every commit on %s is already in HEAD %s" % (branch, head[:7]))
    fields = zlist(git(top, "diff", "--name-status", "--no-renames", "-z", base, tip))
    changes = list(zip(fields[0::2], fields[1::2]))
    if not changes:
        raise Refused("nothing to land: %s changes no path against its merge-base %s" % (branch, base[:7]))

    qrel = PurePosixPath(a.queue.replace("\\", "/"))
    if qrel.is_absolute() or ".." in qrel.parts or ":" in a.queue:
        raise Refused("--queue must be a file inside the checkout, given relative to it: %s" % a.queue)
    queue_rel = qrel.as_posix()
    queue = top / queue_rel
    queue_old = queue_new = None
    entry, partial_paths = [], []
    if a.no_item:
        # No queue entry to own, so no queue edit to make: one on the branch is the main thread's to land.
        if queue_rel in [x for _k, x in changes]:
            raise Refused("the branch edits %s itself; with --no-item the landing makes no queue edit, so land a "
                          "queue change on main, not through a build branch" % queue_rel)
    else:
        if not queue.is_file():
            raise Refused("%s does not exist" % queue)
        queue_old = queue.read_bytes()
        queue_new, entry, patches = cut_entry(queue_old, a.item)
        for rel in patches:
            for p in (rel, PurePosixPath(rel).with_suffix(".base").as_posix()):
                if git(top, "cat-file", "-e", "HEAD:" + p, check=False).returncode == 0:
                    partial_paths.append(p)
                elif (top / p).exists():
                    raise Refused("the Partial file %s exists but is not committed: commit or delete it first" % p)
        changes = own_removal(top, {"queue_rel": queue_rel, "partial_paths": partial_paths, "base": base, "tip": tip},
                              changes, a.item)
        if not changes:
            raise Refused("nothing to land: %s only deletes its own queue entry, which the landing would do" % branch)
    # The docket row the entry came from: refused here, before anything changes, when it is named and no --source is.
    src, src_skipped = source_plan(top, a, entry, changes)

    branch_paths = [p for _k, p in changes]
    main_paths = set(zlist(git(top, "diff", "--name-only", "--no-renames", "-z", base, head)))
    overlap = sorted(p for p in branch_paths if p in main_paths)
    if overlap:
        raise Refused("%d path(s) the branch changed were also changed on main since %s -- merge main into the "
                      "branch first, then land:\n  %s" % (len(overlap), base[:7], "\n  ".join(overlap)))

    landed = [p for k, p in changes if k != "D"]
    deleted = [p for k, p in changes if k == "D"]
    check_branch_shas(top, base, tip, head, out(on), landed)
    paths = landed + deleted + ([] if a.no_item else [queue_rel]) + partial_paths
    if src and src["docket_new"] is not None:
        paths.append(src["docket_rel"])
    dirty = zlist(git(top, "status", "--porcelain", "-z", "--untracked-files=all", "--", *paths))
    if dirty:
        raise Refused("the main checkout has uncommitted or untracked changes in a path this landing touches:"
                      "\n  %s" % "\n  ".join(dirty[:12]))
    shell = None
    if a.verify or a.pre_verify:
        shell = verify_shell(top)
    if a.verify:
        check_verify(a.verify, shell)
    if a.pre_verify:
        check_verify(a.pre_verify, shell)
    # A Codex-written build lands only on a current passing Claude review of its tip's tree (BuildReviewMissing, 76).
    cb = codex_build(top, a, branch, tip)
    return {"top": top, "wt": wt, "rec": rec, "branch": branch, "tip": tip, "head": head,
            "main_branch": out(on), "base": base, "changes": changes, "landed": landed, "deleted": deleted,
            "queue_rel": queue_rel, "queue_old": queue_old, "queue_new": queue_new, "entry": entry,
            "partial_paths": partial_paths, "paths": paths, "message": message(a, src, cb), "verify_shell": shell,
            "source": src, "source_skipped": src_skipped, "codex_build": cb}


def stamp(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def parent_unknown(why):
    print("PARENT CHECK UNKNOWN: %s -- the check could not run, so a file this build wrote outside its worktree "
          "would go unseen: look in the parent yourself before the worktree goes" % why)
    return "PARENT CHECK UNKNOWN (repeated): %s" % why


def parent_check(wt):
    """Print what changed in the worktree's PARENT since the worktree was created; return the line to repeat after
    the verify ("" when clean). It stats entries only: it never opens, moves or deletes one.

    A helper told to write only in its worktree can still write one level up (a `../` path: 2 of 3 helpers did, in
    one session), into a shared parent that is no repo, so no `git status` sees the file, and removing the
    worktree removes the only thing tying it to this build. So, before anything changes, this names every
    top-level entry of the parent newer than the worktree's creation, skipping the worktree itself and every repo
    or worktree (a `.git` file or dir). It WARNS and never refuses: other sessions write into the same parent
    while a build runs, so a stray may be theirs, and a refusal would strand a good build behind it.
    The creation time is the mtime of the worktree's own `.git` FILE, which `git worktree add` writes before its
    checkout and nothing rewrites in normal use (`git worktree repair` or `move` can): not st_ctime (change time on
    POSIX), not the admin dir's `gitdir` (documented as touched whenever the worktree is accessed) or HEAD (moves
    with every commit). Either input missing prints UNKNOWN, never clean.
    """
    wt = Path(wt)
    parent = wt.parent
    try:
        st = os.stat(wt / ".git")
    except OSError as e:
        return parent_unknown("no creation time for %s (its .git: %s)" % (wt, e.strerror or e))
    if not stat.S_ISREG(st.st_mode):
        return parent_unknown("no creation time for %s (its .git is not the file a linked worktree has)" % wt)
    born = st.st_mtime
    try:
        entries = sorted(os.scandir(parent), key=lambda x: x.name)
    except OSError as e:
        return parent_unknown("could not list %s (%s)" % (parent, e.strerror or e))
    newer, unreadable, repos, older, others = [], [], 0, 0, 0
    for e in entries:
        if os.path.normcase(e.name) == os.path.normcase(wt.name):
            continue
        others += 1
        if os.path.lexists(os.path.join(e.path, ".git")):
            repos += 1
            continue
        try:
            m = e.stat(follow_symlinks=False).st_mtime
        except OSError as err:
            unreadable.append("  %-19s  %s  (mtime UNKNOWN: %s)" % ("?", e.path, err.strerror or err))
            continue
        if m <= born:
            older += 1
            continue
        newer.append("  %s  %s%s" % (stamp(m), e.path, os.sep if e.is_dir(follow_symlinks=False) else ""))
    counts = ("%d newer, %d unreadable, %d repo/worktree skipped, %d older skipped, of %d entries besides the "
              "worktree in %s" % (len(newer), len(unreadable), repos, older, others, parent))
    listed = newer + unreadable
    if not listed:
        print("PARENT CHECK clean: nothing next to the worktree changed after it was created (%s): %s"
              % (stamp(born), counts))
        return ""
    n = "%d entr%s" % (len(listed), "y" if len(listed) == 1 else "ies")
    print("PARENT CHECK WARNING: %s next to the worktree changed after it was created (%s)%s. A build that wrote "
          "outside its worktree (a ../ path) leaves its file here, where no git status sees it, and removing the "
          "worktree removes the last link to this build; another session may own it, so this landing never opens or "
          "deletes one. Look before the worktree goes: %s" % (
              n, stamp(born), " or could not be read" if unreadable else "", counts))
    for ln in listed:
        print(ln)
    return "PARENT CHECK WARNING (repeated): %s in %s changed after the worktree was created; listed above" % (
        n, parent)


def repeat_parent(p):
    """The parent check's warning again, after the verify: a long verify log would scroll the first one away."""
    if p.get("parent_note"):
        print(p["parent_note"])


def knob(name, default):
    """A number from the environment, honoured only with LAND_BUILD_TEST=1 (tests shorten waits)."""
    if os.environ.get("LAND_BUILD_TEST") == "1" and os.environ.get(name):
        return float(os.environ[name])
    return default


def codex_ask_path():
    """codex-ask.py, or the stand-in a test names (LAND_BUILD_CODEX_ASK, honoured only with LAND_BUILD_TEST=1)."""
    if os.environ.get("LAND_BUILD_TEST") == "1" and os.environ.get("LAND_BUILD_CODEX_ASK"):
        return Path(os.environ["LAND_BUILD_CODEX_ASK"])
    return CODEX_ASK


def review_prompt(p, a):
    """What the review is asked about (codex-ask adds its own "Review." lead): what lands, then the branch's diff."""
    top = p["top"]
    diff = git(top, "diff", "--no-color", "--no-ext-diff", p["base"], p["tip"]).stdout.decode("utf-8", "replace")
    head = ["A build is about to land on %s in this folder (%s): branch %s." % (p["main_branch"], top.name, p["branch"]),
            "Reviewed revisions: base %s (the merge-base) and candidate %s (the branch tip; the landing commits "
            "exactly its bytes and checks them)." % (p["base"], p["tip"]),
            "Commit subject: " + a.subject.strip(),
            "What it delivers: " + (a.upgrade.strip() if not a.no_item else
                                    "(it has no queue entry) " + a.no_item.strip()), ""]
    if len(diff) > knob("LAND_BUILD_CODEX_DIFF_MAX", CODEX_DIFF_MAX):
        stat = out(git(top, "diff", "--no-color", "--stat", p["base"], p["tip"]))
        return "\n".join(head + [
            "The diff is %d characters, too long to paste. The changed paths are below: once the landing commits they "
            "hold the branch's bytes in this folder, and `git show %s:<path>` reads the base." % (len(diff), p["base"]),
            "", stat]) + "\n"
    return "\n".join(head + ["The diff:", "", "```diff", diff.rstrip("\n"), "```"]) + "\n"


def _lock_byte0(fh):
    fh.seek(0)
    if msvcrt is not None:
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _release(fh):
    if fh is None:
        return
    try:
        fh.seek(0)
        if msvcrt is not None:
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        fh.close()
    except OSError:
        pass


def hold_alive(d, wait_s=10.0):
    """The review child's proof of life: an OS lock on byte 0 of <folder>/review.alive, held for the child's whole
    life, which the OS drops when the process ends however it ends (a crash, a kill, a TaskStop). It mirrors
    codex-ask.py's slot locks (_try_hold / _held / release_lock: msvcrt byte 0 on Windows, fcntl.flock elsewhere);
    land-build does not import codex-ask, so this is a small local copy. Retried for wait_s, since alive() takes the
    lock for an instant. The open file, or None when it could not be held."""
    try:
        fh = open(os.path.join(str(d), REVIEW_ALIVE), "a+b")
    except OSError:
        return None
    deadline = time.time() + wait_s
    while True:
        try:
            _lock_byte0(fh)
            return fh
        except OSError:
            if time.time() >= deadline:
                _release(fh)
                return None
            time.sleep(0.02)


def alive(d):
    """True while a live review child holds <folder>/review.alive, False once nobody does, None when that cannot be
    asked (no review.alive: a folder from before land-build kept one, or one that cannot be opened). Asked by taking
    the lock for an instant, as codex-ask's _held does. Never by a PID: a reused one reads as alive, and on Windows
    os.kill(pid, 0) terminates the process."""
    path = os.path.join(str(d), REVIEW_ALIVE)
    if not os.path.isfile(path):
        return None
    try:
        fh = open(path, "a+b")
    except OSError:
        return None
    try:
        _lock_byte0(fh)
    except OSError:
        fh.close()
        return True
    _release(fh)
    return False


def child_note(d, text):
    """One line of the review child's own into codex-ask.err; never raises."""
    try:
        with open(Path(d) / "codex-ask.err", "ab") as fe:
            fe.write(("land-build review child: %s\n" % text).encode("utf-8", "replace"))
    except OSError:
        pass


def review_child(d):
    """The detached review: codex-ask once, with --wait-lock, so codex-ask itself waits in line while other Codex
    calls leave it no room (one copy of that wait, in codex-ask). Its exit code goes to review.rc, which
    --codex-result reads once the review has outlived its landing. It holds review.alive (hold_alive) from its start
    until review.rc is written, so --codex-result tells a review still running from one whose child died without
    writing it. A launch or run that raises (no such interpreter, a full disk) still ends in review.rc, non-zero,
    with the error in codex-ask.err (Codex review 2026-11-08: it left no marker, and read as still running forever)."""
    d = Path(d)
    life = hold_alive(d)
    if life is None:
        child_note(d, "could not hold %s, so --codex-result cannot tell this review is still running" % REVIEW_ALIVE)
    rc = 1
    try:
        argv = json.loads((d / "review.json").read_text(encoding="utf-8"))["argv"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        child_note(d, "unreadable review.json (%s)" % e)
        argv = None
    if argv is not None:
        try:
            with open(d / "codex-ask.out", "ab") as fo, open(d / "codex-ask.err", "ab") as fe:
                rc = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=fo, stderr=fe).returncode
        except Exception as e:  # anything that stops codex-ask running still ends in review.rc
            child_note(d, "codex-ask could not run (%s: %s)" % (type(e).__name__, e))
            rc = 1
    (d / "review.rc.tmp").write_bytes(b"%d\n" % rc)
    os.replace(str(d / "review.rc.tmp"), str(d / "review.rc"))
    _release(life)
    return rc


def diff_patch(p, d):
    """The FULL `git diff base tip` into the review folder's diff.patch, whatever the prompt holds: a Claude reviewer
    owed later reads it (the prompt holds only the --stat form past CODEX_DIFF_MAX, and the reviewer has no shell for
    git). A step of its own: one that fails is one line and the review still starts (inside codex_start's one `try`,
    its OSError skipped the review); a ledger entry made later diffs from git instead (ledger_entry). Never raises."""
    try:
        write_atomic(d / "diff.patch", git(p["top"], "diff", "--no-color", "--no-ext-diff", p["base"], p["tip"]).stdout)
    except Exception as e:  # noqa: BLE001 -- the review starts without it
        print("REVIEW diff.patch NOT WRITTEN in %s (%s: %s): the Codex review still starts; a Claude review owed for "
              "it takes its diff from git instead" % (d, type(e).__name__, e))


def codex_start(p, a):
    """Start the Codex review in the background; None when none runs. It never raises: a review that cannot start
    is one line, and the landing goes on."""
    if p.get("codex_build"):
        # Codex wrote it, and a Claude reviewer passed this exact tree (codex_build): Codex does not review its own work.
        print(REVIEWED_BY_CLAUDE % p["codex_build"]["review"])
        return None
    if a.no_codex_review:
        print("NO CODEX REVIEW (--no-codex-review): this landing gets no Codex review")
        return None
    script = codex_ask_path()
    if not script.is_file():
        print("CODEX REVIEW skipped: no codex-ask.py at %s -- the landing goes on without a review" % script)
        return None
    try:
        d = Path(tempfile.mkdtemp(prefix=REVIEW_PREFIX))
        prompt = d / "prompt.md"
        prompt.write_bytes(review_prompt(p, a).encode("utf-8"))
        # Its own guarded step: a diff.patch that cannot be written never stops the review (diff_patch never raises).
        diff_patch(p, d)
        origin = ["--trigger", "landing"]
        session = os.environ.get("CLAUDE_CODE_SESSION_ID")
        if session:
            origin.extend(["--session", session])
        argv = [sys.executable, str(script), "--kind", "review", "--cwd", str(p["top"]), "--prompt-file", str(prompt),
                *origin,
                "--wait-lock", "%g" % (knob("LAND_BUILD_LOCK_CAP_S", LOCK_WAIT_CAP_S) / 60.0)]
        (d / "review.json").write_text(json.dumps({"argv": argv, "script": str(script), "top": str(p["top"]),
                                                   "base": p["base"], "tip": p["tip"]}), encoding="utf-8")
        # Detached so it outlives this process, with no console window on Windows (G#85); bytes in, nothing decoded.
        proc = subprocess.Popen([sys.executable, os.path.abspath(__file__), REVIEW_CHILD, str(d)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                cwd=str(p["top"]), creationflags=DETACHED_FLAGS, start_new_session=os.name != "nt")
    except Exception as e:  # the review is advisory: nothing about it may stop the landing
        print("CODEX REVIEW could not start (%s: %s) -- the landing goes on without a review" % (type(e).__name__, e))
        return None
    print("CODEX REVIEW started in the background (pid %d): codex-ask.py --kind review on %s..%s; its output goes "
          "to %s" % (proc.pid, p["base"][:7], p["tip"][:7], d))
    sys.stdout.flush()
    return {"proc": proc, "dir": d, "out": d / "codex-ask.out", "err": d / "codex-ask.err", "script": script,
            "prompt": prompt}


def codex_lines(path):
    """Every `CODEX-ASK ...` line in codex-ask's stdout (one per attempt), as matches."""
    try:
        rows = Path(path).read_bytes().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    return [m for m in (CODEX_ASK_LINE.match(r.strip()) for r in rows) if m]


def last_line(path):
    try:
        rows = [r.strip() for r in Path(path).read_bytes().decode("utf-8", "replace").splitlines() if r.strip()]
    except OSError:
        return ""
    return rows[-1] if rows else ""


def codex_finish(p, a):
    """Wait up to --codex-wait-min for the review and print what the main thread needs to adjudicate it. Its
    result never changes the exit code."""
    c = p.get("codex")
    if not c:
        return
    proc = c["proc"]
    # What the landing knows goes beside the review first, so --codex-result prints the verdict this landing would have
    # and owes a Claude review the same way: committed is True, False (nothing committed) or None (not known).
    try:
        landing_note(p)
    except OSError:
        pass
    try:
        proc.wait(timeout=a.codex_wait_min * 60)
    except subprocess.TimeoutExpired:
        # The line below sends the reader to --codex-result, which reads a live review by its review.alive: a child
        # that has not taken it yet (a wait of 0, a fast landing) would read as dead there.
        end = time.time() + 10
        while proc.poll() is None and alive(c["dir"]) is not True and time.time() < end:
            time.sleep(0.05)
        if proc.poll() is not None:
            codex_verdict(p, c, proc.returncode)
            return
        # It may yet end without a review (still no room at its bound, or the cap): landing.json above lets
        # --codex-result print the verdict this landing would have, and the ledger holds it as pending meanwhile.
        print("CODEX REVIEW still running after %g min (pid %d; it may be waiting in line behind other Codex calls), "
              "left running in the background: when it ends, the last line of %s reads `CODEX-ASK <call-id> <exit> "
              "answer=<path>` or `refused=...`. It can still end without a review, so once it ends, read its verdict "
              "with: python \"%s\" %s \"%s\"" % (a.codex_wait_min, proc.pid, c["out"], os.path.abspath(__file__),
                                                  CODEX_RESULT, c["dir"]))
        # Two conditions, the ordinary case first: land-build cannot tell whether closing mode is on, so no line may
        # read as saying it is (measured 2026-10-30).
        print("  Outside closing mode (the usual case): read that answer, check each point against the landed files, "
              "then record it with the command below")
        say_cmd(CALL_NOTE, outcome_cmd(c["script"], CALL_WORD))
        print("  If a wrap or departure has been requested (closing mode): record only that it is still running (pid "
              "%d, its line goes to %s) -- it is not stopped, and nothing is adjudicated for it now" % (proc.pid, c["out"]))
        claude_pending(p, c)
        return
    codex_verdict(p, c, proc.returncode)


def codex_verdict(p, c, rc):
    """The review's result lines once its child has ended with rc: RETURNED, NOT RUN, REFUSED, FAILED or UNKNOWN."""
    lines = codex_lines(c["out"])
    if not lines:
        print("CODEX REVIEW UNKNOWN: codex-ask exited %d without its `CODEX-ASK` line, so nothing says whether a "
              "review ran -- see %s and %s; the landing is unaffected" % (rc, c["out"], c["err"]))
        claude_owed(p, c, "UNKNOWN")
        return
    m = lines[-1]
    call_id, code, how, rest = m.group(1), int(m.group(2)), m.group(3), m.group(4).strip()
    if how == "answer" and code == 0 and rc == 0:
        landed = ("the tip this landing committed, byte for byte" if p.get("byte_checked") else
                  "NOT what this landing committed (it stopped before its byte check passed)")
        print("CODEX REVIEW RETURNED %s answer=%s" % (call_id, rest))
        print("  reviewed %s..%s, %s. Returned is not adjudicated." % (p["base"][:7], p["tip"][:7], landed))
        # Two conditions, the ordinary case first: land-build cannot tell whether closing mode is on, so no line may
        # read as saying it is (measured 2026-10-30: followed literally, the old first line would have skipped two
        # findings that reproduced).
        print("  Outside closing mode (the usual case): check each point against the landed files, fix forward what "
              "holds, tell the user one line per disagreement, then record it with the command below")
        say_cmd(OUTCOME_NOTE, outcome_cmd(c["script"], call_id))
        # Closing mode (once a wrap or departure has been requested, the session finishes it and starts no new
        # work): a late result supplies information and never authorizes development, so in closing mode it is
        # recorded, not adjudicated.
        print("  If a wrap or departure has been requested (closing mode): record only the call id %s and the answer "
              "path %s -- no adjudication, fix, landing or new run for it now" % (call_id, rest))
        claude_resolved(p, c, call_id, rest)
    elif how == "refused" and code == EXIT_CODEX_LOCKED:
        print("CODEX REVIEW NOT RUN: other Codex calls left codex-ask no room while it waited in line (--wait-lock), up "
              "to their own time bounds -- this landing has no review; to run it by hand: python %s --kind review --cwd "
              "\"%s\" --prompt-file \"%s\" --wait-lock %g" % (c["script"], p["top"], c["prompt"], LOCK_WAIT_CAP_S / 60))
        claude_owed(p, c, "NOT RUN")
    elif how == "refused":
        print("CODEX REVIEW REFUSED (codex-ask exit %d): %s -- the landing is unaffected"
              % (code, last_line(c["err"]) or rest.replace("_", " ")))
        claude_owed(p, c, "REFUSED")
    else:
        print("CODEX REVIEW FAILED %s (codex-ask exit %d, process rc %d): no usable answer; see %s -- the landing is "
              "unaffected" % (call_id, code, rc, c["err"]))
        claude_owed(p, c, "FAILED")


def read_rc(d):
    """The review child's exit code from <folder>/review.rc, or None while it has written none (or none readable)."""
    try:
        return int((Path(d) / "review.rc").read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def codex_result(d):
    """--codex-result <folder>: the verdict of a review that outlived its landing, the lines the landing would have
    printed; while it still runs, one line saying so. Read from the folder: review.json (what was reviewed),
    landing.json (whether the landing committed it), review.rc (written when the review ends), review.alive (held by
    the review child while it lives). No review.rc and no live child, or none that can be checked: UNKNOWN, exit 1,
    never "still running" (a killed child, or one from before review.alive, would otherwise read so forever)."""
    d = Path(d)
    try:
        spec = json.loads((d / "review.json").read_text(encoding="utf-8"))
        p = {"base": spec["base"], "tip": spec["tip"], "top": spec["top"]}
        script = spec["script"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print("CODEX REVIEW UNKNOWN: %s holds no readable review.json (%s)" % (d, e))
        if (d / "prompt.md").is_file():
            claude_owed({}, {"prompt": d / "prompt.md"}, "UNKNOWN")
        return 1
    try:
        landing = json.loads((d / "landing.json").read_text(encoding="utf-8"))
        p["byte_checked"] = landing.get("byte_checked")
        p["committed"] = landing.get("committed")     # None when not known: a Claude review is then owed
    except (OSError, ValueError, AttributeError):
        landing, p["byte_checked"] = {}, False
    c = {"out": d / "codex-ask.out", "err": d / "codex-ask.err", "script": script, "prompt": d / "prompt.md"}
    rc = read_rc(d)
    if rc is None:
        state = alive(d)
        if state:
            print("CODEX REVIEW still running: no result in %s yet (it may be waiting in line behind other Codex "
                  "calls); run this again once it ends" % d)
            return 0
        rc = read_rc(d)  # it may have ended between the two looks
    if rc is None:
        why = ("its review child no longer holds %s, so it ended without writing review.rc (killed, or crashed)"
               % REVIEW_ALIVE if state is False else "it has no %s to show whether its review child still runs (a "
               "folder from before land-build kept one, or one it cannot open)" % REVIEW_ALIVE)
        pid = landing.get("pid") if isinstance(landing, dict) else None
        print("CODEX REVIEW UNKNOWN: %s holds no review.rc and %s; nothing says whether a review ran -- see %s and "
              "%s%s" % (d, why, c["out"], c["err"], "" if pid is None else
                        " (landing.json names pid %s, not checked: a pid can be reused)" % pid))
        if (d / "prompt.md").is_file():
            claude_owed(p, c, "UNKNOWN")
        return 1
    codex_verdict(p, c, rc)
    return 0


def short(rev):
    return str(rev)[:7] if rev else "unknown"


def utc_stamp(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def reviews_cmd(top):
    return "python \"%s\" %s --repo \"%s\"" % (os.path.abspath(__file__), REVIEWS_OWED, top)


def record_cmd(entry, top):
    """The --claude-review command, alone on its line, its outcome the placeholder OUTCOME: `changed|nothing-new`
    pasted into bash ran a pipe and recorded "changed", and an explanation after the command on its line was a bash
    syntax error. Pasted as it stands it is refused (exit 2, nothing written)."""
    return "python \"%s\" %s \"%s\" %s --repo \"%s\" --note \"...\"" % (
        os.path.abspath(__file__), CLAUDE_REVIEW, entry, OUTCOME_WORD, top)


def outcome_cmd(script, call_id):
    """codex-ask's --outcome command, alone on its line: the script path quoted, the outcome the placeholder OUTCOME
    (codex-ask refuses it as pasted, and CALL_ID too, an unknown id)."""
    return "python \"%s\" --outcome %s %s --note \"...\"" % (script, call_id, OUTCOME_WORD)


def say_cmd(note, cmd):
    """A command to paste, on its own line after the line that says what to write in place of its placeholders: that
    line is a bash comment, so the command line, or both lines, pasted whole into bash run the command alone."""
    if "%s" in note:
        # It runs after the landing's commits: a printed hint must never change the exit code, nor stop the
        # resolution recorded after it. A codex-ask.py older than the constant (reinstalling it updates it) says so.
        try:
            meaning = _opinion_outcome_meaning()
        except Exception as e:  # noqa: BLE001
            meaning = ("what changed and nothing-new mean is unavailable: %s; reinstalling codex-ask.py updates it"
                       % ("the codex-ask.py found lacks OPINION_OUTCOME_MEANING" if isinstance(e, RuntimeError)
                          else "codex-ask.py could not be read (%s: %s)" % (type(e).__name__, e)))
        note = note % meaning
    print("    " + note)
    print("    " + cmd)


def landing_note(p):
    """landing.json beside the review's files: whether the landing committed (True, False for nothing committed, None
    for not known) and byte-checked it, and the review child's pid, so --codex-result decides as the landing would.
    Raises OSError when it cannot be written."""
    c = p["codex"]
    (c["dir"] / "landing.json").write_text(json.dumps({"byte_checked": bool(p.get("byte_checked")),
                                                       "committed": p.get("committed"), "pid": c["proc"].pid}),
                                           encoding="utf-8")


def landing_progress(p, what):
    """landing.json rewritten as the landing moves on (its commit, its byte check), for --codex-result should this
    process die before codex_finish writes it. Nothing when no review started; a failure is one line. Never raises."""
    if not p.get("codex"):
        return
    try:
        landing_note(p)
    except Exception as e:  # noqa: BLE001 -- the review is advisory
        try:
            print("REVIEW landing.json NOT WRITTEN at %s (%s: %s): if this landing stops before it reads its Codex "
                  "review, --codex-result cannot tell that it committed" % (what, type(e).__name__, e))
        except Exception:  # noqa: BLE001
            pass


def claude_insure(p):
    """Right after land()'s commit, before any post-commit work (the post-commit hook, the byte check, the removal and
    the verify, which can take 50 minutes): landing.json says committed, and the review's ledger entry gets
    pending.json, so a landing killed or raising before codex_finish still leaves its review listed (--reviews-owed)
    and read by --codex-result, which makes it owed or resolved. Not a `finally`: a killed process runs none. The
    entry it wrote is p["insured"]: codex_finish then settles it itself (claude_owed, claude_pending, claude_resolved).
    Nothing when no review started; silent when written; a failure is one line. Never raises."""
    c = p.get("codex")
    if not c:
        return
    landing_progress(p, "the commit")
    try:
        temp = Path(c["prompt"]).parent
        entry = ledger_entry(p, temp)
        if entry_state(entry)[0] is None:
            now = time.time()
            write_json(entry / PENDING_JSON, {"base": p.get("base"), "tip": p.get("tip"), "temp": str(temp),
                                              "top": str(p["top"]), "pending_at": utc_stamp(now),
                                              "pending_epoch": now})
            p["insured"] = entry
    except Exception as e:  # noqa: BLE001 -- the review is advisory
        try:
            print("CLAUDE REVIEW PENDING NOT RECORDED at the commit (%s: %s): until this landing reads how its Codex "
                  "review ended, no ledger entry holds it; should it stop first, name %s for the next session by hand"
                  % (type(e).__name__, e, Path(c["prompt"]).parent))
        except Exception:  # noqa: BLE001
            pass


def ledger_root(top):
    """<git common dir>/land-build-reviews: the Claude reviews a repository's landings owe, one entry per review, shared
    by its worktrees and in no tracked tree (as batch_root); never the temp dir, which a disk cleanup empties."""
    d = Path(out(git(top, "rev-parse", "--git-common-dir")))
    return (d if d.is_absolute() else Path(top) / d) / REVIEWS_DIR


def write_atomic(path, data):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(str(tmp), str(path))


def ledger_entry(p, temp):
    """The ledger entry of the review whose temp folder is `temp` (it takes that folder's name), holding a copy of its
    prompt.md and diff.patch: the FULL `git diff base tip`, also past CODEX_DIFF_MAX where the prompt holds only the
    --stat form (the reviewer has no shell to run git). Each is written once. Raises when one cannot be written."""
    temp = Path(temp)
    entry = ledger_root(p["top"]) / temp.name
    entry.mkdir(parents=True, exist_ok=True)
    if not (entry / "prompt.md").is_file():
        write_atomic(entry / "prompt.md", (temp / "prompt.md").read_bytes())
    if not (entry / "diff.patch").is_file():
        src = temp / "diff.patch"      # codex_start writes it; a folder from before it did is diffed now
        write_atomic(entry / "diff.patch", src.read_bytes() if src.is_file() else
                     git(p["top"], "diff", "--no-color", "--no-ext-diff", p["base"], p["tip"]).stdout)
    return entry


def entry_state(e):
    """(state, record) of a ledger entry: "done" (done.json), "owed" (owed.json), "lost" (pending.json whose temp
    folder is gone, so how its Codex review ended can never be read: owed, like a review that gave no answer),
    "pending" (pending.json), or (None, {}) when it holds none of them. Raises when its record is not a JSON object."""
    for name, state in ((DONE_JSON, "done"), (OWED_JSON, "owed"), (PENDING_JSON, "pending")):
        if (e / name).is_file():
            rec = json.loads((e / name).read_text(encoding="utf-8"))
            if not isinstance(rec, dict):
                raise TypeError("its %s is not a JSON object" % name)
            if state == "pending" and not (rec.get("temp") and os.path.isdir(str(rec.get("temp")))):
                state = "lost"
            return state, rec
    return None, {}


def no_ledger(span, prompt, temp, why):
    """The owed review's three lines when no ledger entry holds it: named by hand for the next session. The reviewer
    reads the temp folder's prompt.md AND its diff.patch, the full diff: past CODEX_DIFF_MAX the prompt holds only the
    --stat form."""
    diff = Path(temp) / "diff.patch"
    print("CLAUDE REVIEW OWED: no Codex answer for %s, so one Claude reviewer reads this change instead (its prompt: "
          "%s); %s, so it is in no ledger: --reviews-owed will not list it, and it must be named for the next session "
          "by hand" % (span, prompt, why))
    print("  Outside closing mode (the usual case): start ONE reviewer with the Agent tool (subagent_type "
          "\"lean-reader\", model \"opus\"), told to read %s and the landed files they name and to return each "
          "defect with file:line evidence, its brief's first line `Route: Claude -- review owed: no Codex answer`; "
          "check each point against the landed files, fix forward what holds, tell the "
          "user one line per disagreement (there is no ledger entry to record it in)"
          % ("%s and %s (the full diff)" % (prompt, diff) if diff.is_file() else
             "%s (beside it is no diff.patch: where the prompt names only the changed paths, the reviewer reads them as "
             "landed)" % prompt))
    print("  If a wrap or departure has been requested (closing mode): name it for the next session by hand (%s): it is "
          "in no ledger" % temp)


def claude_owed(p, c, why):
    """A started Codex review ended with no usable answer (why: NOT RUN, REFUSED, FAILED or UNKNOWN), so one Claude
    reviewer is owed instead: its ledger entry (ledger_entry) gets owed.json, and three lines say so right after the
    Codex line. Not when the landing is KNOWN to have committed nothing (p["committed"] is False): its re-landing starts
    its own review. Committed, or not known, owes one: a missing review is the silent direction. Written once: an entry
    already owed keeps its record, a pending one becomes owed, a done one owes nothing. With no repo (no readable
    review.json) or no writable entry, the lines name the temp folder and say it is in no ledger. It never raises and
    changes no exit code: the review is advisory, and nothing about it may stop a landing."""
    try:
        temp = Path(c["prompt"]).parent
        if p.get("committed") is False:
            print("NO CLAUDE REVIEW OWED: this landing committed nothing; its re-landing starts its own review")
            clear_committed_nothing(p, temp)
            return
        span = ("%s..%s" % (short(p.get("base")), short(p.get("tip"))) if p.get("base") or p.get("tip") else
                "an unknown range")
        if not p.get("top"):
            no_ledger(span, c["prompt"], temp, "its review.json cannot be read, so its repo is unknown")
            return
        try:
            entry = ledger_entry(p, temp)
            state, rec = entry_state(entry)
            if state == "done":
                print("CLAUDE REVIEW RECORDED earlier in %s (%s): no Claude review is owed for %s"
                      % (entry, rec.get("outcome"), span))
                return
            if state != "owed":
                now = time.time()
                write_json(entry / OWED_JSON, {"base": p.get("base"), "tip": p.get("tip"), "why": why,
                                               "owed_at": utc_stamp(now), "owed_epoch": now, "temp": str(temp),
                                               "top": str(p["top"])})
        except Exception as e:  # noqa: BLE001 -- said on the line, never raised
            no_ledger(span, c["prompt"], temp, "its ledger entry could not be written (%s: %s)" % (type(e).__name__, e))
            return
        retire_insurance(p, entry)
        print("CLAUDE REVIEW OWED: no Codex answer for %s, so one Claude reviewer reads this change instead (its entry: "
              "%s, holding prompt.md and diff.patch)" % (span, entry))
        # Two conditions, the ordinary case first, as after RETURNED: land-build cannot tell whether closing mode is on,
        # so no line may read as saying it is (measured 2026-10-30).
        print("  Outside closing mode (the usual case): start ONE reviewer with the Agent tool (subagent_type "
              "\"lean-reader\", model \"opus\"), told to read %s and %s and the landed files they name and to return "
              "each defect with file:line evidence, its brief's first line `Route: Claude -- review owed: no Codex "
              "answer`; check each point against the landed files, fix forward what holds, "
              "tell the user one line per disagreement, then record it with the command below"
              % (entry / "prompt.md", entry / "diff.patch"))
        say_cmd(OUTCOME_NOTE, record_cmd(entry, p["top"]))
        print("  If a wrap or departure has been requested (closing mode): record only that the review is owed (%s); "
              "%s lists it for the next session" % (entry, reviews_cmd(p["top"])))
    except Exception as e:  # noqa: BLE001 -- the review is advisory
        try:
            print("CLAUDE REVIEW OWED: no Codex answer, and this landing could not set up the Claude review (%s: %s); "
                  "start ONE reviewer on the review folder's prompt.md by hand" % (type(e).__name__, e))
        except Exception:  # noqa: BLE001
            pass


def claude_pending(p, c):
    """A review still running at the landing's bound: its ledger entry gets pending.json, so the review is never lost
    while it runs (--reviews-owed lists it with the --codex-result that reads its end, which makes it owed or done).
    Nothing for a landing that committed nothing. Never raises."""
    try:
        if p.get("committed") is False:
            return
        temp = Path(c["prompt"]).parent
        entry = ledger_entry(p, temp)
        if entry_state(entry)[0] is None:
            now = time.time()
            write_json(entry / PENDING_JSON, {"base": p.get("base"), "tip": p.get("tip"), "temp": str(temp),
                                              "top": str(p["top"]), "pending_at": utc_stamp(now),
                                              "pending_epoch": now})
        print("CLAUDE REVIEW PENDING: %s holds this review until --codex-result reads how it ended (no answer makes it "
              "owed); %s lists it meanwhile" % (entry, reviews_cmd(p["top"])))
    except Exception as e:  # noqa: BLE001 -- the review is advisory
        try:
            print("CLAUDE REVIEW PENDING NOT RECORDED (%s: %s): no ledger entry holds this review; name %s for the next "
                  "session by hand" % (type(e).__name__, e, Path(c["prompt"]).parent))
        except Exception:  # noqa: BLE001
            pass


def retire_insurance(p, entry):
    """The landing has written owed.json into the entry claude_insure made pending at its commit: pending.json goes,
    as an entry owed without one holds only owed.json, prompt.md and diff.patch. Only in the landing that wrote it
    (p["insured"]); --codex-result keeps a pending entry's pending.json beside its owed.json. Never raises."""
    if p.get("insured") is None or Path(p["insured"]) != Path(entry):
        return
    try:
        (Path(entry) / PENDING_JSON).unlink()
    except OSError:
        pass                # owed.json is read first: the entry is owed either way


def drop_insurance(p, entry):
    """Codex RETURNED to the landing itself, so the entry claude_insure made pending at its commit owes nothing and
    goes, files then folder (pending.json last), as if never written: a landing that waited for its answer leaves no
    entry. True when it is gone; False (the caller writes done.json) when it was not this landing's or could not be
    removed. Never raises."""
    if p.get("insured") is None or Path(p["insured"]) != Path(entry):
        return False
    try:
        for name in sorted(os.listdir(str(entry)), key=lambda n: n == PENDING_JSON):
            os.unlink(str(Path(entry) / name))
        os.rmdir(str(entry))
        return True
    except OSError:
        return False


def clear_committed_nothing(p, temp):
    """The landing is known to have committed nothing, yet the ledger may hold an entry for its review (owed or pending:
    --codex-result read while the landing ran, when whether it committed was not known yet): done.json, outcome
    committed-nothing, so it is no longer listed. An entry already holding done.json is never written over. Nothing
    with no entry. One line either way; never raises."""
    try:
        if not p.get("top"):
            return
        entry = ledger_root(p["top"]) / Path(temp).name
        # entry_state reads done.json first: an entry holding one is "done", never written over.
        if not entry.is_dir() or entry_state(entry)[0] not in ("owed", "pending", "lost"):
            return
        now = time.time()
        write_json(entry / DONE_JSON, {"outcome": "committed-nothing", "recorded_at": utc_stamp(now),
                                       "recorded_epoch": now})
        print("CLAUDE REVIEW CLEARED: %s held this review, and its landing committed nothing (done.json, outcome "
              "committed-nothing): it is no longer listed" % entry)
    except Exception as e:  # noqa: BLE001 -- the review is advisory
        try:
            print("CLAUDE REVIEW entry for this review could not be cleared (%s: %s): %s may still list it"
                  % (type(e).__name__, e, reviews_cmd(p.get("top"))))
        except Exception:  # noqa: BLE001
            pass


def claude_resolved(p, c, call_id, answer):
    """Codex RETURNED: an entry pending for this review, or owed too early (an UNKNOWN read before it ended), is
    resolved by Codex: done.json, outcome codex-returned, with the call id; the pending entry this landing made at its
    commit (claude_insure) is removed instead (drop_insurance). Nothing where no entry exists. Never raises."""
    try:
        if not p.get("top"):
            return
        entry = ledger_root(p["top"]) / Path(c["prompt"]).parent.name
        if not entry.is_dir() or entry_state(entry)[0] not in ("owed", "pending", "lost"):
            return
        if entry_state(entry)[0] == "pending" and drop_insurance(p, entry):
            return
        now = time.time()
        write_json(entry / DONE_JSON, {"outcome": "codex-returned", "call_id": call_id, "answer": answer,
                                       "recorded_at": utc_stamp(now), "recorded_epoch": now})
        print("CLAUDE REVIEW RESOLVED by Codex: %s (call %s) -- no Claude review is owed for it" % (entry, call_id))
    except Exception as e:  # noqa: BLE001 -- the review is advisory
        try:
            print("CLAUDE REVIEW entry for this review could not be resolved (%s: %s): %s may still list it"
                  % (type(e).__name__, e, reviews_cmd(p.get("top"))))
        except Exception:  # noqa: BLE001
            pass


def ledger_scan(root):
    """(owed, pending, unreadable) of a ledger: owed and pending [(epoch, entry, record, line)], oldest first, owed
    holding "lost" entries too; unreadable [(entry, why)]. Anything ONE entry raises lists it as unreadable and never
    hides the rest. A ledger not made yet is empty; one that cannot be listed raises OSError."""
    try:
        names = os.listdir(str(root))
    except FileNotFoundError:
        return [], [], []
    owed, pending, unreadable = [], [], []
    for name in sorted(names):
        e = Path(root) / name
        try:
            if not e.is_dir():
                continue
            state, rec = entry_state(e)
            if state is None:
                raise ValueError("it holds no %s, %s or %s" % (OWED_JSON, PENDING_JSON, DONE_JSON))
            if state == "done":
                continue
            t = rec.get("owed_epoch") if state == "owed" else rec.get("pending_epoch")
            t = t if isinstance(t, (int, float)) and not isinstance(t, bool) else None
            line = "  %s  %s..%s  %s  %s" % (e, short(rec.get("base")), short(rec.get("tip")),
                                             {"owed": str(rec.get("why") or "?"), "lost": "VERDICT LOST",
                                              "pending": "PENDING"}[state],
                                             "%.1f h ago" % ((time.time() - t) / 3600.0) if t is not None else
                                             "age unknown")
            if state == "pending":
                line += " -- read its verdict: python \"%s\" %s \"%s\"" % (os.path.abspath(__file__), CODEX_RESULT,
                                                                           rec.get("temp"))
            (pending if state == "pending" else owed).append((t or 0, e, rec, line))
        except Exception as x:  # noqa: BLE001 -- one bad entry is listed, never hides the rest
            unreadable.append((e, "%s: %s" % (type(x).__name__, x)))
    owed.sort(key=lambda r: (r[0], str(r[1])))
    pending.sort(key=lambda r: (r[0], str(r[1])))
    return owed, pending, unreadable


def owed_notice(p):
    """Before the review starts, on a landing and a --dry-run: one line when this repo's ledger holds Claude reviews
    owed or pending by earlier landings, none when it holds none. Never raises, never refuses, changes no exit code."""
    try:
        owed, pending, unreadable = ledger_scan(ledger_root(p["top"]))
    except Exception as e:  # noqa: BLE001 -- an informational line only
        print("CLAUDE REVIEWS STILL OWED: could not be checked (%s: %s) -- %s"
              % (type(e).__name__, e, reviews_cmd(p.get("top"))))
        return
    n = len(owed) + len(pending)
    if n or unreadable:
        print("CLAUDE REVIEWS STILL OWED: %d earlier landing(s) in this repo%s%s -- %s" % (
            n, " (%d of them pending: Codex was still running at the landing's bound)" % len(pending) if pending else
            "", "; %d ledger entr%s unreadable" % (len(unreadable), "y" if len(unreadable) == 1 else "ies")
            if unreadable else "", reviews_cmd(p["top"])))


def main_checkout(repo):
    """The main checkout of `repo` (default: the current directory), run from it or from any of its worktrees."""
    here = Path(out(git(repo or os.getcwd(), "rev-parse", "--show-toplevel")))
    return Path(worktrees(here)[0]["path"])


def committed_nothing(p):
    """land() raised Refused (70) or UndoFailed (73) before its commit was made: KNOWN to have committed nothing. A raise
    before land() started leaves no flag (no review started), and one after the commit keeps land()'s True."""
    if "committed" in p and p["committed"] is None:
        p["committed"] = False


def claude_review(argv):
    """--claude-review <entry> OUTCOME [--repo R] [--note "..."]: the owed Claude review's outcome, recorded."""
    ap = argparse.ArgumentParser(prog="land-build.py %s" % CLAUDE_REVIEW,
                                 description="Record the outcome of the Claude review a landing owes.")
    ap.add_argument(CLAUDE_REVIEW, dest="entry", required=True, metavar="ENTRY",
                    help="the ledger entry its CLAUDE REVIEW OWED line names (or its name, in --repo's ledger)")
    ap.add_argument("outcome", metavar=OUTCOME_WORD, help="changed or nothing-new")
    ap.add_argument("--repo", help="the main checkout whose ledger holds ENTRY (default: the current directory's)")
    ap.add_argument("--note", default="", help="one line: what the review found, or why nothing")
    a = ap.parse_args(argv)
    if a.outcome == OUTCOME_WORD:
        print("REFUSED: %s is the printed command's placeholder: write changed or nothing-new in its place; nothing was "
              "recorded" % OUTCOME_WORD)
        return EXIT_USAGE
    if a.outcome not in CLAUDE_OUTCOMES:
        print("REFUSED: the outcome is %r; it is changed or nothing-new" % a.outcome)
        return EXIT_USAGE
    e = Path(a.entry)
    if not e.is_absolute():
        try:
            e = ledger_root(main_checkout(a.repo)) / a.entry
        except (Refused, OSError, IndexError) as x:
            print("REFUSED: %s names no ledger entry: no repo's ledger could be read (%s)" % (a.entry, x))
            return EXIT_USAGE
    try:
        state, rec = entry_state(e)
    except Exception as x:  # noqa: BLE001 -- a malformed record is refused, never recorded over
        print("REFUSED: %s holds a record that cannot be read (%s: %s)" % (e, type(x).__name__, x))
        return EXIT_USAGE
    if state == "done":
        print("REFUSED: %s already holds %s: this Claude review is recorded, once" % (e, DONE_JSON))
        return EXIT_USAGE
    if state == "pending":
        print("REFUSED: %s is pending: its Codex review had not ended at the landing's bound; read how it ended first: "
              "python \"%s\" %s \"%s\"" % (e, os.path.abspath(__file__), CODEX_RESULT, rec.get("temp")))
        return EXIT_USAGE
    if state not in ("owed", "lost"):
        print("REFUSED: %s holds no %s, so no Claude review is owed there (its CLAUDE REVIEW OWED line names the "
              "ledger entry)" % (e, OWED_JSON))
        return EXIT_USAGE
    now = time.time()
    try:
        write_json(e / DONE_JSON, {"outcome": a.outcome, "note": a.note, "recorded_at": utc_stamp(now),
                                   "recorded_epoch": now})
    except OSError as x:
        print("CLAUDE REVIEW NOT RECORDED: %s could not be written (%s)" % (e / DONE_JSON, x))
        return EXIT_UNKNOWN
    print("CLAUDE REVIEW RECORDED %s %s" % (e, a.outcome))
    return 0


def reviews_owed(argv):
    """--reviews-owed [--repo R]: the Claude reviews this repo's ledger still holds, owed then pending."""
    ap = argparse.ArgumentParser(prog="land-build.py %s" % REVIEWS_OWED,
                                 description="List the Claude reviews this repo's landings still owe.")
    ap.add_argument(REVIEWS_OWED, action="store_true", required=True)
    ap.add_argument("--repo", help="the checkout (default: the main checkout of the current directory)")
    a = ap.parse_args(argv)
    try:
        top = main_checkout(a.repo)
        root = ledger_root(top)
    except (Refused, OSError, IndexError) as e:
        print("CLAUDE REVIEWS OWED UNKNOWN: no checkout to ask about (%s)" % e)
        return EXIT_UNKNOWN
    try:
        owed, pending, unreadable = ledger_scan(root)
    except OSError as e:
        print("CLAUDE REVIEWS OWED UNKNOWN: the ledger %s cannot be listed (%s), so nothing says whether a Claude "
              "review is owed" % (root, e))
        return EXIT_UNKNOWN
    print("CLAUDE REVIEWS OWED: %d for %s (ledger %s)" % (len(owed), top, root))
    for row in owed:
        print(row[3])
    if owed:
        print("  each: start ONE reviewer on the entry's prompt.md and diff.patch, adjudicate, then record it with the "
              "command below")
        say_cmd(ENTRY_NOTE, record_cmd("<entry>", top))
    if pending:
        print("CLAUDE REVIEWS PENDING: %d whose Codex review was still running at its landing's bound (no answer makes "
              "it owed):" % len(pending))
        for row in pending:
            print(row[3])
    for e, why in unreadable:
        print("  unreadable ledger entry, not counted: %s (%s)" % (e, why))
    return 0


def wsl_bash(path, system_root=None):
    """True for a bash.exe that starts WSL: one under the Windows directory (System32, Sysnative, SysWOW64) or an app
    execution alias in a WindowsApps folder. It runs the command in WSL's own Linux filesystem, not in this checkout,
    so it is never the verify's bash, even when it is the only bash on PATH."""
    p = ntpath.normcase(ntpath.normpath(path))
    windir = ntpath.normcase(ntpath.normpath(system_root or os.environ.get("SystemRoot") or "C:\\Windows"))
    return p.startswith(windir.rstrip("\\") + "\\") or "\\windowsapps\\" in p


def find_bash(exec_path, on_path, isfile=os.path.isfile, system_root=None):
    """The bash a Windows verify runs through, as (bash, dirs, note): dirs go first on its PATH, note says why it is
    not Git's launcher; (None, [], "") when there is none. exec_path is `git --exec-path` (<root>/mingw64/libexec/
    git-core), on_path the bash PATH resolves (shutil.which), either one empty when unknown.
    The Git installs they sit in are searched first for Git's launcher <root>/bin/bash.exe, which puts Git's mingw64/bin
    and usr/bin on PATH itself: measured on one machine 2026-11-09 from PowerShell, whose PATH holds neither, it ran
    `tr` and `grep` inside -c where <root>/usr/bin/bash.exe exited 127 (`tr: command not found`). Then for
    <root>/usr/bin/bash.exe, given those two folders first on its PATH; then for the bash on PATH itself (a shim).
    WSL's bash (wsl_bash) is never taken, and neither is a relative path."""
    roots = []
    if exec_path:
        ep = ntpath.normpath(exec_path)
        if [x.lower() for x in ep.split("\\")[-2:]] == ["libexec", "git-core"]:
            roots.append(ntpath.dirname(ntpath.dirname(ntpath.dirname(ep))))
    if on_path:
        d = ntpath.dirname(ntpath.normpath(on_path))
        if ntpath.basename(d).lower() == "bin":
            r = ntpath.dirname(d)
            roots.append(ntpath.dirname(r) if ntpath.basename(r).lower() == "usr" else r)
    found = [(ntpath.join(r, "bin", "bash.exe"), [], "") for r in roots]
    found += [(ntpath.join(r, "usr", "bin", "bash.exe"), [ntpath.join(r, "mingw64", "bin"), ntpath.join(r, "usr", "bin")],
               "%s is absent: this one, with %s and %s put first on its PATH" % (
                   ntpath.join(r, "bin", "bash.exe"), ntpath.join(r, "mingw64", "bin"), ntpath.join(r, "usr", "bin")))
              for r in roots]
    if on_path:
        found.append((ntpath.normpath(on_path), [], "the bash on PATH"))
    for bash, dirs, note in found:
        if ntpath.isabs(bash) and not wsl_bash(bash, system_root) and isfile(bash):
            return bash, dirs, note
    return None, [], ""


def verify_shell(top):
    """How the verify runs: {"kind": "bash", "cmd" or "sh", "label": what the dry run and the VERIFY: line name,
    "bash": Git's bash on Windows, "dirs": folders put first on its PATH}. Windows without a usable Git bash keeps
    cmd.exe (check_verify refuses what cmd.exe would split); elsewhere the platform shell, /bin/sh, as before."""
    if os.name != "nt":
        return {"kind": "sh", "label": "/bin/sh", "bash": None, "dirs": []}
    bash, dirs, note = None, [], ""
    if not (os.environ.get("LAND_BUILD_TEST") == "1" and os.environ.get(NO_GIT_BASH) == "1"):
        bash, dirs, note = find_bash(out(git(top, "--exec-path", check=False)), shutil.which("bash"))
    if not bash:
        return {"kind": "cmd", "label": "cmd.exe (no Git for Windows bash found)", "bash": None, "dirs": []}
    return {"kind": "bash", "label": bash + (" (%s)" % note if note else ""), "bash": bash, "dirs": dirs}


# Git's bash cuts a quoted -c argument off past about 8,190 characters and runs what is left (measured 2026-11-09:
# 8,186 ran in full, 8,216 did not, so "echo ok<spaces>&& exit 7" exited 0; git-for-windows/git#6516; a Codex
# review the same day). Refused below that, with room to spare.
VERIFY_MAX_CHARS = 8000


def check_verify(verify, shell):
    """Refused before anything changes: a verify its shell would not run as written."""
    if len(win_cmdline([verify])) > VERIFY_MAX_CHARS and shell["kind"] == "bash":
        raise Refused("the verify is %d characters long, and Git's bash (%s) cuts a command longer than about 8,190 "
                      "characters off and runs the rest, which can read as a pass: put the commands in a script and "
                      "pass --verify \"bash <script>\"" % (len(verify), shell["bash"]))
    if shell["kind"] == "bash" and "\\" in verify:
        raise Refused("the verify \"%s\" holds a backslash, and it runs through Git's bash (%s), which reads a "
                      "backslash as an escape (python scripts\\x.py runs python scriptsx.py): write the path with "
                      "forward slashes (scripts/x.py)" % (verify, shell["bash"]))
    if shell["kind"] == "cmd" and ("'" in verify or "&&" in verify):
        raise Refused("the verify \"%s\" holds a single quote or &&, and with no Git for Windows bash found it would "
                      "run through cmd.exe, which would split it (cmd.exe reads ' as an ordinary character and splits "
                      "at && itself, so bash -c 'a && b' runs bash -c 'a, then b'): install Git for Windows, or put "
                      "the commands in a script and pass --verify \"<script>\"" % verify)


def win_cmdline(args):
    """A Windows command line with EVERY argument in double quotes (backslashes before a quote, or at the end, doubled:
    the MSVCRT rules, which Git's bash reads too). subprocess quotes only an argument holding a space or a tab, and
    Git's bash (an MSYS program) reads a bare one its own way: measured 2026-11-09, `*.py` arrived globbed, `it's` as
    `its` and `~` as /c/Users/<u>, while every one of 25 strings quoted this way arrived byte-identical."""
    parts = []
    for arg in args:
        arg = re.sub(r'(\\*)"', lambda m: m.group(1) * 2 + '\\"', arg)
        parts.append('"%s"' % re.sub(r"(\\+)$", lambda m: m.group(1) * 2, arg))
    return " ".join(parts)


def run_verify(verify, shell, cwd, capture=False):
    """The verify's exit code: on Windows through Git's bash as `bash -c <verify>`, so && ; and quotes mean what they
    mean in bash; through cmd.exe or /bin/sh (shell=True) otherwise. capture=True returns the CompletedProcess with
    its stdout and stderr as bytes (the pre-verify's, whose tail a refusal shows) instead of letting them through."""
    if shell["kind"] != "bash":
        r = subprocess.run(verify, shell=True, cwd=cwd, capture_output=capture)
        return r if capture else r.returncode
    env = dict(os.environ)
    if shell["dirs"]:
        env["PATH"] = os.pathsep.join(shell["dirs"] + [os.environ.get("PATH", "")])
    # MSYS=noglob makes Git's bash read its command line with another parser, which splits win_cmdline's \" (measured
    # 2026-11-09: `echo "a b"` ran as `echo a`; a Codex review the same day). Every argument is quoted, so
    # nothing is globbed without it; the rest of MSYS is kept.
    msys = [t for t in env.get("MSYS", "").split() if t != "noglob"]
    if msys:
        env["MSYS"] = " ".join(msys)
    else:
        env.pop("MSYS", None)
    r = subprocess.run(win_cmdline([shell["bash"], "-c", verify]), cwd=cwd, env=env, capture_output=capture)
    return r if capture else r.returncode


def machine_load():
    """(module, None), or (None, why it could not be loaded). Never raises."""
    path = MACHINE_LOAD
    if os.environ.get("LAND_BUILD_TEST") == "1" and os.environ.get("LAND_BUILD_MACHINE_LOAD"):
        path = Path(os.environ["LAND_BUILD_MACHINE_LOAD"])
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("machine_load", str(path))
        if spec is None or spec.loader is None:
            raise ImportError("no module at %s" % path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod, None
    except Exception as e:  # noqa: BLE001 -- said as a reading that could not be made, never as room
        return None, "%s could not be loaded: %s: %s" % (path, type(e).__name__, e)


def check_memory(a):
    """The memory check before any tier. Return True after waiting so the landing checks its plan again.
    A landing that runs no verify and no pre-verify starts no tier and is not checked."""
    if not (a.verify or a.pre_verify):
        return
    mod, why = machine_load()
    if getattr(a, "wait_for_room", None) is not None:
        wait_for_room(mod, why, a.wait_for_room)
        return True
    verdict = None
    if mod is not None:
        try:
            verdict, line = mod.check_headroom("this landing's test tiers")
        except Exception as e:  # noqa: BLE001
            why = "machine_load.check_headroom raised %s: %s" % (type(e).__name__, e)
    if verdict is None:
        print("MEMORY: could not be read (%s), so nothing says there is room for this landing's test tiers; not "
              "blocking on it" % why)
        return
    print("MEMORY: " + line)
    if verdict == "LOW":
        raise HeadroomLow("the machine is short of memory (the MEMORY line above), so this landing does not start "
                          "its test tiers; nothing changed, and the worktree and branch are kept. Land again once "
                          "there is room")


def wait_for_room(mod, why, minutes):
    """Read headroom at a fixed interval until it passes twice in a row or the time runs out."""
    deadline = time.monotonic() + minutes * 60
    interval = knob("LAND_BUILD_ROOM_POLL_S", ROOM_POLL_S)
    passes = 0
    while True:
        verdict = None
        if mod is not None:
            try:
                verdict, line = mod.check_headroom("this landing's test tiers")
            except Exception as e:  # noqa: BLE001
                why = "machine_load.check_headroom raised %s: %s" % (type(e).__name__, e)
        if verdict is None:
            line = "could not be read (%s)" % why
        # An unreadable sample is not a passing one when the caller asked to wait for room.
        line = line.replace("not blocking on it", "waiting for two passing reads")
        passes = passes + 1 if verdict == "PASS" else 0
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        if passes >= 2:
            print("MEMORY: " + line, flush=True)
            return
        delay = min(interval, remaining)
        print("MEMORY WAIT: %s; %d/2 passing reads; checking again in %g seconds (%g seconds left)"
              % (line, passes, delay, remaining), flush=True)
        time.sleep(delay)
        if time.monotonic() >= deadline:
            break
    print("MEMORY: " + line, flush=True)
    raise HeadroomLow("--wait-for-room %g: the time limit expired before two passing reads in a row; "
                      "nothing changed, and the worktree and branch are kept. Land again once there is room"
                      % minutes)


def say_tier(what):
    """One TIER LOCK: line when another test tier holds the machine-wide lock, so a wait is not read as a hang."""
    mod, _ = machine_load()
    if mod is None:
        return
    try:
        line = mod.holder_line()
    except Exception:  # noqa: BLE001 -- an informational line only
        return
    if line:
        print("TIER LOCK: %s; %s waits its turn if it runs a test tier" % (line, what))
        sys.stdout.flush()


def red_before(top):
    """(machine_load module, the main checkout's last-tier record) when that record is not green, read before the
    verify writes a newer one; else None. Never raises."""
    mod, _ = machine_load()
    if mod is None:
        return None
    try:
        rec = mod.last_record(str(top))
        return (mod, rec) if rec is not None and mod.tier_verdict(rec) != mod.GREEN else None
    except Exception:  # noqa: BLE001 -- an informational line only
        return None


def _suite_name(name):
    return str(name).split(" (")[0]     # "tests/x.py (TIMED OUT)" is the suite tests/x.py


NOT_THIS_VERIFY = "  the latest last-tier record is not shown to be this verify's: "


def not_this_verify(mod, now, since):
    """Why the newer record `now` is not shown to be this verify's, or None when it is: it started at or after
    `since` (when this landing started its verify) and is not another session's (A RED THAT CAME BEFORE THE
    LANDING)."""
    t = now.get("started_epoch")
    if not isinstance(t, (int, float)) or isinstance(t, bool) or since is None:
        return "it holds no start time to compare with this verify's"
    if t < since:
        return "it started before this verify did"
    if mod.ownership(now) == mod.OTHER:
        return "it is another session's tier"
    return None


def say_red_before(before, top, since=None):
    """After VERIFY FAILED: what the project's last tier already had red before this landing (A RED THAT CAME
    BEFORE THE LANDING), and, when this verify wrote a newer record, which of its red suites were red before.
    since: time.time() when this landing started its verify."""
    if before is None:
        return
    mod, rec = before
    try:
        print("ALREADY RED BEFORE THIS LANDING: the last tier here (%s on %s, %s, ended %s) had red: %s -- a suite "
              "red there is not this landing's doing" % (mod.tier_verdict(rec), mod.short_sha(rec), mod.tier_name(rec),
                                                        mod.ended_text(rec), mod.failing_text(rec)))
        now = mod.last_record(str(top))
        if now is None or now.get("id") == rec.get("id"):
            return
        why = not_this_verify(mod, now, since)
        if why:
            print("%s%s on %s (%s, ended %s): %s; so its red suites are not split into this verify's here"
                  % (NOT_THIS_VERIFY, mod.tier_verdict(now), mod.short_sha(now), mod.tier_name(now),
                     mod.ended_text(now), why))
            return
        was = set(_suite_name(n) for n in (rec.get("failed_suites") or []))
        was.update(str(c.get("suite")) for c in (rec.get("carried_red") or []) if isinstance(c, dict))
        red_now = [str(n) for n in (now.get("failed_suites") or [])]
        print("  red again in this verify (from before this landing): %s"
              % (", ".join(n for n in red_now if _suite_name(n) in was) or "none"))
        print("  newly red in this verify: %s" % (", ".join(n for n in red_now if _suite_name(n) not in was) or "none"))
    except Exception:  # noqa: BLE001 -- an informational line only
        return


NO_PRE_VERIFY = ("PRE-VERIFY: none -- no lint roster was run on the branch before the landing (--pre-verify "
                 "\"<command>\" runs the project's lints in the build worktree first)")


def _norm_rel_path(raw):
    """Normalize a candidate repo-relative POSIX path, or None when absolute, external, or escaping the root."""
    s = raw.replace("\\", "/")
    if re.match(r"^[A-Za-z]:", s) or s.startswith(("~", "//")):
        return None
    while s.startswith("./"):
        s = s[2:]
    if s.startswith("/"):
        return None
    out = []
    for part in s.split("/"):
        if not part or part == ".":
            continue
        if part == "..":
            if not out:
                return None
            out.pop()
        else:
            out.append(part)
    return "/".join(out)


def _join_path_vals(base, segs):
    if base is None:
        return None
    kind, val = base
    if kind == "ext":
        return ("ext", "")
    cur = val
    for seg in segs:
        if seg is None:
            return None
        sk, sv = seg
        if sk == "ext":
            return ("ext", "")
        if sv == "":
            continue
        sv_clean = sv.replace("\\", "/")
        if re.match(r"^[A-Za-z]:", sv_clean) or sv_clean.startswith(("/", "~")):
            return ("ext", "")
        combined = (cur + "/" + sv_clean) if cur else sv_clean
        n = _norm_rel_path(combined)
        if n is None:
            return ("ext", "")
        cur = n
    return (kind, cur)


def _parent_path_val(v, levels=1):
    if v is None:
        return None
    kind, val = v
    if kind == "ext":
        return ("ext", "")
    parts = [p for p in val.split("/") if p]
    if levels > len(parts):
        return ("ext", "")
    return (kind, "/".join(parts[:len(parts) - levels]))


def _py_constructed_paths(text):
    """Statically resolve repo-relative POSIX paths constructed in Python test source via Path `/` chains,
    os.path.join, variable assignments, f-strings, `%`/concatenation, and simple loops/comprehensions."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    found = set()

    def record(v):
        if v is None:
            return
        kind, val = v
        if kind == "abs" and val and val != "tests/__file__":
            found.add(val)
        elif kind in ("rel", "unk") and "/" in val:
            found.add(val)
        elif kind == "seq":
            for item in val:
                record(item)

    def attr_chain(node):
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
            return ".".join(reversed(parts))
        return ""

    def scan_any(node, env, blocked):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                eval_expr(child, env, blocked)
            elif isinstance(child, ast.stmt):
                walk_stmts([child], env, blocked)
            else:
                scan_any(child, env, blocked)

    def eval_expr(node, env, blocked):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            s = node.value
            if "\n" in s or "\r" in s:
                return None
            if re.match(r"^[A-Za-z]:", s) or s.startswith(("~", "//", "http://", "https://", "/")):
                return ("ext", "")
            n = _norm_rel_path(s)
            return ("rel", n) if n is not None else ("ext", "")

        if isinstance(node, ast.Name):
            if node.id == "__file__":
                return ("abs", "tests/__file__")
            if node.id in env:
                return env[node.id]
            if node.id in ("REPO", "REPO_ROOT") and node.id not in blocked:
                return ("abs", "")
            return None

        if isinstance(node, ast.Attribute):
            base = eval_expr(node.value, env, blocked)
            if node.attr == "parent":
                res = _parent_path_val(base, 1)
                record(res)
                return res
            if node.attr == "parents":
                return ("parents", base) if base is not None else None
            return None

        if isinstance(node, ast.Subscript):
            base = eval_expr(node.value, env, blocked)
            if isinstance(base, tuple) and base[0] == "parents":
                if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int) and node.slice.value >= 0:
                    res = _parent_path_val(base[1], node.slice.value + 1)
                    record(res)
                    return res
            eval_expr(node.slice, env, blocked)
            return None

        if isinstance(node, ast.BinOp):
            if isinstance(node.op, ast.Div):
                left = eval_expr(node.left, env, blocked)
                right = eval_expr(node.right, env, blocked)
                if left is None:
                    if right is not None and right[0] == "rel":
                        res = ("unk", right[1])
                        record(res)
                        return res
                    return None
                res = _join_path_vals(left, [right])
                record(res)
                return res
            if isinstance(node.op, ast.Add):
                left = eval_expr(node.left, env, blocked)
                if isinstance(node.right, ast.Constant) and isinstance(node.right.value, str):
                    rs = node.right.value
                    if left is not None and left[0] in ("abs", "rel", "unk") and "\n" not in rs:
                        raw = left[1] + rs.replace("\\", "/")
                        if left[0] == "abs" and left[1] == "" and raw.startswith("/"):
                            raw = raw.lstrip("/")
                        n = _norm_rel_path(raw)
                        if n is not None:
                            res = (left[0], n)
                            record(res)
                            return res
                right = eval_expr(node.right, env, blocked)
                if left is not None and right is not None and left[0] in ("abs", "rel", "unk") and right[0] == "rel":
                    n = _norm_rel_path(left[1] + right[1])
                    if n is not None:
                        res = (left[0], n)
                        record(res)
                        return res
                return None
            if isinstance(node.op, ast.Mod):
                if isinstance(node.left, ast.Constant) and isinstance(node.left.value, str) and "%s" in node.left.value:
                    fmt = node.left.value
                    if isinstance(node.right, ast.Tuple):
                        args = [eval_expr(e, env, blocked) for e in node.right.elts]
                    else:
                        args = [eval_expr(node.right, env, blocked)]
                    if fmt.count("%s") == len(args) and all(
                            a is not None and a[0] in ("abs", "rel", "unk") for a in args):
                        pieces = fmt.split("%s")
                        out_s = pieces[0]
                        first_abs = pieces[0] == "" and args[0][0] == "abs"
                        for a, tail in zip(args, pieces[1:]):
                            out_s += a[1] + tail
                        if first_abs and out_s.startswith("/"):
                            out_s = out_s.lstrip("/")
                        n = _norm_rel_path(out_s)
                        if n is not None:
                            res = ("abs" if first_abs else "rel", n)
                            record(res)
                            return res
                    return None
                eval_expr(node.left, env, blocked)
                eval_expr(node.right, env, blocked)
                return None
            eval_expr(node.left, env, blocked)
            eval_expr(node.right, env, blocked)
            return None

        if isinstance(node, ast.JoinedStr):
            out_parts = []
            first_abs = False
            ok = True
            for idx_v, part in enumerate(node.values):
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    if "\n" in part.value:
                        ok = False
                    out_parts.append(part.value)
                elif isinstance(part, ast.FormattedValue):
                    v = eval_expr(part.value, env, blocked)
                    if v is None or v[0] not in ("abs", "rel", "unk"):
                        ok = False
                    else:
                        if idx_v == 0 and v[0] == "abs":
                            first_abs = True
                        out_parts.append(v[1])
                else:
                    ok = False
            if ok and out_parts:
                raw = "".join(out_parts).replace("\\", "/")
                if first_abs and raw.startswith("/"):
                    raw = raw.lstrip("/")
                n = _norm_rel_path(raw)
                if n is not None:
                    res = ("abs" if first_abs else "rel", n)
                    record(res)
                    return res
            return None

        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            vals = [eval_expr(v, env, blocked) for v in node.values]
            for v in vals:
                if v is not None and v[0] in ("abs", "rel", "unk"):
                    return v
            return vals[-1] if vals else None

        if isinstance(node, ast.IfExp):
            eval_expr(node.test, env, blocked)
            v_body = eval_expr(node.body, env, blocked)
            v_else = eval_expr(node.orelse, env, blocked)
            if v_body is not None and v_body[0] in ("abs", "rel", "unk"):
                return v_body
            if v_else is not None and v_else[0] in ("abs", "rel", "unk"):
                return v_else
            return v_body

        if isinstance(node, ast.Call):
            fn = attr_chain(node.func)
            args = [eval_expr(a, env, blocked) for a in node.args]
            for kw in node.keywords:
                eval_expr(kw.value, env, blocked)
            if (fn in ("Path.home", "pathlib.Path.home", "os.path.expanduser",
                       "tempfile.mkdtemp", "tempfile.gettempdir", "make_readable_tempdir")
                    or fn.startswith("tempfile.")):
                return ("ext", "")
            if fn in ("Path", "pathlib.Path", "PurePosixPath", "pathlib.PurePosixPath",
                      "PurePath", "pathlib.PurePath"):
                if not args:
                    return None
                if len(args) == 1:
                    record(args[0])
                    return args[0]
                res = _join_path_vals(args[0], args[1:])
                record(res)
                return res
            if fn in ("os.path.join", "posixpath.join", "ntpath.join") or (
                    isinstance(node.func, ast.Name) and node.func.id == "join"):
                if not args:
                    return None
                if args[0] is None:
                    rel_tail = [a for a in args[1:] if a is not None]
                    if len(rel_tail) == len(args) - 1 and rel_tail and all(a[0] == "rel" for a in rel_tail):
                        res = _join_path_vals(("unk", ""), rel_tail)
                        record(res)
                        return res
                    return None
                res = _join_path_vals(args[0], args[1:])
                record(res)
                return res
            if fn in ("os.path.dirname", "posixpath.dirname", "ntpath.dirname") and len(args) == 1:
                res = _parent_path_val(args[0], 1)
                record(res)
                return res
            if fn in ("os.path.abspath", "os.path.realpath", "os.path.normpath", "str", "os.fspath") and len(args) == 1:
                record(args[0])
                return args[0]
            if isinstance(node.func, ast.Attribute):
                recv = eval_expr(node.func.value, env, blocked)
                m = node.func.attr
                if m in ("resolve", "as_posix"):
                    record(recv)
                    return recv
                if m == "keys" and not args and isinstance(recv, tuple) and recv[0] == "seq":
                    return recv
                if m == "joinpath" and args:
                    res = _join_path_vals(recv, args)
                    record(res)
                    return res
                if m == "with_name" and len(args) == 1 and recv is not None and recv[0] in ("abs", "rel", "unk"):
                    res = _join_path_vals(_parent_path_val(recv, 1), [args[0]])
                    record(res)
                    return res
                if (m == "with_suffix" and len(args) == 1 and recv is not None and recv[0] in ("abs", "rel", "unk")
                        and args[0] and args[0][0] == "rel" and recv[1]):
                    res = (recv[0], PurePosixPath(recv[1]).with_suffix(args[0][1]).as_posix())
                    record(res)
                    return res
            else:
                eval_expr(node.func, env, blocked)
            return None

        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            items = [eval_expr(e, env, blocked) for e in node.elts]
            usable = [i for i in items if i is not None and i[0] in ("abs", "rel", "unk")]
            return ("seq", usable) if usable else None

        if isinstance(node, ast.Dict):
            keys = []
            for k, v in zip(node.keys, node.values):
                kv = eval_expr(k, env, blocked) if k is not None else None
                eval_expr(v, env, blocked)
                if kv is not None and kv[0] in ("abs", "rel", "unk"):
                    keys.append(kv)
            return ("seq", keys) if keys else None

        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            if len(node.generators) == 1 and isinstance(node.generators[0].target, ast.Name):
                gen = node.generators[0]
                it = eval_expr(gen.iter, env, blocked)
                if isinstance(it, tuple) and it[0] == "seq" and len(it[1]) <= 64:
                    for item in it[1]:
                        sub = dict(env)
                        sub[gen.target.id] = item
                        for cond in gen.ifs:
                            eval_expr(cond, sub, blocked)
                        if isinstance(node, ast.DictComp):
                            eval_expr(node.key, sub, blocked)
                            eval_expr(node.value, sub, blocked)
                        else:
                            eval_expr(node.elt, sub, blocked)
                    return None
            scan_any(node, env, blocked)
            return None

        scan_any(node, env, blocked)
        return None

    def walk_stmts(stmts, env, blocked):
        for stmt in stmts:
            if isinstance(stmt, ast.Assign):
                val = eval_expr(stmt.value, env, blocked)
                for t in stmt.targets:
                    if isinstance(t, ast.Name):
                        env[t.id] = val
                    elif isinstance(t, (ast.Tuple, ast.List)) and isinstance(stmt.value, (ast.Tuple, ast.List)):
                        if len(t.elts) == len(stmt.value.elts):
                            for te, ve in zip(t.elts, stmt.value.elts):
                                if isinstance(te, ast.Name):
                                    env[te.id] = eval_expr(ve, env, blocked)
            elif isinstance(stmt, ast.AnnAssign):
                val = eval_expr(stmt.value, env, blocked) if stmt.value is not None else None
                if isinstance(stmt.target, ast.Name):
                    env[stmt.target.id] = val
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                sub = dict(env)
                sub_blocked = set(blocked)
                for a in stmt.args.posonlyargs + stmt.args.args + stmt.args.kwonlyargs:
                    sub.pop(a.arg, None)
                    sub_blocked.add(a.arg)
                if stmt.args.vararg:
                    sub.pop(stmt.args.vararg.arg, None)
                    sub_blocked.add(stmt.args.vararg.arg)
                if stmt.args.kwarg:
                    sub.pop(stmt.args.kwarg.arg, None)
                    sub_blocked.add(stmt.args.kwarg.arg)
                walk_stmts(stmt.body, sub, sub_blocked)
            elif isinstance(stmt, ast.ClassDef):
                walk_stmts(stmt.body, dict(env), set(blocked))
            elif isinstance(stmt, ast.For):
                it = eval_expr(stmt.iter, env, blocked)
                if isinstance(stmt.target, ast.Name) and isinstance(it, tuple) and it[0] == "seq" and len(it[1]) <= 64:
                    for item in it[1]:
                        sub = dict(env)
                        sub[stmt.target.id] = item
                        walk_stmts(stmt.body, sub, blocked)
                else:
                    sub = dict(env)
                    sub_blocked = set(blocked)
                    if isinstance(stmt.target, ast.Name):
                        sub.pop(stmt.target.id, None)
                        sub_blocked.add(stmt.target.id)
                    walk_stmts(stmt.body, sub, sub_blocked)
                if stmt.orelse:
                    walk_stmts(stmt.orelse, dict(env), blocked)
            elif isinstance(stmt, ast.If):
                eval_expr(stmt.test, env, blocked)
                walk_stmts(stmt.body, env, blocked)
                walk_stmts(stmt.orelse, env, blocked)
            elif isinstance(stmt, ast.With):
                for item in stmt.items:
                    eval_expr(item.context_expr, env, blocked)
                walk_stmts(stmt.body, env, blocked)
            elif isinstance(stmt, ast.Try):
                walk_stmts(stmt.body, env, blocked)
                for h in stmt.handlers:
                    walk_stmts(h.body, env, blocked)
                walk_stmts(stmt.orelse, env, blocked)
                walk_stmts(stmt.finalbody, env, blocked)
            else:
                scan_any(stmt, env, blocked)

    walk_stmts(tree.body, {}, set())
    return found


SH_ASSIGN = re.compile(r"^(?:(?:local|export|readonly)\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.+)$")
SH_REPO_ROOT = re.compile(
    r"dirname\s+[\"']?(?:\$0|\$\{BASH_SOURCE\[0\]\})[\"']?\)?/\.{2}(?![A-Za-z0-9_.-])|rev-parse\s+--show-toplevel")
SH_HERE = re.compile(r"dirname\s+[\"']?(?:\$0|\$\{BASH_SOURCE\[0\]\})[\"']?\)?(?!/\.{2})")
SH_EXT = re.compile(r"\bmktemp\b|\$HOME\b|\$\{HOME\}|\$TMP\b|\$\{TMP\}|\$TMPDIR\b|~/|^['\"]?/|^[A-Za-z]:")
SH_VAR_TOKEN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*)|-([^}]*))?\}|\$([A-Za-z_][A-Za-z0-9_]*)")
SH_PATH_EXPR = re.compile(r'"([^"\n]*\$[^"\n]*)"|(?<![\w\'"])(\$[A-Za-z_{][^\s"\';|&<>()]+)')


def _split_sh_stmts(line):
    out_s, cur, q = [], [], ""
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if ch == "\\" and q != "'" and i + 1 < n:
            cur.append(ch)
            cur.append(line[i + 1])
            i += 2
            continue
        if q:
            if ch == q:
                q = ""
            cur.append(ch)
        else:
            if ch in ("'", '"'):
                q = ch
                cur.append(ch)
            elif ch == "#":
                break
            elif ch == ";":
                out_s.append("".join(cur))
                cur = []
            else:
                cur.append(ch)
        i += 1
    out_s.append("".join(cur))
    return out_s


def _is_single_sh_word(rhs):
    """True when `rhs` has no unquoted whitespace (distinguishes VAR=val from `HOME=... bash "$D/z.sh"`)."""
    q, depth = "", 0
    i, n = 0, len(rhs)
    while i < n:
        ch = rhs[i]
        if ch == "\\" and q != "'" and i + 1 < n:
            i += 2
            continue
        if q:
            if ch == q:
                q = ""
        else:
            if ch in ("'", '"'):
                q = ch
            elif ch == "$" and i + 1 < n and rhs[i + 1] == "(":
                depth += 1
                i += 2
                continue
            elif ch == ")" and depth > 0:
                depth -= 1
            elif ch.isspace() and depth == 0:
                return False
        i += 1
    return True


def _strip_sh_quotes(val):
    v = val.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
        return v[1:-1], v[0]
    return v, ""


def _expand_sh_str(raw, env):
    """Expand $VAR / ${VAR} / ${VAR:-default} in a shell path token -> (kind, norm_path) or ("ext", "")."""
    state = {"kind": None, "ext": False, "first": True}

    def repl(m):
        name = m.group(1) or m.group(4)
        default = m.group(2) if m.group(2) is not None else m.group(3)
        if default is not None:
            v = env.get(name)
            if v is None or v[0] == "ext":
                sub = _expand_sh_str(default, env)
                if sub is None or sub[0] == "ext":
                    state["ext"] = True
                    return ""
                if state["first"] and m.start() == 0:
                    state["kind"] = sub[0]
                state["first"] = False
                return sub[1]
        v = env.get(name)
        if v is None:
            if name in ("REPO", "REPO_ROOT", "ROOT", "TOP") and m.start() == 0:
                if state["first"]:
                    state["kind"] = "abs"
                state["first"] = False
                return ""
            if m.start() == 0:
                if state["first"]:
                    state["kind"] = "unk"
                state["first"] = False
                return ""
            state["ext"] = True
            return ""
        if v[0] == "ext":
            state["ext"] = True
            return ""
        if state["first"] and m.start() == 0:
            state["kind"] = v[0]
        state["first"] = False
        return v[1]

    expanded = SH_VAR_TOKEN.sub(repl, raw)
    if state["ext"] or "$" in expanded:
        return ("ext", "")
    kind = state["kind"] or "rel"
    if kind in ("abs", "unk") and expanded.startswith("/"):
        expanded = expanded.lstrip("/")
    n = _norm_rel_path(expanded)
    if n is None:
        return ("ext", "")
    return (kind, n)


def _sh_constructed_paths(text):
    """Statically resolve repo-relative POSIX paths constructed via shell variables ($REPO, $REPO_ROOT, etc.)."""
    env = {"HOME": ("ext", ""), "TMP": ("ext", ""), "TMPDIR": ("ext", ""), "TEMP": ("ext", "")}
    found = set()

    def record(v):
        if v is None:
            return
        k, p = v
        if any(ch in p for ch in " \t\n\r'\"(),[]{}"):
            return
        if k == "abs" and p:
            found.add(p)
        elif k in ("rel", "unk") and "/" in p:
            found.add(p)

    for line in text.splitlines():
        for stmt in _split_sh_stmts(line):
            s = stmt.strip()
            if not s:
                continue
            m = SH_ASSIGN.match(s)
            if m and _is_single_sh_word(m.group(2).strip()):
                var, rhs = m.group(1), m.group(2).strip()
                if SH_REPO_ROOT.search(rhs):
                    env[var] = ("abs", "")
                    continue
                if SH_HERE.search(rhs):
                    env[var] = ("abs", "tests")
                    continue
                inner, quote = _strip_sh_quotes(rhs)
                if quote == "'":
                    n = _norm_rel_path(inner)
                    v = ("rel", n) if n is not None else ("ext", "")
                elif "$(" in inner or "`" in inner or SH_EXT.search(inner):
                    v = ("ext", "")
                elif "$" in inner:
                    v = _expand_sh_str(inner, env)
                else:
                    n = _norm_rel_path(inner)
                    v = ("rel", n) if n is not None else ("ext", "")
                env[var] = v
                record(v)
                continue
            for pm in SH_PATH_EXPR.finditer(s):
                tok = pm.group(1) if pm.group(1) is not None else pm.group(2)
                if tok and "$(" not in tok and "`" not in tok:
                    record(_expand_sh_str(tok, env))
    return found


def constructed_paths(text, kind=None):
    """Set of statically resolved repo-relative POSIX paths constructed in `text` (kind: 'py', 'sh', or None)."""
    if kind == "py":
        return _py_constructed_paths(text)
    if kind == "sh":
        return _sh_constructed_paths(text)
    out_p = _py_constructed_paths(text)
    if "$" in text:
        out_p |= _sh_constructed_paths(text)
    return out_p


def path_named_in(text, rel, _resolved=None):
    """True when `text` names repo-relative POSIX path `rel`, either literally or via statically resolved
    Python/shell path construction (Path `/` chains, os.path.join, f-strings, shell variables)."""
    parts = [x for x in rel.split("/") if x]
    if not parts:
        return False
    normed = "/".join(parts)
    if re.search(r"(?<![A-Za-z0-9_./\\-])" + re.escape(normed) + r"(?![A-Za-z0-9_./\\-])", text):
        return True
    paths = constructed_paths(text) if _resolved is None else _resolved
    if normed in paths:
        return True
    return False


def path_named_tests(wt, changes):
    """[(test_rel, [matched_changed_paths])] for every tracked test under tests/ (test-*.py, test-*.sh) in `wt`
    that names a path in `changes`, with the changed test files themselves left out. Raises PreVerifyFailed when
    enumerating or reading tracked tests fails, never collapsing an error into []."""
    changed_paths = [path for _k, path in changes]
    changed_set = set(changed_paths)
    r = git(wt, "ls-files", "-z", "--", "tests", check=False)
    if r.returncode != 0:
        raise PreVerifyFailed(
            "could not enumerate tracked tests under tests/ in %s (git ls-files exited %d): %s"
            % (wt, r.returncode, tail_text(r, what="git ls-files tests")))
    found = []
    for t in sorted(zlist(r)):
        pp = PurePosixPath(t)
        if pp.parent.as_posix() != "tests":
            continue
        if not (pp.name.startswith("test-") and pp.name.endswith((".py", ".sh"))):
            continue
        if t in changed_set:
            continue
        fp = Path(wt) / t
        if not fp.is_file():
            continue
        try:
            text = fp.read_bytes().decode("utf-8", "replace")
        except OSError as e:
            raise PreVerifyFailed("could not read tracked test %s in %s (%s)" % (t, wt, e))
        kind = "py" if pp.name.endswith(".py") else "sh"
        resolved = constructed_paths(text, kind=kind)
        matched = [rel for rel in changed_paths if path_named_in(text, rel, _resolved=resolved)]
        if matched:
            found.append((t, matched))
    return found


def run_pre_verify(p, a):
    """--pre-verify: the project's own lint command, run IN THE BUILD WORKTREE before anything on main changes, plus
    every other test under tests/ that names a path the branch changed (changed test files themselves left out). The
    worktree holds the helper's commits (step 1 refused uncommitted or untracked files), so a lint that scans only
    the files git tracks sees the branch's new ones: the same lints run in the main checkout before the landing
    commit cannot (a lint green before a helper's commit went red after it, 2026-11-12). The command is the
    project's, never this tool's: land-build is shared, and knows no project's runner. A non-zero exit refuses the
    landing (EXIT_PRE_VERIFY) naming the command and showing its output's end; nothing on main has changed, and the
    worktree and branch are kept."""
    if not a.pre_verify:
        print(NO_PRE_VERIFY)
        return
    print("PRE-VERIFY: %s  (in the build worktree %s, through %s)" % (a.pre_verify, p["wt"],
                                                                    p["verify_shell"]["label"]))
    say_tier("the pre-verify")
    sys.stdout.flush()
    r = run_verify(a.pre_verify, p["verify_shell"], str(p["wt"]), capture=True)
    rc = r.returncode if r.returncode >= 0 else 128 - r.returncode
    if rc:
        raise PreVerifyFailed("the pre-verify \"%s\" exited %d in the build worktree %s, so the landing is refused: "
                              "nothing on main changed, and the worktree and branch %s are kept. Fix the branch and "
                              "land again. Its output ends:\n  %s" % (a.pre_verify, rc, p["wt"], p["branch"],
                                                                       tail_text(r, what="pre-verify")))
    print("PRE-VERIFY PASSED rc 0 (in the build worktree, on %s at %s)" % (p["branch"], p["tip"][:7]))
    extra = path_named_tests(p["wt"], p["changes"])
    if not extra:
        print("PRE-VERIFY PATH TESTS (0): none -- no other test under tests/ names a path this branch changed")
        return
    print("PRE-VERIFY PATH TESTS (%d): %s" % (len(extra), ", ".join(t for t, _m in extra)))
    sys.stdout.flush()
    for test_rel, matched in extra:
        if test_rel.endswith(".py"):
            tr = subprocess.run([sys.executable, str(Path(p["wt"]) / test_rel)], cwd=str(p["wt"]), capture_output=True)
        else:
            tr = run_verify('bash "%s"' % test_rel, p["verify_shell"], str(p["wt"]), capture=True)
        trc = tr.returncode if tr.returncode >= 0 else 128 - tr.returncode
        if trc:
            raise PreVerifyFailed(
                "the path-named test %s (names changed path(s): %s) exited %d in the build worktree %s, so the "
                "landing is refused: nothing on main changed, and the worktree and branch %s are kept. Fix the "
                "branch and land again. Its output ends:\n  %s"
                % (test_rel, ", ".join(matched), trc, p["wt"], p["branch"], tail_text(tr, what=test_rel)))
    print("PRE-VERIFY PATH TESTS PASSED (%d/%d rc 0)" % (len(extra), len(extra)))


def replan(p, a):
    """After a pre-verify ran: every plan check again, so no long step sits between the last look at main and the
    landing's first write. The pre-verify can take minutes while other sessions share the main checkout; an
    uncommitted edit they made meanwhile to a path this landing touches (the queue, most likely) would otherwise be
    overwritten, since main's HEAD did not move and the byte check compares against the old plan. A branch whose tip
    moved is refused too: the lints passed on a different tree. Returns the fresh plan, carrying what main()
    attached to the first one (parent_note)."""
    try:
        fresh = plan(a)
    except Refused as e:
        raise Refused("the main checkout or the build branch changed while the pre-verify ran, so the landing is "
                      "refused and nothing on main was changed: %s" % e)
    if fresh["tip"] != p["tip"]:
        raise Refused("%s moved from %s to %s while the pre-verify ran: its lints passed on a different tree, so "
                      "the landing is refused and nothing on main was changed; land again"
                      % (p["branch"], p["tip"][:7], fresh["tip"][:7]))
    fresh.update((k, v) for k, v in p.items() if k not in fresh)
    return fresh


def show(p, a):
    counts = {k: sum(1 for kk, _ in p["changes"] if kk[:1] == k) for k in "AMD"}
    print("DRY RUN -- nothing changed.")
    print("would land %s (%s) onto %s (%s), merge-base %s: %d path(s), %d added, %d modified, %d deleted" % (
        p["branch"], p["tip"][:7], p["main_branch"], p["head"][:7], p["base"][:7], len(p["changes"]),
        counts["A"], counts["M"], counts["D"]))
    for kind, path in p["changes"]:
        print("  %s %s" % (kind, path))
    if a.no_item:
        print("queue: none -- no queue entry (--no-item: %s); no Upgrade: trailer" % a.no_item.strip())
    else:
        heading = p["entry"][0].rstrip(b"\r\n").decode("utf-8", "replace")
        print("queue: remove %r (%d line(s)) from %s" % (heading, len(p["entry"]), p["queue_rel"]))
    for path in p["partial_paths"]:
        print("partial: remove %s" % path)
    if p.get("source"):
        print("source row: %s" % source_text(p["source"]))
        for m in p["source"]["manual"]:
            print("source row: NOT edited by the landing -- by hand: %s" % m)
    if p.get("source_skipped"):
        print("source row: skipped %s (not in this repo's live docket)" % ", ".join(p["source_skipped"]))
    if a.batch:
        print("batch: record this landing in batch %s; its full tier is then owed (--close-batch %s)" % (a.batch,
                                                                                                  a.batch))
    if a.pre_verify:
        print("pre-verify: run in the build worktree %s through %s, before anything on main changes; a non-zero "
              "exit refuses the landing (exit %d): %s" % (p["wt"], p["verify_shell"]["label"], EXIT_PRE_VERIFY,
                                                          a.pre_verify))
        planned_extra = path_named_tests(p["wt"], p["changes"])
        if planned_extra:
            print("pre-verify path tests (%d): %s" % (len(planned_extra), ", ".join(t for t, _m in planned_extra)))
        else:
            print("pre-verify path tests (0): none -- no other test under tests/ names a path this branch changed")
    else:
        print("pre-verify: none -- no lint roster will be run on the branch before the landing")
    print("commit message:")
    for ln in p["message"].splitlines():
        print("  | %s" % ln)
    print("then: remove the worktree %s, delete the branch %s, %s" % (
        p["wt"], p["branch"], "run the verify through %s: %s" % (p["verify_shell"]["label"], a.verify) if a.verify
        else "run NO verify (--no-verify)"))
    owed_notice(p)
    if p.get("codex_build"):
        print("codex review: none -- " + REVIEWED_BY_CLAUDE % p["codex_build"]["review"])
        return 0
    print("codex review: %s" % ("none (--no-codex-review)" if a.no_codex_review else
                                "%s --kind review on the branch's diff, started before the commit in the background, "
                                "waited on up to %g min after the verify" % (codex_ask_path(), a.codex_wait_min)))
    return 0


def undo(p):
    """Put every touched path back to HEAD (they were clean before), and drop added files."""
    top = p["top"]
    in_head = [x for x in p["paths"] if git(top, "cat-file", "-e", "HEAD:" + x, check=False).returncode == 0]
    added = [x for x in p["paths"] if x not in in_head]
    problems = []
    if in_head:
        r = git(top, "restore", "--source=HEAD", "--staged", "--worktree", "--", *in_head, check=False)
        if r.returncode:
            problems.append("restore: " + tail_text(r))
    if added:
        git(top, "rm", "-q", "--cached", "--ignore-unmatch", "--", *added, check=False)
        for x in added:
            f = top / x
            f.unlink(missing_ok=True)
            d = f.parent
            while d != top and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                d = d.parent
    left = zlist(git(top, "status", "--porcelain", "-z", "--untracked-files=all", "--", *p["paths"], check=False))
    if problems or left:
        raise UndoFailed("the landing commit failed, and the main checkout is NOT fully restored: %s" % (
            "; ".join(problems + ["left: " + ", ".join(left[:12])] if left else problems)))


def landing_index(p, idx):
    """The environment that commits a TEMPORARY index at `idx`: main's HEAD as step 1 read it (p["head"], which
    commit_landing also makes the commit's parent and the ref update's expected value), each landed path exactly as
    the tip's tree holds it (blob and MODE), the deleted and Partial paths removed, and the queue as the real index
    staged it.

    Not a pathspec commit: `git commit -- <paths>` re-reads those paths from the working tree, and under
    core.filemode=false (Windows) the working tree has no exec bit, so a branch's 100755 file landed as 100644 and a
    mode change was dropped; the byte check then refused the landing before its verify (measured 2026-10-30,
    measured here: the real index held 100755 after the restore, the pathspec commit 100644). Not the real index
    either: it holds a sibling session's staged work, which must stay out (file-inbox.py commits the same way). And
    never committed by `git commit`, which takes HEAD as the parent when it starts: a main that moved after this
    snapshot would get the snapshot's tree, undoing what moved it (commit_landing)."""
    top = p["top"]
    env = dict(os.environ, GIT_INDEX_FILE=str(idx))
    git(top, "read-tree", p["head"], env=env)
    want = set(p["landed"])
    rows = []
    for rec in zlist(git(top, "ls-tree", "-r", "-z", "--full-tree", p["tip"])):
        meta, _tab, path = rec.partition("\t")
        if path in want:
            rows.append(rec)
            want.discard(path)
    if want:
        raise Refused("the tip %s holds no entry for %s" % (p["tip"][:7], ", ".join(sorted(want))))
    if p["queue_new"] is not None:
        rows += zlist(git(top, "ls-files", "-s", "-z", "--", p["queue_rel"]))
    if p.get("source") and p["source"]["docket_new"] is not None:
        rows += zlist(git(top, "ls-files", "-s", "-z", "--", p["source"]["docket_rel"]))
    if rows:
        git(top, "update-index", "-z", "--index-info", data="".join(r + "\0" for r in rows).encode("utf-8"), env=env)
    gone = p["deleted"] + p["partial_paths"]
    if gone:
        git(top, "update-index", "--force-remove", "--", *gone, env=env)
    return env


def run_hook(top, config, name, env, *args):
    """Run the project's `name` hook as `git commit` runs it: through `git hook run` (core.hooksPath and hook config
    honoured, the checkout's top as its directory, its stdout sent to stderr), with GIT_INDEX_FILE the temporary
    index and GIT_EDITOR=":" (git commit's own hook environment), never with GIT_LITERAL_PATHSPECS ("hook" is one of
    HOOK_COMMANDS). A missing hook is skipped. Refused, naming the hook, when it fails."""
    r = git(top, *config, "hook", "run", "--ignore-missing", name, *(("--",) + args if args else ()), check=False,
            env=dict(env, GIT_EDITOR=":"))
    if r.returncode:
        raise Refused("the %s hook refused the commit (rc %d): %s" % (name, r.returncode,
                                                                     tail_text(r, what="git hook run " + name)))


def commit_landing(p, env, msgfile):
    """Commit the temporary index (`env`) as ONE commit whose parent is the HEAD step 1 read (p["head"]), and move
    main to it only while main is still there. Returns the session stamp's git config (for the post-commit hook);
    raises Refused, with main unmoved, for a refusing hook, a failed commit, or a main that moved.

    Not `git commit`, which takes HEAD as the parent when IT starts, not when the index was read: a sibling session's
    commit in between (several sessions can share one checkout, and file-inbox.py commits to main at any time) got a
    landing commit on the sibling's HEAD holding the snapshot's tree, which undid the sibling's change, and the parent
    check reported MISMATCH only once main held it (Codex 2026-11-02). Here the snapshot (landing_index), the parent
    (`commit-tree -p`) and the ref update (`update-ref HEAD <new> <old>`, a compare-and-swap) all name p["head"], the
    HEAD every check in step 1 was made against, so a main that moved refuses and nothing lands. Refused, not
    retried: a retry would redo step 1's checks against the new main and run the hooks again on a new tree, which is
    what running land-build again does.

    `git commit`'s own steps, kept in its order: pre-commit on the temporary index; the tree written AFTER it (git
    commit re-reads the index after that hook, so a hook's `git add` is committed); the session stamp through `git
    interpret-trailers --in-place --no-divider` with its config (git commit's --trailer); prepare-commit-msg with
    `<file> message` (git commit -F's source) and commit-msg, on the message file; the message read back and cleaned
    as -F's default (`git stripspace`, whitespace); `commit-tree -S` when commit.gpgsign is true (commit-tree does not
    read it, measured on git 2.53), and a refusal when git cannot read it as a boolean, as git commit refuses (a
    failed lookup is not "unsigned": `ture` exits 128 with empty stdout); the reflog entry `commit: <subject>`; and
    the ref update run with the temporary index too, so a reference-transaction hook sees the committed index, as it
    did under git commit, never the real one with a sibling's staged work (Codex 2026-11-02)."""
    top, base = p["top"], p["head"]
    # Stamped at commit time, before the verify: a landing whose verify then fails keeps its owner.
    config, trailer = session_stamp()
    run_hook(top, config, "pre-commit", env)
    tree = out(git(top, "write-tree", env=env))
    if trailer:
        git(top, *config, "interpret-trailers", "--in-place", "--no-divider", *trailer, msgfile.as_posix())
    run_hook(top, config, "prepare-commit-msg", env, msgfile.as_posix(), "message")
    run_hook(top, config, "commit-msg", env, msgfile.as_posix())
    msg = git(top, "stripspace", data=msgfile.read_bytes()).stdout
    gs = git(top, "config", "--type=bool", "--get", "commit.gpgsign", check=False)
    if gs.returncode == 1 and not out(gs):   # unset
        sign = []
    elif gs.returncode == 0 and out(gs) in ("true", "false"):
        sign = ["-S"] if out(gs) == "true" else []
    else:
        raise Refused("git could not read commit.gpgsign as true or false, so the landing commit was not made (git "
                      "commit refuses it too): %s" % tail_text(gs, what="git config --type=bool commit.gpgsign"))
    new = out(git(top, "commit-tree", tree, "-p", base, *sign, data=msg))
    subject = msg.split(b"\n", 1)[0].decode("utf-8", "replace")
    ref = git(top, "update-ref", "-m", "commit: " + subject, "HEAD", new, base, check=False, env=env)
    if ref.returncode:
        now = out(git(top, "rev-parse", "-q", "--verify", "HEAD", check=False))
        if now != base:
            raise Refused("main moved while this landing was being committed: HEAD is %s, not the %s every check and "
                          "the commit were made on, so the commit was not put on main (on the new HEAD it would undo "
                          "what moved it); run land-build again, which checks the branch against the new main"
                          % (now[:7] or "?", base[:7]))
        raise Refused("git could not move main to the landing commit: %s" % tail_text(ref, what="git update-ref HEAD"))
    return config


def entry_change(top, tip, path):
    """How `path` differs between the tip and HEAD, read from `git diff --raw`: both modes when they differ, else
    both blobs ("" when git reports no difference)."""
    f = zlist(git(top, "diff", "--raw", "-z", "--no-renames", "--abbrev=40", tip, "HEAD", "--", path, check=False))
    m = re.match(r"^:(\d+) (\d+) ([0-9a-f]+) ([0-9a-f]+) ", f[0]) if f else None
    if not m:
        return ""
    if m.group(1) != m.group(2):
        return " (mode %s in the commit, %s in the branch)" % (m.group(2), m.group(1))
    return " (blob %s in the commit, %s in the branch)" % (m.group(4)[:7], m.group(3)[:7])


def inside(path, root):
    """Whether `path` is `root` or lies under it."""
    a, b = norm(Path(path).resolve()), norm(Path(root).resolve())
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


# Who holds a worktree git cannot delete: measured, the calling agent's own shell after a `cd` into it
# (2026-10-27), and a background pytest or a Windows indexer that let go minutes later (2026-10-28).
HOLDERS = ("likely holder: a process whose current directory is inside it, often the calling agent's own shell "
           "after a `cd` into the worktree (cd to the main checkout), a background test run or other job started "
           "there, an editor, or a Windows indexer or antivirus scan (they let go within minutes)")


def remove_worktree(p):
    """Remove the build worktree (unlocked first when locked). (leftover line or "", still registered, folder left)."""
    top, wt = p["top"], p["wt"]
    failed = ""
    if p["rec"]["locked"]:
        r = git(top, "worktree", "unlock", wt, check=False)
        if r.returncode:
            failed = "could not unlock %s: %s" % (wt, tail_text(r))
    if not failed:
        rm = git(top, "worktree", "remove", wt, check=False)
        if not rm.returncode:
            return "", False, False
        failed = "could not remove %s: %s" % (wt, tail_text(rm))
    now = next((r for r in worktrees(top) if same_path(r["path"], wt)), None)
    registered = now is not None
    unreadable = ""
    try:
        left = len(os.listdir(wt))
    except FileNotFoundError:
        left = None
    except OSError as e:
        # A folder that cannot be read is not a folder that is gone (Codex 2026-11-02): read as gone, a PermissionError
        # printed no LEFTOVER and, inside the main checkout, let the verify run over what is left.
        left, unreadable = -1, "%s: %s" % (type(e).__name__, e.strerror or e)
    if not registered and left is None:
        return "", False, False   # git reported a failure, but nothing is left of it
    if registered:
        # Unlocked first only while git lists it as locked NOW: after an unlock that worked, a second `unlock` fails
        # and `&&` stops the removal (Codex 2026-11-02).
        cmd = 'git -C "%s" worktree %sremove "%s"' % (top, "unlock \"%s\" && git -C \"%s\" worktree " % (wt, top)
                                                       if now["locked"] else "", wt)
        state = "git still lists it as a worktree"
    elif unreadable:
        cmd = 'rm -rf "%s"' % wt
        state = "git unregistered it; what is left in it is unknown"
    elif left == 0:
        cmd = 'rmdir "%s"' % wt
        state = "git unregistered it and deleted its files; the empty folder is left"
    else:
        cmd = 'rm -rf "%s"' % wt
        state = ("git unregistered it; %d entr%s it could not delete are left (the landing holds every tracked byte "
                 "and the worktree had no untracked file)" % (left, "y" if left == 1 else "ies"))
    if unreadable:
        state += "; its folder could not be read (%s)" % unreadable
    return ("the worktree %s is left (%s); %s; once the holder is gone: %s -- %s" % (wt, state, HOLDERS, cmd, failed),
            registered, True)


def remove_branch(p, wt_registered):
    """Delete the build branch, only while it still points at the landed tip; the leftover line, or ""."""
    top, branch, tip = p["top"], p["branch"], p["tip"]
    if wt_registered:
        return ("the branch %s is kept: the worktree above still has it checked out; once that is removed: git -C "
                "\"%s\" branch -D %s" % (branch, top, branch))
    now = out(git(top, "rev-parse", "--verify", "-q", "refs/heads/" + branch, check=False))
    if now != tip:
        return ("the branch %s moved to %s after %s was landed, so it is kept (it holds commits this landing did not "
                "bring): inspect them with git -C \"%s\" log %s..%s, then git -C \"%s\" branch -D %s"
                % (branch, now[:7] or "?", tip[:7], top, tip[:7], branch, top, branch))
    br = git(top, "branch", "-D", p["branch"], check=False)
    if br.returncode:
        return ("the branch %s is kept (delete it by hand: git -C \"%s\" branch -D %s) -- could not delete %s: %s"
                % (branch, top, branch, branch, tail_text(br)))
    return ""


def leftover_repeat_line(lines):
    return "LEFTOVER (repeated): %s -- clean it up as above; it does not change the exit code" % "; ".join(
        ln.split(" -- ")[0] for ln in lines)


def retry_empty_folder(path, top):
    """After the verify, retry removing an unregistered leftover folder that is still empty and outside the main
    checkout. Returns 'removed' when rmdir removed it, 'gone' when it is already gone, or 'kept' otherwise (never
    removes a non-empty, unreadable, symlinked, or inside-main-checkout folder)."""
    if inside(path, top):
        return "kept"
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return "gone"
    except OSError:
        return "kept"
    if not stat.S_ISDIR(st.st_mode):
        return "kept"
    try:
        if os.listdir(path):
            return "kept"
    except FileNotFoundError:
        return "gone"
    except OSError:
        return "kept"
    try:
        os.rmdir(path)
        return "removed"
    except FileNotFoundError:
        return "gone"
    except OSError:
        return "kept"


def remove_build(p, a):
    """Remove the worktree and the branch; print what could not be removed as LEFTOVER lines and return the line to
    repeat after the verify ("" when nothing is left). Raises Kept only for a worktree folder left INSIDE the main
    checkout, which the verify would read as a second copy of the tree; anything else left (a folder outside it, a
    branch) changes nothing the verify reads, so the verify still runs (three landings, 2026-10-27 to 2026-11-02,
    each skipped the gating verify over an empty folder outside the checkout)."""
    top, wt = p["top"], p["wt"]
    wt_left, registered, folder = remove_worktree(p)
    br_left = remove_branch(p, registered)
    items = []
    if wt_left:
        items.append({"line": wt_left, "folder": wt if (folder and not registered) else None})
    if br_left:
        items.append({"line": br_left, "folder": None})
    p["leftovers"] = items
    leftovers = [it["line"] for it in items]
    if not leftovers:
        print("removed: worktree %s, branch %s" % (wt, p["branch"]))
        return ""
    if not wt_left:
        print("removed: worktree %s" % wt)
    if folder and inside(wt, top):
        raise Kept("the worktree %s is INSIDE the main checkout %s, where the verify would read what is left of it as "
                   "a second copy of the tree, so the verify was NOT run: %s; then run the verify yourself%s -- the "
                   "landing is committed and byte-checked" % (wt, top, "; ".join(leftovers),
                                                               ": " + a.verify if a.verify else ""))
    for ln in leftovers:
        print("LEFTOVER: " + ln)
    why = ("the worktree's folder is outside the main checkout %s, so the verify never reads it" % top if folder else
           "a kept branch changes no file the verify reads")
    print("the landing is committed and byte-checked, and the verify still runs: %s" % why)
    return leftover_repeat_line(leftovers)


def repeat_leftover(p, after_verify=True):
    if p.get("leftover_note"):
        items = p.get("leftovers")
        if not items or not after_verify:
            print(p["leftover_note"])
            return
        remaining = []
        for item in items:
            folder = item.get("folder")
            if folder is not None:
                state = retry_empty_folder(folder, p["top"])
                if state == "removed":
                    print("removed after the verify: %s" % folder)
                    continue
                if state == "gone":
                    continue
            remaining.append(item["line"])
        if remaining:
            print(leftover_repeat_line(remaining))


def land(p, a):
    top, tip = p["top"], p["tip"]
    tmp = Path(tempfile.mkdtemp(prefix="land-build-"))
    try:
        msgfile = tmp / "message.txt"
        msgfile.write_bytes(p["message"].encode("utf-8"))
        try:
            if p["landed"]:
                git(top, "restore", "--source=" + tip, "--staged", "--worktree", "--", *p["landed"])
            if p["deleted"]:
                git(top, "rm", "-q", "--", *p["deleted"])
            if p["partial_paths"]:
                git(top, "rm", "-q", "--", *p["partial_paths"])
            if p["queue_new"] is not None:
                (top / p["queue_rel"]).write_bytes(p["queue_new"])
                git(top, "add", "--", p["queue_rel"])
            src = p.get("source")
            if src and src["docket_new"] is not None:
                (top / src["docket_rel"]).write_bytes(src["docket_new"])
                git(top, "add", "--", src["docket_rel"])
            env = landing_index(p, tmp / "index")
            config = commit_landing(p, env, msgfile)
            p["committed"] = True      # main moved: whatever is raised from here on, this landing committed
        except Refused as e:
            undo(p)
            raise Refused("the landing commit failed and nothing landed; the main checkout was restored: %s" % e)
        # Committed: the Claude review its Codex review may yet owe is in the ledger (pending) before any post-commit
        # work, so a landing killed in its verify, or raising past main()'s handlers, still leaves it listed.
        claude_insure(p)
        # Main has moved, so past the undo: git commit ignores the post-commit hook's exit code, and so does this.
        git(top, *config, "hook", "run", "--ignore-missing", "post-commit", check=False, env=dict(env, GIT_EDITOR=":"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # The byte check reads the COMMIT, never the working tree: a hook can rewrite what gets committed.
    commit = out(git(top, "rev-parse", "HEAD", check=False))
    problems = []
    parent = git(top, "rev-parse", "--verify", "-q", "HEAD^", check=False)
    if out(parent) != p["head"]:
        problems.append("HEAD's parent is %s, not the HEAD %s the landing planned on" % (out(parent)[:7] or "?",
                                                                                         p["head"][:7]))
    held = set(zlist(git(top, "diff-tree", "--no-commit-id", "--name-only", "-r", "-z", "HEAD", check=False)))
    if held != set(p["paths"]):
        problems.append("the commit holds %s, not the landed paths %s" % (
            sorted(held - set(p["paths"])) or "fewer", sorted(set(p["paths"]) - held) or "more"))
    # Blob AND mode: `git diff` compares both, and entry_change names which one differs.
    for path in p["landed"]:
        if git(top, "diff", "--quiet", tip, "HEAD", "--", path, check=False).returncode != 0:
            problems.append("%s in the commit differs from %s at %s%s" % (path, p["branch"], tip[:7],
                                                                          entry_change(top, tip, path)))
    for path in p["deleted"] + p["partial_paths"]:
        if git(top, "cat-file", "-e", "HEAD:" + path, check=False).returncode == 0:
            problems.append("%s is still in the commit" % path)
    # The queue is written with the checkout's own line endings and committed through git's eol conversion, so it
    # is compared in the form git STORES, not as working-tree bytes: under core.autocrlf=true and no eol attribute
    # the working file is CRLF and the blob LF, and a byte compare refused every correct landing (exit 71, no
    # verify: measured 2026-10-13 and 2026-10-15, two projects). Still exact: a blob git would not store from these
    # bytes fails.
    if p["queue_new"] is not None:
        qblob = out(git(top, "rev-parse", "-q", "--verify", "HEAD:" + p["queue_rel"], check=False))
        if not qblob or qblob not in blob_ids(top, p["queue_rel"], p["queue_new"]):
            problems.append("the committed %s is not the edited queue byte for byte (as git stores it)" % p["queue_rel"])
    src = p.get("source")
    if src and src["docket_new"] is not None:
        dblob = out(git(top, "rev-parse", "-q", "--verify", "HEAD:" + src["docket_rel"], check=False))
        if not dblob or dblob not in blob_ids(top, src["docket_rel"], src["docket_new"]):
            problems.append("the committed %s is not the edited docket byte for byte (as git stores it)"
                            % src["docket_rel"])
    if problems:
        raise Mismatch("commit %s does not match %s (%s): %s -- the worktree %s and branch %s are kept; inspect "
                       "with git diff %s HEAD" % (commit[:7], p["branch"], tip[:7], "; ".join(problems), p["wt"],
                                                  p["branch"], tip[:7]))
    p["byte_checked"] = True  # the commit holds exactly the tip the review was handed
    landing_progress(p, "the byte check")
    counts = {k: sum(1 for kk, _ in p["changes"] if kk[:1] == k) for k in "AMD"}
    queue_note = ("no queue entry (--no-item: %s)" % a.no_item.strip() if a.no_item else
                  "queue entry %r removed%s" % (a.item, "; partial files removed: %s" % ", ".join(p["partial_paths"])
                                                if p["partial_paths"] else ""))
    print("LANDED %s as %s on %s: %d path(s), %d added, %d modified, %d deleted; %s" % (
        p["branch"], commit[:7], p["main_branch"], len(p["changes"]), counts["A"], counts["M"], counts["D"],
        queue_note))
    print("byte check: %d landed path(s) equal %s (%s) in the COMMITTED tree, blob and mode; %d deleted path(s) "
          "absent from HEAD" % (len(p["landed"]), p["branch"], tip[:7], len(p["deleted"]) + len(p["partial_paths"])))
    say_source(p, commit)
    # Recorded once the commit is byte-checked and before the verify: a landing whose verify dies is still owed a tier.
    batch_rec = record_batch(p, a, commit) if a.batch else None

    # Removal only once the commit provably holds the branch's bytes, and only the tip that was landed.
    p["leftover_note"] = remove_build(p, a)

    if not a.verify:
        print("NO VERIFY RAN (--no-verify): the landing is committed (%s) but unverified -- run the project's "
              "verify loop yourself" % commit[:7])
        batch_owed(a, batch_rec, None)
        repeat_parent(p)
        repeat_leftover(p, after_verify=False)
        return 0
    print("VERIFY: %s  (through %s)" % (a.verify, p["verify_shell"]["label"]))
    say_tier("the verify")
    before = red_before(top)
    sys.stdout.flush()
    sys.stderr.flush()
    verify_t0 = time.time()     # a newer last-tier record that started before this is not this verify's
    verify_rc = run_verify(a.verify, p["verify_shell"], str(top))
    if verify_rc < 0:
        verify_rc = 128 - verify_rc
    if verify_rc:
        print("VERIFY FAILED rc %d -- the landing is already committed (%s): fix forward" % (verify_rc, commit[:7]))
        say_red_before(before, top, verify_t0)
    else:
        print("VERIFY PASSED rc 0")
    batch_owed(a, batch_rec, verify_rc)
    repeat_parent(p)
    repeat_leftover(p)
    return verify_rc


# SOURCE ROWS in the docstring.
SOURCE_LEAD = "- **Source:** "
SOURCE_KINDS = ("done", "remaining", "adoption")
G_ROW = re.compile(r"(?<![A-Za-z0-9])G#(\d+)(?!\d)")
NUM_ROW = re.compile(r"(?<![A-Za-z0-9#])#(\d+)(?!\d)|\b[Rr]ow #?(\d+)(?!\d)")
DOCKET_FILE = re.compile(r"[A-Za-z0-9_./-]*(?:docket|roadmap)[A-Za-z0-9_.-]*\.md(?![A-Za-z0-9])", re.I)
CENTRAL_DOCKET = "roadmap.md"
CENTRAL_CANDIDATES = "roadmap-candidates.md"
# = HEAD_RE and OPEN_GLYPHS in the central tooling repo's own row closer, whose head a `done` writes; a test asserts
# they agree (G#415).
ROW_HEAD = re.compile(r"^(- \*\*G#(\d+)\*\* )(\S+)( \*\*)(.*?)(\*\*)(.*)$")
OPEN_GLYPHS = {"\U0001F534", "\U0001F7E0", "\U0001F7E1", "\U0001F7E2"}
SHIPPED_GLYPH = "✅"


_DOCKET_CORPUS_CACHE = {}


def docket_corpus():
    """(module, None) for docket_corpus.py, or (None, why). Never raises."""
    if os.environ.get("LAND_BUILD_TEST") == "1" and os.environ.get("LAND_BUILD_DOCKET_CORPUS"):
        candidates = [Path(os.environ["LAND_BUILD_DOCKET_CORPUS"])]
    else:
        candidates = [
            Path(__file__).resolve().parents[2] / "analyze-context" / "scripts" / "docket_corpus.py",
            Path.home() / ".claude" / "skills" / "analyze-context" / "scripts" / "docket_corpus.py",
        ]
    path = next((p for p in candidates if p.is_file()), candidates[0])
    key = str(path)
    if key in _DOCKET_CORPUS_CACHE:
        return _DOCKET_CORPUS_CACHE[key], None
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("docket_corpus", key)
        if spec is None or spec.loader is None:
            raise ImportError("no module at %s" % path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _DOCKET_CORPUS_CACHE[key] = mod
        return mod, None
    except Exception as e:  # noqa: BLE001 -- fail closed in source_ids when absent/unreadable
        return None, "%s could not be loaded: %s: %s" % (path, type(e).__name__, e)


def corpus_rows(dc, top, query_id):
    """Rows for `query_id` in `top` from one clean, error-free docket_corpus read; raises OSError when any docket
    search directory or corpus file/config cannot be read cleanly, so an unreadable docket never reads as absent."""
    root_p = Path(top)
    os.listdir(str(root_p))
    for rel_dir in ("context", "continuation", "docs", "continuation/memory", "context/memory"):
        d = root_p / rel_dir
        try:
            st = os.stat(str(d))
        except (FileNotFoundError, NotADirectoryError):
            continue
        if stat.S_ISDIR(st.st_mode):
            os.listdir(str(d))
    if hasattr(dc, "_home_memory"):
        hm = dc._home_memory(root_p.resolve())
        if hm is not None:
            os.listdir(str(hm))
    scope = "root:" + str(top)
    if hasattr(dc, "select") and hasattr(dc, "_index") and hasattr(dc, "_rows_for"):
        _, chosen = dc.select(scope)
        if not chosen:
            raise LookupError("no project matched %r" % (scope,))
        idx = dc._index(chosen[0])
        if idx.get("error"):
            raise OSError("unreadable live docket corpus: %s" % idx["error"])
        return dc._rows_for(idx, query_id)
    if hasattr(dc, "discover"):
        res = dc.discover(project=scope)
        errs = getattr(res, "errors", None)
        if errs:
            raise OSError("unreadable live docket corpus: %s" % "; ".join(str(e) for e in errs))
    elif hasattr(dc, "count"):
        counts = dc.count(scope=scope)
        errs = [c.get("error") for c in counts if isinstance(c, dict) and c.get("error")]
        if errs:
            raise OSError("unreadable live docket corpus: %s" % "; ".join(str(e) for e in errs))
    else:
        raise OSError("docket_corpus exposes no error-reporting reader")
    detail = dc.state_detail(scope, query_id)
    if detail.get("error") or detail.get("errors"):
        raise OSError("unreadable live docket corpus: %s" % (detail.get("error") or detail.get("errors")))
    return detail.get("rows", [])


def in_live_docket(dc, top, rid):
    """True when `rid` (`G#<n>` or `<docket_ref>#<n>`) exists among `top`'s live docket rows, as docket_corpus.py
    reads them (kinds in COUNT_KINDS: docket and config, never archive/inbox/upgrade-list, and never matching a
    non-central `#<n>` against central's `G#<n>`). Raises on any corpus read error rather than reporting absent."""
    live_kinds = set(getattr(dc, "COUNT_KINDS", ("docket", "config")))
    if rid.startswith("G#"):
        rows = corpus_rows(dc, top, rid)
        want = rid.casefold()
        return any(r.get("kind") in live_kinds and str(r.get("id", "")).casefold() == want for r in rows)
    docket_ref, num = rid.rsplit("#", 1)
    want_id = ("#" + num).casefold()
    dref = docket_ref.replace("\\", "/").lstrip("./")
    top_real = os.path.realpath(str(top))
    top_prefix = os.path.normcase(top_real).rstrip(os.sep) + os.sep
    rows = corpus_rows(dc, top, "#" + num)
    for r in rows:
        if r.get("kind") not in live_kinds:
            continue
        if str(r.get("id", "")).casefold() != want_id:
            continue
        rpath = os.path.realpath(str(r.get("path", "")))
        if os.path.normcase(rpath).startswith(top_prefix):
            rel = os.path.relpath(rpath, top_real).replace("\\", "/")
        else:
            rel = rpath.replace("\\", "/")
        if "/" in dref:
            if rel.casefold() == dref.casefold():
                return True
        elif os.path.basename(rel).casefold() == dref.casefold():
            return True
    return False


def source_ids(entry, top=None):
    """(ids, skipped): the docket row ids the entry's Source bullet names that exist in `top`'s live docket (as
    docket_corpus.py reads it), plus the candidate ids skipped because no such live row exists here. When `top` is
    None, docket_corpus.py cannot be loaded, or reading `top`'s live docket reports any error, fails closed by keeping
    every candidate id and skipping none."""
    text = " ".join(t[len(SOURCE_LEAD):] for t in (ln.rstrip(b"\r\n").decode("utf-8", "replace") for ln in entry[1:])
                    if t.startswith(SOURCE_LEAD))
    found = [(m.start(), "G#" + m.group(1)) for m in G_ROW.finditer(text)]
    file_matches = [(m.start(), m.group(0)) for m in DOCKET_FILE.finditer(text)]
    if file_matches:
        for m in NUM_ROW.finditer(text):
            preceding = [fn for pos, fn in file_matches if pos < m.start()]
            chosen = preceding[-1] if preceding else file_matches[0][1]
            found.append((m.start(), "%s#%s" % (chosen, m.group(1) or m.group(2))))
    raw_ids = []
    for _pos, rid in sorted(found):
        if rid not in raw_ids:
            raw_ids.append(rid)
    if top is None or not raw_ids:
        return raw_ids, []
    dc, why = docket_corpus()
    if dc is None:
        print("SOURCE ROW CHECK: could not load docket_corpus.py (%s); keeping candidate row id(s)" % why,
              file=sys.stderr)
        return raw_ids, []
    live, skipped = [], []
    warned = False
    for rid in raw_ids:
        try:
            exists = in_live_docket(dc, top, rid)
        except Exception as e:  # noqa: BLE001 -- fail closed: an unreadable docket keeps the id
            if not warned:
                print("SOURCE ROW CHECK: could not read this repo's live docket cleanly (%s); keeping candidate "
                      "row id(s) rather than skipping any" % e, file=sys.stderr)
                warned = True
            exists = True
        if exists:
            live.append(rid)
        else:
            skipped.append(rid)
    return live, skipped


def source_plan(top, a, entry, changes):
    """(src or None, skipped): what the landing does for the docket row its entry's Source names, or None when it
    names none in this repo's live docket (the landing is as before). Refused, before anything changes, when a live
    row is named and no --source given, or the other way round. The edit is made only to a `- **G#<n>**` row of the
    checkout's committed roadmap.md; anything else is printed."""
    ids, skipped = ([], []) if a.no_item else source_ids(entry, top)
    skip_note = (" (skipped, not in this repo's live docket: %s)" % ", ".join(skipped)) if skipped else ""
    if not ids:
        if a.source:
            raise Refused("--source %s, but the entry's Source bullet names no docket row id%s (G#<n>, or #<n> or row <n> "
                          "beside a docket file): there is no row to record, so leave --source out"
                          % (" ".join(a.source), skip_note))
        return None, skipped
    if not a.source:
        raise Refused("the entry's Source bullet names the docket row %s%s%s, so the landing must say what it did to it: "
                      "--source done, --source remaining \"<what is left>\" or --source adoption \"<what must be seen>\" "
                      "(nothing changed; the first id named is the row)"
                      % (ids[0], " (also named: %s)" % ", ".join(ids[1:]) if ids[1:] else "", skip_note))
    kind, rid = a.source[0], ids[0]
    disposition = kind if kind == "done" else "%s: %s" % (kind, a.source[1].strip())
    title = HEADING.match(entry[0].rstrip(b"\r\n").decode("utf-8", "replace")).group(1)
    today = time.strftime("%Y-%m-%d")
    machine = socket.gethostname() or os.environ.get("COMPUTERNAME", "") or "unknown machine"
    # No sha in the row: the landing commit cannot name itself, and a branch tip is gone once the branch is deleted.
    head = ("%s **SHIPPED %s (%s) \u2014 landed: %s (the landing commit carries the Source-Row trailer).**"
            % (SHIPPED_GLYPH, today, machine, title))
    note = "_(landed %s: %s; see the Source-Row trailer)_" % (today, disposition)
    want = "mark its head %s" % head if kind == "done" else "append %s" % note
    src = {"id": rid, "others": ids[1:], "disposition": disposition, "trailer": "Source-Row: %s %s" % (rid, disposition),
           "docket_rel": None, "docket_new": None, "edit": "", "manual": []}
    if not rid.startswith("G#"):
        docket, num = rid.rsplit("#", 1)
        src["manual"].append("in %s, row %s: %s" % (docket, num, want))
        return src, skipped
    lead = ("- **%s** " % rid).encode("utf-8")
    path = top / CENTRAL_DOCKET
    committed = git(top, "cat-file", "-e", "HEAD:" + CENTRAL_DOCKET, check=False).returncode == 0
    lines = split_lines(path.read_bytes()) if committed and path.is_file() else []
    hits = [i for i, ln in enumerate(lines) if ln.startswith(lead)]
    body = lines[hits[0]].rstrip(b"\r\n") if len(hits) == 1 else b""
    try:
        line = body.decode("utf-8")
    except UnicodeDecodeError:
        hits = []
    if len(hits) != 1:
        src["manual"].append("in %s, row %s (%s): %s" % (CENTRAL_DOCKET, rid, "no committed %s in this checkout"
                                                          % CENTRAL_DOCKET if not lines else "%d UTF-8 lines start "
                                                          "'- **%s** '" % (len(hits), rid), want))
        return src, skipped
    if CENTRAL_DOCKET in [x for _k, x in changes]:
        raise Refused("the branch edits %s itself, and this landing would edit row %s in it (--source %s): land the "
                      "branch's %s change on main first, or leave --source out and edit the row by hand"
                      % (CENTRAL_DOCKET, rid, kind, CENTRAL_DOCKET))
    m = ROW_HEAD.match(line)
    if kind == "done" and m and m.group(3) in OPEN_GLYPHS:
        new, src["edit"] = m.group(1) + head + m.group(7), "head marked SHIPPED"
    else:
        new = line.rstrip() + " " + note
        src["edit"] = "dated note appended" + ("" if kind != "done" else " (its head is not an open one, so it is "
                                                                          "left as it is)")
    lines[hits[0]] = new.encode("utf-8") + lines[hits[0]][len(body):]
    src["docket_rel"], src["docket_new"] = CENTRAL_DOCKET, b"".join(lines)
    try:
        cand = top / CENTRAL_CANDIDATES
        if cand.is_file() and any(ln.startswith(lead) for ln in split_lines(cand.read_bytes())):
            src["manual"].append("in %s, which holds row %s's head too: %s" % (CENTRAL_CANDIDATES, rid, want))
    except OSError:
        pass
    return src, skipped


def source_text(src):
    """The source row's one line: id, disposition, what the landing does to it, the trailer."""
    parts = ["%s %s" % (src["id"], src["disposition"])]
    if src["docket_new"] is not None:
        parts.append("%s in %s, in the landing commit" % (src["edit"], src["docket_rel"]))
    parts.append("trailer '%s'" % src["trailer"])
    if src["others"]:
        parts.append("also named, not touched: %s" % ", ".join(src["others"]))
    return "; ".join(parts)


def say_source(p, commit):
    """After the byte check: what the landing commit did for the source row, and every edit left to a hand."""
    src = p.get("source")
    if src:
        print("SOURCE ROW: %s (commit %s)" % (source_text(src), commit[:7]))
        for m in src["manual"]:
            print("SOURCE ROW NOT EDITED by this landing -- make this edit by hand: %s" % m)
    skipped = p.get("source_skipped") or []
    if skipped:
        print("SOURCE ROW SKIPPED: %s (not in this repo's live docket)" % ", ".join(skipped))


# BATCHES in the docstring.
BATCH_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
BATCH_DIR = "land-build-batches"
BATCH_STALE_H = 3.0
CLOSE_BATCH = "--close-batch"
BATCHES = "--batches"


def batch_root(top):
    """<git common dir>/land-build-batches: one per repository, shared by its worktrees, in no tracked tree."""
    d = Path(out(git(top, "rev-parse", "--git-common-dir")))
    return (d if d.is_absolute() else Path(top) / d) / BATCH_DIR


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(json.dumps({k: v for k, v in data.items() if k != "_file"}, indent=1).encode("utf-8"))
    os.replace(str(tmp), str(path))


BATCH_LOCK = ".lock"
BATCH_LOCK_STALE_S = 60.0     # the lock is held for milliseconds; one this old was left by a holder that died
BATCH_LOCK_WAIT_S = 90.0


@contextlib.contextmanager
def batch_lock(root, name, wait_s=None, stale_s=None):
    """The batch's one lock, <root>/<name>/.lock, created with os.O_EXCL: every record write and the archival hold it,
    so a close cannot archive a record between a landing's look and its write (a Codex review, 2026-11-22). A lock
    older than stale_s is removed as a dead holder's; one still held after wait_s is Refused, its file left as it is."""
    wait_s = knob("LAND_BUILD_BATCH_LOCK_WAIT_S", BATCH_LOCK_WAIT_S) if wait_s is None else wait_s
    stale_s = BATCH_LOCK_STALE_S if stale_s is None else stale_s
    path = root / name / BATCH_LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + wait_s
    while True:
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0))
            break
        except (FileExistsError, PermissionError):   # PermissionError: Windows, a lock file being deleted
            try:
                if time.time() - path.stat().st_mtime > stale_s:
                    path.unlink()
                    continue
            except FileNotFoundError:
                continue
            except OSError:
                pass
            if time.time() >= deadline:
                raise Refused("batch %s's lock %s is still held after %g s; if no land-build runs, delete it" % (
                    name, path, wait_s))
            time.sleep(0.05)
    try:
        os.write(fd, b"%d\n" % os.getpid())
        os.close(fd)
        yield
    finally:
        try:
            path.unlink()
        except OSError:
            pass


def batch_landings(root, name):
    """The batch's OPEN landings (each still owed the full tier), oldest first; each record carries its file."""
    d = root / name
    recs = []
    for f in (sorted(d.glob("landing-*.json")) if d.is_dir() else []):
        try:
            r = json.loads(f.read_bytes().decode("utf-8"))
            if not isinstance(r, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as e:
            r = {"commit": f.stem[len("landing-"):], "item": "(unreadable record: %s)" % e}
        r["_file"] = f
        recs.append(r)
    return sorted(recs, key=lambda r: r.get("landed_at") or 0)


def open_batches(root):
    """{name: open landings} for every batch that still owes its full tier."""
    found = {}
    for d in (sorted(root.iterdir(), key=lambda x: x.name) if root.is_dir() else []):
        recs = batch_landings(root, d.name) if d.is_dir() else []
        if recs:
            found[d.name] = recs
    return found


def landing_line(r):
    rc, v = r.get("verify_rc"), r.get("verify")
    return "%s %s -- its verify: %s" % (str(r.get("commit") or "?")[:7], r.get("item") or "?", "%s (%s)" % (
        v, "rc %s" % rc if rc is not None else "no result recorded") if v else "none (--no-verify)")


def owed_cmd(name):
    return "python \"%s\" %s %s --verify \"<the project's full quick tier>\"" % (os.path.abspath(__file__), CLOSE_BATCH,
                                                                             name)


def record_batch(p, a, commit):
    """--batch: this landing's record in its batch, written once its commit is byte-checked; the record, or None when
    it could not be written (said loudly: then no batch owes this landing's tier)."""
    try:
        root = batch_root(p["top"])
        with batch_lock(root, a.batch):
            prior = batch_landings(root, a.batch)
            rec = {"commit": commit, "item": a.item if a.item is not None else "(no item) " + a.no_item.strip(),
                   "subject": a.subject.strip(), "verify": a.verify, "pre_verify": a.pre_verify, "verify_rc": None,
                   "landed_at": time.time(), "head_before": p["head"]}
            rec["_file"] = root / a.batch / ("landing-%s.json" % commit)
            write_json(rec["_file"], rec)
    except (OSError, Refused) as e:
        print("BATCH %s: this landing could NOT be recorded (%s), so no batch owes its full tier: run the project's "
              "full quick tier yourself" % (a.batch, e))
        return None
    if prior:
        print("BATCH %s: landing %s recorded, joining %d open landing(s) since %s" % (
            a.batch, commit[:7], len(prior), stamp(prior[0].get("landed_at") or 0)))
    else:
        print("BATCH %s: a new batch, opened by landing %s" % (a.batch, commit[:7]))
    return rec


def batch_owed(a, rec, verify_rc):
    """After the targeted verify: its exit code into the record, and the line saying the batch's full tier is owed.
    Under the batch lock. The record was written before the verify, so a close may have archived it meanwhile: then
    the result goes into the ARCHIVED record and nothing is reopened (writing the old path recreated an open record
    for a landing whose tier had passed: a Codex review, 2026-11-22)."""
    if not a.batch or rec is None:
        return
    rec["verify_rc"] = verify_rc
    root = rec["_file"].parent.parent
    archived = None
    try:
        with batch_lock(root, a.batch):
            if rec["_file"].exists():
                write_json(rec["_file"], rec)
            else:
                moved = sorted((root / a.batch).glob("closed-*/" + rec["_file"].name))
                archived = moved[-1] if moved else ""
                if moved:
                    write_json(moved[-1], rec)
            n = len(batch_landings(root, a.batch))
    except (OSError, Refused) as e:
        print("BATCH %s: the verify's result could not be written to %s (%s)" % (a.batch, rec["_file"], e))
        return
    if archived:
        print("BATCH %s: closed while this landing's verify ran (its full tier passed on a HEAD holding it); the "
              "verify's result is written to the archived record %s, and nothing is open for it" % (a.batch, archived))
    elif archived == "":
        print("BATCH %s: this landing's record left the batch while its verify ran and is not in a closed folder; "
              "its result is not recorded, and nothing is open for it" % a.batch)
    if n:
        print("BATCH %s: this landing ran its targeted verify only; the batch's FULL tier is OWED for its %d open "
              "landing(s): %s" % (a.batch, n, owed_cmd(a.batch)))


def batch_notice(p, a):
    """A landing outside any batch: one OPEN BATCH line per open batch whose first landing is BATCH_STALE_H hours old
    or more (LAND_BUILD_BATCH_STALE_H, honoured only with LAND_BUILD_TEST=1). Never raises, never refuses."""
    if a.batch:
        return
    try:
        found = open_batches(batch_root(p["top"]))
    except Exception:  # noqa: BLE001 -- an informational line only
        return
    limit = knob("LAND_BUILD_BATCH_STALE_H", BATCH_STALE_H) * 3600
    for name, recs in found.items():
        t = recs[0].get("landed_at") or 0
        if time.time() - t >= limit:
            print("OPEN BATCH %s: %d landing(s), the first at %s (%.1f h ago), still owe the batch's full tier: %s"
                  % (name, len(recs), stamp(t), (time.time() - t) / 3600.0, owed_cmd(name)))


def main_top(repo):
    """The main checkout, refused when this runs in a linked worktree (its tree is not main's)."""
    here = Path(out(git(repo or os.getcwd(), "rev-parse", "--show-toplevel")))
    top = Path(worktrees(here)[0]["path"])
    if not same_path(here, top):
        raise Refused("run this from the main checkout %s (or pass --repo %s); it runs in %s" % (top, top, here))
    return top


def tree_state(tree, when, name):
    """(HEAD, the tracked paths changed and uncommitted) of the close's own tree; Refused when git cannot read either,
    so a read that failed never passes as a clean tree at the right HEAD."""
    head = git(tree, "rev-parse", "--verify", "HEAD", check=False)
    status = git(tree, "status", "--porcelain", "-z", "--untracked-files=no", check=False)
    if head.returncode or status.returncode:
        bad = head if head.returncode else status
        raise Refused("the tier's own worktree %s could not be read %s (git rc %d: %s), so nothing says it held HEAD as "
                      "committed: nothing in batch %s is closed" % (tree, when, bad.returncode, tail_text(bad, 5), name))
    return out(head), zlist(status)


# The close's own tree (measured 2026-12-18: a 2 h 6 min tier, 216 suites, 0 failed, thrown away because a notes
# commit landed on main 35 seconds after it started). <parent of the main checkout>/<repo>-close-<batch>-<sha7>-<random>:
# beside the main checkout, never inside it (its tests would scan a second copy of the tree), and short (Windows fails
# some writes past 259 characters), so the repo's and the batch's names are cut.
CLOSE_TREE = "%s-close-%s-%s-"


def add_close_tree(top, name, h0):
    """A detached worktree at h0 beside the main checkout, made with `git worktree add --detach`; Refused, with no tier
    run, when it cannot be made. Anything the attempt left is removed, a Ctrl-C (KeyboardInterrupt) during it too,
    which then goes on up after a `LEFTOVER:` line for what could not be removed."""
    try:
        tree = Path(tempfile.mkdtemp(prefix=CLOSE_TREE % (Path(top).name[:32], name[:16], h0[:7]),
                                     dir=str(Path(top).parent)))
    except OSError as e:
        raise Refused("the tier's own worktree could not be made beside the main checkout, in %s (%s): no tier ran, and "
                      "nothing in batch %s is closed" % (Path(top).parent, e, name))
    try:
        git(top, "worktree", "add", "--detach", str(tree), h0)
    except BaseException as e:  # noqa: BLE001 -- Ctrl-C too: what the add registered or wrote goes, then e goes on
        left = remove_close_tree(top, tree)
        if not isinstance(e, Refused):
            if left:
                print("LEFTOVER: " + left)
            raise
        raise Refused("the tier's own worktree %s could not be made at HEAD %s: no tier ran, and nothing in batch %s is "
                      "closed -- %s%s" % (tree, h0[:7], name, e, "; LEFTOVER: " + left if left else ""))
    return tree


def remove_close_tree(top, tree):
    """Remove the close's own worktree (`git worktree remove --force`, then `git worktree prune`, then what is left of
    a folder git no longer lists); "" when it is gone, else the LEFTOVER line. Never raises: the close's verdict does
    not depend on it, the folder being outside the main checkout."""
    why = ""
    try:
        rm = git(top, "worktree", "remove", "--force", str(tree), check=False)
        if rm.returncode:
            why = tail_text(rm, 5)
        git(top, "worktree", "prune", check=False)
        registered = any(same_path(r["path"], tree) for r in worktrees(top))
    except (Refused, OSError) as e:
        registered, why = True, why or str(e)
    if not registered and os.path.lexists(str(tree)):
        shutil.rmtree(str(tree), ignore_errors=True)
    if not registered and not os.path.lexists(str(tree)):
        return ""
    cmd = ('git -C "%s" worktree remove --force "%s" && git -C "%s" worktree prune' % (top, tree, top) if registered
           else 'rm -rf "%s"' % tree)
    return ("the tier's own worktree %s is left (%s); %s; once the holder is gone: %s -- it is outside the main "
            "checkout, so the close's verdict stands%s" % (tree, "git still lists it" if registered else
                                                           "git no longer lists it", HOLDERS, cmd,
                                                           " (git: %s)" % why if why else ""))


def newer_main_record(top, prev, h0, since):
    """Why the main checkout's last-tier record prev may be newer than the close's own tier, so the re-key must leave
    it: it started at or after the moment the close began (another session's tier, on a commit made while the close's
    ran, can get the machine's tier lock first), or its commit is not in h0 (main moved on, or off, the HEAD the tier
    ran on). "" when the close's record may replace it (none, or an older one on a commit h0 holds). Close review
    2026-12-19: the re-key replaced a red record on main's newer HEAD with the close's green one on h0."""
    if not isinstance(prev, dict):
        return ""
    t = prev.get("started_epoch")
    if not isinstance(t, (int, float)) or isinstance(t, bool):
        return "it holds no start time, so nothing says it is older than this close"
    if t >= since:
        return "it started after this close began (at %s), so it may be newer than the close's own" % stamp(t)
    sha = prev.get("sha")
    rc = (git(top, "merge-base", "--is-ancestor", sha, h0, check=False).returncode
          if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40,64}", sha) else None)
    if rc != 0:
        return "its commit %s is not in HEAD %s the tier ran on%s" % (
            str(sha)[:7] if sha else "(none)", h0[:7], "" if rc == 1 else " (git could not place it: rc %s)" % rc)
    return ""


def rekey_tier_record(top, tree, h0, since):
    """The close's tier wrote its last-tier record (machine_load.py) under the key of the cwd it ran in, the close's
    own worktree, which no reader asks for: make it the main checkout's record (project and key the main checkout's,
    sha h0, red carried against the main checkout's old record) and remove the worktree-keyed file. One TIER RECORD
    line either way. Never raises: the record is reporting, never a gate."""
    mod, why = machine_load()
    if mod is None:
        print("TIER RECORD: the tier's last-tier record was not moved to the main checkout (%s)" % why)
        return
    try:
        last = mod.last_dir()
        key, main_key = mod.project_key(str(tree)), mod.project_key(str(top))
        names = os.listdir(str(last)) if last.is_dir() else []
        name = next((n for n in names if n.casefold() == (key + ".json").casefold()), None)
        rec = json.loads((last / name).read_bytes().decode("utf-8")) if name else None
        t = rec.get("started_epoch") if isinstance(rec, dict) else None
        if not isinstance(t, (int, float)) or isinstance(t, bool) or t < since:
            print("TIER RECORD: the tier wrote no last-tier record under its worktree's key (%s.json) since this close "
                  "began, so the main checkout's record (%s.json) is unchanged" % (key, main_key))
            return
        path = last / next((n for n in names if n.casefold() == (main_key + ".json").casefold()), main_key + ".json")
        try:
            prev = json.loads(path.read_bytes().decode("utf-8"))
        except (OSError, ValueError):
            prev = None
        own, newer = mod.tier_verdict(rec), newer_main_record(top, prev, h0, since)
        rec.update(project=mod.norm_path(str(top)), key=main_key, sha=h0)
        rec["carried_red"] = mod.carried_red(prev, rec)
        rec["verdict"] = mod.tier_verdict(rec)
        if not newer:
            write_json(path, rec)
        os.remove(str(last / name))
        if newer:
            print("TIER RECORD: the main checkout's last-tier record (%s) is left as it was: %s; the close's own (%s, "
                  "on HEAD %s) does not replace it, and the one under its worktree's key is removed"
                  % (path, newer, own, h0[:7]))
            return
        print("TIER RECORD: the tier's last-tier record (%s, on HEAD %s) is now the main checkout's, %s; the one under "
              "its worktree's key is removed" % (rec["verdict"], h0[:7], path))
    except Exception as e:  # noqa: BLE001 -- the record is reporting, never a gate
        print("TIER RECORD: the tier's last-tier record could not be moved to the main checkout (%s: %s)"
              % (type(e).__name__, e))


def run_close(a):
    """The batch's full tier, once, on the HEAD read before it starts, in a worktree of its own; see BATCHES in the
    docstring."""
    top = main_top(a.repo)
    root = batch_root(top)
    recs = batch_landings(root, a.name)
    if not recs:
        raise Refused("no open batch named %s (open: %s): nothing there owes a tier"
                      % (a.name, ", ".join(sorted(open_batches(root))) or "none"))
    shell = verify_shell(top)
    check_verify(a.verify, shell)
    check_memory(argparse.Namespace(verify=a.verify, pre_verify=None))
    h0 = out(git(top, "rev-parse", "--verify", "HEAD"))
    print("CLOSE BATCH %s: the full tier, once, on HEAD %s, for its %d open landing(s):" % (a.name, h0, len(recs)))
    for r in recs:
        print("  " + landing_line(r))
    since, tier_started = time.time(), False
    tree = add_close_tree(top, a.name, h0)
    try:
        print("TIER TREE: the tier runs in its own worktree %s, detached at HEAD %s, outside the main checkout %s; a "
              "commit to main while it runs does not change the files it reads or void its result" % (tree, h0, top))
        head0, dirty0 = tree_state(tree, "before the tier", a.name)
        if head0 != h0:
            raise Refused("the tier's own worktree %s is at HEAD %s, not %s, before the tier ran (a checkout hook?): no "
                          "tier ran, and nothing in batch %s is closed" % (tree, head0[:7], h0[:7], a.name))
        if dirty0:
            raise Refused("the tier's own worktree %s has uncommitted changes in %d tracked path(s) the moment it was "
                          "made (a checkout hook or a filter wrote them), so it does not hold HEAD %s as committed: no "
                          "tier ran, and nothing in batch %s is closed: %s" % (tree, len(dirty0), h0[:7], a.name,
                                                                               ", ".join(dirty0[:12])))
        print("VERIFY: %s  (through %s)" % (a.verify, shell["label"]))
        say_tier("the batch's full tier")
        sys.stdout.flush()
        sys.stderr.flush()
        tier_started = True
        rc = run_verify(a.verify, shell, str(tree))
        if rc < 0:
            rc = 128 - rc
        h1, dirty1 = tree_state(tree, "after the tier", a.name)
    finally:
        left = remove_close_tree(top, tree)
        if left:
            print("LEFTOVER: " + left)
        if tier_started:
            rekey_tier_record(top, tree, h0, since)
    moved = out(git(top, "rev-parse", "--verify", "HEAD", check=False))
    if moved and moved != h0:
        print("MAIN MOVED: %s -> %s while the tier ran; the tier ran on its own tree at %s, so the move does not touch "
              "its result" % (h0[:7], moved[:7], h0[:7]))
    if h1 != h0:
        raise Refused("the tier's own tree moved from HEAD %s to %s while the tier ran (rc %d): something in the tier "
                      "committed or checked out there, so the result stands for no one tree, and nothing in batch %s is "
                      "closed; run --close-batch %s again" % (h0[:7], h1[:7], rc, a.name, a.name))
    if dirty1:
        raise Refused("tracked paths in the tier's own tree changed while the tier ran (rc %d) and were left "
                      "uncommitted, so it read files HEAD %s does not hold: the result stands for no one tree, and "
                      "nothing in batch %s is closed: %s -- a suite writes into its checkout; find it" % (
                          rc, h0[:7], a.name, ", ".join(dirty1[:12])))
    recs = batch_landings(root, a.name)   # read again: a landing may have joined while the tier ran
    if rc:
        print("BATCH %s FULL TIER FAILED rc %d on HEAD %s: nothing is closed; the batch's %d open landing(s), any of "
              "which may be the cause:" % (a.name, rc, h0, len(recs)))
        for r in recs:
            print("  " + landing_line(r))
        return rc
    kept = []
    with batch_lock(root, a.name):
        recs = batch_landings(root, a.name)   # under the lock: what is open now is what may be archived
        covered = [r for r in recs if git(top, "merge-base", "--is-ancestor", str(r.get("commit")), h0,
                                          check=False).returncode == 0]
        later = [r for r in recs if r not in covered]
        if not covered:
            raise Refused("the tier passed on HEAD %s, but none of batch %s's open landings is in that HEAD, so it "
                          "closes none" % (h0[:7], a.name))
        closed = root / a.name / ("closed-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), h0[:7]))
        write_json(closed / "close.json", {"head": h0, "verify": a.verify, "rc": rc, "closed_at": time.time(),
                                           "landings": [r.get("commit") for r in covered]})
        for r in covered:
            try:
                os.replace(str(r["_file"]), str(closed / r["_file"].name))
            except OSError as e:
                kept.append("%s (%s)" % (r["_file"], e))
    print("BATCH %s CLOSED: the full tier passed rc 0 on HEAD %s, which holds its %d landing(s):"
          % (a.name, h0, len(covered)))
    for r in covered:
        print("  " + landing_line(r))
    for k in kept:
        print("NOT ARCHIVED, so it stays open and owes a tier: %s" % k)
    if later:
        print("BATCH %s stays OPEN: %d landing(s) not in HEAD %s still owe the full tier: %s"
              % (a.name, len(later), h0[:7], owed_cmd(a.name)))
        for r in later:
            print("  " + landing_line(r))
    return 0


def close_batch(argv):
    """--close-batch NAME --verify "<full tier>" [--repo R]."""
    ap = argparse.ArgumentParser(prog="land-build.py --close-batch",
                                 description="Run a batch's full tier once and close the landings it covers.")
    ap.add_argument(CLOSE_BATCH, dest="name", required=True, metavar="NAME")
    ap.add_argument("--verify", required=True, metavar="COMMAND", help="the project's full quick tier")
    ap.add_argument("--repo", help="the main checkout (default: the current directory)")
    a = ap.parse_args(argv)
    if not BATCH_NAME.match(a.name):
        ap.error("--close-batch %r is not a batch name" % a.name)
    if not a.verify.strip():
        ap.error("--verify is empty: name the project's full quick tier")
    try:
        return run_close(a)
    except HeadroomLow as e:
        print("REFUSED: %s" % e)
        return EXIT_HEADROOM
    except Refused as e:
        print("REFUSED: %s" % e)
        return EXIT_REFUSED


def list_batches(argv):
    """--batches [--repo R]: the open batches and their landings."""
    ap = argparse.ArgumentParser(prog="land-build.py --batches", description="List the open batches.")
    ap.add_argument(BATCHES, action="store_true", required=True)
    ap.add_argument("--repo", help="the checkout (default: the current directory)")
    a = ap.parse_args(argv)
    try:
        root = batch_root(Path(out(git(a.repo or os.getcwd(), "rev-parse", "--show-toplevel"))))
        found = open_batches(root)
    except (Refused, OSError) as e:
        print("REFUSED: %s" % e)
        return EXIT_REFUSED
    if not found:
        print("OPEN BATCHES: none (%s)" % root)
        return 0
    print("OPEN BATCHES: %d, each owing one full tier: %s" % (len(found), owed_cmd("<name>")))
    for name, recs in found.items():
        t = recs[0].get("landed_at") or 0
        print("  %s: %d landing(s), the first at %s (%.1f h ago)" % (name, len(recs), stamp(t),
                                                                     (time.time() - t) / 3600.0))
        for r in recs:
            print("    " + landing_line(r))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == [REVIEW_CHILD] and len(argv) == 2:
        return review_child(argv[1])
    if argv[:1] == [CODEX_RESULT] and len(argv) == 2:
        return codex_result(argv[1])
    if CLAUDE_REVIEW in argv:
        return claude_review(argv)
    if REVIEWS_OWED in argv:
        return reviews_owed(argv)
    if CLOSE_BATCH in argv:
        return close_batch(argv)
    if BATCHES in argv:
        return list_batches(argv)
    ap = argparse.ArgumentParser(description="Land a build helper's branch on the main checkout in one command.")
    ap.add_argument("worktree", help="the build helper's linked worktree")
    it = ap.add_mutually_exclusive_group(required=True)
    it.add_argument("--item", help="the queue entry: its exact title (after '## YYYY-MM-DD · '), or that whole "
                                   "heading as written, 'YYYY-MM-DD · <title>'")
    it.add_argument("--no-item", metavar="WHY",
                    help="land a branch with no queue entry (a fix-forward of a landed build, a design build): no "
                         "queue edit and no Upgrade: trailer, every other check kept; WHY is one line, printed")
    ap.add_argument("--subject", required=True, help="the commit subject")
    ap.add_argument("--upgrade", help="the Upgrade: trailer's one plain sentence (required with --item; refused with "
                                      "--no-item, which writes no Upgrade: trailer)")
    ap.add_argument("--body-file", help="a file holding the commit body (UTF-8)")
    ap.add_argument("--trailer", action="append", default=[], help="an extra 'Key: value' trailer line, repeatable")
    v = ap.add_mutually_exclusive_group(required=True)
    v.add_argument("--verify", metavar="COMMAND",
                   help="the project's verify loop, run from the main checkout. On Windows it runs through Git for "
                        "Windows' bash, so a chain like 'bash a.sh && bash b.sh' works as written; write paths with "
                        "forward slashes (a backslash is refused). With no Git bash it falls back to cmd.exe and "
                        "refuses a command holding ' or &&. /bin/sh elsewhere")
    v.add_argument("--no-verify", action="store_true", help="run no verify (says so loudly)")
    ap.add_argument("--pre-verify", metavar="COMMAND",
                    help="the project's lint command, run IN THE BUILD WORKTREE (the committed branch) before "
                         "anything on main changes, through the same shell as --verify; a non-zero exit refuses "
                         "the landing (exit %d). Without it one line says no lint roster was run" % EXIT_PRE_VERIFY)
    ap.add_argument("--wait-for-room", type=float, metavar="MINUTES",
                    help="wait up to MINUTES for two passing memory reads in a row, checking every %g seconds "
                         "before any test tier; exit 75 with nothing changed at the limit" % ROOM_POLL_S)
    ap.add_argument("--queue", default=DEFAULT_QUEUE, help="the queue file, relative to the checkout (default: %s)"
                    % DEFAULT_QUEUE)
    ap.add_argument("--repo", help="the main checkout (default: the current directory)")
    ap.add_argument("--dry-run", action="store_true", help="check everything, print the plan, change nothing")
    c = ap.add_mutually_exclusive_group()
    c.add_argument("--no-codex-review", action="store_true",
                   help="start no Codex review: for a trivial or mechanical diff, one Codex already reviewed this "
                        "session, or content the project's rules keep out of an external prompt")
    c.add_argument("--codex-wait-min", type=float, default=CODEX_WAIT_MIN, metavar="N",
                   help="after the verify, wait up to N minutes for the review (default %g; 0 waits not at all)"
                        % CODEX_WAIT_MIN)
    ap.add_argument("--batch", metavar="NAME",
                    help="land into batch NAME: run this landing's targeted --verify, record it in the batch, and owe "
                         "one full tier for the batch (--close-batch NAME --verify \"<full tier>\"; --batches lists them)")
    ap.add_argument("--source", nargs="+", metavar="KIND",
                    help="what this landing did to the docket row its entry's Source names: done, remaining \"<what is "
                         "left>\" or adoption \"<what must be seen>\" (required when the Source names a row id)")
    ap.add_argument("--build-review", metavar="FILE",
                    help="a Codex-written build's Claude review (a codex/ branch, or one an implement call names): "
                         "first line `TREE <the tip's tree sha>`, a line `VERDICT: PASS`, and one line each "
                         "`REVIEWER-SESSION: <id>`, `BUILD-SESSION: <id>` (a different session), `BRIEF: <path or "
                         "description>` and `CHECKS: <the checks run>`. Required for one (exit %d without a current "
                         "passing one), refused for any other branch; no Codex review starts" % EXIT_BUILD_REVIEW)
    a = ap.parse_args(argv)
    if a.wait_for_room is not None and (a.wait_for_room <= 0 or not math.isfinite(a.wait_for_room * 60)):
        ap.error("--wait-for-room must be a finite number greater than 0, with a finite limit in seconds")
    if a.codex_wait_min < 0:
        ap.error("--codex-wait-min must be 0 or more")
    if a.batch is not None and not BATCH_NAME.match(a.batch):
        ap.error("--batch %r: a name of letters, digits, '.', '_' or '-' (at most 64), starting with a letter or digit"
                 % a.batch)
    if a.source is not None:
        if a.no_item is not None:
            ap.error("--source with --no-item: a landing with no queue entry has no Source bullet to close")
        kind, rest = a.source[0], a.source[1:]
        if (kind not in SOURCE_KINDS or len(rest) != (0 if kind == "done" else 1)
                or any(not r.strip() or "\n" in r.strip() for r in rest)):
            ap.error("--source takes done, remaining \"<what is left>\" or adoption \"<what must be seen>\" (one "
                     "non-empty line), not %r" % " ".join(a.source))
    if a.no_item is not None:
        if not a.no_item.strip() or "\n" in a.no_item.strip():
            ap.error("--no-item must be one non-empty line: why this landing has no queue entry")
        if a.upgrade is not None:
            ap.error("--upgrade with --no-item: a landing with no queue entry writes no Upgrade: trailer (the ledger "
                     "reads that trailer as a delivered queued upgrade)")
    elif a.upgrade is None or not a.upgrade.strip() or "\n" in a.upgrade.strip():
        ap.error("--upgrade must be one non-empty line: the sentence the Upgrade: trailer records")
    if not a.subject.strip() or "\n" in a.subject.strip():
        ap.error("--subject must be one non-empty line")
    if a.verify is not None and not a.verify.strip():
        ap.error("--verify is empty: name the project's verify loop, or pass --no-verify")
    if a.pre_verify is not None and not a.pre_verify.strip():
        ap.error("--pre-verify is empty: name the project's lint command, or leave the flag out")
    for t in a.trailer:
        if not TRAILER.match(t.strip()) or t.strip().lower().startswith("upgrade:"):
            ap.error("--trailer %r is not one 'Key: value' line (and Upgrade: comes from --upgrade)" % t)
        if t.strip().lower().startswith(CODEX_BUILD_KEY.lower() + ":"):
            ap.error("--trailer %r: the landing writes the %s: trailer itself, from codex-ask's call log, on a "
                     "Codex-written build only" % (t, CODEX_BUILD_KEY))
    if a.body_file:
        try:
            body = Path(a.body_file).read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as e:
            ap.error("--body-file: %s" % e)
        if re.search(r"^Upgrade:", body, re.M):
            ap.error("--body-file holds an Upgrade: line; the trailer comes from --upgrade, once")
    p = {}
    try:
        p = plan(a)
        say_codex_build(p)
        batch_notice(p, a)
        # Before anything changes: a warning, never a refusal, and no exit code of its own.
        p["parent_note"] = parent_check(p["wt"])
        # Before anything starts a tier, on a dry run too: under the machine's memory floor nothing changes (exit 75).
        if check_memory(a):
            p.update(plan(a))
        if a.dry_run:
            return show(p, a)
        # In the worktree, before the review and before anything on main: a refusal here changes nothing.
        run_pre_verify(p, a)
        if a.pre_verify:
            # The pre-verify took minutes: plan again, so main is checked right before the landing writes it.
            p = replan(p, a)
        # Claude reviews earlier landings here still owe: one line beside the review's start line, or none.
        owed_notice(p)
        # Whether this landing committed, for the Claude review its Codex review may leave owed (claude_owed): None
        # (not known) until land() returns or raises; land() sets True the moment its commit is made.
        p["committed"] = None
        # Before the commit, and never waited on here: the review never gates the landing.
        p["codex"] = codex_start(p, a)
        rc = land(p, a)
        p["committed"] = True
    except PreVerifyFailed as e:
        print("PRE-VERIFY FAILED: %s" % e)
        rc = EXIT_PRE_VERIFY
    except HeadroomLow as e:
        print("REFUSED: %s" % e)
        rc = EXIT_HEADROOM
    except BuildReviewMissing as e:
        print("REFUSED: %s" % e)
        rc = EXIT_BUILD_REVIEW
    except Refused as e:
        print("REFUSED: %s" % e)
        rc = EXIT_REFUSED
        committed_nothing(p)
    except Mismatch as e:
        print("MISMATCH: %s" % e)
        rc = EXIT_MISMATCH
        p["committed"] = True
    except Kept as e:
        print("KEPT: %s" % e)
        rc = EXIT_KEPT
        p["committed"] = True
    except UndoFailed as e:
        print("UNDO FAILED: %s" % e)
        rc = EXIT_UNDO_FAILED
        committed_nothing(p)
    codex_finish(p, a)
    return rc


if __name__ == "__main__":
    sys.exit(main())
