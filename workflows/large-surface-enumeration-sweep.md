---
name: large-surface-enumeration-sweep
category: Workflow-recipe
status: experimental
tags:
  - audit
  - enumeration
  - multi-agent
  - verification
  - cost-control
  - workflow-tool
source:
home: personal
license:
cost: "1 enumeration pass over the surface (or 1 per slice) + a CAPPED verify layer (single-lens or high-confidence-only, NOT per-finding fan-out) + 1 synthesis agent. Verify cost is the governed variable — see Sizing."
requires:
  - "[[Skills/orchestrate]]"
  - "[[Workflow-recipes/dimension-split-review-fleet]]"
conflicts: []
aliases:
  - enumeration-sweep
  - fable-window-enumeration-sweep
  - large-surface-audit
  - deep-single-pass-enumeration

# Workflow-recipe-specific
steps: 3
combines:
  - "[[Skills/orchestrate]]"
  - "[[Workflow-recipes/dimension-split-review-fleet]]"
  - "[[Workflow-recipes/blind-substrate-containment]]"
time-estimate: "minutes to ~30 min for enumerate+synthesize; the verify layer is the variable and MUST be capped (Sizing)"
---

# Large-surface enumeration sweep (enumerate → different-model verify → gate)

**One-line:** exhaustively enumerate a large content/config/data surface — an N-page site, a 1000+-row catalog, a report-template tree, a schema family — with a deep single-pass model, then run every candidate through a **capped** adversarial verify on a *different model* (a different vendor/lineage is the stronger form), synthesize, and gate the survivors by hand. The enumeration model finds a lot and is wrong about much of it; **verification is what turns raw enumeration into a usable result** — and the verify layer is the fragile, expensive part that must be sized deliberately, never fanned out per-finding at scale.

## What it is

A three-stage compositional pattern (not a single runnable — it wires existing ones):

1. **Enumerate** — one deep-single-pass agent (or one per slice of the surface) sweeps the whole surface for candidates: silent caps, stale lines, normalization gaps, missing/mis-typed records, divergences. High recall, **low precision by design** — it is licensed to over-report.
2. **Verify (CAPPED)** — each candidate faces an adversarial, refute-by-default check on a **different model than enumerated** (the binding *verifier ≠ author* rule — one model never self-certifies a write/file/match decision; a different *lineage/vendor* like Codex is the stronger form). This is the load-bearing leg, and it is also the leg that dies first under a usage cap, so its fan-out is bounded up front (see Sizing).
3. **Synthesize + gate** — dedup survivors, tier primary/secondary, and hand the result to a human. The sweep is an **assist, never an auto-apply.**

**Measured edge (why deep single-pass for stage 1):** on a website project's two blind seeded runs, the deepest single-pass seat (Fable 5, during its access window) out-enumerated Opus 51–53/61 vs 39–47/61 and out-applied it 148/187 vs 135/187 stale-line eradication, with 0-vs-3 outright-false claims left standing. That result ratified deep single-pass enumeration over large surfaces as a real capability edge. **Fable was the *measured instance*, not a requirement** — its window is closing. Post-Fable the enumeration seat is **Opus** (depth) or **Sonnet** (breadth/volume where recall-per-token dominates); the pattern is model-agnostic, and the verify + gate layers are what make it safe on whatever model enumerates.

## When to use

- Auditing a **large, mostly-mechanical surface** exhaustively: every page of a site for a stale fact, every row of a catalog for a normalization break, every report template for a silent row cap, a schema family for mis-typed attribution.
- Any "find everything wrong across this whole big thing" ask where a single agent would run out of attention before the surface ends, and a diff-scoped review fleet doesn't apply (there's no diff — the whole artifact is the target).
- When you have a **second model** to verify with (a different lineage/vendor is stronger, but any different model satisfies the rule) — the pattern's safety rests on the enumerator not grading its own homework.

## When NOT to use

