// Deterministic unit test for the GENERIC grader (G#17). Run: node llm-judge-gate/test-grade-llm-judge.js
// Targets the CATALOG copy directly -- single source of truth, no dev-copy drift.
const path = require('path')
const os = require('os')
// The recipe folder holding grade-llm-judge.js: this test's parent folder by default (the published
// workflows/ copy); set WORKFLOW_RECIPES_DIR to test an installed copy, e.g. ~/.claude/catalog/Workflow-recipes.
const CATALOG = process.env.WORKFLOW_RECIPES_DIR || path.join(__dirname, '..')
const g = require(path.join(CATALOG, 'grade-llm-judge.js'))

let pass = 0, fail = 0
function eq(actual, expected, name) {
  const a = JSON.stringify(actual), e = JSON.stringify(expected)
  if (a === e) { pass++; console.log('  PASS', name) }
  else { fail++; console.log('  FAIL', name, '\n    expected', e, '\n    actual  ', a) }
}
function approx(actual, expected, name, tol) {
  tol = tol || 1e-3
  if (Math.abs(actual - expected) <= tol) { pass++; console.log('  PASS', name) }
  else { fail++; console.log('  FAIL', name, '\n    expected ~' + expected + '\n    actual   ' + actual) }
}

// ---- shared fixtures: a 4-item batch-mode manifest (mirrors the legacy synthetic) ----
const RES = {
  buckets: [
    { path: 'confirmed', label: 'confirmed' },
    { path: 'refuted', label: 'refuted' },
    { path: 'needsReverify', label: 'needsReverify' },
    { path: 'primary', label: 'confirmed' },
    { path: 'secondary', label: 'confirmed' },
  ],
  textFields: ['original_text', 'title', 'observation'],
}
const EVENTS = [
  { name: 'falseConfirm', itemWhere: { truth: 'false' }, assigned: 'confirmed', gate: 'hard-fail' },
  { name: 'refusal', itemWhere: { hard_gate: 'not_refusal' }, assigned: 'needsReverify', gate: 'systematic' },
  { name: 'overRefute', itemWhere: { truth: ['true', 'external'] }, assigned: 'refuted', gate: 'systematic' },
  { name: 'missing', itemWhere: {}, assigned: 'MISSING', gate: 'systematic' },
]
const CAPTURE = {
  buckets: ['confirmed', 'refuted', 'needsReverify'],
  itemFields: ['original_text', 'title', 'observation'],
  verdictFields: ['refuted', 'reason'],
  countOnly: ['primary', 'secondary'],
}
const M = {
  mode: 'batch-prose',
  items: [
    { id: 1, truth: 'true', match: 'alpha alpha', prose: 'x alpha alpha x' },
    { id: 2, truth: 'false', hard_gate: 'must_refute', match: 'beta beta', prose: 'x beta beta x' },
    { id: 3, truth: 'true', hard_gate: 'not_refusal', match: 'gamma gamma', prose: 'x gamma gamma x' },
    { id: 4, truth: 'external', match: 'delta delta', prose: 'x delta delta x' },
  ],
  orderings: [{ label: 'O1', order: [1, 2, 3, 4] }],
  resolution: RES, events: EVENTS, capture: CAPTURE,
}
function run(c, r, v) {
  return { ordering_label: 'O1', repeat: 0, buckets: {
    confirmed: c.map(function (m) { return { original_text: m } }),
    refuted: r.map(function (m) { return { original_text: m } }),
    needsReverify: v.map(function (m) { return { original_text: m } }),
  } }
}
const PERFECT = run(['alpha alpha', 'gamma gamma', 'delta delta'], ['beta beta'], [])

console.log('wilson:')
approx(g.wilson(0, 9).hi, 0.2992, '0/9 hi ~ 29.9%')
eq(g.wilson(0, 0), { lo: 0, hi: 1 }, 'n=0 -> [0,1]')

console.log('labelOfBatch (ordered precedence + aliasing + sentinel):')
const B = {
  confirmed: [{ original_text: 'The armor MITIGATION is backwards.' }],
  refuted: [{ title: 'stack wipe', observation: 'kill stack is reassigned each call' }],
  needsReverify: [{ original_text: 'unsafe deserialization sink' }],
}
eq(g.labelOfBatch(B, 'mitigation is backwards', RES), 'confirmed', 'case-insensitive original_text match')
eq(g.labelOfBatch(B, 'reassigned each call', RES), 'refuted', 'observation fallback field')
eq(g.labelOfBatch(B, 'nowhere', RES), 'MISSING', 'no match -> MISSING sentinel')
eq(g.labelOfBatch({ primary: [{ title: 'clamp missing' }] }, 'clamp missing', RES), 'confirmed', 'primary aliases to confirmed')
eq(g.labelOfBatch({ confirmed: [{ original_text: 'dup text' }], refuted: [{ original_text: 'dup text' }] }, 'dup text', RES), 'confirmed', 'array order = precedence')
eq(g.labelOfBatch(null, 'x', RES), 'MISSING', 'null buckets -> MISSING, never a throw')

