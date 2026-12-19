/**
 * llm-judge-gate.workflow.js -- generalized judge-eval CAMPAIGN runner (G#17).
 * Derived from the Trial-9-proven run-statistical-gate.workflow.js. Two modes:
 *   batch-prose: assemble numbered items per ordering into ONE judge input (K orderings x N
 *                repeats -- claim order is the seed axis; anchoring is position-sensitive).
 *   per-item:    invoke the judge once per item per repeat (no orderings -- rejected loudly).
 * The runner does NO grading and NO label extraction: it stores a manifest-defined capture
 * PROJECTION of each child result (never raw output, never an undeclared subset -- the grader's
 * capture-coherence integrity check backstops this). Grade the saved campaign JSON with
 * grade-llm-judge.js. Sandbox constraints: no fs, no Date.now/Math.random; args may arrive as
 * a JSON string; a crashed child is a FIRST-CLASS failed run (recorded, never dropped).
 *
 * args = {
 *   mode: 'batch-prose' | 'per-item',
 *   items: [{ id, prose }],
 *   jobs: [{ order: [ids], repeats, label }]   // per-item: [{ repeats, label }]
 *   header: 'prose header',                    // batch-prose only
 *   judge: { judgePath, inputKey, judgeArgs }, // child workflow + where the input lands
 *   capture: { buckets: [paths], itemFields: [..], verdictFields: [..], maxStringLen, countOnly: [paths] },
 * }
 * Returns { runs: [...] } -- batch: { job_label, ordering_label, repeat, order, buckets | error };
 *                           per-item: { job_label, repeat, items: [{ id, result | error }] }.
 */
export const meta = {
  name: 'llm-judge-gate-campaign',
  description: 'Run an LLM-judge child workflow K orderings x N repeats (batch-prose) or per-item, capturing a manifest-defined projection per run',
  phases: [{ title: 'Campaign', detail: 'sequential judge runs' }],
}
// ---- body ----
let A = args || {}
if (typeof A === 'string') { try { A = JSON.parse(A) } catch (e) { A = {} } }
const MODE = A.mode || 'batch-prose'
const ITEMS = A.items || []
const JOBS = (A.jobs && A.jobs.length) ? A.jobs : [{ repeats: 1, label: 'job0' }]
const JUDGE = A.judge || {}
const CAP = A.capture || {}
const MAXLEN = (CAP.maxStringLen != null) ? CAP.maxStringLen : 400
const byId = {}
ITEMS.forEach(function (c) { byId[c.id] = c })

if (MODE === 'per-item' && JOBS.some(function (j) { return j.order && j.order.length })) {
  return { error: 'orderings/order are invalid in per-item mode -- there is no position axis' }
}
if (!JUDGE.judgePath || !JUDGE.inputKey) {
  return { error: 'judge.judgePath and judge.inputKey are required' }
}

function trunc(v) { return (typeof v === 'string' && v.length > MAXLEN) ? v.slice(0, MAXLEN) : v }
function get(obj, dotPath) {
  let cur = obj
  const parts = String(dotPath).split('.')
  for (let i = 0; i < parts.length; i++) { cur = (cur == null) ? undefined : cur[parts[i]] }
  return cur
}
function projectItem(f) {
  const out = {}
  ;(CAP.itemFields || []).forEach(function (k) { if (f && f[k] !== undefined) out[k] = trunc(f[k]) })
  if ((CAP.verdictFields || []).length && f && Array.isArray(f.verdicts)) {
    out.verdicts = f.verdicts.map(function (v) {
      const pv = {}
      CAP.verdictFields.forEach(function (k) { if (v && v[k] !== undefined) pv[k] = trunc(v[k]) })
      return pv
    })
  }
  return out
}
// Batch capture: named bucket arrays projected item-wise + countOnly paths as counts.
function projectBatch(res) {
  if (!res) return null
  const out = {}
  ;(CAP.buckets || []).forEach(function (p) {
    const arr = get(res, p)
    out[p] = Array.isArray(arr) ? arr.map(projectItem) : []
  })
  ;(CAP.countOnly || []).forEach(function (p) {
    const arr = get(res, p)
    out[p.replace(/\./g, '_') + '_count'] = Array.isArray(arr) ? arr.length : 0
  })
  return out
}
// Per-item capture: project the whole child result object through itemFields/countOnly.
// Nested (dotted) fields resolve via get() and are stored under their LITERAL dotted key --
// the grader's resolvePath checks the literal key first, so the pair round-trips.
function projectPerItem(res) {
  if (!res) return null
  const out = {}
  ;(CAP.itemFields || []).forEach(function (k) { const v = get(res, k); if (v !== undefined) out[k] = trunc(v) })
  ;(CAP.countOnly || []).forEach(function (p) {
    const arr = get(res, p)
    out[p.replace(/\./g, '_') + '_count'] = Array.isArray(arr) ? arr.length : 0
  })
  return out
}

phase('Campaign')
const totalRuns = JOBS.reduce(function (s, j) { return s + (j.repeats || 1) }, 0)
log('llm-judge-gate: mode=' + MODE + ', ' + ITEMS.length + ' items, ' + JOBS.length + ' job(s), ' + totalRuns + ' run(s) -- sequential')
const runs = []
for (let j = 0; j < JOBS.length; j++) {
  const job = JOBS[j]
  const label = job.label || ('job' + j)
  for (let r = 0; r < (job.repeats || 1); r++) {
    const runNo = runs.length + 1
    log('llm-judge-gate: run ' + runNo + '/' + totalRuns + ' (' + label + ', repeat ' + r + ')')
    if (MODE === 'per-item') {
      const itemsOut = []
      for (let k = 0; k < ITEMS.length; k++) {
        const item = ITEMS[k]
        try {
          const childArgs = {}
          Object.keys(JUDGE.judgeArgs || {}).forEach(function (key) { childArgs[key] = JUDGE.judgeArgs[key] })
          childArgs[JUDGE.inputKey] = item.prose
          const res = await workflow({ scriptPath: JUDGE.judgePath }, childArgs)
          itemsOut.push({ id: item.id, result: projectPerItem(res) })
        } catch (e) {
          itemsOut.push({ id: item.id, error: String((e && e.message) || e).slice(0, 300) })
        }
      }
      runs.push({ job_label: label, repeat: r, items: itemsOut })
    } else {
      const order = job.order || ITEMS.map(function (c) { return c.id })
      // Numbering is positional per ordering: the same item is #1 in one run and #12 in another.
      const prose = (A.header || 'Items to judge.') + '\n\n' +
        order.map(function (id, idx) { return (idx + 1) + '. ' + (byId[id] ? byId[id].prose : 'MISSING ITEM ' + id) }).join('\n\n')
      try {
        const childArgs = {}
        Object.keys(JUDGE.judgeArgs || {}).forEach(function (key) { childArgs[key] = JUDGE.judgeArgs[key] })
        childArgs[JUDGE.inputKey] = prose
        const res = await workflow({ scriptPath: JUDGE.judgePath }, childArgs)
        const b = projectBatch(res)
        runs.push(b
          ? { job_label: label, ordering_label: label, repeat: r, order: order, buckets: b }
          : { job_label: label, ordering_label: label, repeat: r, order: order, error: 'judge returned null/empty' })
      } catch (e) {
        runs.push({ job_label: label, ordering_label: label, repeat: r, order: order, error: String((e && e.message) || e).slice(0, 300) })
        log('llm-judge-gate: run ' + runNo + ' FAILED -- ' + String((e && e.message) || e).slice(0, 120))
      }
    }
  }
}
return { runs: runs }
