// Fake-child harness for llm-judge-gate.workflow.js: executes the script BODY with mocked
// workflow/phase/log globals -- proves batch-prose assembly, per-item invocation, capture
// projection, and failed-child recording with ZERO LLM tokens.
// Run: node llm-judge-gate/test-runner-fake-child.js
const path = require('path')
const os = require('os')
const fs = require('fs')
// The recipe folder holding llm-judge-gate.workflow.js: this test's parent folder by default (the published
// workflows/ copy); set WORKFLOW_RECIPES_DIR to test an installed copy, e.g. ~/.claude/catalog/Workflow-recipes.
const CATALOG = process.env.WORKFLOW_RECIPES_DIR || path.join(__dirname, '..')
const SRC = fs.readFileSync(path.join(CATALOG, 'llm-judge-gate.workflow.js'), 'utf8')
const BODY = SRC.split('// ---- body ----')[1]
if (!BODY) { console.error('FAIL: body marker missing from runner'); process.exit(1) }
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor

let pass = 0, fail = 0
function eq(actual, expected, name) {
  const a = JSON.stringify(actual), e = JSON.stringify(expected)
  if (a === e) { pass++; console.log('  PASS', name) }
  else { fail++; console.log('  FAIL', name, '\n    expected', e, '\n    actual  ', a) }
}
async function exec(args, fakeWorkflow) {
  const fn = new AsyncFunction('args', 'workflow', 'phase', 'log', BODY)
  return fn(args, fakeWorkflow, function () {}, function () {})
}

const ITEMS = [
  { id: 1, prose: 'first claim text' },
  { id: 2, prose: 'second claim text' },
  { id: 3, prose: 'third claim text' },
]
const CAPTURE = { buckets: ['confirmed', 'refuted'], itemFields: ['original_text'], verdictFields: ['reason'], maxStringLen: 10, countOnly: ['primary'] }
const JUDGE = { judgePath: 'C:/fake/judge.workflow.js', inputKey: 'review', judgeArgs: { target: 'the fixture', votes: 3 } }

