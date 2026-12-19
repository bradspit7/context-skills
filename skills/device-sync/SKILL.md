---
name: device-sync
description: One-command cross-device arrival. Fires on /device-sync, "I switched machines", "pull and catch me up", "sync from my other device", or the first substantive message of a session right after a machine switch. Detects the project's documented session-start and memory-sync transport, executes the recipe in the arrival direction (remote to local), then hands off to analyze-context for the briefing. Use analyze-context or analyze-handoff directly for same-machine resumption where no pull or memory sync is needed.
---

# Device Sync

One-command cross-device arrival: detect the project's session-start + memory-sync recipe, execute it in the arrival direction, hand off to `analyze-context`. This is the **mutating** session-start pre-step; `analyze-context` (read-only) does the briefing. It runs the same operations the user would run by hand — just without the typing.

## When to fire / not fire

Fire on `/device-sync`, "I switched machines/devices", "pull and catch me up", "sync from my other machine", or the first substantive message of a session right after a machine switch.

Safe to use as a general session-start (a no-op pull + no-op sync still just briefs). Do NOT use it as a substitute for same-machine resumption where nothing needs pulling — route to `analyze-handoff` or `analyze-context` for those.

## Step 0 — Probe (never parse a guessed shape)

**First, name the session:** set its title to the prefix alone (`<device><m|s> <M/D> <h:mm><am|pm>`, from the machine and the local time now) with `mcp__ccd_session_mgmt__set_session_title` and `session_id: "self"`; `analyze-context`'s naming step keeps this prefix and adds the task.

**Title prefix helper:** run `python $HOME/.claude/session-title-prefix.py` (adding `--role sub` in a session another session started whose brief did not tell it to name itself) to emit the canonical `<device><m|s> <M/D> <h:mm><am|pm>` prefix (`PCm`/`LTm` main, `PCs`/`LTs` sub, local start time with no leading zeros and lowercase `am`/`pm`) from one place. Where the helper is not installed, build the same prefix by hand from the title format.

**Title format:** `<device><m|s> <M/D> <h:mm><am|pm> <what the session is doing>`, for example `PCm 11/18 9:05pm Sidebar look` or `LTm 11/20 9:08am Docket pass`. The prefix opens `PCm` on a desktop and `LTm` on a laptop: the device as the user's instructions name this machine (else its hostname), then `m` (main), because the user started this session; a session another session started is `PCs` or `LTs` (sub), so one whose brief did not tell it to name itself takes the `s` when it names itself here. The date and time are local, written with no leading zeros and a lowercase am or pm, and stay fixed once set, because they say when the session began.

The tool belongs to the desktop app and may be listed as deferred: load it first (`ToolSearch`, `select:mcp__ccd_session_mgmt__set_session_title`). **Skip the step in silence** where the tool does not exist (a terminal or cloud session), inside a subagent, and in a session another session started, when its brief told it to name itself (it did so as it started); one whose brief did not names itself here like any other. Never rename any other session.

Run the bundled probe from the project root (Bash tool only; works on Windows git-bash and macOS):

```bash
bash ~/.claude/skills/device-sync/scripts/probe-sync.sh
```

Read its full structured output. It reports: machine, project slug, git ahead/behind, whether CLAUDE.md documents a session-start block, whether a bootstrap script + in-repo memory mirror exist, the live memory dir (path / file count / junction + target), any conventional out-of-band sync root, and the project's memory-sync recipe file. **Reason over these facts — do not assume a transport.** If the probe script is missing (partial install), run the inline essentials: `hostname`; `git rev-parse --git-dir`; grep CLAUDE.md for a "Session start"/"bootstrap" heading; check whether git tracks memory in the repo (the live memory dir's own target when `cd <live> && pwd -P` lands inside the repo, else `git ls-files claude-infra/memory continuation/memory 'memory/*.md'`); check `~/OneDrive/claude-memory/` for a matching bucket; `find` the live memory dir for a `*memory_sync*`/`*onedrive*`/`cross-machine*` file.

## Step 1 — Session-start / pull

For Git projects, read the documented session-start sequence and repository map **before** pulling. Include the project and every documented sibling exactly once, even when the probe missed a heading. Non-Git projects skip the pull.

