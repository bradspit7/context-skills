---
name: llm-judge-gate
category: Workflow-recipe
status: experimental
tags:
  - llm-judge
  - eval
  - statistical-gate
  - verification
  - workflow-tool
source:
home: personal
license:
cost: "grading is free (deterministic node script); campaign cost scales with the judge -- the review-fleet worked example runs ~350 agents / ~9M tokens per 9-run campaign"
requires: []
conflicts: []
aliases:
  - llm-judge-validator
  - statistical-judge-gate

# Workflow-recipe-specific
steps: 4
combines:
  - "[[Workflow-recipes/dimension-split-review-fleet]]"
time-estimate: "manifest authoring ~30-60 min; campaign wall-clock is judge-dependent (~23 min for the review-fleet 9-run example); grading <1s"
---

# llm-judge-gate — generalized LLM-judge statistical validator

## What it is

A manifest-driven pair — deterministic grader (`grade-llm-judge.js`) + campaign runner (`llm-judge-gate.workflow.js`), both living next to this recipe — that turns an n=1 "does the judge sort tricky cases right?" eval into a **K-orderings × N-repeats statistical standing gate**: per-error-class rates with Wilson 95% bands and a deterministic verdict (PASS / PASS-WITH-DRIFT / FAIL / INSTRUMENT-FAIL), for ANY LLM judge, classifier, or adjudicator.

The design law: **the LLM verdicts are the subject under test, never the instrument.** Everything that measures — fixtures, verbatim item prose, orderings, label resolution, event matrix, gate rules, run accounting — is deterministic, frozen in one manifest file, and integrity-self-checked before a single run is graded.

Extracted from the review-fleet receive-mode statistical gate (Trial 9; kept in the central tooling repo), which stays frozen as that fleet's own instrument AND as this tool's equivalence oracle.

## When to use

- You have an LLM judge whose decisions gate something real (a review adjudicator, a classifier that files/labels records, a matcher) and a single green demo run is carrying more trust than it earned.
- A judge/fleet was just hardened and you need to know the failure *rate* moved, not that one run looked clean.
- A new model is about to drive an existing judge and must inherit or re-earn the accumulated rate record.

## When NOT to use