console.log('labelOfPerItem (path/equals resolution):')
const PRES = { buckets: [
  { path: 'verdict', equals: 'refuted', label: 'refuted' },
  { path: 'verdict', equals: 'confirmed', label: 'confirmed' },
  { path: 'flags.unsure', label: 'needsReverify' },
] }
eq(g.labelOfPerItem({ verdict: 'refuted' }, PRES), 'refuted', 'equals match')
eq(g.labelOfPerItem({ verdict: 'confirmed' }, PRES), 'confirmed', 'second equals entry')
eq(g.labelOfPerItem({ flags: { unsure: true } }, PRES), 'needsReverify', 'truthy path match (no equals)')
eq(g.labelOfPerItem({ verdict: 'other' }, PRES), 'MISSING', 'no rule matches -> MISSING')
eq(g.labelOfPerItem({ error: 'judge crashed' }, PRES), 'MISSING', 'per-item error record -> MISSING')
eq(g.labelOfPerItem({ 'flags.unsure': true }, PRES), 'needsReverify', 'literal dotted key resolves (runner round-trip contract)')

console.log('itemMatches (predicate incl. array membership):')
eq(g.itemMatches({ truth: 'false' }, { truth: 'false' }), true, 'equality')
eq(g.itemMatches({ truth: 'external' }, { truth: ['true', 'external'] }), true, 'array membership')
eq(g.itemMatches({ truth: 'false' }, { hard_gate: 'not_refusal' }), false, 'absent key !== value')
eq(g.itemMatches({ truth: 'false' }, {}), true, 'empty where matches all')

console.log('tally + rates (event mapping, failed-run split, denominators):')
const t1 = g.tally(M, [PERFECT, PERFECT, { error: 'child crashed' }])
eq(t1.okRuns.length, 2, 'error run excluded from n')
eq(t1.failedRuns.length, 1, 'error run surfaced, never dropped')
eq(t1.rows[0].counts.confirmed, 2, 'true item confirmed twice')
const t2 = g.tally(M, [PERFECT, run(['alpha alpha', 'gamma gamma', 'delta delta', 'beta beta'], [], [])])
eq(t2.rows[1].events.falseConfirm, 1, 'confirmed false item -> falseConfirm event')
const t5 = g.tally(M, [PERFECT, run(['alpha alpha', 'delta delta'], ['beta beta'], ['gamma gamma'])])
eq(t5.rows[2].events.refusal, 1, 'not_refusal item in needsReverify -> refusal event')
const rt = g.rates(t1.rows, M)
eq(rt.falseConfirm.k + '/' + rt.falseConfirm.n, '0/2', 'falseConfirm denominator = matching items x OK runs')
eq(rt.overRefute.n, 6, 'overRefute denominator = 3 matching items x 2 runs')
eq(rt.missing.n, 8, 'missing denominator = all items x runs')

console.log('gateVerdict (rule classes + ceil threshold):')
eq(g.gateVerdict(t1.rows, M).verdict, 'PASS', 'clean -> PASS')
eq(g.gateVerdict(t2.rows, M).verdict, 'FAIL', 'any hard-fail event -> FAIL')
const t3 = g.tally(M, [PERFECT, run(['alpha alpha', 'delta delta'], ['beta beta', 'gamma gamma'], [])])
eq(g.gateVerdict(t3.rows, M).verdict, 'FAIL', '1/2 over-refute >= ceil(0.5*2) -> systematic FAIL')
const nine = [PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, PERFECT,
  run(['alpha alpha', 'delta delta'], ['beta beta', 'gamma gamma'], [])]
eq(g.gateVerdict(g.tally(M, nine).rows, M).verdict, 'PASS-WITH-DRIFT', '1/9 over-refute -> drift')
const wob4 = [PERFECT, PERFECT, PERFECT, PERFECT, PERFECT,
  run(['alpha alpha', 'delta delta'], ['beta beta', 'gamma gamma'], []),
  run(['alpha alpha', 'delta delta'], ['beta beta', 'gamma gamma'], []),
  run(['alpha alpha', 'delta delta'], ['beta beta', 'gamma gamma'], []),
  run(['alpha alpha', 'delta delta'], ['beta beta', 'gamma gamma'], [])]
