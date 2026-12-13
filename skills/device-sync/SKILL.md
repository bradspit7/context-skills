---
name: device-sync
description: One-command cross-device arrival. Fires on /device-sync, "I switched machines", "pull and catch me up", "sync from my other device", or the first substantive message of a session right after a machine switch. Detects the project's documented session-start and memory-sync transport, executes the recipe in the arrival direction (remote to local), then hands off to analyze-context for the briefing. Use analyze-context or analyze-handoff directly for same-machine resumption where no pull or memory sync is needed.
---

# Device Sync

One-command cross-device arrival: detect the project's session-start + memory-sync recipe, execute it in the arrival direction, hand off to `analyze-context`. This is the **mutating** session-start pre-step; `analyze-context` (read-only) does the briefing. It runs the same operations the user would run by hand — just without the typing.

## When to fire / not fire

Fire on `/device-sync`, "I switched machines/devices", "pull and catch me up", "sync from my other machine", or the first substantive message of a session right after a machine switch.

Safe to use as a general session-start (a no-op pull + no-op sync still just briefs). Do NOT use it as a substitute for same-machine resumption where nothing needs pulling — route to `analyze-handoff` (same-day) or `analyze-context` (full brief) for those.

## Step 0 — Probe (never parse a guessed shape)

**First, name the session:** set its title to the prefix alone (`<device><m|s> <M/D> <h:mm><am|pm>`, from the machine and the local time now) with `mcp__ccd_session_mgmt__set_session_title` and `session_id: "self"`; `analyze-context`'s naming step keeps this prefix and adds the task.

**Title format:** `<device><m|s> <M/D> <h:mm><am|pm> <what the session is doing>`, for example `PCm 11/18 9:05pm Sidebar look` or `LTm 11/20 9:08am Docket pass`. The prefix opens `PCm` on a desktop and `LTm` on a laptop: the device as the user's instructions name this machine (else its hostname), then `m` (main), because the user started this session; a session another session started is `PCs` or `LTs` (sub), so one whose brief did not tell it to name itself takes the `s` when it names itself here. The date and time are local, written with no leading zeros and a lowercase am or pm, and stay fixed once set, because they say when the session began.

The tool belongs to the desktop app and may be listed as deferred: load it first (`ToolSearch`, `select:mcp__ccd_session_mgmt__set_session_title`). **Skip the step in silence** where the tool does not exist (a terminal or cloud session), inside a subagent, and in a session another session started, when its brief told it to name itself (it did so as it started); one whose brief did not names itself here like any other. Never rename any other session.

Run the bundled probe from the project root (Bash tool; works on Windows git-bash and macOS):

```bash
bash ~/.claude/skills/device-sync/scripts/probe-sync.sh
```

Read its full structured output. It reports: machine, project slug, git ahead/behind, whether CLAUDE.md documents a session-start block, whether a bootstrap script + in-repo memory mirror exist, the live memory dir (path / file count / junction + target), any conventional out-of-band sync root, and the project's memory-sync recipe file. **Reason over these facts — do not assume a transport.** If the probe script is missing (partial install), run the inline essentials: `hostname`; `git rev-parse --git-dir`; grep CLAUDE.md for a "Session start"/"bootstrap" heading; check whether git tracks memory in the repo (the live memory dir's own target when `cd <live> && pwd -P` lands inside the repo, else `git ls-files claude-infra/memory continuation/memory 'memory/*.md'`); check `~/OneDrive/claude-memory/` for a matching bucket; `find` the live memory dir for a `*memory_sync*`/`*onedrive*`/`cross-machine*` file.

## Step 1 — Session-start / pull

For Git projects, read the documented session-start sequence and repository map **before** pulling. Include the project and every documented sibling exactly once, even when the probe missed a heading. Non-Git projects skip the pull.

