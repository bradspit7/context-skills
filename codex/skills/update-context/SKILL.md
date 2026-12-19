---
name: update-context
description: "Persist a substantive Codex session to the project handoff, context and records. Use for /update-context, save the handoff, wrap this session or prepare to resume elsewhere. Commit locally unless the user requested a push."
---

# Save this Codex session

Read `~/.claude/skills/update-context/SKILL.md` on each wrap and its references as the relevant branches fire. It owns triage, document formats, rotation, verification order and closing checks. Resolve its helpers beside that procedure. Use the project’s context layout. The steps below map the shared workflow to Codex tools and evidence.

### Step 1 — Close the current work

Keep the wrap in the main Codex thread. Stop starting new work. Account for every task and helper this thread started, preserving unfinished work and reporting late results. Confirm current machine (`hostname`), checkout, branch, worktrees and repositories. Use actual Codex tools and task state. Never assume a Claude transcript, session-management tool, hook or automatic commit trailer belongs to this thread. Never merge, archive or terminate a different session on inference.

### Step 2 — Gather and reconcile evidence

In the actual project root use PowerShell with Git for Windows.

```powershell
$gitBash = "C:/Program Files/Git/bin/bash.exe"
& $gitBash "$HOME/.claude/skills/update-context/scripts/session-evidence.sh"
git log -20 --format="%h %cI %s"
git status --porcelain=v1 --untracked-files=all
git diff --stat
git diff --cached --stat
```

Codex has no Claude session stamp. Skip the shared session-specific candidate and scoring commands. Compare the actual commits from this thread with the log, extending it back to the start of work if needed. Confirm each change with `git show` and current files. Verify external outcomes directly. Treat other sessions’ work separately unless adopted. Outside Git, inspect changed files and skip Git checks.

Before accepting a context-only `READING VERIFY` result, check all changed paths. Include this thread’s earlier commits even if a different session committed a newer handoff. The helper’s Claude-only trailer lookup cannot recover them for Codex. Apply `verify-tier.md` to the actual scope. An uncovered direct script or skill edit still owes the quick tier. For a valid narrow run preserve the filename arguments and report any `UNMATCHED` names. Never evaluate captured output as shell code.

When the captured evidence reports `THRESHOLD session-start read-path`, reuse its two integer KB values in the project root. Run `python -I -B "$HOME/.agents/skills/update-context/scripts/readpath.py" <measured> <applied>` once. Report the applied limit and compare `READPATH_KB_LIMIT` in `.codex/config.toml` and `.claude/settings.json`. Preserve an intentional stricter override. If the project limit covers the measured files, explain the mismatch before any rotation. Do not archive work or change settings just to clear a mismatched warning. For a genuine overage, a confirmed stricter limit or missing evidence, keep the shared warning and rotation rules. Never infer intent from different values alone.

### Step 3 — Prepare the handoff and related records

Use the shared Steps 2–5 and applicable project-specific sections. Preserve durable history in a combined wiki and handoff. Update the whole current-state section, including machine, date, branch, shipped and outstanding work, open decisions, holds, next action and exact source paths. Separate installed, committed, pushed and deployed state. Record enough evidence to resume across harnesses. Retain all unresolved work. Use the project's real memory location and documented mirror. Leave generated Codex memories alone. Never erase local-only notes or rewrite an unrelated session's records.

Follow the shared thresholds for rotation, archive, hygiene and coherence. For durable lessons use `~/.agents/skills/reflect-upgrades/SKILL.md` in wrap mode. Do not start a queued build while closing. If there is no substantive state to save, report that directly.

### Step 4 — Audit the proposed changes

Produce the shared Step 6 audit from current porcelain. Include every staged, unstaged and untracked path, every intended write outside Git and every affected repository. Name each disposition and reason. Reconcile ignored outputs and transport. Preserve unrelated edits. On a shared Step 6 stop, pause all writes until the user resolves it, then resume the full plan.

