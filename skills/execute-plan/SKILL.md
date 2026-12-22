---
name: execute-plan
description: "Execute a written implementation plan task-by-task in the current session — per-task verification, evidence before completion claims, stop-on-blocker. Drop-in replacement for superpowers:executing-plans. Use when a plan exists (docs/superpowers/plans/) and its tasks are coupled or sequential; for mostly-independent tasks prefer orchestrate."
---

# Execute-plan — run a written plan with discipline

Load the plan, verify its assumptions, execute every task with its verification, report with evidence. This replaces `superpowers:executing-plans`; where they conflict, this wins.

## Step 1 — Load and currency-check

1. Read the plan file **in full** (chunk past any truncation).
2. Read the spec it cites if anything is ambiguous.
3. **Verify the plan's assumptions still hold before task 1:** the files it modifies exist at the cited paths, the branch state matches what it expects, the verify-loop commands it names actually run here. Plans go stale the same way handoffs do — a plan written three sessions ago describes a repo that may have moved.
   Run `python $HOME/.claude/skills/execute-plan/scripts/plan-preflight.py <plan>` before task 1. A missing path, missing command or non-ancestor starting revision it names means a stale plan: stop and surface the report before executing, unless the plan itself shows that line was misread (a path the plan roots in another folder, a code line read as a command). Exit 2 means it could not read the plan; when it says it found nothing to check, the plan's form is not one it reads, so make the checks below by hand.

   **Separate CURRENCY assumptions from BEHAVIORAL premises — they fail differently and only one of them is a defect-finding instrument.** Everything above is *currency*: do the paths still exist, does the branch match, do the commands run. A **behavioral premise** is different in kind — *"X is currently untested"*, *"deleting this branch leaves the suite green"*, *"nothing guards Y today"* — because it is a **claim about the code**, so verifying it is itself a measurement. **Measure it, and when it comes back FALSIFIED do not just record "premise stale, move on" — ask "what IS unguarded here, then?"** A stale premise means someone already closed the hole the plan was aimed at, and the interesting question is what *remains* open beside it. **Measured once:** a plan asserted *"deleting this branch currently leaves all tests green — verify that is still true."* It was stale; an intervening round already caught full deletion. Rather than write a test for an already-closed hole, the executor probed the *realistic* drift instead — widening the branch so a timed-out worker ALSO releases its reservation — which left the entire suite **green, thousands of tests and zero failures**. That is a live duplicate-processing path, and nothing pinned it. The falsified premise was the only thing that pointed at it.
4. Review critically: real concerns (wrong approach, missing dependency, contradicts project law) go to the user BEFORE execution starts. No concerns → create a task list (one entry per plan task) and go.
5. Branch discipline: never execute on main/master when project law forbids it — branch first.

## Step 2 — Execute, task by task

For each task, in order:

1. Mark in_progress.
2. Follow the steps **exactly as written** — the plan is the contract. The executor's judgment is for noticing problems, not for silently "improving" the plan.

   **Place a step's code, never retype it.** When a step's fenced block is the exact text to write, put it in the file with the block placer, naming the block by the line number of its opening fence in the plan. Retyping costs output and lets the built file drift from the plan.

   ```bash
   python $HOME/.claude/skills/execute-plan/scripts/plan-blocks.py index <plan>
   python $HOME/.claude/skills/execute-plan/scripts/plan-blocks.py create <plan> <fence line> <new file>
   ```

   `append`, `replace <old fence> <new fence>`, `delete` and `above "<exact line>"` place into a file that exists and keep its line endings; each refuses, changing nothing, unless the text it must find is there exactly once (`--help` lists every form). **Before handing tasks to a helper, copy the plan to a frozen file and work from the copy,** so later edits to the plan do not move the fence lines. **After the build, run `check <frozen plan> <built files or folders>` and explain every block it does not find** (the old side of a replace pair, a one-off command, a file that changed since); pass `--lang python` to check only the blocks with that language tag.
3. Run every verification step and **read its output**. Expected-FAIL steps must actually fail; expected-PASS steps must actually pass. Never narrate a verification you didn't run.
4. Check the checkbox in the plan file, commit per the task's commit step, mark completed. One task at a time — never batch-complete.

**Continuous execution:** no "should I continue?" between tasks, no progress check-ins, no deferring approved tasks to "later". Stop only for: a real blocker, a verification failure that persists after the systematic-debugging route below, an instruction you genuinely can't interpret, or a discovered design-level problem.