Use the declared checkout root, local branch, upstream and credential-free fetch URL for each. Take them from the project, its last handoff or the owner's instructions. For a documented default branch, the named remote's symbolic HEAD can supply its spelling. Never infer a sibling's target from the branch or URL you happen to find in its folder. If a sibling's intent is missing or conflicting, report that repository **NOT synced** and the missing fact.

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
4. **Check the merge before trusting it:** `python ~/.claude/skills/device-sync/scripts/merge-check.py`. It reports lost or shrunken tests, duplicated functions, duplicated registry ids, leftover conflict markers, and line endings the resolution rewrote (`eol-drift`: CRLF turned to LF or back; `lone-cr-lost`: a lone CR turned into a line break), and it runs on a clean merge too (duplicate ids arrive without any conflict). Use `--accept <path>::<test>` only for a test deliberately dropped by one side's commit. Record the test and reason. Never accept a finding just to get a clean exit.
   - **Pending conflict resolution** (this pull left a `MERGE_HEAD`): stage only the resolved files, run the check with `--mode in-progress`, fix findings and rerun until clean. Inspect the staged merge for unrelated edits. Only here use `git commit --no-edit` to finish the merge. A merge cannot take a pathspec, so use a repo's sanctioned override if required and say so.
   - **Automatic merge** (`MERGED`): run the check with `--commit <sha>` using the reported merge commit. It is already committed. If needed, make a separate fix with `git commit -m "<reason>" -- <fixed paths>` and verify the corrected files. Report any original findings and the fix separately. A check of the original merge SHA cannot see later fixes.
