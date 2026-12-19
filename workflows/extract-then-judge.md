---
name: extract-then-judge
category: Workflow-recipe
status: experimental
tags:
  - multi-agent
  - situational-awareness
  - synthesis
  - premium-budget
  - workflow-tool
source:
home: personal
license:
cost: "cheap: N parallel Sonnet readers/probes (1 per corpus slice or probe) + the premium judge runs ONCE in the main loop — no per-item premium subagents"
requires:
  - "[[Skills/orchestrate]]"
conflicts: []
aliases:
  - corpus-brief-then-judge
  - readers-then-mainloop-judge
---

## What it is

A pattern for giving a **premium main-loop judge full situational awareness cheaply**. Parallel
cheap **Sonnet** readers (over corpus slices) and **probes** (live executability / diagnostic
checks) extract quote-grounded structured evidence FIRST; then the premium model
**judges/synthesizes in the MAIN LOOP** — where the full conversation context already lives — never
spending premium tokens on file I/O.

It's the sibling of `[[Workflow-recipes/scout-then-verify]]`: both put cheap models first and the
premium model last, but they answer different questions. Scout-then-verify **rations** premium
*verifiers* across a discrete candidate list (its product is verdicts). Extract-then-judge **briefs**
a single premium *judge* over a corpus (its product is a synthesis / decision, made in the main
loop with everything else in view). Distilled from a 2026-07-09 docket pass on a sync project (10 Sonnet
extractors → Fable judged in the main loop and authored the execution brief).

## When to use

- You need to **understand a large corpus or live state** well enough to make a judgment or write a
  plan, and the reading is too heavy for the main context but the *judgment* wants full context.
- The premium/judge tier is expensive or scarce and you want it spent on reasoning, not file reads.
- You want live-state facts (git status, a failing script's root cause, "does X exist here") folded
  into the judgment — that's what the probes are for.

## When NOT to use

- **A discrete candidate list to ration premium verify over** → `[[Workflow-recipes/scout-then-verify]]`.
- **Reviewing a diff across lenses** → `[[Workflow-recipes/dimension-split-review-fleet]]`.
- **Exhaustively auditing one large surface for defects** → `[[Workflow-recipes/large-surface-enumeration-sweep]]`.
- **A standing repo/skill health audit** → `[[Workflow-recipes/prior-grounded-upgrade-sweep]]`.
- The corpus is small enough to read directly in the main loop — then just read it; the fan-out is overhead.

## Install

No install — a `Workflow` tool script plus a main-loop synthesis step. Requires the personal
`orchestrate` Workflow discipline.

## Invocation / Usage

1. Slice the corpus; write one reader prompt per slice and one probe prompt per live question.
2. Every agent — readers AND probes — carries the **3-thirds verification-quote contract** (files
   over ~100 lines: a verbatim quote + line number from the top, middle, and bottom third; probes:
   quote the raw command output verbatim). This is load-bearing: in the 2026-07-09 run the ONE agent
   with no quote contract was the one that returned placeholder garbage.
3. Pick the agent type per job, and pin every agent's `model` explicitly (an `agentType` never
   inherits the session model — measured `Explore` → Haiku 4.5). Readers need no shell, so they go on
   `lean-reader`, which reads whole files. Probes that must run commands go on `Explore` (or `Plan`)
   with an explicit `model` and a prompt line telling them to read every file they judge in full:
   Explore's own description says it reads excerpts and does not review or audit.
4. Apply the **vacuity gate** and **count reconciliation** below in the script.
5. Bring the extracts back and **judge in the main loop** — do not spawn a premium subagent to
   synthesize; that throws away the context that makes the judgment good.
6. Any write-path claim the judgment produces gets **refuted by isolated verifiers**
   (`[[Workflow-recipes/dimension-split-review-fleet]]` receive-mode or orchestrate Recipe 3) — the
   judge never sole-certifies its own conclusions.

## Example