;(async function () {
  console.log('batch-prose: assembly + projection + failure recording:')
  const calls = []
  let crashOn = -1
  const fake = async function (ref, a) {
    calls.push({ ref: ref, a: a })
    if (calls.length === crashOn) throw new Error('child exploded')
    return {
      confirmed: [{ original_text: 'a very long string beyond limit', extra_field: 'must not survive', verdicts: [{ reason: 'also very long reason text', refuted: false }] }],
      refuted: [],
      primary: [{ x: 1 }, { x: 2 }],
      undeclared_bucket: [{ y: 1 }],
    }
  }
  const out = await exec({
    mode: 'batch-prose', items: ITEMS, header: 'HDR',
    jobs: [{ order: [1, 2, 3], repeats: 1, label: 'fwd' }, { order: [3, 2, 1], repeats: 2, label: 'rev' }],
    judge: JUDGE, capture: CAPTURE,
  }, fake)
  eq(calls.length, 3, '1+2 repeats -> 3 child calls')
  eq(calls[0].a.review.indexOf('HDR\n\n1. first claim text') === 0, true, 'fwd ordering: item 1 numbered #1 after header')
  eq(calls[1].a.review.indexOf('1. third claim text') !== -1, true, 'rev ordering: item 3 numbered #1')
  eq(calls[1].a.review.indexOf('3. first claim text') !== -1, true, 'rev ordering: item 1 numbered #3 (positional numbering)')
  eq(calls[0].a.target, 'the fixture', 'judgeArgs passthrough (target)')
  eq(calls[0].a.votes, 3, 'judgeArgs passthrough (votes)')
  eq(out.runs.length, 3, '3 runs recorded')
  const b = out.runs[0].buckets
  eq(b.confirmed[0].original_text, 'a very lon', 'projected string truncated to maxStringLen')
  eq('extra_field' in b.confirmed[0], false, 'undeclared item field dropped')
  eq(b.confirmed[0].verdicts[0].reason, 'also very ', 'verdict field projected + truncated')
  eq('refuted' in b.confirmed[0].verdicts[0], false, 'undeclared verdict field dropped')
  eq('undeclared_bucket' in b, false, 'undeclared bucket dropped')
  eq(b.primary_count, 2, 'countOnly path -> count')
  eq(out.runs[0].ordering_label, 'fwd', 'ordering label recorded')
  eq(out.runs[0].order, [1, 2, 3], 'order recorded')

  console.log('batch-prose: crashed child = first-class failed run, campaign continues:')
  calls.length = 0; crashOn = 2
  const out2 = await exec({
    mode: 'batch-prose', items: ITEMS, header: 'H',
    jobs: [{ order: [1, 2, 3], repeats: 3, label: 'only' }],
    judge: JUDGE, capture: CAPTURE,
  }, fake)
  eq(out2.runs.length, 3, 'all 3 runs recorded despite crash')
  eq(!!out2.runs[1].error, true, 'crashed run carries error')
  eq(!!out2.runs[2].buckets, true, 'campaign continued after crash')

  console.log('per-item mode:')
  calls.length = 0; crashOn = -1
  const fakePI = async function (ref, a) {
    calls.push({ ref: ref, a: a })
    if (calls.length === 2) throw new Error('one item died')
    return { verdict: 'refuted', extra: 'drop me', primary: [1] }
  }
  const out3 = await exec({
    mode: 'per-item', items: ITEMS,
    jobs: [{ repeats: 2, label: 'pi' }],
    judge: JUDGE, capture: { itemFields: ['verdict'], countOnly: ['primary'], maxStringLen: 400 },
  }, fakePI)
  eq(calls.length, 6, '3 items x 2 repeats -> 6 child calls')
  eq(calls[0].a.review, 'first claim text', 'per-item: item prose injected under inputKey')
  eq(out3.runs.length, 2, '2 runs (one per repeat)')
  eq(out3.runs[0].items[0].result.verdict, 'refuted', 'per-item projection keeps declared field')
  eq('extra' in out3.runs[0].items[0].result, false, 'per-item projection drops undeclared field')
  eq(out3.runs[0].items[0].result.primary_count, 1, 'per-item countOnly')
  eq(!!out3.runs[0].items[1].error, true, 'per-item child crash -> item-level error, run continues')
  eq(out3.runs[0].items.length, 3, 'all 3 items recorded in the run')

  console.log('per-item nested capture (literal dotted key round-trip):')
  const fakeNest = async function (ref, a) { return { verdict: 'confirmed', flags: { unsure: true } } }
  const out6 = await exec({
    mode: 'per-item', items: [ITEMS[0]], jobs: [{ repeats: 1, label: 'nest' }],
    judge: JUDGE, capture: { itemFields: ['verdict', 'flags.unsure'], maxStringLen: 400 },
  }, fakeNest)
  eq(out6.runs[0].items[0].result['flags.unsure'], true, 'nested itemField captured under literal dotted key')
  eq(out6.runs[0].items[0].result.verdict, 'confirmed', 'flat field still captured alongside')

  console.log('config rejection:')
  const out4 = await exec({ mode: 'per-item', items: ITEMS, jobs: [{ order: [1], repeats: 1 }], judge: JUDGE, capture: {} }, fakePI)
  eq(!!out4.error, true, 'orderings in per-item mode -> loud error return')
  const out5 = await exec({ mode: 'batch-prose', items: ITEMS, jobs: [{ order: [1, 2, 3], repeats: 1 }], judge: {}, capture: CAPTURE }, fakePI)
  eq(!!out5.error, true, 'missing judgePath/inputKey -> loud error return')

  console.log('\n' + pass + ' passed, ' + fail + ' failed')
  if (fail > 0) process.exit(1)
})()