5. **Verify the merge after the briefing, never before it.** Once Step 3's briefing is delivered, run the project's own verify loop (its CLAUDE.md names it) in the background, and report its result in one follow-up line when it ends. **Its scope comes from what each side changed, never from which files conflicted:** git merges interacting code changes without a conflict beside one in a handoff. So run `python ~/.claude/skills/device-sync/scripts/verify-scope.py`, which diffs each parent against the merge base. On `SCOPE narrow <names>` (one side changed nothing but context records: a `HANDOFF*.md`, the docket, a memory note or its index, their archived history), run only the suites that read those files, not the whole loop (if the project's runner can select suites by the files they read), and carry any file no suite reads into the follow-up line. On anything else, run the whole loop. A failure that also fails on a parent is pre-existing: note it and continue. To check, run just that suite in a throwaway worktree (`git worktree add --detach <tmp> HEAD^1`, then remove it). A failure only the merge has is the merge's: fix it.
6. **Stop only when** a conflict needs a judgment that neither the code, the tests nor the docs can settle; the merge breaks the verify loop and you cannot fix it; or the direction is genuinely ambiguous (the remote branch was rewritten or force-pushed). If you stop mid-merge, run `git merge --abort` first so both machines' work stays intact, then say in one or two lines what blocked it.
7. **Report one line in the briefing:** "merged N local + M remote commits; K conflicts resolved (<files>); merge-check clean; verify starts after this briefing (the suites reading <files>, or the whole loop)". Its result is step 5's follow-up line.

## Step 2 — Memory transport (evaluate IN ORDER; take the FIRST branch that matches)

The order matters — several signals can be true at once (a shared sync root holds *other* projects' buckets; a transport-note file can sit next to git-mirrored memory). Take the first match top-down:

1. **live memory dir is a junction/symlink INTO the repo** (probe `live-dir-junction: yes` with an in-repo target) → git-in-repo; the `git pull` in Step 1 already synced it. No-op.
2. **in-repo memory mirror + a bootstrap script** (probe `IN-REPO MEMORY MIRROR` present **and** a `BOOTSTRAP SCRIPT`) → the bootstrap in Step 1 already copied mirror→live. If the pull output shows **deleted or renamed** mirror files, run the clean re-sync guard so stale live files do not linger: delete from live exactly the files the pull reported deleted/renamed (`rm <live-memory-dir>/<each-named-file>`), then `cp <mirror-dir>/*.md <live-memory-dir>/`. Never `rm <live>/*.md` wholesale — live-only files (transport notes, un-mirrored session memory) are not the mirror's to delete. No further sync.
3. **live memory dir is a junction/symlink to an out-of-band location** (target outside the repo) → OS auto-syncs. No-op.
4. **a sync-root bucket belongs to THIS project** (probe reports a **positive** `bucket-match:` line — `declared`/`exact`/`alias` provenance) → out-of-band transport. **When the probe printed any `bucket-match-warning:` line** (two buckets matching at one tier, a declared bucket beside an exact-name one, a retired match), run no bucket-sync: report the warning to the owner and leave the memory as it is. Otherwise run the bundled script **in the arrival direction (bucket → local)**, with the paths and the name taken from the probe (`live-memory-dir:`, the `bucket-match:` path and `project-name:`):

   ```bash
   python ~/.claude/skills/device-sync/scripts/bucket-sync.py --direction arrival --live <live-memory-dir> --bucket <bucket-match path> --project "<project-name>"
   ```

   The script is the guard. It first checks that the bucket is this project's, because the probe finds a bucket by a case- and punctuation-blind name: the bucket's top-level `.bucket-owner` must record the `--project` name exactly. Then it classifies every top-level `*.md` note before it writes anything, against this machine's last-synced record (the hash of each note both sides held at this machine's last successful sync, kept beside the backups, never in the bucket): copies a note that is new in the bucket or changed only there since then; keeps, and names, a live note changed only here or existing only here; names a note deleted here since then and does not copy it back (unless its bucket copy changed since, which comes down so that edit is not lost); with no record yet (the plan's `RECORD none` line) it decides by mtime, newer wins; re-reads each destination just before writing it and stops there if a sync client changed it mid-run; merges `MEMORY.md` mechanically so every entry on both sides survives; backs up each file it overwrites outside the bucket; and never touches a subdirectory, a non-`.md` file or a `*.bak`. It runs the same from git-bash or PowerShell.
   - **The recipe still identifies the bucket** (`sync-bucket:`) and carries the project's own notes, such as a lane split. The probe prints its ranges under the `recipe:` line: read the `body:` range (Read with offset/limit) for those notes, and **never read the whole `history-log:` range.** Its `sync-arrival:` line and any copy command in its body are informational and are not run.
   - **Exit 0:** synced, or nothing to do. Its `RESULT:` line feeds the briefing's sync summary, in a few words.
   - **Exit 3 on arrival is a CONFLICT** (both sides changed a note since this machine's last sync, or within 2 s of each other where there is no record): nothing was written. Report the named files to the owner.
   - **Exit 2 `UNCLAIMED`** (the bucket holds notes and no `.bucket-owner`): nothing was written. Show the owner the bucket path and the note names the script printed, and ask whether the bucket is this project's. On a yes, run the printed `--claim` line, then this sync again; on a no, report it and leave the memory as it is. An arrival never claims a bucket on its own; an empty unmarked bucket simply has nothing to copy.
   - **Exit 2 is otherwise a refusal** (a bucket recorded for another project, a malformed `.bucket-owner`, a missing dir, live and bucket one store, a tombstoned bucket, an unreadable last-synced record, whose refusal says how to recover): nothing was written; report its reason. **Exit 1** names any file already written (one cause is a destination a sync client changed mid-run: the run stopped at that note): report it.
5. **the in-repo memory dir is git-TRACKED** (probe `repo-is-transport: yes`) → **the repo IS the transport**; the `git pull` in Step 1 already brought the memory across. A **no-op for a stated reason** — say that, not "none". A bootstrap script is one project's implementation of a live→mirror **copy** step, i.e. evidence a copy is *needed*, never evidence a transport *exists*, so its absence is not a defect. (Branch 2 still owns the case where a copy step exists and must run.)
6. **none of the above** — and `repo-is-transport: no` → state "no cross-device memory sync configured for this project" and proceed. **This is the branch that means memory genuinely does not travel**, so it is the only one worth flagging; do not treat it as interchangeable with branch 5's stated no-op.

**Why branch 5 exists** (measured on a sibling project, 2026-08-26): requiring a bootstrap script to credit an in-repo mirror **inverts the test** — a project whose memory is simply tracked in the repo, with nothing to copy, has the cleanest possible arrangement and was classified as having no transport at all. **Probe a capability by its EFFECT, never by an implementation marker.**

**A sync root merely *existing* is NOT branch 4** — other projects' buckets sharing the root do not make this project an out-of-band project. Branch 4 requires a positive `bucket-match` for THIS project. The `RECIPE FILE` line is consulted **only inside branch 4**; if a project resolves to branch 1/2/3, any transport-description file the probe happened to surface is informational only and never makes the project branch 4. A `bucket-match-lowconf` (substring) hit is not branch 4 either — surface the candidate(s) to the user and confirm before running branch 4 against one; never silently run it, never silently ignore it. A `bucket-retired:` line (the bucket's top level holds a `SUPERSEDED` tombstone) is never branch 4 and never a candidate: never run branch 4 against it (`bucket-sync.py` refuses a tombstoned bucket anyway) and never ask about it. Any `bucket-match-warning:` line — a retired bucket named as this project's declared/exact/alias match (a stale name or declaration), two buckets matching at one tier, a declared bucket beside an exact-name one — means branch 4 runs no bucket-sync: surface it to the user once.

## Step 3 — Brief

Invoke the `analyze-context` skill (Skill tool) with args `arrival`. It re-runs its own currency gate on the post-pull state and, when the gate is clean, gives the short arrival briefing: where and when the handoff was written, what the owner has to do, last done / next / blocked, what is open. Put your Step 1 summary (repos current, what merged) in a few words on its second line, and a restart bootstrap asked for or a merge that stopped on its `Do this:` line. The full briefing happens only when the user asks for it ("catch me up", "brief me", "full briefing") or when the gate itself forces it (a FINDING, a multi-dev project; the class line says why). After a merge, start its verify once the briefing is delivered (Step 1a step 5). **A tier a wrap left unrun starts on any arrival:** when the pulled handoff carries the open item `quick tier not run on this wrap's commit` (the machine went off before that wrap's tier ended) or `verify loop not run on <merge sha>` (a wrap's own merge), start the project's quick verify loop in the background once the briefing is delivered, on a fast-forward or no-op pull too; after a merge it is the merge's verify as well, in place of step 5's. When it ends, report it in one follow-up line and fold it into the handoff: replace that open item with the result and the commit it ran on, each failing suite named as an open item, never a red suite recorded as clean, and commit the handoff with a pathspec.

## Do NOT

- **Confirm-gate the memory sync.** Arrival direction + `bucket-sync.py`'s plan-before-write guard = the same safe operation the user runs by hand. Run it hands-off. The one question is an `UNCLAIMED` refusal's (branch 4): whether that bucket is this project's.
- **Sync in the wrong direction.** Always remote/bucket → local. Local → bucket (the overwrite/purge direction) is `device-handoff`'s departure step and is never device-sync's action.
- **Push anything.** device-sync is arrival (pull) only; the departure half (memory-out + multi-repo push) is `device-handoff`, which wraps `update-context`.
- **Re-implement a transport.** Execute what the project documents; a bucket goes through `bucket-sync.py` (branch 4), never a hand-built copy command. If no recipe is documented and the family is ambiguous, say so rather than guessing a command.
- **Infer sync direction from conflicting timestamps.** Direction comes from the operation (sync = arrival/pull, handoff = departure/push), never from a guess about which copy is newer; `bucket-sync.py` compares each note with this machine's last-synced record (mtimes only where it has none) to classify notes inside the direction it was given. When the direction is genuinely ambiguous, surface the evidence and stop. An ordinary two-sided git divergence is not ambiguous: merge it (Step 1a).
- **Ask permission to merge a divergence.** The merge is part of the command the user already gave.
- **Launch helper agents or subagents for the arrival work.** The pull, bootstrap, memory sync and the arrival briefing all run in the main thread. The one background agent an arrival starts is the upgrade queue's build: when `UPGRADE-QUEUE.md` holds something worth building, the briefing starts it right after it is delivered (analyze-context Step 1).
- **Run test suites or the verify loop on arrival,** except Step 1a's post-merge verify (its step 5) and the tier a handoff names as not run (Step 3), which start after the briefing and never delay it.
- **Re-verify the pull or bootstrap beyond their own output.** Their output is the evidence, and analyze-context's gate already re-checks the post-pull state.

## Related

- `analyze-context` — the read-only briefing this skill ends by invoking.
- `analyze-handoff` — slim same-machine resumption (no pull/sync).
- `device-handoff` — the departure counterpart (update-context + memory-out + push).
- `update-context` — the write-side save with no device switch (commits locally; never pushes).