- Reviewing a **diff / change** → [[Workflow-recipes/dimension-split-review-fleet]] (generate mode), or its write-path specialization [[Workflow-recipes/adversarial-mistype-reproduction-review]].
- A **standing health/upgrade audit of a repo you maintain**, grounded against prior decisions → [[Workflow-recipes/prior-grounded-upgrade-sweep]] (that one adds prior-conflict + anti-manufacture licensing; this one is raw-surface enumeration).
- **Small or already-hedged surfaces** — a single skeptical pass wins (the same escalation-trigger axis as the review fleet; see [[Skills/orchestrate]] Recipe 3). Enumeration fan-out only earns its cost on genuinely large surfaces.
- **Sensitive-personal-data / secret-bearing surfaces sent to an external-lineage verifier** — a different *vendor* (e.g. Codex → OpenAI) means egress. Keep external verifiers on diffs/surfaces that carry no sensitive personal data; verify sensitive surfaces with an in-house different-*model* (Opus verifying Sonnet enumeration) instead.

## Install

No install. Compose via the Workflow tool / [[Skills/orchestrate]]: an enumeration fan-out (one agent per slice), then [[Workflow-recipes/dimension-split-review-fleet]] for the verify layer (pass a **light** configuration — see Sizing), then a synthesis agent. On surfaces without the Workflow tool, run the same three stages as sequenced Agent-tool batches.

## Invocation / Usage

Sketch (adapt the slicing to your surface):

```
// Stage 1 — enumerate (deep single pass, high recall). One agent per slice; pin the model.
//   Pick the enumerator knowing a DIFFERENT model must verify it below (never the same model).
const slices = [ /* report-template dirs, catalog row-ranges, page groups... */ ]
const raw = await parallel(slices.map(s => () =>
  agent(`Enumerate EVERY candidate <defect-class> in ${s}. Over-report; a false positive is
         cheaper here than a miss. Quote file:line for each.`,
        { model: 'sonnet', schema: CANDIDATES })))   // Sonnet enumerates (breadth/volume)...

// Stage 2 — verify, CAPPED, on a DIFFERENT model than stage 1 (verifier != author — one model
//   never self-certifies). Single-lens or high-confidence-only; NEVER a per-finding multi-agent
//   fan-out over a large finding set (see Sizing).
const verified = await Workflow({ scriptPath: ".../review-fleet.workflow.js",
  args: { findings: raw.flat(),                 // receive-mode: adjudicate the enumerated claims
          dimensions: ["skeptical source-quote verification of each candidate"], // single lens
          votes: 1, concurrency: 6,
          verifierModel: 'opus' } })            // ...Opus verifies — different model. ✓ valid pairing.
// STRONGER (real cross-vendor lens diversity): enumerate on 'opus' and set verifierModel to a
//   different LINEAGE — e.g. Codex — where egress is allowed. NEVER enumerate and verify on the
//   same model (Opus enumerate + verifierModel:'opus' = self-certification — the failure this guards).

// Stage 3 — synthesize + gate by hand (the review-fleet already dedups + tiers).
```

**Deterministic-verify wherever the candidate class allows it** — it is cheaper and stronger than any model vote. Example: instead of asking a model "is this parser's expected value right?", **execute the value from the real parser** into a characterization test (one production run shipped 261 green tests whose expected values were run from the real parsers, not authored — code-verified, not model-verified).

## Example

Validated across four production runs (2026-07):

- **A project that handles sensitive personal data, 3 sweeps over surfaces that carry none (2026-07-05):** a report-template silent-cap scan, a 1157-row catalog normalization pass, and synthetic stress-fixture generation. The **different-lineage verify leg was load-bearing, not ceremony**: Sweep 1's verify refuted or downgraded **32 of 47** enumerated flags (15 confirmed, most → low after source-quote checking); Sweep 3's review caught 4 generator-optimism divergences (all turned out code-correct → **0 real bugs**, but each documented a real behavior worth knowing). Durable output: 2 committed audit docs + the code-verified synthetic fixture. This is the direct corroboration of "one model never self-certifies" — the raw enumeration alone would have shipped 32 plausible-but-wrong flags as if real.
- **A website project's two blind seeded trials (2026-07-01/02):** the ratifying capability measurement (enumeration + apply, above), under [[Workflow-recipes/blind-substrate-containment]] because it was a *measured trial* rather than production work.

## Sizing — the verify layer is the governed variable (cap it up front)

**The verify layer dies first under a usage cap, and when it dies the whole run degrades to unusable raw enumeration.** A website project's canonical-facts Sweep 1 (2026-07-05) ran a **per-finding dual-lens Opus verify fan-out** over 200 pages → **~5.5M tokens / 425 agents blew the account usage cap mid-run**. The verify layer went first: **0 of 176 findings verified, 133 of 200 pages never covered.** The deliverable was salvaged only by hand-verifying on Opus afterward (2 real regex-invisible fixes shipped) — but the *calibration signal was lost*: with nothing verified, a 44-finding cluster on one claim type couldn't be separated from likely false positives, so it read as 44 "defects" that were mostly noise.