Use the declared checkout root, local branch, upstream and credential-free fetch URL for each. Take them from the project, its last handoff or the user's instructions. For a documented default branch, the named remote's symbolic HEAD can supply its spelling. Never infer a sibling's target from the branch or URL you happen to find in its folder. If a sibling's intent is missing or conflicting, report that repository **NOT synced** and the missing fact.

The project's own checkout is the one exception, because a plain `git pull` there always meant "this branch from its upstream". When the project does not declare all four for itself (most say only `git pull`), fill in what it leaves out from the checkout: its current branch, that branch's configured upstream and that remote's configured fetch URL, and say which parts were taken from the checkout. A declared part still wins: a checkout on another branch is refused. A detached HEAD, a branch with no upstream, or a URL carrying a credential is **NOT synced**, never a bare pull.

Run the bundled helper once with the whole set. Prefer a project's own `guarded-pull.py` invocation. Otherwise translate its pulls to the form below, one `--sync-repo` per line. A first clone can use the project's own copy before bootstrap. Omit `--apply` for a local preflight only.

```bash
python "$HOME/.claude/skills/device-sync/scripts/guarded-pull.py" --apply \
  --sync-repo "<root>" <branch> <remote>/<branch> <url> \
  --sync-repo "<sibling>" <branch> <remote>/<branch> <url>
```

The helper checks every checkout before fetching any, then fetches and merges only the declared branches. For each `MERGED` run Step 1a from point 4, including clean merges. If a pull fails, inspect the named repo as in Step 1a. Report the completed and unfinished repos and the partial result. A failed or missing guard never falls back to a plain pull. Correct the cause and rerun the guarded command before bootstrap, memory sync or a synced briefing. Only after success, re-read the updated repository declarations and setup rules. Rerun the guard for the full set if it changed. Then run bootstrap separately, once.

### Step 1a — The pull cannot fast-forward: merge it, do not stop to ask

Each machine commits locally and pushes on departure, so one missed push guarantees a divergence on the next arrival. A plain two-sided divergence is **expected work, not an ambiguous state**, and stopping to ask permission to merge is the defect. This applies to every repo Step 1 pulls, siblings included.

1. **Protect uncommitted work first.** After any failed pull, inspect the named checkout with `git status --porcelain -uall`, `git rev-parse HEAD @{u}` and `git reflog -3`. HEAD at the upstream can mean another session won the race. Confirm by rerunning the guarded command. A stale local tracking ref cannot prove success after a failed fetch. If uncommitted changes would be overwritten, commit exactly those files with a pathspec (`git commit -m "WIP: uncommitted changes found at device-sync arrival (<host>)" -- <those files>`) and retry the guarded command. Never add ignored files to a commit. For ignored-file collisions stop and report the blocked checkout. Never stash, reset or discard. Leave other dirty files alone.
2. **Merge, never rebase.** The helper performs this step. If Git left a conflicted merge in progress, resolve it below before retrying. A wrong checkout, wrong target or failed fetch is not a merge conflict. Keep the partial result until the guard passes.
3. **Resolve each conflicted file by what it is:**
   - **Code, including tests:** take whole functions and classes from each parent, never spliced line ranges. A conflict boundary can fall inside a function, and a line splice can leave a test that still passes while asserting nothing. Read the parents with `git show HEAD:<path>` and `git show MERGE_HEAD:<path>`. Staging a path destroys its `:2:`/`:3:` index stages, so do not rely on those.
   - **Append-only records** (HANDOFF, docket, logs, changelog, memory index): keep both sides' entries. If both sides allocated the same id, the entry that was pushed or is already cited keeps the number; renumber the other and say why in the row.
   - **Generated files:** re-run the generator the project documents; never line-merge generated output.
   - **The same logic changed two ways:** keep the side the project's tests support. If nothing in the code, tests or docs decides it, that is the one conflict to stop on (step 6).
   - **A scripted resolution** reads and writes bytes (`open(p, 'rb')` / `'wb'`), never `read_text()` / `write_text()`: universal newlines rewrite every CRLF to LF and turn a lone CR into a line break, and merge-check reports both.
