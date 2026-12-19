# The full briefing: Steps 2 to 5

`analyze-context` Step 1 sends a run here when its class line says `FULL BRIEFING`, when the user has resolved a FINDING, when the user asks for a full briefing, or when neither short path fits. Either command can reach this file. Both short formats skip it. This text was moved word for word out of `SKILL.md`, so "Step N", "above" and "below" also point into that file. Two parts stayed there because a short path uses them: Step 3's size valve, and Step 4.5's opening and this-machine row. After Step 5, go back to `SKILL.md` to name the session, then Step 6.

---

## Step 2 — Detect the pattern

| Pattern | Markers | Primary doc |
|---|---|---|
| **multi-dev** | `HANDOFF-<name>.md` files and/or `coordination/` dir | slim shared `HANDOFF.md` (team contract) + your own `HANDOFF-<dev>.md` (narrative) |
| **monolithic-handoff** | `HANDOFF.md` only (doubles as wiki + bridge) | `HANDOFF.md` |
| **running-log** | `continuation/` dir | `HANDOFF.md` (snapshot) + `continuation/context.md` (wiki) |
| **CONTEXT-style** | `CONTEXT.md` + `context/` dir | same as running-log; substitute filenames (docket may be `<topic>_docket.md`) |
| **hub / no-git** | context files but no `.git` | as detected; staleness via mtimes |
| **hybrid** | multiple of the above | ask the user which is primary |

`HANDOFF.md` may live at root or in `context/` — check both. **Multi-dev adds an identity check:** resolve the developer via `gh api user --jq .login` mapped through the project's CLAUDE.md identity table; fall back to `git config user.name`; if still ambiguous, ask. The identity picks which `HANDOFF-<dev>.md` is *yours*.

## Step 3 — Core read (direct, main thread)

Read these yourself, in parallel where possible:

1. Project `CLAUDE.md` — rules, conventions, session protocol. (Grepping it earlier for the multi-dev identity table is fine — that's a lookup, not a synthesis read.)
2. The handoff doc(s) — `HANDOFF.md`; in multi-dev also your own `HANDOFF-<dev>.md`
3. Memory index `MEMORY.md` — **the full text of every entry, not just first sentences.** Index entries on mature projects carry inline `UPDATE`/`As of <date>` patches that supersede the linked file's body.
4. Docket/roadmap — `roadmap.md` / `*_docket.md` / `INDEX.md`
5. Latest decision doc (`docs/**/decisions/`, newest) — **in full, not via the HANDOFF's one-line summary of it.** Grounding references (datasets, extracts, research) live in the doc body and the HANDOFF one-liner routinely drops them. No decisions dir → skip; note nothing.
6. Multi-dev: your own per-dev file's newest entry FIRST (it dates your last session), then `coordination/feed.md` entries newer than that date (or the project's feed cursor). Feeds and per-dev logs are append-only: for session purposes, **entries since your last session ARE the full read**; older entries are tier-3 history, not skipped content.

**Protected workflow docs — read them fully BEFORE assuming the pipeline shape.** Any root file matching `*WORKFLOW*` / `*PIPELINE*` / `*RUNBOOK*` / `*PLAYBOOK*.md` is the canonical description of how the project's process actually runs, and it routinely supersedes an older flow sketched in the HANDOFF or README. Read each such doc top-to-bottom before you state (or act on) the pipeline in the briefing — inferring the shape from the handoff summary is how a stale or superseded flow gets asserted as current. If one carries a LOCKED / DO-NOT-EDIT section, treat that section as canon, not as prose to paraphrase past.

**Size valve:** `SKILL.md`'s Step 3.

## Step 4 — Depth read (direct or delegated)

Compute the remaining read set, per pattern:
- **running-log / CONTEXT-style:** the wiki doc (`continuation/context.md` / `CONTEXT.md`) + in-scope memory topic files + active specs/plans
- **monolithic:** in-scope memory topic files + active specs/plans (+ any oversized-core remainder from Step 3)
- **multi-dev:** other devs' **newest 1-2 entries each** (scan for cross-lane context — never their full histories), active specs/plans (check the dirs the project CLAUDE.md names; planning often migrates, e.g. `docs/superpowers/plans/`), in-scope memory topic files, oversized-core remainders

"Active" specs/plans = work the docket/handoff still shows open. **Specs whose work shipped are tier-3, not "dropped"** — tier-classification with a stated reason satisfies Law 2; silently omitting an active doc violates it. When the user gave no task, in-scope = whatever the handoff's next-step entry point implies.

Check total size (`wc -c`), then:

- **< ~60KB → read directly**, in parallel. **Chunk rule: whenever a Read returns a truncated/partial view (line-capped OR token-capped — the tool reports where it stopped), continue from the reported offset until EOF.** *"Reading just the top entry since the pickup point is at the top"* is the #1 historical failure mode, and that announcement IS the violation.
- **≥ ~60KB → delegate.** Dispatch parallel read-only `lean-reader` subagents (Read/Grep/Glob only, no instruction files preloaded), each assigned a slice of the read set, each brief opening with `Route: Claude -- briefing` where your setup routes helper jobs between Claude and Codex by such a line (the user waits on the briefing, and a Codex helper job can be refused by its weekly usage pace limit or sit in a queue for 30 minutes; measured 2026-12-14). Where that type is not installed, use general-purpose and tell it in the prompt to read only — it keeps write and shell tools and loads every instruction file. **Not Explore:** its own description says it reads excerpts rather than whole files, which is the skim Law 2 forbids. A lean-reader has no shell, so any file whose authoritative copy is not the working tree — it exists only on another branch, or Step 1 named a newer copy on another ref — is extracted by the main thread first (`MSYS_NO_PATHCONV=1 git show "<ref>:<path>" > <scratchpad file>`, then confirm its byte count is not zero) and handed over by that path. Put this contract in the prompt:
  - Read every assigned file **fully**, chunking past every truncation; never sparse-search.
  - Return a structured extract as **numbered sections, in this order**: current-state claims (with dates), locked decisions, open items/blockers, gotchas/rules relevant to upcoming work, contradictions against the HANDOFF summary you supply in the prompt, then the two below.
  - Include **verification quotes**: one short verbatim quote from the top, middle, and bottom third of each assigned file, with line numbers.
  - Return every **limitation or capability claim as its verbatim source sentence with its line number**, never a paraphrase — a summary that rewords a limitation routinely flips its scope ("only mode A is restricted" where the source restricts both), and the briefing then promises what the tool refuses.
  - **Deliver it as ONE final message under ~12,000 characters.** To fit, shorten the verification quotes and the prose of the other sections first; never shorten a limitation or capability sentence, or a quote offered as evidence that something is absent. If it still will not fit after shortening, send it over budget: never drop an entry, a section, or a file's verification quotes to meet the budget, because the head check below catches a split and nothing catches a drop. Only an agent's last message reaches the parent: an answer that runs past the output cap, which counts the agent's reasoning as well as its answer, is split, and its beginning is lost with no marker.
  Synthesize from the extracts, **checking each one first, head before tail.** A result that starts mid-sentence or lacks its leading sections was split at the output cap: resume that agent (SendMessage) for the missing sections rather than re-running the read. Only once the head is intact: it must contain each numbered section, and a missing bottom-third quote means the file wasn't fully read — re-dispatch. The budget lowers the odds of a split; this check is what catches one. This keeps a 200K-token corpus out of the main context (~15-25K after delegation) without re-enabling the skim failure.
- **No subagent support available** (rare) → direct reads in descending relevance order; if ingest approaches ~100KB, stop, and **list what was deferred and why in the briefing's Known issues** — explicit deferral the user can override, never silent omission.

**Search first, then read the hits.** Before hand-walking the memory index, run `/memory-search` (and `/recall` where available) on the topics the context layer surfaced — the entry point in the handoff, the open docket items, any subsystem the next step touches — and open only the few load-bearing hits it returns. The index eyeball is the fallback for what search can't phrase, not the default: an index of 50+ files is exactly where keyword search earns its keep. If the search index is stale or unavailable, degrade to reading the index and the in-scope files directly — a zero-hit search over a stale index proves nothing, so never treat it as "no memory on this."

**Memory navigation** (both modes) — precedence order when signals conflict: **(1) MEMORY.md section assignment** ("top of stack" / "read first" / domain sections — the index always wins) → **(2) priority markers** (⚡/⚡⚡/🔴 are must-reads in their domain) → **(3) prefix heuristics**: `domain_*`/`scope_*` non-negotiable for in-scope content work; `feedback_*` if applicable; `research_*` newest-dated only *unless the index pins an older one*; `memory_*` verdicts are locked decisions. Follow sibling cross-references transitively. Don't read every file every session — but an index of 50+ files producing zero reads means the heuristic is broken.

**Tier-3 (on demand only):** archives, historical pickup points, feed/log entries older than your last session, shipped specs, older decisions, README. Reading them to "feel thorough" wastes tokens and dilutes the briefing.

## Step 4.5 — Verify from live source, then refute the reading

**Live-source verify pass.** Memory files and handoff prose age; a current-state claim the briefing is about to assert can silently be stale. For any such claim that could have drifted, re-derive it from live source before asserting it — pick the probe by claim type:

| Claim type | Live source to probe |
|---|---|
| running processes / a service is "up" | `ps` / the platform's process or job list (`launchctl list`, `systemctl`, Task Manager) |
| commit / branch / ahead-behind counts | `git log` / `git status` / `git rev-list --count` — not the header stamp |
| config values, flags, thresholds | the actual config file on disk, read now |
| test / file / row counts | run the count command; don't quote the handoff's number |
| balances, positions, prices, external state | the live state file or API, not a memory note |
| a "production is CURRENT / live / at HEAD" claim | the **parity sweep** — the Step 1 `DEPLOY PARITY` line runs it (`scripts/deploy-parity.py`, opted into by `deploy-parity.json`); without that config, do it by hand: fetch every served artifact and compare each to the blob at the named ref, then name the one tree production actually matches. **Never a single-page hash:** a page that did not change in the deploy matches either way, so the probe is drawn from outside the affected set and reports clean while production is many commits behind. |
| an open item or question for the user about this machine's own past action | the this-machine row, in `SKILL.md`'s Step 4.5 |
| a recorded LIMITATION or CAPABILITY claim, in either direction and with its scope words — *"X cannot be done on this machine"*, *"only mode A is restricted"*, a user's "manual step" recorded after a tool refusal | **the tool itself: spend one call attempting X** — through a different tool form than the one recorded as failing, for an action the user has authorized — or grep the guard in source, before carrying the claim forward or planning around it |