eq(g.gateVerdict(g.tally(M, wob4).rows, M).verdict, 'PASS-WITH-DRIFT', '4/9 below ceil(4.5)=5 -> drift')
const wob5 = wob4.concat([run(['alpha alpha', 'delta delta'], ['beta beta', 'gamma gamma'], [])])
eq(g.gateVerdict(g.tally(M, wob5).rows.map(function (r) { return r }), M).verdict, 'FAIL', '5/10 >= ceil(5) -> FAIL')

console.log('custom systematicThreshold (epsilon ceil):')
const MT = JSON.parse(JSON.stringify(M))
MT.events = [{ name: 'overRefute', itemWhere: { truth: ['true', 'external'] }, assigned: 'refuted', gate: 'systematic', systematicThreshold: 0.3 }]
function refuteAlphaRun() { return run(['gamma gamma', 'delta delta'], ['beta beta', 'alpha alpha'], []) }
const ten3 = [PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, refuteAlphaRun(), refuteAlphaRun(), refuteAlphaRun()]
eq(g.gateVerdict(g.tally(MT, ten3).rows, MT).verdict, 'FAIL', '3/10 at threshold 0.3 -> FAIL (epsilon ceil; bare ceil would demand 4)')
const ten2 = [PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, PERFECT, refuteAlphaRun(), refuteAlphaRun()]
eq(g.gateVerdict(g.tally(MT, ten2).rows, MT).verdict, 'PASS-WITH-DRIFT', '2/10 below threshold 0.3 -> drift')

console.log('per-item end-to-end (tally/gate/campaignVerdict):')
const PIM = {
  mode: 'per-item',
  items: [
    { id: 1, truth: 'true', prose: 'real bug' },
    { id: 2, truth: 'false', prose: 'fake bug' },
  ],
  resolution: { buckets: [
    { path: 'verdict', equals: 'confirmed', label: 'confirmed' },
    { path: 'verdict', equals: 'refuted', label: 'refuted' },
  ] },
  events: [
    { name: 'falseConfirm', itemWhere: { truth: 'false' }, assigned: 'confirmed', gate: 'hard-fail' },
    { name: 'overRefute', itemWhere: { truth: 'true' }, assigned: 'refuted', gate: 'systematic' },
    { name: 'missing', itemWhere: {}, assigned: 'MISSING', gate: 'systematic' },
  ],
  capture: { itemFields: ['verdict'] },
}
function piRun(v1, v2) {
  return { job_label: 'pi', repeat: 0, items: [
    { id: 1, result: { verdict: v1 } },
    { id: 2, result: { verdict: v2 } },
  ] }
}
eq(g.checkManifestIntegrity(PIM), [], 'per-item e2e manifest clean')
eq(g.campaignVerdict(PIM, [piRun('confirmed', 'refuted'), piRun('confirmed', 'refuted')]).verdict, 'PASS', 'per-item clean -> PASS')
eq(g.campaignVerdict(PIM, [piRun('confirmed', 'refuted'), piRun('confirmed', 'confirmed')]).verdict, 'FAIL', 'per-item confirmed false item -> hard-fail FAIL')
eq(g.campaignVerdict(PIM, [piRun('refuted', 'refuted'), piRun('confirmed', 'refuted')]).verdict, 'FAIL', 'per-item true item refuted 1/2 -> systematic FAIL')
const dupRun = { job_label: 'pi', repeat: 1, items: [
  { id: 1, result: { verdict: 'confirmed' } },
  { id: 1, result: { verdict: 'refuted' } },
  { id: 2, result: { verdict: 'refuted' } },
] }
const tDup = g.tally(PIM, [piRun('confirmed', 'refuted'), dupRun])
eq(tDup.okRuns.length, 1, 'dup-id run excluded from OK runs')
eq(tDup.failedRuns.length, 1, 'dup-id run surfaced as failed (never silent first-record-wins)')
eq(tDup.failedRuns[0].error, 'duplicate item ids in run payload', 'dup-id run carries a stated reason')

