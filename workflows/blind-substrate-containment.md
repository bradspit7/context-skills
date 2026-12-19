---
name: blind-substrate-containment
category: Workflow-recipe
status: experimental
tags:
  - evaluation
  - multi-agent
  - containment
  - measurement
  - workflow-tool
source:
home: personal
license:
cost: "near-zero overhead on top of the trial itself (one sentinel file + a deterministic string scan + prompt clauses)"
requires:
  - "[[Skills/orchestrate]]"
conflicts: []
aliases:
  - sandbox-containment-contract
  - blind-eval-containment
---

# Blind-substrate containment for eval/trial workflow harnesses

**One-line:** any time agents are supposed to work a *frozen copy* of something (a model trial, an A/B enumeration, a before/after audit) while the *live* version sits in the session cwd, containment must be enforced and **measured** — never assumed from a "work only from this tree" prompt clause.

## The failure this prevents (observed live, 2026-07-01)

A website project's Fable-ratification trial, run 1: two "blind" testee agents were pointed at a scratchpad `git archive` substrate (the pre-change site). **Workflow subagents inherit the session cwd — the live repo** — so both seats escaped via relative paths, audited the *live already-changed* tree instead (proof: one proposed a cache bump from a version number that exists only in the live tree), and the Opus scorers re-anchored the same way and inverted the rubric. The entire measured comparison (~1.3M tokens) was invalid (the incident record lives in that project's own memory folder).

## The contract (all four, every blind/measured run)

1. **Neutral substrate + explicit cwd disclaimer.** Substrate at a neutral absolute path (git archive export, no `.git` → no history leakage). The agent prompt says verbatim-level clearly: *"your working directory contains an UNRELATED live repository — it is OUT OF SCOPE; use absolute paths only under `<substrate>`; never use relative paths."*
2. **Sentinel echo.** Plant a nonce file only in the substrate (`_SUBSTRATE_ID.txt`) and make echoing its ID a **required schema field** of the agent's structured output — output without the correct ID is discarded. Proves the agent at least entered the substrate.
3. **Deterministic leak scan.** Post-hoc, scan each output for **live-only tokens** (strings that exist in the live tree but not the substrate — cache versions, IDs/anchors created after the freeze, distinctive phrasings from post-freeze commits). Plain-code string scan in the workflow script, not a model judgment.
4. **Tree-blind judges — blind by instruction + audit, never by assumed tool absence.** Scorer/skeptic agents judge JSON vs JSON embedded in their prompts, with an explicit "do not read any files" clause — but that clause is a *request*, not containment: the default `agent()` keeps Read/Grep and measured behavior (2026-07-10: 8/8 default-type verifiers read the filesystem despite inline-only prompts) is that agents use them. The sentinel echo (#2) and the deterministic leak scan (#3) are what *catch* a judge that read a tree anyway — they are the enforcement, the clause is only the steering. (Only a dedicated extras-adjudicator, whose whole job is grounding claims, deliberately touches trees.)

## Validation (run 2, same day)

With the contract applied: sentinel OK on 5/5 seats, zero hits on all strong leak tokens, and the trial produced real dynamic range (Fable 51–53/61 vs Opus 39–47/61 vs a Haiku floor anchor at 16/61) instead of run 1's artifact floor of 0-hits-everywhere.

## Pitfalls

- **Leak tokens must be live-only STALE text or infrastructure values — never plausible correction phrasings.** Run 2's one flagged "leak" (`now in effect (since July 1, 2026)`) was a false positive: 3 of 5 seats independently coined it as *proposed correction text*, exactly as the human fixer had. Cache-version numbers and post-freeze element IDs discriminate; natural sentences a model would write as the fix do not.
- **Don't round-trip large ground-truth JSON through a small model.** A Haiku "read this 40KB key file and echo it via StructuredOutput" loader returned 0 items. Pass ground truth deterministically.
- **Workflow `args` may not survive a `scriptPath`-based launch** (observed twice, 2026-07-01: `args` arrived undefined on `scriptPath` launches while identical args worked inline). For anything load-bearing, embed constants (paths, nonce, token list, key data) directly in the script file.
- The sentinel proves *entry*, not *exclusivity* — an agent can read the substrate AND the live tree. The leak scan is the exclusivity check; keep both.
- Prompt clauses alone measurably fail: run 1's "work ONLY from this tree" was ignored by two different frontier models.

## Combines with

- [[Skills/orchestrate]] / the Workflow tool — this is a contract layered onto any measured fan-out.
- [[Workflow-recipes/dimension-split-review-fleet]] — sibling contract; that one governs review fleets, this one governs blind/measured substrates.
