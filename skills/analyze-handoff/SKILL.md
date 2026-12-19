---
name: analyze-handoff
description: Slim session resumption for a handoff under 8 hours old — reads ONLY the project's HANDOFF.md (or top pickup point of CONTEXT.md / continuation/context.md if HANDOFF absent) and produces a 3-line summary (last completed / next intended / blocker) plus the docket (open items by ID, with status markers). Skips memory dir, archive, and wiki body. Costs ~5K tokens vs analyze-context's 50K+. Fires on explicit `/analyze-handoff`, `/handoff`, "quick resume", "where was I", or "what's next" — but ONLY when the handoff is under 8 hours old. Do NOT fire when the user asks for a full briefing ("catch me up", "brief me", "what's the state"), when the handoff is 8 hours old or more, or when no HANDOFF/CONTEXT file is present — route to `analyze-context` for those cases instead. When the user just switched machines, route to `device-sync`, which pulls first and then runs analyze-context under the same 8-hour limit.
---

# Analyze Handoff

Slim session resumption for same-day continuation. The cheap sibling to `analyze-context`. Reads one file, produces a 3-line summary, stops.

**Why this exists:** large projects accrete heavy context layers — it's not unusual for a mature project's HANDOFF + memory + context.md to sum to 100K+ tokens. Paying that cold-start cost on same-day continuation is wasteful — the user almost always just needs "where am I, what's next." This skill does that for ~5K tokens. Use `analyze-context` for a full briefing. Use `device-sync` to pull before briefing.

## When to fire

**Trigger phrases (explicit):**
- `/analyze-handoff`
- `/handoff`
- "quick resume"
- "where was I"
- "what's next" (when context indicates same-day continuation)

**Proactively fire when:**
- User has explicitly invoked the slash command — that's the only proactive case.
- All other proactive triggers deliberately omitted to avoid stomping `analyze-context`.

**The routing that actually reaches this contract:** `analyze-context`'s Step 1 currency script emits a `RESUME CLASS` signal and, on a clean `SAME-DAY RESUME CANDIDATE`, downgrades that run into THIS skill's contract (handoff-only read, 3-line summary). So this contract executes even when the user habitually types `/analyze-context` — measured 2026-07-04: direct invocation happened 0 times in 204 sessions, so the downgrade is the load-bearing path. Direct triggers above still work.

**Do NOT fire when:**
- User asks for a full briefing ("catch me up", "brief me on this project", "what's the state", "give me the picture", "what were we working on") — those are full-briefing phrases, route to `analyze-context`
- The pickup doc is at least 8 hours old or cannot be dated → use the full briefing.
- The other machine's work still needs pulling → use `device-sync`. Its currency gate chooses the briefing after the pull.
- No `HANDOFF.md` / `CONTEXT.md` / `continuation/context.md` present at all → tell user "no handoff present; want full /analyze-context?" and stop
- User signaled a concrete first task — they don't want a briefing at all, just go

## Workflow

### Step 0 — Machine identity check

