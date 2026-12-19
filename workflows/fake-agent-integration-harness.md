---
name: fake-agent-integration-harness
category: Workflow-recipe
status: stable
tags:
  - testing
  - workflow-tool
  - multi-agent
  - integration-test
  - write-path
source: scout-then-verify.integration.test.js (reference implementation, in this folder; a second one, for the review-fleet runnable, lives in the central tooling repo and is not published)
home: first-party (personal)
license: unknown
cost: "free: pure node, zero model calls — the whole point is testing the runnable body without spending an agent"
requires:
  - "node (any recent LTS)"
conflicts: []

# Workflow-recipe-specific
steps: 4
combines:
  - "[[Workflow-recipes/scout-then-verify]]"
  - "[[Workflow-recipes/dimension-split-review-fleet]]"
time-estimate: "30-60 min per runnable (copy the nearest reference impl, adapt the stub keying, script scenarios, RED-prove)"
aliases:
  - workflow-body-integration-test
  - stubbed-globals-harness
---

## What it is

A technique for **testing a Workflow-tool runnable's ENTIRE body end-to-end with zero model calls**:
read the runnable's real bytes, strip `export ` off `export const meta`, wrap the body in an async
IIFE via `new Function('agent','parallel','phase','log','args', 'return (async () => {' + body + '})()')`,
and inject **stubbed globals** — a scripted fake `agent` that records every `{prompt, opts}` and
returns canned results, a `parallel` that mirrors the real never-rejects/null-on-throw contract,
and recording `phase`/`log`. Then assert on the **recorded invocations** and the structured return.

It is the sibling convention to **gate-extraction unit tests** (pull the pure helper functions out
via `new Function` and unit-test them — `extract-then-judge.test.js`, `grade-llm-judge.test.js`):
the gate tests pin the helpers; this harness pins everything the helpers *can't* reach — prompt
assembly, payload preservation, ordering, re-dispatch/retry flows, accounting buckets, cap
semantics, model routing, and aggregation fields (`status`/`criticRequired`/`deadLenses`).

**Reference implementations (read one before writing a new harness):**
- `scout-then-verify.integration.test.js` (in this folder) — label-suffix keying.
- `review-fleet.integration.test.js` (central tooling repo, not published) —
  prompt-content + per-lens call-sequence keying, `WF_UNDER_TEST` override for RED-proofs.

## When to use

- Any catalog/project **Workflow runnable** whose correctness matters beyond its extracted pure
  helpers — especially write-path/aggregation logic (what gets confirmed, dropped, retried,
  reported). Both reference implementations caught real bugs the gate tests could not reach:
  a null-guard bug in `hasExcerpt` + behavioral proof of candidate preservation
  (scout-then-verify), and the placeholder-finding **false-COMPLETE hole** in review-fleet
  (a lens returning one junk finding + `examined:"test"` evaded the dead-lens gate; the harness's
  Scenario A now pins that sequence to `INCOMPLETE` forever).
- **Repair verification with RED-proofs:** point the harness at the pre-fix bytes via a path
  override (`WF_UNDER_TEST=<path>`) and show the suite fail there, green on the fix — the
  committed-test + RED-prove-against-pre-fix-bytes discipline applied to workflow scripts.
- As the regression net when editing prompts/flow of a proven runnable (assert load-bearing prompt
  fragments are still appended — e.g. the review-fleet harness asserts the SCOPE and PROVENANCE
  rules reach every verifier prompt).

## When NOT to use

- To validate **model behavior** (does the lens actually find bugs, does the judge rate sanely) —
  the fake agent returns what you script; that question needs a live trial or an eval gate
  ([[Workflow-recipes/llm-judge-gate]]).
- For a runnable that is a thin one-stage `agent()` wrapper with no flow logic — the gate-extraction
  test (or nothing) suffices; the harness earns its keep on multi-stage flow.

## Install

Nothing to install — copy the nearest reference implementation next to the runnable
(`<name>.integration.test.js`) and adapt the stub + scenarios. Keep it committed beside the
runnable it tests.

## Invocation / Usage

```
node <name>.integration.test.js                      # green run
WF_UNDER_TEST=<pre-fix-copy> node <name>...test.js   # RED-proof against old bytes
```

The harness skeleton (from the reference implementations):

```js
const raw = fs.readFileSync(wfPath, 'utf8')
const body = raw.replace(/^export\s+const\s+meta/m, 'const meta')   // sandbox has no `export`
const parallel = thunks => Promise.all(thunks.map(t => Promise.resolve().then(t).catch(() => null)))
const factory = new Function('agent', 'parallel', 'phase', 'log', 'args',
  'return (async () => {\n' + body + '\n})()')
const result = await factory(fakeAgent, parallel, p => phases.push(p), m => logs.push(m),
                             JSON.stringify(argObj))   // args crosses the boundary as a JSON STRING
```