Routine authorized updates need **no sanction packet**. Only an existing STOP or an explicit reservation of exact final content invokes this branch. Read `~/.claude/skills/update-context/sanction-branch.md` then build a **complete sanction packet** using the single shared helper installed at `~/.agents/skills/update-context/scripts/sanction-packet.py`. Follow the whole procedure for scope, frozen evidence, user decision by packet ID, staged semantic review, drift checks and receipts. Never proceed on rejection or mixed state. An approval to draft leaves a reserved decision intact.

### Step 5 — Apply and verify

Apply only the audited changes within authority. Reread resulting sections, resolve links and compare counts, rulings and open work to the underlying sources. Rerun `session-evidence.sh --hygiene` and the shared ruling-loss check after writes. If lifecycle skills changed, use the corresponding shared or Codex sync process and verify the actual destinations. Report any unresolved hygiene, mirror or verification issues.

### Step 6 — Commit, then stop before pushing

**Save the handoff before starting any outstanding wrap tests.** For direct edits to global instructions, a skill, command, hook or pinned script, run the project's quick verify loop after the wrap commit. It covers checks beyond the edited file's own test. Follow the shared `verify-tier.md` beside Claude's update-context procedure. Keep mid-session verification, required commit checks and all release gates. A wrap does not repeat a completed build's checks. If the loop is owed, put the exact open item `quick tier not run on this wrap's commit` in the handoff before staging. Name every known red suite. A test already in progress gets its own status, never a duplicate launch or a wait for completion.

Follow the shared verification tier for the rest of the wrap. Check ownership again before staging. For each repository select only complete, intended paths. Preserve intentional partial staging (`git add -p`). A pathspec commit takes the whole working-tree file. Isolate such hunks using the project's allowed procedure or leave that path pending with a clear reason. Never commit a sibling's index.

```powershell
git add -- $paths
git diff --cached --name-only
git diff --cached -- $paths
& $gitBash "$HOME/.claude/skills/update-context/scripts/wrap-metrics.sh" @paths
git commit -m "Session update: <summary>" -m "Wrap-Workflow: main-thread-check
Adopts-Session: none" -- $paths
if ($LASTEXITCODE -ne 0) { throw "Wrap commit failed" }
$commit = git rev-parse --verify HEAD
```

Use the real path array and description. Run each step only on success. Before committing, verify the staged set, audited bytes and any reserved decision. The example assumes no adoption. Apply the shared Step 7 declaration for actual adopted session IDs, replacing `none` when applicable. Never invent a Claude-Session trailer or treat a Codex thread ID as a Claude stamp. Skip a no-change commit and its scoring.

Verify `$commit` against the actual wrap, including the paths, message, metrics and remaining status. On a tip race, recover the exact saved commit before proceeding. Reconcile this thread’s commits, user requests, open work and check results. With an earlier wrap, use `python "$HOME/.claude/skills/update-context/scripts/wrap-completeness.py" --wrap "$commit" --scorer 1` as an additional span check. The span can include unrelated sessions. Report an unavailable span separately. Commit any record-only correction with the shared `Wrap-Fold: yes` trailer and its own pathspec, then recheck and set `$commit` to that verified fold.

**After the final commit and any folds**, start outstanding checks in the background. For a device departure, defer this launch until the departure procedure finishes its push and record steps. In the central tooling repo, for a pending quick run use the following from the actual checkout.

```powershell
# Keep the verified wrap or fold ID. If HEAD moved, the launcher leaves the check open.
python -I -B codex/wrap_verify.py start $commit
```

This runs the repo's own test runner (`bash <runner> --test`, the runner `WRAP_VERIFY_RUNNER` names) through the existing machine-wide test queue. Record the commit, PID and log from the registration. Return once registered. Never report pending tests as passed. A refused or unconfirmed start leaves the check open. For a partial `--reading` command or another project, use its documented background command and keep its own deadline and evidence rules. Never run the central helper against another repo.

If results have already arrived, read them. Otherwise leave them for the next briefing. Fold a verified result and any failures into the handoff at the next authorized write. An interrupted run remains owed. No background task edits Git records. Report the machine, saved state, outstanding work, verification, receipts and any required harness restart. A local wrap ends here. Push only on an explicit request or via the authorized Codex device-handoff procedure. Never switch branches, stash other work or infer permission from a marker file.