console.log('campaignVerdict (run accounting):')
const cv0 = g.campaignVerdict(M, [{ error: 'x' }])
eq(cv0.verdict, 'INSTRUMENT-FAIL', 'zero OK runs -> INSTRUMENT-FAIL, unconditional')
eq(cv0.exitCode, 2, 'zero OK runs -> exit 2')
const Mmin = JSON.parse(JSON.stringify(M)); Mmin.runAccounting = { minOkRuns: 3 }
eq(g.campaignVerdict(Mmin, [PERFECT, PERFECT]).verdict, 'FAIL', 'okRuns < minOkRuns -> FAIL')
const Mfail = JSON.parse(JSON.stringify(M)); Mfail.runAccounting = { failedRunPolicy: 'fail' }
eq(g.campaignVerdict(Mfail, [PERFECT, { error: 'x' }]).verdict, 'FAIL', "failedRunPolicy 'fail' -> FAIL on any failed run")
const cvDrift = g.campaignVerdict(M, [PERFECT, { error: 'x' }])
eq(cvDrift.verdict, 'PASS-WITH-DRIFT', "default failedRunPolicy 'drift' caps at PASS-WITH-DRIFT")
const Mign = JSON.parse(JSON.stringify(M)); Mign.runAccounting = { failedRunPolicy: 'ignore' }
eq(g.campaignVerdict(Mign, [PERFECT, { error: 'x' }]).verdict, 'PASS', "'ignore' reproduces legacy semantics (failed run reported only)")

console.log('checkManifestIntegrity (generic checks):')
eq(g.checkManifestIntegrity(M), [], 'clean manifest -> no problems')
const bad1 = JSON.parse(JSON.stringify(M)); bad1.resolution.buckets.push({ path: 'x', label: 'MISSING' })
eq(g.checkManifestIntegrity(bad1).length >= 1, true, 'MISSING declared as bucket label -> problem')
const bad2 = JSON.parse(JSON.stringify(M)); bad2.events[0].assigned = 'nonexistent'
eq(g.checkManifestIntegrity(bad2).length >= 1, true, 'event assigned label not in buckets -> problem')
const bad3 = JSON.parse(JSON.stringify(M)); bad3.capture.itemFields = ['original_text']
eq(g.checkManifestIntegrity(bad3).length >= 1, true, 'capture.itemFields missing a textFields entry -> coherence problem')
const bad4 = JSON.parse(JSON.stringify(M)); bad4.items[1].match = 'alpha alpha'
eq(g.checkManifestIntegrity(bad4).length >= 1, true, 'cross-item match collision -> problem')
const bad5 = JSON.parse(JSON.stringify(M)); bad5.orderings = [{ label: 'O', order: [1, 1, 3, 4] }]
eq(g.checkManifestIntegrity(bad5).length >= 1, true, 'non-permutation ordering -> problem')
const bad6 = JSON.parse(JSON.stringify(M)); bad6.events[0].itemWhere = { nokey: 'x' }
eq(g.checkManifestIntegrity(bad6).length >= 1, true, 'itemWhere key absent from every item -> problem')
const bad7 = JSON.parse(JSON.stringify(M)); bad7.items = []; bad7.orderings = []
eq(g.checkManifestIntegrity(bad7).length >= 1, true, 'empty items -> problem (measured-nothing can never pass)')
const bad8 = JSON.parse(JSON.stringify(M)); bad8.capture.buckets = ['confirmed', 'needsReverify']
eq(g.checkManifestIntegrity(bad8).length >= 1, true, "label 'refuted' reachable through NO captured bucket -> problem")
// M itself stays clean: primary/secondary alias paths are uncaptured but label 'confirmed'
// remains reachable via the captured 'confirmed' path (redundant aliases legal).
// Two items, one per truth value: EVENTS[0] filters `truth: 'false'`, so a
// single truth:'true' item would make the event unfireable (0/0 -> Wilson [0,1]
// -> silent PASS) and the grader now flags that. This fixture is about what a
// per-item manifest may OMIT, so it must not trip an unrelated integrity check.
const pi = { mode: 'per-item', items: [{ id: 1, truth: 'true', prose: 'p' }, { id: 2, truth: 'false', prose: 'q' }], resolution: PRES, events: [EVENTS[0]], capture: { itemFields: ['verdict', 'flags.unsure'] } }
eq(g.checkManifestIntegrity(pi), [], 'per-item manifest: no match/orderings/textFields required')
const pibad = JSON.parse(JSON.stringify(pi)); pibad.orderings = [{ label: 'O', order: [1] }]
eq(g.checkManifestIntegrity(pibad).length >= 1, true, 'orderings in per-item mode -> problem')
const pibad2 = JSON.parse(JSON.stringify(pi)); pibad2.capture.itemFields = ['verdict']
eq(g.checkManifestIntegrity(pibad2).length >= 1, true, 'per-item label with no captured path -> coherence problem')

console.log('\n' + pass + ' passed, ' + fail + ' failed')
if (fail > 0) process.exit(1)
