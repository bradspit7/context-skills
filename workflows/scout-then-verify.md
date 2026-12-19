---
name: scout-then-verify
category: Workflow-recipe
status: experimental
tags:
  - multi-agent
  - verification
  - rationing
  - premium-budget
  - workflow-tool
source:
home: community
license:
cost: "cheap: N Sonnet scouts (1 per candidate) + at most CAP premium verifiers on the confirmed residue only; premium spend is bounded by CAP, not by the candidate count"
requires:
  - "[[Skills/orchestrate]]"
conflicts: []
aliases:
  - scout-verify
  - premium-rationing
  - sonnet-first-premium-last
---

## What it is

A two-phase Workflow-tool pattern for **rationing a scarce premium model** across a candidate
list. Cheap **Sonnet** scouts do all the reconnaissance, triage, and evidence-gathering FIRST;
then a **few** premium refute-by-default verifiers run on ONLY the pre-triaged residue that
genuinely needs premium judgment. Sonnet-first, premium-last; never one-shot a premium auditor onto
raw input, and never fan a broad premium wave out.

Two properties make it earn its keep: (1) it **self-rations** — a big candidate list can't silently
balloon into a big premium bill, because the premium phase only ever touches the pre-triaged,
benefit-ranked, capped residue; (2) the scout phase **answers "how much premium work is even left"
for free** — you usually don't know how many candidates truly need the expensive model until
something cheap has ground-truthed them, and in practice most flip at the scout stage
(already-satisfied / contradicts-a-rule / low-value).

**Provenance:** authored by a collaborator, delivered through a shared sync bridge
2026-07-07 and run all week on the collaborator's own setup (6 candidates → scouts flipped 2 before a single premium
token; the 4 survivors held under refutation). Adopted here 2026-07-09 after the receiving-setup
test (the mechanism is genuinely net-new — neither `[[Skills/orchestrate]]` nor any catalog recipe
carried a cheap-scout→premium-verify rationing funnel).

## When to use

- You have a **discrete candidate list** (upgrade candidates, port candidates, findings to
  adjudicate, gap claims) AND a **scarce/expensive premium tier** you want to spend only where it
  moves the answer.
- You genuinely don't know how many candidates truly need premium judgment until something cheap
  ground-truths them — the scout phase prices that for free.
- A premium window (Fable-tier, or any usage-capped strong model) is open and you want it to stretch.

## When NOT to use

- **Situational awareness / briefing a premium judge over a corpus** → `[[Workflow-recipes/extract-then-judge]]`
  (cheap readers extract, the premium model judges in the MAIN LOOP with full context — no per-candidate
  premium subagents).
- **Reviewing a diff across independent lenses** → `[[Workflow-recipes/dimension-split-review-fleet]]`.
- **Exhaustively auditing one large surface** → `[[Workflow-recipes/large-surface-enumeration-sweep]]`
  (its Sizing ladder is the rationing mechanism there).
- **A write/file/match-deciding change** → `[[Workflow-recipes/adversarial-mistype-reproduction-review]]`.
- **No premium scarcity** — if the strong model is cheap/abundant, just verify every candidate; the
  scout phase is overhead you don't need.

## Install

No install — the runnable ships beside this file: **`scout-then-verify.workflow.js`**, pinned by
`scout-then-verify.test.js`. Don't hand-roll the machinery; the accounting and vacuity guards are
where every measured bug in this pattern has lived. Requires the personal `orchestrate` skill's
Workflow discipline.

## Invocation / Usage

```js
Workflow({ scriptPath: '~/.claude/catalog/Workflow-recipes/scout-then-verify.workflow.js', args: {
  candidates: [{ key: 'g59', claim: '...' }, ...],   // required; unique string `key` each
  scoutTask:  'Ground-truth this against ~/.claude/skills. Cite file:line.',   // required
  verifyTask: 'Refute that this gap is real.',                                 // required
  cap: 4,                  // premium verifiers; 0 = triage-only dry run (prices the work for free)
  verifyModel: 'opus',     // 'fable' during an open premium window
}})
```

Returns `{ survivors, adjudicated, needsReverify, triage, confirmed_count, overflow, reconciliation }`.
**`survivors`** (verdict `survives===true`) is the confirmed-real set — the only one to act on.
**`adjudicated`** is every finding that reached a binding verdict — survived *or* refuted — so it
is a SUPERSET of `survivors` and must **never** be read as clean (an earlier `verified` name
read as "confirmed" while it still held refuted findings, so a consumer keying on it treated a
flagged finding as real).
`needsReverify` holds confirmed findings whose scout evidence was citation-only (a bare locator an
inline-judging verifier is not meant to open — and must not be *assumed* able to; see the file-I/O
pitfall below) — they never bind as survivors. Pass `verifyAgentType:'Explore'` to
give the verifier sanctioned file access and let them be judged instead of deferred.