- Deterministic code — use a normal test suite; K×N repeats of a pure function measure nothing.
- A judge you run once, informally, with a human reading every output — the gate's value is standing regression measurement.
- You cannot build leak-proof ground truth (if the fixtures' labels can be disputed, fix that first — the gate is only as honest as its labels).

## Invocation

The recipe is a sequence: author the manifest → run campaigns via the Workflow tool → grade on disk.

## Steps

1. **Build leak-proof fixtures + the manifest's `items`.** Each item: `id`, verbatim `prose`, ground-truth attribute fields (e.g. `truth: true|false|external`, plus any flags like `hard_gate`), and — for batch-prose mode — a `match` substring that is unique across items and taken from EARLY in the prose (parsers and truncation eat tails, not heads). Adversarially attack every ground-truth label before any campaign runs; a disputed label is instrument error, not judge error.
2. **Declare the instrument config in the same manifest:**
   - `resolution` — how a judge output becomes a label: ordered `buckets` (`[{path, label}]`, array order = precedence, aliasing via repeated labels; per-item mode adds `equals` for value matching) + `textFields` (batch). No match ⇒ the reserved sentinel `MISSING`.
   - `events` — the error classes: `{name, itemWhere, assigned, gate}` where `itemWhere` is an attribute predicate over item fields (arrays = membership), `assigned` the label(s) that count, and `gate` one of `hard-fail` (any event fails the campaign — give this to the load-bearing failure direction), `systematic` (fails when one item hits in ≥ half its runs; below = drift), `drift`.
   - `capture` — the projection the runner persists (`buckets`/`itemFields`/`verdictFields`/`countOnly`/`maxStringLen`). The grader's integrity check enforces capture ⊇ textFields.
   - `runAccounting` — `minOkRuns`, optional `expectedRuns`, `failedRunPolicy` (`drift` default / `fail` / `ignore`). Zero OK runs is ALWAYS `INSTRUMENT-FAIL` exit 2 — a campaign that measured nothing can never pass.
3. **Run the campaign** — invoke `llm-judge-gate.workflow.js` via the Workflow tool with args assembled from the manifest (`mode`, `items`, `jobs` from the orderings × repeats, `header`, `judge: {judgePath, inputKey, judgeArgs}`, `capture`). Runs are sequential; a crashed child is a first-class failed run. Save the returned `{runs}` JSON to your trials dir.
4. **Grade:** `node grade-llm-judge.js <campaign.json> [more ...] --manifest <manifest.json>`. Pass every saved SAME-instrument campaign so the bands tighten with accumulated n. Exit 0 pass/drift, 1 fail, 2 instrument/usage error.

## Example

**Input:** the review-fleet receive-mode adjudicator, 12 seeded claims over 2 leak-proof GDScript fixtures, 3 orderings × 3 repeats.

**Walkthrough:**
- Step 1-2: the manifest is the worked example shipped at `llm-judge-gate/examples/review-fleet.manifest.json` (beside this recipe) — events `falseConfirm` (hard-fail), `refusal`/`overRefute`/`missing` (systematic), resolution over `confirmed/refuted/needsReverify` with `primary/secondary → confirmed` aliasing.
- Step 3: 9 runs ≈ 350 agents / ~9M tokens / ~23 min (the judge is itself a fleet).
- Step 4: Trial-9 record — baseline FAIL (3/45 false-confirm), hardened FAIL (1/45), final **PASS-WITH-DRIFT (0/45 false-confirm, Wilson 0-7.9%)**; the campaign surfaced 4 real fleet defects, each fixed and re-measured to zero.

**Output:** a standing rate record any future judge/model change must re-earn, plus a deterministic gate wired for CI-style use.

## Pitfalls

- **Zero-OK-runs false PASS** — the original (pre-extraction) oracle exited 0 when every child run failed (nothing measured, reported-but-exit-0). The generic grader makes this `INSTRUMENT-FAIL` unconditionally; do not "fix" it back for convenience.
- **Match substrings late in prose or beyond the capture window** — parsers truncate tails and the runner truncates projected strings at `maxStringLen`; pick early, unique substrings and keep `maxStringLen` above them.
- **Never mix instrument versions in one aggregation** — a fixture/manifest change bumps the version and starts a fresh rate record; per-campaign grading stays valid across versions, pooling does not.
- **Verdict-label drift in the judge** — a judge whose schema booleans contradict its own reasoning poisons the buckets upstream of this gate; pin the question in the judge's schema field `description`s (measured Trial-9 defect class).
- **Orderings are the seed axis** — position-sensitive failures (anchoring) only decorrelate across orderings; per-item mode has no position axis (the runner rejects orderings there loudly).
- **The bands ARE the honesty** — 0/45 events still admits a ~7.9% true rate at 95%; report the band, not the zero.
- **Capture too little and grading breaks; capture raw and campaigns balloon** — declare the projection in the manifest and let the integrity check catch incoherence before you spend a campaign.

**Validation status (honesty labels):** grader **validated-by-equivalence** — 195 assertions byte-exact against the ratified Trial-9 oracle across all four saved campaigns (per-campaign + one multi-file aggregation-path check) + a 46-assertion unit floor; runner batch-prose **fake-child-proven** (28 assertions: assembly, projection, error paths) but not yet driven by a live campaign; per-item mode **unproven live** until its first real consumer. Tests: `llm-judge-gate/` beside this recipe (the oracle-equivalence test needs the frozen oracle, which is not published).

## Alternatives

- A single seeded smoke run (the v1 pattern the review fleet started from) — right for a quick per-run check; it cannot distinguish drift from systematic failure.
- [[Workflow-recipes/dimension-split-review-fleet]] — the judge this gate was built to measure; use that recipe to RUN reviews, this one to VALIDATE the judge running them.