Name the session first (Step 4.5's first call): the prefix carries the time the session started, so it is set before anything else runs.

Run `hostname` (or `echo $COMPUTERNAME` on Windows) and match it against a known-machines mapping kept somewhere persistent (e.g., a section in your `~/.claude/CLAUDE.md`). Surface the result in the summary header: `**Machine:** <machine-name>`. If unknown, flag it: *"Unknown hostname `<x>` — verify cross-machine setup."*

Cost: 1 bash command. Trivial.

### Step 1 — Locate the handoff doc

Look in this order, stop at first match:
1. `<project-root>/HANDOFF.md` (also check `context/HANDOFF.md`)
2. `<project-root>/CONTEXT.md` (top section to first `---` divider only)
3. `<project>/continuation/context.md` (top pickup point to first `---` only)

Whichever matches first is the **pickup doc** — Step 3's freshness probe and the stale warning run against *that* path, never a literal `HANDOFF.md`. A `CONTEXT.md`- or `continuation/context.md`-only project stale-checked against `HANDOFF.md` gets empty `git log` output, so the check silently no-ops against the wrong file.

**Multi-dev projects** (`HANDOFF-<name>.md` files present) need the full briefing. Run `/analyze-context`.

If none found: tell the user *"No HANDOFF/CONTEXT file present. Want me to run /analyze-context for a full briefing instead?"* Stop.

### Step 2 — Read just enough

- HANDOFF.md present → read it fully. (It's supposed to be slim per `update-context` discipline. If it's grown to 1000+ lines, surface that as a hint that an `update-context` cleanup is overdue.) If the pickup doc is ITSELF the docket and is over ~40KB, the same bound below applies to it.
- CONTEXT.md / context.md only → read top section only, stopping at the first `---` divider (= the current pickup point). Do NOT chunk-read the whole file. That's `analyze-context`'s territory.
- Do NOT read memory dir, archive, plans, or specs. **The docket IS in scope** (Step 4): surface the open items the handoff already carries. Only if the docket lives in a *separate* file the handoff points to as the home of open items, read that one file too — nothing else. **Bound the docket read.** `wc -c` it first. At or under ~40KB read it fully; above that read only its OPEN-ITEM REGION -- the header plus the open/next-tasks section, stopping at the first Resolved/Archived/Closed heading -- and state the remainder as a number in the summary (`docket: read 38KB of 419KB (open-rows region); 381KB of closed history not read`). Never silently omit; if the remainder cannot be derived, say `UNKNOWN` rather than nothing. Bound to the SECTION, never to a leading byte slice: a docket whose newest rows sit at the bottom would lose exactly the rows the resume needs. This is `analyze-context` Step 3's size valve, which the slim path skips Steps 2-4 to reach and therefore never inherited -- measured, a slim resume was authorized to read an 83,590 B handoff plus a 427,410 B docket while this skill's own description claims ~5K tokens.
- **Standing rulings, one read-only call.** When this skill runs on its own (not as `analyze-context`'s slim path, whose gate already printed them), run (Bash tool only) `bash ~/.claude/skills/analyze-context/scripts/rulings-line.sh` from the project root and keep its `RULED OUT` lines for Step 4. A next-morning resume on the same machine is exactly when a killed option gets proposed back, and this skill is that resume. A missing helper prints `could not check`: carry that line, never drop it.
- **Dated follow-ups, one read-only call.** In the same standalone case (the gate prints its own FOLLOW-UPS section on the slim path), run `python $HOME/.claude/skills/analyze-context/scripts/followups.py due` from the project root and carry what it prints into Step 4. A due entry of this project is checked read-only after the summary, from its Evidence, and reported in one plain line; a Then step that writes, sends or lifts a hold waits for the user. Another project's line is named, not checked. A `could not check` line is an open item. Nothing printed means nothing due.
- Do NOT run `git pull` / `git fetch` unless the user asked.

### Step 3 — Stale-check

Before producing the summary, check the handoff's freshness with git evidence (header stamps are advisory, not proof):
- In git, use `git log -1 --format="%H %ct" -- <pickup-doc>` to get the last commit and its time. If the file is absent from HEAD or has no commit, use the full briefing. Include its age and the count from `git rev-list --count <that-sha>..HEAD` in the header. List later commits in the summary, even when there are more than three.
- Without git, date the pickup doc by file mtime.

**Escalation-on-doubt header checks (cheap, run alongside the freshness probe):**
- **Branch mismatch** — in a git repo where the HANDOFF header stamps `**Branch:**` (per `update-context`'s header template): compare it to `git branch --show-current`. A mismatch means the last wrap was written from a different branch than the one checked out now — the wrong-branch case the slim skill otherwise only names but never detects. Stop the slim path and escalate to `/analyze-context`; don't summarize off a header that describes another branch's state. Read-only command — never checkout, fetch, or pull. (Safe no-op if the header lacks the field.)
- **No parseable header** — in git, report a missing or mismatched machine stamp in the header. Without git, if the stamp is missing or does not match this host, escalate to `/analyze-context`.

If the pickup doc is 8 hours old or older, or its date is unknown, run the full briefing via `/analyze-context`.

### Step 4 — Produce the 3-line summary + docket

```
**Last completed:** <one line — most recent shipped work>
**Next intended:** <one line — the top ACTIONABLE item; if none is actionable now, say so ("no actionable pickup — see docket")>
**Blocker:** <one line if any open blocker / pending decision; otherwise "none">
**Ruled out:** <the RULED OUT lines, verbatim: each a dated claim with its source, re-checked before it is relied on; "none -- read N source(s)" when it says so>

**Docket:**
- <marker> <ID> — <one line per row>
- ...
```

Reproduce the handoff's docket section (its "Next tasks" / open-items / docket rows) in the order it lists them, **one line each, preserving each row's status marker** (🟢/🟡/⏸ etc.) so a parked or deprioritized row is never shown as actionable — surface each by its stable ID (`G#`/`#N`). Include still-open pending decisions. **Skip only rows the handoff has moved to its Resolved/done section** (`✅`/`✖`); a row that still lives in the open docket but reads "closed/deprioritized" stays, carrying its marker. Don't expand into the full briefing's per-item detail — one line each is the contract. If the handoff only *points* to a separate docket file as the home of open items, read that one file too (cheap, and it's the whole point of a resume). Optionally append: *"Want full briefing? `/analyze-context`."*

### Step 4.5 — Name the session

The session names itself in the sidebar, with `mcp__ccd_session_mgmt__set_session_title` and `session_id: "self"`, in two calls: as the skill starts (before Step 0's check), the prefix alone (`<device><m|s> <M/D> <h:mm><am|pm>`, from the machine and the local time now); when the first task is known, the same prefix followed by the task in a few words, the telling word first. A title is not a context-layer write.

**Title prefix helper:** run `python $HOME/.claude/session-title-prefix.py --keep "<current title>"` on call 1 (adding `--task "<what the session is doing>"` on call 2, and `--role sub` in a session another session started whose brief did not tell it to name itself) so `<device><m|s> <M/D> <h:mm><am|pm>` comes from one shared formatter and a resumed session keeps the prefix it already has.

The tool belongs to the desktop app and may be listed as deferred: load it first (`ToolSearch`, `select:mcp__ccd_session_mgmt__set_session_title`). **Skip the step in silence** where the tool does not exist (a terminal or cloud session), inside a subagent, and in a session another session started, when its brief told it to name itself (it did so as it started); one whose brief did not names itself here like any other. Never rename any other session.

### Step 5 — Stop

Wait for user direction. Do NOT drift into reading memory, archive, or specs on speculation. The summary + docket are the deliverable; the user picks the next item.

## What NOT to do

- **Don't read the memory directory** — tier-2/3 reading is `analyze-context`'s territory.
- **Don't invoke recall-layer commands (`/memory-search`, `/recall`)** — they mandate downstream file reads that burn the ~5K budget this skill exists to protect. Memory recall is `analyze-context`'s read-side duty, not this skill's.
- **Don't read archive or older pickup points** — same.
- **Don't produce the 6-section structured briefing** — that's `analyze-context`'s output shape.
- **Don't auto-escalate to `analyze-context` on speculation** if the slim summary feels thin — tell the user and let them decide. Escalate in the same session only on the concrete triggers in Step 3 and Fail modes.
- **Don't write anything** — read-only skill, like `analyze-context`.
- **Don't `git pull`** unless user asked.
- **Don't try to be `analyze-context`-lite.** Be intentionally narrow. The cost savings ARE the point.

## Fail modes

- **Stale or undated handoff** → use the full briefing per Step 3.
- **HANDOFF references commits not in this worktree's git log** → strong signal of worktree mismatch. Stop, ask user which worktree is authoritative. Same rule as `analyze-context`'s currency gate; the slim version doesn't exempt you.
- **Evidence of work on another branch** (for example, a pull reported `[new branch]`) → have `/analyze-context` run its branch survey. In git a different machine stamp alone is a fact for the summary.
- **Project has no HANDOFF.md but has `continuation/context.md`** → fall through to top-pickup-only read. Still slim. Note the missing HANDOFF in the summary so user knows to run `/update-context` later.
- **User immediately follows up with a question that needs full-briefing context** → escalate to `/analyze-context` now; the slim was insufficient. Note this so the user calibrates which skill to invoke next time.
- **Wave-N / date headers are not currency proof** → a header dates its paragraph. If there is evidence of a newer handoff on another branch, escalate to `/analyze-context` for the branch survey.
- **User disputes the slim summary's claim** → immediately escalate to `/analyze-context`. Do not search more files. The most common reason a slim summary is wrong is currency drift across branches, which the slim skill cannot detect.

## Alternatives / related skills

- **`analyze-context`** — reads the full context when the gate calls for it or the user asks. After a pull, `device-sync` uses the same gate.
- **`update-context`** — session-end persistence. Keeps HANDOFF.md current so this skill stays useful. The slimmer your HANDOFF, the cheaper this skill is.

## Do NOT

- Don't claim "no context" without checking all three locations (HANDOFF.md / CONTEXT.md / continuation/context.md).
- Don't run this as a routine warm-up stage before `analyze-context` — only escalate to `/analyze-context` in the same session when a concrete Step 3 or Fail-modes trigger fires (currency/header doubt, a follow-up needing full context, a disputed claim, or an explicit user request).
- Don't omit the stale-check — slim summary on stale data is a trap.