- `verifyModel` defaults to **`opus`** — the durable default (subagent-role table: verifier → Opus).
  Pass `verifyModel:'fable'` to spend an open premium window. **This is not an auto-fallback:** a
  run that pinned `'fable'` has no availability check and will fail — not silently downgrade — once
  the window closes; only a run that omits the override lands on Opus. Re-point pinned runs at Opus
  when the window ends. `verifyModel:'fable'` is **EXPERIMENTAL for this recipe** — Fable's measured
  strength is large-surface enumeration verified by Opus; Fable as the *sole binding* verifier here
  is not yet validated against an Opus baseline (see the central tooling repo's trial records, not published). **Never** route a security-flavored
  `verifyTask` to Fable — its cyber classifier false-positive-refuses even defensive prompts, and a
  refused verifier is a coverage hole, not a pass.
- `cap:0` is a legitimate dry run: the scout phase prices "how much premium work is left" for free.
- `overflow` is deferred work, not dropped work — it is returned and logged, never silent.

## Under the hood

The runnable is `scout-then-verify.workflow.js` — invoke it as shown above; don't copy an
implementation out of this doc. Its shape:

- **Scout phase** — one `agentType:'Explore', model:'sonnet'` scout per candidate, returning
  `{key, verdict, benefit, evidence, confidence}` against `SCOUT_SCHEMA`.
- **`reconcile()`** — accounts for EVERY scout by its authoritative positional key: `ok` /
  `null(dropped)` / `vacuous`, each logged. Null and vacuous scouts are re-dispatched exactly once,
  then any survivor is a logged coverage hole — never a silent drop.
- **Ration** — keep only `confirmed`, sort by `benefit` (high→low), `slice(0, cap)`; the remainder
  is returned as `overflow`, deferred not dropped.
- **Verify phase** — the capped residue reaches the premium refute-by-default verifier
  (`VERIFY_SCHEMA`); the verifier payload carries BOTH the original candidate and its scout result,
  and null verifiers are accounted, never `.filter(Boolean)`-swallowed.

The vacuity gate and accounting live ONCE, between the `GATE:BEGIN`/`GATE:END` sentinels in the
runnable, pinned both directions by `scout-then-verify.test.js`. Earlier versions of this doc
carried an inline copy that drifted and shipped real defects — hence: one source, tested.

## Pitfalls

- **Silent coverage holes (the one real gap in the source template):** the upstream template
  `.filter(Boolean)`s errored/null scouts and verifiers with zero accounting. Always reconcile
  N-in against N-accounted (Annotation 1) and log dropped agents — a partial fan-out that reads as
  complete is worse than a smaller honest one.
- **Schema-valid ≠ non-vacuous:** a scout can return placeholder text that passes schema validation
  and the null-filter (Annotation 2). Gate on `evidence` content, not just presence.
- **A false-drop is worse than a false-pass, and the gate keeps getting this backwards.** Two real
  defects, both found 2026-07-10 by a 60-agent fleet + a deterministic RED probe against the real
  bytes: (1) the original `length < 20` floor dropped legitimate terse citations like `x.py:1`
  while letting 25 chars of pure placeholder junk (`foo, bar, baz, xxx, lorem`) reach the premium
  tier; (2) even with a `SHORT_CITATION` exemption, an all-placeholder *token sweep* still
  false-dropped `a.c:10` / `x.h:5` / `test.c:1` — every token is a single letter, a digit, or the
  word "test". Citation **shape** must short-circuit the sweep entirely. A false-drop is silent and
  unrecoverable; a false-pass costs one verifier, and premium spend is already `cap`-bounded.
- **Accounting identity must not be forgeable.** `reconcile()`'s ok-bucket must overwrite the
  agent-reported `key` with the authoritative positional one. A mis-keyed *substantive* scout
  otherwise leaves its real candidate in no bucket at all and can double-spend premium on the
  forged key — and a test that only covers the mis-keyed *vacuous* case still passes green.
- **Validate `cap` as a non-negative integer.** `cap:-1` makes `slice(0,-1)` verify *all but one*
  candidate on the premium tier — a total inversion of the rationing invariant.
- **Scouts return PROVISIONAL verdicts, not final ones** — the scout prompt says "do not make the
  final call." Only `confirmed` survives the filter; the premium verifier re-derives independently
  ("don't trust the scout") and produces the binding verdict.
- **`agentType:'Explore'` silently pins its own model** (measured: Explore → Haiku 4.5), so the
  explicit `model:'sonnet'` on scouts is load-bearing — never rely on session-model inheritance
  under a custom agentType. Check the run's per-agent `model` field when auditing.
- **Keep premium off file I/O — but the default verify agent is NOT tool-free (measured 2026-07-10**
  **in the central tooling repo's trial records, not published).** In this runtime the default verify
  agent has Read/Grep and WILL re-read source if the evidence is thin, which erodes the rationing
  benefit and can mislead it (an Opus verifier false-refuted a real finding when its own grep came
  back empty). So the lever is upstream: make the scout's `evidence` self-contained (locator +
  verbatim excerpt) so the verifier judges inline and has no reason to re-read — never assume the
  verifier can't, and never assume it can.
- **The CAP hides overflow** — confirmed candidates beyond CAP are real work you deferred; return
  them in `overflow` and log the count, never drop them silently.
- **Degrade path:** if the premium tier isn't available, the same structure degrades to Sonnet (or
  a cross-lineage second model) verifiers — the contracts, not the specific model, carry the quality.

## Alternatives

Same family, different job — route by what you have:

| You have… | Use |
|---|---|
| a discrete candidate list + scarce premium | **this recipe** |
| a corpus to brief a premium judge on | `[[Workflow-recipes/extract-then-judge]]` |
| a diff to review across lenses | `[[Workflow-recipes/dimension-split-review-fleet]]` |
| one large surface to audit exhaustively | `[[Workflow-recipes/large-surface-enumeration-sweep]]` |
| a standing repo/skill-suite health audit | `[[Workflow-recipes/prior-grounded-upgrade-sweep]]` |
| a write/file/match-deciding change | `[[Workflow-recipes/adversarial-mistype-reproduction-review]]` |