**Stub keying — pick per runnable:**
- **Label-suffix** (scout-then-verify style): agents carry `label: 'scout:<key>'` — route the fake
  by the suffix; arrays model re-dispatch (call 1 → `[0]`, call 2 → `[1]`).
- **Prompt-content + call sequence** (review-fleet style): all lenses share one label (`'review'`),
  so key on a stable prompt substring (`'THIS LENS ONLY: <lens>'`) plus a per-lens call counter.

## Example

Review-fleet Scenario A — the sequence an external review proved could false-pass, now pinned:

```js
const A = await runWF(
  { target: 'FAKE-TARGET', dimensions: ['alpha'], votes: 3 },
  { lenses: { alpha: [PLACEHOLDER, PLACEHOLDER] },            // degenerate on both attempts
    verdicts: { 'PLACEHOLDER-FINDING': { refuted: true } } })
chk('re-dispatched once', reviewCalls(A.calls).length === 2)
chk('INCOMPLETE, never COMPLETE', A.result.status === 'INCOMPLETE')
chk('criticRequired on the 0-confirmed run', A.result.criticRequired === true)
```

## Pitfalls

- **Mirror the sandbox contracts EXACTLY.** `parallel` never rejects (a thrown thunk → `null`,
  index-aligned); `args` arrives as a **JSON string** — pass `JSON.stringify(argObj)`, not the
  object, or you silently skip the runnable's own defensive parse (the args-as-string trap is a
  measured live failure mode; the harness must exercise it).
- **The harness runs under node, the runnable under the Workflow sandbox** — node happily executes
  `Date.now()`/`Math.random()`/`require` that the real sandbox rejects. A green harness does NOT
  prove sandbox-cleanliness; keep the runnable free of sandbox-unavailable APIs independently.
- **The sandbox has neither `Buffer` nor `TextEncoder`** (measured on a website project, 2026-07-16):
  `Buffer.byteLength(...)` → `Buffer is not defined`, `new TextEncoder()` → `TextEncoder is not
  defined`. Both run fine under node, so the harness will not catch them — and the crash lands in a
  *post-pipeline summary* step, i.e. **after** every agent has already been paid for: this one took
  out a run **132 agents and 9.6M subagent tokens in**. When a runnable needs a UTF-8 byte count,
  inline a dependency-free counter rather than reaching for either global:
  ```js
  const nbytes = (s) => { let n = 0; for (const ch of String(s || '')) { const c = ch.codePointAt(0); n += c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4 } return n }
  ```
  General lesson beyond these two names: **a sandbox-global assumption fails at the point of USE**, so
  any such call sitting in a terminal aggregation step is a whole-run loss. Put the cheap ones early
  or keep them out entirely.
- **Prompt-content keying couples the stub to prompt wording.** Key on the most stable substring
  (a structural marker like `'THIS LENS ONLY: '`), not on tuned phrasing; when a prompt edit breaks
  the stub, that's the test telling you a load-bearing marker moved — decide deliberately.
- **Script the failure shapes, not just the happy path**: null agents (crash/refusal), degenerate
  placeholder returns, schema-shaped junk — the P1 class hides precisely in "valid shape, dead
  content", and a happy-path-only harness re-blesses it.
- **Assert on recorded invocations** (counts, order, routing `opts.model`/`opts.agentType`, prompt
  fragments), not only the return value — half the bugs this catches are dispatch bugs the return
  can't show.
- **RED-prove new assertions** via the path override against pre-fix bytes; an assertion that never
  failed anywhere proves nothing (gate-validation both-directions discipline).
- Guard indexed access into recorded calls (`(calls[1] || {}).prompt || ''`) — on old bytes the
  call you're asserting about may not exist, and a throw turns a clean RED into a harness error.

## Alternatives

- **Gate-extraction unit tests** — for the pure helpers; keep BOTH (helpers change fast, flows
  change slow; each catches what the other can't).
- **Live dry-run of the runnable** (real agents on a toy target) — validates model behavior too,
  but costs real tokens, is non-deterministic, and can't RED-prove against old bytes.

## Changelog

- 2026-07-10 — entry created. Two reference implementations proven: scout-then-verify
  (caught a real `hasExcerpt` null-guard bug at build time) and review-fleet (built as the
  external-review P1 repair; RED 9/29 vs pre-repair bytes).