**A carried blocker is a dated claim about tooling, and it is the one claim nobody re-tests.** Every other row above governs asserting a capability you have not re-verified; a limitation entry is the inversion — asserting an *INcapability* — and it survives structurally rather than through sloppiness, because its own framing discourages the experiment that would refute it, and being wrong about it costs only *deferred* work rather than a visible failure. So when the context layer surfaces a standing blocker that is **gating real work**, re-test it before each deferral rather than inheriting it. **The tell is a constraint carried forward verbatim across sessions while the thing it blocks keeps accumulating.** (Measured: a project's HANDOFF, docket, and carried constraints all named the same standing blocker — *"the Browser pane does not composite, screenshots cannot be produced here"* — and a house rule requiring before/after screenshots was deferred across multiple sessions and five commits of brand-visible work. A different browser MCP, same machine, same session, composited on the first attempt: the blocker was true of one *tool*, generalized into a property of the *environment*, then hardened into a gate on the *work*.)

If the project's CLAUDE.md declares session-start or liveness probes, run those verbatim — declared probes beat guessed equivalents. When a memory file and the live probe disagree, the briefing reports the **live** state and flags the stale source; never silently trust either. Trust order for surfacing a conflict (surface, never auto-pick): **live > git > recent memory > older memory > older HANDOFF > wiki.**

**Refutation cross-check.** The currency gate checks *sources*; nothing yet checks the *synthesis*. Before delivering a non-trivial briefing, hand the draft's **claims only** — one-line status, in-flight items, the counts/branch/process facts, the next-step pointer, never your reasoning or source list — to one independent re-derivation and get back, per claim, `AGREE / DISAGREE (evidence) / UNVERIFIABLE (what's missing)`. Where subagents are available, dispatch one read-only Explore or Plan agent carrying the claims, with an explicit `model` (it needs a shell for the probes, and an omitted model resolves to the type's default, Haiku for Explore), its brief opening with `Route: Claude -- briefing`, and tell it to re-derive any claim taken from a document by reading that document's relevant section in full, never an excerpt; otherwise re-probe each claim yourself in a distinct second pass. A `DISAGREE` resolves per the trust order above **before** delivery; anything unresolved or `UNVERIFIABLE` ships only under the briefing's "Known issues / blockers" as a flagged mismatch, never silently in the body. A cross-check that errors, times out, or skips claims does not waive the check — re-probe those claims yourself before delivery. **Fire it when** the briefing is multi-workstream, any staleness NOTE survived Step 1, a memory file supplied a current-state claim, or the project is money-adjacent; **skip it** for a trivial briefing and on the slim and arrival paths. This verifies the reading — it never replaces Step 1 or the live probes above.

## Step 5 — The briefing

Mandatory header, from Step 1's verified values — never from header stamps:

```markdown
## <Project> — current state
**Machine:** <name> · **HANDOFF:** updated <date> (<N> days, <M> commits behind HEAD) · **Currency:** verified clean | FINDINGS resolved: <how>
**Production:** <the DEPLOY PARITY line, verbatim — only when the project declares one> · **CI:** <the CI line, verbatim — only when printed>
```

Then synthesize — a mental model, not a regurgitation:

```markdown
**One-line status:** <active phase/goal>

### Recently shipped (last 1-2 sessions)
### In flight / work-in-progress
### Locked decisions (DO NOT reopen)
### Empirical foundation  ← only when the design rests on external/extracted data:
    what dataset/extract grounds it, where it lives (in-repo path + local extract dir), one line on how to query it
### Open docket — next candidates (open items by `G#` ID + source pointer)
### Known issues / blockers
### Behavioral rules in force (the 3-8 memory rules relevant to likely next work, linked)
### Next step suggestion (usually the handoff's "next session entry point"; note if the user's first message points elsewhere)
```

**Surface open goals by their `G#` ID** where the docket uses them, so the resumer can reference a goal by stable ID across sessions; a docket on a legacy bare-`#N` system is shown as-is.

Multi-dev briefings add: open PRs by author, lane allocation, and unanswered feed entries.

**Sizing is structural, not numeric.** Clean docket ≈ 200-300 words; complex multi-workstream state may need 600-800. Compress, link instead of copying, scope to what the resumer needs first. "Short" is not a virtue if it drops real state; a padded-thin briefing that hid half the in-flight items is the actual failure.
