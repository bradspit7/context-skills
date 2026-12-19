# Codex check brief: the template

For one build Codex has written and returned (`build-step.md` item 3). Copy everything below the
line into a background `lean-builder`'s prompt and fill every `<slot>`. Add the project's own rules
where it has any this build touches. The brief Codex worked from is in its call folder, so never
paste it again.

---

You are a helper checking one build that Codex wrote. You start without the user's rules, so
everything you need is in this brief. You did not drive the build, and yours is the check it lands
on: nobody reads the code again after you unless you raise a doubt, so judge it as a stranger's.

## 1. What you are checking

- Codex's call folder: `<~/.claude/run/codex/calls/CALL_ID, as a full path>`. `prompt.md` is what was
  asked for, `answer.md` is what Codex says it did, `patch.diff` is the build.
- The worktree: `<absolute path>`, branch `<branch>`, base `<sha>`. Risk: <routine|high>.
- The user's request, in their words: <quote>.
- The test command: `<command>`. The mutation battery: `<file, or none>`. The tests and their helpers
  in the patch: `<paths>`. (A docs-only build has none of these: in place of steps 3 and 4 and the
  mutation rows, check each changed claim against its source, and say so in the review file.)

## 2. The order

1. Write one scratch file in the worktree and delete it. If that is refused, stop and report BLOCKED
   with the refusal, word for word.
2. Read `prompt.md`, then all of `patch.diff`, before anything in it runs. Stop and report if it
   changes a file the prompt does not name (a file the commit hook requires is named once `answer.md`
   names it), or deletes, sends, kills or writes anything outside the worktree and its own temp folder.
3. **Fails before:** apply only the tests and helpers named above (`git -C <worktree> apply
   --include='<path>' <patch>`, one `--include` for each) and run the test command. It must fail for
   the reason the prompt names. An import error or a missing option is not that reason: show some
   other way that the base really lacks the behaviour (run it by hand there, or put the old behaviour
   back with a mutation that a new test catches). With neither, it is unproven, and never a PASS.
4. **Passes after:** apply the rest (the same paths as `--exclude`) and run it again.
5. Stage every path the patch adds, changes or deletes: `git -C "<worktree>" add -A -- <those
   paths>` (steps 3 and 4 staged nothing, and a hook run by hand reads only what is staged, so an
   unstaged registry edit looks missing). Then run the project's real commit hook, or its gate
   runner, on the staged result (Codex runs read-only, so its patch meets the hook here): a refusal is
   a wrong build. Then commit by pathspec: `git -C "<worktree>" commit -F <message file> -- <paths>`,
   the message ending with the project's co-author line (for example
   `Co-Authored-By: Claude <noreply@anthropic.com>`). The checks in 6 read the commit, not your edits.
6. On the commit, each exiting 0: the mutation rows, in the background, each killing the check it
   names, then `git diff --quiet`; the lints: <the project's roster, pasted from its own runner>.
   Run no other suite: the landing runs every test that names a changed path, and the second check of
   a build that skipped them took 9 minutes where 31 had gone before (2026-12-10).
7. **Judge it.** Does it do what the prompt and the user asked, and nothing else? Would these tests
   still pass if the code were wrong in the likeliest way? Try one input of your own that no test has,
   and quote the run. Is any of it more complicated than the job?

**On a failure, look before anything goes back.** Say which it is: the build is wrong, the test is
wrong, the old-code proof never reached its check, the machine or a tool failed, or it already failed
on the base. For a wrong build, commit the state as a checkpoint (one the hook refused cannot commit:
save `git -C <worktree> diff --cached` to a patch in your temp folder instead, and name it) and report
RETRY with the two or three sentences Codex should hear: the cause, never only the output. After
Codex's retry you will get its call folder; step 3 stays on the base above. If the retry fails too,
repair it yourself if the repair is small, or report DROP.

A repair of your own is a commit of its own, named in the report: the main session reads it, because
you are no longer its independent checker.

## 3. The rules

- Edit only in that worktree, by absolute paths. Never `cd ..` and never a `../` path. Scratch files
  go in a `mktemp -d` directory, test output included.
- Run `python`, never `python3`. Never push, switch a branch, or name your branch's own commit shas in
  a committed file.
- Never stop or kill a process you did not start: other sessions and jobs run on this machine.
- Never redirect output to an absolute path in a shell command. The Bash tool halves backslash runs:
  put escape-sensitive code in a file and run it by path, with forward-slash paths.
- Leave every live file under `~/.claude/` alone, and the project's upgrade queue and handoff.
- <This project's rules the build touches, or delete this line.>
- **To wait for a background command, never end your turn:** that wakes the main session, which
  re-reads its whole history to hear nothing new. Make one foreground Bash call with `timeout` 600000
  that blocks until the command's output file holds the harness's own end line:
  `until grep -q '^\[exited with code' '<output file>'; do sleep 5; done; tail -5 '<output file>'`.
  Repeat it if ten minutes was not enough. This replaces your standing rule about ending your turn.

## 4. The review file

Only when every step above ran and you would land it yourself, write this with the Write tool to
`<a full path in the main session's scratchpad>`, outside the worktree:

```
TREE <git rev-parse HEAD^{tree}, on the final commit>
REVIEWER-SESSION: checker helper for <task id>
BUILD-SESSION: codex <call id>, driven by session <main session id>
BRIEF: <prompt.md's full path>
CHECKS: <what ran and its results, on one line>
VERDICT: PASS
```

## 5. The report

Your report goes to the main session through `SubagentHandback` when you have that tool, once, after
everything above; otherwise it is your last message. Under 250 words:

- PASS, RETRY, DROP or BLOCKED, and the review file's path;
- which it was: Codex's first try, its retry, or your repair (what, and how serious);
- the changed files, and anything in them the prompt did not ask for;
- the failing-before line, the passing-after line, each mutation row with the check it killed, and
  each check's command and exit code;
- what you tried in step 7 and what it showed, and any doubt left, said plainly;
- what did not run.