Rules that follow (sibling of the fleet right-sizing rule — tier the *effort*, not the *coverage*):

- **Never a per-finding multi-agent verify over a large finding set in one run.** That is the exact shape that blows the cap.
- **Prefer, in order:** (1) **deterministic verify** where the class allows it (execute from the real parser/source — 0 model tokens, strongest signal); (2) **single-lens, refute-by-default** verify (`dimensions:[1 lens], votes:1`); (3) **high-confidence-only** verify (enumerator tags confidence; only verify the top tier); (4) **split enumerate + verify across cap-windows** (enumerate the whole surface first, persist candidates, verify in a later window).
- **Cap the concurrency and count explicitly** (`concurrency:6`; bound total verify agents to a number you've multiplied out against your remaining budget). A 200-item surface × dual-lens × per-finding = 400+ agents is not rigor, it's a self-inflicted outage.
- **State the verify tier in the dispatch line**, same discipline as the review fleet: "verify = single-lens Opus, 176 candidates, ~1 agent each" is a plan; "per-finding dual-lens fan-out" over a large set is the failure mode.

## Pitfalls

- **Skipping or under-powering verify voids the whole run.** Raw enumeration is high-recall, low-precision — without verification you cannot tell the 15 real flags from the 32 plausible-but-wrong ones (Sweep 1 above). The temptation to ship raw enumeration because "the model found 47 issues" is the core trap.
- **Verifier must be a different model than the enumerator.** Same-model self-verification re-inherits the same blind spots (binding *verifier ≠ author* rule). Opus verifying Sonnet/Fable enumeration is a valid pairing; a different *lineage/vendor* — Codex verifying Opus enumeration where egress is allowed — is stronger (real cross-vendor lens diversity).
- **`agentType` silently overrides the session model.** Read-only lenses under `Explore` resolve an omitted `model` to the agent-type default (measured: Haiku), never the session model — pin `model` on every agent explicitly.
- **`args` may arrive as a JSON string / may not survive a `scriptPath` launch** — parse defensively and embed load-bearing constants directly (also [[Workflow-recipes/blind-substrate-containment]] pitfalls).
- **Green data tables are necessary, not sufficient.** For any write-path / attribution class, a passing integrity check proves the data layer is valid, not that the feature is correct — the code-verified fixture (expected values executed from the real parser) is what closes that gap, not more assertions.
- **Enumeration recall > apply recall for every model.** Both measured seats missed the same stale sentence on a file they were actively editing. Keep the human gate and any deterministic post-check even after a strong run.
- **Interrupted run (quota/crash)?** Enumerated candidates survive in the run's transcript dir (`agent-*.jsonl`); extract to JSON, embed as a `const DATA = ...` literal, and run only the verify+synthesis tail in a fresh window. This is also the intended shape of the cap-window split above.

## Alternatives

- [[Workflow-recipes/dimension-split-review-fleet]] — review a **diff** across lenses, or adjudicate a pasted external review. This recipe *uses* it as the verify layer but targets a whole standing surface, not a diff.
- [[Workflow-recipes/prior-grounded-upgrade-sweep]] — standing repo/skill-suite audit grounded against prior decisions (adds anti-manufacture + prior-conflict lenses).
- [[Workflow-recipes/blind-substrate-containment]] — the contract to layer on when the enumeration is a **measured trial** (frozen substrate vs live tree), not production work.
- A single skeptical pass — right-sized for small or already-hedged surfaces.

## Changelog

- **2026-07-05** — Recipe published. Generalized from four 2026-07 production runs (3 sweeps on a project that handles sensitive personal data, over surfaces carrying none, + a website project's two blind trials). Fable de-coupled to the *measured instance* of the enumeration seat (window closing); pattern reframed model-agnostic (Opus/Sonnet enumerate, different-*model* verify — verifier≠author; a different lineage/vendor like Codex is the stronger form). The **Sizing** section folds in the website project's per-finding dual-lens fan-out that blew the usage cap mid-run — verify layer dies first, cap it deliberately.