**Long-running jobs (>2 minutes — background root-cause calls, delegated helpers, or the Step 3 full verify loop):** before starting one, give one plain line naming what runs, its expected duration (marked as an estimate), whether the user is involved (or nothing is needed while it runs), and what happens at completion. In any progress or status line, distinguish what is finished (verified) from anything not yet measured, explicitly calling unmeasured work an estimate — plain prose, no fixed four-line layout and no status table.

**Deviation protocol:**
- *Minor* (path moved, rename, obvious typo in the plan): fix, note the deviation in the plan file next to the task, proceed.
- *Design-level* (task can't work as written, spec conflict, law conflict): STOP, surface to the user with what you found, don't improvise around the plan.

**Blocker messages:** whenever execution stops on a blocker (expired sign-in, missing credential, design conflict, or unresolvable failure), lead with `Do this now: <the one concrete action or decision the user must take>` (including any exact command to run or reply to send), state in one line what stopped and what is untouched, and state what resumes afterward — promising automatic resumption only where the harness actually wakes the session (such as on the user's reply in chat or a running background notification), never across an external browser sign-in, manual terminal step, or usage-limit reset that sends no harness wakeup (ask for a short reply such as `"signed in"` instead).

**Write-path safety gate (mandatory).** A task that decides what gets *written / filed / matched / registered* must pass mis-write reproduction, guard mutation verification (both directions), and **independent review** before it can be marked complete: your own review of the diff plus a deep second-model review (`codex-ask.py --kind review-deep` in this repo's Codex workflow, `codex/README.md`), never one of the two alone (`--kind review` is enough when the task ships its own fresh tests, mutation checks and a seeded positive). When the second model gives no answer, one fresh read-only reviewer (`lean-reader`) told to refute takes its place, `land-build.py`'s review-debt record stands, the user hears that the second model has not seen the change, and the user decides before it goes live. A review fleet (orchestrate's hardened contract) runs only on the user's yes. If the plan specifies the step (or still names a legacy review-fleet step), run this review, and a fleet only where the user said yes to one. If the plan OMITS write-path verification and independent review, that is a plan defect, not a license to improvise: log it as a mandatory safety deviation in the plan (per the deviation protocol) and run the gate, or STOP and surface it — never skip it silently, never bolt it on without recording the deviation.

**On failure:** verification fails twice on the same step → stop patching blind; route to `superpowers:systematic-debugging`, find the root cause, then resume the plan.

**Start a second-model root-cause call at that same moment, beside the debugging** (automatic wherever this repo's Codex workflow is installed; with no such tool, skip this paragraph). Write a prompt file holding the symptom, the expected behaviour, the exact reproduction (command and its output), the relevant logs, each fix attempted and what it did, and your current hypotheses labelled as hypotheses. Launch it with Bash `run_in_background`; if other calls hold the slots, it waits in line up to 16 minutes, and since the call is the only command, the completion notification carries `codex-ask.py`'s own exit status:

```bash
python $HOME/.claude/codex-ask.py --kind root-cause --cwd <repo> --prompt-file <file> --wait-lock 16
```

Keep debugging while it runs; never wait on it. When it returns, run the experiment it proposes, or one that tells its explanation from yours, before believing either, then record `python $HOME/.claude/codex-ask.py --outcome <id> changed|nothing-new --note "..."`. If you have already proven a cause by then, a matching answer is `nothing-new` and a different one still gets its experiment. A refusal (budget, no reading, policy, or still no room at the end of the wait) is one line, and you carry on without it.

## Step 3 — Close out

1. Full-suite verification: run the project's whole verify loop once at the end, not just per-task checks — integration breaks live between tasks. When the full verify loop is a long run (>2 minutes), state its expected duration (as an estimate), whether the user is involved, and what happens at completion before starting it.
2. Update the plan file: all boxes checked, deviations noted.
3. On a feature branch with project-law integration steps → route to `superpowers:finishing-a-development-branch`, but ask its integration question as a one-line prose question with a single recommendation — never the choice-button UI or an option menu. Otherwise commit per project law (never push unprompted).
4. Session ending → suggest `/update-context`; the plan's outcome belongs in the handoff layer.

Report with evidence: what ran, what passed, exact failures if any, deviations made. "Done" claims come with the verification output that proves them.

## Self-checks

- Skipping a verify step "because it obviously passes" — run it.
- Batch-marking tasks complete at the end — per-task, in the moment.
- Quietly rewriting the plan mid-flight — deviations are logged or escalated, never silent.
- Pushing through a blocker with guesses — stop and ask; the plan author had context you may lack.
- Asking permission to continue between tasks — the approved plan IS the permission.
