---
name: analyze-context
description: Use at the START of a session in a project with a context layer (HANDOFF.md, CONTEXT.md, continuation/, or per-dev HANDOFF-<name>.md files). Fires on "catch me up", "brief me", "what's the state", "what were we working on", "where did we leave off", "analyze the context", "read the context files", or the first substantive message after a multi-day gap or in a multi-developer repo. Read-only. A handoff under 8 hours old gets the short briefing, and an older one gets the full read. For a quick resume of a handoff under 8 hours old, route to the slim sibling analyze-handoff instead. After a machine switch, route to device-sync, which pulls first and then runs this skill. Both routes use the same 8-hour limit.
---

# Analyze Context

Session-start skill: **verify the persistence layer is current, read it at the right depth, synthesize a briefing.** The read-side complement to `update-context`.

Two laws, in priority order:

1. **Currency before content.** Never synthesize from files you haven't verified are the newest copy. Worktrees, sibling branches, other machines, and other developers can all hold newer state — every historical staleness incident traces to skipping or demoting this check.
2. **Full reads, never skims — delegated when heavy.** Lifecycle docs are read top-to-bottom. When the read set is large, the full read happens *inside subagents* that report back structured extracts — cost is controlled by delegation, never by dropping files.

If the project's own CLAUDE.md specifies a session-start protocol or a project-local analyze-context variant, that wins — this is the general version.

## When to fire / not fire

Fire on the trigger phrases above, or proactively when the first substantive message of a session lands in a project with a context layer and the user hasn't given a concrete task.

After a switch, `device-sync` pulls, bootstraps and syncs memory, then invokes this skill with `arrival`. Both routes use the same handoff age. An explicit "catch me up" / "brief me" / "full briefing" always gets the full briefing.

Do NOT fire when:
- The user immediately gives a concrete task (they want work, not a briefing)
- Mid-session narrow questions
- For an explicit quick resume, use `analyze-handoff`. Inside `/analyze-context`, follow Step 1's `RESUME CLASS`.
- No context layer exists → say so, offer to scaffold via `update-context`

## Step 1 — Currency gate (before reading ANY content file)

Name the session first (the section below, its first call): the prefix carries the time the session started, so it is set before the gate runs.

Run the bundled script from the project root (Bash tool only; works on Windows git-bash and macOS):

```bash
bash ~/.claude/skills/analyze-context/scripts/currency-check.sh
```

When the skill is invoked with the argument `arrival` (device-sync does this), run it as `bash ~/.claude/skills/analyze-context/scripts/currency-check.sh --arrival` instead (Bash tool only). On either route, use the last commit touching the handoff (mtime without git). Under 8 hours, use the route's short format. At 8 hours or more, use the full briefing. An undated handoff or a multi-dev project also needs the full read. Stop on any FINDING. In git, report the stamp and later commits on the short path. Without git, a missing or mismatched stamp requires the full read.

One run replaces the old Step 0 + Step 1.5 + pre-briefing checkpoint. It reports: machine identity, pattern markers, fetch + new remote branches, newer sibling worktrees, unpulled upstream, a branch survey (10 most recent refs ∪ last-24h refs) comparing the handoff doc's blob hash, all-refs handoff commits from the last 7 days with HEAD-reachability, lag (days + commits since the doc was last touched), header stamps, per-dev handoff drift NOTEs (multi-dev, non-blocking), and the out-of-repo memory path (with a linked-worktree warning when memory must key off the main checkout).

