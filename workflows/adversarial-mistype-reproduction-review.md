---
name: adversarial-mistype-reproduction-review
category: Workflow-recipe
status: untested
tags:
  - review
  - multi-agent
  - verification
  - write-path
source:
home: personal
license:
cost: "a small review fleet per change (scales with lens count)"
requires: []
conflicts: []
aliases:
  - mistype-reproduction-review
  - adversarial-write-path-review

# Workflow-recipe-specific
steps: 3
combines:
  - "[[Skills/orchestrate]]"
time-estimate: "minutes per change (mostly agent wall-clock)"
---

# Adversarial mistype-reproduction review (for write / file-deciding changes)

## What it is

A review pass for any change that decides what gets **written, filed, matched, or registered** — a matcher, an auto-registration gate, record-type attribution, a foundational constant other code keys off. Instead of trusting a green suite, it dispatches a small fleet of skeptical agents each tasked to **reproduce the exact mistake the change is meant to prevent**, from a different lens, and only declares the change safe when none of them can. Green unit tests prove the data layer is valid; this proves the *decision* is correct end-to-end.

## When to use

- A change to logic that auto-decides a downstream write/file/registration with no human gate (the cost of a wrong decision is real-world: a mis-filed order, a wrong-type bill, an unreachable game state).
- A bug that has been "fixed" and reverted more than once — green tests keep passing while the original symptom keeps coming back.
- Before merging any matcher / attribution / foundational-constant change, *after* the unit suite is green (this runs on top of tests, not instead of them).

## When NOT to use

- Pure read-only or display changes where a wrong output is visible and harmless.
- Trivial, fully-covered changes where the test suite genuinely exercises the decision path (rare for write-path logic — be honest about whether it does).

## The stages

1. **Establish the mistake to reproduce.** Name the exact wrong outcome in one sentence (e.g. "a record auto-confirmed under the wrong type", "the new final stage is unreachable", "a duplicate order re-filed"). Confirm the unit/console suite is green first — this pass is the *net under* the suite, not a replacement.
2. **Dispatch the reproduction fleet** (via [[Skills/orchestrate]]): N skeptic agents, each given a distinct lens (e.g. real-data-row replay, boundary/ambiguous input, the historical revert's exact trigger, a cross-file consumer audit / `grep` for the old literal). Spawn them **read-only** (a read-only `agentType` such as `Explore` — see [[Skills/orchestrate]] Recipe 3; a reviewing agent needs no write tools and a write-capable one can edit the very code it is auditing). Each is told to *try to make the mistake happen* and return a concrete repro or an honest "could not". Run rounds until a round produces zero realistic reproductions.
3. **Gate on zero.** Ship only when a clean round produces no realistic repro. Track the round-over-round count (e.g. 7 → 1 → 0) as the evidence — a single clean round after a dirty one is the signal, not the first green suite.

## Example

**Input:** A record-type attribution rebuild in a project that handles sensitive personal data. 8 unit tests green + a 143-row real-data audit green.

**Walkthrough:**
- Round 1: skeptics replay real rows and ambiguous-token rows → 7 realistic mis-files reproduced (the suite never exercised the per-row `<td>` attribution against a flat-text fallback).
- Round 2: fixes applied, re-dispatch → 1 remaining repro (a table with one unreadable cell).
- Round 3: re-dispatch → 0 realistic repros.

**Output:** Change ships with 7 → 1 → 0 as its evidence, not "tests pass". The exact wrong-type mis-file it had been reverted for 3× is now actually closed.

## Pitfalls

- **A green suite is necessary but not sufficient** — in the reference run, 8 unit tests AND a 143-row audit all passed while the feature still reproduced the mis-file. Never let the suite stand in for this pass on write-path logic.
- **Corollary: this weakens the case for a blanket tests-on-edit hook** for write-path changes — the tests were green; the adversarial review was the entire net.
- **Lens redundancy hides failure modes** — give each agent a *distinct* angle (real-data, boundary, historical-trigger, consumer-audit); N identical skeptics catch less than N diverse ones.
- **One clean round isn't proof if it's the first round** — the signal is a clean round *following* a dirty one. A first-pass zero on genuinely risky logic usually means the lenses were too weak.
- For foundational-constant changes, fold a `grep` for the old literal + a single-source-of-truth refactor into the consumer-audit lens, or drifted consumers slip through (a game project's hardcoded `FINAL_STAGE` → unreachable final stage).

## Alternatives

- [[Workflow-recipes/dimension-split-review-fleet]] — the generic, Workflow-tool-backed multi-lens cousin (correctness/security/reuse/tests + adversarial verify gate). Use it when the change isn't specifically write/file-deciding; use THIS recipe when a wrong decision causes a real-world mis-file/mis-write.
- A plain [[Skills/orchestrate]] dimension-split review — when the change isn't write/file-deciding and a single skeptical pass suffices.
- The unit suite alone — sufficient only when the test genuinely exercises the decision path against realistic inputs (rare for matchers/attribution).