```js
export const meta = { name: 'extract-then-judge', description: '...', phases: [{title:'Extract'},{title:'Probe'}] }

const READER_SCHEMA = { type:'object', required:['claims','verification_quotes'], properties: {
  claims: { type:'array', items:{ type:'string' } },
  verification_quotes: { type:'array', items:{ type:'object', required:['third','line','quote'],
    properties:{ third:{type:'string'}, line:{type:'number'}, quote:{type:'string'} } } },
} }
const PROBE_SCHEMA = { type:'object', required:['question','answer','evidence','executable_now'], properties: {
  question:{type:'string'}, answer:{type:'string'}, evidence:{type:'array',items:{type:'string'}},
  executable_now:{type:'string'}, blockers:{type:'array',items:{type:'string'}} } }

// ---- the vacuity gate: schema-valid is NOT non-vacuous ----
// Validated 2026-07-09 against the real junk object — and RE-validated the same day after an
// external-review adjudication found the reader path INVERTED: array items were assumed strings,
// so every well-formed reader (verification_quotes = array of OBJECTS per READER_SCHEMA) was
// flagged vacuous, re-dispatched, then dropped as a coverage hole. Objects now fold to their
// string values. Regression test: `extract-then-judge.test.js` beside this file (run with node).
const PLACEHOLDER = /^(test|todo|tbd|tba|n\/?a|none|xxx|foo|bar|baz|placeholder|lorem|[a-z0-9])$/i
const itemText = it => typeof it === 'string' ? it
  : (it && typeof it === 'object') ? Object.values(it).filter(v => typeof v === 'string').join(' ') : ''
function isVacuous(obj, { strings = {}, arrays = {} } = {}) {
  if (!obj || typeof obj !== 'object') return true
  for (const [f, min] of Object.entries(strings)) {
    const v = obj[f]
    if (typeof v !== 'string' || v.trim().length < min || PLACEHOLDER.test(v.trim())) return true
  }
  for (const [f, minItem] of Object.entries(arrays)) {
    const v = obj[f]
    if (!Array.isArray(v) || v.length === 0) return true
    // items may be strings (evidence) OR objects (verification_quotes) — fold objects to their string values
    if (v.some(it => { const t = itemText(it).trim(); return t.length < minItem || PLACEHOLDER.test(t) })) return true
  }
  return false
}
// spot-grep one reader quote against its cited file — a quote that isn't in the file is fabricated
async function quoteGrounded(rec, path) { /* grep the file for rec.verification_quotes[0].quote; false if absent */ }

phase('Extract')
const PROBE_VSPEC = { strings:{ answer:40 }, arrays:{ evidence:12 } }
// Agent type per JOB, not per fan-out: a reader needs no shell -> lean-reader (reads whole files);
// a probe must RUN commands -> Explore, which is built to read excerpts, so it also gets FULL_READ.
const FULL_READ = ' Read every file you judge or quote in full, to EOF -- never only an excerpt or a grep hit.'
const dispatch = job => job.phase === 'Probe'
  ? agent(job.prompt + FULL_READ, { label:job.label, phase:job.phase, agentType:'Explore', model:'sonnet', schema:job.schema })
  : agent(job.prompt, { label:job.label, phase:job.phase, agentType:'lean-reader', model:'sonnet', schema:job.schema })
const raw = await parallel([...readers, ...probes].map(job => () => dispatch(job)))

// ---- count reconciliation + vacuity gate (the user's ruling, 2026-07-09) ----
const accounted = { ok:0, null:0, vacuous:0 }
const usable = []
for (const r of raw) {
  if (!r) { accounted.null++; continue }
  if (isVacuous(r, r.answer !== undefined ? PROBE_VSPEC : { arrays:{ claims:8, verification_quotes:12 } })) { accounted.vacuous++; continue }
  accounted.ok++; usable.push(r)
}
log(`Extract: ${raw.length} agents → ok ${accounted.ok}, null ${accounted.null}, vacuous ${accounted.vacuous}`)
// re-dispatch the null/vacuous ONCE in a real run; a second failure is a LOGGED coverage hole, never a silent drop.

return { usable, coverage: accounted }
// … then, back in the MAIN LOOP: read `usable`, judge/synthesize with full context, and route any
// write-path conclusion through isolated refute-by-default verifiers before acting.
```

## Pitfalls

- **Schema-valid ≠ non-vacuous (the founding bug):** on 2026-07-09 a Sonnet agent returned
  `{"question":"test","answer":"test","evidence":["a","b"]}` — it passed schema validation AND the
  null-filter. Only the deterministic vacuity gate catches it. The agent that produced it was the
  ONLY one with no verification-quote contract; quote contracts are output discipline, not just
  anti-truncation.
- **The gate itself is write-path code — test BOTH directions.** The first shipped version of
  `isVacuous` was validated only against the junk object (rejects-garbage) and never against a
  well-formed reader (accepts-good): the reader path was inverted and silently dropped every
  conforming extract (caught 2026-07-09 by an independent coverage enumeration, fixed same day).
  `extract-then-judge.test.js` pins both directions by executing the function extracted from this
  file's real bytes — keep it green when editing the fence.
- **Silent coverage holes:** account for every agent (ok / null / vacuous), re-dispatch failures
  once, then log a hole. A `.filter(Boolean)` with no count reads as complete when it isn't.
- **An `agentType` pins its own model, and `Explore` reads excerpts** (measured → Haiku): pin `model`
  explicitly on every agent, put readers on `lean-reader`, and give an Explore probe a line telling it
  to read every file it judges in full, or your "premium" readers silently run cheap on skimmed files.
- **Don't judge in a subagent.** The whole point is the judge runs in the MAIN LOOP with full
  context; a synthesis subagent re-throws away what makes the call good.
- **Keep premium off file I/O — by self-contained evidence, not by assumption** — readers extract,
  the judge reasons on the inline evidence (shared with `[[Workflow-recipes/scout-then-verify]]`,
  a collaborator's 07-08 refinement). But the default `agent()` is NOT tool-free (measured 2026-07-10:
  8/8 default-type verifiers re-read source despite inline-only prompts; one false-refuted a real
  finding off its own empty grep) — the enforceable lever is evidence carrying locator + verbatim
  excerpt so premium has no reason to re-read; never assume it can't, never assume it can.
- **Extraction is advisory, bytes are authoritative at write time** — a reader's "verbatim" quote is
  advisory; anything that will KEY a write (an `Edit` old_string, a match key) must be re-read from
  the real file bytes, never trusted from the extract.
- **The judge is not the certifier of its own write-path claims** — route them through isolated
  refute-by-default verifiers.

## Alternatives

Same family — route by what you have:

| You have… | Use |
|---|---|
| a corpus/live state to brief a premium judge on | **this recipe** |
| a discrete candidate list + scarce premium | `[[Workflow-recipes/scout-then-verify]]` |
| a diff to review across independent lenses | `[[Workflow-recipes/dimension-split-review-fleet]]` |
| one large surface to audit exhaustively | `[[Workflow-recipes/large-surface-enumeration-sweep]]` |
| a standing repo/skill-suite health audit | `[[Workflow-recipes/prior-grounded-upgrade-sweep]]` |
| a write/file/match-deciding change | `[[Workflow-recipes/adversarial-mistype-reproduction-review]]` |
