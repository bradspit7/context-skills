---
name: bypass-hunt
category: Workflow-recipe
status: experimental
tags:
  - multi-agent
  - verification
  - write-path
  - adversarial
  - gate-testing
  - workflow-tool
source:
home: community
license:
cost: "one generator agent per axis (default sonnet) + ceil(candidates/batchSize) gate-runner agents (sonnet) + one completeness critic (opus). No premium verify burst — the REAL gate is the judge, so there is no per-candidate premium cost."
requires:
  - "[[Skills/orchestrate]]"
conflicts: []
aliases:
  - gate-bypass-hunt
  - self-verifying-bypass-hunt
  - matcher-stress-test
---

## What it is

An adversarial Workflow-tool pattern that stress-tests a **mechanical guard** (a regex, matcher,
classifier, or registration gate) that enforces a **semantic invariant** — and whose defining
property is that **every candidate input is run through the REAL gate**, never trusted on the LLM's
*prediction* of whether the gate fires. The matcher's own output is ground truth. This is
the ground-truth-enumeration rule ("a coverage lens enumerates ground
truth") applied to a **gate**: because the binding verdict comes from the matcher and not the model,
the fleet cannot certify the author's own assumptions about what the gate catches.

It maps **both** fail directions:

- **FAIL-OPEN** — input that *should* trip the gate (it violates the invariant) but the gate
  **passes**. The silent, dangerous miss: a YMYL guard that lets a real violation through and tells
  no one.
- **FAIL-CLOSED** — input that *should* pass but the gate **wrongly trips**. The noisy, observable
  over-fire.

## Why a workflow and not just a review fleet

A Workflow script has **no shell**, so the model driving it cannot itself run the gate. A dedicated
**gate-runner agent** (which has Bash) writes each candidate to a fixture file, invokes the real gate
command, and **transcribes the exit code + stdout verbatim** (the audit quote — a probe agent quotes
its raw output). The agent is only a transcriber; ground truth is the gate. The **script** — never
the model — then computes `is_bypass` from the candidate's declared direction and the real gate
verdict. That separation is the whole point: an LLM asked "would this bypass the gate?" reproduces the
author's mental model of the gate; the real gate reproduces the gate.

## The measured incident that motivates it

A shipped location-restriction guard (on a website project: block any page marketing a regulated
service outside the one city it is licensed in) was **CLEAN** across 201 pages, passed its own
`--selftest` 131/131, and had been "hardened" by a 22-agent in-house review fleet *and* a prior
external review — yet it **missed a live 4-page YMYL violation**, because it had been blessed clean by
a MUST-STAY-CLEAN fixture the author derived from their own assumptions (the exact ground-truth-enumeration trap). A
self-verifying bypass-hunt then found **~13 fail-open + 8 fail-closed** candidates in one pass, each
confirmed by the real matcher. (Measured 2026-07-13, on a reopened guard.)

## When to use

- You have a **mechanical gate over a semantic invariant** — a regex/matcher/classifier/registration
  guard whose job is "block/flag anything that means X" — and a green selftest is not proof it is
  correct (green-tests-not-sufficient).
- The gate decides something with an **asymmetric cost** (a YMYL content block, a filing/attribution
  gate, a spam/abuse filter) where a silent miss is materially worse than a false alarm.
- You can invoke the gate on one input from the shell (a CLI, a script, a one-liner).

## When NOT to use

- The gate has **no semantic invariant** — a pure syntactic check (JSON schema validity, a checksum)
  has no synonym/sense surface to probe; unit tests cover it.
- You cannot run the gate on a single fixture from the shell (no callable form) — build one first.
- You want to review a *diff* for defects → `[[Workflow-recipes/dimension-split-review-fleet]]` (generate mode).

## The mechanization ceiling (read before you "fix" every finding)

A regex over a semantic invariant has an **irreducible tradeoff**: closing a fail-open synonym widens
the fail-closed surface, and vice versa. Do **not** whack-a-mole every finding into the pattern.

1. **Fail toward the observable direction.** For a blocking YMYL gate the over-fire (fail-closed) is
   the *safe* failure — a human sees it — while the silent miss (fail-open) is the dangerous one
   (the fail-toward-the-observable-direction rule). Let the gate err toward over-blocking.
2. **Mechanize only high-value / low-false-positive / live-plausible shapes** — especially a
   one-token-swap reopen ("stores" → "shops"). Exotic shapes that no real input would take are not
   worth widening the gate for.
3. **Partition the rest to a human-reviewer backstop** and document both-direction residuals in the
   guard's own comment, keeping this fleet's self-verified corpus as the ready regression set.

## Usage

```
Workflow({ scriptPath: '~/.claude/catalog/Workflow-recipes/bypass-hunt.workflow.js', args: {
  gateCmd:     'python guard.py --check-file {FIXTURE}',   // MUST contain the literal {FIXTURE}
  gateVerdict: { mode: 'exit', firesOn: 0 },               // exit==0 means the gate FIRED/blocked
  //           or { mode: 'stdout', firesPattern: 'BLOCK' }
  invariant:   'block any page marketing the regulated service outside its licensed city',
  fixtureDir:  '/abs/writable/dir',                        // gate-runner writes candidates here
  fixtureExt:  'txt',                                      // fixture extension (default 'txt')
  failOpenAxes:   ['synonym', 'structural'],   // optional; sensible defaults built in
  failClosedAxes: ['sense-ambiguity'],
  perAxis:     6,                              // candidates per axis (default 6)
  genModel:    'sonnet',                       // generation = breadth; pass 'fable' in a window
}})
```

Returns `{ status, criticRequired, failOpenBypasses[], failClosedBypasses[], unresolved[],
gateVsLlmGap[], allProbed[], critic, coverageHoles, counts }`. Gate on **`status`** first:
`INCOMPLETE` means a generator or gate-runner did not report, so a low bypass count is a coverage hole,
not a clean bill of health. `gateVsLlmGap` is the count of candidates whose real gate verdict differed
from the generator's guess — the direct measure of why running the real gate is non-negotiable.

## Guarantees (validated)

- **The gate, not the model, decides.** `is_bypass` is computed by the script from `(direction, real
  gate verdict)`; a candidate whose real verdict is unavailable is `unresolved`, never silently clean.
- **Both directions pinned.** The committed `bypass-hunt.test.js` drives the full body against a
  deliberately-flawed local gate (matches `store`, misses `shop`) with a known fail-open AND a known
  fail-closed seed, asserting rejects-bad and accepts-good, and RED-fails against an inverted-direction
  mutant. No dependency on the project that motivated it — the flawed-gate fixture IS the ground truth the recipe teaches.
- **0-bypass ⇒ mandatory completeness critic.** A clean run forces a critic that
  independently enumerates unprobed axes and whether the generators inherited the author's inventory.
- **Coverage holes fail closed.** A null generator (axis unprobed) or a gate-runner that
  returned no verdict pushes a structured coverage hole and flips `status` to INCOMPLETE.

## Pitfalls

- **A gateCmd without `{FIXTURE}` is rejected at validation** — it would run the gate against nothing
  and mark every candidate identically (the "gate never saw the input" failure this recipe exists to
  prevent).
- **The gate-runner needs a writable `fixtureDir`.** On Windows git-bash, keep it inside the scratchpad;
  never redirect gate output to an absolute `C:\` path (MSYS mangles it into cwd litter).
- **Do not read a low count as safe on an INCOMPLETE run** — re-dispatch the dead generator/runner first.

## Related

- [[Workflow-recipes/dimension-split-review-fleet]] — the sibling generate/receive review fleet; bypass-hunt is its
  gate-specific cousin (self-verify through the real matcher instead of adversarial-verify by vote).
- [[Skills/orchestrate]] Recipe 3 — the review-fleet doctrine this specializes.
- [[Workflow-recipes/scout-then-verify]] — the arg-parse / reconcile-by-key / coverage-hole scaffolding
  this reuses.