**Handling the output:**
- **Any `FINDING` line → STOP and ask the user which source is authoritative.** Never auto-switch sources. Never demote a finding to the briefing's "Known issues" section — that demotion is itself the historical failure mode. Synthesis blocks until resolved.
- **Clean → proceed silently.** Note the machine + lag values for the briefing header.
- **No context layer found** (no handoff or context file at the root, in `context/` or in `continuation/`, and no FINDING naming a copy on another branch) → on every path, answer "No context layer found. Recent activity: <git summary>. Scaffold one?" instead of a briefing.
- **`DEPLOY PARITY` section (printed only when the project has a `deploy-parity.json`)** → on the full and slim paths, carry its one line into the briefing header verbatim. It is the only source for any claim about production (current, behind, which tree is live), and the arrival path makes no such claim, so there it stays in the tool output. It is a state, not a FINDING; on the paths that carry it, `could not check` is reported, never dropped.
- **`SITE TOOLS` section (printed only in a project that the centrally installed shared tools list, or one with a `site-tools.json`)** → a state line, carried verbatim on the full and slim paths; the arrival path leaves it in the tool output. A `still local`, `shadowing`, `new shared` or install-behind part goes into Known issues: a project copy of a tool that is now central, or a project workflow or agent hiding the central one, means this project is running an old copy. `INCOMPLETE` or `could not check` is an open item, never a clean result.
- **`UPGRADES` and `CI:` sections (printed only when there is something to say) and the `RULED OUT` section (printed whenever the project has a docket, handoff or memory index)** → state lines, never FINDINGs. Where this bullet places a line in the briefing, that is the full and slim paths; the arrival path's own bullet below says the little that surfaces, and everything else here still binds it silently. `UPGRADES`: pending `DOCKET-INBOX-*.md` filings at this project's root are handbacks to process this session, right after the briefing and without asking, never put to the user as a question or a button (the processing is `reflect-upgrades`' and the project's inbox routing's, never this read-only one's); recent `Upgrade:` sentences go under Recently shipped. A non-empty `UPGRADE-QUEUE.md` is where this session's one build starts, and so is an empty one with entries in `UPGRADE-NEXT.md`, whose top entry moves up first: after delivering the briefing, take the first entry a helper may build through `reflect-upgrades` Step 5's check and start the first that passes, in the background (the move and the build are that skill's, never this read-only one's), and say so in one line (on the arrival path, a few words on its `Next:` line); no entry passing means no build, and wraps never build. An entry with a `- **Needs own session:**` bullet, or whose target Step 5 item 6 forbids, is never started by a helper: name it in the briefing and offer it as its own user-started session, or it moves to the project's docket. `CI:` goes into the header; a red or unreadable CI is an open item, never a footnote. `RULED OUT` lists the standing rulings as dated claims with their source — carry them into Locked decisions as claims: re-check the premise before relying on one, and never re-propose one without new evidence. A `[delegated]` line is a ruling made under the user's delegation, re-openable on evidence; a `[row says SUPERSEDED …]` line needs its row read before it is trusted. A `REMOVED` line is a ruling that left the sources the briefing reads — reworded, withdrawn, or dropped by accident (the incident this section exists for): name it in Known issues, and treat it as still binding — do not re-propose it until a session restores or acknowledges it. `none -- read N source(s)` is a real zero; `could not check` is an open item.
- **`FOLLOW-UPS` section (printed only when a `FOLLOW-UPS.md` entry here or in another project is due, or one could not be read)** → state lines, never a FINDING. Check each due entry of this project right after the briefing, read-only, from its Evidence, and report its outcome in one plain line; a Then step that writes anything, sends anything or lifts a hold waits for the user's word, because a due date allows a check and never lifts a hold. Another project's line is named, not checked here. On the arrival path a due follow-up goes on the `Open:` line in plain words, naming the exact handoff or follow-up file path when action points at one; `could not check` is an open item.
- **`IDENTITY` NOTE (printed right under MACHINE, only when the effective git identity looks throwaway, such as `tmp@proof.invalid`)** → a state line, never a FINDING: it goes into Known issues on the full and slim paths and, in plain words, on the arrival path's `Do this:` line, and the identity is fixed in the config file or environment variable it names before the next commit.
- **`NOTE worktree-...` lines in the `WORKTREES` section (printed only when a linked worktree holds work HEAD does not carry, is emptied or prunable, or holds a mutation battery's sentinel)** → state lines, never FINDINGs, carried into Known issues on the full and slim paths and counted, in plain words, on the arrival path's `Open:` line. A `worktree-work` line is usually a stopped build helper's partial diff, machine-local: say so and offer to park it (`reflect-upgrades`' `park-worktree.py`) or drop it; never commit its files. Its queue entry's `- **Partial:**` bullet is where the next build starts (`reflect-upgrades` Step 5).
- **`SIBLING REPOS` section (printed only when the project's CLAUDE.md pulls other repos at session start)** → state lines, never FINDINGs; carried into Known issues on the full and slim paths. A sibling `behind N` (N > 0) or `could not check` means that session-start sequence did not run here (typing `/analyze-context` instead of `device-sync` skips it): run the sequence from the project's CLAUDE.md before other work.
- **`SAME-DAY RESUME CANDIDATE` (RESUME CLASS section) + zero FINDINGs → take the slim path.** Unless the user explicitly asked for a full briefing ("catch me up", "brief me", "what's the state") or their message implies new scope: read the primary doc fully and deliver `analyze-handoff`'s 3-line summary (last completed / next intended / blocker) **plus the docket** (open items by ID, one line each, preserving each row's status marker so a parked/deprioritized row is never shown as actionable; skip only rows moved to the handoff's Resolved/✅ section; source it from the doc's own next-tasks/open-items section — or the separate docket file the handoff points to, if any. **Bound that file: `wc -c` first; at or under ~40KB read it fully, above that read only its open-item region — header plus open/next-tasks, stopping at the first Resolved/Archived/Closed heading — and state the remainder as a number (`381KB of closed history not read`), never a silent omission. Step 3's size valve applies on the slim path too, even though Steps 2–4 are skipped; full rule in `analyze-handoff` Step 2**), **plus the `UPGRADES` / `CI` / `RULED OUT` / `DEPLOY PARITY` / `SITE TOOLS` lines the gate printed, verbatim** (the same-day resume is exactly when a ruled-out option gets proposed back), **and when the `RESUME CLASS` block lists commits landed after the handoff (and any owed-work lines from their bodies), carry them into the slim briefing's blocker and docket lines**, with a one-line "full briefing on request" offer — do NOT run Steps 2–4's deep reads. This in-skill downgrade IS the analyze-context↔analyze-handoff routing; invocation-time routing measurably never happens (2026-07-04 audit: 0 slim-path uses in 204 sessions while 20+ same-day resumes paid the full read). A `FULL BRIEFING` class, any FINDING, or an explicit full-picture request proceeds normally — the class line's stated reasons say which.

  Report the stamp or its absence in the slim summary header. On the slim path too, name the session (below) with its task once one is known.
- **`ARRIVAL BRIEFING` (RESUME CLASS section, printed only under `--arrival`) + zero FINDINGs → take the arrival path.** Unless the user explicitly asked for a full briefing: read the primary doc as the class block's `MEASURED` line says (whole at or under ~40KB, otherwise only its current-state portion, with the unread remainder stated as a number). **Do not read the docket:** the gate's `OPEN` section holds the counts the `Open:` line needs, and a project with no docket simply has no count there. **Skip Steps 2 through 4.5:** no depth reads (memory topic files, specs, archive), no reading helpers or subagents, no refutation cross-check, no test or verify runs. **One exception: Step 4.5's this-machine row still runs.** When the Blocked line or an open item the handoff names points at a past action of this machine, or says something lives only on it, check this machine's runtime logs and that day's session transcripts as that row says, in the main thread, before listing it; ask the user only what they do not answer. **The queue's build still starts:** when the `UPGRADES` line shows a non-empty `UPGRADE-QUEUE.md`, or an empty one with entries in `UPGRADE-NEXT.md`, this session's one build starts right after the briefing, in the background, exactly as the `UPGRADES` bullet above says, unless nothing on it passes that check; it is the one subagent an arrival launches. Deliver this short format and nothing else, name the session (below) with its task once one is known, start that build if there is one to start, process a pending inbox, then stop:

  ```markdown
  ## <Project> · arrival
  <this machine> · handoff from <the other machine in plain words, this machine, or unknown if unstamped>, <N>h old · <device-sync's sync summary in a few words> · <the handoff's unread remainder as a number, only when the bound left one>
  **Do this:** <what the user has to do, then why in a few words>
  **Last done:** <one line, covering any commits the gate lists as landed after the handoff>
  **Next:** <one line; when this session's build starts, say so in a few words; when an outstanding handoff, brief or follow-up doc needs action, name its exact file path>
  **Blocked:** <one line, or "nothing.">
  **Open:** <the OPEN section's counts and anything that surfaces below>
  Say "brief me" for the full picture.
  ```

  **Drop a line with nothing to say:** no `Do this:` line when the user has nothing to do, no `Open:` line when the gate counted nothing and nothing surfaced. `Blocked: nothing.` stays, because it is an answer. A restart waits for this session's build, because it would strand the helper: write `**Do this when the build lands:**`.

  **The state sections stay in the tool output.** `UPGRADES`, `RULED OUT`, `CI`, `DEPLOY PARITY`, `SITE TOOLS` and `WORKTREES` reach you there and bind you as usual (a ruling is still re-checked and never re-proposed), and none of them is repeated at the user. Only what needs the user surfaces, in plain words, with no machine id past the second line's first slot, a commit sha or a row id:

  - `Do this:` a restart bootstrap asked for; a merge that stopped; the `IDENTITY` note.
  - `Open:` a red or unreadable CI; a `REMOVED` ruling; production behind its repo, from the `DEPLOY PARITY` line; the `OPEN` counts.
  - Exact handoff and brief paths: when `Do this:`, `Next:` or `Open:` points to an outstanding handoff, written brief or follow-up document for the user or another tool to act on, include its exact file path and keep every outstanding decision (no five-item cap).

  A worked example, about 600 characters, as a check on the format rather than a ceiling:

  ```text
  ## Some project · arrival
  office-pc · handoff from the laptop, 2h old · all 3 repos current · nothing to merge
  **Do this when the build lands:** restart Claude Code. Bootstrap changed the rulebook and two rule files.
  **Last done:** on the laptop, the core back under its size limit and the queued-message extractor.
  **Next:** your item, wraps merging finished sessions first. Building it in the background.
  **Blocked:** nothing.
  **Open:** 54 docket rows, 55 queued builds. 5 empty worktrees to clear.
  Say "brief me" for the full picture.
  ```

  A `FULL BRIEFING` class, any FINDING, or an explicit full-briefing request proceeds normally.
- **`FULL BRIEFING` → take the full path.** When the class line says `FULL BRIEFING`, when the user has resolved a FINDING, when the user asks for a full briefing, or when neither short path above fits the run (a message that implies new scope, or no class line because the script is missing), read `~/.claude/skills/analyze-context/full-briefing.md` now, whole, and follow it: Steps 2 to 5, which this file only names. The arrival and same-day paths never read it.
- **Re-run gate:** any `git switch` / `checkout` / `pull` / `reset` / worktree change between now and the briefing invalidates the pass — re-run the script. Findings from the old source do not transfer to the new one.
- **Header stamps are advisory, never proof.** `Updated:` / `wave-N` headers say when *that paragraph* was written, not whether a newer one exists elsewhere. Reachability of recent doc commits from HEAD (the script's RECENT section) is the only currency proof. Catching yourself thinking "the header says wave-41, so we're on wave-41" means the trap is firing.
- **Hook/feed signals are a separate channel.** A SessionStart hook reporting "no new feed entries" says nothing about HANDOFF.md commits. Never substitute one channel for the other.
- **Merged-looking branches still count.** A branch whose PR was squash-merged can keep receiving commits afterward (post-merge resurrection); the survey compares doc hashes regardless of merge status — trust it over the "that branch is done" intuition.
- **Per-dev handoff drift is a non-blocking `NOTE`, not a FINDING.** On a multi-dev repo the survey reports `NOTE perdev-divergent` when a surveyed ref carries per-dev `HANDOFF-<dev>.md` content outside HEAD's history. A teammate's divergence is normal — ignore it. But a NOTE naming *your own* resolved `HANDOFF-<dev>.md` (Step 2's identity) means a newer copy of your file lives on that ref: treat it as a currency signal for that file — read/re-derive from there — even though it never blocks synthesis.
- **No-git projects:** the script falls back to file mtimes. Doc >7 days old → flag staleness in the briefing header; in-content dates become the staleness evidence. **The `RESUME CLASS` signal is emitted here too** — derived from the doc's mtime instead of its last commit, and its clean line says so, including that no commits-behind check exists without git. It used to be emitted only from the git branch, so the slim-path downgrade was **structurally unreachable** on a no-git project and every such project paid the full deep read at every session start, forever. Both branches now call one shared emitter, so the routing this skill calls *mechanical* actually is.

If `~/.claude/skills/analyze-context/scripts/currency-check.sh` is missing (partial install — don't confuse it with a project-level `scripts/` dir), run the essentials inline: `hostname`; `git fetch --all` (watch for `[new branch]`); `git worktree list`; `git for-each-ref --sort=-committerdate refs/heads refs/remotes --format='%(refname:short) %(committerdate:iso)' | head -15`; `git log --all --since='7 days ago' --format='%h %ai %s' -- HANDOFF.md context/HANDOFF.md CONTEXT.md continuation/context.md` and check each hash with `git merge-base --is-ancestor <sha> HEAD`.

## Step 2 — Detect the pattern

In `full-briefing.md`. The arrival and same-day paths skip it.

## Step 3 — Core read (direct, main thread)

In `full-briefing.md`. The arrival and same-day paths skip it. One rule of it is here, because the same-day path uses it too:

**Size valve — core docs are read fully when ≤ ~40KB.** A core doc over ~40KB (a bloated docket, a 400KB per-dev narrative, an accreted HANDOFF) gets a split read: read its *current-state* portion directly (header, newest entries back to your last session, open-item/priority sections, contract tables) and push the remainder into Step 4's delegated set so coverage still happens — via extracts, not silence. An oversized core doc is also a finding in its own right: surface "rotation overdue — update-context should trim this" in the briefing's Known issues.

## Step 4 — Depth read (direct or delegated)

In `full-briefing.md`. The arrival and same-day paths skip it.

## Step 4.5 — Verify from live source, then refute the reading

Step 1 proved you have the newest *files*. This step proves the briefing's *claims* are true. It runs after the reads and before the briefing; skip it on the slim path (a `SAME-DAY RESUME CANDIDATE` run — the 3-line summary makes no current-state assertions worth re-deriving) and on the arrival path (an `ARRIVAL BRIEFING` run — a short read by design; the full briefing is one request away), which runs only the this-machine row below.

| Claim type | Live source to probe |
|---|---|
| an open item or question for the user about an action **this machine** took (or a thing said to live only on it — `LIVE on <machine>`). This is the this-machine row; it runs on the arrival path too | this machine's own record first: the project's gitignored runtime logs and that day's session transcripts under `~/.claude/projects/<slug>/` — then ask the user only what they do not answer |

The rest of this step is in `full-briefing.md`.

## Step 5 — The briefing

In `full-briefing.md`. The arrival and same-day paths have their own formats (Step 1).

## Name the session (every path: the prefix first, the task when it is known)

A session the user starts with a start command is titled from that command, so every such row in the sidebar reads the same and none can be told apart. So the session names itself, with `mcp__ccd_session_mgmt__set_session_title` and `session_id: "self"` (a title the app made is replaced without a prompt):

1. **As the skill starts, before the currency gate:** the prefix alone, `<device><m|s> <M/D> <h:mm><am|pm>`, from the machine and the local time now; when `device-sync` already set it, keep it.
2. **When the first real task is known** (the build this briefing starts, or the user's first request after it): the same prefix followed by the task in a few words, the telling word first. Rename again only if the session's work clearly becomes something else; `update-context` sets the final title at the wrap.

**Title prefix helper:** run `python $HOME/.claude/session-title-prefix.py --keep "<current title>"` on call 1 (adding `--task "<what the session is doing>"` on call 2, and `--role sub` in a session another session started whose brief did not tell it to name itself) so `<device><m|s> <M/D> <h:mm><am|pm>` comes from one shared formatter and keeps any prefix `device-sync` already set.

The tool belongs to the desktop app and may be listed as deferred: load it first (`ToolSearch`, `select:mcp__ccd_session_mgmt__set_session_title`). **Skip the step in silence** where the tool does not exist (a terminal or cloud session), inside a subagent, and in a session another session started, when its brief told it to name itself (it did so as it started); one whose brief did not names itself here like any other. Never rename any other session, and leave the rename out of the briefing: the sidebar shows it.

## Step 6 — Stop. The user drives.

Deliver the briefing, name the session (above) with its task once one is known, then wait. Drill-downs, redirects, and "continue with next step" are all user calls.

**Targeted docket lookup — bind the subject to its standing dispositions.** The moment the session's work subject is known (the user's first message names an artifact, or the handoff's entry point implies one), search every docket file for that artifact's name/slug — `python $HOME/.claude/skills/analyze-context/scripts/docket_corpus.py search -i '<slug>' --scope here` (it covers the project's real docket paths, row bodies kept in a separate file, archives and pending inbox filings, and prints what it searched) — **before forming any recommendation about it** — and re-run the lookup whenever the subject changes mid-session. An oversized docket guarantees a read horizon, and nothing else catches a standing disposition buried below it: the session-start read covers the top sections, not the line where the project already decided the thing you're about to re-recommend. (Measured cost of skipping: two full analysis cycles and a near-miss destructive redirect change, re-deriving a recommendation the docket had already dispositioned against — the deciding line sat below every session-start read horizon in a 230KB docket.) The lookup is ~200ms; run it as a reflex, not a judgment call.

**Dispute rules — in order:**
1. **User contests current-state or next-step ("we moved past this", "that's not where we are")** → re-run the Step 1 script FIRST. Currency drift the gate missed is the most common cause of a wrong briefing — not a missing file. Static-file deepening comes second.
2. **User questions a source/approach choice ("why are you using X?") — especially twice** → search for the alternative they're implying exists (`grep -ri` the repo, check README-cited local extract dirs, read the decision doc in full) BEFORE defending the choice. A web search answering "not public" never proves "not available locally" — private extracts and committed-but-unindexed files don't surface online.

## Fail modes (one line each — all are live traps)

| Trap | Counter |
|---|---|
| "File too large, reading just the top" | That sentence is the violation. Chunk-read, delegate, or split per the size valve — silent truncation is never sanctioned. |
| Oversized core doc treated as normal | A 100KB+ HANDOFF/docket is a rotation failure — split-read it AND flag "rotation overdue" in Known issues. |
| HANDOFF cites commits absent from `git log` | Authored in another worktree/branch. STOP, re-run Step 1, ask. |
| Findings demoted to "Known issues" FYI | Findings block synthesis. Pre-briefing resolution only. |
| Trusting `Updated:`/wave headers as currency | Headers date the paragraph, not the project. Reachability is proof. |
| Feed/hook silence read as HANDOFF silence | Independent channels; check both. |
| "That branch was merged, skip it" | Post-merge commits happen. The hash survey decides, not the intuition. |
| HANDOFF contradicts git/memory/wiki | Flag the contradiction in the briefing; default trust order live > git > recent memory > older memory > older HANDOFF > wiki, but surface, don't silently pick. |
| System date contradicts file/commit dates | Anchor on file/git evidence, flag the discrepancy explicitly. |
| Briefing = pasted file contents | Synthesis is the product. If you can't state the next concrete move, you didn't synthesize. |
| Claiming "no context" without checking root AND `context/` AND `continuation/` | The files exist; you skipped them. |
| Applying another project's memory rules | Memory is scoped to the detected project's memory dir. |
| Inventing decisions thin files don't support | Say the section is thin instead. |

## Do NOT

- Write anything — read-only skill; writes are `update-context`'s job (a temporary extract into the session scratchpad for a reader, per Step 4, is not a context-layer write); naming the session is not a context-layer write either
- Invoke `update-context` in the same action — lifecycle bookends, not a compound
- Skip files "for token efficiency" — delegate instead
- Read other devs' per-dev files in depth by default (multi-dev) — scan for cross-lane context only

## Related

- **`analyze-handoff`** — the short same-day summary and docket for a fresh handoff. Use `device-sync` when a pull and memory sync are needed.
- **`device-sync`** — pulls first, then invokes this skill with `arrival`. Step 1 selects the briefing.
- **`update-context`** — session-end write-side. Keeps this skill's read cost low via rotation + hygiene; the leaner the layer, the cheaper every session start.