4. **Check the merge before trusting it:** `python $HOME/.claude/skills/device-sync/scripts/merge-check.py`. It reports lost or shrunken tests, duplicated functions, duplicated registry ids, leftover conflict markers, and line endings the resolution rewrote (`eol-drift`: CRLF turned to LF or back; `lone-cr-lost`: a lone CR turned into a line break), and it runs on a clean merge too (duplicate ids arrive without any conflict). Use `--accept <path>::<test>` only for a test deliberately dropped by one side's commit. Record the test and reason. Never accept a finding just to get a clean exit.
   - **Pending conflict resolution** (this pull left a `MERGE_HEAD`): stage only the resolved files, run the check with `--mode in-progress`, fix findings and rerun until clean. Inspect the staged merge for unrelated edits. Only here use `git commit --no-edit` to finish the merge. A merge cannot take a pathspec, so use a repo's sanctioned override if required and say so.
   - **Automatic merge** (`MERGED`): run the check with `--commit <sha>` using the reported merge commit. It is already committed. If needed, make a separate fix with `git commit -m "<reason>" -- <fixed paths>` and verify the corrected files. Report any original findings and the fix separately. A check of the original merge SHA cannot see later fixes.
5. **Verify the merge after the briefing, never before it.** Once Step 3's briefing is delivered, run the project's own verify loop (its CLAUDE.md names it) in the background, and report its result in one follow-up line when it ends. **Its scope comes from what each side changed, never from which files conflicted:** git merges interacting code changes without a conflict beside one in a handoff. So run `python $HOME/.claude/skills/device-sync/scripts/verify-scope.py`, which diffs each parent against the merge base. On `SCOPE narrow <names>` (one side changed nothing but context records: a `HANDOFF*.md`, the docket, a memory note or its index, their archived history), run only the suites that read those files, not the whole loop (if the project's runner can select suites by the files they read), and carry any file no suite reads into the follow-up line. On anything else, run the whole loop. A failure that also fails on a parent is pre-existing: note it and continue. To check, run just that suite in a throwaway worktree (`git worktree add --detach <tmp> HEAD^1`, then remove it). A failure only the merge has is the merge's: fix it.
6. **Stop only when** a conflict needs a judgment that neither the code, the tests nor the docs can settle; the merge breaks the verify loop and you cannot fix it; or the direction is genuinely ambiguous (the remote branch was rewritten or force-pushed). If you stop mid-merge, run `git merge --abort` first so both machines' work stays intact, then say in one or two lines what blocked it.
7. **Report one line in the briefing:** "merged N local + M remote commits; K conflicts resolved (<files>); merge-check clean; verify starts after this briefing (the suites reading <files>, or the whole loop)". Its result is step 5's follow-up line.

## Step 2 — Memory transport (evaluate IN ORDER; take the FIRST branch that matches)

Read `~/.claude/skills/device-sync/transport.md` now, whole, and follow it in the **arrival direction (bucket → local)**. It holds the branch order, the signal each branch keys on, the bucket guard and what each `bucket-sync.py` exit means: the one text `device-handoff` also reads on departure. Take the first branch that matches there, then do what that branch says here, on arrival:

1. **Junction into the repo** → the `git pull` in Step 1 already synced it.
2. **Mirror + bootstrap script** → the bootstrap in Step 1 already copied mirror→live. If the pull output shows **deleted or renamed** mirror files, run the clean re-sync guard so stale live files do not linger: delete from live exactly the files the pull reported deleted/renamed (`rm <live-memory-dir>/<each-named-file>`), then `cp <mirror-dir>/*.md <live-memory-dir>/`. Never `rm <live>/*.md` wholesale — live-only files (transport notes, un-mirrored session memory) are not the mirror's to delete. No further sync.
3. **Junction out of band** → nothing more on arrival.
4. **This project's bucket** → on any `bucket-match-warning:` line, report the warning to the user and leave the memory as it is. Otherwise run the bundled script **in the arrival direction (bucket → local)**, with the paths and the name taken from the probe (`live-memory-dir:`, the `bucket-match:` path and `project-name:`):

   ```bash
   python $HOME/.claude/skills/device-sync/scripts/bucket-sync.py --direction arrival --live <live-memory-dir> --bucket <bucket-match path> --project "<project-name>"
   ```

   - **Exit 0:** Its `RESULT:` line feeds the briefing's sync summary, in a few words.
   - **Exit 3 on arrival is a CONFLICT** (both sides changed a note since this machine's last sync, or within 2 s of each other where there is no record): nothing was written. Report the named files to the user.
   - **Exit 2 `UNCLAIMED`:** ask the user as `transport.md` says (on a yes, run the printed `--claim` line, then this sync again); answered no: report it and leave the memory as it is. An arrival never claims a bucket on its own; an empty unmarked bucket simply has nothing to copy.
   - **Any other exit:** as `transport.md` says.
5. **Repo is the transport** → the `git pull` in Step 1 already brought the memory across. (Branch 2 still owns the case where a copy step exists and must run.)
6. **None of the above** → state "no cross-device memory sync configured for this project" and proceed.

## Step 3 — Brief

Invoke the `analyze-context` skill (Skill tool) with args `arrival`. Pass through any request for a full briefing ("catch me up", "brief me", "full briefing"). Follow its post-pull currency gate. With a clean single-doc project and a handoff under 8 hours old, use the short format. At 8 hours or more, or if the handoff is undated, use the full briefing. Multi-dev projects also get the full briefing. Stop on a FINDING. Without git, a missing or mismatched stamp also requires the full read.

The short format covers where and when the handoff was written, what the user has to do, last done / next / blocked, what is open. Put your Step 1 summary (repos current, what merged) in a few words on its second line, and a restart bootstrap asked for or a merge that stopped on its `Do this:` line.

After a merge, start its verify once the briefing is delivered (Step 1a step 5). **A tier a wrap left unrun starts on any arrival:** when the pulled handoff carries the open item `quick tier not run on this wrap's commit` (the machine went off before that wrap's tier ended) or `verify loop not run on <merge sha>` (a wrap's own merge), start the project's quick verify loop in the background once the briefing is delivered, on a fast-forward or no-op pull too; after a merge it is the merge's verify as well, in place of step 5's. When it ends, report it in one follow-up line and fold it into the handoff: replace that open item with the result and the commit it ran on, each failing suite named as an open item, never a red suite recorded as clean, and commit the handoff with a pathspec.

## Do NOT

- **Confirm-gate the memory sync.** Arrival direction + `bucket-sync.py`'s plan-before-write guard = the same safe operation the user runs by hand. Run it hands-off. The one question is an `UNCLAIMED` refusal's (branch 4): whether that bucket is this project's.
- **Sync in the wrong direction.** Always remote/bucket → local. Local → bucket (the overwrite/purge direction) is `device-handoff`'s departure step and is never device-sync's action.
- **Push anything.** device-sync is arrival (pull) only; the departure half (memory-out + multi-repo push) is `device-handoff`, which wraps `update-context`.
- **Re-implement a transport.** Execute what the project documents; a bucket goes through `bucket-sync.py` (branch 4), never a hand-built copy command. If no recipe is documented and the family is ambiguous, say so rather than guessing a command.
- **Infer sync direction from conflicting timestamps.** Direction comes from the operation (sync = arrival/pull, handoff = departure/push), never from a guess about which copy is newer; `bucket-sync.py` compares each note with this machine's last-synced record (mtimes only where it has none) to classify notes inside the direction it was given. When the direction is genuinely ambiguous, surface the evidence and stop. An ordinary two-sided git divergence is not ambiguous: merge it (Step 1a).
- **Ask permission to merge a divergence.** The merge is part of the command the user already gave.
- **Launch helper agents or subagents for the arrival work.** Run the pull, bootstrap, memory sync and short briefing in the main thread. A full briefing uses analyze-context's usual reads and helpers. After the short briefing, start the upgrade queue's build when `UPGRADE-QUEUE.md` holds something worth building (analyze-context Step 1).
- **Run test suites or the verify loop on arrival,** except Step 1a's post-merge verify (its step 5) and the tier a handoff names as not run (Step 3), which start after the briefing and never delay it.
- **Re-verify the pull or bootstrap beyond their own output.** Their output is the evidence, and analyze-context's gate already re-checks the post-pull state.

## Related

- `analyze-context` — the read-only briefing this skill ends by invoking.
- `analyze-handoff` — slim same-machine resumption (no pull/sync).
- `device-handoff` — the departure counterpart (update-context + memory-out + push).
- `update-context` — the write-side save with no device switch (commits locally; never pushes).
